"""Adding DeepSeek, a new key, and conversation agents and AI Tasks."""

from __future__ import annotations

import httpx
import openai
import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.deepseek.const import DOMAIN

from .conftest import FakeDeepSeek


def auth_error() -> openai.AuthenticationError:
    request = httpx.Request("GET", "https://api.deepseek.com/models")
    return openai.AuthenticationError("bad key", response=httpx.Response(401, request=request), body=None)


async def test_add_with_a_key(hass: HomeAssistant, deepseek: FakeDeepSeek) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "sk-new"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "DeepSeek"
    entry = result["result"]
    assert entry.data == {"api_key": "sk-new"}
    # A conversation agent and an AI Task come with it
    assert sorted(s.subentry_type for s in entry.subentries.values()) == ["ai_task_data", "conversation"]


@pytest.mark.parametrize(
    ("error", "shown"),
    [
        (auth_error(), "invalid_auth"),
        (openai.APIConnectionError(request=httpx.Request("GET", "https://api.deepseek.com")), "cannot_connect"),
        (openai.OpenAIError("odd"), "unknown"),
    ],
)
async def test_add_errors_then_recovers(
    hass: HomeAssistant, deepseek: FakeDeepSeek, error: Exception, shown: str
) -> None:
    deepseek.models_error = error
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "sk-x"})
    assert result["errors"] == {"base": shown}
    deepseek.models_error = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "sk-x"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_same_key_twice(hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek) -> None:
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "sk-test"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek, caplog: pytest.LogCaptureFixture
) -> None:
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    deepseek.models_error = auth_error()
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "sk-wrong"})
    assert result["errors"] == {"base": "invalid_auth"}
    deepseek.models_error = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "sk-fresh"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data["api_key"] == "sk-fresh"
    await hass.async_block_till_done()
    assert "has an update listener" not in caplog.text


async def test_reconfigure(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek, caplog: pytest.LogCaptureFixture
) -> None:
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "sk-other"})
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data["api_key"] == "sk-other"
    await hass.async_block_till_done()
    assert "has an update listener" not in caplog.text


async def test_add_and_change_an_ai_task(
    hass: HomeAssistant, config_entry: MockConfigEntry, deepseek: FakeDeepSeek
) -> None:
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "ai_task_data"), context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    schema_keys = [str(key) for key in result["data_schema"].schema]
    assert schema_keys[:3] == ["name", "model", "reasoning_effort"]
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "Thinking task", "model": "deepseek-v4-pro", "reasoning_effort": "high", "max_tokens": 8192},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    added = next(s for s in config_entry.subentries.values() if s.title == "Thinking task")
    assert added.data["model"] == "deepseek-v4-pro" and added.data["reasoning_effort"] == "high"

    # Reconfigure the conversation agent: no name field, the current values as defaults
    sub = next(s for s in config_entry.subentries.values() if s.subentry_type == "conversation")
    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    assert "name" not in [str(key) for key in result["data_schema"].schema]
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"model": "deepseek-flash", "reasoning_effort": "low", "max_tokens": 2048, "llm_hass_api": []},
    )
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.subentries[sub.subentry_id].data["reasoning_effort"] == "low"
    assert "llm_hass_api" not in config_entry.subentries[sub.subentry_id].data
