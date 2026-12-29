"""Trennseiten: eigene Wörter zum Nachprüfen der Buchstabengrenzen.

Erstellen:  python3 trennseiten.py erstellen seiten.json ausrichtung.json lernen.pkl[,weitere.pkl] TRENN.pdf TRENN.json [--seiten 2]
Auswerten:  python3 trennseiten.py lesen TRENN_ausgefuellt.pdf TRENN.json trennungen.json
Eintragen:  python3 trennseiten.py anwenden trennungen.json ausrichtung.json [anmerkungen.json]
            anmerkungen.json: {"verwerfen": ["verschriebenes Wort", ...]}

Jedes Wort steht vergrößert auf der Seite, die Buchstaben abwechselnd blau und grün,
so wie das Programm sie im Moment trennt. In GoodNotes wird rot korrigiert:
  * Trennung stimmt            -> nichts tun
  * Trennung falsch            -> rote Striche an den Buchstabengrenzen (auch nur an einzelnen);
                                  zwei dicht folgende Striche umschließen den Übergang zwischen zwei Buchstaben
  * Strich gehört nicht dazu   -> rot auskritzeln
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
                               "Stimmt alles?  Nichts tun.      Falsch getrennt?  Mit rotem Stift kurze Striche dorthin, wo ein Buchstabe aufhört.",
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

def dicht(linie, n=8):
    t = np.linspace(0, len(linie) - 1, max(2, n * len(linie)))
    return np.stack([np.interp(t, np.arange(len(linie)), linie[:, k]) for k in (0, 1)], 1)


def schnittstellen(Q, linie):
    """Stellen der Bahn Q, die ein roter Strich trifft (je Vorbeigang eine); leer, wenn es kein Trennstrich ist
    (Beschriftung, Pfeil, Kritzelei)."""
    L = np.hypot(*np.diff(linie, axis=0).T).sum()
    if not 2 < L < 16 or np.hypot(*(linie[-1] - linie[0])) < 0.62 * L:
        return []
    l = dicht(linie)
    d = np.hypot(Q[:, None, 0] - l[None, :, 0], Q[:, None, 1] - l[None, :, 1]).min(1)
    if d.min() > 2:
        return []
    nah = np.flatnonzero(d <= max(1.0, d.min() + 0.15))
    return [int(x[d[x].argmin()]) for x in np.split(nah, np.flatnonzero(np.diff(nah) > 1) + 1)]


def striche_zuordnen(marken, grenzen, s):
    """Rote Striche (Listen möglicher Stellen, von links nach rechts) den Buchstabengrenzen zuordnen.
    Nicht jede Grenze muss markiert sein. Zwei dicht folgende Striche umschließen einen Übergang.
    s: Bogenlänge in x-Höhen. Ergebnis: je Grenze None oder [von, bis]."""
    N = len(s) - 1
    bogen = lambda p: s[min(p, N)]  # noqa: E731
    zustaende = {(-1, 2, -1): (0.0, ())}   # (letzte Grenze, Striche dort, letzte Stelle) -> (Kosten, Weg)
    for m in marken:
        neu = {}

        def setze(k, v, w):
            if k not in neu or v < neu[k][0]:
                neu[k] = (v, w)
        for (l, c, p), (v, w) in zustaende.items():
            for q in m:
                if q < p - 6:
                    continue
                if c == 1 and bogen(q) - bogen(p) < 2.2:
                    setze((l, 2, q), v + 0.6 * abs(bogen(q) - bogen(grenzen[l])) + 0.25
                          + max(0, bogen(q) - bogen(p) - 1.4), w + ((l, q),))
                for l2 in range(l + 1, len(grenzen)):
                    setze((l2, 1, q), v + abs(bogen(q) - bogen(grenzen[l2])), w + ((l2, q),))
            setze((l, c, p), v + 2.5, w)
        zustaende = neu
    weg = min(zustaende.values(), key=lambda t: t[0])[1]
    erg = [None] * len(grenzen)
    for l, q in weg:
        erg[l] = [min(q, *(erg[l] or [q])), max(q, *(erg[l] or [q]))]
    return erg


def lesen(pdf, karte_pfad, ziel):
    karte = json.load(open(karte_pfad))
    seiten = json.load(open(karte["seiten_json"]))
    rote = []
    for s in fitz.open(pdf):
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
        if not hier:
            stat["ohne Striche"] += 1
            continue
        seite = seiten[k["seite"]]
        P, st, X, Y, _ = bahn_und_kandidaten(seite, k["haupt"], k["bl"], k["xh"], k["neigung"])
        T = lambda p: np.stack([k["bx"] + (p[:, 0] - k["x0"]) * k["f"], k["by"] + (p[:, 1] - k["bl"]) * k["f"]], 1)  # noqa: E731
        Q = T(P)
        e = {"seite": k["seite"], "ids": k["ids"], "text": k["text"]}
        breit = np.ptp(Q[:, 0])
        if any(np.ptp(r[:, 0]) > 0.5 * breit and np.ptp(r[:, 0]) > 2 * np.ptp(r[:, 1])
               and r[:, 1].mean() > Q[:, 1].min() for r in hier):
            e["verwerfen"] = True
            stat["durchgestrichen"] += 1
            erg.append(e)
            continue
        d = np.where(np.isin(np.arange(1, len(P)), st), 0, np.hypot(np.diff(X), np.diff(Y)))
        marken = sorted(((r[:, 0].mean(), schnittstellen(Q, r)) for r in hier), key=lambda x: x[0])
        e["grenzen"] = striche_zuordnen([m for _, m in marken if m], k["grenzen"], np.concatenate([[0], np.cumsum(d)]))
        # rot ausgekritzelte Striche gehören nicht zum Wort
        kritzel = [r for r in hier if np.hypot(*np.diff(r, axis=0).T).sum() > max(20, 3 * np.hypot(*(r[-1] - r[0])))]
        e["streichen"] = []
        for i in k["ids"]:
            p = T(np.array([q for t in seite["striche"][i]["teile"] for q in t], dtype=float))
            for r in kritzel:
                if (p.min(0) > r.min(0) - 3).all() and (p.max(0) < r.max(0) + 3).all():
                    e["streichen"].append(i)
        stat["Wörter mit Strichen"] += 1
        stat["markierte Grenzen"] += sum(g is not None for g in e["grenzen"])
        stat["Übergänge (Doppelstrich)"] += sum(g is not None and g[1] > g[0] for g in e["grenzen"])
        stat["ausgekritzelt"] += len(e["streichen"])
        erg.append(e)
    json.dump(erg, open(ziel, "w"), ensure_ascii=False)
    print(dict(stat))


def anwenden(trennungen_pfad, ausr_pfad, anmerkungen_pfad=None):
    """Handtrennungen in die Ausrichtung eintragen (grenzen_fest), Ausgekritzeltes entfernen."""
    ausr = json.load(open(ausr_pfad))
    wahr = {(v["seite"], tuple(v["ids"])): v for v in json.load(open(trennungen_pfad))}
    verwerfen = set(json.load(open(anmerkungen_pfad))["verwerfen"]) if anmerkungen_pfad else set()
    stat = Counter()
    for w in ausr["woerter"]:
        v = wahr.get((w["seite"], tuple(w["ids"])))
        if not v or not w.get("ausr"):
            continue
        if v.get("verwerfen") or v["text"] in verwerfen:
            w["ausr"] = None
            stat["verworfen"] += 1
            continue
        w["text"], w["grenzen_fest"] = v["text"], v["grenzen"]
        for art in ("haupt", "nach"):
            w["ausr"][art] = [i for i in w["ausr"][art] if i not in v["streichen"]]
        stat["eingetragen"] += 1
    json.dump(ausr, open(ausr_pfad, "w"), ensure_ascii=False)
    print(dict(stat))


if __name__ == "__main__":
    if sys.argv[1] == "erstellen":
        n = int(sys.argv[sys.argv.index("--seiten") + 1]) if "--seiten" in sys.argv else 2
        erstellen(*sys.argv[2:7], n)
    elif sys.argv[1] == "anwenden":
        anwenden(*sys.argv[2:5])
    else:
        lesen(*sys.argv[2:5])
