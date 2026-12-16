"""Config flow for DeepSeek: the API key, then conversation agents and AI Tasks as subentries."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_API_KEY, CONF_LLM_HASS_API, CONF_MODEL, CONF_NAME, CONF_PROMPT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TemplateSelector,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from openai import APIConnectionError, APITimeoutError, AuthenticationError, OpenAIError

from . import async_list_models, create_client
from .const import (
    CONF_MAX_TOKENS,
    CONF_REASONING_EFFORT,
    CONF_TEMPERATURE,
    DEFAULT_AI_TASK_NAME,
    DEFAULT_CONVERSATION_NAME,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    DEFAULT_TEMPERATURE,
    DOMAIN,
    KNOWN_MODELS,
    LOGGER,
    REASONING_EFFORTS,
    RECOMMENDED_AI_TASK_OPTIONS,
    RECOMMENDED_CONVERSATION_OPTIONS,
)

KEY_SCHEMA = probatio.Schema(
    {probatio.Required(probatio.Secret(CONF_API_KEY)): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}
)


async def _validate_key(hass: HomeAssistant, api_key: str) -> str | None:
    """None when DeepSeek accepts the key, else the error to show."""
    try:
        await async_list_models(create_client(hass, api_key))
    except AuthenticationError:
        return "invalid_auth"
    except APIConnectionError, APITimeoutError:
        return "cannot_connect"
    except OpenAIError:
        LOGGER.exception("DeepSeek refused to list the models")
        return "unknown"
    return None


class DeepSeekConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add DeepSeek with an API key from platform.deepseek.com."""

    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {"conversation": ConversationFlowHandler, "ai_task_data": AITaskFlowHandler}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match({CONF_API_KEY: user_input[CONF_API_KEY]})
            if not (error := await _validate_key(self.hass, user_input[CONF_API_KEY])):
                # A conversation agent and an AI Task to start with, as Home Assistant's own AI integrations do
                return self.async_create_entry(
                    title="DeepSeek",
                    data=user_input,
                    subentries=[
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
            errors["base"] = error
        return self.async_show_form(step_id="user", data_schema=KEY_SCHEMA, errors=errors)

    @callback
    def _async_save(self, entry: ConfigEntry, data: dict[str, Any]) -> ConfigFlowResult:
        """Save the new key; a loaded entry reloads itself when it changes."""
        if entry.update_listeners:
            return self.async_update_and_abort(entry, data_updates=data)
        return self.async_update_reload_and_abort(entry, data_updates=data)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """DeepSeek no longer accepts the key: ask for a new one."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (error := await _validate_key(self.hass, user_input[CONF_API_KEY])):
                return self._async_save(self._get_reauth_entry(), user_input)
            errors["base"] = error
        return self.async_show_form(step_id="reauth_confirm", data_schema=KEY_SCHEMA, errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Use another API key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (error := await _validate_key(self.hass, user_input[CONF_API_KEY])):
                return self._async_save(self._get_reconfigure_entry(), user_input)
            errors["base"] = error
        return self.async_show_form(step_id="reconfigure", data_schema=KEY_SCHEMA, errors=errors)


class _SubentryFlow(ConfigSubentryFlow):
    """Shared by the conversation and AI Task flows: model, thinking and length of the answer."""

    recommended: dict[str, Any] = {}
    default_name = ""
    conversation = False

    def __init__(self) -> None:
        self.options: dict[str, Any] = {}

    @property
    def _is_new(self) -> bool:
        return self.source == SOURCE_USER

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self.options = dict(self.recommended)
        return await self.async_step_init(user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self.options = dict(self._get_reconfigure_subentry().data)
        return await self.async_step_init(user_input)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")
        if user_input is not None:
            if not user_input.get(CONF_LLM_HASS_API):
                user_input.pop(CONF_LLM_HASS_API, None)
            if self._is_new:
                title = user_input.pop(CONF_NAME, None) or self.default_name
                return self.async_create_entry(title=title, data=user_input)
            return self.async_update_and_abort(entry, self._get_reconfigure_subentry(), data=user_input)
        return self.async_show_form(step_id="init", data_schema=self._schema(entry))

    def _schema(self, entry: ConfigEntry) -> probatio.Schema:
        models = list(entry.runtime_data.models) or list(KNOWN_MODELS)
        current = self.options.get(CONF_MODEL, DEFAULT_MODEL)
        if current not in models:
            models.insert(0, current)
        fields: dict[Any, Any] = {}
        if self._is_new:
            fields[probatio.Optional(CONF_NAME, default=self.default_name)] = str
        fields[probatio.Required(CONF_MODEL, default=current)] = SelectSelector(
            SelectSelectorConfig(options=models, mode=SelectSelectorMode.DROPDOWN, custom_value=True)
        )
        fields[
            probatio.Required(
                CONF_REASONING_EFFORT, default=self.options.get(CONF_REASONING_EFFORT, DEFAULT_REASONING_EFFORT)
            )
        ] = SelectSelector(
            SelectSelectorConfig(
                options=REASONING_EFFORTS, mode=SelectSelectorMode.DROPDOWN, translation_key=CONF_REASONING_EFFORT
            )
        )
        if self.conversation:
            apis = [SelectOptionDict(label=api.name, value=api.id) for api in llm.async_get_apis(self.hass)]
            known = {api["value"] for api in apis}
            fields[
                probatio.Optional(
                    CONF_PROMPT,
                    description={"suggested_value": self.options.get(CONF_PROMPT, llm.DEFAULT_INSTRUCTIONS_PROMPT)},
                )
            ] = TemplateSelector()
            fields[
                probatio.Optional(
                    CONF_LLM_HASS_API,
                    description={
                        "suggested_value": [a for a in self.options.get(CONF_LLM_HASS_API) or [] if a in known]
                    },
                )
            ] = SelectSelector(SelectSelectorConfig(options=apis, multiple=True))
            fields[
                probatio.Optional(CONF_TEMPERATURE, default=self.options.get(CONF_TEMPERATURE, DEFAULT_TEMPERATURE))
            ] = NumberSelector(NumberSelectorConfig(min=0, max=2, step=0.05, mode=NumberSelectorMode.SLIDER))
        fields[probatio.Optional(CONF_MAX_TOKENS, default=self.options.get(CONF_MAX_TOKENS, DEFAULT_MAX_TOKENS))] = (
            NumberSelector(NumberSelectorConfig(min=256, max=65536, step=256, mode=NumberSelectorMode.BOX))
        )
        return probatio.Schema(fields)


class ConversationFlowHandler(_SubentryFlow):
    """Add or change a DeepSeek conversation agent."""

    recommended = RECOMMENDED_CONVERSATION_OPTIONS
    default_name = DEFAULT_CONVERSATION_NAME
    conversation = True


class AITaskFlowHandler(_SubentryFlow):
    """Add or change a DeepSeek AI Task."""

    recommended = RECOMMENDED_AI_TASK_OPTIONS
    default_name = DEFAULT_AI_TASK_NAME
