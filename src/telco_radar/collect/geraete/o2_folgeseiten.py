"""o2: die Folgeseiten eines Schalters der Produktseite, auch über die Farbe.

Jede Antwort (`pdp:PageValue`) trägt unter `hardware` Schalter (`storageOptions`,
`paymentOptions`, `colorOptions`), deren Optionen je einen `selectCall` mit der
Konfigurationsadresse der Seite in dieser Auswahl haben.

DER SPEICHERWÄHLER LISTET NUR DIE STUFEN DER GEWÄHLTEN FARBE (23.11.2026)
Das Galaxy S26 Ultra steht im Katalog in Cobalt Violet; 1 TB führt o2 nur in
Black. Wer nur `storageOptions` der Startseite folgt, erreicht die 1-TB-Stufe nie
(Bündel-Wächter: "o2: samsung-galaxy-s26-ultra ohne Speicherstufe 1024gb"). Das
gilt für jedes Gerät mit Stufen, die nur in einzelnen Farben verfügbar sind.
Belegt: `tests/fixtures/geraete/o2_farbwahl_galaxy_s26_20261007.json.gz`, echte
`colorOptions` mit `selectCall` je Farbe.

WELCHE FARBE GELESEN WIRD (CLAUDE.md Regel 8)
Nichts in der Antwort sagt, welche Farbe welche Stufe führt; eine Farbe blind zu
lesen kostet je Gerät einen Abruf. Gelesen wird deshalb nur, wenn der Katalog
(`config/geraete_katalog.yaml`, `speicher`) eine Stufe nennt, die die Startseite
nicht hat (`katalog_speicher` im Rohsatz, `buendel_prioritaet.mit_katalogstufen`).
Dann je Farbe eine Seite, bis die fehlenden Stufen gefunden sind; höchstens
`FARBSEITEN_HOECHSTENS` je Lauf, Rest gezählt als `farbseiten_gedeckelt`. Die Young-
Stufe liest nur die Farben, bei denen der Standardlauf eine Stufe fand
(`farben_mit_stufe`). Die Farbseite selbst ergibt kein Bündel; der Preis hängt nicht
an der Farbe (Klick-Karte o2: "Farbe ändert den Preis nicht").
"""

from __future__ import annotations

import re
from collections.abc import Callable

from .ratenlaufzeit import ratenzahl_im_knopf

FARBSEITEN_HOECHSTENS = 12
"""Farbseiten je Lauf im Standard. Young liest höchstens ebenso viele (nur Farben mit
Treffer); beides steht in `sammelbedarf_sekunden` der o2-Konfiguration."""

_STUFE_RE = re.compile(r"(\d+)\s*(GB|TB)", re.IGNORECASE)


def stufe(option: dict) -> int | None:
    """Die Speichergröße einer Speicheroption in GB ("1 TB" -> 1024)."""
    m = _STUFE_RE.search(str((option or {}).get("displayValue") or ""))
    if not m:
        return None
    return int(m.group(1)) * (1024 if m.group(2).lower() == "tb" else 1)


def _zaehle(z: dict, name: str) -> None:
    z[name] = int(z.get(name, 0)) + 1


def farbstufen(
    abruf: Callable[[str], dict | None],
    link: Callable[[dict], str],
    weiter: Callable[[], bool],
    z: dict,
    seite: dict,
    bekannt: set,
    erwartet: set | None = None,
    nur: set | None = None,
    treffer: set | None = None,
) -> list:
    """(Antwort, Adresse) je fehlender Stufe, die nur in einer anderen Farbe steht.

    `abruf(url)` liefert die gelesene Antwort oder `None`. `bekannt` sind die Stufen
    der Startseite, `erwartet` die des Katalogs; ohne fehlende Stufe kein Abruf. Mit
    `nur` (Farbnamen) werden nur diese Farben gelesen, `treffer` sammelt die Farben,
    bei denen eine Stufe gefunden wurde. Ohne Zeit (`weiter`) oder über dem Deckel
    bleibt der Abruf aus; eine gescheiterte Seite lässt die übrigen stehen.
    Gezählt: `farbseiten`, `farbstufen`, `farbseiten_gedeckelt`.
    """
    fehlend = set(erwartet or ()) - set(bekannt)
    out: list = []
    for farbe in (seite.get("hardware") or {}).get("colorOptions") or []:
        if not fehlend:
            break
        if not isinstance(farbe, dict) or farbe.get("selected") or not link(farbe):
            continue
        if nur is not None and farbe.get("displayValue") not in nur:
            continue
        if not weiter():
            break
        if int(z.get("farbseiten", 0)) >= FARBSEITEN_HOECHSTENS:
            _zaehle(z, "farbseiten_gedeckelt")
            break
        pv = abruf(link(farbe))
        _zaehle(z, "farbseiten")
        for option in ((pv or {}).get("hardware") or {}).get("storageOptions") or []:
            neu = stufe(option)
            if neu not in fehlend or not link(option) or not weiter():
                continue
            antwort = abruf(link(option))
            if antwort is None:
                continue
            fehlend.discard(neu)
            _zaehle(z, "farbstufen")
            out.append((antwort, link(option)))
            if treffer is not None:
                treffer.add(farbe.get("displayValue"))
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
    """(Antwort, Adresse) je nicht gewählter Option ``art`` mit Ratenzahl.

    Bei ``storageOptions`` kommen die fehlenden Katalogstufen anderer Farben dazu
    (`farbstufen`); `basis` ist der Rohsatz des Geräts mit `katalog_speicher`.
    Standard: die Farben mit Treffer landen in `basis["farben_mit_stufe"]`; mit
    ``nur_treffer`` (Young) werden nur diese gelesen.
    """
    optionen = (seite.get("hardware") or {}).get(art) or []
    nur_raten = art == "paymentOptions"
    bar = [o for o in optionen if not nur_raten or ratenzahl_im_knopf(o) is not None]
    links = [link(o) for o in bar if not o.get("selected") and link(o)]
    paare = ((abruf(u), u) for u in links if weiter())
    folge = [(pv, u) for pv, u in paare if pv is not None]
    if art != "storageOptions" or basis is None:
        return folge
    bekannt = {stufe(o) for o in optionen} - {None}
    erwartet = set(basis.get("katalog_speicher") or [])
    gefunden = basis.setdefault("farben_mit_stufe", set())
    nur = set(gefunden) if nur_treffer else None
    treffer = None if nur_treffer else gefunden
    return folge + farbstufen(
        abruf, link, weiter, z, seite, bekannt, erwartet, nur, treffer
    )
