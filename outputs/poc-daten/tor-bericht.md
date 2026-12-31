# Vollständigkeits-Tor - Bericht

Stand: 2026-12-31
Urteil: **GRÜN**

Tabelle: 9694 Zeilen, 9622 mit Gesamtkosten.

## Zählbasis je Anbieter

- Vodafone: 44 Modelle mit Zeilen, frische Geräteliste 44, Leserliste 44 (api.vodafone.de), Stand 2026-12-31.
- o2: 70 von 70 aus dem Katalog, Stand 2026-12-31.
- Telekom: 55 von 55 aus der Shop-Liste, Stand 2026-12-31.
- congstar: 32 von 34 aus der Sitemap (devices.xml), Stand 2026-12-31.
- Tarifwelt: 29 von 42 aus der handgepflegten Modellliste, Stand 2026-12-31 - die Liste selbst ist ungeprüft (Regel 2).

## Benannte Lücken (Shop-belegter Grund)

- [congstar, Regel 1] Fehlt in den Zeilen, benannt: https://www.congstar.de/geraete/fairphone/fairphone-gen-6-1/ (https://www.congstar.de/geraete/fairphone/fairphone-gen-6-1/: congstar-Seite weder mit prefetchedPlansWithDevicesPrices (Produktseite) noch mit prefetchedPlan.variants (Tarifseite) - keine Buendelantwort)
- [congstar, Regel 1] Fehlt in den Zeilen, benannt: https://www.congstar.de/geraete/samsung/samsung-galaxy-s25/ (https://www.congstar.de/geraete/samsung/samsung-galaxy-s25/: congstar-Seite weder mit prefetchedPlansWithDevicesPrices (Produktseite) noch mit prefetchedPlan.variants (Tarifseite) - keine Buendelantwort)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-17 (Apple iPhone 17 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-17e (Apple iPhone 17e - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-air (Apple iPhone Air - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: apple-iphone-duo (Apple iPhone Duo - Uebersicht nicht lesbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: google-pixel-10a (Google Pixel 10a - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: honor-600 (600 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: motorola-edge-70 (Edge 70 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: samsung-galaxy-s26-plus (Galaxy S26 Plus - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: samsung-galaxy-z-flip8 (Galaxy Z Flip8 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: samsung-galaxy-z-fold8 (Galaxy Z Fold8 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: samsung-galaxy-z-fold8-ultra (Galaxy Z Fold8 Ultra - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: xiaomi-redmi-17 (Redmi 17 - nicht lieferbar)
- [Tarifwelt, Regel 1] Ohne Zeilen, benannt: xiaomi-redmi-note-17 (Redmi Note 17 - nicht lieferbar)
- [congstar, Regel 2] Sitemap nennt https://www.congstar.de/geraete/fairphone/fairphone-gen-6-1/, Übersicht nicht: aus dem Verkauf genommen, belegt (nicht in der Übersicht, Produktseite ohne Angebot (Leser des Laufs und Neuabruf 2026-12-31)).
- [congstar, Regel 2] Sitemap nennt https://www.congstar.de/geraete/samsung/samsung-galaxy-s25/, Übersicht nicht: aus dem Verkauf genommen, belegt (nicht in der Übersicht, Produktseite ohne Angebot (Leser des Laufs und Neuabruf 2026-12-31)).
- [Tarifwelt, Regel 2] Saturn-Sitemap nicht lesbar (GeraeteAbrufFehler) - gezählt wird die MediaMarkt-Sitemap; Saturn teilt dieselbe Tarifwelt-Quelle.
- [Tarifwelt, Regel 2] 5 Sitemap-Modelle ohne Listeneintrag, lieferbar, bewusst noch nicht aufgenommen (Entscheidung 11.12.2026) - ihre Preise fehlen benannt: ['Xiaomi 18 Pro Max (xiaomi/18-pro-max)', 'Xiaomi Redmi 17 5G (xiaomi/redmi-17-5g)', 'Xiaomi Redmi Note 14 Pro (xiaomi/redmi-note-14-pro-4g)', 'Xiaomi Redmi Note 14 Pro 5G (xiaomi/redmi-note-14-pro-5g)', 'Xiaomi Redmi Note 17 5G (xiaomi/redmi-note-17-5g)'].
- [Tarifwelt, Regel 2] 3 Sitemap-Modelle ohne Listeneintrag, lieferbar, bewusst noch nicht aufgenommen (Entscheidung 11.12.2026), heute frisch belegt nicht lieferbar (jede Speicherstufe available:false) - benannte Lücke, täglich geprüft: ['Samsung Galaxy A18 (samsung/galaxy-a18)', 'Xiaomi 18 Pro (xiaomi/18-pro)', 'Xiaomi Redmi Note 14 Pro Plus (xiaomi/redmi-note-14-pro-plus-5g)'].
- [Tarifwelt, Regel 2] 5 Sitemap-Modelle ohne Listeneintrag, frisch belegt nicht lieferbar (jede Speicherstufe available:false): ['google/pixel-10-pro', 'samsung/galaxy-a17', 'samsung/galaxy-a26', 'xiaomi/redmi-note-14-5g', 'xiaomi/redmi-note-15-5g'].
- [Tarifwelt, Regel 2] Listenmodell apple/iphone-duo steht nicht in der Sitemap und hat keine Zeilen (benannt: Uebersicht nicht lesbar).
- [alle, Regel 7] 16 Zeilen verschwunden und mit gleichen Preisen neu benannt (Umbenennung/Schlüsselkorrektur, 1:1 gepaart): ['Telekom Xiaomi 17 Ultra 512 GB black / MagentaMobil S', 'Telekom Xiaomi 17 Ultra 512 GB black / MagentaMobil S', 'Telekom Xiaomi 17 Ultra 512 GB black / MagentaMobil S']
- [alle, Regel 7] 1 Zeilen verschwunden, Modell aus dem Sortiment: Saturn/MediaMarkt · Telekom-Netz Samsung Galaxy Z Fold8 Ultra / Magenta Mobil XL 5G (steht nicht mehr in der Shop-Liste).
- [alle, Regel 7] 1 Zeilen verschwunden, Modell aus dem Sortiment: Saturn/MediaMarkt · Vodafone-Netz Samsung Galaxy Z Fold8 Ultra / Allnet Flat Unlimited 100 (steht nicht mehr in der Shop-Liste).
- [alle, Regel 7] 4 Zeilen verschwunden, belegter Wegfall: Telekom Apple iPhone 17 Pro Max / MagentaMobil M - Leser des Laufs hat frisch gemessen: Farbe silber in der Produktantwort nicht vorrätig (angeboten: ['cosmic-orange']).

## ROT - Lauf scheitert, keine Tabelle freigegeben

- keine

## Young-Testfall

- [Vodafone, OK] Young-Zeilen: 1056
- [o2, OK] Young-Zeilen: 108
- [Telekom, OK] Young-Zeilen: 811
- [congstar, OK] Young-Zeilen: 0 (Shop bietet kein Young mit Gerät an)
- [Tarifwelt, OK] Young-Zeilen: 40
- [Telekom, OK] Young: 55 Modelle mit Young-Zeilen - kein Modell geht still vorbei.
- [Vodafone, OK] Vodafone Fairphone 6 / GigaMobil Young M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, OK] Vodafone Fairphone 6 / GigaMobil Young M: Geräte-Gesamtbetrag des Shops 541.0 € stimmt mit der Tabelle überein.
- [Tarifwelt, OK] Tarifwelt Apple iPhone 17 Pro / Magenta Mobil XL Young 5G: Shop-Summe 85.93 € + 24 x 84.95 € = 2124.73 € stimmt mit der Tabelle überein.

## Geprüft und in Ordnung

- [alle, Regel 4] Jede Zeile ohne Summe hat eine benannte Lücke.
- [alle, Regel 4] Keine doppelte Zeile.
- [Vodafone, Regel 4] Young-Zeilen: 1056
- [o2, Regel 4] Young-Zeilen: 108
- [Telekom, Regel 4] Young-Zeilen: 811
- [congstar, Regel 4] Young-Zeilen: 0 (Shop bietet kein Young mit Gerät an)
- [Tarifwelt, Regel 4] Young-Zeilen: 40
- [Telekom, Regel 4] Young: 55 Modelle mit Young-Zeilen - kein Modell geht still vorbei.
- [alle, Regel 5] Jede Zeile hat Quelle (Shop-Adresse) und Abrufdatum (nicht älter als 7 Tage, nicht in der Zukunft).
- [alle, Regel 8] Alle Zahlen neu gezählt: 9694 Zeilen, 9622 mit Summe - stimmen mit Zusammenfassung und Teil-Dateien überein.
- [alle, Regel 8] Jede Zeilensumme rechnet mit der einen Regel aus ihren eigenen Bausteinen gleich nach.
- [alle, Regel 8] Versand je Anbieter in config/versandkosten.yaml mit Betrag, Quelle und Datum belegt (steht in keiner Shop-Summe, deshalb Festwert).
- [Vodafone, Regel 1] Soll = Ist: 44 Modelle aus der Geräteliste, alle mit Zeilen.
- [o2, Regel 1] Soll = Ist: 70 Geräte aus dem Katalog, alle mit Zeilen.
- [Telekom, Regel 1] Soll = Ist: 55 Modelle, alle mit Zeilen.
- [congstar, Regel 1] 23 Sitemap-Adressen aussortiert (Uhren, AirPods, iPads, Tablets, Buds, Anio, Xplora), alle mit Grund in congstar.json benannt.
- [Vodafone, Regel 2] Zweite Liste stützt das Soll: Sitemap nennt 38 Handys-Seiten, Geräteliste 44 Geräte (Sitemap ist keine 1:1-Liste, nur Landing-Seiten).
- [o2, Regel 2] Zweite Liste stützt das Soll: Sitemap nennt 58 Handy-Modelle, Katalog 63 - 5 Katalog-Modelle stehen nicht in der Sitemap (die Sitemap ist keine vollständige Liste).
- [congstar, Regel 2] Zweite Liste stimmt bis auf 2 belegt weggefallene Geräte: Übersicht 32, Sitemap 34.
- [Tarifwelt, Regel 2] Zweite Liste stimmt: Sitemap nennt 54 Smartphone-Modelle, 41 in der Modellliste (42 Einträge), 5 ausgeschlossen lieferbar, 3 ausgeschlossen belegt nicht lieferbar und 5 belegt nicht lieferbar (je benannte Lücke); 66 Sitemap-Seiten, davon 4 Aktionen und 8 Uhren benannt aussortiert.
- [Vodafone, Regel 3] Vodafone Apple Watch SE 3 / Smart Tech M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Apple Watch SE 3 / Smart Tech M: Geräte-Gesamtbetrag in dieser Antwort nicht genannt - nur die Monats-Probe prüfbar.
- [Vodafone, Regel 3] Vodafone Xiaomi 17 Ultra / Mobil XS: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Xiaomi 17 Ultra / Mobil XS: Geräte-Gesamtbetrag des Shops 1279.0 € stimmt mit der Tabelle überein.
- [Vodafone, Regel 3] Vodafone Fairphone 6 / GigaMobil Young M: Preise stimmen mit dem Neuabruf überein (Monats-Probe totalMonthlyRatePrice aufgegangen).
- [Vodafone, Regel 3] Vodafone Fairphone 6 / GigaMobil Young M: Geräte-Gesamtbetrag des Shops 541.0 € stimmt mit der Tabelle überein.
- [o2, Regel 6] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Seite bestätigt die Zeile (Tarif, Laufzeit, Rate, Anzahlung).
- [o2, Regel 3] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Monats-Probe monthlyCharges 49.99 € stimmt.
- [o2, Regel 3] o2 Apple iPhone 14 / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Katalogeintrag nennt ein anderes Angebot (Monatspreis/Laufzeit weichen von der Zeile ab) - totalPrice hier nicht vergleichbar (die Geräteseite hat die Zeile bestätigt).
- [o2, Regel 6] o2 Nothing Phone (4a) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Seite bestätigt die Zeile (Tarif, Laufzeit, Rate, Anzahlung).
- [o2, Regel 3] o2 Nothing Phone (4a) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Monats-Probe monthlyCharges 35.49 € stimmt.
- [o2, Regel 3] o2 Nothing Phone (4a) / O2 Mobile L Plus mit 150 GB+ (24 Mon.): Katalogeintrag für die Variante nicht gefunden - totalPrice hier nicht prüfbar (die Geräteseite hat die Zeile bestätigt).
- [o2, Regel 6] o2 Samsung Galaxy A17 5G / O2 Mobile L mit 300 GB+ (24 Mon.): Seite bestätigt die Zeile (Tarif, Laufzeit, Rate, Anzahlung).
- [o2, Regel 3] o2 Samsung Galaxy A17 5G / O2 Mobile L mit 300 GB+ (24 Mon.): Monats-Probe monthlyCharges 35.99 € stimmt.
- [o2, Regel 3] o2 Samsung Galaxy A17 5G / O2 Mobile L mit 300 GB+ (24 Mon.): Katalogeintrag nennt ein anderes Angebot (Monatspreis/Laufzeit weichen von der Zeile ab) - totalPrice hier nicht vergleichbar (die Geräteseite hat die Zeile bestätigt).
- [congstar, Regel 3] congstar Apple iPhone 14 / Allnet Flat L: Preise stimmen mit dem Neuabruf überein.
- [congstar, Regel 3] congstar Apple iPhone 14 / Allnet Flat L: Geräte-Gesamtbetrag des Shops 355 € stimmt mit der Tabelle überein (Einmalzahlung).
- [congstar, Regel 3] congstar Samsung Galaxy A37 / Allnet Flat S: Preise stimmen mit dem Neuabruf überein.
- [congstar, Regel 3] congstar Samsung Galaxy A37 / Allnet Flat S: Geräte-Gesamtbetrag des Shops 301 € stimmt mit der Tabelle überein.
- [congstar, Regel 3] congstar Xiaomi Redmi Note 17 Pro Max 5G / Allnet Flat XS Flex: Preise stimmen mit dem Neuabruf überein.
- [congstar, Regel 3] congstar Xiaomi Redmi Note 17 Pro Max 5G / Allnet Flat XS Flex: Geräte-Gesamtbetrag des Shops 487 € stimmt mit der Tabelle überein.
- [congstar, Regel 3] Shop-Summe paymentVariants[].total steht als Feld (geraet_gesamtbetrag) in der Tabelle und passt zu Anzahlung + N x Rate.
- [Tarifwelt, Regel 3] Tarifwelt Apple iPhone 17 Pro / Allnet Flat 200GB: Shop-Summe 545.93 € + 24 x 54.99 € = 1865.69 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Tarifwelt Samsung Galaxy S26 / Blue L: Shop-Summe 144.94 € + 24 x 24.99 € = 744.70 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Tarifwelt Apple iPhone 17 Pro / Magenta Mobil XL Young 5G: Shop-Summe 85.93 € + 24 x 84.95 € = 2124.73 € stimmt mit der Tabelle überein.
- [Tarifwelt, Regel 3] Shop-Summen oneTimeCosts/monthlyCosts.totalAmount stehen als Felder in der Tabelle und ergeben die Gesamtkosten.
- [Telekom, Regel 3] Summen-Probe: 1346 von 1346 Raten-Zeilen mit Summe gegen die Shop-Summen (totalPrices) geprüft - alle bestanden.
- [Telekom, Regel 3] Summen-Probe Einmalzahlung: 495 von 495 Zeilen mit Summe gegen die einmalige Shop-Summe (totalPrices) geprüft - alle bestanden.
- [alle, Regel 6] Gegenprüfung aus den Stichproben dieses Laufs geschrieben (gegenpruefung.md, von heute, alle Anbieter abgedeckt; MediaMarkt/Saturn teilen die Tarifwelt-Quelle).
- [alle, Regel 7] Keine Preisänderung über 25 % bei gleichen Zeilen.
- [alle, Regel 7] 26 neue Zeilen gegenüber gestern (neue Modelle oder neu gelesene Kombinationen, Umbenennungen nicht mitgezählt).
