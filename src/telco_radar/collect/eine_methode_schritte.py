"""Schritte der einen Gerätemethode im Browser: Geräteseiten finden, offene
Fenster mit Frage B durchlaufen, prüfen, ob eine Wahl auf der Seite angekommen ist.

Die KI wird nur über ``ki.frage(aufgabe, inhalt)`` angesprochen.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from telco_radar.collect.eine_methode import Browser, liste

SCHRITTE = 3
UEBERSICHT = 2
MINDESTENS = 1
VIELE = 30
SEITEN = 5
KAUM_LINKS = 20


def _hauptseite(adresse: str) -> str:
    """Hauptseite der Domain (``www.`` + zweite Ebene), etwa für Bestell-Subdomains,
    die nur Rechtstexte verlinken."""
    teile = urlsplit(adresse)
    return f"{teile.scheme}://www." + ".".join(teile.netloc.split(".")[-2:]) + "/"


_LINKS_JS = """els => els.map(e => [e.href, (e.innerText || e.title
  || e.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 60),
  !!e.closest('nav, header, footer, [role=navigation]')])"""


def _links(b: Browser, start: str) -> dict[str, tuple[str, str]]:
    """Links der offenen Seite auf derselben Domain: Pfad -> (Adresse, Linktext).

    Je Pfad zählt der längste Linktext (Bildlinks haben oft keinen). Links aus
    Menü, Kopf- und Fußbereich stehen hinten, damit auf großen Übersichten das
    Seitenmenü nicht die Produktliste aus der Liste für die KI verdrängt."""
    for _ in range(6):
        b.seite.mouse.wheel(0, 4000)
        b.ruhe()
    links = b.seite.eval_on_selector_all("a[href]", _LINKS_JS)
    domain = ".".join(urlsplit(start).netloc.split(".")[-2:])
    inhalt: dict[str, tuple[str, str]] = {}
    menue: dict[str, tuple[str, str]] = {}
    for href, text, im_menue in links:
        t = urlsplit(href)
        if not (t.netloc == domain or t.netloc.endswith("." + domain)):
            continue
        ziel = menue if im_menue and t.path not in inhalt else inhalt
        alt = ziel.get(t.path, ("", ""))[1]
        if t.path not in ziel or len(text) > len(alt):
            ziel[t.path] = (f"{t.scheme}://{t.netloc}{t.path}", text)
        if ziel is inhalt:
            menue.pop(t.path, None)
    return inhalt | menue


def _geraete(ki: Any, pfade: dict[str, tuple[str, str]]) -> list[str]:
    """Frage an die KI: welche dieser Links führen zur Seite genau eines Smartphones?
    Kategorieseiten (expert: Menüpunkte je Modell) und Uhren, Tablets, Router
    (mobilcom-debitel) sind ausdrücklich ausgenommen (Gegencheck 07.12.2026)."""
    inhalt = "\n".join(f"{p} | {t}" for p, (_, t) in list(pfade.items())[:300])
    antwort = ki.frage(
        "Liste (Pfad | Linktext) eines Handyshops. Nenne als JSON-Liste die "
        "Pfade, die zur Produktseite genau eines Smartphones führen, jedes "
        "Modell einmal. Keine Kategorie-, Marken-, Serien- oder Filterseiten, "
        "die mehrere Produkte zeigen (oft Menüpunkte mit Modellnamen, aber ohne "
        "Artikelnummer); keine Uhren, Tablets, Router oder reinen Tarife.",
        inhalt,
    )
    return [pfade[p][0] for p in antwort or [] if isinstance(p, str) and p in pfade]


def entdecke(b: Browser, ki: Any, start: str) -> list[str]:
    """Schritt 1: die KI wählt aus allen Links die Geräteseiten. Findet sie dort
    kaum welche (etwa auf der Hauptseite des Anbieters), nennt sie den Link zur
    Übersicht der Smartphones, und es geht dort weiter (höchstens UEBERSICHT mal).
    So genügt als Startpunkt die Hauptseite; Übersichtsadressen pflegt niemand.
    Einige Teaser auf der Hauptseite sind noch keine Übersicht: unter VIELE Geräten
    geht es weiter, und es zählt die Seite mit den meisten Geräten. Auf ihr lädt
    ``weitere`` die übrigen Produkte (nächste Seite, „mehr laden“)."""
    beste: list[str] = []
    adresse, besucht, beste_adresse = start, set(), start
    for _ in range(UEBERSICHT + 1):
        besucht.add(adresse)
        if not b.oeffne(adresse):
            break
        pfade = _links(b, start)
        treffer = _geraete(ki, pfade)
        print(f"Schritt 1: {adresse}: {len(pfade)} Links, {len(treffer)} Geräteseiten")
        if len(treffer) > len(beste):
            beste, beste_adresse = treffer, adresse
        if len(treffer) >= VIELE:
            break
        haupt = _hauptseite(adresse)
        if (len(pfade) < KAUM_LINKS or not treffer) and haupt not in besucht:
            print(f"  kaum Links oder keine Geräte, weiter zur Hauptseite: {haupt}")
            adresse = haupt
            continue
        inhalt = "\n".join(f"{p} | {t}" for p, (_, t) in list(pfade.items())[:300])
        weiter = ki.frage(
            "Liste (Pfad | Linktext) der Website eines Anbieters. Welcher Pfad führt "
            "zur Übersicht aller Smartphones, die man dort kaufen kann (mit Vertrag "
            'bevorzugt)? Antworte {"pfad": "..."} oder {"pfad": null}.',
            inhalt,
        )
        pfad = weiter.get("pfad") if isinstance(weiter, dict) else None
        if not isinstance(pfad, str) or pfad not in pfade:
            break
        adresse = pfade[pfad][0]
        if adresse in besucht:
            break
        print(f"  weiter zur Übersicht: {adresse}")
    if len(beste) < MINDESTENS:
        return []
    return sorted(dict.fromkeys(beste + weitere(b, ki, start, beste_adresse)))


def weitere(b: Browser, ki: Any, start: str, adresse: str) -> list[str]:
    """Blättert die Übersicht weiter: Die KI nennt das Element für weitere Produkte
    (nächste Seite, „mehr laden“), der Code klickt es höchstens SEITEN mal und
    fragt nur nach den neu sichtbaren Links. Ein Link wird direkt geöffnet, weil
    ein Klick darauf oft von Skripten oder Einblendungen abgefangen wird."""
    if not b.oeffne(adresse):
        return []
    bekannt = set(_links(b, start))
    gefunden: list[str] = []
    for _ in range(SEITEN):
        elemente = b.elemente(ende=True)
        antwort = ki.frage(
            "Elemente einer Produktübersicht (Nummer: Text). Welches Element zeigt "
            "weitere Produkte (nächste Seite, mehr laden, alle anzeigen)? Antworte "
            '{"klicke": Nummer} oder {"klicke": null}.',
            liste(elemente),
        )
        nr = antwort.get("klicke") if isinstance(antwort, dict) else None
        if not isinstance(nr, int) or not 0 <= nr < len(elemente):
            break
        ziel = elemente[nr].get("href")
        if not (b.oeffne(ziel) if ziel else b.klicke(elemente[nr])):
            break
        pfade = _links(b, start)
        neu = {p: v for p, v in pfade.items() if p not in bekannt}
        bekannt |= set(pfade)
        if not neu:
            break
        treffer = _geraete(ki, neu)
        print(f"  weitere Produkte: {len(neu)} neue Links, {len(treffer)} Geräteseiten")
        gefunden += treffer
    return gefunden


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
    """Zeigt die Seite die gewählten Optionen als gewählt an? Geprüft wird nur die
    letzte Stufe, auf der der Kasten gelesen wird: Optionen früherer Seiten stehen
    dort höchstens als nicht klickbare Zusammenfassung. Kennt die Seite überhaupt
    keinen Wahlzustand, gilt die Wahl als übernommen."""
    elemente = b.elemente()
    if not any(e["markiert"] for e in elemente):
        return True
    letzte = max((o.get("stufe", 0) for o in kombi), default=0)
    for option in (o for o in kombi if o.get("stufe", 0) == letzte):
        gleich = [e for e in elemente if e["text"] == option["text"]]
        if gleich and not any(e["markiert"] for e in gleich):
            print(f"    Wahl nicht übernommen: „{option['text'][:50]}“")
            return False
    return True
