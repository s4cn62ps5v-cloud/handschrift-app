"""Schritt 3: Schriftpaket für die App bauen.

Aufruf: python3 paket_bauen.py seiten.json ausrichtung.json schriftpaket.json.gz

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
import sys
from collections import Counter, defaultdict

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from ausrichten import SCHRITT, SATZZEICHEN, SYMBOLE  # noqa: E402
from gemeinsam import neu_abtasten  # noqa: E402

SKALA = 1000          # Ganzzahl-Einheiten pro x-Höhe
TOLERANZ = 0.03       # pt, Vereinfachung der Linien
MAX_KOSTEN_WORT = 6.0  # mittlere Kosten pro Buchstabe, darüber wird das Wort verworfen
SICHER_K = 7.0        # Buchstabengrenze gilt als sicher, wenn beide Nachbarn darunter liegen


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


def wort_exportieren(w, seite):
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
    typ_code = "".join({"absetzen": "a", "tal": "t", "hoch": "h"}[t] for t in typen)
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
        # Art des nachträglichen Strichs: Punkt (i, j, Umlaut) oder Querstrich (t, f, A, H ...)
        if laenge < 0.5 * xh and max(bw, bh) < 0.45 * xh:
            passend, nur_passend = "ijäöüÄÖÜ:;!?", True   # Punkte gehören nur zu diesen Zeichen
        elif bw > 0.35 * xh and bh < 0.6 * bw:
            passend, nur_passend = "tfTFEHAZJGß47", False
        else:
            passend, nur_passend = "xkKXYMNVW", False
        zeichen_seg = [s["z"] for s in a["segmente"]]
        kandidaten = [j for j, z in enumerate(zeichen_seg) if z in passend]
        if nur_passend and kandidaten:
            # i-Punkte sitzen oft etwas rechts versetzt (über dem nächsten Buchstaben)
            def abstand(j):
                s0, s1 = seg_x[j]
                return 0 if s0 - 0.25 * xh <= cx <= s1 + 0.7 * xh else min(abs(cx - s0), abs(cx - s1))
            best = min(kandidaten, key=abstand)
        else:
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
    kosten = [round(s["k"], 1) for s in a["segmente"]]
    return {
        "t": w["text"],
        "q": round(a["kosten"] / len(w["text"]), 2),
        "k": kosten,
        "m": [round(min(x, 30.0), 1) for x in a.get("margen", [])],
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
    if t == "=":
        flach = [e for e in ext if e[1] < 0.35 and e[0] > 0.25]
        return len(k) == 2 and len(flach) == 2 and abs(flach[0][2] - flach[1][2]) > 0.12
    if t == "→":
        schaft = any(e[0] > 0.55 and e[1] < 0.4 for e in ext)
        return b > 0.9 and h > 0.35 and schaft and len(k) >= 2
    if t == "⇒":
        return b > 0.9 and h > 0.5 and len(k) >= 2
    if t == "↳":
        return h > 0.5 and b > 0.7 and len(k) >= 2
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


def main():
    seiten_pfad, ausr_pfad, ziel = sys.argv[1:4]
    seiten = json.load(open(seiten_pfad))
    daten = json.load(open(ausr_pfad))
    woerter = daten["woerter"]
    paket_woerter = []
    verworfen = 0
    unplausibel = Counter()
    # seltene Zeichen: großzügigere Schwelle, damit sie überhaupt vorkommen
    haeufig = Counter(c for w in woerter if w.get("ausr")
                      and w["ausr"]["kosten"] / len(w["text"]) <= MAX_KOSTEN_WORT for c in w["text"])
    for w in woerter:
        a = w.get("ausr")
        if not a:
            continue
        k = a["kosten"] / len(w["text"])
        einzel = len(w["text"]) == 1 or all(c in SYMBOLE or c in SATZZEICHEN for c in w["text"])
        selten = any(haeufig[c] < 25 for c in w["text"])
        grenze = 40 if einzel else (9.0 if (selten or w["quelle_text"] == "vorgabe") else MAX_KOSTEN_WORT)
        if k > grenze:
            verworfen += 1
            continue
        try:
            ex = wort_exportieren(w, seiten[w["seite"]])
        except Exception as e:  # noqa: BLE001
            print("Fehler bei", w["text"], repr(e), file=sys.stderr)
            continue
        if einzel and not zeichen_plausibel(ex):
            unplausibel[w["text"]] += 1
            continue
        paket_woerter.append(ex)
    st = statistiken(woerter, seiten)
    ul = unterstriche_sammeln(woerter, seiten)
    paket = {
        "version": 1,
        "skala": SKALA,
        "stift": {"farbe": "#03468F", "breite_pt": 0.992},
        "sicher_k": SICHER_K,
        "statistik": st,
        "unterstriche": ul,
        "woerter": paket_woerter,
    }
    roh = json.dumps(paket, ensure_ascii=False, separators=(",", ":")).encode()
    with gzip.open(ziel, "wb", compresslevel=9) as f:
        f.write(roh)
    print("unplausible Zeichenproben:", dict(unplausibel), file=sys.stderr)
    zeichen = sorted({c for w in paket_woerter for c in w["t"]})
    print(f"{len(paket_woerter)} Wörter im Paket ({verworfen} verworfen), {len(ul)} Unterstriche,",
          f"{len(roh) / 1e6:.1f} MB roh", file=sys.stderr)
    print("Zeichen:", "".join(zeichen), file=sys.stderr)
    print(json.dumps(st, indent=1)[:3000], file=sys.stderr)


if __name__ == "__main__":
    main()
