"""Kontrollbilder: Wörter mit farbig markierten Buchstaben-Segmenten.

Aufruf: python3 ansicht.py seiten.json ausrichtung.json ausgabe.png [--zufall N] [--text WORT] [--start K]
"""
import json
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from ausrichten import SCHRITT  # noqa: E402
from gemeinsam import neu_abtasten  # noqa: E402

FARBEN = [(220, 30, 30), (20, 120, 220), (0, 150, 60), (200, 120, 0), (150, 0, 180), (0, 160, 160)]


def bahn(seite, haupt):
    pts, grenzen = [], []
    for i in haupt:
        for teil in seite["striche"][i]["teile"]:
            a = neu_abtasten(np.array(teil, dtype=float), SCHRITT)
            grenzen.append(len(pts) and sum(len(p) for p in pts))
            pts.append(a)
    starts = np.cumsum([0] + [len(p) for p in pts])
    return np.concatenate(pts), starts


def main():
    seiten = json.load(open(sys.argv[1]))
    daten = json.load(open(sys.argv[2]))
    ziel = sys.argv[3]
    ws = [w for w in daten["woerter"] if w.get("ausr")]
    if "--text" in sys.argv:
        t = sys.argv[sys.argv.index("--text") + 1]
        ws = [w for w in ws if w["text"] == t]
    n = int(sys.argv[sys.argv.index("--zufall") + 1]) if "--zufall" in sys.argv else 40
    random.seed(int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 1)
    if "--schlecht" in sys.argv:
        ws.sort(key=lambda w: -w["ausr"]["kosten"] / len(w["text"]))
        ws = ws[int(sys.argv[sys.argv.index("--schlecht") + 1]):][:n]
    else:
        ws = random.sample(ws, min(n, len(ws)))
    sc = 7
    spalten = 4
    zelle_w, zelle_h = 330, 150
    zeilen = (len(ws) + spalten - 1) // spalten
    img = Image.new("RGB", (spalten * zelle_w, zeilen * zelle_h), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
    fk = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
    for k, w in enumerate(ws):
        ox, oy = (k % spalten) * zelle_w, (k // spalten) * zelle_h
        seite = seiten[w["seite"]]
        a = w["ausr"]
        P, starts = bahn(seite, a["haupt"])
        xh, bl = w["xh"], w["bl"]
        x0 = P[:, 0].min()
        s = min(sc, (zelle_w - 20) / max(1e-3, (P[:, 0].max() - x0)))
        T = lambda x, y: (ox + 10 + (x - x0) * s, oy + 85 + (y - bl) * s)
        d.line([T(x0, bl), T(P[:, 0].max(), bl)], fill=(210, 210, 210))
        d.line([T(x0, bl - xh), T(P[:, 0].max(), bl - xh)], fill=(235, 235, 235))
        for li, seg in enumerate(a["segmente"]):
            farbe = FARBEN[li % len(FARBEN)]
            for j in range(seg["von"], seg["bis"] - 1):
                if any(j + 1 == st for st in starts):
                    continue  # Absetzer
                d.line([T(*P[j]), T(*P[j + 1])], fill=farbe, width=2)
            idx = list(range(seg["von"], seg["bis"]))
            if idx:
                cx = P[idx, 0].mean()
                d.text(T(cx - 0.3, bl + 2.2), seg["z"], fill=farbe, font=f)
        for i in a["nach"]:
            for teil in seite["striche"][i]["teile"]:
                if len(teil) > 1:
                    d.line([T(*p) for p in teil], fill=(120, 120, 120), width=2)
                else:
                    x, y = teil[0]
                    d.ellipse([T(x - 0.3, y - 0.3), T(x + 0.3, y + 0.3)], fill=(120, 120, 120))
        for i in a.get("unterstriche", []):
            for teil in seite["striche"][i]["teile"]:
                d.line([T(*p) for p in teil], fill=(255, 150, 150), width=1)
        d.text((ox + 5, oy + 3), f"{w['text']}  k={a['kosten'] / len(w['text']):.2f}  [{w['quelle_text']}]",
               fill=(0, 0, 0), font=fk)
    img.save(ziel)


if __name__ == "__main__":
    main()
