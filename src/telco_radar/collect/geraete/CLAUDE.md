# Geräteradar: Adapter und Katalog

- Geräte-IDs kommen nur aus `config/geraete_katalog.yaml`; der Titel dient nur zum Finden des Katalogeintrags. Anbieter stehen mit Methode und Grund in `config/geraete_quellen.yaml`.
- Der Zustand (neu, refurbished, B-Ware) ist eine Preisdimension in der `sku_id`; verglichen wird nur `neu`. o2 schreibt „(gebraucht)“ und „(erneuert)“.
- `generation` ist die Nummer innerhalb einer Baureihe; gezählt und gefiltert wird je (Hersteller, Baureihe) über `serie_aus_modell()`.
- Ein Modellzusatz hinter dem Katalogtreffer („Fold“, „FE“, „Edge“) verwirft die Zuordnung (`_MODELLZUSATZ`). Der Zubehörfilter braucht zwei Listen.
- Bei Netzbetreibern steht der Gerätepreis selten im naheliegenden Feld (Anzahlung gegen Gesamtpreis); Bündel aus Gerät plus Zubehör werden verworfen.
- Adapter liefern Quelllinks absolut; relative Adressen aus einer API-Nutzlast werden gegen die Website aufgelöst, nicht gegen die API.
- `laeufe` zählt nur vollständige Läufe, `termine` jeden Tag mit gesehenen Listungen. Jeder Anbieter bekommt `_MINDEST_JE_ANBIETER` Zeit.
- „Nicht gelesen“ ist nicht „leer“: Altern (`mark_stale`) und Ersetzen nur für wirklich gelesene Seiten, auch bei einem wegen Visit-time übersprungenen Anbieter. Ein Deckel schneidet nach der Vorprüfung ab, nie den Scan.
- Die Extraktionslogik arbeitet auf Text, nicht auf PDF; `pdftotext` ist ein externes Binary und gehört nicht in die Tests.
- Ist ein Wert bei allen Anbietern gleich (etwa nur 36-Monats-Raten), ist das zuerst eine Erfassungslücke.
- Tarifwelt (Saturn/MediaMarkt): jeder vergleichbare Tarif ist eine Zeile, kein Bandsieger; die Stufe liest alle `MODELL_SLUGS` und hält ihr Zeitbudget gegen die Restzeit des Jobs (`geraete_tarifwelt.stufen_frist`).
- 1&1 Flex („N + 12 Monate“) liest die Karte `1und1-flex` als `zweitkarte` der 1&1-Einträge (derselbe Besuch, kein neuer Matrixjob, `klickzweitlauf`); die Antwort nennt nur N und die Rate, die zwölf Raten stehen einmal in `ratenmodell` der Karte.
- Kundengruppe (Telekom „MagentaMobil L Young“, unter 28; Wort im Tarifnamen, `kundengruppe.ist_kundengruppentarif`): eigener Tarifname und Bündelschlüssel, Rohsatzfeld `kundengruppe`; zählt nie für Sieger, Referenz und Δ (`buendel_zaehlt`, Zelle „nur unter 28“). Telekom: zwei Preisphasen (Monat 1-24 `promotionDiscount`, ab 25 `monthlyTariffFee`; Karte `tarifphasen` mit `versatz`) nur aus der Produktseite, ein Übersichtssatz widerspräche ihr und entfällt.
- Bildfolge je Karte (`klickbildregeln`): `vorab` nimmt das Bild auf der Startseite vor dem Weiter-Klick, `zeigt_nachweis` verlangt den Namen aus der Preisantwort im Bild, `hoehe` stellt die Seite für den Ausschnitt höher, `kachel` (1&1) nimmt die Kachel der Kombination samt Namen ihrer Tarifwelt ins Bild; ein Schritt ohne Bild bleibt mit Grund in `bildfolge_fehlt`.
- o2 Young („Unter 29 Jahre“, `o2_young`): dieselbe Konfigurationsschnittstelle, Adresse aus `customerSegments` (STUDENTEN; die Seitenadresse `zielgruppe=studenten` wird zurückgesetzt), Tarifname wie im Standard, Schlüssel „-young“. Die Stufe läuft nach dem Standard und nur mit Reserve in der Frist (`sammelfrist.Frist.restzeit`); was ausfällt, steht als `young_frist` in `gedeckelt`. Nicht gelesen ist nicht „nicht mehr im Angebot“.
