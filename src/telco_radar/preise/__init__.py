"""Die Gerätepreise eines Tages: lesen, rechnen, prüfen, ablegen.

`preise_holen.py` im Wurzelverzeichnis startet die Schritte nacheinander:
je Anbieter ein Leser (`vodafone`, `o2` mit `o2_nachmessen`, `telekom_browser`
mit `telekom`, `congstar` mit `congstar_einmalzahlung`, `tarifwelt`), danach
`neu_berechnen` und `abgleich` für diesen Anbieter; am Ende für alle
`neu_berechnen`, `berichte_neu_zaehlen` und `zusammenfuehren`.
Ihre Ergebnisse liegen unter `outputs/poc-daten/`.
"""
