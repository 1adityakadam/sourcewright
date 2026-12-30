"""No test may reach a real service, whatever is in .env or in the shell."""
import pytest

from sourcewright import limits, web


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    for name in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "OPENAI_API_KEY", "TAVILY_API_KEY", "OPENAI_MODEL",
                 "OPENAI_FAST_MODEL", "OPENAI_TIMEOUT", "OPENAI_MAX_RETRIES", "WEB_CACHE_SECONDS",
                 "MAX_CONCURRENT_RUNS", "LIMIT_BURST", "LIMIT_BURST_SECONDS", "LIMIT_DAILY", "LIMIT_SITE_DAILY",
                 "CLIENT_IP_HEADER", "API_KEY", "OPENAI_EMBEDDING_MODEL", "LANGSMITH_TRACING", "LANGSMITH_API_KEY",
                 "LANGCHAIN_TRACING_V2", "LANGCHAIN_API_KEY"):
        monkeypatch.setenv(name, "")  # empty, not unset, so that .env cannot fill it back in
    monkeypatch.setenv("RERANK_MODEL", "off")  # no model download
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9")  # a forgotten fake fails here, not at OpenAI
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "outputs"))
    limits._memory.clear()
    web.searches.clear()
    web.pages.clear()
