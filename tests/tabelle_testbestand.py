"""Bündel-Fixtures als Preis-Tabelle schreiben (seit 12.12.2026).

Die Hauptansicht liest die Preis-Tabelle des Tageslaufs
(`outputs/poc-daten/tabelle-alle.csv`, `geraete_tabelle`), nicht mehr
den alten Bestand `geraete_tco.json`. Fixtures, die eine Seite rendern,
schreiben ihre Bündel deshalb zusätzlich in Tabellenform - dieselben
Sätze, nur die neue Quelle. `namen` sagt je SKU, wie das Gerät in der
Tabelle heißt: `{sku_id: (geraet, speicher_gb, farbe)}`.
"""

from __future__ import annotations

import csv
import pathlib

SPALTEN = [
    "anbieter", "geraet", "speicher_gb", "farbe", "sku_id", "tarif_name",
    "tarif_id", "netz", "kundengruppe", "zahlweise", "laufzeit_monate",
    "tarif_bindung_monate", "tarif_monatlich", "tarif_listenpreis",
    "tarif_phasen", "geraet_zuzahlung", "geraet_monatsrate",
    "anschlusspreis", "gesamtkosten_eur", "zeitraum_monate",
    "monatlich_schnitt_eur", "luecke", "aktionen", "quelle_url",
    "abgerufen_am", "geraet_gesamtbetrag", "einmalzahlung_mit_tarif",
    "shop_einmal_summe", "shop_monat_summe",
]


def _phasen_text(phasen) -> str:
    """Phasen als Tabellentext; Sätze (dict) und `Preisphase`-Objekte
    (`phasen_fuer_buendel` gibt Objekte zurück) gleichermaßen."""
    teile = []
    for phase in phasen or ():
        if isinstance(phase, dict):
            von, bis, betrag = (
                phase.get("von_monat"),
                phase.get("bis_monat"),
                phase.get("betrag"),
            )
        else:
            von, bis, betrag = phase.von_monat, phase.bis_monat, phase.betrag
        if von == 1 and bis is None:
            continue  # flacher Preis, steht schon in tarif_monatlich
        teile.append(
            f"Monat {von}-{'offen' if bis is None else bis}: "
            f"{float(betrag):.2f}"
        )
    return "; ".join(teile)


def _aktionen_text(aktionen) -> str:
    """Alle Aktionen der Zeile, eine je Zeile der Zelle.

    Form wie im Adapter (`geraete_tabelle._aktionen`): Zeilenumbruch
    als Trenner, „gültig bis“ und „Quelle“ nur, wenn die Aktion sie
    trägt - die eigene Beleg-Adresse der Aktion geht nicht verloren
    und wird nicht durch die Zeilen-Adresse ersetzt. Eine
    Aktion ohne Betrag kann die Tabellenform nicht tragen und fällt
    weg - wie bisher."""
    teile = []
    for aktion in aktionen or ():
        if aktion.get("betrag") is None:
            continue
        gueltig = (
            f", gültig bis: {aktion['gueltig_bis']}"
            if aktion.get("gueltig_bis")
            else ""
        )
        quelle = (
            f", Quelle: {aktion['quelle_url']}"
            if aktion.get("quelle_url")
            else ""
        )
        teile.append(
            f"{aktion['art']} ({float(aktion['betrag']):.2f} EUR, "
            f"eingerechnet: {'ja' if aktion.get('eingerechnet') else 'nein'}"
            f"{gueltig}{quelle}): {aktion.get('bedingung', '')}"
        )
    return "\n".join(teile)


def schreibe_tabelle(root, buendel, namen, tarife=()) -> pathlib.Path:
    """Die Bündel-Sätze als `outputs/poc-daten/tabelle-alle.csv` unter `root`.

    Tarifphasen kommen aus dem Bündel selbst oder, wo die Fixture sie
    nur im Tarifblatt führt, aus `tarife` (Sätze mit `tarif_id` und
    `preisphasen`) - in der echten Tabelle stehen sie an der Zeile.
    Blatt-Phasen werden aber nur übernommen, wenn sie zur Messung am
    Bündel passen (`phasen_fuer_buendel`, dieselbe Regel wie auf der
    Seite): das Blatt nennt den Tarif ohne geräteabhängigen Zuschlag
    (z. B. Vodafone Mobil L Blatt 59,95 EUR gegen gemessene 61,95 EUR),
    und ungeprüft in die Tabelle kopiert rechnete die Summe mit dem
    Blattpreis, während die Exportspalte den gemessenen zeigte.
    """
    from telco_radar.report.geraete_tco_karten import phasen_fuer_buendel

    root = pathlib.Path(root)
    phasen_je_tarif = {
        t["tarif_id"]: t.get("preisphasen") for t in tarife if t.get("tarif_id")
    }
    zeilen = []
    for b in buendel:
        geraet, speicher, farbe = namen[b["sku_id"]]
        # Gebraucht-Kennzeichnung auch aus SKU/Name: der Bestand fuehrt
        # Saetze mit zustand=None, deren SKU auf -refurbished endet -
        # ohne Kennzeichnung laese der Adapter "neu" und das gebrauchte
        # Geraet verdraengte das neue (12.12.2026).
        gebraucht = (
            b.get("zustand") == "refurbished"
            or b["sku_id"].endswith("-refurbished")
            or "refurbished" in geraet.lower()
        )
        if gebraucht and "gebraucht" not in geraet:
            geraet = f"{geraet} (gebraucht)"
        laufzeit = b.get("laufzeit_monate")
        zeile = {spalte: "" for spalte in SPALTEN}
        zeile.update(
            anbieter=b.get("anbieter", ""),
            geraet=geraet,
            speicher_gb="" if speicher is None else speicher,
            farbe=farbe or "",
            sku_id=b["sku_id"],
            tarif_name=b.get("tarif_name", ""),
            tarif_id=b.get("tarif_id", ""),
            kundengruppe=b.get("kundengruppe") or "Standard",
            zahlweise=f"Raten {laufzeit} Monate" if laufzeit else "Raten",
            laufzeit_monate="" if laufzeit is None else laufzeit,
            tarif_bindung_monate=(
                "" if b.get("tarif_bindung_monate") is None
                else b["tarif_bindung_monate"]
            ),
            tarif_monatlich=(
                "" if b.get("tarif_monatlich") is None else b["tarif_monatlich"]
            ),
            tarif_listenpreis=(
                "" if b.get("tarif_listenpreis") is None
                else b["tarif_listenpreis"]
            ),
            tarif_phasen=_phasen_text(
                b.get("tarif_phasen")
                or phasen_fuer_buendel(
                    {"preisphasen": phasen_je_tarif.get(b.get("tarif_id"))},
                    b.get("tarif_monatlich"),
                )
            ),
            geraet_zuzahlung=(
                "" if b.get("geraet_zuzahlung") is None
                else b["geraet_zuzahlung"]
            ),
            geraet_monatsrate=(
                "" if b.get("geraet_monatsrate") is None
                else b["geraet_monatsrate"]
            ),
            anschlusspreis=(
                "" if b.get("anschlusspreis") is None else b["anschlusspreis"]
            ),
            aktionen=_aktionen_text(b.get("aktionen")),
            quelle_url=b.get("quelle_url", ""),
            abgerufen_am=b.get("abgerufen_am", ""),
        )
        zeilen.append(zeile)
    ziel = root / "outputs" / "poc-daten"
    ziel.mkdir(parents=True, exist_ok=True)
    pfad = ziel / "tabelle-alle.csv"
    with pfad.open("w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    return pfad
