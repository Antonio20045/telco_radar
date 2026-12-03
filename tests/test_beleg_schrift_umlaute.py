"""Umlaute in den Bildbeschriftungen (Live-Abnahme 24.11.2026, Vodafone Galaxy S26).

Der Ansichtsbogen trägt über jedem Streifen eine Beschriftung, die wir selbst zeichnen
(„Gerät und Speicher gewählt: …“). Pillows eingebaute Schrift hat keine Umlaute: ``ä``
kam als Hohlzeichen (Tofu), auf dem Mac wie im Actions-Runner. Es lag weder an der
Seite des Anbieters noch an einer fehlenden Systemschrift. Die Beschriftung nimmt jetzt
die Schrift der Website (``beleg_schrift``). Feste Daten, ohne Netz und ohne Uhr.
"""

from __future__ import annotations

from datetime import date

from PIL import Image, ImageDraw, ImageFont

from telco_radar.beleg_bogen import Kachel, baue_boegen

TAG = date(2026, 11, 24)
KENNUNG = "03203830667f"
TEXT = "Gerät und Speicher gewählt: Galaxy S26 · 256 GB"
UMLAUTE = "äöüÄÖÜß"
KOPF_HOEHE = 44


def _kopf_pixel(text: str, tmp_path) -> bytes:
    """Der Kopfstreifen eines Ansichtsbogens mit ``text`` als Rohpixel."""
    quelle = tmp_path / f"quelle_{abs(hash(text))}.png"
    Image.new("RGB", (800, 120), (255, 255, 255)).save(quelle)
    ziel = tmp_path / f"boegen_{abs(hash(text))}"
    kachel = Kachel(KENNUNG + "0" * 52, quelle, text)
    boegen, protokoll = baue_boegen("g", "vodafone", TAG, [kachel], ziel, "ansicht")
    assert protokoll == [] and len(boegen) == 1
    with Image.open(boegen[0].datei) as bogen:
        return bogen.convert("RGB").crop((0, 0, 800, KOPF_HOEHE)).tobytes()


def test_ein_umlaut_in_der_beschriftung_ist_kein_hohlzeichen(tmp_path):
    for zeichen in UMLAUTE:
        ohne_glyph = _kopf_pixel(f"G{chr(0xE000)}t", tmp_path)
        mit_umlaut = _kopf_pixel(f"G{zeichen}t", tmp_path)
        assert mit_umlaut != ohne_glyph, f"{zeichen} wird als Hohlzeichen gezeichnet"


def test_gegenprobe_die_umlaute_sind_untereinander_verschieden(tmp_path):
    bilder = {z: _kopf_pixel(f"G{z}t", tmp_path) for z in "äöü"}
    assert len(set(bilder.values())) == 3


def test_die_beschriftungsschrift_hat_jedes_zeichen_der_schritttexte():
    from telco_radar import beleg_schrift

    schrift = beleg_schrift.schrift(26)
    leer = Image.new("L", (80, 80), 0)
    ImageDraw.Draw(leer).text((0, 0), chr(0xE000), font=schrift, fill=255)
    hohl = leer.tobytes()
    for zeichen in f"{UMLAUTE}·…€":
        bild = Image.new("L", (80, 80), 0)
        ImageDraw.Draw(bild).text((0, 0), zeichen, font=schrift, fill=255)
        assert bild.tobytes() != hohl, f"{zeichen} fehlt in der Schrift"


def test_gegenprobe_pillows_eingebaute_schrift_hat_keine_umlaute():
    standard = ImageFont.load_default(size=26)
    leer = Image.new("L", (80, 80), 0)
    ImageDraw.Draw(leer).text((0, 0), chr(0xE000), font=standard, fill=255)
    bild = Image.new("L", (80, 80), 0)
    ImageDraw.Draw(bild).text((0, 0), "ä", font=standard, fill=255)
    assert bild.tobytes() == leer.tobytes()


def test_ohne_die_schriftdatei_faellt_sie_laut_auf_pillows_schrift_zurueck(
    monkeypatch, tmp_path, caplog
):
    from telco_radar import beleg_schrift

    monkeypatch.setattr(beleg_schrift, "SCHRIFT_DATEI", tmp_path / "fehlt.woff2")
    beleg_schrift.schrift.cache_clear()
    with caplog.at_level("WARNING"):
        schrift = beleg_schrift.schrift(18)
    beleg_schrift.schrift.cache_clear()
    assert schrift is not None
    assert "fehlt.woff2" in caplog.text


def test_die_schriftdatei_liegt_im_repo_und_ist_lesbar():
    from telco_radar import beleg_schrift

    assert beleg_schrift.SCHRIFT_DATEI.is_file()
    assert isinstance(beleg_schrift.schrift(18), ImageFont.FreeTypeFont)
    assert beleg_schrift.SCHRIFT_DATEI.stat().st_size > 1000
