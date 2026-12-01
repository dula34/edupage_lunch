"""Tests for edupage_lunch using a fake EduPage backend."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from edupage_api.exceptions import BadCredentialsException
from edupage_api.lunches import Meal, Meals, MealType, Menu
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.edupage_lunch.config_flow import normalize_subdomain
from custom_components.edupage_lunch.const import DOMAIN

API = "custom_components.edupage_lunch.api.Edupage"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _lunch(day: date, ordered: str | None) -> Meal:
    return Meal(
        datetime.strptime("11:30", "%H:%M"),
        datetime.strptime("13:30", "%H:%M"),
        2,
        ["A", "B"],
        f"{(day - timedelta(days=1)).isoformat()} 14:00",
        "Obed",
        [
            Menu("Paradajková polievka", "1,7", "0,25l", None, None),
            Menu("Kurací rezeň, zemiaky", "1,3,7", "120g", "A", None),
            Menu("Šošovica na kyslo", "1", "300g", "B", None),
            Menu("Krajina pôvodu mäsa: EU", None, None, None, None),
        ],
        day,
        ordered,
        MealType.LUNCH,
        "12345",
        "2",
    )


class _Student:
    def __init__(self, pid, name):
        self.person_id = pid
        self.name = name


CHILDREN = {101: "Janko Hraško", 202: "Marienka Hrašková"}


class FakeEdupage:
    instances: list[FakeEdupage] = []
    fail_login = False
    parent = False

    def __init__(self, request_timeout=5):
        self.is_logged_in = False
        self.subdomain = None
        self.session = MagicMock()
        self.session.post.return_value.content = json.dumps({"error": ""}).encode()
        self.child = None
        FakeEdupage.instances.append(self)

    def get_user_id(self):
        return "Rodic999" if FakeEdupage.parent else "Student101"

    def get_students(self):
        return [_Student(k, v) for k, v in CHILDREN.items()]

    def switch_to_child(self, child):
        from edupage_api.exceptions import InvalidChildException

        if child not in CHILDREN:
            raise InvalidChildException("nope")
        self.child = child

    def login(self, username, password, subdomain):
        if FakeEdupage.fail_login:
            raise BadCredentialsException()
        self.is_logged_in = True
        self.subdomain = subdomain
        return None

    def get_meals(self, day: date):
        if day.weekday() >= 5:
            return None
        if FakeEdupage.parent and self.child is None:
            return None
        if self.child == 202:
            ordered = "AX"
        else:
            ordered = "A" if day == dt_util.now().date() else "AX"
        return Meals(None, _lunch(day, ordered), None)

    def logout(self):
        self.is_logged_in = False


@pytest.fixture
def fake_api():
    FakeEdupage.instances = []
    FakeEdupage.fail_login = False
    FakeEdupage.parent = False
    with patch(API, FakeEdupage):
        yield FakeEdupage


def test_normalize_subdomain():
    assert normalize_subdomain("SKOLA") == "skola"
    assert normalize_subdomain("skola.edupage.org") == "skola"
    assert normalize_subdomain("https://skola.edupage.org/menu/") == "skola"
    assert normalize_subdomain("bad domain!") is None


async def test_config_flow(hass: HomeAssistant, fake_api) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    fake_api.fail_login = True
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"subdomain": "https://skola.edupage.org", "username": "u", "password": "p"},
    )
    assert result["errors"] == {"base": "invalid_auth"}

    fake_api.fail_login = False
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"subdomain": "https://skola.edupage.org", "username": "u", "password": "p"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["subdomain"] == "skola"
    await hass.async_block_till_done()


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="skola_u",
        data={"subdomain": "skola", "username": "u", "password": "p"},
        options={"days_ahead": 7, "scan_interval_minutes": 60},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def test_entities(hass: HomeAssistant, fake_api) -> None:
    await _setup(hass)
    today = dt_util.now().date()

    states = {s.entity_id: s for s in hass.states.async_all()}
    print("\n".join(f"{k} = {v.state}" for k, v in sorted(states.items())))

    today_lunch = states["sensor.edupage_skola_lunch_today"]
    if today.weekday() < 5:
        assert today_lunch.state == "Paradajková polievka | Kurací rezeň, zemiaky"
        assert today_lunch.attributes["ordered_menu"] == "A"
        assert today_lunch.attributes["served_from"] == "11:30"
        assert today_lunch.attributes["notes"] == ["Krajina pôvodu mäsa: EU"]

    assert states["sensor.edupage_skola_next_lunch"].state not in ("unknown", "unavailable")

    cal = [s for k, s in states.items() if k.startswith("calendar.")]
    assert len(cal) == 1

    assert int(states["sensor.edupage_skola_menu_overview"].state) >= 4

    start = dt_util.start_of_local_day()
    resp = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": "calendar.edupage_skola_menu",
         "start_date_time": start.isoformat(),
         "end_date_time": (start + timedelta(days=7)).isoformat()},
        blocking=True,
        return_response=True,
    )
    events = resp["calendar.edupage_skola_menu"]["events"]
    assert len(events) >= 4
    assert events[0]["summary"].startswith("Lunch")
    assert "11:30" in events[0]["start"]


async def test_services(hass: HomeAssistant, fake_api) -> None:
    await _setup(hass)
    day = dt_util.now().date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)

    await hass.services.async_call(
        DOMAIN, "order_meal", {"date": day.isoformat(), "menu": "b"}, blocking=True
    )
    session = fake_api.instances[-1].session
    payload = json.loads(session.post.call_args.kwargs["data"]["jedlaStravnika"])
    assert payload["jids"] == {"2": "B"}
    assert payload["mysqlDate"] == day.isoformat()

    await hass.services.async_call(
        DOMAIN, "sign_off_meal", {"date": day.isoformat()}, blocking=True
    )
    payload = json.loads(session.post.call_args.kwargs["data"]["jedlaStravnika"])
    assert payload["jids"] == {"2": "AX"}

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "order_meal", {"date": day.isoformat(), "menu": "C"}, blocking=True
        )

    sat = day
    while sat.weekday() != 5:
        sat += timedelta(days=1)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "sign_off_meal", {"date": sat.isoformat()}, blocking=True
        )


async def test_auth_failure_triggers_reauth(hass: HomeAssistant, fake_api) -> None:
    fake_api.fail_login = True
    entry = MockConfigEntry(
        domain=DOMAIN, data={"subdomain": "skola", "username": "u", "password": "p"}
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_parent_two_children(hass: HomeAssistant, fake_api) -> None:
    fake_api.parent = True
    for expected_id, expected_name in ((101, "Janko Hraško"), (202, "Marienka Hrašková")):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"subdomain": "skola", "username": "mama", "password": "p"}
        )
        assert result["step_id"] == "child"
        options = result["data_schema"].schema["child_id"].config["options"]
        assert [o["value"] for o in options] == [str(expected_id)] or len(options) == 2
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"child_id": str(expected_id)}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["title"] == expected_name
        await hass.async_block_till_done()

    # third attempt: nothing left
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"subdomain": "skola", "username": "mama", "password": "p"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "all_children_configured"

    janko = hass.states.get("binary_sensor.edupage_janko_hrasko_lunch_ordered_tomorrow")
    marienka = hass.states.get("binary_sensor.edupage_marienka_hraskova_lunch_ordered_tomorrow")
    assert janko is not None and marienka is not None
    if dt_util.now().date().weekday() < 4:
        assert hass.states.get("sensor.edupage_janko_hrasko_lunch_today").attributes["ordered_menu"] == "A"
        assert hass.states.get("binary_sensor.edupage_marienka_hraskova_lunch_ordered_today").state == "off"

    # services must name the entry when two are loaded
    day = dt_util.now().date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    from homeassistant.exceptions import ServiceValidationError

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "sign_off_meal", {"date": day.isoformat()}, blocking=True
        )
    entry = next(e for e in hass.config_entries.async_entries(DOMAIN) if e.data["child_id"] == 202)
    await hass.services.async_call(
        DOMAIN, "order_meal",
        {"config_entry_id": entry.entry_id, "date": day.isoformat(), "menu": "A"},
        blocking=True,
    )
    client_child = entry.runtime_data.client._edupage.child
    assert client_child == 202
