"""Web access: Tavily search and safe page reading."""
from __future__ import annotations

import ipaddress
import os
import socket
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from typing import List, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .models import Source

MAX_PAGE_CHARS = 6000
MAX_PAGE_BYTES = 2_000_000


def _iso_date(value: Optional[str]) -> Optional[str]:
    """Normalise ISO or RFC 2822 dates (Tavily news uses the latter)."""
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return None


def search(query: str, news: bool = False, max_results: int = 6) -> List[Source]:
    """Return search hits, or an empty list if search is unavailable."""
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        return []
    try:
        from tavily import TavilyClient

        response = TavilyClient(api_key=key).search(
            query=query, max_results=max_results, topic="news" if news else "general"
        )
    except Exception:
        return []

    return [
        Source(
            title=item.get("title") or item["url"],
            url=item["url"],
            snippet=(item.get("content") or "")[:500],
            published_at=_iso_date(item.get("published_date")),
        )
        for item in response.get("results", [])
        if item.get("url")
    ]


def dedupe(sources: List[Source]) -> List[Source]:
    seen: dict[str, Source] = {}
    for source in sources:
        seen.setdefault(source.url.rstrip("/"), source)
    return list(seen.values())


def within(sources: List[Source], as_of: str, days: int) -> List[Source]:
    """Keep only dated sources inside the recency window."""
    end = date.fromisoformat(as_of)
    start = end - timedelta(days=days)
    return [s for s in sources if s.published_at and start <= date.fromisoformat(s.published_at) <= end]


def _is_public(url: str) -> bool:
    """Only fetch http(s) URLs that resolve to public addresses."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
        return all(ipaddress.ip_address(info[4][0]).is_global for info in infos)
    except (OSError, ValueError):
        return False


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
        tag.decompose()
    return soup.get_text(separator=" ", strip=True)[:MAX_PAGE_CHARS]


def read_page(url: str) -> str:
    """Return readable page text, or an empty string if the page cannot be read."""
    try:
        for _ in range(4):  # follow redirects by hand so each hop is checked
            if not _is_public(url):
                return ""
            with requests.get(
                url, timeout=8, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=False, stream=True
            ) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers["location"])
                    continue
                if not response.ok or "html" not in response.headers.get("content-type", ""):
                    return ""
                body = b""
                for chunk in response.iter_content(65536):
                    body += chunk
                    if len(body) >= MAX_PAGE_BYTES:
                        break
                return html_to_text(body.decode(response.encoding or "utf-8", errors="replace"))
    except (requests.RequestException, LookupError):
        return ""
    return ""
