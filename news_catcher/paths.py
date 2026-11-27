from __future__ import annotations

from pathlib import Path

# Program root = the folder that contains catcher.py / this package.
ROOT = Path(__file__).resolve().parent.parent


def resolve_under_root(path: str | Path | None, default: str | Path) -> Path:
    p = Path(path) if path else Path(default)
    if not p.is_absolute():
        p = ROOT / p
    return p
