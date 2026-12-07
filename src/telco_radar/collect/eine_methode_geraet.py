"""Ein Gerät der einen Gerätemethode: Kombinationen klicken, Preise lesen, prüfen.

Frage C: Die KI zitiert den Kostenkasten wörtlich; der Code prüft, dass das Zitat
auf der Seite steht und jeder Betrag im Zitat. Ist der Kasten einmal gefunden,
liest der Code ihn bei den übrigen Kombinationen selbst, und ``zuordnen`` fragt
die KI je ``GRUPPE`` Kästen nach den Feldern.
"""

from __future__ import annotations

import contextlib
import hashlib
import itertools
import json
import random
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightFehler

from telco_radar.collect.eine_methode import (
    KI_AUSFALL,
    Browser,
    KiAusfall,
    als_zahl,
    steht_da,
    zitat_belegt,
)
from telco_radar.collect.eine_methode_achsen import Einmalkauf, achsen, klicke_kombi
from telco_radar.collect.eine_methode_schritte import uebernommen
from telco_radar.collect.eine_methode_text import seitentext

FELDER = {
    "geraet": "Hersteller und Modell, nur wenn wörtlich im Text",
    "speicher_gb": "gewählter Speicher in GB",
    "tarif": "gewählter Tarifname, nur wenn wörtlich im Text",
    "laufzeit_monate": "Mindestlaufzeit des Tarifs",
    "heute_eur": "heute fällige Zahlung für das Gerät (Anzahlung oder Kaufpreis)",
    "anschluss_eur": "einmaliger Anschluss-/Bereitstellungspreis",
    "rate_eur": "monatliche Geräterate",
    "raten": "Zahl der Raten",
    "schlussrate_eur": "letzte Rate, falls abweichend",
    "tarif_eur": "regulärer Monatspreis des Tarifs",
    "monat_gesamt_eur": "Monatspreis Gerät und Tarif zusammen, nur wenn nur so genannt",
}
ZAHLEN = [f for f in FELDER if f not in ("geraet", "tarif")]
GRUPPE = 10
KASTEN_JS = """kasten => {
  const norm = t => (t || "").replace(/\\s+/g, " ").trim();
  const w = norm(kasten).split(" ");
  const kopf = w.slice(0, 4).join(" "), fuss = w.slice(-4).join(" ");
  let best = null, laenge = 1e9;
  for (const e of document.body.querySelectorAll("*")) {
    const t = norm(e.innerText);
    if (t.length < laenge && t.includes(kopf) && t.includes(fuss)) {
      best = e; laenge = t.length;
    }
  }
  if (!best || laenge > 3 * norm(kasten).length + 200) return null;
  const pfad = [];
  for (let e = best; e && e !== document.body; e = e.parentElement) {
    let i = 1;
    for (let s = e.previousElementSibling; s; s = s.previousElementSibling)
      if (s.tagName === e.tagName) i++;
    pfad.unshift(e.tagName.toLowerCase() + ":nth-of-type(" + i + ")");
  }
  return "body > " + pfad.join(" > ");
}"""


def hat_preis(werte: dict) -> bool:
    """Belegt zählt nur, wenn mindestens ein Betrag gelesen wurde."""
    return any(als_zahl(werte.get(f)) is not None for f in ZAHLEN if f.endswith("_eur"))


def _nicht_belegt(werte: dict, quelle: str) -> list[str]:
    return [
        f
        for f in ZAHLEN
        if f.endswith("_eur")
        and als_zahl(werte.get(f))
        and not steht_da(werte[f], quelle)
    ]


def lies(b: Browser, ki: Any) -> dict:
    """Frage C. Die KI zitiert den Kostenkasten des gewählten Angebots wörtlich;
    geprüft wird nur: das Zitat steht im Seitentext, jede Zahl steht im Zitat.
    So zählen Preise anderer Tarife oder Varianten auf derselben Seite nicht."""
    text = b.preistext()
    markiert = [e["text"] for e in b.elemente() if e["markiert"]][:20]
    antwort = ki.frage(
        "Seitentext eines Handyshops. Lies das Angebot, das gerade gewählt ist "
        "(markierte Elemente; andere Optionen im Text sind nicht gewählt). Felder: "
        + json.dumps(FELDER, ensure_ascii=False)
        + ". Zusätzlich Feld kasten: der wörtlich kopierte Textausschnitt mit den "
        "Kosten des gewählten Angebots (Zusammenfassung). Alle Zahlen nur aus "
        "diesem Ausschnitt. Beträge als Zahl, Fehlendes null, nichts erfinden.",
        f"Markiert: {markiert}\n\n{text}",
    )
    if not isinstance(antwort, dict):
        raise KiAusfall(f"Frage C: Antwort ist kein Objekt ({type(antwort).__name__})")
    werte = antwort
    kasten = str(werte.get("kasten") or "")
    seite = seitentext(b.seite.inner_text("body"))
    falsch = [] if zitat_belegt(kasten, seite) else ["kasten"]
    falsch += _nicht_belegt(werte, kasten + "\n" + "\n".join(markiert))
    belegt = hat_preis(werte) and not falsch
    return {"werte": werte, "nicht_belegt": falsch, "belegt": belegt}


def kasten_finden(b: Browser, kasten: str) -> str | None:
    """Ort des Kostenkastens auf der Seite, nachdem die KI ihn einmal zitiert hat."""
    try:
        return b.seite.evaluate(KASTEN_JS, kasten) if kasten else None
    except PlaywrightFehler:
        return None


def kasten_lesen(b: Browser, pfad: str) -> str:
    """Text des Kostenkastens an seinem Ort; leer, wenn er dort nicht mehr ist."""
    try:
        knoten = b.seite.query_selector(pfad)
        return seitentext(knoten.inner_text()) if knoten else ""
    except PlaywrightFehler:
        return ""


def als_liste(antwort: object, anzahl: int) -> list[object]:
    """Antwort auf ``zuordnen`` als Liste je Kasten. Ein einzelnes Objekt gilt
    für einen einzelnen Kasten; ein Objekt mit Nummern als Schlüsseln wird nach
    der Nummer gelesen (congstar, Lauf 47644297749: der eine Kasten ging verloren)."""
    if isinstance(antwort, list):
        return antwort
    if not isinstance(antwort, dict):
        return []
    if antwort and all(str(k).strip().isdigit() for k in antwort):
        nummern = {int(str(k).strip()): v for k, v in antwort.items()}
        return [nummern.get(i) for i in range(anzahl)]
    return [antwort] if anzahl == 1 else []


def zuordnen(ki: Any, offen: list[dict]) -> None:
    """Eine KI-Frage für bis zu GRUPPE Kostenkästen eines Geräts. Belegt ist ein
    Wert nur, wenn jede Zahl im Kasten oder in den gewählten Optionen steht."""
    for i in range(0, len(offen), GRUPPE):
        teil = offen[i : i + GRUPPE]
        antwort = ki.frage(
            "Kostenkästen eines Handyshops, je einer pro gewählter Kombination "
            "(Nummer, gewählte Optionen, Kastentext). Antworte mit einer Liste, "
            "je Kasten ein Objekt mit den Feldern "
            + json.dumps(FELDER, ensure_ascii=False)
            + ". Zahlen nur aus dem jeweiligen Kasten oder den gewählten Optionen. "
            "Beträge als Zahl, Fehlendes null, nichts erfinden.",
            "\n\n".join(
                f"{n}: gewählt {x['gewaehlt']}\n{x['werte']['kasten']}"
                for n, x in enumerate(teil)
            ),
        )
        werte_je = als_liste(antwort, len(teil))
        for x, werte in zip(teil, werte_je + [None] * len(teil), strict=False):
            werte = werte if isinstance(werte, dict) else {}
            quelle = x["werte"]["kasten"] + "\n" + "\n".join(x["gewaehlt"])
            falsch = _nicht_belegt(werte, quelle)
            x["werte"] = {**werte, "kasten": x["werte"]["kasten"]}
            x["nicht_belegt"] = falsch
            x["belegt"] = hat_preis(werte) and not falsch


def _ki_ausfall(ergebnis: dict, wo: str, fehler: Exception) -> None:
    ergebnis["ki_ausfall"] = ergebnis.get("ki_ausfall", 0) + 1
    print(f"  KI-Ausfall bei {wo}: {str(fehler)[:160]} (nicht gezählt)")


def geraet(
    b: Browser,
    ki: Any,
    ergebnis: dict,
    aus: Path,
    grenze: int,
    tag: int,
    ende: float,
    sichern: Callable[[], None],
    *,
    erledigt: dict[tuple[str, ...], str] | None = None,
) -> None:
    """Füllt ``ergebnis`` (url, soll, achsen, kombinationen) an Ort und Stelle und
    sichert nach jeder Kombination: ein Abbruch kostet höchstens die laufende.
    ``ende`` ist ``time.monotonic()``-Zeit. Kombinationen, deren gewählte Texte in
    ``erledigt`` stehen (in einem früheren Lauf belegt; Wert ist ihr Kostenkasten),
    werden nicht geklickt und als ``schon_belegt`` gezählt; sie bleiben in ``soll``
    und dienen der Einmalkauf-Abkürzung als Probe.

    Antwortet die KI nicht (``KiAusfall``), zählt das weder als geklickt noch als
    „keine Wahl“: bei Frage A endet das Gerät mit ``fehler = ki_ausfall``, bei
    einer Kombination fehlt sie in ``kombinationen`` und ``ki_ausfall`` zählt sie.
    Ein zweiter Aufruf mit demselben ``ergebnis`` klickt nur, was noch fehlt."""
    erledigt = erledigt or {}
    url = ergebnis["url"]
    fertig = {
        tuple(x.get("gewaehlt") or []): str((x.get("werte") or {}).get("kasten") or "")
        for x in ergebnis["kombinationen"]
    }
    for feld in (
        "fehler",
        "abbruch",
        "ki_ausfall",
        "schon_belegt",
        "einmalkauf_zusammengefasst",
    ):
        ergebnis.pop(feld, None)
    print(
        f"Gerät: {url}"
        + (f" (Wiederholung, {len(fertig)} schon gelesen)" if fertig else "")
    )
    if not b.oeffne(url):
        ergebnis["fehler"] = "nicht geladen"
        return
    try:
        gefunden = achsen(b, ki)
    except KiAusfall as fehler:
        _ki_ausfall(ergebnis, "Frage A", fehler)
        ergebnis["fehler"] = KI_AUSFALL
        sichern()
        return
    alle = list(itertools.product(*gefunden.values())) or [()]
    print("  Wahl: " + ", ".join(f"{a} {len(v)}" for a, v in gefunden.items()))
    ergebnis.update(
        soll=len(alle), achsen={a: [o["text"] for o in v] for a, v in gefunden.items()}
    )
    sichern()
    zufall = random.Random(f"{tag}{url}")
    auswahl = sorted(zufall.sample(range(len(alle)), min(grenze, len(alle))))
    pfad: str | None = None
    offen: list[dict] = []
    gesehen: set[str] = set()
    einmal = Einmalkauf()
    for nr, kombi in enumerate(alle[i] for i in auswahl):
        if time.monotonic() > ende:
            print("  Zeit um")
            ergebnis["abbruch"] = "Zeit um"
            break
        gewaehlt = tuple(o["text"] for o in kombi)
        if _uebersprungen(ergebnis, kombi, fertig, erledigt, einmal):
            continue
        if not b.oeffne(url):
            break
        try:
            x = _kombination(b, ki, kombi, pfad, gesehen, offen)
        except KiAusfall as fehler:
            _ki_ausfall(ergebnis, f"Kombination {list(gewaehlt)}", fehler)
            sichern()
            continue
        if x["belegt"] and not pfad and not x.get("vom_code"):
            pfad = kasten_finden(b, str(x["werte"].get("kasten") or ""))
        bild = aus / f"{hashlib.md5(f'{url}{nr}'.encode()).hexdigest()[:10]}.png"
        with contextlib.suppress(PlaywrightFehler):
            b.seite.screenshot(path=str(bild))
        x.pop("vom_code", None)
        einmal.merke(kombi, str(x["werte"].get("kasten") or ""))
        x.update(bild=bild.name, gewaehlt=list(gewaehlt))
        ergebnis["kombinationen"].append(x)
        sichern()
        print(f"  {nr}: geklickt={x['geklickt']} belegt={x['belegt']} {x['werte']}")
    if offen:
        _zuordnen(ki, offen, ergebnis)
        sichern()
    if ergebnis.get("ki_ausfall"):
        ergebnis["fehler"] = KI_AUSFALL
        sichern()


def _uebersprungen(
    ergebnis: dict,
    kombi: tuple,
    fertig: dict[tuple[str, ...], str],
    erledigt: dict[tuple[str, ...], str],
    einmal: Einmalkauf,
) -> bool:
    """Wahr für eine Kombination, die nicht geklickt wird: in einem früheren
    Versuch dieses Laufs gelesen, in einem früheren Lauf belegt (``schon_belegt``)
    oder ein Einmalkauf, dessen Speicher schon gelesen ist."""
    gewaehlt = tuple(o["text"] for o in kombi)
    if gewaehlt in fertig:
        einmal.merke(kombi, fertig[gewaehlt])
        return True
    frueher = erledigt.get(gewaehlt)
    if frueher is not None:
        einmal.merke(kombi, frueher)
        ergebnis["schon_belegt"] = ergebnis.get("schon_belegt", 0) + 1
        return True
    if einmal.ueberspringen(kombi):
        ergebnis["soll"] -= 1
        ergebnis["einmalkauf_zusammengefasst"] = (
            ergebnis.get("einmalkauf_zusammengefasst", 0) + 1
        )
        return True
    return False


def _zuordnen(ki: Any, offen: list[dict], ergebnis: dict) -> None:
    """``zuordnen`` für die vom Code gelesenen Kästen; scheitert die KI, fallen
    diese Kombinationen aus ``kombinationen`` und zählen als KI-Ausfall."""
    try:
        zuordnen(ki, offen)
    except KiAusfall as fehler:
        weg = {id(x) for x in offen}
        ergebnis["kombinationen"] = [
            x for x in ergebnis["kombinationen"] if id(x) not in weg
        ]
        for _ in offen:
            _ki_ausfall(ergebnis, "Zuordnen der Kästen", fehler)
        return
    print(
        f"  Kasten vom Code gelesen: {len(offen)}, davon belegt "
        f"{sum(x['belegt'] for x in offen)}"
    )


def _kombination(
    b: Browser,
    ki: Any,
    kombi: tuple,
    pfad: str | None,
    gesehen: set[str],
    offen: list[dict],
) -> dict:
    """Klickt eine Kombination und liest ihren Kasten: vom Code am bekannten Ort
    (später ``zuordnen``) oder mit Frage C. Wirft ``KiAusfall`` weiter."""
    ok = klicke_kombi(b, ki, kombi) and uebernommen(b, kombi)
    text = kasten_lesen(b, pfad) if ok and pfad else ""
    if text in gesehen:
        text = ""
    gesehen.add(text)
    if text:
        x = {"werte": {"kasten": text}, "nicht_belegt": [], "belegt": False}
        offen.append(x)
        x["vom_code"] = True
    elif ok:
        x = lies(b, ki)
    else:
        x = {"werte": {}, "nicht_belegt": [], "belegt": False}
    x["geklickt"] = ok
    return x
