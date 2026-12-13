#!/usr/bin/env bash
set -u
seite="${1:?Seite fehlt (z. B. index.html)}"
# Render baut site/ seit 04.12.2026 selbst; nach einem Radarlauf dauert das
# rund 9 min (04.12.: Hook 21:02, live 21:11). 48 x 15 s = 12 min.
runden="${PRUEFE_RUNDEN:-48}"
pause="${PRUEFE_PAUSE:-15}"
frist="${CURL_FRIST:-10}"
basis="${LIVE_BASIS:-https://telco-radar.onrender.com}"
lokal="${LOKALE_SEITE:-site/$seite}"

if [ -z "${HOOK:-}" ]; then
  echo "RENDER_DEPLOY_HOOK nicht gesetzt - kein Deploy moeglich."; exit 1
fi
[ -f "$lokal" ] || { echo "Lokale Seite $lokal fehlt."; exit 1; }
soll=$(md5sum < "$lokal" | cut -d' ' -f1)
# Datumspruefung: Die Geraeteseite muss das Datum der eingecheckten
# Preis-Tabelle tragen (zusammenfassung-alle.json, Feld abgerufen_am),
# nicht den Kalendertag - sonst blockiert Mitternacht UTC die neueste
# Tabelle (Tabelle 12.12., Pruefung 13.12. verlangte 2026-12-13).
# Alte Staende faengt sie weiter: Seite 09.12. gegen Tabelle 12.12.
# ist rot. Andere Seiten (index.html, Tagesbericht) tragen weiter
# das Tagesdatum. Fehlt die Zusammenfassung oder das Feld, bricht
# der Deploy laut ab statt zu raten.
zusammenfassung="${ZUSAMMENFASSUNG:-outputs/poc-daten/zusammenfassung-alle.json}"
if [ "$seite" = "geraete.html" ]; then
  datum=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["abgerufen_am"])' "$zusammenfassung" 2>/dev/null)
  case "$datum" in
    [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;;
    *) echo "Tabellendatum aus $zusammenfassung nicht lesbar - kein Deploy."; exit 1 ;;
  esac
else
  datum=$(date -u +%Y-%m-%d)
fi
grep -q "$datum" "$lokal" || { echo "$lokal traegt $datum nicht."; exit 1; }

sleep "${HOOK_VORLAUF:-15}"
angenommen=0
for versuch in 1 2 3; do
  code=$(curl -s --max-time "$frist" -o /dev/null -w "%{http_code}" -X POST "$HOOK")
  if [ "$code" = "200" ] || [ "$code" = "201" ] || [ "$code" = "202" ]; then
    echo "Render deploy angenommen (HTTP $code)"; angenommen=1; break
  fi
  echo "Render-Hook HTTP $code (Versuch $versuch/3)"
  sleep "$pause"
done
[ "$angenommen" -eq 1 ] || { echo "Render-Hook dreimal abgelehnt."; exit 1; }

abruf=$(mktemp)
for runde in $(seq 1 "$runden"); do
  curl -L -sS --max-time "$frist" -o "$abruf" "$basis/$seite" || : > "$abruf"
  ist=$(md5sum < "$abruf" | cut -d' ' -f1)
  if [ "$ist" = "$soll" ] && grep -q "$datum" "$abruf"; then
    echo "Live: $seite ist der gebaute Stand und traegt $datum (Runde $runde)"; exit 0
  fi
  echo "Live: $seite noch nicht der gebaute Stand vom $datum (Runde $runde/$runden)"
  sleep "$pause"
done
echo "Live-Seite $seite zeigt den gebauten Stand vom $datum nicht - Deploy nicht bestaetigt."; exit 1
