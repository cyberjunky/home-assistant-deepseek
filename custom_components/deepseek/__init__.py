"""The DeepSeek integration: DeepSeek's models as a conversation agent and an AI Task in Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.httpx_client import get_async_client
from openai import APIConnectionError, APITimeoutError, AsyncOpenAI, AuthenticationError, OpenAIError

from .const import BASE_URL, DOMAIN, KNOWN_MODELS
from .coordinator import DeepSeekBalanceCoordinator

PLATFORMS = [Platform.AI_TASK, Platform.CONVERSATION, Platform.SENSOR]


@dataclass
class DeepSeekData:
    """What the platforms share: the API client, the models the key can use, the balance."""

    client: AsyncOpenAI
    balance: DeepSeekBalanceCoordinator
    models: list[str] = field(default_factory=list)


type DeepSeekConfigEntry = ConfigEntry[DeepSeekData]


def create_client(hass: HomeAssistant, api_key: str) -> AsyncOpenAI:
    """An OpenAI-compatible client for DeepSeek's API, on Home Assistant's shared HTTP client.

    The client retries a rate limit (429), an overloaded server (503) and other server errors twice,
    with backoff, before giving up.
    """
    return AsyncOpenAI(base_url=BASE_URL, api_key=api_key, http_client=get_async_client(hass), max_retries=2)


async def async_list_models(client: AsyncOpenAI) -> list[str]:
    """The model ids the key can use. Raises the client's errors."""
    models = [model.id async for model in client.with_options(timeout=15.0).models.list()]
    return sorted(models, key=lambda m: (m not in KNOWN_MODELS, KNOWN_MODELS.index(m) if m in KNOWN_MODELS else 0, m))


async def async_setup_entry(hass: HomeAssistant, entry: DeepSeekConfigEntry) -> bool:
    """Set up DeepSeek from a config entry."""
    client = create_client(hass, entry.data[CONF_API_KEY])
    try:
        models = await async_list_models(client)
    except AuthenticationError as err:
        raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="invalid_auth") from err
    except (APIConnectionError, APITimeoutError) as err:
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="cannot_connect") from err
    except OpenAIError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="api_error", translation_placeholders={"error": str(err)}
        ) from err

    balance = DeepSeekBalanceCoordinator(hass, entry, client)
    await balance.async_config_entry_first_refresh()
    entry.runtime_data = DeepSeekData(client=client, balance=balance, models=models)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: DeepSeekConfigEntry) -> None:
    """Reload when a conversation agent or AI Task is added, changed or removed."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: DeepSeekConfigEntry) -> bool:
    """Unload DeepSeek."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
