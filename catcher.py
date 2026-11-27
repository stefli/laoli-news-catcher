#!/usr/bin/env python3
"""Entry point: python catcher.py collect|report ..."""

from news_catcher.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
