"""Runtime settings, read from the environment (or a local .env file), and the fixed caps."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Caps on what one run may ask for. They bound the cost of a single request.
MAX_TOPIC_CHARS = 200
MAX_SECTIONS = 8          # one writer call per section
MAX_SECTION_WORDS = 600
MAX_REVISIONS = 3


def _number(name: str, default: float) -> float:
    try:
        return max(float(os.getenv(name, default)), 0)
    except ValueError:
        return default


def text_model() -> str:
    return os.getenv("OPENAI_MODEL", "gpt-5.6-luna")


def fast_model() -> str:
    """Cheaper model for the two small jobs (router and reader). Writing and review stay on the main model."""
    return os.getenv("OPENAI_FAST_MODEL") or "gpt-6-luna"


def embedding_model() -> str:
    return os.getenv("OPENAI_EMBEDDING_MODEL") or "text-embedding-3-small"


def rerank_model() -> str:
    """A small cross-encoder that runs on this machine. "off" skips reranking."""
    return os.getenv("RERANK_MODEL") or "ms-marco-TinyBERT-L-2-v2"


def rerank_cache() -> str:
    return os.getenv("RERANK_CACHE") or ".models"


def model_timeout() -> float:
    return _number("OPENAI_TIMEOUT", 90) or 90


def model_retries() -> int:
    return int(_number("OPENAI_MAX_RETRIES", 2))


def cache_seconds() -> float:
    """How long a search result or page is reused. 0 turns the cache off."""
    return _number("WEB_CACHE_SECONDS", 600)


def max_concurrent_runs() -> int:
    return max(int(_number("MAX_CONCURRENT_RUNS", 2)), 1)


def output_dir() -> Path:
    return Path(os.getenv("OUTPUT_DIR", "outputs"))
