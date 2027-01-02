"""Redaktion: bewertete Meldungen und die Antwort der KI hinein, Bericht heraus.

Nur ``_schreibe`` und ``_grund`` kennen den Code des Bereichs. Gefälscht ist allein
die KI (``Ki``), und zwar am Netz. Wie die Website den Bericht zeigt, prüft
``test_redaktion_kontinuitaet``.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
import yaml

from telco_radar import pipeline, veroeffentlichen
from telco_radar.analyze import bewertung as bewertung_mod
from telco_radar.analyze import llm_sitzung, redaktion_kontinuitaet
from telco_radar.config import load_config
from telco_radar.meldungen import ReportedTopics, Urteil
from telco_radar.models import Item

TAG = date(2026, 12, 1)
GESTERN = "2026-11-30"
KI_FELD = "KI & Modelle"
THEMENABSCHNITT = "## Technologie, Geräte & Regulierung"
ABSCHNITTE = {
    "## Auf einen Blick": "- Orange senkt Preise.",
    "## Das Wichtigste": "Vodafone hat ein Angebot gestartet.",
    "## Die wichtigsten Signale": "Detail. [Quelle](https://blatt.test/1)",
    "## Muster der Woche": "Ein Muster.",
}


def _text(abschnitte: dict[str, str]) -> str:
    return "\n\n".join(f"{kopf}\n{inhalt}" for kopf, inhalt in abschnitte.items())


BERICHT = _text(ABSCHNITTE)
MIT_THEMEN = _text(ABSCHNITTE | {THEMENABSCHNITT: "Ein Chip."})


class Ki:
    """Antwortet der Reihe nach mit ``antworten``, zuletzt immer mit der letzten."""

    def __init__(self) -> None:
        self.antworten: list[str | httpx.Response] = [BERICHT]
        self.fragen: list[dict] = []

    def antworte(self, anfrage: httpx.Request) -> httpx.Response:
        self.fragen.append(json.loads(anfrage.content))
        antwort = self.antworten[min(len(self.fragen), len(self.antworten)) - 1]
        if isinstance(antwort, httpx.Response):
            return antwort
        return httpx.Response(
            200, json={"choices": [{"message": {"content": antwort}}]}
        )

    def anweisung(self, nr: int = -1) -> str:
        return self.fragen[nr]["messages"][0]["content"]

    def gelesen(self, nr: int = -1) -> dict:
        return json.loads(self.fragen[nr]["messages"][1]["content"])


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
    (tmp_path / "data/state").mkdir(parents=True)
    (tmp_path / "data/reports").mkdir()
    dateien = {
        "settings": {"publish_requires_editorial_briefing": False},
        "watchlist": {"regions": {"europe": {"name": "Europa", "operators": []}}},
        "watchlist_extra": {"regions": {}},
        "news_sources": {"news_sources": []},
        "tech_sources": {"themen": {"ki": {"name": KI_FELD, "anbieter": []}}},
    }
    for name, inhalt in dateien.items():
        (tmp_path / f"config/{name}.yaml").write_text(yaml.safe_dump(inhalt), "utf-8")
    return tmp_path


def _schreibe(
    wurzel: Path,
    bewertet: dict[str, list[dict]] | None = None,
    *,
    gesammelt: list[Item] | None = None,
    mit_ki: bool = True,
    erster_lauf: bool = False,
    tag: date = TAG,
) -> dict:
    """Schreibt den Bericht des Tages und liefert ihn, wie er gespeichert ist."""
    cfg = load_config(wurzel)
    bereiche = {"europe": gesammelt or []}
    gemerkt = ReportedTopics(wurzel / "data/state/reported_topics.jsonl")
    if mit_ki:
        regional = {
            name: {"region_summary": "", "highlights": meldungen}
            for name, meldungen in (bewertet or {}).items()
        }
        ergebnis = bewertung_mod._redigieren(
            cfg,
            Urteil(regional),
            bereiche,
            (gemerkt.recent(), "modell", "Deutsch"),
            pipeline._abgesichert,
        )
    else:
        ergebnis = bewertung_mod._roh_digest(cfg, bereiche, False, erster_lauf)
    lauf = {"editor_used": ergebnis.editor_used, "duration_seconds": 1.0}
    veroeffentlichen.bericht_schreiben(
        wurzel,
        tag,
        (ergebnis.urteil.bereiche, ergebnis.body, []),
        {"sources_ok": 7, "new": 3},
        lauf,
        mit_ki,
        len(gesammelt or []),
    )
    veroeffentlichen.themen_merken(gemerkt, ergebnis.covered, ergebnis.editor_used, tag)
    return json.loads((wurzel / f"data/reports/{tag}.json").read_text("utf-8"))


def _grund(ausgefallen: dict[str, str], schluessel: bool = True) -> str:
    return redaktion_kontinuitaet.ausfallgrund(ausgefallen, schluessel)


def _bewertet(nr: int = 1, **angaben) -> dict:
    vorgabe = {"title": f"Meldung {nr}", "url": f"https://blatt.test/{nr}"}
    return vorgabe | {"relevance": 3} | angaben


def _gesammelt(anzahl: int, **angaben) -> list[Item]:
    return [
        Item(
            title=f"Meldung {nr}",
            url=f"https://blatt.test/{nr}",
            source_name="Blatt",
            region="europe",
            published=datetime(2026, 11, 30, tzinfo=UTC),
            **angaben,
        )
        for nr in range(anzahl)
    ]


def _lege_ab(wurzel: Path, tag: str, **angaben) -> None:
    """Ein früherer Bericht mit einer bewerteten Meldung."""
    bericht = {
        "date": tag,
        "briefing_md": f"Text vom {tag}",
        "regions": {"Europa": {"highlights": [_bewertet(url=f"https://{tag}.test")]}},
        "competitors": [{"name": tag}],
        "run": {"editor_used": True},
    } | angaben
    (wurzel / f"data/reports/{tag}.json").write_text(json.dumps(bericht), "utf-8")


def _adressen(bericht: dict) -> list[str]:
    return [h["url"] for r in bericht["regions"].values() for h in r["highlights"]]


# --- Die KI schreibt den Bericht ------------------------------------------------------


def test_der_bericht_ist_der_text_der_ki(wurzel, ki):
    bericht = _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert bericht["briefing_md"] == BERICHT
    assert bericht["run"]["editor_used"] and bericht["stats"]["bewertete"] == 1
    assert len(ki.fragen) == 1
    text = (wurzel / f"data/reports/{TAG}.md").read_text("utf-8")
    assert text.startswith("# Telco Radar - 2026-12-01\n")
    assert "7 ok" in text and "davon neu: 3" in text and BERICHT in text


def test_die_ki_bekommt_jede_bewertete_meldung(wurzel, ki):
    """Was sie nicht sieht, fehlt im Bericht und kommt nie wieder."""
    _schreibe(wurzel, {"Europa": [_bewertet(n) for n in range(119)]})
    gelesen = ki.gelesen()["regional_analyses"]["Europa"]["highlights"]
    assert [h["title"] for h in gelesen] == [f"Meldung {n}" for n in range(119)]


def test_die_ki_bekommt_genug_platz_zum_nachdenken(wurzel, ki):
    """Nachdenken, Bericht und Themenliste teilen sich den Platz."""
    _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert ki.fragen[0]["max_tokens"] >= 32_000


@pytest.mark.parametrize("zaun", ["```markdown\n{}\n```", "```\n{}```", "\n{}\n"])
def test_eine_verpackung_um_den_bericht_faellt_weg(wurzel, ki, zaun):
    ki.antworten = [zaun.format(BERICHT)]
    bericht = _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert bericht["briefing_md"] == BERICHT


@pytest.mark.parametrize("zaun", ["{}", "```json\n{}\n```", "`{}`"])
def test_berichtete_themen_kennt_die_ki_beim_naechsten_mal(wurzel, ki, zaun):
    liste = zaun.format('["Orange: Preis", 5]').replace("```json\n", "```")
    ki.antworten = [f"{BERICHT}\n===TOPICS===\n{liste}"]
    bericht = _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert bericht["briefing_md"] == BERICHT
    assert ki.gelesen()["already_covered_topics"] == []
    _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert ki.gelesen()["already_covered_topics"] == ["Orange: Preis", "5"]


@pytest.mark.parametrize("liste", ["", "Orange: Preis", '{"a": 1}'])
def test_eine_unlesbare_themenliste_kostet_nicht_den_bericht(wurzel, ki, liste):
    ki.antworten = [f"{BERICHT}\n===TOPICS===\n{liste}"]
    bericht = _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert bericht["briefing_md"] == BERICHT and len(ki.fragen) == 1
    _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert ki.gelesen()["already_covered_topics"] == []


# --- Ein Bericht, der nicht taugt, wird einmal nachgebessert -------------------------

RATSCHLAG = "Vodafone sollte nachziehen."


@pytest.mark.parametrize(
    "falsch, hinweis, nicht",
    [
        ("## Wochenrückblick\nText.", "Gliederung", "Ratschlaege"),
        (f"{BERICHT}\n\n## Wochenüberblick\nListe.", "Gliederung", "Ratschlaege"),
        (f"{BERICHT}\n{RATSCHLAG}", "Ratschlaege", "## Das Wichtigste\n## Die"),
        (f"{BERICHT}\nVodafone könnte folgen.", "Ratschlaege", "## Das Wichtigste\n##"),
        (f"{BERICHT}\nFür Vodafone: prüfen.", "Ratschlaege", "## Das Wichtigste\n##"),
        (f"{BERICHT}\n## Empfehlungen für Vodafone", "Ratschlaege", "## Das Wi\n##"),
    ],
    ids=[
        "falsche Überschriften",
        "Rohliste",
        "sollte",
        "könnte",
        "für",
        "Empfehlungen",
    ],
)
def test_ein_untauglicher_bericht_wird_mit_passendem_hinweis_neu_geschrieben(
    wurzel, ki, falsch, hinweis, nicht
):
    ki.antworten = [falsch, BERICHT]
    bericht = _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert bericht["briefing_md"] == BERICHT
    vorspann, zusatz = ki.anweisung().split(ki.anweisung(0))
    assert vorspann == ""
    assert hinweis in zusatz and nicht not in zusatz
    assert ki.gelesen() == ki.gelesen(0)


@pytest.mark.parametrize("fehlt", ABSCHNITTE)
def test_jeder_der_vier_abschnitte_ist_pflicht(wurzel, ki, fehlt):
    ki.antworten = [BERICHT.replace(fehlt, "## Anderes"), BERICHT]
    assert _schreibe(wurzel, {"Europa": [_bewertet()]})["briefing_md"] == BERICHT


@pytest.mark.parametrize("umlaut", ["ä", "ae"])
def test_themenfelder_verlangen_einen_eigenen_abschnitt(wurzel, ki, umlaut):
    bewertet = {"Europa": [_bewertet(1)], KI_FELD: [_bewertet(2)]}
    gut = MIT_THEMEN.replace("Geräte", f"Ger{umlaut}te")
    ki.antworten = [BERICHT, gut]
    assert _schreibe(wurzel, bewertet)["briefing_md"] == gut
    assert THEMENABSCHNITT in ki.anweisung(0) and KI_FELD in ki.anweisung(0)
    assert THEMENABSCHNITT in ki.anweisung().removeprefix(ki.anweisung(0))


def test_ohne_meldung_im_themenfeld_gibt_es_den_abschnitt_nicht(wurzel, ki):
    _schreibe(wurzel, {"Europa": [_bewertet()], KI_FELD: []})
    assert len(ki.fragen) == 1
    assert THEMENABSCHNITT not in ki.anweisung()


# --- Ohne Bericht der KI steht die Liste der Quellen da ------------------------------


@pytest.mark.parametrize(
    "antworten",
    [["## Falsch\na", f"{BERICHT}\n{RATSCHLAG}"], [httpx.Response(401)], [""]],
    ids=["zweimal untauglich", "abgelehnt", "leer"],
)
def test_ohne_brauchbaren_bericht_erscheint_die_gekennzeichnete_quellenliste(
    wurzel, ki, antworten
):
    ki.antworten = antworten
    bewertet = {"Europa": [_bewertet()]}
    bericht = _schreibe(wurzel, bewertet, gesammelt=_gesammelt(1, operator="Orange"))
    text = bericht["briefing_md"]
    assert text.startswith("## Redaktions-Fallback\n")
    assert "- **Orange**: [Meldung 0](https://blatt.test/0) (2026-11-30)" in text
    assert text.count("_") == 0, "nur ein Hinweis, nicht zwei mit derselben Aussage"
    assert bericht["run"]["editor_used"] is False
    assert len(ki.fragen) <= 2

    ki.antworten = [BERICHT]
    _schreibe(wurzel, bewertet)
    assert ki.gelesen()["already_covered_topics"] == [], "nur gelistet, nicht berichtet"


def test_ohne_ki_listet_der_bericht_hoechstens_zehn_meldungen_je_betreiber(wurzel, ki):
    gesammelt = [*_gesammelt(12, operator="Orange"), *_gesammelt(1)]
    bericht = _schreibe(wurzel, gesammelt=gesammelt, mit_ki=False)
    text = bericht["briefing_md"]
    assert "### Europa (13 neu)" in text
    assert text.count("- **Orange**") == 10 and "und 2 weitere" in text
    assert "- **Blatt**: [Meldung 0]" in text, "ohne Betreiber steht die Quelle"
    assert {h["category"] for h in bericht["regions"]["Europa"]["highlights"]} == {
        "Unbewertet"
    }
    assert {h["relevance"] for h in bericht["regions"]["Europa"]["highlights"]} == {
        None
    }
    assert "Erster Lauf" not in text and ki.fragen == []


def test_der_erste_lauf_sagt_dass_alles_neu_ist(wurzel, ki):
    bericht = _schreibe(wurzel, gesammelt=_gesammelt(1), mit_ki=False, erster_lauf=True)
    assert bericht["briefing_md"].startswith("> **Erster Lauf (Baseline):**")


@pytest.mark.parametrize(
    "schluessel, hinweis",
    [(True, "nicht erreichbar"), (False, "kein Zugang zu einem Analyse-Modell")],
)
def test_die_quellenliste_nennt_den_wahren_grund(
    wurzel, ki, monkeypatch, schluessel, hinweis
):
    if not schluessel:
        monkeypatch.delenv("LLM_API_KEY")
    bericht = _schreibe(wurzel, gesammelt=_gesammelt(1), mit_ki=False)
    assert hinweis in bericht["briefing_md"]


# --- Ein leerer Lauf nimmt der Website nicht die letzte Ausgabe ----------------------


def test_ohne_bewertete_meldung_bleibt_die_letzte_ausgabe_stehen(wurzel, ki):
    """Übersprungen wird, was keine eigene Redaktion hatte, und was danach kommt."""
    _lege_ab(wurzel, "2026-11-20")
    _lege_ab(wurzel, "2026-11-25")
    _lege_ab(wurzel, "2026-11-26", run={"editor_used": False})
    _lege_ab(wurzel, "2026-11-27", regions={"Europa": {"highlights": []}})
    _lege_ab(wurzel, "2026-11-28", redaktion_ausfall={"stand": "2026-11-20"})
    (wurzel / "data/reports/2026-11-29.json").write_text("{kaputt", "utf-8")
    _lege_ab(wurzel, "2026-12-02")
    bericht = _schreibe(wurzel, mit_ki=False)
    assert bericht["redaktion_ausfall"] == {
        "stand": "2026-11-25",
        "grund": "es gab keine neuen Meldungen zu bewerten",
    }
    assert bericht["briefing_md"] == "Text vom 2026-11-25"
    assert bericht["competitors"] == [{"name": "2026-11-25"}]
    assert _adressen(bericht) == ["https://2026-11-25.test"]
    zahlen = bericht["stats"]
    assert (zahlen["new"], zahlen["bewertete"]) == (3, 0), "Zahlen sind von heute"


def test_mit_bewerteten_meldungen_bleibt_die_eigene_ausgabe(wurzel, ki):
    _lege_ab(wurzel, GESTERN)
    bericht = _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert "redaktion_ausfall" not in bericht
    assert _adressen(bericht) == ["https://blatt.test/1"]


def test_ohne_fruehere_ausgabe_bleibt_der_bericht_leer(wurzel, ki):
    bericht = _schreibe(wurzel, mit_ki=False)
    assert "redaktion_ausfall" not in bericht and _adressen(bericht) == []
    assert "Keine neuen Meldungen" in bericht["briefing_md"]


def test_ein_zweiter_lauf_am_selben_tag_ergaenzt_den_ersten(wurzel, ki):
    _schreibe(wurzel, {"Europa": [_bewertet(1), _bewertet(2)], KI_FELD: [_bewertet(3)]})
    ki.antworten = [MIT_THEMEN]
    zweiter = _schreibe(wurzel, {"Europa": [_bewertet(4), _bewertet(1, relevance=5)]})
    europa = zweiter["regions"]["Europa"]["highlights"]
    assert [(h["title"], h["relevance"]) for h in europa] == [
        ("Meldung 4", 3),
        ("Meldung 1", 5),
        ("Meldung 2", 3),
    ]
    assert [h["title"] for h in zweiter["regions"][KI_FELD]["highlights"]] == [
        "Meldung 3"
    ]
    assert zweiter["stats"]["bewertete"] == 4


def test_ein_zweiter_lauf_ergaenzt_keine_uebernommene_ausgabe(wurzel, ki):
    _lege_ab(wurzel, str(TAG), redaktion_ausfall={"stand": GESTERN})
    bericht = _schreibe(wurzel, {"Europa": [_bewertet()]})
    assert _adressen(bericht) == ["https://blatt.test/1"]


ABGELEHNT = (
    'LLM fatal error: HTTP 401: {"error":{"message":"Authentication Fails, '
    'Your api key: ****0e0e is invalid"}}'
)
OHNE_ZUGANG = "Schluessel GROQ fehlt fuer x"
LEER = "daily token quota exhausted: GenerateRequestsPerDay"
ZU_LANGSAM = "LLM call failed after 3 attempts: ReadTimeout"


@pytest.mark.parametrize(
    "ausgefallen, grund",
    [
        ([ABGELEHNT, OHNE_ZUGANG], "der KI-Anbieter hat den Schlüssel abgelehnt"),
        ([LEER, ABGELEHNT], "das kostenlose KI-Kontingent war aufgebraucht"),
        (["HTTP 402"], "das kostenlose KI-Kontingent war aufgebraucht"),
        ([ZU_LANGSAM], "eine vorübergehende Störung des Analyse-Dienstes"),
        (
            [ABGELEHNT, ZU_LANGSAM],
            "eine vorübergehende Störung des Analyse-Dienstes",
        ),
        ([], "eine vorübergehende Störung des Analyse-Dienstes"),
    ],
)
def test_der_hinweis_nennt_nur_einen_grund_den_alle_modelle_belegen(ausgefallen, grund):
    assert _grund({f"modell{n}": g for n, g in enumerate(ausgefallen)}) == grund


def test_fehlt_der_schluessel_sagt_das_der_hinweis():
    assert _grund({"modell": ABGELEHNT}, False) == "kein KI-Schlüssel ist hinterlegt"


def test_ist_das_guthaben_leer_steht_das_im_bericht(wurzel, ki):
    _lege_ab(wurzel, GESTERN)
    ki.antworten = [httpx.Response(402)]
    bericht = _schreibe(wurzel, {"Europa": []}, gesammelt=_gesammelt(1))
    assert bericht["redaktion_ausfall"] == {
        "stand": GESTERN,
        "grund": "das kostenlose KI-Kontingent war aufgebraucht",
    }
