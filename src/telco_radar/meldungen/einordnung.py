"""Einordnung: Betrifft eine Meldung unser Geschäft, und was heißt sie dafür?

Die Stufe bestimmt, was auf der Startseite oben steht. ``DIREKT`` vergibt nur die
Regel in ``_ist_direkt``, nie die KI. Ab ``UEBERTRAGBAR`` darf eine Meldung einen Satz
„Was das für uns heißt“ tragen; er erscheint erst, wenn die KI ihn an der Quelle
geprüft hat.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml

from ..textwerkzeug import begriffs_muster, extract_json, ungedeckte_zahl
from . import anweisungen
from .ereignisse import Frage

log = logging.getLogger(__name__)

DIREKT, UEBERTRAGBAR, KONTEXT, HINTERGRUND = 3, 2, 1, 0
STUFEN = {
    DIREKT: (
        "Direkt für uns",
        "Deutscher Markt, Endkundengeschäft, Preis, Portfolio, Option oder "
        "Logistik – hier ist eine Entscheidung möglich.",
    ),
    UEBERTRAGBAR: (
        "Übertragbar",
        "Eine Endkundenmechanik aus einem vergleichbaren Markt – lässt sich auf das "
        "eigene Portfolio übertragen.",
    ),
    KONTEXT: (
        "Kontext",
        "Branche, Technik oder Regulierung mit mittelbarer Wirkung.",
    ),
    HINTERGRUND: (
        "Hintergrund",
        "Infrastruktur, Geschäftskunden oder Kapitalmarkt ohne Endkundenbezug.",
    ),
}
"""Name und Erklärung je Stufe, wie sie auf der Transparenzseite stehen."""

STAPEL = 10
WOERTER_MINDESTENS, WOERTER_HOECHSTENS = 4, 28
PUNKTE_HOECHSTENS = 2
QUELLE_ZEICHEN = 600
_OHNE_ENDKUNDEN = {"Finanzen", "M&A"}

_NIE = re.compile(r"(?!)")
_FOLGE = re.compile(
    r"drück|druck|zwing|erfordert?|verlangt|müssen wir|müssten wir|brauchen wir|"
    r"bräuchte|unsere[nrms]?\b|unser\b|eigene[nrms]?\b|vorlage|kontern|nachziehen|"
    r"gleichzieh|antwort|risiko|chance|frage|prüfen|offen ist|untergrenze|"
    r"obergrenze|erwarten|werden fragen|verhandl|marge|abwander|wechsel",
    re.I,
)
_LEERFORMEL = re.compile(
    r"das zeigt|dies zeigt|zeigt,? dass|ein weiterer schritt|unterstreicht|"
    r"verdeutlicht|bestätigt den trend|passt in den trend",
    re.I,
)
_ABSICHT = re.compile(
    r"prüft|prueft|erwägt|erwaegt|plant|will |könnte|koennte|denkt über|"
    r"considering|explores|may |plans to",
    re.I,
)
_ENTSCHIEDEN = re.compile(
    r"startet|führt ein|senkt|erhöht|kostet|ab dem|ab sofort|launches|cuts|raises|"
    r"announced|available from",
    re.I,
)

Meldung = dict[str, Any]
Vorschlag = tuple[Meldung, str]
"""Eine Meldung und der Satz, den die bewertende KI dazu vorschlägt."""


@dataclass(frozen=True)
class Fokus:
    """Was „für uns“ heißt, aus ``config/ctm_fokus.yaml``."""

    heimatmarkt_marken: list[str] = field(default_factory=list)
    nachbarmarkt_marken: list[str] = field(default_factory=list)
    direkte_kategorien: list[str] = field(default_factory=list)
    direkte_stichworte: list[str] = field(default_factory=list)
    vergleichbare_maerkte: list[str] = field(default_factory=list)
    sicherheitsskala: list[dict[str, str]] = field(default_factory=list)

    @cached_property
    def heimat(self) -> re.Pattern[str]:
        """Findet deutsche Marken, aber nicht in Adressen wie www.telekom.de."""
        return begriffs_muster(self.heimatmarkt_marken, kein_punkt_davor=True) or _NIE

    @cached_property
    def nachbarn(self) -> re.Pattern[str]:
        """Findet Marken aus Österreich und der Schweiz."""
        return begriffs_muster(self.nachbarmarkt_marken, kein_punkt_davor=True) or _NIE

    @cached_property
    def stichworte(self) -> re.Pattern[str]:
        """Findet Themen am Wortanfang: „flat“ steckt auch in „Inflation“."""
        anfaenge = "|".join(re.escape(w) for w in self.direkte_stichworte if w)
        return re.compile(rf"(?<!\w)(?:{anfaenge})", re.I) if anfaenge else _NIE

    def betrifft_uns(self, text: str) -> bool:
        """Ob der Text eine deutsche Marke oder ein Thema unseres Portfolios nennt."""
        return bool(self.heimat.search(text) or self.stichworte.search(text))


def lade_fokus(wurzel: Path) -> Fokus:
    """Ohne Datei ist der Fokus leer, dann gilt keine Meldung als direkt für uns."""
    pfad = wurzel / "config/ctm_fokus.yaml"
    if not pfad.exists():
        log.warning("%s fehlt, keine Meldung gilt als direkt für uns", pfad)
        return Fokus()
    angaben = yaml.safe_load(pfad.read_text("utf-8")) or {}
    fokus = Fokus(**{name: angaben.get(name) or [] for name in Fokus.__annotations__})
    fokus.betrifft_uns("")  # unlesbare Angaben fallen hier auf, nicht mitten im Lauf
    return fokus


@dataclass(frozen=True)
class Einordnung:
    """Was die Seite über den Lauf sagt: direkte Meldungen, geprüfte Sätze."""

    direkt: int = 0
    belegt: int = 0
    verworfen: int = 0


def ordne_ein(
    bereiche: dict[str, dict[str, Any]], wurzel: Path, frage: Frage | None
) -> Einordnung:
    """Gibt jeder Meldung ihre Stufe und lässt nur an der Quelle geprüfte Sätze stehen.

    Scheitert das Einordnen oder gibt es keine ``frage``, erscheint kein Satz.
    """
    meldungen = [h for b in bereiche.values() for h in b["highlights"]]
    saetze = [str(h.pop("ctm_satz", None) or "") for h in meldungen]
    try:
        fokus = lade_fokus(wurzel)
        for name, bereich in bereiche.items():
            for h in bereich["highlights"]:
                h.setdefault("region", name)
                h["ctm_bezug"] = _stufe(h, fokus)
    except Exception as exc:  # noqa: BLE001 - der Bericht erscheint trotzdem
        log.error("Meldungen nicht eingeordnet: %s", exc)
        return Einordnung()
    vorschlaege = [
        (h, " ".join(satz.split()))
        for h, satz in zip(meldungen, saetze, strict=True)
        if satz.strip() and h["ctm_bezug"] >= UEBERTRAGBAR
    ]
    offen = []
    for h, satz in vorschlaege:
        if mangel := _mangel(satz, _quelle(h)):
            log.info("Satz verworfen (%s): %s", mangel, satz)
        else:
            offen.append((h, satz))
    belegt = [
        vorschlag
        for start in range(0, len(offen), STAPEL)
        for vorschlag in _belegte(offen[start : start + STAPEL], frage)
    ]
    for h, satz in belegt:
        h["ctm_satz"] = satz
    direkt = sum(h["ctm_bezug"] == DIREKT for h in meldungen)
    return Einordnung(direkt, len(belegt), len(vorschlaege) - len(belegt))


def _stufe(h: Meldung, fokus: Fokus) -> int:
    felder = ("operator", "title", "headline", "summary")
    text = " ".join(str(h.get(feld) or "") for feld in felder)
    kategorie = str(h.get("category") or "").strip()
    fuer_endkunden = kategorie in fokus.direkte_kategorien
    heimat = bool(fokus.heimat.search(text))
    if heimat and (fuer_endkunden or fokus.stichworte.search(text)):
        return DIREKT
    try:
        return max(HINTERGRUND, min(UEBERTRAGBAR, int(h["ctm_bezug"])))
    except (KeyError, TypeError, ValueError):
        pass
    unser_markt = heimat or bool(fokus.nachbarn.search(text))
    if fuer_endkunden:
        vergleichbar = unser_markt or h["region"] in fokus.vergleichbare_maerkte
        return UEBERTRAGBAR if vergleichbar else KONTEXT
    if kategorie in _OHNE_ENDKUNDEN and not unser_markt:
        return HINTERGRUND
    return KONTEXT


def _quelle(h: Meldung) -> str:
    return f"{h.get('title') or ''} {h.get('summary') or ''}"


def _mangel(satz: str, quelle: str) -> str | None:
    """Warum der Satz nicht taugt; was hier durchfällt, sieht die KI nicht mehr."""
    woerter = len(satz.split())
    if not WOERTER_MINDESTENS <= woerter <= WOERTER_HOECHSTENS:
        return f"{woerter} Wörter"
    if satz.count(".") > PUNKTE_HOECHSTENS or satz.startswith(("-", "•")):
        return "kein einzelner Satz"
    if _LEERFORMEL.match(satz) or not _FOLGE.search(satz):
        return "keine Folge für uns"
    if zahl := ungedeckte_zahl(satz, quelle):
        return f"{zahl} steht nicht in der Quelle"
    gewiss = "sehr wahrscheinlich" in satz.lower()
    if gewiss and _ABSICHT.search(quelle) and not _ENTSCHIEDEN.search(quelle):
        return "die Quelle nennt nur eine Absicht"
    return None


def _belegte(stapel: list[Vorschlag], frage: Frage | None) -> list[Vorschlag]:
    """Die Sätze, die laut KI in der Quelle stehen; im Zweifel keiner."""
    if not frage:
        return []
    eingabe = [
        {
            "id": nr,
            "titel": h.get("title") or "",
            "zusammenfassung": (h.get("summary") or "")[:QUELLE_ZEICHEN],
            "satz": satz,
        }
        for nr, (h, satz) in enumerate(stapel)
    ]
    try:
        antwort = frage(anweisungen.BELEG, json.dumps(eingabe, ensure_ascii=False))
        belegt = {
            int(u.get("id", -1)): u.get("belegt") is True
            for u in extract_json(antwort)["urteile"]
        }
    except Exception as exc:  # noqa: BLE001 - ungeprüft erscheint kein Satz
        log.warning("%d Sätze nicht geprüft, sie entfallen: %s", len(stapel), exc)
        return []
    return [v for nr, v in enumerate(stapel) if belegt.get(nr)]
