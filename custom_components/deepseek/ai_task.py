"""AI Task for DeepSeek: data, free text or structured, for automations and apps."""

from __future__ import annotations

from json import JSONDecodeError
from typing import TYPE_CHECKING

import probatio
from homeassistant.components import ai_task, conversation
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.json import json_loads

from .const import DOMAIN, LOGGER
from .entity import DeepSeekEntity, structure_schema

if TYPE_CHECKING:
    from . import DeepSeekConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: DeepSeekConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one AI Task entity per AI Task subentry."""
    for subentry in config_entry.subentries.values():
        if subentry.subentry_type == "ai_task_data":
            async_add_entities([DeepSeekAITaskEntity(config_entry, subentry)], config_subentry_id=subentry.subentry_id)


class DeepSeekAITaskEntity(ai_task.AITaskEntity, DeepSeekEntity):
    """Generates data with DeepSeek."""

    _attr_supported_features = ai_task.AITaskEntityFeature.GENERATE_DATA

    async def _async_generate_data(
        self, task: ai_task.GenDataTask, chat_log: conversation.ChatLog
    ) -> ai_task.GenDataTaskResult:
        """Answer the task; structured answers are checked against the structure, with one retry."""
        schema = structure_schema(task.structure, chat_log.llm_api) if task.structure else None
        await self._async_handle_chat_log(chat_log, schema)
        for attempt in range(2):
            last = chat_log.content[-1]
            if not isinstance(last, conversation.AssistantContent):
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="empty_response")
            text = last.content or ""
            if task.structure is None:
                return ai_task.GenDataTaskResult(conversation_id=chat_log.conversation_id, data=text)
            try:
                # DeepSeek's JSON mode can answer blank; that fails here like broken JSON does
                data = task.structure(json_loads(text))
            except (JSONDecodeError, probatio.Invalid) as err:
                if attempt:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="invalid_structure",
                        translation_placeholders={"error": str(err) or "no JSON in the answer"},
                    ) from err
                LOGGER.debug("Answer did not fit the structure (%s); asking again", err)
                chat_log.async_add_user_content(
                    conversation.UserContent(
                        content=f"That answer did not fit the JSON schema ({err or 'it was empty'}). "
                        "Reply with the corrected JSON object only."
                    )
                )
                await self._async_handle_chat_log(chat_log, schema)
                continue
            return ai_task.GenDataTaskResult(conversation_id=chat_log.conversation_id, data=data)
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="empty_response")  # pragma: no cover
