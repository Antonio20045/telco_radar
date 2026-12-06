"""Web Bot Auth: Telco Radar weist sich mit einer Unterschrift aus.

Warum (06.12.2026, Antonio): 1&1 sperrt Anfragen aus Rechenzentren mit einer
Cloudflare-Pruefung, auch robots.txt. Cloudflare laesst "verifizierte Bots"
durch, wenn die Seite das zulaesst. Verifiziert wird ueber eine Unterschrift
nach RFC 9421 (HTTP Message Signatures) mit einem Ed25519-Schluessel, dessen
oeffentlicher Teil unter `/.well-known/http-message-signatures-directory`
liegt. Das ist das Gegenteil von Tarnung: jede Anfrage sagt beweisbar, dass
sie von Telco Radar kommt. Vorgabe:
https://developers.cloudflare.com/bots/reference/bot-verification/web-bot-auth/

Der private Schluessel kommt nur aus der Umgebung (`WEB_BOT_AUTH_KEY`, PEM
oder 32 Byte als base64/base64url), nie aus einer Datei im Repo. Fehlt er,
liefert `kopfzeilen` ein leeres dict: dann wird unsigniert abgefragt wie
bisher, nichts bricht.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from collections.abc import Callable
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

UMGEBUNG = "WEB_BOT_AUTH_KEY"
AGENT_URL = os.environ.get(
    "WEB_BOT_AUTH_AGENT", "https://telco-radar-signup.onrender.com"
)
VERZEICHNIS_PFAD = "/.well-known/http-message-signatures-directory"
VERZEICHNIS_TYP = "application/http-message-signatures-directory+json"
GUELTIG_SEKUNDEN = 60


def _b64url(daten: bytes) -> str:
    return base64.urlsafe_b64encode(daten).rstrip(b"=").decode("ascii")


def _b64url_dekodieren(text: str) -> bytes:
    text = text.strip().replace("+", "-").replace("/", "_")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def lade_schluessel(roh: str | None = None) -> Ed25519PrivateKey | None:
    """Privater Schluessel aus `roh` oder der Umgebung; None, wenn keiner da ist."""
    roh = (os.environ.get(UMGEBUNG, "") if roh is None else roh).strip()
    if not roh:
        return None
    if "BEGIN" in roh:
        schluessel = serialization.load_pem_private_key(roh.encode(), password=None)
        if not isinstance(schluessel, Ed25519PrivateKey):
            raise ValueError(f"{UMGEBUNG} ist kein Ed25519-Schluessel")
        return schluessel
    return Ed25519PrivateKey.from_private_bytes(_b64url_dekodieren(roh))


def oeffentlich_x(schluessel: Ed25519PrivateKey) -> str:
    """Oeffentlicher Schluessel als base64url ohne Auffuellung (JWK `x`)."""
    roh = schluessel.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return _b64url(roh)


def jwk(schluessel: Ed25519PrivateKey) -> dict:
    """Der oeffentliche Schluessel als JWK, ohne privaten Teil `d`."""
    return {"kty": "OKP", "crv": "Ed25519", "x": oeffentlich_x(schluessel)}


def keyid(schluessel: Ed25519PrivateKey) -> str:
    """JWK-Thumbprint nach RFC 7638: SHA-256 ueber die Pflichtfelder in
    lexikographischer Reihenfolge, ohne Leerzeichen."""
    k = jwk(schluessel)
    kanon = json.dumps(
        {"crv": k["crv"], "kty": k["kty"], "x": k["x"]}, separators=(",", ":")
    )
    return _b64url(hashlib.sha256(kanon.encode()).digest())


def authority(url: str) -> str:
    """`@authority` nach RFC 9421: Host klein, Standardport weggelassen."""
    teile = urlsplit(url)
    host = (teile.hostname or "").lower()
    port = teile.port
    if port and not (
        (teile.scheme == "https" and port == 443)
        or (teile.scheme == "http" and port == 80)
    ):
        return f"{host}:{port}"
    return host


def _parameter(
    komponenten: str, schluessel: Ed25519PrivateKey, tag: str, jetzt: int, dauer: int
) -> str:
    return (
        f'({komponenten});created={jetzt};keyid="{keyid(schluessel)}"'
        f';alg="ed25519";expires={jetzt + dauer}'
        f';nonce="{base64.b64encode(secrets.token_bytes(64)).decode()}";tag="{tag}"'
    )


def _unterschreiben(schluessel: Ed25519PrivateKey, basis: str) -> str:
    return base64.b64encode(schluessel.sign(basis.encode("ascii"))).decode("ascii")


def kopfzeilen(
    url: str,
    jetzt: int,
    schluessel: Ed25519PrivateKey | None = None,
    agent_url: str = AGENT_URL,
) -> dict[str, str]:
    """Die drei Kopfzeilen fuer EINE Anfrage an `url` zur Unix-Zeit `jetzt`
    (die Uhr reicht der Aufrufer herein). Leer ohne Schluessel."""
    schluessel = schluessel or lade_schluessel()
    if schluessel is None:
        return {}
    agent = f'"{agent_url}"'
    params = _parameter(
        '"@authority" "signature-agent"',
        schluessel,
        "web-bot-auth",
        jetzt,
        GUELTIG_SEKUNDEN,
    )
    basis = (
        f'"@authority": {authority(url)}\n'
        f'"signature-agent": {agent}\n'
        f'"@signature-params": {params}'
    )
    return {
        "Signature-Agent": agent,
        "Signature-Input": f"sig1={params}",
        "Signature": f"sig1=:{_unterschreiben(schluessel, basis)}:",
    }


def verzeichnis(
    host: str, schluessel: Ed25519PrivateKey, jetzt: int
) -> tuple[str, dict[str, str]]:
    """Antwort fuer `/.well-known/http-message-signatures-directory`: Inhalt
    (JWKS ohne privaten Teil) und Kopfzeilen samt Unterschrift ueber den Host
    der Anfrage (`"@authority";req`)."""
    inhalt = json.dumps({"keys": [jwk(schluessel)]})
    params = _parameter(
        '"@authority";req',
        schluessel,
        "http-message-signatures-directory",
        jetzt,
        300,
    )
    basis = f'"@authority";req: {host.lower()}\n"@signature-params": {params}'
    return inhalt, {
        "Content-Type": VERZEICHNIS_TYP,
        "Signature-Input": f"sig1={params}",
        "Signature": f"sig1=:{_unterschreiben(schluessel, basis)}:",
        "Cache-Control": "max-age=300",
    }


def neuer_schluessel() -> str:
    """Neuer privater Schluessel als base64url (fuer das Einrichtungsskript)."""
    roh = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    return _b64url(roh)


async def browser_unterschreiben(kontext, uhr: Callable[[], float]) -> bool:
    """Haengt an JEDE Anfrage eines Playwright-Browserkontexts die drei
    Kopfzeilen, je Anfrage frisch fuer ihren Host. Ohne Schluessel tut es
    nichts und gibt False zurueck. Aufruf einmal nach `new_context()`,
    `uhr` z. B. `time.time`."""
    schluessel = lade_schluessel()
    if schluessel is None:
        return False

    async def _weiter(route, anfrage):
        kopf = {**anfrage.headers, **kopfzeilen(anfrage.url, int(uhr()), schluessel)}
        await route.continue_(headers=kopf)

    await kontext.route("**/*", _weiter)
    return True


def httpx_unterschreiben(client, uhr: Callable[[], float]) -> bool:
    """Dasselbe fuer einen `httpx.Client`: ein Request-Hook je Anfrage."""
    schluessel = lade_schluessel()
    if schluessel is None:
        return False

    def _hook(anfrage):
        anfrage.headers.update(kopfzeilen(str(anfrage.url), int(uhr()), schluessel))

    client.event_hooks.setdefault("request", []).append(_hook)
    return True


def browser_unterschreiben_sync(kontext, uhr: Callable[[], float]) -> bool:
    """Wie `browser_unterschreiben`, fuer `playwright.sync_api`. Deckt alles ab,
    was Seiten laden (Navigation, Skripte, XHR). NICHT abgedeckt ist die
    request-API (`seite.request.get`), die an `route` vorbeigeht: dort
    `headers=kopfzeilen(url, int(uhr()))` mitgeben."""
    schluessel = lade_schluessel()
    if schluessel is None:
        return False

    def _weiter(route, anfrage):
        kopf = {**anfrage.headers, **kopfzeilen(anfrage.url, int(uhr()), schluessel)}
        route.continue_(headers=kopf)

    kontext.route("**/*", _weiter)
    return True
