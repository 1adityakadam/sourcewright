"""Thin wrappers around the chat model so every agent calls it the same way."""
from __future__ import annotations

from contextvars import ContextVar
from functools import lru_cache
from typing import Type, TypeVar

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from . import config
from .models import Route, Selection

T = TypeVar("T", bound=BaseModel)
_FAST_JOBS = (Route, Selection)
part: ContextVar = ContextVar("part", default=None)  # which piece of the document is being written


@lru_cache(maxsize=4)
def _model(name: str) -> ChatOpenAI:
    # Without a timeout a stalled request can hold a run, and one of the few run slots, for many minutes.
    return ChatOpenAI(model=name, timeout=config.model_timeout(), max_retries=config.model_retries(),
                      stream_usage=True)  # token counts are still reported when the text is streamed


def _messages(system: str, user: str) -> list:
    return [SystemMessage(content=system), HumanMessage(content=user)]


def ask(system: str, user: str) -> str:
    chain = _model(config.text_model()) | StrOutputParser()
    pieces = chain.stream(_messages(system, user), config={"metadata": {"part": part.get()}})
    return "".join(pieces).strip()


def ask_structured(schema: Type[T], system: str, user: str) -> T:
    name = config.fast_model() if schema in _FAST_JOBS else config.text_model()
    return _model(name).with_structured_output(schema).invoke(_messages(system, user))
