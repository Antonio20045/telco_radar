# PoC: iPhone 17 über 6 Anbieter — Anleitung

Stand: 07.12.2026, Zweig `probe/daten-poc`. Ein Gerät (iPhone 17), eine
gemeinsame Tabelle, eine Gesamtkosten-Rechnung.

## Was der PoC macht

`poc_iphone17.py` ruft die Preise für das iPhone 17 bei Telekom, Vodafone,
o2, MediaMarkt/Saturn (gleiche Tarifwelt, zwei Verkaufsnamen) und congstar
als Daten im Hintergrund ab — nicht per Klick durch die Seiten. Die
vorhandenen Leser im Repo liefern die Zeilen, ein neuer kleiner
Telekom-Leser liest die Produktseite je Tarif (`window.__INITIAL_STATE__`).
Die Gesamtkosten rechnet die vorhandene Funktion `kosten_ueber()`; Aktionen
(Cashback, Eintausch, Tarifrabatt) stehen daneben und werden nie in die
Summe eingerechnet. Was fehlt, steht als benannte Lücke in der Tabelle,
nie als 0.

Ergebnisse: `tabelle-iphone17.csv` (eine Zeile je Kombination) und
`zusammenfassung.json` (je Anbieter: Abrufe, Zeilen, Zeilen mit
Gesamtkosten, Lücken, Fehler).

## Start (im Repo-Wurzelverzeichnis)

```bash
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
  POC_CA_BUNDLE=~/workspace/telco-radar/ca-bundle.pem \
  ~/workspace/telco-radar/venv/bin/python outputs/poc-daten/poc_iphone17.py
```

- `NO_PROXY`: Die VM setzt eine Proxy-Liste, die den Abruf sonst mit
  einer ungültigen Adresse scheitern lässt.
- `POC_CA_BUNDLE`: Nur auf dem Testrechner nötig. Der Ausgangs-Proxy legt
  sein eigenes Zertifikat dazwischen; das Bündel ist certifi plus die
  Proxy-CA. Die Prüfung bleibt an, es wird nichts abgeschaltet. Ohne die
  Variable läuft der Lauf mit dem certifi-Bündel des Repos.
- Der Lauf hält robots.txt, Besuchszeiten und Abstände über die
  Abrufschleuse des Repos ein. Bei 403, Captcha oder Cloudflare bricht der
  Lauf für den Anbieter ab und meldet das als Lücke — kein Umgehen.

## Bekannte offene Punkte (Stand 07.12.2026)

- Vodafone-Geräteliste: Der Abruf ist langsam und ist zweimal mit
  Zeitüberschreitung gescheitert (Probe und PoC-Lauf). Beim nächsten Lauf
  erneut versuchen; falls nötig, die Wartezeit für diesen einen Abruf
  erhöhen.
- Telekom: Nur die 256-GB-Variante. Die 512-GB-Auswahl über die Seite ist
  nicht gelöst (Aufpreis 250 € steht in den Daten, aber kein Weg, die
  Variante abzurufen). Young-Tarife und „Keine Vertragslaufzeit" sind
  nicht belegt.
- Einmalzahlung mit Tarif: Die Tabelle führt sie als eigene Zahlweise
  („Einmalzahlung mit Tarif"). Eine Regel, ob sie in die Gesamtkosten
  gehört, steht noch aus.
- Vodafone FamilyCard-„sub": Gerät steckt im Tarifpreis, keine eigene
  Geräterate — ob die Rechnung so einen Satz als Lücke führt, muss der
  Probelauf zeigen.
- Tarifwelt-Preiswechsel (`pricingIntervals`) wird nur als Ja/Nein
  gemerkt, nicht als Preis.
- Widerspruch in den Unterlagen: `config/geraete_quellen.yaml` sagt
  MediaMarkt/Saturn Tarifwelt `aktiv: true`, der Kopf von
  `src/telco_radar/collect/geraete/tarifwelt.py` sagt „offen, deshalb
  `aktiv: false`" (Grund in der Config: „heute kein Bündel geliefert").
  Der PoC ruft die Tarifwelt direkt auf; die Stufe muss erst in den
  normalen Ablauf aufgenommen werden.
- congstar hat keinen XL-Tarif (nur XS/S/M/L).
