"""o2: der Katalog, den die Einstiegsseite selbst abruft.

DER WEG, GEMESSEN AM 28.08.2026
-------------------------------
Der Befund vom 11.08.2026 bleibt richtig: das ld+json der Produktseite traegt
`"price":"1.00"`, also den Lockpreis im Tarifbuendel, und die Einstiegsseite
hat ueberhaupt kein Produktschema. Der belastbare Katalog liegt hinter

    GET /e-shop/rest/catalog/o2shop/privatkunden/ratenzahlung/default/
        __not-specified__/__not-specified__/__not-specified__?hwOnly=true
    Accept: application/vnd.commerce.message+json

Diese vollstaendige Adresse samt Medientyp steht woertlich in der Nutzlast
von /e-shop/ - die Seite ruft sie selbst auf. Sie liefert 93 Geraete mit
Preis in EINER Antwort; es wird keine Produktseite nachgeladen und keine ID
hochgezaehlt.

ROBOTS.TXT: DIE SPERRE STEHT IN DER GOOGLEBOT-GRUPPE, NICHT IN UNSERER
----------------------------------------------------------------------
o2online.de fuehrt zwei Gruppen. `User-agent: *` - die fuer uns gueltige -
sperrt /auth/, /login/, /aktionen/, /postpaid/ und weitere, aber NICHT
/e-shop/rest/. Erst die Gruppe `User-agent: googlebot` nennt
`Disallow: /e-shop/rest/`, zusammen mit /chat-ui/, /ebooking/ und
/benefit-service/ - das Muster einer Suchmaschinen-Hygiene, nicht einer
Crawlersperre. Unser Absender ist `TelcoRadar/1.0`, also gilt die
`*`-Gruppe; `lies_robots()` liest genau die und keine andere.

Diese Unterscheidung steht hier ausgeschrieben, weil sie das Gegenteil der
sonstigen Annahme dieses Projekts ist: der Modulkopf von `robots.py` nennt
`*` "die strengere und immer gueltige Lesart". Bei o2 ist die Googlebot-
Gruppe die strengere. Wer die Regel spaeter verschaerfen will, findet hier,
was zu entscheiden ist - und `grund` auf /geraete-quellen.html sagt es dem
Leser.

ZWEI FALLEN IN DIESEM KATALOG
-----------------------------
1. **Zubehoerbuendel.** 18 der 93 Eintraege sind Geraet PLUS Zubehoer
   ("Apple iPhone 17 Pro Max mit Watch Ultra 3", 2323 EUR). Der Preis gilt
   fuer beides zusammen; als Geraetepreis gespeichert waere er um den Wert
   einer Smartwatch zu hoch. Sie werden verworfen, nicht korrigiert - was
   der Zubehoerpreis ist, steht nirgends.
2. **`oneTimePrice` ist die Anzahlung, nicht der Preis.** Der Geraetepreis
   ist `totalPrice`, und er ist nachrechenbar: Anzahlung plus 24 Monatsraten
   (gemessen: 92 von 93 Eintraegen gehen exakt auf). Wer `oneTimePrice`
   naehme, schriebe 1 EUR in die Preisspalte - genau den Lockpreis, den der
   Waechter draussen haelt.

DIE ZAHL IST KEIN BARPREIS (ergaenzt am 03.09.2026)
---------------------------------------------------
`totalPrice` ist der Gesamtbetrag eines Teilzahlungsgeschaefts, nicht der Preis an
einer Kasse: das iPhone 14 128 GB mitternacht steht mit `oneTimePrice: 1`,
`monthlyPrice: 30.0`, `totalPrice: 721.0` im Katalog, die Produktseite nennt
"Geraet Anzahlung: 1,00 EUR", "(Gesamtpreis Geraet: 721,00 EUR)". Der Adapter liest
deshalb `anzahlung`, `monatsrate` und `laufzeit_monate`. Die Laufzeit steht im
Angebotsnamen (`...-24xhigh`) und wird nur benutzt, wenn
`anzahlung + n * rate == totalPrice` aufgeht (Toleranz ein Cent); sonst steht die
Zahl unetikettiert da. `zins_effektiv` 0.0 ist belegt (Finanzierungshinweis der
Produktseite), nicht angenommen. Die Preishistorie speichert weiter `totalPrice`.
"""

from __future__ import annotations

import json
import logging
import re
from functools import partial
from typing import Optional

from .basis import GeraeteAbrufFehler, _gleich, _preis
from .o2_anschluss import abgeleiteter_anschluss, fussnoten_tragen
from .o2_folgeseiten import folgeseiten, varianten_antworten
from .o2_referenz import Referenzstand, belegadresse, modellname, tarife_aus
from .o2_referenz import angebotene, erfasst, gleicher_slug
from .o2_young import vertiefe_young, young_link
from .ratenlaufzeit import katalog_mit_phasen, o2_phasen, ratenzahl_im_knopf
from ...geraete_model import probe_geht_auf

log = logging.getLogger(__name__)

_OFFER_RE = re.compile(
    # Speicher steht als "128gb" oder - seit 14.12.2026 beim Galaxy
    # S25 (gebraucht) gemessen - als "128-gb" im Angebotsnamen
    # ("...-s25-128-gb-icyblue-erneuert-36xhigh"). Ohne den optionalen
    # Bindestrich las der Leser Speicher/Farbe gar nicht und schrieb
    # die Zeilen ohne Variante in die Tabelle.
    r"^[a-z]+-(?P<slug>.+?)-(?P<zahl>\d+)-?(?P<einheit>gb|tb)-(?P<farbe>.+?)"
    r"-\d+x\w+$"
)


def _speicher(m) -> Optional[int]:
    if not m:
        return None
    return int(m.group("zahl")) * (1024 if m.group("einheit") == "tb" else 1)


_BUENDEL_RE = re.compile(r"\bmit\b", re.IGNORECASE)


_RATEN_RE = re.compile(r"-(?P<raten>\d+)x\w+$")


_PREISSPRUNG_RE = re.compile(r"ab\s+(\d+)\.\s*Mon\.\s*([\d.,]+)\s*€")


def _phasen_aus_preissprung(
    preisblock: dict,
    anzahlung: Optional[float],
    monatlich: Optional[float],
    laufzeit: int,
    gesamt: Optional[float],
    geraet_rate: Optional[float],
) -> Optional[list[dict]]:
    """Die Tarifphasen eines Katalogeintrags, dessen Monatssumme ab Monat X springt.

    `price.nextMonthlyPrices` nennt die Monatssumme (Gerät + Tarif) ab dem
    Sprungmonat, z. B. "ab 25. Mon. 37,49 €" (Samsung Galaxy A17 5G,
    08.12.2026: Monate 1-24 28,49 €, ab Monat 25 37,49 €). Der Eintrag wird
    nur genommen, wenn die gestückelte Summe aufgeht: Anzahlung + Monate
    vor dem Sprung × Monatssumme + Monate ab dem Sprung × neue Summe ==
    totalPrice. Die Phasenbeträge sind Tarifpreise (Monatssumme minus
    Geräterate). Ohne aufgegangene Probe kein Satz - wie bei der flachen
    Probe auch. Gemessen 08.12.2026: 1 + 24 × 28,49 + 12 × 37,49 =
    1.134,64 € (A17 5G).
    """
    spruenge = []
    for eintrag in (preisblock or {}).get("nextMonthlyPrices") or []:
        m = _PREISSPRUNG_RE.search(str(eintrag or ""))
        if not m:
            return None
        spruenge.append(
            (int(m.group(1)), float(m.group(2).replace(".", "").replace(",", ".")))
        )
    if not spruenge or monatlich is None or geraet_rate is None:
        return None
    spruenge.sort()
    segmente: list[tuple[int, int, float]] = []
    von, summe = 1, monatlich
    for monat, betrag in spruenge:
        if monat <= von or monat > laufzeit:
            return None
        segmente.append((von, monat - 1, summe))
        von, summe = monat, betrag
    segmente.append((von, laufzeit, summe))
    probe = (anzahlung or 0.0) + sum(
        (bis - ab + 1) * betrag for ab, bis, betrag in segmente
    )
    if gesamt is None or not _gleich(probe, gesamt):
        return None
    beleg = (
        "o2-Katalog nextMonthlyPrices: "
        + "; ".join(str(e) for e in (preisblock or {}).get("nextMonthlyPrices") or [])
    )
    return [
        {
            "von_monat": ab,
            "bis_monat": bis,
            "betrag": round(betrag - geraet_rate, 2),
            "beleg": beleg,
        }
        for ab, bis, betrag in segmente
    ]


def _laufzeit(
    angebot: str,
    anzahlung: Optional[float],
    monatsrate: Optional[float],
    gesamt: Optional[float],
) -> Optional[int]:
    """Die Ratenzahl aus dem Angebotsnamen - aber nur, wenn sie aufgeht.

    Die Zahl kommt aus der Quelle, die Rechenprobe entscheidet, ob sie
    benutzt wird: `anzahlung + n * rate == totalPrice` (Toleranz ein Cent).
    Das ist dieselbe Kontrolle, die der Modulkopf seit dem 28.08.2026 als
    Messbefund nennt - hier wird sie zur Bedingung, statt nur protokolliert
    zu werden. Faellt sie durch, gibt es kein Etikett; die Zahl bleibt, was
    sie ist, und behauptet nur nichts mehr ueber ihre Form.

    Gerechnet wird sie in `geraete_model.probe_geht_auf` und nur dort - der
    Ratengesamtbetrag im Buendel (`tco_model`) prueft mit derselben Zeile.
    Hier steht das, was NUR fuer o2 gilt: dass die Ratenzahl im
    Angebotsnamen steht.
    """
    m = _RATEN_RE.search(angebot or "")
    if not m:
        return None
    raten = int(m.group("raten"))
    if not probe_geht_auf(anzahlung, monatsrate, raten, gesamt):
        return None
    return raten


def lies(text: str, url: str = "") -> list[dict]:
    """Den Katalog in Rohsaetze zerlegen. Die Einstiegsseite IST die Nutzlast."""
    try:
        daten = json.loads(text or "")
    except (json.JSONDecodeError, ValueError) as exc:
        raise GeraeteAbrufFehler(f"o2-Katalog unlesbar: {exc}") from exc
    if not isinstance(daten, dict) or "hardware" not in daten:
        raise GeraeteAbrufFehler("o2-Katalog ohne Feld 'hardware'")

    out: list[dict] = []
    for h in daten.get("hardware") or []:
        if not isinstance(h, dict):
            continue
        modell = modellname(h)
        angebot = str(h.get("offerName") or "").strip()
        if not modell:
            continue
        if _BUENDEL_RE.search(modell) or _BUENDEL_RE.search(angebot):
            continue

        preisblock = h.get("price") or {}
        preis = _preis(preisblock.get("totalPrice"))
        if preis is None:
            continue

        m = _OFFER_RE.match(angebot)
        speicher = _speicher(m)
        farbe = m.group("farbe").replace("-", " ").strip() if m else ""

        anzahlung = _preis(preisblock.get("oneTimePrice"))
        monatsrate = _preis(preisblock.get("monthlyPrice"))
        laufzeit = _laufzeit(angebot, anzahlung, monatsrate, preis)

        ziel = (
            (h.get("detailWwwAbsoluteCall") or {}).get("constantPayload") or {}
        ).get("link") or {}
        out.append(
            {
                "titel": " ".join(
                    x
                    for x in (modell, f"{speicher} GB" if speicher else "", farbe)
                    if x
                ),
                "strukturierter_name": modell,
                "preis": preis,
                "anzahlung": anzahlung if laufzeit else None,
                "monatsrate": monatsrate if laufzeit else None,
                "laufzeit_monate": laufzeit,
                "zins_effektiv": 0.0 if laufzeit else None,
                "waehrung": "EUR",
                "verfuegbarkeit": "unbekannt",
                "sku": str(h.get("externalId") or "").strip(),
                "ean": "",
                "farbe": farbe,
                "speicher_gb": speicher,
                "url": str(ziel.get("uri") or "").strip(),
                "quelle": "o2_katalog",
            }
        )
    return out


_DAUER_RE = re.compile(r"(\d+)")

_TAG_RE = re.compile(r"<[^>]+>")


def _ohne_markup(text: str) -> str:
    return " ".join(_TAG_RE.sub("", text or "").split())


def _buendelsatz(h: dict, proben: Optional[dict] = None) -> Optional[dict]:
    """Ein Katalogeintrag wird ein Buendel-Rohsatz - oder nichts.

    `proben` ist der Zaehler der PROVIDER-PROBE (FM-2, P5-Auftrag 2): er
    wird VOR jedem Verwurf erhoeht, solange der Satz die Felder UEBERHAUPT
    tragen sollte (kein Zubehoer, Tarifname da). So misst der Lauf jede
    Nacht, ob die Feldstruktur der Antwort noch stimmt - auch wenn am Ende
    kein Satz uebrig bleibt. Auch der TOTALTOD des Referenzfeldes ist eine
    GESCHEITERTE Probe (monthlyPrice komplett weg - P5-Codepruefung S2-1):
    die drei metric-Ebenen haengen an dieser Referenz, ohne sie waere
    "kein Kandidat" die Meldung "Schnittstelle umbau, niemand sieht eine
    Zeile". Die drei Proben selbst sind unveraendert Bedingung, nicht
    Protokoll.
    """
    modell = modellname(h)
    angebot = str(h.get("offerName") or "").strip()
    if not modell:
        return None
    if _BUENDEL_RE.search(modell) or _BUENDEL_RE.search(angebot):
        return None

    buendel = h.get("bundle") or {}
    tarif_name = _ohne_markup(buendel.get("tariffName") or "")
    if not tarif_name:
        return None

    preisblock = h.get("price") or {}
    gesamt = _preis(preisblock.get("totalPrice"))
    monatlich = _preis(preisblock.get("monthlyPrice"))
    anzahlung = _preis(preisblock.get("oneTimePrice"))
    anschluss = _preis(preisblock.get("activationFee"))

    werte = (h.get("ecommerceProductValue") or {}).get("attributes") or {}
    geraet_rate = _preis(werte.get("metric3"))
    tarif_rate = _preis(werte.get("metric2"))

    if proben is not None:
        proben["kandidaten"] = int(proben.get("kandidaten", 0)) + 1
        fehlend: list[str] = []
        if monatlich is None:
            fehlend.append("monthlyPrice")
        else:
            if (
                geraet_rate is None
                or tarif_rate is None
                or not _gleich(geraet_rate + tarif_rate, monatlich)
            ):
                fehlend.append("metric3+metric2")
            if anzahlung is None or not _gleich(
                _preis(werte.get("metric5")), anzahlung
            ):
                fehlend.append("metric5")
            if anschluss is None or not _gleich(
                _preis(werte.get("metric4")), anschluss
            ):
                fehlend.append("metric4")
        if fehlend:
            for name in fehlend:
                proben[name] = int(proben.get(name, 0)) + 1
        else:
            proben["bestanden"] = int(proben.get("bestanden", 0)) + 1

    dauer = _DAUER_RE.search(str(h.get("rateDurationValue") or ""))
    laufzeit = int(dauer.group(1)) if dauer else None
    if laufzeit is None:
        return None
    # Flache Monatssumme - oder ein Preissprung ab Monat X
    # (`nextMonthlyPrices`): Der Gesamtpreis des Katalogs rechnet den
    # Sprung mit (A17 5G: 1 + 24 × 28,49 + 12 × 37,49 = 1.134,64 €);
    # die flache Probe allein würfe den Eintrag weg und das Gerät hätte
    # keine einzige Zeile.
    phasen = None
    if not probe_geht_auf(anzahlung, monatlich, laufzeit, gesamt):
        phasen = _phasen_aus_preissprung(
            preisblock, anzahlung, monatlich, laufzeit, gesamt, geraet_rate
        )
        if phasen is None:
            return None

    if geraet_rate is None or tarif_rate is None:
        return None
    if not _gleich(geraet_rate + tarif_rate, monatlich):
        return None
    if not _gleich(_preis(werte.get("metric5")), anzahlung):
        return None
    if not _gleich(_preis(werte.get("metric4")), anschluss):
        return None

    m = _OFFER_RE.match(angebot)
    speicher = _speicher(m)
    farbe = m.group("farbe").replace("-", " ").strip() if m else ""
    ziel = ((h.get("detailWwwAbsoluteCall") or {}).get("constantPayload") or {}).get(
        "link"
    ) or {}
    satz = {
        "titel": " ".join(
            x for x in (modell, f"{speicher} GB" if speicher else "", farbe) if x
        ),
        "strukturierter_name": modell,
        "farbe": farbe,
        "speicher_gb": speicher,
        "sku": str(h.get("externalId") or "").strip(),
        "angebot": angebot,
        "tarif_name": tarif_name,
        "tarif_slug": str(werte.get("dimension59") or "").strip(),
        "tarif_monatlich": tarif_rate,
        "geraet_zuzahlung": anzahlung,
        "geraet_monatsrate": geraet_rate,
        "anschlusspreis": anschluss,
        "laufzeit_monate": laufzeit,
        "url": str(ziel.get("uri") or "").strip(),
        "quelle": "o2_buendel",
    }
    if phasen is not None:
        satz["tarif_phasen"] = phasen
    return satz


def lies_buendel(text: str, url: str = "", proben: Optional[dict] = None) -> list[dict]:
    """Den Buendelkatalog in Rohsaetze zerlegen.

    Wirft, wenn die Antwort gar keine Buendelantwort ist. Das ist NICHT
    dasselbe wie "keine Buendel gefunden": eine Antwort im Zustand
    `HW_ONLY` an dieser Stelle heisst, dass der Umschalter sich geaendert
    hat, und ihre Geraete als Buendel zu lesen ergaebe 95 Saetze ohne
    Tarif. Ein leeres Ergebnis waere dafuer die falsche Meldung - dieselbe
    Unterscheidung wie bei `GeraeteAbrufFehler` ueberall sonst.

    `proben` (optional, FM-2) sammelt die Existenz-Schwelle der
    Feldebenen fuer diesen Abruf - siehe `_buendelsatz`.
    """
    try:
        daten = json.loads(text or "")
    except (json.JSONDecodeError, ValueError) as exc:
        raise GeraeteAbrufFehler(f"o2-Buendelkatalog unlesbar: {exc}") from exc
    if not isinstance(daten, dict) or "hardware" not in daten:
        raise GeraeteAbrufFehler("o2-Buendelkatalog ohne Feld 'hardware'")

    zustand = (
        (
            (daten.get("hwCatalogSwitcherStateValue") or {}).get(
                "hwOnlyOrBundleSwitcherValue"
            )
            or {}
        ).get("hwOnlyOrBundleState")
        or {}
    ).get("name")
    if zustand != "BUNDLE":
        raise GeraeteAbrufFehler(
            f"o2-Katalog steht auf {zustand!r} statt 'BUNDLE' - diese "
            f"Antwort traegt keine Tarifbuendel"
        )

    out: list[dict] = []
    for h in daten.get("hardware") or []:
        if not isinstance(h, dict):
            continue
        satz = _buendelsatz(h, proben)
        if satz is not None:
            out.append(satz)
    return out


_TIEF_QUELLE = "o2_tarifwahl"
HERLEITUNG_TARIFSUMME = "tarifsumme_minus_geraeterate"

_PAGE_VALUE_RE = re.compile(
    r'<script id="pageValue" type="application/json">(.*?)</script>', re.S
)
_BETRAG_RE = re.compile(r"(-?\d{1,3}(?:\.\d{3})*,\d{2})")


def lies_konfiguration(text: str) -> dict:
    """Die `pdp:PageValue`-Nutzlast - aus der Produktseite ODER der
    Konfigurationsantwort. Beide tragen dieselbe Struktur; die Produktseite
    bettet sie als `<script id="pageValue">` ein."""
    roh = text or ""
    if not roh.lstrip().startswith("{"):
        m = _PAGE_VALUE_RE.search(roh)
        if not m:
            raise GeraeteAbrufFehler("o2-Produktseite ohne pageValue")
        roh = m.group(1)
    try:
        daten = json.loads(roh)
    except (json.JSONDecodeError, ValueError) as exc:
        raise GeraeteAbrufFehler(f"o2-Konfiguration unlesbar: {exc}") from exc
    if not isinstance(daten, dict) or daten.get("@type") != "pdp:PageValue":
        raise GeraeteAbrufFehler("o2-Antwort ist keine pdp:PageValue")
    return daten


def _link(option: dict) -> str:
    return str(
        (((option or {}).get("selectCall") or {}).get("link") or {}).get("uri") or ""
    ).strip()


def _betrag(text) -> Optional[float]:
    m = _BETRAG_RE.search(str(text or ""))
    if not m:
        return None
    return float(m.group(1).replace(".", "").replace(",", "."))


def _zusammenfassung(pv: dict) -> dict:
    """Die Zeilen der Preiszusammenfassung, Beschriftung -> Betrag."""
    ps = pv.get("priceSummary") or {}
    out: dict = {}
    for e in (ps.get("recurringChargesListEntries") or []) + (
        ps.get("nonRecurringChargesListEntries") or []
    ):
        if not isinstance(e, dict):
            continue
        name = _ohne_markup(_TAG_RE.split(str(e.get("description") or ""))[0])
        out[name] = _betrag(e.get("amount"))
    return out


def _ausgewaehlt(optionen) -> Optional[dict]:
    treffer = [o for o in (optionen or []) if isinstance(o, dict) and o.get("selected")]
    return treffer[0] if len(treffer) == 1 else None


def _tarifname(option: dict, pv: dict) -> str:
    """Der Tarifname so, wie der Katalog ihn schreibt.

    Die Produktseite nennt "O2 Mobile on Demand M Plus mit 50 GB+", der
    Katalog "... (24 Mon.)"; die Mindestlaufzeit steht auf der Seite im
    ausgewaehlten Laufzeitknopf ("Monate 24"). Beide Teile stammen aus der
    Antwort. Zusammengesetzt ergeben sie dieselbe Buendel-ID wie der
    Katalogsatz desselben Tarifs (`tco_model.buendel_id` geht ueber den
    Namen), und die Zeitreihe reisst nicht ab. Ohne lesbare Mindestlaufzeit
    bleibt der Name der Seite stehen.
    """
    name = _ohne_markup(option.get("displayValue") or "")
    dauer = _ausgewaehlt((pv.get("tariff") or {}).get("tariffDurationOptions"))
    m = _DAUER_RE.search(str((dauer or {}).get("displayValue") or ""))
    return f"{name} ({m.group(1)} Mon.)" if (name and m) else name


def _gemessen(pv: dict) -> Optional[dict]:
    """Der direkt gemessene Satz einer Antwort - ihr ausgewaehlter Tarif.

    Gelesen wird die PREISZUSAMMENFASSUNG, die der Kunde auf der Seite
    sieht ("Geraet mtl. (36 Raten):", "Tarif mtl. (Mindestlaufzeit 24
    Monate):", "Geraet Anzahlung:", "einmaliger Anschlusspreis") - NICHT
    der Trackingblock. Gemessen am 29.09.2026, iPhone 18 Pro 256 GB mit 24
    Raten: metric2 nennt 34,99 EUR, die Zusammenfassung 24,99 EUR, und
    nur die zweite geht mit der Rate (65,00) auf die typisierte Summe des
    Tarifs (`monthlyCharges` 89,99) auf. Die Probe ist Bedingung:
    Geraeterate + Tarifbetrag == monthlyCharges. Dazu die Laufzeitprobe:
    Ratenknopf ("36 Monate"), Angebotsname ("-36xhigh") und die
    Ratenzeile ("(36 Raten)") nennen dieselbe Zahl. Geht eine nicht auf,
    gibt es keinen Satz. Aus dem Trackingblock kommt nur der Tarif-Slug.
    """
    hw = pv.get("hardware") or {}
    option = _ausgewaehlt((pv.get("tariff") or {}).get("tariffOptions"))
    zahlung = _ausgewaehlt(hw.get("paymentOptions"))
    if option is None or zahlung is None:
        return None
    angebot = str(hw.get("offerName") or "").strip()
    m_raten, raten = _RATEN_RE.search(angebot), ratenzahl_im_knopf(zahlung)
    if raten is None or not m_raten or int(m_raten.group("raten")) != raten:
        return None
    zeilen = _zusammenfassung(pv)
    rate = zeilen.get(f"Gerät mtl. ({raten} Raten):")
    tarif_zeilen = [v for k, v in zeilen.items() if k.startswith("Tarif mtl.")]
    tarif_rate = tarif_zeilen[0] if len(tarif_zeilen) == 1 else None
    anzahlung = zeilen.get("Gerät Anzahlung:")
    anschluss = zeilen.get("einmaliger Anschlusspreis")
    summe = _preis(option.get("monthlyCharges"))
    if None in (rate, tarif_rate, anzahlung, anschluss, summe):
        return None
    if not _gleich(rate + tarif_rate, summe):
        return None
    werte = (pv.get("ecommerceProductValue") or {}).get("attributes") or {}
    return {
        "angebot": angebot,
        "laufzeit": raten,
        "rate": rate,
        "tarif_rate": tarif_rate,
        "anzahlung": anzahlung,
        "anschluss": anschluss,
        "summe": summe,
        "slug": str(werte.get("dimension59") or "").strip(),
        "name": _tarifname(option, pv),
        "anzeige": _ohne_markup(option.get("displayValue") or ""),
    }


def referenz_aus(seiten: list) -> Optional[dict]:
    """Aus einem vollstaendigen Tarifdurchlauf die Referenz - oder nichts.

    `seiten` sind die Antworten EINES Geraets (ein Speicher, eine
    Laufzeit), je Tarif eine; ein Eintrag `None` ist ein gescheiterter
    Abruf und macht den Durchlauf unvollstaendig. Geliefert wird je
    Tarifanzeige Slug und Anschlusspreis - aber nur, wenn die zwei Befunde
    aus dem Kopf dieses Abschnitts an diesem Durchlauf halten
    (`o2_referenz.tarife_aus`).
    """
    return tarife_aus([_gemessen(pv) if pv else None for pv in seiten])


def _rohsatz(
    basis: dict,
    g: dict,
    name: str,
    slug: str,
    tarif_rate: float,
    anschluss: float | None,
    url: str,
) -> dict:
    m = _OFFER_RE.match(g["angebot"])
    speicher = _speicher(m)
    farbe = m.group("farbe").replace("-", " ").strip() if m else ""
    modell = basis.get("strukturierter_name") or ""
    return {
        "titel": " ".join(
            x for x in (modell, f"{speicher} GB" if speicher else "", farbe) if x
        ),
        "strukturierter_name": modell,
        "farbe": farbe,
        "speicher_gb": speicher,
        "sku": basis.get("sku") or "",
        "angebot": g["angebot"],
        "tarif_name": name,
        "tarif_slug": slug,
        "tarif_monatlich": tarif_rate,
        "geraet_zuzahlung": g["anzahlung"],
        "geraet_monatsrate": g["rate"],
        "anschlusspreis": anschluss,
        "laufzeit_monate": g["laufzeit"],
        "url": belegadresse(url, slug, g["laufzeit"], g["angebot"]),
        "quelle": _TIEF_QUELLE,
    }


def _zaehle(z: dict, name: str, n: int = 1) -> None:
    z[name] = int(z.get(name, 0)) + n


def _ausgang(
    z: dict, basis: dict, pv: dict, tarif_name: str, ausgang: str,
    grund: str, url: str,
) -> None:
    """Strukturierter Ausgang einer Kombination ohne Satz, wie bei
    congstar/Telekom: Modell, Tarif, Kundengruppe, Variante und
    Ratenlaufzeit stehen am Eintrag. `kein_angebot` heisst: Die
    Shop-Antwort selbst bietet diese Kombination nicht an
    (Tarifoption `disabled`). Angebotene Optionen, die an Probe,
    Referenz oder Plausibilität scheitern, sind `keine_zeilen` -
    eine Leserlücke, kein Wegfall (Lauf #12: eine einzelne
    verworfene Zeile war nachträglich nicht mehr zuzuordnen)."""
    angebot = str((pv.get("hardware") or {}).get("offerName") or "")
    m = _OFFER_RE.match(angebot)
    laufzeit = None
    treffer = re.search(r"-(\d+)x", angebot)
    if treffer:
        laufzeit = int(treffer.group(1))
    eintrag = {
        "geraet": basis.get("strukturierter_name") or "",
        "tarif_name": tarif_name,
        "kundengruppe": (
            "young" if pv.get("targetGroup") == "STUDENTEN"
            or angebot.startswith("studenten-") else "Standard"),
        "speicher_gb": _speicher(m) if m else None,
        "farbe": m.group("farbe").replace("-", " ").strip() if m else "",
        "zahlweise": f"Raten {laufzeit} Monate" if laufzeit else "",
        "laufzeit_monate": laufzeit,
        "ausgang": ausgang,
        "grund": grund,
        "url": url,
    }
    liste = z.setdefault("ausgaenge", [])
    if eintrag not in liste:
        liste.append(eintrag)


def saetze_aus_konfiguration(
    pv: dict,
    basis: dict,
    referenz: Optional[dict],
    url: str,
    zaehler: Optional[dict] = None,
) -> list[dict]:
    """Alle Buendel einer Antwort: der gemessene Tarif plus die abgeleiteten.

    Nur mit Referenz, wenn der eigene Tarif dort denselben Slug traegt
    (`o2_referenz.gleicher_slug`), nur fuer Tarife, die sie kennt; Verzicht und Phase
    gezaehlt (`o2_phasen`), Anschluss nur aus der eigenen Option (`o2_anschluss`).
    Warum abgeleitet statt gemessen: docs/geraete/ist-zustand-preise.md (21.11.2026)
    """
    z = zaehler if zaehler is not None else {}
    for option in (pv.get("tariff") or {}).get("tariffOptions") or []:
        if isinstance(option, dict) and option.get("disabled") is True:
            _ausgang(z, basis, pv, _tarifname(option, pv),
                     "kein_angebot",
                     "Tarifoption in der Produktantwort deaktiviert "
                     "(disabled)", url)
    optionen = angebotene(pv, z)
    g = _gemessen(pv)
    if g is None:
        _zaehle(z, "ohne_probe")
        for option in optionen:
            _ausgang(z, basis, pv, _tarifname(option, pv),
                     "keine_zeilen",
                     "angebotene Tarifoption ohne bestandene Probe "
                     "der Produktantwort", url)
        return erfasst(z, optionen, [])
    out = [
        _rohsatz(basis, g, g["name"], g["slug"], g["tarif_rate"], g["anschluss"], url)
    ]
    uri = _link(_ausgewaehlt(optionen) or {})
    out[0]["tarif_phasen"] = o2_phasen(pv, uri, g, g["tarif_rate"], z, gemessen=True)
    _zaehle(z, "gemessen")
    if referenz is None:
        for option in optionen:
            if not option.get("selected"):
                _ausgang(z, basis, pv, _tarifname(option, pv),
                         "keine_zeilen",
                         "angebotene Tarifoption ohne Referenz",
                         url)
        return erfasst(z, optionen, out)
    if not gleicher_slug(referenz, g):
        _zaehle(z, "referenz_widerspricht")
        for option in optionen:
            if not option.get("selected"):
                _ausgang(z, basis, pv, _tarifname(option, pv),
                         "keine_zeilen",
                         "angebotene Tarifoption, Referenz "
                         "widerspricht dem eigenen Tarif", url)
        return erfasst(z, optionen, out)
    fussnoten = fussnoten_tragen(_ausgewaehlt(optionen) or {}, g["anschluss"])
    for option in optionen:
        if option.get("selected"):
            continue
        ref = referenz.get(_ohne_markup(option.get("displayValue") or ""))
        summe = _preis(option.get("monthlyCharges"))
        if ref is None or summe is None:
            _zaehle(z, "ohne_referenz")
            _ausgang(z, basis, pv, _tarifname(option, pv),
                     "keine_zeilen",
                     "angebotene Tarifoption ohne Referenz oder "
                     "ohne Monatssumme", url)
            continue
        tarif_rate = round(summe - g["rate"], 2)
        if tarif_rate <= 0:
            _zaehle(z, "unplausibel")
            _ausgang(z, basis, pv, _tarifname(option, pv),
                     "keine_zeilen",
                     "abgeleiteter Tarifpreis unplausibel "
                     f"({tarif_rate:.2f} EUR)", url)
            continue
        anschluss = abgeleiteter_anschluss(option, z, fussnoten)
        name = _tarifname(option, pv)
        satz = _rohsatz(basis, g, name, ref["slug"], tarif_rate, anschluss, url)
        satz["tarif_phasen"] = o2_phasen(pv, _link(option), g, tarif_rate, z)
        satz["herleitung"] = HERLEITUNG_TARIFSUMME
        out.append(satz)
        _zaehle(z, "abgeleitet")
    return erfasst(z, optionen, out)


def _hole_seite(hole, url: str, z: dict) -> Optional[dict]:
    _zaehle(z, "abrufe")
    try:
        return lies_konfiguration(hole(url))
    except GeraeteAbrufFehler as exc:
        _zaehle(z, "unlesbar")
        z.setdefault("ausgaenge", []).append({
            "url": url,
            "ausgang": "blockiert" if getattr(exc, "schutz", False)
                       else "fehler",
            "grund": f"Seite nicht lesbar ({exc})",
        })
        log.info("o2-Vertiefung: %s nicht lesbar (%s)", url, exc)
    except Exception as exc:  # noqa: BLE001
        _zaehle(z, "unlesbar")
        z.setdefault("ausgaenge", []).append({
            "url": url, "ausgang": "fehler",
            "grund": f"Seite nicht abrufbar "
                     f"({type(exc).__name__}: {exc})",
        })
        log.warning(
            "o2-Vertiefung: %s nicht abrufbar (%s: %s)",
            url,
            type(exc).__name__,
            str(exc)[:120],
        )
    return None


def _folgeseiten(hole, weiter, z: dict, seite: dict, art: str, *rest, **kw) -> list:
    """(Antwort, Adresse) je nicht gewählter Option ``art`` mit Ratenzahl."""
    abruf = partial(_hole_seite, hole, z=z)
    return folgeseiten(abruf, _link, weiter, z, seite, art, *rest, **kw)


def _varianten_inventar(antworten: list, basis: dict, url: str,
                        unvollstaendig: bool) -> dict | None:
    """Die Varianten-Matrix, die der Shop selbst nennt: je gelesener
    Seite ihre Farb-Optionen an der gewählten Speicherstufe und ihre
    Speicher-Optionen an der gewählten Farbe. Eine Kombination, die
    in keiner Optionsliste steht, bietet der Shop nicht an - das ist
    der Beleg für einen Variantenwegfall (Lauf #21: iPhone 17 Pro
    Max Tiefblau steht nur bei 512 GB in den Farb-Optionen, bei
    256 GB nennt die Seite nur Cosmic Orange). War eine Folgeseite
    nicht lesbar, ist die Matrix unvollständig und belegt nichts."""
    paare: set[tuple[int, str]] = set()
    for pv, _pv_url in antworten:
        hw = (pv or {}).get("hardware") or {}
        farben = [str(o.get("displayValue") or "").strip()
                  for o in hw.get("colorOptions") or []
                  if isinstance(o, dict)
                  and str(o.get("displayValue") or "").strip()
                  and o.get("disabled") is not True]
        stufen = []
        for o in hw.get("storageOptions") or []:
            if not isinstance(o, dict) or o.get("disabled") is True:
                continue
            treffer = re.search(r"(\d+)\s*GB",
                                str(o.get("displayValue") or ""))
            if treffer:
                stufen.append(int(treffer.group(1)))
        gewaehlte_farbe = next(
            (str(o.get("displayValue") or "").strip()
             for o in hw.get("colorOptions") or []
             if isinstance(o, dict) and o.get("selected")), "")
        gewaehlte_stufe = next(
            (int(re.search(r"(\d+)\s*GB",
                           str(o.get("displayValue") or "")).group(1))
             for o in hw.get("storageOptions") or []
             if isinstance(o, dict) and o.get("selected")
             and re.search(r"(\d+)\s*GB",
                           str(o.get("displayValue") or ""))), None)
        if gewaehlte_stufe is not None:
            paare.update((gewaehlte_stufe, farbe) for farbe in farben)
        if gewaehlte_farbe:
            paare.update((stufe, gewaehlte_farbe) for stufe in stufen)
    if not paare:
        return None
    return {
        "geraet": basis.get("strukturierter_name") or "",
        "url": url,
        "varianten": [
            {"speicher_gb": speicher, "farbe": farbe}
            for speicher, farbe in sorted(paare)],
        "speicher_angeboten": sorted({s for s, _f in paare}),
        "unvollstaendig": unvollstaendig,
    }


def vertiefe_buendel(
    hole, rohsaetze: list, weiter=None, zaehler: Optional[dict] = None, zusatz=None
) -> list[dict]:
    """Je Katalogbuendel alle Speicher x Laufzeiten x Tarife als Rohsaetze.

    `hole(url) -> text` ist der gebremste Abruf des Sammlers (robots,
    Abstand, Besuchszeit). `weiter()` sagt, ob noch Zeit ist; ohne Zeit
    hoert die Vertiefung auf und behaelt, was sie hat - die Katalogsaetze
    stehen ohnehin. Geliefert werden NUR die Saetze der Vertiefung; das
    Zusammenfuehren mit dem Katalog macht `fuehre_zusammen`. Tarife, die
    die Referenz des ersten Geraets nicht kennt, probt `o2_referenz`.
    """
    z = zaehler if zaehler is not None else {}
    weiter = weiter or (lambda: True)
    stand = Referenzstand(
        lambda u: _hole_seite(hole, u, z), _gemessen, _link, _ohne_markup, weiter, z
    )
    folge = partial(_folgeseiten, hole, weiter, z)
    gesehen: set = set()
    out: list[dict] = []
    jung: list = []
    for basis in rohsaetze or []:
        url = str(basis.get("url") or "").strip()
        if not url or basis.get("quelle") != "o2_buendel":
            continue
        if not weiter():
            _zaehle(z, "frist")
            z.setdefault("ausgaenge", []).append({
                "geraet": basis.get("strukturierter_name") or "",
                "ausgang": "fehler",
                "grund": "Vertiefung wegen Frist nicht gelesen",
                "url": url,
            })
            break
        start = _hole_seite(hole, url, z)
        if start is None:
            z.setdefault("ausgaenge", []).append({
                "geraet": basis.get("strukturierter_name") or "",
                "ausgang": "fehler",
                "grund": "Startseite der Vertiefung nicht lesbar",
                "url": url,
            })
            continue
        _zaehle(z, "geraete")
        if young_link(start):
            jung.append((basis, url, young_link(start)))
        # Alle angebotenen Farben x Speicher x Ratenzahlen: Der Katalog
        # führt nur eine Farbe, die Produktseite bietet alle an. Nur die
        # gewählte Farbe zu lesen liess die übrigen ohne Ausgang
        # verschwinden, sobald der Shop die Vorgabe-Farbe wechselte
        # (Lauf #13, iPhone 16 Pro gebraucht).
        ausgaenge_vor = len(z.get("ausgaenge") or [])
        antworten = varianten_antworten(
            start, url, lambda seite, art: folge(seite, art, basis), z)
        # Eine nicht lesbare Farb-/Speicher-/Ratenseite ist ein Ausgang
        # dieses Geräts (Tor Regel 7), nicht nur eine Adresse.
        for ausgang in (z.get("ausgaenge") or [])[ausgaenge_vor:]:
            ausgang.setdefault(
                "geraet", basis.get("strukturierter_name") or "")
            ausgang.setdefault("kundengruppe", "Standard")
        # Varianten-Inventar aus den Optionslisten des Shops: belegt
        # einen Variantenwegfall (Farbe nur noch an einer anderen
        # Speicherstufe), statt dass Zeilen ohne Ausgang verschwinden
        # (Lauf #21). Nicht lesbare Folgeseiten machen es unvollständig.
        unvollstaendig = any(
            a.get("ausgang") in ("fehler", "blockiert")
            for a in (z.get("ausgaenge") or [])[ausgaenge_vor:])
        inventar = _varianten_inventar(
            antworten, basis, url, unvollstaendig)
        if inventar:
            z.setdefault("varianten_je_modell", []).append(inventar)
        stand.erster_durchlauf(start)
        modell = _OFFER_RE.match(str(start["hardware"].get("offerName") or ""))
        for pv, pv_url in antworten:
            angebot = str((pv.get("hardware") or {}).get("offerName") or "")
            m = _OFFER_RE.match(angebot)
            if angebot in gesehen or (m and modell and m["slug"] != modell["slug"]):
                continue
            gesehen.add(angebot)
            stand.ergaenze(pv, url)
            beleg = url if "/e-shop/rest/" in pv_url else pv_url
            out.extend(saetze_aus_konfiguration(pv, basis, stand.tarife, beleg, z))
    # Young-Nachweis (08.12.2026): Wie viele der vertieften Geräte tragen
    # überhaupt einen Young-Link ("Unter 29 Jahre") auf ihrer Startseite -
    # ohne diese Zähler ist nicht unterscheidbar, ob o2 kein Young mit
    # Gerät anbietet, die Zeit aufgebraucht war oder die Young-Referenz
    # scheiterte. `geraete` zählt die gelesenen Startseiten.
    z["young_geraete_mit_link"] = len(jung)
    z["young_geraete_ohne_link"] = int(z.get("geraete", 0)) - len(jung)
    return out + vertiefe_young(
        jung,
        weiter,
        z,
        abruf=lambda u, zz: _hole_seite(hole, u, zz),
        folge=lambda w, zz: partial(_folgeseiten, hole, w, zz, nur_treffer=True),
        referenz=lambda ab, w, zz: Referenzstand(
            ab, _gemessen, _link, _ohne_markup, w, zz
        ),
        saetze_aus=saetze_aus_konfiguration,
    )


def fuehre_zusammen(katalog: list, tief: list) -> list:
    """Katalogsaetze plus Vertiefung, ohne dasselbe Buendel zweimal.

    Derselbe Hardware-Angebotsname (Speicher, Farbe, Ratenzahl) mit
    demselben Tarif-Slug ist dasselbe Buendel; der Katalogsatz bleibt dann
    stehen und die Vertiefung faellt weg. Er ist ueber seine Proben gegen
    den typisierten Katalogpreis gelaufen, und seine Adresse ist die
    Produktseite genau dieses Buendels; die Phase der Vertiefung uebernimmt
    er (`ratenlaufzeit.katalog_mit_phasen`).
    """
    schon = {(s.get("angebot"), s.get("tarif_slug")) for s in katalog}
    return katalog_mit_phasen(katalog, tief) + [
        s for s in tief if (s.get("angebot"), s.get("tarif_slug")) not in schon
    ]
