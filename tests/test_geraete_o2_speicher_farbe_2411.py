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

DIE ZEIT (Regel 8)
------------------
Nichts in der Antwort sagt, welche Farbe welche Stufe führt. Gelesen wird eine Farbe
deshalb nur, wenn der Katalog (`katalog_speicher`) eine Stufe nennt, die die
Startseite nicht hat; ein Deckel je Lauf (`FARBSEITEN_HOECHSTENS`) begrenzt den Rest.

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
from telco_radar.collect.geraete.o2_folgeseiten import (
    FARBSEITEN_HOECHSTENS,
    farbstufen,
    folgeseiten,
)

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
    assert z["farbstufen"] == 2
    assert protokoll.count(farbseite) == 1
    grosse = [s for s in saetze if s["speicher_gb"] in (1024, 2048)]
    kleine = [s for s in saetze if s["speicher_gb"] in (256, 512)]
    assert grosse and {s["farbe"] for s in grosse} == {_NEU}
    assert kleine and {s["farbe"] for s in kleine} == {_ALT}
    assert all(_NEU in s["angebot"] for s in grosse)


def test_dieselben_buendel_wie_mit_vollem_waehler_ohne_doppelte_abrufe(m18):
    """Gegenprobe: dieselben Kombinationen wie bei einer Seite, die alle vier Stufen
    selbst führt - nur die Farbe der großen Stufen ist die andere."""
    katalog = _katalog(m18)
    voll, _, _ = _lauf(m18["antworten"], katalog)
    antworten, _ = _welt(m18)
    saetze, protokoll, _ = _lauf(antworten, katalog)

    assert len(saetze) == len(voll) == 8 * 7
    assert _kombis(saetze) == _kombis(voll)
    assert len(set(protokoll)) == len(protokoll)


def test_ohne_fehlende_katalogstufe_kein_einziger_farbabruf(m18):
    """Der Kern der Zeitfrage: führt die Startseite alle Stufen des Katalogs, wird
    keine Farbe gelesen, auch wenn `colorOptions` Farben verlinkt."""
    antworten, farbseite = _welt(m18)
    saetze, protokoll, z = _lauf(antworten, _katalog(m18, stufen=(256, 512)))

    assert {s["speicher_gb"] for s in saetze} == {256, 512}
    assert farbseite not in protokoll
    assert "farbseiten" not in z


def test_ohne_katalogstufen_im_satz_bleibt_der_ablauf_unveraendert(m18):
    antworten, farbseite = _welt(m18)
    roh = o2.lies_buendel(json.dumps(m18["katalog"]))
    saetze, protokoll, z = _lauf(antworten, roh)

    assert {s["speicher_gb"] for s in saetze} == {256, 512}
    assert farbseite not in protokoll
    assert "farbseiten" not in z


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
    assert z["farbseiten"] == 1


def test_ohne_zeit_keine_farbseite(m18):
    """Das Zeitbudget gilt auch für die Farbseiten (CLAUDE.md Regel 8): nach
    Startseite und 512-GB-Seite ist keine Zeit mehr, die Farbseite bleibt aus."""
    antworten, farbseite = _welt(m18)
    abrufe = []

    def hole(url):
        abrufe.append(url)
        return antworten[url]

    z = {}
    o2.vertiefe_buendel(hole, _katalog(m18), lambda: len(abrufe) < 2, z)
    assert farbseite not in abrufe
    assert len(abrufe) == 2
    assert "farbseiten" not in z


def _farbseite_ohne_treffer(i):
    stufen = [{"displayValue": "256 GB", "selected": True}]
    return {"hardware": {"storageOptions": stufen}}


def _geraet_mit_farben(nr, farben=4):
    return {
        "hardware": {
            "colorOptions": [
                {
                    "displayValue": f"F{i}",
                    "selected": i == 0,
                    "selectCall": {"link": {"uri": f"u/{nr}/{i}"}},
                }
                for i in range(farben)
            ],
            "storageOptions": [{"displayValue": "256 GB", "selected": True}],
        }
    }


def _link(o):
    return o.get("selectCall", {}).get("link", {}).get("uri", "")


def test_deckel_je_lauf_auch_im_schlimmsten_fall():
    """Schlimmster Fall: jedes Gerät hat eine Katalogstufe, die o2 gar nicht führt,
    vier Farben, und keine Farbe bringt sie. Es werden höchstens
    `FARBSEITEN_HOECHSTENS` Seiten gelesen, der Rest ist gezählt."""
    z, abrufe = {}, []

    def abruf(u):
        abrufe.append(u)
        return _farbseite_ohne_treffer(0)

    for nr in range(30):
        farbstufen(
            abruf, _link, lambda: True, z, _geraet_mit_farben(nr), {256}, {256, 1024}
        )
    assert len(abrufe) == z["farbseiten"] == FARBSEITEN_HOECHSTENS
    assert z["farbseiten_gedeckelt"] > 0
    assert FARBSEITEN_HOECHSTENS <= 12


def test_young_liest_nur_farben_mit_treffer():
    seite = _geraet_mit_farben(0)
    abrufe = []

    def abruf(u):
        abrufe.append(u)
        return {
            "hardware": {
                "storageOptions": [
                    {
                        "displayValue": "1 TB",
                        "selectCall": {"link": {"uri": u + "/1tb"}},
                    }
                ]
            }
        }

    def lauf(treffer_vorher, nur_treffer):
        basis = {
            "katalog_speicher": [256, 1024],
            "farben_mit_stufe": set(treffer_vorher),
        }
        return folgeseiten(
            abruf, _link, lambda: True, {}, seite, "storageOptions", basis, nur_treffer
        )

    abrufe.clear()
    assert lauf({"F2"}, True) and abrufe == ["u/0/2", "u/0/2/1tb"]
    abrufe.clear()
    assert lauf(set(), True) == [] and abrufe == []
    abrufe.clear()
    basis = {"katalog_speicher": [256, 1024]}
    gefunden = folgeseiten(
        abruf, _link, lambda: True, {}, seite, "storageOptions", basis
    )
    assert len(gefunden) == 1 and basis["farben_mit_stufe"] == {"F1"}
    assert abrufe == ["u/0/1", "u/0/1/1tb"]
