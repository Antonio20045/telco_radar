"""Konfigurationsbild der Gegenprobe: Gerät, gewählte Optionen und Preis in einem Bild.

Abnahmekriterium 3 (Antonio, 21.11.2026): je angezeigtem Preis ein Screenshot der
Anbieterseite mit genau dieser Konfiguration. ``aufnehme`` sucht nach der Wahl auf der
offenen Seite je Merkmal (``MERKMALE``) das sichtbare Element mit dem Text aus dem
Bestandssatz (Modell, Speicher, Tarif, Ratenzahl) und den Preisbereich
(Skripte und die Regeln, was „gewählt“ heißt: ``gegenprobe_bild_js``).

Ein Merkmal steht nur dann in ``zeigt``, wenn (i) es die GEWÄHLTE Option ist (oder eine
Zusammenfassung der Wahl), beim Preis: der Preisbereich zeigt dieselben Beträge wie
der gelesene Text (``warte_auf_preis``, sonst „Preis“ fehlt); (ii) sein Rechteck ganz
im Ausschnitt liegt und kein Vorfahre mit ``overflow`` es beschneidet; (iii) an fünf
Punkten das Element selbst oder ein Kind oben liegt. Vor dem Bild werden fest stehende
und haftende Leisten, die weder Preis noch Auswahl enthalten, nur für unser Bild
ausgeblendet; zeigt die Seite vorher einen zweiten, abweichenden Monatspreis
(``WIDERSPRUCH``), steht „widersprüchlicher Preis“ in ``ohne``. Was fehlt, nennt
``Aufnahme.ohne`` (die Seite zeigt es als Lücke); ``bild_ganz`` und der Text „zeigt …“
lesen genau diese Liste.

Der Ausschnitt ist das Rechteck um Preisbereich und die Kacheln der gewählten Optionen.
Der Preisbereich ist, was sein Element sichtbar ausfüllt (Vereinigung seiner
Nachkommen, ``js.AUSDEHNUNG``): o2 und congstar stecken ihre Karte in eine
seitenhohe Spalte, deren Rechteck nur die Beschriftungen, nicht die Beträge gäbe. Ein
Rechteck bis ``EINZEL_HOECHSTENS_PX`` Höhe wird als ein Bild fotografiert. Ist die
Konfiguration weiter auseinandergezogen (o2: Überschrift, Speicher, Tarif und Raten
über 1900 px), fotografiert ``aufnehme`` je Gruppe nahe beieinander liegender
Merkmale eine Scheibe (``plane_scheiben``, jede wie die Seite sie zeigt, nach dem
Rollen und nur mit den Kacheln dieser Scheibe geprüft) und den Preisbereich eine
eigene; ``gegenprobe_scheiben.montiere`` setzt sie zu EINEM Bild zusammen (Scheiben
links untereinander, Preis rechts), nichts wird dazugezeichnet. Wo die Auswahl auf
einer anderen Seite steht (Vodafone, 1&1), legt ``stapel`` zwei Bilder untereinander.
WebP, höchstens ``BREITE_PX`` breit und ``HOEHE_BILD_PX`` hoch.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from html import escape
from typing import TYPE_CHECKING, Any

from . import gegenprobe_bild_js as js
from .gegenprobe_browser import (
    Lesung,
    NichtPruefbar,
    mit_beleg,
    sichtbares_html,
    text_von,
)
from .gegenprobe_merkmale import (
    GERAET as GERAET,
)
from .gegenprobe_merkmale import (
    MERKMALE,
    PREIS,
    angaben,
    bloecke,
    nadeln,
)
from .gegenprobe_merkmale import (
    RATEN as RATEN,
)
from .gegenprobe_merkmale import (
    SPEICHER as SPEICHER,
)
from .gegenprobe_merkmale import (
    TARIF as TARIF,
)
from .gegenprobe_merkmale import (
    modell_text as modell_text,
)
from .gegenprobe_merkmale import (
    tarif_kern as tarif_kern,
)
from .gegenprobe_preiswarte import netzruhe, pruefe_zustand, warte_auf_preis
from .gegenprobe_scheiben import (
    HOEHE_BILD_PX,
    ORDNUNG,
    WIDERSPRUCH,
    Scheibe,
    montage,
    zu_weit,
)
from .gegenprobe_scheiben import plane_scheiben as plane_scheiben
from .gegenprobe_scheiben import vereinige as _vereinige

if TYPE_CHECKING:
    from playwright.sync_api import FloatRect, Page

HOEHE_HOECHSTENS_PX = 1_900
"""Höher wird ein einzelnes Rechteck nicht (``waehle_kaesten``); darüber fällt das
fernste Merkmal heraus."""
PREISKASTEN_HOECHSTENS_PX = 1_000
"""Ein so niedriger Preisbereich kommt ganz ins Bild, ein höherer nur mit den Ankern."""
FENSTER_HOECHSTENS_PX = 2_000
RAND_PX = 12
KOPF_FREI_PX = 140
"""Platz über dem Ausschnitt (dort lag vor dem Ausblenden die Kopfleiste)."""
LEISTE_HOECHSTENS = 0.5
"""Fest stehende Elemente bis zu diesem Anteil des Fensters gelten als Leiste."""
BREITE_PX = 800
QUALITAET = 55
WARTE_MS = 400
GRUND_NICHTS = "Weder Preisbereich noch Auswahl auf der Seite gefunden"


@dataclass
class Aufnahme:
    """Ein Bild der gewählten Konfiguration und was darin steht."""

    bild: bytes | None
    zeigt: list[str] = field(default_factory=list)
    ohne: list[str] = field(default_factory=list)
    grund: str | None = None
    """Warum es kein Bild gibt (dann ``bild`` None)."""
    befund: dict[str, str] = field(default_factory=dict)
    """Je Merkmal, warum es nicht als gezeigt zählt (für das Protokoll)."""
    scheiben: list[Scheibe] = field(default_factory=list)
    """Die fotografierten Ausschnitte (ein Bild ohne Scheiben: ein Rechteck)."""
    ausschnitte: int = 0
    """Aus so vielen Ausschnitten ist das Bild zusammengesetzt (0: ein Bild)."""


def erwartet(b: dict, nur: tuple[str, ...] = MERKMALE) -> list[str]:
    """Die Merkmale, die ein Bild dieses Bündels zeigen soll. Ohne Geräterate keine
    Raten: Saturn/MediaMarkt verkauft das Gerät einmalig und nennt keine Laufzeit auf
    der Seite (Schnappschuss 21.11.2026: kein „Monat“ im Text)."""
    return [m for m in ORDNUNG if m in nadeln(b, nur) or (m == PREIS and m in nur)]


def waehle_kaesten(gefunden: dict) -> tuple[dict | None, list[str]]:
    """Das Rechteck um Preis und Merkmale (höchstens ``HOEHE_HOECHSTENS_PX`` hoch)
    und die Merkmale darin; ohne Preis zählt die Mitte der Merkmale."""
    preis = gefunden.get("preis")
    merkmale = dict(gefunden.get("merkmale") or {})
    if preis is None and not merkmale:
        return None, []
    mitte = preis or _vereinige(list(merkmale.values()))
    bezug = mitte["y"] + mitte["h"] / 2
    while True:
        kaesten = ([preis] if preis else []) + list(merkmale.values())
        if not kaesten:
            return None, []
        rechteck = _vereinige(kaesten)
        if rechteck["h"] <= HOEHE_HOECHSTENS_PX or not merkmale:
            break
        fern = max(merkmale, key=lambda m: abs(merkmale[m]["y"] - bezug))
        merkmale.pop(fern)
    drin = sorted(merkmale, key=ORDNUNG.index) + ([PREIS] if preis else [])
    return rechteck, drin


def gewaehlte(
    seite: Page, b: dict, anker: tuple[str, ...] | None, nur: tuple[str, ...] = MERKMALE
) -> dict[str, bool]:
    """Je gefundenem Merkmal: gilt es als gewählte Option (``js.SUCHE``)? Merkt sich
    die Elemente für ``aufnehme`` auf der Seite."""
    teile = str(b.get("id") or "").split("--")
    schluessel = teile[1] if len(teile) > 2 else ""
    return seite.evaluate(
        js.SUCHE,
        {
            "anker": list(anker or ()),
            "merkmale": angaben(b, nur),
            "bloecke": bloecke(schluessel, b),
            "preis_hoechstens": PREISKASTEN_HOECHSTENS_PX,
        },
    )


def aufnehme(
    seite: Page,
    b: dict,
    anker: tuple[str, ...] | None,
    nur: tuple[str, ...] = MERKMALE,
    gelesen: str = "",
) -> Aufnahme:
    """Bild der gewählten Konfiguration auf der offenen Seite (Modulkopf); ``gelesen``
    ist der Text, den die Gegenprobe eben las (der Preis im Bild muss ihm gleichen)."""
    from playwright.sync_api import Error as PlaywrightFehler

    soll = erwartet(b, nur)
    try:
        gewaehlte(seite, b, anker, nur)
        preis_ok = not anker or warte_auf_preis(seite, gelesen)
        widerspruch = seite.evaluate(js.WIDERSPRUCH, None) if anker else None
        gefunden = seite.evaluate(js.KAESTEN)
        nur_preis = gelesen if anker else None
        if zu_weit(gefunden):
            netzruhe(seite)
            gewaehlte(seite, b, anker, nur)
            preis_ok = not anker or warte_auf_preis(seite, gelesen)
            png, befund, drin, scheiben = montage(
                seite, seite.evaluate(js.KAESTEN), nur_preis, _fotografiere
            )
            jetzt = gewaehlte(seite, b, anker, nur)
            pruefe_zustand(seite, jetzt, gelesen if anker else None, befund)
            ausschnitte = len(scheiben)
        else:
            ausschnitte = 0
            rechteck, drin = waehle_kaesten(gefunden)
            if rechteck is None:
                return Aufnahme(None, [], soll, GRUND_NICHTS)
            png, befund, r = _fotografiere(seite, rechteck, drin, nur_preis)
            scheiben = [Scheibe(tuple(drin), r)]
    except PlaywrightFehler as fehler:
        grund = f"Bild nicht aufgenommen: {str(fehler).splitlines()[0][:120]}"
        return Aufnahme(None, [], soll, grund)
    zeigt = [
        m
        for m in soll
        if m in drin and befund.get(m) == "" and (m != PREIS or preis_ok)
    ]
    widerspruch = widerspruch or befund.get(WIDERSPRUCH)
    ohne = [m for m in soll if m not in zeigt] + ([WIDERSPRUCH] if widerspruch else [])
    if not preis_ok:
        befund[PREIS] = "Preis im Bild nicht wie gelesen"
    if widerspruch:
        befund[WIDERSPRUCH] = widerspruch
    return Aufnahme(
        klein(png, HOEHE_BILD_PX),
        zeigt,
        ohne,
        None,
        {m: befund.get(m) or "nicht gefunden" for m in ohne},
        scheiben,
        ausschnitte,
    )


def _fotografiere(
    seite: Page,
    rechteck: dict,
    drin: list[str],
    gelesen: str | None,
    mindestbreite: int = 0,
    widerspruch: bool = False,
) -> tuple[bytes, dict, dict]:
    """Leisten ausblenden, das Fenster nur wenn nötig so hoch wie das Rechteck (ein
    Größenwechsel lässt manche Seiten neu zeichnen), dorthin rollen, auf den Preis
    warten, neu messen, je Merkmal prüfen (``js.PRUEFE``), fotografieren; danach alles
    wie vorher. Gibt Bild, Befund je Merkmal und das gemessene Rechteck zurück."""
    alt = seite.viewport_size
    breite = alt["width"] if alt else 1440
    noetig = int(rechteck["h"]) + 4 * RAND_PX + KOPF_FREI_PX
    hoehe = alt["height"] if alt else 1000
    seite.evaluate(js.AUSBLENDEN, LEISTE_HOECHSTENS)
    if noetig > hoehe:
        hoehe = min(noetig, FENSTER_HOECHSTENS_PX)
        seite.set_viewport_size({"width": breite, "height": hoehe})
    try:
        ziel = max(0, rechteck["y"] - RAND_PX - KOPF_FREI_PX)
        seite.evaluate("(y) => window.scrollTo(0, y)", ziel)
        seite.wait_for_timeout(WARTE_MS)
        seite.evaluate(js.AUSBLENDEN, LEISTE_HOECHSTENS)
        preis_da = gelesen is None or warte_auf_preis(seite, gelesen)
        neu = seite.evaluate(js.KAESTEN)
        kaesten = [neu["preis"]] if neu.get("preis") and PREIS in drin else []
        kaesten += [k for m, k in neu["merkmale"].items() if m in drin]
        r = _vereinige(kaesten) if kaesten else rechteck
        r = {**r, "w": max(r["w"], mindestbreite)}
        oben = seite.evaluate("() => scrollY")
        x = max(0.0, r["x"] - RAND_PX)
        y = max(0.0, r["y"] - oben - RAND_PX)
        clip: FloatRect = {
            "x": x,
            "y": y,
            "width": min(r["w"] + 2 * RAND_PX, breite - x),
            "height": min(r["h"] + 2 * RAND_PX, hoehe - y),
        }
        befund = seite.evaluate(js.PRUEFE, clip)
        suche = gelesen is not None or widerspruch
        if suche and (im_bild := seite.evaluate(js.WIDERSPRUCH, clip)):
            befund[WIDERSPRUCH] = im_bild
        if not preis_da:
            befund[PREIS] = "Preis im Bild nicht wie gelesen"
        return seite.screenshot(clip=clip), befund, r
    finally:
        seite.evaluate(js.WIEDER)
        if alt and alt != seite.viewport_size:
            seite.set_viewport_size(alt)


def klein(png: bytes, hoehe_max: int | None = None) -> bytes:
    """PNG → WebP, höchstens ``BREITE_PX`` breit (und ``hoehe_max`` hoch, das Seitenmaß
    bleibt); ohne Pillow bleibt es PNG."""
    try:
        from PIL import Image
    except ImportError:
        return png
    bild: Any = Image.open(io.BytesIO(png)).convert("RGB")
    faktor = min(1.0, BREITE_PX / bild.width, (hoehe_max or bild.height) / bild.height)
    if faktor < 1.0:
        groesse = (
            max(1, round(bild.width * faktor)),
            max(1, round(bild.height * faktor)),
        )
        bild = bild.resize(groesse, Image.Resampling.LANCZOS)
    ausgabe = io.BytesIO()
    bild.save(ausgabe, "WEBP", quality=QUALITAET, method=6)
    return ausgabe.getvalue()


def stapel(oben: Aufnahme | None, unten: Aufnahme) -> Aufnahme:
    """Zwei Bilder untereinander (Auswahl der Produktseite über Tarif und Preis);
    ``zeigt`` ist beider Vereinigung. Fehlt ein Bild, bleibt das andere."""
    if oben is None or oben.bild is None:
        return _mit_fehlendem(unten, oben)
    if unten.bild is None:
        return _mit_fehlendem(oben, unten)
    try:
        from PIL import Image
    except ImportError:
        return unten
    a = Image.open(io.BytesIO(oben.bild)).convert("RGB")
    b = Image.open(io.BytesIO(unten.bild)).convert("RGB")
    breite = max(a.width, b.width)
    ganz = Image.new("RGB", (breite, a.height + RAND_PX + b.height), "white")
    ganz.paste(a, (0, 0))
    ganz.paste(b, (0, a.height + RAND_PX))
    ausgabe = io.BytesIO()
    ganz.save(ausgabe, "WEBP", quality=QUALITAET, method=6)
    zeigt = [m for m in ORDNUNG if m in oben.zeigt or m in unten.zeigt]
    soll = [m for m in ORDNUNG if m in zeigt or m in oben.ohne or m in unten.ohne]
    ohne = [m for m in soll if m not in zeigt]
    teile = oben.ausschnitte + unten.ausschnitte
    return Aufnahme(ausgabe.getvalue(), zeigt, ohne, ausschnitte=teile)


def _mit_fehlendem(da: Aufnahme, weg: Aufnahme | None) -> Aufnahme:
    """``da`` und die Merkmale, die nur das fehlende Bild hätte zeigen sollen."""
    if weg is None:
        return da
    ohne = [m for m in ORDNUNG if (m in da.ohne or m in weg.ohne + weg.zeigt)]
    return Aufnahme(
        da.bild,
        da.zeigt,
        [m for m in ohne if m not in da.zeigt],
        da.grund,
        ausschnitte=da.ausschnitte,
    )


class Vorab(str):
    """Sichtbarer Text vor der Lesung (``Weg.waehle``) und, wo die Auswahl auf einer
    früheren Seite stand, deren Bild (``aufnahme``, ``stapel`` legt es oben an)."""

    aufnahme: Aufnahme | None = None

    @classmethod
    def mit(cls, text: str, aufnahme: Aufnahme | None) -> Vorab:
        """Text mit dem Bild der vorigen Seite."""
        neu = cls(text)
        neu.aufnahme = aufnahme
        return neu


def lesung(
    seite: Page,
    b: dict,
    anker: tuple[tuple[tuple[str, ...], ...], tuple[str, ...]],
    vorab: str | Exception,
    aufnehmen: bool,
) -> Lesung | Exception:
    """Text und Konfigurationsbild NACH der Wahl, oder warum sie nicht lesbar waren
    (``NichtPruefbar`` mit Adresse und Bild); ``anker`` sind die Text- und die
    Preisanker des Wegs. Der Besuch geht danach weiter."""
    from playwright.sync_api import Error as PlaywrightFehler

    text_anker, bild_anker = anker
    if isinstance(vorab, Exception):
        return mit_beleg(vorab, seite)
    try:
        text = vorab + "\n".join(text_von(seite, a) for a in text_anker)
        html = ""
        if aufnehmen:
            zeilen = "".join(f"<div>{escape(z)}</div>" for z in vorab.splitlines())
            html = "\n".join([zeilen, *(sichtbares_html(seite, a) for a in text_anker)])
    except PlaywrightFehler as fehler:
        return mit_beleg(NichtPruefbar(browserfehler(fehler)), seite)
    except NichtPruefbar as fehler:
        return mit_beleg(fehler, seite)
    vorher = vorab.aufnahme if isinstance(vorab, Vorab) else None
    bild = stapel(vorher, aufnehme(seite, b, bild_anker, gelesen=text))
    return Lesung(
        text,
        seite.url,
        bild.bild,
        bild.grund,
        html,
        bild.zeigt,
        bild.ohne,
        bild.ausschnitte or None,
    )


def browserfehler(fehler: Exception) -> str:
    """Die erste Zeile eines Playwright-Fehlers als Grund."""
    return f"Browser: {str(fehler).splitlines()[0][:160]}"
