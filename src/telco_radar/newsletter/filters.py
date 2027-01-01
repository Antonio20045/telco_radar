"""Was bekommt wer? Die Verknuepfungsregel und die Stichwortsuche.

Die Verknuepfungsregel steht ausfuehrlich im Kopf von config/newsletter.yaml.
In einem Satz: **UND zwischen den Dimensionen, ODER innerhalb, leer heisst
alles, Stichwoerter sind additiv.**

Der additive Teil ist der, der ueber Nutzen oder Aerger entscheidet. Ein
Stichworttreffer kommt in die Ausgabe, AUCH wenn die uebrigen Filter ihn
ausgeschlossen haetten - sonst passiert Folgendes: jemand waehlt Region
Europa und das Stichwort "Starlink", bekommt nie eine Starlink-Meldung (die
sind global getaggt) und haelt die Stichwortfunktion fuer kaputt. Und weil
ein additiver Treffer sonst unerklaerlich in der Mail steht, traegt er seinen
Grund mit ("Ihr Stichwort: Starlink").

DIE STICHWORTSUCHE IST DER GEFAEHRLICHSTE TEIL DES GANZEN PAKETS. Das Projekt
kennt das Problem aus dem Fachpresse-Tagging: kurze, mehrdeutige Begriffe wie
`spark`, `tim`, `globe` oder `orange` erzeugen ohne Wortgrenzen massenhaft
Falschtreffer. Dort gibt es dagegen eine gepflegte Blockliste
(`collect._AMBIGUOUS_TERMS`). Hier gibt es keine - die Begriffe tippt der
Abonnent, und niemand kuratiert sie. Drei Sicherungen ersetzen die Kuration:

  1. **Mindestens vier Zeichen.** Damit fallen `tim`, `vi` und `au` von
     selbst weg - genau die Faelle, an denen sich das Tagging verschluckt
     hat.
  2. **Wortgrenzen, keine Teilworttreffer** (`textwerkzeug.begriffs_muster`).
     `spark` trifft nicht in "Sparkasse", `globe` nicht in "Globetrotter",
     `orange` nicht in "Orangensaft".
  3. **Nur Ueberschrift und Zusammenfassung**, nie der Volltext. Ein
     Volltexttreffer ist fast immer Rauschen; die Zusammenfassung ist der
     Teil, den ein Analyst geschrieben hat.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..textwerkzeug import begriffs_muster
from .config import DIMENSIONEN, NUR_MELDUNGEN, NewsletterKatalog


@dataclass
class Eintrag:
    """Eine Meldung oder Aktion, aus Sicht des Newsletters.

    Bewusst eine EIGENE, flache Form und nicht das Highlight-dict des
    Berichts: die Filter muessen Meldungen und Promo-Aktionen gleich
    behandeln, und die beiden Quellen haben nicht ein einziges Feld gemeinsam
    benannt (`headline`/`headline`, aber `source`/`brand`, `region`/nichts).
    Die Uebersetzung steht in `quelle.py`, damit sie an EINER Stelle steht.
    """

    id: str
    bereich: str
    titel: str
    text: str
    url: str
    absender: str = ""
    region: str = ""
    ressort: str = ""
    betreiber: str = ""
    gewicht: int = 0
    datum: str = ""
    anker: str = ""

    @property
    def suchtext(self) -> str:
        """Was die Stichwortsuche sieht: Ueberschrift und Zusammenfassung.

        Nicht der Volltext (den gibt es hier ohnehin nicht) und nicht der
        Absender - sonst traefe das Stichwort "Telekom" jede Meldung, die
        zufaellig aus einem Telekom-Newsroom stammt."""
        return f"{self.titel}\n{self.text}"


@dataclass
class Treffer:
    """Ein Eintrag samt der Begruendung, warum er in dieser Ausgabe steht."""

    eintrag: Eintrag
    grund: str
    stichwort: str = ""

    @property
    def ueber_stichwort(self) -> bool:
        return self.grund == "stichwort"


@dataclass(frozen=True)
class Stichwort:
    term: str
    mode: str = "word"

    def muster(self) -> re.Pattern | None:
        if self.mode == "phrase":
            return _phrasen_muster(self.term)
        return begriffs_muster([self.term])

    def trifft(self, text: str) -> bool:
        m = self.muster()
        return bool(m and m.search(text or ""))


def _phrasen_muster(term: str) -> re.Pattern | None:
    """ "Fixed Wireless Access" - mit beliebigem Zwischenraum.

    Zwischen den Woertern steht `[\\s-]+`: der Handel schreibt dieselbe Sache
    mal mit Leerzeichen, mal mit Bindestrich, und ein Umbruch im Fliesstext
    macht aus dem Leerzeichen einen Zeilenumbruch. Aussen gelten dieselben
    Wortgrenzen wie beim einzelnen Wort.
    """
    woerter = [re.escape(w) for w in (term or "").split()]
    if not woerter:
        return None
    return re.compile(r"(?<![\w.])" + r"[\s\-]+".join(woerter) + r"(?!\w)", re.I)


def stichwort_fehler(term: str, katalog: NewsletterKatalog) -> str:
    """Warum dieses Stichwort nicht zulaessig ist - oder "".

    Gibt einen Satz zurueck, der so auf dem Formular stehen kann. Die Pruefung
    laeuft an zwei Orten (Browser und Signup-Dienst); dies ist die
    verbindliche Fassung, das Formular ist die bequeme.
    """
    t = (term or "").strip()
    if not t:
        return "Das Stichwort ist leer."
    laengstes = max((len(w) for w in t.split()), default=0)
    if laengstes < katalog.grenzen.min_stichwort_laenge:
        return (
            f"Zu kurz: mindestens ein Wort mit "
            f"{katalog.grenzen.min_stichwort_laenge} Zeichen. Kurze "
            f"Begriffe treffen zu viel - „tim“ steht in „Optimierung“."
        )
    if len(t) > 60:
        return "Zu lang: höchstens 60 Zeichen."
    return ""


def lies_stichwoerter(roh) -> list[Stichwort]:
    """Aus dem, was im Abo-Datensatz steht, Stichwoerter machen.

    Vertraegt beide Schreibweisen - eine nackte Zeichenkette und das
    ausfuehrliche `{"term": ..., "mode": ...}`. Ein Abo aus der Fruehzeit
    darf nicht daran scheitern, dass spaeter ein Feld dazukam.
    """
    aus: list[Stichwort] = []
    for eintrag in roh or []:
        if isinstance(eintrag, str):
            term, mode = eintrag, ""
        elif isinstance(eintrag, dict):
            term, mode = str(eintrag.get("term") or ""), str(eintrag.get("mode") or "")
        else:
            continue
        term = term.strip()
        if not term:
            continue
        if mode not in {"word", "phrase"}:
            mode = "phrase" if " " in term else "word"
        aus.append(Stichwort(term=term, mode=mode))
    return aus


@dataclass
class Filtersatz:
    """Die vier Dimensionen plus Stichwoerter. Leer heisst alles."""

    bereiche: tuple[str, ...] = ()
    regionen: tuple[str, ...] = ()
    wettbewerber: tuple[str, ...] = ()
    kategorien: tuple[str, ...] = ()
    stichwoerter: tuple[Stichwort, ...] = ()

    def werte(self, dimension: str) -> tuple[str, ...]:
        return getattr(self, dimension)

    @property
    def ist_leer(self) -> bool:
        return not any(self.werte(d) for d in DIMENSIONEN) and not self.stichwoerter


def lies_filtersatz(roh: dict, katalog: NewsletterKatalog) -> Filtersatz:
    """Aus dem `filters`-Block eines Abo-Datensatzes einen Filtersatz.

    **Unbekannte Schluessel fallen weg und zaehlen NICHT als "leer".** Das ist
    die heikle Stelle: haette jemand nur `regions: ["europa-alt"]` gewaehlt
    und die Region gaebe es nicht mehr, waere die Dimension nach dem
    Wegwerfen leer - und "leer heisst alles" wuerde ihm die ganze Welt
    schicken. Deshalb bleibt ein unbekannter Schluessel als Schluessel
    stehen; er trifft dann schlicht nichts, und der Abonnent bekommt eine
    leere Ausgabe (die nicht verschickt wird) statt einer falschen.
    """
    from .config import FELD_JE_DIMENSION

    werte = {}
    for dimension in DIMENSIONEN:
        feld = FELD_JE_DIMENSION[dimension]
        gewaehlt = [str(k).strip() for k in (roh.get(feld) or []) if str(k).strip()]
        werte[dimension] = tuple(sorted(set(gewaehlt)))
    return Filtersatz(
        **werte,
        stichwoerter=tuple(
            lies_stichwoerter(roh.get("keywords"))[: katalog.grenzen.max_stichwoerter]
        ),
    )


def _dimension_trifft(
    dimension: str,
    gewaehlt: tuple[str, ...],
    eintrag: Eintrag,
    katalog: NewsletterKatalog,
) -> bool:
    if not gewaehlt or (eintrag.bereich == "promo" and dimension in NUR_MELDUNGEN):
        return True
    if dimension == "bereiche":
        return eintrag.bereich in gewaehlt
    if dimension == "regionen":
        return eintrag.region in gewaehlt
    if dimension == "kategorien":
        erlaubt: set[str] = set()
        for key in gewaehlt:
            auswahl = katalog.finde("kategorien", key)
            if auswahl:
                erlaubt.update(auswahl.ressorts)
        return eintrag.ressort in erlaubt
    if dimension == "wettbewerber":
        heu = f"{eintrag.betreiber}\n{eintrag.titel}"
        for key in gewaehlt:
            auswahl = katalog.finde("wettbewerber", key)
            if auswahl and auswahl.muster and auswahl.muster.search(heu):
                return True
        return False
    return True


def waehle(
    eintraege,
    satz: Filtersatz,
    katalog: NewsletterKatalog,
    *,
    max_eintraege: int | None = None,
) -> list[Treffer]:
    """Die Ausgabe fuer EINEN Filtersatz. Sortiert, je Bereich gedeckelt.

    Die Reihenfolge ist: erst alles, was die Filter treffen, dann die
    Stichworttreffer - beide fuer sich nach Gewicht. Ein Stichworttreffer
    steht also NICHT vor der wichtigsten Meldung des Bereichs, den jemand
    ausgewaehlt hat; er ist eine Zugabe, keine Uebernahme.
    """
    deckel = katalog.grenzen.max_eintraege if max_eintraege is None else max_eintraege
    ueber_filter: list[Treffer] = []
    ueber_stichwort: list[Treffer] = []
    gesehen: set[str] = set()
    for eintrag in eintraege:
        if eintrag.id in gesehen:
            continue
        passt = all(
            _dimension_trifft(d, satz.werte(d), eintrag, katalog) for d in DIMENSIONEN
        )
        if passt:
            gesehen.add(eintrag.id)
            ueber_filter.append(Treffer(eintrag=eintrag, grund="filter"))
            continue
        for stichwort in satz.stichwoerter:
            if stichwort.trifft(eintrag.suchtext):
                gesehen.add(eintrag.id)
                ueber_stichwort.append(
                    Treffer(
                        eintrag=eintrag, grund="stichwort", stichwort=stichwort.term
                    )
                )
                break

    def _rang(t: Treffer):
        return (-t.eintrag.gewicht, t.eintrag.datum or "", t.eintrag.titel)

    alle = sorted(ueber_filter, key=_rang) + sorted(ueber_stichwort, key=_rang)
    bereich = [t.eintrag.bereich for t in alle]
    return [t for i, t in enumerate(alle) if bereich[:i].count(bereich[i]) < deckel]
