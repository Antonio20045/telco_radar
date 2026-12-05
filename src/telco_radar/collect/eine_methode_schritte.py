"""Schritte der einen Gerätemethode im Browser: Geräteseiten finden, offene
Fenster mit Frage B durchlaufen, prüfen, ob eine Wahl auf der Seite angekommen ist.

Die KI wird nur über ``ki.frage(aufgabe, inhalt, max_tokens)`` angesprochen.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from telco_radar.collect.eine_methode import Browser, liste

SCHRITTE = 3
UEBERSICHT = 2
MINDESTENS = 3


def _links(b: Browser, start: str) -> dict[str, tuple[str, str]]:
    """Links der offenen Seite auf derselben Domain: Pfad -> (Adresse, Linktext)."""
    for _ in range(6):
        b.seite.mouse.wheel(0, 4000)
        b.ruhe()
    links = b.seite.eval_on_selector_all(
        "a[href]", "els => els.map(e => [e.href, (e.innerText||'').trim().slice(0,40)])"
    )
    domain = ".".join(urlsplit(start).netloc.split(".")[-2:])
    pfade: dict[str, tuple[str, str]] = {}
    for href, text in links:
        t = urlsplit(href)
        if t.netloc == domain or t.netloc.endswith("." + domain):
            pfade.setdefault(t.path, (f"{t.scheme}://{t.netloc}{t.path}", text))
    return pfade


def entdecke(b: Browser, ki: Any, start: str) -> list[str]:
    """Schritt 1: die KI wählt aus allen Links die Geräteseiten. Findet sie dort
    kaum welche (etwa auf der Hauptseite des Anbieters), nennt sie den Link zur
    Übersicht der Smartphones, und es geht dort weiter (höchstens UEBERSICHT mal).
    So genügt als Startpunkt die Hauptseite; Übersichtsadressen pflegt niemand."""
    adresse, besucht, treffer = start, set(), []
    for _ in range(UEBERSICHT + 1):
        besucht.add(adresse)
        if not b.oeffne(adresse):
            break
        pfade = _links(b, start)
        inhalt = "\n".join(f"{p} | {t}" for p, (_, t) in list(pfade.items())[:300])
        antwort = ki.frage(
            "Liste (Pfad | Linktext) eines Handyshops. Nenne als JSON-Liste die "
            "Pfade, die zur Produktseite genau eines Smartphones führen, jedes "
            "Modell einmal.",
            inhalt,
            2500,
        )
        treffer = [
            pfade[p][0] for p in antwort or [] if isinstance(p, str) and p in pfade
        ]
        print(f"Schritt 1: {adresse}: {len(pfade)} Links, {len(treffer)} Geräteseiten")
        if len(treffer) >= MINDESTENS:
            break
        weiter = ki.frage(
            "Liste (Pfad | Linktext) der Website eines Anbieters. Welcher Pfad führt "
            "zur Übersicht aller Smartphones, die man dort kaufen kann (mit Vertrag "
            'bevorzugt)? Antworte {"pfad": "..."} oder {"pfad": null}.',
            inhalt,
            300,
        )
        pfad = weiter.get("pfad") if isinstance(weiter, dict) else None
        if not isinstance(pfad, str) or pfad not in pfade:
            break
        adresse = pfade[pfad][0]
        if adresse in besucht:
            break
        print(f"  weiter zur Übersicht: {adresse}")
    return sorted(dict.fromkeys(treffer))


def waehle(b: Browser, ki: Any, ziel: str) -> bool:
    """Frage B: Ist nach einem Klick ein Fenster offen, sagt die KI, was weiterführt."""
    geklickt: list[str] = []
    for _ in range(SCHRITTE):
        wurzel = b.fenster()
        if wurzel is None:
            return True
        elemente = b.elemente(wurzel)
        schon = f" Schon geklickt: {' / '.join(geklickt)}." if geklickt else ""
        antwort = ki.frage(
            f"Auf einer Handy-Shopseite ist ein Fenster offen. Ziel: „{ziel}“ wählen "
            f"und das Fenster damit bestätigen.{schon} Antworte "
            '{"klicke": Nummer} für das nächste Element, oder {"klicke": null}, '
            "wenn das Fenster nur geschlossen werden soll.",
            liste(elemente),
            200,
        )
        nr = antwort.get("klicke") if isinstance(antwort, dict) else None
        if not isinstance(nr, int) or not 0 <= nr < len(elemente):
            b.seite.keyboard.press("Escape")
            b.ruhe()
            if b.fenster() is not None:
                _fenster_offen(f"KI-Antwort {antwort!r}, Escape half nicht", elemente)
                return False
            return True
        wahl = elemente[nr]["text"][:60]
        print(f"    Fenster: {len(elemente)} Elemente, KI wählt {nr}: {wahl}")
        geklickt.append(f"„{wahl}“")
        if not b.klicke(elemente[nr]):
            _fenster_offen(f"Klick auf Nr. {nr} gescheitert", elemente)
    if b.fenster() is not None:
        _fenster_offen(f"nach {SCHRITTE} Schritten", b.elemente(b.fenster()))
        return False
    return True


def _fenster_offen(grund: str, elemente: list[dict]) -> None:
    angebot = " | ".join(e["text"][:30] for e in elemente)
    print(
        f"    Fenster bleibt offen ({grund}). {len(elemente)} angeboten: {angebot}"[
            :3000
        ]
    )


def uebernommen(b: Browser, kombi: tuple) -> bool:
    """Zeigt die Seite die gewählten Optionen als gewählt an? Kennt die Seite
    überhaupt keinen Wahlzustand, gilt die Wahl als übernommen."""
    elemente = b.elemente()
    if not any(e["markiert"] for e in elemente):
        return True
    for option in kombi:
        gleich = [e for e in elemente if e["text"] == option["text"]]
        if gleich and not any(e["markiert"] for e in gleich):
            print(f"    Wahl nicht übernommen: „{option['text'][:50]}“")
            return False
    return True
