"""Wörter der ausgefüllten Probeseiten bilden und mit dem bekannten Vorgabetext beschriften.

Aufruf: python3 probe_zuordnen.py seiten.json Probeseiten_ausgefuellt.pdf ausgabe.json [ausrichtung.json]

Jede Vorgabezeile i steht auf Linie 2*i der Vorlage; dort wurde auch geschrieben.
Die Striche einer Zeile werden nach Lücken in Gruppen geteilt und per dynamischer
Programmierung den Vorgabewörtern zugeordnet (erwartete Wortbreite aus den gelernten
Buchstabenbreiten). Zeilen, die nicht sauber passen, werden übersprungen; dort greift
die GoodNotes-Texterkennung mit Abgleich gegen die Vorgabe.
"""
import json
import math
import re
import sys
import unicodedata

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from gemeinsam import bbox, bogenlaenge  # noqa: E402
from probe_text import ABSTAND, ERSTE_LINIE, H, SEITEN  # noqa: E402

XH = 5.4  # typische x-Höhe auf der schmalen Lineatur (pt)


def lev(a, b):
    a, b = a.lower(), b.lower()
    vor = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        akt = [i]
        for j, cb in enumerate(b, 1):
            akt.append(min(vor[j] + 1, akt[j - 1] + 1, vor[j - 1] + (ca != cb)))
        vor = akt
    return vor[-1]


def vorgabe_woerter(zeile):
    text = zeile[1:] if zeile.startswith(H) else zeile
    text = unicodedata.normalize("NFC", text.replace("–", "-"))
    return text.split(), zeile.startswith(H)


def gruppen_bilden(striche):
    """Striche (dicts mit bbox) nach x in Gruppen; kleine Striche hängen sich an."""
    gross = [s for s in striche if s["laenge"] > 0.7 * XH or (s["bbox"][3] - s["bbox"][1]) > 0.8 * XH]
    klein = [s for s in striche if s not in gross]
    gross.sort(key=lambda s: s["bbox"][0])
    gruppen = []
    for s in gross:
        if gruppen and s["bbox"][0] < gruppen[-1]["x1"] + 0.12 * XH:
            g = gruppen[-1]
            g["ids"].append(s["id"])
            g["x1"] = max(g["x1"], s["bbox"][2])
        else:
            gruppen.append({"ids": [s["id"]], "x0": s["bbox"][0], "x1": s["bbox"][2]})
    for s in klein:
        cx = (s["bbox"][0] + s["bbox"][2]) / 2
        if not gruppen:
            continue
        # zur nächstgelegenen Gruppe (Satzzeichen hängen rechts an)
        best = min(gruppen, key=lambda g: 0 if g["x0"] - 0.3 * XH <= cx <= g["x1"] + 0.9 * XH
                   else min(abs(cx - g["x0"]), abs(cx - g["x1"])))
        best["ids"].append(s["id"])
        best["x1"] = max(best["x1"], s["bbox"][2])
        best["x0"] = min(best["x0"], s["bbox"][0])
    return gruppen


def erwartete_breite(wort, breiten):
    return sum(breiten.get(c, 0.9 if c.isalpha() else 0.5) for c in wort) + 0.47


def zuordnen(gruppen, woerter, breiten):
    """DP: Gruppen (in x-Reihenfolge) → Wörter (jedes Wort ≥ 1 Gruppe)."""
    m, k = len(gruppen), len(woerter)
    INF = math.inf
    D = np.full((k + 1, m + 1), INF)
    Z = np.zeros((k + 1, m + 1), dtype=int)
    D[0, 0] = 0
    for i in range(1, k + 1):
        erw = erwartete_breite(woerter[i - 1], breiten)
        for j in range(1, m + 1):
            for a in range(max(0, j - 6), j):
                if D[i - 1, a] == INF:
                    continue
                g = gruppen[a:j]
                breite = (g[-1]["x1"] - g[0]["x0"]) / XH
                innen = sum(max(0.0, (g[t + 1]["x0"] - g[t]["x1"]) / XH - 0.45) ** 2
                            for t in range(len(g) - 1))
                vor = (g[0]["x0"] - gruppen[a - 1]["x1"]) / XH if a > 0 else 2.0
                grenze = max(0.0, 0.55 - vor) ** 2
                kost = (math.log(max(breite, 0.05) / erw)) ** 2 / (2 * 0.3 ** 2) + 6 * innen + 6 * grenze
                if D[i - 1, a] + kost < D[i, j]:
                    D[i, j] = D[i - 1, a] + kost
                    Z[i, j] = a
    if D[k, m] == INF:
        return None, INF
    teile, j = [], m
    for i in range(k, 0, -1):
        a = Z[i, j]
        teile.append(gruppen[a:j])
        j = a
    return teile[::-1], D[k, m] / k


def main():
    seiten = json.load(open(sys.argv[1]))
    quelle = sys.argv[2].split("/")[-1]
    ziel = sys.argv[3]
    breiten = {}
    if len(sys.argv) > 4:
        breiten = json.load(open(sys.argv[4]))["modell"]["breite"]
    ergebnis = {"woerter": [], "ocr_text": {}}
    for snr, (_, zeilen) in enumerate(SEITEN, 1):
        seite = [s for s in seiten if s["quelle"] == quelle and s["seite"] == snr]
        if not seite:
            continue
        seite = seite[0]
        infos = []
        for st in seite["striche"]:
            pts = np.array([p for t in st["teile"] for p in t])
            x0, y0, x1, y1 = bbox(pts)
            infos.append({"id": st["id"], "bbox": (x0, y0, x1, y1), "laenge": bogenlaenge(st),
                          "breite": st["breite"]})
        for zi, zeile in enumerate(zeilen):
            woerter, ist_ue = vorgabe_woerter(zeile)
            linie = ERSTE_LINIE + 2 * zi * ABSTAND
            striche = []
            for s in infos:
                x0, y0, x1, y1 = s["bbox"]
                cy = (y0 + y1) / 2
                if not (linie - 1.5 * ABSTAND < cy < linie + 0.55 * ABSTAND):
                    continue
                if (x1 - x0) > 2.5 * XH and (y1 - y0) < 0.2 * (x1 - x0) and s["laenge"] < 1.25 * (x1 - x0):
                    continue  # Unterstrich (lang, flach, fast gerade)
                striche.append(s)
            if not striche:
                continue
            gruppen = gruppen_bilden(striche)
            teile, kosten = zuordnen(gruppen, woerter, breiten)
            if teile is None and woerter[0] in ("-", "↳", "→", "⇒") \
                    and (gruppen[-1]["x1"] - gruppen[0]["x0"]) < 3.5 * XH:
                # nur das Aufzählungszeichen/der Pfeil am Zeilenanfang wurde geschrieben
                ids = sorted(i for g in gruppen for i in g["ids"])
                ergebnis["woerter"].append({"seite": snr, "text": woerter[0], "ids": ids, "ueberschrift": False})
                print(f"S{snr} Z{zi + 1}: nur „{woerter[0]}“", file=sys.stderr)
                continue
            if teile is None or kosten > 1.2:
                print(f"S{snr} Z{zi + 1}: übersprungen ({len(gruppen)} Gruppen, {len(woerter)} Wörter, "
                      f"Kosten {kosten:.2f})", file=sys.stderr)
                continue
            for wort, g in zip(woerter, teile):
                ids = sorted(i for gg in g for i in gg["ids"])
                ergebnis["woerter"].append({"seite": snr, "text": wort, "ids": ids,
                                            "ueberschrift": ist_ue})
            print(f"S{snr} Z{zi + 1}: {len(woerter)} Wörter zugeordnet (Kosten {kosten:.2f})", file=sys.stderr)
    # Für übersprungene Zeilen: OCR-Wörter gegen Vorgabe abgleichen
    belegt = {(w["seite"], i) for w in ergebnis["woerter"] for i in w["ids"]}
    for snr, (_, zeilen) in enumerate(SEITEN, 1):
        seite = [s for s in seiten if s["quelle"] == quelle and s["seite"] == snr]
        if not seite:
            continue
        seite = seite[0]
        for zi, zeile in enumerate(zeilen):
            woerter, _ = vorgabe_woerter(zeile)
            linie = ERSTE_LINIE + 2 * zi * ABSTAND
            kandidaten = []
            for wort in woerter:
                kandidaten += [wort] + re.findall(r"[\wÄÖÜäöüß]+|[^\w\s]", wort)
            for w in seite["ocr"]:
                if abs(w["bbox"][3] - linie) > 0.75 * ABSTAND:
                    continue
                o = unicodedata.normalize("NFC", w["t"])
                best = min(kandidaten, key=lambda t: lev(o, t) / max(len(t), len(o)))
                d = lev(o, best) / max(len(best), len(o))
                if d <= 0.34:
                    ergebnis["ocr_text"][f"{quelle}|{snr}|{w['bbox'][0]:.0f}|{w['bbox'][1]:.0f}"] = best
    json.dump(ergebnis, open(ziel, "w"), ensure_ascii=False, indent=0)
    print(f"{len(ergebnis['woerter'])} Probewörter geometrisch, {len(ergebnis['ocr_text'])} per OCR-Abgleich",
          file=sys.stderr)


if __name__ == "__main__":
    main()
