"""Meldungen bewerten: neue Meldungen und KI-Antworten hinein, Bewertetes heraus.

Nur ``_bewerte``, ``_pflege_themen`` und ``_themen`` kennen den Code des Bereichs.
Gefälscht ist allein die KI (``Ki``), und zwar am Netz.
"""

from __future__ import annotations

import itertools
import json
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import yaml

from telco_radar import meldungen as bereich
from telco_radar import pipeline
from telco_radar.analyze import llm, llm_sitzung
from telco_radar.analyze.takt import Takt
from telco_radar.collect import http
from telco_radar.config import load_config
from telco_radar.models import Item
from telco_radar.report import bilder

REPO = Path(__file__).parents[1]
TAG = datetime(2026, 12, 1, 11, tzinfo=UTC)
KEIN_JSON = "Ich habe darüber nachgedacht, aber"
EINSTELLUNGEN = {"llm_max_workers": 3, "analyst_batch_workers": 4}
FOKUS = {
    "heimatmarkt_marken": ["Telekom", "congstar"],
    "direkte_stichworte": ["flat", "lieferzeit", "vorbestell"],
}
MESSE = {
    "slug": "messe",
    "titel": "Große Messe",
    "leitsatz": "Was auf der Messe zu sehen ist.",
    "zeitraum": {"von": "11-20", "bis": "12-05"},
    "suchwoerter": ["cyber messe"],
}
DAUERTHEMA = {"slug": "brillen", "titel": "Brillen", "suchwoerter": ["brille"]}


class Ki:
    """Die KI, wie ein Lauf sie von außen sieht; ``fragen`` hält fest, was sie bekam."""

    def __init__(self) -> None:
        self.dasselbe = lambda a, b: False
        self.unwichtig: set[str] = set()
        self.sortiert = None
        self.note: dict[str, int] = {}
        self.thema: dict | None = None
        self.kaputt = lambda art, titel: None
        self.fragen: list[tuple[str, list[str]]] = []
        self.gruppen: list[dict] = []
        self.platz: dict[str, int] = {}
        self.modell: dict[str, str] = {}
        self.letzte: dict[str, str] = {}
        self.dauer = 0.0
        self.laufend: Counter[str] = Counter()
        self.hoechststand: Counter[str] = Counter()
        self._sperre = threading.Lock()

    def gefragt(self, art: str) -> list[list[str]]:
        """Die Überschriften jeder Frage dieser Art."""
        return [titel for a, titel in self.fragen if a == art]

    def antworte(self, anfrage: httpx.Request) -> httpx.Response:
        auftrag = json.loads(anfrage.content)
        frage = auftrag["messages"][1]["content"]
        art, zeilen, titel = self._verstehe(frage)
        with self._sperre:
            self.fragen.append((art, titel))
            self.letzte[art] = frage
            self.platz[art] = auftrag["max_tokens"]
            self.modell[art] = auftrag["model"]
            self.laufend[art] += 1
            self.hoechststand[art] = max(self.hoechststand[art], self.laufend[art])
        time.sleep(self.dauer)
        with self._sperre:
            self.laufend[art] -= 1
        antwort = self.kaputt(art, titel)
        if isinstance(antwort, httpx.Response):
            return antwort
        if antwort is None:
            antwort = json.dumps(getattr(self, f"_{art}")(zeilen))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": antwort}}]}
        )

    def _verstehe(self, frage: str) -> tuple[str, list, list[str]]:
        if not frage.startswith(("{", "[")):
            zeilen = json.loads(frage.partition("\n")[2])
            art = "bewerten" if frage.startswith("NEW") else "vorsortieren"
            return art, zeilen, [z.get("titel") or z["title"] for z in zeilen]
        daten = json.loads(frage)
        if "A" in daten:
            return "vergleichen", daten, [daten["A"]["titel"], daten["B"]["titel"]]
        if "kandidaten" in daten:
            self.gruppen = daten["kandidaten"]
            titel = [m["titel"] for k in self.gruppen for m in k["meldungen"]]
            return "themen", self.gruppen, titel
        return "aufheben", daten, []

    def _vergleichen(self, paar: dict) -> dict:
        return {"gleich": self.dasselbe(paar["A"]["titel"], paar["B"]["titel"])}

    def _vorsortieren(self, zeilen: list[dict]) -> object:
        if self.sortiert:
            return self.sortiert(zeilen)
        return [
            {"nr": z["nr"], "behalten": z["titel"] not in self.unwichtig, "grund": "PR"}
            for z in zeilen
        ]

    def _bewerten(self, zeilen: list[dict]) -> dict:
        noten = [(z, self.note.get(z["title"], 3)) for z in zeilen]
        return {
            "region_summary": "Viel los.",
            "highlights": [
                {
                    "title": z["title"],
                    "url": z["url"],
                    "relevance": n,
                    "summary": z["text"],
                }
                for z, n in noten
            ],
        }

    def _themen(self, kandidaten: list[dict]) -> list[dict]:
        """Ein Urteil je Gruppe; ohne ``thema`` ist keine Gruppe ein Ereignis."""
        if self.thema is None:
            return [{"i": k["i"], "thema": False} for k in kandidaten]
        return [{"i": k["i"], "thema": True} | self.thema for k in kandidaten]

    def _aufheben(self, _: list) -> list:
        return []


@dataclass(frozen=True)
class Lauf:
    """Was ein Lauf bewertet hat, für welche Bereiche, und was er aussortiert hat."""

    bewertet: list[dict]
    bereiche: list[str]
    vorsortierung: dict

    def titel(self) -> list[str]:
        return [h["title"] for h in self.bewertet]

    def quellen(self) -> list[int]:
        """Je Ereignis, wie viele Quellen darunter stehen, die größten zuerst."""
        anzahl = (1 + len(h.get("weitere_quellen", [])) for h in self.bewertet)
        return sorted(anzahl, reverse=True)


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
    for netz in (http, bilder):
        monkeypatch.setattr(netz, "TRANSPORT", None)
    return ki


@pytest.fixture
def wurzel(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "data/state").mkdir(parents=True)
    (tmp_path / "data/reports").mkdir()
    regionen = {r: {"name": r, "operators": []} for r in ("europe", "asia")}
    dateien = {
        "watchlist": {"regions": regionen},
        "watchlist_extra": {"regions": {}},
        "news_sources": {"news_sources": []},
        "ctm_fokus": FOKUS,
        "anlaesse": {"anlaesse": [MESSE, DAUERTHEMA]},
    }
    for name, inhalt in dateien.items():
        (tmp_path / f"config/{name}.yaml").write_text(yaml.safe_dump(inhalt), "utf-8")
    return tmp_path


def _takt(stoppuhr) -> Takt:
    return Takt(stoppuhr, lambda *_: None, pipeline._abgesichert)


def _bewerte(
    wurzel: Path,
    *meldungen: Item,
    tag: datetime = TAG,
    mit_ki: bool = True,
    laufzeit: Callable[[], float] = lambda: 0.0,
    **einstellungen,
) -> Lauf:
    """Ein Lauf vom Bündeln bis zum Gedächtnis; Bekanntes bleibt wie im Betrieb weg."""
    (wurzel / "config/settings.yaml").write_text(
        yaml.safe_dump(EINSTELLUNGEN | einstellungen), "utf-8"
    )
    cfg = load_config(wurzel)
    stand = wurzel / "data/state"
    gesehen = bereich.SeenStore(stand / "seen.jsonl")
    neu = gesehen.filter_new(list(meldungen))

    modelle = pipeline.Modelle("modell", "", "billig", {}, "")
    ki = pipeline._meldungen_ki(modelle)
    phase = _takt(laufzeit).phase
    neuheit = pipeline.Neuheit(gesehen, False, neu, {})
    buendel = pipeline._buendeln(
        neuheit, cfg, stand, ki if mit_ki else None, lambda: tag, laufzeit, phase
    )
    bereiche, bilanz = bereich.je_bereich(buendel.ereignisse), {}
    if mit_ki:
        bereiche, bilanz = pipeline._vorsortieren(
            bereiche, cfg, ki, 0.0, laufzeit, phase
        )
    urteil = bereich.bewerte(bereiche, cfg, ki, "Deutsch")
    bereich.ergaenze_herkunft(urteil, neu, buendel.ereignisse)
    bereich.merke_gelesenes(
        buendel.ereignisse,
        buendel.nachdrucke,
        urteil,
        (gesehen, buendel.gedaechtnis),
        tag,
    )
    bewertet = [h for r in urteil.bereiche.values() for h in r["highlights"]]
    return Lauf(bewertet, list(urteil.bereiche), bilanz)


def _pflege_themen(
    wurzel: Path, *meldungen: dict, tag: date | None = None, mit_ki: bool = True
) -> dict[str, dict]:
    """Führt die Themenseiten nach und legt den Bericht des Tages ins Archiv."""
    heute = tag or TAG.date()
    modelle = pipeline.Modelle("modell", "", "billig", {}, "") if mit_ki else None
    takt = _takt(time.monotonic)
    pipeline._themenseiten(list(meldungen), wurzel, heute, modelle, takt)
    regional = {"europe": {"highlights": list(meldungen)}}
    bericht = json.dumps({"date": heute.isoformat(), "regions": regional})
    (wurzel / f"data/reports/{heute}.json").write_text(bericht, "utf-8")
    return _themen(wurzel)


def _themen(wurzel: Path) -> dict[str, dict]:
    """Die Themen, die gerade eine Seite haben."""
    return {t["slug"]: t for t in bereich.lade_themen(wurzel / "data/state")}


_laufend = itertools.count()


def _meldung(titel: str, *, vor_stunden: float | None = 0, **angaben) -> Item:
    """Eine gesammelte Meldung; ohne Angabe hat jede eine eigene Adresse und Quelle."""
    nr = next(_laufend)
    alter = None if vor_stunden is None else TAG - timedelta(hours=vor_stunden)
    vorgabe = {"url": f"https://blatt{nr}.test/a", "source_name": f"Blatt {nr}"}
    return Item(
        title=titel, published=alter, **({"region": "europe"} | vorgabe | angaben)
    )


def _viele(anzahl: int, **angaben) -> list[Item]:
    """Meldungen, die nichts miteinander zu tun haben, die neueste zuerst."""
    return [
        _meldung(f"wort{nr}a wort{nr}b wort{nr}c", vor_stunden=n / 100, **angaben)
        for n, nr in enumerate(itertools.islice(_laufend, anzahl))
    ]


def _kaputt(art: str, antwort: object = KEIN_JSON, titel: str = ""):
    """Die KI scheitert an dieser Art Frage, auf Wunsch nur bei dieser Überschrift."""
    return lambda a, alle: (
        antwort if a == art and (not titel or titel in alle) else None
    )


# --- Dasselbe Ereignis aus mehreren Quellen ------------------------------------------

DIGI = (
    "Tras Movistar, O2 y Orange, Digi estrena un filtro para identificar las "
    "llamadas spam",
    "Digi lanza un nuevo servicio gratis que te avisará cuando recibas una llamada "
    "de spam",
)
ZAYO = "Zayo teams with Nvidia to expand AI network capacity"


@pytest.mark.parametrize(
    "titel",
    [
        (
            ZAYO,
            "Zayo teams with NVIDIA to scale network capacity for AI factories",
            "Zayo Teams with NVIDIA to Scale Critical Network Capacity for AI",
        ),
        (
            "Indosat launches 1 GW AI infra play with $800M Ooredoo backing",
            "Indosat makes 1GW Indonesian AI data centre play",
        ),
        (
            "SpaceX small cell plan serves up more Musk madness",
            "Musk’s Starlink plots small cell rollout to rival US mobile operators",
        ),
        (
            "Freenet: Telekom-Flat für 34,95 € im Monat",
            "Freenet verkauft Unlimited-Angebot zum Preis von 34,95 Euro",
        ),
        (
            "Improving GPT-5.6 Sol in ChatGPT and expanding access to GPT-5.6 Luna "
            "for free users",
            "ChatGPT cambia y elimina los límites en GPT-5.6 Luna para OpenAI",
        ),
    ],
    ids=["fast gleiche Worte", "gemeinsame Zahl", "zwei Namen", "Preis", "Version"],
)
def test_ein_ereignis_aus_mehreren_quellen_ist_eine_meldung_mit_belegen(
    wurzel, ki, titel
):
    meldungen = [_meldung(t, vor_stunden=n) for n, t in enumerate(titel)]
    (ereignis,) = _bewerte(wurzel, *reversed(meldungen)).bewertet
    assert ereignis["title"] == titel[0], "die neueste führt"
    assert [b["title"] for b in ereignis["weitere_quellen"]] == list(titel[1:])
    belege = [(b["source"], b["url"]) for b in ereignis["weitere_quellen"]]
    assert belege == [(m.source_name, m.url) for m in meldungen[1:]]


@pytest.mark.parametrize(
    "eine, andere",
    [
        (
            {"titel": "Ooredoo plans AI data centre", "summary": "It needs 1 GW."},
            {"titel": "Ooredoo reveals giant Jakarta AI campus project, 1GW"},
        ),
        ({"titel": ZAYO}, {"titel": ZAYO, "vor_stunden": None}),
        (
            {"titel": "Indosat launches 1 GW AI play", "operator": "Ooredoo"},
            {
                "titel": "IOH makes 1GW Indonesian AI data centre play",
                "operator": "Indosat Ooredoo Hutchison",
            },
        ),
    ],
    ids=["die Zahl steht nur im Text", "ohne Datum", "Betreiber mit langem Namen"],
)
def test_auch_diese_paare_sind_ein_ereignis(wurzel, ki, eine, andere):
    assert _bewerte(wurzel, _meldung(**eine), _meldung(**andere)).quellen() == [2]


TARIF = "startet neuen Tarif mit unbegrenztem Datenvolumen"


@pytest.mark.parametrize(
    "eine, andere",
    [
        (
            {"titel": f"Vodafone {TARIF}", "operator": "Vodafone"},
            {"titel": f"Orange {TARIF}", "operator": "Orange"},
        ),
        (
            {"titel": "Zain launches eSIM roaming bundle for travellers"},
            {"titel": "Batelco launches eSIM roaming bundle for tourists"},
        ),
        (
            {"titel": "Zain Expands Network for travellers"},
            {"titel": "Batelco Expands Network for tourists"},
        ),
        (
            {"titel": "ee startet slicing für firmen", "source_name": "Blatt"},
            {"titel": "ee startet slicing für familien", "source_name": "Blatt"},
        ),
        ({"titel": ZAYO}, {"titel": ZAYO, "vor_stunden": 73}),
        (
            {"titel": "Ericsson nennt 2026 als Wendejahr beim Umsatz"},
            {"titel": "Ericsson will ab 2026 sparsamere Antennen bauen"},
        ),
        (
            {"titel": "Ericsson puts 600 people to work on coverage"},
            {"titel": "Ericsson opens 600 square metre lab near Stockholm"},
        ),
    ],
    ids=[
        "zwei Betreiber",
        "zwei Firmen, gleicher Satzbau",
        "nur ein großes Tätigkeitswort gemeinsam",
        "ein Blatt schreibt zweimal, ohne Firmennamen",
        "drei Tage später",
        "Jahreszahl zählt nicht",
        "kleine Zahl ohne Einheit zählt nicht",
    ],
)
def test_verschiedene_ereignisse_bleiben_getrennt(wurzel, ki, eine, andere):
    assert _bewerte(wurzel, _meldung(**eine), _meldung(**andere)).quellen() == [1, 1]


def test_allerweltsworte_verbinden_keine_meldungen(wurzel, ki):
    ki.dasselbe = lambda a, b: True
    titel = "Anbieter{0} Expands Cloud Networks for Enterprise Customers in Region {0}"
    meldungen = [_meldung(titel.format(n)) for n in range(40)]
    assert _bewerte(wurzel, *meldungen).quellen() == [1] * 40


def test_die_ki_wird_nicht_gefragt_wenn_nur_branchenworte_gleich_sind(wurzel, ki):
    netze = [_meldung(f"network eigen{n}a eigen{n}b") for n in range(45)]
    eine_firma = [
        _meldung(t, operator="Digi") for t in ("Gratis Filter", "Neue Chefin")
    ]
    _bewerte(wurzel, *netze, *eine_firma, *_viele(400))
    assert ki.gefragt("vergleichen") == []


def test_eine_meldung_kommt_zum_aehnlichsten_ereignis(wurzel, ki):
    titel = [
        "filter spam anruf handy gratis start",
        "filter spam laden berlin kaffee tee",
        "filter spam anruf handy gratis berlin",
    ]
    meldungen = [
        _meldung(t, operator="Digi", vor_stunden=n) for n, t in enumerate(titel)
    ]
    erstes, _ = sorted(_bewerte(wurzel, *meldungen).bewertet, key=lambda h: h["title"])
    assert [b["title"] for b in erstes["weitere_quellen"]] == [titel[2]]


def test_die_ki_wird_zuerst_nach_dem_aussichtsreichsten_paar_gefragt(wurzel, ki):
    titel = [
        "filter spam anruf handy gratis",
        "filter laden kaffee berlin tee",
        "filter spam rom paris wien",
    ]
    meldungen = [
        _meldung(t, operator="Digi", vor_stunden=n) for n, t in enumerate(titel)
    ]
    _bewerte(wurzel, *meldungen, cluster_max_llm_pruefungen=1)
    assert ki.gefragt("vergleichen") == [[titel[0], titel[2]]]


@pytest.mark.parametrize("ist_dasselbe", [True, False])
def test_im_zweifel_entscheidet_die_ki_ob_es_dasselbe_ereignis_ist(
    wurzel, ki, ist_dasselbe
):
    ki.dasselbe = lambda a, b: ist_dasselbe
    meldungen = [_meldung(t, operator="Digi") for t in DIGI]
    assert _bewerte(wurzel, *meldungen).quellen() == ([2] if ist_dasselbe else [1, 1])
    assert ki.gefragt("vergleichen") == [list(DIGI)]


@pytest.mark.parametrize(
    "antwort", [KEIN_JSON, "", httpx.Response(401), "[true]", '{"gleich": "false"}']
)
def test_ohne_klares_ja_der_ki_bleiben_zweifelsfaelle_getrennt(wurzel, ki, antwort):
    ki.kaputt = _kaputt("vergleichen", antwort)
    meldungen = [_meldung(t, operator="Digi") for t in DIGI]
    assert _bewerte(wurzel, *meldungen).quellen() == [1, 1]


def test_kurze_firmennamen_verhindern_das_zusammenfassen_nicht(wurzel, ki):
    """„EE“ ist zu kurz, um als Name zu gelten; am 27.08.2026 standen deshalb vier
    Meldungen über dasselbe auf der Titelseite."""
    slicing = [
        "EE unveils UK’s first commercial 5G network slicing service",
        "EE introduces premium ‘Fast Lane’ 5G network slicing service",
        "EE launches 5G+ network slice for consumers and small businesses",
        "EE joins Europe's growing 5G slicing cohort with consumer offer",
    ]
    fremd = "EE has flown the Ryanair model into 5G"
    ki.dasselbe = lambda a, b: True
    meldungen = [_meldung(t, vor_stunden=n) for n, t in enumerate([*slicing, fremd])]
    lauf = _bewerte(wurzel, *meldungen)
    assert lauf.quellen() == [4, 1]
    assert fremd in lauf.titel()


def test_ein_ereignis_sammelt_hoechstens_acht_quellen(wurzel, ki):
    gleiche = [_meldung(ZAYO) for _ in range(20)]
    assert _bewerte(wurzel, *gleiche, *_viele(150)).quellen()[:4] == [8, 8, 4, 1]


def test_beim_zusammenfassen_geht_keine_meldung_verloren(wurzel, ki):
    """Am 11.08.2026 brach ein Lauf ab, weil das Zusammenlegen Gruppen verschob."""
    ki.dasselbe = lambda a, b: True
    worte = ["alpha beta gamma delta", "epsilon zeta eta theta", "iota kappa lambda my"]
    meldungen = [
        _meldung(f"Marke{m} {w} thema{m}", operator=f"Marke{m}", vor_stunden=m)
        for m in range(12)
        for w in worte
    ]
    lauf = _bewerte(wurzel, *meldungen)
    adressen = [h["url"] for h in lauf.bewertet]
    adressen += [b["url"] for h in lauf.bewertet for b in h.get("weitere_quellen", [])]
    assert sorted(adressen) == sorted(m.url for m in meldungen)
    assert lauf.quellen() == [3] * 12


@pytest.mark.parametrize(
    "titel, quellen",
    [
        ([DIGI[0], DIGI[1], DIGI[1]], [3]),
        (
            ["anna anton xaver xenia xaras", "anna anton bert yann yves"]
            + ["bert zara zeno zita zoe"],
            [2, 1],
        ),
        ([f"filter eins{n} zwei{n} drei{n}" for n in range(12)], [8, 1, 1, 1, 1]),
    ],
    ids=["mit ihren Belegen", "Ziel schon aufgegangen", "höchstens acht"],
)
def test_sagt_die_ki_immer_ja_bleiben_die_gruppen_trotzdem_heil(
    wurzel, ki, titel, quellen
):
    ki.dasselbe = lambda a, b: True
    meldungen = [
        _meldung(t, operator="Digi", vor_stunden=n) for n, t in enumerate(titel)
    ]
    assert _bewerte(wurzel, *meldungen).quellen() == quellen


@pytest.mark.parametrize(
    "vorgabe, andere, fragen",
    [(None, 0, 40), (None, 100, 50), (None, 500, 120), (5, 0, 5)],
    ids=["wenige Meldungen", "ein Viertel", "nie mehr als 120", "eingestellt"],
)
def test_die_zahl_der_fragen_nach_demselben_ereignis_waechst_mit_der_menge(
    wurzel, ki, vorgabe, andere, fragen
):
    paare = 50 if andere < 500 else 130
    meldungen = [
        _meldung(f"{t} {n}", operator=f"Marke{n}") for n in range(paare) for t in DIGI
    ]
    _bewerte(wurzel, *meldungen, *_viele(andere), cluster_max_llm_pruefungen=vorgabe)
    assert len(ki.gefragt("vergleichen")) == fragen


@pytest.mark.parametrize(
    "titel, tage, erscheint",
    [
        ("Zayo teams with NVIDIA to expand AI network capacity", 1, False),
        ("Zayo teams with NVIDIA to expand AI network capacity", 5, True),
        ("Zayo meldet Quartalszahlen mit höherem Umsatz", 1, True),
        ("Colt to expand AI network capacity", 1, True),
    ],
    ids=["Nachdruck", "Tage später ist es neu", "anderes Ereignis", "andere Firma"],
)
def test_ein_nachdruck_am_naechsten_tag_erscheint_nicht_noch_einmal(
    wurzel, ki, titel, tage, erscheint
):
    _bewerte(wurzel, _meldung(ZAYO))
    morgen = TAG + timedelta(days=tage)
    lauf = _bewerte(wurzel, _meldung(titel, vor_stunden=-24 * tage), tag=morgen)
    assert lauf.titel() == ([titel] if erscheint else [])


def test_ein_nachdruck_gilt_als_erledigt(wurzel, ki):
    _bewerte(wurzel, _meldung(ZAYO))
    nachdruck = _meldung(ZAYO, vor_stunden=-24)
    _bewerte(wurzel, nachdruck, tag=TAG + timedelta(days=1))
    assert _bewerte(wurzel, nachdruck, tag=TAG + timedelta(days=9)).titel() == []


def test_ein_lauf_ohne_ki_fragt_keine_ki_nach_dubletten_oder_wichtigkeit(wurzel, ki):
    _bewerte(wurzel, *[_meldung(t, operator="Digi") for t in DIGI], mit_ki=False)
    assert ki.gefragt("vergleichen") == ki.gefragt("vorsortieren") == []


def test_ein_schalter_stellt_die_fragen_nach_demselben_ereignis_ab(wurzel, ki):
    meldungen = [_meldung(t, operator="Digi") for t in DIGI]
    _bewerte(wurzel, *meldungen, cluster_llm_pruefung=False)
    assert ki.gefragt("vergleichen") == []


def test_unlesbare_zeilen_im_ereignisgedaechtnis_stoeren_nicht(wurzel, ki):
    zeilen = ["{kaputt", "{}", "5", '{"cluster_id": "a", "letztes_datum": "neulich"}']
    (wurzel / "data/state/clusters.jsonl").write_text("\n".join(zeilen), "utf-8")
    assert _bewerte(wurzel, _meldung(ZAYO)).titel() == [ZAYO]


# --- Vorsortieren: Unwichtiges fällt weg, bevor die teure KI liest -------------------


def test_aussortiertes_wird_nicht_bewertet_und_kommt_nicht_wieder(wurzel, ki):
    meldungen = _viele(4)
    ki.unwichtig = {meldungen[1].title}
    lauf = _bewerte(wurzel, *meldungen)
    assert lauf.titel() == [meldungen[n].title for n in (0, 2, 3)]
    assert (lauf.vorsortierung["angeboten"], lauf.vorsortierung["verworfen"]) == (4, 1)
    assert lauf.vorsortierung["stichprobe"] == [
        {
            "titel": meldungen[1].title,
            "quelle": meldungen[1].source_name,
            "grund": "PR",
        }
    ]
    assert _bewerte(wurzel, *meldungen).titel() == []


def test_ein_ganz_aussortierter_bereich_steht_nicht_im_bericht(wurzel, ki):
    europa, asien = _viele(1)[0], _meldung("Jio sponsert Turnier", region="asia")
    ki.unwichtig = {asien.title}
    assert _bewerte(wurzel, europa, asien).bereiche == ["europe"]


def test_zum_vorsortieren_genuegt_der_anfang_des_textes(wurzel, ki):
    gelesen = []
    ki.sortiert = lambda zeilen: gelesen.extend(z["text"] for z in zeilen) or []
    _bewerte(wurzel, _meldung("Orange senkt Preise", summary="a" * 2_000))
    assert gelesen == ["a" * 400]


def test_auch_ein_nein_der_ki_wirft_geschuetztes_nicht_hinaus(wurzel, ki):
    ki.sortiert = lambda _: [{"nr": nr, "behalten": False} for nr in (0, 1)]
    frei = _meldung("Orange verkauft Sendemasten")
    lauf = _bewerte(wurzel, _meldung("Telekom beruft Chefin"), frei)
    assert ki.gefragt("vorsortieren") == [[frei.title]]
    assert lauf.titel() == ["Telekom beruft Chefin"]


def test_alle_bereiche_werden_gleichzeitig_und_mit_dem_billigen_modell_vorsortiert(
    wurzel, ki
):
    ki.dauer = 0.1
    europa, asien = _viele(3), _viele(2, region="asia")
    ki.unwichtig = {europa[0].title, asien[0].title}
    bilanz = _bewerte(wurzel, *europa, *asien).vorsortierung
    assert (bilanz["angeboten"], bilanz["verworfen"]) == (5, 2)
    assert ki.hoechststand["vorsortieren"] == 2
    assert (ki.modell["vorsortieren"], ki.modell["bewerten"]) == ("billig", "modell")


def test_ohne_lesbare_liste_deutscher_marken_wird_nichts_aussortiert(wurzel, ki):
    (wurzel / "config/ctm_fokus.yaml").write_text("{", "utf-8")
    meldungen = _viele(2)
    ki.unwichtig = {m.title for m in meldungen}
    assert len(_bewerte(wurzel, *meldungen).titel()) == 2


@pytest.mark.parametrize(
    "angaben, geschuetzt",
    [
        ({"titel": "Telekom beruft Finanzchefin"}, True),
        ({"titel": "Neues Angebot", "operator": "congstar"}, True),
        ({"titel": "Neues Angebot", "summary": "Die Telekom zieht nach."}, True),
        ({"titel": "Anbieter verkürzt Lieferzeit auf zwei Tage"}, True),
        ({"titel": "Gerät ab heute vorbestellbar"}, True),
        ({"titel": "Inflation drückt die Umsätze"}, False),
        ({"titel": "Orange beruft Finanzchefin"}, False),
    ],
    ids=[
        "deutsche Marke",
        "Marke als Betreiber",
        "Marke im Text",
        "Stichwort",
        "Wortanfang",
        "flat in Inflation",
        "ohne Bezug",
    ],
)
def test_was_den_deutschen_markt_betrifft_wird_nie_aussortiert(
    wurzel, ki, angaben, geschuetzt
):
    ki.unwichtig = {angaben["titel"]}
    assert bool(_bewerte(wurzel, _meldung(**angaben)).titel()) is geschuetzt


def _mit(**felder):
    return lambda zeilen: [{"nr": z["nr"]} | felder for z in zeilen]


@pytest.mark.parametrize(
    "antwort, faellt_weg",
    [
        (_mit(behalten=False), True),
        (_mit(behalten="nein"), True),
        (_mit(behalten=0), True),
        (lambda zeilen: {"meldungen": _mit(behalten=False)(zeilen)}, True),
        (lambda zeilen: ["?", {"nr": "?"}, *_mit(behalten=False)(zeilen)], True),
        (
            lambda zeilen: [{"nr": 4711, "behalten": False}, *_mit(behalten=0)(zeilen)],
            True,
        ),
        (_mit(behalten="vielleicht"), False),
        (_mit(behalten=""), False),
        (_mit(behalten=None), False),
        (_mit(), False),
        (_mit(nr="?", behalten=False), False),
        (_mit(nr=4711, behalten=False), False),
        (lambda zeilen: [], False),
        (lambda zeilen: "nichts", False),
        (lambda zeilen: ["nein"], False),
    ],
)
def test_nur_ein_klares_nein_der_ki_sortiert_aus(wurzel, ki, antwort, faellt_weg):
    ki.sortiert = antwort
    assert (_bewerte(wurzel, *_viele(1)).titel() == []) is faellt_weg


@pytest.mark.parametrize("antwort", [KEIN_JSON, "", httpx.Response(401)])
def test_scheitert_das_vorsortieren_geht_nur_dieser_stapel_ungefiltert_weiter(
    wurzel, ki, antwort
):
    meldungen = _viele(120)
    ki.unwichtig = {m.title for m in meldungen}
    ki.kaputt = _kaputt("vorsortieren", antwort, titel=meldungen[60].title)
    lauf = _bewerte(wurzel, *meldungen)
    assert sorted(lauf.titel()) == sorted(m.title for m in meldungen[50:100])
    assert lauf.vorsortierung["fehler_batches"] == 1


@pytest.mark.parametrize("beginn, stapel", [(100, 5), (2_300, 3)], ids=["früh", "spät"])
def test_das_vorsortieren_bekommt_nur_die_restzeit_des_laufs(
    wurzel, ki, beginn, stapel
):
    """Je Stapel vergehen 100 Sekunden. 480 darf das Vorsortieren dauern; 3000 hat
    der Lauf, 420 davon braucht die Veröffentlichung."""
    meldungen = _viele(400)
    ki.unwichtig = {m.title for m in meldungen}

    def laufzeit() -> float:
        return beginn + 100 * len(ki.gefragt("vorsortieren"))

    lauf = _bewerte(wurzel, *meldungen, laufzeit=laufzeit, llm_max_workers=1)
    assert len(ki.gefragt("vorsortieren")) == stapel
    assert len(lauf.titel()) == 400 - 50 * stapel


@pytest.mark.parametrize(
    "umstand",
    [
        {"vorsortierung_enabled": False},
        {"laufzeit": lambda: 2550.0},
        {"vorsortierung_frist_sekunden": 0},
    ],
    ids=["abgeschaltet", "der Lauf ist fast um", "eigene Frist vorbei"],
)
def test_ohne_zeit_oder_schalter_wird_nichts_aussortiert(wurzel, ki, umstand):
    meldungen = _viele(3)
    ki.unwichtig = {m.title for m in meldungen}
    assert len(_bewerte(wurzel, *meldungen, **umstand).titel()) == 3
    assert ki.gefragt("vorsortieren") == []


# --- Bewerten: Die KI liest jede Meldung ---------------------------------------------


def test_eine_bewertete_meldung_traegt_note_quelle_datum_und_bild(wurzel, ki):
    meldung = _meldung(
        "Orange senkt Preise",
        summary="Kurz.",
        source_url="https://blatt.test/feed",
        image_url="https://blatt.test/bild.jpg",
    )
    ki.note = {meldung.title: 5}
    (h,) = _bewerte(wurzel, meldung).bewertet
    assert (h["relevance"], h["url"], h["date"]) == (5, meldung.url, "2026-12-01")
    assert (h["source"], h["source_url"]) == (meldung.source_name, meldung.source_url)
    assert h["image_url"] == meldung.image_url


@pytest.mark.parametrize(
    "highlights", [[{"title": "Orange", "url": "https://fremd.test/a"}], None]
)
def test_eine_fremde_adresse_oder_leere_antwort_bricht_nichts_ab(
    wurzel, ki, highlights
):
    asien = _meldung("Jio startet Satellitenfunk", region="asia")
    antwort = json.dumps({"highlights": highlights})
    europa = _viele(1)[0]
    ki.kaputt = _kaputt("bewerten", antwort, titel=europa.title)
    assert asien.title in _bewerte(wurzel, europa, asien).titel()


@pytest.mark.parametrize(
    "unbrauchbar",
    ["Orange", None, {"url": ["https://a.test"]}, {"url": "https://[kaputt"}],
)
def test_ein_unbrauchbarer_eintrag_der_ki_verdirbt_die_anderen_nicht(
    wurzel, ki, unbrauchbar
):
    meldung = _viele(1)[0]
    gut = {"title": meldung.title, "url": meldung.url}
    ki.kaputt = _kaputt("bewerten", json.dumps({"highlights": [unbrauchbar, gut]}))
    assert _bewerte(wurzel, meldung).titel() == [meldung.title]


def test_eine_unlesbare_angabe_der_ki_kostet_nur_diese_angabe(wurzel, ki):
    meldung = _viele(1)[0]
    kaputt = {"relevance": "hoch", "summary": {"a": 1}, "category": ["Netz"]}
    gut = {"title": meldung.title, "url": meldung.url, "ctm_bezug": "2"}
    gut["headline"] = "Halbes Emoji \ud83d"
    ki.kaputt = _kaputt("bewerten", json.dumps({"highlights": [gut | kaputt]}))
    (h,) = _bewerte(wurzel, meldung).bewertet
    assert (h["title"], h["ctm_bezug"]) == (meldung.title, 2)
    assert h["headline"] == "Halbes Emoji ", "sonst lässt es sich nicht speichern"
    assert not h.keys() & kaputt.keys()


def test_die_ki_bekommt_genug_platz_zum_nachdenken(wurzel, ki):
    """Ihr Nachdenken zählt mit; zu knapp bemessen kommt eine leere Antwort."""
    _bewerte(wurzel, *[_meldung(t, operator="Digi") for t in DIGI])
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    arten = ("vergleichen", "vorsortieren", "bewerten", "themen")
    assert [ki.platz[art] >= 16_000 for art in arten] == [True] * 4
    assert ki.platz["bewerten"] >= 24 * 700, "24 Bewertungen müssen noch hineinpassen"


@pytest.mark.parametrize(
    "anreisser, volltext, gelesen",
    [
        ("Kurz.", "Der ganze Artikel.", "Der ganze Artikel."),
        ("Der Anreißer ist länger.", "Kurz.", "Der Anreißer ist länger."),
        ("", "a" * 9_000, "a" * 2_500),
    ],
)
def test_die_ki_liest_den_laengsten_vorhandenen_text(
    wurzel, ki, anreisser, volltext, gelesen
):
    meldung = _meldung("Orange senkt Preise", summary=anreisser, volltext=volltext)
    (h,) = _bewerte(wurzel, meldung).bewertet
    assert h["summary"] == gelesen


def test_jede_meldung_wird_gelesen(wurzel, ki):
    """Was niemand liest, gälte trotzdem als erledigt und wäre für immer weg."""
    meldungen = [*_viele(60), *_viele(5, region="asia")]
    ki.dauer = 0.02
    assert sorted(_bewerte(wurzel, *meldungen).titel()) == sorted(
        m.title for m in meldungen
    )
    stapel = ki.gefragt("bewerten")
    assert sorted(len(s) for s in stapel) == [5, 12, 24, 24]


def test_mehrere_stapel_werden_gleichzeitig_gelesen_und_bleiben_in_reihenfolge(
    wurzel, ki
):
    """Nacheinander reichte die Zeit des Laufs nicht."""
    ki.dauer = 0.1
    meldungen = _viele(24 * 4)
    lauf = _bewerte(wurzel, *meldungen, vorsortierung_enabled=False)
    assert ki.hoechststand["bewerten"] == 4
    assert lauf.titel() == [m.title for m in meldungen]


def test_hohe_kosten_halten_das_lesen_nicht_an(wurzel, ki):
    """Ein halb gelesener Tag sähe aus wie ein ruhiger; die Schwelle warnt nur."""
    llm.budget_setzen(0.000001, {"modell": {"ein": 1000.0, "aus": 1000.0}})
    verbraucht = {"aufrufe": 1, "prompt_tokens": 10**6, "completion_tokens": 10**6}
    llm.LlmSitzung.aktive().verbrauch["modell"] = verbraucht
    assert llm.budget_ueberschritten()
    assert len(_bewerte(wurzel, *_viele(72)).titel()) == 72


@pytest.mark.parametrize(
    "antwort",
    [
        KEIN_JSON,
        "",
        httpx.Response(401),
        "[]",
        '{"highlights": "Viel los"}',
        '{"highlights": ["Orange"]}',
    ],
)
def test_was_die_ki_nicht_lesen_konnte_kommt_im_naechsten_lauf_wieder(
    wurzel, ki, antwort
):
    meldungen = _viele(72)
    ki.kaputt = _kaputt("bewerten", antwort, titel=meldungen[30].title)
    assert len(_bewerte(wurzel, *meldungen).titel()) == 48
    ki.kaputt = lambda *_: None
    assert _bewerte(wurzel, *meldungen).titel() == [m.title for m in meldungen[24:48]]


@pytest.mark.parametrize(
    "einstellung", [{}, {"max_items_per_region": 3}], ids=["alle", "mit Höchstmenge"]
)
def test_scheitert_ein_ganzer_bereich_kommen_alle_seine_meldungen_wieder(
    wurzel, ki, einstellung
):
    """Auch die aussortierten und die über der Höchstmenge."""
    meldungen = _viele(5)
    ki.unwichtig = {meldungen[0].title}
    ki.kaputt = _kaputt("bewerten")
    _bewerte(wurzel, *meldungen, **einstellung)
    ki.kaputt, ki.unwichtig = lambda *_: None, set()
    assert len(_bewerte(wurzel, *meldungen).titel()) == 5


def test_eine_unbrauchbare_antwort_kostet_nur_ihren_bereich(wurzel, ki):
    """Seine Meldungen werden morgen neu gelesen."""
    europa, asien = _viele(1)[0], _meldung("Jio startet Satellitenfunk", region="asia")
    ki.kaputt = _kaputt("bewerten", "[1, 2]", titel=asien.title)
    assert _bewerte(wurzel, europa, asien).titel() == [europa.title]
    ki.kaputt = lambda *_: None
    assert _bewerte(wurzel, europa, asien).titel() == [asien.title]


def test_mit_einer_ungelesenen_meldung_kommen_auch_ihre_belege_wieder(wurzel, ki):
    """Der Beleg stammt aus einer anderen Region; es zählt, wo bewertet wurde."""
    fuehrend = _meldung(ZAYO)
    beleg = _meldung(ZAYO, vor_stunden=1, region="asia")
    ki.kaputt = _kaputt("bewerten")
    assert _bewerte(wurzel, fuehrend, beleg).titel() == []
    ki.kaputt = lambda *_: None
    assert _bewerte(wurzel, fuehrend, beleg).quellen() == [2]


def test_mit_hoechstmenge_kommt_jede_quelle_zu_wort(wurzel, ki):
    """Sonst verdrängt ein Blatt mit vielen Meldungen die Betreiber."""
    blatt = _viele(5, source_name="Vielschreiber")
    orange = _meldung("Orange senkt Preise", vor_stunden=50, operator="Orange")
    ohne_datum = _meldung("Telia baut Netz", vor_stunden=None, operator="Telia")
    lauf = _bewerte(wurzel, *blatt, ohne_datum, orange, max_items_per_region=3)
    assert lauf.titel() == [blatt[0].title, orange.title, ohne_datum.title]


# --- Themenseiten: Viele Meldungen zu einem Ereignis ---------------------------------

FALTHANDY = [
    "Samsung stellt Galaxy Fold8 vor",
    "Galaxy Fold8 kommt mit neuem Scharnier",
    "Bestellungen für Galaxy Fold8 auf Rekordhöhe",
    "Operator bewirbt Galaxy Fold8 mit Inzahlungnahme",
    "Preis des Galaxy Fold8 in Europa bekannt",
    "Galaxy Fold8 startet in Korea",
]
SONSTIGES = [
    "Regulierer versteigert Frequenzen im Sechs-Gigahertz-Band",
    "Betreiber Alpha meldet Gewinnsprung im zweiten Quartal",
    "Glasfaserausbau in Norwegen kommt schneller voran",
    "Übernahme zweier Rechenzentren in Brasilien genehmigt",
    "Roaminggebühren im Pazifikraum sinken erneut",
    "Behörde untersagt Werbung mit unbelegten Netzversprechen",
    "Neuer Chipsatz halbiert Stromverbrauch von Basisstationen",
    "Streit um Einspeiseentgelte landet vor Gericht",
]
SEITE = "samsung-galaxy-fold8-kommt"
URTEIL = {
    "titel": "Samsung Galaxy Fold8 kommt",
    "leitsatz": "Samsung bringt ein neues Falt-Handy.",
    "suchwoerter": ["Samsung", "Fold8", "Galaxy"],
}


def _bewertet(titel: str, *, quelle: str = "", **angaben) -> dict:
    """Eine bewertete Meldung, wie sie im Bericht steht."""
    nr = next(_laufend)
    return {
        "url": f"https://blatt.test/{nr}",
        "title": titel,
        "headline": titel,
        "summary": titel,
        "source": quelle or f"Blatt {nr}",
        "relevance": 3,
        "date": TAG.date().isoformat(),
    } | angaben


def _alle(titel: list[str], **angaben) -> list[dict]:
    return [_bewertet(t, **angaben) for t in titel]


def _viele_bewertet(anzahl: int) -> list[dict]:
    return _alle([m.title for m in _viele(anzahl)])


def _tage(anzahl: int) -> date:
    return TAG.date() + timedelta(days=anzahl)


def _adressen(meldungen: list[dict]) -> set[str]:
    return {m["url"] for m in meldungen}


def test_ein_grosses_ereignis_bekommt_eine_eigene_seite(wurzel, ki):
    ki.thema = URTEIL
    welle = _alle(FALTHANDY)
    themen = _pflege_themen(wurzel, *welle, *_alle(SONSTIGES))
    assert list(themen) == [SEITE]
    seite = themen[SEITE]
    assert (seite["title"], seite["description"]) == (
        URTEIL["titel"],
        URTEIL["leitsatz"],
    )
    assert _adressen(seite["items"]) == _adressen(welle)


@pytest.mark.parametrize(
    "meldungen",
    [
        _alle(FALTHANDY[:3]),
        _alle(FALTHANDY, quelle="Ein Blatt"),
        _alle(SONSTIGES),
    ],
    ids=["zu wenige Meldungen", "nur eine Quelle", "nichts Gemeinsames"],
)
def test_ohne_welle_aus_mehreren_quellen_entsteht_keine_seite(wurzel, ki, meldungen):
    ki.thema = URTEIL
    assert _pflege_themen(wurzel, *meldungen) == {}


@pytest.mark.parametrize(
    "urteil",
    [
        None,
        URTEIL | {"titel": " "},
        URTEIL | {"suchwoerter": ["Samsung"]},
        URTEIL | {"suchwoerter": None},
        URTEIL | {"suchwoerter": "Samsung Fold8"},
        URTEIL | {"i": 99},
        URTEIL | {"i": "?"},
    ],
    ids=["kein Ereignis", "kein Titel", "ein Suchwort", "keins", "Text", "fremd", "?"],
)
def test_ohne_brauchbares_urteil_der_ki_entsteht_keine_seite(wurzel, ki, urteil):
    ki.thema = urteil
    assert _pflege_themen(wurzel, *_alle(FALTHANDY)) == {}


def test_ohne_ki_entsteht_keine_seite(wurzel, ki):
    ki.thema = URTEIL
    assert _pflege_themen(wurzel, *_alle(FALTHANDY), mit_ki=False) == {}


def test_ein_ereignis_wird_der_ki_nur_einmal_vorgelegt(wurzel, ki):
    """Auch wenn sich mehrere Wortpaare durch seine Meldungen ziehen."""
    titel = ["Pixel Fold Alpha Google"] * 3 + ["Pixel Fold Alpha", "Pixel Fold Google"]
    _pflege_themen(wurzel, *_alle(titel))
    assert [len(g["meldungen"]) for g in ki.gruppen] == [5]


def test_ein_vergleich_zweier_geraete_macht_daraus_kein_gemeinsames_ereignis(
    wurzel, ki
):
    vergleich = "Pixel Fold gegen Galaxy Watch"
    _pflege_themen(
        wurzel, *_alle(["Pixel Fold"] * 4 + [vergleich] + ["Galaxy Watch"] * 4)
    )
    assert [len(g["meldungen"]) for g in ki.gruppen] == [5, 5]


def test_ein_unlesbares_urteil_verdirbt_die_anderen_nicht(wurzel, ki):
    urteile = ["?", {"i": "?", "thema": True}, {"i": 0, "thema": True} | URTEIL]
    ki.kaputt = _kaputt("themen", json.dumps(urteile))
    assert list(_pflege_themen(wurzel, *_alle(FALTHANDY))) == [SEITE]


def test_die_interne_einschaetzung_kommt_nicht_auf_die_themenseite(wurzel, ki):
    """Die Seite ist öffentlich."""
    ki.thema = URTEIL
    welle = _alle(FALTHANDY, why_it_matters="Gefahr für Vodafone")
    themen = _pflege_themen(wurzel, *welle)
    assert list(themen) == [SEITE]
    assert "Gefahr" not in json.dumps(themen)


def test_zufaellige_nebenworte_verhindern_keine_neue_seite(wurzel, ki):
    ki.thema = URTEIL
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    _stille_laeufe(wurzel, 1, 2, 3, 14)
    ki.thema = {"titel": "Nokia Titan", "suchwoerter": ["Nokia", "Titan"]}
    neben = ["rot", "blau", "samsung galaxy grün", "samsung galaxy gelb"]
    nokia = _alle([f"Nokia Titan {n}" for n in neben])
    assert list(_pflege_themen(wurzel, *nokia, tag=_tage(30))) == ["nokia-titan"]


def test_eine_seite_zeigt_die_achtzig_wichtigsten_meldungen(wurzel, ki):
    """Der KI genügen zwölf davon, um das Ereignis zu erkennen."""
    ki.thema = URTEIL
    noten = [2] * 50 + [5] * 50
    welle = [_bewertet("Galaxy Fold8 im Test", relevance=n) for n in noten]
    themen = _pflege_themen(wurzel, *welle, *_viele_bewertet(450))
    assert [m["relevance"] for m in themen[SEITE]["items"]] == [5] * 50 + [2] * 30
    assert len(ki.gefragt("themen")[0]) == 12
    zuwachs = _bewertet("Galaxy Fold8 in Indien", relevance=5)
    themen = _pflege_themen(wurzel, zuwachs, tag=_tage(1))
    assert [m["relevance"] for m in themen[SEITE]["items"]] == [5] * 51 + [2] * 29


def test_fuellworte_ueber_viele_ausgaben_sind_kein_ereignis(wurzel, ki):
    ki.thema = URTEIL
    for tag in range(5):
        fuellworte = _alle(["Viele Kunden zeigen Interesse"] * 2)
        rest = _viele_bewertet(28)
        themen = _pflege_themen(
            wurzel, *fuellworte, *rest, tag=_tage(tag), mit_ki=tag == 4
        )
    assert themen == {}


@pytest.mark.parametrize(
    "frueher, heute, tage, entsteht",
    [(1, 3, 7, True), (1, 3, 15, False), (5, 1, 7, False)],
    ids=["verteilt auf zwei Läufe", "zu lange her", "heute nur noch eine"],
)
def test_auch_meldungen_der_letzten_zwei_wochen_zaehlen(
    wurzel, ki, frueher, heute, tage, entsteht
):
    welle = _alle(FALTHANDY)
    _pflege_themen(wurzel, *welle[:frueher])
    ki.thema = URTEIL
    themen = _pflege_themen(wurzel, *welle[frueher:][:heute], tag=_tage(tage))
    assert bool(themen) is entsteht
    if entsteht:
        wochen = {m["url"]: m["week"] for m in themen[SEITE]["items"]}
        assert wochen == {
            welle[0]["url"]: "2026-12-01",
            **{m["url"]: "2026-12-08" for m in welle[1:4]},
        }


def test_neue_meldungen_kommen_auf_die_seite_wenn_zwei_suchwoerter_passen(wurzel, ki):
    ki.thema = URTEIL
    welle = _alle(FALTHANDY)
    _pflege_themen(wurzel, *welle)
    ki.kaputt = _kaputt("themen")
    passend = _alle(["Galaxy Fold8 in Indien", "samsung senkt preis des galaxy"])
    fremd = _alle(["Samsung meldet Quartalszahlen", "Foldables im Galaxynebel"])
    themen = _pflege_themen(wurzel, *welle, *passend, *fremd, tag=_tage(1))
    adressen = [m["url"] for m in themen[SEITE]["items"]]
    assert sorted(adressen) == sorted(_adressen([*welle, *passend]))
    assert themen[SEITE]["last_active"] == "2026-12-02"


def test_ein_suchwort_gilt_nicht_ueber_das_ende_der_ueberschrift_hinweg(wurzel, ki):
    ki.thema = URTEIL | {"suchwoerter": ["Galaxy Fold8", "Samsung"]}
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    zufall = _bewertet("Samsung zeigt Galaxy", summary="Fold8 kostet weniger.")
    passend = _bewertet("Samsung zeigt etwas", summary="Das Galaxy Fold8 ist da.")
    themen = _pflege_themen(wurzel, zufall, passend, tag=_tage(1))
    dazu = _adressen(themen[SEITE]["items"]) & _adressen([zufall, passend])
    assert dazu == {passend["url"]}


@pytest.mark.parametrize(
    "zweites",
    [{"titel": "Der Fold8 in Europa"}, {"suchwoerter": ["Korea", "Start"]}],
    ids=["gleiche Suchwörter", "gleicher Titel"],
)
def test_dasselbe_ereignis_bekommt_keine_zweite_seite(wurzel, ki, zweites):
    ki.thema = URTEIL
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    ki.thema = URTEIL | zweites
    andere = [f"Roboterhund Waldi lernt Trick Nummer {n}" for n in "abcd"]
    themen = _pflege_themen(wurzel, *_alle(andere), tag=_tage(1))
    assert list(themen) == [SEITE]
    assert len(themen[SEITE]["items"]) == len(FALTHANDY) + len(andere)


def test_die_ki_kann_eine_gruppe_einem_laufenden_thema_zuordnen(wurzel, ki):
    ki.thema = URTEIL
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    ki.thema = {"gehoert_zu": SEITE, "titel": "Hund", "suchwoerter": ["Hund", "Trick"]}
    andere = [f"Roboterhund Waldi lernt Trick Nummer {n}" for n in "abcd"]
    themen = _pflege_themen(wurzel, *_alle(andere), tag=_tage(1))
    assert list(themen) == [SEITE]


def test_nach_einem_bekannten_ereignis_wird_die_ki_nicht_noch_einmal_gefragt(
    wurzel, ki
):
    ki.thema = URTEIL
    welle = _alle(FALTHANDY)
    _pflege_themen(wurzel, *welle)
    _pflege_themen(wurzel, *welle, tag=_tage(1))
    assert len(ki.gefragt("themen")) == 1


def _stille_laeufe(wurzel: Path, *tage: int) -> list[bool]:
    """Läufe ohne neue Meldungen; je Lauf, ob es die Themenseite noch gibt."""
    return [bool(_pflege_themen(wurzel, tag=_tage(t))) for t in tage]


def test_eine_themenseite_verschwindet_nach_vier_stillen_laeufen_und_zwei_wochen(
    wurzel, ki
):
    ki.thema = URTEIL
    welle = _alle(FALTHANDY)
    _pflege_themen(wurzel, *welle)
    assert _stille_laeufe(wurzel, 1, 2, 3, 4, 13, 14) == [True] * 5 + [False]
    themen = _pflege_themen(wurzel, *welle, tag=_tage(20))
    assert themen == {}, "ein beendetes Ereignis wird nicht neu entdeckt"
    assert len(ki.gefragt("themen")) == 1
    ki.thema = URTEIL | {"suchwoerter": ["Waldi", "Trick"]}
    andere = [f"Roboterhund Waldi lernt Trick Nummer {n}" for n in "abcd"]
    assert _pflege_themen(wurzel, *_alle(andere), tag=_tage(21)) == {}


def test_zwei_wochen_ruhe_mit_wenigen_laeufen_beenden_noch_nichts(wurzel, ki):
    ki.thema = URTEIL
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    assert _stille_laeufe(wurzel, 15, 16, 17, 18) == [True, True, True, False]


def test_eine_einzelne_meldung_haelt_eine_seite_nicht_am_leben(wurzel, ki):
    ki.thema = URTEIL
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    for tag in (4, 8, 12):
        _pflege_themen(wurzel, _bewertet("Galaxy Fold8 im Test"), tag=_tage(tag))
    themen = _pflege_themen(wurzel, _bewertet("Galaxy Fold8 in Rot"), tag=_tage(16))
    assert themen == {}


@pytest.mark.parametrize(
    "termin, bevorstehend, bleibt",
    [
        ("2026-12-20", True, True),
        ("2026-12-20", False, False),
        ("2026-11-29", True, False),
        ("2027-03-11", True, False),
        ("2028-12-20", True, False),
        ("2026-02-30", True, False),
        ("bald", True, False),
        (None, True, False),
    ],
    ids=[
        "in drei Wochen",
        "schon geschehen",
        "vor zwei Tagen",
        "in hundert Tagen",
        "in zwei Jahren",
        "gibt es nicht",
        "kein Datum",
        "ohne",
    ],
)
def test_vor_einem_angekuendigten_termin_bleibt_die_seite_stehen(
    wurzel, ki, termin, bevorstehend, bleibt
):
    """Das Echo kommt erst mit dem Ereignis, darum zählen stille Läufe vorher nicht."""
    ki.thema = URTEIL | {"bevorstehend": bevorstehend, "event_datum": termin}
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    assert _stille_laeufe(wurzel, 1, 2, 3, 14)[-1] is bleibt


def test_ein_spaeter_gemeldeter_termin_schuetzt_eine_bestehende_seite(wurzel, ki):
    ki.thema = URTEIL
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    termin = {"bevorstehend": True, "event_datum": "2026-12-20"}
    ki.thema = URTEIL | termin | {"gehoert_zu": SEITE}
    _pflege_themen(wurzel, *_ankuendigung("Kappa", "20. Dezember"), tag=_tage(1))
    assert _stille_laeufe(wurzel, 5, 10, 15, 20) == [True] * 4


def test_eine_woche_nach_dem_termin_altert_die_seite_wieder(wurzel, ki):
    ki.thema = URTEIL | {"bevorstehend": True, "event_datum": "2026-12-08"}
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    assert _stille_laeufe(wurzel, 13, 14, 15, 16, 17) == [True] * 4 + [False]


def _ankuendigung(marke: str, termin: str) -> list[dict]:
    return _alle([f"{marke} zeigt {marke}phone Modell {k} am {termin}" for k in "abc"])


@pytest.mark.parametrize(
    "termin, entsteht",
    [
        ("9. Januar", True),
        ("Dezember 20", True),
        ("9. November", False),
        ("31. September", False),
        ("Samstag", False),
    ],
    ids=["nächstes Jahr", "Monat zuerst", "vorbei", "gibt es nicht", "kein Datum"],
)
def test_ein_bevorstehendes_ereignis_braucht_nur_drei_meldungen(
    wurzel, ki, termin, entsteht
):
    ki.thema = URTEIL
    assert bool(_pflege_themen(wurzel, *_ankuendigung("Kappa", termin))) is entsteht


@pytest.mark.parametrize("wort, entsteht", [("erwartet", True), ("vorgestellt", False)])
def test_eine_ankuendigung_zaehlt_ein_rueckblick_nicht(wurzel, ki, wort, entsteht):
    ki.thema = URTEIL
    titel = [f"Kappa Kappaphone {wort} {n}" for n in "abc"]
    assert bool(_pflege_themen(wurzel, *_alle(titel))) is entsteht


def test_die_ki_kennt_die_laufenden_themen(wurzel, ki):
    ki.thema = URTEIL
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    andere = [f"Roboterhund Waldi lernt Trick Nummer {n}" for n in "abcd"]
    _pflege_themen(wurzel, *_alle(andere), tag=_tage(1))
    assert SEITE in ki.letzte["themen"]


def test_ein_einzelner_hinweis_auf_einen_termin_genuegt_nicht(wurzel, ki):
    ki.thema = URTEIL
    gruppe = (
        _ankuendigung("Kappa", "9. Januar")[:1] + _ankuendigung("Kappa", "Lager")[:2]
    )
    assert _pflege_themen(wurzel, *gruppe) == {}


def test_hoechstens_drei_bevorstehende_ereignisse_werden_der_ki_vorgelegt(wurzel, ki):
    """Bei 28 Gruppen brach ihre Antwort ab, und es entstand gar kein Thema."""
    marken = ["Alpha", "Gamma", "Delta", "Epsilon", "Theta", "Kappa"]
    termine = [_ankuendigung(m, f"{9 + n}. Januar") for n, m in enumerate(marken)]
    _pflege_themen(wurzel, *[m for gruppe in termine for m in gruppe])
    assert [len(g["meldungen"]) for g in ki.gruppen] == [3, 3, 3]
    assert all(g["bevorstehendes_ereignis"] for g in ki.gruppen)


def test_vorgelegt_werden_zuerst_gruppen_die_geschlossen_einen_termin_nennen(
    wurzel, ki
):
    grosse = [
        m
        for marke in ("Alpha", "Gamma", "Delta")
        for termin in ("9. Januar", "Lager")
        for m in _ankuendigung(marke, termin)
    ]
    _pflege_themen(wurzel, *grosse, *_ankuendigung("Kappa", "9. Januar"))
    assert any("Kappaphone" in t for t in ki.gefragt("themen")[0])


def test_eine_grosse_gruppe_mit_termin_wird_nur_einmal_vorgelegt(wurzel, ki):
    gruppe = _ankuendigung("Kappa", "9. Januar") + _ankuendigung("Kappa", "9. Januar")
    _pflege_themen(wurzel, *gruppe)
    assert len(ki.gruppen) == 1


BILANZEN = [
    "{0} meldet quartal und zweiten",
    "{0} meldet halbjahr und ergebnis",
    "{0} meldet umsatz und milliarden",
    "{0} meldet gewinn und prozent",
    "{0} meldet bilanz und revenue",
    "{0} meldet quartalszahlen und millionen",
]
KURZE_BILANZEN = [b.replace("meldet ", "").replace(" und", "") for b in BILANZEN]
GRUPPEN = ("anna", "bert", "cara", "dora", "emil", "fritz")
FIRMEN = [f"{g}haus {g}tel {{0}}" for g in GRUPPEN]
FUELLWORTE = [" ".join(f"{g}{w}" for w in "abcdefgh") + " {0}" for g in GRUPPEN]


@pytest.mark.parametrize(
    "stoerer, produkt",
    [
        (BILANZEN, "Apple stellt neues iPhone Ultra im September vor"),
        (KURZE_BILANZEN, "Nokia Titan"),
        (FIRMEN, "Nokia Kamerahandy Titan kommt"),
        (FUELLWORTE, "Apple iPhone Keynote"),
        (FUELLWORTE, "Google pixel-11-serie Kamera"),
    ],
    ids=[
        "Bilanzen",
        "nur Bilanzworte",
        "Firmennamen",
        "Füllworte",
        "Füllworte gegen Modellnummer",
    ],
)
def test_ein_produkt_geht_zwischen_groesseren_gruppen_nicht_unter(
    wurzel, ki, stoerer, produkt
):
    """Der KI werden sechs Gruppen vorgelegt; einmal waren das alles Quartalszahlen."""
    rauschen = [
        s.format(f"Firma{g}{n}") for g, s in enumerate(stoerer) for n in range(6)
    ]
    _pflege_themen(wurzel, *_alle(rauschen), *_alle([produkt] * 4))
    assert [len(g["meldungen"]) for g in ki.gruppen] == [4, 6, 6, 6, 6, 6]


def test_ohne_ki_waechst_eine_bestehende_seite_weiter(wurzel, ki):
    ki.thema = URTEIL
    _pflege_themen(wurzel, *_alle(FALTHANDY))
    ki.kaputt = _kaputt("themen", httpx.Response(401))
    andere = [f"Roboterhund Waldi lernt Trick Nummer {n}" for n in "abcd"]
    nachschlag = _alle(["Galaxy Fold8 in Indien", *andere])
    themen = _pflege_themen(wurzel, *nachschlag, tag=_tage(1))
    assert list(themen) == [SEITE]
    assert nachschlag[0]["url"] in _adressen(themen[SEITE]["items"])


def test_kaputte_dateien_halten_die_themen_nicht_auf(wurzel, ki):
    (wurzel / "data/state/highlight_topics.json").write_text("{kaputt", "utf-8")
    (wurzel / "data/reports/2026-11-30.json").write_text("{kaputt", "utf-8")
    ki.thema = URTEIL
    themen = _pflege_themen(wurzel, *_alle(FALTHANDY), *_alle(["Cyber Messe"] * 4))
    assert set(themen) == {SEITE, "messe-2026"}


# --- Anlässe: Themenseiten für bekannte Ereignisse, ohne KI --------------------------


def test_ein_anlass_wird_ab_vier_meldungen_zur_seite(wurzel, ki):
    messe = _alle(["Cyber-Messe öffnet", "Neues von der cyber messe", "CYBER MESSE"])
    fremd = _alle(["Cyber-Messer im Test", "Supercyber Messe", "Cyber Attacke"])
    assert _pflege_themen(wurzel, *messe, *fremd, mit_ki=False) == {}
    viertes = _bewertet("Bilanz", summary="Die Cyber Messe schließt.")
    themen = _pflege_themen(wurzel, viertes, tag=_tage(1), mit_ki=False)
    assert list(themen) == ["messe-2026"]
    assert themen["messe-2026"]["title"] == "Große Messe"
    assert _adressen(themen["messe-2026"]["items"]) == _adressen([*messe, viertes])


@pytest.mark.parametrize(
    "tag, seite",
    [(18, True), (19, False), (40, False)],
    ids=["14 Tage nach dem Ende", "einen Tag später", "nach dem Jahreswechsel"],
)
def test_ein_anlass_mit_zeitraum_endet_zwei_wochen_nach_seinem_ende(
    wurzel, ki, tag, seite
):
    _pflege_themen(wurzel, *_alle(["Cyber Messe"] * 4), mit_ki=False)
    themen = _pflege_themen(wurzel, tag=_tage(tag), mit_ki=False)
    assert bool(themen) is seite


@pytest.mark.parametrize("tage, seite", [(14, True), (15, False)])
def test_ein_anlass_ohne_zeitraum_zaehlt_die_letzten_zwei_wochen(
    wurzel, ki, tage, seite
):
    _pflege_themen(wurzel, *_alle(["Neue Brille"] * 4), mit_ki=False)
    themen = _pflege_themen(wurzel, tag=_tage(tage), mit_ki=False)
    assert bool(themen) is seite


def test_ein_anlass_zeigt_jede_meldung_einmal_und_hoechstens_achtzig(wurzel, ki):
    messe = _alle(["Cyber Messe"] * 90)
    _pflege_themen(wurzel, *messe[:5], mit_ki=False)
    themen = _pflege_themen(wurzel, *messe[:5], tag=_tage(1), mit_ki=False)
    assert len(themen["messe-2026"]["items"]) == 5
    themen = _pflege_themen(wurzel, tag=_tage(2), mit_ki=False)
    assert len(themen["messe-2026"]["items"]) == 5
    themen = _pflege_themen(wurzel, *messe, tag=_tage(3), mit_ki=False)
    assert len(themen["messe-2026"]["items"]) == 80


def test_anlaesse_haengen_nicht_an_den_erkannten_themen(wurzel, ki):
    speicher = {"topics": [{"status": "aktiv"}]}
    (wurzel / "data/state/highlight_topics.json").write_text(json.dumps(speicher))
    themen = _pflege_themen(wurzel, *_alle(["Cyber Messe"] * 4), mit_ki=False)
    assert list(themen) == ["messe-2026"]


def test_ein_unvollstaendiger_anlass_haelt_die_anderen_nicht_auf(wurzel, ki):
    unvollstaendig = [{"titel": "Ohne Namen"}, {"slug": "leer", "titel": "Leer"}]
    (wurzel / "config/anlaesse.yaml").write_text(
        yaml.safe_dump({"anlaesse": [*unvollstaendig, MESSE]}), "utf-8"
    )
    themen = _pflege_themen(wurzel, *_alle(["Cyber Messe"] * 4), mit_ki=False)
    assert list(themen) == ["messe-2026"]


def test_ohne_anlassdatei_laeuft_die_themenpflege_weiter(wurzel, ki):
    (wurzel / "config/anlaesse.yaml").unlink()
    ki.thema = URTEIL
    assert list(_pflege_themen(wurzel, *_alle(FALTHANDY))) == [SEITE]


ANLAESSE = yaml.safe_load((REPO / "config/anlaesse.yaml").read_text("utf-8"))[
    "anlaesse"
]


@pytest.mark.parametrize("anlass", ANLAESSE, ids=[a["slug"] for a in ANLAESSE])
def test_jeder_eingetragene_anlass_kann_eine_seite_bekommen(wurzel, ki, anlass):
    """Prüft ``config/anlaesse.yaml``: lesbarer Zeitraum und wirksame Suchwörter."""
    (wurzel / "config/anlaesse.yaml").write_text(
        yaml.safe_dump({"anlaesse": [anlass]}), "utf-8"
    )
    beginn = (anlass.get("zeitraum") or {"von": "06-01"})["von"]
    tag = date.fromisoformat(f"2026-{beginn}")
    for wort in anlass["suchwoerter"]:
        meldungen = _alle(
            [f"Neues: {wort}"] * anlass.get("mindestens", 4), date=str(tag)
        )
        (seite,) = _pflege_themen(wurzel, *meldungen, tag=tag, mit_ki=False).values()
        assert seite["title"] == anlass["titel"]


# --- Der ganze Lauf ------------------------------------------------------------------


def test_im_bericht_steht_nur_was_die_vorsortierung_uebrig_liess(wurzel, ki):
    """Und was die KI nicht lesen konnte, steht im Bericht des nächsten Tages."""
    titel = ("Alpha baut Masten", "Beta sponsert Turnier", "Gamma senkt Preise")
    eintraege = "".join(
        f"<item><title>{t}</title><link>https://blatt.test/{n}</link>"
        "<pubDate>Tue, 01 Dec 2026 09:00:00 +0000</pubDate></item>"
        for n, t in enumerate(titel)
    )
    feed = f'<rss version="2.0"><channel>{eintraege}</channel></rss>'
    quelle = {"name": "Blatt", "region": "europe", "url": "https://blatt.test/feed"}
    (wurzel / "config/news_sources.yaml").write_text(
        yaml.safe_dump({"news_sources": [quelle]}), "utf-8"
    )
    (wurzel / "config/settings.yaml").write_text(
        yaml.safe_dump(EINSTELLUNGEN | {"lookback_days": 7}), "utf-8"
    )

    def netz(anfrage: httpx.Request) -> httpx.Response:
        if anfrage.url.host == "ki.test":
            return ki.antworte(anfrage)
        return (
            httpx.Response(200, text=feed)
            if "feed" in str(anfrage.url)
            else (httpx.Response(404))
        )

    draht = httpx.MockTransport(netz)
    koepfe = ("Auf einen Blick", "Das Wichtigste", "Die wichtigsten Signale")
    text = "\n\n".join(f"## {k}\n\nText." for k in (*koepfe, "Muster der Woche"))
    ki.unwichtig = {titel[1]}
    ungelesen = {"bewerten": KEIN_JSON, "aufheben": text}
    ki.kaputt = lambda art, _: ungelesen.get(art)
    berichte = []
    for tag in (TAG, TAG + timedelta(days=1)):
        naehte = pipeline.Naehte(draht, draht, uhr=lambda tag=tag: tag)
        pipeline.run(wurzel, use_llm=True, naehte=naehte)
        pfad = wurzel / f"data/reports/{tag.date()}.json"
        berichte.append(json.loads(pfad.read_text("utf-8")))
        ki.kaputt = lambda art, _: text if art == "aufheben" else None
    erster, zweiter = berichte
    assert erster["run"]["vorsortierung"]["stichprobe"][0]["titel"] == titel[1]
    gelesen = [h["title"] for r in zweiter["regions"].values() for h in r["highlights"]]
    assert sorted(gelesen) == [titel[0], titel[2]]
