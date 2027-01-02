"""Liest eine Telekom-Produktseite: Raten, Einmalpreis und Varianten je Tarif.

Die Preise kommen aus `window.__INITIAL_STATE__` der Seite. Geladen werden die
Seiten in `telekom_browser`. Was fehlt, steht als benannte Luecke in der
Tabelle, nie als 0.
"""

from __future__ import annotations

import logging
import re
import time

from telco_radar.collect.geraete import telekom  # noqa: E402
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.geraete_model import sku_id  # noqa: E402
from telco_radar.tarif_model import Preisphase  # noqa: E402
from telco_radar.tco_model import (  # noqa: E402
    AKTION_CASHBACK,
    AKTION_GERAETERABATT,
    Aktion,
    Buendel,
)

from .lesen import (
    HEUTE,
    Lauf,
)

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("telekom-lauf")


TELEKOM_TARIFE = {
    "XS": "MF_17779",
    "S": "MF_17785",
    "M": "MF_17791",
    "L": "MF_17797",
    "XL": "MF_17803",
}
TELEKOM_TARIFE_YOUNG = {
    "S Young": "MF_17731",
    "M Young": "MF_17737",
    "L Young": "MF_17743",
    "XL Young": "MF_17749",
}
"""Young-Tarife mit Gerät (S/M/L/XL, kein XS Young): je Tarif zwei
Phasen (Aktionspreis Monat 1-24, Listenpreis ab Monat 25). Der Abruf
braucht zusätzlich `tariffCategoryId=page-1679`. Belegt im Fixture
`tests/fixtures/geraete/telekom_young_tarife_20261123.json` und live
geprüft am 08.12.2026 (iPhone 17, S Young: 19,95 € Monat 1-24,
29,95 € ab Monat 25)."""
TELEKOM_TARIFKATEGORIE_YOUNG = "page-1679"
KATEGORIE_URL = "https://www.telekom.de/shop/geraete/smartphones/ohne-vertrag"
# Zaehlbasis: Anzahl Eintraege der Kategorieliste laut Listen-Abruf
# (`resultCount`, Stand 08.12.2026: 55; am 07.12. waren es 48).
# Nur Rückfall, wenn der Listen-Abruf keine Zahl nennt: das Soll kommt
# aus dem Abruf, nie aus dieser Zahl.
MODELLE_SOLL = 55


_VARIANTE_RE = re.compile(r"^.+-\d+-(?:gb|tb)$", re.I)


class TelekomLauf(Lauf):
    """Zählt dazu, was das Tor über die Produktseiten wissen muss."""

    def __init__(self, name: str):
        super().__init__(name)
        self.soll: int | None = None
        """Soll-Modelle aus dem Listen-Abruf (`resultCount`), sobald der
        Lauf ihn gelesen hat - nie eine feste Zahl."""
        self.summen_probe_ok = 0
        """Zeilen, bei denen die Summen-Probe (Ratenprobe + recurringFee
        + einmalige Zahlung gegen die Shop-Summen) aufgegangen ist."""
        self.summen_probe_einmal_ok = 0
        """Einmalzahlungs-Zeilen, deren Preis gegen die einmalige
        Shop-Summe (totalPrices, upfrontPrice-Eintrag) aufgegangen
        ist: Basispreis + Anschlusspreis."""
        self.ausgaenge: list[dict] = []
        """Strukturierte Ausgänge je Kombination ohne Zeile, wie bei
        congstar (`modelle_ohne_zeilen.ausgang`), nur feiner:
        Modell, Tarif, Kundengruppe, Variante und Zahlweise stehen
        am Eintrag. `kein_angebot` heisst: Die Shop-Antwort selbst
        nennt diese Kombination nicht (z. B. Ratenstufe fehlt).
        `blockiert`/`keine_zeilen`/`fehler` belegen keinen Wegfall."""
        self.varianten: list[dict] = []
        """Frisch gelesenes Varianten-Inventar je Modell und Tarif:
        ausgewählte Variante plus angebotene/nicht vorrätige
        Speicher und Farben aus den Gruppen der Produktseite.
        Damit kann das Tor einen Variantenwechsel (Shop-Vorgabe
        512 -> 256 GB, Lauf #12) von einer Leserlücke trennen."""

    def ausgang(self, eintrag: dict) -> None:
        if eintrag not in self.ausgaenge:
            self.ausgaenge.append(eintrag)

    def variante(self, eintrag: dict) -> None:
        # Je Modell/Tarif/Kundengruppe nur der frischeste Eintrag.
        schluessel = (eintrag.get("geraet"), eintrag.get("tarif_name"),
                      eintrag.get("kundengruppe"))
        self.varianten = [
            e for e in self.varianten
            if (e.get("geraet"), e.get("tarif_name"),
                e.get("kundengruppe")) != schluessel
        ]
        self.varianten.append(eintrag)


def _preis(text: str | None) -> float | None:
    if text is None:
        return None
    sauber = str(text).replace("\u00a0", "").replace("€", "").replace(".", "").replace(",", ".")
    try:
        return round(float(sauber), 2)
    except ValueError:
        return None


def _basis_url(link: str) -> str:
    """Produktadresse ohne Variante und ohne Abfrage: die Form, die der
    PoC je Tarif mit `?tariffId=` aufruft. Die Adresse stammt aus dem
    geernteten Link der Kategorieseite, sie wird nicht geraten."""
    ohne_abfrage = (link or "").split("?", 1)[0].rstrip("/")
    teile = ohne_abfrage.split("/")
    if teile and _VARIANTE_RE.match(teile[-1] or ""):
        teile = teile[:-1]
    return "/".join(teile) + "/"


def _hat_aktionsrabatt(preis: dict) -> bool:
    """Trägt der Preiseintrag einen Aktionsrabatt (`promotionDiscount`)?"""
    for rabatt in preis.get("discounts") or []:
        if isinstance(rabatt, dict) and str(rabatt.get("name") or "") == "promotionDiscount":
            return True
    return False


def _tarif_phasen(
    pdd: dict, tarif_id: str, geraet: str, kurz: str,
) -> tuple[list[Preisphase], float | None, float]:
    """Tarifpreis-Phasen aus den `{tarif_id}-MRC-Price`-Einträgen der
    Produktseite (`totalPrices`, `priceType: recurringFee`).

    Standardtarif: ein Eintrag ohne Rabatt, ohne Ende - ein flacher Preis,
    der bis zur letzten Rate gilt (Antonio, 08.12.2026). Young-Tarif: zwei
    Einträge - einer mit `promotionDiscount` (Aktionspreis Monat 1-24,
    `discountedValue`, `recurringChargeOccurrence: 24`) und einer ohne
    Rabatt mit `recurringChargeStartShift: 24` (Listenpreis ab Monat 25).
    Belegt live am 08.12.2026 (iPhone 17, S Young: 19,95 € / 29,95 €) und
    im Fixture `telekom_young_tarife_20261123.json`.

    Gibt (Phasen, Listenpreis, Monatspreis Monat 1) zurück. Der
    Listenpreis ist nur bei zwei Phasen gesetzt. Lässt sich kein
    lückenloses Bild ab Monat 1 lesen, ist das ein Fehler - nie ein
    geratener Preis."""
    eintraege = [
        p for p in pdd.get("totalPrices") or []
        if isinstance(p, dict)
        and p.get("id") == f"{tarif_id}-MRC-Price"
        and p.get("priceType") == "recurringFee"
    ]
    if not eintraege:
        raise GeraeteAbrufFehler(f"Telekom {geraet} {kurz}: kein Monatspreis im Zustand")
    phasen: list[Preisphase] = []
    for eintrag in eintraege:
        try:
            betrag = float(eintrag.get("discountedValue"))
        except (TypeError, ValueError):
            raise GeraeteAbrufFehler(
                f"Telekom {geraet} {kurz}: Monatspreis ohne lesbaren Wert"
            ) from None
        vorkommen = eintrag.get("recurringChargeOccurrence")
        versatz = eintrag.get("recurringChargeStartShift")
        if _hat_aktionsrabatt(eintrag):
            if vorkommen in (None, -1):
                raise GeraeteAbrufFehler(
                    f"Telekom {geraet} {kurz}: Aktionspreis ohne Ende "
                    "(kein Folgepreis lesbar)"
                )
            phasen.append(Preisphase(1, int(vorkommen), betrag))
        elif isinstance(versatz, int) and versatz > 0:
            phasen.append(Preisphase(versatz + 1, None, betrag))
        else:
            phasen.append(Preisphase(1, None, betrag))
    phasen.sort(key=lambda p: p.von_monat)
    if phasen[0].von_monat != 1:
        raise GeraeteAbrufFehler(
            f"Telekom {geraet} {kurz}: Tarifpreis ab Monat 1 nicht belegt"
        )
    for frueher, spaeter in zip(phasen, phasen[1:]):
        if frueher.bis_monat is None or spaeter.von_monat != frueher.bis_monat + 1:
            raise GeraeteAbrufFehler(
                f"Telekom {geraet} {kurz}: Tarifphasen lückenhaft "
                f"({frueher} / {spaeter})"
            )
    listenpreis = phasen[-1].betrag if len(phasen) > 1 else None
    return phasen, listenpreis, phasen[0].betrag


def _summen_probe(
    pdd: dict, eintrag: dict, laufzeit: int, rate: float, anzahlung: float,
    anschluss: float | None, phasen: list[Preisphase], monatlich: float,
    geraet: str, kurz: str, lauf: TelekomLauf,
) -> bool:
    """Summen-Probe je Raten-Zeile gegen die Summen, die der Shop selbst
    nennt (`totalPrices` der Produktseite, je `installmentId`):

    (a) einmalige Zahlung: `{installmentId}_upfront` (priceType
        `upfrontPrice`) == Anzahlung + Anschluss;
    (b) monatliche Bündelsumme: `{installmentId}_recurring` (priceType
        `recurringFee`, groups `device` + `tariff`) - der Eintrag mit
        Aktionsrabatt nennt Geräterate + Aktionspreis (Monat 1-24), der
        ohne Rabatt Geräterate + Folgepreis bzw. flachen Preis.

    Geht eine Probe nicht auf oder fehlt ihr Eintrag, ist die Zeile keine
    fertige Zeile: sie wird übersprungen und als Lücke benannt. Gibt
    True zurück, wenn beide Proben aufgegangen sind."""
    plan_id = str(eintrag.get("installmentId") or "")
    preise = [p for p in pdd.get("totalPrices") or [] if isinstance(p, dict)]
    einmal = [p for p in preise if p.get("id") == f"{plan_id}_upfront"]
    if not einmal:
        lauf.luecke(
            f"Telekom {geraet} {kurz}: Summen-Probe {laufzeit} Monate "
            "fehlt (keine einmalige Shop-Summe)"
        )
        return False
    try:
        einmal_wert = float(einmal[0].get("actualValue"))
    except (TypeError, ValueError):
        einmal_wert = None
    if einmal_wert is None or anschluss is None or abs(
        einmal_wert - (anzahlung + anschluss)
    ) > 0.01:
        lauf.luecke(
            f"Telekom {geraet} {kurz}: Summen-Probe {laufzeit} Monate "
            "geht nicht auf (einmalige Zahlung)"
        )
        return False
    monatlich_eintraege = [
        p for p in preise
        if p.get("id") == f"{plan_id}_recurring"
        and p.get("priceType") == "recurringFee"
        and list(p.get("groups") or []) == ["device", "tariff"]
    ]
    aktion = [p for p in monatlich_eintraege if _hat_aktionsrabatt(p)]
    flach = [p for p in monatlich_eintraege if not _hat_aktionsrabatt(p)]
    if len(phasen) > 1:
        erwartet_aktion = round(rate + phasen[0].betrag, 2)
        erwartet_folge = round(rate + phasen[-1].betrag, 2)
        if len(aktion) != 1 or len(flach) != 1:
            lauf.luecke(
                f"Telekom {geraet} {kurz}: Summen-Probe {laufzeit} Monate "
                "fehlt (keine monatliche Bündelsumme je Phase)"
            )
            return False
        try:
            aktion_wert = float(aktion[0].get("discountedValue"))
            folge_wert = float(flach[0].get("discountedValue"))
        except (TypeError, ValueError):
            aktion_wert = folge_wert = None
        if (
            aktion_wert is None
            or folge_wert is None
            or abs(aktion_wert - erwartet_aktion) > 0.01
            or abs(folge_wert - erwartet_folge) > 0.01
        ):
            lauf.luecke(
                f"Telekom {geraet} {kurz}: Summen-Probe {laufzeit} Monate "
                "geht nicht auf (monatliche Bündelsumme)"
            )
            return False
    else:
        if len(aktion) != 0 or len(flach) != 1:
            lauf.luecke(
                f"Telekom {geraet} {kurz}: Summen-Probe {laufzeit} Monate "
                "fehlt (keine monatliche Bündelsumme)"
            )
            return False
        try:
            wert = float(flach[0].get("discountedValue"))
        except (TypeError, ValueError):
            wert = None
        if wert is None or abs(wert - round(rate + monatlich, 2)) > 0.01:
            lauf.luecke(
                f"Telekom {geraet} {kurz}: Summen-Probe {laufzeit} Monate "
                "geht nicht auf (monatliche Bündelsumme)"
            )
            return False
    lauf.summen_probe_ok += 1
    return True


RATEN_AB_EUR = 60.0
"""Ab diesem Gerätepreis nach Tarifrabatt bietet die Telekom Raten an.
Gemessen 01.01.2027: ohne Raten höchstens 59 €, mit Raten ab 79 €."""


class UnvollstaendigeSeite(GeraeteAbrufFehler):
    """Die Produktseite antwortet mit HTTP 200, ihr Zustand nennt
    aber gar keinen Tarif (`selectedTariff.id` leer) oder keinen
    Tarifnamen: eine unvollständige Antwort, kein Angebot und
    kein Wegfall. Belegt Lauf #15 (16.12.2026): Galaxy A37 5G /
    MagentaMobil M Young fiel so aus der Tabelle, obwohl dieselbe
    Adresse wenige Stunden später den Tarif mit allen vier
    Zahlweisen lieferte; dieselbe Signatur stand schon am
    12.12. bei zwei anderen Kombinationen in den Lücken. Wie ein
    reiner Serverfehler (Lauf #13) wird sie begrenzt wiederholt;
    bleibt sie, bleibt es ROT (`keine_zeilen`), nie ein
    Wegfall-Beleg. Nennt die Seite einen ANDEREN Tarif, ist das
    keine unvollständige Antwort und wird nicht wiederholt.
    Ebenso unvollständig ist eine Seite ohne jede Ratenstufe, obwohl
    das Gerät teuer genug dafür ist (`_raten_fehlen`)."""


def _raten_fehlen(konfig: dict, pdd: dict) -> bool:
    """Verschweigt die Seite ihre Raten? Am 01.01.2027 nannten 466 von
    495 Tarifseiten nur die Vollzahlung, und 1.261 Zeilen fehlten."""
    if any(konfig.get(stufe) for stufe in ("12", "24", "36")):
        return False
    voll = _preis(str(((konfig.get("0") or [{}])[0]).get("basePrice") or ""))
    rabatt = ((pdd.get("tariff") or {}).get("additionalVariantDetails")
              or {}).get("discount") or 0
    return voll is None or voll - rabatt >= RATEN_AB_EUR


class TarifseitenFehler(Exception):
    """Eine Tarifseite ohne Zeilen, mit dem Ausgang, den der Leser
    dafür führt (`blockiert`/`fehler`/`keine_zeilen`), dem Grund
    und dem Lückentext. Der Aufrufer trägt beides ein."""

    def __init__(self, ausgang: str, grund: str, luecke: str,
                 abbrechen: bool = False):
        super().__init__(grund)
        self.ausgang = ausgang
        self.grund = grund
        self.luecke = luecke
        self.abbrechen = abbrechen


def mit_wiederholung(versuch_fn, versuche: int = 3,
                     pausen=(10.0, 20.0), warte=time.sleep):
    """Einen Tarifseiten-Abruf begrenzt wiederholen, aber nur bei
    unvollständiger Antwort (`UnvollstaendigeSeite`): gleiche Adresse,
    gleiche ehrliche Kennung, Pause dazwischen. Blockade, fremder
    Tarif und jeder andere Fehler kommen sofort zurück."""
    for versuch in range(1, versuche + 1):
        try:
            return versuch_fn()
        except UnvollstaendigeSeite:
            if versuch >= versuche:
                raise
            warte(pausen[versuch - 1])


def ausgang_fuer_tarif(
    lauf: TelekomLauf, geraet: str, kurz: str, ausgang: str, grund: str,
    url: str = "",
) -> None:
    """Ausgang für eine ganze Tarifseite ohne Zeilen (Abruf
    blockiert, Seite nennt anderen Tarif, keine Adresse). Der
    Tarifname folgt dem Muster der Tabelle („MagentaMobil S
    Young"); ohne Zeilen gibt es keinen gemessenen Namen."""
    lauf.ausgang({
        "geraet": geraet,
        "tarif_name": f"MagentaMobil {kurz}",
        "kundengruppe": "young" if "Young" in kurz else "Standard",
        "ausgang": ausgang,
        "grund": grund,
        "url": url,
    })


def _speicher_gb(text: str) -> int | None:
    if not re.search(r"\d", text or ""):
        return None
    wert = int(re.sub(r"\D", "", text))
    return wert * 1024 if "TB" in (text or "").upper() else wert


def _varianten_inventar(
    staat: dict, geraet: str, tarif_name: str, ist_young: bool,
    speicher: int | None, farbe: str, url: str,
) -> dict:
    """Was die Produktseite an Varianten nennt: ausgewählt,
    angeboten (enabled) und nicht vorrätig (enabled=false), je
    Speicher und Farbe. Eine Speicherstufe, die in keiner der
    beiden Listen steht, nennt der Shop gar nicht mehr - das ist
    der Beleg für einen Variantenwegfall (Lauf #12: 512 GB stand
    nicht einmal mehr deaktiviert in der Gruppe)."""
    pdd = (staat.get("productDetailed") or {}).get(
        "productDetailsData") or {}
    gruppen = pdd.get("groups") or {}

    def _optionen(schluessel: str, speicher_form: bool):
        angeboten, nicht_vorraetig = [], []
        for option in gruppen.get(schluessel) or []:
            if not isinstance(option, dict):
                continue
            label = str(option.get("label") or "").strip()
            wert = _speicher_gb(label) if speicher_form else label
            if wert in (None, ""):
                continue
            ziel = angeboten if option.get("enabled") else nicht_vorraetig
            if wert not in ziel:
                ziel.append(wert)
        return angeboten, nicht_vorraetig

    speicher_an, speicher_aus = _optionen("storage", True)
    farben_an, farben_aus = _optionen("colour", False)
    return {
        "geraet": geraet,
        "tarif_name": tarif_name,
        "kundengruppe": "young" if ist_young else "Standard",
        "speicher_ausgewaehlt": speicher,
        "farbe_ausgewaehlt": farbe,
        "speicher_angeboten": speicher_an,
        "speicher_nicht_vorraetig": speicher_aus,
        "farben_angeboten": farben_an,
        "farben_nicht_vorraetig": farben_aus,
        "url": url,
    }


def _telekom_seite(
    html: str, url: str, tarif_id: str, kurz: str, lauf: TelekomLauf,
    geraet: str, geraet_id: str,
) -> list[Buendel]:
    """Die Produktseite je Tarif aus `window.__INITIAL_STATE__` lesen."""
    staat = telekom.zustand(html)
    pdd = (staat.get("productDetailed") or {}).get("productDetailsData") or {}
    gewaehlt = ((pdd.get("contextBar") or {}).get("selectedTariff") or {})
    genannte_id = str(gewaehlt.get("id") or "")
    if genannte_id != tarif_id:
        fehler = UnvollstaendigeSeite if not genannte_id else GeraeteAbrufFehler
        raise fehler(
            f"Telekom {geraet} {kurz}: Seite nennt Tarif {gewaehlt.get('id')!r} "
            f"statt {tarif_id}"
        )
    tarif_name = str(gewaehlt.get("name") or "").strip()
    if not tarif_name:
        raise UnvollstaendigeSeite(f"Telekom {geraet} {kurz}: Seite nennt keinen Tarifnamen")
    konfig = (staat.get("productDetailed") or {}).get("installmentConfiguratorItems") or {}
    if _raten_fehlen(konfig, pdd):
        raise UnvollstaendigeSeite(f"Telekom {geraet} {kurz}: Seite nennt keine Raten")
    phasen, listenpreis, monatlich = _tarif_phasen(pdd, tarif_id, geraet, kurz)
    anschluss = None
    for preis in pdd.get("totalPrices") or []:
        if not isinstance(preis, dict):
            continue
        if preis.get("id") == f"{tarif_id}-OTC-Price":
            anschluss = preis.get("actualValue")
    ist_young = "young" in tarif_name.lower()
    # Ein flacher Preis (eine Phase ohne Ende) bleibt wie bisher ohne
    # Phasenliste: er gilt bis zur letzten Rate. Zwei Phasen (Young)
    # stehen als Phasenliste im Bündel, damit die Rechnung je Monat den
    # Preis seiner Phase nimmt.
    merkmale = {
        str(m.get("name") or ""): str(m.get("label") or "")
        for m in (staat.get("productDetailed") or {}).get("selectedAttributes") or []
    }
    speicher_text = merkmale.get("storage") or ""
    # „1 TB" sind 1024 GB, nicht 1 GB (wie `_variante` im
    # Telekom-Adapter: ein Terabyte wird nicht als Gigabyte gelesen).
    # Belegt 08.12.2026: iPhone 17 Pro 1 TB stand als „1" in der Tabelle.
    speicher = _speicher_gb(speicher_text)
    farbe = merkmale.get("colour") or ""
    lauf.variante(_varianten_inventar(
        staat, geraet, tarif_name, ist_young, speicher, farbe, url))

    def _ausgang(schluessel: str, ausgang: str, grund: str) -> None:
        lauf.ausgang({
            "geraet": geraet,
            "tarif_name": tarif_name,
            "kundengruppe": "young" if ist_young else "Standard",
            "speicher_gb": speicher,
            "farbe": farbe,
            "zahlweise": ("Einmalzahlung mit Tarif" if schluessel == "0"
                          else f"Raten {schluessel} Monate"),
            "laufzeit_monate": "" if schluessel == "0" else schluessel,
            "ausgang": ausgang,
            "grund": grund,
            "url": url,
        })
    aktionen: list[Aktion] = []
    gespart = (staat.get("productDetailed") or {}).get("totalSavings") or {}
    for eintrag in gespart.get("discounts") or []:
        if str(eintrag.get("name") or "") == "tariffBasedDeviceDiscount":
            aktionen.append(
                Aktion(
                    art=AKTION_GERAETERABATT,
                    bedingung="Tarifrabatt auf den Gerätepreis, steckt schon "
                    "im gemessenen Gerätepreis",
                    quelle_url=url,
                    betrag=float(eintrag.get("discount") or 0) or None,
                    eingerechnet=True,
                )
            )
    beschreibung = re.sub(
        r"<[^>]+>", " ", str((pdd.get("tarif") or {}).get("description") or "")
    )
    treffer = re.search(r"(\d+)\s*€\s*Cashback", beschreibung)
    if treffer:
        aktionen.append(
            Aktion(
                art=AKTION_CASHBACK,
                bedingung="Cashback bei Abschluss als Neukunde, nur als Text "
                "auf der Seite genannt",
                quelle_url=url,
                betrag=float(treffer.group(1)),
                eingerechnet=False,
            )
        )
    out: list[Buendel] = []
    for schluessel in ("0", "12", "24", "36"):
        eintraege = konfig.get(schluessel) or []
        if not eintraege:
            lauf.luecke(f"Telekom {geraet} {kurz}: Ratenstufe {schluessel} fehlt")
            _ausgang(schluessel, "kein_angebot",
                     f"Ratenstufe {schluessel} fehlt in der "
                     "Produktantwort")
            continue
        eintrag = eintraege[0]
        anzahlung = eintrag.get("upfrontPrice")
        rate = eintrag.get("recurringPrice")
        gesamt_preis = _preis(str(eintrag.get("basePrice") or ""))
        if schluessel == "0":
            anzahlung, rate, laufzeit = gesamt_preis, None, None
            # Summen-Probe auch für die Einmalzahlung: Die einmalige
            # Shop-Summe (totalPrices, upfrontPrice-Eintrag mit
            # -Price-Id) ist Basispreis + Anschlusspreis (gemessen
            # 11.12.2026 an 5 Geräten). Geht sie nicht auf, ist die
            # Zeile eine benannte Lücke, keine fertige Zeile.
            upfront = [
                p for p in pdd.get("totalPrices") or []
                if isinstance(p, dict)
                and p.get("priceType") == "upfrontPrice"
                and str(p.get("id") or "").endswith("-Price")
            ]
            probe_ok = False
            if gesamt_preis is not None and anschluss is not None:
                for p in upfront:
                    try:
                        wert = float(p.get("actualValue"))
                    except (TypeError, ValueError):
                        continue
                    if abs(wert - (gesamt_preis + float(anschluss))) <= 0.01:
                        probe_ok = True
            if not probe_ok:
                lauf.luecke(
                    f"Telekom {geraet} {kurz}: Summen-Probe "
                    "Einmalzahlung geht nicht auf"
                )
                _ausgang(schluessel, "keine_zeilen",
                         "Summen-Probe Einmalzahlung geht nicht auf")
                continue
            lauf.summen_probe_einmal_ok += 1
        else:
            laufzeit = int(schluessel)
            if (
                anzahlung is None
                or rate is None
                or gesamt_preis is None
                or abs(float(anzahlung) + laufzeit * float(rate) - gesamt_preis) > 0.01
            ):
                lauf.luecke(
                    f"Telekom {geraet} {kurz}: Ratenprobe {schluessel} Monate "
                    "geht nicht auf"
                )
                _ausgang(schluessel, "keine_zeilen",
                         f"Ratenprobe {schluessel} Monate geht nicht auf")
                continue
            # Summen-Probe gegen die Shop-Summen (totalPrices): Zeilen,
            # bei denen sie nicht aufgeht, werden nicht als fertig
            # gemeldet, sondern als Lücke benannt.
            if not _summen_probe(
                pdd, eintrag, laufzeit, float(rate), float(anzahlung),
                float(anschluss) if anschluss is not None else None,
                phasen, float(monatlich), geraet, kurz, lauf,
            ):
                _ausgang(schluessel, "keine_zeilen",
                         f"Summen-Probe {schluessel} Monate geht "
                         "nicht auf")
                continue
        try:
            out.append(
                Buendel(
                    sku_id=sku_id(geraet_id, speicher, farbe or None),
                    anbieter="Telekom",
                    tarif_name=tarif_name,
                    tarif_id=tarif_id,
                    tarif_monatlich=float(monatlich),
                    tarif_listenpreis=(
                        float(listenpreis) if listenpreis is not None else None
                    ),
                    tarif_phasen=list(phasen) if len(phasen) > 1 else [],
                    kundengruppe="young" if ist_young else None,
                    geraet_zuzahlung=float(anzahlung) if anzahlung is not None else None,
                    geraet_monatsrate=float(rate) if rate is not None else None,
                    laufzeit_monate=laufzeit,
                    anschlusspreis=float(anschluss) if anschluss is not None else None,
                    aktionen=list(aktionen),
                    quelle_url=url,
                    abgerufen_am=HEUTE,
                    herleitung="telekom_produktseite",
                )
            )
        except (ValueError, TypeError) as exc:
            lauf.luecke(f"Telekom {geraet} {kurz}: Zeile verworfen ({exc})")
            _ausgang(schluessel, "keine_zeilen",
                     f"Zeile verworfen ({exc})")
    return out


def _varianten_luecken(
    staat: dict, geraet: str, lauf: TelekomLauf, young_versucht: bool = False,
) -> None:
    """Was die gelesene Produktseite anbietet, aber kein eigener Abruf
    erreicht: weitere Speicher, Young-Tarif, keine Vertragslaufzeit.
    Je Modell einmal, nicht je Tarif. Wird Young in einem eigenen Lauf
    gelesen (`young_versucht`), steht die pauschale Young-Lücke nicht
    mehr hier: der Young-Lauf benennt je Modell, ob Young-Zeilen da sind
    oder warum nicht."""
    detail = staat.get("productDetailed") or {}
    pdd = detail.get("productDetailsData") or {}
    gruppen = pdd.get("groups") or {}
    speicher_angebote = [
        str(o.get("label") or "")
        for o in (gruppen.get("storage") or [])
        if isinstance(o, dict) and o.get("enabled")
    ]
    # Speicher/Farben, die der Shop als nicht vorrätig meldet
    # (`enabled: false`, Grund z. B. OUT_OF_STOCK): Sie stehen nicht
    # in den Zeilen, und ohne diese Lücke gingen sie still vorbei
    # (belegt 08.12.2026 abends: iPhone 17 Pro 256/512 GB und
    # Tiefblau/Silber - nur 1 TB Cosmic Orange ist noch zu haben).
    def _nicht_vorraetig(schluessel: str) -> list[str]:
        aus = []
        for o in (gruppen.get(schluessel) or []):
            if not isinstance(o, dict) or o.get("enabled"):
                continue
            label = str(o.get("label") or "").strip()
            grund = str(o.get("unavailabilityReasonCodes") or "").strip()
            if label:
                aus.append(f"{label} ({grund})" if grund else label)
        return aus
    speicher_fehlt = _nicht_vorraetig("storage")
    if speicher_fehlt:
        lauf.luecke(
            f"Telekom {geraet}: {', '.join(speicher_fehlt)} nicht vorrätig"
        )
    farben_fehlt = _nicht_vorraetig("colour")
    if farben_fehlt:
        lauf.luecke(
            f"Telekom {geraet}: Farben {', '.join(farben_fehlt)} nicht vorrätig"
        )
    merkmale = {
        str(m.get("name") or ""): str(m.get("label") or "")
        for m in detail.get("selectedAttributes") or []
    }
    gelesen = merkmale.get("storage") or ""
    weitere = [s for s in speicher_angebote if s and s != gelesen]
    if weitere:
        lauf.luecke(
            f"Telekom {geraet}: nur {gelesen} gelesen, "
            f"{', '.join(weitere)} ohne eigene Seitenadresse"
        )
    if not young_versucht and not str(detail.get("youngTariffId") or "").strip():
        lauf.luecke(f"Telekom {geraet}: Young-Tarif nicht belegt")
    lauf.luecke(
        f"Telekom {geraet}: keine Vertragslaufzeit (agreement00) nicht belegt"
    )
