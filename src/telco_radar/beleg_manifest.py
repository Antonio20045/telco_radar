"""Das Manifest der Belegbilder: was die Seite zeigt, abgeleitet aus den
Release-Anhängen.

``baue_manifest`` macht aus der Liste der Release-Anhänge (``beleg_ablage.Gh.anhaenge``)
``data/state/belege_manifest.json``. ``render_site`` liest nur diese Datei, ohne Netz
und ohne LLM. Der Dateiname trägt Gerät, Anbieter und Tag (``beleg_regeln.dateiname``);
der Downloadlink ergibt sich aus Release-Tag und Dateiname. Ein Eintrag kann eine
``bildfolge`` tragen (``beleg_bildfolge``); die Seite zeigt sie statt des Einzelbilds.
Das Einzelbild einer Messung heißt ``…__preis__<kennung>.webp`` und trägt wie jeder
Schritt der Folge die Kennung der Position (``beleg_regeln.folge_dateiname``): eine
Folge besteht nur aus Bildern derselben Kennung. Jede Position mit Einzelbild ist ein
eigener Eintrag mit ihrer ``kennung``, und die Seite ordnet jeder Zeile über die Kennung
ihrer ``beleg_id`` ihr Bild zu (``report.geraete_zeilenbelege``). Ein altes Einzelbild
ohne Kennung bleibt ein Einzelbild ohne Folge, solange das Paar am Tag keine Position
mit Kennung hat.

Seit dem 22.11.2026 liegen die Preisbilder eines (Gerät, Anbieter, Tag) in Bögen
(``beleg_bogen``, ``zerlege_bogenname``): der Name nennt Größe und Kennungen der
Streifen, daraus trägt das Manifest je Position den ``ausschnitt`` (``x``, ``y``, ``b``,
``h``, ``bw``, ``bh``) und als ``url`` den Bogen. Hat die Position Folgebilder, ist der
Streifen ihr Schritt ``preis`` (mit demselben ``ausschnitt``); ihre ``kennung`` ist dann
die volle des Folgebilds, sonst die kurze des Bogens (``KENNUNG_BOGEN``). Ein altes
Einzelbild ohne Ausschnitt (``…__preis__<kennung>.webp``, Bestand vom 22.11.) zeigt
weiter das ganze Bild und gewinnt, wenn beides zur selben Position da ist.

Die Bögen der anderen Schritte (``beleg_ansichten``) ergänzen die Position um ihre
Schritte (Streifen mit ``ausschnitt``); was fehlt, steht mit Grund in
``bildfolge_fehlt``. Ein Bild in beiden Releases (Tag und Monat) zeigt die Seite einmal,
mit ``gross``. Was ``ist_sichtbar`` verneint, kommt nicht hinein. Erneuert der Lauf das
Manifest nicht, bleibt der letzte Stand und ``markiere_ausfall`` trägt Grund und Tag ein
(Feld ``ausfall``); das nächste ``baue_manifest`` löscht den Vermerk. Fremde Dateien
bleiben still außen vor (Zählung ``fremd``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .beleg_ansichten import Ansichten, ansicht_schritte, info_der_position
from .beleg_ausschnitt import ausschnitt_gueltig
from .beleg_bildfolge import PREIS
from .beleg_bildfolge import normalisiere as normalisiere_bildfolge
from .beleg_folgen import Folgeninfo
from .beleg_manifest_folge import HINWEIS_UNVEROEFFENTLICHT as HINWEIS_UNVEROEFFENTLICHT
from .beleg_manifest_folge import baue_folge
from .beleg_regeln import (
    REPO,
    Bogenname,
    Folgename,
    ausserhalb_fenster,
    ist_gross_tag,
    ist_sichtbar,
    zerlege_bogenname,
    zerlege_dateiname,
    zerlege_folgename,
)

MANIFEST_NAME = "belege_manifest.json"
MANIFEST_DATEI = Path("data") / "state" / MANIFEST_NAME
FORMAT = 1
DOWNLOAD_BASIS = f"https://github.com/{REPO}/releases/download"


class BelegManifestFehler(ValueError):
    """Das Manifest ist unlesbar oder hat ein fremdes Format."""


@dataclass(frozen=True)
class Manifest:
    """Gelesenes Manifest: die Bilder und, falls vermerkt, der Grund der Störung."""

    belege: list[Beleg]
    ausfall: str | None = None
    erstellt: date | None = None
    """Tag der letzten gelungenen Erneuerung; ``None``, wenn es keine Datei gibt."""
    hinweise: tuple[str, ...] = ()
    """Was die Erneuerung nicht lesen konnte, ohne zu scheitern (``bildfolgen der
    Vortage``); die Seite nennt es (Regel 6)."""


@dataclass(frozen=True)
class Beleg:
    """Ein Bild der Seite; ``gross`` = Aufbewahrung der großen Änderung."""

    geraet_id: str
    anbieter_id: str
    datum: date
    gross: bool
    url: str
    bildfolge: tuple[dict[str, str], ...] = ()
    kennung: str = ""
    """Kennung der Position im Namen; leer bei einem alten Einzelbild."""
    ausschnitt: dict[str, int] | None = None
    """Streifen im Bogen (``url`` ist dann der Bogen); ``None``: das ganze Bild."""

    def sichtbar(self, heute: date) -> bool:
        """Liegt der Beleg im Anzeigefenster (``beleg_regeln.ausserhalb_fenster``)?"""
        return not ausserhalb_fenster(self.datum, heute, self.gross)


def bild_url(tag: str, datei: str) -> str:
    """Download-Adresse eines Release-Anhangs."""
    return f"{DOWNLOAD_BASIS}/{tag}/{datei}"


def _merke_folge(
    folgebilder: dict[tuple[str, str, str], dict[str, dict[str, str]]],
    folge: Folgename,
    tag: str,
    datei: str,
) -> None:
    """Hält die Adresse eines Bilds der Position fest; liegt es auch im Monats-Release
    (große Änderung), gilt dieses, wie beim alten Einzelbild."""
    stellen = folgebilder.setdefault(folge.paar, {}).setdefault(folge.kennung, {})
    if folge.schritt not in stellen or ist_gross_tag(tag):
        stellen[folge.schritt] = bild_url(tag, datei)


def _merke_bogen(
    boegen: dict[tuple[str, str, str], dict[str, dict]],
    bogen: Bogenname,
    tag: str,
    datei: str,
) -> None:
    """Hält die Streifen eines Bogens fest (Kennung -> Adresse, Ausschnitt, groß); ein
    Streifen in mehreren Bögen (zweiter Lauf, anderer Zuschnitt) zählt einmal, der im
    Monats-Release gilt, sonst der zuerst gefundene."""
    stellen = boegen.setdefault(bogen.paar, {})
    for nr, kennung in enumerate(bogen.kennungen):
        if kennung in stellen and not ist_gross_tag(tag):
            continue
        stellen[kennung] = {
            "url": bild_url(tag, datei),
            "ausschnitt": bogen.ausschnitt(nr),
            "gross": ist_gross_tag(tag),
        }


def _setze_streifen(
    boegen: dict[tuple[str, str, str], dict[str, dict]],
    folgebilder: dict[tuple[str, str, str], dict[str, dict[str, str]]],
    folgen: Mapping[str, Folgeninfo],
    vorhanden: set[tuple[tuple[str, str, str], str]],
    ansichten: Ansichten | None = None,
) -> list[dict]:
    """Die Einträge der Positionen mit Streifen in einem Bogen.

    Eine Position mit Einzelbild (``vorhanden``: Paar und volle Kennung) hat schon ihren
    Eintrag. Hat der Streifen genau eine Folge mit passender Kennung, ist die volle
    Kennung die der Folge und der Streifen deren Schritt ``preis``; mehrere Folgen mit
    derselben kurzen Kennung gelten als unbeweisbar: der Streifen bleibt ohne Folge."""
    positionen: list[dict] = []
    for schluessel, streifen in sorted(boegen.items()):
        kennungen = folgebilder.get(schluessel, {})
        for kurz, stelle in sorted(streifen.items()):
            passend = [k for k in kennungen if k.startswith(kurz)]
            if any((schluessel, k) in vorhanden for k in passend):
                continue
            kennung = passend[0] if len(passend) == 1 else kurz
            schritte = dict(kennungen[kennung]) if len(passend) == 1 else {}
            info = info_der_position(folgen, kennung, kurz)
            weitere, ausschnitte, geteilt = ansicht_schritte(
                ansichten or {}, schluessel, dict(info.ansichten) if info else {}, kurz
            )
            schritte.update(weitere)
            ausschnitte[PREIS] = stelle["ausschnitt"]
            schritte[PREIS] = stelle["url"]
            eintrag: dict = {
                "geraet_id": schluessel[0],
                "anbieter_id": schluessel[1],
                "datum": schluessel[2],
                "kennung": kennung,
                "url": stelle["url"],
                "gross": stelle["gross"],
                "ausschnitt": stelle["ausschnitt"],
            }
            if len(schritte) > 1:
                eintrag["bildfolge"], eintrag["bildfolge_fehlt"] = baue_folge(
                    schritte, info, ausschnitte, geteilt
                )
            positionen.append(eintrag)
    return positionen


def _setze_positionen(
    gefunden: dict[tuple[str, str, str], dict],
    folgebilder: dict[tuple[str, str, str], dict[str, dict[str, str]]],
    folgen: Mapping[str, Folgeninfo],
    boegen: Mapping[tuple[str, str, str], dict[str, dict]] | None = None,
    ansichten: Ansichten | None = None,
) -> list[dict]:
    """Die Einträge der Positionen mit Einzelbild; alte Einträge ohne Kennung weichen.

    Das Einzelbild einer Position heißt ``…__preis__<kennung>`` und trägt wie jeder
    Schritt die Kennung: eine Folge entsteht nur aus Bildern derselben Kennung, nie aus
    einem Einzelbild und Schritten, die nur zufällig am selben Tag liegen. Folgebilder
    einer Kennung ohne ihr Einzelbild (nicht angekommen) zählen nicht. Jede Kennung mit
    Einzelbild ist ein Eintrag; hat das Paar am Tag welche, entfällt das alte Einzelbild
    ohne Kennung (es hätte keine Zeile, die es ihm zuordnen könnte)."""
    positionen: list[dict] = []
    mit_einzelbild: set[tuple[tuple[str, str, str], str]] = set()
    for schluessel, kennungen in sorted(folgebilder.items()):
        for kennung, schritte in sorted(kennungen.items()):
            if PREIS not in schritte:
                continue
            mit_einzelbild.add((schluessel, kennung))
            url = schritte[PREIS]
            eintrag: dict = {
                "geraet_id": schluessel[0],
                "anbieter_id": schluessel[1],
                "datum": schluessel[2],
                "kennung": kennung,
                "url": url,
                "gross": ist_gross_tag(url.rsplit("/", 2)[-2]),
            }
            if len(schritte) > 1:
                eintrag["bildfolge"], eintrag["bildfolge_fehlt"] = baue_folge(
                    schritte, folgen.get(kennung)
                )
            positionen.append(eintrag)
            gefunden.pop(schluessel, None)
    streifen = _setze_streifen(
        dict(boegen or {}), folgebilder, folgen, mit_einzelbild, ansichten
    )
    for eintrag in streifen:
        gefunden.pop(
            (eintrag["geraet_id"], eintrag["anbieter_id"], eintrag["datum"]), None
        )
    return positionen + streifen


def baue_manifest(
    anhaenge: Mapping[str, Sequence[str]],
    heute: date,
    folgen: Mapping[str, Folgeninfo] | None = None,
    fenster: bool = True,
) -> dict:
    """Das Manifest für ``heute``; neueste Bilder zuerst, sonst nach Schlüssel.

    ``folgen``: Beschriftung der Folgebilder je Kennung (``beleg_folgen.lies_folgen``);
    ohne sie tragen die Schritte keinen Text und keinen bekannten Lückengrund.
    ``fenster=False`` führt jeden Anhang auf, auch hinter dem Anzeigefenster
    (``beleg_regeln.ANZEIGE_TAGE``): so entstehen die Tagesdateien des Archivs
    (``beleg_archiv``); die Seite liest das Fenster."""
    gefunden: dict[tuple[str, str, str], dict] = {}
    folgebilder: dict[tuple[str, str, str], dict[str, dict[str, str]]] = {}
    ansichten: dict[str, dict[tuple[str, str, str], dict[str, dict]]] = {}
    fremd = 0
    for tag in sorted(anhaenge):
        for datei in anhaenge[tag]:
            name = zerlege_dateiname(datei)
            if name is None:
                folge = zerlege_folgename(datei)
                bogen = zerlege_bogenname(datei) if folge is None else None
                if folge is None and bogen is None:
                    fremd += 1
                elif fenster and not ist_sichtbar(tag, datei, heute):
                    pass
                elif folge is not None:
                    _merke_folge(folgebilder, folge, tag, datei)
                elif bogen is not None:
                    je_schritt = ansichten.setdefault(bogen.schritt, {})
                    _merke_bogen(je_schritt, bogen, tag, datei)
                continue
            if fenster and not ist_sichtbar(tag, datei, heute):
                continue
            schluessel = (name.geraet_id, name.anbieter_id, name.datum.isoformat())
            eintrag = gefunden.get(schluessel)
            gross = ist_gross_tag(tag) or bool(eintrag and eintrag["gross"])
            if eintrag is None or ist_gross_tag(tag):
                eintrag = {"url": bild_url(tag, datei)}
            gefunden[schluessel] = {**eintrag, "gross": gross}
    boegen = ansichten.pop(PREIS, {})
    positionen = _setze_positionen(
        gefunden, folgebilder, folgen or {}, boegen, ansichten
    )
    belege = [
        {"geraet_id": g, "anbieter_id": a, "datum": d, **rest}
        for (g, a, d), rest in gefunden.items()
    ]
    belege += positionen
    belege.sort(key=lambda b: (b["geraet_id"], b["anbieter_id"], b.get("kennung", "")))
    belege.sort(key=lambda b: b["datum"], reverse=True)
    return {
        "format": FORMAT,
        "erstellt": heute.isoformat(),
        "fremd": fremd,
        "belege": belege,
    }


def schreibe(pfad: Path, manifest: dict) -> None:
    """Schreibt das Manifest als JSON."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def markiere_ausfall(pfad: Path, grund: str, heute: date) -> None:
    """Vermerkt im bestehenden Manifest, dass es nicht erneuert wurde (Bilder bleiben).

    Fehlt das Manifest, entsteht ein leeres mit dem Vermerk: „keine Bilder“ ist dann
    nicht still, sondern benannt. Ein unlesbares Manifest wird nicht angefasst.
    """
    manifest = baue_manifest({}, heute)
    if pfad.is_file():
        try:
            alt = json.loads(pfad.read_text(encoding="utf-8"))
            if alt["format"] != FORMAT:
                raise ValueError(f"Format {alt['format']!r}")
            manifest = alt
        except (OSError, ValueError, KeyError, TypeError):
            return
    manifest["ausfall"] = f"{heute.isoformat()}: {grund}"
    schreibe(pfad, manifest)


def _lies_ausschnitt(eintrag: Mapping[str, Any]) -> dict[str, int] | None:
    """Der Streifen eines Eintrags; fehlt der Schlüssel, gilt das ganze Bild (altes
    Format), ein unbrauchbarer Streifen ist ein Fehler des Manifests."""
    if "ausschnitt" not in eintrag:
        return None
    ausschnitt = ausschnitt_gueltig(eintrag["ausschnitt"])
    if ausschnitt is None:
        raise ValueError(f"ausschnitt unbrauchbar: {eintrag['ausschnitt']!r}")
    return ausschnitt


def lies_manifest(pfad: Path) -> Manifest:
    """Bilder und Störungsvermerk; fehlt die Datei, ist sie leer; kaputt:
    ``BelegManifestFehler``.

    Eine fehlende Datei ist der Zustand vor dem ersten Lauf, keine Störung. Eine kaputte
    ist nie leer: sie wirft, und der Aufrufer benennt es.
    """
    if not pfad.is_file():
        return Manifest([])
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        if daten["format"] != FORMAT:
            raise BelegManifestFehler(f"Format {daten['format']!r}, erwartet {FORMAT}")
        belege = [
            Beleg(
                str(b["geraet_id"]),
                str(b["anbieter_id"]),
                date.fromisoformat(b["datum"]),
                bool(b["gross"]),
                str(b["url"]),
                normalisiere_bildfolge(b.get("bildfolge"), b.get("bildfolge_fehlt")),
                str(b.get("kennung") or ""),
                _lies_ausschnitt(b),
            )
            for b in daten["belege"]
        ]
        ausfall = daten.get("ausfall")
        erstellt = date.fromisoformat(daten["erstellt"])
        hinweise = tuple(str(h) for h in daten.get("hinweise") or ())
        return Manifest(belege, str(ausfall) if ausfall else None, erstellt, hinweise)
    except (OSError, ValueError, KeyError, TypeError) as fehler:
        raise BelegManifestFehler(f"{pfad}: {fehler}") from fehler


def lies(pfad: Path) -> list[Beleg]:
    """Nur die Bilder (``lies_manifest``)."""
    return lies_manifest(pfad).belege
