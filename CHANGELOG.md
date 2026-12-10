# Changelog

## 0.0.3 - 2026-12-10

- Sensor Modem: operatör som tillstånd, attributen `imei`, `imsi`, `cellid` och `band` (från `/status.json`). IMEI och IMSI sparas inte i historiken.
- Sensornoder (Pulse m.fl.) läses från `/nodes.json`, `/node_metrics.json` och `/ecu_sense.json`: batterispänning, temperatur, signal, paketleverans och anslutning. Nät- och solnoder får fasta namn; övriga får nod-id. Nya noder läggs till automatiskt.
- Pulse-batterispänningen läses inte längre ur felrapportens text. Entiteterna för nät och sol behåller sina id.
- Nya tjänster: `add_schedule`, `set_schedule`, `delete_schedule`, `clear_schedule`. Kommandon som enheten avvisar ger ett fel.
- Nytt intervall för sensornoder under Konfigurera (standard 10 min).

## 0.0.2 - 2026-12-06

- Ikon och logotyp från Homevolt (samma som den inbyggda integrationen) i `brand/`; visas från Home Assistant 2026.3.
- Kan använda IP och lösenord från den inbyggda Homevolt-integrationen. Extra laddas om när de ändras där.
- Omkonfigurering (⋮ → Konfigurera om): växla mellan inbyggd post och manuell inmatning.
- CI: workflows för kodkvalitet (Ruff, mypy), tester (fristående och mot riktig Home Assistant), validering (hassfest, HACS) samt automatisk tagg och release-zip från manifestets version.
- HACS installerar från release-zippen (`zip_release`).
- Tester mot riktig Home Assistant i `tests_ha/`.

## 0.0.1 - 2026-12-06

- Första versionen: sensorer för loggar, aktiva fel (med brusfilter), schema och status.
- Sensorer för batterispänning i Pulse nät och Pulse solcell (från `/error_report.json`, före brusfiltret).
- Binära sensorer för problem, Wi-Fi, MQTT och firmwareuppdatering.
- Tjänsten `console_command`.
- Entiteterna kopplas till enheten från den inbyggda Homevolt-integrationen (automatiskt via värd, eller valt under Konfigurera). Den fristående enheten tas bort när den är tom.
- Config flow med reauth och options för intervall och brusfilter.
