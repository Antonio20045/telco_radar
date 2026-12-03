"""Bilder am Verlaufspunkt: Streifen im Bogen, ganzes Bild und die Bildfolge.

Aus ``geraete_verlauf_belege`` ausgelagert (Dateigröße). Rechnet nichts. Die Folge kommt
aus dem Manifest oder dem Tagesarchiv (``beleg_bildfolge.normalisiere``) und wird nur
gezeigt, wenn jeder Schritt zur Kennung der Position gehört (``fremd_zur_kennung``).
"""

from __future__ import annotations

from collections.abc import Mapping

from ..beleg_bildfolge import fremd_zur_kennung, normalisiere


def esc(text: object) -> str:
    """Text für HTML-Attribute und -Inhalt."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def vorschau(eintrag: Mapping, alt: str) -> str:
    """Das Bild des Belegs: der Streifen im Bogen (``.gr-ausschnitt``) oder das ganze
    Bild; der Link öffnet den Anhang im Archiv."""
    url = esc(eintrag["url"])
    a = eintrag.get("ausschnitt")
    if a:
        stil = ";".join(f"--{k}:{int(a[k])}" for k in ("b", "h", "x", "y", "bw", "bh"))
        return (
            f"<a class='gr-ausschnitt-link' href='{url}' target='_blank' "
            f"rel='noopener' title='Beleg ansehen' "
            f"style='{stil}'><span class='gr-ausschnitt'><img src='{url}' "
            f"alt='{esc(alt)}' loading='lazy'></span></a>"
        )
    return (
        f"<a class='gr-zr-rs-bild' href='{url}' target='_blank' rel='noopener'>"
        f"<img src='{url}' alt='{esc(alt)}' loading='lazy' width='240'></a>"
    )


def folge_des_eintrags(eintrag: Mapping) -> tuple[dict, ...]:
    """Die Bildfolge des Eintrags, nur wenn jeder Schritt zur Kennung der Position
    gehört (``fremd_zur_kennung``: der Beweis ist der Name, nie die Annahme); sonst
    ``()`` und der Preisstreifen steht allein. Unter zwei Bildern ist es keine Folge."""
    bilder = normalisiere(eintrag.get("bildfolge"), eintrag.get("bildfolge_fehlt"))
    if sum(1 for b in bilder if b["url"]) < 2:
        return ()
    kennung = str(eintrag.get("kennung") or "")
    if fremd_zur_kennung(
        str(eintrag["url"]), bilder, kennung, eintrag.get("ausschnitt")
    ):
        return ()
    return bilder


def bildfolge_html(schritte: tuple[dict, ...], alt: str) -> str:
    """Die Schritte des Klickwegs in Reihenfolge, jede Lücke an ihrer Stelle mit Grund
    (dieselbe Darstellung wie an der Preiszeile: ``gr-bildfolge``)."""
    punkte = []
    for nr, f in enumerate(schritte, 1):
        kopf = (
            f"<span class='gr-bildfolge-schritt'>Schritt {nr} von {len(schritte)}: "
            f"{esc(f['name'])}</span>"
        )
        if not f["url"]:
            grund = (
                f"<span class='gr-bildfolge-text'>Kein Bild: {esc(f['fehlt'])}</span>"
            )
            punkte.append(f"<li class='gr-bildfolge-luecke'>{kopf}{grund}</li>")
            continue
        text = (
            f"<span class='gr-bildfolge-text'>{esc(f['text'])}</span>"
            if f["text"]
            else ""
        )
        bild = vorschau(f, f"{alt}, Schritt {nr} von {len(schritte)}: {f['name']}")
        punkte.append(f"<li>{kopf}{text}{bild}</li>")
    return f"<ol class='gr-bildfolge'>{''.join(punkte)}</ol>"


def folge_roh(bildfolge) -> dict:
    """Die Bildfolge eines Manifesteintrags in der Form des Archivs (``datei``,
    ``bildfolge_fehlt``): beide Quellen haben dieselbe Lesung (``normalisiere``)."""
    bilder = [b for b in bildfolge if b.get("url")]
    if not bilder:
        return {}
    return {
        "bildfolge": [
            {
                "datei": b["url"],
                "schritt": b["schritt"],
                "text": b.get("text", ""),
                **(
                    {"ausschnitt": dict(b["ausschnitt"])} if b.get("ausschnitt") else {}
                ),
                **({"ansicht": b["ansicht"]} if b.get("ansicht") else {}),
            }
            for b in bilder
        ],
        "bildfolge_fehlt": [
            f"{b['schritt']}: {b['fehlt']}" for b in bildfolge if not b.get("url")
        ],
    }
