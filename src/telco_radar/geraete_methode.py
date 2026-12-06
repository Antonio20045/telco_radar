"""Gerätepreise der einen Methode: laden, Gesamtkosten rechnen, für die Seite ordnen.

Daten: ``data/state/geraete_methode/<datum>/<anbieter>.json``, geschrieben von
``scripts/geraete_methode.py``.
Gezeigt wird je Anbieter, Gerät und gewählter Kombination der jüngste BELEGTE
Preis der letzten ``FENSTER_TAGE`` Tage. Belegt heißt: Das Zitat des Kostenkastens
steht wörtlich auf der Seite, und jeder Betrag steht im Zitat. Nicht belegte
Werte erscheinen nie als Preis, nur in der Zählung.

Die Gesamtkosten sind einfache Rechnung über die Mindestlaufzeit:
heute fällig + Anschluss + alle Raten (+ abweichende Schlussrate) + Tarif mal
Laufzeit. Ein Rabatt bei Rückgabe eines Altgeräts zählt nicht hinein, weil er
vom Altgerät abhängt; er steht getrennt daneben.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

FENSTER_TAGE = 14
MARKEN = ("apple", "samsung", "google", "xiaomi", "motorola", "nothing", "oppo")


def _datum(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _zahl(wert: object) -> float | None:
    return float(wert) if isinstance(wert, int | float) and wert else None


def gesamtkosten(w: dict) -> float | None:
    """Kosten über die Mindestlaufzeit; ohne Tarif der reine Gerätepreis."""
    heute = _zahl(w.get("heute_eur")) or 0.0
    anschluss = _zahl(w.get("anschluss_eur")) or 0.0
    rate, raten = _zahl(w.get("rate_eur")), _zahl(w.get("raten"))
    schluss = _zahl(w.get("schlussrate_eur"))
    geraet = heute
    if rate and raten:
        geraet += rate * (raten - 1) + (schluss or rate)
    tarif, monate = _zahl(w.get("tarif_eur")), _zahl(w.get("laufzeit_monate"))
    zusammen = _zahl(w.get("monat_gesamt_eur"))
    if monate and not tarif and not rate and zusammen:
        return round(geraet + anschluss + zusammen * monate, 2)
    summe = geraet + anschluss + (tarif * monate if tarif and monate else 0.0)
    return round(summe, 2) if summe else None


def modell_schluessel(name: str) -> str:
    """„Apple iPhone 18 Pro 256 GB“ und „iPhone 18 Pro“ landen beim selben Gerät."""
    t = name.lower()
    t = re.sub(r"\b\d+\s*(gb|tb)\b.*", "", t)
    t = re.sub(r"\b(" + "|".join(MARKEN) + r")\b", "", t)
    return " ".join(re.findall(r"[a-z0-9+]+", t))


def _name_aus_url(url: str) -> str:
    teile = [re.sub(r"\.html?$", "", t) for t in url.rstrip("/").split("/") if t]
    for t in reversed(teile):
        if re.search(r"[a-z]", t) and not re.fullmatch(r"[\w-]*\d+-(gb|tb)", t):
            return t.replace("-", " ").title()
    return url


def lade(ordner: Path, heute: date | None = None) -> list[dict]:
    """Alle Tagesdateien im Fenster, jüngste zuerst. Bezugstag ist ohne Angabe
    der jüngste Datenordner, nie die Uhr."""
    if not ordner.exists():
        return []
    tage = [d for t in ordner.iterdir() if t.is_dir() and (d := _datum(t.name))]
    if not tage:
        return []
    heute = heute or max(tage)
    laeufe = []
    for tag in sorted(ordner.iterdir(), reverse=True):
        d = _datum(tag.name)
        if not tag.is_dir() or d is None or d < heute - timedelta(days=FENSTER_TAGE):
            continue
        for datei in sorted(tag.glob("*.json")):
            try:
                laeufe.append(json.loads(datei.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
    return laeufe


def aufbereiten(ordner: Path, heute: date | None = None) -> dict:
    """Je Gerät die belegten Preise aller Anbieter, dazu die Lage je Anbieter."""
    laeufe = lade(ordner, heute)
    zeilen: dict[tuple, dict] = {}
    anbieter: dict[str, dict] = {}
    for lauf in laeufe:
        a = anbieter.setdefault(
            lauf["anbieter"],
            {
                "name": lauf["anbieter"],
                "start": lauf.get("start", ""),
                "zuletzt": lauf.get("datum", ""),
                "gefunden": lauf.get("geraete_gefunden", 0),
                "gemessen": 0,
                "belegt": 0,
                "fehler": lauf.get("fehler", ""),
                "luecke": lauf.get("luecke", ""),
            },
        )
        for g in lauf.get("geraete") or []:
            for k in g.get("kombinationen") or []:
                a["gemessen"] += 1
                if not k.get("belegt"):
                    continue
                a["belegt"] += 1
                w = k.get("werte") or {}
                name = str(w.get("geraet") or "") or _name_aus_url(g["url"])
                gewaehlt = tuple(k.get("gewaehlt") or [])
                schluessel = (lauf["anbieter"], g["url"], gewaehlt)
                if schluessel in zeilen:
                    continue
                zeilen[schluessel] = {
                    "anbieter": lauf["anbieter"],
                    "url": g["url"],
                    "geraet": name,
                    "modell": modell_schluessel(name) or name.lower(),
                    "gewaehlt": k.get("gewaehlt") or [],
                    "datum": lauf.get("datum", ""),
                    "speicher_gb": w.get("speicher_gb"),
                    "tarif": w.get("tarif") or "",
                    "laufzeit": _zahl(w.get("laufzeit_monate")),
                    "heute": _zahl(w.get("heute_eur")),
                    "anschluss": _zahl(w.get("anschluss_eur")),
                    "rate": _zahl(w.get("rate_eur")),
                    "raten": _zahl(w.get("raten")),
                    "tarif_eur": _zahl(w.get("tarif_eur")),
                    "monat_gesamt": _zahl(w.get("monat_gesamt_eur")),
                    "rueckgabe": _zahl(w.get("rueckgabe_rabatt_eur")),
                    "gesamt": gesamtkosten(w),
                    "zitat": w.get("kasten") or "",
                }
    geraete: dict[str, dict] = {}
    for z in zeilen.values():
        g = geraete.setdefault(z["modell"], {"name": z["geraet"], "zeilen": []})
        g["zeilen"].append(z)
    for g in geraete.values():
        g["zeilen"].sort(
            key=lambda z: (z["speicher_gb"] or 0, z["gesamt"] or 0, z["anbieter"])
        )
        g["anbieter"] = sorted({z["anbieter"] for z in g["zeilen"]})
    liste = sorted(geraete.values(), key=lambda g: (-len(g["anbieter"]), g["name"]))
    stand = max((lauf.get("datum", "") for lauf in laeufe), default="")
    return {
        "hat_daten": bool(zeilen),
        "stand": stand,
        "fenster_tage": FENSTER_TAGE,
        "geraete": liste,
        "anbieter": sorted(anbieter.values(), key=lambda a: a["name"].lower()),
        "preise": len(zeilen),
    }
