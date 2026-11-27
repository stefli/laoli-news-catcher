from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

from news_catcher.timeutil import parse_datetime

TRACKING_KEYS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "ref_src",
}


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def text_of(el: ET.Element | None) -> str:
    if el is None:
        return ""
    parts = []
    if el.text:
        parts.append(el.text)
    for child in list(el):
        parts.append(text_of(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts).strip()


def child(el: ET.Element, *names: str) -> ET.Element | None:
    want = {n.lower() for n in names}
    for c in list(el):
        if local_tag(c.tag).lower() in want:
            return c
    return None


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def canonicalize_url(url: str | None) -> str:
    if not url:
        return ""
    url = url.strip()
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in TRACKING_KEYS]
    clean = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))
    if clean.endswith("/") and parts.path != "/":
        clean = clean[:-1]
    return clean


def item_id(url: str, guid: str | None, title: str, source_id: str) -> str:
    basis = canonicalize_url(url) or (guid or "") or f"{source_id}|{title}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def _sanitize_xml(text: str) -> str:
    if text.startswith("\ufeff"):
        text = text[1:]
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return text


@dataclass
class FeedItem:
    source_id: str
    source_name: str
    category: str
    title: str
    url: str
    published: str | None
    published_iso: str | None
    summary: str
    guid: str | None = None
    id: str = ""
    seen_before: bool = False
    in_window: bool = False
    date_unknown: bool = False
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source_id": self.source_id,
            "source_name": self.source_name,
            "category": self.category,
            "title": self.title,
            "url": self.url,
            "published": self.published,
            "published_iso": self.published_iso,
            "summary": self.summary,
            "guid": self.guid,
            "seen_before": self.seen_before,
            "in_window": self.in_window,
            "date_unknown": self.date_unknown,
            **({"extra": self.extra} if self.extra else {}),
        }


def parse_feed_xml(xml_text: str, source: dict) -> list[FeedItem]:
    root = ET.fromstring(_sanitize_xml(xml_text))
    items: list[FeedItem] = []
    source_id = source.get("id") or ""
    source_name = source.get("name") or source_id
    category = source.get("category") or "未分类"
    for el in root.iter():
        tag = local_tag(el.tag).lower()
        if tag not in ("item", "entry"):
            continue
        title = strip_html(text_of(child(el, "title")))
        link_el = child(el, "link")
        url = ""
        if link_el is not None:
            url = (link_el.get("href") or text_of(link_el) or "").strip()
        if not url:
            for c in list(el):
                if local_tag(c.tag).lower() == "link":
                    rel = (c.get("rel") or "alternate").lower()
                    href = c.get("href") or text_of(c)
                    if href and rel in ("alternate", ""):
                        url = href.strip()
                        break
        if not url:
            id_el = child(el, "id")
            maybe = text_of(id_el)
            if maybe.startswith("http"):
                url = maybe
        guid_el = child(el, "guid", "id")
        guid = text_of(guid_el) or None
        date_el = child(el, "pubDate", "published", "updated", "date", "dc:date")
        # dc:date may appear as namespaced date
        if date_el is None:
            for c in list(el):
                if local_tag(c.tag).lower() in ("pubdate", "published", "updated", "date"):
                    date_el = c
                    break
        date_raw = text_of(date_el) or None
        dt = parse_datetime(date_raw) if date_raw else None
        summary_el = child(el, "summary", "description", "content", "content:encoded")
        if summary_el is None:
            for c in list(el):
                if local_tag(c.tag).lower() in ("summary", "description", "content", "encoded"):
                    summary_el = c
                    break
        summary = strip_html(text_of(summary_el))
        if len(summary) > 800:
            summary = summary[:800].rstrip() + "…"
        url = canonicalize_url(url)
        item = FeedItem(
            source_id=source_id,
            source_name=source_name,
            category=category,
            title=title or "(untitled)",
            url=url,
            published=dt.strftime("%Y-%m-%d %H:%M") if dt else None,
            published_iso=dt.isoformat() if dt else None,
            summary=summary,
            guid=guid,
            date_unknown=dt is None,
        )
        item.id = item_id(url, guid, item.title, source_id)
        items.append(item)
    return items
