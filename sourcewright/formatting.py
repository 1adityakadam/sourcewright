"""Clean up model output so it renders correctly as Markdown."""
from __future__ import annotations

import re

# Code and link targets are left exactly as written.
_PROTECTED = re.compile(r"(```.*?```|~~~.*?~~~|`[^`\n]*`|\]\([^)\s]*\))", re.DOTALL)

_CURRENCY = re.compile(r"(?<![\\$])\$(?=\d)(?![\d.,]*\$)(?![^$\n]*[\\^_=][^$\n]*\$)")
_BLOCK_MATH = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_INLINE_MATH = re.compile(r"\\\((.+?)\\\)", re.DOTALL)


def _clean_prose(text: str) -> str:
    text = _CURRENCY.sub(r"\\$", text)  # "$5 to $10" must not turn into maths
    text = _BLOCK_MATH.sub(lambda m: f"\n$$\n{m.group(1).strip()}\n$$\n", text)
    text = _INLINE_MATH.sub(lambda m: f"${m.group(1).strip()}$", text)
    text = re.sub(r"(?m)^([ \t]*)\u2014[ \t]*", r"\1- ", text)  # dash used as a bullet
    return re.sub(r"[ \t]*\u2014[ \t]*", ", ", text)


def clean(markdown: str) -> str:
    """Use $ delimiters for maths and remove em dashes. Safe to apply more than once."""
    parts = _PROTECTED.split(markdown)
    return "".join(part if index % 2 else _clean_prose(part) for index, part in enumerate(parts))
