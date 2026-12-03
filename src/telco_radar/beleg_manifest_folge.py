"""Die Bildfolge einer Position für das Manifest (``beleg_manifest``): Bilder in der
Reihenfolge ``SCHRITTE``, jede Lücke an ihrer Stelle mit Grund. Kein Netz."""

from __future__ import annotations

from collections.abc import Mapping

from .beleg_bildfolge import PREIS, SCHRITTE
from .beleg_folgen import Folgeninfo

HINWEIS_UNVEROEFFENTLICHT = "Bild nicht veröffentlicht"


def baue_folge(
    schritte: Mapping[str, str],
    info: Folgeninfo | None,
    ausschnitte: Mapping[str, dict[str, int]] | None = None,
    kennungen: Mapping[str, str] | None = None,
) -> tuple[list[dict], list[str]]:
    """Bildfolge und Lücken einer Position in der Reihenfolge ``SCHRITTE``.

    ``schritte`` sind die veröffentlichten Bilder der Position (Schritt -> Adresse),
    der Schritt ``preis`` ist ihr Einzelbild oder ihr Bogen; ``ausschnitte`` nennt für
    einen Schritt, welcher Streifen der Adresse gemeint ist, ``kennungen`` die Kennung
    des Streifens im Ansichts-Bogen (``ansicht`` im Eintrag)."""
    texte = info.texte if info else {}
    gruende = info.fehlt if info else {}
    folge: list[dict] = []
    fehlt: list[str] = []
    for schritt in SCHRITTE:
        adresse = schritte.get(schritt)
        if adresse is None:
            fehlt.append(
                f"{schritt}: {gruende.get(schritt, HINWEIS_UNVEROEFFENTLICHT)}"
            )
            continue
        eintrag: dict = {
            "datei": adresse,
            "schritt": schritt,
            "text": texte.get(schritt, ""),
        }
        ausschnitt = (ausschnitte or {}).get(schritt)
        if ausschnitt:
            eintrag["ausschnitt"] = ausschnitt
            if schritt != PREIS and schritt in (geteilt := kennungen or {}):
                eintrag["ansicht"] = geteilt[schritt]
        folge.append(eintrag)
    return folge, fehlt
