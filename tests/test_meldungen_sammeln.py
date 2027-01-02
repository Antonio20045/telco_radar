"""Meldungen sammeln: gefälschte Quellen hinein, neue Meldungen heraus.

Nur ``Lauf``, ``_sammle``, ``_merke``, ``_browser`` und ``ausgaben`` kennen den Code des
Bereichs. Gefälscht ist allein das Netz (``Netz``).
"""

from __future__ import annotations

import html
import json
import threading
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
import yaml
from bs4 import BeautifulSoup

from telco_radar import pipeline
from telco_radar.collect import http, newsroom_js, quellenabruf
from telco_radar.config import load_config
from telco_radar.meldungen import SeenStore
from telco_radar.report import geraete_bewegung

REPO = Path(__file__).parents[1]
TAG = datetime(2026, 12, 1, 11, tzinfo=UTC)
FEED = "https://fachblatt.test/feed"
FEED_B = "https://zweitblatt.test/feed"
NEWSROOM = "https://www.telco.test/news"
SCHNITTSTELLE = "https://www.telco.test/api/presse"
TITEL = "Example Telco senkt die Preise für Familien"
LANG = "Ein Absatz aus dem ganzen Artikel, den die Redaktion mitschickt. " * 20
KEIN_FEED = "<html><head><meta></head></html>"
SATZ = "Ein kurzer Anreißer."
OHNE_ANDERE_STUFEN = {
    "lieferzeit_radar_aktiv": False,
    "aenderungsradar_aktiv": False,
    "tarif_radar_aktiv": False,
    "ct_radar_aktiv": False,
    "promo_enabled": False,
}
echt_warten = time.sleep


@dataclass(frozen=True)
class Lauf:
    """Was ein Sammellauf liefert: alle gefundenen und die neuen Meldungen."""

    gefunden: list
    neu: list
    quellen: dict[str, dict]
    speicher: SeenStore

    def titel(self) -> list[str]:
        return [m.title for m in self.neu]


class Reihum(list):
    """Mehrere Antworten hintereinander; die letzte bleibt."""


class Netz:
    """Adressen und ihre Antworten; ein ``Reihum`` antwortet der Reihe nach."""

    def __init__(self) -> None:
        self.antworten: dict[str, object] = {}
        self.abrufe: list[str] = []
        self.pausen: list[float] = []
        self.dauer = 0.0
        self.gleichzeitig: Counter = Counter()
        self.hoechststand: Counter = Counter()
        self._sperre = threading.Lock()

    def __setitem__(self, url: str, antwort: object) -> None:
        self.antworten[url] = antwort

    def antworte(self, anfrage: httpx.Request) -> httpx.Response:
        url, host = str(anfrage.url), anfrage.url.host
        with self._sperre:
            self.abrufe.append(url)
            self.gleichzeitig[host] += 1
            stand = max(self.hoechststand[host], self.gleichzeitig[host])
            self.hoechststand[host] = stand
            antwort = self.antworten.get(url, 404)
            if isinstance(antwort, Reihum):
                antwort = antwort.pop(0) if len(antwort) > 1 else antwort[0]
        echt_warten(self.dauer)
        with self._sperre:
            self.gleichzeitig[host] -= 1
        if isinstance(antwort, Exception):
            raise antwort
        if isinstance(antwort, int):
            return httpx.Response(antwort)
        if isinstance(antwort, str):
            return httpx.Response(200, text=antwort)
        return httpx.Response(200, json=antwort)


def _feed(*eintraege: dict) -> str:
    """Ein RSS-Feed; ``roh`` hängt weitere Felder an den Eintrag."""
    teile = []
    for nr, e in enumerate(eintraege):
        datum = f"<pubDate>{e['datum']}</pubDate>" if e.get("datum") else ""
        teile.append(
            f"<item><title>{html.escape(e.get('titel', TITEL))}</title>"
            f"<link>{html.escape(e.get('link', f'https://fachblatt.test/{nr}'))}</link>"
            f"<description>{html.escape(e.get('text', SATZ))}</description>"
            f"{datum}{e.get('roh', '')}</item>"
        )
    return (
        '<?xml version="1.0"?><rss version="2.0"'
        ' xmlns:content="http://purl.org/rss/1.0/modules/content/"'
        ' xmlns:media="http://search.yahoo.com/mrss/">'
        f"<channel><title>Blatt</title>{''.join(teile)}</channel></rss>"
    )


def _vor(tage: float) -> str:
    """Ein Feed-Datum ``tage`` vor dem Lauf."""
    return (TAG - timedelta(days=tage)).strftime("%a, %d %b %Y %H:%M:%S GMT")


def _artikel(titel: str = TITEL, link: str = "/news/meldung", neben: str = "") -> str:
    return f'<article><a href="{link}">{titel}</a> {neben}</article>'


@pytest.fixture
def netz(monkeypatch) -> Netz:
    netz = Netz()
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", lambda _, anfrage: netz.antworte(anfrage)
    )
    monkeypatch.setattr(time, "sleep", netz.pausen.append)
    monkeypatch.setattr(http, "TRANSPORT", None)
    monkeypatch.setattr(http, "_gate", http.HostGate(1_000, 0.0))
    return netz


@pytest.fixture
def wurzel(tmp_path: Path) -> Path:
    return tmp_path


def _einrichten(
    wurzel: Path,
    *fachpresse: str | dict,
    newsroom: dict | None = None,
    themen: dict | None = None,
    **einstellungen,
) -> None:
    """Schreibt die Quellen; ``newsroom`` ist die eine Quelle von Example Telco."""
    config = wurzel / "config"
    config.mkdir(exist_ok=True)
    presse = [{"url": q} if isinstance(q, str) else q for q in fachpresse]
    betreiber = {
        "name": "Example Telco",
        "aliases": ["ExTel"],
        "sources": [{"type": "newsroom", "url": NEWSROOM} | newsroom]
        if newsroom is not None
        else [],
    }
    weitere = [
        {"name": "Deutsche Telekom", "aliases": ["Telekom", "T-Mobile"]},
        {"name": "Spark", "aliases": []},
    ]
    amerika = [
        {"name": "T-Mobile US", "aliases": ["T-Mobile"]},
        {"name": "ExTel Americas", "aliases": []},
    ]
    dateien = {
        "settings": OHNE_ANDERE_STUFEN | einstellungen,
        "watchlist": {
            "regions": {
                "europe": {"name": "Europa", "operators": [betreiber, *weitere]},
                "north_america": {"name": "Nordamerika", "operators": amerika},
            }
        },
        "watchlist_extra": {"regions": {}},
        "news_sources": {
            "news_sources": [{"name": q["url"], "type": "rss"} | q for q in presse]
        },
    }
    if themen:
        dateien["tech_sources"] = {"themen": themen}
    for name, inhalt in dateien.items():
        (config / f"{name}.yaml").write_text(yaml.safe_dump(inhalt), "utf-8")


def _sammle(wurzel: Path, tag: datetime = TAG) -> Lauf:
    cfg = load_config(wurzel)
    takt = (time.monotonic, lambda *_: None)
    sammlung = pipeline._sammeln(wurzel, cfg, "", False, tag, *takt)
    neuheit = pipeline._nur_neues(sammlung, cfg, None, tag, *takt)
    quellen = {q["url"]: q for q in sammlung.source_results}
    return Lauf(sammlung.items, neuheit.new_items, quellen, neuheit.seen)


def _merke(lauf: Lauf, *titel: str, tag: datetime = TAG) -> None:
    """Die Meldungen mit diesen Titeln hat jemand gelesen, ohne Angabe alle."""
    lauf.speicher.add([m for m in lauf.neu if not titel or m.title in titel], tag)


def _browser(monkeypatch, zeige) -> None:
    """Statt Chromium liefert ``zeige(url)`` das fertige HTML."""
    monkeypatch.setattr(newsroom_js, "render_html", lambda url, *_: zeige(url))


def _speicherdatei(wurzel: Path) -> Path:
    return wurzel / "data/state/seen.jsonl"


def _datum(meldung) -> str | None:
    return meldung.published and meldung.published.date().isoformat()


# --- Was eine Quelle liefert ---------------------------------------------------------


def test_eine_feed_meldung_kommt_mit_allen_angaben_an(wurzel, netz):
    _einrichten(wurzel, {"url": FEED, "name": "Fachblatt"})
    netz[FEED] = _feed({"datum": _vor(1), "text": f"<p>{SATZ}</p>"})
    (meldung,) = _sammle(wurzel).neu
    assert (meldung.title, meldung.url) == (TITEL, "https://fachblatt.test/0")
    assert (meldung.source_name, meldung.source_url) == ("Fachblatt", FEED)
    assert meldung.published == TAG - timedelta(days=1)
    assert meldung.summary == SATZ


@pytest.mark.parametrize(
    "angabe, link, erwartet",
    [
        ("Thu, 26 Nov 2026 09:00:00 GMT", "/2020/01/01/alt", "2026-11-26"),
        ("Nov 26, 2026 12:57pm", "/meldung", "2026-11-26"),
        ("", "/DE/2026/20261126_Netz.html", "2026-11-26"),
        ("", "/2026/11/26/meldung", "2026-11-26"),
        ("", "/news/2026-11-26-meldung", "2026-11-26"),
        ("", "/2026/11/meldung", None),
        ("", "/2026/11/20261126_x", "2026-11-26"),
        ("", "/artikel/261126", None),
        ("", "/id/20261199.html", None),
        ("", "/nr/202611261234", None),
    ],
)
def test_ein_feed_datum_kommt_notfalls_aus_dem_link(
    wurzel, netz, angabe, link, erwartet
):
    """Ohne Datum rutscht eine Meldung ans Ende; eine Artikelnummer ist keines."""
    _einrichten(wurzel, FEED)
    netz[FEED] = _feed({"datum": angabe, "link": f"https://fachblatt.test{link}"})
    assert [_datum(m) for m in _sammle(wurzel).gefunden] == [erwartet]


@pytest.mark.parametrize(
    "text, roh, hat_volltext",
    [
        (SATZ, f"<content:encoded><![CDATA[<p>{LANG}</p>]]></content:encoded>", True),
        (
            SATZ,
            "<content:encoded>kurz</content:encoded>"
            f"<content:encoded>{LANG}</content:encoded>",
            True,
        ),
        (LANG, "", True),
        (SATZ, "", False),
    ],
    ids=["eigenes Feld", "längstes Feld", "langer Anreißer", "nur Anreißer"],
)
def test_ein_mitgelieferter_artikel_wird_zum_volltext(
    wurzel, netz, text, roh, hat_volltext
):
    """Den Volltext braucht die Übersetzung; der Anreißer bleibt kurz."""
    _einrichten(wurzel, FEED)
    netz[FEED] = _feed({"text": text, "roh": roh})
    (meldung,) = _sammle(wurzel).gefunden
    assert meldung.volltext == (LANG.strip() if hat_volltext else "")
    assert len(meldung.summary) <= 600


@pytest.mark.parametrize(
    "roh, text",
    [
        ('<media:content url="https://bild.test/1.jpg"/>', SATZ),
        ('<media:thumbnail url="https://bild.test/1.jpg"/>', SATZ),
        ('<enclosure url="https://bild.test/1.jpg" type="image/jpeg"/>', SATZ),
        ("", '<img class="g" src="https://bild.test/1.jpg"> Text'),
    ],
    ids=["media:content", "media:thumbnail", "enclosure", "im Text"],
)
def test_das_bild_aus_dem_feed_gehoert_zur_meldung(wurzel, netz, roh, text):
    _einrichten(wurzel, FEED)
    netz[FEED] = _feed({"text": text, "roh": roh})
    assert [m.image_url for m in _sammle(wurzel).gefunden] == [
        "https://bild.test/1.jpg"
    ]


def test_ein_atom_feed_ohne_erscheinungsdatum_traegt_die_aenderung(wurzel, netz):
    """So meldet Apple seine Artikel."""
    _einrichten(wurzel, FEED)
    netz[FEED] = (
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A</title>'
        '<link href="https://fachblatt.test/a"/>'
        "<updated>2026-11-28T08:00:00Z</updated></entry></feed>"
    )
    assert [_datum(m) for m in _sammle(wurzel).neu] == ["2026-11-28"]


def test_ein_feed_mit_kleinen_schreibfehlern_wird_trotzdem_gelesen(wurzel, netz):
    """Sequans schickt eine Leerzeile vor dem ersten Zeichen."""
    _einrichten(wurzel, FEED)
    netz[FEED] = "\n" + _feed({})
    assert _sammle(wurzel).titel() == [TITEL]


@pytest.mark.parametrize("datum", ["0000-00-00 00:00:00", "0001-01-01T00:00:00+05:00"])
def test_ein_unmoegliches_datum_kostet_nicht_den_ganzen_feed(wurzel, netz, datum):
    """Redaktionssysteme schreiben so ein leeres Datum."""
    _einrichten(wurzel, FEED)
    netz[FEED] = _feed({"titel": "A", "datum": datum}, {"titel": "B", "datum": _vor(1)})
    assert [(m.title, _datum(m)) for m in _sammle(wurzel).neu] == [
        ("A", None),
        ("B", "2026-11-30"),
    ]


def test_ein_feed_wird_nur_bis_zur_eingestellten_menge_gelesen(wurzel, netz):
    _einrichten(wurzel, FEED, http={"max_entries_per_feed": 3})
    netz[FEED] = _feed(*[{"titel": f"Meldung {n}"} for n in range(5)])
    assert _sammle(wurzel).titel() == ["Meldung 0", "Meldung 1", "Meldung 2"]


def test_kommt_statt_des_feeds_eine_webseite_wird_noch_einmal_gefragt(wurzel, netz):
    _einrichten(wurzel, FEED)
    netz[FEED] = Reihum([KEIN_FEED, _feed({})])
    assert _sammle(wurzel).titel() == [TITEL]


def test_ausgeschlossene_adressen_einer_quelle_fehlen(wurzel, netz):
    """Verizon stellt jede Meldung ein zweites Mal auf Spanisch ein."""
    _einrichten(wurzel, {"url": FEED, "exclude_url_pattern": "/news/es/"})
    netz[FEED] = _feed(
        {"titel": "Deutsch", "link": "https://fachblatt.test/news/a"},
        {"titel": "Spanisch", "link": "https://fachblatt.test/news/es/a"},
    )
    assert _sammle(wurzel).titel() == ["Deutsch"]


# --- Presseseiten der Betreiber ------------------------------------------------------

MUELL = [
    "Social Media:",
    "FAQ",
    "Sitemap of the Example newsroom",
    "Media Center",
    "Frequently Asked Questions",
    "Our reports",
    "Social media of the Example website",
]
KURZ_ABER_ECHT = [
    "Social media ban for kids",
    "FAQ: neue Regeln für eSIM",
    "Perspectives of 6G in Europe",
    "Example adds 5G cells to its sitemap",
]
ZEILE = """<table><tr class="yr-2026">
<th><span class="pr-mobi-headers">Date</span>November 28, 2026</th>
<td class="pr-title"><span class="pr-mobi-headers">Title</span>{titel}</td>
<td><a href="https://about.telco.test/story.html"><span></span></a></td></tr></table>"""
KARTE = '<div class="k"><h3>{titel}</h3><p>28.11.2026</p><a href="/a.pdf">PDF</a></div>'
KARTE_IM_LINK = """<section class="k"><p>28.11.2026</p><div><a href="/a">Blog
<h3 class="heading">{titel}</h3> Ein Satz dazu.</a></div></section>"""
VERSTECKT = {
    "articles": [
        {
            "title": TITEL,
            "link": "/news/meldung",
            "description": f"<p>{SATZ}</p>",
            "curator": "28 November 2026, 08:30 AM",
        }
    ],
    "fuell": "x" * 200,
}
VERSTECKT_ANDERS = {
    "articles": [
        {
            "articleHeading": TITEL,
            "pagePath": "/news/meldung",
            "articleDesc": SATZ,
            "publishDate": "28 Nov 2026",
        }
    ],
    "fuell": "x" * 200,
}
SPANISCH = [{"badge": {"text": "28 Nov, 2026"}, "text": TITEL, "href": "/news/meldung"}]


def _als_attribut(daten: dict) -> str:
    return f'<div datamodel="{html.escape(json.dumps(daten))}"></div>'


@pytest.mark.parametrize(
    "seite, auswahl",
    [
        (_artikel(neben="<time>28 Nov 2026</time>"), None),
        (_artikel(f"Press release 28th Nov 2026 {TITEL}", "/inhalt/a"), "article a"),
        (ZEILE.format(titel=TITEL), "tr[class*=yr-]"),
        (KARTE.format(titel=TITEL), ".k"),
        (KARTE_IM_LINK.format(titel=TITEL), ".k"),
        (f"<p class=k>28.11.2026 <a href=/a aria-label='{TITEL}'>Mehr</a></p>", ".k"),
        (_als_attribut(VERSTECKT), None),
        (_als_attribut(VERSTECKT_ANDERS), None),
        (f"<eds-card-list eds-card='{json.dumps(SPANISCH)}'></eds-card-list>", None),
    ],
    ids=[
        "Artikelliste",
        "Karte mit eigener Auswahl",
        "Tabelle wie AT&T",
        "Überschrift neben dem Link",
        "Link um die Karte, Datum am Rand",
        "Titel nur am Link vermerkt",
        "Daten wie Optus",
        "Daten wie Singtel",
        "Daten wie Entel",
    ],
)
def test_jede_bauart_einer_presseseite_wird_gelesen(wurzel, netz, seite, auswahl):
    _einrichten(wurzel, newsroom={"item_selector": auswahl})
    netz[NEWSROOM] = seite
    (meldung,) = _sammle(wurzel).neu
    assert (meldung.title, _datum(meldung)) == (TITEL, "2026-11-28")
    assert (meldung.operator, meldung.region) == ("Example Telco", "europe")
    assert meldung.summary == (SATZ if "datamodel" in seite else "")


@pytest.mark.parametrize(
    "link, erwartet",
    [
        ("/news/meldung", "https://www.telco.test/news/meldung"),
        ("https://presse.telco.test/news/a", "https://presse.telco.test/news/a"),
        ("https://fremd.test/news/a", None),
        ("/about", None),
        ("/news/login", None),
        ("/media-relations", None),
        ("/news/bericht.pdf", None),
        ("mailto:news@telco.test", None),
        ("/news", None),
    ],
)
def test_nur_eigene_artikel_zaehlen_als_meldung(wurzel, netz, link, erwartet):
    _einrichten(wurzel, newsroom={})
    netz[NEWSROOM] = _artikel(link=link)
    assert [m.url for m in _sammle(wurzel).neu] == ([erwartet] if erwartet else [])


@pytest.mark.parametrize(
    "quelle, link, gehoert_dazu",
    [
        ("https://investors.telco.test/news", "https://about.telco.test/news/a", True),
        ("https://www.telco.com.br/news", "https://fremd.com.br/news/a", False),
    ],
)
def test_schwesterseiten_gehoeren_zum_betreiber_fremde_nicht(
    wurzel, netz, quelle, link, gehoert_dazu
):
    _einrichten(wurzel, newsroom={"url": quelle})
    netz[quelle] = _artikel(link=link)
    assert bool(_sammle(wurzel).neu) is gehoert_dazu


def test_menuepunkte_sind_keine_meldungen(wurzel, netz):
    """Kurze echte Überschriften mit denselben Wörtern bleiben."""
    _einrichten(wurzel, newsroom={"item_selector": "a", "allow_short_titles": True})
    titel = MUELL + KURZ_ABER_ECHT
    netz[NEWSROOM] = _artikel("Hier geht es zum Kontakt", "/contact") + "".join(
        _artikel(t, f"/news/{n}") for n, t in enumerate(titel)
    )
    assert _sammle(wurzel).titel() == KURZ_ABER_ECHT


@pytest.mark.parametrize("erlaubt", [True, False])
def test_kurze_titel_nur_wenn_die_quelle_sie_erlaubt(wurzel, netz, erlaubt):
    _einrichten(wurzel, newsroom={"allow_short_titles": erlaubt})
    netz[NEWSROOM] = _artikel("5G in Auckland")
    assert bool(_sammle(wurzel).neu) is erlaubt


@pytest.mark.parametrize(
    "geschrieben, erwartet",
    [
        ("28th May 2026", "2026-05-28"),
        ("July 9, 2026", "2026-07-09"),
        ("2026-07-09", "2026-07-09"),
        ("24 Temmuz 2026", "2026-07-24"),
        ("30 de julho de 2026", "2026-07-30"),
        ("5 Agustus 2026", "2026-08-05"),
        ("1. Oktober 2026", "2026-10-01"),
        ("3 avril 2026", "2026-04-03"),
        ("15 Werke 2026", None),
    ],
)
def test_das_datum_wird_in_jeder_sprache_erkannt(wurzel, netz, geschrieben, erwartet):
    _einrichten(wurzel, newsroom={})
    netz[NEWSROOM] = _artikel(neben=f"<time>{geschrieben}</time>")
    assert [_datum(m) for m in _sammle(wurzel).gefunden] == [erwartet]


@pytest.mark.parametrize(
    "link, neben, erwartet",
    [
        ("/news/2026/11/28/meldung", "1 Jan 2020", "2026-11-28"),
        ("/news/2026/11/meldung", "28 Nov 2026", "2026-11-28"),
        ("/news/2026/11/meldung", "", "2026-11-01"),
        ("/news/11-2026/meldung", "", "2026-11-01"),
        ("/news/fifa-wm-2030-1116606", "28 Nov 2026", "2026-11-28"),
        ("/news/2026/12/02/meldung", "", "2026-12-02"),
        ("/news/2026/12/03/meldung", "", None),
    ],
    ids=[
        "Tag im Link gewinnt",
        "nur Monat im Link",
        "nur Monat, sonst nichts",
        "Monat vor dem Jahr",
        "Nummer ist kein Datum",
        "morgen",
        "liegt in der Zukunft",
    ],
)
def test_das_datum_im_link_einer_presseseite(wurzel, netz, link, neben, erwartet):
    _einrichten(wurzel, newsroom={})
    netz[NEWSROOM] = _artikel(link=link, neben=neben)
    assert [_datum(m) for m in _sammle(wurzel).gefunden] == [erwartet]


@pytest.mark.parametrize(
    "davor, bleibt",
    [
        ("Nov 28, 2026, 16:15 ET ", ""),
        ("28/11/2026 - ", ""),
        ("Press release 28 Nov, 2026 Example Telco ", "Example Telco "),
        ("Example Telco News 28 Nov 2026 ", ""),
        ("Ab 28 Nov 2026: ", "Ab 28 Nov 2026: "),
    ],
)
def test_ein_vorangestelltes_datum_verschwindet_aus_dem_titel(
    wurzel, netz, davor, bleibt
):
    _einrichten(wurzel, newsroom={})
    titel = "Rebecca McKillican joins the Board of Directors"
    netz[NEWSROOM] = _artikel(davor + titel)
    assert _sammle(wurzel).titel() == [bleibt + titel]


def test_eine_karte_erbt_nichts_von_ihren_nachbarn(wurzel, netz):
    """Sonst trägt jede Meldung das Datum im Kopf der Seite und gilt als frisch."""
    _einrichten(wurzel, newsroom={"item_selector": ".k"})
    karten = (
        '<section class="k"><a href="/a">Diese Meldung nennt kein Datum</a></section>'
        '<a class="k" href="/b">Auch diese Meldung nennt keins</a>'
    )
    netz[NEWSROOM] = f"<div><h2>News</h2>1 Dec 2026 {karten}</div>"
    assert [_datum(m) for m in _sammle(wurzel).neu] == [None, None]


def test_ein_unlesbares_feld_kostet_nur_dieses_feld(wurzel, netz):
    _einrichten(wurzel, newsroom={})
    gut = VERSTECKT["articles"][0]
    kaputt = {"title": "Ohne Datum", "link": "/b", "curator": 5, "description": {}}
    fremd = {"title": "Von anderswo", "link": "https://fremd.test/a"}
    saetze = [{"title": 7, "link": "/c"}, fremd, kaputt, gut]
    netz[NEWSROOM] = _als_attribut({"articles": saetze, "fuell": "x" * 200})
    gefunden = [(m.title, _datum(m)) for m in _sammle(wurzel).gefunden]
    assert gefunden == [("Ohne Datum", None), (TITEL, "2026-11-28")]


def test_eine_doppelt_verlinkte_meldung_zaehlt_einmal(wurzel, netz):
    """Bild und Titel führen oft zum selben Artikel; gelesen werden nur die ersten."""
    _einrichten(wurzel, newsroom={}, http={"max_links_per_newsroom": 3})
    netz[NEWSROOM] = "".join(
        _artikel(f"{TITEL} {n}", f"/news/{n}") * 2 for n in range(5)
    )
    assert _sammle(wurzel).titel() == [f"{TITEL} {n}" for n in range(3)]


# --- Schnittstellen ------------------------------------------------------------------

JSON_QUELLE = {"type": "json_api", "url": SCHNITTSTELLE}
ZEITPUNKT = "2026-11-28T12:34:01.989Z"


@pytest.mark.parametrize(
    "antwort, vorlage",
    [
        ([{"newsTitle": TITEL, "newsUrl": "/a", "newsDate": "28 Nov 2026"}], None),
        ({"data": [{"title": TITEL, "url": "/a", "date": "2026-11-28"}]}, None),
        (
            {"d": {"Nov": [{"title": TITEL, "link": "a", "date": "2026-11-28"}]}},
            None,
        ),
        (
            {
                "data": {
                    "items": [{"title": TITEL, "slug": "a", "publishedAt": ZEITPUNKT}]
                }
            },
            "https://www.telco.test/{slug}",
        ),
        (
            [{"title": TITEL, "n": "/a", "year": "2026", "month": "Nov", "day": "28"}],
            "https://www.telco.test{n}",
        ),
        ([{"title": TITEL, "url": "/a", "date": "Tamil Nadu | 28 Nov, 2026"}], None),
        ([{"title": {"rendered": TITEL}, "link": "/a", "date": "Nov 28, 2026"}], None),
        ([{"fields": {"title": TITEL, "url": "/a", "date": "2026-11-28"}}], None),
        ([{"title": TITEL, "url": "/a", "publication_date": "2026-11-28"}], None),
    ],
    ids=[
        "flache Liste",
        "in data",
        "nach Monaten geschachtelt",
        "Link aus Vorlage",
        "Datum in drei Feldern",
        "Datum mitten im Text",
        "WordPress",
        "in fields wie Charter",
        "Datumsfeld wie Iliad",
    ],
)
def test_jede_bauart_einer_schnittstelle_wird_gelesen(wurzel, netz, antwort, vorlage):
    _einrichten(wurzel, newsroom=JSON_QUELLE | {"link_template": vorlage})
    netz[SCHNITTSTELLE] = antwort
    (meldung,) = _sammle(wurzel).neu
    assert (meldung.title, meldung.url) == (TITEL, "https://www.telco.test/a")
    assert _datum(meldung) == "2026-11-28"


def test_nach_monaten_gruppierte_meldungen_kommen_alle_an(wurzel, netz):
    """So liefert Jio; dieselbe Meldung steht dort oft in zwei Gruppen."""
    _einrichten(wurzel, newsroom=JSON_QUELLE)
    nov, dez = (
        {"title": f"Meldung {m}", "url": f"/{m}", "releaseDate": f"2026-{m}-01"}
        for m in (11, 12)
    )
    netz[SCHNITTSTELLE] = {"d": {"Nov": [nov], "Dez": [dez, nov]}}
    gefunden = _sammle(wurzel).gefunden
    assert [(m.title, _datum(m)) for m in gefunden] == [
        ("Meldung 12", "2026-12-01"),
        ("Meldung 11", "2026-11-01"),
    ]


@pytest.mark.parametrize(
    "eintrag, titel",
    [
        (
            {"title": "stc wins the &quot;Award&quot; &amp; more"},
            'stc wins the "Award" & more',
        ),
        ({"title": "Read more", "description": f"<b>{SATZ}</b>"}, SATZ),
        ({"title": "Ohne Link", "url": ""}, None),
        ({"title": "Ohne Feld für die Vorlage"}, "Ohne Feld für die Vorlage"),
        ({"date": "2026-11-28"}, None),
    ],
    ids=[
        "Sonderzeichen",
        "Platzhalter als Titel",
        "ohne Link",
        "keine Vorlage",
        "leer",
    ],
)
def test_ein_eintrag_braucht_link_und_lesbaren_titel(wurzel, netz, eintrag, titel):
    _einrichten(wurzel, newsroom=JSON_QUELLE | {"link_template": "/{slug}"})
    netz[SCHNITTSTELLE] = [{"url": "/a"} | eintrag]
    assert _sammle(wurzel).titel() == ([titel] if titel else [])


def test_von_einer_langen_liste_zaehlen_die_neuesten(wurzel, netz):
    """stc liefert 281 Meldungen, die ältesten zuerst."""
    _einrichten(wurzel, newsroom=JSON_QUELLE)
    alt = [
        {"title": f"Alt {n}", "url": f"/{n}", "date": "2021-05-27"} for n in range(45)
    ]
    netz[SCHNITTSTELLE] = [*alt, {"title": "Neu", "url": "/neu", "date": "2026-11-28"}]
    gefunden = _sammle(wurzel).gefunden
    assert (gefunden[0].title, len(gefunden)) == ("Neu", 40)


# --- Seiten, die erst im Browser entstehen -------------------------------------------


@contextmanager
def _webseite(inhalt: str):
    class Antwort(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(inhalt.encode())

        def log_message(self, *_) -> None:
            pass

    dienst = ThreadingHTTPServer(("127.0.0.1", 0), Antwort)
    threading.Thread(target=dienst.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{dienst.server_port}/news"
    finally:
        dienst.shutdown()
        dienst.server_close()


@pytest.mark.browser
def test_eine_seite_hinter_dem_cookie_hinweis_wird_im_browser_gelesen(
    wurzel, netz, monkeypatch
):
    monkeypatch.setattr(newsroom_js, "NACHLADEZEIT_MS", 200)
    artikel = json.dumps(_artikel())
    knopf = f"<button onclick='document.body.innerHTML={artikel}'>Accept All</button>"
    with _webseite(knopf) as url:
        _einrichten(wurzel, newsroom={"type": "newsroom_js", "url": url})
        assert _sammle(wurzel).titel() == [TITEL]


def test_hoechstens_vier_browser_laufen_gleichzeitig(wurzel, netz, monkeypatch):
    """Bei mehr fielen gesunde Seiten aus, weil der Rechner voll war."""
    netz.dauer = 0.05
    quellen = [f"https://fachblatt.test/js{n}" for n in range(10)]
    for url in quellen:
        netz[url] = _artikel(link=f"{url}/news")
    _browser(monkeypatch, lambda url: httpx.get(url).text)
    _einrichten(
        wurzel,
        *[{"url": u, "type": "newsroom_js"} for u in quellen],
        collect_max_workers=10,
        collect_host_max_parallel=10,
    )
    assert len(_sammle(wurzel).neu) == 10
    assert 1 < netz.hoechststand["fachblatt.test"] <= 4


# --- Wohin eine Meldung gehört -------------------------------------------------------


@pytest.mark.parametrize(
    "titel, erwartet",
    [
        ("ExTel senkt die Preise", ("europe", "Example Telco")),
        ("ExTel Americas startet 5G", ("north_america", "ExTel Americas")),
        ("T-Mobile launches T-Mix plans", ("north_america", "T-Mobile US")),
        ("Telekom erweitert 5G in Bayern", ("europe", "Deutsche Telekom")),
        ("Neue Frequenzen für 6G", ("europe", None)),
        ("A spark of hope for 6G", ("europe", None)),
        ("Hotextel senkt die Preise", ("europe", None)),
        ("Extelligenz senkt die Preise", ("europe", None)),
    ],
    ids=[
        "Zweitname",
        "längster Name gewinnt",
        "T-Mobile ist die US-Firma",
        "Telekom bleibt Telekom",
        "kein Betreiber",
        "Alltagswort",
        "nur ganze Wörter, hinten",
        "nur ganze Wörter, vorn",
    ],
)
def test_die_fachpresse_wird_dem_genannten_betreiber_zugeordnet(
    wurzel, netz, titel, erwartet
):
    """Nennt der Titel keinen Betreiber, gilt die Region des Blatts."""
    _einrichten(wurzel, {"url": FEED, "region": "europe"})
    netz[FEED] = _feed({"titel": titel})
    (meldung,) = _sammle(wurzel).neu
    assert (meldung.region, meldung.operator) == erwartet


def test_die_eigene_meldung_bleibt_beim_absender_auch_wenn_sie_andere_nennt(
    wurzel, netz
):
    _einrichten(wurzel, newsroom={})
    netz[NEWSROOM] = _artikel("Example Telco und T-Mobile US bauen gemeinsam Netze")
    (meldung,) = _sammle(wurzel).neu
    assert (meldung.region, meldung.operator) == ("europe", "Example Telco")


def test_eine_region_mit_tippfehler_gilt_als_weltweit(wurzel, netz):
    _einrichten(wurzel, {"url": FEED, "region": "atlantis"})
    netz[FEED] = _feed({"titel": "Neue Frequenzen für 6G"})
    assert [m.region for m in _sammle(wurzel).neu] == ["global"]


def test_themenquellen_behalten_ihr_thema_auch_mit_betreiber_im_titel(wurzel, netz):
    """Nvidia ist kein Netzbetreiber; seine Meldungen bleiben beim Thema."""
    quelle = {"name": "Nvidia", "type": "rss", "url": FEED}
    _einrichten(wurzel, themen={"ki": {"name": "KI", "quellen": [quelle]}})
    netz[FEED] = _feed({"titel": TITEL})
    (meldung,) = _sammle(wurzel).neu
    assert (meldung.region, meldung.origin) == ("thema:ki", "tech_watch")
    assert load_config(wurzel).bereich_names["thema:ki"] == "KI"


def test_eine_fachpresse_mit_schnittstelle_wird_richtig_gelesen(wurzel, netz):
    _einrichten(wurzel, {"url": SCHNITTSTELLE, "type": "json_api"})
    netz[SCHNITTSTELLE] = [{"title": TITEL, "url": "/a"}]
    assert _sammle(wurzel).titel() == [TITEL]


# --- Nur Neues -----------------------------------------------------------------------


def test_eine_gelesene_meldung_kommt_nie_wieder(wurzel, netz):
    """Auch nicht über ein zweites Blatt oder mit Zählparametern am Link."""
    _einrichten(wurzel, FEED, FEED_B)
    netz[FEED] = _feed({"titel": "A", "link": "https://fachblatt.test/a"})
    netz[FEED_B] = _feed(
        {"titel": "A", "link": "http://www.fachblatt.test/a/?utm_source=mail"},
        {"titel": "B", "link": "https://fachblatt.test/b"},
    )
    lauf = _sammle(wurzel)
    assert sorted(lauf.titel()) == ["A", "B"]
    _merke(lauf, "A")
    assert _sammle(wurzel, TAG + timedelta(days=1)).titel() == ["B"]


@pytest.mark.parametrize(
    "alter_in_tagen, ist_neu",
    [(0, True), (8, True), (9, False), (-1, True), (-2, False), (None, True)],
)
def test_nur_meldungen_der_letzten_acht_tage_sind_neu(
    wurzel, netz, alter_in_tagen, ist_neu
):
    """Ohne Datum gilt eine unbekannte Meldung als neu."""
    _einrichten(wurzel, FEED)
    datum = "" if alter_in_tagen is None else _vor(alter_in_tagen)
    netz[FEED] = _feed({"datum": datum})
    assert bool(_sammle(wurzel).neu) is ist_neu


@pytest.mark.parametrize(
    "letzter_bericht_vor, alter_in_tagen, ist_neu",
    [
        (11, 12, True),
        (11, 13, False),
        (1, 8, True),
        (1, 9, False),
        (60, 21, True),
        (60, 22, False),
    ],
)
def test_nach_einer_pause_schaut_der_lauf_bis_zum_letzten_bericht_zurueck(
    wurzel, netz, letzter_bericht_vor, alter_in_tagen, ist_neu
):
    """Höchstens drei Wochen; der angefangene Bericht von heute zählt nicht."""
    berichte = wurzel / "data/reports"
    berichte.mkdir(parents=True)
    for vor in (letzter_bericht_vor, 0):
        (berichte / f"{TAG.date() - timedelta(days=vor)}.json").write_text("{}")
    _einrichten(wurzel, FEED)
    netz[FEED] = _feed({"datum": _vor(alter_in_tagen)})
    assert bool(_sammle(wurzel).neu) is ist_neu


def test_das_gedaechtnis_waechst_nur_um_eine_kurze_zeile_je_meldung(wurzel, netz):
    """GitHub nimmt keine Datei über 100 MB, und das Gedächtnis vergisst nie."""
    _einrichten(wurzel, FEED)
    netz[FEED] = _feed({"link": "https://fachblatt.test/" + "lang" * 50})
    _merke(_sammle(wurzel))
    vorher = _speicherdatei(wurzel).read_text("utf-8")
    zeilen = [z for z in vorher.splitlines() if z[0] not in "#@"]
    assert [len(z) for z in zeilen] == [16]
    _merke(_sammle(wurzel), tag=TAG + timedelta(days=1))
    assert _speicherdatei(wurzel).read_text("utf-8") == vorher


# --- Quellen, die ausfallen ----------------------------------------------------------


@pytest.mark.parametrize(
    "antwort, gesperrt",
    [
        (403, 403),
        (406, 406),
        (404, None),
        (httpx.ReadTimeout("zu langsam"), None),
        (KEIN_FEED, None),
        ("<html><body><p>Diese Seite ist umgezogen.</p></body></html>", None),
    ],
    ids=["gesperrt", "abgelehnt", "fehlt", "zu langsam", "kein Feed", "Webseite"],
)
def test_eine_kaputte_quelle_haelt_die_anderen_nicht_auf(
    wurzel, netz, antwort, gesperrt
):
    """Nur eine Sperre heißt Sperre, mit Status und Tag für die Transparenzseite."""
    _einrichten(wurzel, FEED, FEED_B)
    netz[FEED], netz[FEED_B] = antwort, _feed({})
    lauf = _sammle(wurzel)
    kaputt = lauf.quellen[FEED]
    assert lauf.titel() == [TITEL]
    assert (kaputt["status"], lauf.quellen[FEED_B]["status"]) == ("fail", "ok")
    assert kaputt["error"] and kaputt["seconds"] >= 0
    assert ("schutz" in kaputt) is bool(gesperrt)
    assert kaputt.get("schutz_status") == gesperrt
    assert kaputt.get("schutz_datum") == ("2026-12-01" if gesperrt else None)


def test_das_protokoll_zaehlt_je_quelle_gefundene_und_neue_meldungen(wurzel, netz):
    _einrichten(wurzel, FEED, FEED_B)
    netz[FEED] = _feed({"datum": _vor(1)}, {"datum": _vor(300)})
    netz[FEED_B] = _feed()
    quellen = _sammle(wurzel).quellen
    assert [quellen[FEED][k] for k in ("status", "count", "new")] == ["ok", 2, 1]
    assert [quellen[FEED_B][k] for k in ("status", "count", "new")] == ["empty", 0, 0]


def test_nach_ablauf_der_frist_wird_eine_quelle_nicht_noch_einmal_gefragt(
    wurzel, netz, monkeypatch
):
    monkeypatch.setattr(quellenabruf, "QUELLEN_FRIST", 0.02)
    netz.dauer = 0.03
    netz[FEED] = 500
    _einrichten(wurzel, FEED)
    assert _sammle(wurzel).quellen[FEED]["status"] == "fail"
    assert netz.abrufe == [FEED]


def test_ein_server_bekommt_nur_so_viele_abrufe_wie_eingestellt(wurzel, netz):
    netz.dauer = 0.03
    quellen = [f"https://fachblatt.test/feed{n}" for n in range(6)]
    for url in quellen:
        netz[url] = _feed({})
    _einrichten(wurzel, *quellen, collect_max_workers=6, collect_host_max_parallel=3)
    _sammle(wurzel)
    assert netz.hoechststand["fachblatt.test"] == 3


def test_zwischen_zwei_abrufen_beim_selben_server_liegt_der_eingestellte_abstand(
    wurzel, netz
):
    gleich = "https://fachblatt.test/zwei"
    netz[FEED] = netz[gleich] = netz[FEED_B] = _feed({})
    _einrichten(wurzel, FEED, gleich, FEED_B, collect_host_min_interval_seconds=7)
    _sammle(wurzel)
    assert netz.pausen == [pytest.approx(7, abs=1)]


def _tage(wurzel: Path, netz: Netz, antworten: list) -> list[str]:
    """Ein Lauf je Tag; liefert den Status der Quelle an jedem Tag."""
    _einrichten(wurzel, FEED)
    status = []
    for nr, antwort in enumerate(antworten):
        netz[FEED] = antwort
        status.append(_sammle(wurzel, TAG + timedelta(days=nr)).quellen[FEED]["status"])
    return status


def test_nach_sechs_laeufen_ohne_meldung_wird_eine_quelle_stillgelegt(wurzel, netz):
    """Jeder zehnte Lauf danach fragt noch einmal; ein Erfolg holt sie zurück."""
    leer = _feed()
    status = _tage(wurzel, netz, [404, leer] * 3 + [leer] * 10 + [_feed({})] * 2)
    assert status[:6] == ["fail", "empty"] * 3
    assert status[6:] == ["quarantaene"] * 10 + ["ok"] * 2
    assert len(netz.abrufe) == 6 + 2


def test_ein_erfolg_zaehlt_die_ausfaelle_wieder_von_vorn(wurzel, netz):
    status = _tage(wurzel, netz, [404] * 5 + [_feed({})] + [404] * 5 + [_feed({})])
    assert "quarantaene" not in status


def test_eine_stillgelegte_gesperrte_quelle_nennt_weiter_die_sperre(wurzel, netz):
    _tage(wurzel, netz, [403] * 6)
    quelle = _sammle(wurzel, TAG + timedelta(days=9)).quellen[FEED]
    assert quelle["status"] == "quarantaene"
    assert (quelle["schutz_status"], quelle["schutz_datum"]) == (403, "2026-12-06")


def test_ein_abgeschafftes_feld_im_quellenregister_stoert_nicht(wurzel, netz):
    register = wurzel / "data/state/quellen_register.json"
    register.parent.mkdir(parents=True)
    eintrag = {"url": FEED, "laeufe": 4, "gibt_es_nicht_mehr": 1}
    register.write_text(json.dumps({"quellen": {FEED: eintrag}}), "utf-8")
    _einrichten(wurzel, FEED)
    _sammle(wurzel)
    assert json.loads(register.read_text("utf-8"))["quellen"][FEED]["laeufe"] == 5


def test_ein_kaputtes_quellenregister_haelt_den_lauf_nicht_auf(wurzel, netz):
    register = wurzel / "data/state/quellen_register.json"
    register.parent.mkdir(parents=True)
    register.write_text("{kaputt", "utf-8")
    _einrichten(
        wurzel, {"url": FEED, "herkunft": "Hinweis", "abgenommen": "2026-08-05"}
    )
    netz[FEED] = _feed({})
    assert _sammle(wurzel).titel() == [TITEL]
    eintrag = json.loads(register.read_text("utf-8"))["quellen"][FEED]
    assert (eintrag["herkunft"], eintrag["abgenommen"]) == ("Hinweis", "2026-08-05")
    assert (eintrag["laeufe"], eintrag["letzter_erfolg"]) == (1, "2026-12-01")


# --- Der ganze Lauf bis zur Website --------------------------------------------------


@dataclass(frozen=True)
class Ausgabe:
    """Eine Ausgabe: der Bericht als Text und Daten und die Transparenzseite."""

    text: str
    daten: dict
    transparenz: BeautifulSoup


@pytest.fixture(scope="module")
def ausgaben(tmp_path_factory) -> list[Ausgabe]:
    """Zwei Tage ohne KI; am zweiten ist der Feed gesperrt und der Newsroom gleich."""
    wurzel, netz = tmp_path_factory.mktemp("lauf"), Netz()
    _einrichten(wurzel, {"url": FEED, "name": "Fachblatt"}, newsroom={})
    netz[FEED] = Reihum(
        [
            _feed(
                {"titel": "Frisch", "datum": _vor(1)},
                {"titel": "Uralt", "datum": _vor(99)},
            ),
            403,
        ]
    )
    netz[NEWSROOM] = _artikel(neben="<time>30 Nov 2026</time>")
    fertig = []
    for tag in (TAG, TAG + timedelta(days=1)):
        draht = httpx.MockTransport(netz.antworte)
        naehte = pipeline.Naehte(draht, draht, uhr=partial(_gib, tag))
        pipeline.run(wurzel, use_llm=False, naehte=naehte)
        bericht = wurzel / f"data/reports/{tag.date()}"
        seite = (wurzel / "site/transparenz.html").read_text("utf-8")
        daten = json.loads(bericht.with_suffix(".json").read_text("utf-8"))
        block = geraete_bewegung.fuer_bericht(wurzel, tag.date(), bericht.parent)
        daten["erwartete_bewegung"] = json.loads(json.dumps(block))
        text = bericht.with_suffix(".md").read_text("utf-8")
        fertig.append(Ausgabe(text, daten, BeautifulSoup(seite, "html.parser")))
    return fertig


def _gib(wert):
    return wert


def test_ohne_ki_listet_der_bericht_jede_neue_meldung_einmal(ausgaben):
    heute, morgen = ausgaben
    assert TITEL in heute.text and "Frisch" in heute.text
    assert "https://www.telco.test/news/meldung" in heute.text
    assert "Uralt" not in heute.text
    assert TITEL not in morgen.text
    assert [a.daten["stats"]["new"] for a in ausgaben] == [2, 0]


def test_die_transparenzseite_nennt_gesperrte_quellen(ausgaben):
    heute, morgen = (a.transparenz.select_one("#gesperrt") for a in ausgaben)
    assert "hat keine Quelle den Abruf gesperrt" in heute.get_text()
    assert "wir umgehen Sperren nicht" in morgen.get_text()
    (zeile,) = morgen.select(".rowtable-row")
    assert (
        " ".join(zeile.get_text(" ").split()) == "Fachblatt Status 403 2. Dezember 2026"
    )


def test_der_bericht_traegt_die_geraetepreise_fuer_den_newsletter(ausgaben):
    """Die Mail liest nur den Bericht; fehlt der Block, fehlt er auch in der Mail."""
    for ausgabe in ausgaben:
        daten = ausgabe.daten
        assert daten["geraete_bewegung"] == daten["erwartete_bewegung"]
