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
"""

from __future__ import annotations

from collections.abc import Callable

from .ratenlaufzeit import ratenzahl_im_knopf


def varianten_antworten(seite: dict, url: str, folge: Callable,
                        z: dict | None = None) -> list:
    """Alle Antworten je Farbe x Speicher x Ratenzahl eines Geräts.

    `folge(seite, art)` liefert die Folgeseiten eines Schalters
    (`colorOptions`/`storageOptions`/`paymentOptions`) als
    (Antwort, Adresse)-Paare. Gezählt: `farbseiten` (gelesene
    Farbseiten ausser der gewählten)."""
    farben = [(seite, url), *folge(seite, "colorOptions")]
    if z is not None and len(farben) > 1:
        z["farbseiten"] = int(z.get("farbseiten", 0)) + len(farben) - 1
    out: list = []
    for farbseite, farburl in farben:
        speicher = [(farbseite, farburl),
                    *folge(farbseite, "storageOptions")]
        for stufe_seite, stufe_url in speicher:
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
