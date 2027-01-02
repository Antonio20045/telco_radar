"""o2 Young: dieselbe Konfigurationsschnittstelle, Auswahl „Unter 29 Jahre“.

DER BEFUND VOM 23.11.2026
-------------------------
Die Antwort jeder Produktseite (und jeder ``/e-shop/rest/configuration/<id>``) nennt
unter ``customerSegments.customerSegmentOptions`` drei Kundengruppen, je mit eigener
``selectCall``-Adresse im selben Medientyp: PRIVATKUNDEN („Neukunden“), BESTANDSKUNDEN
(„O2 Kunden“) und STUDENTEN („Unter 29 Jahre“, Hinweis der Seite: „Spezielle Angebote
für alle unter 29 Jahren“). Die Adresse der Gruppe trägt ``studenten-`` vor Gerät
(``hardware=o2shop::studenten-apple-iphone-18-pro-256gb-silber-24xhigh``) und Tarif
(``…-junge-leute``); der Abruf liefert dieselbe Struktur wie der Standard
(``pdp:PageValue``, ``targetGroup: "STUDENTEN"``). Die URL ``zielgruppe=studenten``
setzt die Seite beim Laden auf ``privatkunden`` zurück: die Gruppe kommt nur über die
Adresse der Schnittstelle. Der Link zur Seite zeigt darum immer das Standardangebot
(Beleg: die Auswahl „Unter 29 Jahre“ im Konfigurator).

WAS GELESEN WIRD
----------------
Je Gerät, das ``o2.vertiefe_buendel`` im Standard vertieft hat, die Young-Startantwort
und derselbe Durchlauf (Speicher, Ratenzahl, Tarife; eigene Referenz, eigener Zähler
mit Vorsatz ``young_``). Jeder Satz trägt ``kundengruppe: "young"``; der Tarifname ist
der des Standards, die Bündel-ID bekommt „-young“ (``kundengruppe.id_suffix``).

ZEIT (CLAUDE.md Regel 8)
------------------------
Young läuft NACH allen Standardgeräten, nie davor. Es braucht die Restzeit der Frist des
Anbieters (``weiter.restzeit``) über ``YOUNG_RESERVE_SEKUNDEN`` und liest höchstens
``YOUNG_HOECHSTENS_SEKUNDEN``; die Geräte folgen der Priorität des Standards. Was
ausfällt, steht als ``young_frist`` (Geräte ohne Young) im Zähler und in
``Anbieterbilanz.gedeckelt``. Nicht gelesen ist nicht „nicht mehr im Angebot“: o2
setzt ``angebot_ende.ANGEBOT_VOLLSTAENDIG`` nicht, Young-Zeilen altern nur über
``ALT_AB_TAGEN``.

PREISE NACH DER AKTION
----------------------
Die Antwort nennt für den gewählten Young-Tarif keinen Preis „ab dem X. Monat“. Das
Tracking nennt 39,99 € für Unlimited M, die Seite zeigt 29,99 €; ohne Zeile der Seite
ist es kein Beleg. Steht eine, entstehen zwei Phasen
(``ratenlaufzeit.phasen_aus_preiszeilen``); sonst bleibt die Lücke „Tarifpreis nach
Monat 24 nicht belegt“.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ...kundengruppe import KUNDENGRUPPE_YOUNG
from .o2_folgeseiten import varianten_antworten
from .o2_referenz import belegadresse
from .ratenlaufzeit import phasen_aus_preiszeilen

log = logging.getLogger(__name__)

ZIELGRUPPE = "STUDENTEN"
"""``targetGroupTypeName`` und ``targetGroup`` der Auswahl „Unter 29 Jahre“."""
ANGEBOT_ANFANG = "studenten-"
YOUNG_HOECHSTENS_SEKUNDEN = 600.0
"""Höchste Zeit der Young-Stufe, gemessen ab ihrem Beginn."""
YOUNG_RESERVE_SEKUNDEN = 600.0
"""Restzeit der Frist des Anbieters, die nach der Young-Stufe frei bleibt (die
Anbieter nach o2 brauchen je ``sammelbudget.MINDEST_JE_ANBIETER``)."""

_MODELL_RE = re.compile(r"^[a-z]+-(?P<slug>.+?)-\d+(?:gb|tb)-")


def young_link(pv: dict) -> str:
    """Adresse der Young-Auswahl; leer, wenn die Antwort keine (oder mehrere) nennt."""
    optionen = (pv.get("customerSegments") or {}).get("customerSegmentOptions") or []
    treffer = [
        o
        for o in optionen
        if isinstance(o, dict) and o.get("targetGroupTypeName") == ZIELGRUPPE
    ]
    if len(treffer) != 1:
        return ""
    link = ((treffer[0].get("selectCall") or {}).get("link") or {}).get("uri")
    return str(link or "").strip()


def ist_young(pv: dict) -> bool:
    """Die Antwort gehört zur Gruppe „Unter 29 Jahre“, nie ein Standardsatz."""
    angebot = str((pv.get("hardware") or {}).get("offerName") or "")
    return pv.get("targetGroup") == ZIELGRUPPE and angebot.startswith(ANGEBOT_ANFANG)


def _modell(pv: dict) -> str | None:
    m = _MODELL_RE.match(str((pv.get("hardware") or {}).get("offerName") or ""))
    return m["slug"] if m else None


def beleg_adresse(url: str, raten, angebot: str) -> str:
    """Produktseite von Speicher, Farbe und Ratenzahl ohne ``tarif=``: der Slug der
    Young-Tarife gibt es auf der Seite der Privatkunden nicht."""
    teile = urlsplit(belegadresse(url, "x", raten, angebot))
    frage = [
        (k, v)
        for k, v in parse_qsl(teile.query, keep_blank_values=True)
        if k != "tarif"
    ]
    return urlunsplit(teile._replace(query=urlencode(frage)))


def _als_young(satz: dict, pv: dict, url: str) -> dict:
    """Der Rohsatz als Young-Satz: Kundengruppe, Beleg und Phasen aus der Seite."""
    phasen = satz.get("tarif_phasen") or []
    if not phasen and "herleitung" not in satz:
        phasen = phasen_aus_preiszeilen(
            pv, satz["laufzeit_monate"], satz["tarif_monatlich"]
        )
    return {
        **satz,
        "kundengruppe": KUNDENGRUPPE_YOUNG,
        "url": beleg_adresse(url, satz["laufzeit_monate"], satz["angebot"]),
        "kundengruppe_beleg": (
            f"o2online.de, Auswahl „Unter 29 Jahre“ (Zielgruppe {ZIELGRUPPE}), "
            f"Angebot {satz['angebot']}"
        ),
        "tarif_phasen": phasen,
    }


def vertiefe_young(
    geraete: list,
    weiter: Callable[[], bool],
    z: dict,
    *,
    abruf: Callable,
    folge: Callable,
    referenz: Callable,
    saetze_aus: Callable,
    uhr: Callable[[], float] = time.monotonic,
) -> list[dict]:
    """Die Young-Sätze der Geräte `(Standardsatz, Startadresse, Young-Adresse)`.

    Aus `o2` kommen `abruf(url, zaehler)` (Antwort oder `None`),
    `folge(weiter, zaehler)(seite, art)` (Folgeseiten eines Schalters),
    `referenz(abruf, weiter, zaehler)` (Referenzstand) und
    `saetze_aus(pv, basis, tarife, url, zaehler)`. Zähler landen mit Vorsatz
    `young_` in `z` - auch wenn kein Gerät einen Young-Link trägt
    (`young_zeilen: 0`, `young_frist: 0`): Dann ist belegbar, dass der
    Young-Lauf stattfand und nichts fand, statt dass er nie lief."""
    if not geraete:
        # Kein Gerät mit Young-Link: Der Lauf fand statt und fand nichts -
        # das steht als Zähler, damit es vom Ausfall unterscheidbar ist.
        z["young_zeilen"] = 0
        z["young_frist"] = 0
        return []
    zy: dict = {}
    beginn, rest = uhr(), getattr(weiter, "restzeit", None)

    def darf() -> bool:
        if not weiter() or uhr() - beginn >= YOUNG_HOECHSTENS_SEKUNDEN:
            return False
        frei = rest() if rest else None
        return frei is None or frei > YOUNG_RESERVE_SEKUNDEN

    stand = referenz(lambda u: abruf(u, zy), darf, zy)
    folgen = folge(darf, zy)
    gesehen: set = set()
    out: list[dict] = []
    for nr, (basis, url, link) in enumerate(geraete):
        if not darf():
            zy["frist"] = len(geraete) - nr
            log.warning(
                "o2 Young: Frist - %d von %d Geraeten ohne Young",
                zy["frist"],
                len(geraete),
            )
            break
        start = abruf(link, zy)
        if start is None or not ist_young(start):
            if start is not None:
                zy["andere_gruppe"] = int(zy.get("andere_gruppe", 0)) + 1
            zy.setdefault("ausgaenge", []).append({
                "geraet": basis.get("strukturierter_name") or "",
                "ausgang": "fehler",
                "grund": "Young-Seite nicht lesbar",
            })
            continue
        zy["geraete"] = int(zy.get("geraete", 0)) + 1
        ausgaenge_vor = len(zy.get("ausgaenge") or [])
        antworten = varianten_antworten(
            start, link, lambda seite, art: folgen(seite, art, basis), zy)
        for ausgang in (zy.get("ausgaenge") or [])[ausgaenge_vor:]:
            ausgang.setdefault(
                "geraet", basis.get("strukturierter_name") or "")
        stand.erster_durchlauf(start)
        modell = _modell(start)
        for pv, pv_url in antworten:
            angebot = str((pv.get("hardware") or {}).get("offerName") or "")
            if not ist_young(pv) or angebot in gesehen or _modell(pv) != modell:
                continue
            gesehen.add(angebot)
            stand.ergaenze(pv, url)
            beleg = url if "/e-shop/rest/" in pv_url else pv_url
            out.extend(
                _als_young(s, pv, beleg)
                for s in saetze_aus(pv, basis, stand.tarife, beleg, zy)
            )
    if not darf():
        zy.setdefault("ausgaenge", []).append({
            "ausgang": "fehler", "grund": "Young-Stufe abgebrochen"})
    zy["zeilen"] = len(out)
    # 0 heißt: die Zeitreserve reichte, kein Gerät fiel der Frist zum Opfer.
    zy.setdefault("frist", 0)
    # Die Ausgänge verworfener Young-Kombinationen gehören in dieselbe
    # Liste wie die des Standards (`preise.abgleich` liest `ausgaenge`), mit
    # ihrer Kundengruppe - sonst verschwindet eine Young-Zeile ohne
    # Grund, obwohl der Leser den Grund kannte.
    for ausgang in zy.pop("ausgaenge", []):
        z.setdefault("ausgaenge", []).append(
            {**ausgang, "kundengruppe": "young"})
    z.update({f"young_{k}": v for k, v in zy.items()})
    return out
