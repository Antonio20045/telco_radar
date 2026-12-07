"""KI der einen Gerätemethode: eigene Kette, Zeitbudget, Zwischenspeicher, Messung.

Die Kette ist das Startmodell des Jobs (Kimi oder Mistral, je ein NVIDIA-Schlüssel)
und danach die Glieder aus ``ki.ausweich`` in ``config/geraete_methode.yaml``
(Gemini). Sie läuft nicht über die Mechanik-Kette des Radars: deren Ausweich
endete bei OVH ohne Schlüssel und blockierte jede Frage (Befund 1, 06.12.2026).

Regeln aus dem Befund:
- ``LLMModelUnavailable`` (401, 402, fehlender Schlüssel) streicht das Glied für
  den Lauf; sind alle gestrichen, geht der Fehler sofort weiter, ohne Pause.
- Besetzt (429/503) heißt: nächstes Glied; erst wenn keins antwortet, eine Pause
  und höchstens ``KI_VERSUCHE`` Durchgänge.
- Vor jeder Frage und vor jeder Pause gilt das Zeitbudget ab Prozessstart; ist es
  um, kommt ``ZeitUm`` statt einer Wartezeit.
- Ein Glied mit ``ersatz`` ist derselbe Kimi über einen anderen NVIDIA-Schlüssel.
  Es wird nur gefragt, wenn der eigene Schlüssel des Jobs (und jeder Ersatz davor)
  unbrauchbar ist (401/403/404, fehlendes Secret); ist er nur besetzt, geht es
  wie bisher zu Gemini. So bleiben es höchstens drei Jobs je Schlüssel.
- Antwortet kein Glied oder ist die Antwort kein JSON, kommt ``KiAusfall``: kein
  leeres Ergebnis. Eine Antwort ohne JSON wird nicht zwischengespeichert.
- Reasoning-Modelle (Mistral Large 4) zählen die Denkspur in ``max_tokens``. Alle
  Fragen bekommen ``KI_TOKENS``; kommt nur Denkspur zurück, fragt dasselbe Glied
  einmal mit doppeltem Budget, bevor das nächste drankommt.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from pathlib import Path

from telco_radar.analyze import llm, llm_frei
from telco_radar.collect.eine_methode import KiAusfall, json_aus

KI_VERSUCHE = 2
KI_PAUSE = 90
KI_BUDGET_S = 90
KI_TOKENS = 16000
DENK_TOKENS_MAX = 32000


class ZeitUm(Exception):
    """Das Zeitbudget des Jobs ist aufgebraucht: sichern statt weiterfragen."""


class Ki:
    """Eine Kette, Zwischenspeicher je Frage, Taktung, Messung jedes Aufrufs."""

    def __init__(
        self,
        kette: list[dict],
        settings: dict,
        ablage: Path,
        rpm: float,
        ende: float,
    ) -> None:
        llm_frei.registrieren(
            settings.get("frei_anbieter"), settings.get("frei_endpunkte")
        )
        namen = [g["modell"] for g in kette]
        unbekannt = [m for m in namen if llm_frei.endpunkt(m) is None]
        if unbekannt or not kette:
            raise ValueError(f"nicht in frei_endpunkte: {unbekannt or 'leere Kette'}")
        self.kette, self.modell = kette, kette[0]["modell"]
        self.ablage, self.rpm, self.ende = ablage, rpm, ende
        self.zuletzt = 0.0
        self.messung: list[tuple[int, float]] = []
        self.antworten: Counter[str] = Counter()
        self.besetzt: Counter[str] = Counter()
        self.unbrauchbar: dict[str, str] = {}
        self.ohne_json = 0
        self.cache: dict = json.loads(ablage.read_text()) if ablage.exists() else {}

    def rest(self) -> float:
        """Sekunden bis zum Ende des Zeitbudgets, nie negativ."""
        return max(0.0, self.ende - time.monotonic())

    def zeit(self) -> None:
        """Wirft ``ZeitUm``, wenn das Budget des Jobs aufgebraucht ist."""
        if time.monotonic() >= self.ende:
            raise ZeitUm("Zeitbudget des Jobs aufgebraucht")

    def frage(self, aufgabe: str, inhalt: str) -> object:
        """Antwort als JSON; dieselbe Frage kommt aus dem Zwischenspeicher."""
        schluessel = hashlib.sha256((aufgabe + inhalt).encode()).hexdigest()
        if schluessel not in self.cache:
            self.zeit()
            takt = 60 / self.rpm - (time.monotonic() - self.zuletzt)
            time.sleep(max(0.0, min(takt, self.rest())))
            beginn = self.zuletzt = time.monotonic()
            modell, text = self.mit_geduld(f"{aufgabe} Antworte nur mit JSON.", inhalt)
            dauer = time.monotonic() - beginn
            self.messung.append((len(aufgabe + inhalt) // 3, dauer))
            self.antworten[modell] += 1
            if json_aus(text) is None:
                self.ohne_json += 1
                print(f"  KI {modell}: Antwort ohne JSON: {text[:120]!r}")
                raise KiAusfall(f"Antwort ohne JSON von {modell}")
            self.cache[schluessel] = text
            self.ablage.write_text(json.dumps(self.cache, ensure_ascii=False))
        return json_aus(self.cache[schluessel])

    def mit_geduld(self, aufgabe: str, inhalt: str) -> tuple[str, str]:
        """Antwortet kein Glied, wird einmal gewartet und die Kette neu gefragt."""
        for versuch in range(KI_VERSUCHE):
            try:
                return self.kette_fragen(aufgabe, inhalt)
            except llm.LLMModelUnavailable:
                raise
            except (RuntimeError, ValueError) as fehler:
                if versuch == KI_VERSUCHE - 1:
                    raise KiAusfall(f"keine Antwort: {str(fehler)[:200]}") from fehler
                pause = min(KI_PAUSE, self.rest())
                print(f"  KI besetzt ({type(fehler).__name__}), warte {pause:.0f} s")
                time.sleep(pause)
                self.zeit()
        raise RuntimeError("unerreichbar")

    def kette_fragen(self, aufgabe: str, inhalt: str) -> tuple[str, str]:
        """Ein Durchgang durch die Kette; (antwortendes Glied, Text)."""
        letzter: Exception | None = None
        schluessel_gefragt = False
        for nr, glied in enumerate(self.kette):
            modell = glied["modell"]
            if modell in self.unbrauchbar:
                continue
            if glied.get("ersatz") and schluessel_gefragt:
                continue
            self.zeit()
            try:
                return modell, self.denkend(aufgabe, inhalt, glied)
            except llm.LLMModelUnavailable as fehler:
                self.unbrauchbar[modell] = str(fehler)[:200]
                print(f"  KI {modell} nicht nutzbar: {str(fehler)[:120]}")
                if nr == 0 or glied.get("ersatz"):
                    print(
                        "  Schlüssel fällt für diesen Job aus, nächster Kimi-Schlüssel"
                    )
                letzter = fehler
            except (RuntimeError, ValueError, llm.LLMAnfrageZuGross) as fehler:
                self.besetzt[modell] += 1
                print(f"  KI {modell} antwortet nicht: {str(fehler)[:120]}")
                letzter = fehler
                schluessel_gefragt = (
                    schluessel_gefragt or nr == 0 or bool(glied.get("ersatz"))
                )
        if all(g["modell"] in self.unbrauchbar for g in self.kette):
            raise llm.LLMModelUnavailable(f"kein Glied nutzbar: {self.unbrauchbar}")
        raise RuntimeError(f"kein Glied der Kette antwortete: {letzter}")

    def denkend(self, aufgabe: str, inhalt: str, glied: dict) -> str:
        """Eine Anfrage; reicht das Budget nur für Denkspur, einmal mit doppeltem."""
        grenze = int(glied.get("max_tokens") or DENK_TOKENS_MAX)
        tokens = min(KI_TOKENS, grenze)
        try:
            return llm.complete(aufgabe, inhalt, glied["modell"], tokens)
        except llm.LLMNurDenkspur:
            mehr = min(2 * tokens, grenze, DENK_TOKENS_MAX)
            if mehr <= tokens:
                raise
            self.zeit()
            return llm.complete(aufgabe, inhalt, glied["modell"], mehr)

    def stand(self) -> dict:
        """KI-Bilanz für die Ergebnisdatei: Antworten je Glied, Fehlversuche, Zeit."""
        return {
            "kette": [g["modell"] for g in self.kette],
            "antworten": dict(self.antworten),
            "besetzt": dict(self.besetzt),
            "unbrauchbar": dict(self.unbrauchbar),
            "ohne_json": self.ohne_json,
            "sekunden": round(sum(s for _, s in self.messung), 1),
        }
