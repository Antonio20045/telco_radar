"""Restlauf der Gerätemethode: Plan aus dem Nachtlauf, Messung danach.

``plan`` liest den Nachtlauf (``outputs/messlauf`` auf ``probe/messlauf``): die
Gerätelisten aus ``erkennen_*/liste.json`` (keine neue Erkennung) und die Teile
``teil_*/daten/*/*.json``. Bearbeitet werden nur Geräte, die dort nicht
vollständig durchgeklickt wurden (fehlend oder geklickt < soll); schon belegte
Kombinationen stehen je Anbieter in ``erledigt/<slug>.json`` und werden nicht
geklickt. Die Teile sind so geschnitten, dass die Schätzung in ``ZIEL_MINUTEN``
passt; Antworten je Job-Minute und Minuten je Kombination misst der Plan selbst
am Nachtlauf. Ausgabe: ``listen/``, ``erledigt/``, ``plan.json`` und je Bahn
(Kimi, Gemini) eine Matrix für ``$GITHUB_OUTPUT``.

``messung`` schreibt MESSUNG.md im Format des Messlaufs plus Vollständigkeit je
Anbieter, Nachtlauf und Restlauf zusammen.

Konstanten: ``ANTWORTEN_JE_GERAET`` ist der Richtwert aus MESSUNG.md (Nachtlauf
47699165019); ``ZIEL_MINUTEN`` die geschätzte Arbeit je Teil bei 250 min Budget
und 290 min Job-Limit; ``GLEICHZEITIG`` Jobs je Schlüssel. 1&1 läuft nie mit
(eigener Faden). Die Gemini-Bahn ersetzt Mistral: NVIDIA2 war im Nachtlauf fast
immer besetzt, Gemini antwortete dort; ihre Kennzahlen stammen aus diesen Jobs.

    python3 scripts/geraete_restlauf.py plan --nachtlauf N --aus /tmp/restplan
    python3 scripts/geraete_restlauf.py messung --nachtlauf N --rest R --plan P
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ANTWORTEN_JE_GERAET = 6
ZIEL_MINUTEN = 200
GLEICHZEITIG = 3
OHNE = frozenset({"1&1"})
MODELL = {
    "kimi": "nvidia:moonshotai/kimi-k3.1-pro",
    "gemini": "google:gemini-3.5-flash-lite",
}
NACHT_SCHLUESSEL = {"nvidia:": "kimi", "nvidia2:": "gemini", "google:": "gemini"}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def bahn(modell: str) -> str:
    """Kimi oder Gemini; die Mistral-Jobs des Nachtlaufs zählen zu Gemini."""
    for praefix, wer in sorted(NACHT_SCHLUESSEL.items(), key=lambda x: -len(x[0])):
        if modell.startswith(praefix):
            return wer
    raise ValueError(f"unbekanntes Modell {modell!r}")


def geklickt(g: dict) -> int:
    return sum(bool(k.get("geklickt")) for k in g.get("kombinationen") or [])


def belegte(g: dict | None) -> dict[tuple[str, ...], str]:
    """Belegte Kombinationen eines Geräts: gewählte Texte → Kostenkasten."""
    return {
        tuple(k.get("gewaehlt") or []): str((k.get("werte") or {}).get("kasten") or "")
        for k in (g or {}).get("kombinationen") or []
        if k.get("belegt")
    }


def vollstaendig(g: dict | None) -> bool:
    """Durchgeklickt: soll bekannt, kein Gerätefehler, geklickt plus schon belegt
    übersprungene erreichen soll."""
    if not g or g.get("fehler") or not g.get("soll"):
        return False
    return geklickt(g) + int(g.get("schon_belegt") or 0) >= g["soll"]


def _json(pfad: Path) -> dict:
    return json.loads(pfad.read_text())


def geraete_je_url(wurzel: Path, muster: str) -> dict[str, dict[str, dict]]:
    """Je Anbieter je URL der weiteste Eintrag aus allen Teilen."""
    je: dict[str, dict[str, dict]] = defaultdict(dict)
    for datei in sorted(wurzel.glob(muster)):
        lauf = _json(datei)
        for g in lauf.get("geraete") or []:
            alt = je[lauf["anbieter"]].get(g["url"])
            if alt is None or geklickt(g) >= geklickt(alt):
                je[lauf["anbieter"]][g["url"]] = g
    return je


def listen(nacht: Path) -> dict[str, dict]:
    return {
        d["anbieter"]: d
        for d in map(_json, sorted(nacht.glob("erkennen_*/liste.json")))
        if d["anbieter"] not in OHNE
    }


def kennzahlen(nacht: Path) -> dict[str, dict[str, float]]:
    """Je Bahn KI-Antworten je Job-Minute und Median Minuten je Kombination."""
    summe: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    je_kombi: dict[str, list[float]] = defaultdict(list)
    for job_datei in sorted(nacht.glob("teil_*/job.json")):
        job = _json(job_datei)
        daten = sorted(job_datei.parent.glob("daten/*/*.json"))
        minuten = job.get("sekunden", 0) / 60
        if not daten or not minuten:
            continue
        lauf = _json(daten[-1])
        wer = bahn(job["modell"])
        summe[wer][0] += sum(((lauf.get("ki") or {}).get("antworten") or {}).values())
        summe[wer][1] += minuten
        versucht = sum(len(g.get("kombinationen") or []) for g in lauf["geraete"])
        if versucht:
            je_kombi[wer].append(minuten / versucht)
    return {
        wer: {
            "antworten_je_minute": round(a / m, 3),
            "minuten_je_kombination": round(statistics.median(je_kombi[wer]), 3),
        }
        for wer, (a, m) in summe.items()
    }


def kosten(kombis: int, k: dict[str, float]) -> float:
    """Geschätzte Minuten für ein Gerät: KI-Antworten oder Klicks, was länger dauert."""
    return max(
        ANTWORTEN_JE_GERAET / k["antworten_je_minute"],
        kombis * k["minuten_je_kombination"],
    )


def rest(nacht: Path) -> dict[str, list[dict]]:
    """Je Anbieter die offenen Geräte mit offenen Kombinationen und belegten."""
    nachts = geraete_je_url(nacht, "teil_*/daten/*/*.json")
    offen: dict[str, list[dict]] = {}
    for name, liste in listen(nacht).items():
        if liste.get("fehler"):
            continue
        bekannt = nachts.get(name, {})
        typisch = [g["soll"] for g in bekannt.values() if g.get("soll")]
        median = int(statistics.median(typisch)) if typisch else 1
        offen[name] = []
        for url in liste.get("geraete") or []:
            g = bekannt.get(url)
            if vollstaendig(g):
                continue
            schon = belegte(g)
            soll = (g or {}).get("soll") or median
            offen[name].append(
                {"url": url, "kombis": max(soll - len(schon), 1), "belegt": schon}
            )
    return offen


def schneiden(
    offen: dict[str, list[dict]], k: dict[str, dict[str, float]]
) -> list[dict]:
    """Teile je Anbieter, jeweils für die Bahn mit der geringsten Last (Minuten
    je Job-Platz); jeder Teil höchstens ZIEL_MINUTEN, mindestens ein Gerät."""
    last = {wer: 0.0 for wer in MODELL}
    teile: list[dict] = []
    reihe = sorted(
        offen.items(), key=lambda x: -sum(kosten(g["kombis"], k["kimi"]) for g in x[1])
    )
    for name, geraete in reihe:
        noch = list(geraete)
        while noch:
            wer = min(last, key=lambda w: (last[w], w != "kimi"))
            teil: list[str] = []
            minuten = 0.0
            while noch and (
                not teil or minuten + kosten(noch[0]["kombis"], k[wer]) <= ZIEL_MINUTEN
            ):
                g = noch.pop(0)
                teil.append(g["url"])
                minuten += kosten(g["kombis"], k[wer])
            last[wer] += minuten / GLEICHZEITIG
            teile.append(
                {"name": name, "bahn": wer, "geraete": teil, "minuten": round(minuten)}
            )
    zaehler: dict[str, int] = defaultdict(int)
    for t in teile:
        t.update(slug=slug(t["name"]), teil="0/1", modell=MODELL[t["bahn"]])
        t["teilname"] = f"r{zaehler[t['slug']]}"
        zaehler[t["slug"]] += 1
    return [t for wer in MODELL for t in verschraenkt(teile, wer)]


def verschraenkt(teile: list[dict], wer: str) -> list[dict]:
    """Reihenfolge einer Bahn: reihum je Anbieter, lange Teile zuerst; so treffen
    gleichzeitige Jobs einer Bahn möglichst verschiedene Anbieter."""
    je: dict[str, list[dict]] = defaultdict(list)
    for t in sorted(teile, key=lambda t: -t["minuten"]):
        if t["bahn"] == wer:
            je[t["name"]].append(t)
    stapel = sorted(je.values(), key=lambda s: -sum(t["minuten"] for t in s))
    reihe: list[dict] = []
    while any(stapel):
        reihe += [s.pop(0) for s in stapel if s]
    return reihe


def plan(nacht: Path, aus: Path, nachtlauf: str) -> dict:
    k = kennzahlen(nacht)
    for wer in MODELL:
        if wer not in k:
            raise RuntimeError(f"Nachtlauf ohne Messung für {wer}")
    offen = rest(nacht)
    teile = schneiden(offen, k)
    vorlage = listen(nacht)
    (aus / "listen").mkdir(parents=True, exist_ok=True)
    (aus / "erledigt").mkdir(parents=True, exist_ok=True)
    for name, geraete in offen.items():
        erledigt = {
            g["url"]: [[list(w), kasten] for w, kasten in sorted(g["belegt"].items())]
            for g in geraete
            if g["belegt"]
        }
        (aus / "erledigt" / f"{slug(name)}.json").write_text(
            json.dumps(erledigt, ensure_ascii=False, indent=1) + "\n"
        )
    for t in teile:
        liste = {k_: vorlage[t["name"]][k_] for k_ in ("anbieter", "start", "datum")}
        liste["geraete"] = t["geraete"]
        datei = aus / "listen" / f"{t['slug']}-{t['teilname']}.json"
        datei.write_text(json.dumps(liste, ensure_ascii=False, indent=1) + "\n")
    last = {w: sum(t["minuten"] for t in teile if t["bahn"] == w) for w in MODELL}
    ergebnis = {
        "nachtlauf": nachtlauf,
        "kennzahlen": k,
        "ziel_minuten": ZIEL_MINUTEN,
        "offen": {n: len(g) for n, g in offen.items()},
        "last_minuten": {w: round(m / GLEICHZEITIG) for w, m in last.items()},
        "teile": teile,
    }
    text = json.dumps(ergebnis, ensure_ascii=False, indent=1)
    (aus / "plan.json").write_text(text + "\n")
    return ergebnis


def matrix(ergebnis: dict) -> str:
    felder = ("name", "slug", "teil", "teilname", "modell")
    zeilen = []
    for wer in MODELL:
        auswahl = [
            {f: t[f] for f in felder} for t in ergebnis["teile"] if t["bahn"] == wer
        ]
        zeilen.append(f"{wer}={json.dumps(auswahl, ensure_ascii=False)}")
    return "\n".join(zeilen)


def _job_zeilen(rest_wurzel: Path) -> list[str]:
    zeilen = [
        "| Job | Modell | Minuten | KI-Antworten | je Minute | besetzt | unbrauchbar "
        "| Geräte | Soll | geklickt | schon belegt | belegt |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    je: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0])
    for d in sorted(p for p in rest_wurzel.iterdir() if (p / "job.json").exists()):
        job = _json(d / "job.json")
        daten = sorted(d.glob("daten/*/*.json"))
        e = _json(daten[-1]) if daten else {}
        ki = e.get("ki") or {}
        antworten = sum((ki.get("antworten") or {}).values())
        minuten = job.get("sekunden", 0) / 60
        g = e.get("geraete") or []
        k = [x for y in g for x in y.get("kombinationen") or []]
        belegt = sum(bool(x.get("belegt")) for x in k)
        wer = bahn(job.get("modell", "")).capitalize()
        je[wer][0] += antworten
        je[wer][1] += minuten
        je[wer][2] += belegt
        zeilen.append(
            f"| {d.name} | {wer} {ki.get('antworten', {})} | {minuten:.1f} | "
            f"{antworten} | {antworten / minuten if minuten else 0:.2f} | "
            f"{sum((ki.get('besetzt') or {}).values())} | "
            f"{', '.join(ki.get('unbrauchbar') or {}) or '–'} | {len(g)} | "
            f"{sum(y.get('soll', 0) for y in g)} | "
            f"{sum(bool(x.get('geklickt')) for x in k)} | "
            f"{sum(int(y.get('schon_belegt') or 0) for y in g)} | {belegt} |"
        )
    zeilen += [
        "",
        "| Schlüssel | KI-Antworten | Job-Minuten | je Job und Minute "
        "| je Schlüssel und Minute (3 Jobs) | belegt |",
        "|---|---|---|---|---|---|",
    ]
    for wer, (a, m, b) in sorted(je.items()):
        zeilen.append(
            f"| {wer} | {a} | {m:.0f} | {a / m if m else 0:.2f} | "
            f"{GLEICHZEITIG * a / m if m else 0:.2f} | {b} |"
        )
    return zeilen


def vollstaendigkeit(nacht: Path, rest_wurzel: Path) -> list[dict]:
    """Je Anbieter Geräte gefunden / durchgeklickt / Kombinationen soll / belegt,
    für den Nachtlauf allein und zusammen mit dem Restlauf. Soll ist erst nach
    Frage A bekannt; ein nie geöffnetes Gerät zählt dort 0."""
    nachts = geraete_je_url(nacht, "teil_*/daten/*/*.json")
    rests = geraete_je_url(rest_wurzel, "*/daten/*/*.json")
    zeilen = []
    for name, liste in sorted(listen(nacht).items(), key=lambda x: x[0].lower()):
        z = {"anbieter": name, "gefunden": len(liste.get("geraete") or [])}
        for art in ("nacht", "zusammen"):
            z[art] = {"durchgeklickt": 0, "soll": 0, "belegt": 0}
        for url in liste.get("geraete") or []:
            n = nachts.get(name, {}).get(url)
            r = rests.get(name, {}).get(url)
            soll_n = (n or {}).get("soll") or 0
            z["nacht"]["durchgeklickt"] += vollstaendig(n)
            z["nacht"]["soll"] += soll_n
            z["nacht"]["belegt"] += len(belegte(n))
            soll = (r or {}).get("soll") or soll_n
            beide = belegte(n) | belegte(r)
            z["zusammen"]["durchgeklickt"] += vollstaendig(n) or vollstaendig(r)
            z["zusammen"]["soll"] += soll
            z["zusammen"]["belegt"] += min(len(beide), soll) if soll else len(beide)
        zeilen.append(z)
    return zeilen


def messung(nacht: Path, rest_wurzel: Path, plan_daten: dict) -> str:
    voll = vollstaendigkeit(nacht, rest_wurzel)
    zeilen = [
        f"Restlauf auf Nachtlauf `{plan_daten.get('nachtlauf', '?')}`: "
        f"{len(plan_daten.get('teile') or [])} Teile, "
        f"{sum((plan_daten.get('offen') or {}).values())} offene Geräte.",
        "",
        *_job_zeilen(rest_wurzel),
        "",
        "Vollständigkeit je Anbieter (Nachtlauf → zusammen mit Restlauf; soll erst "
        "nach dem Öffnen bekannt)",
        "",
        "| Anbieter | Geräte gefunden | durchgeklickt | Kombinationen soll | belegt |",
        "|---|---|---|---|---|",
    ]
    summe = {"gefunden": 0, "nacht": defaultdict(int), "zusammen": defaultdict(int)}
    for z in [*voll, None]:
        if z is None:
            z = {"anbieter": "**Summe**", **summe}
        else:
            summe["gefunden"] += z["gefunden"]
            for art in ("nacht", "zusammen"):
                for f, v in z[art].items():
                    summe[art][f] += v
        n, b = z["nacht"], z["zusammen"]
        zeilen.append(
            f"| {z['anbieter']} | {z['gefunden']} | {n['durchgeklickt']} → "
            f"{b['durchgeklickt']} | {n['soll']} → {b['soll']} | "
            f"{n['belegt']} → {b['belegt']} |"
        )
    return "\n".join(zeilen) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    unter = ap.add_subparsers(dest="was", required=True)
    p = unter.add_parser("plan")
    p.add_argument("--nachtlauf", required=True, type=Path)
    p.add_argument("--aus", required=True, type=Path)
    p.add_argument("--commit", default="", help="Commit des Nachtlaufs (Protokoll)")
    m = unter.add_parser("messung")
    m.add_argument("--nachtlauf", required=True, type=Path)
    m.add_argument("--rest", required=True, type=Path)
    m.add_argument("--plan", required=True, type=Path)
    args = ap.parse_args(argv)
    if args.was == "plan":
        print(matrix(plan(args.nachtlauf, args.aus, args.commit)))
    else:
        args.rest.mkdir(parents=True, exist_ok=True)
        print(messung(args.nachtlauf, args.rest, _json(args.plan)), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
