"""Constants for the EduPage lunch integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "edupage_lunch"

CONF_SUBDOMAIN: Final = "subdomain"
CONF_CHILD_ID: Final = "child_id"
CONF_CHILD_NAME: Final = "child_name"
CONF_DAYS_AHEAD: Final = "days_ahead"
CONF_SCAN_INTERVAL_MIN: Final = "scan_interval_minutes"

DEFAULT_DAYS_AHEAD: Final = 7
DEFAULT_SCAN_INTERVAL_MIN: Final = 60
MIN_DAYS_AHEAD: Final = 1
MAX_DAYS_AHEAD: Final = 21
MIN_SCAN_INTERVAL_MIN: Final = 15
MAX_SCAN_INTERVAL_MIN: Final = 1440

# Re-login proactively after this many seconds to avoid stale sessions.
SESSION_MAX_AGE_S: Final = 6 * 3600
REQUEST_TIMEOUT_S: Final = 20

MEAL_SNACK: Final = "snack"
MEAL_LUNCH: Final = "lunch"
MEAL_AFTERNOON_SNACK: Final = "afternoon_snack"
MEAL_KINDS: Final = (MEAL_SNACK, MEAL_LUNCH, MEAL_AFTERNOON_SNACK)

MEAL_LABELS_SK: Final = {
    MEAL_SNACK: "Desiata",
    MEAL_LUNCH: "Obed",
    MEAL_AFTERNOON_SNACK: "Olovrant",
}

SERVICE_ORDER_MEAL: Final = "order_meal"
SERVICE_SIGN_OFF_MEAL: Final = "sign_off_meal"
SERVICE_REFRESH: Final = "refresh"

ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_DATE: Final = "date"
ATTR_MEAL: Final = "meal"
ATTR_MENU: Final = "menu"

# Sign-off code used by EduPage ("AX" = odhlásený).
SIGNED_OFF_CODES: Final = {"AX", "X"}
