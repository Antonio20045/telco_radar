"""Ein Shop, der heute nicht lesbar ist, kostet nur die eigene Aktualität.

Der echte Preislauf läuft in einem Wegwerf-Repo. Seine Rechen-, Zähl- und
Abgleichskripte sind echt; die Leser brauchen Netz und sind durch
kleine Skripte ersetzt, der Seitenbau durch seinen Exit-Code.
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
RECHNEN = ("neu_berechnen", "zusammenfuehren")
ECHT = ("lesen", "zeilen", "abgleich", "tageslauf", *RECHNEN)
LESER = ("vodafone", "o2", "telekom_browser", "congstar", "tarifwelt")
ANBIETER = {
    "vodafone": "Vodafone",
    "o2": "o2",
    "telekom": "Telekom",
    "congstar": "congstar",
    "tarifwelt": "Saturn/MediaMarkt · o2-Netz",
}
GESTERN, HEUTE = "2026-12-19", "2026-12-20"

# Führt das echte Skript aus, mit dem Wegwerf-Repo als Wurzel.
STARTER = """from importlib.machinery import SourceFileLoader
exec(SourceFileLoader("echt", {pfad!r}).get_code("echt"), globals())
"""
KOPF = """import json, os, sys, time
from pathlib import Path
PLAN = json.loads(os.environ["TEST_PLAN"])
TEILE = Path("outputs", "poc-daten", "teile").resolve()
"""
LESER_ERSATZ = (
    KOPF
    + """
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
)
SEITE_ERSATZ = (
    KOPF
    + """
Path("seite-gebaut").touch()
sys.exit(PLAN["seite"])
"""
)
# Alles außer dem Seitenbau kommt aus dem echten Paket.
PAKET = "__path__.append({pfad!r})\n"


def _zeile(stamm, farbe, datum, zuzahlung):
    return dict.fromkeys(
        (
            "tarif_id",
            "netz",
            "tarif_listenpreis",
            "tarif_phasen",
            "gesamtkosten_eur",
            "zeitraum_monate",
            "monatlich_schnitt_eur",
            "luecke",
            "aktionen",
        ),
        "",
    ) | {
        "anbieter": ANBIETER[stamm],
        "geraet": "Gerät A",
        "speicher_gb": "256",
        "farbe": farbe,
        "sku_id": f"geraet-a-256gb-{farbe}",
        "tarif_name": "Tarif M",
        "kundengruppe": "Standard",
        "zahlweise": "Raten 24 Monate",
        "laufzeit_monate": "24",
        "tarif_bindung_monate": "24",
        "tarif_monatlich": "49.95",
        "geraet_zuzahlung": zuzahlung,
        "geraet_monatsrate": "35.5",
        "anschlusspreis": "39.95",
        "quelle_url": "https://example.invalid/x",
        "abgerufen_am": datum,
        # Zusatzspalte, die nur congstar hat.
        **({"geraet_gesamtbetrag": "951.0"} if stamm == "congstar" else {}),
    }


def _schreibe_teil(ordner, stamm, zeilen):
    with open(ordner / f"{stamm}.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=list(zeilen[0]))
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    (ordner / f"{stamm}.json").write_text(
        json.dumps({"zeilen": len(zeilen), "zaehlbasis": "x"}), encoding="utf-8"
    )


def _tabelle(repo):
    with open(repo / DATEN / "tabelle-alle.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _umgebung(**extra):
    return {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT") and k != "PYTHONPATH"
    } | {
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        **extra,
    }


@pytest.fixture(scope="module")
def vorlage(tmp_path_factory):
    """Repo mit dem eingecheckten Stand von gestern."""
    repo = tmp_path_factory.mktemp("preislauf") / "repo"
    teile = repo / DATEN / "teile"
    bericht = repo / "src" / "telco_radar" / "report"
    preise = bericht.parent / "preise"
    for ordner in (teile, bericht, preise, repo / "frisch"):
        ordner.mkdir(parents=True)
    for name in ECHT:
        (preise / f"{name}.py").write_text(
            STARTER.format(
                pfad=str(WURZEL / "src" / "telco_radar" / "preise" / f"{name}.py")
            )
        )
    for name in LESER:
        (preise / f"{name}.py").write_text(LESER_ERSATZ)
    (bericht.parent / "__init__.py").write_text(
        PAKET.format(pfad=str(WURZEL / "src" / "telco_radar"))
    )
    (bericht / "__init__.py").write_text("")
    (preise / "__init__.py").write_text("")
    (bericht / "bauen.py").write_text(SEITE_ERSATZ)
    for stamm in ANBIETER:
        _schreibe_teil(
            teile,
            stamm,
            [_zeile(stamm, f, GESTERN, "99.0") for f in ("schwarz", "weiss")],
        )
        _schreibe_teil(
            repo / "frisch",
            stamm,
            [_zeile(stamm, f, HEUTE, "89.0") for f in ("schwarz", "weiss")],
        )
    for name in RECHNEN:
        subprocess.run(
            [sys.executable, "-m", f"telco_radar.preise.{name}"],
            cwd=repo,
            check=True,
            capture_output=True,
            env=_umgebung(PYTHONPATH=str(repo / "src")),
        )
    for befehl in (
        ["init", "-q"],
        ["add", "."],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "x",
        ],
    ):
        subprocess.run(["git", *befehl], cwd=repo, check=True, env=_umgebung())
    return repo


@pytest.fixture
def lauf(vorlage, tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(vorlage, repo)

    def starte(
        scheitert=(), haengt=None, seite=0, start=("-m", "telco_radar.preise.tageslauf")
    ):
        plan = {"scheitert": scheitert, "haengt": haengt, "seite": seite}
        ergebnis = subprocess.run(
            [sys.executable, *start],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=_umgebung(TEST_PLAN=json.dumps(plan), MESSTAG=HEUTE, PYTHONPATH="src"),
        )
        return ergebnis.returncode, ergebnis.stdout + ergebnis.stderr

    starte.repo = repo
    return starte


def _committe(repo):
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qam",
            "x",
        ],
        cwd=repo,
        check=True,
        env=_umgebung(),
    )


def _verlauf(repo):
    """{Tag: Inhalt} der aufbewahrten Tagestabellen."""
    return {d.stem: d.read_bytes() for d in (repo / DATEN / "verlauf").glob("*.csv")}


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
    warnungen = [z for z in ausgabe.splitlines() if z.startswith("::warning::")]
    assert any(stamm in z.lower() for z in warnungen), ausgabe


def test_ohne_befund_sind_alle_preise_von_heute(lauf):
    code, ausgabe = lauf()
    assert code == 0, ausgabe
    assert _stand(lauf.repo) == _nur_alt()
    assert (lauf.repo / "seite-gebaut").exists()


@pytest.mark.parametrize(
    "leser, stamm",
    [
        ("o2", "o2"),
        ("telekom_browser", "telekom"),
        ("congstar", "congstar"),
    ],
)
def test_scheitert_ein_leser_bleibt_nur_sein_anbieter_von_gestern(lauf, leser, stamm):
    code, ausgabe = lauf(scheitert=[leser])
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, stamm)


def test_haengt_ein_leser_bleibt_nur_sein_anbieter_von_gestern(lauf):
    code, ausgabe = lauf(
        haengt="vodafone",
        start=(
            "-c",
            "import telco_radar.preise.tageslauf as p; p."
            "SCHRITT_LIMIT_SEKUNDEN = 8; "
            "raise SystemExit(p.main())",
        ),
    )
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "vodafone")


def test_eine_unmoegliche_zeile_haelt_nur_ihren_anbieter_auf(lauf):
    _schreibe_teil(
        lauf.repo / "frisch",
        "congstar",
        [_zeile("congstar", "schwarz", HEUTE, "89.0") | {"geraet_zuzahlung": "-89.0"}],
    )
    code, ausgabe = lauf()
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "congstar")


def test_ein_leser_ohne_eine_zeile_von_heute_gilt_als_gescheitert(lauf):
    _schreibe_teil(
        lauf.repo / "frisch", "telekom", [_zeile("telekom", "schwarz", GESTERN, "99.0")]
    )
    code, ausgabe = lauf()
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "telekom")


def test_alte_zeilen_aus_der_datei_des_lesers_gelten_nicht_als_heutige(lauf):
    _schreibe_teil(
        lauf.repo / "frisch",
        "telekom",
        [
            _zeile("telekom", "schwarz", HEUTE, "89.0"),
            _zeile("telekom", "weiss", GESTERN, "99.0"),
        ],
    )
    code, ausgabe = lauf()
    assert code == 0, ausgabe
    assert _stand(lauf.repo)["telekom"] == [HEUTE]


def test_nicht_gelesenes_bleibt_stehen_und_wegfall_verschwindet(lauf):
    nur_schwarz = [_zeile("o2", "schwarz", HEUTE, "89.0")]
    _schreibe_teil(lauf.repo / "frisch", "o2", nur_schwarz)
    (lauf.repo / "frisch" / "o2.json").write_text(
        json.dumps(
            {
                "ausgaenge": [
                    {"geraet": "Gerät A", "farbe": "weiss", "ausgang": "fehler"}
                ]
            }
        )
    )
    _schreibe_teil(
        lauf.repo / "frisch", "vodafone", [_zeile("vodafone", "schwarz", HEUTE, "89.0")]
    )
    code, ausgabe = lauf()
    assert code == 0, ausgabe
    tabelle = _tabelle(lauf.repo)
    assert sorted(
        (z["anbieter"], z["farbe"], z["abgerufen_am"], z["geraet_zuzahlung"])
        for z in tabelle
        if z["anbieter"] in ("o2", "Vodafone")
    ) == [
        ("Vodafone", "schwarz", HEUTE, "89.0"),
        ("o2", "schwarz", HEUTE, "89.0"),
        ("o2", "weiss", GESTERN, "99.0"),
    ]
    zusammenfassung = json.loads(
        (lauf.repo / DATEN / "zusammenfassung-alle.json").read_text(encoding="utf-8")
    )
    assert zusammenfassung["zeilen_gesamt"] == len(tabelle) == 9


def test_ohne_brauchbare_preise_bricht_der_lauf_ab(lauf):
    code, ausgabe = lauf(scheitert=LESER)
    assert code == 1, ausgabe
    assert not (lauf.repo / "seite-gebaut").exists()
    assert _verlauf(lauf.repo) == {}


@pytest.mark.parametrize(
    "seite, erwartet",
    [
        pytest.param(3, 0, id="benannter Ausfall verwirft keine Preise"),
        pytest.param(1, 1, id="Absturz bricht ab"),
    ],
)
def test_exit_des_seitenbaus(lauf, seite, erwartet):
    code, ausgabe = lauf(seite=seite)
    assert code == erwartet, ausgabe


def test_doppelte_zeilen_halten_nur_ihren_anbieter_auf(lauf):
    _schreibe_teil(
        lauf.repo / "frisch", "o2", [_zeile("o2", "schwarz", HEUTE, "89.0")] * 2
    )
    code, ausgabe = lauf()
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "o2")


def test_geaenderte_rechenregel_haelt_alte_zeilen_nicht_auf(lauf):
    # Die Summe von gestern galt noch nach der alten Regel.
    datei = lauf.repo / DATEN / "teile" / "o2.csv"
    zeilen = [z for z in _tabelle(lauf.repo) if z["anbieter"] == "o2"]
    richtig = zeilen[0]["gesamtkosten_eur"]
    _schreibe_teil(
        datei.parent, "o2", [z | {"gesamtkosten_eur": "1.0"} for z in zeilen]
    )
    _committe(lauf.repo)
    code, ausgabe = lauf(scheitert=["o2"])
    _nur_dieser_bleibt_alt(lauf, code, ausgabe, "o2")
    assert {
        z["gesamtkosten_eur"] for z in _tabelle(lauf.repo) if z["anbieter"] == "o2"
    } == {richtig}


def test_ein_massenwegfall_wird_veroeffentlicht_und_endet_rot(lauf):
    viele = [
        _zeile("telekom", f"farbe {n}", GESTERN, "99.0") | {"tarif_name": f"Tarif {n}"}
        for n in range(120)
    ]
    _schreibe_teil(lauf.repo / DATEN / "teile", "telekom", viele)
    _committe(lauf.repo)
    _schreibe_teil(
        lauf.repo / "frisch",
        "telekom",
        [z | {"abgerufen_am": HEUTE} for z in viele[:60]],
    )
    code, ausgabe = lauf()
    assert code == 3, ausgabe
    assert sorted(_stand(lauf.repo)["telekom"]) == [GESTERN] * 60 + [HEUTE] * 60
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
        HEUTE: (lauf.repo / DATEN / "tabelle-alle.csv").read_bytes(),
    }
