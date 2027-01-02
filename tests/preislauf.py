"""Ein Shop-Leser des täglichen Preislaufs gegen einen nachgebauten Shop.

Nur diese Datei kennt Ort und Aufbau der Leser. Die Tests geben gespeicherte
Shopantworten hinein und bekommen die Tabellenzeilen heraus.
"""

from __future__ import annotations

import csv
import gzip
import importlib.util
import json
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from tarifleiter_testbestand import _satz, leiter_saetze

WURZEL = Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"
ANTWORTEN = Path(__file__).parent / "fixtures" / "geraete"
HEUTE = "2027-01-02"
NACHTS = datetime(2027, 1, 2, 3, 0, tzinfo=UTC)
"""Im erlaubten Besuchsfenster aller Shops."""


class Antwort(tuple):
    """Status und Text; `schutz` heißt: der Shop hat den Abruf abgewehrt."""

    schutz = False

    def __new__(cls, status: int, text: str, schutz: bool = False):
        antwort = super().__new__(cls, (status, text))
        antwort.schutz = schutz
        return antwort


@dataclass
class Ergebnis:
    zeilen: list[dict]
    bericht: dict
    abrufe: list[str]
    gewartet: float
    """Sekunden Pause zwischen den Abrufen."""

    def gruende(self) -> str:
        """Alle Gründe, aus denen etwas fehlt, als ein Text."""
        return json.dumps(self.bericht, ensure_ascii=False)


def antwort(name: str) -> str:
    """Eine gespeicherte Shopantwort."""
    pfad = ANTWORTEN / name
    if name.endswith(".gz"):
        return gzip.decompress(pfad.read_bytes()).decode("utf-8")
    return pfad.read_text(encoding="utf-8")


# Was der Preislauf je Anbieter nacheinander ausführt (`LESER` in preise_holen.py).
SCHRITTE = {
    "vodafone": ("vodafone_lauf",),
    "o2": ("o2_lauf", "o2_nachmessen"),
    "congstar": ("congstar_lauf", "congstar_einmalzahlung"),
    "tarifwelt": ("tarifwelt_lauf",),
}


def lies_shop(anbieter, shop, tmp_path, monkeypatch, leiter=()) -> Ergebnis:
    """Liest den nachgebauten Shop wie im Preislauf, von der Liste bis zur Summe.

    `shop(url)` gibt Text, `Antwort` oder `None` (Seite nicht gefunden).
    `leiter` ergänzt die Tarifstufen von Vodafone um (Name, GB).
    """
    abrufe: list[str] = []
    pausen: list[float] = []

    def hole(url, user_agent="TelcoRadar", **_):
        assert user_agent.startswith("TelcoRadar"), "gibt sich als jemand anderes aus"
        if url.endswith("/robots.txt"):
            return Antwort(200, "User-agent: *\nDisallow:\n")
        abrufe.append(url)
        inhalt = shop(url)
        if inhalt is None:
            return Antwort(404, "")
        return inhalt if isinstance(inhalt, Antwort) else Antwort(200, inhalt)

    wurzel = tmp_path / "repo"
    (wurzel / "data" / "state").mkdir(parents=True)
    (wurzel / "config").symlink_to(WURZEL / "config")
    tarife = leiter_saetze(HEUTE) + [_satz(n, gb, 79.93, HEUTE) for n, gb in leiter]
    (wurzel / "data" / "state" / "tarife.jsonl").write_text(
        "\n".join(map(json.dumps, tarife)), encoding="utf-8"
    )
    monkeypatch.setattr(time, "sleep", pausen.append)
    monkeypatch.setattr(sys, "argv", ["preislauf", anbieter])
    for skript in (*SCHRITTE[anbieter], "neu_berechnen"):
        schritt = _lade(skript)
        for feld, wert in {
            "ROOT": wurzel,
            "AUSGABE": tmp_path,
            "TEILE": tmp_path,
            "FORTSCHRITT": tmp_path / "o2_nachmessung.jsonl",
            "BERICHT": tmp_path / "o2.json",
            "HEUTE": HEUTE,
            "uhr": lambda: NACHTS,
            "hole_fabrik": lambda _: hole,
        }.items():
            if hasattr(schritt, feld):
                monkeypatch.setattr(schritt, feld, wert)
        assert schritt.main() == 0, skript
    with (tmp_path / f"{anbieter}.csv").open(newline="", encoding="utf-8") as datei:
        zeilen = list(csv.DictReader(datei))
    bericht = json.loads((tmp_path / f"{anbieter}.json").read_text(encoding="utf-8"))
    return Ergebnis(zeilen, bericht, abrufe, sum(pausen))


def _lade(skript: str):
    if str(TEILE) not in sys.path:
        sys.path.insert(0, str(TEILE))
    spec = importlib.util.spec_from_file_location(skript, TEILE / f"{skript}.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def kurz(zeile: dict, *felder: str) -> tuple:
    """Felder einer Zeile; Beträge als Zahl, eine Lücke als None."""
    return tuple(_wert(zeile[f]) for f in felder)


def _wert(text: str):
    try:
        return float(text)
    except ValueError:
        return text or None
