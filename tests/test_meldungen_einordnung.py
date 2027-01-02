"""Einordnung: Was eine Meldung für uns bedeutet und was die Wettbewerber gerade tun.

Nur ``_ordne_ein``, ``_profile`` und ``_kasten`` kennen den Code des Bereichs.
Gefälscht ist allein die KI, und zwar am Netz. Wie die Website das Ergebnis zeigt,
prüfen ``test_startseite_kurzpfad`` und ``test_wettbewerb``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import yaml

from telco_radar import pipeline, versand
from telco_radar.analyze import einordnung, llm_sitzung
from telco_radar.analyze.takt import Takt
from telco_radar.config import load_config
from telco_radar.models import Item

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
        self.fragen: list[dict] = []

    def antworte(self, anfrage: httpx.Request) -> httpx.Response:
        frage = json.loads(anfrage.content)
        self.fragen.append(frage)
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


def _takt() -> Takt:
    return Takt(lambda: 0.0, lambda *_: None, pipeline._abgesichert)


def _ordne_ein(
    wurzel: Path, *meldungen: dict, bereich: str = "Europa", mit_ki: bool = True
) -> tuple[int, int]:
    """Ordnet die Meldungen ein und zählt belegte und verworfene Sätze."""
    regional = {bereich: {"region_summary": "", "highlights": list(meldungen)}}
    cfg = load_config(wurzel)
    bilanz = einordnung.einordnen(regional, cfg, wurzel, "modell", mit_ki, _takt())
    verworfen = (
        bilanz.ctm.get("saetze_verworfen", 0),
        bilanz.beleg.get("verworfen", 0),
    )
    return bilanz.beleg.get("belegt", 0), sum(verworfen)


def _profile(wurzel: Path, wettbewerber: list[dict], *artikel: Item) -> list[dict]:
    _stelle_ein(wurzel, "settings", {"focus_competitors": wettbewerber})
    cfg = load_config(wurzel)
    return einordnung.wettbewerber(cfg, list(artikel), "modell", "Deutsch", _takt())


def _kasten(*meldungen: dict) -> list[str]:
    """Die Überschriften im Kasten der Startseite; die Mail zeigt dieselben."""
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
    [(-1, 0), (0, 0), (1, 1), (2, 2), (3, 2), (9, 2)],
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


def test_ohne_eigene_marken_laeuft_die_einordnung_weiter(wurzel, ki):
    (wurzel / "config/ctm_fokus.yaml").unlink()
    meldung = _mit_satz(titel="Telekom-Flat", ctm_bezug=9)
    assert _ordne_ein(wurzel, meldung) == (1, 0)
    assert meldung["ctm_bezug"] == UEBERTRAGBAR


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
    ("satz", "quelle", "bleibt"),
    [
        ("Sehr wahrscheinlich müssen wir nachziehen.", "Orange prüft das.", False),
        ("Sehr wahrscheinlich müssen wir nachziehen.", "Orange plans to cut.", False),
        ("Sehr wahrscheinlich müssen wir nachziehen.", "Orange senkt Preise.", True),
        ("Sehr wahrscheinlich müssen wir nachziehen.", "Plant es ab sofort.", True),
        ("Wahrscheinlich müssen wir nachziehen.", "Orange prüft das.", True),
    ],
)
def test_aus_einer_absicht_wird_keine_gewissheit(wurzel, ki, satz, quelle, bleibt):
    meldung = _mit_satz(satz, titel="Meldung", summary=quelle)
    _ordne_ein(wurzel, meldung)
    assert ("ctm_satz" in meldung) == bleibt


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


@pytest.mark.parametrize(
    "antwort",
    [
        "das ist kein JSON",
        "",
        '{"urteile": []}',
        '{"urteile": null}',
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
    ohne_anbieter = [_zeile("c", operator=""), _zeile("d", operator="")]
    assert _kasten(*doppelt, *ohne_anbieter) == ["a", "c", "d"]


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
        ("Alle 9 Kanäle setzen uns unter Druck.", "9 Kanäle.", False),
        ("Das Redmi 17C setzt uns unter Druck.", "Das Redmi 17C.", False),
    ],
)
def test_aus_anderen_maerkten_zaehlt_nur_ein_satz_mit_belegter_zahl(
    satz, quelle, steht_da
):
    """Ein Satz ohne nachprüfbare Zahl ist dort eine Vermutung."""
    zeile = _zeile("a", ctm_bezug=UEBERTRAGBAR, ctm_satz=satz, summary=quelle)
    assert _kasten(zeile) == (["a"] if steht_da else [])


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


@pytest.mark.parametrize("antwort", ["kein JSON", "[1]", httpx.Response(401)])
def test_ein_gescheitertes_profil_nennt_den_ausfall(wurzel, ki, antwort):
    ki.antwort = antwort
    andere = {"name": "Orange"}
    artikel = [_artikel("O2 senkt Preise"), _artikel("Nur Regen", 1)]
    o2, orange = _profile(wurzel, [O2, andere, {"aliases": ["x"]}], *artikel)
    assert (o2["name"], bool(o2["error"]), o2["summary"]) == (O2["name"], True, "")
    assert (orange["name"], orange["error"], orange["moves"]) == ("Orange", "", [])
