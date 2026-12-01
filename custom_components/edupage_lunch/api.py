"""Synchronous wrapper around edupage_api for the lunch menu.

All methods here are blocking and must be called from an executor.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from typing import Any

from edupage_api import Edupage
from edupage_api.exceptions import (
    BadCredentialsException,
    CaptchaException,
    FailedToChangeMealError,
    InvalidChildException,
)
from edupage_api.lunches import Meal, Meals

from .const import (
    MEAL_AFTERNOON_SNACK,
    MEAL_KINDS,
    MEAL_LUNCH,
    MEAL_SNACK,
    REQUEST_TIMEOUT_S,
    SESSION_MAX_AGE_S,
    SIGNED_OFF_CODES,
)

_LOGGER = logging.getLogger(__name__)

MENU_LETTERS = "ABCDEFGH"


class EdupageLunchError(Exception):
    """Base error."""


class InvalidAuth(EdupageLunchError):
    """Wrong username / password / subdomain."""


class CaptchaRequired(EdupageLunchError):
    """EduPage demands a captcha – log in via browser once, then retry."""


class TwoFactorRequired(EdupageLunchError):
    """Account requires 2FA, which is not supported."""


class CannotConnect(EdupageLunchError):
    """Network / parsing failure."""


class MealActionError(EdupageLunchError):
    """Ordering or signing off a meal failed."""


class ChildNotFound(EdupageLunchError):
    """Configured child is no longer accessible from the parent account."""


# Informational rows that EduPage renders as menu items.
_NOTE_RE = re.compile(r"^\s*(krajina\s+p[oô]vodu|country\s+of\s+origin)", re.I)


@dataclass(frozen=True, slots=True)
class AccountInfo:
    """Result of probing an account during config flow."""

    is_parent: bool
    children: dict[int, str]


@dataclass(frozen=True, slots=True)
class MenuItem:
    """One row of a meal (soup, menu A, menu B, ...)."""

    name: str
    number: str | None
    allergens: str | None
    weight: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "menu": self.number,
            "allergens": self.allergens,
            "weight": self.weight,
        }


@dataclass(frozen=True, slots=True)
class MealInfo:
    """Parsed meal (snack / lunch / afternoon snack) for a single day."""

    kind: str
    day: date
    title: str | None
    served_from: dt_time | None
    served_to: dt_time | None
    items: tuple[MenuItem, ...]
    choosable_menus: tuple[str, ...]
    ordered: str | None
    change_until: datetime | None
    notes: tuple[str, ...] = ()

    @property
    def is_signed_off(self) -> bool:
        return self.ordered is None or self.ordered in SIGNED_OFF_CODES

    @property
    def ordered_item(self) -> MenuItem | None:
        if self.is_signed_off:
            return None
        for item in self.items:
            if item.number == self.ordered:
                return item
        return None

    @property
    def common_items(self) -> tuple[MenuItem, ...]:
        """Items shared by all menus (typically soup)."""
        return tuple(i for i in self.items if not i.number)

    def summary(self) -> str:
        """Short human readable text: soup + ordered (or all) menus."""
        parts = [i.name for i in self.common_items if i.name]
        ordered = self.ordered_item
        if ordered is not None:
            parts.append(ordered.name)
        else:
            parts.extend(
                f"{i.number}: {i.name}" for i in self.items if i.number and i.name
            )
        return " | ".join(parts) if parts else (self.title or "")

    def as_dict(self) -> dict[str, Any]:
        return {
            "date": self.day.isoformat(),
            "title": self.title,
            "served_from": self.served_from.strftime("%H:%M") if self.served_from else None,
            "served_to": self.served_to.strftime("%H:%M") if self.served_to else None,
            "ordered_menu": None if self.is_signed_off else self.ordered,
            "signed_off": self.is_signed_off,
            "change_until": self.change_until.isoformat() if self.change_until else None,
            "choosable_menus": list(self.choosable_menus),
            "items": [i.as_dict() for i in self.items],
            "notes": list(self.notes),
        }


@dataclass(slots=True)
class DayMenu:
    """All meals for a day."""

    day: date
    meals: dict[str, MealInfo] = field(default_factory=dict)


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _to_time(value: datetime | None) -> dt_time | None:
    return value.time() if isinstance(value, datetime) else None


def _parse_change_until(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = _clean(value)
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _convert_meal(kind: str, meal: Meal | None, day: date) -> MealInfo | None:
    if meal is None:
        return None
    items: list[MenuItem] = []
    notes: list[str] = []
    for m in meal.menus:
        name = _clean(m.name)
        if not name:
            continue
        if _NOTE_RE.match(name):
            notes.append(name)
            continue
        items.append(
            MenuItem(
                name=name,
                number=_clean(m.number),
                allergens=_clean(m.allergens),
                weight=_clean(m.weight),
            )
        )
    return MealInfo(
        kind=kind,
        day=day,
        title=_clean(meal.title),
        served_from=_to_time(meal.served_from),
        served_to=_to_time(meal.served_to),
        items=tuple(items),
        notes=tuple(notes),
        choosable_menus=tuple(meal.chooseable_menus or ()),
        ordered=_clean(meal.ordered_meal),
        change_until=_parse_change_until(meal.can_be_changed_until),
    )


def _meal_by_kind(meals: Meals, kind: str) -> Meal | None:
    return {
        MEAL_SNACK: meals.snack,
        MEAL_LUNCH: meals.lunch,
        MEAL_AFTERNOON_SNACK: meals.afternoon_snack,
    }[kind]


class EdupageLunchClient:
    """Blocking client. Not thread-safe – callers must serialize access."""

    def __init__(
        self,
        subdomain: str,
        username: str,
        password: str,
        child_id: int | None = None,
    ) -> None:
        self._subdomain = subdomain
        self._username = username
        self._password = password
        self._child_id = child_id
        self._edupage: Edupage | None = None
        self._logged_in_at = 0.0

    def probe(self) -> AccountInfo:
        """Log in and report whether this is a parent account and its children."""
        edupage = self._login_raw()
        try:
            user_id = str(edupage.get_user_id() or "")
            if "Rodic" not in user_id:
                return AccountInfo(is_parent=False, children={})
            students = edupage.get_students() or []
            children = {
                int(s.person_id): str(s.name)
                for s in students
                if s is not None and s.person_id is not None
            }
            return AccountInfo(is_parent=True, children=children)
        except Exception as err:  # noqa: BLE001
            raise CannotConnect(f"failed to read account info: {err}") from err
        finally:
            try:
                edupage.logout()
            except Exception:  # noqa: BLE001
                pass

    def login(self) -> None:
        edupage = self._login_raw()
        if self._child_id is not None:
            try:
                edupage.switch_to_child(self._child_id)
            except InvalidChildException as err:
                raise ChildNotFound(f"child {self._child_id} not accessible") from err
            except Exception as err:  # noqa: BLE001
                raise CannotConnect(f"failed to switch to child: {err}") from err
        self._edupage = edupage
        self._logged_in_at = time.monotonic()
        _LOGGER.debug(
            "Logged in to %s.edupage.org (child=%s)", self._subdomain, self._child_id
        )

    def _login_raw(self) -> Edupage:
        edupage = Edupage(request_timeout=REQUEST_TIMEOUT_S)
        try:
            result = edupage.login(self._username, self._password, self._subdomain)
        except BadCredentialsException as err:
            raise InvalidAuth(str(err) or "bad credentials") from err
        except CaptchaException as err:
            raise CaptchaRequired("captcha required") from err
        except Exception as err:  # noqa: BLE001 - library raises plain errors on network issues
            raise CannotConnect(str(err)) from err

        if result is not None:
            raise TwoFactorRequired("two-factor authentication is not supported")
        if not edupage.is_logged_in:
            raise InvalidAuth("login failed")
        return edupage

    def _ensure_session(self, force: bool = False) -> Edupage:
        if (
            force
            or self._edupage is None
            or time.monotonic() - self._logged_in_at > SESSION_MAX_AGE_S
        ):
            self.login()
        assert self._edupage is not None
        return self._edupage

    def _get_meals(self, day: date) -> Meals | None:
        """Fetch raw meals; re-login once on failure."""
        try:
            return self._ensure_session().get_meals(day)
        except (InvalidAuth, CaptchaRequired, TwoFactorRequired, ChildNotFound):
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("get_meals(%s) failed (%s), re-logging in", day, err)
        try:
            return self._ensure_session(force=True).get_meals(day)
        except (InvalidAuth, CaptchaRequired, TwoFactorRequired, ChildNotFound):
            raise
        except Exception as err:  # noqa: BLE001
            raise CannotConnect(f"failed to fetch menu for {day}: {err}") from err

    def fetch_days(self, start: date, count: int) -> dict[date, DayMenu]:
        result: dict[date, DayMenu] = {}
        for offset in range(count):
            day = start + timedelta(days=offset)
            meals = self._get_meals(day)
            day_menu = DayMenu(day=day)
            if meals is not None:
                for kind in MEAL_KINDS:
                    info = _convert_meal(kind, _meal_by_kind(meals, kind), day)
                    if info is not None and (info.items or info.title):
                        day_menu.meals[kind] = info
            result[day] = day_menu
        return result

    def order_meal(self, day: date, kind: str, menu: str) -> None:
        menu = menu.strip().upper()
        if menu.isdigit():
            idx = int(menu)
            if not 1 <= idx <= len(MENU_LETTERS):
                raise MealActionError(f"invalid menu number {menu}")
            menu = MENU_LETTERS[idx - 1]
        if menu not in MENU_LETTERS:
            raise MealActionError(f"invalid menu '{menu}'")

        meal = self._require_meal(day, kind)
        if meal.chooseable_menus and menu not in meal.chooseable_menus:
            raise MealActionError(
                f"menu {menu} not available on {day} (available: {', '.join(meal.chooseable_menus)})"
            )
        try:
            meal.choose(self._ensure_session(), MENU_LETTERS.index(menu) + 1)
        except FailedToChangeMealError as err:
            raise MealActionError(
                f"EduPage refused to order menu {menu} on {day} (deadline passed?)"
            ) from err

    def sign_off_meal(self, day: date, kind: str) -> None:
        meal = self._require_meal(day, kind)
        try:
            meal.sign_off(self._ensure_session())
        except FailedToChangeMealError as err:
            raise MealActionError(
                f"EduPage refused to sign off meal on {day} (deadline passed?)"
            ) from err

    def _require_meal(self, day: date, kind: str) -> Meal:
        meals = self._get_meals(day)
        meal = _meal_by_kind(meals, kind) if meals else None
        if meal is None:
            raise MealActionError(f"no {kind} available on {day}")
        return meal

    def close(self) -> None:
        if self._edupage is not None:
            try:
                self._edupage.logout()
            except Exception:  # noqa: BLE001
                pass
            self._edupage = None
