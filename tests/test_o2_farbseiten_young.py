"""o2 Young liest alle Farben wie der Standard (15.12.2026).

Lauf #13: Nur die gewählte Farbe zu vertiefen liess die übrigen
angebotenen Farben ohne Ausgang verschwinden. Das gilt für Young
genauso: je Young-Gerät werden alle Farben x Speicher x Ratenzahlen
gelesen, und verworfene Young-Kombinationen stehen mit ihrer
Kundengruppe in `ausgaenge` (Tor Regel 7).
"""

from __future__ import annotations

import base64
import json

from telco_radar.collect.geraete import o2

GERAETE = 3
FARBEN = 2


def _uri(angebot: str) -> str:
    roh = f"type=MOBILE_HARDWARE_TARIFF_BUNDLE;hardware=o2shop::{angebot};x"
    return "https://www.o2online.de/e-shop/rest/configuration/" + base64.b64encode(
        roh.encode()
    ).decode().rstrip("=")


def _pv(gruppe, nr, farbe, raten):
    def ang(f=farbe, r=raten):
        return f"{gruppe}-hersteller-modell{nr}-256gb-f{f}-{r}xhigh"

    return {
        "@type": "pdp:PageValue",
        "targetGroup": "STUDENTEN" if gruppe == "studenten" else "PRIVATKUNDEN",
        "hardware": {
            "offerName": ang(),
            "storageOptions": [{
                "displayValue": "256 GB", "selected": True,
                "selectCall": {"link": {"uri": _uri(ang())}},
            }],
            "paymentOptions": [{
                "displayValue": f"{r} Monate", "selected": r == raten,
                "rateplanOption": True,
                "selectCall": {"link": {"uri": _uri(ang(r=r))}},
            } for r in (36, 24)],
            "colorOptions": [{
                "displayValue": f"F{f}", "selected": f == farbe,
                "selectCall": {"link": {"uri": _uri(ang(f=f))}},
            } for f in range(FARBEN)],
        },
        "customerSegments": {"customerSegmentOptions": [{
            "targetGroupTypeName": "STUDENTEN",
            "selectCall": {"link": {"uri": _uri(
                f"studenten-hersteller-modell{nr}-256gb-f{farbe}-{raten}xhigh")}},
        }]},
    }


def _lauf():
    seiten = {}
    for nr in range(GERAETE):
        for gruppe in ("privatkunden", "studenten"):
            for f in range(FARBEN):
                for r in (36, 24):
                    pv = _pv(gruppe, nr, f, r)
                    seiten[_uri(pv["hardware"]["offerName"])] = pv
    start = {
        f"https://www.o2online.de/e-shop/x/modell{nr}-details": _uri(
            f"privatkunden-hersteller-modell{nr}-256gb-f0-36xhigh")
        for nr in range(GERAETE)
    }
    abrufe = []

    def hole(url):
        abrufe.append(url)
        pv = seiten[start.get(url, url)]
        return ('<script id="pageValue" type="application/json">'
                + json.dumps(pv) + "</script>")

    roh = [{"url": u, "quelle": "o2_buendel",
            "strukturierter_name": f"Modell {nr}"}
           for nr, u in enumerate(start)]
    z: dict = {}
    o2.vertiefe_buendel(hole, roh, zaehler=z)
    return z, abrufe


def test_young_liest_alle_farben():
    z, abrufe = _lauf()
    assert z["geraete"] == GERAETE
    assert z["farbseiten"] == GERAETE * (FARBEN - 1)
    assert z["young_geraete"] == GERAETE
    assert z["young_farbseiten"] == GERAETE * (FARBEN - 1)
    # Die zweite Young-Farbe wurde wirklich abgerufen, je Gerät.
    for nr in range(GERAETE):
        assert _uri(f"studenten-hersteller-modell{nr}-256gb-f1-36xhigh") in abrufe
