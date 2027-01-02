# Telco Radar

Telco Radar beobachtet Netzbetreiber, Fachpresse und Gerätepreise und baut daraus jeden Tag eine deutschsprachige Website: https://telco-radar.onrender.com. Jede Aussage dort verlinkt auf ihre Quelle.

## Etwas ändern

Öffne das Repo in [Claude Code](https://claude.ai/code) und schreib in einem Satz, was anders werden soll. Claude plant, lässt den Plan gegenprüfen, baut, testet und veröffentlicht. Der Ablauf steht in [`.claude/skills/aendern`](.claude/skills/aendern/SKILL.md), die Regeln des Repos stehen in [`CLAUDE.md`](CLAUDE.md).

## So läuft es

```
Quellen (config/)
   │
   ├─ radar.yml            täglich 11:00 UTC   Meldungen sammeln, nur Neues bewerten
   └─ preise-taeglich.yml  täglich 01:17 UTC   Gerätepreise holen und prüfen
   │
   ▼
Daten (data/, outputs/poc-daten/)  →  Commit auf main  →  Render baut die Website neu
```

Die Läufe sind GitHub Actions. Einen eigenen Server gibt es nicht. Ohne KI-Schlüssel läuft alles weiter, die Seite nennt dann den Ausfall. Einzelheiten zu Zeitplänen, Fehlern und Veröffentlichung stehen in [`docs/betrieb.md`](docs/betrieb.md).

## Einrichten

1. **Schlüssel:** In GitHub unter *Settings → Secrets and variables → Actions* mindestens `LLM_API_KEY` oder `ANTHROPIC_API_KEY` setzen.
2. **Website:** In Render eine *Static Site* vom Zweig `main` anlegen, Publish Directory `site`, *Auto-Deploy* „On Commit“. Der Build Command steht im Kopf von [`scripts/render_bau.py`](scripts/render_bau.py).

Auf dem eigenen Rechner reicht `make einrichten`, danach prüft `make pruefen` alle Tests.

## Wo was liegt

| Pfad | Inhalt |
|---|---|
| `config/` | Quellen, Geräte, Einstellungen |
| `src/telco_radar/` | das Programm |
| `preise_holen.py`, `src/telco_radar/preise/` | der tägliche Preislauf; seine Ergebnisse liegen in `outputs/poc-daten/` |
| `data/` | gesammelte Daten; nur die Läufe schreiben hier |
| `tests/` | automatische Prüfungen |
