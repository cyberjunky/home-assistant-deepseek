"""Diagnostics for DeepSeek: the settings and models, never the API key."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

if TYPE_CHECKING:
    from . import DeepSeekConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: DeepSeekConfigEntry) -> dict[str, Any]:
    data = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_API_KEY}),
        "subentries": [
            {"type": s.subentry_type, "title": s.title, "data": dict(s.data)} for s in entry.subentries.values()
        ],
        "models": data.models,
        "balance": asdict(data.balance.data) if data.balance.data else None,
    }
