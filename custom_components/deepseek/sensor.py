"""The account balance, to see when it needs topping up."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DeepSeekBalanceCoordinator

if TYPE_CHECKING:
    from . import DeepSeekConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: DeepSeekConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([DeepSeekBalanceSensor(config_entry.runtime_data.balance)])


class DeepSeekBalanceSensor(CoordinatorEntity[DeepSeekBalanceCoordinator], SensorEntity):
    """What is left on the account, in its currency."""

    _attr_has_entity_name = True
    _attr_translation_key = "balance"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: DeepSeekBalanceCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_balance"
        self._attr_device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="DeepSeek account",
            manufacturer="DeepSeek",
            entry_type=dr.DeviceEntryType.SERVICE,
            configuration_url="https://platform.deepseek.com/usage",
        )

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.total if self.coordinator.data else None

    @property
    def native_unit_of_measurement(self) -> str | None:
        return self.coordinator.data.currency if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if data is None:
            return None
        return {"granted": data.granted, "topped_up": data.topped_up, "can_be_used": data.available}
