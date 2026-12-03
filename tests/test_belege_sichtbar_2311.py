"""PR #235: zeigen die verlinkten Belegbilder, was der `grund` behauptet?

Liest nur config/ und docs/belege/. Erkennt ein Belegbild, das ein
Cookie-Dialog abdunkelt, und eine congstar-Übersicht ohne alle 27 Geräte.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from PIL import Image

WURZEL = Path(__file__).resolve().parents[1]
CONFIG = WURZEL / "config" / "geraete_abdeckung.yaml"
CONGSTAR_GERAETE_LAUT_GRUND = 27


def _eintrag(anbieter: str, modell: str) -> dict:
    daten = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    for e in daten["belegte_luecken"]:
        if e["anbieter"] == anbieter and modell in (e.get("modelle") or []):
            return e
    raise AssertionError(f"kein Eintrag {anbieter} {modell}")


def _bild(eintrag: dict) -> Image.Image:
    teil = eintrag["beleg"].split("/blob/main/", 1)[1]
    return Image.open(WURZEL / teil).convert("RGB")


def _helligkeit(im: Image.Image, box: tuple[int, int, int, int]) -> float:
    werte = [sum(p) / 3 for p in im.crop(box).getdata()]
    return sum(werte) / len(werte)


def _abgedunkelt(im: Image.Image) -> bool:
    """Ein Cookie-Dialog dunkelt die ganze Seite ab; der Streifen links neben
    dem Dialog (Seitenhintergrund, sonst weiß) ist dann grau."""
    return _helligkeit(im, (0, 150, 150, 700)) < 160


def test_gegenprobe_alter_1und1_beleg_ist_nicht_verdeckt():
    alt = Image.open(
        WURZEL / "docs/belege/1und1-sortiment-0811/1-iphone15-nicht-mehr-verfuegbar.png"
    ).convert("RGB")
    assert not _abgedunkelt(alt)


def test_1und1_iphone15_beleg_zeigt_den_hinweis_nicht_mehr_verfuegbar():
    e = _eintrag("1&1", "apple-iphone-15")
    assert "nicht mehr verfügbar" in e["grund"]
    im = _bild(e)
    assert not _abgedunkelt(im), (
        "Belegbild ist von einem Cookie-Dialog verdeckt; der im grund zitierte "
        "Hinweis 'Leider ist dieses Gerät nicht mehr verfügbar' ist nicht sichtbar: "
        + e["beleg"]
    )


def _sichtbare_geraete_kacheln(im: Image.Image) -> int:
    """Zählt die hellblauen 'Zum Gerät'-Knöpfe je Spalte (Raster mit zwei Spalten)."""
    breite, hoehe = im.size
    spalten = (int(breite * 0.16), int(breite * 0.47))
    gesamt = 0
    for x in spalten:
        lauf, n = 0, 0
        for y in range(hoehe):
            r, g, b = im.getpixel((x, y))
            knopf = b > 200 and r < 150 and 150 < g < 220
            lauf = lauf + 1 if knopf else 0
            if lauf == 15:
                n += 1
        gesamt += n
    return gesamt


def test_congstar_beleg_zeigt_die_ganze_liste_fuer_duo_und_pro_max():
    for modell in ("apple-iphone-duo", "apple-iphone-17-pro-max"):
        e = _eintrag("congstar", modell)
        im = _bild(e)
        sichtbar = _sichtbare_geraete_kacheln(im)
        assert sichtbar >= CONGSTAR_GERAETE_LAUT_GRUND, (
            f"{modell}: Beleg {e['beleg'].rsplit('/', 1)[1]} ({im.size[0]}x"
            f"{im.size[1]} px) zeigt nur {sichtbar} von {CONGSTAR_GERAETE_LAUT_GRUND} "
            "Geräten der Apple-Übersicht - das Fehlen ist im Bild nicht belegt"
        )
