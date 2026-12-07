"""Text- und Regelhilfen der einen Gerätemethode: robots.txt-Besuchszeit und
zerlegte Beträge im Seitentext.

Kurze Zeilen ohne Buchstaben (freenet: „469“ / „.“ / „00“ / „€“ als eigene
Elemente) gehören zu einem Betrag und werden vor dem Lesen zusammengefügt.
"""

from __future__ import annotations

import re
from datetime import datetime

_ZAHLSTUECK = re.compile(r"^[\d.,–-]{1,7}$|^€$")
_BESUCHSZEIT = re.compile(r"^\s*visit-time\s*:\s*(\d{4})\s*-\s*(\d{4})", re.I | re.M)


def besuchszeit(robots: str) -> tuple[int, int] | None:
    """``Visit-time: 0200-0800`` aus robots.txt als Minuten (UTC), sonst None.
    Steht die Zeile irgendwo in der Datei, gilt sie: die strengere Lesart."""
    treffer = _BESUCHSZEIT.search(robots)
    if not treffer:
        return None
    a, e = (int(x[:2]) * 60 + int(x[2:]) for x in treffer.groups())
    return a, e


def in_besuchszeit(fenster: tuple[int, int] | None, jetzt: datetime) -> bool:
    """Wahr ohne Fenster oder wenn ``jetzt`` (UTC) darin liegt."""
    if fenster is None:
        return True
    m = jetzt.hour * 60 + jetzt.minute
    a, e = fenster
    return a <= m < e if a <= e else (m >= a or m < e)


def zahlen_fuegen(zeilen: list[str]) -> list[str]:
    """Fügt aufeinanderfolgende Zahlstücke zu einer Zeile: „469 / . / 00 / €“
    wird „469.00 €“; das Eurozeichen hängt an der Zeile davor."""
    aus: list[str] = []
    stueck = False
    for z in zeilen:
        if _ZAHLSTUECK.match(z) and aus and (stueck or z == "€"):
            aus[-1] += (" " if z == "€" else "") + z
        else:
            aus.append(z)
        stueck = bool(_ZAHLSTUECK.match(z)) and z != "€"
    return aus


def seitentext(roh: str) -> str:
    """Seitentext in einer Zeile, mit zusammengefügten Beträgen (für Zitate)."""
    zeilen = [z.strip() for z in roh.splitlines() if z.strip()]
    return " ".join(" ".join(zahlen_fuegen(zeilen)).split())


_ELEMENTE_JS = r"""
(wurzel) => {
  const sichtbar = (e) => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden";
  };
  // Bei verschachtelten Fenstern das äußerste nehmen, damit der Fußbereich dabei ist
  const kandidaten = wurzel
    ? [...document.querySelectorAll(wurzel)].filter(sichtbar) : [document.body];
  const root = kandidaten.find(
    (e) => !kandidaten.some((o) => o !== e && o.contains(e)));
  if (!root) return [];
  const pfad = (e) => {
    const t = [];
    for (let k = e; k && k !== document.body; k = k.parentElement) {
      // Zufalls-ids (Ziffern, react, ":") wechseln beim Neuladen: nicht nutzen
      if (k.id && !/\d{3}|react|:/i.test(k.id)
          && document.querySelectorAll("#" + CSS.escape(k.id)).length === 1) {
        t.unshift("#" + CSS.escape(k.id)); return t.join(" > ");
      }
      let n = 1;
      for (let s = k.previousElementSibling; s; s = s.previousElementSibling)
        if (s.tagName === k.tagName) n++;
      t.unshift(k.tagName.toLowerCase() + ":nth-of-type(" + n + ")");
    }
    return "body > " + t.join(" > ");
  };
  // Text des nächsten Vorfahren mit Text, für Eingaben ohne eigene Beschriftung
  const umgebung = (e) => {
    for (let k = e.parentElement, i = 0; k && i < 4; k = k.parentElement, i++)
      if ((k.innerText || "").trim()) return k.innerText;
    return "";
  };
  const sel = "button, a[href], input[type=radio], label, select, [role=button], "
    + "[role=radio], [role=tab], [role=option], [aria-pressed], [aria-checked]";
  // Ein Eingabefeld mit sichtbarer Beschriftung nicht doppelt aufnehmen: geklickt
  // wird wie von einem Menschen die Beschriftung (das Feld selbst ist oft 1×1 Pixel
  // groß und verdeckt). Die Beschriftung erbt dafür den Zustand ihres Feldes.
  const doppelt = (e) => e.tagName === "INPUT" && e.labels
    && [...e.labels].some((l) => sichtbar(l) && (l.innerText || "").trim());
  const zustand = (e) => {
    const feld = e.tagName === "LABEL" ? e.control : e;
    return (feld && feld.checked === true)
      || ["aria-pressed", "aria-checked", "aria-selected"]
        .some((a) => e.getAttribute(a) === "true");
  };
  return [...root.querySelectorAll(sel)]
    .filter((e) => sichtbar(e) && !e.disabled && !doppelt(e)).map((e) => ({
    text: (e.innerText || (e.labels && e.labels[0] && e.labels[0].innerText)
      || e.getAttribute("aria-label")
      || umgebung(e) || e.value || "")
      .replace(/[\s­]+/g, " ").trim().slice(0, 80),
    markiert: zustand(e),
    pfad: pfad(e),
    href: e.tagName === "A" && e.href ? e.href : null,
    y: Math.round(e.getBoundingClientRect().top + window.scrollY),
  })).filter((e) => e.text);
}
"""
