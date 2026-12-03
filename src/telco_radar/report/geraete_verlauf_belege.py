"""Der Screenshot hinter einem Eintrag des Preisverlaufs (Antonio, 23.11.2026).

Jeder Punkt der Zeitreihe öffnet im Panel den Rechenweg seiner Messung
(``geraete_rechenweg``); dort steht seit heute auch der damalige Beleg: das Bild, das
der Klick-Lauf an diesem Tag von der Anbieterseite machte, mit Zeitpunkt, bei mehreren
Läufen am selben Tag alle (``beleg_bezug.tages_bezuege``). Ändert sich der Preis gegen
den Messtag davor, stehen die Belege beider Tage da (vorher und nachher).

Das Bild kommt über den Bezug der Historienzeile (``beleg_id`` mit ``abgerufen_um``,
``lauf_id``) zum Eintrag des Manifests oder des Tagesarchivs (``beleg_archiv``), nie
über „das jüngste Bild des Geräts“: ein heutiger Screenshot erscheint nie als Beleg
eines früheren Tages. Wo es keinen Bezug gibt (Altbestand vor dem 23.11.2026, Adapter
ohne Bild), steht „Beleg nicht archiviert“; hat die Zeile einen Bezug, das Bild liegt
aber in keinem Archiv (nicht hochgeladen), steht „Screenshot nicht im Archiv“. Eine
unlesbare Archivdatei steht als Ausfall in ``fehler`` und an der Seite (Regel 6).

Rechnet nichts (Vertrag ``report-rechnet-nur``): Preisvergleich und Beträge kommen aus
``Messung["wert"]`` und der Historie.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .. import beleg_archiv
from ..beleg_bezug import tages_bezuege
from ..beleg_manifest import MANIFEST_NAME, BelegManifestFehler, lies_manifest
from ..beleg_regeln import anbieter_schluessel
from ..gegenprobe import GEPRUEFT
from ..gegenprobe_boegen import ausschnitt_der_zeile
from ..gegenprobe_zeile import ORDNER as GEGENPROBE_ORDNER
from ..gegenprobe_zeile import Ergebnis, GegenprobeFehler, lies_alle
from .ausfall import Ausfall
from .geraete_belegbild import datum_de, grund_ohne_beleg, zeitpunkt
from .geraete_rechenweg import euro
from .geraete_verlauf_bild import (
    bildfolge_html,
    esc,
    folge_des_eintrags,
    folge_roh,
    vorschau,
)

log = logging.getLogger(__name__)

TEIL = "Belege im Preisverlauf"
GRUND_OHNE_BEZUG = "Beleg nicht archiviert"
GRUND_OHNE_BILD = "Screenshot nicht im Archiv"
GRUND_KEIN_PASSENDER = "Kein passender Beleg"
"""Es gibt ein Bild des Tages, aber nur das einer anderen Zeile (Gegenprobe, die den
Tarif nicht fand, ``nicht_pruefbar``): nie ein fremdes Bild, nie „nicht archiviert“."""
PREISTEILE = (
    ("tarif_monatlich", "Tarif"),
    ("buendel_monatlich", "Bündel"),
    ("geraet_zuzahlung", "Zuzahlung"),
    ("geraet_monatsrate", "Rate"),
    ("anschlusspreis", "Anschluss"),
)
"""Die Preisbestandteile, die ein früherer Lauf des Tages mit seinem Beleg zeigt."""


def _tage_des_bezugs(satz: Mapping, bezug: Mapping) -> list[str]:
    """Die Tage, unter denen das Bild liegen kann: der Messtag und, wenn der Zeitpunkt
    des Bilds (UTC) auf einen anderen Kalendertag fällt, auch dieser."""
    tage = [str(satz.get("datum") or "")]
    zeit = str(bezug.get("abgerufen_um") or "")[:10]
    if zeit and zeit not in tage:
        tage.append(zeit)
    return [t for t in tage if t]


def bedarf_aus(messungen: Mapping) -> set[beleg_archiv.Bedarf]:
    """Alle Belege, die der Verlauf zeigen kann: ``(Tag, Modell, Anbieter, Kennung)``
    zu jedem Bezug jeder Messung in ``geraete_zeitreihe._messungen``."""
    bedarf: set[beleg_archiv.Bedarf] = set()
    for (modell, _band, _laufzeit), je_anbieter in messungen.items():
        for anbieter, je_tag in je_anbieter.items():
            for messung in je_tag.values():
                satz = messung.get("satz") or {}
                for bezug in tages_bezuege(satz):
                    kennung = beleg_archiv.kurz(str(bezug.get("beleg_id") or ""))
                    for tag in _tage_des_bezugs(satz, bezug):
                        bedarf.add(
                            (tag, modell, anbieter_schluessel(anbieter), kennung)
                        )
    return bedarf


@dataclass
class VerlaufBelege:
    """Die gefundenen Belege und, was beim Lesen schiefging."""

    index: dict[beleg_archiv.Bedarf, dict] = field(default_factory=dict)
    fehler: list[str] = field(default_factory=list)
    gegenproben: dict[tuple[str, str], Ergebnis] = field(default_factory=dict)
    """Die Prüfung mit Bild je (Bündel-ID, Tag), die die Zeile gefunden hat
    (``GEPRUEFT``): dieselben Bilder wie die Preiszeile, mit demselben Grund
    (``grund_ohne_beleg``); ihre Adresse steht dauerhaft in der Tagesdatei der
    Gegenprobe (``gegenprobe_ablage``: gelöscht wird nichts)."""
    fremde: set[tuple[str, str]] = field(default_factory=set)
    """(Bündel-ID, Tag) mit einem Gegenprobe-Bild, das die Zeile nicht zeigt."""

    def eintrag(self, modell: str, anbieter: str, satz: Mapping, bezug: Mapping):
        """Der Manifest-/Archiveintrag zum Bezug oder ``None``."""
        kennung = beleg_archiv.kurz(str(bezug.get("beleg_id") or ""))
        if not kennung:
            return None
        for tag in _tage_des_bezugs(satz, bezug):
            gefunden = self.index.get(
                (tag, modell, anbieter_schluessel(anbieter), kennung)
            )
            if gefunden is not None:
                return gefunden
        return None


def lade(state_dir: Path, messungen: Mapping) -> VerlaufBelege:
    """Liest die Belege zu allen Messungen aus Manifest und Tagesarchiv.

    Eine fehlende Archivdatei ist kein Fehler (der Tag ist noch nicht archiviert, das
    Manifest führt ihn); eine unlesbare Datei oder ein kaputtes Manifest steht in
    ``fehler``, die Seite nennt es als Ausfall."""
    bedarf = bedarf_aus(messungen)
    ergebnis = VerlaufBelege()
    gebraucht = {
        (str(m["satz"].get("id")), str(m["satz"].get("datum")))
        for je_anbieter in messungen.values()
        for je_tag in je_anbieter.values()
        for m in je_tag.values()
    }
    try:
        alle = lies_alle(Path(state_dir) / GEGENPROBE_ORDNER.name)
        mit_bild = {k: e for k, e in alle.items() if k in gebraucht and e.bild}
        ergebnis.gegenproben = {
            k: e for k, e in mit_bild.items() if e.status in GEPRUEFT
        }
        ergebnis.fremde = set(mit_bild) - set(ergebnis.gegenproben)
    except (GegenprobeFehler, OSError, ValueError) as fehler:
        ergebnis.fehler.append(f"Gegenprobe unlesbar: {fehler}")
    if not bedarf:
        return ergebnis
    aus_manifest: list[dict] = []
    try:
        for b in lies_manifest(Path(state_dir) / MANIFEST_NAME).belege:
            aus_manifest.append(
                {
                    "datum": b.datum.isoformat(),
                    "geraet_id": b.geraet_id,
                    "anbieter_id": b.anbieter_id,
                    "kennung": b.kennung,
                    "url": b.url,
                    "gross": b.gross,
                    **({"ausschnitt": dict(b.ausschnitt)} if b.ausschnitt else {}),
                    **folge_roh(b.bildfolge),
                }
            )
    except BelegManifestFehler as fehler:
        ergebnis.fehler.append(f"Manifest unlesbar: {fehler}")
    ergebnis.index, archiv_fehler = beleg_archiv.lade_bedarf(
        Path(state_dir) / beleg_archiv.ARCHIV_NAME, aus_manifest, bedarf
    )
    ergebnis.fehler += archiv_fehler
    if ergebnis.fehler:
        log.error("Belege im Preisverlauf: %s", "; ".join(ergebnis.fehler))
    return ergebnis


def _bestandteile(bezug: Mapping) -> str:
    """„Tarif 50,00 € · Rate 20,00 €“: was der frühere Lauf des Tages erfasst hatte."""
    teile = [
        f"{name} {euro(bezug[feld])}"
        for feld, name in PREISTEILE
        if bezug.get(feld) is not None
    ]
    return " · ".join(teile)


def _zeile(
    anbieter: str,
    satz: Mapping,
    bezug: Mapping,
    eintrag: Mapping | None,
    frueher: bool,
) -> str:
    wann = zeitpunkt(bezug.get("abgerufen_um")) or datum_de(satz.get("datum"))
    kopf = f"Screenshot vom {esc(wann)}"
    if bezug.get("beleg_status") == "abweichend":
        kopf += " · zeigt einen anderen Preis"
    zusatz = _bestandteile(bezug) if frueher else ""
    if zusatz:
        kopf += f" · früherer Lauf des Tages: {esc(zusatz)}"
    if eintrag is None:
        return (
            f"<li class='gr-zr-rscreen'><span class='gr-t-luecke'>{kopf} · "
            f"{GRUND_OHNE_BILD}</span></li>"
        )
    alt = f"Screenshot {anbieter}, {wann}"
    bilder = folge_des_eintrags(eintrag)
    return (
        f"<li class='gr-zr-rscreen'><span class='gr-zr-rs-kopf'>{kopf}</span>"
        f"{bildfolge_html(bilder, alt) if bilder else vorschau(eintrag, alt)}</li>"
    )


def _gegenprobe(anbieter: str, e: Ergebnis) -> str:
    """Die Gegenprobe dieses Bündels an diesem Tag: ihr Bild (Streifen im Bogen); ein
    Bogen ohne die Kennung der Zeile gibt den Grund, nie den Streifen eines anderen."""
    wann = zeitpunkt(e.geprueft_um) or datum_de(e.datum)
    kopf = f"Gegenprobe vom {esc(wann)}"
    if ohne := grund_ohne_beleg(e):
        kopf += f" · {esc(ohne)}"
    ausschnitt, grund = ausschnitt_der_zeile(e.buendel_id, e.datum, e.bild)
    if grund:
        return (
            f"<li class='gr-zr-rscreen'><span class='gr-t-luecke'>{kopf} · "
            f"{esc(grund)}</span></li>"
        )
    eintrag = {"url": e.bild, **({"ausschnitt": ausschnitt} if ausschnitt else {})}
    return (
        f"<li class='gr-zr-rscreen'><span class='gr-zr-rs-kopf'>{kopf}</span>"
        f"{vorschau(eintrag, f'Gegenprobe {anbieter}, {wann}')}</li>"
    )


def _hat_belege(satz: Mapping, belege: VerlaufBelege) -> bool:
    gegen = (str(satz.get("id")), str(satz.get("datum")))
    return (
        bool(tages_bezuege(satz))
        or gegen in belege.gegenproben
        or gegen in belege.fremde
    )


def _liste(modell: str, anbieter: str, satz: Mapping, belege: VerlaufBelege) -> str:
    """Die Zeilen aller Belege einer Messung (frühere Läufe zuerst, dann die
    Gegenprobe); ohne jeden Beleg der benannte Grund."""
    bezuege = tages_bezuege(satz)
    zeilen = [
        _zeile(
            anbieter,
            satz,
            bezug,
            belege.eintrag(modell, anbieter, satz, bezug),
            frueher=i < len(bezuege) - 1,
        )
        for i, bezug in enumerate(bezuege)
    ]
    gegen = belege.gegenproben.get((str(satz.get("id")), str(satz.get("datum"))))
    if gegen is not None:
        zeilen.append(_gegenprobe(anbieter, gegen))
    elif not zeilen and (str(satz.get("id")), str(satz.get("datum"))) in belege.fremde:
        return (
            f"<li class='gr-zr-rscreen'><span class='gr-t-luecke'>"
            f"{GRUND_KEIN_PASSENDER}</span></li>"
        )
    if not zeilen:
        return (
            f"<li class='gr-zr-rscreen'><span class='gr-t-luecke'>"
            f"{GRUND_OHNE_BEZUG}</span></li>"
        )
    return "".join(zeilen)


def beleg_html(
    modell: str,
    anbieter: str,
    messung: Mapping,
    vorher: Mapping | None,
    belege: VerlaufBelege,
) -> str:
    """Der Belegblock im Panel einer Messung: ihre Screenshots und, bei einer
    Preisänderung gegen den Messtag davor (``vorher``, sonst ``None``), auch dessen."""
    satz = messung.get("satz") or {}
    if vorher is None and not _hat_belege(satz, belege):
        return f"<p class='gr-zr-rscreens gr-t-luecke'>{GRUND_OHNE_BEZUG}</p>"
    block = [
        "<div class='gr-zr-rscreens'>",
        "<p class='gr-zr-rs-titel'>Screenshots</p>",
        f"<ul>{_liste(modell, anbieter, satz, belege)}</ul>",
    ]
    if vorher is not None:
        alt = vorher.get("satz") or {}
        block.append(
            f"<p class='gr-zr-rs-titel'>Davor, {esc(datum_de(alt.get('datum')))}, "
            f"{esc(euro(vorher.get('wert')))}</p>"
        )
        block.append(f"<ul>{_liste(modell, anbieter, alt, belege)}</ul>")
    block.append("</div>")
    return "".join(block)


def preis_geaendert(messung: Mapping, davor: Mapping | None) -> bool:
    """Weicht der Wert dieser Messung vom Messtag davor ab (auf den Cent)? Ohne einen
    der beiden Werte gibt es keine Änderung (nicht vergleichbar, Clean Code 4)."""
    if davor is None:
        return False
    jetzt, vorher = messung.get("wert"), davor.get("wert")
    if jetzt is None or vorher is None:
        return False
    return round(jetzt * 100) != round(vorher * 100)


def ausfaelle(belege: VerlaufBelege) -> list[Ausfall]:
    """Je Lesefehler ein benannter Ausfall der Seite (Regel 6)."""
    satz = "Die Screenshots am Preisverlauf fehlen heute; die Preise sind davon "
    return [Ausfall(TEIL, f, satz + "nicht betroffen.") for f in belege.fehler]


def block_fuer(
    modell: str, belege: VerlaufBelege | None
) -> Callable[[str, dict, dict | None], str] | None:
    """Der Block der Screenshots einer Messung für ``geraete_rechenweg``, bei einer
    Preisänderung gegen den Messtag davor auch mit dessen Belegen; sonst ``None``."""
    if belege is None:
        return None

    def block(anbieter: str, messung: dict, davor: dict | None) -> str:
        vorher = davor if preis_geaendert(messung, davor) else None
        return beleg_html(modell, anbieter, messung, vorher, belege)

    return block
