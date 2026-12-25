"""Deterministic citation checks. A model never gets to invent a link."""
from __future__ import annotations

import re
from typing import List

from .models import Source

# [label](url), but not ![image](url). Allows one level of parentheses in the URL.
_LINK = re.compile(r"(?<!!)\[([^\]]+)\]\((https?://(?:[^()\s]|\([^()\s]*\))+)\)")


def _norm(url: str) -> str:
    return url.rstrip("/")


def strip_unknown(markdown: str, sources: List[Source]) -> str:
    """Remove links whose URL was not collected during research, keeping the label."""
    allowed = {_norm(s.url) for s in sources}
    return _LINK.sub(lambda m: m.group(0) if _norm(m.group(2)) in allowed else m.group(1), markdown)


def cited(markdown: str, sources: List[Source]) -> List[Source]:
    used = {_norm(url) for _, url in _LINK.findall(markdown)}
    return [s for s in sources if _norm(s.url) in used]


def reference_list(markdown: str, sources: List[Source]) -> str:
    used = cited(markdown, sources)
    if not used:
        return ""
    lines = [f"{i}. [{s.title.replace('[', '(').replace(']', ')')}]({s.url})" for i, s in enumerate(used, 1)]
    return "## Sources\n\n" + "\n".join(lines) + "\n"
