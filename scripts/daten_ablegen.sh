#!/usr/bin/env bash
# Neue Preisdaten ablegen (Schritt „Neue Daten ablegen" im Tages-Lauf).
#
# Der Lauf dauert rund drei Stunden; in der Zeit kann main weitergehen
# (z. B. ein Merge). Ein bloßes `git push` scheitert dann am
# Non-Fast-Forward und die Tagesdaten sind verloren (13.12.2026:
# Lauf #5 tor-grün, Daten-Commit 9017e90 am Push gescheitert, weil
# Merge 98a764e main bewegt hatte). Deshalb: vor dem Push den
# aktuellen Stand holen und den Daten-Commit darauf rebased. Die
# Daten-Dateien unter outputs/poc-daten/ kollidieren praktisch nie
# mit Code-Änderungen. Bewegt sich main währenddessen noch einmal,
# ein Wiederholungsversuch nach erneutem Holen - danach laut
# scheitern. Bei echtem Konflikt (dieselbe Daten-Datei geändert)
# ebenfalls laut scheitern, nie überschreiben.
set -u

zweig="${GITHUB_REF_NAME:-main}"

# Dem Workflow melden, ob wirklich neue Daten abgelegt wurden: Nur
# dann löst der Tages-Job die Veröffentlichung aus (der Push mit
# GITHUB_TOKEN löst selbst keine Workflows aus, 16.12.2026).
ausgabe() {
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    echo "abgelegt=$1" >> "$GITHUB_OUTPUT"
  fi
}

git config user.name "telco-radar-bot"
git config user.email "actions@users.noreply.github.com"
git add outputs/poc-daten/
if git diff --cached --quiet; then
  echo "Keine neuen Daten - nichts abzulegen."
  ausgabe false
  exit 0
fi
git commit -m "preise: Stand $(date -u +%Y-%m-%d)" || exit 1

versuch=1
while [ "$versuch" -le 2 ]; do
  if ! git fetch origin "$zweig"; then
    echo "FEHLER: aktueller Stand von $zweig nicht holbar." >&2
    exit 1
  fi
  if ! git rebase "origin/$zweig"; then
    git rebase --abort
    echo "FEHLER: Daten-Commit kollidiert mit $zweig - nichts abgelegt, nichts überschrieben." >&2
    exit 1
  fi
  if git push origin "HEAD:$zweig"; then
    echo "Neue Daten auf $zweig abgelegt (Versuch $versuch)."
    ausgabe true
    exit 0
  fi
  echo "$zweig hat sich während des Ablegens bewegt - Versuch $versuch von 2 gescheitert."
  versuch=$((versuch + 1))
done
echo "FEHLER: Daten auch nach Wiederholung nicht ablegbar - Tagesdaten nicht auf $zweig." >&2
exit 1
