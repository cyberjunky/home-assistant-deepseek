"""A fake DeepSeek: the OpenAI client the integration makes, answering from a script.

Each call to chat.completions.create takes the next scripted answer (a list of stream chunks, or an
exception) and records the request, so tests can check what was sent.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Generator
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from openai.types.chat import ChatCompletionChunk
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.deepseek.const import (
    DEFAULT_AI_TASK_NAME,
    DEFAULT_CONVERSATION_NAME,
    DOMAIN,
    RECOMMENDED_AI_TASK_OPTIONS,
    RECOMMENDED_CONVERSATION_OPTIONS,
)

API_KEY = "sk-test"
BALANCE = {
    "is_available": True,
    "balance_infos": [
        {"currency": "USD", "total_balance": "12.50", "granted_balance": "0.00", "topped_up_balance": "12.50"}
    ],
}


@pytest.fixture(autouse=True)
async def auto_enable_custom_integrations(hass: HomeAssistant, enable_custom_integrations: None) -> None:
    """Load the integration from custom_components, with Home Assistant's core set up as conversation needs."""
    assert await async_setup_component(hass, "homeassistant", {})


def chunk(
    content: str | None = None,
    reasoning: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    finish: str | None = None,
    usage: dict[str, int] | None = None,
    role: str | None = None,
) -> ChatCompletionChunk:
    delta: dict[str, Any] = {}
    if role:
        delta["role"] = role
    if content is not None:
        delta["content"] = content
    if reasoning is not None:
        delta["reasoning_content"] = reasoning
    if tool_calls is not None:
        delta["tool_calls"] = tool_calls
    data: dict[str, Any] = {
        "id": "c1",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "deepseek-flash",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    if usage:
        data["usage"] = {"total_tokens": sum(usage.values()), **usage}
    return ChatCompletionChunk.model_validate(data)


def text_answer(text: str, reasoning: str | None = None) -> list[ChatCompletionChunk]:
    """A streamed answer: optional thinking, the text in two parts, then the end with usage."""
    parts = [chunk(role="assistant", reasoning=reasoning)] if reasoning else [chunk(role="assistant")]
    half = len(text) // 2
    parts += [
        chunk(content=text[:half]),
        chunk(content=text[half:]),
        chunk(finish="stop", usage={"prompt_tokens": 100, "completion_tokens": 20}),
    ]
    return parts


def tool_answer(name: str, arguments: str, reasoning: str | None = None) -> list[ChatCompletionChunk]:
    parts = [chunk(role="assistant", reasoning=reasoning)] if reasoning else [chunk(role="assistant")]
    parts += [
        chunk(
            tool_calls=[{"index": 0, "id": "call_1", "type": "function", "function": {"name": name, "arguments": ""}}]
        ),
        chunk(tool_calls=[{"index": 0, "function": {"arguments": arguments}}]),
        chunk(finish="tool_calls"),
    ]
    return parts


class _Stream:
    def __init__(self, chunks: list[ChatCompletionChunk]) -> None:
        self._chunks = chunks

    def __aiter__(self) -> AsyncIterator[ChatCompletionChunk]:
        async def gen() -> AsyncIterator[ChatCompletionChunk]:
            for item in self._chunks:
                yield item

        return gen()


class _Model:
    def __init__(self, model_id: str) -> None:
        self.id = model_id


class FakeDeepSeek:
    """Stands in for AsyncOpenAI."""

    def __init__(self) -> None:
        self.answers: list[list[ChatCompletionChunk] | Exception] = []
        self.requests: list[dict[str, Any]] = []
        self.models_error: Exception | None = None
        self.balance: Any = BALANCE
        self.balance_error: Exception | None = None
        self.models = self
        self.chat = self
        self.completions = self

    def with_options(self, **kwargs: Any) -> FakeDeepSeek:
        return self

    def list(self) -> AsyncIterator[_Model]:
        async def gen() -> AsyncIterator[_Model]:
            if self.models_error:
                raise self.models_error
            for model_id in ("deepseek-v4-pro", "deepseek-flash"):
                yield _Model(model_id)

        return gen()

    async def get(self, path: str, cast_to: Any = None) -> Any:
        assert path == "/user/balance"
        if self.balance_error:
            raise self.balance_error
        return self.balance

    async def create(self, **kwargs: Any) -> _Stream:
        # The messages list is changed after the call; keep what was sent
        self.requests.append({**kwargs, "messages": [dict(m) for m in kwargs["messages"]]})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return _Stream(answer)


@pytest.fixture
def deepseek() -> Generator[FakeDeepSeek]:
    fake = FakeDeepSeek()
    with patch("custom_components.deepseek.AsyncOpenAI", return_value=fake):
        yield fake


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="DeepSeek",
        data={"api_key": API_KEY},
        subentries_data=[
            {
                "subentry_type": "conversation",
                "data": RECOMMENDED_CONVERSATION_OPTIONS,
                "title": DEFAULT_CONVERSATION_NAME,
                "unique_id": None,
            },
            {
                "subentry_type": "ai_task_data",
                "data": RECOMMENDED_AI_TASK_OPTIONS,
                "title": DEFAULT_AI_TASK_NAME,
                "unique_id": None,
            },
        ],
    )
