"""o2: Speicherstufen, die nur in einer anderen Farbe wählbar sind (23.11.2026)

DER BEFUND
----------
Der Speicherwähler einer o2-Produktseite listet nur die Stufen der GEWÄHLTEN
Farbe. Das Galaxy S26 Ultra steht im Katalog in Cobalt Violet; 1 TB gibt es
nur in Black. `vertiefe_buendel` folgte bisher nur `hardware.storageOptions`
der Startseite - und nie `hardware.colorOptions`. Die 1-TB-Stufe blieb
unerreichbar, der Bündel-Wächter meldete "ohne Speicherstufe 1024gb".

Belegt an einer echten Antwort (`o2_farbwahl_galaxy_s26_20261007.json.gz`,
Klick-Erkundung 07.10.2026): `hardware.colorOptions` trägt je Farbe einen
`selectCall` mit Konfigurationsadresse, derselben Form wie `storageOptions`; die
dekodierte Adresse nennt dasselbe Gerät in der anderen Farbe.

ALLE FARBEN (15.12.2026, Lauf #13)
----------------------------------
Der Katalog führt je Modell nur eine Farbe, die Produktseite bietet alle an.
Nur die gewählte Farbe zu lesen liess die übrigen ohne Ausgang verschwinden,
sobald der Shop die Vorgabe-Farbe wechselte (iPhone 16 Pro gebraucht: Titan
Schwarz / Titan Wüstensand, beide angeboten). Darum liest die Vertiefung jede
angebotene Farbe x Speicher x Ratenzahl, unabhängig von Katalogstufen.

Die Preisantworten sind die echten des iPhone 18 Pro (29.09.2026,
`o2_vertiefung_iphone18pro.json.gz`). Nur der Wähler der Startseite ist nach dem
Befund zugeschnitten (Stufen 1 TB und 2 TB entfernt, eine zweite Farbe verlinkt);
diese zweite Farbe ist eine WIRKLICH andere: alle Adressen und Angebotsnamen der
echten Antworten sind von "burgunder" auf "silber" umgeschrieben, ihre Stufen
liegen unter silbernen Adressen. Feste Bezugstage, kein heutiges Datum.
"""

from __future__ import annotations

import base64
import copy
import gzip
import json
import re
from pathlib import Path

import pytest

from telco_radar.collect.geraete import GeraeteAbrufFehler, o2
from telco_radar.collect.geraete.o2_folgeseiten import varianten_antworten

_FIX = Path(__file__).parent / "fixtures" / "geraete"
_STUFEN = {256, 512, 1024, 2048}
_ALT, _NEU = "burgunder", "silber"
_ADRESSE_RE = re.compile(r"(/e-shop/rest/configuration/)([A-Za-z0-9+/=]+)")


def _lade(name):
    with gzip.open(_FIX / name, "rt", encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module")
def m18():
    return _lade("o2_vertiefung_iphone18pro.json.gz")


@pytest.fixture(scope="module")
def s26():
    return _lade("o2_farbwahl_galaxy_s26_20261007.json.gz")


def _angebot_der_adresse(uri):
    teil = uri.rsplit("/", 1)[1]
    roh = base64.b64decode(teil + "=" * (-len(teil) % 4)).decode()
    return roh.split("hardware=o2shop::")[1].split(";")[0]


def _silber(text):
    """Dieselbe Antwort in der anderen Farbe: jede Konfigurationsadresse und jeder
    Angebotsname nennt `silber` statt `burgunder`."""

    def adresse(m):
        roh = base64.b64decode(m.group(2)).decode().replace(_ALT, _NEU)
        return m.group(1) + base64.b64encode(roh.encode()).decode()

    return _ADRESSE_RE.sub(adresse, text).replace(f"-{_ALT}-", f"-{_NEU}-")


def _seite(pv):
    return (
        '<html><body><script id="pageValue" type="application/json">'
        + json.dumps(pv)
        + "</script></body></html>"
    )


def _katalog(m18, stufen=(256, 512, 1024, 2048)):
    roh = o2.lies_buendel(json.dumps(m18["katalog"]))
    return [{**s, "katalog_speicher": list(stufen)} for s in roh]


def _welt(m18):
    """Die echte Welt (burgunder) um eine zweite Farbe (silber) ergänzt; der
    Wähler der Startseite führt nur 256 und 512 GB und verlinkt die Farbe."""
    start_url = o2.lies_buendel(json.dumps(m18["katalog"]))[0]["url"]
    antworten = dict(m18["antworten"])
    for url, text in m18["antworten"].items():
        if "/rest/configuration/" in url:
            antworten[_silber(url)] = _silber(text)
    silber_512 = next(
        _silber(u)
        for u, t in m18["antworten"].items()
        if "/rest/configuration/" in u
        and o2.lies_konfiguration(t)["hardware"]["storageOptions"][1]["selected"]
        and "36xhigh" in o2.lies_konfiguration(t)["hardware"]["offerName"]
    )
    pv = o2.lies_konfiguration(m18["antworten"][start_url])
    assert [o["displayValue"] for o in pv["hardware"]["storageOptions"]] == [
        "256 GB",
        "512 GB",
        "1 TB",
        "2 TB",
    ]
    schnitt = copy.deepcopy(pv)
    schnitt["hardware"]["storageOptions"] = pv["hardware"]["storageOptions"][:2]
    schnitt["hardware"]["colorOptions"] = [
        {"displayValue": "Burgunder", "selected": True},
        {
            "displayValue": "Silber",
            "selected": False,
            "selectCall": {"link": {"uri": silber_512}},
        },
    ]
    antworten[start_url] = _seite(schnitt)
    # Die silberne 256-GB-Antwort fehlt im Mitschnitt (256 GB war die
    # Startseite); sie ist dieselbe Antwort in der anderen Farbe.
    silber_pv = o2.lies_konfiguration(antworten[silber_512])
    silber_256 = next(
        o2._link(o) for o in silber_pv["hardware"]["storageOptions"]
        if o["displayValue"] == "256 GB")
    antworten.setdefault(silber_256, _silber(_seite(pv)))
    return antworten, silber_512


def _lauf(antworten, rohsaetze, weiter=None):
    protokoll, z = [], {}

    def hole(url):
        protokoll.append(url)
        if url not in antworten:
            raise GeraeteAbrufFehler("nicht im Mitschnitt", status=404)
        return antworten[url]

    return o2.vertiefe_buendel(hole, rohsaetze, weiter, z), protokoll, z


def _kombis(saetze):
    return {(s["angebot"].replace(_NEU, _ALT), s["tarif_slug"]) for s in saetze}


def test_echte_antwort_traegt_farbwahl_mit_adresse_je_farbe(s26):
    hw = s26["hardware"]
    farben = hw["colorOptions"]
    assert [f["displayValue"] for f in farben] == [
        "Black",
        "Cobalt Violet",
        "Sky Blue",
        "White",
    ]
    eigen = hw["offerName"]
    assert eigen == "privatkunden-samsung-galaxy-s26-512gb-cobalt-violet-36xhigh"
    for f in farben:
        angebot = _angebot_der_adresse(o2._link(f))
        assert angebot.startswith("privatkunden-samsung-galaxy-s26-512gb-")
        assert angebot.endswith("-36xhigh")
        assert (angebot == eigen) == bool(f["selected"])


def test_stufe_nur_in_anderer_farbe_wird_gelesen(m18):
    antworten, farbseite = _welt(m18)
    saetze, protokoll, z = _lauf(antworten, _katalog(m18))

    assert {s["speicher_gb"] for s in saetze} == _STUFEN
    assert z["farbseiten"] == 1
    assert protokoll.count(farbseite) == 1
    grosse = [s for s in saetze if s["speicher_gb"] in (1024, 2048)]
    kleine = [s for s in saetze if s["speicher_gb"] in (256, 512)]
    assert grosse and {s["farbe"] for s in grosse} == {_NEU}
    # Beide Farben stehen mit ihren kleinen Stufen in der Tabelle.
    assert kleine and {s["farbe"] for s in kleine} == {_ALT, _NEU}
    assert all(_NEU in s["angebot"] for s in grosse)


def test_beide_farben_vollstaendig_ohne_doppelte_abrufe(m18):
    """Gegenprobe: burgunder führt 256/512 GB, silber alle vier Stufen -
    gelesen werden beide Farben vollständig, keine Adresse zweimal."""
    katalog = _katalog(m18)
    voll, _, _ = _lauf(m18["antworten"], katalog)
    antworten, _ = _welt(m18)
    saetze, protokoll, _ = _lauf(antworten, katalog)

    assert len(voll) == 8 * 7
    assert len(saetze) == (2 + 4) * 2 * 7
    assert _kombis(voll) <= _kombis(saetze)
    assert len(set(protokoll)) == len(protokoll)


def test_alle_farben_auch_ohne_fehlende_katalogstufe(m18):
    """Lauf #13: Auch wenn der Katalog keine Stufe vermisst, wird jede
    angebotene Farbe gelesen - sonst verschwindet sie beim Wechsel der
    Vorgabe-Farbe ohne Ausgang."""
    antworten, farbseite = _welt(m18)
    saetze, protokoll, z = _lauf(antworten, _katalog(m18, stufen=(256, 512)))

    assert {s["speicher_gb"] for s in saetze} == _STUFEN
    assert {s["farbe"] for s in saetze} == {_ALT, _NEU}
    assert farbseite in protokoll
    assert z["farbseiten"] == 1


def test_ohne_katalogstufen_im_satz_werden_farben_gelesen(m18):
    """Der Tageslauf setzt kein `katalog_speicher` - genau dort ging die
    Farbe verloren. Ohne Katalogstufen gilt dieselbe Regel."""
    antworten, farbseite = _welt(m18)
    roh = o2.lies_buendel(json.dumps(m18["katalog"]))
    saetze, protokoll, z = _lauf(antworten, roh)

    assert {s["speicher_gb"] for s in saetze} == _STUFEN
    assert {s["farbe"] for s in saetze} == {_ALT, _NEU}
    assert farbseite in protokoll
    assert z["farbseiten"] == 1


def test_seite_ohne_farbwahl_loest_nichts_aus(m18):
    saetze, protokoll, z = _lauf(m18["antworten"], _katalog(m18))

    assert {s["speicher_gb"] for s in saetze} == _STUFEN
    assert len(protokoll) == len(m18["antworten"])
    assert "farbseiten" not in z


def test_gescheiterte_farbseite_laesst_die_uebrigen_stufen_stehen(m18):
    antworten, farbseite = _welt(m18)
    del antworten[farbseite]
    saetze, _, z = _lauf(antworten, _katalog(m18))

    assert {s["speicher_gb"] for s in saetze} == {256, 512}
    assert z["unlesbar"] == 1
    # Die gescheiterte Farbseite ist ein Ausgang dieses Geräts (ROT im
    # Tor), kein stiller Wegfall.
    ausgaenge = [a for a in z.get("ausgaenge", []) if a.get("url") == farbseite]
    assert ausgaenge and ausgaenge[0]["ausgang"] == "fehler"
    assert ausgaenge[0]["geraet"]


def test_ohne_zeit_keine_weiteren_seiten(m18):
    """Das Zeitbudget gilt auch für Farbseiten (CLAUDE.md Regel 8): nach
    Start- und Farbseite ist keine Zeit mehr, keine weitere Seite folgt."""
    antworten, farbseite = _welt(m18)
    abrufe = []

    def hole(url):
        abrufe.append(url)
        return antworten[url]

    z = {}
    o2.vertiefe_buendel(hole, _katalog(m18), lambda: len(abrufe) < 2, z)
    assert farbseite in abrufe
    assert len(abrufe) == 2


def test_varianten_antworten_liest_farbe_speicher_raten():
    """Jede Farbe x Speicher x Ratenzahl, in dieser Reihenfolge."""
    seiten = {
        "start": {"hardware": {}},
        "farbe2": {"hardware": {}},
        "start/512": {"hardware": {}},
        "start/24": {"hardware": {}},
        "start/512/24": {"hardware": {}},
        "farbe2/512": {"hardware": {}},
        "farbe2/24": {"hardware": {}},
        "farbe2/512/24": {"hardware": {}},
    }
    folge_map = {
        ("start", "colorOptions"): [("farbe2", "farbe2")],
        ("start", "storageOptions"): [("start/512", "start/512")],
        ("farbe2", "storageOptions"): [("farbe2/512", "farbe2/512")],
        ("start", "paymentOptions"): [("start/24", "start/24")],
        ("start/512", "paymentOptions"): [("start/512/24", "start/512/24")],
        ("farbe2", "paymentOptions"): [("farbe2/24", "farbe2/24")],
        ("farbe2/512", "paymentOptions"): [("farbe2/512/24", "farbe2/512/24")],
    }
    z = {}
    out = varianten_antworten(
        "start", "start",
        lambda seite, art: folge_map.get((seite, art), []), z)
    assert [u for _, u in out] == [
        "start", "start/24", "start/512", "start/512/24",
        "farbe2", "farbe2/24", "farbe2/512", "farbe2/512/24",
    ]
    assert z["farbseiten"] == 1
