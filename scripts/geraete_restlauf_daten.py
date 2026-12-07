"""Daten des Restlaufs der Gerätemethode: Nachtlauf lesen, Gerätelisten
ergänzen (``config/geraete_restlauf.yaml``), Geräte als vollständig, belegt
oder zu wiederholen einordnen. Von Plan und Messung gemeinsam genutzt.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

import yaml

OHNE = frozenset({"1&1"})
KONFIG = Path("config/geraete_restlauf.yaml")


def slug(name: str) -> str:
    """Dateiname eines Anbieters, wie ihn geraete_methode.py bildet."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def geklickt(g: dict) -> int:
    """Durchgeklickte Kombinationen eines Geräts."""
    return sum(bool(k.get("geklickt")) for k in g.get("kombinationen") or [])


def belegte(g: dict | None) -> dict[tuple[str, ...], str]:
    """Belegte Kombinationen eines Geräts: gewählte Texte → Kostenkasten."""
    return {
        tuple(k.get("gewaehlt") or []): str((k.get("werte") or {}).get("kasten") or "")
        for k in (g or {}).get("kombinationen") or []
        if k.get("belegt")
    }


def vollstaendig(g: dict | None) -> bool:
    """Durchgeklickt: soll bekannt, kein Gerätefehler, geklickt plus schon belegt
    übersprungene erreichen soll."""
    if not g or g.get("fehler") or not g.get("soll"):
        return False
    return geklickt(g) + int(g.get("schon_belegt") or 0) >= g["soll"]


def wiederholen(g: dict | None) -> bool:
    """Gerät kommt in den Restlauf: fehlt, nicht vollständig, kein belegter Preis,
    keine Achsen (``{}``: so endete auch ein KI-Ausfall im Nachtlauf) oder Fehler."""
    return (
        not vollstaendig(g)
        or not belegte(g)
        or (g or {}).get("achsen") == {}
        or bool((g or {}).get("fehler"))
    )


def lies_json(pfad: Path) -> dict:
    return json.loads(pfad.read_text())


def geraete_je_url(wurzel: Path, muster: str) -> dict[str, dict[str, dict]]:
    """Je Anbieter je URL der weiteste Eintrag aus allen Teilen."""
    je: dict[str, dict[str, dict]] = defaultdict(dict)
    for datei in sorted(wurzel.glob(muster)):
        lauf = lies_json(datei)
        for g in lauf.get("geraete") or []:
            alt = je[lauf["anbieter"]].get(g["url"])
            if alt is None or geklickt(g) >= geklickt(alt):
                je[lauf["anbieter"]][g["url"]] = g
    return je


def konfig(pfad: Path = KONFIG) -> dict:
    """Ergänzungen, Zählbasis, neu zu messende Anbieter und Besuchszeiten."""
    return yaml.safe_load(pfad.read_text()) if pfad.exists() else {}


def listen(nacht: Path, k: dict | None = None) -> dict[str, dict]:
    """Gerätelisten des Nachtlaufs, ergänzt und bereinigt nach ``k['listen']``:
    ``entfernen`` und ``nicht_lieferbar`` fallen heraus (letztere stehen im Feld
    ``nicht_lieferbar``), ``hinzufuegen`` kommt dazu, ``ersetzen_alle`` ersetzt."""
    k = k or {}
    aus: dict[str, dict] = {}
    for d in map(lies_json, sorted(nacht.glob("erkennen_*/liste.json"))):
        if d["anbieter"] in OHNE:
            continue
        e = (k.get("listen") or {}).get(d["anbieter"]) or {}
        weg = set(e.get("entfernen") or []) | set(e.get("nicht_lieferbar") or [])
        alt = [] if e.get("ersetzen_alle") else list(d.get("geraete") or [])
        neu = [u for u in alt + list(e.get("hinzufuegen") or []) if u not in weg]
        aus[d["anbieter"]] = {
            **d,
            "geraete": list(dict.fromkeys(neu)),
            "nicht_lieferbar": list(e.get("nicht_lieferbar") or []),
        }
        if e.get("ersetzen_alle") and neu:
            aus[d["anbieter"]].pop("fehler", None)
    return aus
