"""The agents. Each function reads the state and returns the fields it changes."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from langgraph.types import Send

from . import citations, images, prompts, storage, web
from .llm import ask, ask_structured
from .models import RECENCY_DAYS, ImagePlan, Plan, Review, Route, Selection, State

MAX_READ = 4


def _source_list(state: State, limit: int = 20) -> str:
    """Compact view of the evidence: pages that were read come first, with more text."""
    sources = sorted(state.get("sources", []), key=lambda s: not s.content)[:limit]
    return "\n\n".join(
        f"- {s.title} | {s.url} | {s.published_at or 'date unknown'}\n{s.content[:2500] or s.snippet}"
        for s in sources
    ) or "No sources. Write from general knowledge and add no links."


def route(state: State) -> dict:
    decision = ask_structured(
        Route, prompts.ROUTER, f"Topic: {state['topic']}\nFormat: {state['format']}\nAs of: {state['as_of']}"
    )
    mode = decision.mode
    if mode == "closed_book" and (state["format"] == "report" or state.get("always_research")):
        mode = "hybrid"  # reports, and runs that ask for it, are always researched
    queries = decision.queries or ([state["topic"]] if mode != "closed_book" else [])
    return {"mode": mode, "queries": queries[:8]}


def after_route(state: State) -> str:
    return "plan" if state["mode"] == "closed_book" else "search"


def _search_all(queries: list, news: bool) -> list:
    """Run the queries in parallel. Fail loudly only if every one of them failed."""
    errors = []

    def one(query: str) -> list:
        try:
            return web.search(query, news=news)
        except Exception as error:
            errors.append(error)
            return []

    with ThreadPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(one, queries))
    if errors and len(errors) == len(queries):
        raise RuntimeError(f"Web search failed. Check TAVILY_API_KEY. Details: {errors[0]}")
    return web.dedupe([source for batch in batches for source in batch])


def search(state: State) -> dict:
    if state["mode"] != "open_book":
        return {"sources": _search_all(state["queries"], news=False)}

    found = _search_all(state["queries"], news=True)
    recent = web.within(found, state["as_of"], RECENCY_DAYS["open_book"])
    if recent:
        return {"sources": recent}

    # Nothing from the last week: widen to a general search instead of stopping.
    wider = _search_all(state["queries"], news=False)
    return {"sources": wider, "mode": "hybrid"} if wider else {"sources": []}


def read(state: State) -> dict:
    sources = state.get("sources", [])
    if not sources:
        return {}
    listing = "\n".join(f"- {s.url} | {s.title} | {s.snippet[:200]}" for s in sources[:30])
    picked = ask_structured(Selection, prompts.READER, f"Topic: {state['topic']}\n\n{listing}").urls
    known = {s.url for s in sources}
    urls = [u for u in dict.fromkeys(picked) if u in known][:MAX_READ]
    urls = urls or [s.url for s in sources[:MAX_READ]]
    with ThreadPoolExecutor(max_workers=MAX_READ) as pool:
        pages = dict(zip(urls, pool.map(web.read_page, urls)))
    return {"sources": [s.model_copy(update={"content": pages.get(s.url, "")}) for s in sources]}


def plan(state: State) -> dict:
    if state["mode"] == "open_book" and not state.get("sources"):
        raise RuntimeError(
            "No sources were found for this news topic. Check that TAVILY_API_KEY is set, or try a broader topic."
        )
    outline = ask_structured(
        Plan,
        prompts.PLANNER,
        f"Topic: {state['topic']}\nFormat: {state['format']}\nMode: {state['mode']}\n"
        f"As of: {state['as_of']}\n\nSources:\n{_source_list(state)}",
    )
    for number, section in enumerate(outline.sections, 1):
        section.id = number  # keep ids unique and ordered
    return {"plan": outline}


def fan_out(state: State) -> list:
    return [Send("write", {**state, "section": section}) for section in state["plan"].sections]


def write(payload: dict) -> dict:
    section, outline = payload["section"], payload["plan"]
    text = ask(
        prompts.WRITER,
        f"Document title: {outline.title}\nAudience: {outline.audience}\nTone: {outline.tone}\n"
        f"Mode: {payload['mode']}\nAs of: {payload['as_of']}\n\n"
        f"Section title: {section.title}\nGoal: {section.goal}\nTarget words: {section.target_words}\n"
        f"Citations required: {section.requires_citations}\nCode required: {section.requires_code}\n"
        "Bullets:\n- " + "\n- ".join(section.bullets) + f"\n\nSources:\n{_source_list(payload)}",
    )
    return {"sections": [(section.id, text)]}


def assemble(state: State) -> dict:
    body = "\n\n".join(text for _, text in sorted(state["sections"], key=lambda item: item[0]))
    draft = f"# {state['plan'].title}\n\n{body}\n"
    return {"draft": citations.strip_unknown(draft, state.get("sources", [])), "revisions": 0}


def review(state: State) -> dict:
    result = ask_structured(
        Review, prompts.CRITIC, f"Draft:\n{state['draft']}\n\nSources:\n{_source_list(state)}"
    )
    result.score = max(0, min(10, result.score))
    update: dict = {"review": result, "scores": [result.score]}
    best = state.get("best_review")
    if best is None or result.score >= best.score:  # a worse revision never replaces a better draft
        update.update(best_draft=state["draft"], best_review=result)
    return update


def after_review(state: State) -> str:
    needs_work = state["best_review"].score < state["target_score"]
    return "revise" if needs_work and state["revisions"] < state["max_revisions"] else "finish"


def revise(state: State) -> dict:
    feedback = "\n".join(f"- {item}" for item in state["best_review"].improvements)
    draft = ask(
        prompts.REVISER,
        f"Draft:\n{state['best_draft']}\n\nFeedback:\n{feedback}\n\nSources:\n{_source_list(state)}",
    )
    return {
        "draft": citations.strip_unknown(draft, state.get("sources", [])),
        "revisions": state["revisions"] + 1,
    }


def finish(state: State) -> dict:
    """Add diagrams and the source list, then save the run."""
    markdown = state["best_draft"].rstrip() + "\n"
    sources = state.get("sources", [])
    run_dir = storage.new_run_dir(state["plan"].title)

    if state.get("images_enabled"):
        try:
            specs = ask_structured(ImagePlan, prompts.ILLUSTRATOR, markdown).images
            markdown = images.insert(markdown, specs, Path(run_dir))
        except Exception:
            pass  # diagrams are optional; the document is still complete

    references = citations.reference_list(markdown, sources)
    if references:
        markdown = f"{markdown}\n{references}"

    storage.save(
        run_dir,
        markdown,
        {
            "topic": state["topic"],
            "format": state["format"],
            "mode": state["mode"],
            "title": state["plan"].title,
            "plan": state["plan"].model_dump(),
            "review": state["best_review"].model_dump(),
            "scores": state["scores"],
            "sources": [s.model_dump(exclude={"content"}) for s in sources],
            "cited": len(citations.cited(markdown, sources)),
        },
    )
    return {"final": markdown, "run_dir": str(run_dir)}
