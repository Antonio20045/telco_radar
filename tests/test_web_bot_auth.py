"""Web Bot Auth (`telco_radar.web_bot_auth`): Unterschrift nach Cloudflare-Vorgabe.

Der Schluessel hier ist der oeffentliche Testschluessel aus RFC 9421 (B.1.4),
kein Geheimnis. Gegengeprueft am 06.12.2026 mit Cloudflares Bibliothek
`web-bot-auth` 0.2.0 (`verify`): gueltig fuer den unterschriebenen Host,
ungueltig fuer einen anderen.
"""

from __future__ import annotations

import base64

import pytest

from telco_radar import web_bot_auth as w

TESTSCHLUESSEL = "n4Ni-HpISpVObnQMW0wOhCKROaIKqKtW_2ZYb2p9KcU"


@pytest.fixture
def schluessel():
    return w.lade_schluessel(TESTSCHLUESSEL)


def test_keyid_ist_jwk_thumbprint_aus_rfc(schluessel):
    assert w.oeffentlich_x(schluessel) == "JrQLj5P_89iXES9-vFgrIy29clF9CC_oPPsw3c5D0bs"
    assert w.keyid(schluessel) == "poqkLGiymh_W0uP6PZFw-dvez3QJT5SolqXBCW38r0U"


def test_ohne_schluessel_keine_kopfzeilen(monkeypatch):
    monkeypatch.delenv(w.UMGEBUNG, raising=False)
    assert w.kopfzeilen("https://mobile.1und1.de/", 1) == {}


def test_kopfzeilen_und_unterschrift(schluessel):
    kopf = w.kopfzeilen(
        "https://Mobile.1und1.de:443/smartphones?x=1",
        1000,
        schluessel,
        "https://agent.test",
    )
    assert kopf["Signature-Agent"] == '"https://agent.test"'
    params = kopf["Signature-Input"].removeprefix("sig1=")
    assert params.startswith('("@authority" "signature-agent");created=1000;')
    assert ";expires=1060;" in params and 'tag="web-bot-auth"' in params
    nonce = params.split('nonce="')[1].split('"')[0]
    assert len(base64.b64decode(nonce)) == 64
    basis = (
        '"@authority": mobile.1und1.de\n'
        '"signature-agent": "https://agent.test"\n'
        f'"@signature-params": {params}'
    )
    roh = base64.b64decode(kopf["Signature"].removeprefix("sig1=:").removesuffix(":"))
    schluessel.public_key().verify(roh, basis.encode())


def test_verzeichnis_ohne_privaten_teil(schluessel):
    inhalt, kopf = w.verzeichnis("telco-radar-signup.onrender.com", schluessel, 5)
    assert '"d"' not in inhalt and TESTSCHLUESSEL not in inhalt
    assert kopf["Content-Type"] == w.VERZEICHNIS_TYP
    assert 'tag="http-message-signatures-directory"' in kopf["Signature-Input"]
    assert kopf["Signature-Input"].startswith('sig1=("@authority";req);created=5;')


def test_authority_nennt_fremden_port():
    assert w.authority("http://a.de:8080/x") == "a.de:8080"
    assert w.authority("https://a.de/x") == "a.de"


def test_pem_wird_gelesen(schluessel):
    from cryptography.hazmat.primitives import serialization

    pem = schluessel.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    assert w.keyid(w.lade_schluessel(pem)) == w.keyid(schluessel)


def test_dienst_liefert_verzeichnis(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from service.signup import app as app_mod

    client = TestClient(app_mod.app)
    monkeypatch.delenv(w.UMGEBUNG, raising=False)
    assert client.get(w.VERZEICHNIS_PFAD).status_code == 404
    monkeypatch.setenv(w.UMGEBUNG, TESTSCHLUESSEL)
    antwort = client.get(
        w.VERZEICHNIS_PFAD, headers={"host": "telco-radar-signup.onrender.com"}
    )
    assert antwort.status_code == 200
    assert antwort.headers["content-type"].startswith(w.VERZEICHNIS_TYP)
    assert antwort.json() == {"keys": [w.jwk(w.lade_schluessel(TESTSCHLUESSEL))]}
    assert "sig1=:" in antwort.headers["signature"]


def test_httpx_hook_unterschreibt_je_host(monkeypatch):
    import httpx

    monkeypatch.setenv(w.UMGEBUNG, TESTSCHLUESSEL)
    gesehen = []

    def antwort(anfrage):
        gesehen.append(anfrage)
        return httpx.Response(200)

    client = httpx.Client(transport=httpx.MockTransport(antwort))
    assert w.httpx_unterschreiben(client, lambda: 1000.0)
    client.get("https://mobile.1und1.de/robots.txt")
    assert gesehen[0].headers["signature-agent"] == f'"{w.AGENT_URL}"'
    assert gesehen[0].headers["signature"].startswith("sig1=:")


def test_sync_route_haengt_kopfzeilen_an(monkeypatch):
    monkeypatch.setenv(w.UMGEBUNG, TESTSCHLUESSEL)
    gesehen = {}

    class Route:
        def continue_(self, headers):
            gesehen.update(headers)

    class Anfrage:
        url = "https://mobile.1und1.de/smartphones"
        headers = {"user-agent": "x"}

    class Kontext:
        def route(self, muster, handler):
            handler(Route(), Anfrage())

    assert w.browser_unterschreiben_sync(Kontext(), lambda: 1000.0)
    assert gesehen["user-agent"] == "x" and gesehen["Signature"].startswith("sig1=:")
