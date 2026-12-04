"""Probe: Öffnet jede Startseite aus config/geraete_methode.yaml im echten
Chromium mit ehrlicher Kennung und hält Status, Titel, Textlänge, Zahl der
Links und ein Bild fest. Keine KI, kein Klick außer der Cookie-Ablehnung."""

import json
import sys
import time
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

KENNUNG_ZUSATZ = " TelcoRadar/1.0 (Wettbewerbsbeobachtung)"


def main() -> int:
    aus = Path(sys.argv[1])
    aus.mkdir(parents=True, exist_ok=True)
    anbieter = yaml.safe_load(Path("config/geraete_methode.yaml").read_text())
    ergebnis = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for a in anbieter["anbieter"]:
            seite = browser.new_page(locale="de-DE", viewport={"width": 1440, "height": 1000})
            zeile = {"name": a["name"], "start": a["start"]}
            try:
                antwort = seite.goto(a["start"], wait_until="domcontentloaded", timeout=45000)
                zeile["status"] = antwort.status if antwort else None
                for _ in range(3):  # einer JS-Prüfung Zeit geben, ohne etwas zu tun
                    time.sleep(5)
                    if len(seite.inner_text("body")) > 2000:
                        break
                zeile["titel"] = seite.title()[:120]
                zeile["textlaenge"] = len(seite.inner_text("body"))
                zeile["links"] = seite.eval_on_selector_all("a[href]", "e => e.length")
                zeile["url_am_ende"] = seite.url
                seite.screenshot(path=str(aus / f"{a['name'].replace('&', 'und').replace(' ', '_')}.png"))
            except Exception as fehler:  # noqa: BLE001
                zeile["fehler"] = f"{type(fehler).__name__}: {str(fehler)[:200]}"
            ergebnis.append(zeile)
            print(json.dumps(zeile, ensure_ascii=False), flush=True)
            seite.close()
        browser.close()
    (aus / "startseiten.json").write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
