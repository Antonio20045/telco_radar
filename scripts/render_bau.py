"""Render-Bau: baut ``site/`` aus ``data/`` und Code und holt danach die Fremdbilder.

``site/`` liegt seit 04.12.2026 nicht mehr im Repo. Render ruft dieses Skript bei
jedem Deploy; die Actions bauen dieselbe Seite mit ``telco_radar.report.bauen``
nur zur Probe, und ``scripts/render_deploy.sh`` vergleicht beide Stände Byte für
Byte (der Bau ist am selben Tag deterministisch).

Ein benannter Ausfall eines Seitenteils hält den Bau nicht auf: die Seite nennt
ihn selbst (CLAUDE.md Regel 6). Ein Absturz endet mit Exit ungleich 0; dann
veröffentlicht Render nichts und die letzte gute Seite bleibt online.

Render-Einstellung: Build Command
``pip install -q -r requirements.txt && PYTHONPATH=src python scripts/render_bau.py``,
Publish Directory ``site``.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import bilder_holen

from telco_radar.config import load_config
from telco_radar.report.html import render_site


def main(argv: list[str] | None = None) -> int:
    """Baut die Seite unter ``--root`` und gibt den Exit-Code des Bilderholens."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    args = ap.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s"
    )
    wurzel = Path(args.root).resolve()
    ausfaelle = render_site(
        wurzel / "site", wurzel / "data" / "reports", load_config(wurzel)
    )
    for ausfall in ausfaelle:
        print(f"AUSFALL {ausfall.teil}: {ausfall.grund}")
    return bilder_holen.main(["--root", str(wurzel)])


if __name__ == "__main__":
    sys.exit(main())
