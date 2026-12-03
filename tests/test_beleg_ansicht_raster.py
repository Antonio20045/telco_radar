"""Ansichtsbögen als Raster (23.11.2026, Prüfer-Befund zu PR #232).

Mit den echten Bildhöhen eines Klick-Tags (Vodafone Tarifbild bis 1450, 1&1 Kachel bis
1250 hoch) füllte der Ansichtsbogen nach 11 bzw. 12 Streifen die 16000 Pixel Höhe:
zwei Uploads je Paar, 672 Aufrufe statt höchstens 600. Jetzt stehen die Zellen in so
wenigen Spalten wie nötig nebeneinander (``beleg_regeln.ansicht_spalten``), die Bilder
sind höchstens ``BREITE_ANSICHT`` Pixel breit. Die Spaltenzahl steht nicht im Namen
(1&1: 20 Streifen sind mit dem Namen schon 200 Zeichen lang), sie folgt aus Anzahl und
Zellhöhe. Feste Daten, ohne Netz und ohne Uhr.
"""

from __future__ import annotations

from datetime import date

import pytest
from PIL import Image

from telco_radar.beleg_ausschnitt import ausschnitt_gueltig
from telco_radar.beleg_bogen import BREITE_ANSICHT, Kachel, baue_boegen
from telco_radar.beleg_raster import (
    ANSICHT,
    BOGEN_MAX_PIXEL,
    SPALTEN_MAX,
    ansicht_spalten,
)
from telco_radar.beleg_regeln import MAX_NAME_LAENGE, bogen_dateiname, zerlege_bogenname

TAG = date(2026, 11, 23)
GERAET = "samsung-galaxy-s26-ultra-1u000-256"


def kennungen(anzahl: int) -> list[str]:
    return [f"{n:06x}" for n in range(1, anzahl + 1)]


def test_so_wenige_spalten_wie_noetig_und_nie_mehr_als_vier():
    assert ansicht_spalten(12, 1250) == 1, "12 x 1250 = 15000 passen noch"
    assert ansicht_spalten(13, 1250) == 2
    assert ansicht_spalten(20, 1250) == 2
    assert ansicht_spalten(25, 1250) == 3
    assert ansicht_spalten(SPALTEN_MAX * 12, 1250) == SPALTEN_MAX
    assert ansicht_spalten(SPALTEN_MAX * 12 + 1, 1250) is None, "mehr gibt es nicht"
    assert ansicht_spalten(0, 1250) is None


def test_ein_bogen_mit_wenigen_streifen_behaelt_seinen_namen_und_eine_spalte():
    """Gegenprobe: bis 16000 Pixel bleibt alles beim Alten (alte Namen gelten)."""
    ids = kennungen(3)
    name = bogen_dateiname("g-1", "vodafone", TAG, 556, 230, ids, ANSICHT)
    assert name == (
        f"g-1__vodafone__{TAG}__bogen-ansicht__{556:04x}{230:03x}{''.join(ids)}.webp"
    )
    gelesen = zerlege_bogenname(name)
    assert (gelesen.spalten, gelesen.breite, gelesen.hoehe) == (1, 556, 230)
    assert gelesen.ausschnitt(2) == {
        "x": 0,
        "y": 460,
        "b": 556,
        "h": 230,
        "bw": 556,
        "bh": 690,
    }


def test_der_name_eines_rasters_nennt_die_zelle_und_der_ausschnitt_folgt_dem_raster():
    ids = kennungen(20)
    name = bogen_dateiname(GERAET, "1-1", TAG, 800, 1250, ids, ANSICHT)
    assert len(name) <= MAX_NAME_LAENGE
    gelesen = zerlege_bogenname(name)
    assert gelesen.kennungen == tuple(ids)
    assert (gelesen.spalten, gelesen.breite, gelesen.hoehe) == (2, 800, 1250)
    erste, zweite, dritte, letzte = (gelesen.ausschnitt(n) for n in (0, 1, 2, 19))
    assert (erste["x"], erste["y"]) == (0, 0)
    assert (zweite["x"], zweite["y"]) == (800, 0), "die zweite Zelle steht rechts"
    assert (dritte["x"], dritte["y"]) == (0, 1250), "die dritte in der zweiten Zeile"
    assert (letzte["x"], letzte["y"]) == (800, 9 * 1250)
    for a in (erste, zweite, dritte, letzte):
        assert (a["b"], a["h"], a["bw"], a["bh"]) == (800, 1250, 1600, 12500)
        assert ausschnitt_gueltig(a) == a, "ganz im Bogen"


def test_ein_raster_ueber_der_flaeche_oder_den_spalten_hat_keinen_namen():
    with pytest.raises(ValueError, match="Spalten"):
        bogen_dateiname(GERAET, "1-1", TAG, 500, 1250, kennungen(49), ANSICHT)
    with pytest.raises(ValueError, match="größer"):
        bogen_dateiname(GERAET, "1-1", TAG, 1280, 1250, kennungen(20), ANSICHT)
    assert BOGEN_MAX_PIXEL == 1280 * 16000, "so groß wie der größte Preisbogen bisher"


def test_nur_ansichten_sind_ein_raster_ein_preisbogen_bleibt_eine_spalte():
    with pytest.raises(ValueError, match="höher"):
        bogen_dateiname(GERAET, "1-1", TAG, 556, 1250, [f"{n:012x}" for n in range(13)])


def _bild(ordner, nr: int, breite: int, hoehe: int):
    farbe = (20 * nr % 256, 255 - 11 * nr % 256, 40 + 7 * nr)
    datei = ordner / f"{nr}.webp"
    Image.new("RGB", (breite, hoehe), farbe).save(datei, "WEBP", quality=100)
    return datei, farbe


def test_der_bogen_wird_als_raster_gezeichnet_und_jeder_streifen_liegt_am_ausschnitt(
    tmp_path,
):
    """Zwanzig Ansichten wie bei 1&1 (Kachel 900 x 1200, Produktseite 1000 x 950): ein
    Bogen in zwei Spalten; die Farbe am Ausschnitt ist die der Ansicht."""
    kacheln, farben = [], {}
    for nr in range(20):
        breite, hoehe = (1000, 950) if nr < 2 else (900, 1200)
        datei, farbe = _bild(tmp_path, nr, breite, hoehe)
        beleg_id = f"{nr + 1:06x}" + "0" * 58
        kacheln.append(Kachel(beleg_id, datei, f"Ansicht {nr}"))
        farben[beleg_id[:6]] = farbe
    boegen, protokoll = baue_boegen(
        "g-1", "1-1", TAG, kacheln, tmp_path / "aus", ANSICHT
    )
    assert protokoll == [] and len(boegen) == 1, "ein Upload statt zwei"
    gelesen = zerlege_bogenname(boegen[0].datei.name)
    assert gelesen.spalten == 2
    assert gelesen.breite <= BREITE_ANSICHT, "Bilder über 800 Pixel sind verkleinert"
    with Image.open(boegen[0].datei) as bogen:
        a = gelesen.ausschnitt(0)
        assert bogen.size == (a["bw"], a["bh"])
        rgb = bogen.convert("RGB")
        for nr, kennung in enumerate(gelesen.kennungen):
            s = gelesen.ausschnitt(nr)
            probe = rgb.getpixel((s["x"] + s["b"] // 2, s["y"] + 100))
            soll = farben[kennung]
            abstand = max(abs(p - q) for p, q in zip(probe, soll, strict=True))
            assert abstand <= 12, (nr, probe, soll)


def test_ein_preisbild_wird_nicht_auf_die_breite_der_ansichten_verkleinert(tmp_path):
    datei, _ = _bild(tmp_path, 1, 1000, 200)
    boegen, _ = baue_boegen(
        "g-1", "o2", TAG, [Kachel("ab" * 32, datei, "Tarif")], tmp_path / "aus"
    )
    assert zerlege_bogenname(boegen[0].datei.name).breite == 1000
