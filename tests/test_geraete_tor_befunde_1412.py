"""Tor-Befunde Hand-Lauf #6 (14.12.2026, 5 ROT).

Befund 2-5: o2 Samsung Galaxy S25 (gebraucht), 7 Zeilen bei 4 Tarifen
verschwunden. Ursache war keine Sortimentsaenderung und keine
Tor-Luecke, sondern der Leser: o2 nennt die Variante in der
Produktantwort jetzt "128-gb-icyblue-erneuert" statt
"128gb-grau-erneuert" (live belegt 14.12.2026: Katalog weiter
"128gb-grau-erneuert", Produktseite aller 9 Tarife x 24/36 Raten
angeboten, ausgewaehlte Variante icyblue). `_OFFER_RE` erkannte die
Schreibweise mit Bindestrich nicht und schrieb Speicher/Farbe leer;
Regel 7 konnte die gefuellten Zeilen von gestern (128 GB
grau-erneuert) weder per Preis (zwei Tarifpaare mit gleichen
Preisen) noch per Farbwechsel (Speicher leer) paaren. Der Leser
erkennt jetzt beide Schreibweisen; heute steht dieselbe Kombination
als 128 GB icyblue-erneuert da, und Regel 7 paart den Farbwechsel
1:1 als benannte Luecke. Kein Netz.
"""

from __future__ import annotations

import importlib.util
import pathlib

from tor_hilfe import weitergefuehrt

from telco_radar.collect.geraete import o2

WURZEL = pathlib.Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"


def _lade_tor():
    spec = importlib.util.spec_from_file_location(
        "tor_befunde_1412_test", TEILE / "tor.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tor = _lade_tor()


# ----------------------------------------------------------------------
# Leser: Angebotsname mit "128-gb" statt "128gb"
# ----------------------------------------------------------------------

def _rohsatz(angebot: str) -> dict:
    g = {
        "angebot": angebot,
        "laufzeit": 36,
        "rate": 16.0,
        "anzahlung": 1.0,
    }
    basis = {"strukturierter_name": "Samsung Galaxy S25 (gebraucht)",
             "sku": "4918 300038 00"}
    return o2._rohsatz(basis, g, "O2 Mobile S mit 15 GB+ (24 Mon.)",
                       "o2-mobile-s", 14.99, 39.99,
                       "https://www.o2online.de/e-shop/samsung/"
                       "samsung-galaxy-s25-128gb-grau-erneuert-details")


def test_angebotsname_mit_bindestrich_wird_gelesen():
    satz = _rohsatz(
        "privatkunden-samsung-galaxy-s25-128-gb-icyblue-erneuert-36xhigh")
    assert satz["speicher_gb"] == 128
    assert satz["farbe"] == "icyblue erneuert"


def test_angebotsname_ohne_bindestrich_bleibt_gelesen():
    satz = _rohsatz(
        "privatkunden-samsung-galaxy-s25-128gb-grau-erneuert-36xhigh")
    assert satz["speicher_gb"] == 128
    assert satz["farbe"] == "grau erneuert"


def test_angebotsname_slug_bleibt_das_modell():
    # Der Slug-Vergleich in vertiefe_buendel (Farbe eines anderen
    # Modells faellt weg) darf die neue Schreibweise nicht als
    # anderes Modell lesen.
    m = o2._OFFER_RE.match(
        "privatkunden-samsung-galaxy-s25-128-gb-icyblue-erneuert-36xhigh")
    assert m is not None
    assert m.group("slug") == "samsung-galaxy-s25"


# ----------------------------------------------------------------------
# Regel 7: Farbwechsel grau -> icyblue bei gleichen Preisen
# ----------------------------------------------------------------------

_TARIFE = [
    # Zwei Tarifpaare mit gleichen Preisen - genau die 4 Tarife des
    # Befunds; die Preis-Paarung scheitert an der Doppelung.
    ("O2 Mobile L Plus mit 150 GB+ (24 Mon.)", "19.99", "0"),
    ("O2 Mobile Unlimited M Plus mit 100 MBit/s (24 Mon.)", "19.99", "0"),
    ("O2 Mobile S mit 15 GB+ (24 Mon.)", "14.99", "39.99"),
    ("O2 Mobile on Demand M Plus mit 50 GB+ (24 Mon.)", "14.99", "39.99"),
]


def _s25_zeile(tarif: str, tarif_preis: str, anschluss: str,
               laufzeit: str, farbe: str,
               zuzahlung: str = "1.0") -> dict:
    rate = "24.0" if laufzeit == "24" else "16.0"
    summe = (float(zuzahlung) + int(laufzeit) * float(rate)
             + 24 * float(tarif_preis) + float(anschluss) + 6.99)
    return {
        "anbieter": "o2",
        "geraet": "Samsung Galaxy S25 (gebraucht)",
        "speicher_gb": "128",
        "farbe": farbe,
        "tarif_name": tarif,
        "zahlweise": f"Raten {laufzeit} Monate",
        "laufzeit_monate": laufzeit,
        "kundengruppe": "",
        "tarif_monatlich": tarif_preis,
        "geraet_zuzahlung": zuzahlung,
        "geraet_monatsrate": rate,
        "anschlusspreis": anschluss,
        "gesamtkosten_eur": f"{summe:.2f}",
        "quelle_url": "https://www.o2online.de/e-shop/samsung/"
                      "samsung-galaxy-s25-128gb-grau-erneuert-details",
        "abgerufen_am": tor.HEUTE,
    }


def _regel7(monkeypatch, gestern: list[dict], heute: list[dict]):
    tor.BEFUNDE.clear()
    monkeypatch.setattr(tor, "_tabelle_gestern", lambda: gestern)
    live = {"o2": {"soll_namen": {tor.norm("Samsung Galaxy S25 (gebraucht)")}}}
    tor.regel7_gestern({"tabelle": heute, "teile_json": {},
                        "teile_csv": {}}, live, {}, {}, ohne_abruf=True)
    return list(tor.BEFUNDE)


def test_farbwechsel_grau_icyblue_wird_gepaart(monkeypatch):
    gestern = [_s25_zeile(t, p, a, lz, "grau-erneuert")
               for t, p, a in _TARIFE for lz in ("24", "36")]
    heute = [_s25_zeile(t, p, a, lz, "icyblue-erneuert")
             for t, p, a in _TARIFE for lz in ("24", "36")]
    # Die Katalog-Basiszeile (on Demand M Plus, 36 Raten) steht heute
    # zusaetzlich weiter in grau da - darum verschwinden nur 7 der 8
    # Zeilen, wie im Befund.
    heute.append(_s25_zeile(_TARIFE[3][0], _TARIFE[3][1], _TARIFE[3][2],
                            "36", "grau-erneuert"))
    befunde = _regel7(monkeypatch, gestern, heute)
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    luecken = [b for b in befunde if b["art"] == "LUECKE"
               and "Farbwechsel" in b["text"]]
    assert len(luecken) == 1
    assert luecken[0]["text"].startswith("7 Zeilen")


def test_farbwechsel_mit_zwei_farben_wird_weitergefuehrt(monkeypatch):
    # Negativfall: Zwei neue Farben fuer dieselbe Kombination sind
    # kein eindeutiger Farbwechsel - weitergeführt statt Pauschal-Paarung.
    gestern = [_s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2],
                          "36", "grau-erneuert")]
    heute = [
        _s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2],
                   "36", "icyblue-erneuert"),
        _s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2],
                   "36", "silver-shadow-erneuert"),
    ]
    befunde = _regel7(monkeypatch, gestern, heute)
    weitergefuehrt(befunde)


def test_farbwechsel_mit_preissprung_wird_weitergefuehrt(monkeypatch):
    # Negativfall: Andere Farbe UND Preissprung ueber 25 % ist kein
    # belegter Farbwechsel - weitergeführt.
    gestern = [_s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2],
                          "36", "grau-erneuert")]
    heute = [_s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2],
                        "36", "icyblue-erneuert", zuzahlung="49.0")]
    befunde = _regel7(monkeypatch, gestern, heute)
    weitergefuehrt(befunde)
