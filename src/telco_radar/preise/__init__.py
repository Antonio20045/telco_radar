"""Die Gerätepreise eines Tages: lesen, rechnen, abgleichen, ablegen.

`tageslauf` startet die Schritte nacheinander: je Anbieter ein Leser (`vodafone`,
`o2` mit `o2_nachmessen`, `telekom_browser` mit `telekom`, `congstar` mit
`congstar_einmalzahlung`, `tarifwelt`), danach `neu_berechnen` und `abgleich` für
diesen Anbieter; am Ende für alle `neu_berechnen` und `zusammenfuehren`.
Ihre Ergebnisse liegen unter `outputs/poc-daten/`, die Seite liest sie dort.
"""
