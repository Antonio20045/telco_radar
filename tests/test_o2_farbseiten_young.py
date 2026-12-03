"""Pruefer PR #237: was die Farbseiten der o2-Frist kosten (Regel 8), simuliert.

Zahlen aus Lauf 45265635140 (23.11.2026): o2-Frist = Start + 2216 s
(Rest 2576 s minus drei Anbieter danach x 120 s), 73 Geraete, 3,9 s je Abruf,
je Geraet Start und zweite Ratenzahl, jedes zweite Geraet mit zweiter
Speicherstufe (3 Abrufe je Geraet, gemessen 209/73 = 2,9). Farben je Geraet: 2
(Mittel des Katalogs 1,6 mit Ein-Farben-Geraeten; hier bewusst niedrig,
4 waere das S26).
"""

from __future__ import annotations

import base64
import json
import time

from telco_radar.collect.geraete import o2, o2_young, sammelfrist
from telco_radar.collect.geraete.o2_folgeseiten import FARBSEITEN_HOECHSTENS

GERAETE = 73
SEKUNDEN_JE_ABRUF = 3.9
O2_FRIST = 2216.0
FARBEN = 2


def _uri(angebot: str) -> str:
    roh = f"type=MOBILE_HARDWARE_TARIFF_BUNDLE;hardware=o2shop::{angebot};x"
    return "https://www.o2online.de/e-shop/rest/configuration/" + base64.b64encode(
        roh.encode()
    ).decode().rstrip("=")


def _stufen(nr):
    """Jedes zweite Geraet mit einer Stufe: 3 Abrufe je Geraet wie gemessen (209/73)."""
    return (256, 512) if nr % 2 else (256,)


def _pv(gruppe, nr, gb, farbe, raten):
    def ang(g=gb, f=farbe, r=raten):
        return f"{gruppe}-hersteller-modell{nr}-{g}gb-f{f}-{r}xhigh"

    return {
        "@type": "pdp:PageValue",
        "targetGroup": "STUDENTEN" if gruppe == "studenten" else "PRIVATKUNDEN",
        "hardware": {
            "offerName": ang(),
            "storageOptions": [
                {
                    "displayValue": f"{g} GB",
                    "selected": g == gb,
                    "selectCall": {"link": {"uri": _uri(ang(g=g))}},
                }
                for g in _stufen(nr)
            ],
            "paymentOptions": [
                {
                    "displayValue": f"{r} Monate",
                    "selected": r == raten,
                    "rateplanOption": True,
                    "selectCall": {"link": {"uri": _uri(ang(r=r))}},
                }
                for r in (36, 24)
            ],
            "colorOptions": [
                {
                    "displayValue": f"F{f}",
                    "selected": f == farbe,
                    "selectCall": {"link": {"uri": _uri(ang(f=f))}},
                }
                for f in range(FARBEN)
            ],
        },
        "customerSegments": {
            "customerSegmentOptions": [
                {
                    "targetGroupTypeName": "STUDENTEN",
                    "selectCall": {
                        "link": {
                            "uri": _uri(
                                f"studenten-hersteller-modell{nr}-{gb}gb-f{farbe}-{raten}xhigh"
                            )
                        }
                    },
                }
            ]
        },
    }


def _seiten():
    out = {}
    for nr in range(GERAETE):
        for gruppe in ("privatkunden", "studenten"):
            for gb in _stufen(nr):
                for f in range(FARBEN):
                    for r in (36, 24):
                        pv = _pv(gruppe, nr, gb, f, r)
                        out[_uri(pv["hardware"]["offerName"])] = pv
    return out


def _lauf(monkeypatch, mit_farben: bool, katalog=None, mehr_zeit=0.0) -> dict:
    uhr = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: uhr[0])
    monkeypatch.setitem(o2_young.vertiefe_young.__kwdefaults__, "uhr", lambda: uhr[0])
    if not mit_farben:
        import telco_radar.collect.geraete.o2_folgeseiten as fs

        monkeypatch.setattr(fs, "farbstufen", lambda *a, **k: [])
    seiten = _seiten()
    start = {
        f"https://www.o2online.de/e-shop/x/modell{nr}-details": _uri(
            f"privatkunden-hersteller-modell{nr}-256gb-f0-36xhigh"
        )
        for nr in range(GERAETE)
    }

    def hole(url):
        uhr[0] += SEKUNDEN_JE_ABRUF
        pv = seiten[start.get(url, url)]
        return (
            '<script id="pageValue" type="application/json">'
            + json.dumps(pv)
            + "</script>"
        )

    roh = [
        {
            "url": u,
            "quelle": "o2_buendel",
            "strukturierter_name": "M",
            "katalog_speicher": katalog or [],
        }
        for u in start
    ]
    z: dict = {}
    o2.vertiefe_buendel(hole, roh, sammelfrist.Frist(uhr[0] + O2_FRIST + mehr_zeit), z)
    z["sekunden"] = uhr[0] - 1000.0
    return z


def test_farbseiten_kosten_keine_young_geraete(monkeypatch):
    vorher = _lauf(monkeypatch, mit_farben=False)
    monkeypatch.undo()
    nachher = _lauf(monkeypatch, mit_farben=True)
    assert vorher["geraete"] == nachher["geraete"] == GERAETE
    assert nachher.get("young_geraete", 0) >= vorher.get("young_geraete", 0), (
        f"Young: {vorher.get('young_geraete')} Geraete ohne, "
        f"{nachher.get('young_geraete')} mit Farbseiten (young_frist "
        f"{vorher.get('young_frist')} -> {nachher.get('young_frist')}); o2 "
        f"{vorher['sekunden']:.0f} s -> {nachher['sekunden']:.0f} s, die der "
        f"Tarifwelt-Stufe fehlen; farbseiten={nachher.get('farbseiten')}, "
        f"young_farbseiten={nachher.get('young_farbseiten')}"
    )


def test_schlimmster_fall_kostet_hoechstens_den_deckel_und_keinen_young_gast(
    monkeypatch,
):
    """Jedes Gerät hat eine Katalogstufe (1024 GB), die keine Farbe führt: Standard
    liest `FARBSEITEN_HOECHSTENS` Farbseiten, Young keine (nur Farben mit Treffer).
    Die Zeit dafür steht in `sammelbedarf_sekunden` (siehe das Budget-Pendant);
    mit ihr bleibt jedes Young-Gerät erhalten."""
    vorher = _lauf(monkeypatch, mit_farben=False)
    monkeypatch.undo()
    nachher = _lauf(
        monkeypatch,
        mit_farben=True,
        katalog=[256, 512, 1024],
        mehr_zeit=FARBSEITEN_HOECHSTENS * SEKUNDEN_JE_ABRUF,
    )
    assert nachher["farbseiten"] == FARBSEITEN_HOECHSTENS
    assert "young_farbseiten" not in nachher
    assert nachher.get("young_geraete", 0) >= vorher.get("young_geraete", 0)
    assert nachher["geraete"] == GERAETE
