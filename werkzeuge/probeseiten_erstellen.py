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
sys.path.insert(0, __file__.rsplit("/", 2)[0] + "/pipeline")
from probe_text import H, SEITEN  # noqa: E402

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
