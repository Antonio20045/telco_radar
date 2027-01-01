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

from datetime import date
from pathlib import Path

from beleg_attrappe import AttrappeReleases

from telco_radar.beleg_ablage import (
    Bild,
    veroeffentliche,
)
from telco_radar.beleg_manifest import baue_manifest, lies_manifest, schreibe
from telco_radar.beleg_regeln import (
    MAX_ANHAENGE_JE_RELEASE,
    folge_dateiname,
    zerlege_folgename,
)

HEUTE = date(2026, 11, 22)
GERAET = "apple-iphone-17"
PAAR = f"{GERAET}-256__telekom__{HEUTE.isoformat()}"


def beleg(n: int) -> str:
    """Eine 64-stellige Hex-Kennung; die ersten 16 Zeichen sind die Kennung im Namen,
    die ersten 12 die des Streifens im Bogen (echte ``beleg_id`` sind SHA-256)."""
    return f"{n:012x}" + "0" * 52


def kennung(n: int) -> str:
    return beleg(n)[:16]


def einzel(n: int, paar: str = PAAR) -> str:
    return f"{paar}__preis__{kennung(n)}.webp"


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
