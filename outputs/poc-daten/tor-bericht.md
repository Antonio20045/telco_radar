# Vollständigkeits-Tor - Bericht

Stand: 2026-12-12
Urteil: **GRÜN**

Tabelle: 8459 Zeilen, 8419 mit Gesamtkosten.

## Zählbasis je Anbieter

- Vodafone: 46 von 46 aus der Geräteliste (api.vodafone.de), Stand 2026-12-12.
- o2: 71 von 71 aus dem Katalog, Stand 2026-12-12.
- Telekom: 55 von 55 aus der Shop-Liste, Stand 2026-12-12.
- congstar: 33 von 33 aus der Sitemap (devices.xml), Stand 2026-12-12.
- Tarifwelt: 34 von 42 aus der handgepflegten Modellliste, Stand 2026-12-12 - die Liste selbst ist ungeprüft (Regel 2).

## Benannte Lücken (Shop-belegter Grund)

- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-17 (Apple iPhone 17 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-17e (Apple iPhone 17e - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-duo (Apple iPhone Duo - Uebersicht nicht lesbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: google-pixel-10a (Google Pixel 10a - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: honor-600 (600 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: motorola-edge-70 (Edge 70 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: samsung-galaxy-s26-plus (Galaxy S26 Plus - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: xiaomi-redmi-17 (Redmi 17 - nicht lieferbar)
- [Tarifwelt, Regel 2] Saturn-Sitemap nicht lesbar (GeraeteAbrufFehler) - gezählt wird die MediaMarkt-Sitemap; Saturn teilt dieselbe Tarifwelt-Quelle.
- [Tarifwelt, Regel 2] 8 Sitemap-Modelle ohne Listeneintrag, lieferbar, bewusst noch nicht aufgenommen (Entscheidung 11.12.2026) - ihre Preise fehlen benannt: ['Samsung Galaxy A18 (samsung/galaxy-a18)', 'Xiaomi 18 Pro (xiaomi/18-pro)', 'Xiaomi 18 Pro Max (xiaomi/18-pro-max)', 'Xiaomi Redmi 17 5G (xiaomi/redmi-17-5g)', 'Xiaomi Redmi Note 14 Pro (xiaomi/redmi-note-14-pro-4g)', 'Xiaomi Redmi Note 14 Pro 5G (xiaomi/redmi-note-14-pro-5g)', 'Xiaomi Redmi Note 14 Pro Plus (xiaomi/redmi-note-14-pro-plus-5g)', 'Xiaomi Redmi Note 17 5G (xiaomi/redmi-note-17-5g)'].
- [Tarifwelt, Regel 2] 14 Sitemap-Modelle ohne Listeneintrag, frisch belegt nicht lieferbar (jede Speicherstufe available:false): ['google/pixel-10-pro', 'honor/600-pro', 'honor/magic-8-pro', 'honor/magic-v6', 'nubia/flip-5g', 'samsung/flip-7', 'samsung/flip-7-fe', 'samsung/galaxy-a17', 'samsung/galaxy-a26', 'xiaomi/redmi-note-14-5g', 'xiaomi/redmi-note-15', 'xiaomi/redmi-note-15-5g', 'xiaomi/redmi-note-15-pro', 'xiaomi/redmi-note-15-pro-5g'].
- [Tarifwelt, Regel 2] Listenmodell apple/iphone-duo steht nicht in der Sitemap und hat keine Zeilen (benannt: Uebersicht nicht lesbar).
- [alle, Regel 7] 40 Zeilen verschwunden und mit gleichen Preisen neu benannt (Umbenennung/Schlüsselkorrektur, 1:1 gepaart): ['Telekom Google Pixel 10a 256 GB berry / MagentaMobil XS', 'Telekom Google Pixel 10a 256 GB berry / MagentaMobil XS', 'Telekom Google Pixel 10a 256 GB berry / MagentaMobil XS']

## ROT - Lauf scheitert, keine Tabelle freigegeben

- keine

## Young-Testfall

- [Vodafone, OK] Young-Zeilen: 1168
- [o2, OK] Young-Zeilen: 60
- [Telekom, OK] Young-Zeilen: 811
- [congstar, OK] Young-Zeilen: 0 (Shop bietet kein Young mit Gerät an)
- [Tarifwelt, OK] Young-Zeilen: 43
- [Telekom, OK] Young: 55 Modelle mit Young-Zeilen - kein Modell geht still vorbei.
- [Vodafone, OK] Vodafone Fairphone 6 / GigaMobil Young M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, OK] Vodafone Fairphone 6 / GigaMobil Young M: Geräte-Gesamtbetrag des Shops 541.0 € stimmt mit der Tabelle überein.
- [Tarifwelt, OK] Tarifwelt Apple iPhone 17 Pro / Magenta Mobil XL Young 5G: Shop-Summe 85.93 € + 24 x 84.95 € = 2124.73 € stimmt mit der Tabelle überein.

## Geprüft und in Ordnung

- [alle, Regel 4] Jede Zeile ohne Summe hat eine benannte Lücke.
- [alle, Regel 4] Keine doppelte Zeile.
- [Vodafone, Regel 4] Young-Zeilen: 1168
- [o2, Regel 4] Young-Zeilen: 60
- [Telekom, Regel 4] Young-Zeilen: 811
- [congstar, Regel 4] Young-Zeilen: 0 (Shop bietet kein Young mit Gerät an)
- [Tarifwelt, Regel 4] Young-Zeilen: 43
- [Telekom, Regel 4] Young: 55 Modelle mit Young-Zeilen - kein Modell geht still vorbei.
- [alle, Regel 5] Jede Zeile hat Quelle (Shop-Adresse) und Abrufdatum (nicht älter als 7 Tage, nicht in der Zukunft).
- [alle, Regel 8] Alle Zahlen neu gezählt: 8459 Zeilen, 8419 mit Summe - stimmen mit Zusammenfassung und Teil-Dateien überein.
- [alle, Regel 8] Jede Zeilensumme rechnet mit der einen Regel aus ihren eigenen Bausteinen gleich nach.
- [alle, Regel 8] Versand je Anbieter in config/versandkosten.yaml mit Betrag, Quelle und Datum belegt (steht in keiner Shop-Summe, deshalb Festwert).
- [Vodafone, Regel 1] Soll = Ist: 46 Modelle aus der Geräteliste, alle mit Zeilen.
- [o2, Regel 1] Soll = Ist: 71 Geräte aus dem Katalog, alle mit Zeilen.
- [Telekom, Regel 1] Soll = Ist: 55 Modelle, alle mit Zeilen.
- [congstar, Regel 1] Soll = Ist: 33 Modelle aus der Sitemap, alle mit Zeilen.
- [congstar, Regel 1] 26 Sitemap-Adressen aussortiert (Uhren, AirPods, iPads, Tablets, Buds, Anio, Xplora), alle mit Grund in congstar.json benannt.
- [Vodafone, Regel 2] Zweite Liste stützt das Soll: Sitemap nennt 39 Handys-Seiten, Geräteliste 46 Geräte (Sitemap ist keine 1:1-Liste, nur Landing-Seiten).
- [o2, Regel 2] Zweite Liste stützt das Soll: Sitemap nennt 59 Handy-Modelle, Katalog 63 - 4 Katalog-Modelle stehen nicht in der Sitemap (die Sitemap ist keine vollständige Liste).
- [congstar, Regel 2] Zweite Liste stimmt: Übersicht und Sitemap nennen je 33 Geräte.
- [Tarifwelt, Regel 2] Zweite Liste stimmt: Sitemap nennt 63 Smartphone-Modelle, 41 in der Modellliste (42 Einträge), 8 ausgeschlossen und 14 belegt nicht lieferbar (je benannte Lücke); 82 Sitemap-Seiten, davon 11 Aktionen und 8 Uhren benannt aussortiert.
- [Vodafone, Regel 3] Vodafone Apple Watch SE 3 / Smart Tech M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Apple Watch SE 3 / Smart Tech M: Geräte-Gesamtbetrag in dieser Antwort nicht genannt - nur die Monats-Probe prüfbar.
- [Vodafone, Regel 3] Vodafone Xiaomi 17T Pro / Mobil L: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Xiaomi 17T Pro / Mobil L: Geräte-Gesamtbetrag des Shops 793.0 € stimmt mit der Tabelle überein.
- [Vodafone, Regel 3] Vodafone Fairphone 6 / GigaMobil Young M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Fairphone 6 / GigaMobil Young M: Geräte-Gesamtbetrag des Shops 541.0 € stimmt mit der Tabelle überein.
- [o2, Regel 6] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Seite bestätigt die Zeile (Tarif, Laufzeit, Rate, Anzahlung).
- [o2, Regel 3] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Monats-Probe monthlyCharges 49.99 € stimmt.
- [o2, Regel 3] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Katalogeintrag nennt ein anderes Angebot (Monatspreis/Laufzeit weichen von der Zeile ab) - totalPrice hier nicht vergleichbar (die Geräteseite hat die Zeile bestätigt).
- [o2, Regel 6] o2 Nothing Phone (3) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Seite bestätigt die Zeile (Tarif, Laufzeit, Rate, Anzahlung).
- [o2, Regel 3] o2 Nothing Phone (3) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Monats-Probe monthlyCharges 44.49 € stimmt.
- [o2, Regel 3] o2 Nothing Phone (3) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Katalogeintrag nennt ein anderes Angebot (Monatspreis/Laufzeit weichen von der Zeile ab) - totalPrice hier nicht vergleichbar (die Geräteseite hat die Zeile bestätigt).
- [o2, Regel 6] o2 Samsung Galaxy A17 5G / O2 Mobile L mit 300 GB+ (24 Mon.): Seite bestätigt die Zeile (Tarif, Laufzeit, Rate, Anzahlung).
- [o2, Regel 3] o2 Samsung Galaxy A17 5G / O2 Mobile L mit 300 GB+ (24 Mon.): Monats-Probe monthlyCharges 35.99 € stimmt.
- [o2, Regel 3] o2 Samsung Galaxy A17 5G / O2 Mobile L mit 300 GB+ (24 Mon.): Katalogeintrag nennt ein anderes Angebot (Monatspreis/Laufzeit weichen von der Zeile ab) - totalPrice hier nicht vergleichbar (die Geräteseite hat die Zeile bestätigt).
- [congstar, Regel 3] congstar Apple iPhone 16 / Allnet Flat L: Preise stimmen mit dem Neuabruf überein.
- [congstar, Regel 3] congstar Apple iPhone 16 / Allnet Flat L: Geräte-Gesamtbetrag des Shops 649 € stimmt mit der Tabelle überein (Einmalzahlung).
- [congstar, Regel 3] congstar Samsung Galaxy A57 / Allnet Flat S: Preise stimmen mit dem Neuabruf überein.
- [congstar, Regel 3] congstar Samsung Galaxy A57 / Allnet Flat S: Geräte-Gesamtbetrag des Shops 181 € stimmt mit der Tabelle überein (Einmalzahlung).
- [congstar, Regel 3] congstar Xiaomi Redmi Note 17 Pro Max 5G / Allnet Flat XS Flex: Preise stimmen mit dem Neuabruf überein.
- [congstar, Regel 3] congstar Xiaomi Redmi Note 17 Pro Max 5G / Allnet Flat XS Flex: Geräte-Gesamtbetrag des Shops 487 € stimmt mit der Tabelle überein.
- [congstar, Regel 3] Shop-Summe paymentVariants[].total steht als Feld (geraet_gesamtbetrag) in der Tabelle und passt zu Anzahlung + N x Rate.
- [Tarifwelt, Regel 3] Tarifwelt Apple iPhone 17 Pro / Allnet Flat 200GB: Shop-Summe 545.93 € + 24 x 54.99 € = 1865.69 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Tarifwelt Samsung Galaxy S26 / Mobil M: Shop-Summe 46.94 € + 24 x 59.99 € = 1486.70 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Tarifwelt Apple iPhone 17 Pro / Magenta Mobil XL Young 5G: Shop-Summe 85.93 € + 24 x 84.95 € = 2124.73 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Shop-Summen oneTimeCosts/monthlyCosts.totalAmount stehen als Felder in der Tabelle und ergeben die Gesamtkosten.
- [Telekom, Regel 3] Summen-Probe: 1346 von 1346 Raten-Zeilen mit Summe gegen die Shop-Summen (totalPrices) geprüft - alle bestanden.
- [Telekom, Regel 3] Summen-Probe Einmalzahlung: 495 von 495 Zeilen mit Summe gegen die einmalige Shop-Summe (totalPrices) geprüft - alle bestanden.
- [alle, Regel 6] Gegenprüfung aus den Stichproben dieses Laufs geschrieben (gegenpruefung.md, von heute, alle Anbieter abgedeckt; MediaMarkt/Saturn teilen die Tarifwelt-Quelle).
- [alle, Regel 7] Keine Preisänderung über 25 % bei gleichen Zeilen.
- [alle, Regel 7] 4 neue Zeilen gegenüber gestern (neue Modelle oder neu gelesene Kombinationen, Umbenennungen nicht mitgezählt).
