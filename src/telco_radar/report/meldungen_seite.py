"""Die Meldungsseite als Magazin (Antonio, 10.10.2026).

Vorbild ist die Weltseite von The Atlantic: oben drei Spalten mit dem
Aufmacher in der Mitte, darunter eine Bildreihe, ein farbiger Schwerpunkt
je Thema, die uebrigen Meldungen als ruhige Liste und am Ende Deutschland.

Die Seite zeigt die wichtigsten Meldungen der letzten `FENSTER_TAGE` Tage,
egal aus welchem Lauf (Antonio, 04.12.2026: ein Lauf darf Wichtiges nicht
wegschieben). Reihenfolge: Dringlichkeit, dann Zahl der Quellen, dann
Bezug zu uns, dann Datum. Was aelter ist, steht bis `HOECHSTALTER_TAGE`
im Archiv. Meldungen der KI-Anbieter stehen nur auf der KI-Seite.

Deutschland heisst: der Markt der Meldung ist Deutschland (Feld `land`
aus der Bewertung). Aeltere Berichte ohne `land` zaehlen ueber das
Watchlist-Land des Betreibers, ausser die Meldung nennt "T-Mobile" -
die Marke fuehrt die Telekom in Deutschland nicht, gemeint ist dann
immer eine Auslandstochter.

Jede Meldung steht genau einmal auf der Seite. Der Schwerpunkt verweist
nur auf Meldungen, die weiter oben oder unten vollstaendig stehen.
"""

from __future__ import annotations

from datetime import date

from ..models import normalize_url
from .bilder import MIND_BREITE_GROSS

LINKS = 2
UNTER = 2
RECHTS = 5
REIHE = 4
SCHWERPUNKT_TIEFE = 5
SCHWERPUNKT_MIND = 3
STROM_SICHTBAR = 18
MIND_BREITE_SPALTE = 400
DEUTSCHLAND = "DE"
FENSTER_TAGE = 7
HOECHSTALTER_TAGE = 60
AUSLANDSMARKE = "t-mobile"


def _breite(h: dict) -> int:
    return int(h.get("image_w") or 0)


def deutsche_anbieter(cfg) -> set[str]:
    """Namen und Aliase der Anbieter mit `country: DE` aus der Watchlist."""
    if cfg is None:
        return set()
    namen: set[str] = set()
    for op in cfg.operators:
        if op.country == DEUTSCHLAND:
            namen.add(op.name)
            namen.update(op.aliases)
    return namen


def kalenderwoche(iso: str) -> int | None:
    """ISO-Kalenderwoche des Ausgabedatums; None, wenn es keins gibt."""
    try:
        return date.fromisoformat(str(iso)[:10]).isocalendar()[1]
    except ValueError:
        return None


def _schwerpunkte(meldungen: list[dict], aufmacher: dict | None) -> list[dict]:
    """Ein Schwerpunkt je Thema mit mindestens SCHWERPUNKT_MIND Meldungen.

    Zuerst steht das Thema mit den meisten Meldungen der Prioritaet 4 und 5,
    das nicht schon den Aufmacher stellt; die uebrigen folgen nach Zahl.
    """
    gruppen: dict[str, list[dict]] = {}
    for h in meldungen:
        gruppen.setdefault(h.get("ressort") or "vermischt", []).append(h)
    themen = [k for k, g in gruppen.items() if len(g) >= SCHWERPUNKT_MIND]

    def gewicht(k: str) -> tuple:
        wichtig = sum(1 for h in gruppen[k] if int(h.get("relevance") or 0) >= 4)
        eigen = aufmacher is not None and aufmacher.get("ressort") == k
        return (eigen, -wichtig, -len(gruppen[k]))

    erstes = sorted(themen, key=gewicht)[:1]
    rest = sorted(
        (k for k in themen if k not in erstes), key=lambda k: -len(gruppen[k])
    )
    out = []
    for k in erstes + rest:
        oben = gruppen[k][:SCHWERPUNKT_TIEFE]
        bild = next((h for h in oben if _breite(h) >= MIND_BREITE_GROSS), None)
        out.append(
            {
                "key": k,
                "label": oben[0].get("ressort_label") or k,
                "meldungen": oben,
                "bild": bild,
            }
        )
    return out


def _tag(h: dict, ersatz: str | None) -> date | None:
    for wert in (h.get("date"), ersatz):
        try:
            return date.fromisoformat(str(wert or "")[:10])
        except ValueError:
            continue
    return None


def rang(h: dict) -> tuple:
    """Dringlichkeit, Zahl der Quellen, Bezug zu uns, Datum - hoechstes zuerst."""
    return (
        int(h.get("relevance") or 0),
        int(h.get("quellenzahl") or 1),
        int(h.get("ctm_bezug") or 0),
        str(_tag(h, h.get("lauf")) or ""),
    )


def zeitung(
    wochen: list[dict], ohne_region: str | None = None
) -> tuple[list[dict], list[dict]]:
    """Sichtbare Meldungen und Archiv aus allen Ausgaben.

    `wochen` ist `[{"date", "highlights"}]` mit der neuesten Ausgabe vorn.
    Steht eine Adresse in mehreren Ausgaben, gilt die neueste. Sichtbar ist
    alles der letzten `FENSTER_TAGE` Tage nach `rang`, das Archiv reicht bis
    `HOECHSTALTER_TAGE`, neueste zuerst. `ohne_region` faellt ganz weg.
    """
    if not wochen:
        return [], []
    stichtag = _tag({}, wochen[0].get("date"))
    gesehen: set[str] = set()
    sichtbar: list[dict] = []
    archiv: list[dict] = []
    for woche in wochen:
        for h in woche.get("highlights") or []:
            schluessel = normalize_url(h.get("url") or "") or str(id(h))
            if schluessel in gesehen:
                continue
            gesehen.add(schluessel)
            if ohne_region is not None and h.get("region") == ohne_region:
                continue
            h = dict(h, lauf=woche.get("date"))
            tag = _tag(h, h["lauf"])
            if stichtag is None or tag is None:
                sichtbar.append(h)
                continue
            alter = (stichtag - tag).days
            if alter <= FENSTER_TAGE:
                sichtbar.append(h)
            elif alter <= HOECHSTALTER_TAGE:
                archiv.append(h)
    sichtbar.sort(key=rang, reverse=True)
    archiv.sort(key=lambda h: str(_tag(h, h["lauf"]) or ""), reverse=True)
    return sichtbar, archiv


def ist_deutschland(h: dict, de: set[str]) -> bool:
    """Ob der Markt der Meldung Deutschland ist (siehe Moduldoku)."""
    land = str(h.get("land") or "").strip().upper()
    if land:
        return land == DEUTSCHLAND
    text = " ".join(
        str(h.get(k) or "") for k in ("title", "headline", "schlagzeile")
    ).lower()
    return h.get("operator") in de and AUSLANDSMARKE not in text


KI_THEMA = "thema:ki"


def ki_region(cfg) -> str | None:
    """Der Name der Themenregion „KI-Anbieter“; None ohne Konfiguration."""
    return (getattr(cfg, "theme_names", None) or {}).get(KI_THEMA)


def ausgabe(kontext: dict | None, cfg, wochen: list[dict] | None = None) -> dict:
    """Verteilt die Meldungen auf die Positionen der Seite.

    Mit `wochen` sammelt die Seite ueber alle Laeufe (`zeitung()`), nicht
    nur aus der letzten Ausgabe. Die KI-Anbieter stehen auf der KI-Seite.
    """
    kontext = kontext or {}
    ohne_region = ki_region(cfg)
    archiv: list[dict] = []
    if wochen is None:
        alle = [
            h
            for h in kontext.get("highlights") or []
            if ohne_region is None or h.get("region") != ohne_region
        ]
    else:
        alle, archiv = zeitung(wochen, ohne_region)
    de = deutsche_anbieter(cfg)
    deutschland = [h for h in alle if ist_deutschland(h, de)]
    frei = [h for h in alle if not ist_deutschland(h, de)]
    vergeben: set[int] = set()

    def nimm(n: int, passt=lambda h: True) -> list[dict]:
        out = [h for h in frei if id(h) not in vergeben and passt(h)][:n]
        vergeben.update(id(h) for h in out)
        return out

    oben = nimm(1, lambda h: _breite(h) >= MIND_BREITE_GROSS) or nimm(1)
    aufmacher = oben[0] if oben else None
    links = nimm(LINKS, lambda h: _breite(h) >= MIND_BREITE_SPALTE)
    unter = nimm(UNTER, lambda h: not h.get("image"))
    rechts = nimm(RECHTS)
    reihe = nimm(REIHE, lambda h: _breite(h) >= MIND_BREITE_SPALTE)
    strom = [h for h in frei if id(h) not in vergeben]
    return {
        "kw": kalenderwoche((kontext.get("report") or {}).get("date", "")),
        "aufmacher": aufmacher,
        "links": links,
        "unter": unter,
        "rechts": rechts,
        "reihe": reihe,
        "schwerpunkte": _schwerpunkte(frei, aufmacher),
        "strom": strom,
        "strom_sichtbar": STROM_SICHTBAR,
        "deutschland": deutschland,
        "archiv": archiv,
    }
