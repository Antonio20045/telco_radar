"""Telekom im Browser: volle Kategorieliste, dann je Modell die
Produktseite je Tarif.

Die Kategorieseite schickt ohne Browser nur 10 von 54 Modellen
(`totalItems=54`, Soll 48); der Rest laedt erst per JavaScript nach.
Darum: die Seite im echten Browser oeffnen, nach unten blättern, bis die
Liste voll ist, dann je Modell die Produktseite je Tarif
(XS=MF_17779, S=MF_17785, M=MF_17791, L=MF_17797, XL=MF_17803) laden
und `window.__INITIAL_STATE__` lesen - dieselbe Auswertung wie
`telekom_lauf.py` (`_telekom_seite`, `_varianten_luecken`,
`zeile_fuer_tabelle`, `kosten_ueber`). Was fehlt, steht als benannte
Luecke in der Tabelle, nie als 0. Die Produktseiten werden aus der
rohen Antwort gelesen (`response.body()`), nicht aus dem
serialisierten DOM (`seite.content()`): Chrome veraendert beim
Zurueckschreiben das eingebettete Datenobjekt, dadurch wird das JSON
ungueltig (belegt am iPhone 18 Pro, alle 5 Tarife).

Abrufe: ehrlicher Browser (Playwright-Chromium, headless, ohne sichtbares
Fenster, mit der Browser-Kennung aus der Config), 10 s Abstand je
Telekom-Abruf (rate_limit der Config), kein Umgehen von Bot-Schutz
(202/403 heisst abbrechen und als Luecke melden, keine Tarnung, kein
Proxy ausser dem Ausgangs-Proxy dieser VM, kein Captcha-Loeser).
Der Lauf schreibt nur nach outputs/poc-daten/teile/, nie nach data/
oder site/.

In dieser VM ist kein Chromium aus dem Playwright-Paket ladbar (das
Playwright-CDN ist hinter dem Ausgangs-Proxy gesperrt, ein Chromium-
Download ist per Laufzeitregel verboten). Darum laeuft hier der
Sandbox-Chromium der Laufzeit (`/opt/hatch/bin/hatch-chromium-sandbox`,
wird aktuell gehalten) ueber `executable_path`. Er hat ohne Netz
kein Netz: er braucht `--hatch-sandbox-proxy=socks5:<pfad>`, und auf
diesem Unix-Socket muss ein SOCKS5-Proxy lauschen, der per HTTP-CONNECT
ueber den VM-eigenen Ausgangs-Proxy weiterleitet
(`~/workspace/telco-radar/socks5proxy.py`, nur Standardbibliothek).
Der Lauf startet ihn bei Bedarf selbst neu. Auf GitHub Actions gibt es
den Sandbox-Chromium nicht; dort greift der normale Playwright-Weg.

Fortschritt steht in `telekom_browser.jsonl` (eine Zeile je Modell);
ein Neustart ueberspringt, was schon steht. Am Ende schreibt der Lauf
telekom.csv und telekom.json neu.

Young-Tarife (`--young`, S/M/L/XL Young, `tariffCategoryId=page-1679`,
zwei Phasen je Tarif) laufen getrennt: Fortschritt in
`telekom_browser_young.jsonl`, Standard-Zeilen bleiben stehen, nur die
Young-Zeilen je Modell werden ersetzt. Das Soll (`modelle_soll`) kommt
aus dem Listen-Abruf (`resultCount`), nie aus einer festen Zahl.

Modi:
    telekom_browser.py                  alle Modelle, Standard-Tarife
    telekom_browser.py --young          alle Modelle, nur Young-Tarife
    telekom_browser.py --nur-modelle "Apple iPhone 17,Samsung Galaxy S25"
                                        nur diese Modelle (Standard)
    telekom_browser.py --nur-modelle ... --erneut
                                        diese Modelle neu lesen, auch wenn
                                        sie schon im Fortschritt stehen
    telekom_browser.py --young --nur-modelle ... --erneut
                                        Young für diese Modelle neu lesen

Start im Repo-Wurzelverzeichnis:
    NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \\
        POC_CA_BUNDLE=/run/hatch/egress-tls/ca-bundle.pem \\
        ~/workspace/telco-radar/venv/bin/python \\
        outputs/poc-daten/teile/telekom_browser.py [--young] [...]
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "outputs" / "poc-daten" / "teile"))

import yaml  # noqa: E402

from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.collect.geraete import telekom  # noqa: E402
from telco_radar.collect.http import BROWSER_UA  # noqa: E402
from telco_radar.collect.schutz import CHALLENGE_MARKEN, ist_challenge  # noqa: E402
from telco_radar.geraete_model import device_id  # noqa: E402
from telekom_lauf import (  # noqa: E402
    AUSGABE,
    KATEGORIE_URL,
    MODELLE_SOLL,
    SPALTEN,
    TELEKOM_TARIFE,
    TELEKOM_TARIFE_YOUNG,
    TELEKOM_TARIFKATEGORIE_YOUNG,
    Lauf,
    UnvollstaendigeSeite,
    TarifseitenFehler,
    _basis_url,
    ausgang_fuer_tarif,
    mit_wiederholung,
    _telekom_seite,
    _varianten_luecken,
    zeile_fuer_tabelle,
)

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("telekom-browser")

HEUTE = datetime.now(timezone.utc).strftime("%Y-%m-%d")
FORTSCHRITT = AUSGABE / "telekom_browser.jsonl"
FORTSCHRITT_YOUNG = AUSGABE / "telekom_browser_young.jsonl"
"""Fortschritt des Young-Laufs (eine Zeile je Modell, nur Young-Zeilen).
Getrennt vom Standard-Fortschritt, damit ein Young-Lauf die
Standard-Zeilen nicht anfasst und umgekehrt."""
ABSTAND_SEKUNDEN = 10.0
"""Abstand je Telekom-Abruf (rate_limit der Config)."""
SEITEN_WARTEZEIT_MS = 5000
"""Nachladezeit je Seite. `window.__INITIAL_STATE__` steht im
Server-HTML, darum reichen 5 s statt der 9 s aus `newsroom_js`."""
SERVERFEHLER_STATUS = (500, 502, 503)
"""Reine Serverfehler ohne Challenge: vorübergehend, Wiederholung mit
Pause und derselben ehrlichen Kennung ist erlaubt (wie im zentralen
Abrufweg `collect.http`). Schutzantworten (202/403/406/429 und 503 mit
Challenge) werden nie wiederholt und nie umgangen."""
ABRUF_VERSUCHE = 3
"""Versuche je Seite bei reinem Serverfehler, danach bleibt es ROT
mit Grund - ein 503 ist kein Wegfall-Beleg (Lauf #13)."""
WIEDERHOL_PAUSEN = (10.0, 20.0)
"""Pausen vor dem zweiten und dritten Versuch (mindestens der
Abstand je Abruf); ein längeres `Retry-After` bis 60 s gilt."""
UNVOLLSTAENDIG_BIS = 5
"""Bleiben so viele Seiten eines Laufs trotz Wiederholung unvollständig,
liegt es am Shop: Ab dann ein Versuch je Seite, sonst sprengen die
Pausen den Job."""

SANDBOX_CHROMIUM = "/opt/hatch/bin/hatch-chromium-sandbox"
"""Sandbox-Chromium der Laufzeit (nur in dieser VM vorhanden)."""
SOCKS5_SKript = Path.home() / "workspace" / "telco-radar" / "socks5proxy.py"
SOCKS5_SOCKET = "/tmp/socks5/proxy.sock"
"""Unix-Socket, auf dem der SOCKS5-Proxy lauscht. Der Ordner muss
unter /tmp liegen (nicht /tmp selbst): die Sandbox verlangt einen
Pfad strikt unterhalb von /home/hatch, /tmp oder /var/tmp."""


def socks5_proxy_sicherstellen() -> None:
    """Startet den SOCKS5-Proxy neu, wenn auf dem Socket niemand
    antwortet. Der Proxy leitet nur per HTTP-CONNECT ueber den
    VM-eigenen Ausgangs-Proxy weiter (gleicher Weg wie curl)."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(3)
            s.connect(SOCKS5_SOCKET)
        return
    except OSError:
        pass
    umgebung = dict(os.environ)
    if not (umgebung.get("https_proxy") or umgebung.get("http_proxy")):
        raise RuntimeError("kein https_proxy gesetzt - SOCKS5-Proxy kann nicht starten")
    protokoll = open("/tmp/socks5proxy.log", "a", encoding="utf-8")
    subprocess.Popen(
        [sys.executable, str(SOCKS5_SKript)],
        stdout=protokoll,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        env=umgebung,
        start_new_session=True,
    )
    for _ in range(30):
        time.sleep(1)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(3)
                s.connect(SOCKS5_SOCKET)
            print("SOCKS5-Proxy gestartet", flush=True)
            return
        except OSError:
            continue
    raise RuntimeError("SOCKS5-Proxy startet nicht (siehe /tmp/socks5proxy.log)")

_ZUSTIMMUNG = (
    "#onetrust-accept-btn-handler",
    'button:has-text("Alle akzeptieren")',
    'button:has-text("Accept all")',
    'button:has-text("Accept All")',
    "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
)
_MEHR_LADEN = (
    'button:has-text("Mehr anzeigen")',
    'button:has-text("Weitere laden")',
    'button:has-text("Mehr laden")',
    'button:has-text("Show more")',
)


def lade_fortschritt(pfad: Path = FORTSCHRITT) -> dict:
    """Fortschritt je Modell (letzte Zeile je Modell gewinnt)."""
    out = {}
    if pfad.exists():
        with open(pfad, encoding="utf-8") as f:
            for zeile in f:
                try:
                    eintrag = json.loads(zeile)
                except json.JSONDecodeError:
                    continue
                out[eintrag["modell"]] = eintrag
    return out


def summen_probe_alle(fortschritte, feld: str = "summen_probe") -> int:
    """Summen-Probe-Abdeckung über beide Fortschritte (Standard und
    Young): Zeilen, deren Summen gegen die Shop-Summen geprüft
    wurden - Raten-Zeilen (`summen_probe`) und Einmalzahlungs-Zeilen
    (`summen_probe_einmal`) getrennt, weil das Tor beide gegen ihre
    Zeilenzahl zählt. Alte Fortschritt-Einträge ohne das Einmal-Feld
    zählen 0: Ihre Zeilen sind dann ehrlich nicht als geprüft
    gezählt, und der Tages-Lauf liest mit --erneut ohnehin jedes
    Modell neu."""
    return sum(
        int(e.get(feld) or 0)
        for d in fortschritte
        for e in d.values()
    )


def lade_alte_zeilen() -> list[dict]:
    pfad = AUSGABE / "telekom.csv"
    if not pfad.exists():
        return []
    with open(pfad, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def lade_alten_bericht() -> dict:
    pfad = AUSGABE / "telekom.json"
    if not pfad.exists():
        return {}
    try:
        return json.loads(pfad.read_text(encoding="utf-8")) or {}
    except (json.JSONDecodeError, OSError):
        return {}


def lade_alte_luecken() -> dict:
    """Lücken der bisherigen telekom.json (Modell-Lücken je Modell,
    Zeilen-Lücken je Zeile). Ein Teillauf darf sie nicht verlieren:
    er ersetzt nur die Lücken der Modelle, die er neu liest."""
    return lade_alten_bericht().get("luecken") or {}


def _ist_modell_luecke(schluessel: str, modell: str) -> bool:
    # Modell-Lücken ("Telekom X: ...") und Tarif-Lücken
    # ("Telekom X S Young: ...") gehören zum Modell. Die Grenze
    # hinter dem Namen ist nötig, weil "motorola signature" ein
    # Präfix von "motorola signature 27" ist.
    import re

    return bool(re.match(
        rf"Telekom {re.escape(modell)}"
        r"(?::| (?:XS|S|M|L|XL)(?: Young)?:)", schluessel))


def _ist_young_luecke(schluessel: str, modell: str) -> bool:
    return _ist_modell_luecke(schluessel, modell) and "Young" in schluessel


def luecken_zusammenfuehren(
    alte: dict, frische: dict, verarbeitete: set, young_modus: bool,
    zeilen: list[dict],
) -> dict:
    """Lücken für telekom.json aus alten und frischen Lücken.

    - Modell-Lücken der neu gelesenen Modelle werden ersetzt (im
      Standard-Modus alle, im Young-Modus nur die Young-Lücken - die
      übrigen Modell-Lücken stammen aus dem Standard-Lauf und bleiben).
    - Zeilen-Lücken (`Zeitraum; Geräterate` u. a.) werden aus der
      fertigen Tabelle neu gezählt, nie aus dem Lauf übernommen.
    - Lauf-Lücken (z. B. Kategorieseite) bleiben stehen."""
    final = dict(alte)
    for modell in verarbeitete:
        for schluessel in list(final):
            if young_modus:
                if _ist_young_luecke(schluessel, modell):
                    del final[schluessel]
            elif _ist_modell_luecke(schluessel, modell):
                del final[schluessel]
    for schluessel, anzahl in frische.items():
        if schluessel.startswith("Telekom "):
            final[schluessel] = anzahl
    # Zeilen-Lücken neu zählen: die Spalte `luecke` der Tabelle je Zeile
    # als ein Schlüssel (sie enthält "; " als Trenner zweier Lücken,
    # z. B. "Zeitraum; Geräterate" für Einmalzahlung mit Tarif - benannte
    # Lücke, bis Antonio entscheidet). Gezählt wird die Zelle, wie sie in
    # telekom.json steht.
    gezaehlt: dict[str, int] = {}
    for zeile in zeilen:
        teil = str(zeile.get("luecke") or "").strip()
        if teil:
            gezaehlt[teil] = gezaehlt.get(teil, 0) + 1
    for schluessel in list(final):
        if not schluessel.startswith("Telekom ") and schluessel in gezaehlt:
            del final[schluessel]
    final.update(gezaehlt)
    # Frische Lauf-Lücken (z. B. Kategorieseite) übernehmen - nur keine
    # Zeilen-Lücken, die gerade neu gezählt wurden.
    for schluessel, anzahl in frische.items():
        if not schluessel.startswith("Telekom ") and schluessel not in gezaehlt:
            final[schluessel] = anzahl
    return final


def eintraege_zusammenfuehren(
    alte: list, frische: list, verarbeitete: set, young_modus: bool,
) -> list[dict]:
    """Ausgänge/Varianten-Inventar aus Standard- und Young-Lauf
    zusammenführen: Ein Lauf ersetzt nur die Einträge der Modelle,
    die er neu gelesen hat, und nur seine Kundengruppe - der
    Young-Lauf darf die Standard-Ausgänge nicht löschen und
    umgekehrt. Einträge ohne Kundengruppe (Modell ohne Adresse)
    ersetzt jeder Lauf für sein Modell."""
    gruppe = "young" if young_modus else "Standard"
    final = []
    for eintrag in alte or []:
        if not isinstance(eintrag, dict):
            continue
        if eintrag.get("geraet") in verarbeitete and (
                not eintrag.get("kundengruppe")
                or eintrag.get("kundengruppe") == gruppe):
            continue
        final.append(eintrag)
    for eintrag in frische or []:
        if isinstance(eintrag, dict) and eintrag not in final:
            final.append(eintrag)
    return final


def schreibe(
    zeilen: list[dict], lauf: Lauf, modelle_gelesen: int,
    alte_luecken: dict | None = None, frische_luecken: dict | None = None,
    verarbeitete: set | None = None, young_modus: bool = False,
    summen_probe_zeilen: int = 0, summen_probe_einmal_zeilen: int = 0,
    alter_bericht: dict | None = None,
    modelle_liste: list | None = None,
) -> None:
    """telekom.csv und telekom.json neu schreiben. Alle Zahlen werden aus
    der Tabelle selbst neu gezählt; das Soll kommt aus dem Listen-Abruf
    (`lauf.soll`), nie aus einer festen Zahl."""
    with open(AUSGABE / "telekom.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    mit_summe = sum(1 for z in zeilen if str(z.get("gesamtkosten_eur") or "").strip())
    young_zeilen = [z for z in zeilen if (z.get("kundengruppe") or "") == "young"]
    bericht = {
        "anbieter": "Telekom",
        "modelle_soll": lauf.soll if isinstance(lauf.soll, int) else MODELLE_SOLL,
        "modelle_gelesen": modelle_gelesen,
        "zeilen": len(zeilen),
        "zeilen_mit_gesamtkosten": mit_summe,
        "young_zeilen": len(young_zeilen),
        "modelle_mit_young": len({z.get("geraet") or "" for z in young_zeilen}),
        "summen_probe_zeilen": summen_probe_zeilen,
        # Immer schreiben, auch als 0: Das Tor (Regel 3) vergleicht den
        # Zaehler mit den Einmalzahlungs-Zeilen mit Summe. Fehlt das
        # Feld, ist die Probe nicht zaehlbar und der Lauf ROT - genau
        # das war Befund 1 des Beweis-Laufs vom 11.12.2026: Der
        # Browser-Leser schrieb den Zaehler nie, nur telekom_lauf.py
        # tat es, und der laeuft im Tages-Lauf nicht.
        "summen_probe_einmal_zeilen": summen_probe_einmal_zeilen,
        "luecken": luecken_zusammenfuehren(
            alte_luecken or {}, frische_luecken or {},
            verarbeitete or set(), young_modus, zeilen,
        ),
        "fehler": list(lauf.fehler),
        # Die Geräteliste, die der Leser dieses Laufs gesehen hat
        # (wie Vodafone): Regel 7 trennt damit „nicht mehr in der
        # Liste" von „in der Liste, aber ohne Angebot".
        "modelle_liste": (
            modelle_liste if modelle_liste is not None
            else (alter_bericht or {}).get("modelle_liste") or []),
        "ausgaenge": eintraege_zusammenfuehren(
            (alter_bericht or {}).get("ausgaenge") or [],
            lauf.ausgaenge, verarbeitete or set(), young_modus),
        "varianten_je_modell": eintraege_zusammenfuehren(
            (alter_bericht or {}).get("varianten_je_modell") or [],
            lauf.varianten, verarbeitete or set(), young_modus),
    }
    with open(AUSGABE / "telekom.json", "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)


def zustimmung_klicken(seite) -> None:
    for wahl in _ZUSTIMMUNG:
        try:
            seite.click(wahl, timeout=1500)
            return
        except Exception:  # noqa: BLE001 - kein Dialog, weiter
            continue


def _stand_abfragen(seite):
    """`window.__INITIAL_STATE__.productList` abfragen. Nach dem
    Klick auf die Zustimmung laedt die Seite teils neu; ein
    `evaluate` genau waehrend dieser Navigation wirft
    "Execution context was destroyed" - dann kurz warten und neu
    versuchen, statt den Lauf abzubrechen."""
    for versuch in range(6):
        try:
            return seite.evaluate(
                "() => { const s = window.__INITIAL_STATE__ || {}; "
                "const l = s.productList || {}; "
                "return {daten: (l.data || []).length, gesamt: l.pagination ? "
                "l.pagination.totalItems : null}; }"
            )
        except Exception as exc:  # noqa: BLE001 - Navigation, neu versuchen
            if "Execution context was destroyed" not in str(exc) or versuch == 5:
                raise
            print(f"Kategorie: Seite laedt neu, warte ({versuch + 1}/6)", flush=True)
            seite.wait_for_timeout(3000)
    raise RuntimeError("Kategorieseite: __INITIAL_STATE__ nicht lesbar")


_LISTING_URL = "https://www.telekom.de/shop/api/eshop/bff-de/productOfferings/listing"
_LISTING_BODY = {
    "channel": "OneShop",
    "page": 0,
    "itemPerPage": 24,
    "filterCharacteristics": [],
    "categories": [
        {
            "id": "smartphones",
            "characteristics": [
                {"key": "eligibleMSISDN", "value": ""},
                {"key": "preferredBusinessInteraction", "value": "acquisition"},
            ],
        }
    ],
    "conditions": [],
    "magentaBenefitsEnabled": False,
    "nextMagentaFamily": {},
    "sendNonVisibleFilters": False,
    "filterSlug": "ohne-vertrag",
    "additionalDeviceRequest": False,
    "linkedTariffCategoryId": None,
    "isFunnelJourney": False,
    "buyBackApplied": True,
}
"""Abruftext des Listen-Abrufs, wie die Kategorieseite ihn selbst
schickt (POST, Seite 0, 24 je Seite). Nur die Seitenzahl aendert
sich. Keine Kennungen, keine IDs zum Hochzaehlen: die Seitenzahl
ist der Blaetter-Stand der Liste, wie ihn auch die Seite nutzt."""


def _antwort_schutz(antwort) -> bool:
    """Trägt die Browser-Antwort die Merkmale einer Challenge-Seite?

    Dieselbe Prüfung wie im zentralen Abrufweg (`schutz.ist_challenge`):
    `cf-mitigated`-Kopf oder Challenge-Marken im Text einer
    5xx-Antwort. Ein reiner 503 ohne diese Marken ist ein
    vorübergehender Serverfehler, keine Blockade."""
    if antwort is None:
        return False
    kopf = {str(k).lower(): v
            for k, v in (getattr(antwort, "headers", None) or {}).items()}
    text = ""
    if int(getattr(antwort, "status", 0) or 0) >= 500:
        try:
            text = antwort.body().decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - ohne Text nur der Kopf zählt
            text = ""
    pruef = type("Antwort", (), {
        "headers": kopf,
        "status_code": int(getattr(antwort, "status", 0) or 0),
        "text": text,
    })()
    return ist_challenge(pruef)


def _retry_after_sekunden(antwort) -> float | None:
    kopf = {str(k).lower(): v
            for k, v in (getattr(antwort, "headers", None) or {}).items()}
    wert = str(kopf.get("retry-after") or "").strip()
    return float(wert) if wert.isdigit() else None


def seite_laden(seite, url: str, warte=time.sleep):
    """Eine Seite laden; reinen Serverfehler begrenzt wiederholen.

    Liefert (Antwort, Versuche, Schutz). Wiederholt wird nur HTTP
    500/502/503 ohne Challenge, mit Pause, derselben Seite und
    derselben ehrlichen Kennung - keine Tarnung, kein Kennungswechsel.
    Schutzantworten (202/403/406/429, 503 mit Challenge) kommen sofort
    zurück und bleiben Blockade, kein Wegfall-Beleg. Bleibt es beim
    Serverfehler, steht die letzte Antwort mit der Versuchszahl da;
    der Aufrufer führt sie als ROT mit Grund."""
    antwort = None
    for versuch in range(1, ABRUF_VERSUCHE + 1):
        antwort = seite.goto(url, wait_until="domcontentloaded",
                             timeout=60000)
        seite.wait_for_timeout(SEITEN_WARTEZEIT_MS)
        status = antwort.status if antwort is not None else None
        schutz = _antwort_schutz(antwort)
        if status not in SERVERFEHLER_STATUS or schutz:
            return antwort, versuch, schutz
        if versuch >= ABRUF_VERSUCHE:
            return antwort, versuch, schutz
        pause = WIEDERHOL_PAUSEN[versuch - 1]
        retry_after = _retry_after_sekunden(antwort)
        if retry_after is not None:
            if retry_after > 60.0:
                return antwort, versuch, schutz
            pause = max(pause, retry_after)
        warte(pause)
    return antwort, ABRUF_VERSUCHE, _antwort_schutz(antwort)


def tarifseite_lesen(seite, url: str, tarif_id: str, kurz: str,
                     lauf: Lauf, name: str, geraet_id: str,
                     warte=time.sleep, versuche: int = ABRUF_VERSUCHE):
    """Eine Tarifseite laden und lesen; unvollständige Antwort
    begrenzt wiederholen.

    Liefert (Bündel, Seitentext). Antwortet die Seite mit HTTP 200,
    nennt ihr Zustand aber gar keinen Tarif oder keine Raten
    (`UnvollstaendigeSeite`), ist das eine
    unvollständige Antwort wie ein reiner Serverfehler: begrenzt
    mit Pause wiederholen, gleiche Adresse und Kennung. Bleibt es
    dabei, kommt `UnvollstaendigeSeite` zurück und der Aufrufer führt
    `keine_zeilen` (ROT, kein Wegfall-Beleg). Blockade
    (202/403/406/429/Schutz), Serverfehler nach Wiederholung und
    eine Seite, die einen anderen Tarif nennt, werden nie
    wiederholt und kommen als `TarifseitenFehler` zurück."""
    def _einmal():
        try:
            antwort, abrufe, schutz = seite_laden(
                seite, url, warte=warte)
        except Exception as exc:  # noqa: BLE001 - Grund nennen
            raise TarifseitenFehler(
                "fehler", f"{type(exc).__name__}: {exc}",
                f"Telekom {name} {kurz}: "
                f"{type(exc).__name__}: {exc}") from exc
        finally:
            warte(ABSTAND_SEKUNDEN)
        status = antwort.status if antwort is not None else None
        if status in (202, 403, 406, 429) or schutz:
            raise TarifseitenFehler(
                "blockiert", f"HTTP {status}",
                f"Telekom {name} {kurz}: HTTP {status} "
                "(Prüf-/Schutzseite, kein Umgehen)")
        if status is not None and not 200 <= status < 300:
            # Bleibt es beim Serverfehler, bleibt es ROT mit Grund -
            # kein Wegfall-Beleg.
            raise TarifseitenFehler(
                "fehler", f"HTTP {status} nach {abrufe} Versuch(en)",
                f"Telekom {name} {kurz}: HTTP {status} "
                f"nach {abrufe} Versuch(en)")
        # Die rohe Antwort lesen, NICHT seite.content(): Chrome
        # schreibt beim Serialisieren des DOM das eingebettete
        # Datenobjekt (window.__INITIAL_STATE__) leicht veraendert
        # zurueck, dadurch wird das JSON an einer Stelle ungueltig
        # (iPhone 18 Pro, alle 5 Tarife). Die rohe Antwort ist
        # fehlerfrei.
        text = None
        if antwort is not None:
            try:
                text = antwort.body().decode(
                    "utf-8", errors="replace")
            except Exception:  # noqa: BLE001 - Fallback unten
                text = None
        if not text:
            text = seite.content()
        try:
            buendel = _telekom_seite(
                text, url, tarif_id, kurz, lauf, name, geraet_id)
        except UnvollstaendigeSeite:
            raise
        except GeraeteAbrufFehler as exc:
            raise TarifseitenFehler(
                "keine_zeilen", str(exc),
                f"Telekom {name} {kurz}: {exc}") from exc
        except Exception as exc:  # noqa: BLE001 - Grund nennen
            raise TarifseitenFehler(
                "fehler", f"{type(exc).__name__}: {exc}",
                f"Telekom {name} {kurz}: "
                f"{type(exc).__name__}: {exc}") from exc
        return buendel, text

    return mit_wiederholung(
        _einmal, versuche=versuche,
        pausen=WIEDERHOL_PAUSEN, warte=warte)


def _listing_seite(seite, nr: int, kopfzeilen: dict | None = None):
    """Eine Listenseite ueber den Listen-Abruf der Kategorieseite
    selbst (gleiche Sitzung, gleiche Cookies, im Browser).

    Der Abruf braucht die Kopfzeilen, die die Seite selbst mitschickt
    (`caller`, `channel`, `servicename`, `x-request-status` u. a.) -
    ohne sie antwortet die Schnittstelle mit 500. Die Kopfzeilen werden
    beim Laden der Kategorieseite vom Abruf der Seite selbst
    mitgeschnitten; verbotene Kopfzeilen (Cookie, User-Agent, Referer
    u. a.) setzt der Browser selbst, sie werden herausgenommen."""
    body = dict(_LISTING_BODY)
    body["page"] = nr
    header = {
        "content-type": "application/json",
        "accept": "application/json, text/plain, */*",
    }
    for schluessel, wert in (kopfzeilen or {}).items():
        klein = schluessel.lower()
        if klein in {
            "cookie", "host", "connection", "content-length", "user-agent",
            "referer", "origin", "sec-ch-ua", "sec-ch-ua-mobile",
            "sec-ch-ua-platform", "sec-fetch-dest", "sec-fetch-mode",
            "sec-fetch-site", "accept-encoding", "te",
        }:
            continue
        header[schluessel] = wert
    return seite.evaluate(
        """async (args) => {
          const ant = await fetch(args.url, {method: 'POST',
            headers: args.headers,
            body: JSON.stringify(args.body), credentials: 'include'});
          if (!ant.ok) return {fehler: ant.status,
            retryAfter: ant.headers.get('retry-after'),
            text: (await ant.text()).slice(0, 20000)};
          return await ant.json();
        }""",
        {"url": _LISTING_URL, "body": body, "headers": header},
    )


def _listing_mit_wiederholung(seite, nr: int, kopfzeilen=None,
                              warte=time.sleep):
    """Eine Listenseite; reinen Serverfehler begrenzt wiederholen.

    Dieselbe Regel wie `seite_laden`: nur HTTP 500/502/503 ohne
    Challenge-Marken im Antworttext, mit Pause, gleiche Sitzung und
    Kennung. Liefert (Antwort, Versuche)."""
    antwort = None
    for versuch in range(1, ABRUF_VERSUCHE + 1):
        antwort = _listing_seite(seite, nr, kopfzeilen)
        if not isinstance(antwort, dict) or not antwort.get("fehler"):
            return antwort, versuch
        status = antwort.get("fehler")
        text = str(antwort.get("text") or "").lower()
        if status not in SERVERFEHLER_STATUS or any(
                marke in text for marke in CHALLENGE_MARKEN):
            return antwort, versuch
        if versuch >= ABRUF_VERSUCHE:
            return antwort, versuch
        pause = WIEDERHOL_PAUSEN[versuch - 1]
        retry_after = str(antwort.get("retryAfter") or "").strip()
        if retry_after.isdigit():
            if float(retry_after) > 60.0:
                return antwort, versuch
            pause = max(pause, float(retry_after))
        warte(pause)
    return antwort, ABRUF_VERSUCHE


def kategorieliste_lesen(seite, lauf, kopfzeilen: dict | None = None) -> dict:
    """Die volle Modelliste aus dem Browser.

    Die Kategorieseite schickt ohne Browser nur 10 von 55 Modellen,
    und Blaettern laedt nichts nach (`listingApiCalled` bleibt
    `False`, kein Abruf beim Scrollen). Die Seite selbst ruft aber
    beim Laden den Listen-Abruf (`POST .../productOfferings/listing`,
    Seite 0, 24 je Seite, `resultCount: 55`) - der Lauf ruft ihn in
    derselben Browser-Sitzung fuer die Seiten 0, 1 und 2 auf und
    sammelt so alle Modelle. Faellt der Abruf aus, bleibt die alte
    Blaetter-Methode als Rueckfall (dann nur die 10 Modelle vom
    Server, als benannte Luecke)."""
    antwort, versuche, schutz = seite_laden(seite, KATEGORIE_URL)
    status = antwort.status if antwort is not None else None
    if status is not None and not 200 <= status < 300:
        raise GeraeteAbrufFehler(
            f"Telekom Kategorieseite: HTTP {status} nach {versuche} "
            f"Versuch(en)" + (" (Schutzantwort)" if schutz else ""),
            status=int(status), schutz=schutz)
    seite.wait_for_function(
        "() => window.__INITIAL_STATE__ && window.__INITIAL_STATE__.productList",
        timeout=60000,
    )
    seite.wait_for_timeout(SEITEN_WARTEZEIT_MS)
    # Auf die Kopfzeilen des Abrufs der Seite selbst warten (der Abruf
    # feuert kurz nach dem Laden); ohne sie antwortet die Schnittstelle
    # mit 500. `kopfzeilen` ist dasselbe Objekt, das der Lauscher in
    # main() fuellt.
    for _ in range(20):
        if kopfzeilen:
            break
        seite.wait_for_timeout(1000)
    eintraege: list[dict] = []
    gesamt = None
    for nr in range(5):
        try:
            antwort, versuche = _listing_mit_wiederholung(
                seite, nr, kopfzeilen)
        except Exception as exc:  # noqa: BLE001 - Grund nennen, Rueckfall
            lauf.luecke(f"Telekom Listen-Abruf Seite {nr}: {type(exc).__name__}: {exc}")
            break
        if not isinstance(antwort, dict) or antwort.get("fehler"):
            lauf.luecke(f"Telekom Listen-Abruf Seite {nr}: Status {antwort.get('fehler') if isinstance(antwort, dict) else 'keine Antwort'} nach {versuche} Versuch(en)")
            break
        if gesamt is None:
            gesamt = antwort.get("resultCount")
        daten = antwort.get("data") or []
        print(
            f"Kategorie: Listen-Abruf Seite {nr}: {len(daten)} Eintraege "
            f"(gesamt {gesamt})",
            flush=True,
        )
        eintraege.extend(d for d in daten if isinstance(d, dict))
        if not daten:
            break
        if isinstance(gesamt, int) and len(eintraege) >= gesamt:
            break
        time.sleep(ABSTAND_SEKUNDEN)
    if eintraege:
        return {"daten": eintraege, "gesamt": gesamt}
    lauf.fehler.append("Listen-Abruf liefert keine Eintraege - Rueckfall: Blaettern")
    return _kategorieliste_blaettern(seite)


def _kategorieliste_blaettern(seite) -> dict:
    """Rueckfall: nach unten blaettern, bis die Liste nicht mehr
    waechst oder `totalItems` erreicht ist."""
    zustimmung_klicken(seite)
    try:
        seite.wait_for_load_state("load", timeout=30000)
    except Exception:  # noqa: BLE001 - weiter, _stand_abfragen versucht es neu
        pass
    seite.wait_for_function(
        "() => window.__INITIAL_STATE__ && window.__INITIAL_STATE__.productList",
        timeout=60000,
    )
    seite.wait_for_timeout(SEITEN_WARTEZEIT_MS)
    def stand():
        return _stand_abfragen(seite)
    letzter = stand()
    print(f"Kategorie: {letzter['daten']} von {letzter['gesamt']} Eintraegen (Server)", flush=True)
    ohne_wachstum = 0
    for _ in range(40):
        if letzter["gesamt"] and letzter["daten"] >= letzter["gesamt"]:
            break
        for wahl in _MEHR_LADEN:
            try:
                seite.click(wahl, timeout=1500)
                break
            except Exception:  # noqa: BLE001 - kein Knopf, weiter mit Blaettern
                continue
        seite.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        seite.wait_for_timeout(2500)
        neu = stand()
        print(f"Kategorie: {neu['daten']} von {neu['gesamt']} Eintraegen", flush=True)
        if neu["daten"] == letzter["daten"]:
            ohne_wachstum += 1
            if ohne_wachstum >= 3:
                break
        else:
            ohne_wachstum = 0
        letzter = neu
    daten = seite.evaluate(
        "() => (window.__INITIAL_STATE__.productList || {}).data || []"
    )
    return {"daten": daten, "gesamt": letzter["gesamt"]}


def _ersetze_gruppe(zeilen_pro_modell: dict, fortschritt: dict, jung: bool) -> None:
    """Fortschritt-Einträge je Modell in die Zeilen je Modell übernehmen.

    Nur für Modelle, die in der Tabelle noch gar keine Zeilen haben: Die
    Tabelle ist die neuere Quelle - `schreibe()` schreibt sie nach jedem
    Modell neu, und `neu_berechnen.py` kann sie danach neu rechnen
    (flacher Tarifpreis, 08.12.2026: 742 statt 503 Zeilen mit Summe).
    Ein Fortschritt-Eintrag, der über Tabellen-Zeilen gelegt würde,
    stellte den alten Stand wieder her. Der einzige Fall, in dem der
    Fortschritt neuer ist als die Tabelle, ist ein Abbruch zwischen
    Fortschritt-Eintrag und Tabellen-Schreiben - dann hat das Modell
    noch keine Zeilen."""
    for name, eintrag in fortschritt.items():
        if eintrag.get("status") != "gelesen":
            continue
        if zeilen_pro_modell.get(name):
            continue
        zeilen_pro_modell[name] = list(eintrag.get("zeilen") or [])


def main() -> int:
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description="Telekom im Browser lesen")
    parser.add_argument("--young", action="store_true",
                        help="nur Young-Tarife (S/M/L/XL Young)")
    parser.add_argument("--nur-modelle", default="",
                        help="nur diese Modelle (Komma-getrennt, exakte Namen)")
    parser.add_argument("--erneut", action="store_true",
                        help="Modelle neu lesen, auch wenn sie schon im "
                        "Fortschritt stehen")
    args = parser.parse_args()
    nur = {n.strip() for n in args.nur_modelle.split(",") if n.strip()}
    tarife = TELEKOM_TARIFE_YOUNG if args.young else TELEKOM_TARIFE
    protokoll_pfad = FORTSCHRITT_YOUNG if args.young else FORTSCHRITT

    lauf = Lauf("Telekom-Browser-Young" if args.young else "Telekom-Browser")
    fortschritt = lade_fortschritt()
    fortschritt_young = lade_fortschritt(FORTSCHRITT_YOUNG)
    fortschritt_aktiv = fortschritt_young if args.young else fortschritt
    alte_zeilen = lade_alte_zeilen()
    alter_bericht = lade_alten_bericht()
    alte_luecken = alter_bericht.get("luecken") or {}
    verarbeitete: set = set()
    unvollstaendig = 0
    frische_modell_luecken: dict = {}
    modelle_liste = None
    zeilen_pro_modell: dict[str, list[dict]] = {}

    print(
        f"Telekom-Browser{' Young' if args.young else ''}: "
        f"{len(fortschritt_aktiv)} Modelle schon im Fortschritt, "
        f"{len(alte_zeilen)} alte Zeilen",
        flush=True,
    )
    proxy = os.environ.get("PLAYWRIGHT_PROXY_SERVER") or os.environ.get("https_proxy") or ""
    start_args = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--disable-blink-features=AutomationControlled",
        "--disable-http2",
    ]
    start_kwargs: dict = {"headless": True, "args": start_args}
    if os.path.exists(SANDBOX_CHROMIUM):
        # Diese VM: Sandbox-Chromium mit SOCKS5-Bruecke zum Ausgangs-Proxy.
        socks5_proxy_sicherstellen()
        start_args.insert(0, f"--hatch-sandbox-proxy=socks5:{SOCKS5_SOCKET}")
        start_args.append("--ignore-certificate-errors")
        start_kwargs["executable_path"] = SANDBOX_CHROMIUM
    elif proxy:
        # GitHub Actions: normales Playwright-Chromium mit Proxy-Angabe.
        start_kwargs["proxy"] = {"server": proxy}
        start_args.append("--ignore-certificate-errors")

    with sync_playwright() as p:
        browser = p.chromium.launch(**start_kwargs)
        try:
            seite = browser.new_page(
                user_agent=BROWSER_UA,
                viewport={"width": 1366, "height": 900},
                locale="de-DE",
            )
            seite.route(
                "**/*",
                lambda route: (
                    route.abort()
                    if route.request.resource_type in {"image", "media", "font"}
                    else route.continue_()
                ),
            )
            # Die Kopfzeilen des Listen-Abrufs der Seite selbst
            # mitschneiden - der eigene Abruf braucht sie (sonst 500).
            listen_kopfzeilen: dict = {}

            def _merke_listen_abruf(anfrage) -> None:
                if "productOfferings/listing" in anfrage.url and not listen_kopfzeilen:
                    listen_kopfzeilen.update(dict(anfrage.headers))

            seite.on("request", _merke_listen_abruf)
            liste = kategorieliste_lesen(seite, lauf, listen_kopfzeilen)
            daten = liste["daten"]
            gesamt = liste["gesamt"]
            # Das Soll kommt aus dem Listen-Abruf (`resultCount`), nie aus
            # einer festen Zahl.
            if isinstance(gesamt, int):
                lauf.soll = gesamt
            html = seite.content()
            links = telekom._produktlinks(html, KATEGORIE_URL)
            modelle: dict[str, dict] = {}
            for eintrag in daten:
                if not isinstance(eintrag, dict):
                    continue
                name = str(eintrag.get("name") or "").strip()
                if not name or name in modelle:
                    continue
                marke = str(eintrag.get("brandSlug") or "").strip()
                # Adresse: erst die echte Adresse aus der Seite, sonst aus
                # Marke + Produkt-Kennung gebaut (Muster der Seite:
                # /shop/geraet/<marke>/<produkt>/). Geprueft an den 10
                # Modellen vom Server: gebaut und verlinkt stimmen ueberein.
                adresse = telekom._passende_adresse(eintrag, links)
                produkt = str(eintrag.get("productSlug") or "").strip()
                if not adresse and marke and produkt:
                    adresse = f"https://www.telekom.de/shop/geraet/{marke}/{produkt}/"
                modelle[name] = {"brandSlug": marke, "url": adresse}
            print(
                f"Kategorie im Browser: {len(modelle)} Modelle "
                f"(Seite meldet {gesamt})",
                flush=True,
            )
            # Frische Geräteliste des Laufs; ein Teillauf
            # (--nur-modelle) ersetzt sie nicht.
            modelle_liste = None if nur else [
                {"name": name, "url": eintrag.get("url") or ""}
                for name, eintrag in sorted(modelle.items())]
            if isinstance(gesamt, int) and gesamt > len(modelle):
                lauf.luecken[
                    "Kategorieseite liefert im Browser nur "
                    f"{len(modelle)} von {gesamt} Modellen"
                ] = gesamt - len(modelle)
                lauf.fehler.append(
                    f"Kategorieseite meldet totalItems={gesamt}; im Browser "
                    f"lesbar sind nur {len(modelle)} Modelle"
                )
            # Zeilen je Modell: alte Zeilen behalten, neue ersetzen sie -
            # je Gruppe (Standard/Young) getrennt, damit ein Lauf die
            # Zeilen des anderen nicht verliert.
            zeilen_pro_modell: dict[str, list[dict]] = {}
            for zeile in alte_zeilen:
                zeilen_pro_modell.setdefault(zeile.get("geraet") or "", []).append(zeile)
            _ersetze_gruppe(zeilen_pro_modell, fortschritt, jung=False)
            _ersetze_gruppe(zeilen_pro_modell, fortschritt_young, jung=True)
            with open(protokoll_pfad, "a", encoding="utf-8") as protokoll:
                for name, eintrag in modelle.items():
                    if nur and name not in nur:
                        continue
                    if (
                        not args.erneut
                        and name in fortschritt_aktiv
                        and fortschritt_aktiv[name].get("status") == "gelesen"
                    ):
                        continue
                    luecken_vor = set(lauf.luecken)
                    probe_vor = lauf.summen_probe_ok
                    probe_einmal_vor = lauf.summen_probe_einmal_ok
                    marke = str(eintrag.get("brandSlug") or "").strip()
                    geraet_id = device_id(marke, name)
                    basis = _basis_url(str(eintrag.get("url") or ""))
                    if not basis.startswith("https://www.telekom.de/shop/geraet/"):
                        lauf.luecke(f"Telekom {name}: keine Produktadresse auf der Kategorieseite")
                        lauf.ausgang({
                            "geraet": name, "ausgang": "fehler",
                            "grund": "keine Produktadresse auf der "
                                     "Kategorieseite", "url": basis})
                        protokoll.write(json.dumps({"modell": name, "status": "keine_adresse"}, ensure_ascii=False) + "\n")
                        protokoll.flush()
                        verarbeitete.add(name)
                        frische_modell_luecken.update({
                            k: lauf.luecken[k] for k in lauf.luecken
                            if k not in luecken_vor and k.startswith("Telekom ")
                        })
                        continue
                    paare = []
                    erste_seite: str | None = None
                    for kurz, tarif_id in tarife.items():
                        if args.young:
                            url = (
                                f"{basis}?tariffId={tarif_id}"
                                f"&tariffCategoryId={TELEKOM_TARIFKATEGORIE_YOUNG}"
                            )
                        else:
                            url = f"{basis}?tariffId={tarif_id}"
                        try:
                            # Reiner Serverfehler und unvollständige
                            # Antwort (kein Tarif, keine Raten)
                            # werden begrenzt wiederholt;
                            # Schutzantwort nie (tarifseite_lesen).
                            buendel, text = tarifseite_lesen(
                                seite, url, tarif_id, kurz, lauf,
                                name, geraet_id, versuche=(
                                    ABRUF_VERSUCHE
                                    if unvollstaendig < UNVOLLSTAENDIG_BIS
                                    else 1))
                        except UnvollstaendigeSeite as exc:
                            unvollstaendig += 1
                            lauf.luecke(f"Telekom {name} {kurz}: {exc}")
                            ausgang_fuer_tarif(
                                lauf, name, kurz, "keine_zeilen",
                                str(exc), url)
                            continue
                        except TarifseitenFehler as exc:
                            lauf.luecke(exc.luecke)
                            ausgang_fuer_tarif(
                                lauf, name, kurz, exc.ausgang,
                                exc.grund, url)
                            continue
                        if erste_seite is None:
                            erste_seite = text
                        paare.extend((b, name) for b in buendel)
                    if erste_seite is not None and not args.young:
                        # Die pauschale Young-Lücke steht nur, solange das
                        # Modell noch keine Young-Zeilen hat: Hat es welche
                        # (Young-Lauf lief schon), wäre sie falsch - die
                        # Young-Lücken je Tarif stehen dann schon einzeln da.
                        hat_young = any(
                            (z.get("kundengruppe") or "") == "young"
                            for z in zeilen_pro_modell.get(name) or []
                        )
                        try:
                            _varianten_luecken(
                                telekom.zustand(erste_seite), name, lauf,
                                young_versucht=hat_young,
                            )
                        except GeraeteAbrufFehler as exc:
                            lauf.luecke(f"Telekom {name}: Varianten nicht lesbar ({exc})")
                    zeilen = [zeile_fuer_tabelle(b, lauf, n) for b, n in paare]
                    if args.young:
                        # Jedes Modell bekommt entweder Young-Zeilen oder
                        # eine benannte Lücke mit Shop-Grund (die
                        # Tarif-Fehler oben nennen ihn je Tarif).
                        if not zeilen and not any(
                            k.startswith(f"Telekom {name}")
                            for k in lauf.luecken
                        ):
                            lauf.luecke(
                                f"Telekom {name}: Young-Tarif nicht belegt "
                                "(Shop nennt keinen Young-Tarif mit Gerät)"
                            )
                            for kurz in tarife:
                                ausgang_fuer_tarif(
                                    lauf, name, kurz, "kein_angebot",
                                    "Shop nennt keinen Young-Tarif "
                                    "mit Gerät", basis)
                        behalten = [
                            z for z in zeilen_pro_modell.get(name) or []
                            if (z.get("kundengruppe") or "") != "young"
                        ]
                    else:
                        behalten = [
                            z for z in zeilen_pro_modell.get(name) or []
                            if (z.get("kundengruppe") or "") == "young"
                        ]
                    zeilen_pro_modell[name] = behalten + zeilen
                    eintrag_neu = {
                        "modell": name,
                        "status": "gelesen",
                        "zeilen": zeilen,
                        "summen_probe": lauf.summen_probe_ok - probe_vor,
                        "summen_probe_einmal": (
                            lauf.summen_probe_einmal_ok - probe_einmal_vor),
                    }
                    fortschritt_aktiv[name] = eintrag_neu
                    protokoll.write(
                        json.dumps(eintrag_neu, ensure_ascii=False) + "\n"
                    )
                    protokoll.flush()
                    verarbeitete.add(name)
                    frische_modell_luecken.update({
                        k: lauf.luecken[k] for k in lauf.luecken
                        if k not in luecken_vor and k.startswith("Telekom ")
                    })
                    alle = [z for zs in zeilen_pro_modell.values() for z in zs]
                    schreibe(
                        alle, lauf,
                        len([m for m in zeilen_pro_modell if zeilen_pro_modell[m]]),
                        alte_luecken, frische_modell_luecken, verarbeitete,
                        young_modus=args.young,
                        summen_probe_zeilen=summen_probe_alle(
                            (fortschritt, fortschritt_young)),
                        summen_probe_einmal_zeilen=summen_probe_alle(
                            (fortschritt, fortschritt_young),
                            "summen_probe_einmal"),
                        alter_bericht=alter_bericht,
                        modelle_liste=modelle_liste,
                    )
                    print(
                        f"Telekom-Browser{' Young' if args.young else ''}: "
                        f"{name} gelesen "
                        f"({len(zeilen)} Zeilen, {len(modelle)} Modelle insgesamt)",
                        flush=True,
                    )
        finally:
            browser.close()
    alle = [z for zs in zeilen_pro_modell.values() for z in zs]
    modelle_gelesen = len([m for m in zeilen_pro_modell if zeilen_pro_modell[m]])
    schreibe(
        alle, lauf, modelle_gelesen,
        alte_luecken, frische_modell_luecken, verarbeitete,
        young_modus=args.young,
        summen_probe_zeilen=summen_probe_alle(
            (fortschritt, fortschritt_young)),
        summen_probe_einmal_zeilen=summen_probe_alle(
            (fortschritt, fortschritt_young), "summen_probe_einmal"),
        alter_bericht=alter_bericht,
        modelle_liste=modelle_liste,
    )
    mit_summe = sum(1 for z in alle if str(z.get("gesamtkosten_eur") or "").strip())
    soll = lauf.soll if isinstance(lauf.soll, int) else MODELLE_SOLL
    print(
        f"Telekom-Browser{' Young' if args.young else ''}: "
        f"{modelle_gelesen} von {soll} Modellen, "
        f"{len(alle)} Zeilen, {mit_summe} mit Gesamtkosten",
        flush=True,
    )
    print(f"geschrieben: {AUSGABE / 'telekom.csv'} ({len(alle)} Zeilen)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
