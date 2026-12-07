"""Frage A der einen Gerätemethode und das Klicken einer Kombination.

Eine Wahl kann über mehrere Seiten verteilt sein (Vodafone, otelo: Speicher und
Zahlweise auf der Geräteseite, der Tarif auf einer eigenen Tarifseite). Führt
ein Klick auf eine andere Seite derselben Domain, ist das eine neue Stufe: Frage A
geht dort weiter, jede Option merkt ihre Stufe. Abgebrochen wird nur auf einer
fremden Domain oder in Warenkorb und Kasse.

Geklickt wird nach Stufe, dann Achse (Speicher → Tarif → Zahlweise): ein
Speicherklick setzt auf vielen Seiten Tarif und Zahlweise zurück. Ein
Seitenwechsel wird je Kombination nur einmal geklickt.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

from telco_radar.collect.eine_methode import Browser, KiAusfall, liste
from telco_radar.collect.eine_methode_schritte import SCHRITTE, waehle

ACHSEN = ("speicher", "tarif", "zahlweise")
KASSE = re.compile(r"warenkorb|checkout|kasse|cart|basket", re.I)
_ZAHL = re.compile(r"\d+(?:[.,]\d+)*")

FRAGE_A = (
    "Elemente einer Smartphone-Produktseite (Nummer: Text). Antworte "
    '{"speicher": [Nummern], "tarif": [Nummern], "zahlweise": [Nummern], '
    '"einmalkauf": Nummer|null, "erst_klicken": Nummer|null}. Nur Elemente, die '
    "eine Wahl sind; zahlweise = Einmalkauf oder Ratenpläne; einmalkauf = das "
    "Element aus zahlweise, das den Kauf in einer Zahlung wählt; tarif = einzelne "
    "Tarife, keine Reiter oder Filter, die nur die angezeigte Liste umschalten "
    "(etwa Tarifgruppen); Kundenart (Neu- oder Bestandskunde) ist keine Wahl. Ist "
    "eine Wahl erst nach einem Klick sichtbar (etwa „Tarif ändern“ oder „Weiter "
    "zur Tarifauswahl“), nenne dieses Element in erst_klicken."
)


def _domain(adresse: str) -> str:
    return ".".join(urlsplit(adresse).netloc.split(".")[-2:])


def seitenwechsel(vorher: str, nachher: str) -> str | None:
    """None, wenn der Klick auf derselben Seite blieb; sonst ``weiter`` (neue
    Stufe) oder ``ende`` (fremde Domain, Warenkorb, Kasse)."""
    if urlsplit(vorher).path == urlsplit(nachher).path:
        return None
    if _domain(vorher) != _domain(nachher) or KASSE.search(urlsplit(nachher).path):
        return "ende"
    return "weiter"


def nummer(wert: object, anzahl: int) -> int | None:
    """Eine Elementnummer aus der Antwort: Zahl oder Ziffern als Text („31“),
    sonst None. Nummern außerhalb der Liste sind None."""
    if isinstance(wert, bool):
        return None
    if isinstance(wert, int):
        n = wert
    elif isinstance(wert, str) and wert.strip().isdigit():
        n = int(wert.strip())
    else:
        return None
    return n if 0 <= n < anzahl else None


def _optionen(
    antwort: dict, a: str, elemente: list[dict], weg: list, stufe: int
) -> list[dict]:
    einmal = nummer(antwort.get("einmalkauf"), len(elemente))
    optionen: dict[str, dict] = {}
    roh = antwort.get(a) or []
    if not isinstance(roh, list):
        print(f"    Frage A: {a} ist keine Liste ({str(roh)[:60]}), verworfen")
        roh = []
    for wert in roh:
        n = nummer(wert, len(elemente))
        if n is None:
            print(f"    Frage A: {a} enthält {str(wert)[:40]!r}, keine Elementnummer")
            continue
        optionen.setdefault(
            elemente[n]["text"],
            {
                "weg": [*weg, elemente[n]],
                "text": elemente[n]["text"],
                "achse": a,
                "stufe": stufe,
                "einmal": a == "zahlweise" and n == einmal,
            },
        )
    return list(optionen.values())


def _frage_a(ki: Any, elemente: list[dict], wo: str) -> dict:
    """Frage A für eine Elementliste; protokolliert Fenster, Elementzahl und die
    Antwort. Eine Antwort, die kein Objekt ist, ist ein KI-Ausfall."""
    antwort = ki.frage(FRAGE_A, liste(elemente))
    if not isinstance(antwort, dict):
        print(
            f"    Frage A ({wo}, {len(elemente)} Elemente): kein Objekt: "
            f"{str(antwort)[:120]}"
        )
        raise KiAusfall(f"Frage A: Antwort ist kein Objekt ({type(antwort).__name__})")
    kurz = {a: len(antwort.get(a) or []) for a in ACHSEN}
    print(
        f"    Frage A ({wo}, {len(elemente)} Elemente): {kurz}, erst_klicken "
        f"{antwort.get('erst_klicken')}, einmalkauf {antwort.get('einmalkauf')}; "
        f"roh {json.dumps(antwort, ensure_ascii=False)[:300]}"
    )
    return antwort


def _ohne_wahl(antwort: dict, elemente: list[dict]) -> bool:
    """Wahr, wenn die Antwort weder eine Achse (zwei Optionen) noch einen
    Klick „erst_klicken“ nennt."""
    if nummer(antwort.get("erst_klicken"), len(elemente)) is not None:
        return False
    return not any(
        len({nummer(n, len(elemente)) for n in antwort.get(a) or []} - {None}) >= 2
        for a in ACHSEN
        if isinstance(antwort.get(a), list)
    )


def achsen(b: Browser, ki: Any) -> dict[str, list[dict]]:
    """Frage A: Wahlmöglichkeiten. Jede Option ist ein Weg aus Klicks, ihr Text,
    ihre Achse und Stufe. Nennt die KI ein Element, nach dessen Klick eine Wahl
    erst sichtbar wird, wird es geklickt und Frage A für das Neue gestellt
    (höchstens SCHRITTE mal); ein Seitenwechsel ist dabei eine neue Stufe.

    Ist ein Fenster offen (Dialog, Cookie-Rest, Seitenmenü) und nennt Frage A
    darin keine Wahl, wird sie einmal für die ganze Seite gestellt: Frage C liest
    immer die ganze Seite, Frage A sah sonst nur das Fenster (Befund Varianten)."""
    gefunden: dict[str, list[dict]] = {}
    weg: list[dict] = []
    stufe = 0
    for _ in range(SCHRITTE):
        wurzel = b.fenster()
        elemente = b.elemente(wurzel)
        antwort = _frage_a(ki, elemente, f"Fenster {wurzel}" if wurzel else "Seite")
        if wurzel and _ohne_wahl(antwort, elemente):
            elemente = b.elemente(None)
            antwort = _frage_a(ki, elemente, "ganze Seite statt Fenster")
        for a in ACHSEN:
            optionen = _optionen(antwort, a, elemente, weg, stufe)
            if len(optionen) >= 2 and a not in gefunden:
                gefunden[a] = optionen
        nr = nummer(antwort.get("erst_klicken"), len(elemente))
        if nr is None:
            break
        vorher = b.seite.url
        b.klicke(elemente[nr])
        wechsel = seitenwechsel(vorher, b.seite.url)
        if wechsel == "ende":
            print(f"  „{elemente[nr]['text'][:40]}“ führt aus dem Shop: Ende")
            break
        schritt = dict(elemente[nr])
        if wechsel:
            stufe += 1
            schritt["wechsel"] = True
            print(f"  „{elemente[nr]['text'][:40]}“ öffnet Stufe {stufe}")
        weg = [*weg, schritt]
    return gefunden


def reihenfolge(kombi: tuple) -> list[dict]:
    """Klickreihenfolge: nach Stufe, dann Speicher → Tarif → Zahlweise."""
    return sorted(kombi, key=lambda o: (o.get("stufe", 0), ACHSEN.index(o["achse"])))


def klicke_kombi(b: Browser, ki: Any, kombi: tuple) -> bool:
    """Klickt alle Optionen; Frage B führt durch offene Fenster. Ein Klick, der
    die Seite wechselt, wird nur einmal gemacht, auch wenn mehrere Optionen der
    Stufe ihn im Weg haben; ein Aufklapper derselben Seite jedes Mal."""
    erledigt: set[tuple[str, str]] = set()
    for option in reihenfolge(kombi):
        for schritt in option["weg"][:-1]:
            schluessel = (schritt["pfad"], schritt["text"])
            if schritt.get("wechsel") and schluessel in erledigt:
                continue
            if not b.klicke(schritt):
                return False
            erledigt.add(schluessel)
        if not (b.klicke(option["weg"][-1]) and waehle(b, ki, option["text"])):
            return False
    return True


def betraege(kasten: str) -> tuple[str, ...]:
    """Alle Zahlen eines Kostenkastens, zum Vergleich zweier Kästen."""
    return tuple(_ZAHL.findall(kasten))


class Einmalkauf:
    """Der Einmalkauf-Preis hängt oft nicht am Tarif (Vodafone Pixel 10a: zehn
    gleiche Kästen), manchmal doch (congstar: 463/427/391/355 €). Abgekürzt wird
    nur, wenn die ersten zwei gelesenen Einmalkauf-Kästen eines Geräts dieselben
    Zahlen tragen; dann gilt je Speicher ein gelesener Einmalkauf."""

    def __init__(self) -> None:
        self.proben: list[tuple[str, ...]] = []
        self.gelesen: set[str] = set()

    @staticmethod
    def _speicher(kombi: tuple) -> str | None:
        if not any(o.get("einmal") for o in kombi):
            return None
        return "|".join(o["text"] for o in kombi if o["achse"] == "speicher")

    def gleich(self) -> bool:
        """Wahr, wenn die ersten zwei Einmalkauf-Kästen dieselben Zahlen tragen."""
        if len(self.proben) < 2:
            return False
        return bool(self.proben[0]) and self.proben[0] == self.proben[1]

    def ueberspringen(self, kombi: tuple) -> bool:
        """Wahr für einen Einmalkauf, dessen Speicher schon gelesen ist."""
        speicher = self._speicher(kombi)
        return speicher is not None and self.gleich() and speicher in self.gelesen

    def merke(self, kombi: tuple, kasten: str) -> None:
        """Ein gelesener Kasten; leere Kästen zählen nicht."""
        speicher = self._speicher(kombi)
        if speicher is None or not kasten:
            return
        if len(self.proben) < 2:
            self.proben.append(betraege(kasten))
        self.gelesen.add(speicher)
