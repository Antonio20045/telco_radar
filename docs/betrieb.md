# Betrieb: Seitenaufbau, Exit-Codes, Deploy-Prüfung

## Seitenaufbau (`report.bauen`, `render_site`)
- `render_site()` liefert eine Liste von `Ausfall` (`teil`, `grund`). Leer = alles gebaut.
- `python -m telco_radar.report.bauen --root .` schreibt bei gebauter Seite `gerendert=true` in `GITHUB_OUTPUT`, druckt `AUSFALL <teil>: <grund>` auf stderr.
- Exit 0: alles gebaut. Exit 1: Ausfälle (Seite gebaut) oder Ausnahme (dann ohne `gerendert=true`).

## Pipeline-Exit-Codes (`telco_radar.pipeline`)
- 0 ok, 1 Pipeline gescheitert, 3 Pipeline fertig (State, Bericht, Seite, Versand), aber Teile der Seite fehlen.

## radar.yml
- „Run pipeline“ setzt bei Exit 3 `render_ausfall=true` und endet rot.
- „Commit“ und „Render-Hook“ laufen bei Erfolg oder `render_ausfall`; der Hook nur nach erfolgreichem Commit.
- Der Newsletter-Schritt läuft nur bei vollem Erfolg.

## geraete-methode.yml (täglich 01:23 UTC)
- Ein Job je Anbieter aus `config/geraete_methode.yaml` (höchstens 3 gleichzeitig, je 60 min, Job-Timeout 75 min): `scripts/geraete_methode.py` liest ab der Startseite alle Geräte und Kombinationen, die in die Zeit passen; die Reihenfolge der Geräte wechselt täglich. Echtes Chromium, ehrliche Kennung, robots.txt gilt. Bot-Schutz wird nicht umgangen; wird schon robots.txt abgewiesen, meldet das Protokoll „Bot-Schutz“. Stand 06.12.2026 sperrt 1&1 die GitHub-Server; MediaMarkt und Saturn werden über ihre gemeinsame Tarifseite tarife.mediamarkt.de gelesen.
- Je Gerät: die KI zitiert den Kostenkasten einmal, der Code liest ihn für die weiteren Kombinationen, eine KI-Frage ordnet bis zu 10 Kästen zu. Belegt heißt: mindestens ein Betrag, jeder Betrag steht im Kasten oder in den gewählten Optionen. Der Stand wird nach jedem Gerät gesichert.
- KI: Kimi über NVIDIA (`LLM_API_KEY`), Ausweich Mistral Large über das zweite NVIDIA-Konto (`LLM_API_KEY_2`). Ist die KI besetzt, wartet das Skript (4 Versuche, 90 s). Nie zwei Läufe gleichzeitig auf einem Schlüssel.
- Jeder Job lädt nur seinen eigenen Ordner hoch; der Job `sammeln` legt die Tagesdateien nach `data/state/geraete_methode/<datum>/`, committet, baut die Seite und prüft sie live (`render_deploy.sh geraete.html`).

## Deploy-Prüfung (`scripts/render_deploy.sh <seite>`)
- Vorbedingung: die lokale, eben committete `site/<seite>` trägt das heutige UTC-Datum.
- Hook höchstens 3 Versuche (200/201/202 gelten als angenommen); dreimal abgelehnt ist rot.
- Danach 10 Runden à 15 s: Live-Seite (`curl -L`, je Abruf höchstens 10 s) muss byte-gleich (md5) mit der lokalen Seite sein und das Datum tragen. Sonst rot; ein älterer Stand mit demselben Datum zählt nicht.
- Schlimmster Fall rund 325 s, unter `veroeffentlichung_reserve_sekunden` (420). Kein `continue-on-error`.
- Ein Push mit `GITHUB_TOKEN` startet keinen Deploy; `deploy.yml` gibt es nicht mehr.

## CI
- `ci.yml` läuft bei Pull Request gegen `main`, bei `merge_group`, von Hand (`workflow_dispatch`) und nachts (`schedule`, 90 min); Pflicht-Check ist der Job `test`, inklusive der Chromium-Browsertests. Zweig pushen, PR gegen `main` öffnen, grüne CI abwarten, `gh pr merge --squash` — das ist Regel, aber technisch nicht erzwungen (Freigabe Antonio, 03.11.2026). Lokal prüft `pruefleiter --vor-push` nur noch die schnellen, statischen Stufen (Wächter, Lint, Typen, Schichten); die volle Testsuite läuft in der CI, lokal bei Bedarf einzelne Testdateien ohne Browser-Marker. Die Bot-Workflows (geraete-methode, golden, newsletter_stats, publish-site, radar) pushen weiter normal (Fast-Forward) direkt auf `main`.

## Radar-Lauf (`radar.yml`)
- Job-Timeout 50 min, Kernlauf rund 27 min. Gerätepreise laufen nur im eigenen Job `geraete-methode.yml`, nicht im Wochenlauf. Stufen nach dem Kernlauf (Übersetzung) rechnen ihr Budget gegen die Restzeit des Jobs abzüglich der Reserve fürs Veröffentlichen; eine angebrochene Reserve heißt: nicht anfangen.
- Sammelphase: harte Frist je Quelle 75 s (eine tote Quelle kostete ohne Frist über 300 s), höchstens 4 Headless-Browser gleichzeitig (Runner mit zwei Kernen), Host-Drosselung je Host.
- Zertifikate kommen aus dem `certifi`-Bündel, weil sich der Speicher des Runner-Images ohne Projektänderung ändert.
- Leeres LLM-Guthaben (402) darf ungelesene Meldungen nicht in den Seen-Store schreiben. Der Kostenzähler warnt nur; harte Grenze ist das Guthaben beim Anbieter. `LLM_API_KEY` gilt für alle OpenAI-kompatiblen Anbieter, der Anthropic-Schlüssel bleibt als Rückfall gesetzt.
- Der Versand läuft ganz zuletzt; Mail fest montags.

## Anmeldedienst und Newsletter
- Der Anmeldedienst ist ein eigener Render-Dienst neben der Static Site; jeder Formularaufruf ist cross-origin. Stimmt `SITE_BASE_URL` im Dienst nicht, fehlt `Access-Control-Allow-Origin` still und das Formular ist tot; `/gesund` zeigt die erlaubten Herkünfte. Bestätigungs- und Abmeldelinks zeigen auf den Dienst, nicht auf die Website.
- Die IP-Bremse des Dienstes ist nach jedem Spin-down leer; die 24-Stunden-Sperre je Adresse prüft `doi.yml` im Store. Die Bestätigungsseite antwortet sofort, `doi.yml` ist wiederholbar.
- Brevo: Tageslimit 300 (Wächter bei 280), 30 Mails je Minute; 429 und 5xx werden wiederholt, übrige 4xx nicht. Soft Bounces schalten nach fünf in Folge ab, Hard Bounce und Beschwerde sofort; der Bounce-Abgleich merkt sich den letzten Zeitpunkt.
- Der Versand schreibt und pusht den Plan vor der ersten Mail (Wiederanlauf nach Runner-Absturz) und gibt in Actions `::add-mask::` aus.
