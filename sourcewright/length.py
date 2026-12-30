"""A length asked for in the topic, such as "100 word summary of X" or "explain X in two hundred words"."""
from __future__ import annotations

import re
from typing import Optional

from . import config

SHORTEST = 30
WORDS_PER_SECTION = 150  # a short document is not cut into many tiny sections
ALLOWED_OVER = 1.25      # a draft this much longer than asked is sent back

_UNITS = {word: number for number, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen".split(), 1)}
_TENS = {word: number * 10 for number, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_SPELLED = "|".join([*_UNITS, *_TENS, "hundred", "thousand"])
_NUMBER = rf"(\d{{1,3}}(?:,\d{{3}})+|\d+|(?:(?:a|{_SPELLED})[\s-]+(?:and[\s-]+)?)*(?:{_SPELLED}))"
_COUNT = rf"\b{_NUMBER}[\s-]*words?\b"
_KIND = (r"(?:description|summary|article|essay|explanation|explainer|overview|report|blog|post|answer|introduction|"
         r"intro|piece|paragraph|note|write-?up|abstract|version|limit)")
# A number of words is only a length when the sentence says so: "the 10 words that changed history" is not.
_PATTERNS = [re.compile(pattern, re.IGNORECASE) for pattern in (
    rf"{_COUNT}[\s-]+(?:long\s+)?{_KIND}\b",
    rf"\b(?:in|under|about|around|roughly|approximately|within|exactly|maximum|max|at most|less than|no more than|"
    rf"up to|limited to|just|only|write|of)\s+(?:of\s+|only\s+|about\s+)?{_COUNT}",
    rf"{_COUNT}\s*(?:or (?:less|fewer)|max(?:imum)?|only|long)\b",
)]


def _value(text: str) -> int:
    if text[0].isdigit():
        return int(text.replace(",", ""))
    total, current = 0, 0
    for word in re.split(r"[\s-]+", text.lower()):
        if word == "hundred":
            current = max(current, 1) * 100
        elif word == "thousand":
            total, current = total + max(current, 1) * 1000, 0
        else:
            current += _UNITS.get(word, _TENS.get(word, 0))  # "a" and "and" add nothing
    return total + current


def requested(topic: str) -> Optional[int]:
    """The number of words asked for, within what one run can write, or None."""
    for pattern in _PATTERNS:
        match = pattern.search(topic)
        if match:
            return min(max(_value(match.group(1)), SHORTEST), config.MAX_SECTIONS * config.MAX_SECTION_WORDS)
    return None


def body_words(markdown: str) -> int:
    """Words a reader reads: headings are left out and a link counts as its label."""
    text = re.sub(r"\[([^\]]*)\]\([^)\s]*\)", r"\1", markdown)
    return len(re.sub(r"(?m)^#.*$", "", text).split())


def too_long(markdown: str, words: Optional[int]) -> bool:
    return bool(words) and body_words(markdown) > words * ALLOWED_OVER


def sections_for(words: int) -> int:
    return max(1, min(config.MAX_SECTIONS, words // WORDS_PER_SECTION))
