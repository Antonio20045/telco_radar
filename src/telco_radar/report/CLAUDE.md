# Seiten: render_site, Vorlagen, Geräteseite

- `render_site()` gibt die nicht gebauten Teile zurück; die Seite nennt den Ausfall sichtbar. Gerätezahlen rechnet nur `geraete_methode.py`, `report/` rechnet nichts nach und importiert weder `collect` noch Stores (Vertrag `report-rechnet-nur`).
- Sichtbarkeit und Farbe werden im Browser gemessen (computed `display`, Boxhöhe, computed color), nie am Attribut: eine `display`-Regel übersteuert `[hidden]`.
- Eine Rechnung, die im Browser läuft, wird im echten Chromium getestet, nicht in Python nachgebaut.
- Wer oberhalb der Falz etwas einfügt, prüft `scripts/pruefe_portal.py` Kriterium 1. Nach einem `--no-llm`-Lauf fällt Kriterium 4 durch; vorher `git restore data` und `python -m telco_radar.report.bauen --root .`.
- Seitenhöhen strukturell begrenzen (Zeilendeckel im Modul, zugeklappte `<details>`), sonst kippt der Höhentest mit dem Bestand.
- In der Cloud laden Google Fonts nicht; Layout-Tests prüfen Eigenschaften (kein Überlauf bei verbreitertem Text), keine Pixelbreiten.
- Eine Datenqualitätsheuristik schaltet nie die Navigation.

## Geräteseite (seit 04.12.2026)

`geraete.html` entsteht nur aus `data/state/geraete_methode/<datum>/<anbieter>.json` (Schreiber: `scripts/geraete_methode.py` im Workflow `geraete-methode.yml`). Gerechnet wird in `telco_radar/geraete_methode.py`, die Vorlage setzt nur. Gezeigt wird ausschließlich ein belegter Preis (das Zitat des Kostenkastens steht auf der Anbieterseite, jeder Betrag im Zitat); Gesamt = heute fällig + Anschluss + alle Raten + Tarif über die Mindestlaufzeit, Rückgabe-Rabatt nie eingerechnet. Es gibt keine Regeln je Anbieter, keine Adapter, keine Klickkarten.
