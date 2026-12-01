# EduPage School Lunch for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/dula34/edupage_lunch/actions/workflows/validate.yml/badge.svg)](https://github.com/dula34/edupage_lunch/actions/workflows/validate.yml)

A Home Assistant custom integration that brings the **school lunch menu** from [EduPage](https://www.edupage.org/)
into Home Assistant: what is for lunch today and tomorrow, which menu is ordered, a calendar of meals, and actions
to **order** or **sign off** a meal. Built on the [edupage-api](https://github.com/EdupageAPI/edupage-api) library.

## Features

- Today's, tomorrow's and the next lunch as sensors, with all menu items, allergens and weights in attributes
- Binary sensors that tell you whether lunch is ordered today / tomorrow (great for "sign off lunch" reminders)
- Calendar entity with every meal at its serving time
- Menu overview sensor with the whole fetched period in one attribute, ready for dashboard cards
- Snack and afternoon snack sensors (disabled by default)
- Actions to order a menu, sign off a meal and refresh the data
- **Parent accounts**: pick a child during setup; add the integration once per child
- Logs in again automatically when the session expires, and starts a reauth flow if the password changes
- UI configuration (config flow), with English and Slovak translations

## Requirements

- Home Assistant **2025.1** or newer
- An EduPage account of a student or a parent, **without two-factor authentication**
- The school must use the EduPage canteen module (the *Menu / Jedálny lístok* page)

## Installation

### HACS (recommended)

This repository is not in the default HACS store yet, so add it as a custom repository:

1. Make sure [HACS](https://hacs.xyz/docs/use/) is installed.
2. In Home Assistant, open **HACS**.
3. Click the **⋮** menu in the top right corner and select **Custom repositories**.
4. Fill in:
   - **Repository:** `https://github.com/dula34/edupage_lunch`
   - **Type:** `Integration`
5. Click **Add** and close the dialog.
6. Search HACS for **EduPage School Lunch**, open it and click **Download**.
7. **Restart Home Assistant.**

Or use this button:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=dula34&repository=edupage_lunch&category=integration)

HACS tells you when new releases are available, and you can update from the HACS UI.

### Manual

1. Download the latest release, or clone this repository.
2. Copy `custom_components/edupage_lunch` into the `custom_components` directory of your
   Home Assistant configuration. The result should be `<config>/custom_components/edupage_lunch/manifest.json`.
3. Restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration**.
2. Search for **EduPage School Lunch**.
3. Fill in the form:

| Field               | Description                                                                     |
| ------------------- | ------------------------------------------------------------------------------- |
| School subdomain    | e.g. `myschool` for `myschool.edupage.org`. A full address is accepted as well. |
| Username / Password | EduPage login of the student or the parent                                      |

4. **Parent account:** the next step lists your children. Pick one. To add another child, add the integration
   again with the same login. Only children that are not configured yet are offered.

[![Open your Home Assistant instance and start setting up the integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=edupage_lunch)

### Options

Open the integration and click **Configure**:

| Option              | Default | Range       | Description                           |
| ------------------- | ------- | ----------- | ------------------------------------- |
| Days to fetch ahead | 7       | 1–21        | How many days (from today) are loaded |
| Update interval     | 60 min  | 15–1440 min | How often EduPage is polled           |

The data is also refreshed right after midnight, so that "today" and "tomorrow" move on.

## Entities

Each configured account or child is one device (e.g. *EduPage Janko Hraško*).

| Entity                                        | State                                                    |
| --------------------------------------------- | -------------------------------------------------------- |
| `sensor.*_lunch_today`                        | Soup + ordered menu (or all menus if nothing is ordered) |
| `sensor.*_lunch_tomorrow`                     | Same for tomorrow                                        |
| `sensor.*_next_lunch`                         | First upcoming day with lunch                            |
| `sensor.*_snack_today` *(disabled)*           | Morning snack                                            |
| `sensor.*_afternoon_snack_today` *(disabled)* | Afternoon snack                                          |
| `sensor.*_menu_overview`                      | Number of upcoming days with lunch; full menu in `days`  |
| `binary_sensor.*_lunch_ordered_today`         | `on` = ordered, `off` = signed off, `unknown` = no lunch |
| `binary_sensor.*_lunch_ordered_tomorrow`      | Same for tomorrow                                        |
| `calendar.*_menu`                             | Meals as events at their serving time                    |

Meal sensors expose these attributes:

| Attribute                   | Description                                                            |
| --------------------------- | ---------------------------------------------------------------------- |
| `date`                      | Day of the meal                                                        |
| `items`                     | List of `{name, menu, allergens, weight}`                              |
| `ordered_menu`              | Ordered menu letter (`A`, `B`, …) or `null`                            |
| `signed_off`                | `true` when the meal is signed off                                     |
| `served_from` / `served_to` | Serving time                                                           |
| `change_until`              | Deadline for changing the order, as reported by EduPage                |
| `choosable_menus`           | Menus that can be ordered                                              |
| `notes`                     | Informational rows, e.g. *Krajina pôvodu mäsa: EU* (country of origin) |
| `summary`                   | Same text as the state, not truncated                                  |

## Actions

| Action                        | Fields                                                        |
| ----------------------------- | ------------------------------------------------------------- |
| `edupage_lunch.order_meal`    | `date`, `menu` (`A`–`H` or `1`–`8`), `meal` (default `lunch`) |
| `edupage_lunch.sign_off_meal` | `date`, `meal` (default `lunch`)                              |
| `edupage_lunch.refresh`       | –                                                             |

All actions take an optional `config_entry_id`. It is **required** when more than one entry is loaded
(for example two children). In the UI you pick the entry by the child's name.

```yaml
action: edupage_lunch.sign_off_meal
data:
  config_entry_id: 01JXXXXXXXXXXXXXXXXXXXXXXX
  date: "{{ (now() + timedelta(days=1)).date() }}"
```

## Examples

### Dashboard card with the weekly menu

```yaml
type: markdown
title: School lunch
content: >
  {% for d in state_attr('sensor.edupage_janko_hrasko_menu_overview', 'days') or [] %}
  {% if d.lunch is defined %}
  **{{ as_timestamp(d.date) | timestamp_custom('%a %d.%m.') }}**
  {%- if d.lunch.signed_off %} _(signed off)_{% else %} ({{ d.lunch.ordered_menu }}){% endif %}

  {% for i in d.lunch['items'] %}- {% if i.menu %}**{{ i.menu }}**: {% endif %}{{ i.name }}
  {% endfor %}
  {% endif %}
  {% endfor %}
```

### Reminder: lunch is ordered for tomorrow

```yaml
automation:
  - alias: "Lunch reminder"
    triggers:
      - trigger: time
        at: "08:00:00"
    conditions:
      - condition: state
        entity_id: binary_sensor.edupage_janko_hrasko_lunch_ordered_tomorrow
        state: "on"
    actions:
      - action: notify.mobile_app_phone
        data:
          title: "Lunch tomorrow"
          message: >
            {{ states('sensor.edupage_janko_hrasko_lunch_tomorrow') }}
            (change until {{ state_attr('binary_sensor.edupage_janko_hrasko_lunch_ordered_tomorrow', 'change_until') }})
```

Entity IDs depend on your Home Assistant language and the child's name. Check them under
**Settings → Devices & services → EduPage School Lunch**.

## How it works

The integration uses [edupage-api](https://github.com/EdupageAPI/edupage-api), which talks to the same web endpoints
as the EduPage website:

- Logs in to `https://<subdomain>.edupage.org`; parent accounts then switch to the selected child (`/login/switchchild`)
- `GET /menu/?date=YYYYMMDD` for every day in the configured window
- `POST /menu/` (`ulozJedlaStravnika`) to order or sign off a meal

## Limitations

- Accounts with two-factor authentication are not supported.
- After several failed logins EduPage asks for a captcha. Log in once in a browser, wait a few minutes and retry.
- Ordering and signing off through a parent account uses the session switched to the child. Check once on the
  EduPage website that the change went through.
- Every day in the window is one HTTP request. With 7 days and a 60-minute interval that is about 170 requests a day.

## Troubleshooting

- **Invalid username or password**: check the login on the EduPage website first, and the school subdomain.
- **No children found**: the parent account has no children linked in EduPage.
- **Sensors are `unknown`**: there is no meal on that day (weekend, holiday), or the school does not publish the menu.

To turn on debug logging:

```yaml
logger:
  logs:
    custom_components.edupage_lunch: debug
    edupage_api: debug
```

## Development

```bash
pip install -r requirements_test.txt
pytest
```

## Publishing a new version (maintainers)

1. Bump `version` in `custom_components/edupage_lunch/manifest.json`.
2. Commit, push, and wait for the **Validate** workflow (HACS + Hassfest + tests) to pass.
3. Create a **GitHub release** (a full release, not just a tag), e.g. `v1.2.0`. HACS uses releases for its version list.

To add this integration to the default HACS store, follow
[Include default repositories](https://hacs.xyz/docs/publish/include). The repository needs a description
and topics on GitHub, both validation actions must pass, and it needs at least one release. Then open a PR
against [hacs/default](https://github.com/hacs/default).

The HACS action ignores generic topics such as `hacs`, `home-assistant`, `homeassistant`, `integration` and
`hacs-integration`. At least one specific topic is required, e.g. `edupage` or `school`.

## License

[GNU General Public License v3.0](LICENSE), the same license as the
[edupage-api](https://github.com/EdupageAPI/edupage-api) library this integration depends on.

This project is not affiliated with or endorsed by aSc Applied Software Consultants (EduPage).
