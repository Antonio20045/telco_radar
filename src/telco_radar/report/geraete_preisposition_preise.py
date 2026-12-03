"""Welche Karte je Anbieter einen Punkt der Preispositionierung bekommt.

Die Auswahl ist die der Seite (`geraete_zeitreihe.band_zeilen`): Zeile des
Bandes M bei 24 Raten, ohne Näherung, frisch und von der Notbremse
zugelassen. Was eine gelesene Zeile widerlegt, ist schon aus den Bündeln der Seite
entfernt (`analyze.geraete_widerspruch`). Wer so fehlt, steht mit `FEHLT_TEXT` als
Lücke.
"""

from __future__ import annotations

from collections.abc import Iterable

from . import geraete_notbremse as notbremse
from . import geraete_preisstand, geraete_zeitreihe
from .geraete_laufzeit import LAUFZEIT_STANDARD, ansicht
from .geraete_tco_band import band_label
from .geraete_tco_karten import kurz_datum

BAND = "m"
LAUFZEIT = LAUFZEIT_STANDARD
FEHLT_TEXT = f"kein geprüfter {LAUFZEIT}-Monats-Preis"

DA = "da"
NICHT_MEHR_IM_ANGEBOT = "nicht_mehr_im_angebot"
FEHLT = "fehlt"
MIN_BASIS_PROZENT = 50
"""Der Vergleich „Vodafone gegen den Wettbewerber“ gilt nur, wenn Vodafone im
Referenzband bei mindestens so vielen Prozent der Geräte eine Zeile hat, die noch im
Angebot ist (Nenner: Geräte mit Zeile oder mit Zeile „nicht mehr im Angebot“). Darunter
zählte die Kopfzahl nur den Rest eines gestrichenen Bands und gäbe ihn als Gesamtzahl
aus; bei weniger als der Hälfte ist das nicht mehr „die meisten Geräte“."""
TARIF_NAME = f"Tarif {band_label(BAND)}"
BASIS_KURZ = "Vodafone-Basis fehlt"
BASIS_TEXT = f"{BASIS_KURZ} ({TARIF_NAME} nicht im Angebot)."


def preise_je_anbieter(modell: dict | None, band: str = BAND) -> dict[str, dict]:
    """Anbieter -> Karte (Zeile des Bandes `band`, Standard M, bei 24 Raten) mit
    geprüftem Preis.

    Die Zeilen kommen aus `band_zeilen`; hier fällt nur heraus, was kein
    Angebot mit Preis ist (Näherung) oder nicht zählt. Wer so fehlt, steht mit
    `FEHLT_TEXT` als Lücke. Ohne Modell: leer."""
    if not modell:
        return {}
    satz = geraete_zeitreihe.band_zeilen(modell, LAUFZEIT).get(band) or {}
    karten: dict[str, dict] = {}
    for karte in satz.get("zeilen") or []:
        wert = karte.get("gesamt")
        if karte.get("naeherung") or wert is None:
            continue
        if not karte.get("frisch", True) or not notbremse.zaehlt(karte):
            continue
        karten.setdefault(karte["anbieter"], karte)
    return karten


def eigen_zustand(modell: dict | None, band: str = BAND) -> dict:
    """Wie steht Vodafone im Band `band` (Standard: Referenz M, 24 Raten) bei diesem
    Modell da?

    `grund`: `DA` (eine Karte zählt, siehe `preise_je_anbieter`),
    `NICHT_MEHR_IM_ANGEBOT` (kein Preis, aber eine Karte, die ein vollständig
    gelesenes Gerät nicht mehr nannte; `zuletzt` ist ihr jüngster Abruftag) oder
    `FEHLT` (nichts gelesen oder ein anderer Grund; kein Grund wird geraten, „nicht
    gelesen“ ist nicht „weg“)."""
    karten = preise_je_anbieter(modell, band)
    if any(k.get("eigen") for k in karten.values()):
        return {"grund": DA, "zuletzt": None}
    weg = [
        k
        for k in (modell or {}).get("karten") or []
        if k.get("eigen")
        and k.get("band") == band
        and ansicht(k) == LAUFZEIT
        and geraete_preisstand.nicht_mehr_im_angebot(k)
    ]
    if not weg:
        return {"grund": FEHLT, "zuletzt": None}
    tage = [t for t in (str(k.get("abgerufen_am") or "") for k in weg) if kurz_datum(t)]
    return {"grund": NICHT_MEHR_IM_ANGEBOT, "zuletzt": max(tage) if tage else None}


def basis_luecke(zustaende: Iterable[dict]) -> dict | None:
    """Die benannte Lücke, wenn dem Vergleich die Vodafone-Basis fehlt, sonst `None`.

    Nur der belegte Grund `NICHT_MEHR_IM_ANGEBOT` löst sie aus, und nur unter
    `MIN_BASIS_PROZENT`; ohne belegten Grund bleibt der bisherige Stand."""
    zustaende = list(zustaende)
    da = sum(1 for z in zustaende if z["grund"] == DA)
    weg = [z for z in zustaende if z["grund"] == NICHT_MEHR_IM_ANGEBOT]
    if not weg or da * 100 >= MIN_BASIS_PROZENT * (da + len(weg)):
        return None
    tage = [z["zuletzt"] for z in weg if z.get("zuletzt")]
    return {
        "grund": NICHT_MEHR_IM_ANGEBOT,
        "zuletzt": max(tage) if tage else None,
        "mit_basis": da,
        "ohne_basis": len(weg),
    }


def stufen_wort(baender: Iterable[str]) -> str:
    """„Tarif M“, „Tarif M und L“, „Tarif M, L und XL“ - die Stufen in der gegebenen
    Reihenfolge."""
    namen = [band_label(b) for b in baender if band_label(b)]
    if len(namen) < 2:
        return f"Tarif {namen[0] if namen else band_label(BAND)}"
    return f"Tarif {', '.join(namen[:-1])} und {namen[-1]}"


def kopf_satz(luecke: dict, baender: Iterable[str] | None = None) -> str:
    """Der Satz an Stelle der Kopfzahl und der Liste „Über 10 % teurer“.

    `baender`: die Stufen, bei denen die Vodafone-Basis fehlt (`basis_luecke` je Stufe);
    ohne Angabe nur die Referenzstufe."""
    tag = kurz_datum(luecke.get("zuletzt") or "")
    zusatz = f" (zuletzt genannt am {tag})" if tag else ""
    name = stufen_wort(baender) if baender else TARIF_NAME
    return f"Kein Vergleich: Vodafone bietet {name} nicht mehr an{zusatz}."
