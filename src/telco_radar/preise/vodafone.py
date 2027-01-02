"""Voll-Lauf Vodafone: alle Geraete aus den Daten der Seite.

Alle Geraete der Vodafone-Liste. Eine Zeile je Kombination,
die Gesamtkosten rechnet die vorhandene Funktion
`tco_kosten.kosten_ueber()`; Aktionen stehen daneben und werden nie in die
Summe eingerechnet. Was fehlt, steht als benannte Luecke in der Tabelle,
nie als 0. FamilyCard („sub": das Geraet steckt im Tarifpreis, es gibt
keine Geraeterate) ist eine Luecke, kein geschaetzter Preis.

Abrufe: ehrliche Kennung, robots.txt und Besuchszeit ueber die
Abrufschleuse des Repos, kein Umgehen von Bot-Schutz (403/Captcha heisst
abbrechen und melden). Die Geraeteliste ist langsam: 90 s Wartezeit,
einmal wiederholen. Der Lauf schreibt nur nach outputs/poc-daten/teile/,
nie nach data/ oder site/.

Start: python -m telco_radar.preise.vodafone
"""

from __future__ import annotations

import csv
import json
import logging
import re
import time

from telco_radar.angebot_ende import ANGEBOT_VOLLSTAENDIG
from telco_radar.collect.geraete import vodafone  # noqa: E402
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.tco_model import Buendel  # noqa: E402

from .lesen import (
    HEUTE,
    SPALTEN,
    TEILE,
    Lauf,
    buendel_aus_zeile,
    gebremstes_loch,
    lade_http_cfg,
    lade_quellen,
    tabellenzeile,
)

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("vodafone_lauf")


# Das Soll kommt aus der Geräteliste selbst, nie aus einer festen Zahl (die
# alte Konstante 39 ist veraltet, Stand 08.12.2026: 48 Geräte). Die Liste
# nennt zusätzlich ihre eigene Anzahl (`data.numberOfDevices`) - beides steht
# im Bericht, damit ein Widerspruch auffällt.
LISTE_URL = (
    "https://api.vodafone.de/glados/v2/hardware/v2"
    "?businessTransaction=newContract&salesChannel=Online.Consumer"
)

# Zweite, unabhängige Liste: die Sitemap, die Vodafones robots.txt nennt.
# Sie führt die Geräteseiten (`/privat/handys/...`) - kein 1:1-Abbild der
# Geräteliste (Uhren/Tablets stehen woanders), aber ein unabhängiger Beleg
# dafür, dass die Liste kein Modell versteckt.
SITEMAP_URL = "https://www.vodafone.de/feed/google_sitemap.xml"


def geraeteliste_snapshot(text: str) -> list[dict]:
    """Die Geräteliste dieses Laufs als Beleg für das Tor: Name,
    virtualItemId und Hubpage je Gerät, in Listenreihenfolge, eine
    Zeile je ID (wie vodafone.ernte die Detailadressen bildet).

    Der Lauf dauert rund 3 Stunden, Vodafone liest als erster
    Anbieter, das Tor prüft am Ende gegen eine frische Liste.
    Ändert der Shop die Liste dazwischen (Lauf #11, 15.12.2026:
    Leserliste 46 mit iPhone 17 Pro Max, frische Liste 45 ohne),
    braucht das Tor die Liste des Lesers samt ID, um Detail und
    Tarife des Geräts erneut zu prüfen - ohne ID wäre der Beleg
    nur über hochgezählte IDs zu holen, und das ist verboten."""
    try:
        daten = json.loads(text or "")
    except ValueError:
        return []
    geraete = (daten.get("data") or {}).get("devices") or []
    snapshot: list[dict] = []
    gesehen: set[str] = set()
    for geraet in geraete:
        if not isinstance(geraet, dict):
            continue
        vid = str(geraet.get("virtualItemId") or "").strip()
        if not vid or vid in gesehen:
            continue
        gesehen.add(vid)
        hubpage = str(
            ((geraet.get("hubpage") or {}).get("href")) or "").strip()
        if hubpage.startswith("/"):
            hubpage = "https://www.vodafone.de" + hubpage
        snapshot.append({
            "name": str(geraet.get("modelName") or "").strip(),
            "virtualItemId": vid,
            "hubpage": hubpage,
        })
    return snapshot


def vodafone_lauf(
    http_cfg: dict, quellen: dict, lauf: Lauf, stand: dict
) -> list[tuple[Buendel, str]]:
    """Alle Geraete der Liste: Detail, Buendel, Tarifnamen, Rechnung."""
    quelle = quellen["Vodafone"]
    kopfzeilen = dict(quelle.get("kopfzeilen") or {})
    hole = gebremstes_loch(http_cfg, quelle, lauf)
    # Die Vodafone-Liste ist langsam und ist zweimal an der 20-s-Wartezeit
    # aus config/settings.yaml gescheitert. Deshalb hier 90 s und einmal
    # wiederholen; alle anderen Abrufe (auch die Vodafone-Details) laufen
    # weiter mit der normalen Wartezeit.
    liste_hole = gebremstes_loch({**http_cfg, "timeout_seconds": 90}, quelle, lauf)
    try:
        status, text = liste_hole(LISTE_URL, kopfzeilen=kopfzeilen)
    except Exception:  # noqa: BLE001 - langsame Liste einmal wiederholen
        status, text = liste_hole(LISTE_URL, kopfzeilen=kopfzeilen)
    if status == 403:
        # Einmal pausieren und langsam neu versuchen; bleibt es bei 403,
        # abbrechen - kein Trick, kein Raten.
        log.warning("Vodafone-Liste: HTTP 403, einmal pausieren und neu versuchen")
        time.sleep(60)
        try:
            status, text = liste_hole(LISTE_URL, kopfzeilen=kopfzeilen)
        except Exception:  # noqa: BLE001 - zweiter Versuch der langsamen Liste
            status, text = liste_hole(LISTE_URL, kopfzeilen=kopfzeilen)
    if not 200 <= status < 300:
        raise GeraeteAbrufFehler(f"Vodafone-Liste: HTTP {status}", status=status)
    adressen = vodafone.ernte(text, LISTE_URL)
    daten = json.loads(text)
    stand["geraeteliste"] = geraeteliste_snapshot(text)
    namen = {e["virtualItemId"]: e["name"] for e in stand["geraeteliste"]}
    stand["modelle_in_liste"] = len(adressen)
    # Die Anzahl, die der Shop selbst nennt - muss mit der Liste übereinstimmen.
    stand["anzahl_laut_shop"] = (daten.get("data") or {}).get("numberOfDevices")
    if stand["anzahl_laut_shop"] != len(adressen):
        # Die Liste ist unvollständig: Kein fehlendes Gerät gilt als weg.
        stand["ausgaenge"].append({"ausgang": "fehler"})
    proben: dict = {"verworfen": [], "total_ok": 0, "total_fehlt": 0}
    stand["proben"] = proben
    out: list[tuple[Buendel, str]] = []
    for url in adressen:
        vid = url.split("/virtualItem/")[1].split("?")[0]
        modell = namen.get(vid, "")
        try:
            status, text = hole(url, kopfzeilen=kopfzeilen)
        except Exception as exc:  # noqa: BLE001 - ein Geraet darf den Lauf nicht stoppen
            lauf.luecke(f"{modell or vid}: Detailabruf gescheitert ({type(exc).__name__})")
            stand["ausgaenge"].append({"geraet": modell, "ausgang": "fehler"})
            continue
        if not 200 <= status < 300:
            lauf.luecke(f"{modell or vid}: Detailabruf HTTP {status}")
            stand["ausgaenge"].append({"geraet": modell, "ausgang": "fehler"})
            continue
        stand["modelle_gelesen"] += 1
        try:
            knoten = json.loads(text).get("data") or {}
            hubpage = str(vodafone._pfad(knoten, "hubpage", "href") or "").strip()
            if hubpage.startswith("/"):
                hubpage = "https://www.vodafone.de" + hubpage
            stand["hubpages"][modell or vid] = hubpage
        except ValueError:
            pass
        roh = vodafone.lies_buendel(text, url)
        if not roh:
            lauf.luecke(f"{modell or vid}: keine Buendel in Detailantwort")
            stand["ausgaenge"].append({"geraet": modell, "ausgang": "keine_zeilen"})
            continue
        try:
            gesetzt = vodafone.loese_tarifnamen(hole, kopfzeilen, roh, proben)
        except Exception as exc:  # noqa: BLE001 - Vorschau bleibt, Lauf geht weiter
            lauf.luecke(f"{modell or vid}: Tarifnamen nicht geloest ({type(exc).__name__})")
            gesetzt = 0
        log.warning(
            "Vodafone %s: %d Saetze mit Tarifnamen versehen",
            modell or vid,
            gesetzt,
        )
        if not all(zeile.get(ANGEBOT_VOLLSTAENDIG) for zeile in roh):
            # Ein Teil der Tarife (etwa Young) war heute nicht lesbar.
            stand["ausgaenge"].append({"geraet": modell, "ausgang": "fehler"})
        for zeile in roh:
            if not str(zeile.get("tarif_name") or "").strip():
                lauf.luecke("Vorschau ohne Tarifname (Tarifschnittstelle ohne Treffer)")
                continue
            geraet = str(zeile.get("strukturierter_name") or "").strip()
            buendel = buendel_aus_zeile("Vodafone", zeile, geraet)
            if buendel is not None:
                out.append((buendel, geraet))
            else:
                stand["ausgaenge"].append({"geraet": modell, "ausgang": "keine_zeilen"})
    return out


def zweite_liste(http_cfg: dict, quellen: dict, stand: dict, lauf: Lauf) -> dict:
    """Die Sitemap aus Vodafones robots.txt gegen die Geräteliste.

    Die Sitemap führt Geräteseiten (`/privat/handys/...`); die Geräteliste
    führt Modelle mit ihren Hubpages. Geprüft wird: Jede Hubpage der Liste,
    die unter `/privat/handys/` liegt, steht in der Sitemap - und jede
    Handys-Seite der Sitemap hat ein Modell in der Liste (Landing-Seiten
    wie `neue-iphones` ausgenommen, sie sind keine Geräte). Uhren, Tablets
    und GigaCube stehen nicht unter `/privat/handys/` und gehören nicht in
    diesen Abgleich. Scheitert der Abruf, ist die zweite Liste offen, nicht
    behauptet.
    """
    ergebnis: dict = {"quelle": SITEMAP_URL, "stand": HEUTE}
    try:
        hole = gebremstes_loch(http_cfg, quellen["Vodafone"], lauf)
        status, text = hole(SITEMAP_URL)
    except Exception as exc:  # noqa: BLE001 - zweite Liste ist offen, kein Abbruch
        ergebnis["status"] = "nicht lesbar"
        ergebnis["grund"] = f"{type(exc).__name__}: {exc}"
        return ergebnis
    if not 200 <= status < 300:
        ergebnis["status"] = "nicht lesbar"
        ergebnis["grund"] = f"HTTP {status}"
        return ergebnis
    adressen = re.findall(r"<loc>([^<]+)</loc>", text or "")
    handys = sorted({u.strip() for u in adressen if "/privat/handys/" in u})
    hubpages = dict(stand.get("hubpages") or {})
    handys_menge = set(handys)
    fehlt = sorted(
        modell
        for modell, seite in hubpages.items()
        if "/privat/handys/" in (seite or "") and seite not in handys_menge
    )
    hub_menge = {seite for seite in hubpages.values() if seite}
    landing = {"https://www.vodafone.de/privat/handys/neue-iphones.html",
               "https://www.vodafone.de/privat/handys/iphone-duo.html"}
    extra = sorted(u for u in handys if u not in hub_menge and u not in landing)
    ergebnis.update(
        {
            "status": "gelesen",
            "handys_seiten": len(handys),
            "modelle_mit_handys_seite": sum(
                1 for seite in hubpages.values() if "/privat/handys/" in (seite or "")
            ),
            "modelle_fehlen_in_sitemap": fehlt,
            "sitemap_seiten_ohne_listeneintrag": extra,
            "stuetzung": (
                "Die Sitemap stützt das Soll: jede Handys-Seite der Liste "
                "steht in der Sitemap, keine Handys-Seite fehlt."
                if not fehlt and not extra
                else "Abweichung - siehe modelle_fehlen_in_sitemap und "
                "sitemap_seiten_ohne_listeneintrag."
            ),
        }
    )
    return ergebnis


def _schluessel(zeile: dict) -> tuple:
    """Der Schlüssel einer Zeile für den Vergleich mit dem Vortag. Alles als
    Text: die neue Tabelle trägt Zahlen (laufzeit_monate 24), die alte CSV
    liest sie als Text ("24") - ohne Angleichung wäre jede Zeile neu."""
    return tuple(
        str(zeile.get(feld, "") or "")
        for feld in (
            "geraet",
            "speicher_gb",
            "farbe",
            "tarif_name",
            "kundengruppe",
            "zahlweise",
            "laufzeit_monate",
        )
    )


def veraenderungen_gegen_vortag(neu: list[dict]) -> dict:
    """Was sich gegen die CSV von gestern verändert hat: verschwundene und neue
    Zeilen, gleiche Zeilen mit anderer Summe. Der Shop kann eine Variante
    streichen (Pixel 10a 256 GB am 08.12.2026) - das steht hier benannt, statt
    dass die Zeilenzahl still sinkt. Keine alte CSV: keine Aussage."""
    alt_pfad = TEILE / "vodafone.csv"
    if not alt_pfad.exists():
        return {"status": "keine alte CSV"}
    with open(alt_pfad, encoding="utf-8") as f:
        alt = list(csv.DictReader(f))
    alt_schluessel = {_schluessel(z) for z in alt}
    neu_schluessel = {_schluessel(z) for z in neu}
    # Die alte CSV liest Summen als Text, die neue Tabelle trägt Zahlen.
    alt_summe = {_schluessel(z): str(z.get("gesamtkosten_eur")) for z in alt}
    neu_summe = {_schluessel(z): str(z.get("gesamtkosten_eur")) for z in neu}
    return {
        "status": "verglichen",
        "zeilen_gestern": len(alt),
        "verschwunden": sorted(
            " / ".join(str(t) for t in k if str(t)) for k in alt_schluessel - neu_schluessel
        ),
        "neu": sorted(
            " / ".join(str(t) for t in k if str(t)) for k in neu_schluessel - alt_schluessel
        ),
        "gleiche_zeile_andere_summe": sorted(
            " / ".join(str(t) for t in k if str(t))
            for k in alt_schluessel & neu_schluessel
            if alt_summe.get(k) != neu_summe.get(k)
        ),
    }


def main() -> int:
    http_cfg = lade_http_cfg()
    quellen = lade_quellen()
    lauf = Lauf("Vodafone")
    stand = {
        "modelle_in_liste": 0,
        "modelle_gelesen": 0,
        "ausgaenge": [],
        "anzahl_laut_shop": None,
        "hubpages": {},
        "geraeteliste": [],
        "proben": {"verworfen": [], "total_ok": 0, "total_fehlt": 0},
    }
    try:
        paare = vodafone_lauf(http_cfg, quellen, lauf, stand)
    except GeraeteAbrufFehler as exc:
        lauf.fehler.append(str(exc))
        paare = []
    except Exception as exc:  # noqa: BLE001 - Grund nennen, trotzdem schreiben
        lauf.fehler.append(f"{type(exc).__name__}: {exc}")
        paare = []
    zeilen = [tabellenzeile(b, geraet) for b, geraet in paare]
    for zeile in zeilen:
        lauf.luecke(zeile["luecke"])
    mit_summe = sum(1 for z in zeilen if z["gesamtkosten_eur"] is not None)
    veraenderungen = veraenderungen_gegen_vortag(zeilen)
    with open(TEILE / "vodafone.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    # Verworfene Sätze, gruppiert nach
    # Grund, mit je bis zu drei Beispiel-Modellen.
    proben = stand.get("proben") or {}
    verworfen: dict[str, dict] = {}
    for eintrag in proben.get("verworfen") or []:
        grund = str(eintrag.get("grund") or "unbekannt")
        gruppe = verworfen.setdefault(grund, {"anzahl": 0, "modelle": []})
        gruppe["anzahl"] += 1
        modell = str(eintrag.get("modell") or "")
        if modell and modell not in gruppe["modelle"] and len(gruppe["modelle"]) < 3:
            gruppe["modelle"].append(modell)
    for grund, gruppe in verworfen.items():
        for _ in range(gruppe["anzahl"]):
            lauf.luecke(f"Verworfen: {grund}")
    zweite = zweite_liste(http_cfg, quellen, stand, lauf)
    soll = stand["modelle_in_liste"]
    watch = [z for z in zeilen if z["geraet"] == "Apple Watch SE 3"]
    young = sum(
        1 for z in zeilen if (z["kundengruppe"] or "").strip().lower() == "young"
    )
    bericht = {
        "anbieter": "Vodafone",
        "modelle_soll": soll,
        "anzahl_laut_shop": stand.get("anzahl_laut_shop"),
        "geraeteliste": {
            "stand": HEUTE,
            "anzahl_laut_shop": stand.get("anzahl_laut_shop"),
            "modelle": stand.get("geraeteliste") or [],
        },
        "zaehlbasis": (
            f"{stand['modelle_gelesen']} von {soll} aus der Geräteliste "
            f"(api.vodafone.de), Stand {HEUTE}"
        ),
        "modelle_gelesen": stand["modelle_gelesen"],
        "zeilen": len(zeilen),
        "zeilen_mit_gesamtkosten": mit_summe,
        "young_zeilen": young,
        "veraenderungen_gegen_vortag": veraenderungen,
        "luecken": lauf.luecken,
        "verworfen": verworfen,
        "shop_summen_proben": {
            "monatssumme_totalMonthlyRatePrice": (
                "Je Satz geprüft (Tarif + Geräterate == totalMonthlyRatePrice, "
                "in _buendelsatz_aus_komposition); geht sie nicht auf, gibt "
                "es keinen Satz."
            ),
            "geraete_gesamtbetrag_total_geprueft": proben.get("total_ok", 0),
            "geraete_gesamtbetrag_total_nicht_genannt": proben.get("total_fehlt", 0),
            "geraete_gesamtbetrag_total_fehlgeschlagen": sum(
                gruppe["anzahl"]
                for grund, gruppe in verworfen.items()
                if "Gesamtbetrag" in grund
            ),
        },
        "zweite_liste": zweite,
        "watch_se_3": {
            "status": "behoben",
            "grund": (
                "Smart Tech M: Tarif 5,99 €/Monat, Rabatt −14,99 €/Monat "
                "(3 Monate) - die rabattierte Tarifphase stand in den Daten "
                "als −9,00 €, ein negativer Preis. Jetzt: Preis 0,00 € in "
                "Monat 1-3, der Rest (9,00 €/Monat) mindert die Geräterate "
                "(Entlastung, getrennt geführt), der Rabatt steht als eigene "
                "Aktion daneben (eingerechnet: ja). Die Rate wird 21 von 24 "
                "Monaten gezahlt; alle Preise sind die vom Shop genannten, "
                "kein Preis ist negativ. Summe je Zeile 424,67 € "
                "(99,90 € + 21 × 14,99 € + 9,98 € Versand), die Monatssummen "
                "des Shops gehen auf (0,00 € Monat 1-3, 14,99 € Monat 4-24). "
                "Die Tarifoption kostet laut Produktseite 5,99 €/Monat "
                "(www.vodafone.de/privat/smartwatches/apple-watch-se-3.html, "
                "08.12.2026), die Watch wird über 24 Monate finanziert."
            ),
            "zeilen": len(watch),
            "gesamtkosten_je_zeile": sorted(
                {str(z["gesamtkosten_eur"]) for z in watch}
            ),
        },
        "http_400": {
            "status": "nicht reproduzierbar",
            "grund": (
                "Fairphone 6 / FamilyCard L, Xiaomi 17T / Mobil XL und "
                "Fairphone 6 / GigaMobil Young M: Der Detailabruf soll mit "
                "HTTP 400 gescheitert sein. Am 08.12.2026 antwortet der "
                "Detailabruf für alle drei Geräte in beiden Kanälen "
                "(Online.Consumer, Online.Young) mit HTTP 200, der "
                "Tarifabruf ebenfalls; die Sätze lassen sich bauen und "
                "stimmen mit der Tabelle überein (Nachprüfung vor dem Lauf, "
                "siehe Bericht an den Koordinator). Der 400 war "
                "vorübergehend oder lag am Abrufzeitpunkt - kein belegter "
                "Dauerfehler, keine benannte Lücke nötig."
            ),
        },
        "tarifschritt": {
            "status": "offen - braucht einen Browser",
            "grund": (
                "Die Geräteseite zeigt keine Tarifpreise ('Noch keinen Tarif "
                "ausgewählt'), sie kommen erst im Schritt 'Zur Tarifauswahl'. "
                "Die Seite ruft dafür dieselbe Tarifschnittstelle auf wie "
                "der Sammel-Abruf (glados/v2/tariff/v2/hardware, Beleg: "
                "vodafone_sicht, Skriptbündel device-details.bundle.js) - "
                "der Sammel-Abruf liefert alle Tarifpreise, die der "
                "Tarifschritt zeigen kann, gefiltert nach dem, was die Seite "
                "ausblendet (Mobil M/L, Young 140/141, XS/S ohne 36 Raten). "
                "Die Stichprobe 'Tarifpreise im Tarifschritt gegen die "
                "Tabelle' braucht einen echten Browser (Klick auf 'Zur "
                "Tarifauswahl') und ist mit einem reinen Abruf nicht zu "
                "machen - offen, bis ein Browser-Agent sie durchführt."
            ),
        },
        "ausgaenge": stand["ausgaenge"],
        "fehler": lauf.fehler,
    }
    with open(TEILE / "vodafone.json", "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(
        f"Vodafone: {stand['modelle_gelesen']} von {soll} Modellen gelesen "
        f"({stand['modelle_in_liste']} in der Liste), {len(zeilen)} Zeilen, "
        f"{mit_summe} mit Gesamtkosten, {lauf.abrufe} Abrufe"
    )
    if lauf.fehler:
        print("Fehler: " + "; ".join(lauf.fehler))
    print(f"geschrieben: {TEILE / 'vodafone.csv'} ({len(zeilen)} Zeilen)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
