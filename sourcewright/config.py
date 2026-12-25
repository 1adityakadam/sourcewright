"""Runtime settings, read from the environment (or a local .env file)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# google-genai reads GOOGLE_API_KEY; accept GEMINI_API_KEY as well.
if not os.getenv("GOOGLE_API_KEY") and os.getenv("GEMINI_API_KEY"):
    os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]


def text_model() -> str:
    return os.getenv("OPENAI_MODEL", "gpt-5.6-luna")


def image_model() -> str:
    return os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-lite-image")


def output_dir() -> Path:
    return Path(os.getenv("OUTPUT_DIR", "outputs"))
