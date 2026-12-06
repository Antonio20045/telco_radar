"""Prueft die Web-Bot-Auth-Unterschrift gegen Cloudflares Pruefstelle.

Mit dem oeffentlichen Testschluessel aus RFC 9421 (B.1.4), den Cloudflare
kennt, muss die Pruefstelle 200 melden. Mit unserem eigenen Schluessel
(WEB_BOT_AUTH_KEY) meldet sie 401, solange er nicht registriert ist; 400
hiesse: Unterschrift falsch gebaut.
"""
import os
import sys

import httpx

sys.path.insert(0, "src")
from telco_radar import web_bot_auth as w  # noqa: E402

PRUEFSTELLE = "https://crawltest.com/cdn-cgi/web-bot-auth"
TESTSCHLUESSEL = "n4Ni-HpISpVObnQMW0wOhCKROaIKqKtW_2ZYb2p9KcU"
TESTAGENT = "https://http-message-signatures-example.research.cloudflare.com"


def frage(name, kopf):
    r = httpx.get(PRUEFSTELLE, headers={"User-Agent": "TelcoRadar/1.0", **kopf}, timeout=20)
    print(f"{name}: HTTP {r.status_code} {r.text[:200]!r}")
    return r.status_code


ohne = frage("ohne Unterschrift", {})
test = frage("RFC-Testschluessel", w.kopfzeilen(PRUEFSTELLE, w.lade_schluessel(TESTSCHLUESSEL), TESTAGENT))
if os.environ.get(w.UMGEBUNG):
    frage("eigener Schluessel", w.kopfzeilen(PRUEFSTELLE))
# 401 = richtig gebaut, Schluessel (noch) unbekannt; 400 = falsch gebaut.
sys.exit(0 if test in (200, 401) else 1)
