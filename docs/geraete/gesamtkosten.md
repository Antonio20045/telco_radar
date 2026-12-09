# Gesamtkosten eines Bündels (Gerät + Tarif)

Stand 08.12.2026. Gerechnet wird nur in `tco_kosten.kosten_ueber()`. Seite, Export
(`geraete-tco*.csv`), Preishistorie (`gesamt`), Regel 11, SIM-only-Referenz und
Belegwahl rufen diese Funktion. `tco_24`, `tco_bindung` und `geraeteanteil` sind
entfallen.

## Beschluss 22.11.2026 (Antonio, ersetzt den vom 10.10.2026)

**Die Gesamtkosten über H Monate sind das, was der Kunde in H Monaten wirklich zahlt.**
Bei 36 Monaten sind das 36 Monate Tarif plus alle Raten plus Einmalkosten, für alle
Anbieter gleich. Nach der Mindestlaufzeit gilt der Preis, den der Anbieter für danach
nennt („ab dem 25. Monat“, eine Phasentabelle, der Listenpreis nach dem Ende eines
befristeten Rabatts). Ist dieser Preis nicht belegt, ist die Zahl eine benannte Lücke
(„Preis nach Monat 24 nicht belegt“), nie geschätzt und nie der Aktionspreis
fortgeschrieben. Seit 08.12.2026 (Antonio) gilt der flache Tarifpreis – ein gemessener
Preis ohne Phasenangabe – bis zur letzten Rate: Tarife laufen höchstens 24 Monate, die
36 Monate sind die Finanzierung, und in der Praxis zahlt der Kunde weiter, weil der
Vertrag automatisch weiterläuft, während die Finanzierung noch läuft. Nur eine Phase,
die mit Monat 24 endet und keinen Folgepreis nennt, lässt die Zahl eine Lücke sein.
Der Beschluss vom 10.10.2026 nahm den Tarif nach seiner Bindung aus der
Zahl („Monat 25–36 nur die Rate“); damit stand 1&1 (36 × Bündelbetrag) bis zu rund 300 €
schlechter da als jeder Anbieter mit getrennten Posten.

## Definition

**Gesamtkosten sind das, was über H Monate gezahlt wird: Tarif in jedem der H Monate,
alle Raten des Geräts, Einmalkosten.** H ist der größere Wert aus Ratenlaufzeit N und
Mindestlaufzeit des Tarifs (ohne Mindestlaufzeit oder ohne bekannte Bindung 24
Vergleichsmonate; § 56 TKG erlaubt höchstens 24).

    Gesamtkosten = Einmalzahlung Gerät (Anzahlung bzw. Gerätepreis einmalig)
                 + Tarif Monat 1 … H   (je Monat der Preis seiner Phase)
                 + alle N Geräteraten
                 + Anschlusspreis
                 + Pflichtversand

    Ein-Vertrag (1&1: ein Betrag für Tarif und Gerät) = Einmalzahlung Gerät
                 + N × Bündelbetrag + Anschlusspreis + Versand

- **H** = max(N, Mindestlaufzeit); Ø/Monat = Summe / H. 12 und 24 Raten rechnen über
  24 Monate, 36 Raten über 36. Verglichen wird nur innerhalb einer Ratenlaufzeit.
- **Preis je Monat.** Monat 1 bis zur Mindestlaufzeit: der gemessene Preis seiner Phase.
  Danach nur ein Preis, den die Quelle nennt: eine Phase „ab dem 25. Monat“, die
  Phasentabelle des Tarifblatts, eine belegte Phase bis zur letzten Rate (o2, congstar,
  Telekom: kein Rabatt, der Preis läuft ohne Ende) oder der Listenpreis nach dem Ende
  einer befristeten Aktion (Vodafone). Ein gemessener Preis ohne Phasenangabe (flacher
  Preis) gilt bis zur letzten Rate (Antonio, 08.12.2026). Nur eine Phase, die mit Monat
  24 endet und keinen Folgepreis nennt, lässt Monat 25–36 die Lücke `Tarifgrundpreis
  Monat 25–36` sein (`Kosten.folgepreis_ab`, Seite: „Tarifpreis nach Monat 24 nicht
  belegt“).
- 1&1 nennt einen Betrag für Tarif und Gerät. Die Preisleiste sagt „Tarifrabatt gilt für
  die Dauer der Handy-Ratenzahlung“ und „Monatliche Gesamtkosten … (1. – 36. Monat)“;
  der Listenpreis folgt „anschließend“. Die 36 Beträge sind der Preis über alle 36
  Monate, es gibt nichts nachzuziehen.
- Fehlt ein Posten, gibt es **keine** Gesamtkosten; die Lücke wird benannt
  (`Kosten.luecken`). 0,00 € ist ein gemessener Betrag, kein Platzhalter.

## Belege an den Anbieterseiten (abgerufen 20.11.2026)

| Anbieter | Sichtbarer Text | Folgerung |
|---|---|---|
| Vodafone (`/privat/handys/iphone-16.html`) | „Mindestlaufzeit des Tarifs: 24 Monate“; „Entscheidest Du Dich für 36 Monatsraten, zahlst Du ab dem 25. Monat weiter für Dein Smartphone.“; „Die Laufzeit ist unabhängig von der Laufzeit Deines Mobilfunk-Vertrags.“; „Du musst die Raten auch dann zahlen, wenn Dein Vertrag früher endet.“; „1 € einmal“, „Standard-Versand 9,98 €“, „Kein Anschlusspreis“ (Aktion; sonst „einmalig 39,99 Euro als Anschlusspreis“) | alle N Raten, Tarif 24 Monate, Versand 9,98 € einmalig |
| Telekom (`/shop/geraet/apple/apple-iphone-16/ultramarin-128-gb`, MagentaMobil L) | „MagentaMobil L 59,95 €“, „24 Monate Vertragslaufzeit“, „zzgl. 39,95 € pro Karte einmalig“, „Einmalige Zahlung 40,95 € inkl. Bereitstellung 39,95 €“ (also 1 € Anzahlung), „Anzahlung und bis zu 36 monatliche Raten“, „Gesamtpreis des Geräts 969 €“, „Geräte-Rabatt im Ratenkauf −200 € angewendet“ | Anzahlung 1 €, Anschluss 39,95 €, Rabatt steckt schon in der Rate |
| congstar (`/geraete/apple/apple-iphone-16/`) | „36 mtl. Zahlungen“, „Monatliche Kosten 20,00 €“, „Anzahlung 1,00 €“, „721,00 € Gesamtpreis“ (ebenso 24 × 30,00 € + 1 €); „Die Dauer der Gerätelaufzeit hat keine Auswirkung auf die Tariflaufzeit.“; Tarif „24 Monate Laufzeit“ oder „Ohne Laufzeit“, „Einmalige Kosten 0,00 €“ | Gerätegesamtpreis = Anzahlung + N × Rate; Tarif getrennt; ohne Laufzeit 24 Vergleichsmonate |
| 1&1 (`/iphone-16`, Datenblock `hwdVariantsHardwarePrices`) | „24 Monate Fix 42,– €/Mon.“, „36 Monate Fix 28,– €“ (dazu der Tarifpreis der Stufe), „+ 12 Monate Flex“ als freiwillige Verlängerung; „Sofortkauf 1008,– €“ = 24 × 42 = 36 × 28; `tariff.contractduration` 24; keine einmalige Gerätezahlung außer der Bereitstellung | N × Bündelbetrag + Bereitstellung; „Flex“ und Rückgabe zählen nicht |
| o2 (`/e-shop/samsung/samsung-galaxy-s25-ultra-256gb-titanium-gray-details`, Browser 21.11.2026) | „Gerät monatlich: 45,00 €“, „Ratenzahlung: 24 Monate“, „Gesamtpreis Gerät: 1.081,00 €“, „Tarif monatlich: 24,99 € (Mindestlaufzeit 24 Monate)“, „Gerät Anzahlung: 1,00 €“, „einmaliger Anschlusspreis 0,00 € 39,99 €“ (durchgestrichen), „Versandkosten: 6,99 €“ | Regel wie Vodafone/Telekom; Versand 6,99 € |
| Saturn/MediaMarkt Tarifwelt (`tarife.mediamarkt.de`) | übersprungen: Single-Page-App ohne Text im HTML. Beleg ist die Schnittstellenantwort vom 08.11.2026 (`tests/fixtures/geraete/tarifwelt_mm_productdetail_*`): `oneTimeCosts` = Gerät 1 €, „Anschlusspreis Tarif“ 39,99 €, „Versandkosten“ 5,95 €; `monthlyCosts` = „Grundpreis Tarif“; `contractTerm` 24 | Gerätepreis einmalig + 24 × Grundpreis + Anschluss + Versand; Geräterate aus `hardware.variants[0].monthlyPrice` (bisher immer 0,00 €), fehlt sie, ist die Zeile eine Lücke |

## Preis nach der Mindestlaufzeit (Stand 22.11.2026)

| Anbieter | Was die Quelle für danach sagt | Gelesen |
|---|---|---|
| Telekom | `monthlyTariffFee` mit `recurringChargeOccurrence` −1 (ohne Ende) und `discounts` [] (`telekom_tarife_iphone17pro_20261007.json`): der Preis läuft ohne Rabattphase weiter | Klick-Karte `ratenplan` (Nachweis `discounts` leer), Phase 1 bis zur letzten Rate |
| Telekom Young (MagentaMobil S/M/L/XL Young, unter 28; Kundengruppe `young`) | Zeile „29,95 € / 49,95 € ab dem 25. Monat“; Antwort `totalPrices`: `promotionDiscount` (`discountedValue` 29,95, `recurringChargeOccurrence` 24) und `monthlyTariffFee` (49,95, `recurringChargeStartShift` 24, ohne Ende) (`telekom_young_tarife_20261123.json`) | Klick-Karte `tarifphasen` mit `versatz`: Phase 1-24 und Phase ab 25, Text und Antwort müssen gleich sein; eigener Tarifname und Bündelschlüssel, zählt nie für Sieger und Δ („nur unter 28“) |
| Vodafone | Online-Vorteil „24 Monate: 25 % Vorteil auf Tarifpreis“, jede Rabattphase mit `recurrenceEnd`; Gesamtrate Monat 25–36 nennt nur die Geräterate. Danach gilt der Listenpreis (`withoutDiscounts`) | Phase ab dem Monat nach der Aktion, ohne Ende (`vodafone_aktion._folgepreis`) |
| o2 | Ratenplan-Hinweis „über die gesamte Laufzeit deines Geräte-Ratenplans … Rabatt auf deinen Tarif“; die Zeile „ab dem 25. Monat: 29,99 €“ (special-online) nennt einen Folgepreis | Phase 1 bis zur letzten Rate (Hinweis), „ab dem 25. Monat“ als Folgephase; ohne beides Lücke |
| congstar | „nach 24 Monaten mtl. kündbar“, „Summe ab dem 25. Monat 15,00 €“, bei 36 Raten „Summe ab dem 37. Monat“; GraphQL `discounts` leer | Phase 1 bis zur letzten Rate (`ratenlaufzeit.congstar_phasen`) |
| 1&1 | Preisleiste: „Tarifrabatt gilt für die Dauer der Handy-Ratenzahlung“, „Monatliche Gesamtkosten 54,99 €/Mon. (1. – 36. Monat)“, „Anschließend 24,99 €/Mon.“ (`einsundeins_tarifauswahl_s26ultra_20261120.html`) | N × Bündelbetrag deckt die Laufzeit; „anschließend“ betrifft nur Monate hinter N |
| Saturn/MediaMarkt | Tarifwelt nennt je Tarif `monthlyPriceAddendum` „ab dem 25. Monat 59,95 €“ (Telekom-Netz, `tarifwelt_mm_productdetail_iphone17_telekom_magenta_m_20261108.json`) | nicht gelesen; der Bestand führt nur 24 Raten, die 36er-Ansicht hat keine Saturn-Zeile |

## Felder je Anbieter

| Anbieter | Einmalzahlung Gerät | Tarif | Raten | Anschluss | Versand |
|---|---|---|---|---|---|
| Telekom | `geraet_zuzahlung` (Anzahlung) | `tarif_monatlich` / Phasen, H | `geraet_monatsrate` × 6/12/24/36 | `anschlusspreis` (Bereitstellung) | 0 € (Lieferung kostenlos) |
| Vodafone | `geraet_zuzahlung` (Anzahlung) | Online-Aktionsphasen (`tarif_phasen`) und Listenpreis danach, H | × 12/24/36 | `anschlusspreis` (Aktion 0 €) | 9,98 € |
| o2 | `geraet_zuzahlung` (Anzahlung) | `tarif_monatlich`; über 24 Monate nur mit belegter Phase, H | × 24/36 | `anschlusspreis` | 6,99 € |
| congstar | `geraet_zuzahlung` (Anzahlung) | `tarif_monatlich`/Phasen (ohne Rabattphase bis zur letzten Rate belegt); Bindung 24, ohne Laufzeit 24 Vergleichsmonate, H | × 24/36 (Tarifrabatt auf die Rate eingerechnet) | `anschlusspreis` | 4,99 € |
| 1&1 Ein-Vertrag | `geraet_zuzahlung` | `buendel_monatlich` × 24/36 (Tarif und Gerät) | (im Bündelbetrag) | `anschlusspreis` (39,90 €) | 0 € |
| Saturn/MediaMarkt | `geraet_zuzahlung` (Gerätepreis einmalig) | `tarif_monatlich`, 24 (nur 24 Raten im Bestand) | `geraet_monatsrate` × 24 (gelesen, bisher 0 €) | `anschlusspreis` | 5,95 € |

Der Export nennt die Spalte deshalb „Gerät einmalig EUR“, nicht „Anzahlung“.

## Aktionen, Boni, Inzahlungnahme, Versand

- **Preisphasen** (Online-Vorteil, „Monat 1–12 / 13–24“) zählen je Monat mit ihrem
  Preis. Nennt keine Phase einen Monat, ist das eine Lücke; ein letzter Preis wird nie
  fortgeschrieben. Eine Phase „ab dem N. Monat“ ohne Ende (`Buendelphase` mit Beleg, N ab
  2) trägt jeden späteren Monat.
- **Eingerechnete Rabatte** (Telekom „Geräte-Rabatt im Ratenkauf“, congstar
  Hardware-Rabatt beim Tarif) stecken schon im gemessenen Preis und werden nicht noch
  einmal abgezogen.
- **Bedingte Boni** (Wechselbonus per SMS, Rufnummernmitnahme, Treuebonus) und
  **Trade-in/Ankauf** gehen nie ein; sie stehen als „bis −X €“ daneben (`Aktion` mit
  `eingerechnet=False`, `Rabatt`).
- **Bedingte Vorteile, Stand 24.11.2026** (Kopf der Belegzeile „nicht eingerechnet: …“,
  im Aufklapper „Nicht eingerechnet … · Voraussetzung: … · bis … · Beleg“; bei mehreren
  „bis 400 € (240 € + 160 €)“, die Summe rechnet `tco_model.vorteile_summe` und steht
  neben der Leitzahl und im Beleg gleich). Telekom: „inkl. N € Cashback“ je Kachel der
  Lauf-Quelle `/shop/tarife/handyvertrag` (240 €, S und XS 120 €; `tarif_telekom_kacheln`,
  Feld `cashback_eur`), Voraussetzung kurz „Neuvertrag · MeinMagenta App · erste
  Rechnung“ aus dem Satz der Seite, der volle Wortlaut ist Fundstelle des Tarifs; ohne
  den Satz steht „nicht gelesen“. Am Bündel über `tco_model.aktionen_aus_tarif`.
  Vodafone: „240 € Tauschbonus + 160 € Zusatzbonus“ aus der Aktionskarte der
  Produktseite (Klick-Karte, Seitenwert `aktionstext`, `klickaktion`), Voraussetzung
  „Altgerät verkaufen“; die Aktion gilt für das Gerät, `klick_aktionen` überträgt sie
  auf jede Zeile des Geräts (auch wenn der Klick-Satz den Adaptersatz nicht ersetzt),
  außer auf Tarife mit „Selbständig“ im Namen. Ein Ende ohne Jahr gilt im Lesejahr und
  ist danach vorbei. Ohne Beleg im gelesenen Text erscheint nichts; die Leitzahl
  ändert sich nie.
- **Aktionsvolumen** („90 GB statt 30 GB“, Telekom Black Days) steht nur auf
  `/shop/tarife/smartphone-tarife`, das der Lauf nicht liest, und fehlt darum: keine
  „Aktion, sonst …“-Angabe, solange keine gelesene Quelle sie belegt. Vodafone nennt
  „28 GB statt 18 GB“ nur an Tarifkacheln der Tarifauswahl, nicht in der Antwort.
- **Garantierte Rabatte zählen einmal**: Telekom „Geräte-Rabatt im Ratenkauf“ und
  congstar Hardware-Rabatt stecken in der gemessenen Rate; keine Aktion zieht sie
  noch einmal ab (`kosten_ueber` liest keine Aktion, Test
  `test_garantierte_rabatte_zaehlen_genau_einmal`).
- **Versand** zählt einmal, Betrag je Anbieter mit Beleg in `config/versandkosten.yaml`.
  Ein belegter Betrag 0 € zählt 0 €. Ist der Versand eines Anbieters **nicht belegt**,
  gibt es **keine** Gesamtkosten: die Zeile nennt die Lücke „Versand“ (bis 19.11.2026
  zählte er 0 €).
- **Rückgabedeal** (Telekom Schlussrate) zählt nicht: wer das Gerät zurückgibt, besitzt es
  nicht. Dasselbe gilt für die Rückgabe bei 1&1 Flex (unten): sie beendet die Raten, ist
  aber keine Zahl.

## 1&1 „N + 12 Monate Flex“ (Antonio, 23.11.2026)

Der Konfigurator bietet je Reiter „36 Monate Fix 24,– €/Mon.“ und „36 + 12 Monate Flex
18,– €/Mon.“ (Galaxy S26, Cyber-Deal; „Flexibel entscheiden nach 36 Monaten: 12 weitere
Raten zahlen. Oder: Jederzeit neues Handy bei 1&1 wählen und Altgerät zurückschicken.
Die Ratenzahlungen enden sofort.“). Gerätepreis gleich: 36 × 24 = 48 × 18 = 864 €.
Laufen Mobilfunkvertrag und Gerätefinanzierung verschieden lang, stehen die Zahlungen im
Zeitraum und die danach geschuldeten Raten getrennt, und das Gerät zählt vollständig:

    Gerät vollständig bezahlt = Tarif H Monate (Bündelbetrag × H) + Einmalkosten
                                + Nachraten × Nachrate        (= Kosten.gesamt)
    im Zeitraum bezahlt       = Kosten.gesamt − danach geschuldet   (Kosten.im_zeitraum)
    danach geschuldet         = 12 × 18 € = 216 €            (Kosten.danach_geschuldet)

Beispiel Galaxy S26 256 GB, All-Net-Flat S (Tarif 10,99 €, Anschluss 39,90 €): Bündel
28,99 €; 36 × 28,99 = 1.043,64 €, dazu 39,90 € im Zeitraum 1.083,54 €; danach 216,00 €;
vollständig bezahlt 1.299,54 € (Fix: 36 × 34,99 + 39,90 = 1.299,54 €).

- **Vergleich (Sieger, Δ, Rangfolge, Band) rechnet mit „vollständig bezahlt“**, dem
  Leitzahl-Wert wie bei jedem Anbieter („alle Raten des Geräts“): Flex mit
  dem Zeitraum allein stünde 216 € zu billig da, obwohl die Raten bei Behalten
  geschuldet sind. Die Zeile nennt „Kosten über 36 Monate und 12 Raten danach“, der
  Rechenweg die drei Zahlen getrennt.
- **Eigene Kombination**: Bündelschlüssel `…--36m-flex12` (Fix `…--36m`), Felder
  `nachraten_monate` und `nachrate`; Karte `config/klickkarten/1und1-flex.yaml`
  (`zweitkarte` der Einträge `1und1` und `1und1-2`: derselbe Besuch liest nach Fix noch
  Flex, kein neuer Matrixjob; Nachweis `nachraten` je Kombination).
  Der Tarifpreis kommt aus der Flex-Kachel selbst (iPhone 17 am 20.11.2026: 12,99 €
  statt 10,99 € bei Fix), nie aus Fix abgeleitet.
- **Preis nach Aktionsende**: „Tarifrabatt gilt für die Dauer der Handy-Ratenzahlung“,
  „Anschließend 24,99 €/Mon.“ liegt hinter allen Raten, also hinter dem Zeitraum H, und
  geht nicht ein. Die Zeile nennt ihn (`Buendel.tarif_danach`, Antwort `tariffDiscount`,
  Preisleiste „Anschließend“): „Monat 1–36: 34,99 € (Tarif und Gerät) · danach 24,99 €
  Tarif laut Anbieter“, ohne gelesenen Preis „danach nicht belegt“; ein „ab Monat 25“ aus
  dem Tarifblatt steht bei einem Bündelbetrag nicht daneben.
- **Ø/Monat** gibt es bei Flex nicht (24.11.2026): Summe ÷ H rechnete die Raten danach in
  den Zeitraum, ein Ø über 48 Monate mischte Tarif- mit Ratenmonaten. Tafel („–“ mit
  Grund im Hinweis), Modell-Export (leer, Grund in „Status“), Siegersatz, Bündelzeile und
  Rechenweg lesen dieselbe Definition `geraete_laufzeit.schnitt_anzeige`. Der
  Vergleichswert `schnitt_monat` (Summe ÷ H) bleibt Sortiergrundlage und Δ, die Rangfolge
  folgt damit dem vollständig bezahlten Gesamtbetrag. Nach dem Zeitraum zählt nur die
  Geräterate, kein Tarif (der Tarif ist nach der Mindestlaufzeit kündbar). Das Ratenwort
  heißt „36 + 12 Monatsraten“ (`geraete_laufzeit.raten_text`, Katalogzeile
  `monatsangabe_zusatz`).
- **Schlüssel aus einem Satz**: `tco_schluessel.buendel_id_aus_satz` ist die eine Stelle
  (Ende des Angebots `angebot_ende`, Preisbeleg `geraete_preisbeleg`); ohne `nachraten_monate`
  bekäme Flex die ID der Fix-Zeile.
- Die Gegenprobe liest nur „Fix“; ein Flex-Bündel ist dort „nicht prüfbar“ mit Grund.
  Das Soll/Ist (`geraete_vollstaendigkeit`) führt Flex weiter außerhalb.

## Was sich am 08.12.2026 geändert hat

- Der flache Tarifpreis zählt auch für Monat 25–36 (Antonio, 08.12.2026): Tarife laufen
  höchstens 24 Monate, die 36 Monate sind die Finanzierung, und in der Praxis zahlt der
  Kunde weiter, weil der Vertrag automatisch weiterläuft. Ein gemessener Preis ohne
  Phasenangabe gilt bis zur letzten Rate; nur eine Phase, die mit Monat 24 endet und
  keinen Folgepreis nennt, lässt die 36er-Zahl eine Lücke sein.
- Beleg, dass der Preis flach ist: Telekom `monthlyTariffFee` mit
  `recurringChargeOccurrence` −1 (ohne Ende) und leeren `discounts`; o2 flacher Preis
  mit Ratenplan-Hinweis.
- Davon geschlossen: 462 Zeilen der PoC-Tabelle (239 Telekom + 223 o2), die vorher die
  Lücke `Tarifgrundpreis Monat 25–36` trugen.

## Was sich am 22.11.2026 geändert hat

- Bei 36 Raten zählt der Tarif 36 Monate (vorher 24). Telekom, Vodafone, o2, congstar
  und Saturn/MediaMarkt rechnen damit wie 1&1. Für 12 und 24 Raten ändert sich nichts.
- Ohne belegten Preis nach Monat 24 ist die 36er-Zahl eine Lücke. Heute belegt: congstar
  (kein Rabatt, Phase bis zur letzten Rate), o2 (Ratenplan-Hinweis), Vodafone (Listenpreis
  nach dem befristeten Online-Vorteil), Telekom (Tarifpreis ohne Rabatt und ohne Ende).
- Preishistorie und Wächter: bei 36 Raten mit getrennten Posten steigt `rechenweise` um
  eins (`rechenweise.fuer_buendel`). Alte Tage bleiben, wie sie sind; der Umstelltag ist
  ein benannter Bruch, kein Preissprung („Leitzahlen springen > 25 %“ vergleicht nur
  gleiche Rechenweise), und die Zeitreihe zeichnet nur die jüngste Stufe. 1&1 behält
  seine Stufe, seine Zahl hat sich nicht geändert.
- Der Hinweis „Der Tarif zählt nur 24 Monate …“ im Rechenweg entfällt; Etiketten lauten
  „Kosten über 36 Monate“ statt „24 Tarifmonate und 36 Geräteraten“.

## Was sich am 20.11.2026 geändert hat

- Preishistorie und Regel 11 rechneten mit `tco_24` (bei 1&1 „24+12“ 36 Bündelbeträge
  **plus** Ablöse). Jetzt dieselbe Zahl wie Seite und Export.
- Die 1&1-Ablöse nach Monat 24 („24+12“) ist entfallen: 1&1 verkauft seit 20.11.2026
  „24/36 Monate Fix“, der Adapter misst beides (#171). Zeilen davor trennt
  `rechenweise` (1&1 Stufe 2) von heutigen; Bündelwächter, Regel 11 und Zeitreihe
  vergleichen nicht über diesen Bruch.
- Ohne Mindestlaufzeit zählt der Tarif auch bei 12 Raten und ohne Gerät 24
  Vergleichsmonate (vorher 12 Monate bzw. Lücke „Zeitraum“).
- Die SIM-only-Referenz zeigt ohne belegten Anschlusspreis keine Zahl mehr statt eines
  Teilbetrags.
- Unbelegter Versand ist eine Lücke statt 0 € (betrifft heute keinen Anbieter).
- o2: Ein abgeleiteter Tarif (`tarifsumme_minus_geraeterate`) nimmt den Anschlusspreis
  nicht mehr vom Referenzgerät, sondern aus seiner eigenen Tarifoption
  (`o2_anschluss`): Listenpreis 0 € in der Fußnote zählt 0 €, ein höherer oder keiner
  ist die Lücke „Anschlusspreis“ (Gegenprobe 20.11.2026: iPhone 14 erneuert, S Special
  Plus, gespeichert 39,99 €, Seite 0,00 €). Seit 21.11.2026 auch dann die Lücke, wenn
  die Antwort ihren gewählten Tarif über dessen Fußnote hebt (Redmi 17, on Demand M:
  Fußnote 0 €, berechnet 39,99 €).
