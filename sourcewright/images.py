"""Diagram generation with Gemini, stored on Cloudinary or on disk."""
from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import List

from . import config
from .models import ImageSpec

MAX_IMAGES = 3


def generate(prompt: str) -> bytes:
    from google import genai
    from google.genai import types

    key = os.getenv("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GOOGLE_API_KEY is not set.")

    response = genai.Client(api_key=key).models.generate_content(
        model=config.image_model(),
        contents=prompt,
        config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
    )
    for part in response.parts or []:
        if part.inline_data and part.inline_data.data:
            return part.inline_data.data
    raise RuntimeError("The image model returned no image.")


def _safe_name(filename: str, index: int) -> str:
    stem = re.sub(r"[^a-z0-9_-]+", "_", Path(filename).stem.lower()).strip("_") or "diagram"
    return f"{index}_{stem}.png"


def store(data: bytes, name: str, run_dir: Path) -> str:
    """Return the link to embed: a Cloudinary URL if configured, else a relative path."""
    keys = ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET")
    if all(os.getenv(k) for k in keys):
        try:
            import cloudinary
            import cloudinary.uploader

            cloudinary.config(
                cloud_name=os.environ[keys[0]],
                api_key=os.environ[keys[1]],
                api_secret=os.environ[keys[2]],
                secure=True,
            )
            public_id = f"{Path(name).stem}_{uuid.uuid4().hex[:8]}"
            return cloudinary.uploader.upload(data, public_id=public_id, folder="sourcewright")["secure_url"]
        except Exception:
            pass  # fall back to a local file

    folder = run_dir / "images"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return f"images/{name}"


def insert(markdown: str, specs: List[ImageSpec], run_dir: Path) -> str:
    """Place each diagram under its heading. A failed image is skipped, not fatal."""
    for index, spec in enumerate(specs[:MAX_IMAGES], 1):
        heading = re.search(
            rf"^##[ \t]+{re.escape(spec.after_heading.lstrip('# ').strip())}[ \t]*$", markdown, re.MULTILINE
        )
        if not heading:
            continue
        try:
            link = store(generate(spec.prompt), _safe_name(spec.filename, index), run_dir)
        except Exception as error:
            reason = " ".join(str(error).split())[:200]
            block = f"> **Diagram unavailable:** {spec.caption}\n>\n> Reason: {reason}"
        else:
            alt = spec.alt.replace("[", "(").replace("]", ")")
            block = f"![{alt}]({link})\n*{spec.caption}*"
        markdown = f"{markdown[:heading.end()]}\n\n{block}{markdown[heading.end():]}"
    return markdown
