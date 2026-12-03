"""Zweite Belegquelle einer Preiszeile: das Bild der Gegenprobe im Browser.

Die Klick-Messung (``geraete_zeilenbelege``) liefert nicht für jede Zeile ein Bild; die
Gegenprobe (``data/state/gegenprobe``) liest dieselben Bündel im Browser und legt ein
Bild dazu. Ein Gegenprobe-Bild ist nur dann der Beleg einer Zeile, wenn es genau ihre
Kombination (Gerät, Speicher, Tarif, Ratenlaufzeit, Anbieter: das Bündel, mit Farbe nur
als Hinweis) und ihre Preise am selben Tag zeigt (Antonio, 23.11.2026):

- das Datum der Gegenprobe ist der ``abgerufen_am`` der Zeile (ein Bild von heute belegt
  nie eine ältere Messung),
- der Status ist bestätigt und die gespeicherten Gesamtkosten der Prüfung sind die der
  Zeile auf den Cent (``gegenprobe.gleich``),
- das Bild zeigt die ganze Konfiguration (``gegenprobe_belege.bild_ganz``, mit Preis)
  und liegt noch in der Ablage (``geraete_belegbild.konfig``).

Dieselbe Farbe ist keine Bedingung (die Seite wählt keine); eine andere Farbe desselben
Angebots gilt nur bei gleichen Einzelposten (Tarif, Rate, Anzahlung, Ratenzahl,
Anschluss, ``POSTEN``), nicht bei bloß gleicher Summe, und mit Hinweis auf die Farbe
des Bilds. Wo kein Bild entsteht, nennt ``urteil``
den Grund in Alltagsworten, damit die Quote ihn je Anbieter auszählen kann (Regel 11).
Rechnet nichts nach; liest nur die Ergebnisse, die ``geraete_preisbeleg`` schon hält.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, timedelta
from urllib.parse import urlsplit

from .. import gegenprobe as gp
from ..gegenprobe_ablage import Liste
from ..gegenprobe_belege import zeigt_die_zeile
from ..gegenprobe_fenster import SPEICHER_MUSTER, Gegenproben
from .geraete_belegbild import konfig, uhrzeit
from .geraete_zeilenbelege import HINWEIS_FARBE, belege_der

HERKUNFT = "Gegenprobe im Browser"

GRUND_MESSUNG_OHNE = "Messung ohne Screenshot"
GRUND_TAG_FEHLT = "Screenshot des Tages fehlt"
GRUND_GESCHEITERT = "Gegenprobe des Tages gescheitert"
GRUND_NICHT_BESTAETIGT = "Gegenprobe bestätigt den Preis nicht"
GRUND_ANDERE_KOMBINATION = "Bild zeigt andere Kombination"
GRUND_BILD_WEG = "Bild nicht mehr abrufbar"
GRUENDE = (
    GRUND_MESSUNG_OHNE,
    GRUND_TAG_FEHLT,
    GRUND_GESCHEITERT,
    GRUND_NICHT_BESTAETIGT,
    GRUND_ANDERE_KOMBINATION,
    GRUND_BILD_WEG,
)
"""Alle Gründe ohne Bild, in der Reihenfolge der Quote. Ein Beleg hat keinen: er zählt
als Zeile mit Bild."""
_RANG = {
    GRUND_BILD_WEG: 5,
    GRUND_ANDERE_KOMBINATION: 4,
    GRUND_NICHT_BESTAETIGT: 3,
    GRUND_GESCHEITERT: 2,
}
"""Bei mehreren Gegenproben desselben Tages gilt der Grund, der dem Bild am nächsten
kommt (höher = näher)."""

Urteil = tuple["dict | None", str]

POSTEN = (
    ("monatlich", "tarif_monatlich"),
    ("rate", "geraet_monatsrate"),
    ("zuzahlung", "geraet_zuzahlung"),
    ("anschlusspreis", "anschlusspreis"),
    ("buendel_monatlich", "buendel_monatlich"),
)
"""Posten der Preiszeile (Karte) und der Gegenprobe (``Ergebnis.gespeichert``), die bei
einer anderen Farbe übereinstimmen müssen. Die Ratenzahl steht daneben
(``_gleiche_posten``)."""


def _host(url: str) -> str:
    return urlsplit(url or "").netloc.removeprefix("www.")


def farbe(buendel_id: str) -> str:
    """Die Farbe im Bündel-Schlüssel (Teil der SKU hinter dem Speicher), lesbar; leer
    ohne Farbe (``ohne farbe``)."""
    teile = buendel_id.split("--")
    treffer = SPEICHER_MUSTER.match(teile[2]) if len(teile) == 5 else None
    rest = teile[2][len(treffer.group(1)) :].strip("-") if treffer else ""
    name = rest.replace("-", " ")
    return "" if name == "ohne farbe" else name


def _gleich(a: float | None, b: float | None) -> bool:
    return (
        a is None and b is None or (a is not None and b is not None and gp.gleich(a, b))
    )


def _gleiche_posten(e: gp.Ergebnis, karte: dict) -> bool:
    """Zeigt das Bild der anderen Farbe die Einzelposten der Zeile? Jeder Posten der
    Gegenprobe muss der der Karte sein (fehlt er an der Karte, ist es nicht prüfbar:
    kein Beleg), dazu die Ratenzahl."""
    if any(
        feld not in karte or not _gleich(karte[feld], e.gespeichert.get(gp_feld))
        for feld, gp_feld in POSTEN
    ):
        return False
    raten = karte.get("raten_laufzeit", karte.get("laufzeit"))
    return raten is not None and raten == e.laufzeit_monate


def farbhinweis(e: gp.Ergebnis, karte: dict) -> str:
    """Der Hinweis zu einem Bild einer anderen Farbe desselben Angebots."""
    if e.buendel_id == karte.get("buendel_id"):
        return ""
    name = farbe(e.buendel_id)
    return f"Bild zeigt Farbe {name}, gleicher Preis" if name else HINWEIS_FARBE


def _gleicher_preis(e: gp.Ergebnis, gesamt: float | None) -> bool:
    """Prüfte die Gegenprobe genau den Preis der Zeile (auf den Cent)?"""
    return (
        e.gesamt_gespeichert is not None
        and gesamt is not None
        and gp.gleich(e.gesamt_gespeichert, gesamt)
    )


class Gegenbelege:
    """Das Bild der Gegenprobe je Preiszeile (``bild``), sonst der Grund (``grund``)."""

    def __init__(
        self,
        proben: Gegenproben | None = None,
        liste: Liste | None = None,
        stand: Callable[[], str] = lambda: "",
        historie: Callable[[str], Mapping[str, float | None]] | None = None,
    ) -> None:
        self.proben = proben or Gegenproben()
        self.liste = liste
        self.stand = stand
        """Messtag des Bestands (Bezug der Aufbewahrung des Bilds)."""
        self.historie = historie
        """``Bündel-ID -> {Tag: Gesamtkosten}`` aus ``geraete_tco_historie``."""

    def bild(self, karte: dict) -> dict | None:
        """Der Beleg der Zeile (``datum``, ``uhrzeit``, ``url``, ``ausschnitt``,
        ``zeigt``, ``quelle_url``, ``hinweis``, ``herkunft``) oder ``None``."""
        return self.urteil(karte)[0]

    def grund(self, karte: dict) -> str:
        """Warum die Zeile kein Gegenprobe-Bild hat (``GRUENDE``); leer mit Bild."""
        return self.urteil(karte)[1]

    def urteil(self, karte: dict) -> Urteil:
        """(Beleg, Grund) einer Zeile; genau eines von beiden ist leer."""
        bid = str(karte.get("buendel_id") or "")
        tag = str(karte.get("abgerufen_am") or "")
        gesamt = karte.get("gesamt")
        schlecht = ""
        for e in self.proben.des_angebots(bid):
            if e.datum != tag:
                continue
            eigen = e.buendel_id == bid
            gleich = _gleicher_preis(e, gesamt)
            if not eigen and not (gleich and _gleiche_posten(e, karte)):
                continue
            beleg, grund = self._pruefe(e, karte, gleich)
            if beleg is not None:
                return beleg, ""
            if _RANG.get(grund, 0) > _RANG.get(schlecht, 0):
                schlecht = grund
        if schlecht:
            return None, schlecht
        return None, GRUND_TAG_FEHLT if karte.get("beleg_id") else GRUND_MESSUNG_OHNE

    def frueher(self, karte: dict) -> dict | None:
        """Ein Beleg von einem früheren Tag für genau diesen Preis, der seither
        unverändert steht (``geraete_tco_historie`` nennt für jeden Tag von der
        Gegenprobe bis zum Messtag dieselben Gesamtkosten): dieselben Bedingungen wie
        ``urteil``, nur ein früherer Tag. Er zählt nicht in die Quote (Regel „gleicher
        Tag“), die Zeile nennt ihn ehrlich (Antonio, 24.11.2026)."""
        bid = str(karte.get("buendel_id") or "")
        tag = str(karte.get("abgerufen_am") or "")
        gesamt = karte.get("gesamt")
        if not tag or gesamt is None or self.historie is None:
            return None
        for e in self.proben.des_angebots(bid):
            if e.datum >= tag:
                continue
            eigen = e.buendel_id == bid
            gleich = _gleicher_preis(e, gesamt)
            if not eigen and not (gleich and _gleiche_posten(e, karte)):
                continue
            beleg, _ = self._pruefe(e, karte, gleich)
            if beleg is not None and self._seither_gleich(e.datum, tag, bid, gesamt):
                return beleg
        return None

    def _seither_gleich(self, von: str, bis: str, bid: str, gesamt: float) -> bool:
        """Steht der Preis an jedem Tag von ``von`` bis ``bis`` in der Historie, und
        gleich? Ein Tag ohne Eintrag ist keine Gleichheit."""
        werte = self.historie(bid) if self.historie else {}
        tag, ende = date.fromisoformat(von), date.fromisoformat(bis)
        while tag <= ende:
            wert = werte.get(tag.isoformat())
            if wert is None or not gp.gleich(wert, gesamt):
                return False
            tag += timedelta(days=1)
        return True

    def _pruefe(self, e: gp.Ergebnis, karte: dict, preis_gleich: bool) -> Urteil:
        if e.status in (gp.NICHT_PRUEFBAR, gp.NICHT_GEGENGEPRUEFT):
            return None, GRUND_GESCHEITERT
        if e.status != gp.BESTAETIGT or not preis_gleich:
            return None, GRUND_NICHT_BESTAETIGT
        bild, _ = konfig(e, self.liste, self.stand())
        if bild is None:
            return None, GRUND_BILD_WEG if e.bild else GRUND_TAG_FEHLT
        zeigt = e.bild_zeigt or []
        if not zeigt_die_zeile(e) or "Preis" not in zeigt:
            return None, GRUND_ANDERE_KOMBINATION
        seite = e.seite or str(karte.get("quelle_url") or "")
        return {
            "datum": e.datum,
            "uhrzeit": uhrzeit(e.geprueft_um),
            "gross": False,
            "url": bild["url"],
            "ausschnitt": bild["ausschnitt"],
            "bildfolge": [],
            "hinweis": farbhinweis(e, karte),
            "herkunft": HERKUNFT,
            "zeigt": bild["zeigt"],
            "vollstaendig": True,
            "quelle_url": seite,
            "quelle": _host(seite),
        }, ""


def zusammen(
    klick: Callable[[dict], dict | None], gegenprobe: Gegenbelege
) -> Callable[[dict], list[dict]]:
    """Die Belege einer Zeile: Klick-Messung und Gegenprobe, wenn beide da sind, der
    vollständige zuerst (``geraete_zeilenbelege.belege_der``)."""
    return lambda karte: belege_der(
        [b for b in (klick(karte), gegenprobe.bild(karte)) if b]
    )
