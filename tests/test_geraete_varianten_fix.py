"""Varianten bei Händlern (Befund Varianten, Messlauf 07.12.2026).

- Frage A sah bei einem offenen Fenster (Dialog, Cookie-Rest) nur dessen Elemente
  und meldete keine Speicherwahl, Frage C las die ganze Seite. Jetzt wird Frage A
  einmal für die ganze Seite gestellt, wenn sie im Fenster keine Wahl findet.
- Nummern als Text („31“) wurden still verworfen; jetzt angenommen, und jede
  Verwerfung steht im Protokoll.
- freenet zerlegt Preise in Elemente („469“ / „.“ / „00“ / „€“); aus dem
  Seitentext wurde „00 €“, die 469 ging verloren. Jetzt „469.00 €“.
Elementtexte und die Preisform stammen aus dem Befund (Server-HTML von
klarmobil P-M-4234655 und freenet P-M-4511848, abgerufen 07.12.2026).
"""

from __future__ import annotations

from telco_radar.collect import eine_methode as em
from telco_radar.collect import eine_methode_achsen as ma
from telco_radar.collect import eine_methode_schritte as ms
from telco_radar.collect.eine_methode import steht_da, zitat_belegt
from telco_radar.collect.eine_methode_text import seitentext, zahlen_fuegen

DIALOG = [
    {"text": "Alle ablehnen", "markiert": False, "pfad": "d1", "href": None, "y": 0}
]
SEITE = [
    {"text": "Apple iPhone 17", "markiert": False, "pfad": "p0", "href": None, "y": 0},
    {"text": "256 GB", "markiert": True, "pfad": "p1", "href": None, "y": 10},
    {"text": "512 GB", "markiert": False, "pfad": "p2", "href": None, "y": 10},
]


class _Seite:
    url = "https://www.klarmobil.de/handys-mit-vertrag/p/P-M-4234655"


class _Browser:
    seite = _Seite()

    def __init__(self, fenster: str | None) -> None:
        self.offen = fenster
        self.gelesen: list[str | None] = []

    def fenster(self) -> str | None:
        return self.offen

    def elemente(self, wurzel: str | None = None, ende: bool = False) -> list[dict]:
        self.gelesen.append(wurzel)
        return DIALOG if wurzel else SEITE


class _Ki:
    """Antwortet je nach Liste: im Dialog nichts, auf der Seite die Speicherwahl
    mit Nummern als Text (so antwortete etwa gemini-flash-lite)."""

    def __init__(self) -> None:
        self.fragen: list[str] = []

    def frage(self, _aufgabe: str, inhalt: str) -> object:
        self.fragen.append(inhalt)
        if "Alle ablehnen" in inhalt:
            return {"speicher": [], "tarif": [], "zahlweise": [], "erst_klicken": None}
        return {"speicher": ["1", 2], "tarif": [], "erst_klicken": None}


def test_frage_a_fragt_die_ganze_seite_wenn_das_fenster_keine_wahl_hat(capsys):
    b = _Browser("[role=dialog], [aria-modal=true]")
    ki = _Ki()
    gefunden = ma.achsen(b, ki)
    assert b.gelesen == ["[role=dialog], [aria-modal=true]", None]
    assert len(ki.fragen) == 2
    assert [o["text"] for o in gefunden["speicher"]] == ["256 GB", "512 GB"]
    protokoll = capsys.readouterr().out
    assert "Frage A (Fenster" in protokoll
    assert "Frage A (ganze Seite statt Fenster, 3 Elemente)" in protokoll


def test_ohne_fenster_wird_nur_einmal_gefragt():
    b = _Browser(None)
    ki = _Ki()
    gefunden = ma.achsen(b, ki)
    assert b.gelesen == [None]
    assert len(ki.fragen) == 1
    assert len(gefunden["speicher"]) == 2


def test_nummern_als_text_zaehlen_und_verwerfungen_stehen_im_protokoll(capsys):
    antwort = {"speicher": ["0", " 2 ", 7, "zwei", None, True], "einmalkauf": "1"}
    optionen = ma._optionen(antwort, "speicher", SEITE, [], 0)
    assert [o["text"] for o in optionen] == ["Apple iPhone 17", "512 GB"]
    protokoll = capsys.readouterr().out
    assert protokoll.count("keine Elementnummer") == 4
    assert ma.nummer("31", 40) == 31
    assert ma.nummer("31", 10) is None
    assert ma.nummer(False, 10) is None
    ma._optionen({"tarif": "3"}, "tarif", SEITE, [], 0)
    assert "tarif ist keine Liste" in capsys.readouterr().out


def test_frage_a_mit_antwort_ohne_objekt_ist_ki_ausfall(capsys):
    class _Liste:
        def frage(self, *_a: object) -> object:
            return [1, 2]

    try:
        ma.achsen(_Browser(None), _Liste())
    except em.KiAusfall as fehler:
        assert "kein Objekt" in str(fehler)
    else:
        raise AssertionError("KiAusfall erwartet")
    assert "kein Objekt" in capsys.readouterr().out


def test_zerlegter_preis_wird_zusammengefuegt():
    zeilen = ["Samsung Galaxy A37", "einmaliger Preis", "469", ".", "00", "€", "UVP"]
    assert zahlen_fuegen(zeilen) == [
        "Samsung Galaxy A37",
        "einmaliger Preis",
        "469.00 €",
        "UVP",
    ]
    text = seitentext("\n".join(zeilen))
    assert "einmaliger Preis 469.00 € UVP" in text
    assert steht_da(469, "469.00 €")
    assert zitat_belegt("einmaliger Preis 469.00 € UVP", text)


def test_normale_zeilen_bleiben_wie_sie_sind():
    zeilen = ["Monatlich", "39,99 €", "24 Monate", "12", "Raten", "ab 29,99", "€"]
    assert zahlen_fuegen(zeilen) == [
        "Monatlich",
        "39,99 €",
        "24 Monate",
        "12",
        "Raten",
        "ab 29,99 €",
    ]


def test_erkennung_nimmt_kategorieseiten_und_uhren_ausdruecklich_aus():
    """expert lieferte 12 Kategorieseiten aus dem Menü, mobilcom-debitel Uhren
    und einen Router als „Geräte“ (Gegencheck 07.12.2026)."""
    gefragt: list[str] = []

    class _Ki:
        def frage(self, aufgabe: str, _inhalt: str) -> object:
            gefragt.append(aufgabe)
            return ["/p/1", "/fremd"]

    pfade = {
        "/p/1": ("https://shop.test/p/1", "iPhone 17 256 GB"),
        "/telekom-navigation/apple-iphones/iphone-17": ("https://shop.test/k", "x"),
    }
    assert ms._geraete(_Ki(), pfade) == ["https://shop.test/p/1"]
    assert "Keine Kategorie-" in gefragt[0]
    assert "keine Uhren, Tablets, Router" in gefragt[0]
