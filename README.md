# Handschrift-App

Web-App für das iPad: eingefügten Text in der eigenen Handschrift auf eine GoodNotes-Vorlage setzen
(PDF mit Vorlage + Schrift als Vektor, PNG transparent oder mit Linien, 300/600 dpi).
Enthält nur Programmcode, keine persönlichen Schriftdaten – das Schriftpaket wird in der App lokal geladen.

- App: Ordner `docs/` (GitHub Pages, Quelle: Branch `main`, Ordner `/docs`)
- Auswertung der eigenen Notizen: Ordner `pipeline/` (Python 3, numpy, pymupdf, wordfreq)

```
python3 pipeline/extrahieren.py daten/seiten.json pdf/*/*.pdf probeseiten/Probeseiten_ausgefuellt.pdf
python3 pipeline/probe_zuordnen.py daten/seiten.json Probeseiten_ausgefuellt.pdf daten/probe_text.json
python3 pipeline/ausrichten.py daten/seiten.json daten/ausrichtung.json --probe daten/probe_text.json
python3 pipeline/paket_bauen.py daten/seiten.json daten/ausrichtung.json schriftpaket.json.gz
```

Details und Entscheidungen: `PLAN.md`.
