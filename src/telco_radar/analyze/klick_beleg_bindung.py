"""Die Klick-Messung als Beleg einer Adapterzeile (Vodafone), nur bei gleichem Preis.

Vodafone misst der Adapter (``vodafone_api``); der Klick-Lauf liest dieselben
Konfigurationen auf der Produktseite und macht ein Bild je Messung, ersetzt aber keine
Zeile (``klick_zusammenfuehrung``: sein Satz nennt Anschlusspreis, Listenpreis und
Phasen nicht, die der Adapter nennt). Ohne Bindung hätte keine Vodafone-Zeile ein Bild.

``binde_belege`` hängt einer Adapterzeile die ``beleg_id`` der Klick-Messung an, wenn
alle drei zusammenpassen:

1. derselbe Schlüssel: Anbieter, Gerät, Speicher, Tarif und Ratenzahl, Zustand neu
   (``klick_messtag.adapterschluessel``; die Farbe zählt nicht, die Preise sind je Farbe
   gleich, jede Farbzeile bekommt dasselbe Bild),
2. dieselben Preise auf den Cent: Zuzahlung, Monatsrate und Tarifpreis,
3. derselbe Preis in jedem Monat, den das Bild belegt: eine Phase des Bilds, die die
   Zeile nicht oder anders hat, trennt (sonst zeigt das Bild einen anderen Gesamtpreis);
   Listenpreis und Anschlusspreis müssen gleich sein, wo beide Seiten sie nennen. Nur
   die offene Folgephase der Zeile (ab Monat 25, Listenpreis, hergeleitet aus der
   Vodafone-Antwort) darf im Bild fehlen: die Seite zeigt nur die Monate, die Vodafone
   nennt. Die Zeile trägt dann ``beleg_ohne_preis_ab`` (erster Monat ohne Bild) und die
   Zuordnungszeile sagt es.

Das Ergebnis ist fail-closed und benannt: ``gebunden`` (Status ``GEBUNDEN``, das Bild
gehört zur Zeile), ``abweichend`` (Preis anders: kein Bild, aber ``beleg_id`` und Status
``ABWEICHEND`` halten fest, dass gemessen wurde und wo es abweicht; die Seite sagt es),
``unvergleichbar`` (ein Preis fehlt auf einer Seite oder die Phasen reichen nicht) und
``mehrdeutig`` (zwei verschiedene Messungen passen zu einer Zeile): in den beiden
letzten Fällen bleibt die Zeile ohne Bindung. Die ``quelle_art`` ändert sich nie: die
Zeile bleibt eine Adaptermessung, das Bild nur ihr Beleg. Reine Funktionen, ohne Netz.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TypeGuard

from ..collect.geraete.klickrohsatz import QUELLE
from .beleg_position import ABWEICHEND, GEBUNDEN
from .klick_messtag import adapterschluessel
from .klick_vollstaendig import CENT

log = logging.getLogger(__name__)

PREISFELDER = ("geraet_zuzahlung", "geraet_monatsrate", "tarif_monatlich")
"""Was Klick und Adapter nennen müssen und auf den Cent gleich sein muss."""
WEITERE_FELDER = ("tarif_listenpreis", "anschlusspreis")
"""Gleich auf den Cent, sobald beide Seiten sie nennen (der Klick meist nicht)."""
BEISPIELE = 8
PHASEN = "tarif_phasen"
OHNE_PREIS_AB = "beleg_ohne_preis_ab"
"""Satzfeld: der erste Monat, dessen Preis nur die Zeile kennt, nicht das Bild."""

Geraet = Callable[[str], tuple[str, int | None]]


@dataclass
class Bindung:
    """Zahlen der Bindung für Bilanz und Protokoll."""

    gebunden: int = 0
    abweichend: int = 0
    unvergleichbar: int = 0
    mehrdeutig: int = 0
    felder: Counter[str] = field(default_factory=Counter)
    beispiele: list[str] = field(default_factory=list)

    def als_daten(self) -> dict:
        """Die Zahlen und Beispiele für die Bilanz des Gerätelaufs."""
        return {
            "gebunden": self.gebunden,
            "abweichend": self.abweichend,
            "unvergleichbar": self.unvergleichbar,
            "mehrdeutig": self.mehrdeutig,
            "felder": dict(self.felder),
            "beispiele": list(self.beispiele),
        }


def _zahl(wert: object) -> TypeGuard[float]:
    return isinstance(wert, int | float) and not isinstance(wert, bool)


def _phasen(satz: dict) -> list[tuple] | None:
    """Die Phasen als (von, bis, betrag); ``None``, bei keiner oder einer unlesbaren."""
    liste = satz.get(PHASEN)
    phasen = [
        (p.get("von_monat"), p.get("bis_monat"), p.get("betrag"))
        for p in (liste if isinstance(liste, list) else [])
        if isinstance(p, dict)
    ]
    ok = phasen and all(
        isinstance(von, int)
        and von >= 1
        and (bis is None or isinstance(bis, int) and bis >= von)
        and _zahl(betrag)
        for von, bis, betrag in phasen
    )
    return phasen if ok else None


def _preis_im_monat(phasen: list[tuple], monat: int) -> float | None:
    for von, bis, betrag in phasen:
        if von <= monat and (bis is None or monat <= bis):
            return betrag
    return None


def _phasenvergleich(adapter: dict, klick: dict) -> tuple[bool, int | None]:
    """Ob die Preise der Monate stimmen, die das Bild belegt, und der erste Monat, den
    nur die Zeile kennt (Modulkopf, 3.). ``(False, None)``: nicht vergleichbar."""
    if not adapter.get(PHASEN) and not klick.get(PHASEN):
        return True, None
    a, k = _phasen(adapter), _phasen(klick)
    if a is None or k is None:
        return False, None
    offen = max((von for von, bis, _ in a if bis is None), default=None)
    ende = 1 + max(
        (x for von, bis, _ in (*a, *k) for x in (von, bis) if x is not None), default=0
    )
    nur_zeile: list[int] = []
    for monat in range(1, ende + 1):
        preis_a, preis_k = _preis_im_monat(a, monat), _preis_im_monat(k, monat)
        if preis_k is None:
            if preis_a is None:
                continue
            if offen is None or monat < offen:
                return False, None
            nur_zeile.append(monat)
        elif preis_a is None or abs(preis_a - preis_k) > CENT:
            return False, None
    return True, min(nur_zeile, default=None)


def _abweichungen(adapter: dict, klick: dict) -> tuple[list[str], bool, int | None]:
    """Die Preisfelder mit Unterschied, ob ein Vergleich fehlt und der erste Monat,
    dessen Preis nur die Zeile kennt."""
    anders: list[str] = []
    luecke = False
    for feld in (*PREISFELDER, *WEITERE_FELDER):
        a, k = adapter.get(feld), klick.get(feld)
        if feld in WEITERE_FELDER and not (_zahl(a) and _zahl(k)):
            continue
        if not _zahl(a) or not _zahl(k):
            luecke = True
        elif abs(a - k) > CENT:
            anders.append(feld)
    gleich, ab = _phasenvergleich(adapter, klick)
    return anders, luecke or not gleich, ab


def binde_belege(
    adapter: Iterable[dict], klick: Iterable[dict], geraet: Geraet
) -> tuple[list[dict], Bindung]:
    """Die Adaptersätze, wo möglich mit der Klick-Messung als Beleg (Modulkopf).

    ``klick`` sind die Klick-Rohsätze des Tages mit ``beleg_id``. Die Eingabe bleibt
    unverändert; geändert wird nur eine Kopie des Satzes, der eine Bindung oder eine
    benannte Abweichung trägt."""
    je_schluessel: dict[tuple, dict[str, dict]] = {}
    for satz in klick:
        beleg = str(satz.get("beleg_id") or "")
        if not beleg or satz.get("quelle_art") != QUELLE:
            continue
        for schluessel in adapterschluessel(satz, _gleich(satz)):
            je_schluessel.setdefault(schluessel, {})[beleg] = satz
    bindung = Bindung()
    ergebnis: list[dict] = []
    for zeile in adapter:
        treffer: dict[str, dict] = {}
        for schluessel in adapterschluessel(zeile, geraet):
            treffer.update(je_schluessel.get(schluessel, {}))
        if zeile.get("quelle_art") or not treffer:
            ergebnis.append(zeile)
            continue
        if len(treffer) > 1:
            bindung.mehrdeutig += 1
            ergebnis.append(zeile)
            continue
        ((beleg, messung),) = treffer.items()
        anders, luecke, ab = _abweichungen(zeile, messung)
        if anders:
            bindung.abweichend += 1
            bindung.felder.update(anders)
            if len(bindung.beispiele) < BEISPIELE:
                teile = ", ".join(f"{f} {messung[f]} statt {zeile[f]}" for f in anders)
                bindung.beispiele.append(
                    f"{zeile.get('sku_id')} {zeile.get('tarif_name')} "
                    f"{zeile.get('laufzeit_monate')} Raten: Klick {teile}"
                )
            ergebnis.append(
                {
                    **zeile,
                    "beleg_id": beleg,
                    "beleg_status": ABWEICHEND,
                    "beleg_zeit": messung.get("beleg_zeit"),
                }
            )
        elif luecke:
            bindung.unvergleichbar += 1
            ergebnis.append(zeile)
        else:
            bindung.gebunden += 1
            gebunden = {
                **zeile,
                "beleg_id": beleg,
                "beleg_status": GEBUNDEN,
                "beleg_zeit": messung.get("beleg_zeit"),
            }
            if ab is not None:
                gebunden[OHNE_PREIS_AB] = ab
            ergebnis.append(gebunden)
    return ergebnis, bindung


def _gleich(satz: dict) -> Geraet:
    """Gerät und Speicher des Klick-Satzes stehen im Satz, nicht in der SKU."""
    geraet = (str(satz.get("device_id") or ""), satz.get("speicher_gb"))
    return lambda sku: geraet


def protokolliere(bindung: dict) -> None:
    """Wie viele Adapterzeilen ihr Bild als Beleg tragen und warum die übrigen nicht
    (``Bindung.als_daten``)."""
    log.info(
        "Klick-Belege an Adaptersätzen: %d gebunden, %d abweichend, %d unvergleichbar,"
        " %d mehrdeutig",
        bindung["gebunden"],
        bindung["abweichend"],
        bindung["unvergleichbar"],
        bindung["mehrdeutig"],
    )
    for beispiel in bindung["beispiele"]:
        log.warning("Klick-Messung weicht vom Adaptersatz ab, kein Beleg: %s", beispiel)
