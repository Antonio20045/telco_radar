#!/usr/bin/env bash
# Einmalig auf dem Mac: erzeugt den Web-Bot-Auth-Schluessel von Telco Radar,
# traegt ihn als GitHub-Secret WEB_BOT_AUTH_KEY ein und legt ihn in die
# Zwischenablage, damit er in Render (Dienst telco-radar-signup ->
# Environment -> WEB_BOT_AUTH_KEY) eingefuegt werden kann. Der Schluessel
# erscheint nie im Terminal und wird nirgends gespeichert.
# Aufruf: bash scripts/web_bot_auth_einrichten.sh
set -euo pipefail
REPO="Antonio20045/telco_radar"

command -v gh >/dev/null || { echo "gh fehlt (brew install gh)"; exit 1; }
if gh secret list -R "$REPO" | grep -q '^WEB_BOT_AUTH_KEY'; then
  echo "WEB_BOT_AUTH_KEY ist schon gesetzt. Neu erzeugen macht den alten Schluessel ungueltig."
  read -r -p "Trotzdem neu erzeugen? (j/N) " ok
  [ "$ok" = "j" ] || exit 0
fi
python3 -c "import cryptography" 2>/dev/null || python3 -m pip install --user -q cryptography

SCHLUESSEL=$(python3 - <<'PY'
import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
roh = Ed25519PrivateKey.generate().private_bytes(
    serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
print(base64.urlsafe_b64encode(roh).rstrip(b"=").decode())
PY
)
printf '%s' "$SCHLUESSEL" | gh secret set WEB_BOT_AUTH_KEY -R "$REPO"
printf '%s' "$SCHLUESSEL" | pbcopy
unset SCHLUESSEL
echo "Fertig: GitHub-Secret WEB_BOT_AUTH_KEY gesetzt, Schluessel liegt in der Zwischenablage."
echo "Jetzt in Render: telco-radar-signup -> Environment -> Add -> Name WEB_BOT_AUTH_KEY,"
echo "Wert mit Cmd+V einfuegen -> Save. Danach die Zwischenablage mit etwas anderem ueberschreiben."
