from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from news_catcher.cache import append_seen, load_seen
from news_catcher.feeds import FeedItem, parse_feed_xml
from news_catcher.httputil import FetchError, fetch_text
from news_catcher.paths import ROOT
from news_catcher.timeutil import (
    fmt_eastern_label,
    fmt_shanghai,
    in_window,
    now_shanghai,
    parse_datetime,
    to_shanghai,
    window as make_window,
)
from news_catcher.yamlutil import load_yaml_file


def load_config(sources_path: Path) -> dict:
    data = load_yaml_file(sources_path)
    if not isinstance(data, dict):
        raise ValueError("sources.yaml must be a mapping")
    return data


def enabled_sources(config: dict) -> list[dict]:
    sources = config.get("sources") or []
    return [s for s in sources if isinstance(s, dict) and s.get("enabled", True)]


def x_accounts(config: dict) -> list[dict]:
    accounts = config.get("x_accounts") or []
    return [a for a in accounts if isinstance(a, dict) and a.get("enabled", True)]


def collect_feeds(
    config: dict,
    start: datetime,
    end: datetime,
    *,
    include_undated: bool = False,
    seen: dict[str, dict] | None = None,
) -> tuple[list[FeedItem], list[dict], list[dict]]:
    """Fetch enabled RSS/Atom sources. Returns (items, ok_sources, failed_sources)."""
    user_agent = (config.get("meta") or {}).get("user_agent") or (
        "laoli-news-catcher/1.0 (+personal RSS reader)"
    )
    timeout = int((config.get("meta") or {}).get("timeout_seconds") or 20)
    items: list[FeedItem] = []
    ok: list[dict] = []
    failed: list[dict] = []
    seen = seen or {}

    for source in enabled_sources(config):
        url = source.get("url")
        sid = source.get("id") or url
        if not url:
            failed.append({"id": sid, "name": source.get("name"), "error": "missing url"})
            continue
        try:
            text, final, ctype, status = fetch_text(url, user_agent=user_agent, timeout=timeout)
            if "<html" in text[:400].lower() and "<rss" not in text[:800].lower() and "<feed" not in text[:800].lower():
                raise FetchError(url, f"got HTML instead of a feed (status={status}, type={ctype})")
            parsed = parse_feed_xml(text, source)
        except Exception as exc:
            failed.append(
                {
                    "id": sid,
                    "name": source.get("name"),
                    "url": url,
                    "error": str(exc),
                }
            )
            continue
        kept = 0
        for item in parsed:
            dt = parse_datetime(item.published_iso or item.published)
            item.in_window = in_window(dt, start, end) if dt else False
            item.seen_before = item.id in seen
            if item.in_window or (include_undated and item.date_unknown and not item.seen_before):
                if include_undated and item.date_unknown and not item.in_window:
                    item.in_window = False
                items.append(item)
                kept += 1
        ok.append(
            {
                "id": sid,
                "name": source.get("name"),
                "url": url,
                "final_url": final,
                "fetched": len(parsed),
                "kept": kept,
            }
        )
    return _dedupe(items), ok, failed


def collect_x(
    config: dict,
    start: datetime,
    end: datetime,
    token: str,
    *,
    seen: dict[str, dict] | None = None,
) -> tuple[list[FeedItem], list[dict], list[dict]]:
    from news_catcher.xclient import fetch_account_tweets, tweets_to_items

    user_agent = (config.get("meta") or {}).get("user_agent") or (
        "laoli-news-catcher/1.0 (+personal RSS reader)"
    )
    items: list[FeedItem] = []
    ok: list[dict] = []
    failed: list[dict] = []
    seen = seen or {}
    for acc in x_accounts(config):
        handle = (acc.get("handle") or acc.get("id") or "").lstrip("@")
        if not handle:
            continue
        source = {
            "id": acc.get("id") or f"x-{handle}",
            "name": acc.get("name") or f"@{handle}",
            "category": acc.get("category") or "博主动态",
        }
        try:
            tweets = fetch_account_tweets(handle, token, user_agent)
            parsed = tweets_to_items(handle, tweets, source)
        except Exception as exc:
            failed.append({"id": source["id"], "name": source["name"], "handle": handle, "error": str(exc)})
            continue
        kept = 0
        for item in parsed:
            dt = parse_datetime(item.published_iso or item.published)
            item.in_window = in_window(dt, start, end) if dt else False
            item.seen_before = item.id in seen
            if item.in_window:
                items.append(item)
                kept += 1
        ok.append({"id": source["id"], "name": source["name"], "handle": handle, "fetched": len(parsed), "kept": kept})
    return _dedupe(items), ok, failed


def _dedupe(items: list[FeedItem]) -> list[FeedItem]:
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    out: list[FeedItem] = []
    # newest first where dates exist
    def sort_key(it: FeedItem):
        dt = parse_datetime(it.published_iso or it.published)
        return (0, dt) if dt else (1, now_shanghai())

    for item in sorted(items, key=sort_key, reverse=True):
        url_key = (item.url or "").lower()
        if item.id in seen_ids or (url_key and url_key in seen_urls):
            continue
        seen_ids.add(item.id)
        if url_key:
            seen_urls.add(url_key)
        out.append(item)
    return out


def write_outputs(
    items: list[FeedItem],
    ok: list[dict],
    failed: list[dict],
    *,
    start: datetime,
    end: datetime,
    out_dir: Path,
    x_enabled: bool,
    include_undated: bool,
    config_path: Path,
    skill_sha: str,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = to_shanghai(end).strftime("%Y%m%d-%H%M")
    json_path = out_dir / f"collect-{stamp}-CST.json"
    md_path = out_dir / f"collect-{stamp}-CST.md"
    payload = {
        "generated_at": now_shanghai().isoformat(),
        "timezone": "Asia/Shanghai",
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "window_label": f"{fmt_shanghai(start)}–{fmt_shanghai(end)} Asia/Shanghai · 对照美东 {fmt_eastern_label(start)}–{fmt_eastern_label(end)}",
        "item_count": len(items),
        "new_count": sum(1 for i in items if not i.seen_before),
        "seen_before_count": sum(1 for i in items if i.seen_before),
        "x_enabled": x_enabled,
        "include_undated": include_undated,
        "sources_ok": ok,
        "sources_failed": failed,
        "sources_file": str(config_path),
        "topic_taste_sha": skill_sha,
        "items": [i.to_dict() for i in items],
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_collect_markdown(payload), encoding="utf-8")
    return json_path, md_path


def render_collect_markdown(payload: dict) -> str:
    lines = [
        f"# 科技新闻捕手 · 原始汇总（未写报）",
        "",
        f"- 生成时间：{payload['generated_at']}（Asia/Shanghai）",
        f"- 时间窗：{payload['window_label']}",
        f"- 条目：{payload['item_count']}（新 {payload['new_count']} / 已见 {payload['seen_before_count']}）",
        f"- X 模块：{'已启用' if payload.get('x_enabled') else '未启用（未配置 X_BEARER_TOKEN）'}",
        f"- 选题技能 SHA：`{payload.get('topic_taste_sha') or 'n/a'}`",
        "",
        "## 信源结果",
        "",
    ]
    for src in payload.get("sources_ok") or []:
        name = src.get("name") or src.get("id")
        lines.append(f"- 成功：{name}（抓到 {src.get('fetched', 0)}，窗内保留 {src.get('kept', 0)}）")
    for src in payload.get("sources_failed") or []:
        name = src.get("name") or src.get("id")
        err = src.get("error") or "unknown error"
        lines.append(f"- 失败：{name} — {err}")
    if not (payload.get("sources_ok") or payload.get("sources_failed")):
        lines.append("- （无信源）")
    lines.extend(["", "## 条目（按栏目分组）", ""])

    grouped: dict[str, list[dict]] = defaultdict(list)
    for item in payload.get("items") or []:
        grouped[item.get("category") or "未分类"].append(item)

    # Stable section order
    order = [
        "今日科技热点",
        "大厂动态",
        "新开源项目",
        "新奇有趣的产品和 demo",
        "博主动态",
        "中文实测/盯梢",
        "未分类",
    ]
    cats = [c for c in order if c in grouped] + [c for c in grouped if c not in order]
    if not cats:
        lines.append("本窗没有进入时间窗的条目。")
        return "\n".join(lines) + "\n"

    for cat in cats:
        lines.append(f"### {cat}")
        lines.append("")
        for item in grouped[cat]:
            flag = "已见" if item.get("seen_before") else "新"
            when = item.get("published") or "时间未知"
            title = item.get("title") or "(untitled)"
            url = item.get("url") or ""
            src = item.get("source_name") or item.get("source_id")
            lines.append(f"- [{flag}] {when} · {src} · {title}")
            if url:
                lines.append(f"  {url}")
            summary = (item.get("summary") or "").strip()
            if summary:
                one = summary.replace("\n", " ")
                if len(one) > 240:
                    one = one[:240] + "…"
                lines.append(f"  {one}")
        lines.append("")
    lines.append("本文件只是抓取去重后的原始汇总，不是小时报。写报请用 `python catcher.py report`。")
    return "\n".join(lines) + "\n"


def default_window(config: dict, hours: float | None, end: datetime | None = None):
    meta = config.get("meta") or {}
    h = hours if hours is not None else float(meta.get("default_window_hours") or 24)
    return make_window(end=end, hours=h)
