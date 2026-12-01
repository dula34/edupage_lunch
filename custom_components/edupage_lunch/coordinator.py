"""Data update coordinator for EduPage lunch."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import date, timedelta
from typing import TypeVar

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    CannotConnect,
    CaptchaRequired,
    ChildNotFound,
    DayMenu,
    EdupageLunchClient,
    InvalidAuth,
    MealInfo,
    TwoFactorRequired,
)
from .const import (
    CONF_CHILD_ID,
    CONF_DAYS_AHEAD,
    CONF_SCAN_INTERVAL_MIN,
    CONF_SUBDOMAIN,
    DEFAULT_DAYS_AHEAD,
    DEFAULT_SCAN_INTERVAL_MIN,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

_T = TypeVar("_T")

type EdupageLunchConfigEntry = ConfigEntry[EdupageLunchCoordinator]


class EdupageLunchCoordinator(DataUpdateCoordinator[dict[date, DayMenu]]):
    """Fetches the menu for today + N days."""

    config_entry: EdupageLunchConfigEntry

    def __init__(self, hass: HomeAssistant, entry: EdupageLunchConfigEntry) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL_MIN, DEFAULT_SCAN_INTERVAL_MIN)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.data[CONF_SUBDOMAIN]}_{entry.data.get(CONF_CHILD_ID) or 'self'}",
            update_interval=timedelta(minutes=interval),
        )
        self.client = EdupageLunchClient(
            entry.data[CONF_SUBDOMAIN],
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
            entry.data.get(CONF_CHILD_ID),
        )
        self.days_ahead: int = entry.options.get(CONF_DAYS_AHEAD, DEFAULT_DAYS_AHEAD)
        self._lock = asyncio.Lock()

    async def run_client(self, func: Callable[..., _T], *args) -> _T:
        """Run a blocking client call serialized in the executor."""
        async with self._lock:
            return await self.hass.async_add_executor_job(func, *args)

    async def _async_update_data(self) -> dict[date, DayMenu]:
        today = dt_util.now().date()
        try:
            return await self.run_client(self.client.fetch_days, today, self.days_ahead)
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ChildNotFound as err:
            raise ConfigEntryError(
                "Configured child is not accessible from this account; remove and re-add the integration"
            ) from err
        except TwoFactorRequired as err:
            raise ConfigEntryAuthFailed("2FA is not supported") from err
        except CaptchaRequired as err:
            raise UpdateFailed(
                "EduPage requires a captcha; log in once via browser and wait"
            ) from err
        except CannotConnect as err:
            raise UpdateFailed(str(err)) from err

    # ---- helpers for entities -------------------------------------------------

    def meal_for(self, day: date, kind: str) -> MealInfo | None:
        if not self.data:
            return None
        menu = self.data.get(day)
        return menu.meals.get(kind) if menu else None

    def next_meal(self, kind: str, *, include_today: bool = True) -> MealInfo | None:
        """First upcoming day that has the given meal."""
        if not self.data:
            return None
        today = dt_util.now().date()
        for day in sorted(self.data):
            if day < today or (day == today and not include_today):
                continue
            meal = self.data[day].meals.get(kind)
            if meal is not None:
                return meal
        return None

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        await self.hass.async_add_executor_job(self.client.close)
