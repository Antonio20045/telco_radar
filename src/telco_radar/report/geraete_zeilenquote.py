"""Die Quote der Preiszeilen mit Screenshot: je Anbieter, zusammen und mit Gründen.

Aus ``geraete_zeilenbelege`` ausgelagert (Zeilengrenze der Wächter). Die Zahl auf der
Seite kommt nur von hier (Clean Code 1).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .geraete_zeilenbelege import BelegeFuer, belastbare_zeilen, belege_der

GRUND_TEIL = "Screenshot zeigt nur einen Teil der Auswahl"
"""Ein Beleg, der nicht Gerät, Speicher, Tarif, Raten und Preis zeigt: er bleibt
sichtbar, zählt aber nicht als vollständig (Antonio, 23.11.2026: der Beleg muss die
tatsächlich ausgewählte Kombination zeigen)."""


def _zahl(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def quote(
    fuer: BelegeFuer,
    modelle: list[dict],
    bestand_ok: bool = True,
    grund_fuer: Callable[[dict], str] | None = None,
    gegenprobe_ok: bool = True,
) -> dict:
    """Preiszeilen mit vollständigem Screenshot, je Anbieter und zusammen, dazu die
    Zeilen mit Teilbeleg und die Gründe der übrigen.

    EINE Definition für jede Quelle: gezählt wird eine Zeile, deren Beleg Gerät,
    Speicher, Tarif, Raten und Preis zeigt (``vollstaendig``: Gegenprobe
    ``bild_ganz``, Klick-Beleg mit allen Schritten der Bildfolge). Ein Beleg, der nur
    einen Teil zeigt (``GRUND_TEIL``), bleibt an der Zeile sichtbar, zählt aber als
    ``teil``. ``satz`` ist der fertige Text der Seite mit der Aufschlüsselung je
    Anbieter (harte Regel 11: ein gleicher Wert bei allen Anbietern ist zuerst eine
    Erfassungslücke, die ohne die Aufschlüsselung verschwände); ohne Zeile oder bei
    unlesbarem Bestand bleibt er leer (der Ausfall nennt es). ``grund_fuer`` nennt je
    Zeile ganz ohne Beleg den Grund in Alltagsworten; ``gruende`` zählt alle Gründe je
    Anbieter und zusammen. Ist die Gegenprobe unlesbar (``gegenprobe_ok`` falsch), sagt
    der Satz es, statt ihr Fehlen als „Screenshot fehlt“ auszugeben.
    """
    zahlen: dict[str, list[int]] = {}
    ohne: dict[str, dict[str, int]] = {}
    for modell in modelle:
        for karte in belastbare_zeilen(modell):
            name = karte.get("anbieter") or ""
            zaehler = zahlen.setdefault(name, [0, 0, 0])
            zaehler[2] += 1
            belege = belege_der(fuer(karte))
            if any(b.get("vollstaendig", True) for b in belege):
                zaehler[0] += 1
                continue
            grund = GRUND_TEIL if belege else (grund_fuer(karte) if grund_fuer else "")
            if belege:
                zaehler[1] += 1
            if grund:
                gruende = ohne.setdefault(name, {})
                gruende[grund] = gruende.get(grund, 0) + 1
    liste: list[dict[str, Any]] = [
        {
            "anbieter": name,
            "mit": z[0],
            "teil": z[1],
            "gesamt": z[2],
            "ohne": _gruende_text(ohne.get(name, {})),
        }
        for name, z in sorted(zahlen.items(), key=lambda e: e[0].casefold())
    ]
    mit = sum(e["mit"] for e in liste)
    teil = sum(e["teil"] for e in liste)
    gesamt = sum(e["gesamt"] for e in liste)
    alle: dict[str, int] = {}
    for gruende in ohne.values():
        for grund, n in gruende.items():
            alle[grund] = alle.get(grund, 0) + n
    satz = ""
    if gesamt and bestand_ok:
        teile = " · ".join(
            f"{e['anbieter']} {_zahl(e['mit'])} von {_zahl(e['gesamt'])}" for e in liste
        )
        satz = (
            "Preiszeilen mit vollständigem Screenshot (Gerät, Speicher, Tarif, Raten "
            f"und Preis im Bild): {teile}; zusammen {_zahl(mit)} von {_zahl(gesamt)}."
        )
        if teil:
            nur = " · ".join(
                f"{e['anbieter']} {_zahl(e['teil'])}" for e in liste if e["teil"]
            )
            satz += (
                f" Teilbeleg, der Screenshot zeigt nur einen Teil der Auswahl: {nur}; "
                f"zusammen {_zahl(teil)}."
            )
        if not gegenprobe_ok:
            satz += " Die Gegenprobe ist derzeit nicht lesbar."
    return {
        "mit": mit,
        "teil": teil,
        "gesamt": gesamt,
        "je_anbieter": liste,
        "satz": satz,
        "ohne": _gruende_text(alle),
        "gruende": (
            [e for e in liste if e["ohne"]] + [_zusammen(alle)] if satz and ohne else []
        ),
    }


def _gruende_text(zaehlung: dict[str, int]) -> str:
    """„464 Screenshot des Tages fehlt · 36 Bild zeigt andere Kombination“, größte
    Gruppe zuerst."""
    return " · ".join(
        f"{_zahl(n)} {grund}"
        for grund, n in sorted(zaehlung.items(), key=lambda e: (-e[1], e[0]))
    )


def _zusammen(alle: dict[str, int]) -> dict[str, Any]:
    return {"anbieter": "zusammen", "ohne": _gruende_text(alle)}
