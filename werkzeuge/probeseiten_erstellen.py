"""Erzeugt Probeseiten auf der GoodNotes-Vorlage (schmal liniert).
Graue Vorgabe auf einer Linie, darunter eine freie Linie zum Schreiben."""
import sys
import pymupdf as fitz

VORLAGE = sys.argv[1]
ZIEL = sys.argv[2]
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
GRAU = (0.55, 0.57, 0.6)
ERSTE_LINIE, ABSTAND, ANZAHL = 58.869, 17.865, 43
H = "#"  # Zeile ist eine Überschrift

SEITEN = [
    ("Deutsch", [
        H + "Probeseite Deutsch",
        "Franz jagt im verwahrlosten Taxi quer durch Bayern.",
        "Zwölf Boxkämpfer jagen Viktor quer über den Deich.",
        "Falsches Üben von Xylophonmusik quält jeden Zwerg.",
        "Die Bevölkerung in der Kernstadt wächst stark an.",
        "Durch die Industrialisierung ziehen viele Menschen",
        "in die Städte, weil es dort Arbeit und Wohnungen gibt.",
        "Somit liegt die Stadt im Norden von Deutschland.",
        "Es verdunstet weniger Wasser, deshalb wird es wärmer.",
        H + "Klima und Wetter",
        "Ärger, Öl, Übung, Straße, Fuß, groß, süß, schön, müde",
        "Qualle, Quiz, Xaver, Yacht, Jacke, Vulkan, Pflanze",
        "Abend Baum Clara Dorf Ernte Fluss Garten Hafen Insel",
        "Jahr Klima Land Meer Natur Ozean Politik Regen Sonne",
        "Tal Umwelt Vulkan Wasser Zeit Ärzte Ökologie Überblick",
        "und der die das ist nicht sich mit ein eine auch durch",
        "für von zu im den dem sind als bei nach wie oder aber",
        "wenn dass sehr wird werden kann hat haben viele man es",
        "schnell, Schrift, Pflicht, Sprache, Zweck, Chance, jetzt",
        "Mittwoch, Kreuzung, Gletscher, Strömung, Erwärmung",
        "Wirtschaft, Entwicklung, Gesellschaft, Bevölkerung",
    ]),
    ("Zahlen, Zeichen, Pfeile", [
        H + "Zahlen und Zeichen",
        "0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20",
        "1835 – 1875, ca. 100 km, 577.000 Einwohner, 327 km²",
        "Am 31.07.2026 um 14:45 Uhr waren es 28 °C und 50 %.",
        "1. 2. 3. a) b) c) (Seite 47) [S. 12] 3/4 25 € 9,5 %",
        "Ursache → Folge, Wasser ⇒ Verdunstung, A = B, ca. ≈ 4",
        "? ! : ; „Zitat“ ‚kurz‘ & + / … Nr. § usw. z. B. d. h.",
        "- Die Bevölkerung wächst stark an.",
        "     ↳ dadurch steigt der Bedarf an Wohnungen",
        "- Vororte sind noch nicht so groß",
        "     ↳ durch Pferdebahn und Straßenbahn erreichbar",
        "→ Fazit: Die Stadt wächst immer weiter ins Umland.",
        "⇒ Folgen: mehr Verkehr, mehr Lärm, mehr Abgase",
        H + "Ursachen und Folgen",
        "Durch den Klimawandel schmelzen die Gletscher in den",
        "Alpen. Sie verlieren jedes Jahr an Masse, weil die",
        "Temperaturen steigen und im Winter weniger Schnee fällt.",
        "Gleichzeitig wird es für Pflanzen und Tiere schwieriger,",
        "sich anzupassen. Deshalb sollte man Treibhausgase senken.",
        "Quellen: Atlas, Schulbuch, Internet (Stand: 2026)",
        "Jeder Bürger kann etwas tun: Bus fahren, Rad fahren.",
    ]),
    ("Englisch", [
        H + "English Practice",
        "The quick brown fox jumps over the lazy dog.",
        "Pack my box with five dozen liquor jugs.",
        "How vexingly quick daft zebras jump!",
        "Sphinx of black quartz, judge my vow.",
        "Newly industrializing countries (NICs) grow quickly.",
        "The gross domestic product (GDP) is rising every year.",
        "Although it was raining, we thought it would be fine.",
        "Which of these answers would you choose, and why?",
        "the and of to in is that it was for with as on be at",
        "this have from they which would there their what about",
        "through though thought enough people because world",
        "I'm, don't, can't, it's, we're, they've, wouldn't",
        H + "Summary",
        "In my opinion, cities should invest in public transport.",
        "First, it reduces traffic. Second, it is better for",
        "the environment. Finally, people save a lot of money.",
        "Monday, Tuesday, Wednesday, Thursday, Friday, June",
        "Jack, Kevin, Quentin, Xavier, Yasmin, Zoe, Oliver",
        "Global warming is a serious problem for everyone.",
        "We need fewer cars and more trees in our cities.",
    ]),
]

vorlage = fitz.open(VORLAGE)
doc = fitz.open()
for nr, (titel, zeilen) in enumerate(SEITEN, 1):
    assert len(zeilen) * 2 <= ANZAHL, (titel, len(zeilen))
    doc.insert_pdf(vorlage)
    s = doc[-1]
    s.insert_font(fontname="dv", fontfile=FONT)
    s.insert_font(fontname="dvb", fontfile=FONT_B)
    kopf = (f"Probeseite {nr}/{len(SEITEN)} – {titel}:  Schreib jede graue Zeile in die freie Linie darunter, "
            "so wie du sonst auch schreibst (Kugelschreiber 0,35 mm).")
    kopf2 = ("Überschriften (fett) mit 0,6 mm schreiben und unterstreichen. "
             "Verschrieben? Bitte radieren, nicht durchstreichen.")
    s.insert_text((28, 28), kopf, fontname="dv", fontsize=7, color=GRAU)
    s.insert_text((28, 39), kopf2, fontname="dv", fontsize=7, color=GRAU)
    for i, z in enumerate(zeilen):
        y = ERSTE_LINIE + (2 * i) * ABSTAND - 4.5
        if z.startswith(H):
            s.insert_text((40, y), z[1:], fontname="dvb", fontsize=10.5, color=GRAU)
            s.insert_text((420, y), "(0,6 mm + unterstreichen)", fontname="dv", fontsize=7, color=GRAU)
        else:
            s.insert_text((40, y), z, fontname="dv", fontsize=10, color=GRAU)
doc.save(ZIEL, garbage=3, deflate=True)
print("gespeichert:", ZIEL, doc.page_count, "Seiten")
