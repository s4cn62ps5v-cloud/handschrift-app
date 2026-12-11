"""Kontrollbild: viele Beispiele eines Zeichens (Segment + Nachbarn grau).

Aufruf: python3 buchstaben_ansicht.py seiten.json ausrichtung.json ausgabe.png ZEICHEN [N] [--schlecht]
"""
import json
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from ansicht import bahn  # noqa: E402


def main():
    seiten = json.load(open(sys.argv[1]))
    daten = json.load(open(sys.argv[2]))
    ziel, zeichen = sys.argv[3], sys.argv[4]
    n = int(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5].isdigit() else 48
    faelle = []
    for w in daten["woerter"]:
        a = w.get("ausr")
        if not a:
            continue
        for i, s in enumerate(a["segmente"]):
            if s["z"] == zeichen:
                faelle.append((s["k"], w, i))
    random.seed(5)
    if "--schlecht" in sys.argv:
        faelle.sort(key=lambda f: -f[0])
        faelle = faelle[:n]
    else:
        faelle = random.sample(faelle, min(n, len(faelle)))
    sp, zw, zh = 8, 160, 130
    img = Image.new("RGB", (sp * zw, ((len(faelle) + sp - 1) // sp) * zh), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 10)
    for k, (kost, w, i) in enumerate(faelle):
        ox, oy = (k % sp) * zw, (k // sp) * zh
        seite = seiten[w["seite"]]
        a = w["ausr"]
        P, starts = bahn(seite, a["haupt"])
        seg = a["segmente"][i]
        xh, bl = w["xh"], w["bl"]
        idx = np.arange(seg["von"], seg["bis"])
        if len(idx) == 0:
            continue
        cx = P[idx, 0].mean()
        s = 11 * 5.2 / xh
        T = lambda x, y: (ox + zw / 2 + (x - cx) * s, oy + 85 + (y - bl) * s)
        d.line([(ox, oy + 85), (ox + zw, oy + 85)], fill=(225, 225, 225))
        d.line([(ox, oy + 85 - xh * s), (ox + zw, oy + 85 - xh * s)], fill=(240, 240, 240))
        ss = set(starts.tolist())
        for j in range(len(P) - 1):
            if j + 1 in ss:
                continue
            innen = seg["von"] <= j < seg["bis"] - 1
            d.line([T(*P[j]), T(*P[j + 1])], fill=(200, 20, 20) if innen else (190, 190, 190), width=2 if innen else 1)
        d.text((ox + 3, oy + 2), f"{w['text'][:16]} {kost:.1f}", fill=(0, 0, 0), font=f)
    img.save(ziel)


if __name__ == "__main__":
    main()
