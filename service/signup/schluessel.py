"""Web Bot Auth: der oeffentliche Schluessel von Telco Radar
(`telco_radar.web_bot_auth`). Cloudflare holt ihn hier ab und prueft damit die
Unterschrift jeder Anfrage. Die Antwort ist selbst unterschrieben, wie
Cloudflare es verlangt. Ohne `WEB_BOT_AUTH_KEY`: 404."""

from __future__ import annotations

import time

from fastapi import APIRouter, Request, Response

from telco_radar import web_bot_auth

router = APIRouter()


@router.get(web_bot_auth.VERZEICHNIS_PFAD)
def schluesselverzeichnis(anfrage: Request) -> Response:
    """JWKS mit Unterschrift ueber den Host der Anfrage."""
    schluessel = web_bot_auth.lade_schluessel()
    if schluessel is None:
        return Response(status_code=404)
    host = anfrage.headers.get("host", "").split(",")[0].strip()
    inhalt, kopf = web_bot_auth.verzeichnis(host, schluessel, int(time.time()))
    return Response(content=inhalt, headers=kopf, media_type=kopf["Content-Type"])
