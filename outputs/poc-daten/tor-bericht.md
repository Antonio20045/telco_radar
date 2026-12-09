# Vollständigkeits-Tor - Bericht

Stand: 2026-12-09
Urteil: **ROT**

Tabelle: 9174 Zeilen, 9174 mit Gesamtkosten.

## Zählbasis je Anbieter

- Vodafone: 48 von 48 aus der Geräteliste (api.vodafone.de), Stand 2026-12-09.
- o2: 71 von 71 aus dem Katalog, Stand 2026-12-09.
- Telekom: 55 von 55 aus der Shop-Liste, Stand 2026-12-09.
- congstar: 32 von 33 aus der Sitemap (devices.xml), Stand 2026-12-09.
- Tarifwelt: 35 von 42 aus der handgepflegten Modellliste (42 Slugs), Stand 2026-12-09 - die Liste selbst ist ungeprüft (Regel 2).

## Benannte Lücken (Shop-belegter Grund)

- [congstar, Regel 1] Fehlt in den Zeilen, benannt: https://www.congstar.de/geraete/samsung/samsung-galaxy-xcover-7-ee/ (https://www.congstar.de/geraete/samsung/samsung-galaxy-xcover-7-ee/: HTTP 307)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-17 (Apple iPhone 17 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-17e (Apple iPhone 17e - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: google-pixel-10a (Google Pixel 10a - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: honor-600 (600 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: motorola-edge-70 (Edge 70 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: samsung-galaxy-s26-plus (Galaxy S26 Plus - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: xiaomi-redmi-17 (Redmi 17 - nicht lieferbar)
- [alle, Regel 7] 36 Zeilen verschwunden, Variante vom Shop als nicht vorrätig benannt (OUT_OF_STOCK, Lückenliste): ['Telekom Apple iPhone 17 Pro 256 GB tiefblau / MagentaMobil S Young', 'Telekom Apple iPhone 17 Pro 256 GB tiefblau / MagentaMobil S Young', 'Telekom Apple iPhone 17 Pro 256 GB tiefblau / MagentaMobil S Young']

## ROT - Lauf scheitert, keine Tabelle freigegeben

- [o2, Regel 1] Fehlen in den Zeilen: ['apple iphone 16 (gebraucht)', 'apple iphone 16 pro (gebraucht)'] (2 von 71 Katalog-Geräten).
- [o2, Regel 1] Zeilen ohne Katalogeintrag: ['apple iphone 16 (gebraucht) (b)', 'apple iphone 16 pro (gebraucht)(b)']
- [congstar, Regel 2] Übersicht nennt keine Geräte-Adressen (Seite lädt per JavaScript) - zweite Liste nicht prüfbar.
- [Tarifwelt, Regel 2] Keine zweite Liste: die Modellliste ist handgepflegt (42 Slugs) und gegen nichts geprüft. Die Zahl '87 Sitemap-Seiten' steht in keiner Datei - sie ist kein Beleg. Eine Sitemap-Prüfung der Modellliste muss erst gebaut werden.
- [alle, Regel 6] Gegenprüfung ist nicht von heute - veraltet.
- [o2, Regel 6] o2 Samsung Galaxy A17 5G / O2 Mobile L mit 300 GB+ (24 Mon.): Seite nennt ein anderes Angebot als die Tabelle (gemessen: {'angebot': 'privatkunden-samsung-galaxy-a17-128gb-5g-schwarz-24xhigh', 'laufzeit': 24, 'rate': 11.0, 'tarif_rate': 20.99, 'anzahlung': 7.0, 'anschluss': 39.99, 'summe': 31.99, 'slug': 'o2-mobile-on-demand-m', 'name': 'O2 Mobile on Demand M mit 50 GB+ (24 Mon.)', 'anzeige': 'O2 Mobile on Demand M mit 50 GB+'}).
- [congstar, Regel 6] congstar Apple iPhone 16 / Allnet Flat L: Apple iPhone 16 / Allnet Flat L - geraet_zuzahlung in der Tabelle 649.0, im Neuabruf 1.0.
- [congstar, Regel 6] congstar Apple iPhone 16 / Allnet Flat L: Apple iPhone 16 / Allnet Flat L - geraet_monatsrate in der Tabelle None, im Neuabruf 27.0.
- [congstar, Regel 3] Stichprobe gescheitert (TypeError: unsupported format string passed to NoneType.__format__).
- [alle, Regel 7] 21 Preisänderungen über 25 % - im Neuabruf bestätigen: ['Telekom Samsung Galaxy S26 / MagentaMobil XS: geraet_zuzahlung 199.0 -> 99.0', 'Telekom Samsung Galaxy S26 / MagentaMobil XS: geraet_zuzahlung 199.0 -> 99.0', 'Telekom Samsung Galaxy S26 / MagentaMobil XS: geraet_zuzahlung 199.0 -> 99.0', 'Telekom Samsung Galaxy S26 / MagentaMobil S: geraet_zuzahlung 199.0 -> 99.0', 'Telekom Samsung Galaxy S26 / MagentaMobil S: geraet_zuzahlung 199.0 -> 99.0']

## Young-Testfall

- [Vodafone, OK] Young-Zeilen: 1200
- [o2, OK] Young-Zeilen: 60
- [Telekom, OK] Young-Zeilen: 812
- [congstar, OK] Young-Zeilen: 0 (Shop bietet kein Young mit Gerät an)
- [Tarifwelt, OK] Young-Zeilen: 44
- [Telekom, OK] Young: 55 Modelle mit Young-Zeilen - kein Modell geht still vorbei.
- [Vodafone, OK] Vodafone Fairphone 6 / GigaMobil Young M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, OK] Vodafone Fairphone 6 / GigaMobil Young M: Geräte-Gesamtbetrag des Shops 541.0 € stimmt mit der Tabelle überein.
- [Tarifwelt, OK] Tarifwelt Apple iPhone 17 Pro / Magenta Mobil XL Young 5G: Shop-Summe 85.93 € + 24 x 84.95 € = 2124.73 € stimmt mit der Tabelle überein.
- [alle, LUECKE] 36 Zeilen verschwunden, Variante vom Shop als nicht vorrätig benannt (OUT_OF_STOCK, Lückenliste): ['Telekom Apple iPhone 17 Pro 256 GB tiefblau / MagentaMobil S Young', 'Telekom Apple iPhone 17 Pro 256 GB tiefblau / MagentaMobil S Young', 'Telekom Apple iPhone 17 Pro 256 GB tiefblau / MagentaMobil S Young']

## Geprüft und in Ordnung

- [alle, Regel 4] Jede Zeile ohne Summe hat eine benannte Lücke.
- [alle, Regel 4] Keine doppelte Zeile.
- [Vodafone, Regel 4] Young-Zeilen: 1200
- [o2, Regel 4] Young-Zeilen: 60
- [Telekom, Regel 4] Young-Zeilen: 812
- [congstar, Regel 4] Young-Zeilen: 0 (Shop bietet kein Young mit Gerät an)
- [Tarifwelt, Regel 4] Young-Zeilen: 44
- [Telekom, Regel 4] Young: 55 Modelle mit Young-Zeilen - kein Modell geht still vorbei.
- [alle, Regel 5] Jede Zeile hat Quelle (Shop-Adresse) und Abrufdatum (nicht älter als 7 Tage, nicht in der Zukunft).
- [alle, Regel 8] Alle Zahlen neu gezählt: 9174 Zeilen, 9174 mit Summe - stimmen mit Zusammenfassung und Teil-Dateien überein.
- [alle, Regel 8] Jede Zeilensumme rechnet mit der einen Regel aus ihren eigenen Bausteinen gleich nach.
- [alle, Regel 8] Versand je Anbieter in config/versandkosten.yaml mit Betrag, Quelle und Datum belegt (steht in keiner Shop-Summe, deshalb Festwert).
- [Vodafone, Regel 1] Soll = Ist: 48 Modelle aus der Geräteliste, alle mit Zeilen.
- [Telekom, Regel 1] Soll = Ist: 55 Modelle, alle mit Zeilen.
- [congstar, Regel 1] 25 Sitemap-Adressen aussortiert (Uhren, AirPods, iPads, Tablets, Buds, Anio, Xplora), alle mit Grund in congstar.json benannt.
- [Vodafone, Regel 2] Zweite Liste stützt das Soll: Sitemap nennt 40 Handys-Seiten, Geräteliste 48 Geräte (Sitemap ist keine 1:1-Liste, nur Landing-Seiten).
- [o2, Regel 2] Zweite Liste stützt das Soll: Sitemap nennt 59 Handy-Modelle, Katalog 63 - 4 Katalog-Modelle stehen nicht in der Sitemap (die Sitemap ist keine vollständige Liste).
- [alle, Regel 6] Gegenprüfung liegt vor, ist von heute und deckt alle Anbieter ab.
- [Vodafone, Regel 3] Vodafone Apple Watch SE 3 / Smart Tech M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Apple Watch SE 3 / Smart Tech M: Geräte-Gesamtbetrag in dieser Antwort nicht genannt - nur die Monats-Probe prüfbar.
- [Vodafone, Regel 3] Vodafone Xiaomi 17T Pro / FamilyCard XL: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Xiaomi 17T Pro / FamilyCard XL: Geräte-Gesamtbetrag in dieser Antwort nicht genannt - nur die Monats-Probe prüfbar.
- [Vodafone, Regel 3] Vodafone Fairphone 6 / GigaMobil Young M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Fairphone 6 / GigaMobil Young M: Geräte-Gesamtbetrag des Shops 541.0 € stimmt mit der Tabelle überein.
- [o2, Regel 6] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Seite bestätigt die Zeile (Tarif, Laufzeit, Rate, Anzahlung).
- [o2, Regel 3] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Monats-Probe monthlyCharges 49.99 € stimmt.
- [o2, Regel 3] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Geräte-totalPrice-Probe aufgegangen (1 + 36 x 34.99 = 1260.64 €).
- [o2, Regel 6] o2 Nothing Phone (3) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Seite bestätigt die Zeile (Tarif, Laufzeit, Rate, Anzahlung).
- [o2, Regel 3] o2 Nothing Phone (3) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Monats-Probe monthlyCharges 36.49 € stimmt.
- [o2, Regel 3] o2 Nothing Phone (3) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Geräte-totalPrice-Probe aufgegangen (1 + 36 x 31.49 = 1134.64 €).
- [Tarifwelt, Regel 3] Tarifwelt Apple iPhone 17 Pro / Allnet Flat 200GB: Shop-Summe 545.93 € + 24 x 54.99 € = 1865.69 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Tarifwelt Samsung Galaxy S26 / Magenta Mobil L 5G (56fd45): Shop-Summe 46.94 € + 24 x 69.95 € = 1725.74 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Tarifwelt Apple iPhone 17 Pro / Magenta Mobil XL Young 5G: Shop-Summe 85.93 € + 24 x 84.95 € = 2124.73 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Shop-Summen oneTimeCosts/monthlyCosts.totalAmount stehen als Felder in der Tabelle und ergeben die Gesamtkosten.
- [Telekom, Regel 3] Summen-Probe: 1353 von 1353 Raten-Zeilen mit Summe gegen die Shop-Summen (totalPrices) geprüft - alle bestanden.
- [alle, Regel 7] 485 Zeilen haben eine Summe bekommen (Regeländerung flacher Tarifpreis, 08.12.2026) - keine Preisänderung, nur die Rechnung.
- [alle, Regel 7] 428 neue Zeilen gegenüber gestern (neue Modelle oder neu gelesene Kombinationen).
