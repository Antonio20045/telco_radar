"""Bildbögen der Gegenprobe: ein Bogen je (Gerät mit Speicher, Anbieter, Tag).

Am 22.11.2026 lud die Gegenprobe jedes Bild einzeln hoch (o2 368 + 401 + 374, Saturn
354, congstar 210 Anhänge); jeder Anhang ist ein Aufruf des ``GITHUB_TOKEN`` (rund 1000
je Stunde und Repo, geteilt mit allen Workflows). Jetzt legt ``lege_boegen`` die Bilder
eines Paares mit derselben Technik wie die Klick-Belege untereinander
(``beleg_bogen.baue_boegen``: Beschriftung je Streifen, Name mit Größe und Kennungen,
Ausschnitt aus dem Namen); ein Upload je Bogen statt je Preis.

Der Streifen eines Bündels heißt nach ``gegenprobe.kennung(buendel_id, datum)`` (die
ersten ``KENNUNG_BOGEN`` Zeichen): stabil aus Schlüsseln, nie aus Titeltext. Die Zeile
der Tagesdatei trägt nur die Adresse des Bogens (``bild``); den Streifen findet die
Seite über dieselbe Kennung im Namen (``ausschnitt_der_zeile``), kein zweites Feld, das
vom Bild auseinanderlaufen könnte. Die Teile eines Anbieters (``o2-teil1von3``) prüfen
verschiedene Bündel, ihre Bögen haben darum nie denselben Namen, auch wenn sie dasselbe
Gerät am selben Tag betreffen (die Kennungen stehen im Namen).

Ein Bild, das sich nicht in einen Bogen legen lässt (unlesbar, Preis verdeckt,
kein Dateiname), steht mit Grund in ``Bogenplan.fehlt``: die Zeile nennt ihn
(``bild_fehlt``), nie ein leeres Feld. Kein Netz, keine Uhr.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import gegenprobe as gp
from .beleg_ausschnitt import ausschnitt_gueltig
from .beleg_bogen import Kachel, baue_boegen, beschriftung
from .beleg_regeln import KENNUNG_BOGEN, dateiname, zerlege_bogenname
from .gegenprobe_fenster import angebot

ROH = "einzeln"
"""Unterordner der aufgenommenen Einzelbilder (nur Zwischenstand, nie hochgeladen)."""
GRUND_KEIN_NAME = "Bild nicht im Bogen: kein Dateiname ({fehler})"
GRUND_KEIN_STREIFEN = "Bild nicht im Bogen: {grund}"
GRUND_UNBEKANNT = "Bild nicht im Bogen: ohne Angabe"
GRUND_FREMD = "Bild gehört nicht zu dieser Zeile (Kennung fehlt im Bogen)"
GRUND_AUSSCHNITT = "Bildausschnitt nicht lesbar"


@dataclass(frozen=True)
class Streifen:
    """Wo das Bild eines Bündels liegt: im Bogen ``datei``, auf ``ausschnitt``."""

    datei: Path
    ausschnitt: dict[str, int]


@dataclass
class Bogenplan:
    """Die Bögen eines Laufs: je Bündel sein Streifen oder der Grund, warum er fehlt."""

    streifen: dict[str, Streifen] = field(default_factory=dict)
    fehlt: dict[str, str] = field(default_factory=dict)

    @property
    def dateien(self) -> list[Path]:
        """Jeder Bogen einmal, nach Namen sortiert."""
        return sorted({s.datei for s in self.streifen.values()}, key=lambda p: p.name)


def geraet_von(buendel_id: str) -> str:
    """Gerät und Speicher des Bündels ohne Farbe (``gegenprobe_fenster.angebot``), als
    Geräte-Schlüssel des Bogens: ``apple-iphone-17-256gb``; ``""`` ohne Gerät."""
    teile = angebot(buendel_id).split("--")
    return teile[2] if len(teile) == 5 else ""


def kennung_der_zeile(buendel_id: str, datum: str) -> str:
    """Die Kennung des Streifens im Namen des Bogens (``KENNUNG_BOGEN`` Zeichen)."""
    return gp.kennung(buendel_id, datum)[:KENNUNG_BOGEN]


def lege_boegen(
    ergebnisse: Iterable[gp.Ergebnis],
    bilder: Mapping[str, bytes],
    datum: str,
    ordner: Path,
) -> Bogenplan:
    """Schreibt die Bögen nach ``ordner`` und sagt je Bündel mit Bild, wo es liegt oder
    warum nicht (Modulkopf). Bündel ohne Bild kommen nicht vor (ihre Zeile hat ihren
    Grund schon)."""
    plan = Bogenplan()
    tag = date.fromisoformat(datum)
    paare: dict[tuple[str, str], list[tuple[str, Kachel]]] = defaultdict(list)
    for e in ergebnisse:
        roh = bilder.get(e.buendel_id)
        if roh is None:
            continue
        paar = (geraet_von(e.buendel_id), gp.anbieter_aus_id(e.buendel_id))
        try:
            dateiname(*paar, tag)
        except ValueError as fehler:
            plan.fehlt[e.buendel_id] = GRUND_KEIN_NAME.format(fehler=fehler)
            continue
        kennung = gp.kennung(e.buendel_id, datum)
        datei = ordner / ROH / f"{kennung}.bild"
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(roh)
        text = beschriftung(e.tarif_name, e.laufzeit_monate)
        paare[paar].append((e.buendel_id, Kachel(kennung, datei, text)))
    for (geraet, anbieter), eintraege in sorted(paare.items()):
        je_kennung = {k.beleg_id[:KENNUNG_BOGEN]: bid for bid, k in eintraege}
        boegen, protokoll = baue_boegen(
            geraet, anbieter, tag, [k for _, k in eintraege], ordner
        )
        for bogen in boegen:
            name = zerlege_bogenname(bogen.datei.name)
            if name is None:
                raise RuntimeError(f"Bogenname nicht lesbar: {bogen.datei.name}")
            for nr, kennung in enumerate(name.kennungen):
                bid = je_kennung[kennung]
                plan.streifen[bid] = Streifen(bogen.datei, name.ausschnitt(nr))
        grund = {
            z.split(": ", 1)[0]: z.split(": ", 1)[1] for z in protokoll if ": " in z
        }
        for kennung, bid in je_kennung.items():
            if bid not in plan.streifen:
                satz = grund.get(kennung)
                plan.fehlt[bid] = (
                    GRUND_KEIN_STREIFEN.format(
                        grund=satz.removesuffix(", kein Streifen")
                    )
                    if satz
                    else GRUND_UNBEKANNT
                )
    return plan


def ausschnitt_der_zeile(
    buendel_id: str, datum: str, adresse: str | None
) -> tuple[dict[str, int] | None, str | None]:
    """(Ausschnitt, Grund) des Bilds einer Zeile: ein Bild im alten Format (Einzelbild
    mit Inhaltsnamen) hat keinen Ausschnitt und keinen Grund (die Seite zeigt es ganz);
    ein Bogen ohne die Kennung der Zeile oder mit unstimmigem Ausschnitt gibt keinen
    Ausschnitt und den Grund: lieber kein Bild als der Streifen einer anderen Zeile."""
    name = zerlege_bogenname((adresse or "").rsplit("/", 1)[-1])
    if name is None:
        return None, None
    kennung = kennung_der_zeile(buendel_id, datum)
    if kennung not in name.kennungen:
        return None, GRUND_FREMD
    ausschnitt = ausschnitt_gueltig(name.ausschnitt(name.kennungen.index(kennung)))
    return ausschnitt, (None if ausschnitt else GRUND_AUSSCHNITT)
