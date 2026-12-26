"""The two scores, kept apart on purpose: were the right sources used, and are the claims backed by them.

A bad source choice and a badly supported sentence have different causes and different fixes. A stronger
writing model does nothing for the first.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from sourcewright import citations

_WORD = re.compile(r"[a-z0-9]+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_STOP = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "its", "their", "can", "has",
         "have", "but", "which", "into", "than", "then", "they", "you", "your", "when", "also", "such", "each"}


def recall(chosen, needed) -> float | None:
    """Share of the needed sources that were chosen."""
    needed = set(needed)
    return len(needed & set(chosen)) / len(needed) if needed else None


def precision(chosen, relevant) -> float | None:
    """Share of the chosen sources that are relevant."""
    chosen = set(chosen)
    return len(chosen & set(relevant)) / len(chosen) if chosen else None


def mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 3) if values else None


def from_domain(url: str, domains: list) -> bool:
    host = urlparse(url).netloc.lower()
    return any(host == d or host.endswith("." + d) for d in domains)


def claims(markdown: str) -> list:
    """(sentence, url) for every cited sentence. The source list at the end is not a claim."""
    body = re.split(r"(?m)^## Sources\s*$", markdown)[0]
    body = re.sub(r"(?ms)^(```|~~~).*?^\1", "", body)
    found = []
    for line in body.splitlines():
        if line.lstrip().startswith(("#", ">")):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z\[])", line):
            for label, url in citations._LINK.findall(sentence):
                plain = citations._LINK.sub(r"\1", sentence).lstrip("-* ").strip()
                found.append((plain, url))
    return found


def _words(text: str) -> set:
    return {w.rstrip("s") for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _STOP}


def words_support(sentence: str, source_text: str, threshold: float = 0.6) -> bool:
    """A rough check with no model: most words, and every number, of the sentence appear in the source.

    It cannot see negation, swapped subjects or a good paraphrase. Use it to find sentences worth reading,
    not to prove that a sentence is true.
    """
    words = _words(sentence)
    if not words:
        return False
    numbers = set(_NUMBER.findall(sentence))
    if numbers - set(_NUMBER.findall(source_text)):
        return False
    return len(words & _words(source_text)) / len(words) >= threshold
