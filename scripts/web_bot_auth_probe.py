"""Gibt die Web-Bot-Auth-Kopfzeilen fuer Cloudflares Pruefstelle aus, eine je
Zeile im Format fuer `curl -H`. Den Abruf macht der Workflow mit curl.

Aufruf: `web_bot_auth_probe.py test` (oeffentlicher Testschluessel aus
RFC 9421 B.1.4) oder `web_bot_auth_probe.py eigen` (WEB_BOT_AUTH_KEY).
Pruefstelle: 401 = richtig gebaut, Schluessel unbekannt; 400 = falsch gebaut;
200 = Schluessel bekannt und Unterschrift gueltig.
"""

import sys
import time

from telco_radar import web_bot_auth as w

PRUEFSTELLE = "https://crawltest.com/cdn-cgi/web-bot-auth"
TESTSCHLUESSEL = "n4Ni-HpISpVObnQMW0wOhCKROaIKqKtW_2ZYb2p9KcU"
TESTAGENT = "https://http-message-signatures-example.research.cloudflare.com"

jetzt = int(time.time())
if sys.argv[1:] == ["test"]:
    kopf = w.kopfzeilen(
        PRUEFSTELLE, jetzt, w.lade_schluessel(TESTSCHLUESSEL), TESTAGENT
    )
else:
    kopf = w.kopfzeilen(PRUEFSTELLE, jetzt)
for name, wert in kopf.items():
    print(f"{name}: {wert}")
