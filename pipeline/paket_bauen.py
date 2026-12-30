"""Schritt 4: Schriftpaket für die App bauen.

Aufruf: python3 paket_bauen.py seiten.json ausrichtung.json schriftpaket.json.gz lernen.pkl [weitere.pkl] [--name V3]

Die Ergebnisse von lernen.py entscheiden, was ins Paket kommt: Wörter, die das (kreuzweise
trainierte) Modell nicht als das vorgegebene Wort lesen kann, fallen weg. Jeder Buchstabe
bekommt eine Note "s" (0..100: wie eindeutig ist genau dieses Teilstück genau dieser Buchstabe)
und jede Grenze eine Sicherheit "m" (0..100).

Das Schriftpaket enthält
  * alle brauchbaren Wörter mit ihren Strichen (normiert auf Grundlinie und x-Höhe),
    Buchstabengrenzen, Grenztypen und Sicherheiten,
  * Unterstriche (für Überschriften),
  * Statistiken für das Seitenlayout (Grundlinienschwankung, Größe, Wortabstand, ...).
Koordinaten: ganze Zahlen in 1/1000 x-Höhe, x ab linkem Wortrand, y ab Grundlinie
(nach unten positiv, wie in PDF-/Bildschirmkoordinaten mit y nach unten).
"""
import gzip
import json
import math
import pickle
import sys
from collections import Counter, defaultdict
from datetime import date

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from ausrichten import SATZZEICHEN, SYMBOLE  # noqa: E402
from gemeinsam import neu_abtasten  # noqa: E402
from merkmale import SCHRITT, bahn_und_kandidaten, punkte_abtrennen  # noqa: E402

SKALA = 1000          # Ganzzahl-Einheiten pro x-Höhe
TOLERANZ = 0.03       # pt, Vereinfachung der Linien
LP_MIN = -0.7         # log-Wahrscheinlichkeit je Buchstabe, darunter ist das Wort nicht sauber lesbar
S_MITTEL_MIN = 75     # mittlere Buchstabennote eines Wortes
# Buchstaben, deren Querstrich in den nächsten Buchstaben übergehen kann: Abstand der Trennung hinter dem Bein
# (Bogenlänge in x-Höhen, von den Trennseiten)
QUERSTRICH = {"A": 0.95, "Ä": 0.95, "H": 0.8, "F": 0.5, "f": 0.39}
OHNE_QUERSTRICH = 40   # Note für A, H, F, f ohne Querstrich: nur noch in ganzen Wörtern
SELTEN = 25           # Zeichen mit weniger guten Proben: großzügigere Schwellen


def _bahn(w, r, seite):
    a = w["ausr"]
    P, st, X, Y, kand = bahn_und_kandidaten(seite, a["haupt"], w["bl"], w["xh"], w["neigung"])
    pos = [0] + [k[0] for k in kand] + [len(P)]
    typ = ["start"] + [k[1] for k in kand] + ["ende"]
    d = np.where(np.isin(np.arange(1, len(P)), st), 0, np.hypot(np.diff(X), np.diff(Y)))
    return st, X, Y, [pos[i] for i in r["grenzen"]], [typ[i] for i in r["grenzen"]], np.concatenate([[0], np.cumsum(d)])


def _querung(X, Y, a, b, c, d, nah=0.3):
    """Erster Punkt der Linie c..d, an dem sie die Linie a..b (das Bein des Buchstabens) kreuzt
    oder von ihr ausgeht (Querstrich, der direkt am Bein ansetzt). None = berührt sie nicht."""
    P = np.stack([X, Y], 1)
    A, S = P[a:b - 1], P[a + 1:b] - P[a:b - 1]
    if len(A) == 0:
        return None
    for q in range(c, d - 1):
        r, w = P[q + 1] - P[q], A - P[q]
        nenner = r[0] * S[:, 1] - r[1] * S[:, 0]
        with np.errstate(all="ignore"):
            t = (w[:, 0] * S[:, 1] - w[:, 1] * S[:, 0]) / nenner
            u = (w[:, 0] * r[1] - w[:, 1] * r[0]) / nenner
        if ((t >= 0) & (t <= 1) & (u >= 0) & (u <= 1)).any():
            return q + 1
    return c if np.hypot(*(P[a:b] - P[c]).T).min() < nah else None


def querstrich_mitnehmen(w, r, st, X, Y, g, typ, s):
    """Der Querstrich von A, H, F und f geht oft ohne Absetzen in den nächsten Buchstaben über. Er gehört trotzdem
    zum ersten Buchstaben: Getrennt wird erst hinter dem Bein, so weit rechts wie auf den Trennseiten markiert.
    Ändert g und typ, gibt die Stellen zurück, an denen kein solcher Querstrich war."""
    enden = [int(e) for e in st if e > 0] + [len(s)]
    ohne = []
    for l in range(1, len(g)):
        c = w["text"][l - 1]
        if c not in QUERSTRICH:
            continue
        if l == len(g) - 1:
            ohne.append(l - 1)
            continue
        a = max([0] + [e for e in enden if e <= g[l]])       # Strich, auf dem die Grenze liegt
        if a <= g[l - 1]:
            ohne.append(l - 1)
            continue
        ende = min([e for e in enden if e > a][0], g[l + 1])
        q = _querung(X, Y, g[l - 1], a, a, ende)
        if q is None or s[q] - s[a] > 2.0:
            ohne.append(l - 1)
            continue
        # bis zum ersten Hochpunkt des nächsten Buchstabens: höchstens die halbe Strecke
        y = Y[q:ende]
        hoch = next((i for i in range(1, len(y) - 1) if y[i] < y[0] - 0.12 and y[i + 1:i + 4].min(initial=9) > y[i]), len(y) - 1)
        hand = (w.get("grenzen_fest") or [None] * len(w["text"]))[l - 1]
        weg = min(QUERSTRICH[c], 0.5 * (s[q + hoch] - s[q]))
        if hand:
            weg = max(0.1, float(s[min(hand[0], len(s) - 1)] - s[q]))
        g[l] = int(min(np.searchsorted(s[q:ende], s[q] + weg) + q, ende - 1))
        typ[l] = "quer"
    return ohne


def feinlage_messen(woerter, urteil, seiten):
    """Wie weit nach dem Tiefpunkt (Bogenlänge in x-Höhen) sitzen die von Hand gesetzten Trennstriche?
    Ergebnis: {Buchstabe: Abstand}, None = Mittel über alle."""
    je = defaultdict(list)
    for nr, w in enumerate(woerter):
        r = urteil.get(nr)
        if not r or not w.get("ausr") or not any(w.get("grenzen_fest") or []):
            continue
        w = dict(w, text=r["text"], ausr=dict(w["ausr"]))
        punkte_abtrennen(w, seiten[w["seite"]])
        _, _, _, g, typ, s = _bahn(w, r, seiten[w["seite"]])
        for l, zone in enumerate(w["grenzen_fest"]):
            if zone and typ[l + 1] == "tal":
                je[w["text"][l]].append(float(np.clip(s[min(zone[0], len(s) - 1)] - s[g[l + 1]], 0, 0.7)))
    alle = [x for v in je.values() for x in v]
    if len(alle) < 20:
        return {None: 0.0}
    mitte = float(np.median(alle))
    erg = {c: (float(np.median(v)) * len(v) + mitte * 5) / (len(v) + 5) for c, v in je.items()}
    erg[None] = mitte
    return erg


def y_stamm_mitnehmen(text, st, Y, g, typ, s):
    """Endet ein großes Y schon in der Gabel, gehört der Abstrich danach noch dazu: bis kurz hinter den
    Tiefpunkt weiterrücken. Ändert g und typ."""
    for l in range(1, len(g) - 1):
        if text[l - 1] != "Y" or Y[g[l - 1]:g[l]].max() > -0.3:
            continue
        ende = min([int(e) for e in st if e > g[l]] + [g[l + 1]])
        y = Y[g[l]:ende]
        tief = next((i for i in range(1, len(y)) if y[i] > -0.35 and y[i] - y[i:i + 6].min() > 0.02 and y[i] >= y[:i + 1].max()), None)
        if tief is None:
            continue
        g[l] = int(min(np.searchsorted(s[g[l]:ende], s[g[l] + tief] + 0.1) + g[l], ende - 1))
        typ[l] = "quer"       # Schnitt auf dem durchgehenden Verbindungsstrich


def undeutliche(wort):
    """Buchstaben, die richtig, aber leicht zu verwechseln sind: L mit Schlaufe oben (sieht aus wie C).
    Die App nimmt meistens deutlichere Formen."""
    P = np.concatenate([np.array(x, dtype=float).reshape(-1, 2) for x in wort["p"]]) / SKALA
    grenzen = [0] + list(wort["g"]) + [len(P)]
    erg = []
    for i, z in enumerate(wort["t"]):
        y = P[grenzen[i]:grenzen[i + 1], 1]
        if z == "L" and len(y) and y[0] - y.min() > 0.3:
            erg.append(i)
    return erg


def hochlaufende_l(wort):
    """Große L, deren Fuß unten nicht gerade ist, sondern gleich nach oben läuft. Gemessen wird, wie weit die
    Linie 0,25 und 0,4 L-Höhen rechts der Ecke schon gestiegen ist (Anteil der L-Höhe).
    L mit Schlaufe oben fallen ebenfalls weg, sie lesen sich wie C."""
    P = np.concatenate([np.array(x, dtype=float).reshape(-1, 2) for x in wort["p"]]) / SKALA
    grenzen = [0] + list(wort["g"]) + [len(P)]
    schlaufe = undeutliche(wort)
    erg = []
    for i, z in enumerate(wort["t"]):
        a, b = grenzen[i], grenzen[i + 1]
        if z != "L" or b - a < 2:
            continue
        x, y = P[a:, 0], P[a:, 1]
        hoehe = np.ptp(y[:b - a])
        tief = int(np.argmax(y[:b - a]))
        ecke = int(np.argmax(y > y[tief] - 0.12 * hoehe))
        links = x[ecke:tief + 1].min()
        ende = min(len(x), b - a + 60) - 1
        steigung = 0
        for weite in (0.25, 0.4):
            j = next((j for j in range(tief, ende) if x[j] - links >= weite * hoehe), ende)
            steigung += (y[tief] - y[j]) / hoehe
        if i in schlaufe or steigung > 0.34:
            erg.append(i)
    return erg


def _hat_querstrich(zeichen, w, seite, st, X, Y, von, bis):
    """Hat der Buchstabe (Punkte von..bis) einen eigenen, flachen Querstrich in mittlerer Höhe?"""
    oben, unten = {"f": (-1.2, 0.35), "F": (-1.45, -0.2)}.get(zeichen, (-1.5, -0.1))
    schnitte = [von] + [int(e) for e in st if von < e < bis] + [bis]
    teile = [(X[a:b], Y[a:b]) for a, b in zip(schnitte, schnitte[1:])]
    links, rechts = X[von:bis].min() - 0.4, X[von:bis].max() + 0.6
    for i in w["ausr"]["nach"]:
        for teil in seite["striche"][i]["teile"]:
            p = np.array(teil, dtype=float)
            y = (p[:, 1] - w["bl"]) / w["xh"]
            teile.append(((p[:, 0] + w["neigung"] * (p[:, 1] - w["bl"])) / w["xh"], y))
    return any(np.ptp(x) > 0.35 and np.ptp(y) < 0.7 * np.ptp(x) and oben < y.mean() < unten
               and links < x.mean() < rechts for x, y in teile)


def neue_grenzen(w, r, seite, fein):
    """Trennung aus lernen.py in das Segment-Format der Ausrichtung übernehmen. Schnitte an Tiefpunkten
    rücken ein kleines Stück auf den Verbindungsstrich, so wie auf den Trennseiten von Hand markiert."""
    a = w["ausr"]
    st, X, Y, g, typ, s = _bahn(w, r, seite)
    n = len(s)
    ohne = querstrich_mitnehmen(w, r, st, X, Y, g, typ, s)
    for l in range(1, len(g) - 1):
        if typ[l] == "tal":
            ende = int(st[np.searchsorted(st, g[l], side="right")]) - 1
            ende = min(ende, g[l + 1] - 1)
            y = Y[g[l]:ende + 1]
            hoch = g[l] + (int(np.argmax(np.diff(y) > 0.005)) if (np.diff(y) > 0.005).any() else len(y) - 1)
            ziel = s[g[l]] + min(fein.get(w["text"][l - 1], fein[None]), 0.45 * (s[min(hoch, n - 1)] - s[g[l]]))
            g[l] = int(min(np.searchsorted(s[g[l]:ende + 1], ziel) + g[l], ende))
    y_stamm_mitnehmen(w["text"], st, Y, g, typ, s)
    segmente = [{"z": z, "von": g[i], "bis": g[i + 1], "typ_start": typ[i]} for i, z in enumerate(w["text"])]
    noten = [int(round(100 * p)) for p in r["s"]]
    sicher = [int(round(100 * p)) for p in r["m"]]
    for i in ohne:
        if not _hat_querstrich(w["text"][i], w, seite, st, X, Y, g[i], g[i + 1]):
            noten[i] = min(noten[i], OHNE_QUERSTRICH)
    return dict(w, ausr=dict(a, segmente=segmente)), noten, sicher


def dp_vereinfachen(a, tol, pflicht):
    """Douglas-Peucker mit Pflichtpunkten. Gibt Indizes der behaltenen Punkte zurück."""
    n = len(a)
    if n <= 2:
        return list(range(n))
    behalten = np.zeros(n, dtype=bool)
    behalten[0] = behalten[-1] = True
    for p in pflicht:
        if 0 <= p < n:
            behalten[p] = True
    anker = np.flatnonzero(behalten)
    stapel = [(anker[i], anker[i + 1]) for i in range(len(anker) - 1)]
    while stapel:
        i, j = stapel.pop()
        if j - i < 2:
            continue
        p1, p2 = a[i], a[j]
        d = p2 - p1
        L = math.hypot(*d) or 1e-9
        seg = a[i + 1:j]
        abst = np.abs((seg[:, 0] - p1[0]) * d[1] - (seg[:, 1] - p1[1]) * d[0]) / L
        k = int(abst.argmax())
        if abst[k] > tol:
            m = i + 1 + k
            behalten[m] = True
            stapel += [(i, m), (m, j)]
    return list(np.flatnonzero(behalten))


def teile_der_hauptstriche(seite, haupt):
    teile = []
    for i in haupt:
        for teil in seite["striche"][i]["teile"]:
            teile.append(neu_abtasten(np.array(teil, dtype=float), SCHRITT))
    return teile


def wort_exportieren(w, seite, noten, sicher):
    a = w["ausr"]
    xh, bl = w["xh"], w["bl"]
    teile = teile_der_hauptstriche(seite, a["haupt"])
    laengen = [len(t) for t in teile]
    starts = np.cumsum([0] + laengen)
    P = np.concatenate(teile)
    x0 = float(P[:, 0].min())
    # Buchstabengrenzen als Indizes in P (Beginn des Buchstabens j, j = 1..n-1)
    grenzen = [s["von"] for s in a["segmente"][1:]]
    typen = [s["typ_start"] for s in a["segmente"][1:]]
    # Pflichtpunkte je Teil
    pflicht = defaultdict(list)
    for g in grenzen:
        t = int(np.searchsorted(starts, g, side="right") - 1)
        pflicht[t].append(g - starts[t])
    neu_teile, abbildung = [], {}
    zaehler = 0
    for t, teil in enumerate(teile):
        idx = dp_vereinfachen(teil, TOLERANZ, pflicht[t])
        for k, i in enumerate(idx):
            abbildung[starts[t] + i] = zaehler + k
        zaehler += len(idx)
        pts = teil[idx]
        q = np.round(np.stack([(pts[:, 0] - x0) / xh, (pts[:, 1] - bl) / xh], 1) * SKALA).astype(int)
        neu_teile.append(q.flatten().tolist())
    g_idx = [abbildung[g] for g in grenzen]
    typ_code = "".join({"absetzen": "a", "tal": "t", "auf": "t", "quer": "t", "hoch": "h", "ecke": "c"}[t] for t in typen)
    # nachträgliche Striche: Buchstaben zuordnen (nach x-Mitte)
    seg_x = []
    for s in a["segmente"]:
        stueck = P[s["von"]:max(s["bis"], s["von"] + 1)]
        seg_x.append((stueck[:, 0].min(), stueck[:, 0].max()))
    nach = []
    for i in a["nach"]:
        pts = np.array([p for t in seite["striche"][i]["teile"] for p in t], dtype=float)
        cx = (pts[:, 0].min() + pts[:, 0].max()) / 2
        bw = pts[:, 0].max() - pts[:, 0].min()
        bh = pts[:, 1].max() - pts[:, 1].min()
        laenge = float(np.sum(np.hypot(*np.diff(pts, axis=0).T))) if len(pts) > 1 else 0.0
        cy = ((pts[:, 1].min() + pts[:, 1].max()) / 2 - bl) / xh
        zeichen_seg = [s["z"] for s in a["segmente"]]
        punktbuchstaben = [j for j, z in enumerate(zeichen_seg) if z in "ijäöüÄÖÜ:;!?"]

        def abstand(j):   # i-Punkte sitzen oft etwas rechts versetzt (über dem nächsten Buchstaben)
            s0, s1 = seg_x[j]
            return 0 if s0 - 0.25 * xh <= cx <= s1 + 0.7 * xh else min(abs(cx - s0), abs(cx - s1))
        naechster = min(punktbuchstaben, key=lambda j: (abstand(j), abs(cx - seg_x[j][1])), default=None)
        # Art des nachträglichen Strichs: Punkt (i, j, Umlaut; auch als kleiner Haken) oder Querstrich (t, f, A, H ...)
        punkt = laenge < 0.5 * xh and max(bw, bh) < 0.45 * xh
        haken = laenge < 1.6 * xh and max(bw, bh) < 1.1 * xh and cy < -1.0
        if naechster is not None and (punkt or (haken and abstand(naechster) < 0.6 * xh)):
            best = naechster
        else:
            passend = "tfTFEHAZJGß47" if bw > 0.35 * xh and bh < 0.6 * bw else "xkKXYMNVW"
            best, bd = 0, math.inf
            for j, (s0, s1) in enumerate(seg_x):
                dd = 0 if s0 <= cx <= s1 else min(abs(cx - s0), abs(cx - s1))
                if zeichen_seg[j] in passend and dd < 0.9 * xh:
                    dd -= 0.5 * xh
                if dd < bd:
                    best, bd = j, dd
        for teil in seite["striche"][i]["teile"]:
            tp = neu_abtasten(np.array(teil, dtype=float), SCHRITT)
            idx = dp_vereinfachen(tp, TOLERANZ, [])
            tp = tp[idx]
            q = np.round(np.stack([(tp[:, 0] - x0) / xh, (tp[:, 1] - bl) / xh], 1) * SKALA).astype(int)
            nach.append([best, q.flatten().tolist()])
    return {
        "t": w["text"],
        "s": noten,
        "m": sicher,
        "xh": round(xh, 3),
        "nb": round(w["neigung"], 3),
        "sb": round(w["stift"], 2),
        "p": neu_teile,
        "g": g_idx,
        "gt": typ_code,
        "d": nach,
        "src": [w["seite"], w["zeile"], w["pos"]],
    }


def _komponenten(wort):
    """Striche eines exportierten Wortes als Arrays in x-Höhen (Haupt- und Nachstriche)."""
    teile = [np.array(t, dtype=float).reshape(-1, 2) / SKALA for t in wort["p"]]
    teile += [np.array(d[1], dtype=float).reshape(-1, 2) / SKALA for d in wort["d"]]
    return [t for t in teile if len(t)]


def fremdes_entfernen(wort):
    """Punkte und Kommas, die nicht zum Wort gehören (die Texterkennung hat sie nicht gelesen): kleine Striche
    an der Grundlinie, nachträglich gesetzt oder ganz am Ende. Ändert das exportierte Wort."""
    if not wort["t"].isalnum():
        return
    def bleibt(d):
        q = np.array(d[1], dtype=float).reshape(-1, 2) / SKALA
        b, h = np.ptp(q, axis=0)
        if q[:, 1].max() < -0.7 and max(b, h) < 1.3 and wort["t"][d[0]] not in "ijäöüÄÖÜtfTFEHAZJGß47xkKXYMNVWRQ":
            return False                                  # Anführungszeichen oder verirrter Punkt über dem Wort
        flach = b >= 0.5 and h < 0.35 * b                 # Querstrich (f, E ...)
        return (q[:, 1].min() + q[:, 1].max()) / 2 < -0.35 or max(b, h) > 0.7 or flach or wort["t"][d[0]] in "QkKRxX"
    P = np.concatenate([np.array(x, dtype=float).reshape(-1, 2) for x in wort["p"]]) / SKALA
    grenzen = [0] + list(wort["g"]) + [len(P)]
    def weit_weg(d):
        # i-Punkt weit neben seinem Buchstaben, obwohl dieser schon einen hat (Anführungszeichen, Apostroph)
        q = np.array(d[1], dtype=float).reshape(-1, 2)[:, 0] / SKALA
        x = P[grenzen[d[0]]:grenzen[d[0] + 1], 0]
        return q.min() - x.max() > 1.2 and sum(e[0] == d[0] for e in wort["d"]) > 1
    wort["d"] = [d for d in wort["d"] if bleibt(d) and not weit_weg(d)]
    while len(wort["p"]) > 1:
        q = np.array(wort["p"][-1], dtype=float).reshape(-1, 2) / SKALA
        rest = np.concatenate([np.array(x, dtype=float).reshape(-1, 2) for x in wort["p"][:-1]]) / SKALA
        b, h = np.ptp(q, axis=0)
        punkt = b < 0.55 and h < 0.9 and (q[:, 1].min() + q[:, 1].max()) / 2 > -0.4 and q[:, 1].max() > -0.1
        if not punkt or q[:, 0].min() < rest[:, 0].max() - 0.25 or (wort["g"] and wort["g"][-1] >= len(rest) - 3):
            break
        wort["p"].pop()


def groesste_luecke(wort):
    """Größte waagerechte Lücke zwischen den Strichen eines exportierten Wortes (x-Höhen)."""
    b = sorted((k[:, 0].min(), k[:, 0].max()) for k in _komponenten(wort))
    ende, luecke = b[0][1], 0.0
    for x0, x1 in b[1:]:
        luecke, ende = max(luecke, x0 - ende), max(ende, x1)
    return luecke


def zeichen_plausibel(wort):
    """Grobe Formprüfung für Satzzeichen und Symbole (unvollständige Proben aussortieren)."""
    t = wort["t"]
    k = _komponenten(wort)
    if not k:
        return False
    alle = np.concatenate(k)
    b = alle[:, 0].max() - alle[:, 0].min()
    h = alle[:, 1].max() - alle[:, 1].min()
    ext = [(c[:, 0].max() - c[:, 0].min(), c[:, 1].max() - c[:, 1].min(), c[:, 1].mean()) for c in k]
    if t == ".":
        return b < 0.4 and h < 0.4 and abs(alle[:, 1].mean()) < 0.35
    if t == ",":
        return alle[:, 1].max() > 0.12 and alle[:, 1].min() > -0.45 and 0.2 < h < 1.3
    if t in ":;":
        if len(k) != 2:
            return False
        oben, unten = sorted(ext, key=lambda e: e[2])
        return unten[2] - oben[2] > 0.25 and -1.0 < unten[2] < 0.4 and oben[0] < 0.45 and oben[2] > -2.2
    if t == "-":
        return h < 0.4 and 0.3 < b < 2.2 and -1.6 < alle[:, 1].mean() < 0.2
    oben, unten = alle[:, 1].min(), alle[:, 1].max()
    mitte = (oben + unten) / 2
    if (t in SYMBOLE or t == "/") and not (-1.5 < mitte < 0.15 and unten < 0.9):
        return False       # sitzt nicht auf seiner Zeile (falsche Grundlinie oder falsch gelesen)
    if t == "=":
        flach = [e for e in ext if e[1] < 0.35 and e[0] > 0.4]
        return len(k) == 2 and len(flach) == 2 and abs(flach[0][2] - flach[1][2]) > 0.12 \
            and min(e[0] for e in flach) > 0.55 * max(e[0] for e in flach)
    if t == "→":
        schaft = sum(e[0] > 0.55 and e[1] < 0.4 for e in ext)
        return 0.9 < b < 4 and 0.35 < h < 2.2 and schaft == 1 and len(k) == 2
    if t == "⇒":
        return b > 0.9 and 0.5 < h < 2.2 and len(k) >= 2
    if t == "↳":
        return h > 0.5 and b > 0.7 and len(k) >= 2
    if t == "+":
        return len(k) == 2 and 0.6 < h < 2.5 and b > 0.5
    if t in "&%€":
        return h > 0.9 and b > 0.5 and -0.3 < unten < 0.45 and (t != "%" or len(k) >= 2)
    if t == "/":
        return h > 0.9
    if t in "<>":
        return 0.4 < h < 1.8 and b > 0.4
    if t in "↑↓":
        return False       # in den Notizen bisher nur Fehllesungen
    if t in "#~*":
        return b > 0.6 and (t == "~" or len(k) >= 3) and (t != "~" or h < 0.6 and len(k) == 1)
    if t in "!?":
        return h > 0.6 and len(k) >= 2
    if t in "()":
        return h > 0.9
    if t == '"':
        return len(k) == 2 and alle[:, 1].max() < -0.2
    return True


def quantile(werte, n=21):
    werte = np.asarray(werte, dtype=float)
    if len(werte) == 0:
        return []
    return np.round(np.quantile(werte, np.linspace(0, 1, n)), 4).tolist()


def statistiken(woerter, seiten):
    """Layout-Statistiken aus allen Wörtern (auch nicht ausgerichteten)."""
    zeilen = defaultdict(list)
    for w in woerter:
        zeilen[(w["seite"], w["zeile"])].append(w)
    st = {}
    schmal = [z for z in zeilen.values() if z[0]["vorlage"] == "liniert" and abs(z[0]["abstand"] - 17.865) < 0.1]
    zeilen_xh, wort_xh_rel, zeilen_off, wort_off, steig, abst, satz_abst = [], [], [], [], [], [], []
    start_x, ende_x, neig_z, neig_w = [], [], [], []
    for z in schmal:
        z = sorted(z, key=lambda w: w["bbox"][0])
        normal = [w for w in z if w["stift"] < 1.1]
        if len(normal) < 2:
            continue
        xh_z = float(np.median([w["xh"] for w in normal]))
        zeilen_xh.append(xh_z)
        for w in normal:
            wort_xh_rel.append(math.log(w["xh"] / xh_z))
        if z[0]["linie"] is not None:
            bls = np.array([w["bl"] for w in normal])
            xs = np.array([(w["bbox"][0] + w["bbox"][2]) / 2 for w in normal])
            off = float(np.median(bls)) - z[0]["linie"]
            if abs(off) < 0.6 * 17.865:
                zeilen_off.append(off / xh_z)
                if len(normal) >= 4 and xs.max() - xs.min() > 100:
                    b, a0 = np.polyfit(xs, bls, 1)
                    steig.append(b * 100 / xh_z)   # x-Höhen pro 100 pt
                    rest = bls - (a0 + b * xs)
                else:
                    rest = bls - np.median(bls)
                wort_off += (rest / xh_z).tolist()
        for v, n in zip(z, z[1:]):
            g = (n["bbox"][0] - v["bbox"][2])
            # Wortabstand aus echten Strichgrenzen
            gl = (min_x(n, seiten) - max_x(v, seiten)) / xh_z
            if n["text"] in (",", ".", ":", ";", "!", "?") if "text" in n else False:
                satz_abst.append(gl)
            elif v.get("text", "").isalpha() and n.get("text", "").isalpha():
                if -0.5 < gl < 5:
                    abst.append(gl)
            del g
        start_x.append(min_x(z[0], seiten))
        ende_x.append(max_x(z[-1], seiten))
        neig_z.append(z[0]["zeile_neigung"])
        for w in normal:
            if w.get("neigung_gewicht", 0) > 3 * w["xh"]:
                neig_w.append(w["neigung_wort"] - w["zeile_neigung"])
    st["liniert_schmal"] = {
        "abstand": 17.865,
        "xh_median": float(np.median(zeilen_xh)),
        "xh_zeile_logsd": float(np.std(np.log(np.array(zeilen_xh) / np.median(zeilen_xh)))),
        "xh_wort_logsd": float(np.std(wort_xh_rel)),
        "grundlinie_zeile_q": quantile(zeilen_off),
        "grundlinie_wort_sd": float(np.std(np.clip(wort_off, -1.5, 1.5))),
        "grundlinie_wort_q": quantile(wort_off),
        "steigung_q": quantile(np.clip(steig, -1, 1)),
        "wortabstand_q": quantile(abst),
        "satzzeichen_abstand_q": quantile(satz_abst),
        "zeilenstart_x_q": quantile(start_x),
        "zeilenende_x_q": quantile(ende_x),
        "neigung_zeile_q": quantile(neig_z),
        "neigung_wort_sd": float(np.std(np.clip(neig_w, -0.5, 0.5))),
    }
    # Überschriften (dickerer Stift)
    ue = [w for w in woerter if w["stift"] >= 1.1]
    normal_xh = {}
    for (s, zn), z in zeilen.items():
        n = [w["xh"] for w in z if w["stift"] < 1.1]
        if n:
            normal_xh[s] = normal_xh.get(s, []) + n
    rel = []
    for w in ue:
        if w["seite"] in normal_xh:
            rel.append(w["xh"] / float(np.median(normal_xh[w["seite"]])))
    st["ueberschrift_xh_faktor"] = float(np.median(rel)) if rel else 1.15
    # Karo: Zeilenabstand der Schrift
    karo = defaultdict(list)
    for (s, zn), z in zeilen.items():
        if z[0]["vorlage"] == "kariert":
            karo[s].append((float(np.median([w["bl"] for w in z])), float(np.median([w["xh"] for w in z]))))
    pitches, kxh = [], []
    for s, liste in karo.items():
        liste.sort()
        bls = np.array([b for b, _ in liste])
        d = np.diff(bls)
        pitches += d[(d > 8) & (d < 40)].tolist()
        kxh += [x for _, x in liste]
    st["kariert"] = {"zeilenabstand_q": quantile(pitches), "xh_median": float(np.median(kxh)) if kxh else 5.2}
    return st


_MINMAX = {}


def _xs(w, seiten):
    key = (w["seite"], tuple(w["ids"]))
    if key not in _MINMAX:
        s = seiten[w["seite"]]
        xs = [p[0] for i in w["ids"] for t in s["striche"][i]["teile"] for p in t]
        _MINMAX[key] = (min(xs), max(xs))
    return _MINMAX[key]


def min_x(w, seiten):
    return _xs(w, seiten)[0]


def max_x(w, seiten):
    return _xs(w, seiten)[1]


def unterstriche_sammeln(woerter, seiten):
    """Unterstriche normiert: x von 0..1 über die Länge, y in x-Höhen ab Grundlinie;
    dazu Überstand links/rechts relativ zur Textbreite (in x-Höhen).
    Gesucht wird direkt in allen Strichen: lang, flach, fast gerade, mit Text darüber."""
    from gemeinsam import bogenlaenge
    erg = []
    pro_seite = defaultdict(list)
    for w in woerter:
        pro_seite[w["seite"]].append(w)
    for sn, ws in pro_seite.items():
        s = seiten[sn]
        in_wort = {i for w in ws for i in (w["ausr"]["haupt"] + w["ausr"]["nach"] if w.get("ausr") else [])}
        for st in s["striche"]:
            if st["id"] in in_wort:
                continue
            pts = np.array([p for t in st["teile"] for p in t], dtype=float)
            ux0, uy0, ux1, uy1 = pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()
            L = bogenlaenge(st)
            if not (ux1 - ux0 > 20 and uy1 - uy0 < 0.2 * (ux1 - ux0) and L < 1.25 * (ux1 - ux0)):
                continue
            uy = float(np.median(pts[:, 1]))
            z = [v for v in ws if uy - 2.2 * v["xh"] < v["bl"] < uy + 0.15 * v["xh"]
                 and max_x(v, seiten) > ux0 - 3 and min_x(v, seiten) < ux1 + 3 and v["ids"] != [st["id"]]]
            if not z:
                continue
            if pts[0, 0] > pts[-1, 0]:
                pts = pts[::-1]
            w = max(z, key=lambda v: v["bl"])

            def text_x(v):
                ids = v["ausr"]["haupt"] if v.get("ausr") else [i for i in v["ids"] if i != st["id"]]
                xs = [p[0] for i in ids for t in s["striche"][i]["teile"] for p in t]
                return (min(xs), max(xs)) if xs else (None, None)
            ex = [text_x(v) for v in z]
            ex = [e for e in ex if e[0] is not None]
            if not ex:
                continue
            tx0 = min(e[0] for e in ex)
            tx1 = max(e[1] for e in ex)
            if (tx0 - ux0) / w["xh"] > 3 or (ux1 - tx1) / w["xh"] > 3 or tx1 - tx0 < 2 * w["xh"]:
                continue  # Trennlinie o. Ä., kein Unterstrich
            xh = w["xh"]
            i = st["id"]
            L = ux1 - ux0
            if L < 3 * xh:
                continue
            q = neu_abtasten(pts, SCHRITT)
            idx = dp_vereinfachen(q, TOLERANZ, [])
            q = q[idx]
            norm = np.stack([(q[:, 0] - ux0) / L, (q[:, 1] - w["bl"]) / xh], 1)
            erg.append({
                "p": np.round(norm * SKALA).astype(int).flatten().tolist(),
                "links": round((tx0 - ux0) / xh, 3),
                "rechts": round((ux1 - tx1) / xh, 3),
                "dick": s["striche"][i]["breite"] >= 1.1,
                "sb": s["striche"][i]["breite"],
            })
    return erg


def anfangszeichen_sammeln(woerter, seiten):
    """Anführungszeichen unten („): Die Texterkennung liest sie nicht. Gesucht werden zwei kurze, steile Striche
    dicht nebeneinander an der Grundlinie, kurz vor einem Wort und in keinem anderen Wort verwendet."""
    erg = []
    pro_seite = defaultdict(list)
    for w in woerter:
        if w.get("xh"):
            pro_seite[w["seite"]].append(w)
    for sn, ws in sorted(pro_seite.items()):
        belegt = {i for w in ws if any(c.isalnum() for c in w.get("text") or "")
                  for i in ((w["ausr"]["haupt"] + w["ausr"]["nach"]) if w.get("ausr") else [])}
        kurz = []
        for st in seiten[sn]["striche"]:
            if st["id"] in belegt or len(st["teile"]) != 1:
                continue
            q = np.array(st["teile"][0], dtype=float)
            if len(q) < 2:
                continue
            bx, by = np.ptp(q[:, 0]), np.ptp(q[:, 1])
            oben, unten = q[np.argmin(q[:, 1])], q[np.argmax(q[:, 1])]
            if 1.5 < by < 6.5 and bx < by and oben[0] >= unten[0] - 0.3 and by > 0.64 * np.hypot(*np.diff(q, axis=0).T).sum():
                kurz.append((st["id"], q, st["breite"]))
        for i, a, breite in kurz:
            for j, b, _ in kurz:
                abstand = b[:, 0].mean() - a[:, 0].mean()
                if i == j or not 1.0 < abstand < 4.5 or abs(a[:, 1].mean() - b[:, 1].mean()) > 1.8:
                    continue
                if not 0.5 < np.ptp(a[:, 1]) / np.ptp(b[:, 1]) < 2:
                    continue
                ym = (a[:, 1].mean() + b[:, 1].mean()) / 2
                rechts = b[:, 0].max()
                danach = [w for w in ws if len(w.get("text") or "") > 1 and w["text"][0].isalpha()
                          and -0.6 < (w["bbox"][0] - rechts) / w["xh"] < 1.8 and -0.15 < (ym - w["bl"]) / w["xh"] < 0.55]
                if not danach:
                    continue
                w = min(danach, key=lambda w: abs(ym - w["bl"]))
                xh, x0 = w["xh"], min(a[:, 0].min(), b[:, 0].min())
                teile = []
                for q in (a, b):
                    q = neu_abtasten(q, SCHRITT)
                    q = q[dp_vereinfachen(q, TOLERANZ, [])]
                    teile.append(np.round(np.stack([(q[:, 0] - x0) / xh, (q[:, 1] - w["bl"]) / xh], 1) * SKALA).astype(int).flatten().tolist())
                erg.append({"t": "„", "s": [90], "m": [], "xh": round(xh, 3), "nb": round(w["neigung"], 3), "sb": round(breite, 2),
                            "p": teile, "g": [], "gt": "", "d": [], "src": [sn, w["zeile"], w["pos"]]})
    return erg


def main():
    args = sys.argv[1:]
    name = args.pop(args.index("--name") + 1) if "--name" in args else "ohne Namen"
    seiten_pfad, ausr_pfad, ziel, *modelle = [a for a in args if a != "--name"]
    seiten = json.load(open(seiten_pfad))
    woerter = json.load(open(ausr_pfad))["woerter"]
    urteil = {}
    for m in modelle:
        d = pickle.load(open(m, "rb"))
        urteil.update({nr: r for nr, r in zip(d["schluessel"], d["ergebnis"]) if r})
    fein = feinlage_messen(woerter, urteil, seiten)
    print("Feinlage der Schnitte (x-Höhen nach dem Tiefpunkt):",
          " ".join(f"{c or 'alle'}:{v:.2f}" for c, v in sorted(fein.items(), key=lambda x: str(x[0]))), file=sys.stderr)
    # wie oft kommt jedes Zeichen sauber vor?
    haeufig = Counter(c for nr, r in urteil.items() for c, p in zip(r["text"], r["s"]) if p > 0.8)
    paket_woerter, grund, reserve = [], Counter(), []
    for nr, w in enumerate(woerter):
        if not w.get("ausr"):
            continue
        r = urteil.get(nr)
        if r:
            w = dict(w, text=r["text"])   # ggf. berichtigte Beschriftung
        t = w["text"]
        punkte_abtrennen(w, seiten[w["seite"]])
        einzel = len(t) == 1 or all(c in SYMBOLE or c in SATZZEICHEN for c in t)
        if r is None:
            if len(t) > 1 or not einzel:
                grund["nicht beurteilt"] += 1
                continue
            n = sum(len(x) for x in teile_der_hauptstriche(seiten[w["seite"]], w["ausr"]["haupt"]))
            w2 = dict(w, ausr=dict(w["ausr"], segmente=[{"z": t, "von": 0, "bis": n, "typ_start": "start"}]))
            noten, sicher = [50], []
        else:
            w2, noten, sicher = neue_grenzen(w, r, seiten[w["seite"]], fein)
            selten = any(haeufig[c] < SELTEN for c in t)
            lp, sm = r["lp"] / len(t), float(np.mean(noten))
            if not einzel and (lp < LP_MIN * (2 if selten else 1) or (sm < S_MITTEL_MIN and not selten)):
                grund["nicht sauber lesbar"] += 1
                reserve.append((w["quelle_text"] == "vorgabe", lp, nr, w2, noten, sicher))
                continue
            if einzel and t.isalnum() and lp < -2.5:
                grund["Einzelzeichen unklar"] += 1
                continue
        if any(not (c.isalpha() or c in "0123456789" or c in SYMBOLE or c in SATZZEICHEN) for c in t):
            grund["unbekanntes Zeichen"] += 1   # Texterkennung hat eine Zeichnung gelesen
            continue
        if einzel and not t.isalnum() and w["quelle_text"] == "vorgabe":
            noten = [max(n, 90) for n in noten]   # steht sicher da, auch wenn das Modell das Zeichen kaum kennt
        elif all(c in SYMBOLE for c in t):
            noten = [max(n, 50) for n in noten]
        ex = wort_exportieren(w2, seiten[w["seite"]], noten, sicher)
        fremdes_entfernen(ex)
        for i in hochlaufende_l(ex):
            ex["s"][i] = 0   # Note 0: weder das L noch das ganze Wort noch der Übergang wird verwendet
        if undeutliche(ex):
            ex["u"] = undeutliche(ex)
        if t.isdigit() and len(t) > 1 and groesste_luecke(ex) > 0.95:
            grund["Zahl mit Lücke"] += 1   # mehrere Zahlen als eine gelesen
            continue
        mit_punkt = {d[0] for d in ex["d"]}
        if any(z in "ijäöüÄÖÜ" and i not in mit_punkt for i, z in enumerate(t)):
            grund["Punkt fehlt"] += 1
            continue
        if einzel and not zeichen_plausibel(ex):
            grund["Zeichen unplausibel"] += 1
            continue
        paket_woerter.append(ex)
    # Kein Zeichen darf ganz verloren gehen: fehlende aus den besten aussortierten Wörtern ergänzen
    vorhanden = {c for w in paket_woerter for c in w["t"]}
    reserve.sort(key=lambda x: x[:3], reverse=True)
    for z in sorted({c for x in reserve for c in x[3]["text"]} - vorhanden):
        beste = [x for x in reserve if z in x[3]["text"]][:3]
        for _, _, _, w2, noten, sicher in beste:
            paket_woerter.append(wort_exportieren(w2, seiten[w2["seite"]], noten, sicher))
        print("ergänzt für", z, [x[3]["text"] for x in beste], file=sys.stderr)
    unten = anfangszeichen_sammeln(woerter, seiten)
    print(len(unten), "Anführungszeichen unten", file=sys.stderr)
    paket_woerter += unten
    st = statistiken(woerter, seiten)
    ul = unterstriche_sammeln(woerter, seiten)
    paket = {
        "version": 2,          # Format
        "stand": {"name": name, "datum": date.today().strftime("%d.%m.%Y")},   # zeigt die App an
        "skala": SKALA,
        "stift": {"farbe": "#03468F", "breite_pt": 0.992},
        "statistik": st,
        "unterstriche": ul,
        "woerter": paket_woerter,
    }
    roh = json.dumps(paket, ensure_ascii=False, separators=(",", ":")).encode()
    with gzip.open(ziel, "wb", compresslevel=9) as f:
        f.write(roh)
    zeichen = sorted({c for w in paket_woerter for c in w["t"]})
    print(f"{len(paket_woerter)} Wörter im Paket, verworfen: {dict(grund)}, {len(ul)} Unterstriche,",
          f"{len(roh) / 1e6:.1f} MB roh", file=sys.stderr)
    print("Zeichen:", "".join(zeichen), file=sys.stderr)
    print(json.dumps(st, indent=1)[:3000], file=sys.stderr)


if __name__ == "__main__":
    main()
