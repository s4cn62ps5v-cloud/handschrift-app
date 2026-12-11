"""Schritt 1: Striche, Vorlagenlinien und GoodNotes-Texterkennung aus PDF-Exporten lesen.

Aufruf: python3 extrahieren.py AUSGABE.json PDF [PDF ...]
Ergebnis: eine JSON-Datei mit allen Seiten. Koordinaten in PDF-Punkten (1 pt = 1/72 Zoll),
y wächst nach unten (wie in GoodNotes/PyMuPDF).
"""
import json
import sys

import pymupdf as fitz

VORLAGE_GRAU = (208, 210, 211)  # #D0D2D3 – Linien der linierten Vorlage
MAX_STIFTBREITE = 2.3            # breiter = Textmarker
FLACH_TOL = 0.015                # Toleranz beim Auflösen der Bézierkurven (pt)


def rgb255(c):
    return tuple(int(round(v * 255)) for v in c[:3])


def bezier_punkte(p0, p1, p2, p3, tol=FLACH_TOL, tiefe=0):
    """Kubische Bézierkurve adaptiv in Punkte zerlegen (ohne Startpunkt)."""
    # Abstand der Kontrollpunkte von der Sehne als Maß für die Krümmung
    dx, dy = p3[0] - p0[0], p3[1] - p0[1]
    d2 = abs((p1[0] - p3[0]) * dy - (p1[1] - p3[1]) * dx)
    d3 = abs((p2[0] - p3[0]) * dy - (p2[1] - p3[1]) * dx)
    if tiefe > 12 or (d2 + d3) ** 2 <= tol * tol * (dx * dx + dy * dy) * 16:
        return [p3]
    m = lambda a, b: ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    p01, p12, p23 = m(p0, p1), m(p1, p2), m(p2, p3)
    p012, p123 = m(p01, p12), m(p12, p23)
    mitte = m(p012, p123)
    return (bezier_punkte(p0, p01, p012, mitte, tol, tiefe + 1)
            + bezier_punkte(mitte, p123, p23, p3, tol, tiefe + 1))


def pfad_zu_linien(items):
    """Liste von Teilpfaden (Punktlisten) aus den PyMuPDF-Pfadelementen."""
    teile, akt = [], []
    for it in items:
        art = it[0]
        if art == "l":
            a, b = (it[1].x, it[1].y), (it[2].x, it[2].y)
            neu = [b]
        elif art == "c":
            a = (it[1].x, it[1].y)
            neu = bezier_punkte(a, (it[2].x, it[2].y), (it[3].x, it[3].y), (it[4].x, it[4].y))
        else:
            continue
        if not akt or abs(akt[-1][0] - a[0]) + abs(akt[-1][1] - a[1]) > 0.01:
            if len(akt) > 1 or (akt and len(teile) == 0):
                teile.append(akt)
            akt = [a]
        akt.extend(neu)
    if akt:
        teile.append(akt)
    return [t for t in teile if t]


def vereinfachen(pkte, tol=0.02):
    """Douglas-Peucker: entfernt Punkte, die weniger als tol von der Linie abweichen."""
    if len(pkte) < 3:
        return pkte
    behalten = [False] * len(pkte)
    behalten[0] = behalten[-1] = True
    stapel = [(0, len(pkte) - 1)]
    while stapel:
        i, j = stapel.pop()
        (x1, y1), (x2, y2) = pkte[i], pkte[j]
        dx, dy = x2 - x1, y2 - y1
        n = (dx * dx + dy * dy) ** 0.5 or 1e-9
        best, bi = -1, -1
        for k in range(i + 1, j):
            x, y = pkte[k]
            d = abs((x - x1) * dy - (y - y1) * dx) / n
            if d > best:
                best, bi = d, k
        if best > tol:
            behalten[bi] = True
            stapel += [(i, bi), (bi, j)]
    return [p for p, b in zip(pkte, behalten) if b]


def ocr_woerter(seite):
    """Wörter der unsichtbaren GoodNotes-Texterkennung (eigene Drucktexte ausgenommen)."""
    woerter = []
    roh = seite.get_text("rawdict")
    for block in roh["blocks"]:
        for zeile in block.get("lines", []):
            for span in zeile["spans"]:
                if "DejaVu" in span["font"]:
                    continue  # graue Vorgabe der Probeseiten
                akt = []
                for ch in span["chars"] + [None]:
                    if ch is None or ch["c"].isspace():
                        if akt:
                            x0 = min(c["bbox"][0] for c in akt); y0 = min(c["bbox"][1] for c in akt)
                            x1 = max(c["bbox"][2] for c in akt); y1 = max(c["bbox"][3] for c in akt)
                            woerter.append({"t": "".join(c["c"] for c in akt),
                                            "bbox": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                                            "zeile": len(woerter) and None})
                        akt = []
                    else:
                        akt.append(ch)
    for w in woerter:
        w.pop("zeile", None)
    return woerter


def seite_auswerten(seite):
    striche, h_linien, v_linien, marker = [], [], [], 0
    for d in seite.get_drawings():
        if d["type"] != "s" or not d.get("color"):
            continue
        farbe = rgb255(d["color"])
        breite = d.get("width") or 0
        r = d["rect"]
        # Vorlagenlinien (grau liniert oder schwarzes Karoraster mit 0,55 pt)
        if farbe == VORLAGE_GRAU or (farbe == (0, 0, 0) and abs(breite - 0.545) < 0.02):
            if r.height < 0.2:
                h_linien.append(round(r.y0, 3))
            elif r.width < 0.2:
                v_linien.append(round(r.x0, 3))
            continue
        if breite > MAX_STIFTBREITE:
            marker += 1
            continue
        teile = [vereinfachen(t) for t in pfad_zu_linien(d["items"])]
        teile = [[[round(x, 3), round(y, 3)] for x, y in t] for t in teile if t]
        if not teile:
            continue
        striche.append({"seq": d["seqno"], "farbe": "#%02X%02X%02X" % farbe,
                        "breite": round(breite, 3), "teile": teile})
    striche.sort(key=lambda s: s["seq"])
    for i, s in enumerate(striche):
        s["id"] = i
    vorlage = "liniert" if h_linien and not v_linien else ("kariert" if v_linien else "leer")
    return {"breite": round(seite.rect.width, 3), "hoehe": round(seite.rect.height, 3),
            "vorlage": vorlage, "linien_y": sorted(set(h_linien)), "linien_x": sorted(set(v_linien)),
            "textmarker": marker, "striche": striche, "ocr": ocr_woerter(seite)}


def main():
    ziel, pdfs = sys.argv[1], sys.argv[2:]
    alle = []
    for pfad in pdfs:
        doc = fitz.open(pfad)
        for nr, seite in enumerate(doc):
            s = seite_auswerten(seite)
            s["quelle"] = pfad.split("/")[-1]
            s["seite"] = nr + 1
            alle.append(s)
            print(f"{s['quelle']} S{nr+1}: {len(s['striche'])} Striche, {len(s['ocr'])} OCR-Wörter, "
                  f"{s['vorlage']} ({len(s['linien_y'])} Linien)", file=sys.stderr)
    with open(ziel, "w") as f:
        json.dump(alle, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
