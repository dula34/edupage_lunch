# EduPage jedálny lístok – Home Assistant custom integration

Integrácia nad knižnicou [edupage-api](https://github.com/EdupageAPI/edupage-api) (`edupage_api==0.14.1`).
Načítava jedálny lístok (desiata / obed / olovrant) na dnes + N dní, ukazuje objednané menu a vie obed objednať/odhlásiť.

## Inštalácia

**Manuálne:** skopíruj `custom_components/edupage_lunch` do `/config/custom_components/` a reštartuj HA.

**HACS:** HACS → ⋮ → *Custom repositories* → `https://github.com/dula34/edupage_lunch`, typ *Integration* → stiahnuť → reštart HA.

Potom *Nastavenia → Zariadenia a služby → Pridať integráciu → „EduPage jedálny lístok“*:

- **Subdoména** – `mojaskola` alebo celá URL `https://mojaskola.edupage.org`
- **Meno / heslo** – účet žiaka alebo rodiča

**Rodičovský účet:** po prihlásení sa zobrazí výber dieťaťa. Každé dieťa = samostatný záznam integrácie a samostatné zariadenie
(„Jedáleň Janko Hraško“). Pre ďalšie dieťa pridaj integráciu znova s rovnakým prihlásením – ponúkne len ešte nepridané deti.

Možnosti (ozubené koliesko): počet dní dopredu (1–21, default 7), interval obnovy (15–1440 min, default 60).
Po polnoci sa dáta obnovia automaticky.

## Entity

| Entita | Stav | Atribúty |
|---|---|---|
| `sensor.*_lunch_today` | polievka + objednané menu (alebo všetky menu) | `items`, `ordered_menu`, `signed_off`, `served_from/to`, `change_until`, `choosable_menus` |
| `sensor.*_lunch_tomorrow` | to isté na zajtra | |
| `sensor.*_next_lunch` | najbližší deň s obedom | `date` … |
| `sensor.*_snack_today`, `*_afternoon_snack_today` | desiata / olovrant (default vypnuté) | |
| `sensor.*_menu_overview` | počet dní s obedom | `days` – celý lístok (pre karty) |
| `binary_sensor.*_lunch_ordered_today/_tomorrow` | `on` = objednaný, `off` = odhlásený | `ordered_menu`, `change_until` |
| `calendar.*_menu` | udalosti v čase výdaja, popis = menu + alergény | |

## Služby

```yaml
action: edupage_lunch.order_meal
data:
  date: "2026-12-03"
  menu: B          # A–H alebo 1–8
  meal: lunch      # voliteľné: snack / lunch / afternoon_snack

action: edupage_lunch.sign_off_meal
data:
  date: "{{ (now() + timedelta(days=1)).date() }}"

action: edupage_lunch.refresh
```

Pri viacerých záznamoch (napr. 2 deti) je `config_entry_id` povinné – v UI sa vyberá podľa mena dieťaťa.

## Príklady

**Karta s týždenným lístkom (Markdown):**

```yaml
type: markdown
title: Jedálny lístok
content: >
  {% for d in state_attr('sensor.jedalen_janko_hrasko_menu_overview', 'days') or [] %}
  {% if d.lunch is defined %}
  **{{ as_timestamp(d.date) | timestamp_custom('%a %d.%m.') }}**
  {%- if d.lunch.signed_off %} _(odhlásený)_{% else %} ({{ d.lunch.ordered_menu }}){% endif %}

  {% for i in d.lunch['items'] %}- {% if i.menu %}**{{ i.menu }}**: {% endif %}{{ i.name }}
  {% endfor %}
  {% endif %}
  {% endfor %}
```

**Pripomienka – zajtra je objednaný obed a ešte sa dá odhlásiť:**

```yaml
alias: Pripomienka odhlásenia obeda
triggers:
  - trigger: time
    at: "08:00:00"
conditions:
  - condition: state
    entity_id: binary_sensor.jedalen_janko_hrasko_lunch_ordered_tomorrow
    state: "on"
actions:
  - action: notify.mobile_app_telefon
    data:
      title: "Obed zajtra"
      message: >
        {{ states('sensor.jedalen_janko_hrasko_lunch_tomorrow') }}
        (odhlásiť do {{ state_attr('binary_sensor.jedalen_janko_hrasko_lunch_ordered_tomorrow', 'change_until') }})
```

## Obmedzenia

- 2FA účty nie sú podporované (knižnica vyžaduje interaktívne potvrdenie).
- Pri opakovaných zlých prihláseniach EduPage vyžaduje captchu – prihlás sa raz v prehliadači a počkaj.
- Objednávanie/odhlasovanie cez rodičovský účet ide cez sedenie prepnuté na dieťa (`switch_to_child`) – over raz ručne, či sa zmena prejavila v EduPage.
- Riadky typu „Krajina pôvodu mäsa: …“ sa nezobrazujú v stave, sú v atribúte `notes`.
- Každý deň v okne = 1 HTTP request na EduPage; pri 7 dňoch a 60 min intervale je to ~170 requestov denne.

## Testy

```bash
pip install -r requirements_test.txt
pytest
```
