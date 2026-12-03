"""Welche Gegenprobe einen angezeigten Preis belegt, welche eine Preisänderung, und
welche Bilder darum verlinkt bleiben: EINE Stelle für Seite, Bilanz und Aufräumen.

Abnahmekriterium 3 (Antonio, 21.11.2026), ehrlich ausgelegt: ein angezeigter Preis ist
belegt durch das Bild seiner letzten guten Gegenprobe (``des_preises``: ``letzte_gute``,
sonst der letzte Versuch mit Grund). Eine Preisänderung ist am Tag ihres Auftretens
geprüft (``neuer_preis``: die Gegenprobe dieses Tages, die genau die neue Messung
prüfte); ihr „Vortag“ ist die letzte gute Prüfung des alten Preises (``alter_preis``:
vor dem Tag der Änderung, gespeicherte Posten gleich der alten Messung). Beide suchen
erst das Bündel, dann dasselbe Angebot in anderer Farbe.

Aufbewahrung (23.11.2026): kein Bild wird gelöscht und die Seite blendet keines nach
einer Frist aus (Antonio: jeder Beleg bleibt abrufbar); die frühere Verweisliste
``verlinkt.json`` und ihre Löschfrist von 90 Tagen entfallen. ``MINDEST_TAGE`` gilt
nur noch für die eingefrorene Liste des Belege-Manifests (``gegenprobe_ablage.Liste``).
"""

from __future__ import annotations

from collections.abc import Mapping

from . import gegenprobe as gp
from .gegenprobe_fenster import GEGENPROBE_FENSTER_TAGE, VORLAUF_TAGE, Gegenproben

MINDEST_TAGE = GEGENPROBE_FENSTER_TAGE + VORLAUF_TAGE
"""So alt (Tage) darf ein Bild sein, das ein Lauf der früheren Löschfrist noch nicht
erreicht hatte: es gilt als vorhanden (``gegenprobe_ablage.Liste.vorhanden``)."""
GRUND_KEINE = "noch nicht gegengeprüft"
GRUND_FLEX = "Flex-Tarife prüft die Gegenprobe nicht"
"""1&1 Flex wird nie gegengeprüft (``GRUND_FLEX`` in ``gegenprobe_einsundeins``): die
Seite verspricht dafür keine Frist („fällig bis …“), sie nennt die Lücke."""
GRUND_OHNE_BILD = "Gegenprobe ohne Bild"
GRUND_GELOESCHT = "nicht mehr im Release"
GRUND_KEIN_ALTER = "keine gute Gegenprobe des alten Preises"
GRUND_KEIN_NEUER = "an diesem Tag nicht gegengeprüft"


def des_preises(
    proben: Gegenproben, buendel_id: str, gesamt: float | None, posten=None
) -> gp.Ergebnis | None:
    """Die Gegenprobe, die an der Preiszeile steht: die letzte gute, sonst der letzte
    geöffnete Versuch (gescheitert, mit Grund)."""
    gute = proben.letzte_gute(buendel_id, gesamt, posten)
    return gute or proben.letzter_versuch(buendel_id, gesamt, posten)


def _passt(e: gp.Ergebnis, messung: Mapping) -> bool:
    """Prüfte ``e`` genau diese Messung (gespeicherte Posten gleich)?"""
    return bool(e.gespeichert) and not gp.geaendert(e.gespeichert, messung)


def neuer_preis(proben: Gegenproben, messung: Mapping, tag: str) -> gp.Ergebnis | None:
    """Die Gegenprobe am Tag ``tag``, die die Messung des Tages prüfte (eine geöffnete
    vor „nicht gegengeprüft“ mit Grund); eine Zeile ohne gespeicherte Posten (vor dem
    20.11.2026) zählt nur für dasselbe Bündel."""
    bid = str(messung["id"])
    offen = None
    for e in proben.des_angebots(bid):
        if e.datum != tag:
            continue
        if not (_passt(e, messung) or (not e.gespeichert and e.buendel_id == bid)):
            continue
        if e.status != gp.NICHT_GEGENGEPRUEFT:
            return e
        offen = offen or e
    return offen


def alter_preis(proben: Gegenproben, vorher: Mapping, tag: str) -> gp.Ergebnis | None:
    """Die letzte gute Gegenprobe des alten Preises vor dem Tag der Änderung."""
    for e in proben.des_angebots(str(vorher["id"])):
        if e.datum < tag and e.status in gp.GEPRUEFT and _passt(e, vorher):
            return e
    return None


def bild_ganz(e: gp.Ergebnis | None) -> bool:
    """Zeigt das Bild dieser Gegenprobe die ganze Konfiguration (Gerät, Speicher,
    Tarif, Raten, Preis, soweit das Bündel sie hat)? Ein Bild vor dem 22.11.2026
    (nur Preisbereich, ``bild_zeigt`` None) zählt nicht."""
    return bool(e is not None and e.bild and e.bild_zeigt and not e.bild_ohne)


def zeigt_die_zeile(e: gp.Ergebnis | None) -> bool:
    """Ist das Bild dieser Gegenprobe ein Beleg der geprüften Zeile selbst?

    EINE Definition für Quote, Preiszeile und Verlauf (Clean Code 7): die Gegenprobe
    hat die Zeile auf der Seite gefunden und ihren Preis bestätigt (``BESTAETIGT``;
    eine ``nicht_pruefbar``-Probe hat ein Bild der Seite mit den anderen Tarifen,
    ``abweichend`` und ``teilweise`` bestätigen den Preis nicht ganz), und das Bild
    zeigt die ganze Konfiguration (``bild_ganz``: nichts in ``bild_ohne``, kein Bild
    nur vom Preisbereich)."""
    return e is not None and e.status == gp.BESTAETIGT and bild_ganz(e)
