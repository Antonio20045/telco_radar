"""Die Gesamtkosten eines Bündels: die EINE Rechnung (`docs/geraete/gesamtkosten.md`).

Gesamtkosten über H Monate = was der Kunde in H Monaten wirklich zahlt (Antonio,
22.11.2026, ersetzt den Beschluss vom 10.10.2026, der den Tarif nach seiner Bindung
aus der Zahl nahm):

    Kosten über H Monate = Anzahlung + Anschluss + Versand + N Geräteraten
                         + Tarif in jedem Monat 1 bis H zum Preis seiner Phase
    ein Vertrag (1&1):   = Anzahlung + Anschluss + Versand + N × Bündelbetrag

H ist der größere Wert aus Ratenlaufzeit N und Mindestlaufzeit des Tarifs
(`mindestlaufzeit`: Bindung, sonst 24; höchstens 24 nach § 56 TKG). Bei 36 Raten zählt
der Tarif 36 Monate, für jeden Anbieter gleich. Nach der Mindestlaufzeit gilt der Preis,
den der Anbieter für danach nennt: eine Phase der Quelle, die den Monat ausdrücklich
nennt („ab dem 25. Monat“, Tabelle des Tarifblatts, Listenpreis nach einer befristeten
Aktion) oder eine belegte Phase bis zur letzten Rate (`belegte_phasen`). Ein gemessener
Grundpreis ohne Phasen gilt nur bis zum Ende der Bindung; Monate danach sind die Lücke
„Tarifgrundpreis Monat 25–36“ (`Kosten.folgepreis_ab`), nie geschätzt und nie der
Aktionspreis fortgeschrieben. Nennen Blatt und Anbieter verschiedene Preise, ist es
der Widerspruch `Kosten.preiswiderspruch`. Fehlt ein Posten, ist `Kosten.gesamt` None
und die Lücke benannt; Boni und Aktionen gehen nie ein. Seite, Export, Historie, Regel
11, SIM-only-Referenz und Belegwahl rufen nur diese Funktion.

Ein Vertrag (1&1: ein Betrag für Tarif und Gerät) zählt alle N Beträge; die Preisleiste
nennt den Tarifrabatt „für die Dauer der Handy-Ratenzahlung“ (1. bis 36. Monat).
Seit 20.11.2026 misst der Klick-Lauf „24/36 Monate Fix“ (`rechenweise`, 1&1 Stufe 2).

Läuft die Gerätefinanzierung länger als der Zeitraum („36 + 12 Monate Flex“: nach
36 Monaten 12 weitere Raten, Antonio, 23.11.2026), zählt `gesamt` das Gerät vollständig:
die N Beträge im Zeitraum plus die `Buendel.nachraten_monate` Nachraten zu `nachrate`
(`SCHRITT_DANACH`). So verglichen wird nur ein bezahltes Gerät, keine Rate zählt doppelt
und keine fehlt. Getrennt stehen `im_zeitraum` (was in H Monaten gezahlt wird) und
`danach_geschuldet` (die Nachraten, wenn das Gerät bleibt); Rückgabe beendet die Raten
und gehört nicht in die Zahl (wer zurückgibt, besitzt das Gerät nicht).

`tco_model` reexportiert `Kosten`, `kosten_ueber` und `zeitraum` und lädt dieses Modul
dafür beim eigenen Laden. Die Namen aus `tco_model` liest dieses Modul deshalb erst
beim Aufruf; so geht jede Importreihenfolge.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .tarif_model import Preisphase
from .tco_monatsspannen import preise_im_monat, spanne, spannen
from .tco_schritte import (
    REIHENFOLGE_SCHRITTE,
    SCHRITT_ANSCHLUSS,
    SCHRITT_ANZAHLUNG,
    SCHRITT_DANACH,
    SCHRITT_GERAET,
    SCHRITT_VERSAND,
    SCHRITT_VERTRAG,
    Rechenschritt,
    tarifschritte,
)
from .tco_schritte import (
    SCHRITT_BARPREIS as SCHRITT_BARPREIS,
)
from .tco_schritte import (
    SCHRITT_MONAT as SCHRITT_MONAT,
)
from .tco_schritte import (
    SCHRITT_NUR_GERAET as SCHRITT_NUR_GERAET,
)
from .tco_schritte import (
    SCHRITT_TARIF as SCHRITT_TARIF,
)
from .tco_schritte import (
    monatsschritte as monatsschritte,
)
from .versandkosten import POSTEN_VERSAND, hinweis_unbelegt, versand_fuer

if TYPE_CHECKING:
    from .tco_model import Buendel

ZEITRAUM_OHNE_BINDUNG = 24
POSTEN_ZEITRAUM = "Zeitraum"
EINMALPOSTEN = (POSTEN_VERSAND,)


@dataclass
class Kosten:
    """Die Kosten eines Bündels über `monate` Monate und was ihnen fehlt.

    `gesamt` ist None, sobald `luecken` einen Posten nennt. `monate` ist der Zeitraum
    H, `ratenlaufzeit` die Zahl N der Geräteraten (None ohne Gerät), `monatlich` der
    Schnitt über H, `posten` Name → Betrag in Rechenreihenfolge.
    `rechnung` sind dieselben Posten als Summanden (Gerät, Tarif, einmalig, ohne
    Nullbeträge); ihre Summe ist `gesamt`. Ohne `gesamt` stehen darin nur die
    gemessenen Posten, die fehlenden nennt `luecken`. `tarifmonate` sind die Monate
    mit Tarif in der Zahl (`tarifmonate`: H; ein Bündelbetrag läuft über H). `hinweise`
    nennen, was die Zahl trägt, ohne sie zu entwerten. `folgepreis_ab` ist der erste
    Monat nach der Mindestlaufzeit, dessen Tarifpreis der Anbieter nicht belegt (None,
    wenn er alle nennt): die Lücke „Preis nach Monat 24 nicht belegt“.
    `preiswiderspruch` sind die Monate, für die Blatt und Anbieter verschiedene Preise
    nennen (`tarif_model.phasen_und_widerspruch`): eine Lücke mit eigenem Grund.
    `nachraten` und `nachrate` sind die Raten nach dem Zeitraum (1&1 Flex),
    `danach_geschuldet` ihre Summe (in `gesamt`), `im_zeitraum` der Rest davon.
    """

    gesamt: float | None = None
    monate: int | None = None
    ratenlaufzeit: int | None = None
    monatlich: float | None = None
    posten: dict[str, float] = field(default_factory=dict)
    luecken: list[str] = field(default_factory=list)
    rechnung: list[Rechenschritt] = field(default_factory=list)
    tarifmonate: int | None = None
    hinweise: list[str] = field(default_factory=list)
    folgepreis_ab: int | None = None
    preiswiderspruch: list[int] = field(default_factory=list)
    nachraten: int | None = None
    nachrate: float | None = None
    danach_geschuldet: float | None = None
    im_zeitraum: float | None = None

    @property
    def versand(self) -> float | None:
        """Der Versand in der Zahl: 0.0 belegt kostenlos, None nicht belegt."""
        return (
            None
            if POSTEN_VERSAND in self.luecken
            else self.posten.get(POSTEN_VERSAND, 0.0)
        )


def zeitraum(buendel: Buendel) -> int | None:
    """Der Standardzeitraum H: der größere Wert aus Ratenlaufzeit und Mindestlaufzeit.

    Eine unbekannte oder fehlende Bindung zählt `ZEITRAUM_OHNE_BINDUNG` Monate
    (`mindestlaufzeit`). None, wenn das Bündel ein Gerät hat und seine Ratenlaufzeit
    fehlt.
    """
    laengen = [mindestlaufzeit(buendel)]
    if not buendel.ohne_geraet:
        if buendel.laufzeit_monate is None:
            return None
        laengen.append(buendel.laufzeit_monate)
    groesste = max(laengen)
    return groesste if groesste > 0 else None


def kosten_ueber(buendel: Buendel, monate: int | None = None) -> Kosten:
    """Was `buendel` über `monate` Monate kostet, ohne `monate` über `zeitraum`.

    Getrennte Preisform: der Tarif in jedem Monat 1 bis H, alle N Raten (auch die
    nach Monat H), Anzahlung und Anschluss; endet H vor der Mindestlaufzeit, fehlen die
    geschuldeten Tarifmonate danach. Ein Vertrag (`buendel_monatlich`) trägt
    H × Bündelbetrag nur für H = N: davor fehlen die übrigen Beträge,
    danach der Preis. Ein `monate`, das keine ganze Zahl über null ist, ist ein
    Aufruffehler (ValueError). Nennen die Preisphasen einen Monat nicht, ist er
    eine Lücke; ein letzter Preis wird nie fortgeschrieben.
    """
    from .tco_model import POSTEN_LAUFZEIT, monatsschnitt

    if monate is not None and (
        isinstance(monate, bool) or not isinstance(monate, int) or monate <= 0
    ):
        raise ValueError(f"kein Zeitraum in ganzen Monaten: {monate!r}")
    h = zeitraum(buendel) if monate is None else monate
    k = Kosten(
        monate=h,
        ratenlaufzeit=None if buendel.ohne_geraet else buendel.laufzeit_monate,
    )
    if h is None:
        k.luecken.append(POSTEN_ZEITRAUM)
        if buendel.buendel_monatlich is not None and buendel.laufzeit_monate is None:
            k.luecken.append(POSTEN_LAUFZEIT)
    elif buendel.buendel_monatlich is not None:
        _vertrag(k, buendel.buendel_monatlich, buendel.laufzeit_monate, h)
    else:
        _tarif(k, buendel, h)
    _geraet_und_anschluss(k, buendel)
    if not k.luecken:
        k.gesamt = round(sum(k.posten.values()), 2)
        k.monatlich = monatsschnitt(k.gesamt, h)
        if k.danach_geschuldet is not None:
            k.im_zeitraum = round(k.gesamt - k.danach_geschuldet, 2)
    k.rechnung = sorted(
        (s for s in k.rechnung if s.summe),
        key=lambda s: REIHENFOLGE_SCHRITTE.index(s.art),
    )
    return k


def _vertrag(k: Kosten, betrag: float, laufzeit: int | None, h: int) -> None:
    """Ein Monatsbetrag für Tarif und Gerät, belegt für die Vertragslaufzeit N."""
    from .tco_model import POSTEN_BUENDEL, POSTEN_LAUFZEIT

    k.tarifmonate = h
    if laufzeit is None:
        k.luecken.append(POSTEN_LAUFZEIT)
    elif h > laufzeit:
        k.luecken.append(f"{POSTEN_BUENDEL} Monat {spanne(laufzeit + 1, h)}")
    elif h < laufzeit:
        k.luecken.append(f"{POSTEN_BUENDEL} Monat {spanne(h + 1, laufzeit)}")
    else:
        k.posten[f"{POSTEN_BUENDEL} über {h} Monate"] = round(betrag * h, 2)
        k.rechnung.append(
            Rechenschritt(SCHRITT_VERTRAG, h, betrag, round(betrag * h, 2))
        )


def _tarif(k: Kosten, buendel: Buendel, h: int) -> None:
    """Der Tarif in jedem Monat 1 bis H zum Preis der einen Phase, die ihn nennt.

    Ohne Phasen ist der gemessene Grundpreis eine Phase bis zum Ende der Bindung.
    Ein Monat ohne genau eine Phase wird nicht gefüllt, sondern Lücke; liegen alle
    Monate der Mindestlaufzeit belegt da und fehlt erst der erste danach,
    merkt `Kosten.folgepreis_ab` ihn („Preis nach Monat 24 nicht belegt“). Ebenso jeder
    geschuldete Tarifmonat der Bindung nach Monat H.
    """
    from .tco_model import POSTEN_TARIF, phasensumme

    pflicht = mindestlaufzeit(buendel)
    k.tarifmonate = h
    phasen = tarifphasen(buendel)
    if not phasen:
        k.luecken.append(POSTEN_TARIF)
        return
    offen = [m for m in range(1, h + 1) if preise_im_monat(phasen, m) != 1]
    k.luecken += [f"{POSTEN_TARIF} Monat {s}" for s in spannen(offen)]
    k.preiswiderspruch = [m for m in offen if m in buendel.tarif_widerspruch]
    k.folgepreis_ab = (
        offen[0] if offen and offen[0] > pflicht and not k.preiswiderspruch else None
    )
    summe = None if offen else phasensumme(phasen, h)
    if summe is not None:
        k.posten[f"Tarif über {h} Monate"] = summe
        k.rechnung += tarifschritte(phasen, h)
    elif not offen:
        k.luecken.append(POSTEN_TARIF)
    elif offen[0] > 1:
        k.rechnung += tarifschritte(phasen, offen[0] - 1)
    if h < pflicht:
        k.luecken.append(f"{POSTEN_TARIF} Monat {spanne(h + 1, pflicht)}")


def tarifmonate(buendel: Buendel, h: int | None = None) -> int:
    """Wie viele Monate der Tarif in der Zahl zählt: alle H Monate, für jeden Anbieter
    gleich (Antonio, 22.11.2026). Ohne `h` der Standardzeitraum (`zeitraum`), ohne
    Ratenlaufzeit die Mindestlaufzeit."""
    h = zeitraum(buendel) if h is None else h
    return mindestlaufzeit(buendel) if h is None else h


def mindestlaufzeit(buendel: Buendel) -> int:
    """Die Mindestlaufzeit des Tarifs: seine Bindung, ohne Angabe oder ohne Bindung (0)
    `ZEITRAUM_OHNE_BINDUNG` Vergleichsmonate (§ 56 TKG: höchstens 24). Bis dahin ist der
    gemessene Preis belegt; danach gilt nur ein Preis, den die Quelle nennt."""
    bindung = buendel.tarif_bindung_monate
    return bindung if bindung else ZEITRAUM_OHNE_BINDUNG


def tarifphasen(buendel: Buendel) -> list[Preisphase]:
    """Die Phasen, mit denen `kosten_ueber` den Tarif rechnet: die belegten, sonst der
    gemessene Grundpreis bis zum Ende der Mindestlaufzeit."""
    pflicht = mindestlaufzeit(buendel)
    return belegte_phasen(buendel.tarif_phasen, pflicht) or _grundpreis_als_phase(
        buendel.tarif_monatlich, pflicht
    )


def tarifpreis_im_monat(buendel: Buendel, monat: int) -> float | None:
    """Der Tarifpreis in `monat`, wie `kosten_ueber` ihn rechnet - None, wo nicht genau
    eine Phase den Monat nennt (dort rechnet `kosten_ueber` eine Lücke)."""
    treffer = [
        p
        for p in tarifphasen(buendel)
        if p.von_monat <= monat and (p.bis_monat is None or monat <= p.bis_monat)
    ]
    return round(float(treffer[0].betrag), 2) if len(treffer) == 1 else None


def belegte_phasen(phasen: list[Preisphase], bindung: int | None) -> list[Preisphase]:
    """Die Preisphasen, soweit die Quelle ihre Monate wirklich nennt.

    Eine einzige Phase ab Monat 1 ohne Ende ist keine Phasentabelle, sondern der
    Grundpreis: so schreibt ihn der Leser eines Produktinformationsblatts, das keine
    Phasen nennt. Sie gilt wie `_grundpreis_als_phase` nur bis zum Ende der Bindung
    (ohne Bindung 24 Monate). Über die Bindung hinaus trägt nur eine Tabelle, die
    einen späteren Monat ausdrücklich nennt - für jeden Anbieter dieselbe Regel
    (Datenkonzept Geräte 5.3: nennt die Quelle den Preis ab Monat 25 nicht, ist das
    Bündel in der 36er-Ansicht eine Lücke).
    """
    if len(phasen) == 1 and phasen[0].von_monat == 1 and phasen[0].bis_monat is None:
        pflicht = ZEITRAUM_OHNE_BINDUNG if bindung is None else bindung
        return _grundpreis_als_phase(phasen[0].betrag, pflicht)
    return list(phasen)


def _grundpreis_als_phase(preis: float | None, bindung: int) -> list[Preisphase]:
    """Der gemessene Grundpreis als Phase bis zum Ende der Bindung; ohne Bindung
    (0 Monate) gilt er `ZEITRAUM_OHNE_BINDUNG` Monate wie bei unbekannter Bindung."""
    if preis is None:
        return []
    return [Preisphase(1, bindung if bindung > 0 else ZEITRAUM_OHNE_BINDUNG, preis)]


def _nachraten(k: Kosten, buendel: Buendel) -> None:
    """Die Raten nach dem Zeitraum (1&1 „36 + 12 Monate Flex“) als eigener Posten.

    Sie zählen in `gesamt`: ohne sie wäre das Gerät nicht bezahlt und ein Flex-Bündel
    gegen ein Fix-Bündel um die Nachraten zu billig. `danach_geschuldet` nennt sie
    getrennt; eine Zeit nach dem Zeitraum wird nie mit dem Tarif aufgefüllt.
    """
    from .tco_model import POSTEN_NACHRATEN

    n, rate = buendel.nachraten_monate, buendel.nachrate
    if buendel.ohne_geraet or n is None or rate is None:
        return
    summe = round(n * rate, 2)
    k.posten[f"{POSTEN_NACHRATEN} über {n} Monate"] = summe
    k.rechnung.append(Rechenschritt(SCHRITT_DANACH, n, rate, summe))
    k.nachraten, k.nachrate, k.danach_geschuldet = n, rate, summe


def _geraet_und_anschluss(k: Kosten, buendel: Buendel) -> None:
    """Anzahlung und, in getrennter Preisform, alle N Raten; dann die Nachraten, der
    Anschluss und der Versand."""
    from .tco_model import (
        POSTEN_ANSCHLUSS,
        POSTEN_LAUFZEIT,
        POSTEN_RATE,
        POSTEN_ZUZAHLUNG,
    )

    if not buendel.ohne_geraet:
        _posten(k, POSTEN_ZUZAHLUNG, buendel.geraet_zuzahlung, SCHRITT_ANZAHLUNG)
    if not buendel.ohne_geraet and buendel.buendel_monatlich is None:
        rate, laufzeit = buendel.geraet_monatsrate, buendel.laufzeit_monate
        if rate is None:
            k.luecken.append(POSTEN_RATE)
        elif laufzeit is None:
            k.luecken.append(POSTEN_LAUFZEIT)
        else:
            summe = round(rate * laufzeit, 2)
            k.posten[f"Geräteraten über {laufzeit} Monate"] = summe
            k.rechnung.append(Rechenschritt(SCHRITT_GERAET, laufzeit, rate, summe))
    _nachraten(k, buendel)
    _posten(k, POSTEN_ANSCHLUSS, buendel.anschlusspreis, SCHRITT_ANSCHLUSS)
    _versand(k, buendel)


def _versand(k: Kosten, buendel: Buendel) -> None:
    """Der Pflichtversand als einmaliger Posten, für jeden Anbieter dieselbe Regel.

    Der Betrag steht je Anbieter in `config/versandkosten.yaml` (Beleg, Datum,
    Screenshot). Ohne belegten Betrag ist der Versand die Lücke `POSTEN_VERSAND`, nie
    0 € (20.11.2026, nimmt „zählt 0 €“ vom 05.11.2026 zurück); ein belegter Betrag von
    0 € bleibt ohne Posten.
    """
    angabe = versand_fuer(buendel.anbieter)
    if angabe.betrag is None:
        k.luecken.append(POSTEN_VERSAND)
        k.hinweise.append(hinweis_unbelegt(buendel.anbieter))
    elif angabe.betrag:
        _posten(k, POSTEN_VERSAND, angabe.betrag, SCHRITT_VERSAND)


def _posten(k: Kosten, name: str, betrag: float | None, art: str) -> None:
    """Ein gemessener Betrag wird Posten, ein fehlender Lücke; 0,00 € ist gemessen."""
    if betrag is None:
        k.luecken.append(name)
    else:
        k.posten[name] = betrag
        k.rechnung.append(Rechenschritt(art, None, betrag, betrag))
