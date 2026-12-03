"""Welche Position welchen Ansichts-Streifen nutzt, gesichert je Tag.

Die Zuordnung (Kennung der Position -> Schritt -> Kennung des Streifens) steht im
Klick-Ergebnis (``bildfolge[i].ansicht``, ``beleg_folgen``); das Ergebnis im Repo
(``data/state/klick``) trägt nur den jüngsten Lauf. Das Manifest liest aber die Releases
der letzten Tage und archiviert jeden Tag, sobald er älter ist (``beleg_archiv``): ohne
die Zuordnung von gestern verlöre es die Ansichten von gestern. Darum schreibt der
Manifest-Lauf die Zuordnung jedes Klick-Ergebnisses einmal je Tag nach
``<ordner>/<JJJJ-MM-TT>.json`` (``geraete.yml`` committet den Ordner mit dem Archiv);
ein zweiter Lauf am selben Tag ergänzt die Datei, überschreibt nie eine andere Position.
Eine unlesbare Datei steht als Fehler im Ergebnis, nie als „leer“. Kein Netz.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .beleg_folgen import Folgeninfo, lies_folgen

ORDNER = Path("data") / "state" / "geraete_lauf" / "belege" / "ansichten"
Zuordnung = dict[str, dict[str, str]]


def zuordnung_je_tag(ergebnisse: Iterable[Mapping[str, Any]]) -> dict[str, Zuordnung]:
    """Tag des Ergebnisses -> Kennung der Position -> Schritt -> Streifen."""
    je_tag: dict[str, Zuordnung] = {}
    for daten in ergebnisse:
        tag = str(daten.get("datum") or "")[:10]
        gefunden = {
            kennung: dict(info.ansichten)
            for kennung, info in lies_folgen([daten]).items()
            if info.ansichten
        }
        if tag and gefunden:
            je_tag.setdefault(tag, {}).update(gefunden)
    return je_tag


def schreibe_tage(ordner: Path, je_tag: Mapping[str, Zuordnung]) -> list[str]:
    """Ergänzt die Datei jedes Tages; gibt die Tage zurück, deren Datei sich änderte."""
    geaendert: list[str] = []
    for tag, neu in sorted(je_tag.items()):
        datei = ordner / f"{tag}.json"
        alt = _lies(datei) if datei.is_file() else {}
        voll = {**alt, **neu}
        if voll != alt:
            ordner.mkdir(parents=True, exist_ok=True)
            text = json.dumps(voll, sort_keys=True, separators=(",", ":"))
            datei.write_text(text + "\n", encoding="utf-8")
            geaendert.append(tag)
    return geaendert


def lies_tage(ordner: Path) -> tuple[Zuordnung, list[str]]:
    """Alle gesicherten Zuordnungen und die Dateien, die sich nicht lesen ließen."""
    voll: Zuordnung = {}
    fehler: list[str] = []
    for datei in sorted(ordner.glob("*.json")) if ordner.is_dir() else []:
        try:
            voll.update(_lies(datei))
        except ValueError as grund:
            fehler.append(f"{datei.name}: {grund}")
    return voll, fehler


def ergaenze(
    folgen: Mapping[str, Folgeninfo], gesichert: Zuordnung
) -> dict[str, Folgeninfo]:
    """``folgen`` mit den gesicherten Streifen der Positionen, die das jüngste
    Ergebnis nicht mehr kennt (das Ergebnis geht vor)."""
    voll = dict(folgen)
    for kennung, ansichten in gesichert.items():
        info = voll.get(kennung)
        if info is None:
            voll[kennung] = Folgeninfo(ansichten=ansichten)
        elif not info.ansichten:
            voll[kennung] = Folgeninfo(info.texte, info.fehlt, ansichten)
    return voll


def _lies(datei: Path) -> Zuordnung:
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
        return {
            str(k): {str(s): str(i) for s, i in v.items()} for k, v in daten.items()
        }
    except (OSError, ValueError, AttributeError) as fehler:
        raise ValueError(f"nicht lesbar: {fehler}") from fehler
