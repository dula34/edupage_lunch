"""Calendar entity with meals."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import MealInfo
from .const import CALENDAR_TEXTS
from .coordinator import EdupageLunchConfigEntry, EdupageLunchCoordinator
from .entity import EdupageLunchEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdupageLunchConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([EdupageLunchCalendar(entry.runtime_data)])


def _event(meal: MealInfo, texts: dict[str, str]) -> CalendarEvent:
    label = texts.get(meal.kind, meal.kind)
    if meal.is_signed_off:
        label += f" ({texts['signed_off']})"
    elif meal.ordered:
        label += f" ({meal.ordered})"

    lines = []
    for item in meal.items:
        prefix = f"{item.number}: " if item.number else ""
        marker = " ✔" if item.number and item.number == meal.ordered else ""
        extra = f" [{texts['allergens']}: {item.allergens}]" if item.allergens else ""
        lines.append(f"{prefix}{item.name}{marker}{extra}")
    description = "\n".join(lines) or None

    summary = f"{label}: {meal.summary()}" if meal.summary() else label

    if meal.served_from and meal.served_to:
        tz = dt_util.get_default_time_zone()
        start = datetime.combine(meal.day, meal.served_from, tzinfo=tz)
        end = datetime.combine(meal.day, meal.served_to, tzinfo=tz)
        if end <= start:
            end = start + timedelta(minutes=30)
        return CalendarEvent(start=start, end=end, summary=summary, description=description, uid=f"{meal.day}_{meal.kind}")
    return CalendarEvent(
        start=meal.day,
        end=meal.day + timedelta(days=1),
        summary=summary,
        description=description,
        uid=f"{meal.day}_{meal.kind}",
    )


class EdupageLunchCalendar(EdupageLunchEntity, CalendarEntity):
    """All fetched meals as calendar events."""

    _attr_translation_key = "menu"

    def __init__(self, coordinator: EdupageLunchCoordinator) -> None:
        super().__init__(coordinator, "calendar")

    def _events(self) -> list[CalendarEvent]:
        if not self.coordinator.data:
            return []
        lang = (self.hass.config.language or "en").split("-")[0]
        texts = CALENDAR_TEXTS.get(lang, CALENDAR_TEXTS["en"])
        events = [
            _event(meal, texts)
            for day in sorted(self.coordinator.data)
            for meal in self.coordinator.data[day].meals.values()
        ]
        return sorted(events, key=lambda e: e.start_datetime_local)

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        for ev in self._events():
            if ev.end_datetime_local > now:
                return ev
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [
            ev
            for ev in self._events()
            if ev.end_datetime_local > start_date and ev.start_datetime_local < end_date
        ]
