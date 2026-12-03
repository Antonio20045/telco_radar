"""PR #232 und Bögen im Format von #231.

Format: ``…__bogen-<schritt>__<12 Zeichen je Position>``.

#231 ist seit 23.11.2026 21:22 UTC auf main; jeder Klick-Lauf vor dem Merge von #232
lädt Vodafone-Ansichten in diesem Format hoch. Belegarchiv (#229): nichts geht
verloren. Erwartung: das Manifest ordnet einen solchen Bogen weiter der Position zu
(main tut es), statt die Ansicht als „Bild nicht veröffentlicht“ zu führen.
"""

from __future__ import annotations

from test_belege_je_zeile_ablage import HEUTE, beleg

from telco_radar.beleg_folgen import Folgeninfo
from telco_radar.beleg_manifest import baue_manifest

PAAR = f"apple-iphone-17-256__vodafone__{HEUTE.isoformat()}"
TAG = f"belege-{HEUTE.isoformat()}"


def _bogen(kopf: str, *kennungen: str) -> str:
    return f"{PAAR}__{kopf}__{556:04x}{230:03x}{''.join(kennungen)}.webp"


def test_ansichtsbogen_aus_231_bleibt_der_position_zugeordnet():
    k1 = beleg(1)[:12]
    namen = [
        _bogen("bogen", k1),
        _bogen("bogen-geraet-speicher", k1),
        _bogen("bogen-tarif", k1),
        _bogen("bogen-laufzeit", k1),
    ]
    info = {
        beleg(1)[:16]: Folgeninfo(
            texte={"geraet_speicher": "G", "tarif": "T", "laufzeit": "L", "preis": "P"}
        )
    }
    manifest = baue_manifest({TAG: namen}, HEUTE, info)
    (eintrag,) = [b for b in manifest["belege"] if b["kennung"] == k1]
    schritte = [s["schritt"] for s in eintrag.get("bildfolge") or []]
    assert schritte == ["geraet_speicher", "tarif", "laufzeit", "preis"], (
        f"Bögen aus #231 verloren: {schritte}, fehlt {eintrag.get('bildfolge_fehlt')}"
    )
