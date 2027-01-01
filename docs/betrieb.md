# Betrieb: Seitenaufbau, Exit-Codes, Deploy-Prüfung

## Seitenaufbau (`report.bauen`, `render_site`)
- `render_site()` liefert eine Liste von `Ausfall` (`teil`, `grund`). Leer = alles gebaut.
- `python -m telco_radar.report.bauen --root .` schreibt bei gebauter Seite `gerendert=true` in `GITHUB_OUTPUT`, druckt `AUSFALL <teil>: <grund>` auf stderr.
- Exit 0: alles gebaut. Exit 3: gebaut, aber mit benannten Ausfällen. Exit 1: Ausnahme (ohne `gerendert=true`).

## Pipeline-Exit-Codes (`telco_radar.pipeline`)
- 0 ok, 1 Pipeline gescheitert, 3 Pipeline fertig (State, Bericht, Seite, Versand), aber Teile der Seite fehlen.

## radar.yml
- „Run pipeline“ setzt bei Exit 3 `render_ausfall=true` und endet rot.
- „Commit“ und „Confirm live HTML“ laufen bei Erfolg oder `render_ausfall`; die Live-Prüfung nur nach erfolgreichem Commit.

## Deploy-Prüfung (`scripts/render_deploy.sh <seite>`)
- Vorbedingung: die lokale, eben committete `site/<seite>` trägt das heutige UTC-Datum, `geraete.html` das Datum der Preis-Tabelle.
- Render baut jeden Commit auf `main` von selbst. Einen Deploy-Hook gibt es nicht mehr: Er hat denselben Stand ein zweites Mal gebaut, und im Dezember 2026 waren die 500 Bauminuten auch deshalb nach neun Tagen verbraucht. Neu bauen ohne Commit geht im Render-Konto mit „Manual Deploy“.
- Höchstens 48 Runden à 15 s: Live-Seite (`curl -L`, je Abruf höchstens 10 s) muss byte-gleich (md5) mit der lokalen Seite sein und das Datum tragen. Sonst rot; ein älterer Stand mit demselben Datum zählt nicht.
- Schlimmster Fall rund 20 min (48 × (15 + 10) s). Kein `continue-on-error`.
- Auch ein Push mit `GITHUB_TOKEN` startet den Bau bei Render, aber keinen anderen Workflow.

## CI
- `ci.yml` läuft bei Pull Request gegen `main`, bei `merge_group`, von Hand (`workflow_dispatch`) und nachts (`schedule`, 90 min); Pflicht-Check ist der Job `test`, inklusive der Chromium-Browsertests. Zweig pushen, PR gegen `main` öffnen, grüne CI abwarten, `gh pr merge --squash` — das ist Regel, aber technisch nicht erzwungen (Freigabe Antonio, 03.11.2026). Die volle Testsuite läuft in der CI, lokal nur die betroffenen Testdateien. Die Bot-Workflows `radar` und `preise-taeglich` pushen ihre Daten weiter direkt auf `main`.

## Preise (`preise-taeglich.yml`, täglich 01:17 UTC)
- `preise_holen.py` holt die Preise, baut `outputs/poc-daten/tabelle-alle.csv`, prüft sie am Tor (`outputs/poc-daten/teile/tor.py`) und baut die Seite. Dauer rund drei Stunden, Job-Timeout 300 min.
- `scripts/daten_ablegen.sh` committet nur `outputs/poc-daten/` und holt vor dem Push den neuesten Stand. Nur wenn neue Daten abgelegt sind, startet der Lauf `publish-site.yml`.
- Scheitert ein Leser oder hält das Tor einen Anbieter zurück, behält nur dieser seinen letzten Stand samt altem Datum; der Lauf veröffentlicht die anderen und endet rot (Exit 3 von `preise_holen.py`). Exit 1 heißt: nichts Brauchbares, nichts abgelegt.
- Einzelne Zeilen, deren Wegfall oder Preissprung der Shop nicht belegt, bleiben höchstens 7 Tage mit altem Datum stehen. Verliert ein Anbieter über 30 % seiner Zeilen an einem Tag, gilt kein gemeldeter Wegfall, und der Lauf endet rot.
- Nennt die Telekom-Liste eine andere Modellzahl als `outputs/poc-daten/tor-soll-telekom.json`, bleibt die Telekom auf altem Stand, bis die Datei erneuert ist.
- Der Prüfbericht des letzten Laufs steht in `outputs/poc-daten/tor-bericht.md`.

## Radar-Lauf (`radar.yml`)
- Job-Timeout 180 min. Stufen nach dem Kernlauf (Übersetzung) rechnen ihr Budget gegen die Restzeit des Jobs abzüglich der Reserve fürs Veröffentlichen; eine angebrochene Reserve heißt: nicht anfangen.
- Sammelphase: harte Frist je Quelle 75 s (eine tote Quelle kostete ohne Frist über 300 s), höchstens 4 Headless-Browser gleichzeitig (Runner mit zwei Kernen), Host-Drosselung je Host.
- Zertifikate kommen aus dem `certifi`-Bündel, weil sich der Speicher des Runner-Images ohne Projektänderung ändert.
- Leeres LLM-Guthaben (402) darf ungelesene Meldungen nicht in den Seen-Store schreiben. Der Kostenzähler warnt nur; harte Grenze ist das Guthaben beim Anbieter. `LLM_API_KEY` gilt für alle OpenAI-kompatiblen Anbieter, der Anthropic-Schlüssel bleibt als Rückfall gesetzt.
- Der Versand läuft ganz zuletzt; Mail fest montags.

## Newsletter
- Verschickt wird noch nichts. `src/telco_radar/newsletter/` baut aus dem Bericht die Mail; den Versand übernimmt Power Automate. Ansehen: `PYTHONPATH=src python scripts/preview_newsletter.py`.
