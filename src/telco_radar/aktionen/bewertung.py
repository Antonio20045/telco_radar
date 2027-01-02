"""Bewertet Aktionen mit 0 bis 100 Punkten und hebt die stärksten hervor.

Fünf Achsen zu je 0 bis 3 Punkten. Wechselhebel und Vorteil beurteilt die KI, einmal
je Angebotstext und Modell, damit die Zahl nicht von Lauf zu Lauf schwankt. Den Rest
rechnet der Code jeden Tag neu. Jede Stufe ist fest beschrieben und hängt nicht von
den anderen Angeboten ab, sonst wären zwei Wochen nicht vergleichbar.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from itertools import repeat
from typing import Any

from ..analyze.begriffe import MECHANICS
from ..textwerkzeug import extract_json
from .quellen import Marke
from .speicher import AUSGELAUFEN

log = logging.getLogger(__name__)

GEWICHTE = {
    "lever": 0.30,
    "depth": 0.25,
    "reach": 0.20,
    "momentum": 0.15,
    "campaign": 0.10,
}
HIGHLIGHT_AB = 68
HIGHLIGHT_BIS_UNTER = 60
"""Zwischen den Grenzen bleibt es, wie es war, sonst flackert die Hervorhebung."""
ENDET_BALD_TAGE = 14
FASSUNG_DER_ANWEISUNG = 2
"""Erhöhen, wenn sich die Anweisung ändert: Dann wird alles neu beurteilt."""
MIND_ZITAT = 8
GLEICHZEITIG = 4
OHNE_ART = "sonstiges"

_ANWEISUNG = """\
Du bewertest fuer ein internes Vodafone-Wettbewerbsbriefing, wie stark
einzelne laufende Angebote von {brand} (deutscher Mobilfunkmarkt) sind.

Du bewertest GENAU ZWEI Achsen pro Angebot, jede auf einer festen Skala von
0 bis 3. Die Stufen sind absolut definiert - vergleiche die Angebote NICHT
untereinander, sondern jedes einzeln gegen die Beschreibung der Stufen.

ACHSE "lever" - Wechselhebel: Wie direkt greift das Angebot die Huerde an,
die einen Kunden bisher beim jetzigen Anbieter haelt?
  0 = kein Wechselanreiz (reine Bestandskundenoption, Zubehoerrabatt,
      Angebot ohne Tarifbezug)
  1 = guenstigerer Preis oder mehr Leistung im Tarif (klassischer Rabatt,
      mehr Datenvolumen zum gleichen Preis)
  2 = geldwerte Geraetesubvention oder Hardware-Bundle (Smartphone deutlich
      unter Marktpreis in Verbindung mit einem Vertrag)
  3 = zahlt den Wechsel direkt an: Wechselpraemie, Altgeraete-/Ankaufspraemie,
      Cashback bei Neuabschluss, Abloesung der Restlaufzeit beim alten
      Anbieter, Empfehlungs-/"Freunde werben"-Praemie, Testphase oder
      Kuendbarkeit ohne Mindestlaufzeit

ZWEIFELSFAELLE fuer "lever", verbindlich entschieden:
  - Ein entfallender einmaliger Bereitstellungs-, Anschluss- oder
    Versandpreis ist fuer sich genommen Stufe 1, NICHT Stufe 3. Fast jedes
    Neukundenangebot richtet sich an Wechsler; erst ein zusaetzlicher,
    eigenstaendiger Wechselanreiz hebt es auf Stufe 3.
  - Eine Empfehlungspraemie ("Freunde werben") ist Stufe 3, auch wenn der
    Werber Bestandskunde ist - bezahlt wird das Gewinnen eines NEUEN Kunden.
  - Eine Anzahlung von 1 Euro auf ein Geraet ist Stufe 2 (Geraetesubvention),
    nicht Stufe 3 - erst ein zusaetzlicher Ankaufs-/Eintauschbonus macht 3
    daraus.

ZWEIFELSFALL fuer "depth", verbindlich entschieden:
  - Nennt ein Geraete- oder Tarifangebot nur einen Monatspreis ("ab 27,99
    Euro im Monat"), ohne Streichpreis, Ersparnis oder Vergleichswert, ist
    das Stufe 1. Ohne Referenzwert laesst sich der Vorteil nicht beziffern -
    aber ein beworbener Aktionspreis ist auch nicht nichts. Nicht 0, nicht 2.

ACHSE "depth" - Angebotstiefe: Wie gross ist der bezifferbare wirtschaftliche
Vorteil fuer den Kunden, gemessen an dem, was im Text steht?
  0 = kein bezifferbarer Vorteil erkennbar, reine Werbeaussage
  1 = kleiner Vorteil (Groessenordnung bis etwa 50 Euro Gegenwert oder unter
      etwa 10 Prozent Preisvorteil)
  2 = spuerbarer Vorteil (Groessenordnung etwa 50 bis 200 Euro oder etwa 10
      bis 30 Prozent)
  3 = sehr grosser Vorteil (ueber etwa 200 Euro Gegenwert oder ueber etwa 30
      Prozent, z. B. mehrere hundert Euro Preisvorteil, unbegrenztes
      Datenvolumen ueber die gesamte Laufzeit, Verdopplung der Leistung)

Zusaetzlich ordnest du jedem Angebot GENAU EINE Mechanik zu:
{mechanics}

Vorgehen pro Angebot, in dieser Reihenfolge:
1. "evidence": zitiere WOERTLICH die kuerzeste Stelle aus dem gelieferten
   Angebotstext, die deine Bewertung stuetzt. Kein Text erfunden, keine
   Umformulierung. Findest du keine belegende Stelle, gib "" zurueck.
2. "reason": ein einziger, knapper deutscher Satz fuer einen Manager ohne
   technischen Hintergrund - WARUM ist dieses Angebot beachtenswert (oder
   eben nicht)? Keine Handlungsempfehlung fuer Vodafone, keine Formulierung
   wie "Vodafone sollte" oder "Vodafone koennte". Reine Einordnung.
   Schreibe korrektes Deutsch MIT Umlauten und Eszett (ae/oe/ue/ss nur, wenn
   es wirklich so geschrieben wird) - der Satz steht so auf der Website.
3. "lever", "depth": die Zahlen 0-3.
4. "mechanic": einer der oben genannten Schluessel.

Bewerte nur auf Basis des gelieferten Textes. Erfinde nichts. Bist du
unsicher, waehle die NIEDRIGERE Stufe.

Antworte AUSSCHLIESSLICH mit einem JSON-Array, ein Objekt je geliefertem
Angebot, in derselben Reihenfolge und mit dem mitgelieferten Feld "id":
[{{"id": "...", "evidence": "...", "reason": "...", "lever": 0, "depth": 0,
"mechanic": "..."}}]
"""


def bewerte(
    eintraege: Iterable[dict[str, Any]],
    marken: list[Marke],
    heute: date,
    ki: tuple[Callable[[str, str], str], str] | None,
) -> None:
    """Schreibt Punkte und Hervorhebung in die Einträge.

    ``ki`` ist die Frage an die KI und der Name ihres Modells.
    """
    nach_name = {m.name: m for m in marken}
    laufend = []
    for e in eintraege:
        if e["status"] == AUSGELAUFEN:
            e["highlight"] = False
        elif e["brand"] in nach_name:
            laufend.append(e)
    if ki:
        _beurteile(laufend, *ki)
    marken_je_art: defaultdict[str, set[str]] = defaultdict(set)
    for e in laufend:
        if e.get("judged"):
            e["mechanic"] = e["judged"]["mechanic"]
        if e.get("mechanic"):
            marken_je_art[e["mechanic"]].add(e["brand"])
    for e in laufend:
        urteil = e.get("judged")
        if not urteil:
            e["score"], e["highlight"] = None, False
            continue
        art = urteil["mechanic"]
        andere = len(marken_je_art[art]) - 1 if art != OHNE_ART else 0
        achsen = {
            "lever": urteil["lever"],
            "depth": urteil["depth"],
            "reach": _reichweite(nach_name[e["brand"]]),
            "momentum": _mitziehende(andere),
            "campaign": _befristung(e.get("valid_until"), heute),
        }
        punkte = round(100 * sum(GEWICHTE[a] * achsen[a] for a in GEWICHTE) / 3)
        grenze = HIGHLIGHT_BIS_UNTER if e.get("highlight") else HIGHLIGHT_AB
        e["score_axes"], e["score"] = achsen, punkte
        e["highlight"] = punkte >= grenze


def _beurteile(
    laufend: list[dict[str, Any]], frage: Callable[[str, str], str], modell: str
) -> None:
    """Fragt die KI je Marke einmal nach allen Angeboten ohne gültiges Urteil."""
    offen: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in laufend:
        urteil = e.get("judged") or {}
        gilt_fuer = {k: urteil.get(k) for k in ("basis", "model", "rubric_version")}
        if gilt_fuer != _gilt_fuer(e, modell):
            offen[e["brand"]].append(e)
    with ThreadPoolExecutor(GLEICHZEITIG) as pool:
        antworten = pool.map(_frage_ki, offen, offen.values(), repeat(frage))
        for angebote, urteile in zip(offen.values(), antworten, strict=True):
            for e in angebote:
                if e["id"] in urteile:
                    e["judged"] = urteile[e["id"]] | _gilt_fuer(e, modell)


def _frage_ki(
    marke: str, angebote: list[dict[str, Any]], frage: Callable[[str, str], str]
) -> dict[str, dict[str, Any]]:
    """Urteile je ID. Scheitert die KI, fehlen sie und werden morgen erfragt."""
    arten = "\n".join(f"  {k} = {v}" for k, v in MECHANICS.items())
    auftrag = [
        {"id": e["id"], "titel": e["headline"], "beschreibung": e["description"]}
        for e in angebote
    ]
    try:
        zeilen = extract_json(
            frage(
                _ANWEISUNG.format(brand=marke, mechanics=arten),
                json.dumps(auftrag, ensure_ascii=False),
            )
        )
    except Exception as exc:  # noqa: BLE001 - eine Marke hält die anderen nicht auf
        log.warning("Aktionen von %s nicht beurteilt: %s", marke, str(exc)[:140])
        return {}
    nach_id = {e["id"]: e for e in angebote}
    return {
        str(z["id"]): _urteil(z, nach_id[str(z["id"])])
        for z in (zeilen if isinstance(zeilen, list) else [])
        if isinstance(z, dict) and str(z.get("id")) in nach_id
    }


def _urteil(zeile: dict[str, Any], angebot: dict[str, Any]) -> dict[str, Any]:
    """Ohne wörtlichen Beleg im Angebotstext zählt jede KI-Achse höchstens 1."""
    zitat = _klein(str(zeile.get("evidence") or ""))
    text = _klein(f"{angebot['headline']} {angebot['description']}")
    hoechstens = 3 if len(zitat) >= MIND_ZITAT and zitat in text else 1
    art = str(zeile.get("mechanic") or "").strip().lower()
    return {
        "lever": min(_stufe(zeile.get("lever")), hoechstens),
        "depth": min(_stufe(zeile.get("depth")), hoechstens),
        "mechanic": art if art in MECHANICS else OHNE_ART,
    }


def _gilt_fuer(e: dict[str, Any], modell: str) -> dict[str, Any]:
    """Woran man erkennt, ob ein Urteil noch zum Angebot passt."""
    teile = (e["brand"].lower(), _klein(e["headline"]), _klein(e["description"]))
    return {
        "basis": hashlib.sha1("|".join(teile).encode()).hexdigest()[:16],
        "model": modell,
        "rubric_version": FASSUNG_DER_ANWEISUNG,
    }


def _reichweite(marke: Marke) -> int:
    if marke.reach is not None:
        return marke.reach
    return {1: 3, 2: 2}.get(marke.tier, 1)


def _mitziehende(andere_marken: int) -> int:
    """Wie viele andere Marken gerade mit derselben Art von Vorteil werben."""
    return 3 if andere_marken >= 4 else min(andere_marken, 2)


def _befristung(frist: str | None, heute: date) -> int:
    """0 ohne Frist oder vorbei, 1 ungenau, 2 mit Enddatum, 3 endet bald."""
    if not frist:
        return 0
    ende = _enddatum(frist)
    if ende is None:
        return 1
    tage = (ende - heute).days
    if tage < 0:
        return 0
    return 3 if tage <= ENDET_BALD_TAGE else 2


def _enddatum(frist: str) -> date | None:
    """Liest ``31.08.2026`` und ``2026-08-31``."""
    punkte = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", frist)
    striche = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", frist)
    for zahlen in (punkte and punkte.groups()[::-1], striche and striche.groups()):
        if zahlen:
            try:
                return date(*map(int, zahlen))
            except ValueError:
                continue
    return None


def _stufe(wert: object) -> int:
    try:
        return max(0, min(3, round(float(str(wert)))))
    except (ValueError, OverflowError):
        return 0


def _klein(text: str) -> str:
    return " ".join(text.lower().split())
