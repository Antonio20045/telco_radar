"""Prüferbefunde zu PR #236 (bedingte Vorteile): Vodafone-Boni an der angezeigten
Zeile (``fuehre_zusammen``) und ein Ende ohne Jahr. Kein Netz, keine Uhr.

Der Telekom-Befund (Etikett „statt 30 GB“ steht nur auf smartphone-tarife, das der
Lauf nicht liest) ist in ``test_bedingte_vorteile.py`` gegen gespeichertes DOM der
Lauf-Quelle gedeckt: das Aktionsvolumen wird nicht gelesen, nichts geraten.
"""

from __future__ import annotations

from telco_radar.analyze import klick_zusammenfuehrung as kz
from telco_radar.collect.geraete import klickaktion
from telco_radar.collect.geraete.klickrohsatz_teile import aktionen_felder
from telco_radar.tco_model import Aktion

VODAFONE_URL = "https://www.vodafone.de/privat/handys/samsung-galaxy-s26.html"
VODAFONE_KARTE = (
    "Nur bis 30. November Mindestens 400 € für Dein altes Handy Verkauf Dein "
    "Smartphone. Und sicher Dir 240 € Tauschbonus + 160 € Zusatzbonus – "
    "zusätzlich zum Restwert. Das gilt nicht für Tarife mit Selbständigen-Vorteil. "
    "4 Mehr Infos zur Aktion"
)


def _adapter() -> dict:
    return {
        "sku_id": "samsung-galaxy-s26-256gb-schwarz",
        "anbieter": "Vodafone",
        "zustand": "neu",
        "tarif_name": "Mobil XS",
        "tarif_slug": "vodafone-mobil-xs-mit-smartphone",
        "laufzeit_monate": 36,
        "geraet_zuzahlung": 1.0,
        "geraet_monatsrate": 33.5,
        "tarif_monatlich": 19.95,
        "tarif_listenpreis": 31.95,
        "anschlusspreis": 0.0,
        "tarif_phasen": [{"von_monat": 1, "bis_monat": 24, "betrag": 19.95}],
        "quelle_art": None,
    }


def _klick() -> dict:
    satz = {
        "sku_id": "samsung-galaxy-s26-256gb-ohne-farbe",
        "anbieter": "Vodafone",
        "zustand": "neu",
        "device_id": "samsung-galaxy-s26",
        "speicher_gb": 256,
        "tarif_name": "Mobil XS",
        "tarif_slug": "",
        "laufzeit_monate": 36,
        "geraet_zuzahlung": 1.0,
        "geraet_monatsrate": 33.5,
        "tarif_monatlich": 19.95,
        "tarif_phasen": [{"von_monat": 1, "bis_monat": 24, "betrag": 19.95}],
        "quelle_art": "klick",
        "beleg_id": "ab" * 32,
        "beleg_status": "offen",
        "abgerufen_am": "2026-11-23",
        "quelle_url": VODAFONE_URL,
    }
    satz.update(
        aktionen_felder(
            {"nachweise": {"aktionstext": VODAFONE_KARTE}}, VODAFONE_URL, "2026-11-23"
        )
    )
    assert satz["aktionen"], "Vorbedingung: der Klick-Satz trägt die Boni"
    return satz


def test_vodafone_tauschbonus_erreicht_die_angezeigte_zeile(monkeypatch):
    """Vodafone misst der Adapter, der Klick ist nur Beleg (23.11.: 0 ersetzt, 870
    unvollständig). Die Boni stehen nur im Klick-Satz - sie müssen trotzdem an der
    Zeile ankommen, die die Seite zeigt."""
    eintrag = {
        "anbieter": "Vodafone",
        "verwendet": True,
        "warum_nicht": None,
        "ueberfaellig": [],
    }
    monkeypatch.setattr(
        kz, "_datei", lambda daten, katalog, heute, alle: (eintrag, daten["roh"], [])
    )
    ergebnis = kz.fuehre_zusammen(
        [_adapter()],
        [{"roh": [_klick()]}],
        None,
        "2026-11-23",
        lambda sku: ("samsung-galaxy-s26", 256),
    )
    arten = [
        a.get("art") for s in ergebnis.rohsaetze for a in (s.get("aktionen") or [])
    ]
    assert "tauschbonus" in arten, (
        f"{len(ergebnis.rohsaetze)} Zeile(n), Aktionen {arten}: der Klick-Satz "
        "ersetzt den Adaptersatz nicht, seine Boni fallen weg"
    )


def test_vodafone_ende_ohne_jahr_wird_nach_ablauf_nicht_ins_folgejahr_verlegt():
    """„Nur bis 30. November“, gelesen am 01.12.2026 (Seite noch nicht umgestellt):
    das Ende ist vorbei, nicht der 30.11.2027."""
    liste = klickaktion.aktionen_aus_text(VODAFONE_KARTE, VODAFONE_URL, "2026-12-01")
    assert liste
    assert {a["gueltig_bis"] for a in liste} != {"2027-11-30"}, (
        "ein abgelaufenes Ende ohne Jahr wird geraten ins Folgejahr verlegt: "
        "die Aktion gilt ein Jahr lang weiter"
    )


def test_ein_ende_ohne_jahr_gilt_im_lesejahr_und_ist_danach_abgelaufen():
    liste = klickaktion.aktionen_aus_text(VODAFONE_KARTE, VODAFONE_URL, "2026-12-01")
    assert {a["gueltig_bis"] for a in liste} == {"2026-11-30"}
    assert not Aktion(**liste[0]).gilt_am("2026-12-01")
    assert Aktion(**liste[0]).gilt_am("2026-11-30")


def test_selbstaendigen_tarife_bekommen_die_boni_nicht(monkeypatch):
    eintrag = {
        "anbieter": "Vodafone",
        "verwendet": True,
        "warum_nicht": None,
        "ueberfaellig": [],
    }
    monkeypatch.setattr(
        kz, "_datei", lambda daten, katalog, heute, alle: (eintrag, daten["roh"], [])
    )
    frei = {**_adapter(), "tarif_name": "Mobil S Selbständige"}
    andere_geraet = {**_adapter(), "sku_id": "samsung-galaxy-s25-256gb-schwarz"}
    ergebnis = kz.fuehre_zusammen(
        [_adapter(), frei, andere_geraet],
        [{"roh": [_klick()]}],
        None,
        "2026-11-23",
        lambda sku: (
            "samsung-galaxy-s26" if "s26" in sku else "samsung-galaxy-s25",
            256,
        ),
    )
    je_zeile = [
        (s["sku_id"], s["tarif_name"], bool(s.get("aktionen")))
        for s in ergebnis.rohsaetze
    ]
    assert (_adapter()["sku_id"], "Mobil XS", True) in je_zeile
    assert (_adapter()["sku_id"], "Mobil S Selbständige", False) in je_zeile
    assert ("samsung-galaxy-s25-256gb-schwarz", "Mobil XS", False) in je_zeile
    assert [
        p["preis"] if "preis" in p else p["tarif_monatlich"] for p in ergebnis.rohsaetze
    ] == [19.95] * 3
