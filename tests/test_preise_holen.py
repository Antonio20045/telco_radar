"""Ein Shop, der heute nicht lesbar ist, kostet nur die eigene Aktualität.

Der echte Preislauf läuft in einem Wegwerf-Repo. Seine Rechen-, Zähl- und
Zusammenführskripte sind echt; die Leser und das Tor brauchen Netz und
sind durch kleine Skripte ersetzt, der Seitenbau durch seinen Exit-Code.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
DATEN = Path("outputs") / "poc-daten"
RECHNEN = ("neu_berechnen", "berichte_neu_zaehlen", "zusammenfuehren")
ECHT = ("lesen", "zeilen", *RECHNEN)
LESER = ("vodafone", "o2", "o2_nachmessen", "telekom_browser",
         "congstar", "congstar_einmalzahlung", "tarifwelt")
ANBIETER = {"vodafone": "Vodafone", "o2": "o2", "telekom": "Telekom",
            "congstar": "congstar", "tarifwelt": "Saturn/MediaMarkt · o2-Netz"}
GESTERN, HEUTE = "2026-12-19", "2026-12-20"
ALLE_LESER = ("vodafone", "o2", "telekom_browser --erneut",
              "congstar", "tarifwelt")

# Führt das echte Skript aus, mit dem Wegwerf-Repo als Wurzel.
STARTER = """from importlib.machinery import SourceFileLoader
exec(SourceFileLoader("echt", {pfad!r}).get_code("echt"), globals())
"""
KOPF = """import json, os, sys, time
from pathlib import Path
PLAN = json.loads(os.environ["TEST_PLAN"])
TEILE = Path("outputs", "poc-daten", "teile").resolve()
"""
LESER_ERSATZ = KOPF + """
ich = " ".join([Path(__file__).stem, *sys.argv[1:]])
stamm = ich.split("_")[0]
if ich == PLAN["haengt"]:
    time.sleep(30)
if ich in PLAN["scheitert"]:
    (TEILE / f"{stamm}.csv").write_text("halb geschrieben")
    sys.exit(1)
for endung in ("csv", "json"):
    frisch = TEILE.parents[2] / "frisch" / f"{stamm}.{endung}"
    (TEILE / frisch.name).write_bytes(frisch.read_bytes())
"""
TOR_ERSATZ = KOPF + """
if PLAN["tor"] is None:
    sys.exit(1)
(TEILE.parent / "tor-ergebnis.json").write_text(json.dumps(PLAN["tor"]))
sys.exit(1 if PLAN["tor"]["gescheiterte_anbieter"] else 0)
"""
SEITE_ERSATZ = KOPF + """
Path("seite-gebaut").touch()
sys.exit(PLAN["seite"])
"""
# Alles außer dem Seitenbau kommt aus dem echten Paket.
PAKET = "__path__.append({pfad!r})\n"


def _zeile(stamm, farbe, datum, zuzahlung):
    return dict.fromkeys(
        ("tarif_id", "netz", "tarif_listenpreis", "tarif_phasen",
         "gesamtkosten_eur", "zeitraum_monate", "monatlich_schnitt_eur",
         "luecke", "aktionen"), "") | {
        "anbieter": ANBIETER[stamm], "geraet": "Gerät A",
        "speicher_gb": "256", "farbe": farbe,
        "sku_id": f"geraet-a-256gb-{farbe}", "tarif_name": "Tarif M",
        "kundengruppe": "Standard", "zahlweise": "Raten 24 Monate",
        "laufzeit_monate": "24", "tarif_bindung_monate": "24",
        "tarif_monatlich": "49.95", "geraet_zuzahlung": zuzahlung,
        "geraet_monatsrate": "35.5", "anschlusspreis": "39.95",
        "quelle_url": "https://example.invalid/x", "abgerufen_am": datum,
        # Zusatzspalte, die nur congstar hat.
        **({"geraet_gesamtbetrag": "951.0"} if stamm == "congstar" else {})}


def _schreibe_teil(ordner, stamm, zeilen):
    with open(ordner / f"{stamm}.csv", "w", newline="",
              encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=list(zeilen[0]))
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    (ordner / f"{stamm}.json").write_text(
        json.dumps({"zeilen": len(zeilen), "zaehlbasis": "x"}),
        encoding="utf-8")


def _tabelle(repo):
    with open(repo / DATEN / "tabelle-alle.csv", newline="",
              encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _umgebung(**extra):
    return {k: v for k, v in os.environ.items()
            if not k.startswith("GIT") and k != "PYTHONPATH"} | {
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1",
        "GIT_CONFIG_GLOBAL": os.devnull, **extra}


@pytest.fixture(scope="module")
def vorlage(tmp_path_factory):
    """Repo mit dem eingecheckten Stand von gestern."""
    repo = tmp_path_factory.mktemp("preislauf") / "repo"
    teile = repo / DATEN / "teile"
    bericht = repo / "src" / "telco_radar" / "report"
    preise = bericht.parent / "preise"
    for ordner in (teile, bericht, preise, repo / "frisch"):
        ordner.mkdir(parents=True)
    (repo / "preise_holen.py").write_text(
        STARTER.format(pfad=str(WURZEL / "preise_holen.py")))
    for name in ECHT:
        (preise / f"{name}.py").write_text(STARTER.format(
            pfad=str(WURZEL / "src" / "telco_radar" / "preise" / f"{name}.py")))
    for name in LESER:
        (preise / f"{name}.py").write_text(LESER_ERSATZ)
    (preise / "tor.py").write_text(TOR_ERSATZ)
    (bericht.parent / "__init__.py").write_text(
        PAKET.format(pfad=str(WURZEL / "src" / "telco_radar")))
    (bericht / "__init__.py").write_text("")
    (preise / "__init__.py").write_text("")
    (bericht / "bauen.py").write_text(SEITE_ERSATZ)
    for stamm in ANBIETER:
        _schreibe_teil(teile, stamm, [
            _zeile(stamm, f, GESTERN, "99.0") for f in ("schwarz", "weiss")])
        _schreibe_teil(repo / "frisch", stamm, [
            _zeile(stamm, f, HEUTE, "89.0") for f in ("schwarz", "weiss")])
    for name in RECHNEN:
        subprocess.run([sys.executable, "-m", f"telco_radar.preise.{name}"], cwd=repo,
                       check=True, capture_output=True,
                       env=_umgebung(PYTHONPATH=str(repo / "src")))
    # Das Ergebnis von gestern darf nie als das von heute gelten.
    (repo / DATEN / "tor-ergebnis.json").write_text(json.dumps(_tor()))
    for befehl in (["init", "-q"], ["add", "."],
                   ["-c", "user.name=Test", "-c",
                    "user.email=test@example.invalid", "commit", "-qm", "x"]):
        subprocess.run(["git", *befehl], cwd=repo, check=True,
                       env=_umgebung())
    return repo


def _tor(gescheitert=(), weiter=(), eingebrochen=()):
    return {"urteil": "ROT" if gescheitert else "GRÜN", "befunde": [],
            "gescheiterte_anbieter": list(gescheitert),
            "weitergefuehrt": list(weiter),
            "eingebrochen": list(eingebrochen)}


OHNE_BEFUND = _tor()


@pytest.fixture
def lauf(vorlage, tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(vorlage, repo)

    def starte(scheitert=(), haengt=None, tor=OHNE_BEFUND, seite=0,
               start=("preise_holen.py",)):
        plan = {"scheitert": scheitert, "haengt": haengt, "tor": tor,
                "seite": seite}
        ergebnis = subprocess.run(
            [sys.executable, *start], cwd=repo, capture_output=True,
            text=True, encoding="utf-8",
            env=_umgebung(TEST_PLAN=json.dumps(plan)))
        return ergebnis.returncode, ergebnis.stdout + ergebnis.stderr

    starte.repo = repo
    return starte


def _verlauf(repo):
    """{Tag: Inhalt} der aufbewahrten Tagestabellen."""
    return {d.stem: d.read_bytes()
            for d in (repo / DATEN / "verlauf").glob("*.csv")}


def _stand(repo):
    """Je Anbieter die Abrufdaten seiner Zeilen in der Tabelle."""
    stand = {stamm: [] for stamm in ANBIETER}
    stamm_von = {name: stamm for stamm, name in ANBIETER.items()}
    for z in _tabelle(repo):
        stand[stamm_von[z["anbieter"]]].append(z["abgerufen_am"])
    return stand


def _nur_alt(*alte):
    return {s: [GESTERN if s in alte else HEUTE] * 2 for s in ANBIETER}


def _nur_dieser_bleibt_alt(lauf, code, ausgabe, stamm):
    assert code == 3, ausgabe
    assert _stand(lauf.repo) == _nur_alt(stamm)
    assert (lauf.repo / "seite-gebaut").exists()
    warnungen = [z for z in ausgabe.splitlines()
                 if z.startswith("::warning::")]
    assert any(stamm in z.lower() for z in warnungen), ausgabe


def test_ohne_befund_sind_alle_preise_von_heute(lauf):
    code, ausgabe = lauf()
    assert code == 0, ausgabe
    assert _stand(lauf.repo) == _nur_alt()
    assert (lauf.repo / "seite-gebaut").exists()


@pytest.mark.parametrize("leser, stamm", [
    ("o2", "o2"),
    ("telekom_browser --young --erneut", "telekom"),
    ("congstar_einmalzahlung", "congstar"),
])
def test_scheitert_ein_leser_bleibt_nur_sein_anbieter_von_gestern(
        lauf, leser, stamm):
    code, ausgabe = lauf(scheitert=[leser])
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, stamm)


def test_haengt_ein_leser_bleibt_nur_sein_anbieter_von_gestern(lauf):
    code, ausgabe = lauf(haengt="vodafone", start=(
        "-c", "import preise_holen as p; p.SCHRITT_LIMIT_SEKUNDEN = 8; "
        "raise SystemExit(p.main())"))
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "vodafone")


def test_haelt_das_tor_einen_anbieter_zurueck_bleibt_nur_er_von_gestern(lauf):
    # Eine Zeile steht zugleich unter weitergefuehrt: trotzdem nur einmal da.
    alt = [z for z in _tabelle(lauf.repo) if z["anbieter"] == "o2"]
    code, ausgabe = lauf(tor=_tor(["o2"], alt[:1]))
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "o2")


def test_weitergefuehrte_zeilen_stehen_mit_altem_datum_in_der_tabelle(lauf):
    # o2 weiss fehlt heute, Vodafone schwarz steht mit neuem Preis da.
    _schreibe_teil(lauf.repo / "frisch", "o2",
                   [_zeile("o2", "schwarz", HEUTE, "89.0")])
    alt = [z for z in _tabelle(lauf.repo)
           if (z["anbieter"], z["farbe"]) in
           {("o2", "weiss"), ("Vodafone", "schwarz")}]
    code, ausgabe = lauf(tor=_tor(weiter=alt))
    assert code == 0, ausgabe
    tabelle = _tabelle(lauf.repo)
    assert sorted((z["anbieter"], z["farbe"], z["abgerufen_am"],
                   z["geraet_zuzahlung"]) for z in tabelle
                  if z["anbieter"] in ("o2", "Vodafone")) == [
        ("Vodafone", "schwarz", GESTERN, "99.0"),
        ("Vodafone", "weiss", HEUTE, "89.0"),
        ("o2", "schwarz", HEUTE, "89.0"),
        ("o2", "weiss", GESTERN, "99.0")]
    assert len(tabelle) == 10
    zusammenfassung = json.loads(
        (lauf.repo / DATEN / "zusammenfassung-alle.json").read_text(
            encoding="utf-8"))
    assert zusammenfassung["zeilen_gesamt"] == 10


@pytest.mark.parametrize("plan", [
    pytest.param({"tor": _tor(["alle"])}, id="Tor hält alle zurück"),
    pytest.param({"tor": None}, id="Tor ohne Ergebnis"),
    pytest.param({"scheitert": ALLE_LESER}, id="alle fünf Leser gescheitert"),
    pytest.param({"tor": _tor(ANBIETER)}, id="Tor nennt alle fünf"),
])
def test_ohne_brauchbare_preise_bricht_der_lauf_ab(lauf, plan):
    code, ausgabe = lauf(**plan)
    assert code == 1, ausgabe
    assert not (lauf.repo / "seite-gebaut").exists()


@pytest.mark.parametrize("seite, erwartet", [
    pytest.param(3, 0, id="benannter Ausfall verwirft keine Preise"),
    pytest.param(1, 1, id="Absturz bricht ab"),
])
def test_exit_des_seitenbaus(lauf, seite, erwartet):
    code, ausgabe = lauf(seite=seite)
    assert code == erwartet, ausgabe


def test_doppelte_zeilen_halten_nur_ihren_anbieter_auf(lauf):
    _schreibe_teil(lauf.repo / "frisch", "o2",
                   [_zeile("o2", "schwarz", HEUTE, "89.0")] * 2)
    code, ausgabe = lauf()
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "o2")


def test_geaenderte_rechenregel_haelt_alte_zeilen_nicht_auf(lauf):
    # Die Summe von gestern galt noch nach der alten Regel.
    datei = lauf.repo / DATEN / "teile" / "o2.csv"
    zeilen = [z for z in _tabelle(lauf.repo) if z["anbieter"] == "o2"]
    richtig = zeilen[0]["gesamtkosten_eur"]
    _schreibe_teil(datei.parent, "o2",
                   [z | {"gesamtkosten_eur": "1.0"} for z in zeilen])
    subprocess.run(["git", "-c", "user.name=Test", "-c",
                    "user.email=test@example.invalid", "commit", "-qam", "x"],
                   cwd=lauf.repo, check=True, env=_umgebung())
    code, ausgabe = lauf(scheitert=["o2"])
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "o2")
    assert {z["gesamtkosten_eur"] for z in _tabelle(lauf.repo)
            if z["anbieter"] == "o2"} == {richtig}


def test_ein_massenwegfall_wird_veroeffentlicht_und_endet_rot(lauf):
    code, ausgabe = lauf(tor=_tor(eingebrochen=["telekom"]))
    assert code == 3, ausgabe
    assert _stand(lauf.repo) == _nur_alt()
    assert "::warning::telekom" in ausgabe


def test_jeder_lauf_bewahrt_seine_tabelle_unter_dem_messtag_auf(lauf):
    gestern = lauf.repo / DATEN / "verlauf" / f"{GESTERN}.csv"
    gestern.parent.mkdir()
    gestern.write_text("Preise von gestern")
    # Ein Anbieter auf altem Stand ändert nichts am Messtag der Tabelle.
    code, ausgabe = lauf(scheitert=["o2"])
    assert code == 3, ausgabe
    assert _verlauf(lauf.repo) == {
        GESTERN: b"Preise von gestern",
        HEUTE: (lauf.repo / DATEN / "tabelle-alle.csv").read_bytes()}


def test_ohne_brauchbare_preise_entsteht_kein_messtag(lauf):
    lauf(tor=_tor(["alle"]))
    assert _verlauf(lauf.repo) == {}
