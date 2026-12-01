"""EduPage jedálny lístok – Home Assistant integration."""

from __future__ import annotations

import logging
from datetime import date

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType

from .api import CannotConnect, EdupageLunchError, MealActionError
from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_DATE,
    ATTR_MEAL,
    ATTR_MENU,
    DOMAIN,
    MEAL_KINDS,
    MEAL_LUNCH,
    SERVICE_ORDER_MEAL,
    SERVICE_REFRESH,
    SERVICE_SIGN_OFF_MEAL,
)
from .coordinator import EdupageLunchConfigEntry, EdupageLunchCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.CALENDAR, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_BASE_SCHEMA = {
    vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
}
ORDER_SCHEMA = vol.Schema(
    {
        **_BASE_SCHEMA,
        vol.Required(ATTR_DATE): cv.date,
        vol.Optional(ATTR_MEAL, default=MEAL_LUNCH): vol.In(MEAL_KINDS),
        vol.Required(ATTR_MENU): vol.All(cv.string, vol.Match(r"^(?i:[A-H]|[1-8])$")),
    }
)
SIGN_OFF_SCHEMA = vol.Schema(
    {
        **_BASE_SCHEMA,
        vol.Required(ATTR_DATE): cv.date,
        vol.Optional(ATTR_MEAL, default=MEAL_LUNCH): vol.In(MEAL_KINDS),
    }
)
REFRESH_SCHEMA = vol.Schema(_BASE_SCHEMA)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services once."""

    def _coordinator(call: ServiceCall) -> EdupageLunchCoordinator:
        entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
        entries = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED
        ]
        if entry_id:
            entries = [e for e in entries if e.entry_id == entry_id]
        if not entries:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entry_not_found"
            )
        if len(entries) > 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entry_ambiguous"
            )
        return entries[0].runtime_data

    async def _run(coordinator: EdupageLunchCoordinator, func, *args) -> None:
        try:
            await coordinator.run_client(func, *args)
        except MealActionError as err:
            raise HomeAssistantError(str(err)) from err
        except (CannotConnect, EdupageLunchError) as err:
            raise HomeAssistantError(f"EduPage error: {err}") from err
        await coordinator.async_request_refresh()

    async def handle_order(call: ServiceCall) -> None:
        coordinator = _coordinator(call)
        day: date = call.data[ATTR_DATE]
        await _run(
            coordinator,
            coordinator.client.order_meal,
            day,
            call.data[ATTR_MEAL],
            str(call.data[ATTR_MENU]),
        )

    async def handle_sign_off(call: ServiceCall) -> None:
        coordinator = _coordinator(call)
        await _run(
            coordinator,
            coordinator.client.sign_off_meal,
            call.data[ATTR_DATE],
            call.data[ATTR_MEAL],
        )

    async def handle_refresh(call: ServiceCall) -> None:
        await _coordinator(call).async_request_refresh()

    hass.services.async_register(DOMAIN, SERVICE_ORDER_MEAL, handle_order, ORDER_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_SIGN_OFF_MEAL, handle_sign_off, SIGN_OFF_SCHEMA
    )
    hass.services.async_register(DOMAIN, SERVICE_REFRESH, handle_refresh, REFRESH_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EdupageLunchConfigEntry) -> bool:
    coordinator = EdupageLunchCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    @callback
    def _midnight_refresh(_now) -> None:
        # Shift "today"/"tomorrow" right after midnight and fetch the new window.
        coordinator.async_update_listeners()
        hass.async_create_task(coordinator.async_request_refresh())

    entry.async_on_unload(
        async_track_time_change(hass, _midnight_refresh, hour=0, minute=0, second=30)
    )
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_options))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload_on_options(
    hass: HomeAssistant, entry: EdupageLunchConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EdupageLunchConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
