"""o2-Nachmessung: offene Anschlusspreise und Tarifpreise Monat 25-36
je Buendel an seiner eigenen Seite messen.

Befund (Probe 08.12.2026): Die Detailseite mit gewaehltem Tarif nennt in
ihrer Preiszusammenfassung den BERECHNETEN Anschlusspreis fuer genau diesen
Tarif (Pixel 11 Pro Fold / Unlimited L Plus: 0,00 EUR, in der Tabelle eine
Luecke; / on Demand M Plus: 39,99 EUR, bestaetigt den Tabellenwert). Der
abgeleitete Satz kann ihn nicht wissen, weil die Fussnote nur den
Listenpreis nennt und eine Geraeteaktion ihn senken oder heben kann
(`o2_anschluss`). Darum: je offener Zeile ihre eigene Seite abrufen und
den gemessenen Wert nur uebernehmen, wenn das Angebot uebereinstimmt
(`geraete_o2_anschluss.bestaetigt`).

Monat 25-36: Die Phase steht nur, wo die Tarif-Konfiguration die
Ratenzahl traegt (`...-hwv-36m-...`, Regel in `ratenlaufzeit.py`, Tests
in `test_geraete_phasen_ratenlaufzeit.py`) oder die Preiszusammenfassung
einen Preis "ab dem X. Monat" nennt (`phasen_aus_preiszeilen`). Wo beides
fehlt, bleibt die Luecke - mit dem Beleg je Zeile in der Fortschrittsdatei.

Gemessen wird jede offene Zeile ohne gueltige Messung (08.12.2026):
Adressen mit "widerspricht" (Seite nannte ein anderes Angebot, meist
weil der Shop den Preis seit dem Tabellenbau geaendert hat), "fehler"
oder "nicht_gelesen" und neue Adressen werden neu abgerufen. Adressen
mit "gemessen" aus dem heutigen Lauf behalten ihren Wert: Die frische
Tabelle stimmt auf allen 52 pruefbaren widerspricht-Adressen mit der
Mittags-Messung ueberein (Rate, Anzahlung, Tarif, Laufzeit, Slug) - der
Shop hat sich seit der Messung nicht geaendert. Die Fortschrittsdatei
behaelt die alten Eintraege als Verlauf; es zaehlt jeweils der neueste
je Adresse.

Young-Zeilen tragen keinen Tarif-Parameter in ihrer Adresse: Die Seite
zeigt sonst ihr Standard-Angebot, die Messung widerspricht und nichts
wird uebernommen (08.12.2026: die 10 Young-S-Zeilen). Darum wird eine
offene Young-Zeile mit ihrer Young-Gruppe und ihrem Tarif gemessen
(``zielgruppe=studenten&tarif=<tarif_id>``); die gemessene Adresse steht
als ``mess_url`` im Eintrag, der Eintrag selbst unter der Adresse der
Zeile. Die Messung muss das Angebot der Zeile bestaetigen (Rate,
Anzahlung, Tarif, Laufzeit, Slug), sonst bleibt die Luecke.

Abrufe: ehrliche Kennung, robots.txt und Besuchszeit ueber die
Abrufschleuse des Repos (rate_limit 2 s je o2-Abruf), kein Umgehen von
Bot-Schutz (403/Captcha heisst abbrechen und melden). Schutzantwort
bricht den Lauf ab. Der Lauf schreibt nur nach outputs/poc-daten/teile/,
nie nach data/ oder site/.

Fortschritt steht in `o2_nachmessung.jsonl` (eine Zeile je abgerufener
Adresse); ein Neustart ueberspringt, was schon steht. Am Ende schreibt
der Lauf o2.csv und o2.json neu (nur geaenderte Zeilen neu gerechnet).

Start im Repo-Wurzelverzeichnis:
    NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \\
        POC_CA_BUNDLE=/run/hatch/egress-tls/ca-bundle.pem \\
        ~/workspace/telco-radar/venv/bin/python \\
        outputs/poc-daten/teile/o2_nachmessen.py
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402

from telco_radar.collect.geraete import o2  # noqa: E402
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler, _gleich  # noqa: E402
from telco_radar.collect.geraete.ratenlaufzeit import (  # noqa: E402
    konfiguration,
    o2_phasen,
    phasen_aus_preiszeilen,
)
from telco_radar.collect.http import SchutzAntwort  # noqa: E402
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter  # noqa: E402
from telco_radar.geraete_o2_anschluss import bestaetigt  # noqa: E402
from telco_radar.tarif_model import buendelphasen_aus  # noqa: E402
from telco_radar.tco_kosten import kosten_ueber  # noqa: E402
from telco_radar.tco_model import Buendel  # noqa: E402

# Nur auf dem Testrechner: Der Ausgangs-Proxy legt sein eigenes Zertifikat
# dazwischen (siehe o2_lauf.py).
if os.environ.get("POC_CA_BUNDLE"):
    from telco_radar.collect import http as http_mod

    _BUENDEL = os.environ["POC_CA_BUNDLE"]
    http_mod._ca_bundle = lambda: _BUENDEL  # noqa: SLF001 - nur PoC-Lauf

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("o2-nachmessen")

HEUTE = datetime.now(timezone.utc).strftime("%Y-%m-%d")
AUSGABE = ROOT / "outputs" / "poc-daten" / "teile"
FORTSCHRITT = AUSGABE / "o2_nachmessung.jsonl"
BERICHT = AUSGABE / "o2.json"

SPALTEN = [
    "anbieter", "geraet", "speicher_gb", "farbe", "sku_id", "tarif_name",
    "tarif_id", "netz", "kundengruppe", "zahlweise", "laufzeit_monate",
    "tarif_bindung_monate", "tarif_monatlich", "tarif_listenpreis",
    "tarif_phasen", "geraet_zuzahlung", "geraet_monatsrate", "anschlusspreis",
    "gesamtkosten_eur", "zeitraum_monate", "monatlich_schnitt_eur", "luecke",
    "aktionen", "quelle_url", "abgerufen_am",
]


def lade_quellen() -> dict:
    with open(ROOT / "config" / "geraete_quellen.yaml", encoding="utf-8") as f:
        return {a["name"]: a for a in yaml.safe_load(f)["anbieter"]}


def lade_http_cfg() -> dict:
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f).get("http", {})


def uhr() -> datetime:
    return datetime.now(timezone.utc)


def _zahl(text):
    if text is None or str(text).strip() == "":
        return None
    try:
        return float(str(text).replace(",", "."))
    except ValueError:
        return None


def _ganz(text):
    wert = _zahl(text)
    return int(wert) if wert is not None else None


def phasen_aus_text(text: str, quelle_url: str) -> list[dict]:
    """Die Phasen einer Tabellenzeile ("Monat 1-36: 29.99") als Rohsaetze.

    Der Beleg steht in der Tabelle nicht mehr; er zeigt auf die Seite, an
    der die Phase gemessen wurde (die Quelladresse der Zeile). Die
    Rechnung braucht nur Monate und Betrag; der Beleg geht in die
    Fortschrittsdatei, wo eine neue Phase gemessen wird."""
    _PHASE_RE = re.compile(
        r"Monat\s+(\d+)-(\d+|offen):\s*(\d+(?:[.,]\d+)?)"
    )
    out = []
    for m in _PHASE_RE.finditer(text or ""):
        out.append(
            {
                "von_monat": int(m.group(1)),
                "bis_monat": None if m.group(2) == "offen" else int(m.group(2)),
                "betrag": float(m.group(3).replace(",", ".")),
                "beleg": f"o2.csv: {quelle_url}",
            }
        )
    return out


def buendel_aus_csv_zeile(zeile: dict) -> Buendel:
    """Eine Tabellenzeile wird wieder ein Buendel fuer die Rechnung.

    Aktionen gehen nicht in die Summe ein (`kosten_ueber` liest keine
    Aktion); sie stehen nur in der Tabelle und bleiben dort unveraendert.
    """
    return Buendel(
        sku_id=str(zeile.get("sku_id") or ""),
        anbieter="o2",
        tarif_name=str(zeile.get("tarif_name") or ""),
        tarif_id=str(zeile.get("tarif_id") or ""),
        tarif_monatlich=_zahl(zeile.get("tarif_monatlich")),
        tarif_listenpreis=_zahl(zeile.get("tarif_listenpreis")),
        tarif_bindung_monate=_ganz(zeile.get("tarif_bindung_monate")),
        geraet_zuzahlung=_zahl(zeile.get("geraet_zuzahlung")),
        geraet_monatsrate=_zahl(zeile.get("geraet_monatsrate")),
        laufzeit_monate=_ganz(zeile.get("laufzeit_monate")),
        anschlusspreis=_zahl(zeile.get("anschlusspreis")),
        tarif_phasen=buendelphasen_aus(
            phasen_aus_text(
                zeile.get("tarif_phasen") or "", str(zeile.get("quelle_url") or "")
            )
        ),
        aktionen=[],
        quelle_url=str(zeile.get("quelle_url") or ""),
        abgerufen_am=HEUTE,
        herleitung="",
        kundengruppe=str(zeile.get("kundengruppe") or "") or None,
    )


def phasen_text(phasen: list[dict]) -> str:
    teile = []
    for p in phasen:
        ende = p["bis_monat"] if p.get("bis_monat") is not None else "offen"
        teile.append(f"Monat {p['von_monat']}-{ende}: {float(p['betrag']):.2f}")
    return "; ".join(teile)


def zeile_neu_rechnen(zeile: dict) -> dict:
    """Gesamtkosten, Zeitraum, Monatsschnitt und Luecke einer Zeile neu."""
    buendel = buendel_aus_csv_zeile(zeile)
    kosten = kosten_ueber(buendel)
    zahlweise = zeile.get("zahlweise") or ""
    if buendel.geraet_monatsrate is None and buendel.laufzeit_monate is None:
        zahlweise = "Einmalzahlung mit Tarif"
    elif buendel.geraet_monatsrate is not None:
        zahlweise = f"Raten {buendel.laufzeit_monate} Monate"
    neu = dict(zeile)
    neu["zahlweise"] = zahlweise
    neu["gesamtkosten_eur"] = (
        f"{kosten.gesamt:.2f}" if kosten.gesamt is not None else ""
    )
    neu["zeitraum_monate"] = str(kosten.monate) if kosten.monate is not None else ""
    neu["monatlich_schnitt_eur"] = (
        f"{kosten.monatlich:.2f}" if kosten.monatlich is not None else ""
    )
    neu["luecke"] = "; ".join(kosten.luecken)
    neu["abgerufen_am"] = HEUTE
    return neu


def mess_adresse(zeile: dict) -> str:
    """Die Seite, die genau das Angebot dieser Zeile zeigt.

    Young-Zeilen eines Geraets teilen sich eine ``quelle_url`` ohne Tarif;
    dort zeigt der Shop sein Standard-Angebot. Gemessen wird deshalb mit
    der Young-Gruppe und dem Tarif der Zeile."""
    url = zeile.get("quelle_url") or ""
    if not url or (zeile.get("kundengruppe") or "").lower() != "young" \
            or "&tarif=" in url or "?tarif=" in url:
        return url
    url = url.replace("zielgruppe=privatkunden", "zielgruppe=studenten")
    return f"{url}&tarif={zeile.get('tarif_id') or ''}"


def lade_fortschritt() -> dict:
    """Die letzte Messung je gemessener Seite (``mess_adresse``)."""
    out = {}
    if FORTSCHRITT.exists():
        with open(FORTSCHRITT, encoding="utf-8") as f:
            for zeile in f:
                try:
                    eintrag = json.loads(zeile)
                except json.JSONDecodeError:
                    continue
                out[eintrag.get("mess_url") or eintrag["url"]] = eintrag
    return out


def main() -> int:
    http_cfg = lade_http_cfg()
    quellen = lade_quellen()
    roh = hole_fabrik(http_cfg)
    anbieter = SimpleNamespace(
        user_agent=(quellen["o2"].get("user_agent") or "").strip(),
        rate_limit_sekunden=float(quellen["o2"].get("rate_limit_sekunden") or 0.0),
    )
    hole = hole_fuer_anbieter(roh, anbieter, uhr)
    fortschritt = lade_fortschritt()
    print(f"o2-Nachmessung: {len(fortschritt)} Adressen schon gemessen", flush=True)

    with open(AUSGABE / "o2.csv", newline="", encoding="utf-8") as f:
        zeilen = list(csv.DictReader(f))
    offen = [
        z
        for z in zeilen
        if "Anschlusspreis" in (z.get("luecke") or "")
        or "Tarifgrundpreis Monat 25" in (z.get("luecke") or "")
    ]
    zeile_je_adresse = {mess_adresse(z): z for z in offen if z.get("quelle_url")}
    adressen = sorted(zeile_je_adresse)
    # Neu gemessen wird jede offene Adresse ohne gueltige Messung: die
    # "widerspricht"-Adressen (Shop hat den Preis geaendert), Fehler und
    # neue Adressen. "gemessen"-Eintraege von heute bleiben stehen (s.
    # Modulkopf: die frische Tabelle stimmt mit ihnen ueberein).
    neu_adressen = [
        u for u in adressen
        if (fortschritt.get(u) or {}).get("status") != "gemessen"
    ]
    print(
        f"o2-Nachmessung: {len(offen)} offene Zeilen, {len(adressen)} Adressen, "
        f"{len(neu_adressen)} neu zu messen",
        flush=True,
    )

    # Selbstpruefung: eine unveraenderte Zeile muss dieselbe Summe geben.
    probe = next((z for z in zeilen if not (z.get("luecke") or "")), None)
    if probe is not None:
        neu = zeile_neu_rechnen(dict(probe))
        if neu["gesamtkosten_eur"] != probe["gesamtkosten_eur"]:
            print(
                "SELBSTPRUEFUNG FEHLGESCHLAGEN: "
                f"{probe['geraet']} {probe['tarif_name']}: "
                f"{probe['gesamtkosten_eur']} -> {neu['gesamtkosten_eur']}",
                flush=True,
            )
            return 1
        print("Selbstpruefung: unveraenderte Zeile rechnet gleich", flush=True)

    zaehler = {"gemessen": 0, "widerspricht": 0, "nicht_gelesen": 0, "fehler": 0}
    schutz = False
    with open(FORTSCHRITT, "a", encoding="utf-8") as protokoll:
        for i, mess_url in enumerate(neu_adressen, 1):
            # Angebot der Zeile, die diese Seite bestaetigen muss.
            zeile = zeile_je_adresse[mess_url]
            url = zeile["quelle_url"]
            try:
                status, text = hole(mess_url)
            except SchutzAntwort as exc:
                print(f"SCHUTZANTWORT bei {mess_url}: {exc} - Lauf bricht ab", flush=True)
                schutz = True
                break
            except Exception as exc:  # noqa: BLE001 - Grund nennen, weiter
                eintrag = {"url": url, "status": "fehler", "grund": f"{type(exc).__name__}: {exc}"}
                protokoll.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
                protokoll.flush()
                fortschritt[mess_url] = eintrag
                zaehler["fehler"] += 1
                continue
            if not 200 <= status < 300:
                eintrag = {"url": url, "status": "fehler", "grund": f"HTTP {status}"}
                protokoll.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
                protokoll.flush()
                fortschritt[mess_url] = eintrag
                zaehler["fehler"] += 1
                continue
            try:
                pv = o2.lies_konfiguration(text)
                g = o2._gemessen(pv)
            except GeraeteAbrufFehler as exc:
                eintrag = {"url": url, "status": "nicht_gelesen", "grund": str(exc)}
                protokoll.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
                protokoll.flush()
                fortschritt[mess_url] = eintrag
                zaehler["nicht_gelesen"] += 1
                continue
            if g is None:
                eintrag = {"url": url, "status": "nicht_gelesen", "grund": "kein gemessener Satz"}
                protokoll.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
                protokoll.flush()
                fortschritt[mess_url] = eintrag
                zaehler["nicht_gelesen"] += 1
                continue
            # Angebot der Zeile, das die Messung bestaetigen muss.
            kandidat = SimpleNamespace(
                tarif_id=str(zeile.get("tarif_id") or ""),
                laufzeit_monate=_ganz(zeile.get("laufzeit_monate")),
                geraet_monatsrate=_zahl(zeile.get("geraet_monatsrate")),
                geraet_zuzahlung=_zahl(zeile.get("geraet_zuzahlung")),
                tarif_monatlich=_zahl(zeile.get("tarif_monatlich")),
            )
            if not bestaetigt(kandidat, g):
                eintrag = {
                    "url": url, "status": "widerspricht",
                    "grund": "Seite nennt anderes Angebot",
                    "gemessen": {k: g[k] for k in ("angebot", "laufzeit", "rate", "tarif_rate", "anzahlung", "anschluss", "slug")},
                    **({"mess_url": mess_url} if mess_url != url else {}),
                }
                protokoll.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
                protokoll.flush()
                fortschritt[mess_url] = eintrag
                zaehler["widerspricht"] += 1
                continue
            optionen = o2.angebotene(pv, {})
            gewaehlt = [o for o in optionen if isinstance(o, dict) and o.get("selected")]
            link = o2._link(gewaehlt[0]) if gewaehlt else ""
            teile = konfiguration(link)
            tarif_cfg = teile.get("tariff", "")
            ratenzahl = None
            import re as _re

            m = _re.search(r"-hwv-(\d+)m-", tarif_cfg)
            if m:
                ratenzahl = int(m.group(1))
            phasen = o2_phasen(pv, link, g, g["tarif_rate"], {}, gemessen=True)
            spaeter = []
            try:
                from telco_radar.collect.geraete.ratenlaufzeit import _spaeterer_preis

                spaeter = _spaeterer_preis(pv)
            except Exception:  # noqa: BLE001 - kein Beleg, weiter
                spaeter = []
            if not phasen and spaeter:
                phasen = phasen_aus_preiszeilen(pv, g["laufzeit"], g["tarif_rate"])
            eintrag = {
                "url": url,
                "status": "gemessen",
                "anschluss": g["anschluss"],
                "tarif_slug": g["slug"],
                "phasen": phasen,
                "phasen_text": phasen_text(phasen),
                "tarif_konfig": tarif_cfg,
                "ratenzahl_in_konfig": ratenzahl,
                "spaeterer_preis": spaeter,
                "gemessen_am": HEUTE,
                **({"mess_url": mess_url} if mess_url != url else {}),
            }
            protokoll.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
            protokoll.flush()
            fortschritt[mess_url] = eintrag
            zaehler["gemessen"] += 1
            if i % 50 == 0:
                print(f"o2-Nachmessung: {i} von {len(neu_adressen)} Adressen ...", flush=True)
    print(f"o2-Nachmessung: Zaehler {zaehler}, Schutz: {schutz}", flush=True)

    # Zeilen neu schreiben: gemessene Werte uebernehmen, Summe neu rechnen.
    geaendert = 0
    for zeile in zeilen:
        eintrag = fortschritt.get(mess_adresse(zeile))
        if not eintrag or eintrag.get("status") != "gemessen":
            continue
        # Eine Messung gilt nur fuer den Tarif, fuer den sie genommen wurde:
        # Young-Adressen teilen sich eine URL je Geraet und Ratenlaufzeit,
        # die Messung (mess_url) nennt aber genau einen Tarif. Ohne diese
        # Pruefung bekamen am 08.12.2026 alle 60 Young-Zeilen den Anschluss
        # des Young-S-Tarifs (39,99 Euro statt 0,00 Euro bei 50 Zeilen).
        slug = eintrag.get("tarif_slug")
        if slug and zeile.get("tarif_id") != slug:
            continue
        alt_anschluss = zeile.get("anschlusspreis") or ""
        alt_phasen = zeile.get("tarif_phasen") or ""
        neu_anschluss = eintrag["anschluss"]
        neu_phasen = eintrag.get("phasen_text") or ""
        if neu_anschluss is not None:
            zeile["anschlusspreis"] = f"{float(neu_anschluss):.2f}"
        if neu_phasen:
            zeile["tarif_phasen"] = neu_phasen
        if zeile["anschlusspreis"] != alt_anschluss or zeile["tarif_phasen"] != alt_phasen:
            zeile.update(zeile_neu_rechnen(zeile))
            geaendert += 1
    with open(AUSGABE / "o2.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    mit_summe = sum(1 for z in zeilen if (z.get("gesamtkosten_eur") or "").strip())
    luecken: dict[str, int] = {}
    for z in zeilen:
        for grund in (z.get("luecke") or "").split("; "):
            if grund:
                luecken[grund] = luecken.get(grund, 0) + 1
    modelle = {z["geraet"] for z in zeilen}
    # Das Soll, die Young-Zaehler und die Pruefungen kommen aus dem Lauf
    # (o2_lauf.py) - sie bleiben stehen, nur die Tabellenwerte werden neu
    # gezaehlt. Das Soll steht nie als feste Zahl hier.
    alt_bericht: dict = {}
    if BERICHT.exists():
        try:
            alt_bericht = json.loads(BERICHT.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            alt_bericht = {}
    bericht = dict(alt_bericht)
    bericht.update({
        "anbieter": "o2",
        "modelle_gelesen": len(modelle),
        "zeilen": len(zeilen),
        "zeilen_mit_gesamtkosten": mit_summe,
        "luecken": luecken,
        "fehler": (["Schutzantwort, Lauf abgebrochen"] if schutz else []),
        "nachmessung": {
            "gemessen_am": HEUTE,
            "adressen_gemessen": len(neu_adressen),
            "zaehler": zaehler,
        },
    })
    if "modelle_soll" not in bericht:
        bericht["modelle_soll"] = len(modelle)
    with open(BERICHT, "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(
        f"o2: {len(modelle)} Modelle, {len(zeilen)} Zeilen, {mit_summe} mit "
        f"Gesamtkosten, {geaendert} Zeilen geaendert",
        flush=True,
    )
    print(f"geschrieben: {AUSGABE / 'o2.csv'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
