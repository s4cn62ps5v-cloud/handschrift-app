"""Trennseiten: eigene Wörter zum Nachprüfen der Buchstabengrenzen.

Erstellen:  python3 trennseiten.py erstellen seiten.json ausrichtung.json lernen.pkl[,weitere.pkl] TRENN.pdf TRENN.json [--seiten 2]
Auswerten:  python3 trennseiten.py lesen TRENN_ausgefuellt.pdf TRENN.json trennungen.json

Jedes Wort steht vergrößert auf der Seite, die Buchstaben abwechselnd blau und grün,
so wie das Programm sie im Moment trennt. In GoodNotes wird rot korrigiert:
  * Trennung stimmt            -> nichts tun
  * Trennung falsch            -> rote Striche an ALLEN Buchstabengrenzen dieses Wortes
  * falsch gelesen/unordentlich -> das Wort waagerecht rot durchstreichen
"""
import json
import pickle
import sys
from collections import Counter

import numpy as np
import pymupdf as fitz
from wordfreq import zipf_frequency

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from extrahieren import pfad_zu_linien, rgb255  # noqa: E402
from merkmale import bahn_und_kandidaten, punkte_abtrennen  # noqa: E402

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
B, H = 595.276, 841.89
SPALTEN, ZEILEN = 4, 13
RAND_X, OBEN, UNTEN = 26, 92, 20
BLAU, GRUEN, GRAU = (0.012, 0.275, 0.56), (0.18, 0.66, 0.25), (0.45, 0.47, 0.5)
XH_ZIEL = 11.0


def rot(farbe):
    r, g, b = farbe
    return r > 140 and r > 1.8 * g and r > 1.8 * b


# ------------------------------------------------------------------ Erstellen

def auswahl(woerter, erg, anzahl):
    """Lehrreiche Wörter: lesbar, aber mit unsicherer Trennung; breite Abdeckung von Buchstaben und Paaren."""
    kand = []
    for nr, r in erg.items():
        w = woerter[nr]
        t = r["text"]
        if not (4 <= len(t) <= 11 and t.isalpha() and w["stift"] < 1.1):
            continue
        unsicher = 1 - np.array(r["m"])
        fraglich = 1 - np.array(r["s"])
        if r["lp"] / len(t) < -0.9 or max(zipf_frequency(t, "de"), zipf_frequency(t, "en")) < 2:
            continue                           # vermutlich falsch gelesen, nicht falsch getrennt
        nutzen = float(np.minimum(unsicher, 0.6).sum() * 1.5 + np.minimum(fraglich, 0.8).sum())
        kand.append((nutzen / len(t) ** 0.7, nr))
    kand.sort(reverse=True)
    kand = kand[:anzahl * 12]
    gewaehlt, texte, paare = [], Counter(), Counter()
    while len(gewaehlt) < anzahl and kand:
        def wert(k):
            t = erg[k[1]]["text"]
            p = [t[i:i + 2] for i in range(len(t) - 1)]
            return k[0] - 0.35 * np.mean([paare[x] for x in p]) - 2.0 * texte[t.lower()]
        best = max(kand, key=wert)
        kand.remove(best)
        t = erg[best[1]]["text"]
        gewaehlt.append(best[1])
        texte[t.lower()] += 1
        paare.update(t[i:i + 2] for i in range(len(t) - 1))
    return gewaehlt


def erstellen(seiten_pfad, ausr_pfad, pkl, ziel_pdf, ziel_json, n_seiten):
    seiten = json.load(open(seiten_pfad))
    woerter = json.load(open(ausr_pfad))["woerter"]
    ds = [pickle.load(open(p, "rb")) for p in pkl.split(",")]
    erg = {nr: r for d in ds for nr, r in zip(d["schluessel"], d["ergebnis"]) if r}
    je = SPALTEN * ZEILEN
    wahl = auswahl(woerter, erg, je * n_seiten)
    doc = fitz.open()
    karte = []
    zw, zh = (B - 2 * RAND_X) / SPALTEN, (H - OBEN - UNTEN) / ZEILEN
    for sn in range(n_seiten):
        s = doc.new_page(width=B, height=H)
        s.insert_font(fontname="dv", fontfile=FONT)
        s.insert_font(fontname="dvb", fontfile=FONT_B)
        s.insert_text((RAND_X, 30), f"Trennseite {sn + 1} von {n_seiten}", fontname="dvb", fontsize=12, color=(0.1, 0.1, 0.1))
        for i, t in enumerate(["Blau und Grün wechseln sich bei jedem Buchstaben ab: So trennt das Programm im Moment.",
                               "Stimmt alles?  Nichts tun.      Falsch getrennt?  Mit rotem Stift kurze senkrechte Striche an ALLE Grenzen in diesem Wort.",
                               "Falsch gelesen oder zu unordentlich?  Das ganze Wort waagerecht rot durchstreichen."]):
            s.insert_text((RAND_X, 46 + 12 * i), t, fontname="dv", fontsize=7.6, color=GRAU)
        for z in range(ZEILEN + 1):
            y = OBEN + z * zh
            s.draw_line((RAND_X, y), (B - RAND_X, y), color=(0.85, 0.86, 0.87), width=0.5)
        for c in range(SPALTEN + 1):
            x = RAND_X + c * zw
            s.draw_line((x, OBEN), (x, OBEN + ZEILEN * zh), color=(0.85, 0.86, 0.87), width=0.5)
        for k, nr in enumerate(wahl[sn * je:(sn + 1) * je]):
            w, r = woerter[nr], erg[nr]
            punkte_abtrennen(dict(w, text=r["text"]), seiten[w["seite"]])
            a, seite = w["ausr"], seiten[w["seite"]]
            ox, oy = RAND_X + (k % SPALTEN) * zw, OBEN + (k // SPALTEN) * zh
            s.insert_text((ox + 5, oy + 10), r["text"], fontname="dv", fontsize=8, color=GRAU)
            P, st, X, Y, kd = bahn_und_kandidaten(seite, a["haupt"], w["bl"], w["xh"], w["neigung"])
            pos = [0] + [q[0] for q in kd] + [len(P)]
            f = min(XH_ZIEL / w["xh"], (zw - 14) / np.ptp(P[:, 0]))
            x0 = P[:, 0].min()
            bx, by = ox + (zw - f * np.ptp(P[:, 0])) / 2, oy + 0.72 * zh
            T = lambda p: fitz.Point(bx + (p[0] - x0) * f, by + (p[1] - w["bl"]) * f)  # noqa: E731
            starts = set(st.tolist())
            g = [pos[i] for i in r["grenzen"]]
            for j in range(len(g) - 1):
                linie = []
                for i in range(g[j], min(g[j + 1], len(P) - 1) + 1):
                    if i in starts and linie:
                        if len(linie) > 1:
                            s.draw_polyline(linie, color=GRUEN if j % 2 else BLAU, width=1.5, lineCap=1, lineJoin=1)
                        linie = []
                    if i == g[j + 1] and i in starts:
                        break
                    linie.append(T(P[i]))
                if len(linie) > 1:
                    s.draw_polyline(linie, color=GRUEN if j % 2 else BLAU, width=1.5, lineCap=1, lineJoin=1)
            for i in a["nach"]:
                for t in seite["striche"][i]["teile"]:
                    if len(t) > 1:
                        s.draw_polyline([T(p) for p in t], color=BLAU, width=1.5, lineCap=1, lineJoin=1)
            karte.append({"trennseite": sn, "feld": [ox, oy, ox + zw, oy + zh], "f": f, "bx": bx, "by": by, "x0": x0,
                          "seite": w["seite"], "ids": w["ids"], "text": r["text"], "bl": w["bl"], "xh": w["xh"],
                          "neigung": w["neigung"], "haupt": a["haupt"], "grenzen": g[1:-1]})
    doc.save(ziel_pdf, garbage=3, deflate=True)
    json.dump({"woerter": karte, "seiten_json": seiten_pfad}, open(ziel_json, "w"), ensure_ascii=False)
    print(len(karte), "Wörter auf", n_seiten, "Seiten:", " ".join(k["text"] for k in karte))


# ------------------------------------------------------------------ Auswerten

def schnittstellen(P, linie, radius=2.2):
    """Indizes der Bahn P, an denen sie dem roten Strich am nächsten kommt (je Vorbeigang einer)."""
    t = np.linspace(0, len(linie) - 1, max(2, 12 * len(linie)))
    L = np.stack([np.interp(t, np.arange(len(linie)), linie[:, k]) for k in (0, 1)], 1)
    d = np.hypot(P[:, None, 0] - L[None, :, 0], P[:, None, 1] - L[None, :, 1]).min(1)
    nah = np.flatnonzero(d <= max(radius, d.min() + 0.01))
    laeufe = np.split(nah, np.flatnonzero(np.diff(nah) > 1) + 1)
    # läuft die Bahn länger am Strich entlang, gelten mehrere Stellen als möglich
    return sorted({int(i) for x in laeufe for i in [x[d[x].argmin()], *x[::6]]})


def lesen(pdf, karte_pfad, ziel):
    karte = json.load(open(karte_pfad))
    seiten = json.load(open(karte["seiten_json"]))
    doc = fitz.open(pdf)
    rote = []
    for s in doc:
        rs = []
        for d in s.get_drawings():
            if d["type"] == "s" and d.get("color") and rot(rgb255(d["color"])):
                pts = [np.array(t, float) for t in pfad_zu_linien(d["items"]) if len(t) > 1]
                if pts:
                    rs.append(np.concatenate(pts))
        rote.append(rs)
    erg, stat = [], Counter()
    for k in karte["woerter"]:
        x0, y0, x1, y1 = k["feld"]
        hier = [r for r in rote[k["trennseite"]] if x0 <= r[:, 0].mean() <= x1 and y0 <= r[:, 1].mean() <= y1]
        P, *_ = bahn_und_kandidaten(seiten[k["seite"]], k["haupt"], k["bl"], k["xh"], k["neigung"])
        Q = np.stack([k["bx"] + (P[:, 0] - k["x0"]) * k["f"], k["by"] + (P[:, 1] - k["bl"]) * k["f"]], 1)
        e = {"seite": k["seite"], "ids": k["ids"], "text": k["text"]}
        breit = np.ptp(Q[:, 0])
        if any(np.ptp(r[:, 0]) > 0.5 * breit and np.ptp(r[:, 0]) > 2 * np.ptp(r[:, 1]) for r in hier):
            e["verwerfen"] = True
            stat["durchgestrichen"] += 1
        elif not hier:
            e["grenzen"] = [[g] for g in k["grenzen"]]
            stat["bestätigt"] += 1
        else:
            hier.sort(key=lambda r: r[:, 0].mean())
            n = len(k["text"]) - 1
            if len(hier) != n:
                stat["Anzahl passt nicht"] += 1
                print(f"Trennseite {k['trennseite'] + 1}: {k['text']}: {len(hier)} rote Striche, erwartet {n}")
                continue
            g = [schnittstellen(Q, r) for r in hier]
            # fast übereinanderliegende Striche: Reihenfolge offenlassen, das Modell entscheidet
            x = [r[:, 0].mean() for r in hier]
            for i in range(len(g) - 1):
                if x[i + 1] - x[i] < 3:
                    g[i] = g[i + 1] = sorted(set(g[i]) | set(g[i + 1]))
            e["grenzen"] = g
            stat["korrigiert"] += 1
        erg.append(e)
    json.dump(erg, open(ziel, "w"), ensure_ascii=False)
    print(dict(stat))


if __name__ == "__main__":
    if sys.argv[1] == "erstellen":
        n = int(sys.argv[sys.argv.index("--seiten") + 1]) if "--seiten" in sys.argv else 2
        erstellen(*sys.argv[2:7], n)
    else:
        lesen(*sys.argv[2:5])
