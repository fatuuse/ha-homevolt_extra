# Changelog

## 0.1.5 - 2026-12-29

- Rättat: Konfigurera om med en ny IP-adress avbröts med "annan enhet". Nu sparas den nya adressen, utom om en annan post redan använder den.
- Rättat: signalstyrka som anges med decimaler (t.ex. `-61.5`) blev tom; den avrundas nu.
- Rättat: om `/ecu_sense.json` tillfälligt fallerade skapades sensornoderna som "Sensornod N" bredvid de befintliga "Pulse nät" och "Pulse solcell". Nu används senaste lyckade koppling, och utan någon koppling alls väntar sensornoderna i stället för att skapas med fel id.
- README: märken för Home Assistant-version, release, HACS, tester och antal installationer, samt knapp för att lägga till repot i HACS.

## 0.1.4 - 2026-12-25

- Konsolkommandon räknas som misslyckade bara när konsolen svarar `returned non-zero error code`, inte när svaret innehåller ord som "error" eller "fail". Gäller alla kommandon, även `console_command`.
- Fler blockerade kommandon: `factory_reset`, `lte_clear_sim`, alla vars första ord innehåller `reset` (utom `lte_restart`) och `reset` som argument.
- Kommandologiken ligger i en egen modul (`commands.py`) med egna tester.
- Schemasensorerna räknas om lokalt vid varje schemagräns, så de byter värde i tid utan extra anrop till enheten.
- Loggsensorerna heter nu "Senaste loggar", "Fel i senaste loggar" och "Varningar i senaste loggar", och har attributet `window` (antal hämtade rader). Entitets-id är oförändrade.
- Samma gränser i UI och kod: effekt 0–100 000 W; schema-id utan övre gräns.

## 0.1.3 - 2026-12-24

- CI: release-texten hämtas från versionens avsnitt i CHANGELOG (`gh release edit --notes-file`). Saknas avsnittet behålls GitHubs genererade text.
- CI: testerna mot Home Assistant installeras med Home Assistants egna versionslåsningar (`package_constraints.txt`), så att t.ex. `habluetooth` får rätt version.

## 0.1.2 - 2026-12-24

- Bara `/error_report.json` krävs vid start. Saknas eller fallerar en annan endpoint (loggar, schema, status, sensornoder) startar integrationen ändå; de entiteterna är ej tillgängliga tills nästa lyckade hämtning, och sensornoder läggs till när de första gången hämtats.

## 0.1.1 - 2026-12-20

- CI: Tests körs schemalagt en gång i månaden mot senaste Home Assistant, och kan startas manuellt.
- CI: Validate (hassfest, HACS) körs schemalagt en gång i månaden i stället för varje dag, och kan startas manuellt.
- HACS erbjuder inte längre nedladdning av `main`, bara releaser (`hide_default_branch`).
- Anpassad till enhetsregistret i Home Assistant 2026.8+, där en enhet tillhör en enda konfigurationspost. Entiteterna läggs på Homevolt-enheten via `device_entry` utan att Homevolt Extra läggs till på den, sensornoderna pekar på den via `via_device_id`, och kopior av Homevolt-enheten som uppdelningen skapade tas bort.
- Kräver Home Assistant 2026.9 eller senare.

## 0.1.0 - 2026-12-13

- Saknas den kopplade Homevolt-posten skapas ett ärende i Reparationer där en annan post kan väljas. Ärendet skapas också om posten tas bort medan integrationen körs.
- Varje sensornod är en egen enhet (Pulse nät, Pulse solcell, Sensornod N) under Homevolt-enheten. Entiteterna heter Batteri, Temperatur, Signal, Paketleverans och Ansluten. Befintliga entiteter behåller sina id.
- En sensornod som inte längre rapporteras kan tas bort från enhetssidan.
- CI: när en release tas bort tas även dess tagg bort (Delete tag).
- CI: CodeQL-analys av Python och workflows (vid push och PR).
- Basic auth skickas som header i stället för `aiohttp.BasicAuth`, som är föråldrad.
- Tog bort `info.md`; HACS visar README (`render_readme`).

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
