"""Vodafone: der Aktionspreis des Tarifs als Preisphase (Datenkonzept Geräte, R. 3).

BEFUND 07.10.2026
-----------------
vodafone.de/privat/handys/iphone-17-pro.html, GigaMobil XS mit 24 Raten: „pro Monat
73,45 €“, durchgestrichen 81,45 €. Der Bestand rechnete 31,95 € Tarif + 49,50 € Rate =
81,45 €, weil `vodafone.py` nur `withoutDiscounts` las. Die 8,00 € Unterschied sind der
Online-Vorteil auf den Tarif, und dieselbe Antwort nennt ihn mit Dauer.

EINE DEFINITION DES TARIFPREISES
--------------------------------
`tarif_monatlich` ist wie bei o2 (Tarifrate der Konfiguration), congstar (`discounted`)
und dem Klick-Crawler (Phase ab Monat 1) der Tarifpreis, den die Seite in Monat 1
zeigt: 23,95 €. Den Listenpreis ohne Rabatt (31,95 €) trägt `tarif_listenpreis`.
Karte, Export und Katalog lesen damit dieselbe Zahl, mit der die Kernzahl rechnet;
Regel 3 (Tarif zum SIM-only-Preis) prüft den Listenpreis. Seit dieser Lesart misst
Vodafone in Rechenweise 2 (`rechenweise`): ältere Zeilen sind nicht vergleichbar.

RABATTIERT WIRD DER TARIF, NICHT DAS GERÄT
------------------------------------------
`withDiscounts` steht in allen gespeicherten Kompositionen (Fixtures vom 28.08., 05.09.,
29.09. und 07.10.2026) nur unter `priceByComponent.tariff.priceByType.rate.month`, nie
an der Geräterate und nie an einem Einmalbetrag. Die Gesamtrate bestätigt es in jedem
Monat: `totalMonthlyRatePrice.withDiscounts` = Tarifphase + unrabattierte Geräterate
(iPhone 17 Pro, Mobil XS, 36 Raten: 23,95 + 33,00 = 56,95 € in Monat 1–24). Geht diese
Probe nicht auf, ist offen, welcher Posten rabattiert ist.

DIE DAUER STEHT AN DER PHASE, DER GRUND AM POSTEN
-------------------------------------------------
Jede Phase von `withDiscounts` trägt `recurrenceStart` und `recurrenceEnd` (gemessen
1–24; bei 12 Raten 1–12 und 13–24, weil der Ratenzahlungsrabatt mit der letzten Rate
endet). Der Preis danach ist `withoutDiscounts`, belegt bis zu dessen `recurrenceEnd`;
Monate dahinter nennt die Antwort nicht (ab Monat 25 nur die Geräterate). Seit
22.11.2026 gilt dort der Listenpreis ohne den befristeten Online-Vorteil als Phase ab
dem Monat nach der letzten Phase, ohne Ende (`_folgepreis`; Antonio: nach dem Ende
eines befristeten Rabatts gilt der reguläre Listenpreis). Ohne Aktionspreis bleibt der
Preis ein flacher Grundpreis bis zur letzten Rate (Antonio, 08.12.2026).

Die Posten nennt nur die Tarifantwort, je Tarif
unter `atomics[].discount.monetary[]` (Mobil XS: „24 Monate: 25 % Vorteil auf
Tarifpreis ohne Hardwarezuzahlung“, −8,00 €); `vodafone._buendel_aus_tarifantwort`
hängt diesen Block unter `RABATTPOSTEN` an jede Komposition des Tarifs.

WAS EINGEHT UND WAS NICHT
-------------------------
Vergleichsgrundlage ist ein Neuvertrag mit Ratenkauf. Es zählen Neukunden-Vorteil,
„200 € Hardware-Bonus (Du sparst 8,34 € pro Monat, 24 Monate lang)“ und
Ratenzahlungsrabatt: die Bestellstrecke zieht sie ohne Antrag ab. Ein Posten mit
Bedingung (`BEDINGTE_POSTEN`: Wechsel, Rufnummernmitnahme, Junge Leute, GigaKombi,
FamilyCard) zählt nie; trägt einer einen Betrag, gilt in jedem Monat der Preis ohne ihn
(`withoutDiscounts` plus die zulässigen Posten), und die Antwort muss ihn belegen: der
Monatspreis mit Rabatt ist dieser Preis oder dieser Preis plus bedingte Posten. Ohne
gelesene Posten (Vorschau der Detailantwort) ist offen, ob ein bedingter darin steckt.
Fehlt einer Rabattphase das Ende, geht eine Probe nicht auf oder fehlen die Posten, ist
der Tarifpreis eine Lücke (`tarif_monatlich` None, mit Warnung), nie stillschweigend
der Listenpreis.

Nicht behoben: der Anschluss. `anschlusspreis` kommt aus `tariff.onetime.
withoutDiscounts` und ist dort schon 0,00 €, also mit der Neukunden-Gutschrift („0 €
statt 39,99 € Anschlusspreis. Der Anschlusspreis wird in Kürze zurückerstattet“).
Datenkonzept §8 „Anschluss aus den Pflichtangaben“ steht aus.
"""

from __future__ import annotations

import logging
from itertools import combinations

from ...tco_model import AKTION_TARIFRABATT, laufzeit_in_monaten
from .basis import _gleich, _preis

log = logging.getLogger(__name__)

TARIF_MONAT = ("priceByComponent", "tariff", "priceByType", "rate", "month")
GESAMTRATE = "totalMonthlyRatePrice"
RABATTPOSTEN = "discount"
BEDINGTE_POSTEN = (
    "wechsel",
    "rufnummer",
    "junge leute",
    "young",
    "gigakombi",
    "kombi-vorteil",
    "familycard",
    "tauschbonus",
    "zusatzbonus",
)
"""Wortteile im `displayLabel` eines Rabattpostens, die eine Bedingung nennen."""
NICHT_GELESEN = "Rabattposten nicht gelesen (keine Tarifantwort)"
"""Vorschau der Detailantwort: `vodafone.loese_tarifnamen` ersetzt sie durch die
Tarifantwort; nur was bleibt, trägt die Lücke bis zur Seite. Darum INFO."""


class AktionOhneBeleg(ValueError):
    """Ein Aktionspreis, dessen Dauer, Posten oder Posten-Zuordnung unbelegt ist."""


def _knoten(nutzlast, *stufen):
    for stufe in stufen:
        nutzlast = nutzlast.get(stufe) if isinstance(nutzlast, dict) else None
    return nutzlast


def _eur(betrag: float) -> str:
    return f"{betrag:.2f} €".replace(".", ",")


def _phase(roh) -> tuple[int, int, float]:
    """(von, bis, Betrag) einer Rabattphase; ohne Anfang, Ende oder Betrag keine."""
    roh = roh if isinstance(roh, dict) else {}
    von = laufzeit_in_monaten(roh.get("recurrenceStart"))
    bis = laufzeit_in_monaten(roh.get("recurrenceEnd"))
    betrag = _preis(roh.get("gross"))
    if von is None or bis is None or betrag is None or bis < von:
        raise AktionOhneBeleg(f"Aktionspreis ohne belegte Dauer: {roh!r}")
    return von, bis, betrag


def ist_bedingt(posten: dict) -> bool:
    """Nennt der Rabattposten eine Bedingung (`BEDINGTE_POSTEN`)?"""
    text = str(posten.get("displayLabel") or "").lower()
    return any(wort in text for wort in BEDINGTE_POSTEN)


def _posten(komposition: dict) -> tuple[list[float], list[dict]]:
    """(Beträge der zulässigen, bedingte Posten mit Betrag) aus `RABATTPOSTEN`."""
    block = komposition.get(RABATTPOSTEN)
    roh = block.get("monetary") if isinstance(block, dict) else None
    if not isinstance(roh, list):
        raise AktionOhneBeleg(NICHT_GELESEN)
    zulaessig: list[float] = []
    bedingt: list[dict] = []
    for p in roh:
        betrag = _preis(p.get("gross")) if isinstance(p, dict) else None
        if betrag is None:
            raise AktionOhneBeleg(f"Rabattposten ohne Betrag: {p!r}")
        if betrag and ist_bedingt(p):
            bedingt.append(p)
        elif betrag:
            zulaessig.append(betrag)
    return zulaessig, bedingt


def _gesamt_im_monat(komposition: dict, monat: int) -> float | None:
    """Die Gesamtrate mit Rabatten in `monat` - None, wo nicht genau eine Phase gilt."""
    treffer = [
        _preis(p.get("gross"))
        for p in _knoten(komposition, GESAMTRATE, "withDiscounts") or []
        if isinstance(p, dict)
        and (laufzeit_in_monaten(p.get("recurrenceStart")) or 0) <= monat
        and monat <= (laufzeit_in_monaten(p.get("recurrenceEnd")) or monat)
    ]
    return treffer[0] if len(treffer) == 1 else None


def _probe(komposition: dict, phase: tuple, rate: float | None, laufzeit) -> None:
    """Tarifphase + Geräterate (solange sie läuft) = Gesamtrate, in jedem Monat."""
    von, bis, betrag = phase
    for monat in range(von, bis + 1):
        geraet = rate if rate is not None and monat <= (laufzeit or 0) else 0.0
        gesamt = _gesamt_im_monat(komposition, monat)
        if not _gleich(gesamt, betrag + geraet):
            raise AktionOhneBeleg(
                f"Monat {monat}: Gesamtrate mit Rabatt {gesamt} ist nicht "
                f"Tarif {betrag} + Geräterate {geraet} - rabattierter Posten offen"
            )


def _ohne_bedingte(phasen: list, preis: float, bedingt: list[dict]) -> list:
    """Jede Phase zum Preis ohne bedingte Posten, wenn die Antwort ihn belegt."""
    betraege = [float(p["gross"]) for p in bedingt]
    summen = [
        sum(t) for n in range(len(betraege) + 1) for t in combinations(betraege, n)
    ]
    for von, bis, betrag in phasen:
        if not any(_gleich(betrag, preis + s) for s in summen):
            raise AktionOhneBeleg(
                f"Monat {von}-{bis}: {betrag} ist weder {preis} noch {preis} plus "
                f"bedingte Posten {betraege} - Preis ohne Bedingung nicht belegt"
            )
    return [(von, bis, preis) for von, bis, _ in phasen]


def _zusammen(phasen: list) -> list:
    """Aneinandergrenzende Phasen gleichen Preises als eine."""
    out: list = []
    for von, bis, betrag in phasen:
        if out and out[-1][1] == von - 1 and _gleich(out[-1][2], betrag):
            out[-1] = (out[-1][0], bis, out[-1][2])
        else:
            out.append((von, bis, betrag))
    return out


def _listenmonate(liste: dict, belegt: set[int]) -> list[tuple[int, int]]:
    """Die Spannen im Fenster von `withoutDiscounts`, die keine Rabattphase nennt."""
    von = laufzeit_in_monaten(liste.get("recurrenceStart"))
    bis = laufzeit_in_monaten(liste.get("recurrenceEnd"))
    if von is None or bis is None:
        return []
    spannen: list[tuple[int, int]] = []
    for monat in range(von, bis + 1):
        if monat in belegt:
            continue
        if spannen and spannen[-1][1] == monat - 1:
            spannen[-1] = (spannen[-1][0], monat)
        else:
            spannen.append((monat, monat))
    return spannen


def _belegt(phasen: list) -> set[int]:
    belegt: set[int] = set()
    for von, bis, _ in phasen:
        monate = set(range(von, bis + 1))
        if monate & belegt:
            raise AktionOhneBeleg(f"Rabattphasen überlappen: {phasen!r}")
        belegt |= monate
    return belegt


def aktionsphasen(
    komposition: dict, rate: float | None, laufzeit: int | None
) -> tuple[list[dict], list[dict]]:
    """Die Tarifphasen einer Komposition mit Aktionspreis; ([], []) ohne Aktionspreis.

    `rate` ist die Geräterate, die `vodafone._buendelsatz_aus_komposition` neben dem
    Tarif gefunden hat (None im `sub`-Fall), `laufzeit` ihre Ratenlaufzeit. Wirft
    `AktionOhneBeleg`, wenn eine Rabattphase ohne Dauer ist, Phasen sich überlappen,
    die Posten fehlen oder eine Probe nicht aufgeht (siehe Modulkopf).

    Die zweite Rückgabe ist die ENTLASTUNG der Geräterate: ein negativer
    Phasenpreis ist kein Preis - der Rabatt übersteigt den Tarifpreis und deckt
    auch die Geräterate (Watch SE 3, Smart Tech M: Tarif 5,99 €, Rabatt
    −14,99 €/Monat, Phase −9,00 €). Der Preis ist dann 0,00 €, der Rest
    (hier 9,00 €/Monat) mindert die Geräterate und steht getrennt als
    Entlastung je Spanne ({von_monat, bis_monat, betrag}). Die Monatssumme
    des Shops geht weiter auf (Probe oben: −9,00 + 9,00 = 0,00 + 0,00); ein
    Preis ist nie negativ. Übersteigt die Entlastung die Rate, ist das
    Bündel nicht darstellbar (AktionOhneBeleg).
    """
    rabatt = _knoten(komposition, *TARIF_MONAT, "withDiscounts")
    liste = _knoten(komposition, *TARIF_MONAT, "withoutDiscounts") or {}
    listenpreis = _preis(liste.get("gross"))
    if not rabatt:
        return [], []
    if not isinstance(rabatt, list):
        raise AktionOhneBeleg(f"withDiscounts ist keine Phasenliste: {rabatt!r}")
    phasen = sorted(_phase(p) for p in rabatt)
    if all(_gleich(betrag, listenpreis) for _, _, betrag in phasen):
        return [], []
    belegt = _belegt(phasen)
    for phase in phasen:
        _probe(komposition, phase, rate, laufzeit)
    zulaessig, bedingt = _posten(komposition)
    quelle = "withDiscounts"
    if bedingt:
        if listenpreis is None:
            raise AktionOhneBeleg("bedingter Rabattposten ohne Listenpreis")
        preis = round(listenpreis + sum(zulaessig), 2)
        phasen = _zusammen(_ohne_bedingte(phasen, preis, bedingt))
        namen = "; ".join(str(p.get("displayLabel") or "") for p in bedingt)
        quelle = f"withoutDiscounts ohne bedingte Posten ({namen})"
    # Negative Phasenpreise sind kein Preis, sondern Rabatt-Arithmetik (siehe
    # Funktionskopf): der Preis ist 0,00 €, der Rest mindert die Geräterate.
    # Die Probe oben hat die rohen Werte schon gegen die Monatssumme des Shops
    # geprüft; gefloort gilt dieselbe Summe (Betrag + Rate = 0,00 + (Rate −
    # Entlastung)). Die rohen Beträge stehen im Beleg, damit nachvollziehbar
    # bleibt, was die Antwort nennt.
    entlastung: list[dict] = []
    roh: dict[tuple[int, int], float] = {}
    gefloort: list[tuple[int, int, float]] = []
    for von, bis, betrag in phasen:
        if betrag < 0:
            if rate is None or -betrag > rate:
                raise AktionOhneBeleg(
                    f"Rabatt übersteigt Tarif und Geräterate: Phase Monat "
                    f"{von}-{bis}: {betrag} € bei Geräterate {rate} €"
                )
            entlastung.append(
                {"von_monat": von, "bis_monat": bis, "betrag": round(-betrag, 2)}
            )
            roh[(von, bis)] = betrag
            gefloort.append((von, bis, 0.0))
        else:
            gefloort.append((von, bis, betrag))
    phasen = gefloort
    statt = "" if listenpreis is None else f" statt {_eur(listenpreis)}"
    geraet = f" + Geräterate {_eur(rate)}" if rate is not None else ""
    out = []
    for von, bis, betrag in phasen:
        beleg = (
            f"Vodafone glados tariff.month.{quelle} Monat {von}-{bis}: "
            f"{_eur(betrag)}{statt}; {GESAMTRATE}.withDiscounts = Tarif{geraet}"
        )
        if (von, bis) in roh:
            beleg += (
                f" (Antwort nennt {_eur(roh[(von, bis)])}: der Rabatt "
                f"übersteigt den Tarifpreis, Preis 0,00 €, der Rest "
                f"mindert die Geräterate)"
            )
        out.append(
            {
                "von_monat": von,
                "bis_monat": bis,
                "betrag": betrag,
                "beleg": beleg,
            }
        )
    if listenpreis is not None:
        spannen = _listenmonate(liste, belegt)
        out += [
            {
                "von_monat": von,
                "bis_monat": bis,
                "betrag": listenpreis,
                "beleg": "Vodafone glados tariff.month.withoutDiscounts Monat "
                f"{von}-{bis}: {_eur(listenpreis)} nach dem Aktionspreis",
            }
            for von, bis in spannen
        ]
        nachlass = _finanzierungsrabatt(komposition) if rate is not None else 0.0
        out += _folgephasen(
            listenpreis, liste, max(belegt, default=0), spannen, nachlass, laufzeit
        )
    return sorted(out, key=lambda p: p["von_monat"]), entlastung


def _finanzierungsrabatt(komposition: dict) -> float:
    """Der Ratenzahlungsrabatt je Monat (positiv): die Posten mit
    `isFinancingDiscount` in `discount.monetary`. Die Antwort nennt ihn „für die
    Dauer der Ratenzahlung“ (z. B. -3,00 € bei 36, -4,50 € bei 24, -9,00 € bei 12
    Raten); in `withDiscounts` steht er nur, soweit der Vorteilszeitraum reicht."""
    block = komposition.get(RABATTPOSTEN)
    roh = block.get("monetary") if isinstance(block, dict) else None
    betraege = [
        _preis(p.get("gross"))
        for p in roh or []
        if isinstance(p, dict) and p.get("isFinancingDiscount") is True
    ]
    return round(-sum(b for b in betraege if b is not None and b < 0), 2)


def _folgephasen(
    listenpreis: float,
    liste: dict,
    bis_aktion: int,
    spannen: list,
    nachlass: float,
    laufzeit: int | None,
) -> list[dict]:
    """Die Phasen nach dem Ende der befristeten Aktion, ohne Ende am Schluss.

    Gesetzt nur, wenn die Antwort BEIDES nennt: den Listenpreis (`withoutDiscounts`)
    und das Ende des Fensters, in dem der Vorteil gilt (`recurrenceEnd` von
    `withoutDiscounts`, die Mindestlaufzeit), und kein Rabattmonat dahinter liegt.
    Sonst keine Phase, Monat 25 bis 36 bleiben Lücke.

    Läuft die Ratenzahlung über die letzte genannte Phase hinaus (36 Raten, Phasen
    bis 24), gilt bis zum Ende der Ratenzahlung der Listenpreis minus Ratenzahlungs-
    rabatt (`nachlass`; Konfigurator: „Du sparst 3 € pro Monat beim Tarifpreis. 36
    Monate lang.“, Befund 23.11.2026: Mobil XL 36 Raten 78,95 € statt 81,95 €); danach
    der Listenpreis (Antonio, 22.11.2026: nach dem Ende eines befristeten Rabatts
    gilt der reguläre Listenpreis). Die Antwort nennt für die Monate hinter dem
    Fenster keinen Tarifbetrag; der Beleg sagt, was sie nennt und was hergeleitet ist.
    """
    fenster = laufzeit_in_monaten(liste.get("recurrenceEnd"))
    letzter = max([bis_aktion, *(bis for _, bis in spannen)])
    if fenster is None or bis_aktion > fenster:
        return []
    out: list[dict] = []
    ab = letzter + 1
    if nachlass > 0 and laufzeit is not None and laufzeit >= ab:
        out.append(
            {
                "von_monat": ab,
                "bis_monat": laufzeit,
                "betrag": round(listenpreis - nachlass, 2),
                "beleg": "Vodafone glados tariff.month.withoutDiscounts: Listenpreis "
                f"{_eur(listenpreis)} minus {_eur(nachlass)} laut Antwort: "
                "Ratenzahlungsrabatt für die Dauer der Ratenzahlung "
                f"(discount.monetary, isFinancingDiscount), Monat {ab}-{laufzeit}. "
                "Die Antwort nennt keinen Tarifbetrag für diese Monate, hergeleitet.",
            }
        )
        ab = laufzeit + 1
    out.append(
        {
            "von_monat": ab,
            "bis_monat": None,
            "betrag": listenpreis,
            "beleg": "Vodafone glados tariff.month.withoutDiscounts: Listenpreis "
            f"{_eur(listenpreis)} ohne den Online-Vorteil; der Vorteil gilt laut "
            f"Antwort bis Monat {bis_aktion} (recurrenceEnd). Die Antwort nennt keinen "
            f"Betrag für Monat {ab} und später, hergeleitet: danach gilt der "
            "Listenpreis.",
        }
    )
    return out


def tarif_mit_aktion(
    komposition: dict,
    listenpreis: float,
    rate: float | None,
    laufzeit: int | None,
) -> tuple[float | None, float, list[dict], list[dict]]:
    """(`tarif_monatlich`, `tarif_listenpreis`, `tarif_phasen`, `entlastung`) eines Bündelsatzes.

    `listenpreis` ist `tariff.month.withoutDiscounts`. `tarif_monatlich` ist der Preis
    in Monat 1: der der Phase, die ihn nennt, ohne Phase der Listenpreis - nie
    negativ (eine Phase, die der Rabatt unter null drückt, zählt 0,00 €, der
    Rest steht in `entlastung`). Ein Aktionspreis ohne Beleg macht ihn zur
    Lücke (None, mit Protokoll).
    """
    try:
        phasen, entlastung = aktionsphasen(komposition, rate, laufzeit)
    except AktionOhneBeleg as exc:
        log.log(
            logging.INFO if str(exc) == NICHT_GELESEN else logging.WARNING,
            "Vodafone-Buendel: Komposition %s - Tarifpreis ist eine Luecke: %s",
            komposition.get("offerCoreHash"),
            exc,
        )
        return None, listenpreis, [], []
    if not phasen:
        return listenpreis, listenpreis, [], []
    erster = [p["betrag"] for p in phasen if p["von_monat"] == 1]
    return (erster[0] if erster else None), listenpreis, phasen, entlastung


def entlastungs_aktion(
    komposition: dict,
    entlastung: list[dict],
    quelle_url: str,
    laufzeit: int | None,
    gezahlt: int | None,
) -> list[dict]:
    """Der Rabatt, der den Tarifpreis übersteigt, als eigene Aktion (dicts für
    den Rohsatz, `tco_model.Aktion`).

    Der Rabatt steht getrennt vom Preis: der Preis in den betroffenen Monaten
    ist 0,00 €, der Rabatt selbst steht hier mit Wortlaut, Monats- und
    Gesamtbetrag - und er ist EINGERECHNET (`eingerechnet=True`): er steckt
    schon in den gemessenen Preisen (0,00 € in den freien Monaten, nur die
    gezahlten Raten), er wird kein zweites Mal abgezogen. Ohne Entlastung
    oder ohne lesbaren Posten gibt es keine Aktion.
    """
    if not entlastung:
        return []
    block = komposition.get(RABATTPOSTEN)
    roh = block.get("monetary") if isinstance(block, dict) else None
    if not isinstance(roh, list):
        return []
    posten = [
        p
        for p in roh
        if isinstance(p, dict)
        and (_preis(p.get("gross")) or 0) < 0
        and not ist_bedingt(p)
    ]
    if not posten:
        return []
    monatlich = round(-sum(_preis(p.get("gross")) or 0 for p in posten), 2)
    monate = sum(
        int(e["bis_monat"]) - int(e["von_monat"]) + 1 for e in entlastung
    )
    spannen = ", ".join(
        f"Monat {e['von_monat']}-{e['bis_monat']}" for e in entlastung
    )
    namen = "; ".join(str(p.get("displayLabel") or "") for p in posten)
    bedingung = (
        f"{namen} ({_eur(monatlich)} pro Monat, {spannen}; der Rabatt "
        f"übersteigt den Tarifpreis und deckt auch die Geräterate"
    )
    if laufzeit is not None and gezahlt is not None and gezahlt != laufzeit:
        bedingung += f" - {gezahlt} von {laufzeit} Raten gezahlt"
    bedingung += ")"
    return [
        {
            "art": AKTION_TARIFRABATT,
            "bedingung": bedingung,
            "quelle_url": quelle_url,
            "betrag": round(monatlich * monate, 2),
            "betrag_monatlich": monatlich,
            "eingerechnet": True,
        }
    ]
