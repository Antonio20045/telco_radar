"""Rahmen der Tests: hermetisch, Uhr aus dem Schnappschuss, Chromium je Worker.

Ein Audit-Hook lässt jeden Zugriff auf ``data/`` und ``site/`` scheitern, und jede
Namensauflösung oder Verbindung außer zu 127.0.0.1. Ein geschluckter Verstoß macht den
Test im Abbau rot. Tests lesen den Bestand aus ``tests/fixtures/bestand/<datum>/``
(``scripts/schnappschuss.py``), die Uhr kommt aus dessen ``_herkunft.json``.
"""

from __future__ import annotations

import datetime as dt
import glob
import importlib.util
import json
import os
import socketserver
import sys
import sysconfig
from pathlib import Path

import pytest

RUECKSTAU_TESTSERVER = 128
"""Lokale Testserver hätten sonst Rückstau 5; unter Last setzt der Kernel Verbindungen
zurück (net::ERR_CONNECTION_RESET) und Browser-Tests flackern. Eine Stelle für alle."""
socketserver.TCPServer.request_queue_size = RUECKSTAU_TESTSERVER

WURZEL = Path(__file__).resolve().parents[1]
TESTS = f"{WURZEL / 'tests'}{os.sep}"
GESPERRT = tuple(f"{WURZEL / name}" for name in ("data", "site"))
SCHNAPPSCHUSS = WURZEL / "tests" / "fixtures" / "bestand" / "2026-10-03"
REGEL_BESTAND = (
    "Regel hermetisch: Tests lesen nur Schnappschüsse, siehe tests/fixtures/bestand"
)
REGEL_NETZ = "Regel hermetisch: Tests rufen kein Netz, erlaubt ist nur 127.0.0.1"
REGEL_QUELLTEXT = (
    "Regel Verhalten: Tests lesen keinen Code, keine Vorlagen, Workflows oder Doku"
    " als Text; die Regel dahinter wird Vertrag, Stufe-0-Prüfung oder Verhaltenstest"
)
QUELLTEXT = tuple(
    f"{WURZEL / name}"
    for name in (
        "src",
        "scripts",
        "tools",
        "service",
        "docs",
        "outputs",
        ".github",
        ".claude",
        ".githooks",
        "CLAUDE.md",
        "Makefile",
        "pyproject.toml",
        ".importlinter",
        "README.md",
        "TELCO_RADAR_QUELLEN.md",
    )
)
_STDLIB = sysconfig.get_path("stdlib")
STDLIB = tuple({f"{ort}{os.sep}" for ort in (_STDLIB, str(Path(_STDLIB).resolve()))})
IMPORT_RAHMEN = frozenset(
    {"get_code", "exec_module", "_load_unlocked", "_find_and_load"}
)
LESE_RAHMEN = frozenset({"get_source", "get_data", "open_resource", "read_text"})
SHELLS = frozenset({"sh", "bash", "zsh", "dash"})
LESER_IM_KIND = frozenset(
    {"cat", "head", "tail", "less", "more", "grep", "egrep", "rg", "sed", "awk"}
    | {"wc", "diff", "cmp", "strings", "xxd", "od", "cut", "sort", "uniq", "git"}
)
BIBLIOTHEKEN = tuple(
    {f"{sysconfig.get_path(art)}{os.sep}" for art in ("purelib", "platlib")}
)
PROXY_VARIABLEN = frozenset({"http_proxy", "https_proxy", "all_proxy"})
LOKAL = frozenset({"127.0.0.1", "localhost", "::1", ""})
DATEI_EREIGNISSE = frozenset(
    {
        "open",
        "os.chdir",
        "os.listdir",
        "os.scandir",
        "os.remove",
        "os.rename",
        "os.mkdir",
        "os.rmdir",
        "os.truncate",
        "os.utime",
        "os.chmod",
        "os.link",
        "os.symlink",
        "shutil.rmtree",
        "glob.glob",
    }
)
NETZ_EREIGNISSE = frozenset(
    {"socket.getaddrinfo", "socket.gethostbyname", "socket.connect", "socket.sendto"}
)
CHROMIUM_ORTE = (
    "/opt/pw-browsers/chromium-*/chrome-linux/chrome",
    str(Path.home() / ".cache/ms-playwright" / "chromium*/chrome-linux*/chrome"),
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
CHROMIUM_NUR_LOKAL = (
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1",
    "--proxy-server=http://127.0.0.1:9",
)


class HermetikVerstoss(RuntimeError):
    """Ein Test griff auf den echten Bestand oder ins Netz."""


_verstoesse: list[str] = []
_gemeldet = [0]
_aktiv = [True]


def _testdatei() -> str | None:
    """Nennt die Testdatei des laufenden Tests, sonst (beim Sammeln) die äußerste
    Testdatei im Aufrufstapel; ein Helfer aus einer anderen Datei erbt nichts."""
    laufend = os.environ.get("PYTEST_CURRENT_TEST", "")
    if laufend:
        return laufend.split("::", 1)[0]
    gefunden = None
    rahmen = sys._getframe(2)
    while rahmen is not None:
        name = rahmen.f_code.co_filename
        if name.startswith(TESTS) and not name.endswith(f"{os.sep}conftest.py"):
            gefunden = Path(name).relative_to(WURZEL).as_posix()
        rahmen = rahmen.f_back
    return gefunden


def _gesperrt(name: str, gesperrt: tuple[str, ...] = GESPERRT) -> str | None:
    for pfad in {os.path.abspath(name), os.path.realpath(name)}:
        if any(pfad == g or pfad.startswith(f"{g}{os.sep}") for g in gesperrt):
            return pfad
    return None


def _liest_der_test_selbst() -> str | None:
    """Nennt die Testdatei, wenn der Zugriff aus ihr kommt: über die Standardbibliothek
    und die Ladefunktionen von Bibliotheken hinweg, nicht aber durch einen Import."""
    rahmen = sys._getframe(2)
    while rahmen is not None:
        name = rahmen.f_code.co_filename
        funktion = rahmen.f_code.co_name
        if name.startswith("<frozen importlib"):
            if funktion in IMPORT_RAHMEN:
                return None
        elif name.startswith(BIBLIOTHEKEN):
            if funktion not in LESE_RAHMEN:
                return None
        elif not name.startswith(("<", *STDLIB)):
            if name.startswith(TESTS) and not name.endswith(f"{os.sep}conftest.py"):
                return Path(os.path.relpath(name, WURZEL)).as_posix()
            return None
        rahmen = rahmen.f_back
    return None


def _kind_liest_quelltext(argumente: tuple[object, ...]) -> str | None:
    """Ein Lesewerkzeug wie ``cat`` oder ``git show``, das ein Test auf Quelltext
    ansetzt; ein Skript auszuführen ist kein Lesen."""
    _, befehl, ordner, _ = (*argumente, None, None, None, None)[:4]
    teile = befehl if isinstance(befehl, list | tuple) else [befehl]
    worte = [
        wort
        for teil in teile
        if isinstance(teil, str | bytes | os.PathLike)
        for wort in os.fsdecode(teil).split()
    ]
    if worte and os.path.basename(worte[0]) in SHELLS and "-c" in worte:
        worte = worte[worte.index("-c") + 1 :]
    if not worte or os.path.basename(worte[0]) not in LESER_IM_KIND:
        return None
    basis = os.fsdecode(ordner) if ordner is not None else os.getcwd()
    for wort in worte[1:]:
        ort = os.path.join(basis, wort.split(":", 1)[-1])
        if (pfad := _gesperrt(ort, QUELLTEXT)) is not None:
            return pfad
    return None


def _gesperrter_pfad(ereignis: str, argumente: tuple[object, ...]) -> str | None:
    """Ein Name ohne Trenner aus ``os.open`` oder mit ``dir_fd`` kann relativ zu einem
    Ordner-Deskriptor sein (``rmtree``) statt zum Arbeitsordner; er zählt nicht."""
    mit_fd = ereignis == "open" or any(type(a) is int for a in argumente[1:])
    for argument in argumente:
        if isinstance(argument, str | bytes | os.PathLike):
            name = os.fsdecode(argument)
            if mit_fd and os.sep not in name:
                continue
            pfad = _gesperrt(name)
            if pfad is not None:
                return pfad
    return None


def _kindprozess_pfad(argumente: tuple[object, ...]) -> str | None:
    """Pfade in den Argumenten oder im Arbeitsordner eines Kindprozesses."""
    _, befehl, ordner, _ = (*argumente, None, None, None, None)[:4]
    teile = befehl if isinstance(befehl, list | tuple) else [befehl]
    basis = os.fsdecode(ordner) if ordner is not None else os.getcwd()
    for teil in [*teile, basis]:
        if isinstance(teil, str | bytes | os.PathLike):
            for name in os.fsdecode(teil).split():
                ort = os.path.join(basis, name)
                if os.sep in name and (pfad := _gesperrt(ort)) is not None:
                    return pfad
    return None


def _fremder_host(ereignis: str, argumente: tuple[object, ...]) -> str | None:
    if ereignis in ("socket.connect", "socket.sendto"):
        adresse = argumente[1] if len(argumente) > 1 else None
        if not isinstance(adresse, tuple) or not adresse:
            return None
        host = adresse[0]
    else:
        host = argumente[0] if argumente else None
    if host is None:
        return None
    name = os.fsdecode(host) if isinstance(host, str | bytes) else str(host)
    return None if name in LOKAL else name


def _verstoss(meldung: str) -> None:
    _verstoesse.append(meldung)
    raise HermetikVerstoss(meldung)


def _hermetik(ereignis: str, argumente: tuple[object, ...]) -> None:
    if not _aktiv[0]:
        return
    if ereignis == "open" and isinstance(argumente[0], str | bytes | os.PathLike):
        pfad = _gesperrt(os.fsdecode(argumente[0]), QUELLTEXT)
        if pfad is not None and (datei := _liest_der_test_selbst()) is not None:
            relativ = os.path.relpath(pfad, WURZEL)
            _verstoss(f"{REGEL_QUELLTEXT} ({datei} las {relativ})")
    if (
        ereignis == "subprocess.Popen"
        and (pfad := _kind_liest_quelltext(argumente))
        and (datei := _liest_der_test_selbst()) is not None
    ):
        relativ = os.path.relpath(pfad, WURZEL)
        _verstoss(f"{REGEL_QUELLTEXT} ({datei} las {relativ})")
    if ereignis in DATEI_EREIGNISSE or ereignis == "subprocess.Popen":
        if ereignis == "subprocess.Popen":
            pfad = _kindprozess_pfad(argumente)
        else:
            pfad = _gesperrter_pfad(ereignis, argumente)
        if pfad is None:
            return
        datei = _testdatei()
        relativ = os.path.relpath(pfad, os.path.dirname(GESPERRT[0]))
        _verstoss(f"{REGEL_BESTAND} ({datei or 'unbekannt'} griff auf {relativ})")
    elif ereignis in NETZ_EREIGNISSE:
        host = _fremder_host(ereignis, argumente)
        if host is not None:
            _verstoss(f"{REGEL_NETZ} ({_testdatei() or 'unbekannt'} wollte {host})")


os.environ.pop("PYTEST_CURRENT_TEST", None)
for _variable in [v for v in os.environ if v.lower() in PROXY_VARIABLEN]:
    del os.environ[_variable]
sys.addaudithook(_hermetik)


def pytest_unconfigure(config: pytest.Config) -> None:
    _aktiv[0] = False


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Setzt den Marker ``browser`` an jedem Test mit der Fixture ``chromium``."""
    for item in items:
        if "chromium" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.browser)


@pytest.fixture(autouse=True)
def _frische_llm_sitzung():
    """Jeder Test beginnt ohne Ketten, Verbrauch und tote Modelle anderer Tests."""
    if importlib.util.find_spec("telco_radar") is None:
        return
    from telco_radar.analyze import llm_frei
    from telco_radar.analyze.llm_sitzung import LlmSitzung

    LlmSitzung().aktivieren()
    llm_frei.registrieren(None, None)


class _VersandNull(dict):
    """Jeder Anbieter mit belegtem Versand von 0 €: Rechenprobe ohne Versandposten."""

    def get(self, name, default=None):
        from telco_radar.versandkosten import Versandangabe

        return Versandangabe(name, 0.0)


_MIT_ECHTEM_VERSAND = (
    "/orakel/",
    "/golden/",
    "test_versandkosten",
    "test_gegenprobe_skript",
    "test_seiten_zahlen",
    "test_geraete_adapter_tarifwelt",
    "test_geraete_tarifwelt_",
    "test_geraete_einmal",
    "test_preise_",
)


@pytest.fixture(autouse=True, scope="module")
def _versand_nur_wo_er_gemeint_ist(request):
    """Die Rechenproben der Kernzahl bleiben vom Versand unberührt: sie rechnen mit
    0 € Versand, damit ihre Zahlen allein ihren Posten gehören. Mit den echten Beträgen
    aus `config/versandkosten.yaml` rechnen die Orakel am Bestand, der goldene Lauf,
    `tests/test_versandkosten.py` und `tests/test_seiten_zahlen.py` (Seite gegen
    Orakel). Je Modul, damit auch seine Modul- und
    Sitzungs-Fixtures denselben Stand sehen."""
    if importlib.util.find_spec("telco_radar") is None:
        yield
        return
    from telco_radar import versandkosten

    vorher = versandkosten._TABELLE
    if any(m in str(request.node.path) for m in _MIT_ECHTEM_VERSAND):
        versandkosten._TABELLE = None
    else:
        versandkosten._TABELLE = _VersandNull()
    yield
    versandkosten._TABELLE = vorher


@pytest.fixture(autouse=True)
def _hermetisch_geblieben():
    """Macht einen Verstoß rot, den der Code unter Test geschluckt hat."""
    yield
    neu = _verstoesse[_gemeldet[0] :]
    _gemeldet[0] = len(_verstoesse)
    if neu:
        pytest.fail("\n".join(neu), pytrace=False)


def _tabellen_namen(root: Path, buendel: list) -> dict:
    """Gerätename/Speicher/Farbe je SKU aus den Listungen der Fixture,
    sonst aus der SKU selbst - nur für die Tabellen-Brücke unten."""
    namen = {}
    db_pfad = root / "data" / "state" / "geraete_db.json"
    if db_pfad.exists():
        try:
            listungen = json.loads(db_pfad.read_text(encoding="utf-8")).get(
                "listungen"
            ) or []
        except (OSError, ValueError):
            listungen = []
        for e in listungen:
            if e.get("sku_id") and e.get("device_id"):
                namen[e["sku_id"]] = (
                    e["device_id"].replace("-", " "),
                    e.get("speicher_gb"),
                    e.get("farbe_normalisiert") or e.get("farbe_roh") or "",
                )
    for b in buendel:
        sku = b.get("sku_id") or ""
        if sku in namen:
            continue
        teile = sku.split("-")
        speicher = None
        name_teile = []
        farbe = ""
        for i, teil in enumerate(teile):
            if teil.endswith("gb") and teil[:-2].isdigit():
                speicher = int(teil[:-2])
                farbe = "-".join(teile[i + 1 :])
                break
            name_teile.append(teil)
        namen[sku] = (" ".join(name_teile) or sku, speicher, farbe)
    return namen


@pytest.fixture(autouse=True, scope="session")
def _tabelle_aus_alter_fixture():
    """Fixture-Brücke auf die neue Quelle (12.12.2026).

    Die Hauptansicht liest die Preis-Tabelle des Tageslaufs, nicht mehr
    `geraete_tco.json`. Hunderte Fixtures stellen ihre Bündel noch als
    alten Bestand in einen tmp-Baum; diese Brücke übersetzt sie beim
    Lesen in die Tabellenform (`tabelle_testbestand`), damit die Tests
    weiter das Seitenverhalten prüfen und nicht die Fixture-Form.
    Produktion hat KEINEN solchen Rückfall: ohne Tabelle ist die
    Hauptansicht benannt leer (`geraete_tabelle`, fail-closed), und
    Fixtures, die eine Tabelle schreiben, gehen unverändert durch.
    Session-Scope, damit auch Sitzungs-Fixtures, die einmal rendern
    (Orakel ``gw_seite``), die Brücke sehen - modul-skopiert lief der
    Render vor ihr und die Hauptansicht blieb leer.
    """
    if importlib.util.find_spec("telco_radar") is None:
        yield
        return
    from telco_radar.report import geraete_tabelle

    original = geraete_tabelle.lies

    def lies(repo_wurzel, katalog):
        root = Path(repo_wurzel)
        tabelle = root / "outputs" / "poc-daten" / "tabelle-alle.csv"
        alt = root / "data" / "state" / "geraete_tco.json"
        if not tabelle.exists() and alt.exists():
            try:
                buendel = json.loads(alt.read_text(encoding="utf-8")).get(
                    "buendel"
                ) or []
            except (OSError, ValueError):
                buendel = []
            # Ohne Aufteilung (`buendel_monatlich`, 1&1) kann die
            # Tabelle eine Zeile nicht tragen - sie fehlt benannt.
            # Dasselbe gilt fuer Schaetzungen (`herleitung`): die neue
            # Quelle enthaelt nur Gemessenes, und die Bruecke darf eine
            # Schaetzung nicht zur Messung waschen (12.12.2026).
            buendel = [
                b
                for b in buendel
                if b.get("buendel_monatlich") is None and not b.get("herleitung")
            ]
            tarife = []
            tarif_pfad = root / "data" / "state" / "tarife.jsonl"
            if tarif_pfad.exists():
                for zeile in tarif_pfad.read_text(encoding="utf-8").splitlines():
                    if zeile.strip():
                        try:
                            tarife.append(json.loads(zeile))
                        except ValueError:
                            pass
            sys.path.insert(0, str(WURZEL / "tests"))
            from tabelle_testbestand import schreibe_tabelle

            schreibe_tabelle(root, buendel, _tabellen_namen(root, buendel), tarife)
        return original(repo_wurzel, katalog)

    geraete_tabelle.lies = lies
    yield
    geraete_tabelle.lies = original


@pytest.fixture(scope="session")
def herkunft() -> dict:
    """Die ``_herkunft.json`` des Schnappschusses, aus dem die Tests lesen."""
    return json.loads((SCHNAPPSCHUSS / "_herkunft.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def bestand() -> Path:
    """Ordner des Schnappschusses; enthält ``state/`` und ``reports/`` wie ``data/``."""
    return SCHNAPPSCHUSS


@pytest.fixture(scope="session")
def jetzt(herkunft: dict) -> dt.datetime:
    """Die Uhr der Tests: Zeit des Bot-Commits, aus dem der Schnappschuss stammt."""
    return dt.datetime.fromisoformat(herkunft["zeit"]).astimezone(dt.UTC)


@pytest.fixture(scope="session")
def heute(jetzt: dt.datetime) -> dt.date:
    """Der Tag der Tests in UTC, aus dem Schnappschuss."""
    return jetzt.date()


def chromium_pfad() -> str | None:
    for muster in CHROMIUM_ORTE:
        treffer = sorted(glob.glob(muster))
        if treffer:
            return treffer[-1]
    return None


@pytest.fixture(scope="session")
def chromium():
    """Ein Chromium je Worker, das nur lokale Adressen erreicht; Tests öffnen darin
    eigene Seiten oder Kontexte und schließen sie selbst, nie den Browser."""
    sync_api = pytest.importorskip("playwright.sync_api", reason="playwright fehlt")
    with sync_api.sync_playwright() as playwright:
        pfad = chromium_pfad()
        browser = playwright.chromium.launch(
            args=list(CHROMIUM_NUR_LOKAL), **({"executable_path": pfad} if pfad else {})
        )
        try:
            yield browser
        finally:
            browser.close()
