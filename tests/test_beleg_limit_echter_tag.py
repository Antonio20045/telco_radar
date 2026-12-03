"""PR #232: Reserve unter dem Stundenlimit mit echten Bildhöhen und echten Paarzahlen.

Grundlage (Klick-Lauf 45246048291, 23.11.2026, Artefakte gemessen):
- Telekom 78 Paare, rund 10 Positionen je Paar; echte Ansichten: Produktseite bis 752 px
  hoch (386 breit), Ratenwahl 196, Tarif 246 (270 breit); je Paar rund 15 verschiedene
  Ansichten. Preisbild 288 x 249.
- Vodafone 55 Paare (nicht 34) mit je 8 Positionen; Karte: Tarif ``hoehe: 1450``,
  Produktseite und Ratenwahl bis 760 (HOECHSTE_HOEHE). Preisbild 462 x 213.
- 1&1 70 Paare x 28 (Fix und Flex, #230); Karte: Produktseite ``hoehe: 1000``, Kachel
  ``hoehe: 1250``, Ratenwahl bis 760. Preisbild 556 x 186. Teilung wie im PR-Modell.
Der PR-Test nimmt 60 x 20 px für jede Ansicht; die echte Höhe macht Ansichtsbögen voll
(16000 px). Erwartung des Auftrags: höchstens 1000 - 250 - 150 = 600 Aufrufe.
"""

from __future__ import annotations

import hashlib
import io

import pytest
from PIL import Image
from test_belege_je_zeile_ablage import baue_aufbau, beleg, satz

LIMIT, RESERVE_ANDERE, RESERVE_AUFTRAG = 1000, 250, 150
_CACHE: dict[tuple, bytes] = {}


def _bild(breite: int, hoehe: int, schluessel: str) -> bytes:
    farbe = tuple(hashlib.sha256(schluessel.encode()).digest()[:3])
    k = (breite, hoehe, farbe)
    if k not in _CACHE:
        ziel = io.BytesIO()
        Image.new("RGB", (breite, hoehe), farbe).save(ziel, "WEBP", quality=40)
        _CACHE[k] = ziel.getvalue()
    return _CACHE[k]


def _ident(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


@pytest.fixture
def aufbau(tmp_path, monkeypatch):
    return baue_aufbau(tmp_path, monkeypatch)


ANBIETER = {
    "Telekom": (
        78,
        10,
        (288, 249),
        {"geraet_speicher": (386, 720), "tarif": (270, 246), "laufzeit": (386, 196)},
    ),
    "Vodafone": (
        55,
        8,
        (462, 213),
        {"geraet_speicher": (900, 700), "tarif": (900, 1400), "laufzeit": (900, 500)},
    ),
    "1&1": (
        70,
        28,
        (556, 186),
        {"geraet_speicher": (1000, 950), "tarif": (900, 1200), "laufzeit": (900, 450)},
    ),
}


def _teilung(anbieter: str, p: int) -> dict[str, str]:
    if anbieter == "1&1":
        start = p // 7
        return {
            "geraet_speicher": f"g{start % 2}",
            "tarif": f"t{p % 14}",
            "laufzeit": f"l{start}",
        }
    if anbieter == "Vodafone":
        start = p // 4
        return {
            "geraet_speicher": f"g{start % 2}",
            "tarif": f"t{p}",
            "laufzeit": f"l{start}",
        }
    return {"geraet_speicher": f"g{p % 2}", "tarif": f"t{p}", "laufzeit": f"l{p % 3}"}


def test_ein_echter_tag_laesst_150_aufrufe_reserve(aufbau, tmp_path, monkeypatch):
    from beleg_attrappe import AttrappeReleases

    from telco_radar.beleg_regeln import zerlege_bogenname

    class Limit(AttrappeReleases):
        def __init__(self):
            super().__init__()
            self.aufrufe = 0

        def verbleibend(self):
            return LIMIT - self.aufrufe

        def anhaenge_von(self, tags):
            self.aufrufe += len(tags)
            return super().anhaenge_von(tags)

        def hochladen(self, tag, dateien):
            self.aufrufe += len(dateien)
            super().hochladen(tag, dateien)

    monkeypatch.setattr(aufbau.modul, "geraet_aus_sku", lambda sku, katalog: (sku, 256))
    lang = "samsung-galaxy-s26-ultra"
    nummer = 0
    for anbieter, (paare, positionen, preis, masse) in ANBIETER.items():
        for n in range(paare):
            geraet = f"{lang}-{anbieter[:2].lower().replace('&', 'u')}{n:03d}"
            roh, liste, bilder = [], [], {}
            for p in range(positionen):
                nummer += 1
                b = beleg(nummer)
                roh.append(
                    {
                        **satz(f"T{nummer}", 10.0 + nummer, b, anbieter),
                        "sku_id": geraet,
                        "device_id": geraet,
                    }
                )
                bilder[f"{b}.webp"] = _bild(*preis, b)
                for schritt, teil in _teilung(anbieter, p).items():
                    kennung = _ident(f"{geraet}/{teil}")
                    liste.append((b, schritt, kennung))
                    bilder[f"{b}_{schritt}.webp"] = _bild(*masse[schritt], kennung)
            job = f"{anbieter}-{geraet}"
            aufbau.lege(roh, job=job, folgen=tuple(liste))
            for name, daten in bilder.items():
                (tmp_path / "artefakt" / job / name).write_bytes(daten)
    gh = Limit()
    aufbau.lauf(gh)
    boegen = [zerlege_bogenname(n) for _, d in gh.hochgeladen for n in d]
    preis = {(b.geraet_id, b.anbieter_id) for b in boegen if b.schritt == "preis"}
    assert len(preis) == 203
    assert gh.aufrufe <= LIMIT - RESERVE_ANDERE - RESERVE_AUFTRAG, (
        f"{gh.aufrufe} Aufrufe ({len(boegen)} Uploads): Reserve "
        f"{LIMIT - RESERVE_ANDERE - gh.aufrufe} statt mindestens {RESERVE_AUFTRAG}"
    )
