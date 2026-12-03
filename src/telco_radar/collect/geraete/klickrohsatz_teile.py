"""Kleine Teile des Rohsatzes eines Klick-Ergebnisses (``klickrohsatz``).

Zustand der Seite, Preis ab Monat 1, Quelladresse des Belegs und, für eine Karte mit
Nachweis ``nachraten`` (1&1 „N + 12 Monate Flex“), die Raten nach der Laufzeit.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from .klickaktion import NACHWEIS_AKTIONSTEXT, aktionen_aus_text

ZUSTAND_NEU = "neu"
LUECKE_NACHRATE = "nachraten_ohne_rate"
NACHWEIS_GERAETERATE = "geraeterate"
NACHWEIS_NACHRATEN = "nachraten"
NACHWEIS_DANACH = "tarifpreis_danach"
SITZUNGSPARAMETER = ("traceId",)
"""Angaben, die eine Seite an den Warenkorb des Klick-Laufs binden (1&1: ``traceId`` der
Tarifauswahl): ein Leser hat diesen Warenkorb nicht, der Link führt auf die
Startseite des Anbieters."""


def seite_zustand(seite: dict) -> str:
    """Zustand des Geräts auf der Seite (``klickziele.Seitenziel.zustand``); Seiten
    ohne das Feld (Ergebnisdateien vor dem 20.11.2026) zeigen Neuware."""
    return str(seite.get("zustand") or ZUSTAND_NEU)


def ab_monat_eins(phasen: object) -> float | None:
    """Der Preis der Phase, die in Monat 1 beginnt, sonst ``None``."""
    for von, _bis, betrag in phasen if isinstance(phasen, list) else []:
        if von == 1:
            return betrag
    return None


def an_sitzung_gebunden(url: str) -> bool:
    """Trägt ``url`` eine Angabe aus ``SITZUNGSPARAMETER``?"""
    abfrage = parse_qs(urlsplit(url).query)
    return any(p in abfrage for p in SITZUNGSPARAMETER)


def beleg_quelle(kombination: dict, seite: dict) -> str:
    """Die Seite des Belegs, sonst die Produktseite. Eine Seite, die an den Warenkorb
    des Klick-Laufs gebunden ist (``an_sitzung_gebunden``), bleibt Beleg im Ergebnis;
    der Link der Zeile ist die Produktseite, die der Lauf geöffnet hat."""
    beleg = kombination.get("beleg") or {}
    adresse = str(seite.get("adresse") or "")
    gelesen = str(beleg.get("seite") or "")
    if gelesen and adresse and an_sitzung_gebunden(gelesen):
        return adresse
    return gelesen or adresse


def tarif_danach(kombination: dict) -> float | None:
    """Der Tarifpreis nach den Raten („Anschließend 24,99 €/Mon.“ der Preisleiste, in
    der Antwort ``tariffDiscount``) aus dem Nachweis, sonst ``None``."""
    roh = (kombination.get("nachweise") or {}).get(NACHWEIS_DANACH)
    try:
        return round(float(str(roh)), 2)
    except ValueError:
        return None


def nachraten_felder(kombination: dict) -> dict | str:
    """Die Felder ``nachraten_monate`` und ``nachrate`` einer Flex-Kombination, ``{}``
    ohne Nachweis ``nachraten`` (Fix).

    Die Anzahl steht in der Karte (``klickzweitlauf`` hängt sie an), die Höhe in der
    Antwort (Nachweis ``geraeterate``); ohne positive Anzahl und lesbare Rate
    ``LUECKE_NACHRATE``, nie eine geschätzte."""
    nachweise = kombination.get("nachweise") or {}
    if NACHWEIS_NACHRATEN not in nachweise:
        return {}
    try:
        anzahl = int(str(nachweise[NACHWEIS_NACHRATEN]))
        rate = float(str(nachweise.get(NACHWEIS_GERAETERATE)))
    except ValueError:
        return LUECKE_NACHRATE
    if anzahl <= 0 or rate < 0:
        return LUECKE_NACHRATE
    return {"nachraten_monate": anzahl, "nachrate": round(rate, 2)}


def aktionen_felder(kombination: dict, quelle_url: str, datum: object) -> dict:
    """Das Feld ``aktionen`` aus dem Nachweis ``aktionstext`` (Vodafone: Karte
    „Tauschbonus + Zusatzbonus“ der Produktseite), ``{}`` ohne Nachweis oder ohne
    Bonus im Text. Der Klick liest nur den Text; die Aktion steht nie im Preis."""
    text = (kombination.get("nachweise") or {}).get(NACHWEIS_AKTIONSTEXT)
    if not isinstance(text, str):
        return {}
    liste = aktionen_aus_text(text, quelle_url, str(datum or ""))
    return {"aktionen": liste} if liste else {}
