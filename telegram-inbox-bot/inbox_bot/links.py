"""Cheap page-title lookup for links."""

from __future__ import annotations

import html
import re

import httpx

_TITLE_RE = re.compile(rb"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_OG_TITLE_RE = re.compile(
    rb"<meta[^>]+property=[\"']og:title[\"'][^>]+content=[\"']([^\"']+)", re.IGNORECASE
)
MAX_BYTES = 256_000


def extract_title(raw: bytes) -> str | None:
    match = _OG_TITLE_RE.search(raw) or _TITLE_RE.search(raw)
    if not match:
        return None
    title = html.unescape(match.group(1).decode("utf-8", errors="replace"))
    title = " ".join(title.split())
    return title[:200] or None


async def fetch_title(client: httpx.AsyncClient, url: str) -> str | None:
    """Return the page title, or None if it is slow, huge or not HTML."""
    try:
        async with client.stream(
            "GET", url, timeout=8, follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; InboxBot/1.0)"},
        ) as resp:
            if resp.status_code >= 400:
                return None
            if "html" not in resp.headers.get("content-type", "html"):
                return None
            raw = b""
            async for chunk in resp.aiter_bytes():
                raw += chunk
                if len(raw) >= MAX_BYTES or b"</title>" in raw.lower():
                    break
    except (httpx.HTTPError, ValueError):
        return None
    return extract_title(raw)
