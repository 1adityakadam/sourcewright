"""The draft as it appears on screen, one word at a time. No drawing happens here.

The work and the showing are separate: the pipeline runs as fast as it can in the background, while the page
adds words at its own steady pace. By the time the last word is up, the result is usually ready to open.
"""
from __future__ import annotations

import contextvars
import queue
import re
import threading
import time
from typing import Iterable, Iterator, Optional

from sourcewright import citations, formatting

WAITING = "The text appears here as soon as the Writers start."
FRAME = 0.05  # seconds for each word on screen: about 20 words a second
STEP = 0.15   # seconds for each step when the graph catches up after the last word
# one word with the space before it; a whole Markdown link counts as one word so it never shows half written
_WORD = re.compile(r"\s*(?:[^\s\[]*\[[^\]\n]*\]\([^)\s]*\)\S*|\S+)")
# a word or link at the very end that is still arriving
_UNFINISHED = re.compile(r"(?:[^\s\[]*\[[^\]\n]*(?:\]\([^)\s]*)?|\S+)\Z")
_END = object()


def paced(events: Iterable, frame: float = FRAME) -> Iterator:
    """Each pipeline event as it arrives, and None every `frame` seconds, even while the pipeline is busy."""
    arrived: queue.Queue = queue.Queue()
    stop = threading.Event()

    def pump() -> None:
        try:
            for event in events:
                arrived.put((event, None))
                if stop.is_set():
                    break
            arrived.put((_END, None))
        except BaseException as error:  # handed to the page, which reports it
            arrived.put((_END, error))

    threading.Thread(target=contextvars.copy_context().run, args=(pump,), daemon=True).start()
    tick = time.monotonic() + frame
    try:
        while True:
            now = time.monotonic()
            if now >= tick:
                tick = now + frame
                yield None
                continue
            try:
                event, error = arrived.get(timeout=tick - now)
            except queue.Empty:
                continue
            if event is _END:
                if error:
                    raise error
                return
            yield event
    finally:
        stop.set()  # the page stopped listening: end the run at its next event


class Draft:
    """Collects streamed words. Writers work at the same time, so each section is kept apart.

    Only the first draft is shown. A rewrite happens behind the page and is in the finished document, so the
    reader is never sent back to the top.
    """

    def __init__(self) -> None:
        self.sections: list = []  # (id, title) in document order, once the plan is made
        self.parts: dict = {}     # section id -> text so far
        self.complete: set = set()  # the sections whose text has all arrived
        self.sources: list = []
        self.shown = 0            # words on the page

    def token(self, part, text: str) -> None:
        if part != "revision":
            self.parts[part] = self.parts.get(part, "") + text

    def finished(self, stage: str, update: dict) -> None:
        """A step ended: take its complete result in place of what was streamed."""
        if update.get("sources") is not None:
            self.sources = update["sources"]
        if stage == "plan":
            self.sections = [(section.id, section.title) for section in update["plan"].sections]
        elif stage == "write":
            written = dict(update.get("sections", []))
            self.parts.update(written)
            self.complete.update(written)

    def readable(self) -> str:
        """All that can be read from the top without a gap: it ends at the first part still being written."""
        pieces = []
        for key, _ in self.sections:
            text, done = self.parts.get(key, ""), key in self.complete
            pieces.append((text if done else _UNFINISHED.sub("", text)).strip())
            if not done:
                break
        text = "\n\n".join(piece for piece in pieces if piece)
        # Only links to pages the research really found are shown, as in the finished document.
        return formatting.clean(citations.strip_unknown(text, self.sources)) if text else ""

    def sections_on_screen(self) -> int:
        """How many sections have all their words on the page."""
        words = count = 0
        for key, _ in self.sections:
            if key not in self.complete:
                break
            words += len(_WORD.findall(formatting.clean(citations.strip_unknown(self.parts[key], self.sources))))
            if words > self.shown:
                break
            count += 1
        return count

    def reveal(self) -> Optional[str]:
        """The page text with the next word added, or None when there is nothing new to show."""
        words = _WORD.findall(self.readable())
        if self.shown >= len(words):
            return None
        self.shown += 1
        return "".join(words[:self.shown])
