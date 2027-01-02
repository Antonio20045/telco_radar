"""Abnahme neuer Aktionsseiten: welche Seite aufgenommen wird und woran eine scheitert.

Der Text der Seiten ist gefälscht, geprüft wird ``scripts/pruefe_promo_seite.py``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_PFAD = Path(__file__).resolve().parents[1] / "scripts" / "pruefe_promo_seite.py"
_spec = importlib.util.spec_from_file_location("pruefe_promo_seite", _PFAD)
pp = importlib.util.module_from_spec(_spec)
sys.modules["pruefe_promo_seite"] = pp
_spec.loader.exec_module(pp)


GUT = (
    "Handytarife Aktion Sommer. Allnet Flat mit 30 GB fuer 19,99 EUR "
    "monatlich statt 29,99 EUR. Wechselbonus 50 EUR fuer Neukunden mit "
    "Rufnummernmitnahme. Der Aktionspreis gilt nur bis zum 30.09.2026. "
    "Smartphone mit Vertrag im 5G Netz, eSIM kostenlos dazu, Prepaid "
    "Startguthaben geschenkt. Tarif ohne Laufzeit, Rabatt auf die "
    "Grundgebuehr, sparen Sie 120 EUR im ersten Jahr. "
    + " ".join(f"produkt{i} leistung{i} baustein{i}" for i in range(90))
)


PROSA = (
    "Wir sind ein Unternehmen mit langer Geschichte und einem klaren Auftrag. Unser "
    "Netz verbindet Menschen in ganz Deutschland. Nachhaltigkeit ist uns wichtig, "
    "ebenso die Zufriedenheit unserer Kundinnen und Kunden im Mobilfunk. "
) * 8
FESTNETZ = (
    "Glasfaser und DSL fuer Zuhause. Der Kabel Internet Anschluss mit 1000 Mbit fuer "
    "39,99 EUR monatlich, Router inklusive, FritzBox gratis. Aktion: Rabatt auf den "
    "Hausanschluss, sparen Sie bis zum 30.09.2026. Festnetz Flat inklusive. "
) * 6
ANDERES = (
    "Prepaid Startpaket ohne Vertrag. 10 GB fuer 7,99 EUR im Monat, Guthaben aufladen "
    "im Laden. Aktion: doppeltes Datenvolumen bis zum 15.10.2026 geschenkt fuer "
    "Neukunden im Prepaid Tarif. "
    + " ".join(f"stichwort{i} begriff{i} merkmal{i}" for i in range(90))
)
DUENN = "Aktion 19,99 EUR monatlich 30 GB Rabatt Bonus Tarif " * 12
HAUPTSEITE = "https://marke.test/aktionen"
NEUE_SEITE = "https://marke.test/handys"


def _scheitert_an(
    text=GUT, url=NEUE_SEITE, zweiter_abruf=None, fehler=None, **bestand
) -> set[str]:
    """Die nicht erfüllten Kriterien; leer heißt aufgenommen."""
    geholt = {"kandidat": {"marke": "Marke", "url": url}, "snap": {"text": text}}
    if zweiter_abruf is not None:
        geholt["snap2"] = {"text": zweiter_abruf}
    if fehler:
        geholt = {"kandidat": geholt["kandidat"], "fehler": fehler}
    ergebnis = pp.bewerte_kandidat(geholt, {"leitseite": HAUPTSEITE, **bestand})
    offen = {k["name"] for k in ergebnis["kriterien"] if not k["ok"]}
    assert ergebnis["pass"] is (not offen)
    return offen


@pytest.mark.parametrize(
    "kandidat",
    [
        {},
        {"url": "https://shop.marke.test/handys"},
        {"text": ANDERES, "seiten": {HAUPTSEITE: GUT}},
        {"zweiter_abruf": GUT},
    ],
    ids=["erste Seite", "Unteradresse der Marke", "anderer Inhalt", "zweimal gut"],
)
def test_eine_brauchbare_seite_wird_aufgenommen(kandidat):
    assert _scheitert_an(**kandidat) == set()


@pytest.mark.parametrize(
    "kandidat, grund",
    [
        ({"fehler": "404"}, "abrufbar"),
        ({"text": "Aktion 19,99 EUR monatlich 30 GB Rabatt"}, "genug Text"),
        ({"text": PROSA}, "Angebotssignale"),
        ({"text": "Angebot Aktion Deal im Mobilfunk. " * 30}, "Angebotssignale"),
        ({"text": FESTNETZ}, "Mobilfunk statt Festnetz"),
        ({"url": "https://www.check24.de/marke"}, "eigene Domain der Marke"),
        ({"konfiguriert": {"marke.test/handys"}}, "noch nicht konfiguriert"),
        (
            {"url": f"{NEUE_SEITE}/", "konfiguriert": {"marke.test/handys"}},
            "noch nicht konfiguriert",
        ),
        ({"zweiter_abruf": ""}, "zweimal stabil"),
        ({"seiten": {HAUPTSEITE: GUT}}, "eigenstaendig"),
        ({"text": GUT + ANDERES, "seiten": {HAUPTSEITE: GUT}}, "eigenstaendig"),
        ({"angenommen": {"https://marke.test/x": GUT}}, "eigenstaendig"),
        ({"text": DUENN, "seiten": {HAUPTSEITE: GUT}}, "eigenstaendig"),
        ({"seiten": {HAUPTSEITE: "zu kurz"}}, "eigenstaendig"),
        ({"unerreichbar": [HAUPTSEITE]}, "eigenstaendig"),
    ],
    ids=[
        "nicht abrufbar",
        "kaum Text",
        "nur Werbung für die Marke",
        "dreimal dieselbe Art Angebot",
        "Festnetz",
        "Vergleichsportal",
        "schon eingetragen",
        "schon eingetragen, mit Schrägstrich",
        "zweiter Abruf leer",
        "gleicher Inhalt",
        "enthält eine bekannte Seite ganz",
        "gleicht einem anderen neuen Vorschlag",
        "zu dünn zum Vergleichen",
        "bekannte Seite zu dünn zum Vergleichen",
        "bekannte Seite nicht erreichbar",
    ],
)
def test_eine_unbrauchbare_seite_scheitert_am_richtigen_grund(kandidat, grund):
    assert grund in _scheitert_an(**kandidat)
