"""Config flow for EduPage lunch."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    AccountInfo,
    CannotConnect,
    CaptchaRequired,
    EdupageLunchClient,
    InvalidAuth,
    TwoFactorRequired,
)
from .const import (
    CONF_CHILD_ID,
    CONF_CHILD_NAME,
    CONF_DAYS_AHEAD,
    CONF_SCAN_INTERVAL_MIN,
    CONF_SUBDOMAIN,
    DEFAULT_DAYS_AHEAD,
    DEFAULT_SCAN_INTERVAL_MIN,
    DOMAIN,
    MAX_DAYS_AHEAD,
    MAX_SCAN_INTERVAL_MIN,
    MIN_DAYS_AHEAD,
    MIN_SCAN_INTERVAL_MIN,
)

_LOGGER = logging.getLogger(__name__)

_SUBDOMAIN_RE = re.compile(
    r"^(?:https?://)?([a-z0-9](?:[a-z0-9-]*[a-z0-9])?)(?:\.edupage\.org)?(?:/\S*)?$", re.I
)


def normalize_subdomain(value: str) -> str | None:
    """Accept 'skola', 'skola.edupage.org' or 'https://skola.edupage.org/...'."""
    match = _SUBDOMAIN_RE.match(value.strip())
    return match.group(1).lower() if match else None


def _probe(subdomain: str, username: str, password: str) -> AccountInfo:
    return EdupageLunchClient(subdomain, username, password).probe()


class EdupageLunchConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._children: dict[int, str] = {}

    async def _try_login(
        self, subdomain: str, username: str, password: str
    ) -> tuple[AccountInfo | None, str | None]:
        try:
            info = await self.hass.async_add_executor_job(
                _probe, subdomain, username, password
            )
        except InvalidAuth:
            return None, "invalid_auth"
        except TwoFactorRequired:
            return None, "two_factor"
        except CaptchaRequired:
            return None, "captcha"
        except CannotConnect:
            return None, "cannot_connect"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unexpected error during EduPage login")
            return None, "unknown"
        return info, None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            subdomain = normalize_subdomain(user_input[CONF_SUBDOMAIN])
            username = user_input[CONF_USERNAME].strip()
            if not subdomain:
                errors[CONF_SUBDOMAIN] = "invalid_subdomain"
            else:
                info, error = await self._try_login(
                    subdomain, username, user_input[CONF_PASSWORD]
                )
                if error:
                    errors["base"] = error
                else:
                    assert info is not None
                    self._data = {
                        CONF_SUBDOMAIN: subdomain,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    }
                    if info.is_parent:
                        if not info.children:
                            errors["base"] = "no_children"
                        else:
                            self._children = info.children
                            return await self.async_step_child()
                    else:
                        await self.async_set_unique_id(
                            f"{subdomain}_{username.lower()}"
                        )
                        self._abort_if_unique_id_configured()
                        return self.async_create_entry(
                            title=f"{subdomain} – {username}", data=self._data
                        )

        schema = vol.Schema(
            {
                vol.Required(CONF_SUBDOMAIN): TextSelector(),
                vol.Required(CONF_USERNAME): TextSelector(
                    TextSelectorConfig(autocomplete="username")
                ),
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(
                        type=TextSelectorType.PASSWORD, autocomplete="current-password"
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_child(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Parent account: pick which child this entry is for."""
        configured = {
            e.data.get(CONF_CHILD_ID)
            for e in self._async_current_entries(include_ignore=False)
            if e.data.get(CONF_SUBDOMAIN) == self._data[CONF_SUBDOMAIN]
            and e.data.get(CONF_USERNAME, "").lower()
            == self._data[CONF_USERNAME].lower()
        }
        available = {cid: n for cid, n in self._children.items() if cid not in configured}
        if not available:
            return self.async_abort(reason="all_children_configured")

        if user_input is not None:
            child_id = int(user_input[CONF_CHILD_ID])
            name = self._children[child_id]
            await self.async_set_unique_id(
                f"{self._data[CONF_SUBDOMAIN]}_{self._data[CONF_USERNAME].lower()}_{child_id}"
            )
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=name,
                data={**self._data, CONF_CHILD_ID: child_id, CONF_CHILD_NAME: name},
            )

        return self.async_show_form(
            step_id="child",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CHILD_ID): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=str(cid), label=name)
                                for cid, name in sorted(
                                    available.items(), key=lambda x: x[1]
                                )
                            ],
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            _, error = await self._try_login(
                entry.data[CONF_SUBDOMAIN],
                entry.data[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            if error:
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    )
                }
            ),
            description_placeholders={
                "username": entry.data[CONF_USERNAME],
                "subdomain": entry.data[CONF_SUBDOMAIN],
            },
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return EdupageLunchOptionsFlow()


class EdupageLunchOptionsFlow(OptionsFlow):
    """Options: days ahead, polling interval."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_DAYS_AHEAD: int(user_input[CONF_DAYS_AHEAD]),
                    CONF_SCAN_INTERVAL_MIN: int(user_input[CONF_SCAN_INTERVAL_MIN]),
                }
            )

        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_DAYS_AHEAD,
                    default=opts.get(CONF_DAYS_AHEAD, DEFAULT_DAYS_AHEAD),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_DAYS_AHEAD,
                        max=MAX_DAYS_AHEAD,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_SCAN_INTERVAL_MIN,
                    default=opts.get(CONF_SCAN_INTERVAL_MIN, DEFAULT_SCAN_INTERVAL_MIN),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL_MIN,
                        max=MAX_SCAN_INTERVAL_MIN,
                        step=5,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
