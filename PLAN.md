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
