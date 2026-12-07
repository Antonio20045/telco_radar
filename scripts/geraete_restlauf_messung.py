"""Messung nach dem Restlauf der Gerätemethode: MESSUNG.md je Job und
VOLLSTAENDIGKEIT.md je Anbieter gegen die Zählbasis aus dem Gegencheck
(``config/geraete_restlauf.yaml``), Nachtlauf und Restlauf zusammen.

    python3 scripts/geraete_restlauf_messung.py --nachtlauf N --rest R --plan P
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

try:
    from scripts.geraete_restlauf_daten import (
        belegte,
        geraete_je_url,
        konfig,
        lies_json,
        listen,
        vollstaendig,
    )
except ImportError:
    from geraete_restlauf_daten import (
        belegte,
        geraete_je_url,
        konfig,
        lies_json,
        listen,
        vollstaendig,
    )


def _job_zeilen(rest_wurzel: Path) -> list[str]:
    zeilen = [
        "| Job | Modell | Minuten | KI-Antworten | je Minute | besetzt | unbrauchbar "
        "| Geräte | Soll | geklickt | schon belegt | belegt | KI-Ausfall |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    je: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0])
    for d in sorted(p for p in rest_wurzel.iterdir() if (p / "job.json").exists()):
        job = lies_json(d / "job.json")
        daten = sorted(d.glob("daten/*/*.json"))
        e = lies_json(daten[-1]) if daten else {}
        ki = e.get("ki") or {}
        antworten = sum((ki.get("antworten") or {}).values())
        minuten = job.get("sekunden", 0) / 60
        g = e.get("geraete") or []
        k = [x for y in g for x in y.get("kombinationen") or []]
        belegt = sum(bool(x.get("belegt")) for x in k)
        wer = job.get("modell", "?").split(":")[0]
        je[wer][0] += antworten
        je[wer][1] += minuten
        je[wer][2] += belegt
        ausfall = sum(1 for y in g if y.get("fehler") == "ki_ausfall")
        zeilen.append(
            f"| {d.name} | {wer} {ki.get('antworten', {})} | {minuten:.1f} | "
            f"{antworten} | {antworten / minuten if minuten else 0:.2f} | "
            f"{sum((ki.get('besetzt') or {}).values())} | "
            f"{', '.join(ki.get('unbrauchbar') or {}) or '–'} | {len(g)} | "
            f"{sum(y.get('soll', 0) for y in g)} | "
            f"{sum(bool(x.get('geklickt')) for x in k)} | "
            f"{sum(int(y.get('schon_belegt') or 0) for y in g)} | {belegt} | "
            f"{ausfall} |"
            + (f" {job['ausgelassen']}" if job.get("ausgelassen") else "")
        )
    zeilen += [
        "",
        "| Schlüssel | KI-Antworten | Job-Minuten | je Job und Minute | belegt |",
        "|---|---|---|---|---|",
    ]
    for wer, (a, m, b) in sorted(je.items()):
        zeilen.append(f"| {wer} | {a} | {m:.0f} | {a / m if m else 0:.2f} | {b} |")
    return zeilen


def vollstaendigkeit(
    nacht: Path, rest_wurzel: Path, plan_daten: dict | None = None
) -> list[dict]:
    """Je Anbieter Geräte gefunden / durchgeklickt / Kombinationen soll / belegt /
    KI-Ausfall, für den Nachtlauf allein und zusammen mit dem Restlauf, auf der
    Liste des Plans (ergänzt). Soll ist erst nach Frage A bekannt; ein nie
    geöffnetes Gerät zählt dort 0. Anbieter unter ``neu`` zählen nur den Restlauf."""
    plan_daten = plan_daten or {}
    k = konfig()
    neu = set(k.get("neu") or [])
    nachts = geraete_je_url(nacht, "teil_*/daten/*/*.json")
    rests = geraete_je_url(rest_wurzel, "*/daten/*/*.json")
    plan_listen = plan_daten.get("listen") or {
        n: d.get("geraete") or [] for n, d in listen(nacht).items()
    }
    zeilen = []
    for name, urls in sorted(plan_listen.items(), key=lambda x: x[0].lower()):
        z: dict = {"anbieter": name, "gefunden": len(urls)}
        for art in ("nacht", "zusammen"):
            z[art] = {"durchgeklickt": 0, "soll": 0, "belegt": 0, "ki_ausfall": 0}
        for url in urls:
            n = None if name in neu else nachts.get(name, {}).get(url)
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
            z["zusammen"]["ki_ausfall"] += (r or {}).get("fehler") == "ki_ausfall"
        zeilen.append(z)
    return zeilen


def messung(nacht: Path, rest_wurzel: Path, plan_daten: dict) -> str:
    """MESSUNG.md: je Job Antworten, Schlüssel, Klicks, Belege, KI-Ausfälle."""
    zeilen = [
        f"Restlauf auf Nachtlauf `{plan_daten.get('nachtlauf', '?')}`: "
        f"{len(plan_daten.get('teile') or [])} Teile, "
        f"{sum((plan_daten.get('offen') or {}).values())} offene Geräte, "
        f"Schlüssel {plan_daten.get('schluessel', '?')}.",
        "",
        *_job_zeilen(rest_wurzel),
    ]
    return "\n".join(zeilen) + "\n"


def vollstaendigkeit_md(nacht: Path, rest_wurzel: Path, plan_daten: dict) -> str:
    """VOLLSTAENDIGKEIT.md: je Anbieter gegen die Zählbasis (Sitemap oder
    Übersicht laut Gegencheck) und gegen die eigene Liste; Lücken benannt."""
    basis = konfig().get("zaehlbasis") or {}
    voll = vollstaendigkeit(nacht, rest_wurzel, plan_daten)
    zeilen = [
        "Vollständigkeit je Anbieter (Nachtlauf → zusammen mit Restlauf). Zählbasis: "
        "Modelle laut Gegencheck 07.12.2026; Geräteseiten der Liste können Farben "
        "oder Speicher einzeln führen.",
        "",
        "| Anbieter | Zählbasis (Modelle) | Geräteseiten Liste | durchgeklickt "
        "| Kombinationen soll | belegt | KI-Ausfall |",
        "|---|---|---|---|---|---|---|",
    ]
    summe = {"gefunden": 0, "nacht": defaultdict(int), "zusammen": defaultdict(int)}
    for z in [*voll, None]:
        if z is None:
            z = {"anbieter": "**Summe**", **summe}
            zahl = "–"
        else:
            summe["gefunden"] += z["gefunden"]
            for art in ("nacht", "zusammen"):
                for f, v in z[art].items():
                    summe[art][f] += v
            b = basis.get(z["anbieter"])
            zahl = f"{b[0]} ({b[1]})" if b and b[0] is not None else "nicht prüfbar"
        n, b2 = z["nacht"], z["zusammen"]
        zeilen.append(
            f"| {z['anbieter']} | {zahl} | {z['gefunden']} | {n['durchgeklickt']} → "
            f"{b2['durchgeklickt']} | {n['soll']} → {b2['soll']} | "
            f"{n['belegt']} → {b2['belegt']} | {b2['ki_ausfall']} |"
        )
    luecken = plan_daten.get("luecken") or []
    zeilen += ["", f"Nicht gelaufen (Lücke): {len(luecken)} Teile"]
    zeilen += [
        f"- {t['name']} {t['teilname']}: {len(t['geraete'])} Geräte, {t['grund']}"
        for t in luecken
    ]
    nl = {n: u for n, u in (plan_daten.get("nicht_lieferbar") or {}).items() if u}
    for name, urls in nl.items():
        zeilen.append(f"- {name}: {len(urls)} nicht lieferbar, nicht gezählt")
    return "\n".join(zeilen) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Schreibt MESSUNG.md und VOLLSTAENDIGKEIT.md in den Restlauf-Ordner."""
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--nachtlauf", required=True, type=Path)
    ap.add_argument("--rest", required=True, type=Path)
    ap.add_argument("--plan", required=True, type=Path)
    args = ap.parse_args(argv)
    args.rest.mkdir(parents=True, exist_ok=True)
    plan_daten = lies_json(args.plan)
    (args.rest / "MESSUNG.md").write_text(
        messung(args.nachtlauf, args.rest, plan_daten)
    )
    text = vollstaendigkeit_md(args.nachtlauf, args.rest, plan_daten)
    (args.rest / "VOLLSTAENDIGKEIT.md").write_text(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
