"""What a session has already asked for, so a follow-up request can build on it.

A session is named by a random id the caller holds. Only its hash is used on disk. A session keeps the last
few topics, titles and section headings, never page text, and is deleted after KEEP_DAYS.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from pathlib import Path
from typing import List

from . import config, storage

KEEP_TURNS = 5
SESSION_ID = r"^[A-Za-z0-9_-]{16,64}$"
_lock = threading.Lock()


def new_session_id() -> str:
    return secrets.token_urlsafe(24)


def owner_for(session_id: str) -> str:
    """The history folder for this session's saved runs."""
    if not re.fullmatch(SESSION_ID, session_id):
        raise ValueError("not a session id")
    return hashlib.sha256(f"session:{session_id}".encode()).hexdigest()


def _file(session_id: str) -> Path:
    return config.output_dir() / "sessions" / f"{owner_for(session_id)}.json"


def history(session_id: str) -> List[dict]:
    """Oldest first. An unknown or expired session has none."""
    path = _file(session_id)
    try:
        if time.time() - path.stat().st_mtime > storage.KEEP_DAYS * 86400:
            return []
        return json.loads(path.read_text(encoding="utf-8"))[-KEEP_TURNS:]
    except (OSError, ValueError):
        return []


def remember(session_id: str, topic: str, title: str, sections: List[str]) -> None:
    with _lock:
        turns = history(session_id) + [{"topic": topic, "title": title, "sections": sections}]
        path = _file(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(turns[-KEEP_TURNS:]), encoding="utf-8")


def forget(session_id: str) -> None:
    _file(session_id).unlink(missing_ok=True)
    storage.clear(owner_for(session_id))


def purge() -> None:
    folder = config.output_dir() / "sessions"
    for path in folder.glob("*.json"):
        if time.time() - path.stat().st_mtime > storage.KEEP_DAYS * 86400:
            path.unlink(missing_ok=True)


def describe(turns: List[dict]) -> str:
    """The history as the router and planner see it. Empty when there is none."""
    if not turns:
        return ""
    lines = [f"- Asked: {t['topic']}. Wrote: {t['title']} ({'; '.join(t['sections'])})" for t in turns]
    return ("Earlier in this session, oldest first. The new topic may be a follow-up to these. Read it that way "
            "when it refers back, and do not repeat what was already covered.\n" + "\n".join(lines) + "\n\n")
