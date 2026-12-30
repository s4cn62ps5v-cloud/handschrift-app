# Handschrift-App – Plan und Entscheidungen

## Ziel
Web-App (Safari auf iPad Pro 2017, als Home-Bildschirm-App, offline), die eingefügten Text
in der echten Handschrift der Nutzerin/des Nutzers auf die GoodNotes-Vorlage setzt.
Ausgabe: PDF (Vorlage + Schrift als Vektor, als neue Seite importierbar) und PNG
(transparent, nur Schrift, 300 oder 600 dpi).

## Erzeugung
- Variante A (zuerst): Bausteine aus echten Strichen (ein Strich = 1–4 verbundene
  Buchstaben), zufällig gewählt und leicht verformt (Winkel, Größe, Grundlinie).
- Variante B (später): Handschrift-Modell (Stiftbewegungen), Training auf dem iMac M1.

## Stift und Stil
- Kugelschreiber 0,35 mm, Farbe #03468F (im PDF bestätigt: Breite 0,992 pt).
- Überschriften = fett im eingefügten Text: 0,6 mm und unterstrichen (Unterstriche variieren).
- Farbiger Text (z. B. rot) bleibt farbig.
- Großbuchstaben meist abgesetzt (außer I, J), Kleinbuchstaben in Gruppen von 2–4 verbunden.
- Grundlinie schwankt (±1 mm bis mehrere mm, wortweise und über halbe Sätze), Größe schwankt.
- Regler „ordentlich ↔ schnell“, Schriftgröße einstellbar.
- Deutsch und Englisch; Pfeile (→, ⇒, ↳), „-“-Aufzählungen. Tabellen/Mindmaps später.
- Keine Mathe-/Chemieformeln. Claude vorerst nicht in der App.

## Layout
- Vorlage „schmal liniert“: A4 595,276 × 841,89 pt, 43 Linien, erste bei y = 58,869 pt,
  Abstand 17,865 pt (6,30 mm), Linienfarbe ~#D0D2D3, 0,544 pt, Hintergrund ~#F8F7E8.
- Vorlage „kariert klein“: 595,44 × 841,68 pt, Raster 16,36 pt (5,77 mm), schwarz 0,545 pt.
- Automatische Seitenumbrüche; passt der nächste Satz nicht mehr, beginnt er auf der neuen Seite.

## Datenquellen (Analyse)
- GoodNotes-PDF-Export: jeder Strich einzeln als Vektorpfad (Mittellinie, Bézier), in
  Schreibreihenfolge (seqno), Farbe/Breite pro Strich. Vorlagenlinien getrennt (grau).
- Unsichtbare GoodNotes-Texterkennung mit Wortpositionen im PDF (mit Fehlern) → Startpunkt
  für die Zuordnung, Korrektur durch Claude.
- .goodnotes = ZIP mit Protobuf-Records und Apple-LZ4-Blöcken („bv41“); enthält dieselben
  Punkte ohne Zeitstempel/Druck → kein Mehrwert gegenüber PDF.

## Nachträge
- Kariert: Schrifthöhe ca. 1,5 Kästchen, Lage im Kästchen locker/unregelmäßig.
- Rendern immer mit Kantenglättung und runden Linienenden/-ecken (erstes Testbild hatte Lücken).
- Repos: „handschrift-app“ (öffentlich, Code) + „handschrift-daten“ (privat, PDFs/Schriftpaket).

## Stand der Umsetzung (Variante A)

### Auswertung (Ordner `pipeline/`, läuft auf dem Rechner, nicht in der App)
1. `extrahieren.py`: alle GoodNotes-PDFs → Striche (Mittellinien), Vorlagenlinien, Texterkennung.
   51 Seiten, ca. 24 000 Striche, 9 500 erkannte Wörter. Doppelte Seiten werden erkannt.
2. `probe_zuordnen.py`: die ausgefüllten Probeseiten geometrisch den Vorgabewörtern zuordnen
   (sicherer Text statt Texterkennung).
3. `ausrichten.py`: pro Wort Grundlinie, x-Höhe und Neigung schätzen; Hauptstriche zu einer Bahn
   verbinden; Buchstabengrenzen per dynamischer Programmierung finden (Schnitt an Absetzstellen,
   Tälern oder Hochpunkten). Buchstaben-Formmodelle werden in 6 Runden gelernt (EM).
   Für jede Grenze wird eine Sicherheits-Marge berechnet (Kostenabstand zur nächstbesten Lage).
4. `merkmale.py` + `lernen.py`: kleines neuronales Netz, das jedes mögliche Teilstück eines Wortes als
   Buchstabe bewertet. Trainiert wird das richtige Wort gegen alle anderen Lesarten und Zerlegungen
   (segmentales Modell, global normiert); die Lage der Grenzen lernt es selbst. Vierfach kreuzweise:
   jedes Wort wird von einem Modell beurteilt, das es nie gesehen hat. Ergebnis je Wort: Lesbarkeit,
   Note je Buchstabe, Sicherheit je Grenze.
5. `paket_bauen.py`: Schriftpaket (JSON, gzip) nur mit sauber lesbaren Wörtern, neuen Grenzen, Noten,
   nachträglichen Strichen (i-Punkte usw.), Unterstrichen und Layout-Statistiken.
   Satzzeichen/Pfeile werden auf Vollständigkeit geprüft.
6. `trennseiten.py` (optional): PDF mit eigenen Wörtern, bei denen die Trennung unsicher ist. Rote
   Striche aus GoodNotes werden zurückgelesen und als feste Grenzen ins Training übernommen. Auch
   teilweise markierte Wörter zählen; zwei dicht folgende Striche umschließen einen Übergang.
   Aus 362 markierten Grenzen gelernte Trennregeln (`vorliebe` in `lernen.py`): Schnitt am Tiefpunkt
   NACH dem letzten Abstrich eines Buchstabens (vorher oft schon am Hochpunkt davor: u, w und o
   verloren ihr Ende), beim g/j/y erst nach der Schleife, beim r oben am Häkchen. Der genaue Schnitt
   rückt je Buchstabe ein Stück auf den Verbindungsstrich (`feinlage_messen` in `paket_bauen.py`).
7. `wortseiten_zuordnen.py` (optional): ausgefüllte Wortseiten aufnehmen. Die Stiftdicke spielt keine
   Rolle, weil nur die Mittellinien zählen und alles auf die x-Höhe normiert wird.
- Erkenntnisse: die meisten Wörter sind komplett verbunden geschrieben; das „t“ hat keinen
  Querstrich (hohe Schlaufe); nach Überschriften bleibt meist eine Zeile frei; Grundlinie im Mittel
  ca. 0,2 x-Höhen über der Linie; x-Höhe im Mittel 5,4 pt (je nach Heft 5,2–5,8 pt).

### App (Ordner `docs/`, GitHub Pages)
- `schrift.js`: Wörter per „Unit Selection“ aus echten Stücken (ganze Wörter, Silben,
  Buchstabengruppen) mit Stück- und Nahtkosten (Schreibrichtung/Höhe an der Schnittstelle);
  verbundene Nähte weich geglättet, Absetzlücken aus den echten Daten.
- `layout.js`: Seiten, Ränder, Zeilen, Schwankungen von Grundlinie, Größe, Neigung, Abständen
  (aus den Statistiken), Listen, Überschriften (0,6 mm + Unterstrich), Farben, Satz-Umbruch.
- `eingabe.js`: eingefügtes HTML (fett, rot, Listen, Überschriften) und Markdown.
- `pdf.js` (eigener PDF-Schreiber, Vorlage + Vektorschrift), `render.js` (Vorschau, PNG in Streifen
  mit eigener PNG-Kodierung, 300/600 dpi, transparent oder mit Linien).
- Schriftpaket wird einmal in die App geladen und lokal (IndexedDB) gespeichert.

## Nachtrag App-Version 3 / Schriftpaket V3

- Querstrich von A, Ä, H, F und f geht oft in den nächsten Buchstaben über: `querstrich_mitnehmen` in
  `paket_bauen.py` trennt erst hinter dem Bein (Abstand von den Trennseiten). Buchstaben ohne Querstrich
  werden nur noch in ganzen Wörtern benutzt.
- Zeilenlage in `layout.js`: ganze Zeile leicht versetzt oder schräg, manchmal Absinken zum Ende, einzelne
  Wörter kaum (Werte aus den echten Notizen).
- Das Paket trägt Name und Datum (`stand`), die App zeigt Datei, Version und App-Version an.

## Nachtrag App-Version 4: Überleitungsstriche

- `docs/js/uebergang.js` sammelt beim Laden alle echten Übergänge (Tiefpunkt des einen bis Hochpunkt des nächsten
  Buchstabens). An einer Naht ersetzt ein passendes Muster den Aus- und Anstrich; Höhe und Abstand werden angepasst,
  so dass zwischen den Buchstabenkörpern so viel Platz bleibt wie im Muster.
- Messung an 294 zusammengesetzten Wörtern: Absetzer an Stellen, die sonst durchgeschrieben sind, 304 → 0;
  exakt gelesen 86 % → 89 %; Breite je Buchstabe 1,33 → 1,27 (echt 1,23).

## Nachtrag App-Version 8/9, Schriftpaket V6

- Großes L nur mit flachem Fuß und ohne Schlaufe oben (`hochlaufende_l`, Note 0); `uebergang.js` nimmt nach L flache Muster.
- Regler: Größe 75–125 % in 5er-Rasten (nach kurzem Halten 1 %), Ordentlich–Schnell in fünf Stufen (nach kurzem Halten 1 %).
- Überschriften haben genau einen Unterstrich je Zeile.
- Offen: mehr Proben für Y.

## Nachtrag App-Version 12, Schriftpaket V7

- `anfangszeichen_sammeln`: 14 echte „ (unten) aus den Seiten; ohne sie setzt die App die oberen Zeichen nach unten.
- `akzente.js`: Akzente aus eigenen Kommastrichen über/unter dem eigenen Buchstaben (nicht bei i, j).
- Bindestrich im Wort 0,4–0,7 x-Höhen lang, 0,35–0,6 Abstand (vorher Aufzählungsstriche, 0,95 lang, 0,08 Abstand).
- Zwischen Kleinbuchstaben wird nur noch nach i, ä, ö, ü abgesetzt, Abstand höchstens 0,35 (`LOCH_MAX`).
