"""Einzelgeraet-Ansicht: die Einmalzahlung mit Tarif aus der Tabelle.

Antonios Entscheidung (08.12.2026): Die Einmalzahlungs-Zeilen gehoeren
in die zweite Ansicht („Einzelgeraet"), NICHT in die Hauptansicht
(„Geraet mit Tarif und Finanzierung", nur Raten). Diese Tests beweisen
die drei Saetze, auf denen die Ansicht steht:

1. Der Leser nimmt nur Zeilen, deren Bausteine aufgehen (Geraet
   einmalig + Tarif x 24 Monate + Anschluss + Versand = Gesamtkosten),
   und zaehlt sie - nichts wird geraten, nichts geht verloren.
2. Eine Gruppe landet nur dann an einer Modellzeile, wenn Name und
   Speicher genau einmal passen; sonst wird sie eine eigene Zeile.
3. Die Ansicht zeigt die Einmalzahlung, die Hauptansicht (TCO) bleibt
   unveraendert - belegt am gerenderten HTML einer kleinen Welt und
   an der echten Tabelle, deren Zeilen der Leser vollstaendig zaehlt
   (Rohzaehlung aus der Quelle, keine feste Zahl - die Tabelle waechst
   mit jedem Tageslauf).
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from test_geraete_tco_alterung import (
    BUENDEL_STAND,
    REPORT_STAND,
    _buendel_welt,
    _weltsite,
)

from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_einmal, geraete_view
from telco_radar.versandkosten import versand_fuer

REPO = Path(__file__).resolve().parents[1]

_SPALTEN = [
    "zahlweise",
    "geraet_zuzahlung",
    "tarif_monatlich",
    "anschlusspreis",
    "gesamtkosten_eur",
    "speicher_gb",
    "geraet",
    "zeitraum_monate",
    "anbieter",
    "farbe",
    "tarif_name",
    "quelle_url",
    "abgerufen_am",
]


def _tabelle(root: Path, zeilen: list[dict]) -> Path:
    """Einmalzahlungs-Zeilen in die Tabelle an der Stelle, an der der
    Leser sie sucht (``outputs/poc-daten/tabelle-alle.csv``). Steht dort
    schon die Raten-Tabelle der Welt (Hauptansicht liest sie seit
    12.12.2026), kommen die Zeilen dazu statt sie zu ersetzen."""
    pfad = root / "outputs" / "poc-daten" / "tabelle-alle.csv"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    vorhanden = []
    if pfad.exists():
        with pfad.open(newline="", encoding="utf-8") as handle:
            # Raten-Zeilen bleiben (Hauptansicht), alte Einmalzahlungs-
            # Zeilen ersetzt der Aufruf.
            vorhanden = [
                z
                for z in csv.DictReader(handle)
                if z.get("zahlweise") != "Einmalzahlung mit Tarif"
            ]
    spalten = list(dict.fromkeys([*_SPALTEN, *(vorhanden[0] if vorhanden else [])]))
    with pfad.open("w", newline="", encoding="utf-8") as handle:
        schreiber = csv.DictWriter(handle, fieldnames=spalten)
        schreiber.writeheader()
        for zeile in [*vorhanden, *zeilen]:
            schreiber.writerow({k: zeile.get(k, "") for k in spalten})
    return pfad


def _zeile(geraet, speicher, anbieter, tarif, monatlich, zuzahlung, anschluss):
    """Eine gueltige Einmalzahlungs-Zeile - die Summe geht auf."""
    versand = versand_fuer(anbieter).betrag
    return {
        "zahlweise": "Einmalzahlung mit Tarif",
        "geraet_zuzahlung": zuzahlung,
        "tarif_monatlich": monatlich,
        "anschlusspreis": anschluss,
        "gesamtkosten_eur": round(zuzahlung + monatlich * 24 + anschluss + versand, 2),
        "speicher_gb": speicher,
        "geraet": geraet,
        "zeitraum_monate": 24,
        "anbieter": anbieter,
        "farbe": "schwarz",
        "tarif_name": tarif,
        "quelle_url": "https://example.de/geraet",
        "abgerufen_am": "2026-12-08",
    }


_APPLE_X = [
    _zeile("Apple X", 256, "Telekom", "MagentaMobil M", 30.00, 649.00, 39.95),
    _zeile("Apple X", 256, "Telekom", "MagentaMobil S", 19.95, 649.00, 39.95),
]
_FAIRPHONE = [
    _zeile("Fairphone 6+", 256, "congstar", "Allnet Flat XS", 30.00, 649.00, 15.00),
]


def test_echte_tabelle_einmalzahlung_zaehlung():
    """Die echte Tabelle, gezaehlt aus der Quelle: der Leser gibt jede
    rohe Einmalzahlungs-Zeile zurueck (Zeilen, Gruppen, je Anbieter, je
    Datum wie in der Rohzaehlung) - keine geht still verloren, egal ob
    die Tabelle des Tages 886 oder 893 Zeilen traegt. Jede Zeile geht
    in ihren Bausteinen auf, jede traegt einen Beleg."""
    roh = geraete_einmal.rohzaehlung(REPO)
    assert roh["zeilen"] > 0, (
        "die echte Tabelle traegt keine Zeile - Test prueft nichts"
    )
    gruppen, fehler = geraete_einmal.lies_einmalzahlung(REPO)
    assert fehler == ""
    assert len(gruppen) == roh["gruppen"]
    zeilen = [z for g in gruppen for z in g["zeilen"]]
    assert len(zeilen) == roh["zeilen"]
    assert Counter(z["anbieter"] for z in zeilen) == roh["je_anbieter"]
    assert Counter(z["abgerufen_am"] for z in zeilen) == roh["je_datum"]
    for gruppe in gruppen:
        assert gruppe["ab_gesamt"] == min(z["gesamtkosten"] for z in gruppe["zeilen"])
        for z in gruppe["zeilen"]:
            assert z["zeitraum_monate"] == 24
            assert z["gesamtkosten"] == round(
                z["geraet_einmalig"]
                + z["tarif_monatlich"] * 24
                + z["anschlusspreis"]
                + z["versand"],
                2,
            )
            assert z["versand"] == versand_fuer(z["anbieter"]).betrag
            assert z["quelle_url"]
            assert z["abgerufen_am"]
            assert z["farbe"]
            assert z["tarif"]


def test_norm_modellname_trennt_aehnliche_geraete():
    norm = geraete_einmal.norm_modellname
    assert norm("Apple iPhone 17") == "iphone17"
    assert norm("Samsung Galaxy XCover7 Pro Enterprise Edition") == "galaxyxcover7proee"
    assert norm("Apple iPhone 13 (Erneuert Basic)") == "iphone13"
    # Was danach nicht gleich ist, ist ein anderes Geraet.
    assert norm("Fairphone 6+") != norm("Fairphone 6")
    assert norm("Samsung Galaxy A17 5G") != norm("Samsung Galaxy A17")


def test_hersteller_von():
    assert geraete_einmal.hersteller_von("Apple iPhone 17") == "Apple"
    assert geraete_einmal.hersteller_von("motorola moto g37") == "Motorola"
    assert (
        geraete_einmal.hersteller_von("Leica Leitzphone powered by Xiaomi") == "Leica"
    )


def test_tabelle_fehlt_nennt_grund(tmp_path):
    gruppen, fehler = geraete_einmal.lies_einmalzahlung(tmp_path)
    assert gruppen == []
    assert "nicht gelesen" in fehler


def test_tabelle_ohne_einmalzahlung_nennt_grund(tmp_path):
    _tabelle(
        tmp_path,
        [
            {
                "zahlweise": "Raten 24 Monate",
                "geraet": "Apple X",
                "speicher_gb": 256,
            }
        ],
    )
    gruppen, fehler = geraete_einmal.lies_einmalzahlung(tmp_path)
    assert gruppen == []
    assert "keine gueltige" in fehler


def test_ungueltige_zeile_faellt_raus_statt_zu_raten(tmp_path):
    gueltig = _zeile("Apple X", 256, "Telekom", "MagentaMobil M", 30.00, 649.00, 39.95)
    falsch = dict(gueltig)
    falsch["gesamtkosten_eur"] = 9999.00  # Bausteine gehen nicht auf.
    _tabelle(tmp_path, [gueltig, falsch])
    gruppen, fehler = geraete_einmal.lies_einmalzahlung(tmp_path)
    assert fehler == ""
    assert len(gruppen) == 1
    assert len(gruppen[0]["zeilen"]) == 1
    assert gruppen[0]["zeilen"][0]["gesamtkosten"] == 1408.95


def test_anfuegen_nur_bei_eindeutigem_modell(tmp_path):
    _tabelle(tmp_path, _APPLE_X + _FAIRPHONE)
    gruppen, fehler = geraete_einmal.lies_einmalzahlung(tmp_path)
    assert fehler == ""
    assert len(gruppen) == 2

    # 1:1 - die Apple-X-Gruppe haengt an der einen Apple-X-Zeile.
    modelle = [{"modell": "Apple X", "speicher": 256}]
    zaehlung = geraete_view._einmal_anfuegen(modelle, gruppen)
    assert zaehlung == {
        "gruppen": 2,
        "zeilen": 3,
        "zugeordnet_gruppen": 1,
        "neu_gruppen": 1,
    }
    assert modelle[0]["einmal_ab"] == 1167.75
    assert modelle[0]["einmal_ab_anbieter"] == "Telekom"
    assert len(modelle[0]["einmal_zeilen"]) == 2
    assert modelle[1]["schluessel"].startswith("einmal:")
    assert modelle[1]["titel"].startswith("Fairphone 6+")
    assert modelle[1]["einmal_ab"] == 1388.99

    # Kollision - zwei Zeilen heissen gleich: keine wird angeglichen,
    # die Gruppe wird eine eigene Zeile, keine geht verloren.
    modelle = [
        {"modell": "Apple X", "speicher": 256},
        {"modell": "Apple X", "speicher": 256},
    ]
    geraete_view._einmal_anfuegen(modelle, gruppen)
    assert len(modelle) == 4
    assert all(not m.get("einmal_zeilen") for m in modelle[:2])
    assert sum(len(m.get("einmal_zeilen") or []) for m in modelle) == 3


def test_einmal_spanne_nur_wenn_wesentlich():
    assert geraete_view._einmal_spanne([{"gesamtkosten": 100.0}]) == []
    assert geraete_view._einmal_spanne(
        [{"gesamtkosten": 1167.75}, {"gesamtkosten": 1408.95}]
    ) == [1167.75, 1408.95]
    assert (
        geraete_view._einmal_spanne(
            [{"gesamtkosten": 1000.0}, {"gesamtkosten": 1005.0}]
        )
        == []
    )


def test_aufbereiten_haengt_einmal_an_und_laesst_tco_unveraendert(tmp_path):
    root, ohne = _buendel_welt(tmp_path)
    _tabelle(root, _APPLE_X + _FAIRPHONE)
    mit = geraete_view.aufbereiten(
        root / "data" / "state",
        lade_quellen(root),
        lade_katalog(root),
        heute=REPORT_STAND,
    )
    assert mit["einmal_fehler"] == ""
    assert mit["einmal_zeilen"] == 3
    assert mit["katalog_einmal_ab"] == 1167.75
    apple_x_ohne = next(m for m in ohne["katalog_modelle"] if m["modell"] == "Apple X")
    apple_x_mit = next(m for m in mit["katalog_modelle"] if m["modell"] == "Apple X")
    assert apple_x_mit["einmal_ab"] == 1167.75
    assert len(apple_x_mit["einmal_zeilen"]) == 2
    # Die Hauptansicht ist unberuehrt: dieselben TCO-Werte wie ohne
    # Einmalzahlung. Die Zahl, die fuehrt, ist das frische
    # Vodafone-Buendel: 1,00 + 24 x 29,99 + 24 x 25,00 + 9,98 Versand
    # = 1.330,74 - das Telekom-Buendel (1.080,76) ist alt und fuehrt
    # nicht (das ist der Sinn dieser Welt).
    for feld in ("tco_ab", "tco_leer", "ab_preis"):
        assert apple_x_mit[feld] == apple_x_ohne[feld]
    assert apple_x_mit["tco_ab"] == 1330.74
    neu = [m for m in mit["katalog_modelle"] if m["schluessel"].startswith("einmal:")]
    assert len(neu) == 1
    assert neu[0]["einmal_ab"] == 1388.99
    assert neu[0]["tco_leer"] is not None  # kein Buendel gemessen.


def test_alte_einmalzahlung_ist_letzter_stand_kein_tagessatz(tmp_path):
    """Harte Regel 10 auf der neuen Spalte: ein Einmalzahlungs-Beleg,
    der aelter als 3 Tage ist, traegt die Marke „kein aktueller Stand
    seit ..." und zaehlt nicht fuer die Leitzahl - ein frischer schon.
    """
    root, _ohne = _buendel_welt(tmp_path)
    alt = dict(_APPLE_X[0], abgerufen_am="2026-09-10")
    _tabelle(root, [alt])
    mit = geraete_view.aufbereiten(
        root / "data" / "state",
        lade_quellen(root),
        lade_katalog(root),
        heute=REPORT_STAND,
    )
    assert mit["einmal_fehler"] == ""
    apple_x = next(m for m in mit["katalog_modelle"] if m["modell"] == "Apple X")
    assert apple_x["einmal_ab"] == 1408.95
    assert apple_x["einmal_ab_alt"] is True
    assert apple_x["einmal_ab_alt_marke"] == "kein aktueller Stand seit 10.09.2026"
    assert mit["katalog_einmal_ab"] is None

    # Frisch heißt: höchstens 3 Tage vor dem Bestands-Tag - der ist
    # hier der spätere der beiden Tage (Bericht 16.09., Bestand 20.09.).
    frisch = dict(_APPLE_X[0], abgerufen_am=BUENDEL_STAND)
    _tabelle(root, [frisch])
    mit = geraete_view.aufbereiten(
        root / "data" / "state",
        lade_quellen(root),
        lade_katalog(root),
        heute=REPORT_STAND,
    )
    apple_x = next(m for m in mit["katalog_modelle"] if m["modell"] == "Apple X")
    assert apple_x["einmal_ab_alt"] is False
    assert apple_x["einmal_ab_alt_marke"] == ""
    assert mit["katalog_einmal_ab"] == 1408.95


def test_render_zeigt_einmalzahlung_und_laesst_tco_stehen(tmp_path):
    root, _g = _buendel_welt(tmp_path)
    # Nur das Fairphone hat eine Einmalzahlung - Apple X trägt seit
    # 09.12.2026 keine Notiz mehr dazu (Antonios Auftrag: keine
    # Lücken-Notizen auf der Seite), die Zelle zeigt "–".
    _tabelle(root, _FAIRPHONE)
    html = _weltsite(root)
    assert "Einmalzahlung mit Tarif" in html
    # Die Leitzahl: im HTML steht zwischen den Woertern ein Zeilenumbruch
    # (Vorlage), darum die beiden Haelften einzeln.
    assert "günstigste" in html
    assert "Einmalzahlung mit Tarif im Regal" in html
    assert "1.388,99 €" in html
    assert "gr-k-einmal" in html
    assert "Allnet Flat XS" in html
    assert "keine Einmalzahlung mit Tarif gemessen" not in html
    assert "Einzelgerätepreis" not in html
    # Die Hauptansicht steht: TCO-Spalte mit der Zahl, die fuehrt
    # (frisches Vodafone-Buendel, 1.330,74 - siehe Test oben).
    assert "Kosten über 24 Monate" in html
    assert "1.330,74 €" in html
