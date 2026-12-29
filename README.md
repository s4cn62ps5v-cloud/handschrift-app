# Handschrift-App

Web-App für das iPad: eingefügten Text in der eigenen Handschrift auf eine GoodNotes-Vorlage setzen
(PDF mit Vorlage + Schrift als Vektor, PNG transparent oder mit Linien, 300/600 dpi).
Enthält nur Programmcode, keine persönlichen Schriftdaten – das Schriftpaket wird in der App lokal geladen.

- App: Ordner `docs/` (GitHub Pages, Quelle: Branch `main`, Ordner `/docs`)
- Auswertung der eigenen Notizen: Ordner `pipeline/` (Python 3, numpy, pymupdf, wordfreq, jax, optax)

```
python3 pipeline/extrahieren.py daten/seiten.json pdf/*/*.pdf probeseiten/Probeseiten_ausgefuellt.pdf
python3 pipeline/probe_zuordnen.py daten/seiten.json Probeseiten_ausgefuellt.pdf daten/probe_text.json
python3 pipeline/ausrichten.py daten/seiten.json daten/ausrichtung.json --probe daten/probe_text.json
python3 pipeline/lernen.py daten/seiten.json daten/ausrichtung.json daten/lernen.pkl
python3 pipeline/paket_bauen.py daten/seiten.json daten/ausrichtung.json schriftpaket.json.gz daten/lernen.pkl
```

Trennungen von Hand verbessern (optional):

```
python3 pipeline/trennseiten.py erstellen daten/seiten.json daten/ausrichtung.json daten/lernen.pkl Trennseiten.pdf trennseiten.json
# in GoodNotes rot korrigieren, als PDF exportieren, dann:
python3 pipeline/trennseiten.py lesen Trennseiten_ausgefuellt.pdf trennseiten.json trennungen.json
python3 pipeline/trennseiten.py anwenden trennungen.json daten/ausrichtung.json [anmerkungen.json]
python3 pipeline/lernen.py daten/seiten.json daten/ausrichtung.json daten/lernen2.pkl --start daten/lernen.pkl --runden 12
```

Zusätzliche Abschreibseiten: `werkzeuge/probeseiten_erstellen.py VORLAGE.pdf ZIEL.pdf werkzeuge/wortseiten.txt`,
ausgefüllt aufnehmen mit `pipeline/wortseiten_zuordnen.py daten/seiten.json daten/ausrichtung.json Wortseiten_ausgefuellt.pdf`
(nach `trennseiten.py anwenden`, vor `lernen.py`)

Details und Entscheidungen: `PLAN.md`.
