"""Runtime settings, read from the environment (or a local .env file)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

def text_model() -> str:
    return os.getenv("OPENAI_MODEL", "gpt-5.6-luna")


def output_dir() -> Path:
    return Path(os.getenv("OUTPUT_DIR", "outputs"))
