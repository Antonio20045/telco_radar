"""Liest eine Produktseite der Telekom: Vollzahlung und Raten eines Geräts mit
einem Tarif.

Die Preise stehen in `window.__INITIAL_STATE__`. Übernommen wird nur, was mit den
Summen übereinstimmt, die der Shop selbst nennt. Geladen werden die Seiten in
`telekom_browser`. Gelesen wird je Gerät der Speicher, den der Shop vorwählt; die
anderen haben keine eigene Adresse.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from telco_radar.collect.geraete.telekom import zustand
from telco_radar.geraete_model import sku_id
from telco_radar.tarif_model import Preisphase
from telco_radar.tco_model import AKTION_GERAETERABATT, Aktion, Buendel

from .lesen import HEUTE, Lauf

RATENSTUFEN = ("12", "24", "36")
RATEN_AB_EUR = 60.0
"""Ab diesem Gerätepreis nach Tarifrabatt bietet die Telekom Raten an. Gemessen
01.01.2027: ohne Raten höchstens 59 €, mit Raten ab 79 €."""
CENT = 0.01


@dataclass(frozen=True)
class Tarif:
    """Ein Tarif, mit dem jedes Gerät abgefragt wird."""

    name: str
    kennung: str

    @property
    def jung(self) -> bool:
        """Nur für junge Kunden; die Seite braucht dann auch die Kategorie."""
        return self.name.endswith("Young")

    def seite(self, geraet: Geraet) -> str:
        """Die Produktseite mit diesem Tarif."""
        kategorie = f"&tariffCategoryId={KATEGORIE_YOUNG}" if self.jung else ""
        return f"{geraet.url}?tariffId={self.kennung}{kategorie}"


@dataclass(frozen=True)
class Geraet:
    """Ein Gerät der Liste mit der Adresse seiner Produktseite."""

    name: str
    kennung: str
    url: str


KATEGORIE_YOUNG = "page-1679"
TARIFE = (
    Tarif("MagentaMobil XS", "MF_17779"),
    Tarif("MagentaMobil S", "MF_17785"),
    Tarif("MagentaMobil M", "MF_17791"),
    Tarif("MagentaMobil L", "MF_17797"),
    Tarif("MagentaMobil XL", "MF_17803"),
    Tarif("MagentaMobil S Young", "MF_17731"),
    Tarif("MagentaMobil M Young", "MF_17737"),
    Tarif("MagentaMobil L Young", "MF_17743"),
    Tarif("MagentaMobil XL Young", "MF_17749"),
)


class Seitenfehler(Exception):
    """Die Seite ist da, aber ihre Preise lassen sich nicht sicher lesen."""


class UnvollstaendigeSeite(Seitenfehler):
    """Die Seite verschweigt Tarif oder Raten. Kurz darauf nennt sie sie meist:
    Am 01.01.2027 fehlten die Raten auf 466 von 495 Seiten."""


@dataclass
class Seite:
    """Was eine Produktseite über ein Gerät mit einem Tarif sagt."""

    tarif_name: str
    speicher: int | None
    farbe: str
    stufen: dict[str, list[dict]]
    """Zahlweisen nach Zahl der Raten; „0“ ist die Vollzahlung."""
    summen: list[dict]
    """Die Beträge, die der Shop für jede Zahlweise selbst ausrechnet."""
    anschluss: float
    geraeterabatt: float
    """Rabatt des Tarifs auf das Gerät; der Gerätepreis enthält ihn schon."""
    phasen: list[Preisphase] = field(default_factory=list)


def lies_seite(
    html: str, url: str, geraet: Geraet, tarif: Tarif, lauf: Lauf
) -> list[Buendel]:
    """Je Zahlweise ein Bündel; was fehlt oder sich widerspricht, steht in `lauf`."""
    seite = _lies_zustand(zustand(html), tarif)
    aktionen = []
    if seite.geraeterabatt:
        aktionen = [
            Aktion(
                art=AKTION_GERAETERABATT,
                bedingung="Tarifrabatt auf den Gerätepreis, steckt schon "
                "im gemessenen Gerätepreis",
                quelle_url=url,
                betrag=seite.geraeterabatt,
                eingerechnet=True,
            )
        ]
    buendel = []
    for stufe in ("0", *RATENSTUFEN):
        raten = int(stufe) or None
        try:
            anzahlung, rate = _preise(seite, stufe)
        except (_NichtImAngebot, Seitenfehler) as exc:
            lauf.ausgang(
                "kein_angebot" if isinstance(exc, _NichtImAngebot) else "keine_zeilen",
                str(exc),
                geraet=geraet.name,
                tarif_name=seite.tarif_name,
                kundengruppe="young" if tarif.jung else "Standard",
                speicher_gb=seite.speicher,
                farbe=seite.farbe,
                zahlweise=f"Raten {raten} Monate"
                if raten
                else "Einmalzahlung mit Tarif",
                laufzeit_monate=raten or "",
                url=url,
            )
            continue
        mehrere = len(seite.phasen) > 1
        buendel.append(
            Buendel(
                sku_id=sku_id(geraet.kennung, seite.speicher, seite.farbe or None),
                anbieter="Telekom",
                tarif_name=seite.tarif_name,
                tarif_id=tarif.kennung,
                tarif_monatlich=seite.phasen[0].betrag,
                tarif_listenpreis=seite.phasen[-1].betrag if mehrere else None,
                tarif_phasen=list(seite.phasen) if mehrere else [],
                kundengruppe="young" if tarif.jung else None,
                geraet_zuzahlung=anzahlung,
                geraet_monatsrate=rate,
                laufzeit_monate=raten,
                anschlusspreis=seite.anschluss,
                aktionen=aktionen,
                quelle_url=url,
                abgerufen_am=HEUTE,
                herleitung="telekom_produktseite",
            )
        )
    return buendel


def _lies_zustand(staat: dict, tarif: Tarif) -> Seite:
    produkt = staat.get("productDetailed") or {}
    daten = produkt.get("productDetailsData") or {}
    gewaehlt = (daten.get("contextBar") or {}).get("selectedTariff") or {}
    kennung = str(gewaehlt.get("id") or "")
    name = str(gewaehlt.get("name") or "").strip()
    if not kennung or (kennung == tarif.kennung and not name):
        raise UnvollstaendigeSeite("Seite nennt keinen Tarif")
    if kennung != tarif.kennung:
        raise Seitenfehler(f"Seite nennt Tarif {kennung} statt {tarif.kennung}")
    stufen = produkt.get("installmentConfiguratorItems") or {}
    if _raten_fehlen(stufen, daten):
        raise UnvollstaendigeSeite("Seite nennt keine Raten")
    summen = [p for p in daten.get("totalPrices") or [] if isinstance(p, dict)]
    merkmale = {
        m.get("name"): str(m.get("label") or "")
        for m in produkt.get("selectedAttributes") or []
    }
    rabatte = (produkt.get("totalSavings") or {}).get("discounts") or []
    return Seite(
        tarif_name=name,
        speicher=_speicher_gb(merkmale.get("storage", "")),
        farbe=merkmale.get("colour", ""),
        stufen=stufen,
        summen=summen,
        anschluss=_anschluss(summen, tarif),
        geraeterabatt=next(
            (
                float(r.get("discount") or 0)
                for r in rabatte
                if r.get("name") == "tariffBasedDeviceDiscount"
            ),
            0.0,
        ),
        phasen=_phasen(summen, tarif),
    )


def _raten_fehlen(stufen: dict, daten: dict) -> bool:
    """Ohne Raten ist eine Seite nur vollständig, wenn das Gerät wenig kostet."""
    if any(stufen.get(stufe) for stufe in RATENSTUFEN):
        return False
    voll = _euro((stufen.get("0") or [{}])[0].get("basePrice"))
    details = (daten.get("tariff") or {}).get("additionalVariantDetails") or {}
    return voll is None or voll - (details.get("discount") or 0) >= RATEN_AB_EUR


def _anschluss(summen: list[dict], tarif: Tarif) -> float:
    for posten in summen:
        if posten.get("id") == f"{tarif.kennung}-OTC-Price":
            return float(posten["actualValue"])
    raise Seitenfehler("Seite nennt keinen Anschlusspreis")


def _phasen(summen: list[dict], tarif: Tarif) -> list[Preisphase]:
    """Der Tarifpreis ab Monat 1: eine Phase ohne Ende, bei Aktionspreis mit Ende
    und einer zweiten zum Listenpreis."""
    phasen = []
    for posten in summen:
        if posten.get("id") != f"{tarif.kennung}-MRC-Price":
            continue
        ab = (posten.get("recurringChargeStartShift") or 0) + 1
        bis = None
        if _ist_aktionspreis(posten):
            ab, bis = 1, posten.get("recurringChargeOccurrence")
            if bis in (None, -1):
                raise Seitenfehler("Aktionspreis ohne Ende")
        phasen.append(Preisphase(ab, bis, float(posten["discountedValue"])))
    phasen.sort(key=lambda p: p.von_monat)
    anfang: int | None = 1
    for phase in phasen:
        if phase.von_monat != anfang:
            raise Seitenfehler("Tarifpreis nicht für jeden Monat genannt")
        anfang = phase.bis_monat + 1 if phase.bis_monat else None
    if not phasen or anfang is not None:
        raise Seitenfehler("Seite nennt keinen vollständigen Tarifpreis")
    return phasen


def _ist_aktionspreis(posten: dict) -> bool:
    return any(
        r.get("name") == "promotionDiscount" for r in posten.get("discounts") or []
    )


class _NichtImAngebot(Exception):
    """Die Seite bietet diese Zahlweise nicht an."""


def _preise(seite: Seite, stufe: str) -> tuple[float, float | None]:
    """Anzahlung und Rate einer Zahlweise, geprüft gegen die Summen des Shops."""
    if not seite.stufen.get(stufe):
        raise _NichtImAngebot(f"Ratenstufe {stufe} fehlt in der Produktantwort")
    posten = seite.stufen[stufe][0]
    gesamt = _euro(posten.get("basePrice"))
    if gesamt is None:
        raise Seitenfehler("Gerätepreis fehlt")
    if stufe == "0":
        einmalig = [
            p.get("actualValue")
            for p in seite.summen
            if p.get("priceType") == "upfrontPrice"
            and str(p.get("id")).endswith("-Price")
        ]
        if not any(_gleich(wert, gesamt + seite.anschluss) for wert in einmalig):
            raise Seitenfehler("Vollzahlung widerspricht der Summe des Shops")
        return gesamt, None
    anzahlung, rate = posten.get("upfrontPrice"), posten.get("recurringPrice")
    if anzahlung is None or rate is None:
        raise Seitenfehler("Anzahlung oder Rate fehlt")
    if not _gleich(gesamt, anzahlung + int(stufe) * rate):
        raise Seitenfehler("Raten widersprechen dem Gerätepreis")
    plan = posten.get("installmentId")
    einmalig = [
        p.get("actualValue") for p in seite.summen if p.get("id") == f"{plan}_upfront"
    ]
    if not einmalig or not _gleich(einmalig[0], anzahlung + seite.anschluss):
        raise Seitenfehler("Anzahlung widerspricht der Summe des Shops")
    if not _monatssummen_stimmen(seite, f"{plan}_recurring", rate):
        raise Seitenfehler("Rate widerspricht der Monatssumme des Shops")
    return float(anzahlung), float(rate)


def _monatssummen_stimmen(seite: Seite, kennung: str, rate: float) -> bool:
    """Der Shop nennt Rate plus Tarif, bei zwei Preisphasen für jede eine Summe."""
    genannt = sorted(
        (
            (not _ist_aktionspreis(p), p.get("discountedValue"))
            for p in seite.summen
            if p.get("id") == kennung and p.get("groups") == ["device", "tariff"]
        ),
        key=lambda eintrag: eintrag[0],
    )
    erwartet = [(p.bis_monat is None, rate + p.betrag) for p in seite.phasen]
    return len(genannt) == len(erwartet) and all(
        ohne_ende == soll_ohne_ende and _gleich(wert, soll)
        for (ohne_ende, wert), (soll_ohne_ende, soll) in zip(
            genannt, erwartet, strict=True
        )
    )


def _gleich(wert: Any, soll: float) -> bool:
    """Auf den Cent, weil der Shop seine Summen rundet."""
    return wert is not None and round(abs(float(wert) - soll), 4) <= CENT


def _euro(text: Any) -> float | None:
    """„1.099 €“ wird 1099.0."""
    ziffern = re.sub(r"[^\d,]", "", str(text or "")).replace(",", ".")
    return float(ziffern) if ziffern else None


def _speicher_gb(text: str) -> int | None:
    """„256 GB“ wird 256, „1 TB“ wird 1024."""
    ziffern = re.sub(r"\D", "", text)
    if not ziffern:
        return None
    return int(ziffern) * (1024 if "TB" in text.upper() else 1)
