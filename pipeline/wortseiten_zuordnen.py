"""Ausgefüllte Wortseiten (werkzeuge/wortseiten.txt) in die Trainingsdaten aufnehmen.

Aufruf: python3 wortseiten_zuordnen.py seiten.json ausrichtung.json Wortseiten_ausgefuellt.pdf [korrektur.json]
        korrektur.json: {"Seite:Vorgabe": "tatsächlich geschrieben"} (null = weglassen)

Geschrieben wurde direkt auf den grauen Vorgabetext, oft nur einzelne Wörter einer Zeile. Deshalb
kommt jeder Strich zu dem grauen Wort, auf dem er liegt. Die Schriftgröße (auch ein dünnerer Stift)
spielt keine Rolle: Alles wird später auf die x-Höhe normiert. Seiten und Wörter werden hinten
angehängt; ein zweiter Aufruf ersetzt den ersten.
"""
import json
import sys
from collections import defaultdict

import numpy as np
import pymupdf as fitz

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from ausrichten import Modell, SATZZEICHEN, SYMBOLE, strich_infos, woerter_vorbereiten, wort_ausrichten  # noqa: E402
from extrahieren import seite_auswerten  # noqa: E402

PFEILE = "→⇒↳"


def graue_woerter(seite):
    """[(Text, x0, x1, Grundlinie)] der gedruckten Vorgabe."""
    erg = []
    for b in seite.get_text("rawdict")["blocks"]:
        for z in b.get("lines", []):
            for sp in z["spans"]:
                if "DejaVu" not in sp["font"] or sp["size"] < 9:
                    continue   # Anleitung (klein) und Texterkennung
                akt = []
                for c in sp["chars"] + [None]:
                    if c is None or c["c"].isspace():
                        if akt:
                            erg.append(("".join(q["c"] for q in akt), akt[0]["bbox"][0], akt[-1]["bbox"][2], akt[0]["origin"][1]))
                        akt = []
                    else:
                        akt.append(c)
    return erg


def pfeil_art(striche):
    """⇒ (zwei Schäfte) oder → (ein Schaft): Zahl der langen, flachen Linienzüge."""
    n = 0
    for s in striche:
        for t in s["teile"]:
            p = np.array(t, float)
            r = np.sign(np.diff(p[:, 0]))
            grenzen = [0] + [i + 1 for i in range(len(r) - 1) if r[i] * r[i + 1] < 0] + [len(p) - 1]
            for a, b in zip(grenzen, grenzen[1:]):
                dx, dy = abs(p[b, 0] - p[a, 0]), abs(p[b, 1] - p[a, 1])
                n += dx > 6 and dy < 0.3 * dx
    return "⇒" if n >= 2 else "→"


def main():
    seiten_pfad, ausr_pfad, pdf = sys.argv[1:4]
    quelle = pdf.split("/")[-1]
    korrektur = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else {}
    seiten = json.load(open(seiten_pfad))
    ausr = json.load(open(ausr_pfad))
    weg = {i for i, s in enumerate(seiten) if s["quelle"] == quelle}
    seiten = [s for s in seiten if s["quelle"] != quelle]
    if weg and min(weg) < len(seiten):
        sys.exit("Wortseiten stehen nicht am Ende von seiten.json")
    alt = [w for w in ausr["woerter"] if w["seite"] not in weg]
    n0, neu, probe = len(seiten), [], []
    for nr, sp in enumerate(fitz.open(pdf), 1):
        s = dict(seite_auswerten(sp), quelle=quelle, seite=nr, ocr=[])
        grau = graue_woerter(sp)
        zu = defaultdict(list)
        for st in s["striche"]:
            p = np.array([q for t in st["teile"] for q in t])
            cx, cy = (p[:, 0].min() + p[:, 0].max()) / 2, (p[:, 1].min() + p[:, 1].max()) / 2
            j = min(range(len(grau)), key=lambda j: 4 * abs(cy - (grau[j][3] - 4)) + max(0, grau[j][1] - cx, cx - grau[j][2]))
            zu[j].append(st["id"])
        for j, ids in sorted(zu.items()):
            t = grau[j][0]
            if t in "→⇒":
                t = pfeil_art([s["striche"][i] for i in ids])
            if t == "9/10":
                t = "/"
            t = korrektur.get(f"{nr}:{grau[j][0]}", t)
            if t is None:
                continue
            probe.append({"seite": nr, "text": t, "ids": ids, "bl": grau[j][3]})
        neu.append(s)
    woerter = woerter_vorbereiten(neu, {"quelle": quelle, "woerter": probe})
    normal = [w for w in woerter if w["text_fest"].isalpha() and len(w["text_fest"]) > 2]
    xh = float(np.median([w["xh"] for w in normal]))
    # Abstand der eigenen Grundlinie zur gedruckten (für sehr kurze Wörter und Symbole)
    vorlage = {(p["seite"], tuple(sorted(p["ids"]))): p for p in probe}
    modell = Modell.aus_json(ausr["modell"])
    # Pfeile und Symbole: auf die gewohnte Größe aus den Notizen bringen
    def groesse(w, s):
        p = np.array([q for i in w["ids"] for t in s["striche"][i]["teile"] for q in t])
        return max(np.ptp(p[:, 0]), np.ptp(p[:, 1]))
    gewohnt = defaultdict(list)
    for w in alt:
        if w["text"] in SYMBOLE:
            gewohnt[w["text"]].append(groesse(w, seiten[w["seite"]]) / w["xh"])
    versatz = float(np.median([w["bl"] - vorlage[(neu[w["seite"]]["seite"], tuple(w["ids"]))]["bl"] for w in normal]))
    infos = [strich_infos(s) for s in neu]
    hier = defaultdict(list)
    for w in woerter:
        hier[w["text_fest"]].append(groesse(w, neu[w["seite"]]))
    for w in woerter:
        t = w["text"] = w["text_fest"]
        s = neu[w["seite"]]
        w.update(quelle_text="vorgabe", gueltig=True)
        if all(c in SYMBOLE or c in SATZZEICHEN for c in t):
            w["bl"], w["xh"] = vorlage[(s["seite"], tuple(w["ids"]))]["bl"], xh
            if t in PFEILE and len(gewohnt[t]) >= 3:
                w["xh"] = float(np.median(hier[t]) / np.median(gewohnt[t]))
        elif len(t) <= 2:
            w["bl"], w["xh"] = vorlage[(s["seite"], tuple(w["ids"]))]["bl"] + versatz, xh
        w["breite_xh"] = groesse(w, s) / w["xh"]
        w["ausr"] = wort_ausrichten(w, s, infos[w["seite"]], modell)
        w["stift"] = 0.99     # dünnerer Stift: zählt als normale Schrift, nicht als Überschrift
        w["seite"] += n0
    ausr["woerter"] = alt + woerter
    json.dump(seiten + neu, open(seiten_pfad, "w"), ensure_ascii=False, separators=(",", ":"))
    json.dump(ausr, open(ausr_pfad, "w"), ensure_ascii=False)
    print(f"{len(woerter)} Wörter/Zeichen von den Wortseiten, x-Höhe {xh:.2f} pt:",
          " ".join(f"{w['text']}({w['xh']:.1f})" + ("" if w["ausr"] else "✗") for w in woerter))


if __name__ == "__main__":
    main()
