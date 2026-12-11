"""Gemeinsame Hilfsfunktionen der Aufbereitung."""
import math

import numpy as np


def strich_punkte(strich):
    """Alle Punkte eines Strichs als (N,2)-Array (Teilpfade aneinandergehängt)."""
    pts = [p for t in strich["teile"] for p in t]
    return np.array(pts, dtype=float)


def bbox(pts):
    return pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()


def bogenlaenge(strich):
    L = 0.0
    for t in strich["teile"]:
        a = np.array(t, dtype=float)
        if len(a) > 1:
            L += float(np.sqrt((np.diff(a, axis=0) ** 2).sum(1)).sum())
    return L


def neu_abtasten(a, schritt):
    """Polylinie in gleichmäßigen Abständen neu abtasten."""
    if len(a) < 2:
        return a.copy()
    seg = np.sqrt((np.diff(a, axis=0) ** 2).sum(1))
    s = np.concatenate([[0], np.cumsum(seg)])
    if s[-1] < 1e-9:
        return a[:1].copy()
    n = max(2, int(math.ceil(s[-1] / schritt)) + 1)
    t = np.linspace(0, s[-1], n)
    return np.stack([np.interp(t, s, a[:, 0]), np.interp(t, s, a[:, 1])], 1)


def lokale_extreme(a, prominenz):
    """Lokale Tiefpunkte (max y) und Hochpunkte (min y) entlang einer Polylinie.
    Gibt zwei Listen von (x, y) zurück. prominenz in pt."""
    unten, oben = [], []
    if len(a) < 3:
        return unten, oben
    y = a[:, 1]
    # Richtungswechsel mit Mindesthub (Hysterese)
    richtung = 0
    ext_i = 0
    for i in range(1, len(a)):
        if richtung >= 0:
            if y[i] > y[ext_i]:
                ext_i = i if richtung == 1 or y[i] > y[ext_i] else ext_i
                richtung = 1 if y[i] - y[0] > 0 or richtung == 1 else richtung
            if richtung == 1 and y[ext_i] - y[i] > prominenz:
                unten.append(tuple(a[ext_i])); ext_i = i; richtung = -1
                continue
        if richtung <= 0:
            if y[i] < y[ext_i]:
                ext_i = i
                richtung = -1 if y[0] - y[i] > 0 or richtung == -1 else richtung
            if richtung == -1 and y[i] - y[ext_i] > prominenz:
                oben.append(tuple(a[ext_i])); ext_i = i; richtung = 1
    if richtung == 1:
        unten.append(tuple(a[ext_i]))
    elif richtung == -1:
        oben.append(tuple(a[ext_i]))
    return unten, oben
