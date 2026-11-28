"""DeepSeek in Home Assistant: setup, the AI Task, the conversation agent, the balance, errors."""

from __future__ import annotations

import json
from typing import Any

import httpx
import openai
import probatio
import pytest
from homeassistant.components import ai_task, conversation
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_LLM_HASS_API
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import intent, llm, selector
from homeassistant.helpers.json import json_dumps
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.deepseek.diagnostics import async_get_config_entry_diagnostics

from .conftest import FakeDeepSeek, text_answer, tool_answer

AI_TASK = "ai_task.deepseek_ai_task"
AGENT = "conversation.deepseek_conversation"


def status_error(code: int, cls: type[openai.APIStatusError] = openai.APIStatusError) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://api.deepseek.com/chat/completions")
    return cls(f"error {code}", response=httpx.Response(code, request=request), body=None)


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_creates_agent_task_and_balance(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    await setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(AI_TASK) is not None
    assert hass.states.get(AGENT) is not None
    balance = hass.states.get("sensor.deepseek_account_balance")
    assert balance.state == "12.5"
    assert balance.attributes["unit_of_measurement"] == "USD"
    assert balance.attributes["topped_up"] == 12.5
    assert config_entry.runtime_data.models[0] == "deepseek-flash"  # the default model listed first

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_rejected_key_asks_for_a_new_one(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    deepseek.models_error = status_error(401, openai.AuthenticationError)
    await setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_unreachable_is_retried(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    deepseek.models_error = openai.APIConnectionError(request=httpx.Request("GET", "https://api.deepseek.com/models"))
    await setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


STRUCTURE = probatio.Schema(
    {
        probatio.Required("category"): selector.selector({"select": {"options": ["Tech", "Travel", "Other"]}}),
        probatio.Required("tags"): selector.selector({"text": {"multiple": True}}),
        probatio.Optional("happens_on"): selector.selector({"date": {}}),
    }
)


async def test_ai_task_structured_data(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    await setup(hass, config_entry)
    answer = {"category": "Travel", "tags": ["lisbon", "trip"], "happens_on": "2027-02-14"}
    deepseek.answers.append(text_answer(json.dumps(answer)))
    result = await ai_task.async_generate_data(
        hass, task_name="Sort", entity_id=AI_TASK, instructions="Sort a link to a trip to Lisbon", structure=STRUCTURE
    )
    assert result.data == answer

    request = deepseek.requests[0]
    assert request["model"] == "deepseek-flash"
    assert request["response_format"] == {"type": "json_object"}
    assert request["extra_body"] == {"thinking": {"type": "disabled"}}
    assert "reasoning_effort" not in request
    assert request["stream_options"] == {"include_usage": True}
    system = request["messages"][0]
    assert system["role"] == "system"
    # DeepSeek's JSON mode wants the word json, the schema and an example in the prompt
    assert "JSON schema" in system["content"] and '"Travel"' in system["content"] and "Example" in system["content"]


async def test_ai_task_asks_again_when_the_answer_does_not_fit(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    await setup(hass, config_entry)
    deepseek.answers += [text_answer(" "), text_answer(json.dumps({"category": "Tech", "tags": ["python"]}))]
    result = await ai_task.async_generate_data(
        hass, task_name="Sort", entity_id=AI_TASK, instructions="Sort a Python link", structure=STRUCTURE
    )
    assert result.data == {"category": "Tech", "tags": ["python"]}
    assert len(deepseek.requests) == 2
    assert "did not fit" in deepseek.requests[1]["messages"][-1]["content"]


async def test_ai_task_gives_up_after_one_retry(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    await setup(hass, config_entry)
    wrong = json.dumps({"category": "Cooking", "tags": []})  # not one of the options
    deepseek.answers += [text_answer(wrong), text_answer(wrong)]
    with pytest.raises(HomeAssistantError, match="did not fit"):
        await ai_task.async_generate_data(
            hass, task_name="Sort", entity_id=AI_TASK, instructions="Sort it", structure=STRUCTURE
        )


async def test_ai_task_free_text(hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek) -> None:
    await setup(hass, config_entry)
    deepseek.answers.append(text_answer("A short summary."))
    result = await ai_task.async_generate_data(hass, task_name="Summary", entity_id=AI_TASK, instructions="Summarise")
    assert result.data == "A short summary."
    assert "response_format" not in deepseek.requests[0]


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (status_error(402), "out of credit"),
        (status_error(429, openai.RateLimitError), "too many requests"),
        (status_error(503, openai.InternalServerError), "overloaded"),
        (openai.APITimeoutError(request=httpx.Request("POST", "https://api.deepseek.com")), "can't be reached"),
    ],
)
async def test_errors_say_what_to_do(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek, error: Exception, message: str
) -> None:
    await setup(hass, config_entry)
    deepseek.answers.append(error)
    with pytest.raises(HomeAssistantError, match=message):
        await ai_task.async_generate_data(hass, task_name="x", entity_id=AI_TASK, instructions="x")


async def test_key_rejected_during_use_starts_reauth(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    await setup(hass, config_entry)
    deepseek.answers.append(status_error(401, openai.AuthenticationError))
    with pytest.raises(HomeAssistantError, match="API key"):
        await ai_task.async_generate_data(hass, task_name="x", entity_id=AI_TASK, instructions="x")
    await hass.async_block_till_done()
    assert [f["context"]["source"] for f in hass.config_entries.flow.async_progress()] == ["reauth"]


class LightTool(llm.Tool):
    name = "turn_on_light"
    description = "Turn on a light"
    parameters = probatio.Schema({probatio.Required("room"): str})

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def async_call(self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext) -> Any:
        self.calls.append(tool_input.tool_args)
        return llm.ToolResult(data={"success": True})


class FakeAPI(llm.API):
    def __init__(self, hass: HomeAssistant, tool: LightTool) -> None:
        super().__init__(hass=hass, id="test_api", name="Test API")
        self.tool = tool

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        return llm.APIInstance(self, "Use the tools.", llm_context, [self.tool])


async def test_conversation_runs_tools_and_keeps_the_thinking(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    """With thinking on and tools, DeepSeek needs the earlier reasoning back in the next request."""
    tool = LightTool()
    llm.async_register_api(hass, FakeAPI(hass, tool))
    sub = next(s for s in config_entry.subentries.values() if s.subentry_type == "conversation")
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_subentry(
        config_entry, sub, data={**sub.data, CONF_LLM_HASS_API: ["test_api"], "reasoning_effort": "high"}
    )
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    deepseek.answers += [
        tool_answer("turn_on_light", json.dumps({"room": "kitchen"}), reasoning="The user wants light."),
        text_answer("The kitchen light is on."),
    ]
    result = await conversation.async_converse(hass, "Light in the kitchen please", None, None, agent_id=AGENT)
    assert result.response.response_type is intent.IntentResponseType.ACTION_DONE
    assert result.response.speech["plain"]["speech"] == "The kitchen light is on."
    assert tool.calls == [{"room": "kitchen"}]

    first, second = deepseek.requests
    assert first["extra_body"] == {"thinking": {"type": "enabled"}}
    assert first["reasoning_effort"] == "high"
    assert "temperature" not in first  # no effect while thinking
    assert first["tools"][0]["function"]["name"] == "turn_on_light"
    assistant = next(m for m in second["messages"] if m["role"] == "assistant")
    assert assistant["reasoning_content"] == "The user wants light."
    assert assistant["tool_calls"][0]["function"]["name"] == "turn_on_light"
    tool_message = next(m for m in second["messages"] if m["role"] == "tool")
    assert tool_message["tool_call_id"] == "call_1"
    assert json.loads(tool_message["content"]) == {"data": {"success": True}, "error": False}


async def test_conversation_plain(hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek) -> None:
    await setup(hass, config_entry)
    deepseek.answers.append(text_answer("Hello Ron."))
    result = await conversation.async_converse(hass, "Hi", None, None, agent_id=AGENT)
    assert result.response.speech["plain"]["speech"] == "Hello Ron."
    assert deepseek.requests[0]["temperature"] == 1.0


async def test_balance_unreadable_marks_the_sensor_unavailable(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    deepseek.balance = {"is_available": False, "balance_infos": []}
    await setup(hass, config_entry)
    assert hass.states.get("sensor.deepseek_account_balance").state == "unavailable"


async def test_diagnostics_hide_the_key(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    await setup(hass, config_entry)
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["entry"]["api_key"] == "**REDACTED**"
    assert "sk-test" not in json_dumps(diagnostics)
    assert diagnostics["balance"]["total"] == 12.5
