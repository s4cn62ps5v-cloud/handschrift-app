"""Schritt 2: Wörter bilden, Grundlinie/Schrifthöhe schätzen und jeden Buchstaben
den Strichen zuordnen (auch innerhalb verbundener Striche).

Aufruf: python3 ausrichten.py seiten.json ausgabe.json [--probe probe_text.json]

Idee: Die Hauptstriche eines Wortes werden in Schreibreihenfolge zu einer Bahn
zusammengesetzt. Mögliche Schnittstellen sind Stiftabsetzer, Täler an der Grundlinie
und Hochpunkte an der Mittellinie. Eine dynamische Programmierung legt die
Buchstabengrenzen so auf diese Schnittstellen, dass Breite, Ober-/Unterlängen,
Absetzer und die Form jedes Buchstabens am besten zu den Buchstabenmodellen passen.
Die Modelle werden in mehreren Runden aus den eigenen Daten gelernt (EM-Verfahren).
"""
import hashlib
import json
import math
import sys
import unicodedata
from collections import Counter, defaultdict
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from gemeinsam import bbox, bogenlaenge, lokale_extreme, neu_abtasten  # noqa: E402

SCHRITT = 0.25  # Abtastschritt der Bahn in pt

OBERLAENGE = set("bdfhklt" + "ß" + "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ" + "0123456789" + "()[]/!?§%&")
UNTERLAENGE = set("fgjpqyß,;()[]")
ZUSATZ_ABSETZER = set("ABEFHKMNTXYZÄÖÜxktf4%=+§&")  # Zeichen, die oft mehrere Striche haben
SATZZEICHEN = set(".,:;!?-()[]\"'„“‚‘/")
SYMBOLE = set("↳→⇒↑↓=+&%§€°²<>*~#")


# ---------------------------------------------------------------------------
# Zuordnung der Striche zu OCR-Wörtern
# ---------------------------------------------------------------------------

def strich_infos(seite):
    infos = []
    for st in seite["striche"]:
        pts = np.array([p for t in st["teile"] for p in t], dtype=float)
        x0, y0, x1, y1 = bbox(pts)
        infos.append({"bbox": (x0, y0, x1, y1), "laenge": bogenlaenge(st), "n": len(pts)})
    return infos


def striche_zu_woertern(seite, infos):
    ws = seite["ocr"]
    zu = defaultdict(list)
    for st, inf in zip(seite["striche"], infos):
        x0, y0, x1, y1 = inf["bbox"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        best, bo = None, 0.0
        for i, w in enumerate(ws):
            b = w["bbox"]
            if b[0] - 1.5 <= cx <= b[2] + 1.5 and b[1] - 3 <= cy <= b[3] + 3:
                ox = max(0.0, min(x1, b[2]) - max(x0, b[0])) + 0.01
                oy = max(0.0, min(y1, b[3]) - max(y0, b[1])) + 0.01
                if ox * oy > bo:
                    bo, best = ox * oy, i
        if best is not None:
            zu[best].append(st["id"])
    return zu


# ---------------------------------------------------------------------------
# Grundlinie, Mittellinie, Neigung
# ---------------------------------------------------------------------------

def extreme_eines_wortes(seite, ids, prominenz):
    unten, oben = [], []
    for i in ids:
        st = seite["striche"][i]
        for teil in st["teile"]:
            a = neu_abtasten(np.array(teil, dtype=float), 0.15)
            u, o = lokale_extreme(a, prominenz)
            unten += u
            oben += o
    return unten, oben


def grundlinie_schaetzen(unten, oben, xh_ref):
    """Robuste Grundlinie (y) und x-Höhe aus Tief-/Hochpunkten."""
    if len(unten) < 2:
        return None, None
    b = np.array([p[1] for p in unten])
    bl = float(np.median(b))
    for _ in range(4):
        kern = b[(b < bl + 0.45 * xh_ref) & (b > bl - 0.6 * xh_ref)]
        if len(kern):
            bl = float(np.median(kern))
    if len(oben) < 2:
        return bl, None
    t = np.array([p[1] for p in oben])
    xt = float(np.median(t))
    for _ in range(4):
        kern = t[(t > bl - 1.45 * xh_ref) & (t < bl - 0.45 * xh_ref)]
        if len(kern):
            xt = float(np.median(kern))
    return bl, bl - xt


def neigung_schaetzen(seite, ids, xh):
    """Neigung der Abstriche (dx/dy, positiv = nach rechts geneigt) und Gewicht."""
    werte, gew = [], []
    for i in ids:
        for teil in seite["striche"][i]["teile"]:
            a = neu_abtasten(np.array(teil, dtype=float), 0.3)
            if len(a) < 4:
                continue
            d = np.diff(a, axis=0)
            ab = d[:, 1] > 0.15
            start = None
            for k in range(len(ab) + 1):
                if k < len(ab) and ab[k]:
                    if start is None:
                        start = k
                elif start is not None:
                    dy = a[k, 1] - a[start, 1]
                    dx = a[k, 0] - a[start, 0]
                    if dy > 0.55 * xh:
                        werte.append(-dx / dy)
                        gew.append(dy)
                    start = None
    if not werte:
        return None, 0.0
    w = np.array(werte)
    g = np.array(gew)
    ordnung = np.argsort(w)
    kum = np.cumsum(g[ordnung])
    return float(w[ordnung][np.searchsorted(kum, kum[-1] / 2)]), float(g.sum())


# ---------------------------------------------------------------------------
# Hauptstriche / nachträgliche Striche / Unterstriche
# ---------------------------------------------------------------------------

def striche_klassifizieren(seite, ids, infos, bl, xh):
    """Trennt Hauptstriche (Buchstabenkörper) von nachträglichen Strichen
    (i-Punkte, Umlautpunkte, t-Striche, x-Kreuz ...) und Unterstrichen."""
    haupt, nach, unterstriche = [], [], []
    xmin_bisher, xmax_bisher = math.inf, -math.inf
    for i in sorted(ids):
        x0, y0, x1, y1 = infos[i]["bbox"]
        L = infos[i]["laenge"]
        if (x1 - x0) > 2.5 * xh and (y1 - y0) < min(0.2 * (x1 - x0), 1.2 * xh) \
                and L < 1.25 * (x1 - x0) and (y0 + y1) / 2 > bl - 0.15 * xh:
            unterstriche.append(i)
            continue
        klein = L < 0.55 * xh and max(x1 - x0, y1 - y0) < 0.6 * xh
        ueber = (y0 + y1) / 2 < bl - 0.75 * xh
        innerhalb = haupt and x0 >= xmin_bisher - 0.25 * xh and x1 <= xmax_bisher + 0.25 * xh
        flach = (y1 - y0) < 0.75 * xh
        if haupt and ((klein and ueber) or (innerhalb and L < 2.6 * xh and (flach or klein))):
            nach.append(i)
        else:
            haupt.append(i)
            xmin_bisher = min(xmin_bisher, x0)
            xmax_bisher = max(xmax_bisher, x1)
    return haupt, nach, unterstriche


# ---------------------------------------------------------------------------
# Bahn und Schnittkandidaten
# ---------------------------------------------------------------------------

def bahn_bauen(seite, haupt, bl, xh):
    """Hauptstriche als eine abgetastete Bahn + Schnittkandidaten.
    Kandidat = (Index in der Bahn, Typ, x, y). Index = erster Punkt des rechten Teils."""
    punkte, strich_von = [], []
    nr = 0
    for i in haupt:
        for teil in seite["striche"][i]["teile"]:
            a = neu_abtasten(np.array(teil, dtype=float), SCHRITT)
            punkte.append(a)
            strich_von += [nr] * len(a)
            nr += 1
    P = np.concatenate(punkte)
    strich_von = np.array(strich_von)
    kand = []
    for k in range(1, len(P)):
        if strich_von[k] != strich_von[k - 1]:
            x = (P[k - 1, 0] + P[k, 0]) / 2
            kand.append((k, "absetzen", float(x), float((P[k - 1, 1] + P[k, 1]) / 2)))
    start = 0
    prom = 0.12 * xh
    for k in range(1, len(P) + 1):
        if k == len(P) or strich_von[k] != strich_von[k - 1]:
            seg = P[start:k]
            if len(seg) >= 5:
                y = seg[:, 1]
                for j in range(2, len(seg) - 2):
                    lo, hi = max(0, j - 12), min(len(seg), j + 13)
                    if y[j] >= y[lo:hi].max() - 1e-9:
                        links = y[j] - y[max(0, j - 40):j + 1].min()
                        rechts = y[j] - y[j:min(len(seg), j + 41)].min()
                        if min(links, rechts) > prom and y[j] > bl - 0.5 * xh:
                            kand.append((start + j, "tal", float(seg[j, 0]), float(y[j])))
                    if y[j] <= y[lo:hi].min() + 1e-9:
                        links = y[max(0, j - 40):j + 1].max() - y[j]
                        rechts = y[j:min(len(seg), j + 41)].max() - y[j]
                        if min(links, rechts) > prom and bl - 1.35 * xh < y[j] < bl - 0.55 * xh:
                            kand.append((start + j, "hoch", float(seg[j, 0]), float(y[j])))
            start = k
    kand.sort()
    sauber = []
    for c in kand:
        if sauber and abs(sauber[-1][0] - c[0]) <= 1:
            if c[1] == "absetzen":
                sauber[-1] = c
            continue
        sauber.append(c)
    return P, strich_von, sauber


# ---------------------------------------------------------------------------
# Buchstabenmodell
# ---------------------------------------------------------------------------

K_PUNKTE = 10          # Formpunkte pro Segment
D_FORM = 2 * K_PUNKTE + 4
GEWICHTE = np.array([1.0] * (2 * K_PUNKTE) + [3.0, 1.0, 1.0, 1.0])
VAR_BODEN = np.array([0.07 ** 2] * (2 * K_PUNKTE) + [0.08 ** 2, 0.15 ** 2, 0.15 ** 2, 0.3 ** 2])


class Modell:
    def __init__(self):
        self.breite = {}       # Zeichen -> mittlere Breite in xh
        self.breite_sd = {}    # log-Streuung
        self.p_ober = {}
        self.p_unter = {}
        self.p_absetzen_innen = {}
        self.p_typ_links = {}  # links -> {typ: p}
        self.formen = {}       # Zeichen -> (Zentren [k, D], inverse Varianz [D])

    def b(self, ch):
        return self.breite.get(ch, 0.9 if ch.isalpha() else 0.5)

    def ober(self, ch):
        if ch in self.p_ober:
            return min(max(self.p_ober[ch], 0.03), 0.97)
        return 0.85 if ch in OBERLAENGE else 0.06

    def unter(self, ch):
        if ch in self.p_unter:
            return min(max(self.p_unter[ch], 0.03), 0.97)
        return 0.75 if ch in UNTERLAENGE else 0.05

    def absetzen(self, ch, n):
        p = self.p_absetzen_innen.get(ch, 0.45 if ch in ZUSATZ_ABSETZER or ch.isupper() else 0.04)
        p = min(max(p, 0.02), 0.9)
        return -math.log(1 - p) if n == 0 else -math.log(p) + 0.8 * (n - 1)

    def typ(self, links, typ):
        tab = self.p_typ_links.get(links)
        if tab is None:
            tab = {"absetzen": 0.4, "tal": 0.4, "hoch": 0.2}
        return -math.log(max(tab.get(typ, 0.02), 0.02))

    def form_kosten(self, ch, F):
        """Formkosten aller Segmente (Zeilen von F) für Zeichen ch, oder None."""
        f = self.formen.get(ch)
        if f is None:
            return None
        zentren, ivar = f
        d = ((F[:, None, :] - zentren[None, :, :]) ** 2) * ivar[None, None, :] * GEWICHTE
        d = np.minimum(d, 16.0).sum(-1) / GEWICHTE.sum()
        return np.minimum(2.5 * d.min(1), 40.0)

    def als_json(self):
        return {"breite": self.breite, "breite_sd": self.breite_sd, "p_ober": self.p_ober,
                "p_unter": self.p_unter, "p_absetzen_innen": self.p_absetzen_innen,
                "p_typ_links": self.p_typ_links,
                "formen": {ch: [z.tolist(), iv.tolist()] for ch, (z, iv) in self.formen.items()}}

    @staticmethod
    def aus_json(d):
        m = Modell()
        m.breite, m.breite_sd = d["breite"], d["breite_sd"]
        m.p_ober, m.p_unter = d["p_ober"], d["p_unter"]
        m.p_absetzen_innen, m.p_typ_links = d["p_absetzen_innen"], d["p_typ_links"]
        m.formen = {ch: (np.array(z), np.array(iv)) for ch, (z, iv) in d.get("formen", {}).items()}
        return m


# ---------------------------------------------------------------------------
# Segmentmerkmale
# ---------------------------------------------------------------------------

def segment_merkmale(P, ist_start, pos, xs, typ, bl, xh, neigung, max_spanne):
    """Merkmale aller Segmente (a, b) mit 0 < b - a <= max_spanne.
    Rückgabe: Liste der Paare, Matrix F [S, D_FORM], Zusatz (breite, ober, unter, innen)."""
    X = (P[:, 0] + neigung * (P[:, 1] - bl)) / xh   # entschrägt, in x-Höhen
    Y = (P[:, 1] - bl) / xh
    d = np.sqrt(np.diff(X) ** 2 + np.diff(Y) ** 2)
    d[ist_start[1:]] = 0.0  # Sprung beim Absetzen nicht mitzählen
    s = np.concatenate([[0.0], np.cumsum(d)])
    absetz = np.array([1 if t == "absetzen" else 0 for t in typ])
    absetz_kum = np.cumsum(absetz)
    M = len(pos)
    paare, F, zusatz = [], [], []
    t_lin = np.linspace(0, 1, K_PUNKTE)
    for b in range(1, M):
        for a in range(max(0, b - max_spanne), b):
            i0, i1 = pos[a], pos[b]
            if i1 - i0 < 2:
                continue
            ys = Y[i0:i1]
            ober = float(-ys.min())
            unter = float(ys.max())
            breite = (xs[b] - xs[a]) / xh
            innen = int(absetz_kum[b - 1] - absetz_kum[a]) if b - 1 > a else 0
            ss = s[i0:i1] - s[i0]
            if ss[-1] <= 1e-6:
                fx = np.zeros(K_PUNKTE)
                fy = np.full(K_PUNKTE, ys[0])
            else:
                t = t_lin * ss[-1]
                fx = np.interp(t, ss, X[i0:i1]) - X[i0]
                fy = np.interp(t, ss, ys)
            paare.append((a, b))
            F.append(np.concatenate([fx, fy, [breite, min(ober, 3.0), min(unter, 2.0), min(innen, 3)]]))
            zusatz.append((breite, ober, unter, innen))
    return paare, np.array(F), zusatz


# ---------------------------------------------------------------------------
# Ausrichtung eines Wortes
# ---------------------------------------------------------------------------

MAX_SPANNE = 14  # höchstens so viele Kandidaten pro Buchstabe überspringen


def ausrichten(text, P, strich_von, kand, bl, xh, neigung, m):
    n = len(text)
    pos = [0] + [c[0] for c in kand] + [len(P)]
    typ = ["start"] + [c[1] for c in kand] + ["ende"]
    xs = [float(P[:, 0].min())] + [c[2] for c in kand] + [float(P[:, 0].max())]
    M = len(pos)
    if n == 0 or M < 2:
        return None
    ist_start = np.zeros(len(P), dtype=bool)
    ist_start[1:] = strich_von[1:] != strich_von[:-1]
    paare, F, zusatz = segment_merkmale(P, ist_start, pos, xs, typ, bl, xh, neigung, MAX_SPANNE)
    if not paare:
        return None
    index = {p: i for i, p in enumerate(paare)}
    kosten = {}
    for ch in set(text):
        wb = m.b(ch)
        sd = m.breite_sd.get(ch, 0.38)
        po, pu = m.ober(ch), m.unter(ch)
        basis = np.empty(len(paare))
        for i, (breite, ober, unter, innen) in enumerate(zusatz):
            kb = 12.0 if breite <= 0.05 else (math.log(breite / wb)) ** 2 / (2 * sd * sd)
            ko = -math.log(po if ober > 1.5 else 1 - po)
            ku = -math.log(pu if unter > 0.55 else 1 - pu)
            basis[i] = kb + ko + ku + m.absetzen(ch, innen)
        fk = m.form_kosten(ch, F)
        kosten[ch] = basis if fk is None else 0.35 * basis + fk
    inf = math.inf
    D = np.full((n + 1, M), inf)
    Z = np.full((n + 1, M), -1, dtype=int)
    D[0, 0] = 0.0
    for i in range(1, n + 1):
        ch = text[i - 1]
        kc = kosten[ch]
        for b in range(1, M):
            if (i == n) != (b == M - 1):
                continue
            kt = m.typ(ch, typ[b]) if i < n else 0.0
            best, arg = inf, -1
            for a in range(max(0, b - MAX_SPANNE), b):
                if D[i - 1, a] == inf:
                    continue
                j = index.get((a, b))
                if j is None:
                    continue
                k = D[i - 1, a] + kc[j] + kt
                if k < best:
                    best, arg = k, a
            D[i, b] = best
            Z[i, b] = arg
    if D[n, M - 1] == inf:
        return None
    grenzen = []
    b = M - 1
    for i in range(n, 0, -1):
        a = Z[i, b]
        grenzen.append(a)
        b = a
    grenzen = grenzen[::-1]
    # Rückwärts (min-plus): B[i, b] = beste Restkosten (Buchstaben i+1..n), wenn Grenze i bei b liegt.
    # Damit: Marge jeder gewählten Grenze = Mehrkosten der besten Ausrichtung, die diese Grenze
    # an eine andere Stelle legt. Große Marge = sichere Grenze.
    B = np.full((n + 1, M), inf)
    B[n, M - 1] = 0.0
    for i in range(n, 0, -1):
        ch = text[i - 1]
        kc = kosten[ch]
        for b in range(1, M):
            if B[i, b] == inf:
                continue
            kt = m.typ(ch, typ[b]) if i < n else 0.0
            for a in range(max(0, b - MAX_SPANNE), b):
                j = index.get((a, b))
                if j is None:
                    continue
                k = B[i, b] + kc[j] + kt
                if k < B[i - 1, a]:
                    B[i - 1, a] = k
    gesamt = D[n, M - 1]
    margen = []
    for i in range(1, n):
        bs = grenzen[i]
        durch = D[i] + B[i]
        anders = [durch[b] for b in range(M) if abs(pos[b] - pos[bs]) > 4 and durch[b] < inf]
        margen.append(round(float(min(anders) - gesamt), 2) if anders else 99.0)
    segmente = []
    for i in range(n):
        a = grenzen[i]
        e = grenzen[i + 1] if i + 1 < n else M - 1
        j = index[(a, e)]
        breite, ober, unter, innen = zusatz[j]
        segmente.append({"z": text[i], "von": int(pos[a]), "bis": int(pos[e]),
                         "typ_start": typ[a], "typ_ende": typ[e],
                         "breite": breite, "ober": ober, "unter": unter, "innen": innen,
                         "k": float(kosten[text[i]][j]), "f": F[j].round(4).tolist()})
    return {"kosten": float(D[n, M - 1]), "segmente": segmente, "margen": margen}


# ---------------------------------------------------------------------------
# Wortvorbereitung
# ---------------------------------------------------------------------------

def seiten_hash(seite):
    h = hashlib.sha1()
    for st in seite["striche"][:80]:
        h.update(json.dumps(st["teile"][0][:3]).encode())
    return h.hexdigest()


def woerter_vorbereiten(seiten, probe=None):
    """Liefert Liste von Wort-Datensätzen (ohne Ausrichtung).
    probe: {"quelle": Dateiname, "woerter": [{seite, text, ids}]} – fest beschriftete Wörter."""
    gesehen = set()
    woerter = []
    for sn, seite in enumerate(seiten):
        hsh = seiten_hash(seite)
        if hsh in gesehen:
            print(f"  doppelt, übersprungen: {seite['quelle']} S{seite['seite']}", file=sys.stderr)
            continue
        gesehen.add(hsh)
        infos = strich_infos(seite)
        zu = striche_zu_woertern(seite, infos)
        fest = []
        if probe and seite["quelle"] == probe["quelle"]:
            fest = [w for w in probe["woerter"] if w["seite"] == seite["seite"]]
            belegt = {i for w in fest for i in w["ids"]}
            for k in list(zu):
                zu[k] = [i for i in zu[k] if i not in belegt]
                if not zu[k]:
                    del zu[k]
        linien = np.array(seite["linien_y"]) if seite["vorlage"] == "liniert" else None
        abstand = float(np.median(np.diff(linien))) if linien is not None and len(linien) > 2 else 17.865
        xh_ref = 0.29 * abstand if seite["vorlage"] == "liniert" else 5.2
        roh = []
        eintraege = [(seite["ocr"][wi], ids, None) for wi, ids in zu.items()]
        for f in fest:
            pts = np.array([p for i in f["ids"] for t in seite["striche"][i]["teile"] for p in t])
            x0, y0, x1, y1 = bbox(pts)
            eintraege.append(({"t": f["text"], "bbox": [x0, y0, x1, y1]}, f["ids"], f["text"]))
        for w, ids, text_fest in eintraege:
            stift = Counter(round(seite["striche"][i]["breite"], 2) for i in ids).most_common(1)[0][0]
            unten, oben = extreme_eines_wortes(seite, ids, 0.1 * xh_ref)
            bl, xh = grundlinie_schaetzen(unten, oben, xh_ref)
            if bl is None:
                b = w["bbox"]
                bl = b[3] - 0.2 * (b[3] - b[1])
            roh.append({"seite": sn, "ocr": w["t"], "ids": sorted(ids), "bl": bl, "xh": xh,
                        "bbox": w["bbox"], "stift": stift, "n_unten": len(unten), "text_fest": text_fest})
        roh.sort(key=lambda r: r["bl"])
        zeilen = []
        for r in roh:
            if zeilen and abs(zeilen[-1][-1]["bl"] - r["bl"]) < 0.45 * abstand:
                zeilen[-1].append(r)
            else:
                zeilen.append([r])
        for zn, z in enumerate(zeilen):
            z.sort(key=lambda r: r["bbox"][0])
            xhs = [r["xh"] for r in z if r["xh"] and 0.45 * xh_ref < r["xh"] < 2.2 * xh_ref]
            z_xh = float(np.median(xhs)) if xhs else xh_ref
            z_bl = float(np.median([r["bl"] for r in z]))
            linie = None
            if linien is not None and len(linien):
                linie = float(linien[int(np.argmin(np.abs(linien - z_bl)))])
            neigungen = []
            for r in z:
                if r["xh"] and 0.6 * z_xh < r["xh"] < 1.6 * z_xh:
                    r["xh"] = 0.5 * r["xh"] + 0.5 * z_xh
                else:
                    r["xh"] = z_xh
                if r["n_unten"] < 3 and abs(r["bl"] - z_bl) > 0.7 * z_xh:
                    r["bl"] = z_bl
                r["neigung_wort"], r["neigung_gewicht"] = neigung_schaetzen(seite, r["ids"], r["xh"])
                if r["neigung_wort"] is not None:
                    neigungen.append((r["neigung_wort"], r["neigung_gewicht"]))
            if neigungen:
                v = np.array(neigungen)
                o = np.argsort(v[:, 0])
                kum = np.cumsum(v[o, 1])
                z_neig = float(v[o, 0][np.searchsorted(kum, kum[-1] / 2)])
            else:
                z_neig = 0.15
            # Satzzeichen und Symbole: Grundlinie und x-Höhe vom Nachbarwort (eigene Schätzung unbrauchbar)
            def nur_zeichen(r):
                t = r["text_fest"] or text_normalisieren(r["ocr"])
                return bool(t) and all(c in SATZZEICHEN or c in SYMBOLE for c in t)
            normal = [not nur_zeichen(r) for r in z]
            for k, r in enumerate(z):
                if normal[k]:
                    continue
                nachbarn = [z[j] for j in range(k - 1, -1, -1) if normal[j]][:1] + \
                           [z[j] for j in range(k + 1, len(z)) if normal[j]][:1]
                if nachbarn:
                    r["bl"] = nachbarn[0]["bl"]
                    r["xh"] = nachbarn[0]["xh"]
                else:
                    r["bl"], r["xh"] = z_bl, z_xh
            for pos_in_zeile, r in enumerate(z):
                # Wortneigung zur Zeilenneigung hin ziehen (kurze Wörter sind unsicher)
                g = r["neigung_gewicht"] / (r["neigung_gewicht"] + 3 * r["xh"])
                nw = r["neigung_wort"] if r["neigung_wort"] is not None else z_neig
                r["neigung"] = float(np.clip(g * nw + (1 - g) * z_neig, -0.3, 0.9))
                r["zeile"] = zn
                r["pos"] = pos_in_zeile
                r["zeile_xh"] = z_xh
                r["zeile_bl"] = z_bl
                r["zeile_neigung"] = z_neig
                r["linie"] = linie
                r["abstand"] = abstand
                r["vorlage"] = seite["vorlage"]
                woerter.append(r)
    return woerter


def text_normalisieren(t):
    t = unicodedata.normalize("NFC", t)
    t = t.replace("’", "'").replace("–", "-").replace("·", ".")
    return t.replace("->", "→").replace("=>", "⇒")


def ist_gueltig(text, wortliste):
    if not text:
        return False
    if all(c in SYMBOLE or c in SATZZEICHEN for c in text):
        return len(text) <= 3
    kern = text.strip(".,:;!?\"'„“()")
    if not kern:
        return all(c in SATZZEICHEN for c in text)
    if kern.isdigit():
        return True
    if not kern.replace("-", "").replace("'", "").isalpha():
        return False
    k = kern.lower()
    return k in wortliste or kern in wortliste or k.replace("ß", "ss") in wortliste


# ---------------------------------------------------------------------------
# Arbeitsfunktion (pro Wort, parallel)
# ---------------------------------------------------------------------------

_SEITEN = None
_MODELL = None
_INFO_CACHE = {}


def _init(seiten_pfad, modell_json):
    global _SEITEN, _MODELL
    if _SEITEN is None:
        with open(seiten_pfad) as f:
            _SEITEN = json.load(f)
    _MODELL = Modell.aus_json(modell_json)


def strich_infos_cache(sn):
    if sn not in _INFO_CACHE:
        _INFO_CACHE[sn] = strich_infos(_SEITEN[sn])
    return _INFO_CACHE[sn]


def wort_ausrichten(w, seite, infos, modell):
    xh, bl = w["xh"], w["bl"]
    haupt, nach, unterstriche = striche_klassifizieren(seite, w["ids"], infos, bl, xh)
    if not haupt:
        return None
    P, sv, kand = bahn_bauen(seite, haupt, bl, xh)
    erg = ausrichten(w["text"], P, sv, kand, bl, xh, w["neigung"], modell)
    if erg is None:
        return None
    erg["haupt"] = haupt
    erg["nach"] = nach
    erg["unterstriche"] = unterstriche
    erg["n_punkte"] = int(len(P))
    return erg


def _arbeit(args):
    idx, w = args
    try:
        return idx, wort_ausrichten(w, _SEITEN[w["seite"]], strich_infos_cache(w["seite"]), _MODELL)
    except Exception as e:  # einzelnes Wort darf die Verarbeitung nicht stoppen
        return idx, {"fehler": repr(e)}


# ---------------------------------------------------------------------------
# Modell aus Ausrichtungen schätzen
# ---------------------------------------------------------------------------

def kmeans(X, k, rng, runden=20):
    zentren = X[rng.choice(len(X), k, replace=False)]
    for _ in range(runden):
        d = ((X[:, None, :] - zentren[None]) ** 2 * GEWICHTE).sum(-1)
        z = d.argmin(1)
        neu = np.array([X[z == j].mean(0) if (z == j).any() else zentren[j] for j in range(k)])
        if np.allclose(neu, zentren):
            break
        zentren = neu
    return zentren, z


def modell_schaetzen(woerter, alt, mit_form):
    m = Modell()
    breiten = defaultdict(list)
    ober = defaultdict(list)
    unter = defaultdict(list)
    innen = defaultdict(list)
    typ_links = defaultdict(Counter)
    formen = defaultdict(list)
    kosten = [w["ausr"]["kosten"] / len(w["text"]) for w in woerter if w.get("ausr")]
    grenze = np.percentile(kosten, 65) if kosten else math.inf
    for w in woerter:
        a = w.get("ausr")
        if not a:
            continue
        sicher = w["quelle_text"] == "vorgabe"
        if a["kosten"] / len(w["text"]) > (grenze * (1.5 if sicher else 1.0)):
            continue
        segs = a["segmente"]
        for i, s in enumerate(segs):
            ch = s["z"]
            if 0 < i < len(segs) - 1:
                breiten[ch].append(s["breite"])
            ober[ch].append(s["ober"] > 1.5)
            unter[ch].append(s["unter"] > 0.55)
            innen[ch].append(s["innen"] > 0)
            formen[ch] += [s["f"]] * (3 if sicher else 1)
            if i < len(segs) - 1:
                typ_links[ch][segs[i + 1]["typ_start"]] += 1
    for ch, v in breiten.items():
        if len(v) >= 6:
            lv = np.log(np.clip(v, 0.05, None))
            m.breite[ch] = float(np.exp(np.median(lv)))
            m.breite_sd[ch] = float(np.clip(1.4826 * np.median(np.abs(lv - np.median(lv))), 0.18, 0.6))
    for ch in set(alt.breite) - set(m.breite):
        m.breite[ch] = alt.breite[ch]
        m.breite_sd[ch] = alt.breite_sd.get(ch, 0.38)

    def glatt(zaehl, prior, k=8):
        return {ch: float((sum(v) + k * prior(ch)) / (len(v) + k)) for ch, v in zaehl.items()}
    m.p_ober = glatt(ober, alt.ober)
    m.p_unter = glatt(unter, alt.unter)
    m.p_absetzen_innen = glatt(innen, lambda ch: alt.p_absetzen_innen.get(
        ch, 0.45 if ch in ZUSATZ_ABSETZER or ch.isupper() else 0.04))
    for ch, c in typ_links.items():
        tot = sum(c.values()) + 3
        m.p_typ_links[ch] = {t: (c.get(t, 0) + 1) / tot for t in ("absetzen", "tal", "hoch")}
    if mit_form:
        rng = np.random.default_rng(7)
        for ch, liste in formen.items():
            X = np.array(liste)
            if len(X) < 8:
                continue
            k = int(np.clip(len(X) // 40, 1, 6))
            zentren, z = kmeans(X, k, rng)
            rest = X - zentren[z]
            var = np.maximum((rest ** 2).mean(0), VAR_BODEN)
            m.formen[ch] = (zentren, 1.0 / var)
    return m


def anfangsbreiten(woerter):
    """Buchstabenbreiten (in x-Höhen) per Ausgleichsrechnung aus Wortbreiten."""
    zeichen = Counter(ch for w in woerter for ch in w["text"])
    alphabet = [ch for ch, k in zeichen.items() if k >= 15]
    index = {ch: i for i, ch in enumerate(alphabet)}
    A, b = [], []
    for w in woerter:
        if any(ch not in index for ch in w["text"]):
            continue
        zeile = np.zeros(len(alphabet) + 1)
        for ch in w["text"]:
            zeile[index[ch]] += 1
        zeile[-1] = 1  # Ein-/Auslauf
        A.append(zeile)
        b.append(w["breite_xh"])
    A, b = np.array(A), np.array(b)
    x = np.linalg.lstsq(A, b, rcond=None)[0]
    for _ in range(5):  # robuste Gewichtung
        r = A @ x - b
        s = 1.4826 * np.median(np.abs(r)) + 1e-6
        g = 1 / np.maximum(1, np.abs(r) / (2 * s))
        x = np.linalg.lstsq(A * g[:, None], b * g, rcond=None)[0]
    m = Modell()
    for ch, i in index.items():
        m.breite[ch] = float(np.clip(x[i], 0.15, 3.0))
    print(f"  Ein-/Auslauf: {x[-1]:.2f} xh", file=sys.stderr)
    return m


# ---------------------------------------------------------------------------

def main():
    seiten_pfad, ziel = sys.argv[1], sys.argv[2]
    probe_pfad = sys.argv[sys.argv.index("--probe") + 1] if "--probe" in sys.argv else None
    runden = int(sys.argv[sys.argv.index("--runden") + 1]) if "--runden" in sys.argv else 6
    from wordfreq import top_n_list
    wortliste = set(top_n_list("de", 400000)) | set(top_n_list("en", 200000))
    with open(seiten_pfad) as f:
        seiten = json.load(f)
    korrekturen, probe = {}, None
    if probe_pfad:
        with open(probe_pfad) as f:
            pd = json.load(f)
        korrekturen = pd["ocr_text"]
        probe = {"quelle": "Probeseiten_ausgefuellt.pdf", "woerter": pd["woerter"]}
    woerter = woerter_vorbereiten(seiten, probe)
    print(f"{len(woerter)} Wörter mit Strichen", file=sys.stderr)
    for w in woerter:
        s = seiten[w["seite"]]
        schluessel = f"{s['quelle']}|{s['seite']}|{w['bbox'][0]:.0f}|{w['bbox'][1]:.0f}"
        if w.get("text_fest"):
            w["text"] = w["text_fest"]
            w["quelle_text"] = "vorgabe"
        elif schluessel in korrekturen:
            w["text"] = korrekturen[schluessel]
            w["quelle_text"] = "vorgabe"
        else:
            w["text"] = text_normalisieren(w["ocr"])
            w["quelle_text"] = "ocr"
        xs = [p[0] for i in w["ids"] for t in s["striche"][i]["teile"] for p in t]
        w["breite_xh"] = (max(xs) - min(xs)) / w["xh"]
        if w["text"] == ">" and w["breite_xh"] > 1.3:
            w["text"] = "→"  # GoodNotes liest den Pfeil oft nur als Spitze
        w["gueltig"] = w["quelle_text"] == "vorgabe" or ist_gueltig(w["text"], wortliste)
    gueltig = [w for w in woerter if w["gueltig"] and w["stift"] < 1.1]
    print(f"{len(gueltig)} gültige Wörter (Wörterbuch), {len(woerter) - len(gueltig)} übrige",
          file=sys.stderr)

    modell = anfangsbreiten([w for w in gueltig if len(w["text"]) >= 2])
    alle_idx = [i for i, w in enumerate(woerter) if w["gueltig"]]
    for runde in range(runden):
        with Pool(4, initializer=_init, initargs=(seiten_pfad, modell.als_json())) as pool:
            for idx, erg in pool.imap_unordered(_arbeit, [(i, woerter[i]) for i in alle_idx], chunksize=40):
                if erg and "fehler" in erg:
                    print("  Fehler:", woerter[idx]["text"], erg["fehler"], file=sys.stderr)
                    erg = None
                woerter[idx]["ausr"] = erg
        ok = [w for w in woerter if w.get("ausr")]
        k = np.array([w["ausr"]["kosten"] / len(w["text"]) for w in ok])
        print(f"Runde {runde + 1}: {len(ok)} ausgerichtet, Kosten/Buchstabe Median {np.median(k):.2f}, "
              f"p80 {np.percentile(k, 80):.2f}, Formmodelle: {len(modell.formen)}", file=sys.stderr)
        modell = modell_schaetzen([w for w in ok if w["stift"] < 1.1], modell, mit_form=runde >= 0)

    with open(ziel, "w") as f:
        json.dump({"modell": modell.als_json(), "woerter": woerter}, f, ensure_ascii=False)
    print("gespeichert:", ziel, file=sys.stderr)


if __name__ == "__main__":
    main()
