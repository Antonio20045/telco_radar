"""Liest die Presseseite eines Betreibers: Links, die wie einzelne Meldungen aussehen.

Jede Seite ist anders gebaut. ``item_selector`` in der Watchlist grenzt notfalls auf die
Karten der Meldungen ein; dann zählen auch kurze Linktexte mit Überschrift daneben.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import datetime
from html import unescape
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from ..config import Source
from .datum import MUSTER, datum_aus_link, lies_datum
from .fund import ANREISSER_LAENGE, Fund, ohne_marken

TITEL_MINDESTENS = 25
TITEL_MINDESTENS_KURZ = 6
TITEL_HOECHSTENS = 300

_WIE_MELDUNG = re.compile(
    r"(news|press|media|release|announce|story|article|aktuell|presse)", re.I
)
_KEINE_MELDUNG = re.compile(
    r"(login|signin|cookie|privacy|legal|terms|contact|careers|jobs|search|"
    r"subscribe|newsletter|archive\?|/tag/|/category/|/author/|#|mailto:|tel:|"
    r"/mediathek(?:/|$)|/media[-_]?(?:relations|library|contacts)(?:/|$)|"
    r"/investor[-_]?relations(?:/|$)|/voting[-_]?rights(?:/|$)|"
    r"/news[-_]?service[-_]?registration(?:/|$)|/shareholders?(?:/|$)|"
    r"/stockholders?(?:/|$)|/capex(?:[-_/]|$)|/support(?:[-_/]|$)|"
    r"/articledetail(?:/|\?|$)|/official[-_]?(?:channels|website)(?:/|$)|"
    r"/ansprechpartner(?:/|$)|/frequently[-_]asked[-_]questions(?:/|$)|"
    r"/social[-_]?media(?:/|$)|/press[-_]?conference[-_]?materials(?:/|$))",
    re.I,
)
_DATEI = re.compile(r"\.(pdf|jpg|jpeg|png|gif|svg|mp4|zip)$", re.I)
_LAENDERENDUNG = re.compile(
    r"co\.(uk|za|nz|ke|th|jp|kr|id)"
    r"|com\.(br|au|tr|mx|ar|sa|my|ph|sg|cn|tw|hk|eg|pk|vn|co|pe|ng|kw|qa)"
)
_MENUEPUNKTE = {
    "newsroom",
    "media center landing",
    "press releases",
    "press release",
    "our reports, studies, and publications",
    "social media listing of all swisscom social media channels",
    "press conference materials top",
    "emergency resource center",
    "read more",
    "learn more",
    "see all",
    "view all",
    "all news",
    "back to top",
    "top",
    "cookie policy",
    "privacy policy",
    "contact us",
    "media contacts",
    "regulatory news service (regulatory)",
}
_MENUEBEGRIFF = re.compile(
    r"(?:perspectives|faqs?|frequently asked(?: questions)?|social media"
    r"|press conference materials|our reports|emergency resources?"
    r"|media (?:center|centre)|sitemap)"
    r"(?:\s+of\s+(?:the\s+)?(?:\S+\s+){0,3}(?:newsroom|website|site))?\W*",
    re.I,
)
_VOR_DEM_DATUM = {
    "press",
    "release",
    "releases",
    "regulatory",
    "media",
    "news",
    "notice",
    "announcement",
    "announcements",
    "update",
    "updates",
    "corporate",
    "company",
    "group",
    "story",
    "article",
    "pressemitteilung",
    "presse",
    "communique",
    "comunicado",
    "noticia",
    "bulteni",
    "bulten",
}
_UHRZEIT = re.compile(
    r"^,?\s*\d{1,2}[:.]\d{2}\s*(?:[APap]\.?[Mm]\.?)?\s*(?:[A-Z]{2,4})?"
)
_WOERTER = re.compile(r"[^\W\d_]+")
_LINKZWECK = re.compile(r"^\w[\w \-]{2,30}:\s*")
"""Was Vorleseprogramme vor dem Titel hören („Read more: …“)."""
_UNSICHTBAR = (
    "[class*=sr-only], [class*=visually-hidden], [class*=screen-reader],"
    " [class*=mobi-header], [class*=visuallyhidden]"
)


def lies_presseseite(
    seite: str, quelle: Source, betreiber: str | None, jetzt: datetime, hoechstens: int
) -> list[Fund]:
    """Die ersten Meldungen der Seite, jede Adresse einmal."""
    gefunden = _mitgelieferte(seite, quelle.url) or _verlinkte(seite, quelle, jetzt)
    funde: dict[str, Fund] = {}
    for fund in gefunden:
        if len(funde) == hoechstens:
            break
        funde.setdefault(fund.link, fund)
    return [_ohne_datum_im_titel(f, betreiber) for f in funde.values()]


# --- Seiten, die ihre Meldungen als Daten mitliefern ---------------------------------

_KARTEN = re.compile(r"\beds-card\s*=\s*'(\[.*?\])'", re.S)
"""Entel."""
_DATENMODELL = re.compile(r'\bdatamodel\s*=\s*"([^"]{200,})"')
"""Optus und Singtel."""


def _mitgelieferte(seite: str, adresse: str) -> list[Fund]:
    funde = []
    for satz in _datensaetze(seite):
        titel = satz.get("text") or satz.get("title") or satz.get("articleHeading")
        link = satz.get("href") or satz.get("link") or satz.get("pagePath")
        if not titel or not link:
            continue
        link = urljoin(urljoin(adresse, "/"), link)
        if not _vom_betreiber(link, adresse):
            continue
        datum = (satz.get("badge") or {}).get("text") or satz.get("curator")
        text = satz.get("description") or satz.get("articleDesc") or ""
        funde.append(
            Fund(
                titel,
                link,
                lies_datum(datum or satz.get("publishDate") or ""),
                ohne_marken(text)[:ANREISSER_LAENGE],
            )
        )
    return funde


def _datensaetze(seite: str) -> Iterator[dict[str, Any]]:
    bloecke = [*_KARTEN.findall(seite), *map(unescape, _DATENMODELL.findall(seite))]
    for block in bloecke:
        try:
            daten = json.loads(block)
        except json.JSONDecodeError:
            continue
        saetze = daten.get("articles") if isinstance(daten, dict) else daten
        yield from (s for s in saetze or [] if isinstance(s, dict))


# --- Seiten, auf denen nur Links stehen ----------------------------------------------


def _verlinkte(seite: str, quelle: Source, jetzt: datetime) -> Iterator[Fund]:
    suppe = BeautifulSoup(seite, "html.parser")
    for versteckt in suppe.select(_UNSICHTBAR):
        versteckt.decompose()
    karten = suppe.select(quelle.item_selector) if quelle.item_selector else []
    mindestens = (
        TITEL_MINDESTENS_KURZ if quelle.allow_short_titles else TITEL_MINDESTENS
    )
    for karte in karten or [suppe]:
        links = [karte] if karte.name == "a" else karte.find_all("a", href=True)
        for a in links:
            adresse = urljoin(quelle.url, str(a.get("href") or "").strip())
            if not _ist_meldung(adresse, quelle.url, eingegrenzt=bool(karten)):
                continue
            titel = _titel(a, karte) if karten else _text(a)
            if _taugt(titel, mindestens):
                datum = _datum(a, karte if karten else None, adresse, jetzt)
                yield Fund(titel, adresse, datum)


def _ist_meldung(adresse: str, quelle: str, *, eingegrenzt: bool) -> bool:
    teile = urlsplit(adresse)
    return (
        teile.scheme in ("http", "https")
        and not _KEINE_MELDUNG.search(adresse)
        and _vom_betreiber(adresse, quelle)
        and teile.path.rstrip("/") != urlsplit(quelle).path.rstrip("/")
        and (
            eingegrenzt
            or bool(_WIE_MELDUNG.search(teile.path) and not _DATEI.search(adresse))
        )
    )


def _vom_betreiber(adresse: str, quelle: str) -> bool:
    """AT&T führt seine Liste auf investors.att.com, die Artikel auf about.att.com."""
    host, eigener = (urlsplit(u).netloc.removeprefix("www.") for u in (adresse, quelle))
    bereiche = [eigener]
    dach = eigener.partition(".")[2]
    if "." in dach and not _LAENDERENDUNG.fullmatch(dach):
        bereiche.append(dach)
    return any(host == b or host.endswith(f".{b}") for b in bereiche)


def _text(knoten: Tag) -> str:
    return " ".join(knoten.get_text(" ", strip=True).split())


def _titel(a: Tag, karte: Tag) -> str:
    """Der erste brauchbare Titel: im Link, daneben, in der Karte, am Link vermerkt."""
    eigener = _text(a)
    for kandidat in _titelkandidaten(a, karte, eigener):
        if _taugt(kandidat, TITEL_MINDESTENS):
            return kandidat
    return eigener


def _titelkandidaten(a: Tag, karte: Tag, eigener: str) -> Iterator[str]:
    if ueberschrift := a.select_one("[class*=heading], [class*=title]"):
        yield _text(ueberschrift)
    yield eigener
    zeile = _umgebung(a, karte, ("tr",)) or (a if a is karte else a.parent)
    if zeile and (zelle := zeile.select_one("[class*=title]")):
        yield _text(zelle)
    ueberschriften = karte.select("h1, h2, h3, h4, h5, h6") or karte.select(
        "p[class*=title i]"
    )
    yield max(map(_text, ueberschriften), key=len, default="")
    yield _LINKZWECK.sub("", str(a.get("title") or a.get("aria-label") or "").strip())


def _datum(a: Tag, karte: Tag | None, adresse: str, jetzt: datetime) -> datetime | None:
    """Vom Link nach außen; ein Monat im Link gilt nur, wenn sonst keins da ist."""
    im_link, mit_tag = datum_aus_link(adresse, jetzt)
    if mit_tag:
        return im_link
    umgebung = _umgebung(a, karte, ("tr",)) or _umgebung(
        a, karte, ("article", "li", "div")
    )
    orte = [a, umgebung, karte] if karte else [umgebung]
    for ort in orte:
        if ort and (datum := lies_datum(_text(ort)[:600])):
            return datum
    return im_link


def _umgebung(a: Tag, karte: Tag | None, arten: tuple[str, ...]) -> Tag | None:
    """Das nächste Element dieser Art um den Link, nie außerhalb seiner Karte."""
    for eltern in a.parents:
        if a is karte:
            return None
        if eltern.name in arten:
            return eltern
        if eltern is karte:
            return None
    return None


def _taugt(titel: str, mindestens: int) -> bool:
    return mindestens <= len(titel) <= TITEL_HOECHSTENS and not _ist_menuepunkt(titel)


def _ist_menuepunkt(titel: str) -> bool:
    """Ganze Menüpunkte, nie Überschriften, die nur so anfangen („FAQ: neue Regeln“)."""
    klein = titel.lower()
    return klein in _MENUEPUNKTE or bool(
        len(titel) < 45 and _MENUEBEGRIFF.fullmatch(klein)
    )


def _ohne_datum_im_titel(fund: Fund, betreiber: str | None) -> Fund:
    """Streicht „Press release 28 Nov 2026, 16:15 ET“ vor der Überschrift."""
    if fund.datum is None:
        return fund
    erlaubt = _VOR_DEM_DATUM | set(_WOERTER.findall((betreiber or "").lower()))
    for muster in MUSTER:
        treffer = muster.search(fund.titel[:70])
        if not treffer:
            continue
        davor = _WOERTER.findall(fund.titel[: treffer.start()].lower())
        rest = _UHRZEIT.sub("", fund.titel[treffer.end() :]).lstrip(" \t-–—|:•·,")
        if set(davor) <= erlaubt and len(rest) >= TITEL_MINDESTENS:
            return Fund(rest, fund.link, fund.datum, fund.anreisser)
    return fund
