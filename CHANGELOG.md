# Changelog

## 0.0.1 - 2026-12-06

- Första versionen: sensorer för loggar, aktiva fel (med brusfilter), schema och status.
- Sensorer för batterispänning i Pulse nät och Pulse solcell (från `/error_report.json`, före brusfiltret).
- Binära sensorer för problem, Wi-Fi, MQTT och firmwareuppdatering.
- Tjänsten `console_command`.
- Entiteterna kopplas till enheten från den inbyggda Homevolt-integrationen (automatiskt via värd, eller valt under Konfigurera). Den fristående enheten tas bort när den är tom.
- Config flow med reauth och options för intervall och brusfilter.
