"""Restlauf der Gerätemethode: Schlüsselprobe, Plan aus dem Nachtlauf, Messung.

``schluessel`` fragt Kimi einmal je NVIDIA-Schlüssel (``SCHLUESSEL``) und gibt
die brauchbaren aus. Unbrauchbar ist ein Schlüssel, der fehlt oder 401/403/404
meldet; „besetzt“ zählt als brauchbar. Seine Jobs gehen an die übrigen.

``plan`` liest den Nachtlauf (``outputs/messlauf`` auf ``probe/messlauf``): die
Gerätelisten aus ``erkennen_*/liste.json``, ergänzt und bereinigt nach
``config/geraete_restlauf.yaml`` (Gegencheck gegen Sitemaps), und die Teile
``teil_*/daten/*/*.json``. Wiederholt wird jedes Gerät, das nicht vollständig
durchgeklickt ist, keine belegte Kombination hat, ohne Achsen blieb (``{}``) oder
einen Fehler trug; Anbieter unter ``neu`` laufen komplett neu. Schon belegte
Kombinationen stehen je Anbieter in ``erledigt/<slug>.json`` und werden nicht
geklickt. Teile sind auf ``ZIEL_MINUTEN`` geschätzter Arbeit geschnitten
(``ANTWORTEN_JE_MINUTE`` Kimi-Antworten je Job-Minute, Minuten je Kombination
gemessen am Nachtlauf) und werden je Schlüssel auf ``SLOTS`` Plätze verteilt:
Telekom, Vodafone, o2 zuerst, jeder Teil nur, wenn er vor der Frist seines
Schlüssels endet (nvidia braucht der Nachtlauf geraete-methode.yml ab 01:23 UTC
und der Radar um 11:00 UTC; die übrigen sollen deutlich vor 10:30 UTC fertig
sein). nvidia2-4 geben je einen Platz an eine Fenster-Bahn, damit es je
Schlüssel höchstens drei Jobs sind. Anbieter mit robots.txt-Besuchszeit
(``fenster``) laufen in einer eigenen Bahn ab deren Beginn. Was nicht passt,
steht als Lücke im Plan.

Die Messung danach steht in ``geraete_restlauf_messung.py``.

    python3 scripts/geraete_restlauf.py schluessel
    python3 scripts/geraete_restlauf.py plan --nachtlauf N --aus /tmp/restplan \\
        --schluessel '["nvidia", "nvidia3"]' --jetzt 2026-12-07T18:05:00Z
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

try:
    from scripts.geraete_restlauf_daten import (
        belegte,
        geklickt,
        geraete_je_url,
        konfig,
        lies_json,
        listen,
        slug,
        vollstaendig,
        wiederholen,
    )
except ImportError:
    from geraete_restlauf_daten import (
        belegte,
        geklickt,
        geraete_je_url,
        konfig,
        lies_json,
        listen,
        slug,
        vollstaendig,
        wiederholen,
    )

__all__ = ["belegte", "geklickt", "listen", "vollstaendig", "wiederholen"]

KIMI = "moonshotai/kimi-k3.1-pro"
SCHLUESSEL = ("nvidia", "nvidia2", "nvidia3", "nvidia4")
SLOTS = {"nvidia": 3, "nvidia2": 2, "nvidia3": 2, "nvidia4": 2}
FENSTER_SCHLUESSEL = ("nvidia2", "nvidia3", "nvidia4")
FRIST_UTC = {"nvidia": "01:10", "andere": "08:30"}
ANTWORTEN_JE_MINUTE = 0.94
MINDEST_ANTWORTEN = 2
MINUTEN_JE_KOMBINATION = 1.0
KOMBIS_UNBEKANNT = 4
ZIEL_MINUTEN = 200
BUDGET_MINUTEN = 250
RUESTEN_MINUTEN = 8
VORRANG = ("Telekom", "Vodafone", "o2")


def kennzahlen(nacht: Path, ohne: set[str] | frozenset[str] = frozenset()) -> dict:
    """Kimi-Jobs des Nachtlaufs: Antworten je Job-Minute (gemessen, zum Vergleich
    mit dem Richtwert) und Minuten je versuchter Kombination, je Anbieter und als
    Median. Anbieter in ``ohne`` (Nachtlauf ungültig) zählen nicht."""
    antworten = minuten_summe = 0.0
    je_anbieter: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for job_datei in sorted(nacht.glob("teil_*/job.json")):
        job = lies_json(job_datei)
        daten = sorted(job_datei.parent.glob("daten/*/*.json"))
        minuten = job.get("sekunden", 0) / 60
        if not daten or not minuten or not job.get("modell", "").endswith(KIMI):
            continue
        lauf = lies_json(daten[-1])
        antworten += sum(((lauf.get("ki") or {}).get("antworten") or {}).values())
        minuten_summe += minuten
        versucht = sum(len(g.get("kombinationen") or []) for g in lauf["geraete"])
        if versucht and lauf["anbieter"] not in ohne:
            je_anbieter[lauf["anbieter"]][0] += minuten
            je_anbieter[lauf["anbieter"]][1] += versucht
    if not minuten_summe:
        raise RuntimeError("Nachtlauf ohne Kimi-Messung")
    mk = {n: round(m / v, 3) for n, (m, v) in je_anbieter.items()}
    return {
        "antworten_je_minute_gemessen": round(antworten / minuten_summe, 3),
        "antworten_je_minute": ANTWORTEN_JE_MINUTE,
        "minuten_je_kombination": round(
            statistics.median(mk.values()) if mk else MINUTEN_JE_KOMBINATION, 3
        ),
        "je_anbieter": mk,
    }


def kosten(kombis: int, k: dict, name: str = "") -> float:
    """Geschätzte Minuten für ein Gerät: offene Kombinationen mal Minuten je
    Kombination des Anbieters (sonst Median), mindestens Frage A und C."""
    je = (k.get("je_anbieter") or {}).get(name, k["minuten_je_kombination"])
    return max(MINDEST_ANTWORTEN / k["antworten_je_minute"], kombis * je)


def rest(nacht: Path, k: dict | None = None) -> dict[str, list[dict]]:
    """Je Anbieter die Geräte des Restlaufs mit offenen und belegten Kombinationen."""
    k = k or {}
    neu = set(k.get("neu") or [])
    nachts = geraete_je_url(nacht, "teil_*/daten/*/*.json")
    offen: dict[str, list[dict]] = {}
    for name, liste in listen(nacht, k).items():
        if liste.get("fehler"):
            continue
        bekannt = {} if name in neu else nachts.get(name, {})
        typisch = [g["soll"] for g in bekannt.values() if g.get("soll")]
        median = int(statistics.median(typisch)) if typisch else KOMBIS_UNBEKANNT
        offen[name] = []
        for url in liste.get("geraete") or []:
            g = bekannt.get(url)
            if not wiederholen(g):
                continue
            schon = belegte(g)
            soll = (g or {}).get("soll") or median
            offen[name].append(
                {"url": url, "kombis": max(soll - len(schon), 1), "belegt": schon}
            )
    return offen


def _rang(name: str) -> int:
    return VORRANG.index(name) if name in VORRANG else len(VORRANG)


def teile_bilden(offen: dict[str, list[dict]], k: dict) -> list[dict]:
    """Teile je Anbieter, je höchstens ZIEL_MINUTEN, mindestens ein Gerät; Telekom,
    Vodafone und o2 vorne, danach die größten Anbieter."""
    reihe = sorted(
        offen.items(),
        key=lambda x: (_rang(x[0]), -sum(kosten(g["kombis"], k, x[0]) for g in x[1])),
    )
    teile: list[dict] = []
    for name, geraete in reihe:
        noch = list(geraete)
        nr = 0
        while noch:
            teil: list[str] = []
            minuten = 0.0
            while noch and (
                not teil or minuten + kosten(noch[0]["kombis"], k, name) <= ZIEL_MINUTEN
            ):
                g = noch.pop(0)
                teil.append(g["url"])
                minuten += kosten(g["kombis"], k, name)
            teile.append(
                {
                    "name": name,
                    "slug": slug(name),
                    "teil": "0/1",
                    "teilname": f"r{nr}",
                    "geraete": teil,
                    "minuten": round(minuten),
                }
            )
            nr += 1
    return teile


def naechste(jetzt: datetime, uhrzeit: str) -> datetime:
    """Nächster Zeitpunkt ``HH:MM`` UTC nach ``jetzt``."""
    h, m = (int(x) for x in uhrzeit.split(":"))
    t = jetzt.replace(hour=h, minute=m, second=0, microsecond=0)
    return t if t > jetzt else t + timedelta(days=1)


def bahnen_namen() -> list[str]:
    """Matrix-Namen: je Schlüssel eine Bahn, dazu je Fenster-Schlüssel eine."""
    return [*SCHLUESSEL, *(f"fenster_{s}" for s in FENSTER_SCHLUESSEL)]


def verteilen(
    teile: list[dict], schluessel: list[str], jetzt: datetime, k: dict
) -> dict:
    """Plätze: je Schlüssel SLOTS, bis zu seiner Frist; je Fenster-Schlüssel einer
    für Anbieter mit Besuchszeit, von deren Beginn bis Ende. Jeder Teil (in der
    gegebenen Reihenfolge) kommt auf den Platz seiner Art, der am frühesten frei
    ist und ihn vor dessen Frist beendet; sonst ist er eine Lücke. So laufen je
    Schlüssel höchstens drei Jobs, solange die Schätzung hält."""
    fenster = k.get("fenster") or {}
    plaetze: list[dict] = []
    for s in SCHLUESSEL:
        if s in schluessel:
            frist = naechste(jetzt, FRIST_UTC.get(s, FRIST_UTC["andere"]))
            plaetze += [
                {"bahn": s, "schluessel": s, "frei": jetzt, "frist": frist, "art": ""}
                for _ in range(SLOTS[s])
            ]
    zeiten = sorted({str(z) for z in fenster.values()})
    if len(zeiten) > 1:
        raise ValueError(f"nur eine Besuchszeit je Plan: {zeiten}")
    for zeit in zeiten:
        von, bis = zeit.split("-")
        start = naechste(jetzt, von)
        for s in FENSTER_SCHLUESSEL:
            if s in schluessel:
                plaetze.append(
                    {
                        "bahn": f"fenster_{s}",
                        "schluessel": s,
                        "frei": start,
                        "frist": naechste(start, bis),
                        "art": zeit,
                    }
                )
    bahnen: dict[str, list[dict]] = {b: [] for b in bahnen_namen()}
    luecken: list[dict] = []
    for t in teile:
        dauer = timedelta(minutes=t["minuten"] + RUESTEN_MINUTEN)
        art = str(fenster.get(t["name"], ""))
        frei = [
            p for p in plaetze if p["art"] == art and p["frei"] + dauer <= p["frist"]
        ]
        if not frei:
            grund = f"Besuchszeit {art} UTC voll" if art else "passt vor keiner Frist"
            luecken.append({**t, "grund": grund})
            continue
        p = min(frei, key=lambda x: x["frei"])
        t.update(
            modell=f"{p['schluessel']}:{KIMI}",
            ab=_iso(p["frei"]) if art else "",
            bis=_iso(p["frist"]),
            bahn=p["bahn"],
            start_geplant=_iso(p["frei"]),
        )
        p["frei"] += dauer
        bahnen[p["bahn"]].append(t)
    ende: dict[str, str] = {}
    for p in plaetze:
        if bahnen[p["bahn"]]:
            ende[p["bahn"]] = max(ende.get(p["bahn"], ""), _iso(p["frei"]))
    return {"bahnen": bahnen, "luecken": luecken, "ende_geplant": ende}


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def plan(
    nacht: Path,
    aus: Path,
    nachtlauf: str,
    schluessel: list[str],
    jetzt: datetime,
    k: dict | None = None,
) -> dict:
    """Schreibt listen/, erledigt/ und plan.json; gibt den Plan zurück."""
    k = konfig() if k is None else k
    if not schluessel:
        raise RuntimeError("kein brauchbarer Kimi-Schlüssel")
    zahlen = kennzahlen(nacht, set(k.get("neu") or []))
    offen = rest(nacht, k)
    verteilt = verteilen(teile_bilden(offen, zahlen), schluessel, jetzt, k)
    vorlage = listen(nacht, k)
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
    teile = [t for b in verteilt["bahnen"].values() for t in b]
    for t in teile:
        liste = {k_: vorlage[t["name"]][k_] for k_ in ("anbieter", "start", "datum")}
        liste["geraete"] = t["geraete"]
        datei = aus / "listen" / f"{t['slug']}-{t['teilname']}.json"
        datei.write_text(json.dumps(liste, ensure_ascii=False, indent=1) + "\n")
    ergebnis = {
        "nachtlauf": nachtlauf,
        "jetzt": _iso(jetzt),
        "schluessel": schluessel,
        "kennzahlen": zahlen,
        "ziel_minuten": ZIEL_MINUTEN,
        "offen": {n: len(g) for n, g in offen.items()},
        "listen": {n: d["geraete"] for n, d in vorlage.items()},
        "nicht_lieferbar": {n: d["nicht_lieferbar"] for n, d in vorlage.items()},
        "teile": teile,
        "luecken": verteilt["luecken"],
        "ende_geplant": verteilt["ende_geplant"],
    }
    (aus / "plan.json").write_text(
        json.dumps(ergebnis, ensure_ascii=False, indent=1) + "\n"
    )
    return ergebnis


def matrix(ergebnis: dict) -> str:
    """Je Bahn eine Matrix für ``$GITHUB_OUTPUT``."""
    felder = ("name", "slug", "teil", "teilname", "modell", "ab", "bis")
    zeilen = []
    for bahn in bahnen_namen():
        auswahl = [
            {f: t[f] for f in felder} for t in ergebnis["teile"] if t["bahn"] == bahn
        ]
        zeilen.append(f"{bahn}={json.dumps(auswahl, ensure_ascii=False)}")
    return "\n".join(zeilen)


def schluessel_pruefen(namen: tuple[str, ...] = SCHLUESSEL) -> dict[str, str]:
    """Eine kurze Kimi-Frage je Schlüssel: ``ok``, ``besetzt`` oder der Grund,
    warum er unbrauchbar ist (fehlt, 401/403/404). Nie den Schlüssel selbst."""
    sys.path.insert(0, "src")
    from telco_radar.analyze import llm, llm_frei
    from telco_radar.config import load_config

    settings = load_config(Path(".")).settings
    llm_frei.registrieren(settings.get("frei_anbieter"), settings.get("frei_endpunkte"))
    stand: dict[str, str] = {}
    for s in namen:
        try:
            llm.complete("Antworte nur mit JSON.", '{"ok": true}', f"{s}:{KIMI}", 64)
            stand[s] = "ok"
        except llm.LLMModelUnavailable as fehler:
            stand[s] = f"unbrauchbar: {str(fehler)[:160]}"
        except (RuntimeError, ValueError) as fehler:
            stand[s] = f"besetzt: {str(fehler)[:120]}"
    return stand


def main(argv: list[str] | None = None) -> int:
    """Unterbefehle schluessel und plan."""
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    unter = ap.add_subparsers(dest="was", required=True)
    unter.add_parser("schluessel")
    p = unter.add_parser("plan")
    p.add_argument("--nachtlauf", required=True, type=Path)
    p.add_argument("--aus", required=True, type=Path)
    p.add_argument("--commit", default="", help="Commit des Nachtlaufs (Protokoll)")
    p.add_argument("--schluessel", default=json.dumps(list(SCHLUESSEL)))
    p.add_argument("--jetzt", default="", help="ISO-Zeit UTC, sonst jetzt")
    args = ap.parse_args(argv)
    if args.was == "schluessel":
        stand = schluessel_pruefen()
        for s, z in stand.items():
            print(f"{s}: {z}", file=sys.stderr)
        brauchbar = [s for s, z in stand.items() if not z.startswith("unbrauchbar")]
        print(f"schluessel={json.dumps(brauchbar)}")
    elif args.was == "plan":
        jetzt = (
            datetime.fromisoformat(args.jetzt.replace("Z", "+00:00"))
            if args.jetzt
            else datetime.now(UTC)
        )
        ergebnis = plan(
            args.nachtlauf, args.aus, args.commit, json.loads(args.schluessel), jetzt
        )
        print(matrix(ergebnis))
    return 0


if __name__ == "__main__":
    sys.exit(main())
