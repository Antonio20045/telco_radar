"""Zu jedem gemessenen Preis ein eigenes Bild: Ablage, Manifest, Menge (22.11.2026).

Bis dahin behielt der Klick-Job je (Gerät, Anbieter, Tag) nur das Bild des billigsten
Preises; alle weiteren Tarife und Laufzeiten zählte er als „weitere Tarife“, und das
Manifest verwarf ein Paar mit zwei Kennungen. Dann ging JEDES Klick-Bild mit seiner
eigenen Kennung (``…__preis__<kennung>.webp``) hoch, und das sprengte das Ratenlimit
(1659 Uploads am 22.11.2026). Jetzt hat JEDER Preis seinen Streifen in einem Bogen
(``…__bogen__<Maße><Kennungen>.webp``, ``test_beleg_bogen``); nur der billigste Preis je
Paar trägt weiter die Bildfolge und die Kennzeichnung „groß“. Feste Daten, ohne Netz und
ohne Uhr (CLAUDE.md Regel 7).
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from datetime import date
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from beleg_attrappe import AttrappeReleases
from PIL import Image

from telco_radar.beleg_ablage import (
    PAKET,
    PAUSE_ZWISCHEN_PAKETEN_S,
    Bild,
    veroeffentliche,
)
from telco_radar.beleg_manifest import baue_manifest, lies_manifest, schreibe
from telco_radar.beleg_regeln import (
    MAX_ANHAENGE_JE_RELEASE,
    folge_dateiname,
    zerlege_folgename,
)
from telco_radar.klick_vertrag import FORMAT

WURZEL = Path(__file__).resolve().parents[1]
HEUTE = date(2026, 11, 22)
GERAET = "apple-iphone-17"
PAAR = f"{GERAET}-256__telekom__{HEUTE.isoformat()}"


def beleg(n: int) -> str:
    """Eine 64-stellige Hex-Kennung; die ersten 16 Zeichen sind die Kennung im Namen,
    die ersten 12 die des Streifens im Bogen (echte ``beleg_id`` sind SHA-256)."""
    return f"{n:012x}" + "0" * 52


def kennung(n: int) -> str:
    return beleg(n)[:16]


def kurz(n: int) -> str:
    """Die Kennung eines Streifens im Bogen: die ersten 12 Zeichen der ``beleg_id``."""
    return beleg(n)[:12]


def webp(n: int) -> bytes:
    """Ein echtes kleines Bild; die Farbe hängt an der Nummer der Messung."""
    ziel = io.BytesIO()
    Image.new("RGB", (60, 20), (40 * n % 256, 90, 200 - 20 * n % 200)).save(
        ziel, "WEBP"
    )
    return ziel.getvalue()


def einzel(n: int, paar: str = PAAR) -> str:
    return f"{paar}__preis__{kennung(n)}.webp"


def satz(tarif: str, rate: float, beleg_id: str, anbieter: str = "Telekom") -> dict:
    return {
        "sku_id": "sku-1",
        "device_id": GERAET,
        "speicher_gb": 256,
        "anbieter": anbieter,
        "tarif_name": tarif,
        "tarif_monatlich": 30.0,
        "tarif_bindung_monate": 24,
        "geraet_zuzahlung": 100.0,
        "geraet_monatsrate": rate,
        "laufzeit_monate": 24,
        "anschlusspreis": 0.0,
        "beleg_id": beleg_id,
        "quelle_art": "klick",
        "zustand": "neu",
        "abgerufen_am": HEUTE.isoformat(),
    }


def ansicht_von(beleg_id: str, schritt: str) -> str:
    """Kennung eines Folgebilds, das keine andere Position teilt (aus Position und
    Schritt, wie sie ``klickbeleg`` aus dem Inhalt des Bilds bildet)."""
    return hashlib.sha256(f"{beleg_id}/{schritt}".encode()).hexdigest()[:12]


def lade_skript(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        name, WURZEL / "scripts" / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.fixture
def aufbau(tmp_path, monkeypatch):
    return baue_aufbau(tmp_path, monkeypatch)


def baue_aufbau(tmp_path, monkeypatch):
    """Wurzel mit leerem Bestand, ein Artefaktordner je Job; das Skript ohne Katalog."""
    wurzel = tmp_path / "wurzel"
    (wurzel / "data" / "state").mkdir(parents=True)
    quelle = tmp_path / "artefakt"
    modul = lade_skript("belege_veroeffentlichen")
    monkeypatch.setattr(modul, "lade_katalog", lambda root: None)
    monkeypatch.setattr(modul, "geraet_aus_sku", lambda sku, katalog: (GERAET, 256))
    monkeypatch.setattr(
        modul,
        "ausbeute",
        lambda daten, katalog: SimpleNamespace(rohsaetze=daten["roh"]),
    )

    def lege(
        roh: list[dict],
        job: str = "telekom",
        folgen: tuple = (),
        datum: str | None = None,
    ) -> Path:
        (wurzel / modul.TCO_DATEI).write_text(
            json.dumps({"buendel": []}), encoding="utf-8"
        )
        ordner = quelle / job
        ordner.mkdir(parents=True, exist_ok=True)
        bildfolgen: dict[str, list[dict]] = {}
        for beleg_id, schritt, *kennung in folgen:
            ident = kennung[0] if kennung else ansicht_von(beleg_id, schritt)
            bildfolgen.setdefault(beleg_id, []).append(
                {"schritt": schritt, "text": f"Schritt {schritt}", "ansicht": ident}
            )
        seiten = [
            {
                "kombinationen": [
                    {"beleg": {"beleg_id": b, "bildfolge": f, "bildfolge_fehlt": []}}
                    for b, f in bildfolgen.items()
                ]
            }
        ]
        (ordner / "ergebnis.json").write_text(
            json.dumps(
                {
                    "format": FORMAT,
                    "anbieter": "Telekom",
                    "roh": roh,
                    "seiten": seiten,
                    **({"datum": datum} if datum else {}),
                }
            ),
            encoding="utf-8",
        )
        for eintrag in roh:
            hexa = eintrag["beleg_id"][:12]
            nummer = int(hexa, 16) if set(hexa) <= set("0123456789abcdef") else 0
            (ordner / f"{eintrag['beleg_id']}.webp").write_bytes(webp(nummer))
        for beleg_id, schritt, *_ in folgen:
            (ordner / f"{beleg_id}_{schritt}.webp").write_bytes(webp(1))
        return wurzel

    def lauf(gh: AttrappeReleases) -> int:
        argv = ["--root", str(wurzel), "--quelle", str(quelle)]
        return modul.main([*argv, "--heute", HEUTE.isoformat()], gh=gh)

    return SimpleNamespace(modul=modul, lege=lege, lauf=lauf)


def hochgeladen(gh: AttrappeReleases) -> list[str]:
    return sorted(n for _, namen in gh.hochgeladen for n in namen)


def bogen_von(name: str):
    """Die zerlegten Teile eines Bogen-Namens (``beleg_regeln.zerlege_bogenname``)."""
    from telco_radar.beleg_regeln import zerlege_bogenname

    return zerlege_bogenname(name)


def streifen(gh: AttrappeReleases) -> list[str]:
    """Die Kennungen aller Streifen aller hochgeladenen Bögen, sortiert; jeder Bogen
    zählt als EIN Upload."""
    boegen = [bogen_von(n) for n in hochgeladen(gh)]
    assert all(b is not None for b in boegen), hochgeladen(gh)
    return sorted(k for b in boegen for k in b.kennungen)


def test_jeder_tarif_bekommt_sein_eigenes_bild_nicht_nur_der_billigste(aufbau):
    """Vorher blieb nur der billigste Tarif (30 € Rate 20) übrig; „L“ und „XL“ zählten
    als „weitere Tarife“ und hatten nie ein Bild."""
    aufbau.lege(
        [
            satz("M", 20.0, beleg(1)),
            satz("L", 25.0, beleg(2)),
            satz("XL", 31.0, beleg(3)),
        ]
    )
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    assert len(hochgeladen(gh)) == 1, "ein Bogen je Paar, kein Upload je Preis"
    assert streifen(gh) == [kurz(n) for n in (1, 2, 3)]


def test_gleich_teure_tarife_bekommen_beide_ein_bild(aufbau):
    """Gleichstand (33× Telekom) ließ beide Zeilen ohne Bild; jetzt hat jede eins."""
    aufbau.lege([satz("M", 20.0, beleg(1)), satz("L", 20.0, beleg(2))])
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    assert streifen(gh) == [kurz(1), kurz(2)]


def test_alle_jobs_eines_anbieters_liefern_ihre_bilder(aufbau):
    """telekom und telekom-2 messen verschiedene Tarife desselben Geräts: beide Bilder
    gehen hoch, auch das des teureren Jobs, nicht nur das billigste über alle Jobs."""
    aufbau.lege([satz("M", 20.0, beleg(1))], job="telekom")
    aufbau.lege([satz("L", 40.0, beleg(2))], job="telekom-2")
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    assert len(hochgeladen(gh)) == 1
    assert streifen(gh) == [kurz(1), kurz(2)]


def test_dieselbe_messung_in_zwei_ergebnissen_geht_einmal_hoch(aufbau):
    """Gleiche ``beleg_id`` in zwei Dateien (derselbe Satz): ein Name, ein Upload."""
    aufbau.lege([satz("M", 20.0, beleg(1))], job="telekom")
    aufbau.lege([satz("M", 20.0, beleg(1))], job="telekom-2")
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    assert streifen(gh) == [kurz(1)]


def test_ohne_brauchbare_kennung_gibt_es_kein_zusaetzliches_bild(aufbau):
    """Ein weiterer Preis ohne Hex-Kennung hätte denselben Namen wie der erste: er
    bekommt kein Bild (kein Überschreiben, kein geratener Name), der erste bleibt."""
    aufbau.lege([satz("M", 20.0, beleg(1)), satz("L", 25.0, "kein-hex")])
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    assert streifen(gh) == [kurz(1)]


def test_die_ansichten_aller_positionen_liegen_in_boegen_nicht_einzeln(aufbau):
    """Bis 23.11.2026 hatte nur die billigste Position Folgebilder (je ein Upload);
    jetzt hat jede Position ihre Ansichten als Streifen im Ansichtsbogen des Paares, und
    es gibt keine Einzelbilder der Folge mehr (Ratenlimit)."""
    aufbau.lege(
        [satz("M", 20.0, beleg(1)), satz("L", 25.0, beleg(2))],
        folgen=[(beleg(1), "tarif"), (beleg(2), "tarif")],
    )
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    namen = hochgeladen(gh)
    assert not [n for n in namen if zerlege_folgename(n)], "kein Einzelbild der Folge"
    assert len(namen) == 2, "ein Preisbogen und ein Ansichtsbogen"
    je_schritt = {bogen_von(n).schritt: bogen_von(n) for n in namen}
    assert je_schritt["preis"].kennungen == (kurz(1), kurz(2))
    assert set(je_schritt["ansicht"].kennungen) == {
        ansicht_von(beleg(1), "tarif")[:6],
        ansicht_von(beleg(2), "tarif")[:6],
    }


def test_nur_der_billigste_preis_je_paar_kann_eine_grosse_aenderung_sein(aufbau):
    """Die Kennzeichnung „groß“ (Monats-Release, 90 Tage) gilt dem Paar-Beleg; die
    weiteren Preise liegen nur im Tages-Release."""
    gestern = {**satz("L", 5.0, "alt"), "pruefung": "gueltig"}
    wurzel = aufbau.lege([satz("M", 20.0, beleg(1)), satz("L", 25.0, beleg(2))])
    (wurzel / aufbau.modul.TCO_DATEI).write_text(
        json.dumps({"buendel": [gestern]}), encoding="utf-8"
    )
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    tag = f"belege-{HEUTE.isoformat()}"
    assert sorted(gh.stand) == [tag]
    assert [bogen_von(n).kennungen for n in gh.stand[tag]] == [(kurz(1), kurz(2))]


def test_das_manifest_nennt_jede_position_eines_paares(tmp_path):
    """Vorher verwarf es ein Paar mit zwei Kennungen ganz (``folge_verworfen``)."""
    tag = f"belege-{HEUTE.isoformat()}"
    manifest = baue_manifest({tag: [einzel(1), einzel(2), einzel(3)]}, HEUTE)
    assert "folge_verworfen" not in manifest
    assert sorted(b["kennung"] for b in manifest["belege"]) == [
        kennung(1),
        kennung(2),
        kennung(3),
    ]
    for eintrag in manifest["belege"]:
        assert eintrag["url"].endswith(f"__preis__{eintrag['kennung']}.webp")
    pfad = tmp_path / "belege_manifest.json"
    schreibe(pfad, manifest)
    gelesen = lies_manifest(pfad).belege
    assert sorted(b.kennung for b in gelesen) == [kennung(n) for n in (1, 2, 3)]


def test_ein_bild_ohne_kennung_bleibt_ein_bild_ohne_kennung(tmp_path):
    """Alter Bestand (``<gerät>__<anbieter>__<tag>.webp``) hat keine Kennung."""
    tag = f"belege-{HEUTE.isoformat()}"
    manifest = baue_manifest({tag: [f"{PAAR}.webp"]}, HEUTE)
    pfad = tmp_path / "belege_manifest.json"
    schreibe(pfad, manifest)
    (alt,) = lies_manifest(pfad).belege
    assert alt.kennung == ""


def test_folgebilder_gehoeren_zur_position_mit_ihrer_kennung():
    tag = f"belege-{HEUTE.isoformat()}"
    schritt = folge_dateiname(f"{GERAET}-256", "telekom", HEUTE, "tarif", beleg(2))
    manifest = baue_manifest({tag: [einzel(1), einzel(2), schritt]}, HEUTE)
    folgen = {b["kennung"]: b.get("bildfolge") for b in manifest["belege"]}
    assert not folgen[kennung(1)]
    bilder = folgen[kennung(2)]
    assert [f["schritt"] for f in bilder] == ["tarif", "preis"]
    assert all(kennung(2) in f["datei"] for f in bilder)
    assert zerlege_folgename(schritt).kennung == kennung(2)


def test_ein_tag_mit_2600_bildern_teilt_sich_auf_drei_releases():
    """Rechnung des Klick-Tageslaufs vom 22.11.2026: 2323 Preise mit Bild, dazu rund
    230 Folgebilder, zusammen rund 2550 Dateien. Ein Release trägt höchstens
    ``MAX_ANHAENGE_JE_RELEASE``; die Teilung (``…-2``, ``…-3``) liegt im Schema."""
    gh = AttrappeReleases()
    ordner = Path("/nicht/benutzt")
    bilder = [
        Bild(
            ordner
            / f"{GERAET}-256__telekom__{HEUTE.isoformat()}__preis__{n:016x}.webp",
            False,
        )
        for n in range(2600)
    ]
    bilanz = veroeffentliche(bilder, HEUTE, gh, schlaf=lambda s: None)
    assert bilanz.hochgeladen == 2600 and not bilanz.fehler
    assert sorted(gh.stand) == [
        f"belege-{HEUTE.isoformat()}",
        f"belege-{HEUTE.isoformat()}-2",
        f"belege-{HEUTE.isoformat()}-3",
    ]
    assert all(len(d) <= MAX_ANHAENGE_JE_RELEASE for d in gh.stand.values())


def test_2600_bilder_passen_mit_reserve_in_die_frist_des_belege_jobs():
    """Der Job ``belege`` (``timeout-minutes: 40``, ``--job-frist-sekunden 2100``) darf
    ein Paket bis ``wirksame_frist`` beginnen. Rechnung: 2600 Bilder sind 65 Pakete zu
    ``PAKET``; je Paket mit ``PAUSE_ZWISCHEN_PAKETEN_S`` und einer sehr großzügigen
    Annahme von 20 s je ``gh``-Aufruf (gemessen: 430 Dateien samt Checkout in unter drei
    Minuten) bleibt der Verbrauch weit unter der Frist."""
    modul = lade_skript("belege_veroeffentlichen")
    pakete = -(-2600 // PAKET)
    je_paket_s = 20.0 + PAUSE_ZWISCHEN_PAKETEN_S
    verbrauch = pakete * je_paket_s
    frist = modul.wirksame_frist(2100)
    assert pakete == 65
    assert verbrauch < frist / 1.25, (verbrauch, frist)
