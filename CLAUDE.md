# Telco Radar — Arbeitsgrundlage für Claude-Sitzungen

Höchstens 100 Zeilen, Ordner-CLAUDE.md unter `src/` höchstens 40. Hier stehen nur dauerhaft gültige Regeln, Befehle und Pfade. Eine Lehre wird Prüfung, Typ oder Vertrag, kein neuer Satz. Fachwissen je Bereich steht in `src/telco_radar/collect/`, `collect/geraete/`, `analyze/` und `report/` (je `CLAUDE.md`). Kommentare mit „CLAUDE.md §N“ meinen `git show f6dbf30:CLAUDE.md` (nur mit `grep` durchsuchen).

## Zweck

Automatisches Competitive-Intelligence-System für Vodafone-Manager ohne Technik-Hintergrund: sammelt Meldungen von Netzbetreibern, Fachpresse und Themenquellen, erkennt über den Seen-Store nur wirklich neue, lässt sie von LLM-Agenten bewerten und baut eine deutschsprachige statische Website (Wochenbericht, Promo-Übersicht, Differenzierung, Geräteseite). Jede Aussage verlinkt auf ihre Originalquelle.

## Betrieb

- Website https://telco-radar.onrender.com (Render Static Site; Render baut `site/` beim Deploy selbst mit `scripts/render_bau.py`, Build Command dort im Kopf, `site/` liegt nicht im Repo), Repo https://github.com/Antonio20045/telco_radar (öffentlich, Neustart 02.12.2026 ohne Historie; das alte `telco-radar` hat GitHub gesperrt). GitHub Pages bleibt aus.
- Fremde Bilder (Meldungen, Promo, Differenzierung, KI-Videos) liegen nie im Repo (`.gitignore`); im Repo stehen nur ihre Quellen (`data/state/bild_quellen/`), der Render-Bau holt sie (`scripts/bilder_holen.py`).
- `radar.yml` täglich 11:00 UTC und manuell, `preise-taeglich.yml` täglich 01:17 UTC; beide committen nur Daten. `scripts/render_deploy.sh` wartet danach, bis die Website den gebauten Stand ausliefert (Ablauf in `docs/betrieb.md`). `ci.yml` läuft bei Pull Request gegen `main`, bei `merge_group`, nachts und von Hand; Pflicht-Check ist der Job `test`.
- Render baut jeden Commit auf `main` von selbst, ein Bau kostet rund 4 von 500 kostenlosen Minuten im Monat. Ein Push ist noch keine Veröffentlichung: Den Live-Stand bestätigt nur das ausgelieferte HTML (`curl -L -sS …/index.html`).
- Actions laufen mit Python 3.11 (`.python-version`): keine Syntax erst ab 3.12, etwa Zeilenumbrüche oder gleiche Anführungszeichen in f-String-Feldern.
- Ein Workflow-Push mit `GITHUB_TOKEN` startet keine weiteren Workflows. Ein Job-Timeout heißt in GitHub „cancelled“. Laufzeit steht in `run.phases` im Berichts-JSON.

## Befehle

```bash
make einrichten                  # venv und Playwright-Chromium
make pruefen                     # alle Tests; dauert lange, die CI macht dasselbe
PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_geraete_seite.py
python -m telco_radar.pipeline --no-llm --root .        # E2E ohne Key, verändert data/ und baut site/
python scripts/quellen_zaehlen.py                       # die einzige gültige Quellenzahl
python scripts/pruefe_portal.py                         # Abnahme der gerenderten Seiten
python scripts/schiess_screenshot.py --seite geraete.html   # 1440 px und 390 px
```

Site ohne Crawl und LLM in einen Wegwerfordner (immer mit `cfg`, sonst entsteht still eine halbe Seite):

```bash
PYTHONPATH=src python -c "from pathlib import Path; from telco_radar.config import load_config; \
from telco_radar.report.html import render_site; render_site(Path('/tmp/site'), Path('data/reports'), load_config(Path('.')))"
```

## Ablauf und Prüfung

- Jede Änderung läuft nach dem Skill `aendern`: Plan, Gegenprüfung, Test, Bau, Prüfung, CI, Merge, Website.
- Die einzige Pflichtprüfung ist die CI (Job `test`): alle Tests, dazu Stil, Typen und Importe (`make stil typen importe`). Wer einen Bereich umzieht, trägt ihn im `Makefile` und in `.importlinter` ein. Lokal laufen nur die betroffenen Testdateien. Ein Test wird nie gelöscht oder gelockert, nur damit die CI grün wird.
- `scripts/claude_hooks.py` sperrt Force-Push, `git add .` und das Überspringen von Git-Hooks; große Dateien liest Claude nur mit `limit`. `scripts/waechter_leck.py` läuft vor jedem Bot-Commit und hält Schlüssel und E-Mail-Adressen aus dem Repo.

## Dateikarte

| Pfad | Inhalt |
|---|---|
| `config/*.yaml` | Watchlist, Fachpresse, Themenfelder, Settings, Promo-, Gerätequellen und -katalog, CTM-Fokus; kommen über `load_config()` |
| `src/telco_radar/pipeline.py` | Sammeln → Delta → Analyse → Redaktion → Veröffentlichen |
| `src/telco_radar/collect/` | Abruf fremder Server mit robots.txt, Browser, Sammler der Geräte, Tarife und KI-Seiten |
| `src/telco_radar/meldungen/` | Meldungen: Quellen lesen, Bekanntes aussortieren, Ereignisse bündeln, vorsortieren, bewerten, für uns einordnen, Wettbewerber beschreiben, Bericht schreiben, Themenseiten pflegen |
| `src/telco_radar/analyze/` | KI-Anbindung, Differenzierung, Geräte- und Tarifspeicher |
| `src/telco_radar/lieferzeit/` | Lieferzeiten, Sammeln bis Seite an einem Ort; **Vorbild für Bereiche** |
| `src/telco_radar/aktionen/` | Aktionen der Anbieter („Promo“), Sammeln bis Seite an einem Ort |
| `src/telco_radar/report/` | `render_site()`, Vorlagen, `style.css`, `app.js` (Vanilla JS) |
| `preise_holen.py`, `src/telco_radar/preise/` | Täglicher Preislauf; seine Ergebnisse liegen in `outputs/poc-daten/` |
| `src/telco_radar/tco_model.py` | Rechnung der Geräte-Leitzahl |
| `data/state/`, `data/reports/` | Bot-Daten aus Actions; `site/` ist Bauausgabe, nicht im Repo |

## Harte Regeln

1. `site/` und `data/` werden nie von Hand bearbeitet, nie gelöscht oder gekürzt (`seen.jsonl`!) und Daten aus lokalen Läufen nie committet. Produktionsdaten entstehen nur in Actions; nach einem lokalen Lauf `git restore data` und `site/` neu bauen (`python -m telco_radar.report.bauen --root .`).
2. Keine Secrets, Tokens oder Deploy-Hooks in Dateien, Logs, Commits oder Chat-Ausgaben; sie liegen nur als GitHub-Secrets vor.
3. Zweig pushen, Pull Request gegen `main` öffnen, grüne CI abwarten, `gh pr merge --squash`; das ist Regel, aber technisch nicht erzwungen (Freigabe Antonio, 03.11.2026). `git add` nur mit Dateinamen. Die Bot-Workflows `radar` und `preise-taeglich` pushen ihre Daten weiter direkt auf `main`. Bei einem Bot-Commit `git pull --rebase origin main`, nie force-pushen.
4. Bot-Schutz (403, Captcha, Radware) wird nicht umgangen. Eine JavaScript-Prüfung (202) darf der echte Browser mit ehrlicher Kennung durchlaufen, ohne Tarnung, Proxy oder Captcha-Löser (Antonio, 08.10.2026). robots.txt samt Crawl-delay und Visit-time gilt, IDs werden nie hochgezählt.
5. Keine Bibliotheken oder Skripte von CDNs; JavaScript bleibt Vanilla in `app.js`, Grafiken rechnet der Server.
6. Alles rendert ohne LLM. Fällt eine Stufe aus, nennt die Seite den Ausfall, statt „nichts gefunden“ vorzutäuschen.
7. Jede Zahl auf einer Seite hat einen Test gegen die Daten, mit Gegenprobe. Tests hängen nie vom heutigen Datum ab.
8. Ein Zeitbudget rechnet gegen die Restzeit des Jobs (`timeout-minutes` und `job_frist_sekunden` gemeinsam).
9. Konkurrierende Actions-Läufe nicht starten, laufende nicht abbrechen.
10. 401/403 Autorisierung, 402 kein Guthaben, 429/503/529 Provider-Last; ein Timeout ist kein falscher Schlüssel.
11. Ist ein Wert bei allen Anbietern gleich, ist das zuerst eine Erfassungslücke; vor jeder Aussage an der Anbieterseite prüfen.

## Clean Code

1. Eine Zahl wird an genau einer Stelle berechnet; Seite, Export, Mail und `app.js` lesen dasselbe Feld.
2. IDs aus stabilen Schlüsseln (Katalog, normalisierte URL), nie aus Titeltext.
3. Ein fehlender Wert ist `None` und erscheint als benannte Lücke, nie als 0; `x or None` ist verboten.
4. Ein nicht bestimmbarer Zustand heißt `unbekannt` und fällt aus Vergleichen heraus.
5. Scheitern ist kein leeres Ergebnis: benannte Ausnahme oder `error`-Feld, kein `except` ohne Protokoll und Weitergabe an die Seite.
6. „Nicht gelesen“ ist nicht „leer“: Altern und Ersetzen nur für wirklich gelesene Seiten.
7. Prüfung und Anzeige teilen eine Definition der Sichtbarkeit; Grenzen sind benannte Konstanten im Modul.
8. Neues Verhalten braucht einen Test, der gegen den alten Stand rot wird; Optik prüfen `pruefe_portal.py` und Screenshots.

## Antonios Stil und Abnahme

- Wenig Text, keine Erklär-Unterzeilen; laienverständliche deutsche Begriffe („Meldungen“, nicht „Signale“). Die Website berichtet, sie berät nicht.
- Markenfarben der Anbieter; Vodafone-Rot ist Akzent, keine Fläche. Die wichtigste Zahl ist die größte Schrift ihres Bereichs.
- Abnahme heißt angesehene Screenshots (1440 px und 390 px); grüne Tests sind kein Nachweis, dass eine Seite gut aussieht.
- Autonom arbeiten, selbst verifizieren, Antonio nicht mit Rückfragen löchern. Alles bleibt kostenlos (Actions, Render Free).
