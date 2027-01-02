"""Ordnet die Aktionen für die Seite: je Marke ein Block, die stärkste Aktion vorn."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Any

from ..analyze.begriffe import MECHANICS
from .abgleich import gleiches_angebot
from .bilder import MOTIV
from .quellen import Marke
from .speicher import AKTIV, VERMUTLICH_AUSGELAUFEN

NEU_TAGE = 10
ENDET_BALD_TAGE = 7
KACHEL_MAX_ZEICHEN = 34
STREIFEN_AB = 2.2
"""Breite durch Höhe, ab der ein Bild die Fläche einer Karte nicht mehr füllt."""
GROSSE_KARTE_AB_BREITE = 900
HOHE_KARTE_AB_WEITEREN = 4
OHNE_ART = ("", "sonstiges")
OHNE_RANG = 900
_ROLLE = {1: "Netzbetreiber", 2: "Discount- und Zweitmarke"}

_ZAHL = re.compile(
    r"\d[\d.,]*\s?(?:€|Euro|EUR|%|GB|TB|MBit/s|MB/s|MB|Cent)(?![a-zäöüß])", re.I
)
_SATZTEIL = re.compile(r"\s*[:–—(]\s*|,\s+")
_ERGAENZUNG = re.compile(r"\s+(?:auf|für|fuer|mit|bei|ohne|zum|zur|im|in|von)\s+")

_MONATE = [
    "januar",
    "februar",
    "märz",
    "april",
    "mai",
    "juni",
    "juli",
    "august",
    "september",
    "oktober",
    "november",
    "dezember",
]
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_PUNKTE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})?")
_WORT = re.compile(r"(\d{1,2})\.\s*([a-zä]+)(?:\s+(\d{4}))?", re.I)


def baue_ansicht(
    aktionen: list[dict[str, Any]], marken: list[Marke], stand: date | None
) -> dict[str, Any]:
    """Die Werte für ``seite.html.j2``. Die eigene Marke zählt in keiner Zahl mit."""
    je_marke: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in aktionen:
        if e["status"] in (AKTIV, VERMUTLICH_AUSGELAUFEN):
            je_marke[e["brand"]].append(e)
    bloecke: list[dict[str, Any]] = []
    ohne_aktion: list[Marke] = []
    for marke in sorted((m for m in marken if m.crawled_pages), key=_platz):
        if je_marke[marke.name]:
            bloecke.append(_block(marke, je_marke[marke.name], stand))
        else:
            ohne_aktion.append(marke)
    _jedes_bild_einmal([k for b in bloecke for k in b["karten"]])
    for block in bloecke:
        _jede_kachel_einmal(block["karten"])
        _gewichte(block)
    wettbewerber = [b for b in bloecke if not b["internal_reference"]]
    bestaetigt = [
        sum(k["offer"]["status"] == AKTIV for k in b["karten"]) for b in wettbewerber
    ]
    return {
        "bloecke": wettbewerber,
        "karten": [k for b in wettbewerber for k in b["karten"]],
        "eigen": next((b for b in bloecke if b["internal_reference"]), None),
        "ohne_aktion": ohne_aktion,
        "mechaniken": _marktlage(wettbewerber),
        "active_total": sum(bestaetigt),
        "brands_active": sum(n > 0 for n in bestaetigt),
    }


def anker(marke: str) -> str:
    """Das Sprungziel des Blocks einer Marke; die Suche verlinkt darauf."""
    return "marke-" + "-".join(re.findall(r"[^\W_]+", marke.lower()))


def _platz(marke: Marke) -> tuple[bool, int, int, int, str]:
    """Nach gepflegtem Rang; eine neue Marke ohne Rang steht geordnet dahinter."""
    rang = OHNE_RANG if marke.rang is None else marke.rang
    reichweite = marke.reach or 0
    return marke.internal_reference, rang, marke.tier, -reichweite, marke.name.lower()


def _block(
    marke: Marke, aktionen: list[dict[str, Any]], stand: date | None
) -> dict[str, Any]:
    aktionen = sorted(aktionen, key=_staerke, reverse=True)
    karten = [_karte(marke, e, stand) for e in _ohne_doppelte(aktionen)]
    return {
        "name": marke.name,
        "url": marke.url,
        "tier": marke.tier,
        "tier_label": _ROLLE.get(marke.tier, ""),
        "group": marke.group,
        "internal_reference": marke.internal_reference,
        "anker": anker(marke.name),
        "karten": karten,
        "lead": karten[0],
        "weitere": karten[1:],
    }


def _staerke(e: dict[str, Any]) -> tuple[bool, bool, int, str]:
    punkte = e.get("score")
    return e["status"] == AKTIV, punkte is not None, punkte or 0, e["last_verified"]


def _ohne_doppelte(aktionen: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dieselbe Aktion von zwei Seiten steht einmal da, und zwar mit Bild."""
    behalten: list[dict[str, Any]] = []
    for e in aktionen:
        zwilling = next((b for b in behalten if _ist_dieselbe(e, b)), None)
        if zwilling is None:
            behalten.append(dict(e))
        elif e.get("image") and not zwilling.get("image"):
            for feld in ("image", "image_w", "image_h", "image_kind"):
                zwilling[feld] = e.get(feld)
    return behalten


def _ist_dieselbe(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Ähnlicher Titel reicht nicht: Geräterabatt und Tarifrabatt sind zweierlei."""
    arten = {a.get("mechanic") or "", b.get("mechanic") or ""}
    verschieden = len(arten) == 2 and arten.isdisjoint(OHNE_ART)
    return not verschieden and gleiches_angebot(a["headline"], b["headline"])


def _karte(marke: Marke, e: dict[str, Any], stand: date | None) -> dict[str, Any]:
    art = MECHANICS.get(e.get("mechanic") or "", "")
    breite, hoehe = e.get("image_w"), e.get("image_h")
    frist = e.get("valid_until") or ""
    ende = _frist_datum(frist, stand) if stand else None
    alter = (stand - date.fromisoformat(e["first_seen"])).days if stand else NEU_TAGE
    rest = (ende - stand).days if stand and ende else -1
    return {
        "brand": marke,
        "offer": e,
        "score": e.get("score"),
        "highlight": bool(e.get("highlight")),
        "fading": e["status"] == VERMUTLICH_AUSGELAUFEN,
        "neu": alter < NEU_TAGE,
        "endet_bald": 0 <= rest <= ENDET_BALD_TAGE,
        "frist": frist,
        "mechanic": art,
        "kacheln": _kacheln(e["headline"], art),
        "bild": f"images/{e['image']}" if e.get("image") else "",
        "bild_w": breite,
        "bild_h": hoehe,
        "bild_panorama": bool(breite and hoehe and breite / hoehe > STREIFEN_AB),
        "bild_ist_motiv": e.get("image_kind") == MOTIV,
    }


def _kacheln(titel: str, art: str) -> list[str]:
    """Was statt eines Bildes groß auf der Karte stehen kann, das Genaueste zuerst."""
    titel = " ".join(titel.split())
    zahlen = list(dict.fromkeys(" ".join(z.split()) for z in _ZAHL.findall(titel)))
    kern = _SATZTEIL.split(titel)[0]
    if len(kern) > KACHEL_MAX_ZEICHEN:
        kern = _ERGAENZUNG.split(kern)[0]
    if kern == titel or len(kern) > KACHEL_MAX_ZEICHEN:
        kern = ""
    texte = (
        " · ".join(zahlen[:2]),
        " · ".join(zahlen[2:4]),
        kern,
        art if art not in OHNE_ART else "",
        "Aktion",
    )
    return [t for t in texte if t]


def _jede_kachel_einmal(karten: list[dict[str, Any]]) -> None:
    """Zwei gleiche Kacheln nebeneinander läsen sich als Fehler."""
    vergeben: set[str] = set()
    for k in karten:
        frei = [t for t in k["kacheln"] if k["bild"] or t not in vergeben]
        k["kachel"] = (frei or k["kacheln"])[0]
        if not k["bild"]:
            vergeben.add(k["kachel"])


def _jedes_bild_einmal(karten: list[dict[str, Any]]) -> None:
    gesehen: set[str] = set()
    for k in karten:
        if k["bild"] in gesehen:
            k.update(bild="", bild_w=None, bild_h=None, bild_ist_motiv=False)
        elif k["bild"]:
            gesehen.add(k["bild"])


def _gewichte(block: dict[str, Any]) -> None:
    """Ob die erste Karte zwei Spalten breit und zwei Reihen hoch wird.

    Nicht mit einem zu schmalen Bild und nicht neben genau einer weiteren Karte:
    Dann bliebe im Raster eine Lücke.
    """
    erste, weitere = block["lead"], len(block["weitere"])
    passt = not erste["bild"] or (erste["bild_w"] or 0) >= GROSSE_KARTE_AB_BREITE
    block["lead_gross"] = passt and weitere != 1
    block["lead_hoch"] = passt and weitere >= HOHE_KARTE_AB_WEITEREN


def _marktlage(bloecke: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Womit gerade geworben wird, nach Zahl der Marken, dann der Aktionen."""
    marken: defaultdict[str, list[str]] = defaultdict(list)
    for block in bloecke:
        for k in block["karten"]:
            if k["mechanic"] not in OHNE_ART:
                marken[k["mechanic"]].append(block["name"])
    rangliste = sorted(marken.items(), key=lambda m: (-len(set(m[1])), -len(m[1])))
    return [{"label": art, "marken": len(set(namen))} for art, namen in rangliste]


def _frist_datum(text: str, stand: date) -> date | None:
    """Liest ``2026-08-31``, ``31.08.2026``, ``31.08.`` und ``6. August 2026``."""
    if m := _ISO.search(text):
        return _datum(m[1], m[2], m[3])
    if m := _PUNKTE.search(text):
        jahr = m[3] or str(stand.year)
        return _datum(jahr if len(jahr) == 4 else f"20{jahr}", m[2], m[1])
    if (m := _WORT.search(text)) and m[2].lower() in _MONATE:
        monat = _MONATE.index(m[2].lower()) + 1
        return _datum(m[3] or stand.year, monat, m[1])
    return None


def _datum(jahr: str | int, monat: str | int, tag: str | int) -> date | None:
    try:
        return date(int(jahr), int(monat), int(tag))
    except ValueError:
        return None
