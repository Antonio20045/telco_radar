"""Belegbilder des Klick-Tageslaufs in GitHub-Releases legen (Job ``belege`` von
``klick.yml``).

AUFRUF
------
    PYTHONPATH=src python scripts/belege_veroeffentlichen.py --quelle klick-artefakte
        [--root .] [--job-frist-sekunden 2100] [--job-start EPOCHE] [--heute JJJJ-MM-TT]

``--quelle`` enthält je Anbieter die Ergebnisdatei und die WebP-Bilder (``belegbild``),
in beliebig tiefen Unterordnern. JEDER gemessene Preis mit ``beleg_id`` bekommt sein
Bild, aber nicht als eigener Upload: ``beleg_bogen`` legt die Preisbilder eines (Gerät,
Anbieter, Tag) mit ihrer Beschriftung (Tarif, Raten) untereinander in einen Bogen
``<geraet_id>__<anbieter_id>__<JJJJ-MM-TT>__bogen__<Maße><Kennungen>.webp``
(``beleg_regeln.bogen_dateiname``; Gerät aus dem Katalog, Anbieter als ASCII-Schlüssel).
Der Name sagt, welcher Streifen zu welcher ``beleg_id`` gehört; die Seite zeigt jeder
Zeile genau ihren Streifen (``report.geraete_zeilenbelege``). Grund: ein Upload je Preis
(1659 am 22.11.2026) sprengte das Ratenlimit des Tokens (rund 1000 Aufrufe je Stunde und
Repo, geteilt mit allen Workflows). Je (Gerät, Anbieter) wählt ``beleg_schluessel`` den
Preis mit den niedrigsten Gesamtkosten als besten: nur er kann eine große Änderung sein;
trägt sein Bogen die Kennzeichnung, liegt er auch im Monats-Release. Die Folgebilder
jeder Position (``<beleg_id>_<schritt>.webp`` im Artefakt, ``belegbild.folgename``:
Produktseite, Tarifauswahl, bei Knopf-Anbietern die Knopfreihen) liegen als Streifen in
einem Ansichtsbogen ``…__bogen-ansicht__…`` je Paar (``sammle_ansichten``, keine
Einzelbilder; ein Raster in so wenigen Spalten wie nötig, Bilder höchstens 800 px breit,
``beleg_bogen``): gleiche Bilder (die Produktseite einer Startseite) nur einmal, benannt
nach ihrem Inhalt; welche Position welchen Streifen nutzt, steht im Klick-Ergebnis
(``bildfolge[i].ansicht``, ``beleg_zuordnung``). Sie laden nach allen Preisbögen hoch
(``Bild.nachrang``, zuerst die Paare mit den wenigsten Bögen), ein Abbruch am Ratenlimit
kostet nie einen Preisbogen, und was fehlt, nennt das Manifest als „Bild nicht
veröffentlicht“. Nur ohne brauchbare ``beleg_id`` bleibt es beim Namen ohne Kennung
(``beleg_regeln.dateiname``), und nur für den besten Preis: ein Einzelbild ohne Folge.
``beleg_ablage.veroeffentliche`` lädt in Releases ``belege-JJJJ-MM-TT`` (Pakete, schon
Vorhandenes bleibt liegen, Reserve gegen das Ratenlimit). Dieser Job löscht nichts;
Bilder einer früheren Messung bleiben liegen, bis ihre Aufbewahrung abläuft
(``scripts/belege_manifest.py``). Es gibt keine Indexdatei und keinen Commit: die Seite
liest die Anhänge der Releases. Das Token liegt nur in ``GH_TOKEN``.

Exit-Code 0: alles getan oder nichts zu tun (auch ohne Artefakt); 1: ein Teil ist
gescheitert; 2: Eingabe oder Konfiguration falsch.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

from telco_radar.analyze.beleg_schluessel import Messung, ist_besser, ordne_zu
from telco_radar.beleg_ablage import (
    ZEIT_JE_AUFRUF_S,
    Bild,
    Gh,
    Releases,
    veroeffentliche,
)
from telco_radar.beleg_ansichten import ANSICHT
from telco_radar.beleg_bildfolge import PREIS
from telco_radar.beleg_bogen import Kachel, baue_boegen, beschriftung
from telco_radar.beleg_folgen import Folgeninfo, lies_folgen
from telco_radar.beleg_regeln import (
    KENNUNG_ANSICHT,
    KENNUNG_LAENGE,
    anbieter_schluessel,
    dateiname,
    folge_dateiname,
    ist_grosse_aenderung,
    kennung_von,
    zerlege_dateiname,
)
from telco_radar.collect.geraete.belegbild import folgename, zwischenname
from telco_radar.collect.geraete.klickbildfolge import GEWAEHLT
from telco_radar.collect.geraete.klickrohsatz import ausbeute
from telco_radar.geraete_config import lade_katalog
from telco_radar.klick_vertrag import lies_ergebnisse
from telco_radar.report.geraete_tco_karten import geraet_aus_sku, modell_schluessel

FEHLER_TEIL = 1
FEHLER_EINGABE = 2
TCO_DATEI = Path("data") / "state" / "geraete_tco.json"
JOB_MINUTEN = 40
"""``timeout-minutes`` des Jobs ``belege`` in ``klick.yml`` (ein Test prüft es)."""
PUFFER_S = 300
"""Reserve nach dem letzten Aufruf: Skriptende, Aufräumen des Läufers."""
JOB_ENDE_S = JOB_MINUTEN * 60 - PUFFER_S
"""Bis hierhin soll alles fertig sein (Standard von ``--job-frist-sekunden``)."""
JOB_FRIST_S = JOB_ENDE_S - ZEIT_JE_AUFRUF_S
"""Bis hierhin darf ein neues Paket beginnen. Ein Aufruf, der kurz davor beginnt, darf
``ZEIT_JE_AUFRUF_S`` laufen; danach bleibt ``PUFFER_S`` bis zum Zeitlimit des Jobs."""


def wirksame_frist(uebergeben_s: float) -> float:
    """Bis wann (Sekunden seit Jobstart) ein neues Paket beginnen darf.

    ``--job-frist-sekunden`` ist das Ende, bis zu dem alles fertig sein soll: ein
    Aufruf, der kurz davor beginnt, darf noch ``ZEIT_JE_AUFRUF_S`` laufen, also zählt
    die Frist abzüglich dieser Zeit. Nie mehr als ``JOB_FRIST_S``: auch bei einem
    zu großen Argument bleibt der Puffer vor dem Job-Timeout (die Workflow-Datei muss
    dafür nicht stimmen). Nie unter 0."""
    return max(0.0, min(uebergeben_s - ZEIT_JE_AUFRUF_S, JOB_FRIST_S))


def sammle_bilder(
    ergebnisse: list[dict],
    quelle: Path,
    ziel: Path,
    bestand: list[dict],
    katalog,
    heute: date,
) -> tuple[list[Bild], list[str]]:
    """Bilder zu allen gemessenen Preisen mit endgültigem Namen in ``ziel`` (und Log).

    Ein Anbieter läuft in mehreren Matrix-Jobs (telekom, telekom-2 …): dieselbe
    ``beleg_id`` kann in zwei Ergebnissen stehen und geht einmal hoch (sonst scheitert
    ``gh --clobber`` mit HTTP 404). Je Paar (Gerät, Anbieter, Tag) zählt der niedrigste
    Preis über alle Ergebnisse als bester: er trägt die Folgebilder und die
    Kennzeichnung „groß“; alle Preisbilder des Paares liegen in seinen Bögen.
    """
    dateien = {p.name: p for p in sorted(quelle.rglob("*.webp"))}
    folgen = lies_folgen(ergebnisse)
    kandidaten: dict[str, tuple[Messung, Path, str]] = {}
    zeilen: list[str] = []
    for daten in ergebnisse:
        rohsaetze = ausbeute(daten, katalog).rohsaetze
        zuordnung = ordne_zu(
            rohsaetze, bestand, lambda sku: geraet_aus_sku(sku, katalog)
        )
        ohne_datei = unbrauchbar = 0
        tag = tag_des_ergebnisses(daten, heute, zeilen)
        for messung in [*zuordnung.messungen, *zuordnung.weitere]:
            roh = dateien.get(zwischenname(messung.beleg_id))
            if roh is None:
                ohne_datei += 1
                continue
            try:
                name = dateiname(
                    modell_schluessel(messung.device_id, messung.speicher_gb),
                    anbieter_schluessel(messung.anbieter),
                    tag,
                )
            except ValueError as fehler:
                unbrauchbar += 1
                zeilen.append(f"{daten.get('anbieter')}: kein Dateiname: {fehler}")
                continue
            kandidaten.setdefault(messung.beleg_id, (messung, roh, name))
        zeilen.append(
            f"{daten.get('anbieter')}: {len(zuordnung.messungen)} Paare, "
            f"{len(zuordnung.weitere)} weitere Preise, {ohne_datei} ohne Bild, "
            f"{unbrauchbar} ohne Dateiname, "
            f"{sum(zuordnung.uebersprungen.values())} übersprungen"
        )
    beste: dict[str, Messung] = {}
    je_paar: dict[str, list[tuple[Messung, Path]]] = {}
    for messung, roh, name in kandidaten.values():
        alt = beste.get(name)
        if alt is None or ist_besser(messung, alt):
            beste[name] = messung
        je_paar.setdefault(name, []).append((messung, roh))
    bilder: list[Bild] = []
    streifen = ohne_kennung = 0
    boegen_zahl = ansichten_zahl = 0
    for name, eintraege in sorted(je_paar.items()):
        zerlegt = zerlege_dateiname(name)
        if zerlegt is None:
            continue
        bester = beste[name]
        gross = ist_grosse_aenderung(bester.vorher_24, bester.gesamt_24)
        kacheln = [
            Kachel(m.beleg_id, roh, beschriftung(m.tarif, m.raten))
            for m, roh in eintraege
        ]
        boegen, protokoll = baue_paar(zerlegt, kacheln, bester.beleg_id, gross, ziel)
        zeilen += [f"{name}: {z}" for z in protokoll]
        ohne_kennung += len(eintraege) - sum(len(b.beleg_ids) for b in boegen)
        streifen += sum(len(b.beleg_ids) for b in boegen)
        boegen_zahl += len(boegen)
        for bogen in boegen:
            bilder.append(
                Bild(bogen.datei, gross and bester.beleg_id in bogen.beleg_ids)
            )
        im_bogen = any(bester.beleg_id in b.beleg_ids for b in boegen)
        if not im_bogen and not _hat_kennung(bester.beleg_id):
            endname = einzelbild_name(bester, name, zeilen)
            roh = next(r for m, r in eintraege if m.beleg_id == bester.beleg_id)
            shutil.copyfile(roh, ziel / endname)
            bilder.append(Bild(ziel / endname, gross))
        ansichten, protokoll = sammle_ansichten(
            zerlegt,
            eintraege,
            dateien,
            bester.beleg_id if gross else None,
            ziel,
            folgen,
        )
        zeilen += [f"{name}: {z}" for z in protokoll]
        bilder += ansichten
        ansichten_zahl += len(ansichten)
    zeilen.append(
        f"{streifen} Preisbilder in {boegen_zahl} Bögen ({len(beste)} Paare, "
        f"{ohne_kennung} Preise ohne Streifen) und {ansichten_zahl} "
        "Ansichts-Bögen nach Zusammenführen der Ergebnisse"
    )
    return bilder, zeilen


def _hat_kennung(beleg_id: str) -> bool:
    """Trägt die ``beleg_id`` eine Kennung für den Dateinamen (``kennung_von``)?"""
    try:
        kennung_von(beleg_id)
    except ValueError:
        return False
    return True


def sammle_ansichten(
    zerlegt,
    eintraege: list[tuple[Messung, Path]],
    dateien: dict[str, Path],
    gross_beleg: str | None,
    ziel: Path,
    folgen: Mapping[str, Folgeninfo],
) -> tuple[list[Bild], list[str]]:
    """Der Ansichts-Bogen eines Paares: jede Ansicht der Schritte vor dem Preis einmal.

    Gleiche Bilder (Produktseite einer Startseite, gleiche Kachel) haben dieselbe
    Kennung im Klick-Ergebnis (``Folgeninfo.ansichten``, Inhalt des Bilds) und liegen
    nur einmal als Streifen im Bogen ``…__bogen-ansicht__…`` (``beleg_ansichten``);
    welche Position welchen Streifen nutzt, sagt das Ergebnis. Die Datei im Artefakt
    ist ``belegbild.folgename`` einer nutzenden Position. Ein Streifen, den mehrere
    Positionen nutzen, trägt den Text des Schritts, sonst Tarif und Raten seiner
    Position. Die Streifen der Position einer großen Änderung (``gross_beleg``) liegen
    in eigenen Bögen im Monats-Release. Eine Position ohne Ergebnis oder ein Schritt
    ohne Datei hat keinen Streifen: die Seite nennt ihn als Lücke. Alle Bögen sind
    ``nachrang`` (erst nach allen Preisbögen) mit der Zahl der Bögen des Paares: reicht
    das Limit nicht, gehen zuerst die Paare hoch, die am wenigsten kosten."""
    streifen: dict[str, dict] = {}
    for m, _ in eintraege:
        info = folgen.get(m.beleg_id[:KENNUNG_LAENGE])
        for schritt in GEWAEHLT if info else ():
            datei = dateien.get(folgename(m.beleg_id, schritt))
            kennung = info.ansichten.get(schritt)
            if datei is None or not kennung:
                continue
            eins = streifen.setdefault(
                kennung, {"datei": datei, "nutzer": 0, "gross": False, "text": ""}
            )
            eins["nutzer"] += 1
            eins["gross"] |= m.beleg_id == gross_beleg
            eins["text"] = info.texte.get(schritt) or beschriftung(m.tarif, m.raten)
            if eins["nutzer"] == 1:
                eins["eigen"] = beschriftung(m.tarif, m.raten)
    bilder: list[Bild] = []
    protokoll: list[str] = []
    anfaenge = Counter(k[:KENNUNG_ANSICHT] for k in streifen)
    for kennung in sorted(k for k in streifen if anfaenge[k[:KENNUNG_ANSICHT]] > 1):
        protokoll.append(
            f"{kennung}: gleicher Anfang wie eine andere Ansicht, kein Streifen"
        )
        del streifen[kennung]
    for gross in (True, False):
        kacheln = [
            Kachel(k, e["datei"], e["text"] if e["nutzer"] > 1 else e["eigen"])
            for k, e in sorted(streifen.items())
            if e["gross"] == gross
        ]
        if kacheln:
            neu, log = baue_boegen(
                zerlegt.geraet_id,
                zerlegt.anbieter_id,
                zerlegt.datum,
                kacheln,
                ziel,
                ANSICHT,
            )
            bilder += [Bild(b.datei, gross) for b in neu]
            protokoll += log
    return [replace(b, nachrang=len(bilder)) for b in bilder], protokoll


def baue_paar(zerlegt, kacheln: list[Kachel], bester: str, gross: bool, ziel: Path):
    """Die Bögen eines Paares und das Protokoll. Der Streifen mit einer großen
    Änderung bekommt einen eigenen Bogen (nur er geht ins Monats-Release, 90 Tage);
    die übrigen Streifen des Paares bleiben im Tages-Release."""
    eigener = [k for k in kacheln if gross and k.beleg_id == bester]
    boegen: list = []
    protokoll: list[str] = []
    for gruppe in (eigener, [k for k in kacheln if k not in eigener]):
        neu, log = baue_boegen(
            zerlegt.geraet_id, zerlegt.anbieter_id, zerlegt.datum, gruppe, ziel
        )
        boegen += neu
        protokoll += log
    return boegen, protokoll


def tag_des_ergebnisses(daten: dict, heute: date, zeilen: list[str]) -> date:
    """Der Messtag des Klick-Ergebnisses (``datum``): nach ihm heißen Bögen und Bilder,
    nicht nach der Uhr des Jobs (ein Lauf nach Mitternacht legte sie sonst unter den
    falschen Tag). Fehlt er oder ist er unlesbar, gilt ``heute`` und das Protokoll
    sagt es."""
    roh = str(daten.get("datum") or "")[:10]
    try:
        return date.fromisoformat(roh)
    except ValueError:
        zeilen.append(
            f"{daten.get('anbieter')}: kein Messtag im Ergebnis ({roh!r}), Tag {heute}"
        )
        return heute


def einzelbild_name(messung: Messung, name: str, zeilen: list[str]) -> str:
    """Der veröffentlichte Name des Einzelbilds: der Preisschritt mit der Kennung der
    Position (``…__preis__<kennung>.webp``), damit es zu seiner Folge gehört und zu
    keiner anderen. Ohne brauchbare ``beleg_id`` bleibt es beim Namen ohne Kennung (ein
    Einzelbild ohne Folge, nichts geht verloren)."""
    zerlegt = zerlege_dateiname(name)
    if zerlegt is None:
        return name
    try:
        return folge_dateiname(
            zerlegt.geraet_id,
            zerlegt.anbieter_id,
            zerlegt.datum,
            PREIS,
            messung.beleg_id,
        )
    except ValueError as fehler:
        zeilen.append(f"{name}: ohne Kennung veröffentlicht: {fehler}")
        return name


def main(argumente: list[str] | None = None, gh: Releases | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", type=Path)
    parser.add_argument("--quelle", required=True, type=Path)
    parser.add_argument("--job-frist-sekunden", type=float, default=JOB_ENDE_S)
    parser.add_argument("--job-start", type=float)
    parser.add_argument("--heute", type=date.fromisoformat)
    args = parser.parse_args(argumente)
    beginn = time.time()
    heute = args.heute or datetime.now(UTC).date()
    verstrichen = max(
        0.0, beginn - (args.job_start if args.job_start is not None else beginn)
    )
    ende = time.monotonic() + max(
        0.0, wirksame_frist(args.job_frist_sekunden) - verstrichen
    )
    try:
        bestand = json.loads((args.root / TCO_DATEI).read_text(encoding="utf-8"))[
            "buendel"
        ]
        katalog = lade_katalog(args.root)
    except (OSError, ValueError, KeyError) as fehler:
        print(f"Belege: Eingabe unlesbar: {fehler}", file=sys.stderr)
        return FEHLER_EINGABE
    if not args.quelle.is_dir():
        print(f"Belege: kein Ordner {args.quelle}, nichts hochzuladen")
        return 0
    ergebnisse, unlesbar = lies_ergebnisse(args.quelle)
    with tempfile.TemporaryDirectory() as ordner:
        bilder, zeilen = sammle_bilder(
            ergebnisse, args.quelle, Path(ordner), bestand, katalog, heute
        )
        for zeile in [*zeilen, *(f"unlesbar: {z}" for z in unlesbar)]:
            print(f"Belege {zeile}")
        releases = gh or Gh()
        bilanz = veroeffentliche(
            bilder, heute, releases, frist_ende=ende, nur_fehlende=True
        )
    for zeile in bilanz.zeilen()[:1] + bilanz.hinweise():
        print(zeile)
    for zeile in bilanz.fehler:
        print(f"Belege: {zeile}", file=sys.stderr)
    offen = bilanz.fehler or bilanz.ausgelassen or bilanz.ratenlimit
    return FEHLER_TEIL if offen else 0


if __name__ == "__main__":
    sys.exit(main())
