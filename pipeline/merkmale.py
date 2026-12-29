"""Schnittkandidaten und Segment-Merkmale für das lernende Buchstabenmodell (lernen.py).

Bahn eines Wortes in x-Höhen: X entschrägt, Y ab Grundlinie (nach unten positiv).
Kandidaten: Absetzstellen, alle Tiefpunkte (auch die hohen Durchhänge nach o, v, w, b, r),
Hochpunkte, scharfe Ecken und die Stelle, an der ein Aufstrich aus der Unterlänge die Grundlinie
wieder verlassen hat (dort endet z. B. das g nach seiner Schleife).
"""
import numpy as np

from gemeinsam import neu_abtasten

SCHRITT = 0.25
K_SPANNE = 18          # höchstens so viele Kandidaten je Buchstabe
N_FORM = 20            # Formpunkte je Segment
N_KONTEXT = 3
AUF_HOEHE = -0.25      # Höhe (x-Höhen, nach oben negativ) des Schnitts nach einer Schleife unter der Grundlinie
MAX_BREITE = 3.6       # x-Höhen
D_MERKMAL = 2 * N_FORM + 4 * N_KONTEXT + 4 + 7


def zickzack(y, schwelle):
    """Indizes der Tief- (lokale Maxima von y) und Hochpunkte mit Mindest-Prominenz."""
    erg = []
    if len(y) < 3:
        return erg
    richtung, i_min, i_max = 0, 0, 0
    for i in range(1, len(y)):
        if y[i] > y[i_max]:
            i_max = i
        if y[i] < y[i_min]:
            i_min = i
        if richtung >= 0 and y[i_max] - y[i] > schwelle:
            if richtung == 1:
                erg.append((i_max, "tal"))
            richtung, i_min = -1, i
        elif richtung <= 0 and y[i] - y[i_min] > schwelle:
            if richtung == -1:
                erg.append((i_min, "hoch"))
            richtung, i_max = 1, i
    return erg


def bahn_und_kandidaten(seite, haupt, bl, xh, neigung):
    """P (pt), starts (Beginn jedes Strichs), Kandidaten [(Index, Typ)] ohne Anfang/Ende."""
    teile = [neu_abtasten(np.array(t, dtype=float), SCHRITT)
             for i in haupt for t in seite["striche"][i]["teile"]]
    P = np.concatenate(teile)
    starts = np.cumsum([0] + [len(t) for t in teile])
    X = (P[:, 0] + neigung * (P[:, 1] - bl)) / xh
    Y = (P[:, 1] - bl) / xh
    kand = []
    nah = max(2, int(0.13 * xh / SCHRITT))
    for a, b in zip(starts[:-1], starts[1:]):
        if a > 0:
            kand.append((int(a), "absetzen"))
        if b - a < 6:
            continue
        x, y = X[a:b], Y[a:b]
        ex = [(i, t) for i, t in zickzack(y, 0.035) if 2 <= i < b - a - 2]
        ex = [(i, t) for i, t in ex if t == "tal" and y[i] > -1.5 or t == "hoch" and -1.5 < y[i] < 0.2]
        belegt = [i for i, _ in ex]
        # scharfe Ecken
        w = nah
        if b - a > 2 * w + 2:
            i = np.arange(w, b - a - w)
            v1 = np.stack([x[i] - x[i - w], y[i] - y[i - w]], 1)
            v2 = np.stack([x[i + w] - x[i], y[i + w] - y[i]], 1)
            c = (v1 * v2).sum(1) / (np.linalg.norm(v1, axis=1) * np.linalg.norm(v2, axis=1) + 1e-9)
            wk = np.arccos(np.clip(c, -1, 1))
            for j in np.argsort(-wk):
                if wk[j] < np.radians(50):
                    break
                if all(abs(i[j] - q) > nah for q in belegt) and -1.5 < y[i[j]] < 0.3:
                    belegt.append(int(i[j]))
                    ex.append((int(i[j]), "ecke"))
        # Aufstrich aus der Unterlänge (g, j, y, G, J): Ende der Schleife knapp über der Grundlinie
        grenzen = [i for i, k in zickzack(y, 0.035)] + [b - a - 1]
        for (i, k), ende in zip(zickzack(y, 0.035), grenzen[1:]):
            if k == "tal" and y[i] > 0.4 and y[ende] < AUF_HOEHE - 0.1:
                j = i + int(np.argmax(y[i:ende + 1] <= AUF_HOEHE))
                if all(abs(j - q) > 2 for q in belegt) and 2 <= j < b - a - 2:
                    ex.append((j, "auf"))
        kand += [(int(a + i), t) for i, t in ex]
    kand.sort()
    return P, starts, X, Y, kand


def punkte_oben(seite, nach, bl, xh, neigung):
    """Nachträgliche Striche: [(Mitte x, Mitte y, ist_punkt)] in x-Höhen, entschrägt."""
    erg = []
    for i in nach:
        p = np.array([q for t in seite["striche"][i]["teile"] for q in t], dtype=float)
        x = (p[:, 0] + neigung * (p[:, 1] - bl)) / xh
        y = (p[:, 1] - bl) / xh
        klein = max(np.ptp(x), np.ptp(y)) < 0.6
        erg.append((float((x.min() + x.max()) / 2), float((y.min() + y.max()) / 2), klein))
    return erg


def wort_merkmale(starts, X, Y, kand, oben):
    """Merkmalstensor F [M, K, D], Maske [M, K] (Segment endet bei Kandidat b, beginnt bei b-1-k),
    Kandidatenhöhe und -typ."""
    pos = np.array([0] + [k[0] for k in kand] + [len(X)])
    typ = ["start"] + [k[1] for k in kand] + ["ende"]
    M = len(pos)
    ist_start = np.zeros(len(X), dtype=bool)
    ist_start[starts[1:-1]] = True
    d = np.hypot(np.diff(X), np.diff(Y))
    d[ist_start[1:]] = 0
    s = np.concatenate([[0.0], np.cumsum(d)])
    strich = np.cumsum(ist_start)
    offen = np.array([t in ("start", "absetzen", "ende") for t in typ])
    F = np.zeros((M, K_SPANNE, D_MERKMAL), dtype=np.float32)
    maske = np.zeros((M, K_SPANNE), dtype=bool)
    t_lin = np.linspace(0, 1, N_FORM)
    kon = np.arange(1, N_KONTEXT + 1) * 0.18
    for b in range(1, M):
        for k in range(min(K_SPANNE, b)):
            a = b - 1 - k
            i0, i1 = pos[a], pos[b]
            # an verbundenen Grenzen gehört der Schnittpunkt zu beiden Teilen
            ende = i1 if (not offen[b]) else i1 - 1
            if ende - i0 < 1:
                continue
            xs, ys, ss = X[i0:ende + 1], Y[i0:ende + 1], s[i0:ende + 1]
            if np.ptp(xs) > MAX_BREITE or ss[-1] - ss[0] < 0.05:
                continue
            t = ss[0] + t_lin * (ss[-1] - ss[0])
            fx, fy = np.interp(t, ss, xs) - xs[0], np.interp(t, ss, ys)
            f = [fx, fy]
            if offen[a]:
                f.append(np.zeros(2 * N_KONTEXT))
            else:
                j0 = starts[np.searchsorted(starts, i0, side="right") - 1]
                q = np.maximum(ss[0] - kon, s[j0])
                f += [np.interp(q, s[j0:i0 + 1], X[j0:i0 + 1]) - xs[0], np.interp(q, s[j0:i0 + 1], Y[j0:i0 + 1]) - ys[0]]
            if offen[b]:
                f.append(np.zeros(2 * N_KONTEXT))
            else:
                j1 = starts[np.searchsorted(starts, ende, side="right")] - 1
                q = np.minimum(ss[-1] + kon, s[j1])
                f += [np.interp(q, s[ende:j1 + 1], X[ende:j1 + 1]) - xs[-1], np.interp(q, s[ende:j1 + 1], Y[ende:j1 + 1]) - ys[-1]]
            lo, hi = xs.min(), xs.max()
            pk = sum(1 for o in oben if o[2] and lo - 0.15 <= o[0] <= hi + 0.35)
            bk = sum(1 for o in oben if not o[2] and lo - 0.3 <= o[0] <= hi + 0.3)
            f.append([typ[a] == "start", typ[a] == "absetzen", typ[b] == "ende", typ[b] == "absetzen",
                      hi - lo, -ys.min(), ys.max(), strich[max(i0, i1 - 1)] - strich[i0],
                      (ss[-1] - ss[0]) / 4, min(pk, 3), min(bk, 2)])
            F[b, k] = np.concatenate([np.asarray(v, dtype=np.float32) for v in f])
            maske[b, k] = True
    hoehe = np.array([Y[min(p, len(Y) - 1)] for p in pos], dtype=np.float32)
    return F, maske, pos, typ, hoehe


def punkte_abtrennen(w, seite):
    """i- und Umlautpunkte, die als Hauptstrich zählen (rechts versetzt, zwischen zwei Buchstaben
    geschrieben), zu den nachträglichen Strichen verschieben. Ändert w["ausr"]."""
    a = w["ausr"]
    if not any(c in "ijäöüÄÖÜ" for c in w["text"]):
        return
    haupt, nach = [], list(a["nach"])
    for i in a["haupt"]:
        p = np.array([q for t in seite["striche"][i]["teile"] for q in t], dtype=float)
        b, h = np.ptp(p[:, 0]) / w["xh"], np.ptp(p[:, 1]) / w["xh"]
        laenge = np.hypot(*np.diff(p, axis=0).T).sum() / w["xh"] if len(p) > 1 else 0.0
        oben = (p[:, 1].max() - w["bl"]) / w["xh"] < -0.8
        (nach if haupt and oben and b < 0.8 and h < 0.7 and laenge < 1.4 else haupt).append(i)
    a["haupt"], a["nach"] = haupt, sorted(nach)
