"""congstar hat das Google Pixel 10a ausgelistet: belegte Lücke statt rotem Lauf.

Lauf 45313610566 (24.11.2026) war rot: "congstar: 1 Pflichtmodelle ohne Bündel
und ohne belegte Lücke: google-pixel-10a". Die Einzelseite leitet auf die
Google-Übersicht um und meldet "Gerät derzeit nicht verfügbar", die Übersicht
zeigt nur vier Pixel 11 (`docs/belege/congstar-pixel10a-2411/`).
Gegenprobe: die Pixel 11 bleiben Pflicht ohne Ausnahme. Feste Bezugstage.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from PIL import Image

from telco_radar import abdeckung_pflicht as pflichten
from telco_radar.analyze.buendel_abdeckung import (
    LUECKE_MAX_TAGE,
    lade_pflicht,
    pruefe,
)
from telco_radar.report.geraete_sortiment import VERMERK, beleg_fuer, markiere_mit

WURZEL = Path(__file__).resolve().parents[1]
CONFIG = WURZEL / "config" / "geraete_abdeckung.yaml"
SCHLUESSEL = ("congstar", "google-pixel-10a")
MESSTAG = "2026-11-24"
PIXEL_11_MODELLE = 4


def _pflicht() -> dict:
    return lade_pflicht(CONFIG)


def _tco_ohne_pixel_10a(pflicht: dict, messtag: str = MESSTAG) -> dict:
    """Ein congstar-Bündel je Pflichtmodell außer Pixel 10a (Lauf vom 24.11.)."""
    buendel = [
        {
            "anbieter": "congstar",
            "sku_id": f"{modell}-256gb-schwarz",
            "tarif_name": "Allnet Flat S",
            "laufzeit_monate": 24,
            "last_verified": messtag,
            "zustand": "neu",
        }
        for modell in pflichten.modelle_fuer(pflicht, "congstar")
        if modell != SCHLUESSEL[1]
    ]
    return {"updated": messtag, "buendel": buendel}


def test_pixel_10a_ist_bei_congstar_eine_belegte_luecke():
    pflicht = _pflicht()
    assert SCHLUESSEL[1] in pflichten.modelle_fuer(pflicht, "congstar")
    ergebnis = pruefe(_tco_ohne_pixel_10a(pflicht), [], pflicht)
    fehlend = [b.text for b in ergebnis.befunde if b.art == "modell_fehlt"]
    assert fehlend == [], fehlend


def test_ohne_die_ausnahme_waere_der_lauf_rot():
    pflicht = _pflicht()
    for k in [k for k in pflicht["luecken"] if k[:2] == SCHLUESSEL]:
        del pflicht["luecken"][k]
    ergebnis = pruefe(_tco_ohne_pixel_10a(pflicht), [], pflicht)
    texte = [b.text for b in ergebnis.befunde if b.art == "modell_fehlt"]
    assert texte and "google-pixel-10a" in texte[0]


def test_eintrag_ist_belegt_geprueft_und_befristet():
    belege = _pflicht()["belege"]
    b = belege[SCHLUESSEL]
    assert b["geprueft"].isoformat() == MESSTAG
    assert b["geprueft"] <= b["bis"] <= b["geprueft"] + timedelta(days=LUECKE_MAX_TAGE)
    assert b["original"] == "https://www.congstar.de/geraete/google/google-pixel-10a/"
    assert "nicht mehr in der Geräteliste" in b["grund"]
    assert "/docs/belege/congstar-pixel10a-2411/" in b["beleg"]


def _abgelaufen(ergebnis) -> list:
    return [
        b
        for b in ergebnis.befunde
        if b.art == "luecke_abgelaufen"
        and b.anbieter == "congstar"
        and "google-pixel-10a" in b.text
    ]


def test_die_ausnahme_laeuft_nach_bis_ab_und_der_wachter_meldet_es():
    pflicht = _pflicht()
    ende = pflicht["bis"][SCHLUESSEL]
    spaet = (ende + timedelta(days=1)).isoformat()
    ergebnis = pruefe(_tco_ohne_pixel_10a(pflicht, spaet), [], pflicht)
    assert _abgelaufen(ergebnis)
    am_tag = pruefe(_tco_ohne_pixel_10a(pflicht, ende.isoformat()), [], pflicht)
    assert not _abgelaufen(am_tag)


def test_ein_preis_vom_23_11_ist_nach_der_pruefung_veraltet():
    """Der Bestand trägt das Pixel 10a vom 23.11.: es zählt nicht mehr als Preis."""
    alt = {
        "sku_id": "google-pixel-10a-256gb-schwarz",
        "anbieter": "congstar",
        "abgerufen_am": "2026-11-23",
    }
    (markiert,) = markiere_mit([alt], _pflicht()["belege"], MESSTAG)
    assert markiert.get("pruefung") == VERMERK
    gueltig, _ = beleg_fuer(
        _pflicht()["belege"], "congstar", "google-pixel-10a", MESSTAG
    )
    assert gueltig is not None


def test_gegenprobe_die_pixel_11_bleiben_pflicht_ohne_ausnahme():
    pflicht = _pflicht()
    for modell in (
        "google-pixel-11",
        "google-pixel-11-pro",
        "google-pixel-11-pro-xl",
    ):
        assert ("congstar", modell) not in pflicht["luecken"]
    neu = {
        "anbieter": "congstar",
        "sku_id": "google-pixel-11-256gb-obsidian",
        "abgerufen_am": MESSTAG,
    }
    assert markiere_mit([neu], pflicht["belege"], MESSTAG) == [neu]


def _knoepfe(im: Image.Image) -> int:
    """Zählt die hellblauen "Zum Gerät"-Knöpfe in den zwei Rasterspalten."""
    breite, hoehe = im.size
    gesamt = 0
    for x in (int(breite * 0.16), int(breite * 0.47)):
        lauf = 0
        for y in range(hoehe):
            r, g, b = im.getpixel((x, y))
            lauf = lauf + 1 if (b > 200 and r < 150 and 150 < g < 220) else 0
            gesamt += lauf == 15
    return gesamt


def test_belegbild_zeigt_die_ganze_liste_mit_vier_pixel_11_und_liegt_klein_im_repo():
    beleg = _pflicht()["belege"][SCHLUESSEL]["beleg"]
    bild = WURZEL / "docs/belege/congstar-pixel10a-2411" / beleg.rsplit("/", 1)[1]
    assert bild.is_file() and bild.stat().st_size < 400_000
    assert _knoepfe(Image.open(bild).convert("RGB")) == PIXEL_11_MODELLE
