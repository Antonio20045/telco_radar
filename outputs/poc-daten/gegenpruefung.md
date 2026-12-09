# Gegenprüfung: Preise gegen die Seite (08.12.2026)

Verfahren: Text-Abruf der Produktseiten (browser.open, 08.12.2026 abends)
und, wo der sichtbare Text keine Preise zeigt, der Roh-Abruf der Seite
selbst — also genau die Daten, die die Seite an den Browser mitschickt
und die auch die Leser lesen (Telekom `window.__INITIAL_STATE__`,
o2 `pageValue`, congstar Next-Payload, Tarifwelt-Schnittstelle).
Ehrliche Kennung TelcoRadar/1.0, kein Klicken, kein Browser.
„Bestätigt" heißt: Die Zahl steht auf der Seite bzw. in ihren Daten.
„Offen" heißt: Mit diesem Verfahren nicht prüfbar — weder Bestätigung
noch Widerspruch. „Widerspruch" heißt: Die Seite nennt einen anderen
Preis als die Tabelle.

MediaMarkt und Saturn teilen eine Quelle (die Tarifwelt-Schnittstelle);
dieselben 3 Stichproben gelten für beide Verkaufsnamen. Darum 18
Stichproben bei 15 verschiedenen Zeilen.

## Ergebnis: 8 von 18 bestätigt, 1 Widerspruch geklärt (Variante nicht vorrätig), 9 offen

Nachtrag 08.12.2026, ca. 23:30 Uhr: Die zwei Telekom-Widersprüche sind
geklärt (s. unten) — Galaxy S26 bestätigt, iPhone 17 Pro 256 ist als
Variante nicht mehr verkäuflich. Darum jetzt 8 von 18 bestätigt.

| Anbieter | Geprüft | Bestätigt |
|---|---|---|
| Vodafone | iPhone 17 Pro / Mobil M (24 Raten), Fairphone 6 / Mobil M (24 Raten), Watch SE 3 / Smart Tech M (21 Raten) | 0 von 3 vollständig — Anzahlung 1 €, Versand 9,98 €, kein Anschlusspreis auf allen 3 Seiten gefunden; der Tarifschritt „Zur Tarifauswahl" ist im Text-Abruf nicht sichtbar, Tarif- und Ratenpreise darum offen |
| Telekom | iPhone 13 (Erneuert Basic) / L (12 Raten), iPhone 17 Pro 256 / M (36 Raten), Galaxy S26 256 / M (12 Raten) | 2 von 3 — iPhone 13 und Galaxy S26 bestätigt (S26 nach Korrektur, s. unten); iPhone 17 Pro 256 ist als Variante nicht mehr verkäuflich (s. unten) |
| o2 | iPhone 14 / L Plus (24 Raten), Pixel 11 Pro / Unlimited L Plus (36 Raten), Redmi Note 17 Pro Max / on Demand M Plus (36 Raten) | 3 von 3 — alle Bausteine aus der Preiszusammenfassung der Seite |
| congstar | iPhone 17 / Allnet Flat S (24 Raten), Galaxy S25 / Allnet Flat L (24 Raten), Redmi Note 17 Pro Max / Allnet Flat XS Flex (36 Raten) | 3 von 3 — alle Bausteine aus den Seitendaten |
| MediaMarkt | iPhone 17 Pro 512 / Magenta Mobil L 5G, Galaxy S26 256 / Allnet Flat 25GB, Redmi Note 17 Pro Max 256 / VF Allnet Unlimited Advanced 100 | 0 von 3 — Schnittstelle antwortet Redirect/202-Prüfseite, Seiten-Abruf Zeitüberschreitung; offen |
| Saturn | dieselben 3 Zeilen wie MediaMarkt (eine Quelle) | 0 von 3 — offen, gleicher Grund |

## Einzeln

### Vodafone — Tarifschritt offen

- **iPhone 17 Pro 256 silber / Mobil M / 24 Raten** (Tabelle: Anzahlung
  1,00 €, Rate 49,50 €, Tarif 29,85 €, Summe 1.915,38 €): Seite zeigt
  „Einmal 1 €", „Standard-Versand 9,98 €", „Kein Anschlusspreis" —
  stimmt. Die Preisübersicht der Seite (99,99 € pro Monat, ab dem
  7. Monat 37,99 €) gehört zur Vorauswahl und passt zu keiner der
  drei geprüften Zeilen — weder Bestätigung noch Widerspruch. Tarif-
  und Ratenpreise stehen nur im Schritt „Zur Tarifauswahl", der im
  Text-Abruf nicht sichtbar ist — offen.
- **Fairphone 6 256 horizon-black / Mobil M / 24 Raten** (Tabelle:
  1,00 €, 22,50 €, 29,85 €, Summe 1.267,38 €): gleiche Bausteine auf
  der Seite gefunden (1 €, 9,98 €, kein Anschlusspreis); Tarifschritt
  nicht sichtbar — offen.
- **Apple Watch SE 3 polarstern / Smart Tech M / 21 Raten** (Tabelle:
  Anzahlung 99,90 €, Rate 9,00 €, Tarif Monat 1–3: 0,00 €, Monat 4–24:
  5,99 €, Summe 424,67 €): Im Text-Abruf steht kein Preis — offen.
  Die Phasen (3 Monate frei) stehen in den Daten; die Zeile rechnet
  99,90 + 21 × 9,00 + 21 × 5,99 + 9,98 = 424,67 €.

### Telekom — 2 bestätigt, 1 Variante nicht mehr verkäuflich

- **iPhone 13 (Erneuert Basic) 128 / MagentaMobil L / 12 Raten**
  (Tabelle: 1,00 €, 19,80 €, 59,95 €, Anschluss 39,95 €, Summe
  1.717,35 €): Seite sichtbar: „Gesamtpreis des Geräts 439 €",
  „Einmalige Zahlung 40,95 € inkl. Bereitstellung 39,95 €",
  monatlich 59,95 €. Rate 19,80 € aus den Seitendaten
  (`installmentConfiguratorItems`, Summen-Probe: monatliche
  Bündelsumme 79,75 € = 19,80 + 59,95 €) — bestätigt.
- **iPhone 17 Pro 256 tiefblau / MagentaMobil M / 36 Raten**
  (Tabelle damals: 99,00 €, 31,10 €, 49,95 €, Summe 3.056,75 €):
  Geklärt am 08.12.2026 abends per Browser-Neulesung: Die Variante
  ist nicht mehr verkäuflich — Speicher 256 GB und 512 GB sowie
  Farben Tiefblau und Silber stehen auf `enabled: false` mit
  `OUT_OF_STOCK`; nur 1 TB Cosmic Orange ist verfügbar, die Seite
  öffnet mit 1 TB / Cosmic Orange als Vorauswahl. Der Morgenpreis
  31,10 € war morgens richtig; die 26,90 € aus der Gegenprüfung
  stehen in keiner aktuellen Shop-Antwort mehr und sind nicht
  verifizierbar. Aktuelle 1-TB-Werte (Tarif M): Einmalpreis
  1.699 €, 12 Raten 104,10 € / 299 € Anzahlung, 24 Raten 52,00 €,
  36 Raten 34,70 €, Bündelsumme 36 Raten 84,65 €. Die Tabelle
  führt das Modell jetzt mit 1 TB (Standard und Young neu gelesen);
  die 256er-Zeilen sind als benannte Lücke verschwunden („nicht
  vorrätig (OUT_OF_STOCK)"), nicht still.
- **Samsung Galaxy S26 256 white / MagentaMobil M / 12 Raten**
  (Tabelle damals: 99,00 €, 91,60 €, 49,95 €, Summe 2.436,95 €):
  Geklärt am 08.12.2026 abends: Die Tabellen-Rate 91,60 € war
  nicht der S26-Preis, sondern der S26+-Preis. Ursache war ein
  Fehler im Telekom-Leser (`_passende_adresse` verglich Slugs als
  Teiltext — „samsung-galaxy-s26" steht auch in
  „samsung-galaxy-s26plus"; die Kategorieseite verlinkt das plain-S26
  gar nicht). Drei Browser-Läufe lasen dadurch 91,60 €, während die
  echte S26-Seite 70,80 € nennt. Der Leser vergleicht Slugs jetzt
  als ganzes Pfadteil (Regressionstest liegt bei); die Zeilen sind
  neu gelesen und bestätigt: Einmalpreis 1.049 €, 12 Raten 70,80 €
  bei 99 € Anzahlung, Bündelsumme 120,75 € (= 70,80 + 49,95 €),
  Summe 2.187,35 € (= 99 + 12 × 70,80 + 24 × 49,95 + 39,95 €).
  Die Gegenprüfung hatte mit 70,80 € recht.

### o2 — 3 von 3 bestätigt (über die Preiszusammenfassung der Seite)

Der reine Text-Abruf zeigt bei o2 keine Preise. Geprüft über
`pageValue` der Seite — dieselbe Quelle wie der Leser:

- **iPhone 14 128 / O2 Mobile L Plus / 24 Raten**: „Gerät mtl.
  (24 Raten): 30,00 €", „Tarif mtl.: 19,99 €", „Gerät Anzahlung:
  1,00 €", „einmaliger Anschlusspreis 0,00 €", „Versandkosten
  6,99 €" — Tabelle: 1,00 €, 30,00 €, 19,99 €, 0,00 €, Summe
  1.207,75 € — bestätigt.
- **Pixel 11 Pro 256 / O2 Mobile Unlimited L Plus / 36 Raten**:
  33,00 €, 29,99 €, 1,00 €, 0,00 €, 6,99 € — Tabelle: Summe
  2.275,63 € — bestätigt.
- **Redmi Note 17 Pro Max 256 / O2 Mobile on Demand M Plus /
  36 Raten**: 16,50 €, 13,49 €, 1,00 €, 39,99 €, 6,99 € —
  Tabelle: Summe 1.127,62 € — bestätigt.

### congstar — 3 von 3 bestätigt (über die Seitendaten)

Im sichtbaren Text steht nur die Vorauswahl (iPhone 17: 24 × 30,00 €,
36 × 20,00 €, Gesamtpreis 721,00 €; Tarife XS 15 €, S 20 €, M 25 €,
L 30 €). Geprüft über den Next-Payload der Seite — dieselbe Quelle
wie der Leser:

- **iPhone 17 256 black / Allnet Flat S / 24 Raten**: Anzahlung
  1,00 €, Rate 36,00 €, Tarif 20,00 €, Anschluss 15,00 €, Summe
  1.364,99 € — bestätigt.
- **Galaxy S25 128 silver-shadow / Allnet Flat L / 24 Raten**:
  15,00 €, 19,50 €, 30,00 €, 15,00 €, Summe 1.222,99 € —
  bestätigt.
- **Redmi Note 17 Pro Max 256 black / Allnet Flat XS Flex /
  36 Raten**: 1,00 €, 13,50 €, 15,00 €, 35,00 €, Summe 1.066,99 € —
  bestätigt.

### MediaMarkt / Saturn (Tarifwelt) — 0 von 3, offen

- **iPhone 17 Pro 512 / Magenta Mobil L 5G** (Tabelle: Anzahlung
  419,99 €, Tarif 59,95 €, Anschluss 39,99 €, Versand 5,95 €,
  Summe 1.904,73 €), **Galaxy S26 256 / Allnet Flat 25GB**
  (369,99 €, 19,99 €, 39,99 €, 5,95 €, Summe 895,69 €),
  **Redmi Note 17 Pro Max 256 / VF Allnet Unlimited Advanced 100**
  (1,00 €, 59,99 €, 39,99 €, 5,95 €, Summe 1.486,70 €): Die
  Tarifwelt-Schnittstelle antwortet von hier aus mit
  `{"redirectUrl":"/"}` bzw. HTTP 202 (Prüfseite); der Abruf der
  Shop-Seite `tarife.mediamarkt.de` lief in eine Zeitüberschreitung.
  Darum von hier aus nicht prüfbar — offen, kein Urteil. Die
  Stichproben des Tors (Regel 3) prüfen dieselben Zeilen per
  Neuabruf.

## Benannte Lücken aus dieser Prüfung

- **Telekom, 6-Raten-Stufe wird nicht gelesen:** Die Produktseite
  bietet eine 6-Raten-Stufe an (Schlüssel „6" in
  `installmentConfiguratorItems`, belegt 08.12.2026, z. B. iPhone 13 /
  L: 1 € + 6 × 39,60 € = 238,60 €, monatliche Bündelsumme 99,55 €).
  Die Formel deckt sie ab (H = 24, Summe 1.717,35 € wie bei 12/24
  Monaten), aber kein Leser ruft sie ab — der Listen-Abruf liefert
  nur 12/24/36, der Zusatzleser nur 24. Keine 6-Monats-Zeile in der
  Tabelle; Umfang ohne Lauf nicht zählbar. Nächster Schritt: Leser
  um die Stufe „6" erweitern oder die Lücke je Modell benennen.
- **Telekom, Listen- vs. Produktseiten-Preise — geklärt
  (08.12.2026 abends):** Die zwei abweichenden Modelle hatten
  verschiedene Ursachen, beide behoben. Galaxy S26: Der Leser nahm
  die Adresse des S26+ (Slug-Teiltext), die Tabelle trug 91,60 €
  statt 70,80 € — Leser berichtigt (Slug als ganzes Pfadteil,
  Regressionstest), Zeilen neu gelesen, jetzt bestätigt. iPhone 17
  Pro 256: Die Variante ist nicht mehr verkäuflich (OUT_OF_STOCK),
  die Tabelle führt das Modell jetzt mit 1 TB; die 26,90 € aus der
  Gegenprüfung sind in keiner aktuellen Shop-Antwort mehr
  verifizierbar.
- **Telekom, Beleg-Adressen berichtigt (08.12.2026):** 72 Zeilen
  trugen die Adresse des falschen Modells (36 × iPhone 17 Pro →
  `apple-iphone-17-pro-max`, 36 × Galaxy S26 →
  `samsung-galaxy-s26plus`); die Preise selbst stimmten. Ursache war
  die Adress-Suche des Lesers (Namensanfang passt auf zwei Modelle)
  — der Leser vergleicht Slugs jetzt als ganzes Pfadteil
  (Regressionstest in `tests/test_geraete_adapter_telekom_1und1.py`),
  und beide Modelle sind mit der richtigen Adresse neu gelesen
  (S26: 70,80 €, iPhone 17 Pro: 1 TB Cosmic Orange).
- **o2 Young-Reparatur hält:** In der Tabelle haben genau die 10
  Young-S-Zeilen Anschlusspreis 39,99 € und die 50 anderen
  Young-Zeilen 0,00 € — wie in `o2.json` unter
  `nachmessung.reparatur` beschrieben.
- **congstar Galaxy XCover 7 EE fehlt:** Seite antwortet HTTP 307
  mit Fehlerseite — 16 Zeilen fehlen. Ob das Modell aus dem
  Sortiment ist oder die Seite defekt ist, ist offen.
- **Saturn-Sitemap lässt sich nicht öffnen:** zweite Liste für
  Saturn fehlt (wie bisher).
- **22 Smartphone-Modelle in der MediaMarkt-Sitemap stehen nicht
  in der Modellliste:** Listenerweiterung ist eine Entscheidung,
  nicht gemacht.
- **Vodafone:** Fällt die Sichtseite aus, lässt der Leser Young
  still weg — soll später eine benannte Lücke werden.
- **Telekom:** 55 × keine Vertragslaufzeit (agreement00), 17 × nur
  ein Speicher gelesen, 129 × Ratenstufe bietet der Shop nicht an,
  1 × moto g37 M Young (tarifId leer) — alles in `telekom.json`
  benannt.
- **Einmalzahlung mit Tarif:** 494 Telekom-Zeilen ohne Summe
  (Lücke „Zeitraum; Geräterate") — keine Entscheidung, nichts in
  die Rechnung aufgenommen. Betrifft auch congstar (32 Modelle,
  keine Zeilen).

## Folgerung

o2 und congstar sind vollständig belegt, Telekom zu einem Drittel
(iPhone 13) — bei zwei Telekom-Modellen widerspricht die
Produktseite den Listenpreisen der Tabelle, das muss der
Telekom-Leser klären, bevor diese Zeilen freigegeben werden.
Vodafone und die Tarifwelt sind mit diesem Verfahren nicht bis zum
Tarifpreis prüfbar; dort entscheidet der Neuabruf des Tors (Regel 3).
