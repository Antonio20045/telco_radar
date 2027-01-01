# Betrieb: Seitenaufbau, Exit-Codes, Deploy-Prüfung

## Seitenaufbau (`report.bauen`, `render_site`)
- `render_site()` liefert eine Liste von `Ausfall` (`teil`, `grund`). Leer = alles gebaut.
- `python -m telco_radar.report.bauen --root .` schreibt bei gebauter Seite `gerendert=true` in `GITHUB_OUTPUT`, druckt `AUSFALL <teil>: <grund>` auf stderr.
- Exit 0: alles gebaut. Exit 1: Ausfälle (Seite gebaut) oder Ausnahme (dann ohne `gerendert=true`).

## Pipeline-Exit-Codes (`telco_radar.pipeline`)
- 0 ok, 1 Pipeline gescheitert, 3 Pipeline fertig (State, Bericht, Seite, Versand), aber Teile der Seite fehlen.

## radar.yml
- „Run pipeline“ setzt bei Exit 3 `render_ausfall=true` und endet rot.
- „Commit“ und „Confirm live HTML“ laufen bei Erfolg oder `render_ausfall`; die Live-Prüfung nur nach erfolgreichem Commit.
- Der Newsletter-Schritt läuft nur bei vollem Erfolg.

## geraete.yml
- „Render site“ ist rot bei Ausfällen; „Commit site“ und Hook laufen bei `gerendert=true`.
- Der Neuaufbau nach verlorenem Push-Rennen toleriert Exit 1 (Ausfälle), bricht nur ohne `gerendert=true` ab.

## Deploy-Prüfung (`scripts/render_deploy.sh <seite>`)
- Vorbedingung: die lokale, eben committete `site/<seite>` trägt das heutige UTC-Datum, `geraete.html` das Datum der Preis-Tabelle.
- Render baut jeden Commit auf `main` von selbst. Einen Deploy-Hook gibt es nicht mehr: Er hat denselben Stand ein zweites Mal gebaut, und im Dezember 2026 waren die 500 Bauminuten auch deshalb nach neun Tagen verbraucht. Neu bauen ohne Commit geht im Render-Konto mit „Manual Deploy“.
- Höchstens 48 Runden à 15 s: Live-Seite (`curl -L`, je Abruf höchstens 10 s) muss byte-gleich (md5) mit der lokalen Seite sein und das Datum tragen. Sonst rot; ein älterer Stand mit demselben Datum zählt nicht.
- Schlimmster Fall rund 20 min (48 × (15 + 10) s). Kein `continue-on-error`.
- Auch ein Push mit `GITHUB_TOKEN` startet den Bau bei Render, aber keinen anderen Workflow.

## CI
- `ci.yml` läuft bei Pull Request gegen `main`, bei `merge_group`, von Hand (`workflow_dispatch`) und nachts (`schedule`, 90 min); Pflicht-Check ist der Job `test`, inklusive der Chromium-Browsertests. Zweig pushen, PR gegen `main` öffnen, grüne CI abwarten, `gh pr merge --squash` — das ist Regel, aber technisch nicht erzwungen (Freigabe Antonio, 03.11.2026). Lokal prüft `pruefleiter --vor-push` nur noch die schnellen, statischen Stufen (Wächter, Lint, Typen, Schichten); die volle Testsuite läuft in der CI, lokal bei Bedarf einzelne Testdateien ohne Browser-Marker. Die nächtlichen Bot-Workflows (geraete, klick, golden, newsletter_stats, publish-site, radar) pushen weiter normal (Fast-Forward) direkt auf `main`.

## Geräte-Nachtlauf (`geraete.yml`, täglich 02:17 UTC)
- Läuft im Besuchsfenster zweier Händler (robots.txt `Visit-time` 0200–0800, medimax.de, ep.de); das Fenster gilt je Abruf mit der Uhr des Abrufs, auch für Nachbearbeitungs-Haken. Ein Anbieteranteil endet spätestens 10 s vor dem Fensterende.
- Zeitbudget: Standard 900 s, der Workflow übergibt `FRIST_TAGESLAUF` = 1500 s; jeder ausstehende Anbieter behält mindestens 120 s. mobilcom-debitel wird am Budget oft nicht fertig; Teilläufe zählen als Messtermin, nicht als Lauf.
- Der Bestand wird vor Bündel- und Referenzstufe gespeichert; ein Fehler danach kostet keinen Messtag (ein Messtag ist nicht nachholbar, ein Maßstab schon).
- Quellentod meldet der Lauf auf drei Wegen: Actions-Log, Quellenseite, Mail. Abdeckungsmail: kein Messtag im Bestand ist rot; Mailkanal ohne Secrets ist nur `::warning`; eingerichteter Kanal mit gescheiterter Zustellung ist rot.
- Die Geräteseite rendert täglich, `render_site` bekommt als `heute` aber den Tag des jüngsten Radar-Berichts; Frische-Bezug ist der spätere von Berichtstag und `updated` des Bündel-Stores.
- Abrufe gehen mit der Kennung `TelcoRadar/1.0`; ein Anbieter-Override gilt auch für robots.txt. Aus Actions antwortet die Telekom-Tarifseite mit einer 202-Challenge. Nach 403/406, 429 oder einer 503-Challenge wechselt `fetch` weder Kennung noch Kopfzeilen (eine Anfrage, danach Abbruch; 429 nur einmal bei `Retry-After` ≤ 60 s). Achtung: `http.user_agent` in `config/settings.yaml` ist derzeit eine Browser-Kennung, nicht `TelcoRadar/1.0`.

## Belege-Job (`klick.yml`, Job `belege`)
- Ein Upload je (Gerät, Anbieter, Tag) statt je Preis: Bildbögen (`beleg_bogen`, 22.11.2026: 1659 Preisbilder = 240 Bögen, dazu 161 Folgebilder). Grund: der `GITHUB_TOKEN` hat rund 1000 Aufrufe je Stunde und Repo für alle Workflows, ein Anhang ist ein Aufruf; die Gegenprobe (rund 2700 bis 3500 Bilder am Tag) teilt dieses Limit.
- Vor jedem Paket liest der Job die restlichen Aufrufe (`gh api rate_limit`, zählt selbst nicht) und hört unter `RESERVE_AUFRUFE` auf; der Rest steht in der Bilanz als „nicht veröffentlicht (Ratenlimit)“, der Job endet mit Exit 1. Auch ein „secondary rate limit“ (HTTP 403) beendet den Lauf sofort, ohne Wiederholung; ist das Limit nicht lesbar, steht „Limit nicht lesbar, Reserve ungeprüft“ im Protokoll. Bögen und Release tragen den Messtag des Klick-Ergebnisses, nicht die Uhr. Ein Preisbild mit dunklem Kopfband über mehr als 30 % der Höhe (fester Seitenkopf verdeckt den Preis) wird kein Streifen („Preis im Bild verdeckt“ im Protokoll); der Klick-Crawler rollt den Preisbereich seit dem 22.11.2026 unter die feste Kopfzeile, bevor er fotografiert. Nachholen: Job `belege` des Laufs nach der vollen Stunde wiederholen (`gh run rerun <Lauf> --job <belege>`, das Artefakt lebt 2 Tage); schon veröffentlichte Dateien lädt er nicht erneut hoch. Ein späterer Klick-Lauf holt Bilder früherer Läufe nicht nach.
- Archiv (23.11.2026): kein Beleg wird gelöscht (`beleg_regeln`). `scripts/belege_manifest.py` (Geräte-Job) liest nur die jüngsten Tage (`FRISCH_TAGE`) und schreibt je Tag nach `data/state/geraete_lauf/belege/` eine Datei, die nie überschrieben wird; der Schritt „Commit state“ nimmt sie mit `git add data/state/geraete_lauf` mit, ohne Workflow-Änderung. Grenzen: 1000 Anhänge je Release (je Tag Teile ab 900), Lesen und Hochladen zählen gegen das Stundenlimit, nicht das Archiv.

## Radar-Lauf (`radar.yml`)
- Job-Timeout 50 min, Kernlauf rund 27 min. Der Geräteradar läuft nur im eigenen Job `geraete.yml`, nicht im Wochenlauf. Stufen nach dem Kernlauf (Übersetzung) rechnen ihr Budget gegen die Restzeit des Jobs abzüglich der Reserve fürs Veröffentlichen; eine angebrochene Reserve heißt: nicht anfangen.
- Sammelphase: harte Frist je Quelle 75 s (eine tote Quelle kostete ohne Frist über 300 s), höchstens 4 Headless-Browser gleichzeitig (Runner mit zwei Kernen), Host-Drosselung je Host.
- Zertifikate kommen aus dem `certifi`-Bündel, weil sich der Speicher des Runner-Images ohne Projektänderung ändert.
- Leeres LLM-Guthaben (402) darf ungelesene Meldungen nicht in den Seen-Store schreiben. Der Kostenzähler warnt nur; harte Grenze ist das Guthaben beim Anbieter. `LLM_API_KEY` gilt für alle OpenAI-kompatiblen Anbieter, der Anthropic-Schlüssel bleibt als Rückfall gesetzt.
- Der Versand läuft ganz zuletzt; Mail fest montags.

## Anmeldedienst und Newsletter
- Der Anmeldedienst ist ein eigener Render-Dienst neben der Static Site; jeder Formularaufruf ist cross-origin. Stimmt `SITE_BASE_URL` im Dienst nicht, fehlt `Access-Control-Allow-Origin` still und das Formular ist tot; `/gesund` zeigt die erlaubten Herkünfte. Bestätigungs- und Abmeldelinks zeigen auf den Dienst, nicht auf die Website.
- Die IP-Bremse des Dienstes ist nach jedem Spin-down leer; die 24-Stunden-Sperre je Adresse prüft `doi.yml` im Store. Die Bestätigungsseite antwortet sofort, `doi.yml` ist wiederholbar.
- Brevo: Tageslimit 300 (Wächter bei 280), 30 Mails je Minute; 429 und 5xx werden wiederholt, übrige 4xx nicht. Soft Bounces schalten nach fünf in Folge ab, Hard Bounce und Beschwerde sofort; der Bounce-Abgleich merkt sich den letzten Zeitpunkt.
- Der Versand schreibt und pusht den Plan vor der ersten Mail (Wiederanlauf nach Runner-Absturz) und gibt in Actions `::add-mask::` aus.
