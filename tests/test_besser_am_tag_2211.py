"""Pixel 11 Pro 256 XL/24, Saturn/MediaMarkt o2-Netz (21.11.2026): am Tag stehen eine
quarantaenierte Zeile (794,70) und eine gueltige, heute nicht lieferbare (1.015,69). Die
gueltige Messung des Tages muss gewinnen, denn nur sie zaehlt an ihrem Tag
(zaehlt_am_tag); sonst verschwindet der Punkt ganz."""

from telco_radar.report import geraete_notbremse as nb
from telco_radar.report import geraete_sortiment as so
from telco_radar.report import geraete_zeitreihe_uebertrag as ue

HEUTE = "2026-11-22"


def _messung(wert, pruefung, **extra):
    satz = {
        "anbieter": "o2",
        "tarif_name": "Mobile Unlimited M",
        "herleitung": "",
        "aktionen": [],
        "abgerufen_am": "2026-11-21",
        "pruefung": pruefung,
        **extra,
    }
    gelesen = so.roh_lesen([satz], "/nonexistent/data/state", HEUTE)[0]
    return {"wert": wert, "monate": 24, **nb.felder_aus_satz(gelesen, HEUTE)}


def test_gueltige_messung_des_tages_schlaegt_die_quarantaenierte():
    quarantaene = _messung(794.7, "quarantaene 11", nicht_lieferbar_am=HEUTE)
    gueltig = _messung(1015.69, "gueltig", nicht_lieferbar_am=HEUTE)
    assert not nb.zaehlt_am_tag(quarantaene) and nb.zaehlt_am_tag(gueltig), (
        "Voraussetzung"
    )
    assert ue.besser(gueltig, quarantaene, 24), (
        "gueltige Messung verliert gegen die quarantaenierte"
    )
    assert not ue.besser(quarantaene, gueltig, 24)
