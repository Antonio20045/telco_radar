"""Pruefer PR #237 (Kopf 70fbdfc02): Deckel FARBSEITEN_HOECHSTENS und belegte Luecken.

Die Pflichtmodelle laufen zuerst, in o2-Katalogreihenfolge (`nach_prioritaet`, stabil).
Sechs von ihnen haben bei o2 belegte Luecken `nicht_im_portfolio` (config/
geraete_abdeckung.yaml, geprueft 23.11., bis 07.12.), ihr Katalogeintrag
(config/geraete_katalog.yaml) nennt die Stufe aber. Farbanzahl aus dem echten
o2-Buendelkatalog (`o2_katalog_buendel.json.gz`, Feld `colors`), Startstufen aus
den o2-Buendeln in data/state/geraete_tco.json. Beim S26 Ultra fuehrt Black 1 TB.

GERAETE: Modell -> (Stufen der Startseite, Katalogstufen, Farben, Stufen in Black).
BELEGT: die belegten o2-Luecken vom 23.11. (config/geraete_abdeckung.yaml, bis 07.12.),
nachgebaut, damit der Test nicht an der Config von morgen haengt. Das iPhone 17 Pro
ist nur fuer 512 GB belegt: seine 1024 GB bleiben unbelegt und werden geprueft
(zwei weitere Farben); beim S26 Ultra ist Black die erste Farbe und fuehrt 1 TB.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from telco_radar.collect.geraete import buendel_prioritaet as bp
from telco_radar.collect.geraete import o2_folgeseiten as fs

GERAETE = {
    "apple-iphone-17-pro": ([256], [256, 512, 1024], 3, None),
    "apple-iphone-17": ([256], [256, 512], 5, None),
    "google-pixel-11": ([256], [256, 512], 4, None),
    "apple-iphone-17-pro-max": ([256, 512], [256, 512, 1024, 2048], 3, None),
    "samsung-galaxy-s26-ultra": ([256, 512], [256, 512, 1024], 4, [256, 512, 1024]),
    "google-pixel-11-pro-xl": ([256], [256, 512], 4, None),
    "apple-iphone-air": ([256], [256, 512, 1024], 2, None),
}
BELEGT = {
    "apple-iphone-17": ["512gb"],
    "apple-iphone-17-pro": ["512gb"],
    "apple-iphone-17-pro-max": ["1024gb", "2048gb"],
    "apple-iphone-air": ["512gb", "1024gb"],
    "google-pixel-11": ["512gb"],
    "google-pixel-11-pro-xl": ["512gb"],
}
LUECKEN = set(BELEGT) - {"apple-iphone-17-pro"}
HEUTE = "2026-11-24"
ABGELAUFEN = "2026-12-08"
CONFIG = {
    "belegte_luecken": [
        {"anbieter": "o2", "modelle": [m], "speicher": s, "bis": "2026-12-07"}
        for m, s in BELEGT.items()
    ]
}


def _opt(name, uri, selected=False):
    return {
        "displayValue": name,
        "selected": selected,
        "selectCall": {"link": {"uri": uri}},
    }


def _seiten(modell):
    start, _, farben, black = GERAETE[modell]
    namen = ["Black"] + [f"F{i}" for i in range(1, farben)]
    seiten = {}
    for farbe in namen:
        stufen = black if (farbe == "Black" and black) else start
        seiten[f"{modell}/{farbe}"] = {
            "hardware": {
                "offerName": f"privatkunden-{modell}-256gb-{farbe.lower()}-36xhigh",
                "colorOptions": [
                    _opt(n, f"{modell}/{n}", n == namen[-1]) for n in namen
                ],
                "storageOptions": [
                    _opt(f"{g} GB", f"{modell}/{farbe}/{g}", g == 256) for g in stufen
                ],
            }
        }
        for g in stufen:
            seiten[f"{modell}/{farbe}/{g}"] = seiten[f"{modell}/{farbe}"]
    return seiten, seiten[f"{modell}/{namen[-1]}"]


def _basis(modell, heute):
    katalog = SimpleNamespace(
        nach_id=lambda gid: SimpleNamespace(speicher=GERAETE[gid][1])
    )
    (satz,) = bp.mit_katalogstufen([{"device_id": modell}], katalog, "o2", heute)
    return satz


def _lauf(reihenfolge, heute=HEUTE):
    z: dict = {}
    abrufe: dict = {}
    gefunden = {}
    for modell in reihenfolge:
        seiten, start = _seiten(modell)

        def abruf(u, seiten=seiten, modell=modell):
            if u.count("/") == 1:
                abrufe[modell] = abrufe.get(modell, 0) + 1
            return seiten.get(u)

        paare = fs.folgeseiten(
            abruf,
            lambda o: o["selectCall"]["link"]["uri"],
            lambda: True,
            z,
            start,
            "storageOptions",
            _basis(modell, heute),
        )
        gefunden[modell] = {int(u.rsplit("/", 1)[1]) for _, u in paare}
    return z, abrufe, gefunden


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    monkeypatch.setattr(bp, "_abdeckung", lambda: CONFIG)


def test_s26_ultra_1tb_unabhaengig_von_der_katalogreihenfolge():
    """Gegenprobe: in der Reihenfolge des Katalogs vom 04.09. bleibt genau eine
    Farbseite uebrig und 1 TB kommt an; stehen Pixel 11 Pro XL und Air davor, auch."""
    vorn = [m for m in GERAETE if m != "samsung-galaxy-s26-ultra"]
    _, _, g_a = _lauf(list(GERAETE))
    assert 1024 in g_a["samsung-galaxy-s26-ultra"]
    z, abrufe, gefunden = _lauf(vorn + ["samsung-galaxy-s26-ultra"])
    assert 1024 in gefunden["samsung-galaxy-s26-ultra"], (
        f"S26 Ultra 1 TB nicht gelesen: Deckel {fs.FARBSEITEN_HOECHSTENS} verbraucht "
        f"an belegten Luecken {abrufe}, farbseiten_gedeckelt="
        f"{z.get('farbseiten_gedeckelt')}"
    )
    assert "farbseiten_gedeckelt" not in z


def test_belegte_luecken_kosten_keine_farbseite():
    z, abrufe, _ = _lauf(list(GERAETE))
    unnoetig = {m: n for m, n in abrufe.items() if m in LUECKEN}
    assert not unnoetig, (
        f"{sum(unnoetig.values())} Farbseiten je Lauf fuer belegte Luecken "
        f"'nicht_im_portfolio': {unnoetig}"
    )
    assert abrufe == {"apple-iphone-17-pro": 2, "samsung-galaxy-s26-ultra": 1}


def test_abgelaufene_luecke_zaehlt_wieder_und_wird_neu_geprueft():
    z, abrufe, _ = _lauf(list(GERAETE), heute=ABGELAUFEN)
    assert abrufe.get("apple-iphone-17", 0) > 0
    assert z["farbseiten"] == fs.FARBSEITEN_HOECHSTENS


def test_ganzes_modell_belegt_heisst_keine_stufe_erwartet(monkeypatch):
    config = {
        "belegte_luecken": [
            {"anbieter": "o2", "modelle": ["google-pixel-11"], "bis": "2026-12-07"},
            {
                "anbieter": "Telekom",
                "modelle": ["apple-iphone-air"],
                "bis": "2026-12-07",
            },
        ]
    }
    monkeypatch.setattr(bp, "_abdeckung", lambda: config)
    assert _basis("google-pixel-11", HEUTE)["katalog_speicher"] == []
    assert _basis("apple-iphone-air", HEUTE)["katalog_speicher"] == [256, 512, 1024]


def test_erreichter_deckel_steht_in_der_bilanz_nicht_nur_im_zaehler():
    vermerke = bp.zeitvermerke({"farbseiten_gedeckelt": 3}, "https://x")
    assert vermerke == [
        "https://x: Farbseiten: Deckel erreicht, 3 Geraete ohne Farbpruefung"
    ]
    assert bp.zeitvermerke({"young_frist": 5}, "https://x") == [
        "https://x: Young: 5 Geraete (Frist)"
    ]
    assert bp.zeitvermerke({}, "https://x") == []
