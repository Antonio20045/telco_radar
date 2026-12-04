"""Render-Bau: holt die Fremdbilder, die die Seite zeigt, von ihrer Quelle.

Die Bilder liegen nicht im Repo, nur ihre Quellen (``telco_radar.bild_quellen``).
Gesucht wird jeder Dateiname aus einer Quellenliste, den eine Seite unter ``site/``
nennt; fehlt die Datei unter ``site/``, wird sie geholt und wie in der Pipeline
heruntergerechnet. Was scheitert, kommt danach einmal langsam nacheinander dran
(am 04.12.2026 lieferte mobile.1und1.de dem Render-Bau 23 Bilder nicht, die von
anderswo kamen; gleiche Kennung, keine Tarnung, CLAUDE.md Regel 4). Ergebnis
steht in ``site/bilder-bilanz.json``. Exit 1, wenn gebrauchte Bilder fehlen und kein
einziges zu holen war (Netz weg), sonst 0.

Render ruft es über ``scripts/render_bau.py`` gleich nach dem Seitenbau.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from telco_radar import bild_quellen
from telco_radar.report import bilder as report_bilder

ZIELE = (
    ("data/state/report_images", "images"),
    ("data/state/diff_images", "images"),
    ("data/state/promo_images", "promo/images"),
    ("data/state/ki_videos", "images/ki-videos"),
)
GLEICHZEITIG = 12
NACHVERSUCH_PAUSE_S = 1.0
_NAME = re.compile(rb"[A-Za-z0-9_.-]+\.jpg")
_TEXTE = ("*.html", "*.json", "*.js")


def genannte_namen(site: Path) -> set[str]:
    namen: set[str] = set()
    for muster in _TEXTE:
        for datei in site.rglob(muster):
            namen.update(m.decode() for m in _NAME.findall(datei.read_bytes()))
    return namen


def auftraege(wurzel: Path, site: Path) -> list[tuple[Path, dict]]:
    genannt = genannte_namen(site)
    liste: list[tuple[Path, dict]] = []
    for ordner, ziel in ZIELE:
        for name, quelle in sorted(bild_quellen.lade(wurzel / ordner).items()):
            datei = site / ziel / name
            if name in genannt and not datei.exists():
                liste.append((datei, quelle))
    return liste


def verarbeite(daten: bytes, ziel: Path, quelle: dict) -> None:
    if quelle["art"] == bild_quellen.YOUTUBE:
        from telco_radar.collect.youtube_vorschau import verkleinere

        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_bytes(verkleinere(daten))
        return
    report_bilder._schreibe(daten, ziel, int(quelle["breite"]))


def hole_alle(liste: list[tuple[Path, dict]]) -> dict:
    fehlend: list[dict] = []
    with report_bilder.abrufer() as client:

        def eins(paar: tuple[Path, dict]) -> dict | None:
            datei, quelle = paar
            try:
                daten = report_bilder._hol(quelle["url"], client)
                if not daten:
                    return {
                        "datei": datei.name,
                        "url": quelle["url"],
                        "grund": "kein Bild",
                    }
                verarbeite(daten, datei, quelle)
            except (OSError, ValueError) as exc:
                return {
                    "datei": datei.name,
                    "url": quelle["url"],
                    "grund": repr(exc)[:200],
                }
            return None

        with ThreadPoolExecutor(max_workers=GLEICHZEITIG) as pool:
            ergebnisse = list(pool.map(eins, liste))
        for nr, fehler in enumerate(ergebnisse):
            if fehler:
                time.sleep(NACHVERSUCH_PAUSE_S)
                ergebnisse[nr] = eins(liste[nr])
        fehlend = [f for f in ergebnisse if f]
    return {
        "gebraucht": len(liste),
        "geholt": len(liste) - len(fehlend),
        "fehlend": fehlend,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    args = ap.parse_args(argv)
    wurzel = Path(args.root).resolve()
    site = wurzel / "site"
    bilanz = hole_alle(auftraege(wurzel, site))
    (site / "bilder-bilanz.json").write_text(
        json.dumps(bilanz, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        f"Bilder: {bilanz['geholt']} von {bilanz['gebraucht']} geholt, "
        f"{len(bilanz['fehlend'])} fehlen"
    )
    for f in bilanz["fehlend"][:20]:
        print(f"  fehlt {f['datei']}: {f['grund']}")
    return 1 if bilanz["gebraucht"] and not bilanz["geholt"] else 0


if __name__ == "__main__":
    sys.exit(main())
