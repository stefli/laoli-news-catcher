from __future__ import annotations

import gzip
import ssl
import time
import urllib.error
import urllib.request

DEFAULT_TIMEOUT = 20
DEFAULT_RETRIES = 2


class FetchError(RuntimeError):
    def __init__(self, url: str, message: str):
        super().__init__(f"{url}: {message}")
        self.url = url
        self.message = message


def fetch_bytes(
    url: str,
    *,
    user_agent: str,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
    accept: str = "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    headers: dict[str, str] | None = None,
) -> tuple[bytes, str, str, int]:
    """Return (body, final_url, content_type, status)."""
    req_headers = {
        "User-Agent": user_agent,
        "Accept": accept,
        "Accept-Encoding": "gzip, deflate",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if headers:
        req_headers.update(headers)
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=req_headers)
            context = ssl.create_default_context()
            with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
                data = resp.read()
                encoding = (resp.headers.get("Content-Encoding") or "").lower()
                if encoding == "gzip" or data[:2] == b"\x1f\x8b":
                    try:
                        data = gzip.decompress(data)
                    except OSError:
                        pass
                ctype = resp.headers.get("Content-Type") or ""
                return data, resp.geturl(), ctype, getattr(resp, "status", 200)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ssl.SSLError) as exc:
            last_err = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403, 404, 410, 451):
                raise FetchError(url, f"HTTP {exc.code} {getattr(exc, 'reason', '')}".strip()) from exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise FetchError(url, f"{type(exc).__name__}: {exc}") from exc
    raise FetchError(url, f"{type(last_err).__name__}: {last_err}")


def fetch_text(url: str, **kwargs) -> tuple[str, str, str, int]:
    data, final, ctype, status = fetch_bytes(url, **kwargs)
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(enc), final, ctype, status
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace"), final, ctype, status
