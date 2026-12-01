"""Binary sensors: is lunch ordered (not signed off)?"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import MealInfo
from .const import MEAL_LUNCH
from .coordinator import EdupageLunchConfigEntry, EdupageLunchCoordinator
from .entity import EdupageLunchEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdupageLunchConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            EdupageLunchOrderedSensor(coordinator, 0, "lunch_ordered_today"),
            EdupageLunchOrderedSensor(coordinator, 1, "lunch_ordered_tomorrow"),
        ]
    )


class EdupageLunchOrderedSensor(EdupageLunchEntity, BinarySensorEntity):
    """On = lunch is ordered for the day; unknown = no lunch that day."""

    _attr_icon = "mdi:food-turkey"

    def __init__(
        self, coordinator: EdupageLunchCoordinator, offset: int, key: str
    ) -> None:
        super().__init__(coordinator, key)
        self._offset = offset
        self._attr_translation_key = key

    @property
    def _meal(self) -> MealInfo | None:
        day = dt_util.now().date() + timedelta(days=self._offset)
        return self.coordinator.meal_for(day, MEAL_LUNCH)

    @property
    def is_on(self) -> bool | None:
        meal = self._meal
        return None if meal is None else not meal.is_signed_off

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        meal = self._meal
        if meal is None:
            return None
        return {
            "date": meal.day.isoformat(),
            "ordered_menu": None if meal.is_signed_off else meal.ordered,
            "change_until": meal.change_until.isoformat() if meal.change_until else None,
        }
