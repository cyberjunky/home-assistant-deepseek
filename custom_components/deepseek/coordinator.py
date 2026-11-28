"""The account balance, read every quarter of an hour."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from openai import AsyncOpenAI, AuthenticationError, OpenAIError

from .const import BALANCE_INTERVAL_MINUTES, DOMAIN, LOGGER

if TYPE_CHECKING:
    from . import DeepSeekConfigEntry


@dataclass
class Balance:
    """The account's balance in one currency (DeepSeek bills in USD or CNY)."""

    currency: str
    total: float
    granted: float
    topped_up: float
    available: bool


def parse_balance(data: object) -> Balance | None:
    """Read DeepSeek's /user/balance answer. None when it holds no balance."""
    if not isinstance(data, dict):
        return None
    infos = data.get("balance_infos") or []
    if not infos or not isinstance(infos[0], dict):
        return None
    info = infos[0]
    # Prefer the currency that has money on it, when there are several
    for candidate in infos:
        if isinstance(candidate, dict) and float(candidate.get("total_balance") or 0) > 0:
            info = candidate
            break
    return Balance(
        currency=str(info.get("currency") or "USD"),
        total=float(info.get("total_balance") or 0),
        granted=float(info.get("granted_balance") or 0),
        topped_up=float(info.get("topped_up_balance") or 0),
        available=bool(data.get("is_available", True)),
    )


class DeepSeekBalanceCoordinator(DataUpdateCoordinator[Balance | None]):
    """Reads the balance of the account the key belongs to."""

    config_entry: DeepSeekConfigEntry

    def __init__(self, hass: HomeAssistant, entry: DeepSeekConfigEntry, client: AsyncOpenAI) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} balance",
            update_interval=timedelta(minutes=BALANCE_INTERVAL_MINUTES),
        )
        self.client = client

    async def _async_update_data(self) -> Balance | None:
        try:
            data = await self.client.with_options(timeout=15.0).get("/user/balance", cast_to=object)
        except AuthenticationError as err:
            raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="invalid_auth") from err
        except OpenAIError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="api_error", translation_placeholders={"error": str(err)}
            ) from err
        return parse_balance(data)
