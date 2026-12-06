# Homevolt Extra

Tillägg till Home Assistants inbyggda [Homevolt](https://www.home-assistant.io/integrations/homevolt/)-integration. Läser endpoints som core inte använder, från Homevolts lokala API ([dokumentation](https://github.com/tibber/homevolt-local-api-doc)).

## Entiteter

| Entitet | Källa | Uppdatering |
|---|---|---|
| Loggar, Loggfel, Loggvarningar | `/logs.json` | 10 min |
| Aktiva fel, Problem | `/error_report.json` (med brusfilter) | 30 min |
| Pulse nät batteri, Pulse solcell batteri (V) | `/error_report.json`, raden `battery voltage` | 30 min |
| Schema, Schemalagt läge, Schemalagd effekt, Nästa schemastart | `/schedule.json` | 5 min |
| Wi-Fi-signal, Wi-Fi, MQTT, ESP-/EFR-firmware, Firmwareuppdatering pågår | `/status.json` | 10 min |

Entiteterna hamnar på samma enhet som den inbyggda Homevolt-integrationen. Den hittas automatiskt via IP/värd; annars välj enheten under **Konfigurera**. Hittas ingen skapas en egen enhet, "Homevolt Extra".

Intervall, brusfilter och enhetskoppling ändras under **Konfigurera**.

Tjänst: `homevolt_extra.console_command` kör ett kommando via `/console.json` (till exempel `sched_list`) och returnerar textsvaret. `reset` är blockerat.

## Installation

1. HACS → Anpassade arkiv → lägg till detta repo som *Integration*.
2. Installera, starta om Home Assistant.
3. Inställningar → Enheter och tjänster → Lägg till → **Homevolt Extra**. Ange IP, användare (`admin`) och lösenord.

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
