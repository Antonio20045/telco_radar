"""Die neue Preis-Tabelle als Bündel-Quelle der Geräteseite.

Die Hauptansicht („Gerät mit Tarif und Finanzierung“) las bis 12.12.2026
den alten Bestand `data/state/geraete_tco.json`, den nur die alte
Klick-Methode schrieb. Der Tageslauf schreibt aber die Tabelle
`outputs/poc-daten/tabelle-alle.csv` (Tor-geprüft) - die neuen Preise
erreichten die Hauptansicht nie, die Seite zeigte den Messstand des
alten Bestands, und die Deploy-Prüfung stoppte die Veröffentlichung zu
Recht („geraete.html traegt <heute> nicht“).

Dieser Adapter ist die eine Übersetzung an der Ansichts-Grenze:
Raten-Zeilen der Tabelle werden Bündel-Sätze in der Form, die
`geraete_tco_view` und die nachgelagerten Module erwarten. Gerechnet
wird hier nichts - die Gesamtkosten rechnet wie überall nur
`tco_kosten.kosten_ueber()` aus den gemessenen Bausteinen; dieselbe
Regel, mit der die Tabelle gebaut und vom Tor geprüft wurde (an der
Tabelle vom 09.12.2026 nachgemessen: 7.593 von 7.593 Zeilen mit Summe
treffen die Tabellen-Summe auf den Cent, die eine Lücken-Zeile bleibt
Lücke). Einmalzahlungs-Zeilen gehören nicht hierher, sie zeigt die
zweite Ansicht (`geraete_einmal`).

Modell-Identität kommt aus der Tabelle selbst (Gerätename + Speicher),
nicht aus dem alten Listungs-Bestand: nur 111 von 339 Tabellen-SKUs
stehen dort, und nur 219 lösen über das SKU-Präfix im Katalog auf -
der Rest wäre still aus der Hauptansicht gefallen. Der handgepflegte
Katalog bleibt Anreicherung (Segment, Generation, Schreibweisen):
trifft ein Tabellen-Name genau einen Katalog-Eintrag, gilt dessen
`device_id`; sonst entsteht ein eigener Eintrag aus dem Tabellen-Namen
(`katalog_zusaetze`), damit jede Zeile unter ihrem echten Namen steht
statt unter einem Slug oder gar nicht. Zwei Schreibweisen desselben
Geräts („Fairphone 6+“ / „Fairphone (Gen. 6+)“) werden nicht
zusammengelegt - das entscheidet kein Adapter.

Was die Tabelle nicht hergibt, wird nicht erfunden: keine
SIM-only-Referenzen, keine Klick-Erfassung, keine Historie. Die Seite
nennt diese Lücken über ihre bestehenden Leerzustände. Das Datenvolumen
je Tarif, aus dem die Tarifstufe folgt, ergänzt `geraete_datenvolumen`.

Zwei Angaben stehen in der Tabelle, ohne als eigenes Feld dazustehen,
und werden hier an der Grenze abgeleitet, nicht erfunden: der
o2-Plus-Abstand (`plus_vorteil`, Regel wie `tco_plus.vermerke` -
Plus- und Nicht-Plus-Zeile stehen nebeneinander in der Tabelle) und
mehrere Aktionen je Zeile (eine je Zeile der Aktions-Spalte, siehe
`_aktionen`).
"""

from __future__ import annotations

import csv
import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ..analyze.geraete_pruefstatus import ist_bedingter_tarif
from ..geraete_model import (
    Geraet,
    device_id as _device_id,
    normalisiere,
    zustand_aus_titel,
)
from ..tco_plus import ohne_merkmal
from ..tco_schluessel import buendel_id
from .geraete_einmal import ZAHLWEISE_EINMAL, tabelle_pfad

log = logging.getLogger(__name__)

# Hersteller aus dem ersten Wort des Tabellen-Namens. Erweitert
# `geraete_einmal.hersteller_von` um die Namen, die ohne Marke im
# Tabellen-Namen stehen (iPhone/iPad sind Apple, GigaCube Vodafone).
_HERSTELLER = {
    "apple": "Apple",
    "iphone": "Apple",
    "ipad": "Apple",
    "samsung": "Samsung",
    "google": "Google",
    "xiaomi": "Xiaomi",
    "motorola": "Motorola",
    "fairphone": "Fairphone",
    "nothing": "Nothing",
    "leica": "Leica",
    "honor": "HONOR",
    "oneplus": "OnePlus",
    "realme": "realme",
    "hmd": "HMD",
    "telekom": "Telekom",
    "vodafone": "Vodafone",
    "gigacube": "Vodafone",
}

_PHASEN_RE = re.compile(r"Monat (\d+)-(\d+|offen):\s*([\d.]+)")
_AKTION_RE = re.compile(
    r"^(\w+) \(([\d.]+) EUR, eingerechnet: (ja|nein)"
    r"(?:, gültig bis: (\d{4}-\d{2}-\d{2}))?"
    r"(?:, Quelle: (\S+))?\): (.*)$",
    re.S,
)
# Trenner mehrerer Aktionen in einer Zelle: der Zeilenumbruch vor dem
# nächsten Aktions-Kopf. Ein Umbruch IN einer Bedingung trennt nicht,
# und die echte Tabelle (eine Aktion je Zeile, Bedingung kann „; "
# enthalten) bleibt unverändert lesbar.
_AKTION_TRENNER_RE = re.compile(
    r"\n(?=\w+ \([\d.]+ EUR, eingerechnet: (?:ja|nein)"
    r"(?:, gültig bis: \d{4}-\d{2}-\d{2})?"
    r"(?:, Quelle: \S+)?\): )"
)
_SPEICHER_RE = re.compile(r"(\d+)\s*gb")


@dataclass
class Tabellenstand:
    """Was die Hauptansicht aus der Tabelle braucht - oder der benannte Fehler."""

    buendel: list = field(default_factory=list)
    eintraege: list = field(default_factory=list)
    katalog_zusaetze: list = field(default_factory=list)
    updated: str = ""
    lesbar: bool = False
    fehler: str = ""
    zeilen: int = 0
    verworfen: int = 0


def _zahl(wert) -> float | None:
    try:
        if wert is None or str(wert).strip() == "":
            return None
        return float(str(wert).strip())
    except (TypeError, ValueError):
        return None


def _ganz(wert) -> int | None:
    zahl = _zahl(wert)
    return int(zahl) if zahl is not None else None


def _tokens(name: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9+]+", (name or "").lower()) if t]


def _namensschluessel(name: str, strippen: bool = False) -> str:
    """Vergleichsschlüssel eines Gerätenamens für den Katalog-Abgleich.

    `strippen` nimmt Zustands- und Speicherwörter heraus („(gebraucht)“,
    „256GB“, „Enterprise Edition“ -> „ee“), damit eine Gebraucht-Zeile
    denselben Katalog-Eintrag trifft wie das Neugerät; der Zustand steht
    am Bündel, nicht in der Modell-Identität. „5G“ bleibt stehen:
    „Galaxy A17 5G“ ist nicht ohne Beleg „Galaxy A17“.
    """
    teile = _tokens(name)
    if strippen:
        raus = {"gebraucht", "erneuert", "basic", "premium"}
        teile = [t for t in teile if t not in raus]
        neu: list[str] = []
        i = 0
        while i < len(teile):
            if re.fullmatch(r"\d+gb", teile[i]):
                i += 1
                continue
            if teile[i].isdigit() and i + 1 < len(teile) and teile[i + 1] == "gb":
                i += 2
                continue
            neu.append(teile[i])
            i += 1
        teile = " ".join(neu).replace("enterprise edition", "ee").split()
    return "".join(teile)


def _katalog_index(katalog) -> dict[str, set]:
    index: dict[str, set] = defaultdict(set)
    for g in getattr(katalog, "geraete", []) or []:
        namen = [f"{g.hersteller} {g.modell}", g.modell]
        for alias in g.aliase or []:
            namen += [alias, f"{g.hersteller} {alias}"]
        for name in namen:
            index[_namensschluessel(name)].add(g.device_id)
            index[_namensschluessel(name, strippen=True)].add(g.device_id)
    return index


def _katalog_treffer(index: dict[str, set], geraet: str) -> str:
    """Die eine Katalog-`device_id` zu diesem Namen - oder "".

    Erst der genaue Name, dann der gestrippte; mehrdeutig heißt kein
    Treffer (nie raten, welches Gerät gemeint ist).
    """
    for strippen in (False, True):
        treffer = index.get(_namensschluessel(geraet, strippen), set())
        if len(treffer) == 1:
            return next(iter(treffer))
        if len(treffer) > 1:
            return ""
    return ""


def hersteller_und_modell(geraet: str) -> tuple[str, str]:
    """(Hersteller, Modellname) aus dem Tabellen-Namen.

    Der Modellname ist der Tabellen-Name ohne vorangestellte Marke
    („Samsung Galaxy A17 5G“ -> „Galaxy A17 5G“); ohne bekannte Marke
    bleibt der Name ganz stehen und der Hersteller leer.
    """
    name = (geraet or "").strip()
    teile = name.split(None, 1)
    if not teile:
        return "", ""
    hersteller = _HERSTELLER.get(_tokens(teile[0])[0] if _tokens(teile[0]) else "", "")
    if not hersteller:
        return "", name
    if len(teile) == 2 and _tokens(teile[0])[0] not in ("iphone", "ipad", "gigacube"):
        return hersteller, teile[1].strip()
    return hersteller, name


def _speicher(zeile: dict) -> int | None:
    """Speicherstufe der Zeile; steht sie nur im Namen, von dort (belegt)."""
    speicher = _ganz(zeile.get("speicher_gb"))
    if speicher is not None:
        return speicher
    treffer = _SPEICHER_RE.search((zeile.get("geraet") or "").lower())
    return int(treffer.group(1)) if treffer else None


def _phasen(text: str, quelle_url: str, abgerufen_am: str) -> list[dict]:
    """„Monat 1-24: 21.45; Monat 25-offen: 31.95“ als Phasen-Sätze.

    Der Beleg ist die Zeile selbst: ihre `tarif_phasen`-Angabe mit der
    Beleg-Adresse der Zeile (`Buendelphase` verlangt einen Beleg, sonst
    fiele die Phase beim Lesen weg und die Summe rechnete flach weiter).
    """
    beleg = f"tarif_phasen der Preis-Tabelle (Stand {abgerufen_am}), {quelle_url}"
    return [
        {
            "von_monat": int(von),
            "bis_monat": None if bis == "offen" else int(bis),
            "betrag": float(betrag),
            "beleg": beleg,
        }
        for von, bis, betrag in _PHASEN_RE.findall(text or "")
    ]


def _aktionen(text: str, quelle_url: str) -> list[dict]:
    """Die Aktions-Spalte der Tabelle als Aktions-Sätze.

    Form je Aktion: „wechselbonus (50.00 EUR, eingerechnet: nein):
    <Bedingung>“, optional „, gültig bis: JJJJ-MM-TT“ und „, Quelle:
    <Adresse>“ vor der schließenden Klammer (die echte Tabelle nennt
    beides bisher nicht - ohne Datum bleibt `gueltig_bis` leer, nicht
    geraten). Mehrere Aktionen einer Zeile stehen je auf einer eigenen Zeile
    der Zelle (Zeilenumbruch als Trenner, `_AKTION_TRENNER_RE`); die
    echte Tabelle trägt eine Aktion je Zeile und bleibt unverändert
    lesbar, auch wenn ihre Bedingung „; “ enthält. Was nicht in
    dieser Form steht, fällt mit Protokoll weg - eine unlesbare
    Aktion darf keinen gemessenen Preis kosten, und erfunden wird
    keine. Quelle ist die eigene Beleg-Adresse der Aktion, wo die
    Zelle sie nennt, sonst die Beleg-Adresse der Zeile - nie eine
    andere: eine erfundene Adresse im Beleg wäre eine Unwahrheit.
    """
    text = (text or "").strip()
    if not text:
        return []
    aktionen = []
    for teil in _AKTION_TRENNER_RE.split(text):
        treffer = _AKTION_RE.match(teil.strip())
        if treffer is None:
            log.warning(
                "Tabellen-Aktion unlesbar, uebergangen: %r", teil.strip()[:80]
            )
            continue
        art, betrag, eingerechnet, gueltig_bis, quelle, bedingung = (
            treffer.groups()
        )
        aktionen.append(
            {
                "art": art,
                "betrag": float(betrag),
                "eingerechnet": eingerechnet == "ja",
                "bedingung": bedingung.strip(),
                "quelle_url": quelle or quelle_url,
                "gueltig_bis": gueltig_bis or "",
            }
        )
    return aktionen


def _plus_vorteile(buendel: list[dict]) -> None:
    """`plus_vorteil` an den Plus-Sätzen, aus den Tabellenzeilen selbst.

    Dieselbe Regel wie `tco_plus.vermerke` (dort setzte der alte
    Gerätelauf das Feld): Gegenstück ist die Zeile desselben
    Anbieters, derselben SKU, Ratenlaufzeit, desselben Zustands und
    Messtags, deren Tarifname der Plus-Name ohne das Merkmalwort ist
    (`ohne_merkmal`). Der Abstand ist Monatsbetrag (Tarif plus
    Geräterate) des Gegenstücks minus den der Plus-Zeile. Fehlt das
    Gegenstück, ist es mehrdeutig, fehlt ein Monatsbetrag oder ist
    der Abstand nicht positiv, bleibt das Feld `None` - die Seite
    sagt dann „Rabatt nur mit Zweitprodukt“ ohne Betrag.
    """

    def schluessel(satz: dict, name: str) -> tuple:
        return (
            normalisiere(satz["anbieter"]),
            satz["sku_id"],
            satz["laufzeit_monate"],
            satz["zustand"],
            satz["abgerufen_am"],
            " ".join(name.split()),
        )

    def monat(satz: dict) -> float | None:
        if satz["tarif_monatlich"] is None or satz["geraet_monatsrate"] is None:
            return None
        return float(satz["tarif_monatlich"]) + float(satz["geraet_monatsrate"])

    gegenstuecke: dict[tuple, list[dict]] = defaultdict(list)
    for satz in buendel:
        if not ist_bedingter_tarif(satz["anbieter"], satz["tarif_name"]):
            gegenstuecke[schluessel(satz, satz["tarif_name"])].append(satz)
    for satz in buendel:
        satz["plus_vorteil"] = None
        if not ist_bedingter_tarif(satz["anbieter"], satz["tarif_name"]):
            continue
        ziel = schluessel(
            satz, ohne_merkmal(satz["anbieter"], satz["tarif_name"])
        )
        kandidaten = gegenstuecke.get(ziel, [])
        if len(kandidaten) != 1:
            continue
        eigen, gegen = monat(satz), monat(kandidaten[0])
        if eigen is None or gegen is None:
            continue
        betrag = round(gegen - eigen, 2)
        if betrag > 0:
            satz["plus_vorteil"] = betrag


def _kundengruppe(wert: str) -> str | None:
    gruppe = (wert or "").strip().lower()
    return gruppe if gruppe and gruppe != "standard" else None


def lies(repo_wurzel, katalog) -> Tabellenstand:
    """Die Raten-Zeilen der Tabelle als Bündel-Sätze plus Listungs-Ersatz.

    `eintraege` ist je (Anbieter, SKU) eine Zeile in Listungs-Form -
    nur die Felder, die die Tabelle belegt (Gerät, Speicher, Farbe,
    Zustand, Beleg-Adresse, Abrufdatum); kein Barpreis, den die Tabelle
    nicht misst. Fehlt die Tabelle oder ist sie unlesbar, ist der Stand
    leer und `fehler` nennt den Grund - nie der alte Bestand als Ersatz.
    """
    return _lies_datei(tabelle_pfad(repo_wurzel), katalog)


def fruehere_tage(repo_wurzel, katalog, vor: str) -> tuple[list[dict], list[str]]:
    """(Bündel-Sätze mit Messtag vor `vor`, Fehler je unlesbarem Tag).

    Der Tageslauf bewahrt seine Tabelle unter `verlauf/<Messtag>.csv` auf. Ein
    Tag ohne Datei hatte keinen Lauf und bleibt eine Lücke.
    """
    buendel: list[dict] = []
    fehler: list[str] = []
    for pfad in sorted((tabelle_pfad(repo_wurzel).parent / "verlauf").glob("*.csv")):
        stand = _lies_datei(pfad, katalog)
        buendel += [b for b in stand.buendel if b["abgerufen_am"] < vor]
        if stand.fehler:
            fehler.append(f"Messtag {pfad.stem}: {stand.fehler}")
    return buendel, fehler


def _lies_datei(pfad: Path, katalog) -> Tabellenstand:
    try:
        with pfad.open(newline="", encoding="utf-8") as handle:
            zeilen = [
                z
                for z in csv.DictReader(handle)
                if (z.get("zahlweise") or "").strip() != ZAHLWEISE_EINMAL
            ]
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        return Tabellenstand(
            fehler=(
                "Die Preis-Tabelle konnte nicht gelesen werden "
                f"({pfad}: {getattr(exc, 'strerror', None) or exc})."
            )
        )
    if not zeilen:
        return Tabellenstand(
            fehler="Die Preis-Tabelle enthaelt keine Raten-Zeile."
        )

    index = _katalog_index(katalog)
    bekannte_ids = {
        g.device_id for g in getattr(katalog, "geraete", []) or []
    }
    # Modell-Identität je Tabellen-Name: Katalog-Treffer oder eigener Eintrag.
    device_je_name: dict[str, str] = {}
    zusaetze: dict[str, Geraet] = {}
    speicher_je_device: dict[str, set] = defaultdict(set)
    for zeile in zeilen:
        geraet = (zeile.get("geraet") or "").strip()
        if not geraet:
            continue
        if geraet not in device_je_name:
            treffer = _katalog_treffer(index, geraet)
            if treffer:
                device_je_name[geraet] = treffer
            else:
                hersteller, modell = hersteller_und_modell(geraet)
                device_je_name[geraet] = _device_id(hersteller, modell)
                if device_je_name[geraet] not in bekannte_ids:
                    zusaetze.setdefault(
                        device_je_name[geraet],
                        Geraet(hersteller=hersteller, modell=modell),
                    )
        speicher = _speicher(zeile)
        if speicher is not None:
            speicher_je_device[device_je_name[geraet]].add(speicher)
    for device, geraet in zusaetze.items():
        geraet.speicher = sorted(speicher_je_device.get(device, ()))

    buendel: list[dict] = []
    eintraege: dict[tuple, dict] = {}
    verworfen = 0
    for zeile in zeilen:
        anbieter = (zeile.get("anbieter") or "").strip()
        tarif = (zeile.get("tarif_name") or "").strip()
        geraet = (zeile.get("geraet") or "").strip()
        if not anbieter or not tarif or not geraet:
            verworfen += 1
            continue
        laufzeit = _ganz(zeile.get("laufzeit_monate"))
        kundengruppe = _kundengruppe(zeile.get("kundengruppe") or "")
        zustand = zustand_aus_titel(geraet)
        buendel.append(
            {
                "id": buendel_id(
                    (zeile.get("sku_id") or "").strip(),
                    anbieter,
                    tarif,
                    laufzeit,
                    None,
                    kundengruppe,
                ),
                "sku_id": (zeile.get("sku_id") or "").strip(),
                "anbieter": anbieter,
                "tarif_name": tarif,
                "tarif_id": (zeile.get("tarif_id") or "").strip(),
                "tarif_monatlich": _zahl(zeile.get("tarif_monatlich")),
                "tarif_listenpreis": _zahl(zeile.get("tarif_listenpreis")),
                "tarif_bindung_monate": _ganz(zeile.get("tarif_bindung_monate")),
                "geraet_zuzahlung": _zahl(zeile.get("geraet_zuzahlung")),
                "geraet_monatsrate": _zahl(zeile.get("geraet_monatsrate")),
                "laufzeit_monate": laufzeit,
                "anschlusspreis": _zahl(zeile.get("anschlusspreis")),
                "tarif_phasen": _phasen(
                    zeile.get("tarif_phasen") or "",
                    (zeile.get("quelle_url") or "").strip(),
                    (zeile.get("abgerufen_am") or "").strip(),
                ),
                "aktionen": _aktionen(
                    zeile.get("aktionen") or "",
                    (zeile.get("quelle_url") or "").strip(),
                ),
                "rabatte": [],
                "kundengruppe": kundengruppe,
                "zustand": zustand,
                "quelle_url": (zeile.get("quelle_url") or "").strip(),
                "abgerufen_am": (zeile.get("abgerufen_am") or "").strip(),
                "first_seen": (zeile.get("abgerufen_am") or "").strip(),
                "last_verified": (zeile.get("abgerufen_am") or "").strip(),
            }
        )
        schluessel = (anbieter, (zeile.get("sku_id") or "").strip())
        eintrag = eintraege.get(schluessel)
        if eintrag is None:
            eintraege[schluessel] = {
                "sku_id": schluessel[1],
                "device_id": device_je_name[geraet],
                "speicher_gb": _speicher(zeile),
                "anbieter": anbieter,
                "anbieter_typ": "",
                "netz": (zeile.get("netz") or "").strip(),
                "farbe_roh": (zeile.get("farbe") or "").strip(),
                "farbe_normalisiert": (zeile.get("farbe") or "").strip(),
                "zustand": zustand,
                "status": "aktiv",
                "titel_roh": geraet,
                "quelle_url": (zeile.get("quelle_url") or "").strip(),
                "abgerufen_am": (zeile.get("abgerufen_am") or "").strip(),
            }
        elif (zeile.get("abgerufen_am") or "") > eintrag["abgerufen_am"]:
            eintrag["abgerufen_am"] = (zeile.get("abgerufen_am") or "").strip()

    if verworfen:
        log.warning(
            "Preis-Tabelle: %d Raten-Zeilen ohne Anbieter/Tarif/Geraet verworfen",
            verworfen,
        )
    if not buendel:
        # Zeilen da, aber keine lesbare Raten-Zeile (falsche Kopfzeile,
        # abgebrochener Schreibvorgang): benannt unlesbar statt
        # lesbar-leer - sonst sähe eine kaputte Datei aus wie eine
        # leere Datenlage (Fehlerklasse B6).
        return Tabellenstand(
            fehler=(
                "Die Preis-Tabelle enthaelt keine lesbare Raten-Zeile "
                f"({verworfen} von {len(zeilen)} Zeilen ohne "
                "Anbieter/Tarif/Geraet)."
            ),
            zeilen=len(zeilen),
            verworfen=verworfen,
        )
    _plus_vorteile(buendel)
    # Nur lesbare ISO-Tage zählen als Messstand - ein unlesbares Datum
    # darf den Stichtag nicht nach oben ziehen (fail-closed).
    tage = [
        b["abgerufen_am"]
        for b in buendel
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", b["abgerufen_am"] or "")
    ]
    return Tabellenstand(
        buendel=sorted(buendel, key=lambda b: (b["anbieter"], b["id"])),
        eintraege=sorted(
            eintraege.values(), key=lambda e: (e["anbieter"], e["sku_id"])
        ),
        katalog_zusaetze=sorted(zusaetze.values(), key=lambda g: g.device_id),
        updated=max(tage, default=""),
        lesbar=True,
        zeilen=len(zeilen),
        verworfen=verworfen,
    )
