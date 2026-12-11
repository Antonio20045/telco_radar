"""Vodafone: nur Tarife, die die Produktseite auch zur Auswahl stellt.

BEFUND 21.11.2026 (Beleg `docs/belege/vodafone-tarife-ml-2111/`)
-----------------------------------------------------------------
Die Tarifschnittstelle `glados/v2/tariff/v2/hardware` nennt je Geraet Mobil XS,
S, M, L und XL. Die Produktseite zeigt nur XS, S und XL - bei zehn Geraeten aller
Preisklassen, mit „Unter 28“, mit Kombi-Vorteil und mit `?tariffId=269` in der
Adresse. Die Seite fragt dieselbe Schnittstelle selbst nur mit
`virtualItemId=267,268,271` ab. Die Liste baut ihr Skriptbuendel
(`/simplicity/device-details/device-details.bundle.js`, `getTariffWithHardware`)
aus `sailsPageOptions.householdPortfolio.subscriptions[kanal]` abzueglich
`additionalPageOptions.bntPromoHiddenSubscriptions[kanal]`; der zweite Block
steht im HTML jeder Produktseite und nennt fuer `consumer` 269 (Mobil M) und 270
(Mobil L). Dieselbe Ausblendung tragen die Tarifuebersicht
`alle-tarife-mit-vertrag.html` und die SIM-only-Seite.

Die Schnittstelle selbst traegt dafuer KEIN Merkmal: Mobil M und L haben dieselben
Felder wie XS, S und XL (`salesChannel` Online.Consumer, keine Gueltigkeit, kein
Status; `cheapest` ist bei XL ebenfalls false). Deshalb liest `loese_tarifnamen`
je Geraet die Produktseite und laesst Angebote eines dort ausgeblendeten Tarifs
weg - erkannt an der `virtualItemId`, nie am Namen. Ihre Bestandszeilen werden
nicht mehr aufgefrischt; hat der Lauf das Geraet
vollstaendig gelesen, tragen sie `angebot_ende.FELD` und heissen auf der Seite
„nicht mehr im Angebot“, sonst altern sie in der Ansicht
(`report.geraete_tco_karten.ist_frisch`). Endet die Ausblendung (der Name
`bntPromo…` spricht fuer eine befristete Aktion), kommen sie im naechsten Lauf
zurueck.

ZWEI SEITEN JE LAUF, NICHT JE GERAET
------------------------------------
Die Ausblendung stand am 21.11.2026 auf allen elf geprueften Produktseiten, der
Tarifuebersicht `alle-tarife-mit-vertrag.html` (dort als `tariffIds`) und der
SIM-only-Seite gleich. Gelesen wird sie deshalb EINMAL je Lauf, von der
Tarifuebersicht (`UEBERSICHT`); scheitert die, von der ersten Produktseite. Dazu
liest der Lauf die erste Produktseite fuer die Young-Tarife (`householdPortfolio.
subscriptions.young` abzueglich `bntPromoHiddenSubscriptions.young`, am 23.11.2026
138, 139 und 142) und fuer die Meldungstexte zu 36 Raten (`vodafone_raten`); die
Tarifuebersicht kennt den Young-Kanal nicht. Jeder Abruf kostet Zeit, die spaeter
im Job der Tarifwelt fehlt, darum gibt es nie mehr als diese zwei.

YOUNG IST GELESEN ODER UNBEKANNT
--------------------------------
Ist die Young-Liste nicht lesbar (`Lesung.young_sichtbar` None), werden keine
Young-Angebote geholt - und KEIN Geraet gilt als vollstaendig gelesen
(`vermerke`): bestehende Young-Zeilen duerfen nicht als „nicht mehr im Angebot“
enden, nur weil sie heute nicht gelesen wurden. Dasselbe gilt fuer ein Geraet, dessen
Young-Abruf scheitert.

NICHT GELESEN IST NICHT „NICHTS AUSGEBLENDET“
---------------------------------------------
Ist keine der beiden Seiten lesbar, ist unbekannt, was die Seiten HEUTE zeigen. Ein
Ausfall von www.vodafone.de macht eine zuletzt belegte Sperre aber nicht ungueltig:
es gelten die zuletzt belegte Ausblendung (`ZULETZT_AUSGEBLENDET`, Mobil M und L)
und die zuletzt belegte Regel zu 36 Raten (`vodafone_raten`), sonst wuerden in einer
Nacht mit Ausfall Angebote, die niemand buchen kann, wieder Referenz und Δ stellen.
Nie still: Warnung „Sichtbarkeit unbekannt“, jeder so gebildete Rohsatz traegt
`UNGEPRUEFT` und `REGEL_UNBELEGT` (gespeichert am Buendel, `vodafone_angebot`), das
Laufergebnis nennt die Anbieter unter `sichtbarkeit_nicht_geprueft` (`nicht_geprueft`)
und `regel_36_raten_nicht_belegt`; die Seite zeigt „Sichtbarkeit heute nicht geprueft“.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from ...angebot_ende import ANGEBOT_VOLLSTAENDIG
from ...tco_model import laufzeit_in_monaten
from ...vodafone_angebot import REGEL_UNBELEGT, UNGEPRUEFT
from . import vodafone_raten as raten
from .basis import GeraeteAbrufFehler

log = logging.getLogger("telco_radar.collect.geraete.vodafone")

TARIF_ID = "tarif_virtual_item_id"

KANAL_DER_SEITE = "consumer"

UEBERSICHT_SCHLUESSEL = "tariffIds"

UEBERSICHT = (
    "https://www.vodafone.de/privat/handys-tablets-tarife/alle-tarife-mit-vertrag.html"
)

ZULETZT_AUSGEBLENDET = frozenset({"269", "270"})
"""Mobil M und L: zuletzt belegte Ausblendung fuer Neuvertraege (21. und 23.11.2026)."""

SALES_CHANNEL_YOUNG = "Online.Young"
"""`salesChannel` der Tarifschnittstelle fuer die Young-Tarife."""

SEITENOPTIONEN = "sailsPageOptions"

_AUSBLENDUNG_RE = re.compile(
    r"""["']?bntPromoHiddenSubscriptions["']?\s*:\s*\{(?P<koerper>[^{}]*)\}"""
)

_ID_RE = re.compile(r"""["'](\d+)["']""")


def ausgeblendete_tarife(html: str, kanal: str = KANAL_DER_SEITE) -> frozenset | None:
    """Tarif-IDs (`virtualItemId`), die die Produktseite fuer Neuvertraege NICHT
    zur Auswahl stellt - None, wenn die Seite nicht verstanden wurde.

    `kanal` ist der Schluessel der Produktseite zu `salesChannel=Online.Consumer`;
    die Tarifuebersicht hat nur einen Kanal und schreibt `tariffIds`. Eine Seite
    mit `sailsPageOptions`, aber ohne Ausblende-Block, blendet nichts aus (leere
    Menge); eine Seite ohne `sailsPageOptions` ist keine verstandene Seite.
    """
    if SEITENOPTIONEN not in (html or ""):
        return None
    for block in _AUSBLENDUNG_RE.finditer(html):
        for schluessel in (kanal, UEBERSICHT_SCHLUESSEL):
            liste = re.search(
                rf"(?:^|[\s,{{'\"]){re.escape(schluessel)}['\"]?\s*:\s*\[([^\]]*)\]",
                block.group("koerper"),
            )
            if liste:
                return frozenset(_ID_RE.findall(liste.group(1)))
    return frozenset()


def _hole_seite(hole: Callable, url: str) -> str | None:
    """Den Text der Seite oder None - bei jedem Scheitern MIT Protokoll.

    Eine Seite, die mit HTTP 200, aber ohne `sailsPageOptions` kommt, ist keine
    verstandene Seite: sie wird EINMAL neu angefordert. Die Antwort ist
    flüchtig unvollständig (gemessen 08.12.2026: in zwei Läufen kamen
    Übersicht und Produktseiten so zurück, und jedes betroffene Gerät verlor
    seine Young-Zeilen, weil `lesung_des_laufs` dann kein Young liest - die
    Seite selbst antwortet Minuten später wieder vollständig). Kein zweiter
    Versuch danach; eine HTTP-Ablehnung (403 und andere, `GeraeteAbrufFehler`)
    wird nicht wiederholt - das ist kein Umgehen, nur ein neuer Abruf derselben
    öffentlichen Seite.
    """
    for versuch in (1, 2):
        try:
            status, text = hole(url, kopfzeilen={"Accept": "text/html"})
        except GeraeteAbrufFehler as exc:
            log.warning("Vodafone-Produktseite %s: Abruf gescheitert (%s)", url, exc)
            return None
        except OSError as exc:
            log.warning("Vodafone-Produktseite %s: Abruf gescheitert (%s)", url, exc)
            if versuch == 1:
                continue
            return None
        if not (200 <= int(status) < 300):
            log.warning("Vodafone-Produktseite %s: HTTP %s", url, status)
            return None
        if SEITENOPTIONEN in (text or ""):
            return text
        if versuch == 1:
            log.warning(
                "Vodafone-Produktseite %s: ohne %s - einmal neu angefordert",
                url,
                SEITENOPTIONEN,
            )
    return None


_HAUSHALT_RE = re.compile(
    r"householdPortfolio\s*:\s*\{.*?subscriptions\s*:\s*\{(?P<koerper>[^{}]*)\}",
    re.S,
)


def tarife_im_kanal(html: str, kanal: str) -> frozenset | None:
    """Die Tarif-IDs, die die Seite im Kanal fuehrt (`householdPortfolio.
    subscriptions[kanal]`) - None, wenn die Liste nicht gelesen wurde."""
    treffer = _HAUSHALT_RE.search(html or "")
    if treffer is None:
        return None
    liste = re.search(
        rf"(?:^|[\s,{{'\"]){re.escape(kanal)}['\"]?\s*:\s*\[([^\]]*)\]",
        treffer.group("koerper"),
    )
    return frozenset(_ID_RE.findall(liste.group(1))) if liste else None


def junge_tarife(html: str) -> frozenset | None:
    """Die Young-Tarife, die die Produktseite zur Auswahl stellt: die Liste des
    Kanals abzueglich der dort ausgeblendeten. None, wenn nicht gelesen."""
    fuehrt = tarife_im_kanal(html, raten.KANAL_YOUNG)
    versteckt = ausgeblendete_tarife(html, raten.KANAL_YOUNG)
    if fuehrt is None or versteckt is None:
        return None
    return fuehrt - versteckt


@dataclass(frozen=True)
class Lesung:
    """Was die gelesenen Seiten dieses Laufs sagen."""

    ausgeblendet: frozenset | None
    """Ausgeblendete Tarife des Kanals consumer; None heisst „nicht geprueft“."""
    young_sichtbar: frozenset | None
    """Young-Tarife der Produktseite; None heisst „nicht gelesen“."""
    keine_36: frozenset = frozenset()
    """Tarif-IDs ohne 36 Raten (`vodafone_raten.keine_36_raten`)."""
    regel_belegt: bool = True
    """Stand der Meldungstext zu 36 Raten fuer jeden Kanal auf einer Seite?"""


def lesung_des_laufs(hole: Callable, geraeteseiten: list) -> Lesung:
    """Die Seiten dieses Laufs lesen: Tarifuebersicht und erste Produktseite,
    hoechstens zwei Abrufe. Versteht keine der Seiten (weder `sailsPageOptions`
    noch ein Meldungstext), gelten die zuletzt belegten Sperren (siehe Modulkopf),
    ohne Young-Tarife."""
    erste = next((a for a in geraeteseiten if a), None)
    uebersicht = _hole_seite(hole, UEBERSICHT)
    produktseite = _hole_seite(hole, erste) if erste else None
    ausgeblendet = None
    for adresse, text in ((UEBERSICHT, uebersicht), (erste, produktseite)):
        if text is None:
            continue
        ausgeblendet = ausgeblendete_tarife(text)
        if ausgeblendet is None:
            log.warning(
                "Vodafone-Produktseite %s: ohne %s - Tarifauswahl nicht lesbar",
                adresse,
                SEITENOPTIONEN,
            )
        else:
            break
    if ausgeblendet is None:
        log.warning(
            "Vodafone: weder Tarifuebersicht noch Produktseite lesbar - Sichtbarkeit "
            "unbekannt, es gilt die zuletzt belegte Ausblendung"
        )
    young = junge_tarife(produktseite) if produktseite is not None else None
    if young is None:
        log.warning(
            "Vodafone: Young-Tarife der Produktseite nicht lesbar - keine "
            "Young-Angebote in diesem Lauf, kein Geraet gilt als vollstaendig gelesen"
        )
    gelesen = raten.vereint(raten.hinweise(uebersicht), raten.hinweise(produktseite))
    keine_36, belegt = raten.keine_36_raten(gelesen)
    if not belegt:
        log.warning(
            "Vodafone: Meldungstext zu 36 Raten nicht auf der Seite (gelesen: %s) - "
            "es gilt die zuletzt belegte Regel %s ohne 36 Raten; endet die Regel, "
            "muss `vodafone_raten.KEINE_36_RATEN_GROESSEN` fallen",
            {k: sorted(v) for k, v in gelesen.items()} or "nichts",
            "/".join(raten.KEINE_36_RATEN_GROESSEN),
        )
    return Lesung(ausgeblendet, young, keine_36, belegt)


def vermerke(saetze: list, antworten, hwid: str, lesung: Lesung) -> list:
    """Die Rohsaetze der Tarifantwort eines Geraets (`hwid`); bei ungeprueftem Lauf
    mit `UNGEPRUEFT`, bei fehlendem Meldungstext zu 36 Raten mit `REGEL_UNBELEGT`.
    `ANGEBOT_VOLLSTAENDIG` (`angebot_ende`) tragen sie nur, wenn JEDE sichtbare
    Komposition (consumer und Young, `antworten`) einen Satz ergab, die
    Young-Angebote des Geraets gelesen wurden UND die Seite dieses Laufs gelesen wurde
    (`Lesung.ausgeblendet`, `Lesung.young_sichtbar` nicht None: ohne sie ist die
    Sichtbarkeit unbekannt, „nicht gelesen“ ist nicht „nicht im Angebot“); eine
    verworfene (unlesbar, doppelt)
    oder ein gescheiterter Young-Abruf macht das Geraet zu „nicht vollstaendig
    gelesen“ - nicht gelesen ist nicht „nicht mehr im Angebot“."""
    angeboten = antworten.vollstaendig[hwid] + antworten.junge.get(hwid, [])
    young_gelesen = hwid in antworten.young_gelesen
    zusatz = {}
    if lesung.ausgeblendet is None:
        zusatz[UNGEPRUEFT] = True
    if not lesung.regel_belegt:
        zusatz[REGEL_UNBELEGT] = True
    if len(saetze) != len(angeboten):
        log.warning(
            "Vodafone: %d von %d Angeboten nicht lesbar - Geraet nicht vollstaendig "
            "gelesen, keine Zeile gilt als beendet",
            len(angeboten) - len(saetze),
            len(angeboten),
        )
    elif not young_gelesen:
        log.warning(
            "Vodafone: Young-Angebote des Geraets nicht gelesen - Geraet nicht "
            "vollstaendig gelesen, keine Zeile gilt als beendet"
        )
    elif lesung.ausgeblendet is None or lesung.young_sichtbar is None:
        log.warning(
            "Vodafone: Produktseite nicht gelesen (Sichtbarkeit unbekannt) - "
            "Geraet nicht vollstaendig gelesen, keine Zeile gilt als beendet"
        )
    else:
        zusatz[ANGEBOT_VOLLSTAENDIG] = True
    return [{**s, **zusatz} for s in saetze]


def nicht_geprueft(rohbuendel: list) -> list[str]:
    """Anbieter, deren Tarifauswahl in diesem Lauf nicht geprueft wurde."""
    return _anbieter_mit(rohbuendel, UNGEPRUEFT)


def regel_nicht_belegt(rohbuendel: list) -> list[str]:
    """Anbieter, bei denen der Meldungstext zu 36 Raten nicht auf der Seite stand."""
    return _anbieter_mit(rohbuendel, REGEL_UNBELEGT)


def _anbieter_mit(rohbuendel: list, kennzeichen: str) -> list[str]:
    return sorted(
        {str(b.get("anbieter") or "") for b in rohbuendel if b.get(kennzeichen)}
    )


def sichtbare_angebote(
    angebote: list,
    ausgeblendet: frozenset | None,
    keine_36: frozenset = frozenset(),
) -> tuple[list, set[str]]:
    """(Tarifname, Komposition)-Paare ohne die ausgeblendeten Tarife und ohne die
    Angebote, die die Seite nicht verkauft (`vodafone_raten`: XS und S mit 36
    Raten), dazu die `offerCoreHash` der weggelassenen (fuer den Hash-Rueckfall der
    Vorschau)."""
    sichtbar: list = []
    verborgen: set[str] = set()
    versteckt = ZULETZT_AUSGEBLENDET if ausgeblendet is None else ausgeblendet
    for name, komposition in angebote:
        if _nicht_waehlbar(komposition, lambda t: t in versteckt, keine_36):
            verborgen.add(str(komposition.get("offerCoreHash") or "").strip())
        else:
            sichtbar.append((name, komposition))
    verborgen.discard("")
    return sichtbar, verborgen


def sichtbare_young(
    angebote: list, young_sichtbar: frozenset, keine_36: frozenset = frozenset()
) -> list:
    """Die Young-Angebote, die die Seite waehlbar macht: nur Tarife der Young-Liste
    (`junge_tarife`), nie FamilyCard oder ein ausgeblendeter Young-Tarif, und nicht
    XS oder S mit 36 Raten."""
    return [
        (name, komposition)
        for name, komposition in angebote
        if not _nicht_waehlbar(komposition, lambda t: t not in young_sichtbar, keine_36)
    ]


def _nicht_waehlbar(
    komposition: dict, tarif_weg: Callable, keine_36: frozenset
) -> bool:
    tid = komposition.get(TARIF_ID)
    laufzeit = laufzeit_in_monaten(komposition.get("financingDuration"))
    return tarif_weg(tid) or raten.ist_gesperrt(tid, laufzeit, keine_36)
