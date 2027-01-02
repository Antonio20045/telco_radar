"""Einordnung: Was eine Meldung für uns bedeutet und was die Wettbewerber gerade tun.

Nur ``_ordne_ein``, ``_profile`` und ``_kasten`` kennen den Code des Bereichs.
Gefälscht ist allein die KI, und zwar am Netz. Wie die Website das Ergebnis zeigt,
prüfen sonst ``test_startseite_kurzpfad`` und ``test_wettbewerb``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import yaml
from bs4 import BeautifulSoup

from telco_radar import pipeline, versand
from telco_radar.analyze import llm_sitzung
from telco_radar.analyze.takt import Takt
from telco_radar.config import load_config
from telco_radar.meldungen import Ki as Modelle
from telco_radar.models import Item
from telco_radar.report.html import render_site

DIREKT, UEBERTRAGBAR, KONTEXT, HINTERGRUND = 3, 2, 1, 0
TAG = datetime(2026, 12, 1, 8, tzinfo=UTC)
FOKUS = {
    "heimatmarkt_marken": ["Telekom", "O2", "1&1"],
    "nachbarmarkt_marken": ["Swisscom"],
    "direkte_kategorien": ["Tarif/Pricing", "Kampagne"],
    "direkte_stichworte": ["Lieferzeit", "flat"],
    "vergleichbare_maerkte": ["Europa"],
}
SATZ = "Das drückt unsere Preisuntergrenze bei den großen Tarifen."
BELEGT: dict = {"belegt": True}


class Ki:
    """Hält jeden Satz für belegt und liefert zu jedem Wettbewerber ``profil``."""

    def __init__(self) -> None:
        self.urteil: Callable[[dict], dict | None] = lambda eintrag: BELEGT
        self.profil: dict = {"summary": "Senkt Preise.", "themes": [], "moves": []}
        self.antwort: str | httpx.Response | None = None
        self.ausfall: Callable[[str], bool] = lambda eingabe: False
        self.fragen: list[dict] = []

    def antworte(self, anfrage: httpx.Request) -> httpx.Response:
        frage = json.loads(anfrage.content)
        self.fragen.append(frage)
        if self.ausfall(frage["messages"][1]["content"]):
            return httpx.Response(401, text="nein")
        if isinstance(self.antwort, httpx.Response):
            return self.antwort
        text = self.antwort if self.antwort is not None else self._passend(frage)
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    def _passend(self, frage: dict) -> str:
        eingabe = frage["messages"][1]["content"]
        if not eingabe.startswith("["):
            return json.dumps(self.profil)
        urteile = [
            {"id": e["id"]} | urteil
            for e in json.loads(eingabe)
            if (urteil := self.urteil(e)) is not None
        ]
        return json.dumps({"urteile": urteile})

    def eingaben(self) -> list[str]:
        return [f["messages"][1]["content"] for f in self.fragen]


@pytest.fixture
def ki(monkeypatch) -> Ki:
    ki = Ki()
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", lambda _, anfrage: ki.antworte(anfrage)
    )
    for fremd in ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK"):
        monkeypatch.delenv(fremd, raising=False)
    monkeypatch.setenv("LLM_API_BASE", "https://ki.test")
    monkeypatch.setenv("LLM_API_KEY", "platzhalter")
    monkeypatch.setattr(llm_sitzung.LlmSitzung, "_aktiv", None)
    return ki


@pytest.fixture
def wurzel(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    dateien = {
        "settings": {},
        "watchlist": {"regions": {"europe": {"name": "Europa", "operators": []}}},
        "watchlist_extra": {"regions": {}},
        "news_sources": {"news_sources": []},
        "ctm_fokus": FOKUS,
    }
    for name, inhalt in dateien.items():
        _stelle_ein(tmp_path, name, inhalt)
    return tmp_path


def _stelle_ein(wurzel: Path, name: str, inhalt: dict) -> None:
    (wurzel / f"config/{name}.yaml").write_text(yaml.safe_dump(inhalt), "utf-8")


def _modelle() -> Modelle:
    return pipeline._meldungen_ki(pipeline.Modelle("x", "modell", "modell", {}, ""))


def _takt() -> Takt:
    return Takt(lambda: 0.0, lambda *_: None, pipeline._abgesichert)


def _ordne_ein(
    wurzel: Path,
    *meldungen: dict,
    bereich: str = "Europa",
    davor: tuple[dict, ...] = (),
    mit_ki: bool = True,
) -> tuple[int, int]:
    """Ordnet die Meldungen ein und zählt belegte und verworfene Sätze."""
    regional = {
        "Afrika": {"region_summary": "", "highlights": list(davor)},
        bereich: {"region_summary": "", "highlights": list(meldungen)},
    }
    cfg = load_config(wurzel)
    ergebnis = pipeline._einordnen(
        regional, cfg, _modelle() if mit_ki else None, _takt()
    )
    return ergebnis.belegt, ergebnis.verworfen


def _profile(wurzel: Path, wettbewerber: list[dict], *artikel: Item) -> list[dict]:
    _stelle_ein(wurzel, "settings", {"focus_competitors": wettbewerber})
    cfg = load_config(wurzel)
    return pipeline._wettbewerber(cfg, list(artikel), _modelle(), "Deutsch", _takt())


def _kasten(*meldungen: dict) -> list[str]:
    """Die Überschriften im Kasten der Mail; für die Startseite gilt dieselbe Regel."""
    bericht = {"regions": {"Europa": {"highlights": list(meldungen)}}}
    return [h["title"] for h in versand.zwei_minuten_zeilen(bericht)]


def _meldung(titel: str = "Orange startet neuen Tarif", **angaben) -> dict:
    vorgabe = {"operator": "", "category": "Sonstiges", "summary": "", "relevance": 3}
    return {"title": titel, "url": "https://blatt.test/1"} | vorgabe | angaben


def _mit_satz(satz: str = SATZ, **angaben) -> dict:
    return _meldung(**({"ctm_bezug": UEBERTRAGBAR, "ctm_satz": satz} | angaben))


def _artikel(titel: str, nr: int = 0, **angaben) -> Item:
    vorgabe = {"url": f"https://blatt.test/{nr}", "source_name": "Blatt"}
    tag = {"published": TAG - timedelta(days=nr), "region": "europe"}
    return Item(title=titel, **(vorgabe | tag | angaben))


# --- Wie nah eine Meldung an unserem Geschäft ist ------------------------------------


@pytest.mark.parametrize(
    ("titel", "angaben", "stufe"),
    [
        ("Telekom senkt Preise", {"category": "Tarif/Pricing"}, DIREKT),
        ("Preise sinken", {"operator": "O2", "category": "Kampagne"}, DIREKT),
        ("Neues vom Anbieter", {"summary": "1&1 nennt die LIEFERZEIT."}, DIREKT),
        ("O2 mit neuer Allnet-Flat", {}, DIREKT),
        ("Telekom leidet unter Inflation", {}, KONTEXT),
        ("Mehr auf www.telekom.de", {"category": "Tarif/Pricing"}, KONTEXT),
        ("DT cuts prices", {"headline": "Telekom: neue Flat"}, DIREKT),
        ("Telekom baut ein Rechenzentrum", {}, KONTEXT),
        ("Jio senkt Preise", {"category": "Tarif/Pricing"}, KONTEXT),
        ("Neue CO2-Bilanz", {"category": "Tarif/Pricing"}, KONTEXT),
    ],
)
def test_direkt_fuer_uns_ist_nur_ein_deutsches_endkundenthema(
    wurzel, ki, titel, angaben, stufe
):
    """Deutsche Marke und Endkundenthema zusammen, nie eines allein."""
    meldung = _meldung(titel, ctm_bezug=KONTEXT, **angaben)
    _ordne_ein(wurzel, meldung)
    assert meldung["ctm_bezug"] == stufe


@pytest.mark.parametrize(
    ("von_der_ki", "stufe"),
    [(-1, 0), (0, 0), (1, 1), (2, 2), (3, 2), (9, 2), ("2", 2), ("hoch", 1), (None, 1)],
)
def test_direkt_fuer_uns_vergibt_nie_die_ki(wurzel, ki, von_der_ki, stufe):
    meldung = _meldung(ctm_bezug=von_der_ki)
    _ordne_ein(wurzel, meldung)
    assert meldung["ctm_bezug"] == stufe


@pytest.mark.parametrize("von_der_ki", [None, 0])
def test_die_ki_kann_direkt_fuer_uns_nicht_wegnehmen(wurzel, ki, von_der_ki):
    meldung = _meldung("Telekom-Flat", ctm_bezug=von_der_ki)
    _ordne_ein(wurzel, meldung)
    assert meldung["ctm_bezug"] == DIREKT


@pytest.mark.parametrize(
    ("titel", "kategorie", "bereich", "stufe"),
    [
        ("Swisscom senkt Preise", "Tarif/Pricing", "Asien", UEBERTRAGBAR),
        ("Swisscom baut aus", "Netz/Technologie", "Asien", KONTEXT),
        ("Telekom baut aus", "M&A", "Asien", KONTEXT),
        ("Orange senkt Preise", "Tarif/Pricing", "Europa", UEBERTRAGBAR),
        ("Jio senkt Preise", "Tarif/Pricing", "Asien", KONTEXT),
        ("MTN kauft Türme", "M&A", "Europa", HINTERGRUND),
        ("MTN legt Zahlen vor", "Finanzen", "Europa", HINTERGRUND),
        ("Behörde prüft", "Regulierung", "Europa", KONTEXT),
    ],
)
def test_ohne_angabe_der_ki_entscheiden_markt_und_thema(
    wurzel, ki, titel, kategorie, bereich, stufe
):
    """Sonst stünden in einem Lauf ohne KI alle Meldungen gleichauf."""
    meldung = _meldung(titel, category=kategorie)
    _ordne_ein(wurzel, meldung, bereich=bereich, mit_ki=False)
    assert meldung["ctm_bezug"] == stufe


@pytest.mark.parametrize("inhalt", [None, ""])
def test_ohne_eigene_marken_laeuft_die_einordnung_weiter(wurzel, ki, inhalt):
    datei = wurzel / "config/ctm_fokus.yaml"
    datei.unlink() if inhalt is None else datei.write_text(inhalt, "utf-8")
    meldung = _mit_satz(titel="Telekom-Flat", ctm_bezug=9)
    assert _ordne_ein(wurzel, meldung) == (1, 0)
    assert meldung["ctm_bezug"] == UEBERTRAGBAR


@pytest.mark.parametrize("inhalt", ["{", "heimatmarkt_marken: [1, Telekom]"])
def test_eine_unlesbare_markenliste_kostet_nur_die_saetze(wurzel, ki, inhalt):
    """Der Lauf geht weiter, aber kein Satz erscheint ungeprüft."""
    (wurzel / "config/ctm_fokus.yaml").write_text(inhalt, "utf-8")
    meldung = _mit_satz()
    _ordne_ein(wurzel, meldung)
    assert "ctm_satz" not in meldung


# --- Der Satz „Was das für uns heißt“ -------------------------------------------------


def test_ein_belegter_satz_erscheint(wurzel, ki):
    meldung = _mit_satz("  Das drückt\n unsere Marge deutlich. ")
    assert _ordne_ein(wurzel, meldung) == (1, 0)
    assert meldung["ctm_satz"] == "Das drückt unsere Marge deutlich."


@pytest.mark.parametrize(
    "satz",
    [
        "Erste Flat in einem Nachbarmarkt – drückt die Preisuntergrenze.",
        "Wahrscheinlich müssen wir die Option nachziehen.",
        "Offen ist, ob Kunden in Deutschland das erwarten.",
        "Vodafone könnte damit Kunden durch Abwanderung verlieren.",
        "Das ist bzw. bleibt ein Risiko für alle.",
        "Das ist ein Risiko " + "und " * 24,
        "Darauf ist eine Antwort nötig.",
        "Das wirft eine Frage auf.",
        "Eine Chance für den nächsten Sommer.",
        "Eine Vorlage für den nächsten Sommer.",
        "Trifft das eigene Portfolio im Kern.",
        "Ein Risiko, denn das zeigt Wirkung bei Kunden.",
    ],
)
def test_ein_satz_mit_folge_fuer_uns_bleibt(wurzel, ki, satz):
    meldung = _mit_satz(satz)
    _ordne_ein(wurzel, meldung)
    assert meldung["ctm_satz"] == satz.strip()


@pytest.mark.parametrize(
    "satz",
    [
        "Das zeigt den Druck auf unsere Marge.",
        "Zeigt, dass unsere Marge sinkt.",
        "Unterstreicht das Risiko für unsere Marge.",
        "Dies zeigt den Druck auf unsere Marge.",
        "Verdeutlicht das Risiko für unsere Marge.",
        "Ein weiterer Schritt, der unsere Marge drückt.",
        "Bestätigt den Trend und drückt unsere Marge.",
        "Passt in den Trend und drückt unsere Marge.",
        "• Das drückt unsere Marge deutlich.",
        "Der Anbieter startet heute einen Tarif.",
        "Ein Risiko mehr.",
        "- Das drückt unsere Marge deutlich.",
        "Das drückt. Das zwingt. Das ist ein Risiko.",
        "Das ist ein Risiko " + "und " * 25,
    ],
)
def test_ein_satz_ohne_folge_fuer_uns_faellt_weg(wurzel, ki, satz):
    """Wer nur die Meldung wiederholt, kostet eine Zeile und sagt nichts."""
    meldung = _mit_satz(satz)
    assert _ordne_ein(wurzel, meldung) == (0, 1)
    assert "ctm_satz" not in meldung and not ki.fragen


@pytest.mark.parametrize("stufe", [HINTERGRUND, KONTEXT])
def test_ohne_bezug_zu_uns_gibt_es_keinen_satz(wurzel, ki, stufe):
    meldung = _mit_satz(ctm_bezug=stufe)
    _ordne_ein(wurzel, meldung)
    assert "ctm_satz" not in meldung and not ki.fragen


def test_jeder_bereich_wird_eingeordnet(wurzel, ki):
    meldung = _mit_satz("Der Anbieter startet heute einen Tarif.")
    _ordne_ein(wurzel, meldung, davor=(_mit_satz(),))
    assert "ctm_satz" not in meldung


# --- Kein Satz erscheint ungeprüft ---------------------------------------------------


@pytest.mark.parametrize(
    ("satz", "bleibt"),
    [
        ("Mit 34,95 Euro drückt das unsere Preise.", True),
        ("Eine Flat unter 35 Euro drückt unsere Preise.", True),
        ("Mit 12 Euro drückt das unsere Preise.", False),
        ("Mit 1.200 GB drückt das unsere Preise.", True),
    ],
)
def test_eine_erfundene_zahl_kostet_den_satz(wurzel, ki, satz, bleibt):
    meldung = _mit_satz(satz, titel="Flat für 34,95 Euro", summary="Mit 1200 GB.")
    _ordne_ein(wurzel, meldung)
    assert ("ctm_satz" in meldung, bool(ki.fragen)) == (bleibt, bleibt)


@pytest.mark.parametrize(
    ("quelle", "bleibt"),
    [
        ("Orange PRÜFT das.", False),
        ("Orange erwägt das.", False),
        ("Orange will Preise senken.", False),
        ("Orange könnte das tun.", False),
        ("Orange plans to cut.", False),
        ("Orange may cut.", False),
        ("Orange senkt Preise.", True),
        ("Orange plant mehr und startet heute.", True),
        ("Orange plant das ab sofort.", True),
        ("Orange plans to grow and launches today.", True),
    ],
)
def test_aus_einer_absicht_wird_keine_gewissheit(wurzel, ki, quelle, bleibt):
    gewiss = _mit_satz("Sehr wahrscheinlich müssen wir nachziehen.", titel=quelle)
    vorsichtig = _mit_satz("Wahrscheinlich müssen wir nachziehen.", titel=quelle)
    _ordne_ein(wurzel, gewiss, vorsichtig)
    assert ("ctm_satz" in gewiss, "ctm_satz" in vorsichtig) == (bleibt, True)


def test_jeder_satz_bekommt_sein_eigenes_urteil(wurzel, ki):
    """Die Prüfung liest in Stapeln; kein Urteil darf beim falschen Satz landen."""
    meldungen = [
        _mit_satz(titel=f"Anbieter {'ab'[n % 2]}", summary=f"Text {n}.")
        for n in range(25)
    ]
    ki.urteil = lambda e: {"belegt": e["titel"] == "Anbieter a", "grund": "falsch"}
    assert _ordne_ein(wurzel, *meldungen) == (13, 12)
    assert ["ctm_satz" in m for m in meldungen] == [n % 2 == 0 for n in range(25)]
    gelesen = [e for text in ki.eingaben() for e in json.loads(text)]
    assert [e["zusammenfassung"] for e in gelesen] == [f"Text {n}." for n in range(25)]
    assert {e["satz"] for e in gelesen} == {SATZ}
    assert len(ki.fragen) == 3 and ki.fragen[0]["max_tokens"] >= 16_000


def test_die_pruefung_liest_die_zusammenfassung_bis_zum_ende(wurzel, ki):
    text = "Der Anbieter hat einen neuen Tarif vorgestellt. " * 10 + "Ende."
    _ordne_ein(wurzel, _mit_satz(summary=text))
    [eintrag] = json.loads(ki.eingaben()[0])
    assert eintrag["zusammenfassung"] == text


def test_eine_kennung_als_text_zaehlt_auch(wurzel, ki):
    ki.antwort = '{"urteile": [{"id": "0", "belegt": true}]}'
    assert _ordne_ein(wurzel, _mit_satz()) == (1, 0)


def test_ein_urteil_ohne_kennung_kostet_die_anderen_nichts(wurzel, ki):
    ki.antwort = '{"urteile": [{"belegt": true}, {"id": 1, "belegt": true}]}'
    assert _ordne_ein(wurzel, _mit_satz(), _mit_satz()) == (1, 1)


def test_ein_gescheiterter_stapel_kostet_nur_seine_saetze(wurzel, ki):
    meldungen = [_mit_satz(titel=f"Nr {n}") for n in range(25)]
    ki.ausfall = lambda eingabe: '"Nr 10"' in eingabe
    assert _ordne_ein(wurzel, *meldungen) == (15, 10)
    assert ["ctm_satz" in m for m in meldungen[9:21]] == [True, *[False] * 10, True]


@pytest.mark.parametrize(
    "antwort",
    [
        "das ist kein JSON",
        "",
        '{"urteile": []}',
        '{"urteile": null}',
        "[1]",
        "5",
        '{"urteile": ["belegt"]}',
        '{"urteile": [{"id": 0, "belegt": "false"}]}',
        '{"urteile": [{"id": 7, "belegt": true}]}',
        '{"urteile": [{"id": 0}]}',
        '{"urteile": [{"id": null, "belegt": true}]}',
        httpx.Response(401, text="nein"),
    ],
)
def test_scheitert_die_pruefung_erscheint_der_satz_nicht(wurzel, ki, antwort):
    ki.antwort = antwort
    meldung = _mit_satz()
    assert _ordne_ein(wurzel, meldung) == (0, 1)
    assert "ctm_satz" not in meldung


def test_ohne_ki_erscheint_kein_satz(wurzel, ki):
    meldung = _mit_satz()
    assert _ordne_ein(wurzel, meldung, mit_ki=False) == (0, 1)
    assert "ctm_satz" not in meldung and not ki.fragen


def test_ist_die_pruefung_abgeschaltet_erscheint_kein_satz(wurzel, ki):
    _stelle_ein(wurzel, "settings", {"ctm_belegpruefung": False})
    meldung = _mit_satz()
    _ordne_ein(wurzel, meldung)
    assert "ctm_satz" not in meldung and not ki.fragen


def test_ohne_satz_wird_die_ki_nicht_gefragt(wurzel, ki):
    assert _ordne_ein(wurzel, _meldung(ctm_bezug=UEBERTRAGBAR)) == (0, 0)
    assert not ki.fragen


# --- Der Kasten auf der Startseite und in der Mail ------------------------------------


def _zeile(titel: str, **angaben) -> dict:
    return _mit_satz(
        titel=titel, **({"ctm_bezug": DIREKT, "operator": titel} | angaben)
    )


def test_der_kasten_zeigt_die_drei_wichtigsten(wurzel):
    """Erst die Nähe zu uns, dann die Wichtigkeit, dann die Zahl der Quellen."""
    zahl = {"ctm_satz": "Mit 900 Kanälen ein Risiko.", "summary": "900 Kanäle."}
    meldungen = [
        _zeile("vierter", ctm_bezug=UEBERTRAGBAR, relevance=5, **zahl),
        _zeile("dritter", relevance=3),
        _zeile("zweiter", relevance=4),
        _zeile("erster", relevance=4, quellenzahl=2),
    ]
    assert _kasten(*meldungen) == ["erster", "zweiter", "dritter"]
    assert _kasten(*meldungen[:2]) == ["dritter", "vierter"]


def test_der_kasten_bringt_jeden_anbieter_einmal():
    """Sonst stünden in einer Telekom-Woche nur Telekom-Zeilen da."""
    doppelt = [_zeile("a", operator="O2"), _zeile("b", operator="o2")]
    unbekannt = [_zeile("c", operator=""), _zeile("d", operator="")]
    assert _kasten(*doppelt, *unbekannt) == ["a", "c", "d"]
    ohne = [_zeile(t, operator="", source=q) for t, q in ("cX", "dX", "eY")]
    assert _kasten(*ohne) == ["c", "e"]


def test_bei_gleichstand_steht_die_neuere_meldung_oben():
    alt, neu = _zeile("alt", date="2026-11-30"), _zeile("neu", date="2026-12-01")
    assert _kasten(_zeile("ohne Datum"), alt, neu) == ["neu", "alt", "ohne Datum"]


@pytest.mark.parametrize(
    ("angaben", "steht_da"),
    [
        ({}, True),
        ({"ctm_satz": None}, False),
        ({"ctm_bezug": KONTEXT, "ctm_satz": "Mit 34 Euro.", "summary": "34"}, False),
        ({"ctm_bezug": None}, False),
        ({"ctm_satz": "Wort " * 20}, True),
        ({"ctm_satz": "Wort " * 21}, False),
    ],
)
def test_in_den_kasten_kommt_nur_ein_kurzer_satz_zu_uns(angaben, steht_da):
    assert _kasten(_zeile("a", **angaben)) == (["a"] if steht_da else [])


@pytest.mark.parametrize(
    ("satz", "quelle", "steht_da"),
    [
        ("Über 900 Kanäle setzen uns unter Druck.", "900 Kanäle.", True),
        ("Über 900 Kanäle setzen uns unter Druck.", "Viele Kanäle.", False),
        ("Viele Kanäle setzen uns unter Druck.", "900 Kanäle.", False),
        ("Mit 34,95 Euro setzt uns das unter Druck.", "Für 34,95 Euro.", True),
        ("Mit 9,99 Euro setzt uns das unter Druck.", "Für 9,99 Euro.", True),
        ("Alle 9 Kanäle setzen uns unter Druck.", "9 Kanäle.", False),
        ("Das Redmi 17C setzt uns unter Druck.", "Das Redmi 17C.", False),
    ],
)
def test_aus_anderen_maerkten_zaehlt_nur_ein_satz_mit_belegter_zahl(
    satz, quelle, steht_da
):
    """Ein Satz ohne nachprüfbare Zahl ist dort eine Vermutung."""
    angaben = {"ctm_bezug": UEBERTRAGBAR, "ctm_satz": satz}
    assert _kasten(_zeile("a", summary=quelle, **angaben)) == ["a"] * steht_da
    assert _kasten(_zeile(quelle, **angaben)) == [quelle] * steht_da


# --- Was die Wettbewerber gerade tun -------------------------------------------------

O2 = {"name": "Telefónica / O2", "aliases": ["O2"]}


def test_ein_profil_entsteht_aus_den_artikeln_ueber_den_anbieter(wurzel, ki):
    zug = {"title": "O2 senkt", "url": "https://blatt.test/0"}
    zug |= {"category": "Kampagne", "note": "Notiz"}
    ki.profil = {"summary": "Senkt Preise.", "themes": ["5G", 6], "moves": [zug]}
    artikel = [
        _artikel("O2 senkt Preise", 0, summary="Ab Montag."),
        _artikel("Preise sinken", 1, summary="Auch bei o2."),
        _artikel("Neue CO2-Bilanz", 2),
        _artikel("Das Modell O2X startet", 3),
        _artikel("O2 senkt Preise", 0),
    ]
    [profil] = _profile(wurzel, [O2], *artikel)
    assert (profil["name"], profil["n_items"]) == ("Telefónica / O2", 2)
    assert (profil["summary"], profil["themes"]) == ("Senkt Preise.", ["5G", "6"])
    assert profil["moves"] == [zug] and not profil["error"]
    _, _, liste = ki.eingaben()[0].partition("\n")
    erster, zweiter = json.loads(liste)
    assert erster == {
        "title": "O2 senkt Preise",
        "source": "Blatt",
        "date": "2026-12-01",
        "url": "https://blatt.test/0",
        "snippet": "Ab Montag.",
    }
    assert zweiter["title"] == "Preise sinken"
    anweisung = ki.fragen[0]["messages"][0]["content"]
    assert "Telefónica / O2" in anweisung and "Deutsch" in anweisung
    assert ki.fragen[0]["max_tokens"] >= 12_000


def test_die_ki_liest_die_neuesten_sechzehn_artikel(wurzel, ki):
    undatiert = _artikel("O2 ohne Datum", 99, published=None)
    alle = [_artikel(f"O2 Nachricht {n}", n) for n in range(20)]
    [profil] = _profile(wurzel, [O2], undatiert, *reversed(alle))
    assert profil["n_items"] == 16
    gelesen = json.loads(ki.eingaben()[0].partition("\n")[2])
    assert [a["title"] for a in gelesen] == [f"O2 Nachricht {n}" for n in range(16)]


def test_artikel_ohne_datum_stehen_hinten(wurzel, ki):
    undatiert = _artikel("O2 ohne Datum", 99, published=None)
    _profile(wurzel, [O2], undatiert, _artikel("O2 datiert", 1))
    gelesen = json.loads(ki.eingaben()[0].partition("\n")[2])
    assert [a["date"] for a in gelesen] == ["2026-11-30", None]


def test_ein_profil_hat_hoechstens_sechs_themen_und_acht_schritte(wurzel, ki):
    ki.profil = {"themes": list("abcdefgh"), "moves": [{"title": "x"}] * 12}
    [profil] = _profile(wurzel, [O2], _artikel("O2 senkt Preise"))
    assert (len(profil["themes"]), len(profil["moves"])) == (6, 8)
    assert profil["moves"][0]["category"] == "Sonstiges"


def test_ohne_artikel_bleibt_das_profil_leer(wurzel, ki):
    [profil] = _profile(wurzel, [O2], _artikel("Orange senkt Preise"))
    assert (profil["n_items"], profil["summary"], profil["error"]) == (0, "", "")
    assert not ki.fragen


def test_fehlende_listen_kosten_nicht_das_profil(wurzel, ki):
    ki.profil = {"summary": "Senkt Preise.", "themes": None, "moves": None}
    [profil] = _profile(wurzel, [{"name": "Orange"}], _artikel("Orange senkt Preise"))
    assert (profil["n_items"], profil["summary"]) == (1, "Senkt Preise.")
    assert (profil["themes"], profil["moves"], profil["error"]) == ([], [], "")


def test_ein_tippfehler_in_den_einstellungen_haelt_den_lauf_nicht_auf(wurzel, ki):
    artikel = _artikel("Orange senkt Preise")
    kaputt = {"name": "O2", "aliases": [1]}
    o2, orange = _profile(wurzel, [kaputt, {"name": "Orange"}], artikel)
    assert o2["error"] and orange["summary"] == "Senkt Preise."
    assert _profile(wurzel, ["Orange"], artikel) == []


def test_ein_unlesbarer_schritt_kostet_nur_sich_selbst(wurzel, ki):
    ki.profil = {"summary": "Senkt Preise.", "moves": ["x", {"title": "y"}]}
    [profil] = _profile(wurzel, [O2], _artikel("O2 senkt Preise"))
    assert profil["summary"] == "Senkt Preise."
    assert [z["title"] for z in profil["moves"]] == ["y"]


def test_ein_ausfall_kostet_nur_sein_eigenes_profil(wurzel, ki):
    ki.ausfall = lambda eingabe: "O2 senkt" in eingabe
    artikel = [_artikel("O2 senkt Preise"), _artikel("Orange senkt Preise", 1)]
    o2, orange = _profile(wurzel, [O2, {"name": "Orange"}], *artikel)
    assert (o2["n_items"], bool(o2["error"])) == (1, True)
    assert (orange["summary"], orange["error"]) == ("Senkt Preise.", "")


@pytest.mark.parametrize("antwort", ["kein JSON", "[1]", httpx.Response(401)])
def test_ein_gescheitertes_profil_nennt_den_ausfall(wurzel, ki, antwort):
    ki.antwort = antwort
    [profil] = _profile(wurzel, [O2, {"aliases": ["x"]}], _artikel("O2 senkt Preise"))
    assert (profil["name"], bool(profil["error"])) == (O2["name"], True)
    assert profil["n_items"] == 1
    assert (profil["summary"], profil["themes"], profil["moves"]) == ("", [], [])


# --- Was die Transparenzseite dazu erklärt --------------------------------------------


def test_die_transparenzseite_erklaert_stufen_und_unsicherheit(wurzel):
    skala = [{"wort": "denkbar", "bedeutung": "Die Quelle lässt es offen."}]
    _stelle_ein(wurzel, "ctm_fokus", FOKUS | {"sicherheitsskala": skala})
    (wurzel / "data/reports").mkdir(parents=True)
    (wurzel / "data/state").mkdir()
    lauf = {"duration_seconds": 1.0, "phases": [], "models": {}}
    bericht = {"date": "2026-12-01", "regions": {}, "stats": {}, "run": lauf}
    (wurzel / "data/reports/2026-12-01.json").write_text(json.dumps(bericht), "utf-8")
    render_site(wurzel / "site", wurzel / "data/reports", load_config(wurzel))
    html = (wurzel / "site/transparenz.html").read_text("utf-8")
    zeilen = {
        zeile.select_one(".col-region").text: zeile.select_one(".col-flex").text
        for zeile in BeautifulSoup(html, "html.parser").select(".rowtable-row")
        if zeile.select_one(".col-region") and zeile.select_one(".col-flex")
    }
    assert zeilen["denkbar"] == "Die Quelle lässt es offen."
    assert zeilen["Direkt für uns"].startswith("Deutscher Markt")
    assert "vergleichbaren Markt" in zeilen["Übertragbar"]
    assert "mittelbarer Wirkung" in zeilen["Kontext"]
    assert "ohne Endkundenbezug" in zeilen["Hintergrund"]
