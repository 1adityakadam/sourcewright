"""The agents. Each function reads the state and returns the fields it changes."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from langgraph.types import Send

from . import citations, config, formatting, length, llm, memory, prompts, retrieval, storage, timing, web
from .llm import ask, ask_structured
from .models import RECENCY_DAYS, Plan, Review, Route, Selection, State

MAX_READ = 4
MAX_SOURCES = 20
WRITER_SNIPPETS = 6  # search extracts a writer gets, on top of the pages that were read
PAGE_CHARS = 2500        # of a page that the planner sees, and a writer when the page is short
EVIDENCE_CHARS = 4000    # of a long page that the Critic and Reviser see: the passages the writers used
PASSAGES_PER_PAGE = 3


def _evidence(sources: list) -> list:
    """The sources the agents may see: pages that were read come first."""
    return sorted(sources, key=lambda s: not s.content)[:MAX_SOURCES]


def writer_sources(sources: list, section, index=None) -> list:
    """What one writer needs: every page that was read, plus the search extracts closest to its section.

    Hybrid search with reranking decides what is closest. A page too long to send whole is cut down to its
    best passages. It picks from the same sources the Critic sees, so a writer can never cite something the
    Critic cannot check.
    """
    evidence = _evidence(sources)
    index = index or retrieval.Index(evidence)
    query = " ".join([section.title, section.goal, *section.bullets])
    order, best = {}, {}
    for passage in index.search(query, limit=retrieval.CANDIDATES):
        order.setdefault(passage.url, len(order))
        best.setdefault(passage.url, []).append(passage.text)

    read = [_cut_to(s, best.get(s.url, [])[:PASSAGES_PER_PAGE]) for s in evidence if s.content]
    extracts = sorted((s for s in evidence if not s.content),  # a stable sort: ties keep search order
                      key=lambda s: order.get(s.url, len(order)))
    return read + extracts[:WRITER_SNIPPETS if read else 2 * WRITER_SNIPPETS]


def _cut_to(source, found: list):
    """The source with only these passages, if the whole page would not fit."""
    if len(source.content) <= PAGE_CHARS or not found:
        return source
    return source.model_copy(update={"content": "\n[more]\n".join(found)})


def _checked(state: dict) -> list:
    """The sources as the Critic and Reviser see them: long pages show what the writers were given."""
    seen: dict = {}
    for url, text in state.get("evidence", []):
        seen.setdefault(url, {})[text] = None  # a dict keeps the order and drops repeats
    return [_cut_to(s, list(seen.get(s.url, {}))) for s in state.get("sources", [])]


def _source_list(sources: list, chars: int = PAGE_CHARS) -> str:
    """Compact view of the evidence, with more text for pages that were read."""
    return "\n\n".join(
        f"- {s.title} | {s.url} | {s.published_at or 'date unknown'}\n{s.content[:chars] or s.snippet}"
        for s in _evidence(sources)
    ) or "No sources. Write from general knowledge and add no links."


def _asked(state: dict, instruction: str) -> str:
    """The asked length as a line for a prompt, or nothing when no length was asked for."""
    words = state.get("words")
    return f"\n\n{instruction.format(words=words)}" if words else ""


def route(state: State) -> dict:
    decision = ask_structured(
        Route, prompts.ROUTER,
        f"{memory.describe(state.get('history', []))}"
        f"Topic: {state['topic']}\nFormat: {state['format']}\nAs of: {state['as_of']}"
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
    sources = [s.model_copy(update={"content": pages.get(s.url, "")}) for s in sources]
    return {"sources": sources, "index": retrieval.Index(_evidence(sources))}


def plan(state: State) -> dict:
    if state["mode"] == "open_book" and not state.get("sources"):
        raise RuntimeError(
            "No sources were found for this news topic. Check that TAVILY_API_KEY is set, or try a broader topic."
        )
    outline = ask_structured(
        Plan,
        prompts.PLANNER,
        f"{memory.describe(state.get('history', []))}"
        f"Topic: {state['topic']}\nFormat: {state['format']}\nMode: {state['mode']}\n"
        f"As of: {state['as_of']}\n\nSources:\n{_source_list(state.get('sources', []))}"
        + _asked(state, f"The reader asked for about {{words}} words in total. Plan exactly "
                        f"{length.sections_for(state.get('words') or 0)} section(s) with short bullets. This "
                        "replaces the section counts and word targets given before."),
    )
    if not outline.sections:
        raise RuntimeError("The planner returned no sections. Please try again.")
    words = state.get("words")
    limit = length.sections_for(words) if words else config.MAX_SECTIONS
    if len(outline.sections) > limit:  # keep the ending, which is usually the conclusion
        outline.sections = (outline.sections[:limit - 1] + outline.sections[-1:]) if limit > 1 else outline.sections[:1]
    for number, section in enumerate(outline.sections, 1):
        section.id = number  # keep ids unique and ordered
        share = words // len(outline.sections) if words else section.target_words
        section.target_words = min(share, config.MAX_SECTION_WORDS)
    return {"plan": outline}


def fan_out(state: State) -> list:
    return [Send("write", {**state, "section": section}) for section in state["plan"].sections]


def write(payload: dict) -> dict:
    section, outline = payload["section"], payload["plan"]
    sources = payload.get("sources", [])
    chosen = writer_sources(sources, section, payload.get("index")) if sources else []
    llm.part.set(section.id)  # tells a token stream which section the words belong to
    text = ask(
        prompts.WRITER,
        f"Document title: {outline.title}\nAudience: {outline.audience}\nTone: {outline.tone}\n"
        f"Mode: {payload['mode']}\nAs of: {payload['as_of']}\n\n"
        f"Section title: {section.title}\nGoal: {section.goal}\nTarget words: {section.target_words}\n"
        f"Citations required: {section.requires_citations}\nCode required: {section.requires_code}\n"
        "Bullets:\n- " + "\n- ".join(section.bullets)
        + f"\n\nSources:\n{_source_list(chosen, EVIDENCE_CHARS)}"
        + _asked(payload, f"Hard limit: the reader asked for a short piece. Write at most {section.target_words} "
                          "words under the heading. Keeping to the limit matters more than covering every bullet."),
    )
    return {"sections": [(section.id, text)], "evidence": [(s.url, s.content) for s in chosen if s.content]}


def assemble(state: State) -> dict:
    body = "\n\n".join(text for _, text in sorted(state["sections"], key=lambda item: item[0]))
    draft = f"# {state['plan'].title}\n\n{body}\n"
    return {"draft": formatting.clean(citations.strip_unknown(draft, state.get("sources", []))), "revisions": 0}


def review(state: State) -> dict:
    result = ask_structured(
        Review, prompts.CRITIC,
        f"Draft:\n{state['draft']}\n\nSources:\n{_source_list(_checked(state), EVIDENCE_CHARS)}"
        + _asked(state, f"The reader asked for about {{words}} words and the draft has "
                        f"{length.body_words(state['draft'])}. Judge depth against that length and never ask for "
                        "more material than fits in it.")
    )
    result.score = max(0, min(10, result.score))
    update: dict = {"review": result, "scores": [result.score]}
    best = state.get("best_review")
    fits, best_fits = not length.too_long(state["draft"], state.get("words")), state.get("best_fits", True)
    # a worse revision never replaces a better draft; keeping to the asked length comes before the score
    if best is None or (fits, result.score) >= (best_fits, best.score):
        update.update(best_draft=state["draft"], best_review=result, best_fits=fits)
        best, best_fits = result, fits
    update["needs_work"] = best.score < state.get("target_score", 0) or not best_fits
    return update


def after_review(state: State) -> str:
    allowed = min(state["max_revisions"], config.MAX_REVISIONS)
    return "revise" if state["needs_work"] and state["revisions"] < allowed else "finish"


def revise(state: State) -> dict:
    feedback = "\n".join(f"- {item}" for item in state["best_review"].improvements)
    if not state.get("best_fits", True):
        feedback = (f"- The draft is {length.body_words(state['best_draft'])} words. Cut it to about "
                    f"{state['words']} words. This comes before all other feedback.\n{feedback}")
    llm.part.set("revision")
    draft = ask(
        prompts.REVISER,
        f"Draft:\n{state['best_draft']}\n\nFeedback:\n{feedback}\n\n"
        f"Sources:\n{_source_list(_checked(state), EVIDENCE_CHARS)}"
        + _asked(state, "Keep the whole document to about {words} words."),
    )
    return {
        "draft": formatting.clean(citations.strip_unknown(draft, state.get("sources", []))),
        "revisions": state["revisions"] + 1,
    }


def finish(state: State) -> dict:
    """Add the source list, then save the run."""
    markdown = state["best_draft"].rstrip() + "\n"
    sources = state.get("sources", [])
    if state.get("index") is not None:
        state["index"].drop()  # the passages were only needed while writing
    if citations.research_failed(state["mode"], sources):
        markdown = citations.add_notice(markdown)
    run_dir = storage.new_run_dir(state["plan"].title, state.get("owner", ""))

    references = citations.reference_list(markdown, sources)
    if references:
        markdown = formatting.clean(f"{markdown}\n{references}")

    storage.save(
        run_dir,
        markdown,
        {
            "topic": state["topic"],
            "format": state["format"],
            "mode": state["mode"],
            "target_score": state["target_score"],
            "title": state["plan"].title,
            "plan": state["plan"].model_dump(),
            "review": state["best_review"].model_dump(),
            "scores": state["scores"],
            "sources": [s.model_dump(exclude={"content"}) for s in sources],
            "cited": len(citations.cited(markdown, sources)),
            "timings": timing.by_stage(state.get("timings", [])),
        },
    )
    return {"final": markdown, "run_dir": str(run_dir)}
