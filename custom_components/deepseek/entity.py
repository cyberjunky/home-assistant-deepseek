"""Talking to DeepSeek: the base entity shared by the conversation agent and the AI Task.

DeepSeek speaks the OpenAI Chat Completions protocol, with two differences that matter here:

- It has a JSON mode but no schema-enforced output. For structured data the schema and an example
  go into the prompt, and the answer is checked against the structure by the AI Task.
- With thinking on and tools in the request, every earlier turn's reasoning must be sent back
  (as ``reasoning_content``), or the API refuses the request. The chat log keeps it as the
  assistant's thinking content.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, AsyncIterable, Callable
from typing import TYPE_CHECKING, Any, Literal

import openai
import probatio
from homeassistant.components import conversation
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_MODEL
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import llm
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.json import json_dumps
from openai.types.chat import ChatCompletionChunk

from .const import (
    CONF_MAX_TOKENS,
    CONF_REASONING_EFFORT,
    CONF_TEMPERATURE,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    DOMAIN,
    LOGGER,
    TIMEOUT_DIRECT,
    TIMEOUT_THINKING,
)

if TYPE_CHECKING:
    from . import DeepSeekConfigEntry

MAX_TOOL_ITERATIONS = 10


def _format_tool(tool: llm.Tool, custom_serializer: Callable[[Any], Any] | None) -> dict[str, Any]:
    """A Home Assistant LLM tool as a DeepSeek function."""
    schema = probatio.to_openapi(tool.parameters, custom_serializer=custom_serializer, openapi_version="3.1.0")
    schema = {k: v for k, v in schema.items() if k not in ("oneOf", "anyOf", "allOf")}
    function: dict[str, Any] = {"name": tool.name, "parameters": schema}
    if tool.description:
        function["description"] = tool.description
    return {"type": "function", "function": function}


def structure_schema(structure: probatio.Schema, llm_api: llm.APIInstance | None) -> dict[str, Any]:
    """The JSON schema of an AI Task's structure."""
    return probatio.to_openapi(
        structure,
        custom_serializer=llm_api.custom_serializer if llm_api else llm.selector_serializer,
        openapi_version="3.1.0",
    )


def example_of(schema: dict[str, Any]) -> Any:
    """A small example value for a JSON schema, to show DeepSeek the shape it should answer in."""
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "string")
    if kind == "object" or "properties" in schema:
        return {key: example_of(value) for key, value in (schema.get("properties") or {}).items()}
    if kind == "array":
        return [example_of(schema.get("items") or {"type": "string"})]
    if kind == "integer":
        return 1
    if kind == "number":
        return 1.5
    if kind == "boolean":
        return True
    if schema.get("format") == "date":
        return "2026-01-31"
    if schema.get("format") == "date-time":
        return "2026-01-31T12:00:00"
    return "..."


def json_instructions(schema: dict[str, Any]) -> str:
    """What DeepSeek's JSON mode needs in the prompt: the word json, the schema and an example."""
    required = schema.get("required") or []
    return (
        "Answer with one JSON object and nothing else, following this JSON schema"
        + (
            f" (required keys: {', '.join(required)}; leave optional keys out when you have no value)"
            if required
            else ""
        )
        + f":\n{json.dumps(schema, ensure_ascii=False)}\n"
        + f"Example of the shape (not of the values):\n{json.dumps(example_of(schema), ensure_ascii=False)}"
    )


def _convert_content(content: conversation.Content) -> dict[str, Any] | None:
    """A chat log entry as a DeepSeek chat message."""
    if isinstance(content, conversation.ToolResultContent):
        return {
            "role": "tool",
            "tool_call_id": content.tool_call_id,
            "content": json_dumps({"data": content.result.data, "error": content.result.error}),
        }
    role: Literal["user", "assistant", "system"] = content.role
    if role == "system" and content.content:
        return {"role": "system", "content": content.content}
    if role == "user" and content.content:
        return {"role": "user", "content": content.content}
    if role == "assistant" and isinstance(content, conversation.AssistantContent):
        message: dict[str, Any] = {"role": "assistant", "content": content.content or ""}
        # With thinking and tools, DeepSeek wants every earlier turn's reasoning back
        if content.thinking_content:
            message["reasoning_content"] = content.thinking_content
        if content.tool_calls:
            message["tool_calls"] = [
                {
                    "type": "function",
                    "id": call.id,
                    "function": {"name": call.tool_name, "arguments": json_dumps(call.tool_args)},
                }
                for call in content.tool_calls
            ]
        return message
    return None


def _decode_arguments(arguments: str) -> Any:
    try:
        return json.loads(arguments) if arguments else {}
    except json.JSONDecodeError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="tool_args_parse_error",
            translation_placeholders={"error": str(err)},
        ) from err


async def transform_stream(
    chunks: AsyncIterable[ChatCompletionChunk], usage: dict[str, int]
) -> AsyncGenerator[conversation.AssistantContentDeltaDict]:
    """DeepSeek's streamed chunks as chat log deltas: reasoning, text and tool calls."""
    role_sent = False
    seen_choice = False
    tool_calls: dict[int, dict[str, str]] = {}
    async for chunk in chunks:
        if chunk.usage:
            usage.update(
                {
                    "prompt_tokens": chunk.usage.prompt_tokens,
                    "completion_tokens": chunk.usage.completion_tokens,
                    "cache_hit_tokens": (chunk.usage.model_extra or {}).get("prompt_cache_hit_tokens") or 0,
                }
            )
        if not chunk.choices:
            continue
        seen_choice = True
        choice = chunk.choices[0]
        data: conversation.AssistantContentDeltaDict = {}
        if not role_sent:
            role_sent = True
            data["role"] = "assistant"
        if reasoning := (choice.delta.model_extra or {}).get("reasoning_content"):
            data["thinking_content"] = reasoning
        if choice.delta.content:
            data["content"] = choice.delta.content
        for call in choice.delta.tool_calls or []:
            current = tool_calls.setdefault(call.index, {"id": "", "name": "", "arguments": ""})
            if call.id:
                current["id"] = call.id
            if call.function and call.function.name:
                current["name"] = call.function.name
            if call.function and call.function.arguments:
                current["arguments"] += call.function.arguments
        if choice.finish_reason == "tool_calls" and tool_calls:
            data["tool_calls"] = [
                llm.ToolInput(id=call["id"], tool_name=call["name"], tool_args=_decode_arguments(call["arguments"]))
                for _, call in sorted(tool_calls.items())
            ]
            tool_calls.clear()
        if choice.finish_reason == "length":
            LOGGER.warning("DeepSeek stopped at the maximum number of tokens; the answer may be cut off")
        if choice.finish_reason == "insufficient_system_resource":
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="overloaded")
        if data:
            yield data
    if not seen_choice:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="empty_response")


class DeepSeekEntity(Entity):
    """A conversation agent or AI Task, one per subentry, each a service device of its own."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, entry: DeepSeekConfigEntry, subentry: ConfigSubentry) -> None:
        self.entry = entry
        self.subentry = subentry
        self._attr_unique_id = subentry.subentry_id
        self._attr_device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)},
            name=subentry.title,
            manufacturer="DeepSeek",
            model=self.model,
            entry_type=dr.DeviceEntryType.SERVICE,
        )

    @property
    def model(self) -> str:
        return self.subentry.data.get(CONF_MODEL) or DEFAULT_MODEL

    def _request_args(self, chat_log: conversation.ChatLog, json_schema: dict[str, Any] | None) -> dict[str, Any]:
        options = self.subentry.data
        effort = options.get(CONF_REASONING_EFFORT, DEFAULT_REASONING_EFFORT)
        thinking = effort != "none"
        messages = [m for content in chat_log.content if (m := _convert_content(content))]
        if json_schema is not None:
            extra = json_instructions(json_schema)
            if messages and messages[0]["role"] == "system":
                messages[0] = {**messages[0], "content": f"{messages[0]['content']}\n\n{extra}"}
            else:
                messages.insert(0, {"role": "system", "content": extra})
        args: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": int(options.get(CONF_MAX_TOKENS, DEFAULT_MAX_TOKENS)),
            "stream": True,
            "stream_options": {"include_usage": True},
            "extra_body": {"thinking": {"type": "enabled" if thinking else "disabled"}},
            "timeout": TIMEOUT_THINKING if thinking else TIMEOUT_DIRECT,
        }
        if thinking:
            args["reasoning_effort"] = effort
        elif CONF_TEMPERATURE in options:
            # Temperature only does something without thinking
            args["temperature"] = float(options[CONF_TEMPERATURE])
        if json_schema is not None:
            args["response_format"] = {"type": "json_object"}
        if chat_log.llm_api:
            args["tools"] = [_format_tool(tool, chat_log.llm_api.custom_serializer) for tool in chat_log.llm_api.tools]
        return args

    async def _async_handle_chat_log(
        self, chat_log: conversation.ChatLog, json_schema: dict[str, Any] | None = None
    ) -> None:
        """Ask DeepSeek for the next answer, running Home Assistant's tools as often as it asks for them."""
        args = self._request_args(chat_log, json_schema)
        client = self.entry.runtime_data.client
        for _ in range(MAX_TOOL_ITERATIONS):
            usage: dict[str, int] = {}
            try:
                stream = await client.chat.completions.create(**args)
                added = [
                    message
                    async for content in chat_log.async_add_delta_content_stream(
                        self.entity_id, transform_stream(stream, usage)
                    )
                    if (message := _convert_content(content))
                ]
            except openai.AuthenticationError as err:
                self.entry.async_start_reauth(self.hass)
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_auth") from err
            except openai.APIStatusError as err:
                raise _status_error(err) from err
            except (openai.APIConnectionError, openai.APITimeoutError) as err:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="cannot_connect") from err
            except openai.OpenAIError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="api_error", translation_placeholders={"error": str(err)}
                ) from err
            if usage:
                LOGGER.debug(
                    "%s: %s tokens in (%s from cache), %s out",
                    self.model,
                    usage.get("prompt_tokens"),
                    usage.get("cache_hit_tokens"),
                    usage.get("completion_tokens"),
                )
            args["messages"].extend(added)
            if not chat_log.unresponded_tool_results:
                return


def _status_error(err: openai.APIStatusError) -> HomeAssistantError:
    """A refusal from DeepSeek, in words the user can act on."""
    key = {402: "insufficient_balance", 429: "rate_limited", 503: "overloaded"}.get(err.status_code)
    if key:
        return HomeAssistantError(translation_domain=DOMAIN, translation_key=key)
    return HomeAssistantError(
        translation_domain=DOMAIN, translation_key="api_error", translation_placeholders={"error": err.message}
    )
