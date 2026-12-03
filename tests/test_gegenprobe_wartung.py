"""Gegenprobe: eine Wartungsseite des Anbieters ist kein Fehler der Auswahl.

Befund 22.11.2026 (data/state/gegenprobe/2026-11-21.jsonl und -22.jsonl): o2 leitete
am Release-Wochenende jede Produktseite auf ``/meta/downtime/release-we/`` um. Der Weg
fand dort keine Ratenkachel und schrieb für 1.478 Bündel „Auswahl nicht gefunden: 24
Monate“ (je Besuch rund 9 bis 21 s, zusammen zwei Läufe), samt Bild der Wartungsseite
als „Versuch“ an jeder Zeile; die Wiederholungsbremse hielt o2 danach zwei Tage fern.
Jetzt ist die Umleitung benannt (``Wartung``): kein Bild, Zeile „nicht gegengeprüft“
mit Grund, der Anbieter ruht für den Rest des Laufs, und am nächsten Tag kommt er
wieder (kein gescheiterter Versuch, keine Bremse).
"""

from __future__ import annotations

import http.server
import itertools
import threading
from datetime import UTC, datetime

import pytest
from test_beleg_skripte import lade_skript

from telco_radar import gegenprobe as gp
from telco_radar import gegenprobe_fenster as gf
from telco_radar.collect.geraete import gegenprobe_browser as gb
from telco_radar.collect.geraete import gegenprobe_schritte as schritte
from telco_radar.collect.geraete.robots import host_von
from telco_radar.gegenprobe_pruefung import pruefe

SKRIPT = lade_skript("gegenprobe")
TAG = "2026-11-22"
DOWNTIME = "https://www.o2online.de/meta/downtime/release-we/?ratenzahlung=36"


class _Antwort:
    status = 200


class _Seite:
    """Ein Fenster, das jede Adresse auf die Wartungsseite umleitet."""

    def __init__(self, ziel: str) -> None:
        self.url = "about:blank"
        self._ziel = ziel

    def goto(self, url, **_):
        self.url = self._ziel
        return _Antwort()

    def locator(self, _):
        return self

    def count(self) -> int:
        return 0


@pytest.fixture
def ohne_ruhe(monkeypatch):
    monkeypatch.setattr(gb, "ruhe", lambda seite: None)
    monkeypatch.setattr(gb, "lehne_einwilligung_ab", lambda seite: None)


def test_umleitung_auf_die_wartungsseite_ist_benannt(ohne_ruhe):
    with pytest.raises(gb.Wartung) as f:
        gb.oeffne(_Seite(DOWNTIME), "https://www.o2online.de/handy/x/")
    assert "Wartung" in str(f.value) and "/meta/downtime/" in str(f.value)


def test_normale_seite_ist_keine_wartung(ohne_ruhe):
    seite = _Seite("https://www.o2online.de/handy/x/")
    assert gb.oeffne(seite, "https://www.o2online.de/x") is None
    assert not gb.ist_wartung(seite.url)


def _satz(n: int, anbieter: str = "o2") -> dict:
    return {
        "id": f"buendel--{anbieter}--geraet-{n}-256gb-schwarz--tarif--24m",
        "anbieter": anbieter,
        "sku_id": f"geraet-{n}-256gb-schwarz",
        "tarif_name": "Tarif",
        "laufzeit_monate": 24,
        "quelle_url": f"https://{anbieter}.example/{n}",
        "first_seen": "2026-11-01",
        "tarif_monatlich": 10.0,
        "geraet_monatsrate": 5.0,
        "geraet_zuzahlung": 1.0,
        "anschlusspreis": 0.0,
    }


def test_zeile_nennt_wartung_und_traegt_kein_bild():
    fehler = gb.Wartung("Shop in Wartung (/meta/downtime/release-we/)")
    fehler.seite, fehler.bild = DOWNTIME, b"RIFFwartungsbild"

    def lesen(schluessel, satz):
        raise fehler

    e, beleg = pruefe(lesen, _satz(1), gp.ANLASS_FENSTER, TAG, None, "2026-11-22T02:00")
    assert e.status == gp.NICHT_GEGENGEPRUEFT
    assert "Wartung" in (e.grund or "") and e.seite == DOWNTIME
    assert beleg is None, "ein Bild der Wartungsseite belegt keinen Preis"


class _Args:
    aufnehmen = None
    gemessen_um = None


def test_wartung_stoppt_den_anbieter_nach_dem_ersten_besuch(monkeypatch):
    saetze = {s["id"]: s for s in (_satz(n) for n in range(6))}
    besucht: list[str] = []

    def lies_gruppe(browser, schluessel, gruppe, kennung, vor_laden, aufnehmen):
        for b in gruppe:
            besucht.append(b["id"])
            yield b, gb.Wartung("Shop in Wartung (/meta/downtime/release-we/)")

    monkeypatch.setattr(SKRIPT, "lies_gruppe", lies_gruppe)
    lauf = SKRIPT.Lauf(_Args(), None, saetze, TAG, {}, float("inf"), None)
    uhr = itertools.count(0.0, 4.0)
    lauf.uhr = lambda: next(uhr)
    gruppen = [[(bid, gp.ANLASS_FENSTER)] for bid in saetze]
    lauf.alle(gruppen)
    assert len(besucht) == 1, "o2 in Wartung: kein weiterer Besuch in dieser Nacht"
    (bilanz,) = lauf.laeufe()
    assert "Wartung" in (bilanz["ausfall"] or "")
    assert "Sperre" not in (bilanz["ausfall"] or "")
    assert not lauf.bilder


def test_nach_der_wartung_kommt_o2_am_naechsten_tag_wieder():
    saetze = [_satz(n) for n in range(3)]
    wartung = [
        gp.Ergebnis(
            datum="2026-11-21",
            buendel_id=s["id"],
            anbieter="o2",
            status=gp.NICHT_GEGENGEPRUEFT,
            anlass=gp.ANLASS_FENSTER,
            grund="Shop in Wartung (/meta/downtime/release-we/)",
        )
        for s in saetze
    ]
    wahl = gf.kandidaten(
        TAG, saetze, lambda s: 100.0, gf.Gegenproben(wartung), [], None
    )
    assert [k.faellig for k in wahl] == [True] * 3
    assert all(k.gescheitert_am is None for k in wahl), "Wartung ist kein Fehlversuch"
    assert all(k.anlass == gp.ANLASS_FENSTER for k in wahl)


class _Server(http.server.BaseHTTPRequestHandler):
    """Wie o2: die Produktseite leitet auf ``/meta/downtime/``, robots.txt sperrt
    ``/meta/``; ``gesehen`` hält Pfad und Kopfzeilen jedes Abrufs."""

    gesehen: list[tuple[str, dict]] = []
    wartung = True

    def do_GET(self):
        self.gesehen.append(
            (self.path, {k.lower(): v for k, v in self.headers.items()})
        )
        ctype = "text/html"
        body = b"<html><body>ok</body></html>"
        if self.path == "/robots.txt":
            self.send_response(200)
            body, ctype = b"User-agent: *\nDisallow: /meta/\n", "text/plain"
        elif self.path.startswith("/handy") and self.wartung:
            self.send_response(302)
            self.send_header("Location", "/meta/downtime/release-we/")
            body = b""
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        return None


@pytest.fixture
def server():
    _Server.gesehen, _Server.wartung = [], True
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Server)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def _pfade() -> list[str]:
    return [p for p, _ in _Server.gesehen]


def _tor(monkeypatch, adresse):
    monkeypatch.setattr(gb, "WARTUNGSHOSTS", frozenset({host_von(adresse)}))
    monkeypatch.setattr(schritte.time, "sleep", lambda s: None)
    return schritte.tor(
        "TestKennung", 0.0, lambda: datetime(2026, 11, 22, 3, tzinfo=UTC)
    )


def test_vorpruefung_erkennt_wartung_ohne_das_ziel_abzurufen(server, monkeypatch):
    """Regel 4: robots.txt sperrt ``/meta/``. Vor dem ersten Laden eines Wartungshosts
    fragt ein HTTP-Abruf OHNE Umleitung nur die Adresse selbst; der Browser lädt
    nichts, und der Server sieht nie ``/meta/``."""
    vor_laden = _tor(monkeypatch, server)
    with pytest.raises(gb.Wartung) as f:
        vor_laden(f"{server}/handy/x/")
    assert "/meta/downtime/" in str(f.value) and f.value.seite.endswith(
        "/downtime/release-we/"
    )
    assert not [p for p in _pfade() if p.startswith("/meta/")], _pfade()
    assert _pfade().count("/handy/x/") == 1


def test_ohne_wartung_laeuft_der_besuch_normal_weiter(server, monkeypatch):
    _Server.wartung = False
    vor_laden = _tor(monkeypatch, server)
    assert vor_laden(f"{server}/handy/x/") is None


def test_vorpruefung_wiederholt_sich_nach_der_frist_nicht_vorher(server, monkeypatch):
    """Die Vorprüfung kostet einen Abruf; sie wiederholt sich höchstens alle
    ``VORPRUEFUNG_S`` (Wartung mitten im Lauf), nicht vor jedem Besuch."""
    _Server.wartung = False
    uhr = [1000.0]
    monkeypatch.setattr(schritte.time, "monotonic", lambda: uhr[0])
    vor_laden = _tor(monkeypatch, server)
    url = f"{server}/handy/x/"
    vor_laden(url)
    uhr[0] += schritte.VORPRUEFUNG_S - 1
    vor_laden(url)
    assert _pfade().count("/handy/x/") == 1
    uhr[0] += 2
    _Server.wartung = True
    with pytest.raises(gb.Wartung):
        vor_laden(url)
    assert _pfade().count("/handy/x/") == 2


def test_oeffne_laedt_wie_ein_normales_goto_mit_browserkopfzeilen(chromium, server):
    """Kein Eingriff in die Navigation: erste Anfrage mit denselben Kopfzeilen wie ein
    nacktes ``goto`` (Sec-Fetch-*, Accept-Encoding)."""
    _Server.wartung = False
    ergebnisse = []
    for mit_oeffne in (True, False):
        _Server.gesehen = []
        seite = chromium.new_page()
        try:
            if mit_oeffne:
                gb.oeffne(seite, f"{server}/handy/x/")
            else:
                seite.goto(f"{server}/handy/x/", wait_until="domcontentloaded")
        finally:
            seite.close()
        kopf = next(h for p, h in _Server.gesehen if p == "/handy/x/")
        ergebnisse.append(kopf)
    mit, ohne = ergebnisse
    assert "sec-fetch-mode" in mit and mit["sec-fetch-mode"] == "navigate"
    assert mit.keys() == ohne.keys()
    assert mit["accept-encoding"] == ohne["accept-encoding"]


def test_o2_ist_ein_wartungshost_im_sinne_von_host_von():
    assert host_von("https://www.o2online.de/handy/x/") in gb.WARTUNGSHOSTS
    assert host_von("https://www.telekom.de/x") not in gb.WARTUNGSHOSTS


def test_timeout_der_vorabfrage_ist_ein_benannter_ausfall_des_besuchs(
    server, monkeypatch
):
    """Ein Timeout der Vorabfrage beendete den ganzen Teil (httpx-Fehler ungefangen,
    Ergebnisse gingen verloren). Jetzt ist es ``NichtPruefbar`` mit Grund; der nächste
    Besuch fragt wieder vor und lädt bei normaler Antwort weiter."""
    import httpx

    from telco_radar.collect import http

    _Server.wartung = False
    vor_laden = _tor(monkeypatch, server)
    echt = http.get

    def get(url, **art):
        if url.endswith("/handy/x/") and not geworfen:
            geworfen.append(url)
            raise httpx.ReadTimeout("zu langsam")
        return echt(url, **art)

    geworfen: list[str] = []
    monkeypatch.setattr(http, "get", get)
    with pytest.raises(gb.NichtPruefbar) as f:
        vor_laden(f"{server}/handy/x/")
    assert not isinstance(f.value, gb.Wartung)
    assert "Vorabfrage gescheitert" in str(f.value) and "ReadTimeout" in str(f.value)
    assert vor_laden(f"{server}/handy/x/") is None
