"""Hybrid retrieval over the pages one run collected: keyword and vector search, then a cross-encoder rerank.

With Supabase configured the passages go into Postgres and pgvector does the vector search (sql/retrieval.sql).
Without it, or if it cannot be reached, the same two searches run in memory. Without an embedding key only the
keyword search runs, and without the reranking model the fused order is used. Retrieval never stops a run.
"""
from __future__ import annotations

import logging
import math
import os
import re
import uuid
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Optional

from langsmith import traceable

from . import config

log = logging.getLogger(__name__)

CHUNK_CHARS = 900      # about two paragraphs, small enough for the reranking model to read whole
OVERLAP_CHARS = 150
CANDIDATES = 20        # how many fused passages the cross-encoder reads
TABLE = "sourcewright_chunks"
SEARCH = "sourcewright_hybrid_search"
_WORD = re.compile(r"[a-z0-9]+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_STOP = {"the", "and", "for", "with", "how", "what", "why", "are", "its", "that", "this", "from", "can", "when"}


@dataclass(frozen=True)
class Passage:
    position: int
    url: str
    title: str
    text: str


# ---------------------------------------------------------------- cutting pages into passages
def chunk(text: str) -> List[str]:
    """Whole sentences up to CHUNK_CHARS. Each passage repeats the last sentence or so of the one before."""
    sentences = []
    for sentence in _SENTENCE.split(" ".join(text.split())):
        while len(sentence) > CHUNK_CHARS:  # text with no sentence breaks, such as a table
            cut = sentence.rfind(" ", 0, CHUNK_CHARS)
            cut = cut if cut > 0 else CHUNK_CHARS
            sentences.append(sentence[:cut])
            sentence = sentence[cut:].strip()
        if sentence:
            sentences.append(sentence)

    chunks, current, size = [], [], 0
    for sentence in sentences:
        if current and size + len(sentence) > CHUNK_CHARS:
            chunks.append(" ".join(current))
            carried, kept = [], 0
            for previous in reversed(current):
                if kept + len(previous) > OVERLAP_CHARS:
                    break
                carried.insert(0, previous)
                kept += len(previous) + 1
            current, size = carried, kept
        current.append(sentence)
        size += len(sentence) + 1
    if current:
        chunks.append(" ".join(current))
    return chunks


def passages(sources: list) -> List[Passage]:
    found = []
    for source in sources:
        for text in chunk(source.content or source.snippet):
            found.append(Passage(len(found), source.url, source.title, text))
    return found


# ---------------------------------------------------------------- the two searches
def _words(text: str) -> List[str]:
    return [w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _STOP]


def bm25(query: str, documents: List[str], k1: float = 1.5, b: float = 0.75) -> List[int]:
    """Positions of the documents that share a word with the query, best first."""
    tokens = [_words(d) for d in documents]
    average = sum(map(len, tokens)) / len(tokens) if tokens else 0
    containing = Counter(word for doc in tokens for word in set(doc))
    scores = []
    for position, doc in enumerate(tokens):
        counts, score = Counter(doc), 0.0
        for word in set(_words(query)):
            if not counts[word]:
                continue
            rarity = math.log(1 + (len(tokens) - containing[word] + 0.5) / (containing[word] + 0.5))
            score += rarity * counts[word] * (k1 + 1) / (counts[word] + k1 * (1 - b + b * len(doc) / average))
        if score:
            scores.append((-score, position))
    return [position for _, position in sorted(scores)]


def cosine_order(query: list, vectors: List[list]) -> List[int]:
    def similarity(vector):
        norm = math.sqrt(sum(x * x for x in query)) * math.sqrt(sum(x * x for x in vector))
        return sum(x * y for x, y in zip(query, vector)) / norm if norm else 0.0

    return sorted(range(len(vectors)), key=lambda i: -similarity(vectors[i]))


def fuse(*rankings: List[int], k: int = 60) -> List[int]:
    """Reciprocal rank fusion: a passage that both searches like comes first."""
    scores: dict = {}
    for ranking in rankings:
        for rank, position in enumerate(ranking):
            scores[position] = scores.get(position, 0.0) + 1 / (k + rank + 1)
    return sorted(scores, key=lambda position: (-scores[position], position))


# ---------------------------------------------------------------- embeddings and reranking
def embed(texts: List[str]) -> Optional[list]:
    """One vector per text, or None when there is no key or the service fails."""
    if not os.getenv("OPENAI_API_KEY"):
        return None
    try:
        from langchain_openai import OpenAIEmbeddings

        model = OpenAIEmbeddings(model=config.embedding_model(), timeout=config.model_timeout(),
                                 max_retries=config.model_retries())
        return model.embed_documents(texts)
    except Exception as error:
        log.warning("embeddings unavailable (%s), using keyword search only", type(error).__name__)
        return None


@lru_cache(maxsize=2)
def ranker(name: str):
    from flashrank import Ranker

    return Ranker(model_name=name, cache_dir=config.rerank_cache())


def rerank(query: str, found: List[Passage]) -> List[Passage]:
    """The cross-encoder reads the query and each passage together and sorts them again."""
    name = config.rerank_model()
    if not found or name == "off":
        return found
    try:
        from flashrank import RerankRequest

        request = RerankRequest(query=query, passages=[{"id": i, "text": p.text} for i, p in enumerate(found)])
        return [found[row["id"]] for row in ranker(name).rerank(request)]
    except Exception as error:
        log.warning("reranker unavailable (%s), keeping the search order", type(error).__name__)
        return found


# ---------------------------------------------------------------- the database
def _database():
    if not (os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_KEY")):
        return None
    from supabase import create_client

    return create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])


class Index:
    """The passages of one run. search() is safe to call from several writers at once."""

    def __init__(self, sources: list) -> None:
        self.passages = passages(sources)
        self.vectors = embed([p.text for p in self.passages]) if self.passages else None
        self.run_id, self.db = str(uuid.uuid4()), None
        if self.vectors:
            self._store()

    def _store(self) -> None:
        try:
            db = _database()
            if db is None:
                return
            db.table(TABLE).insert([
                {"run_id": self.run_id, "position": p.position, "url": p.url, "content": p.text, "embedding": v}
                for p, v in zip(self.passages, self.vectors)
            ]).execute()
            self.db = db
        except Exception as error:
            log.warning("vector store unavailable (%s), searching in memory", type(error).__name__)

    def _candidates(self, query: str) -> List[int]:
        vector = None
        if self.vectors:
            embedded = embed([query])
            vector = embedded[0] if embedded else None
        if self.db is not None and vector is not None:
            try:
                rows = self.db.rpc(SEARCH, {"p_run": self.run_id, "p_query": query, "p_embedding": vector,
                                            "p_limit": CANDIDATES}).execute().data
                return [row["position"] for row in rows]
            except Exception as error:
                log.warning("vector search failed (%s), searching in memory", type(error).__name__)
        rankings = [bm25(query, [p.text for p in self.passages])]
        if vector is not None:
            rankings.append(cosine_order(vector, self.vectors))
        return fuse(*rankings)[:CANDIDATES]

    @traceable(run_type="retriever", name="hybrid_search", process_inputs=lambda i: {"query": i.get("query")},
               process_outputs=lambda found: {"urls": [p.url for p in found]})
    def search(self, query: str, limit: int = 8) -> List[Passage]:
        found = [self.passages[i] for i in self._candidates(query) if 0 <= i < len(self.passages)]
        return rerank(query, found)[:limit]

    def drop(self) -> None:
        """Delete this run's rows. The SQL also clears anything older than a day."""
        if self.db is None:
            return
        try:
            self.db.table(TABLE).delete().eq("run_id", self.run_id).execute()
        except Exception as error:
            log.warning("could not clear passages (%s)", type(error).__name__)
        self.db = None
