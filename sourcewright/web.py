"""Web access: Tavily search and safe page reading."""
from __future__ import annotations

import ipaddress
import os
import socket
import threading
import time
from collections import OrderedDict
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from functools import lru_cache
from typing import List, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from . import config
from .models import Source

MAX_PAGE_CHARS = 6000
MAX_PAGE_BYTES = 2_000_000
PAGE_DEADLINE = 20     # seconds for one whole download, however slowly the bytes arrive
SEARCH_TIMEOUT = 20    # seconds for one search request, which is tried twice


class Cache:
    """A small, short lived memory of public web results, shared by all runs."""

    def __init__(self, size: int = 128) -> None:
        self.size, self.items, self.lock = size, OrderedDict(), threading.Lock()

    def get(self, key):
        with self.lock:
            saved = self.items.get(key)
            if saved is None:
                return None
            if time.monotonic() - saved[0] >= config.cache_seconds():
                del self.items[key]
                return None
            self.items.move_to_end(key)
            return saved[1]

    def put(self, key, value) -> None:
        if not value or not config.cache_seconds():  # failures and empty answers are tried again
            return
        with self.lock:
            self.items[key] = (time.monotonic(), value)
            self.items.move_to_end(key)
            while len(self.items) > self.size:
                self.items.popitem(last=False)

    def clear(self) -> None:
        with self.lock:
            self.items.clear()


searches, pages = Cache(), Cache()


@lru_cache(maxsize=1)
def _client(key: str):
    """One search client for the whole process, so connections are reused."""
    from tavily import TavilyClient

    return TavilyClient(api_key=key)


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
    """Return search hits. Without a key the list is empty; API errors are raised."""
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        return []
    cached = searches.get((query, news, max_results))
    if cached is not None:
        return list(cached)

    response = _request(key, query, news, max_results)
    found = [
        Source(
            title=item.get("title") or item["url"],
            url=item["url"],
            snippet=(item.get("content") or "")[:500],
            published_at=_iso_date(item.get("published_date")),
        )
        for item in response.get("results", [])
        if item.get("url")
    ]
    searches.put((query, news, max_results), tuple(found))
    return found


def _request(key: str, query: str, news: bool, max_results: int) -> dict:
    from tavily.errors import TimeoutError as SearchTimeout

    def once() -> dict:
        return _client(key).search(
            query=query, max_results=max_results, topic="news" if news else "general", timeout=SEARCH_TIMEOUT
        )

    try:
        return once()
    except (SearchTimeout, requests.ConnectionError):
        return once()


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
    text = pages.get(url)
    if text is None:
        text = _download(url)
        pages.put(url, text)
    return text


def _download(url: str) -> str:
    deadline = time.monotonic() + PAGE_DEADLINE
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
                    if len(body) >= MAX_PAGE_BYTES or time.monotonic() > deadline:
                        break
                return html_to_text(body.decode(response.encoding or "utf-8", errors="replace"))
    except (requests.RequestException, LookupError):
        return ""
    return ""
