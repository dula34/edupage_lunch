"""Base entity for EduPage lunch."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_CHILD_NAME, CONF_SUBDOMAIN, DOMAIN
from .coordinator import EdupageLunchCoordinator


class EdupageLunchEntity(CoordinatorEntity[EdupageLunchCoordinator]):
    """Common device info."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EdupageLunchCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        who = entry.data.get(CONF_CHILD_NAME) or entry.data[CONF_SUBDOMAIN]
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            translation_key="lunch",
            translation_placeholders={"name": who},
            manufacturer="aSc EduPage",
            model="School lunch menu",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=f"https://{entry.data[CONF_SUBDOMAIN]}.edupage.org/menu/",
        )
