"""o2: die Folgeseiten der Schalter einer Produktseite (Farbe, Speicher, Raten).

Jede Antwort (`pdp:PageValue`) trägt unter `hardware` Schalter
(`colorOptions`, `storageOptions`, `paymentOptions`), deren Optionen je
einen `selectCall` mit der Konfigurationsadresse der Seite in dieser
Auswahl haben.

ALLE FARBEN WERDEN GELESEN (15.12.2026)
Der Katalog führt je Modell nur EINE Farbe, die Produktseite bietet aber
alle Farben in `colorOptions` an (live gemessen: 36 von 71 Modellen mit
mehr als einer Farbe, 137 Farbvarianten an der Start-Speicherstufe).
Wer nur die gewählte Farbe vertieft, liest die übrigen Farben nie;
wechselt der Shop die Katalog- oder Vorgabe-Farbe, verschwindet die
bisherige Farbe ohne Ausgang aus der Tabelle (Lauf #13: iPhone 16 Pro
gebraucht, Titan Schwarz und Titan Wüstensand beide angeboten, je
18 Zeilen; in der Tabelle stand nur eine Farbe vollständig plus eine
einzelne Katalogzeile der anderen). Dasselbe gilt für Speicherstufen,
die nur in einzelnen Farben stehen (Galaxy S26 Ultra: 1 TB nur in
Black, 23.11.2026). Darum liest die Vertiefung jede angebotene Farbe,
je Farbe ihre Speicherstufen und je Stufe ihre Ratenzahlen.

FARBE KANN AN DER SPEICHERSTUFE HÄNGEN (18.12.2026)
Die Farb-Optionen einer Seite gelten für ihre Speicherstufe: Lauf #21
(o2 iPhone 17 Pro Max) - die Startseite 256 GB Cosmic Orange nennt in
`colorOptions` nur Cosmic Orange, Tiefblau steht erst auf der
512-GB-Seite in den Farb-Optionen (die 256-GB-Tiefblau-Seite ist
HTTP 404). Wer Farben nur von der Startseite folgt, liest Tiefblau
gar nicht mehr, obwohl der Shop sie bei 512 GB anbietet; 36 Zeilen
verschwanden ohne Ausgang. Darum wird der Schalter-Graph erkundet:
Von jeder erreichten Seite folgen Speicher- und Farb-Schalter, bis
keine neue Seite mehr auftaucht. Ein Schalter wird nur gefolgt, wenn
seine Optionsmenge auf dieser Seite neu ist - sonst würde jede Seite
dieselben Farbseiten erneut abrufen.
"""

from __future__ import annotations

from collections.abc import Callable

from .ratenlaufzeit import ratenzahl_im_knopf


def _optionsmenge(seite, art: str) -> frozenset | None:
    """Die Optionsnamen eines Schalters auf dieser Seite, oder None,
    wenn die Seite keine lesbaren Optionen trägt (dann immer folgen)."""
    if not isinstance(seite, dict):
        return None
    optionen = (seite.get("hardware") or {}).get(art) or []
    namen = frozenset(
        str(o.get("displayValue") or "").strip().lower()
        for o in optionen if isinstance(o, dict)
        and str(o.get("displayValue") or "").strip())
    return namen or None


def varianten_antworten(seite: dict, url: str, folge: Callable,
                        z: dict | None = None) -> list:
    """Alle Antworten je Farbe x Speicher x Ratenzahl eines Geräts.

    `folge(seite, art)` liefert die Folgeseiten eines Schalters
    (`colorOptions`/`storageOptions`/`paymentOptions`) als
    (Antwort, Adresse)-Paare. Erkundet wird der ganze Schalter-Graph
    (Farbe kann an der Speicherstufe hängen und umgekehrt), jede
    Adresse einmal. Gezählt: `farbseiten` (gelesene Farbseiten
    ausser der gewählten)."""
    varianten: list = []
    gesehen: set = set()
    gefolgte_farbsaetze: set = set()
    farbseiten = 0
    # Farbseiten-Warteschlange: Startfarbe, dann jede Farbe, die auf
    # einer Speicherseite neu in den Farb-Optionen auftaucht. Die
    # Farben der Startseite kommen zuerst (Zeitbudget: eine
    # Farbseite wiegt schwerer als eine weitere Speicherstufe).
    farb_warteschlange = [(seite, url)]
    menge = _optionsmenge(seite, "colorOptions")
    if menge is not None:
        gefolgte_farbsaetze.add(menge)
    for neue_farbe, neue_url in folge(seite, "colorOptions"):
        if neue_url != url and all(
                neue_url != u for _s, u in farb_warteschlange):
            farbseiten += 1
            farb_warteschlange.append((neue_farbe, neue_url))
    while farb_warteschlange:
        farbseite, farburl = farb_warteschlange.pop(0)
        if farburl in gesehen:
            continue
        speicherseiten = [(farbseite, farburl),
                          *folge(farbseite, "storageOptions")]
        for stufe_seite, stufe_url in speicherseiten:
            if stufe_url in gesehen:
                continue
            gesehen.add(stufe_url)
            varianten.append((stufe_seite, stufe_url))
            menge = _optionsmenge(stufe_seite, "colorOptions")
            if menge is not None:
                if menge in gefolgte_farbsaetze:
                    continue
                gefolgte_farbsaetze.add(menge)
            for neue_farbe, neue_url in folge(
                    stufe_seite, "colorOptions"):
                if neue_url in gesehen or any(
                        neue_url == u for _s, u in farb_warteschlange):
                    continue
                farbseiten += 1
                farb_warteschlange.append((neue_farbe, neue_url))
    if z is not None and farbseiten:
        z["farbseiten"] = int(z.get("farbseiten", 0)) + farbseiten
    out: list = []
    for stufe_seite, stufe_url in varianten:
        out.append((stufe_seite, stufe_url))
        out.extend(folge(stufe_seite, "paymentOptions"))
    return out


def folgeseiten(
    abruf: Callable[[str], dict | None],
    link: Callable[[dict], str],
    weiter: Callable[[], bool],
    z: dict,
    seite: dict,
    art: str,
    basis: dict | None = None,
    nur_treffer: bool = False,
) -> list:
    """(Antwort, Adresse) je nicht gewählter Option ``art``.

    Bei `paymentOptions` nur die Optionen mit Ratenzahl (die
    Einmalzahlung ist kein Ratenbündel). `basis`/`nur_treffer` bleiben
    als Aufrufform der Vertiefung stehen; die Farbe wird nicht mehr
    über fehlende Katalogstufen gesucht, sondern immer gelesen
    (`varianten_antworten`)."""
    optionen = (seite.get("hardware") or {}).get(art) or []
    nur_raten = art == "paymentOptions"
    bar = [o for o in optionen
           if isinstance(o, dict)
           and (not nur_raten or ratenzahl_im_knopf(o) is not None)]
    links = [link(o) for o in bar if not o.get("selected") and link(o)]
    paare = ((abruf(u), u) for u in links if weiter())
    return [(pv, u) for pv, u in paare if pv is not None]
