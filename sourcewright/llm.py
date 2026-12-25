"""Thin wrappers around the chat model so every agent calls it the same way."""
from __future__ import annotations

from functools import lru_cache
from typing import Type, TypeVar

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from . import config

T = TypeVar("T", bound=BaseModel)


@lru_cache(maxsize=4)
def _model(name: str) -> ChatOpenAI:
    return ChatOpenAI(model=name)


def _messages(system: str, user: str) -> list:
    return [SystemMessage(content=system), HumanMessage(content=user)]


def ask(system: str, user: str) -> str:
    chain = _model(config.text_model()) | StrOutputParser()
    return chain.invoke(_messages(system, user)).strip()


def ask_structured(schema: Type[T], system: str, user: str) -> T:
    return _model(config.text_model()).with_structured_output(schema).invoke(_messages(system, user))
