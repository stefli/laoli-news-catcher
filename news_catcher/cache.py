from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from news_catcher.timeutil import now_shanghai


def seen_path(data_dir: Path) -> Path:
    return data_dir / "seen.jsonl"


def load_seen(data_dir: Path) -> dict[str, dict]:
    path = seen_path(data_dir)
    found: dict[str, dict] = {}
    if not path.is_file():
        return found
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            item_id = row.get("id")
            if item_id:
                found[item_id] = row
    return found


def append_seen(data_dir: Path, items: list[dict], first_seen: datetime | None = None) -> int:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = seen_path(data_dir)
    existing = load_seen(data_dir)
    stamp = (first_seen or now_shanghai()).isoformat()
    added = 0
    with path.open("a", encoding="utf-8") as fh:
        for item in items:
            item_id = item.get("id")
            if not item_id or item_id in existing:
                continue
            row = {
                "id": item_id,
                "url": item.get("url"),
                "title": item.get("title"),
                "source_id": item.get("source_id"),
                "first_seen": stamp,
            }
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            existing[item_id] = row
            added += 1
    return added
