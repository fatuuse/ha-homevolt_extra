# Homevolt Extra

[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.9+-blue?logo=home-assistant)](https://www.home-assistant.io/)
[![Release](https://img.shields.io/github/v/release/fatuuse/ha-homevolt_extra)](https://github.com/fatuuse/ha-homevolt_extra/releases)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)
[![Tester och kontroller](https://img.shields.io/github/check-runs/fatuuse/ha-homevolt_extra/main?label=tester)](https://github.com/fatuuse/ha-homevolt_extra/actions)
[![Installationer](https://img.shields.io/badge/dynamic/json?label=installationer&query=%24.homevolt_extra.total&url=https%3A%2F%2Fanalytics.home-assistant.io%2Fcustom_integrations.json)](https://analytics.home-assistant.io/custom_integrations.json)

Tillägg till Home Assistants inbyggda [Homevolt](https://www.home-assistant.io/integrations/homevolt/)-integration. Läser endpoints som core inte använder, från Homevolts lokala API ([dokumentation](https://github.com/tibber/homevolt-local-api-doc)).

## Entiteter

| Entitet | Källa | Uppdatering |
|---|---|---|
| Senaste loggar, Fel i senaste loggar, Varningar i senaste loggar (räknar de 100 senaste raderna, inte hela loggen) | `/logs.json` | 10 min |
| Aktiva fel, Problem | `/error_report.json` (med brusfilter) | 30 min |
| Egen enhet per sensornod (Pulse nät, Pulse solcell, Sensornod N): Batteri, Temperatur, Signal, Paketleverans, Ansluten | `/nodes.json`, `/node_metrics.json`, `/ecu_sense.json` | 10 min |
| Schema, Schemalagt läge, Schemalagd effekt, Nästa schemastart | `/schedule.json` | 5 min |
| Wi-Fi-signal, Wi-Fi, MQTT, ESP-/EFR-firmware, Firmwareuppdatering pågår, Modem (imei, imsi, cellid, band) | `/status.json` | 10 min |

Entiteterna hamnar på samma enhet som den inbyggda Homevolt-integrationen. Den hittas automatiskt via IP/värd; annars välj enheten under **Konfigurera**. Hittas ingen skapas en egen enhet, "Homevolt Extra".

Intervall, brusfilter och enhetskoppling ändras under **Konfigurera**.

Tjänster (alla returnerar enhetens textsvar):

| Tjänst | Kommando | Gör |
|---|---|---|
| `add_schedule` | `sched_add` | Lägger till en schemapunkt med läge, start, slut och valfria gränser (effekt, max ladd/urladd, min/max laddnivå, import/export). |
| `set_schedule` | `sched_set` | Ersätter hela schemat med ett läge som gäller direkt. |
| `delete_schedule` | `sched_del` | Tar bort en punkt (id finns i attributet `schedule`). |
| `clear_schedule` | `sched_clear` | Tar bort alla punkter. |
| `console_command` | valfritt | Kör ett eget kommando. Blockerat: `reset`, `factory_reset`, `lte_clear_sim`, kommandon vars första ord innehåller `reset` (utom `lte_restart`) och `reset` som argument. |

Tider skickas i Home Assistants tidszon utan offset. Effektgränser: 0–100 000 W. Ett kommando räknas som misslyckat bara när konsolen svarar `returned non-zero error code`.

Schemasensorerna (läge, effekt, nästa start) byter värde exakt när en schemapunkt börjar eller slutar, utan att vänta på nästa hämtning.

```yaml
action: homevolt_extra.add_schedule
data:
  config_entry_id: <id>
  mode: inverter_charge
  start: "2026-12-15 23:00:00"
  end: "2026-12-16 07:00:00"
  max_charge: 3000
  max_soc: 80
```

En sensornod som inte längre finns tas bort via enhetssidan → ⋮ → Ta bort enhet. Saknas den kopplade Homevolt-posten visas ett ärende under Inställningar → Reparationer.

Kräver Home Assistant 2026.9 eller senare.

## Installation

[![Lägg till i HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=fatuuse&repository=ha-homevolt_extra&category=integration)

1. HACS → Anpassade arkiv → lägg till detta repo som *Integration* (eller använd knappen ovan).
2. Installera, starta om Home Assistant.
3. Inställningar → Enheter och tjänster → Lägg till → **Homevolt Extra**. Välj **Använd inbyggda Homevolt-integrationen** så återanvänds IP och lösenord, eller ange dem själv.

Befintlig post byts via ⋮ → **Konfigurera om**.

Det lokala API:t måste vara aktiverat på enheten (kontakta Tibber).

## ApexCharts

`sensor.homevolt_extra_schema` har attributet `schedule` med `start`, `end`, `mode`, `setpoint` och `signed_setpoint` (urladdning negativ, W).

```yaml
type: custom:apexcharts-card
graph_span: 24h
span:
  start: hour
header:
  show: true
  title: Homevolt schema
series:
  - entity: sensor.homevolt_extra_schema
    name: Schemalagd effekt
    type: area
    curve: stepline
    unit: W
    data_generator: |
      return (entity.attributes.schedule || []).flatMap(s => [
        [new Date(s.start).getTime(), s.signed_setpoint ?? 0],
        [new Date(s.end ?? s.start).getTime(), s.signed_setpoint ?? 0],
      ]);
```

Entitetsnamnet beror på språk; kontrollera det i Utvecklarverktyg.

## Utveckling

```bash
uv sync --group test
uv run ruff check . && uv run ruff format --check . && uv run mypy custom_components
uv run pytest                       # fristående tester, utan Home Assistant
uv venv .venv-ha && uv pip install --python .venv-ha -r requirements_test_ha.txt
.venv-ha/bin/python -m pytest tests_ha   # mot riktig Home Assistant
```

Release: höj `version` i `manifest.json` och pusha till `main`. Då skapas taggen `v<version>` och en release med `homevolt_extra.zip`.

Göra om en release: ta bort releasen på GitHub; taggen tas då bort automatiskt. Kör sedan Actions → **Tag** → Run workflow för att skapa den igen från nuvarande `main`.
