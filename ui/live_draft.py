"""The text the Writers and the Reviser are producing, shown while a run is going. No drawing happens here."""
from __future__ import annotations

from sourcewright import citations, formatting

WAITING = "The text appears here as soon as the Writers start."


class Draft:
    """Collects streamed words. Writers work at the same time, so each section is kept apart."""

    def __init__(self) -> None:
        self.sections: list = []  # (id, title) in document order, once the plan is made
        self.parts: dict = {}     # section id, or "revision" -> text so far
        self.sources: list = []
        self._rewrite_done = False

    def token(self, part, text: str) -> None:
        if part == "revision" and self._rewrite_done:  # a second rewrite starts from an empty page
            self.parts.pop("revision", None)
            self._rewrite_done = False
        self.parts[part] = self.parts.get(part, "") + text

    def finished(self, stage: str, update: dict) -> None:
        """A step ended: take its complete result in place of what was streamed."""
        if update.get("sources") is not None:
            self.sources = update["sources"]
        if stage == "plan":
            self.sections = [(section.id, section.title) for section in update["plan"].sections]
        elif stage == "write":
            self.parts.update(dict(update.get("sections", [])))
        elif stage == "revise":
            self.parts["revision"] = update.get("draft", "")
            self._rewrite_done = True

    def markdown(self) -> str:
        """What to show now. Empty until there is a plan."""
        if self.parts.get("revision"):
            text = self.parts["revision"]
        else:
            text = "\n\n".join(self.parts.get(key) or f"## {title}\n\n*Waiting to be written*"
                               for key, title in self.sections)
        # Only links to pages the research really found are shown, as in the finished document.
        return formatting.clean(citations.strip_unknown(text, self.sources)) if text else ""
