"""Die noch frischen Bündel neben dem jüngsten Messtag einer Linie (A5, 08.11.2026).

Aus `geraete_zeitreihe._messungen` ausgelagert: die Auswahl der besseren Messung
je Tag (`besser`), das Merken der letzten Messung je Bündel (`merke`) und der
Vermerk „Stand vom“ am jüngsten Tag (`gilt_weiter`).

Seit dem 23.11.2026 (Antonio: ein alter Preis erhält durch einen neuen Lauf kein neues
Beobachtungsdatum) sitzt ein Wert NIE auf einem Tag, an dem er nicht gelesen wurde: der
Punkt zeigt, was an seinem Tag gelesen wurde. Das günstigere, früher gelesene Bündel,
das die Tafel als Zeile führt, steht als Text „Stand vom <Tag>“ in der Legende
(`Messtag.weiter`), nicht als Punkt und nicht als Beobachtung des jüngsten Tags.
"""

from __future__ import annotations

from .. import angebot_ende
from ..tco_model import zeitraum_vergleichbar
from ..vodafone_angebot import nie_kaufbar
from . import geraete_notbremse as notbremse
from .geraete_laufzeit import ansicht, zeitraum
from .geraete_tco_karten import ist_frisch


class Messtag(str):
    """Der Tag eines Punkts; `weiter` ist, wenn die Tafel für diesen jüngsten Tag ein
    früher gelesenes, günstigeres Bündel als Zeile führt, `(Lesetag, Wert)` dieses
    Bündels (A5). Gleicht einem `str`, damit Sortierung, Fenster und Rechenweg-Schlüssel
    unverändert bleiben. Der Punkt selbst trägt nie diesen Wert."""

    weiter: tuple[str, float] | None = None


def messtag(tag: str, messung: dict) -> str:
    """`tag`, mit dem Vermerk des früher gelesenen Werts (`gilt_weiter`), wenn die
    Messung ihn trägt."""
    punkt = Messtag(tag)
    vermerk = messung.get("weiter")
    if vermerk is not None and vermerk.get("datum") and vermerk.get("wert") is not None:
        punkt.weiter = (vermerk["datum"], vermerk["wert"])
    return punkt


def stand_text(tag: str, tag_monat) -> str:
    """„Stand vom 7.11.“ für den früher gelesenen Wert eines jüngsten Tags."""
    weiter = getattr(tag, "weiter", None)
    return f"Stand vom {tag_monat(weiter[0])}" if weiter else ""


def gefuehrt(tco: dict) -> set:
    """Die Bündel, die die Tafel (`band_zeilen`) je Modell, Band und Ratenlaufzeit als
    Zeile führen kann: vergleichbar, belastbar, bepreist, zählend und frisch. Nur
    solche Bündel darf der Übertrag auf den jüngsten Tag setzen - sonst zeichnet die
    Linie weiter, wo der Kopfsatz „kein Bündel im Vergleich“ sagt."""
    return {
        (
            m["id"],
            k["band"],
            ansicht(k),
            k["anbieter"],
            k.get("tarif_id"),
            k.get("sku_id"),
        )
        for m in tco.get("modelle") or []
        for k in m.get("karten") or []
        if k.get("band")
        and k.get("vergleichbar")
        and k.get("belastbar")
        and k.get("gesamt") is not None
        and k.get("frisch", True)
        and notbremse.zaehlt(k)
    }


def besser(messung: dict, alt: dict | None, h: int) -> bool:
    """Löst `messung` die bisherige Messung `alt` desselben Tags ab? Vor allem, was an
    SEINEM Tag zählte (`zaehlt_am_tag`, Rückschau; nicht das Urteil über heute), bei
    gleichem Zeitraum der kleinere Wert (strikt `<`: die zuerst gelesene Zeile
    gewinnt), sonst die mit dem Zeitraum H der Ansicht."""
    if alt is None or notbremse.zaehlt_am_tag(messung) != notbremse.zaehlt_am_tag(alt):
        return alt is None or notbremse.zaehlt_am_tag(messung)
    if zeitraum_vergleichbar(messung["monate"], alt["monate"]):
        return messung["wert"] < alt["wert"]
    return zeitraum_vergleichbar(messung["monate"], h)


def merke(
    letzte_je_buendel: dict, schluessel: tuple, hid: str, datum: str, messung: dict
) -> None:
    """Merkt die jüngste Messung des Bündels `hid` auf der Linie `schluessel`
    (Modell, Band, Laufzeit, Anbieter)."""
    letzte = letzte_je_buendel.setdefault(schluessel, {})
    bisher = letzte.get(hid)
    if bisher is None or datum >= bisher[0]:
        letzte[hid] = (datum, messung)


def gilt_weiter(
    messungen: dict, letzte_je_buendel: dict, heute: str, gefuehrt: set
) -> None:
    """Vermerkt am jüngsten Messtag einer Linie die noch frischen Bündel, die an einem
    früheren Tag zuletzt gelesen wurden (Live-Abnahme 08.11.2026, A5).

    Die Tafel (`band_zeilen`) nimmt je Anbieter das günstigste FRISCHE Bündel
    (`geraete_tco_karten.ist_frisch`, `ALT_AB_TAGEN`), gleich an welchem Tag es zuletzt
    gelesen wurde. Die Linie nahm je Tag nur die an DIESEM Tag gelesenen: wurde das
    günstigste Bündel (1&1 All-Net-Flat S, 1.591,66 €) zuletzt gestern gelesen und
    heute nur ein teureres im selben Band (Unlimited on demand S, 1.711,66 €), nannte
    die Legende 1.712 € neben einer Zeile mit 1.591,66 €. Jetzt gilt für den jüngsten
    Tag derselbe Wettbewerb wie in der Tafel; die Messung behält ihren eigenen
    Messtag (`satz["datum"]`), den der Rechenweg des Punkts nennt. Ältere Tage bleiben
    unberührt (eine nicht gelesene Zahl ist dort keine gelesene Preisänderung).

    Übertragen wird nur, was die Tafel für dieselbe Wahl auch führt (`gefuehrt`):
    Legende und Tafel dürfen sich nicht widersprechen. Der Tooltip nennt den Lesetag."""
    for (modell, band, laufzeit, anbieter), je_buendel in letzte_je_buendel.items():
        slot = messungen.get((modell, band, laufzeit), {}).get(anbieter)
        if not slot:
            continue
        jungster = max(slot)
        h = zeitraum(laufzeit)
        for datum, messung in sorted(je_buendel.values(), key=lambda e: e[0]):
            if datum >= jungster or not ist_frisch(datum, heute):
                continue
            stand = messung.get("stand") or {}
            schluessel = (modell, band, laufzeit, anbieter)
            if (
                *schluessel,
                stand.get("tarif_id"),
                stand.get("sku_id"),
            ) not in gefuehrt:
                continue
            if besser(messung, slot[jungster], h):
                slot[jungster] = {
                    **slot[jungster],
                    "weiter": {"datum": datum, "wert": messung["wert"]},
                }


def nicht_im_angebot_seit(mess: dict, serien: dict) -> dict[str, str]:
    """Anbieter -> Tag (ISO), seit dem sein Angebot nicht mehr genannt wird.

    Nur wo die jüngste Messung der Linie als „nicht mehr im Angebot“ markiert ist
    (`angebot_ende`: das Gerät wurde vollständig gelesen und nannte die Zeile nicht
    mehr) und der Tag der Feststellung lesbar ist. Das ist eine belegte Aussage, keine
    Messlücke: ein Anbieter ohne Lesung steht hier nicht (Clean Code 6), und ein Bündel,
    das es nie zu kaufen gab (``vodafone_angebot.nie_kaufbar``), nie."""
    seit: dict[str, str] = {}
    for anbieter, serie in serien.items():
        if not serie:
            continue
        letzte = str(serie[-1][0])
        messung = (mess.get(anbieter) or {}).get(letzte) or {}
        if not messung.get("nicht_mehr_im_angebot"):
            continue
        if nie_kaufbar(messung.get("stand") or {}):
            continue
        tag = (messung.get("stand") or {}).get(angebot_ende.FELD)
        if tag and angebot_ende.ist_nicht_mehr_im_angebot(
            {angebot_ende.FELD: tag, "abgerufen_am": letzte}
        ):
            seit[anbieter] = str(tag)
    return seit
