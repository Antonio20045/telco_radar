"""Vergleicht die Zeilen der Probe mit dem Stand auf main (nur Ausgabe)."""
import csv
import io
import subprocess
import sys

sys.path.insert(0, "src")
from telco_radar.preise.zeilen import zeilen_schluessel

datei, tag, *geraete = sys.argv[1:]
alt = subprocess.run(
    ["git", "show", "origin/main:outputs/poc-daten/teile/telekom.csv"],
    capture_output=True, text=True, check=True,
).stdout
soll = {zeilen_schluessel(z): z for z in csv.DictReader(io.StringIO(alt)) if z["geraet"] in geraete}
with open(datei, encoding="utf-8") as f:
    ist = {zeilen_schluessel(z): z for z in csv.DictReader(f)
           if z["geraet"] in geraete and z["abgerufen_am"] == tag}
felder = ["geraet_zuzahlung", "geraet_monatsrate", "tarif_monatlich", "anschlusspreis", "tarif_phasen"]
anders = [(k, f, soll[k][f], ist[k][f]) for k in soll.keys() & ist.keys() for f in felder if soll[k][f] != ist[k][f]]
print(f"VERGLEICH: {len(soll)} Zeilen auf main, {len(ist)} in der Probe, "
      f"{len(soll.keys() - ist.keys())} fehlen, {len(ist.keys() - soll.keys())} neu, {len(anders)} Werte anders")
for zeile in [*sorted(soll.keys() - ist.keys())[:5], *sorted(ist.keys() - soll.keys())[:5], *anders[:10]]:
    print("  ", zeile)
if not ist or soll.keys() - ist.keys():
    sys.exit(1)
