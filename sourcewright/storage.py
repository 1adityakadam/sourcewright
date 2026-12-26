"""Each run is saved in its own folder: the document and its metadata.

Web runs are saved under outputs/<visitor hash>/<run>/ and only that visitor's folder is ever listed.
Command line runs are saved under outputs/<run>/ and are never shown on the web or deleted.
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from . import config

KEEP_DAYS = 7
_OWNER = re.compile(r"[0-9a-f]{64}")
_RUN = re.compile(r"(\d{8}-\d{6}-\d{6})-[a-z0-9-]+")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60].rstrip("-") or "document"


def _folder(owner: str) -> Path:
    if not owner:
        return config.output_dir()
    if not _OWNER.fullmatch(owner):
        raise ValueError("not a visitor id")
    return config.output_dir() / owner


def new_run_dir(title: str, owner: str = "") -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = _folder(owner) / f"{stamp}-{slugify(title)}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def save(run_dir: Path, markdown: str, meta: dict) -> None:
    (run_dir / "document.md").write_text(markdown, encoding="utf-8")
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def saved_at(run_dir: Path) -> Optional[datetime]:
    """When a run was saved, read from its folder name."""
    match = _RUN.fullmatch(run_dir.name)
    try:
        return datetime.strptime(match.group(1), "%Y%m%d-%H%M%S-%f") if match else None
    except ValueError:
        return None


def _expired(run_dir: Path) -> bool:
    saved = saved_at(run_dir)
    return saved is not None and datetime.now() - saved > timedelta(days=KEEP_DAYS)


def list_runs(owner: str = "", limit: int = 30) -> List[Path]:
    """Newest first. A visitor never gets a run that is older than KEEP_DAYS, purged yet or not."""
    root = _folder(owner)
    if not root.is_dir():
        return []
    runs = (p.parent for p in root.glob("*/document.md"))
    if owner:
        runs = (run for run in runs if not _expired(run))
    return sorted(runs, reverse=True)[:limit]


def _meta(run_dir: Path) -> dict:
    try:
        return json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def summary(run_dir: Path) -> tuple:
    """(title, score) without reading the document."""
    meta = _meta(run_dir)
    return meta.get("title") or run_dir.name, (meta.get("review") or {}).get("score")


def load(run_dir: Path) -> dict:
    return {**_meta(run_dir), "final": (run_dir / "document.md").read_text(encoding="utf-8"), "run_dir": str(run_dir)}


def load_run(owner: str, run_id: str) -> Optional[dict]:
    """One of this visitor's runs by folder name. Anything else, including a path, gives None."""
    if not owner or not _RUN.fullmatch(run_id):
        return None
    run_dir = _folder(owner) / run_id
    if _expired(run_dir) or not (run_dir / "document.md").is_file():
        return None
    return load(run_dir)


def clear(owner: str) -> None:
    """Delete every run this visitor saved."""
    if owner:
        shutil.rmtree(_folder(owner), ignore_errors=True)


def purge() -> int:
    """Delete web runs older than KEEP_DAYS. Returns how many were deleted."""
    root = config.output_dir()
    if not root.is_dir():
        return 0
    removed = 0
    for folder in root.iterdir():
        if not (folder.is_dir() and _OWNER.fullmatch(folder.name)):
            continue  # command line runs, and anything else, are left alone
        for run_dir in folder.iterdir():
            if run_dir.is_dir() and _expired(run_dir):
                shutil.rmtree(run_dir, ignore_errors=True)
                removed += 1
        try:
            folder.rmdir()  # only succeeds when empty
        except OSError:
            pass
    return removed
