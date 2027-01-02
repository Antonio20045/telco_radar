"""Die Startseite als Abfolge von Szenen und ihre drei Fenster.

Alles hier ist Darstellung. Die Kapitel entstehen aus dem fertigen
Bericht-HTML, die Fenster aus Titelseite, Geräte- und Promo-Aufbereitung.
Keine Zahl wird hier neu berechnet: eine Zahl im Bericht bekommt nur eine
Hülle, damit die Seite sie hervorheben kann, und die Fenster zeigen Werte,
die ihre Seiten bereits ausweisen.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import re

from .bilder import MIND_BREITE_GROSS
from .geraete_laufzeit import echte24_fehlzeilen
from .geraete_messdatum import stand_vom
from .geraete_preisstand import anzeige as preis_anzeige
from .geraete_stufen import widerspruch_stand

ERSATZBILD = "kapitel-global"
STARTBILD = "kapitel-auf-einen-blick"
KAPITEL_BILD = {
    "auf einen blick": STARTBILD,
    "in zwei minuten": STARTBILD,
    "wochenueberblick": STARTBILD,
    "das wichtigste": "kapitel-das-wichtigste",
    "die wichtigsten signale": "kapitel-meldungen",
    "die wichtigsten meldungen": "kapitel-meldungen",
    "europa": "kapitel-europa",
    "deutschland": "kapitel-deutschland",
    "lateinamerika": "kapitel-lateinamerika",
    "nordamerika": "kapitel-nordamerika",
    "asien": "kapitel-asien",
    "global": ERSATZBILD,
    "technologie, geräte & regulierung": "kapitel-technologie",
    "muster der woche": "kapitel-muster",
    "worauf wir warten": "kapitel-worauf-wir-warten",
}
AFRIKA_BILD = "kapitel-afrika-nahost"
UMBENANNT = {"Die wichtigsten Signale": "Die wichtigsten Meldungen"}
REGIONEN = (
    "europa",
    "lateinamerika",
    "nordamerika",
    "asien",
    "afrika",
    "naher osten",
    "nahost",
    "ozeanien",
    "global",
)

_H2 = re.compile(r'<h2 id="([^"]+)">(.*?)</h2>', re.S)
_TAG = re.compile(r"(<[^>]+>)")
_OHNE_TAGS = re.compile(r"<[^>]+>")
_ZAHL = re.compile(
    r"(?<![\w.,/-])(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d+))?"
    r"((?:\s| )?(?:Prozentpunkte|Prozent|%|Mbit/s|Gbit/s|Gbps|MHz|GHz|GB|TB"
    r"|Mio\.|Millionen|Milliarden|Mrd\.|Euro|€|US-Dollar|Dollar|Punkte))(?![\w])"
)


def bild_fuer(titel: str) -> str:
    """Das feste Kapitelbild zu einer Berichtsüberschrift."""
    schluessel = " ".join(titel.lower().split())
    if schluessel in KAPITEL_BILD:
        return KAPITEL_BILD[schluessel]
    if "afrika" in schluessel or "nahost" in schluessel or "naher osten" in schluessel:
        return AFRIKA_BILD
    if schluessel.startswith("roh-digest"):
        return STARTBILD
    return ERSATZBILD


def ist_region(titel: str) -> bool:
    """Ob eine Überschrift eine Weltregion benennt."""
    klein = titel.lower()
    return any(klein.startswith(r) for r in REGIONEN)


def zahlen_markieren(html: str) -> str:
    """Hüllt Zahlen mit Einheit in eine Markierung, die Seite hebt sie hervor.

    Nur Text zwischen Tags wird angefasst. Der Wert im Attribut ist dieselbe
    Zahl wie im Text, nur maschinenlesbar, damit die Seite sie einmal
    hochzählen kann und danach exakt den Originaltext zeigt.
    """
    teile = _TAG.split(html)
    for i, teil in enumerate(teile):
        if i % 2 == 1 or not teil:
            continue
        teile[i] = _ZAHL.sub(_zahl_huelle, teil)
    return "".join(teile)


def _zahl_huelle(treffer: re.Match) -> str:
    ganz, dezimal, einheit = treffer.group(1), treffer.group(2), treffer.group(3)
    wert = ganz.replace(".", "") + (f".{dezimal}" if dezimal else "")
    stellen = len(dezimal) if dezimal else 0
    zahl = ganz + (f",{dezimal}" if dezimal else "")
    return (
        f'<span class="zahl"><span class="zahl-wert" data-wert="{wert}" '
        f'data-stellen="{stellen}">{zahl}</span>{einheit}</span>'
    )


def kapitel(briefing_html: str) -> list[dict]:
    """Zerlegt den Bericht an seinen h2-Überschriften in Kapitel."""
    if not briefing_html:
        return []
    teile = _H2.split(briefing_html)
    vorlauf = teile[0].strip()
    liste: list[dict] = []
    for i in range(1, len(teile) - 2, 3):
        anker, kopf, koerper = teile[i], teile[i + 1], teile[i + 2]
        titel = html_lib.unescape(_OHNE_TAGS.sub("", kopf)).strip()
        liste.append(
            {
                "art": "text",
                "id": anker,
                "titel": UMBENANNT.get(titel, titel),
                "bild": bild_fuer(titel),
                "region": ist_region(titel),
                "wichtig": titel.lower() == "das wichtigste",
                "html": zahlen_markieren(koerper.strip()),
            }
        )
    if vorlauf and liste:
        liste[0]["html"] = zahlen_markieren(vorlauf) + liste[0]["html"]
    elif vorlauf:
        liste.append(
            {
                "art": "text",
                "id": "bericht",
                "titel": "Der Wochenbericht",
                "bild": STARTBILD,
                "region": False,
                "wichtig": True,
                "html": zahlen_markieren(vorlauf),
            }
        )
    if liste and not any(k["wichtig"] for k in liste):
        liste[0]["wichtig"] = True
    return liste


def szenen(
    kapitel_liste: list[dict],
    *,
    themen: bool,
    deutschland: bool,
    warten: bool,
    zwei_minuten: bool,
) -> list[dict]:
    """Die Reihenfolge der Szenen unter dem ersten Bildschirm.

    In zwei Minuten (falls vorhanden), Auf einen Blick, Themen der Woche, dann
    der Bericht. Deutschland folgt auf Europa, sonst auf die letzte Region.
    Worauf wir warten schließt ab.
    """
    folge: list[dict] = []
    if zwei_minuten:
        folge.append(
            {"art": "zwei", "id": "in-zwei-minuten", "titel": "In zwei Minuten"}
        )
    themen_szene = {
        "art": "themen",
        "id": "themen-der-woche",
        "titel": "Themen der Woche",
    }
    land = {
        "art": "deutschland",
        "id": "deutschland-fokus",
        "titel": "Deutschland",
        "bild": KAPITEL_BILD["deutschland"],
    }
    for k in kapitel_liste:
        folge.append(k)
        if themen and themen_szene not in folge:
            folge.append(themen_szene)
        if deutschland and land not in folge and k["titel"].lower() == "europa":
            folge.append(land)
    if deutschland and land not in folge:
        regionen = [i for i, s in enumerate(folge) if s.get("region")]
        stelle = regionen[-1] + 1 if regionen else len(folge)
        folge.insert(stelle, land)
    if themen and themen_szene not in folge:
        folge.append(themen_szene)
    if warten:
        folge.append(
            {
                "art": "warten",
                "id": "worauf-wir-warten",
                "titel": "Worauf wir warten",
                "bild": KAPITEL_BILD["worauf wir warten"],
            }
        )
    return folge


def fenster(
    ctx: dict,
    geraete: dict | None,
    promo: dict,
) -> dict:
    """Die drei Fenster des ersten Bildschirms: Meldung, Geräte, Promo."""
    return {
        "meldung": _meldungsfenster(
            ctx.get("front") or {}, ctx.get("highlights") or []
        ),
        "geraete": _geraetefenster(geraete),
        "promo": _promofenster(promo),
    }


def _meldungsfenster(front: dict, highlights: list[dict]) -> dict | None:
    aufmacher = (front or {}).get("aufmacher")
    if not aufmacher:
        return None
    return {"h": aufmacher, "anzahl": len(highlights)}


def _geraetefenster(geraete: dict | None) -> dict | None:
    zeitreihe = (geraete or {}).get("zeitreihe") or {}
    block = zeitreihe.get("start_block")
    if not block:
        return None
    daten = zeitreihe.get("daten") or {}
    baender = zeitreihe.get("baender") or {}
    band = block.get("band", "")
    modell = block.get("modell")
    return {
        "modell": (daten.get("titel") or {}).get(modell, modell),
        "band": (baender.get(band) or {}).get("label", band),
        "laufzeit": block.get("laufzeit"),
        "leitzahl_html": block.get("leitzahl_html") or "",
        "antwort_html": block.get("antwort_html") or "",
        "anbieter": block.get("anbieter") or [],
        "stand": (geraete or {}).get("abgerufen_bis") or "",
    }


def _promofenster(promo: dict) -> dict | None:
    karten = promo.get("karten")
    if not karten:
        return None
    beste = max(
        karten,
        key=lambda k: (k["highlight"], k["score"] or 0),
    )
    return {
        "karte": beste,
        "neu": sum(k["neu"] for k in karten),
        "endet_bald": sum(k["endet_bald"] for k in karten),
        "aktiv": promo["active_total"],
        "stand": promo["stand"],
    }


def meldung_id(h: dict) -> str:
    """Ein stabiler Anker je Meldung, aus ihrer Adresse - fuer Links aus Mails."""
    adresse = (h.get("url") or h.get("schlagzeile") or "").encode("utf-8")
    return "m-" + hashlib.sha1(adresse, usedforsecurity=False).hexdigest()[:10]


VORLAGEN_HELFER = {
    "szenen": szenen,
    "meldung_id": meldung_id,
    "MIND_BREITE_GROSS": MIND_BREITE_GROSS,
    "preis_anzeige": preis_anzeige,
    "echte24_fehlzeilen": echte24_fehlzeilen,
    "stand_vom": stand_vom,
    "widerspruch_stand": widerspruch_stand,
}
