"""Each run is saved in its own folder: the document, its images and its metadata."""
from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import List

from . import config


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60].rstrip("-") or "document"


def new_run_dir(title: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = config.output_dir() / f"{stamp}-{slugify(title)}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def save(run_dir: Path, markdown: str, meta: dict) -> None:
    (run_dir / "document.md").write_text(markdown, encoding="utf-8")
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def list_runs(limit: int = 30) -> List[Path]:
    root = config.output_dir()
    if not root.is_dir():
        return []
    return sorted((p.parent for p in root.glob("*/document.md")), reverse=True)[:limit]


def load(run_dir: Path) -> dict:
    meta_file = run_dir / "meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    return {**meta, "final": (run_dir / "document.md").read_text(encoding="utf-8"), "run_dir": str(run_dir)}


def bundle(run_dir: Path) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(run_dir.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(run_dir))
    return buffer.getvalue()
