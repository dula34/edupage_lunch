"""Sensors for EduPage lunch."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import MealInfo
from .const import MEAL_AFTERNOON_SNACK, MEAL_LUNCH, MEAL_SNACK
from .coordinator import EdupageLunchConfigEntry, EdupageLunchCoordinator
from .entity import EdupageLunchEntity

PARALLEL_UPDATES = 0
MAX_STATE_LEN = 255


@dataclass(frozen=True, kw_only=True)
class EdupageMealSensorDescription(SensorEntityDescription):
    """Describes which meal a sensor shows."""

    meal_fn: Callable[[EdupageLunchCoordinator], MealInfo | None]


def _on_offset(kind: str, days: int) -> Callable[[EdupageLunchCoordinator], MealInfo | None]:
    def _fn(c: EdupageLunchCoordinator) -> MealInfo | None:
        return c.meal_for(dt_util.now().date() + timedelta(days=days), kind)

    return _fn


SENSORS: tuple[EdupageMealSensorDescription, ...] = (
    EdupageMealSensorDescription(
        key="lunch_today",
        translation_key="lunch_today",
        icon="mdi:silverware-fork-knife",
        meal_fn=_on_offset(MEAL_LUNCH, 0),
    ),
    EdupageMealSensorDescription(
        key="lunch_tomorrow",
        translation_key="lunch_tomorrow",
        icon="mdi:silverware-fork-knife",
        meal_fn=_on_offset(MEAL_LUNCH, 1),
    ),
    EdupageMealSensorDescription(
        key="lunch_next",
        translation_key="lunch_next",
        icon="mdi:food",
        meal_fn=lambda c: c.next_meal(MEAL_LUNCH),
    ),
    EdupageMealSensorDescription(
        key="snack_today",
        translation_key="snack_today",
        icon="mdi:food-apple",
        entity_registry_enabled_default=False,
        meal_fn=_on_offset(MEAL_SNACK, 0),
    ),
    EdupageMealSensorDescription(
        key="afternoon_snack_today",
        translation_key="afternoon_snack_today",
        icon="mdi:cupcake",
        entity_registry_enabled_default=False,
        meal_fn=_on_offset(MEAL_AFTERNOON_SNACK, 0),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdupageLunchConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        EdupageMealSensor(coordinator, desc) for desc in SENSORS
    ]
    entities.append(EdupageWeekMenuSensor(coordinator))
    async_add_entities(entities)


class EdupageMealSensor(EdupageLunchEntity, SensorEntity):
    """Text sensor with the meal summary; details in attributes."""

    entity_description: EdupageMealSensorDescription

    def __init__(
        self,
        coordinator: EdupageLunchCoordinator,
        description: EdupageMealSensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def _meal(self) -> MealInfo | None:
        return self.entity_description.meal_fn(self.coordinator)

    @property
    def native_value(self) -> str | None:
        meal = self._meal
        if meal is None:
            return None
        text = meal.summary()
        return text if len(text) <= MAX_STATE_LEN else text[: MAX_STATE_LEN - 1] + "…"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        meal = self._meal
        if meal is None:
            return None
        attrs = meal.as_dict()
        attrs["summary"] = meal.summary()
        return attrs


class EdupageWeekMenuSensor(EdupageLunchEntity, SensorEntity):
    """Number of upcoming days with lunch; full menu in attributes (for cards)."""

    _attr_translation_key = "menu_overview"
    _attr_icon = "mdi:calendar-text"

    def __init__(self, coordinator: EdupageLunchCoordinator) -> None:
        super().__init__(coordinator, "menu_overview")

    @property
    def native_value(self) -> int | None:
        if self.coordinator.data is None:
            return None
        return sum(1 for d in self.coordinator.data.values() if MEAL_LUNCH in d.meals)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not self.coordinator.data:
            return None
        days = []
        for day in sorted(self.coordinator.data):
            day_menu = self.coordinator.data[day]
            if not day_menu.meals:
                continue
            days.append(
                {
                    "date": day.isoformat(),
                    **{
                        kind: {"summary": meal.summary(), **meal.as_dict()}
                        for kind, meal in day_menu.meals.items()
                    },
                }
            )
        return {"days": days}
