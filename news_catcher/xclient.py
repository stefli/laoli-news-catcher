"""Optional official X API v2 module. Disabled unless X_BEARER_TOKEN is set.

Does not use unofficial scrapers, Nitter mirrors, or login-wall workarounds.
"""
from __future__ import annotations

import json
from urllib.parse import urlencode

from news_catcher.feeds import FeedItem, canonicalize_url, item_id
from news_catcher.httputil import FetchError, fetch_bytes
from news_catcher.timeutil import parse_datetime


class XDisabled(RuntimeError):
    pass


def _api_get(url: str, token: str, user_agent: str) -> dict:
    body, _, _, _ = fetch_bytes(
        url,
        user_agent=user_agent,
        accept="application/json",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        return json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise FetchError(url, f"invalid JSON from X API: {exc}") from exc


def fetch_account_tweets(
    handle: str,
    token: str,
    user_agent: str,
    *,
    max_results: int = 20,
) -> list[dict]:
    handle = handle.lstrip("@").strip()
    lookup = _api_get(
        f"https://api.x.com/2/users/by/username/{handle}?user.fields=name",
        token,
        user_agent,
    )
    if lookup.get("errors") and not lookup.get("data"):
        msgs = "; ".join(err.get("detail") or err.get("title") or str(err) for err in lookup["errors"])
        raise FetchError(f"https://api.x.com/2/users/by/username/{handle}", msgs)
    user = lookup.get("data") or {}
    user_id = user.get("id")
    if not user_id:
        raise FetchError(f"https://api.x.com/2/users/by/username/{handle}", "user not found")
    params = {
        "max_results": str(max(5, min(max_results, 100))),
        "tweet.fields": "created_at,id,text,entities",
        "exclude": "retweets,replies",
    }
    url = f"https://api.x.com/2/users/{user_id}/tweets?{urlencode(params)}"
    payload = _api_get(url, token, user_agent)
    tweets = payload.get("data") or []
    return tweets


def tweets_to_items(handle: str, tweets: list[dict], source: dict) -> list[FeedItem]:
    items: list[FeedItem] = []
    source_id = source.get("id") or f"x-{handle}"
    source_name = source.get("name") or f"@{handle}"
    category = source.get("category") or "博主动态"
    for tw in tweets:
        tw_id = str(tw.get("id") or "")
        url = canonicalize_url(f"https://x.com/{handle}/status/{tw_id}") if tw_id else ""
        text = (tw.get("text") or "").strip()
        title = text.split("\n", 1)[0][:160] or f"@{handle} post"
        dt = parse_datetime(tw.get("created_at"))
        item = FeedItem(
            source_id=source_id,
            source_name=source_name,
            category=category,
            title=title,
            url=url,
            published=dt.strftime("%Y-%m-%d %H:%M") if dt else None,
            published_iso=dt.isoformat() if dt else None,
            summary=text[:800],
            guid=tw_id or None,
            date_unknown=dt is None,
            extra={"handle": handle, "platform": "x"},
        )
        item.id = item_id(url, tw_id, title, source_id)
        items.append(item)
    return items
