"""Lernendes Buchstabenmodell (segmentales, global normiertes Modell).

Ein kleines neuronales Netz bewertet jedes mögliche Teilstück (zwischen zwei Schnittkandidaten)
als Buchstabe. Trainiert wird die Wahrscheinlichkeit des richtigen Wortes gegenüber ALLEN
anderen Lesarten und Zerlegungen. Dadurch bekommen halbe Buchstaben und "Buchstabe + Rest"
schlechte Noten. Die Lage der Grenzen lernt das Modell dabei selbst.

Kreuzweise Auswertung: jedes Wort wird von einem Modell beurteilt, das es nie gesehen hat.

Aufruf: python3 lernen.py seiten.json ausrichtung.json ERGEBNIS.pkl [--runden 24] [--falten 4]
                           [--start vorher1.pkl,vorher2.pkl]  (mit früheren Modellen weitermachen und
                            deren Urteil nutzen, um Lesefehler der Texterkennung zu berichtigen)
                           [--falte 0,1]  (Teilläufe parallel)
Von Hand gesetzte Trennungen (grenzen_fest) trägt "trennseiten.py anwenden" in die Ausrichtung ein.
"""
import json
import pickle
import sys
import time
from collections import Counter
from functools import partial
from multiprocessing import get_context

import jax
import jax.numpy as jnp
import numpy as np
import optax

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from merkmale import (D_MERKMAL, K_SPANNE, N_FORM, N_KONTEXT, SCHRITT, bahn_und_kandidaten,  # noqa: E402
                      punkte_abtrennen, punkte_oben, wort_merkmale)

EIMER = [12, 18, 26, 38, 56, 84]
L_MAX = {12: 8, 18: 11, 26: 14, 38: 18, 56: 24, 84: 30}
BREIT = 224
NEG = -1e6
SCHARF = 0.15
VOR, NACH = 0.6, 0.25   # x-Höhen: so weit vor/hinter einem roten Trennstrich darf der Schnittkandidat liegen
# Trennregeln, gemessen an den von Hand gesetzten Trennstrichen: Geschnitten wird, wo der Buchstabe fertig
# ist, also am Tiefpunkt nach seinem letzten Abstrich (nicht am Hochpunkt davor), beim r oben am Häkchen,
# bei H, A, F ... auf dem Querstrich und bei g, j, y erst nach der Schleife ("auf" in merkmale.py).
OBEN_ENDEND = set("oöOÖvwVW")   # enden oben: ein tiefer Schnitt wäre meist ein halber Buchstabe
HOCH_ERLAUBT = set("rH")
ECKE_ERLAUBT = set("HAFTfEKR")


def arg(name, std):
    return type(std)(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else std


# --------------------------------------------------------------------------- Daten

_S = None


def _init(pfad):
    global _S
    _S = json.load(open(pfad))


def _merk(w):
    s = _S[w["seite"]]
    a = w["ausr"]
    P, st, X, Y, k = bahn_und_kandidaten(s, a["haupt"], w["bl"], w["xh"], w["neigung"])
    if len(k) + 2 > EIMER[-1]:
        return None
    return wort_merkmale(st, X, Y, k, punkte_oben(s, a["nach"], w["bl"], w["xh"], w["neigung"]))


def daten_laden(seiten_pfad, woerter):
    with get_context("forkserver").Pool(4, initializer=_init, initargs=(seiten_pfad,)) as p:
        return p.map(_merk, woerter, chunksize=50)


# --------------------------------------------------------------------------- Netz

def netz_init(key, C):
    dims = [D_MERKMAL + 4, BREIT, BREIT, C]
    ps = []
    for i, k in enumerate(jax.random.split(key, len(dims) - 1)):
        g = 0.05 if i == len(dims) - 2 else 1.0
        ps.append((jax.random.normal(k, (dims[i], dims[i + 1])) * g * np.sqrt(2 / dims[i]), jnp.zeros(dims[i + 1])))
    return ps


SKALA = jnp.array(np.concatenate([
    np.full(N_FORM, 1.2), np.full(N_FORM, 1.5), np.full(4 * N_KONTEXT, 2.0), np.full(4, 1.0),
    [1.0, 1.0, 1.5, 1.0, 1.0, 1.5, 1.0]]), dtype=jnp.float32)


def verformen(F, key):
    """Zufällige Neigung, Größe, Höhenlage je Wort (Schätzfehler von Grundlinie/x-Höhe/Neigung)."""
    B = F.shape[0]
    k1, k2, k3, k4, k5 = jax.random.split(key, 5)
    e = lambda k, sd: (jax.random.normal(k, (B,)) * sd)[:, None, None, None]  # noqa: E731
    sx, sy, ty, sl = 1 + e(k1, .08), 1 + e(k2, .07), e(k3, .07), e(k4, .09)
    n, c = N_FORM, N_KONTEXT
    x, y = F[..., :n], F[..., n:2 * n]
    y0, y1 = y[..., :1], y[..., -1:]
    x2 = sx * (x + sl * (y - y0))
    y2 = sy * y + ty
    z = 2 * n
    kon = []
    for _ in range(2):
        dx, dy = F[..., z:z + c], F[..., z + c:z + 2 * c]
        kon += [sx * (dx + sl * dy), sy * dy]
        z += 2 * c
    del y1
    rest = F[..., z:]
    neu = rest.at[..., 4].set(x2.max(-1) - x2.min(-1)).at[..., 5].set(sy[..., 0] * rest[..., 5] - ty[..., 0]) \
        .at[..., 6].set(sy[..., 0] * rest[..., 6] + ty[..., 0])
    F2 = jnp.concatenate([x2, y2] + kon + [neu], -1)
    return F2 + jax.random.normal(k5, F2.shape) * 0.012


def punkte(ps, F, key=None):
    """Bewertung aller Teilstücke: [B, M, K, C]"""
    if key is not None:
        key, k = jax.random.split(key)
        F = verformen(F, k)
    h = F * SKALA
    h = jnp.concatenate([h, F[..., N_FORM - 1:N_FORM], F[..., N_FORM:N_FORM + 1] - F[..., 2 * N_FORM - 1:2 * N_FORM],
                         jnp.square(F[..., 2 * N_FORM + 4 * N_KONTEXT + 4:2 * N_FORM + 4 * N_KONTEXT + 5]),
                         jnp.ones(F.shape[:-1] + (1,))], -1)
    for i, (W, b) in enumerate(ps):
        h = h @ W + b
        if i < len(ps) - 1:
            h = jax.nn.gelu(h)
            if key is not None:
                key, k = jax.random.split(key)
                h = h * jax.random.bernoulli(k, 0.8, h.shape) / 0.8
    return h


# --------------------------------------------------------------------------- Vorwärts/Rückwärts

def nenner(s, maske, M):
    """log-Summe aller Lesarten eines Wortes. s [Mmax,K,C]"""
    e = jnp.where(maske, jax.nn.logsumexp(s, -1), NEG)

    def schritt(puffer, eb):
        a = jax.nn.logsumexp(puffer + eb)
        return jnp.concatenate([a[None], puffer[:-1]]), a
    start = jnp.full(K_SPANNE, NEG).at[0].set(0.0)
    _, al = jax.lax.scan(schritt, start, e[1:])
    return al[M - 2]


def zaehler(s, maske, M, text, L, erlaubt, T=1.0):
    """log-Summe aller Zerlegungen mit dem vorgegebenen Text. erlaubt [Mmax, Lmax]: Grenze b nach Buchstabe l.
    T < 1 nähert sich dem Maximum: Das Training belohnt dann EINE eindeutige Zerlegung statt der Summe
    vieler ähnlicher, die Grenzen liegen dadurch bei gleichen Buchstaben immer an derselben Stelle."""
    Lm = text.shape[0]
    e = jnp.where(maske[..., None], s[:, :, text], NEG)   # [M,K,L]

    def schritt(puffer, x):
        eb, erl = x
        vor = puffer[:, :Lm]
        a = T * jax.nn.logsumexp((vor + eb) / T, 0) + erl
        neu = jnp.concatenate([jnp.array([NEG]), a])
        return jnp.concatenate([neu[None], puffer[:-1]]), neu
    start = jnp.full((K_SPANNE, Lm + 1), NEG).at[0, 0].set(0.0)
    _, al = jax.lax.scan(schritt, start, (e[1:], erlaubt[1:]))
    return al[M - 2, L]


def verlust(ps, F, maske, M, text, L, erl, gew, key):
    s = punkte(ps, F, key)
    n = jax.vmap(nenner)(s, maske, M)
    z = jax.vmap(partial(zaehler, T=SCHARF))(s, maske, M, text, L, erl)
    v = (n - z) / jnp.maximum(L, 1)
    v = jnp.where(z < NEG / 2, 0.0, v)
    # falsch gelesene Wörter: großer Verlust wird gedämpft
    v = 6.0 * jnp.tanh(v / 6.0)
    return (v * gew).sum() / (gew.sum() + 1e-6)


def beurteilen(ps, F, maske, M, text, L, erl):
    """Pro Wort: log P(Text), freie Lesart-Wahrscheinlichkeiten je Teilstück und Zähler-Posterior."""
    s = punkte(ps, F)

    def eins(s, maske, M, text, L, erl):
        n, gn = jax.value_and_grad(lambda q: nenner(q, maske, M))(s)
        z, gz = jax.value_and_grad(lambda q: zaehler(q, maske, M, text, L, erl))(s)
        z = zaehler(s, maske, M, text, L, jnp.where(erl < NEG / 2, NEG, 0.0))   # Lesbarkeit ohne Schnitt-Vorlieben
        return n, z, gn, gz
    return (s,) + jax.vmap(eins)(s, maske, M, text, L, erl)


# --------------------------------------------------------------------------- Ablauf

def vorliebe(c, typ, h):
    """Wie gern wird nach Buchstabe c an einem Kandidaten (Typ, Höhe) geschnitten?"""
    if typ == "hoch":
        return 0.0 if c in HOCH_ERLAUBT and h < -0.5 else -8.0
    if typ == "ecke":
        return -1.0 if c in ECKE_ERLAUBT else -6.0
    if typ == "tal" and h > 0.4:
        return -5.0
    if typ == "tal" and h > -0.1 and c in OBEN_ENDEND:
        return -1.5
    return 0.0


def eimer_bauen(woerter, merk, index):
    eimer = {}
    for i, (w, m) in enumerate(zip(woerter, merk)):
        if m is None:
            continue
        M = len(m[2])
        t = w["text"]
        for e in EIMER:
            if M <= e and len(t) <= L_MAX[e] and len(t) < M:
                eimer.setdefault(e, []).append(i)
                break
    erg = {}
    for e, ids in eimer.items():
        n, Lm = len(ids), L_MAX[e]
        F = np.zeros((n, e, K_SPANNE, D_MERKMAL), np.float32)
        mk = np.zeros((n, e, K_SPANNE), bool)
        Ms, Ls = np.zeros(n, np.int32), np.zeros(n, np.int32)
        T = np.zeros((n, Lm), np.int32)
        erl = np.zeros((n, e, Lm), np.float32)
        erl0 = np.zeros((n, e, Lm), np.float32)   # ohne Handtrennung, nur zur Kontrolle
        for r, i in enumerate(ids):
            f, m, pos, typ, h = merk[i]
            t = woerter[i]["text"]
            M = len(pos)
            F[r, :M], mk[r, :M], Ms[r], Ls[r] = f, m, M, len(t)
            T[r, :len(t)] = [index.get(c, 0) for c in t]
            for l, c in enumerate(t[:-1]):
                for b in range(1, M - 1):
                    erl[r, b, l] = vorliebe(c, typ[b], h[b])
            erl0[r] = erl[r]
            xh_schritte = woerter[i]["xh"] / SCHRITT
            for l, zone in enumerate(woerter[i].get("grenzen_fest") or []):
                if zone:   # von Hand getrennt: nur Schnitte an dieser Stelle
                    abst = np.array([max(zone[0] - VOR * xh_schritte - q, q - zone[1] - NACH * xh_schritte, 0) for q in pos[1:M - 1]])
                    erl[r, 1:M - 1, l] = np.where(abst <= abst.min(), erl[r, 1:M - 1, l], NEG)
        erg[e] = dict(ids=np.array(ids), F=F, maske=mk, M=Ms, text=T, L=Ls, erl=erl, erl0=erl0)
    return erg


def berichtigen(woerter, urteil, log=True):
    """Falsch gelesene Wörter (z. B. „Rosen“ statt „Regen“) neu beschriften: Das Modell, das dieses
    Wort nie gesehen hat, liest eindeutig etwas anderes, und das ist ein echtes Wort."""
    from wordfreq import zipf_frequency
    eigene = Counter(w["text"] for w in woerter)
    n, bsp = 0, []
    for w in woerter:
        r = urteil.get(w["nr"])
        if not r or w["quelle_text"] == "vorgabe" or w.get("grenzen_fest"):
            continue
        alt, neu = w["text"], r["frei"]
        if neu == alt or r["lp"] > -4 or len(neu) < 2 or not neu.isalpha():
            continue
        h = max(zipf_frequency(neu, "de"), zipf_frequency(neu, "en"))
        gemischt = not (neu[1:].islower() or neu.isupper())
        if not gemischt and (h >= (3.0 if len(neu) > 3 else 5.0) or (eigene[neu] >= 2 and len(neu) > 3)):
            w["text"] = neu
            n += 1
            bsp.append(f"{alt}→{neu}")
    if log:
        print(f"{n} Wörter neu beschriftet:", ", ".join(bsp[:80]), flush=True)


def trainieren(eimer, gewicht, C, runden, seed, log="", ps=None):
    key = jax.random.PRNGKey(seed)
    lr = 2.5e-3 if ps is None else 8e-4
    if ps is None:
        ps = netz_init(key, C)
    if not runden:
        return ps
    bs = {12: 48, 18: 40, 26: 28, 38: 18, 56: 12, 84: 8}
    train = {e: np.flatnonzero(gewicht[d["ids"]] > 0) for e, d in eimer.items()}
    schritte = sum(int(np.ceil(len(t) / bs[e])) for e, t in train.items()) * runden
    opt = optax.chain(optax.clip_by_global_norm(1.0),
                      optax.adamw(optax.warmup_cosine_decay_schedule(1e-4, lr, schritte // 15, schritte, 3e-5),
                                  weight_decay=0.02))
    zustand = opt.init(ps)

    @jax.jit
    def schritt(ps, zustand, b, key):
        v, g = jax.value_and_grad(verlust)(ps, *b, key)
        u, zustand = opt.update(g, zustand, ps)
        return optax.apply_updates(ps, u), zustand, v
    rng = np.random.default_rng(seed)
    for r in range(runden):
        t0 = time.time()
        plan = []
        for e, t in train.items():
            q = rng.permutation(t)
            plan += [(e, np.resize(q[i:i + bs[e]], bs[e])) for i in range(0, len(q), bs[e])]
        rng.shuffle(plan)
        vs = []
        for e, ix in plan:
            d = eimer[e]
            key, k = jax.random.split(key)
            b = tuple(d[n][ix] for n in ("F", "maske", "M", "text", "L", "erl")) + (gewicht[d["ids"][ix]],)
            ps, zustand, v = schritt(ps, zustand, b, k)
            vs.append(float(v))
        if r % 4 == 0 or r == runden - 1:
            print(f"{log} Runde {r + 1}/{runden}: Verlust {np.mean(vs):.3f} ({time.time() - t0:.0f} s)", flush=True)
    return ps


def beste_lesart(s, maske, M, zeichen):
    """Viterbi ohne Vorgabe: (Text, Grenzen)"""
    e = s.max(-1)
    c = s.argmax(-1)
    best = np.full(M, -np.inf)
    best[0] = 0
    vor = np.zeros(M, int)
    for b in range(1, M):
        for k in range(min(K_SPANNE, b)):
            if maske[b, k] and best[b - 1 - k] + e[b, k] > best[b]:
                best[b] = best[b - 1 - k] + e[b, k]
                vor[b] = k
    if not np.isfinite(best[M - 1]):
        return "", []
    b, t, g = M - 1, [], []
    while b > 0:
        t.append(zeichen[c[b, vor[b]]])
        b = b - 1 - vor[b]
        g.append(b)
    return "".join(t[::-1]), g[::-1]


def erzwungen(s, maske, M, text, erl, index):
    """Viterbi mit Vorgabe-Text: Kandidatennummern der Grenzen [0, ..., M-1]"""
    n = len(text)
    D = np.full((n + 1, M), -np.inf)
    Z = np.zeros((n + 1, M), int)
    D[0, 0] = 0
    for l in range(1, n + 1):
        c = index.get(text[l - 1], 0)
        for b in range(l, M):
            for k in range(min(K_SPANNE, b)):
                v = D[l - 1, b - 1 - k]
                if maske[b, k] and v > -np.inf:
                    v = v + s[b, k, c] + erl[b, l - 1]
                    if v > D[l, b]:
                        D[l, b], Z[l, b] = v, k
    if D[n, M - 1] < NEG / 2:
        return None
    b, g = M - 1, [M - 1]
    for l in range(n, 0, -1):
        b = b - 1 - Z[l, b]
        g.append(b)
    return g[::-1]


def noten(gn, gz, g, pos, text, index, tol=5):
    """Je Buchstabe: Wahrscheinlichkeit (freie Lesart), dass hier genau dieser Buchstabe steht;
    je Grenze: Wahrscheinlichkeit ihrer Lage bei bekanntem Text. Beides mit kleiner Toleranz in der Lage."""
    nah = [np.flatnonzero(np.abs(pos - pos[b]) <= tol) for b in g]
    s = []
    for l, z in enumerate(text):
        c = index.get(z, 0)
        s.append(sum(float(gn[b, b - 1 - a, c]) for a in nah[l] for b in nah[l + 1] if 0 <= b - 1 - a < K_SPANNE))
    m = [float(gz[nah[l + 1], :, index.get(text[l], 0)].sum()) for l in range(len(text) - 1)]
    return [round(min(x, 1.0), 3) for x in s], [round(min(x, 1.0), 3) for x in m]


def main():
    seiten_pfad, ausr_pfad, ziel = sys.argv[1:4]
    runden, falten = arg("--runden", 24), arg("--falten", 4)
    alle = json.load(open(ausr_pfad))["woerter"]
    woerter = [dict(w, nr=i) for i, w in enumerate(alle) if w.get("ausr")]
    n0 = arg("--nur", 0)
    if n0:
        woerter = woerter[:n0]
    start, zeichen = {}, None
    if "--start" in sys.argv:
        urteil = {}
        for p in arg("--start", "").split(","):
            d = pickle.load(open(p, "rb"))
            zeichen = d["zeichen"]
            start.update(zip(d["falten"], d["modelle"]))
            urteil.update({nr: r for nr, r in zip(d["schluessel"], d["ergebnis"]) if r})
        for w in woerter:   # frühere Berichtigungen übernehmen
            w["text"] = urteil.get(w["nr"], {}).get("text", w["text"])
        if runden:
            berichtigen(woerter, urteil)
    seiten = json.load(open(seiten_pfad))
    for w in woerter:
        punkte_abtrennen(w, seiten[w["seite"]])
    del seiten
    zaehl = Counter(c for w in woerter for c in w["text"])
    if zeichen is None:
        zeichen = ["□"] + sorted(c for c, n in zaehl.items() if n >= 5)
    elif runden:   # neue Zeichen an die früheren Modelle anhängen
        neu = sorted(c for c, n in zaehl.items() if n >= 5 and c not in zeichen)
        zeichen = zeichen + neu
        for f, ps in start.items():
            W, b = ps[-1]
            start[f] = ps[:-1] + [(np.pad(W, ((0, 0), (0, len(neu)))), np.pad(b, (0, len(neu)), constant_values=-3.0))]
        print("neue Zeichen:", "".join(neu))
    index = {c: i for i, c in enumerate(zeichen)}
    t0 = time.time()
    merk = daten_laden(seiten_pfad, woerter)
    print(f"{len(woerter)} Wörter, {len(zeichen)} Zeichen, Merkmale {time.time() - t0:.0f} s", flush=True)
    eimer = eimer_bauen(woerter, merk, index)
    lagen = [m and m[2] for m in merk]
    del merk
    for e, d in sorted(eimer.items()):
        print(" Eimer", e, len(d["ids"]))
    grund = np.array([0.0 if w["stift"] >= 1.1 and not w.get("grenzen_fest") else
                      (6.0 if w.get("grenzen_fest") else 2.0 if w["quelle_text"] == "vorgabe" else 1.0) for w in woerter],
                     dtype=np.float32)
    # Falten nach Zeilen, damit Nachbarwörter zusammenbleiben
    falte = np.array([hash((w["seite"], w["zeile"])) % falten for w in woerter])
    beurteilt = jax.jit(beurteilen)
    ergebnis = [None] * len(woerter)
    modelle = []
    nur = [int(x) for x in arg("--falte", ",".join(map(str, range(falten)))).split(",")]
    for f in nur:
        ps = trainieren(eimer, np.where(falte == f, 0, grund).astype(np.float32), len(zeichen), runden, 11 + f, f"[{f}]",
                        start.get(f))
        modelle.append(jax.tree.map(np.asarray, ps))
        treffer = zeich = 0
        hand, hand_ok = 0, 0
        for e, d in eimer.items():
            t = np.flatnonzero(falte[d["ids"]] == f)
            for i in range(0, len(t), 32):
                ix = np.resize(t[i:i + 32], 32)
                s, n, z, gn, gz = [np.asarray(v) for v in beurteilt(ps, *[d[k][ix] for k in ("F", "maske", "M", "text", "L", "erl")])]
                for r in range(min(32, len(t) - i)):
                    nr = d["ids"][ix[r]]
                    w, M, mk = woerter[nr], int(d["M"][ix[r]]), d["maske"][ix[r]]
                    frei, _ = beste_lesart(s[r], mk, M, zeichen)
                    g = erzwungen(s[r], mk, M, w["text"], d["erl"][ix[r]], index)
                    if g is None:
                        continue
                    if any(w.get("grenzen_fest") or []):   # findet das Modell die Handtrennung auch ohne sie zu kennen?
                        g0 = erzwungen(s[r], mk, M, w["text"], d["erl0"][ix[r]], index)
                        for l, zone in enumerate(w["grenzen_fest"]):
                            if zone and g0:
                                hand += 1
                                hand_ok += d["erl"][ix[r]][g0[l + 1], l] > NEG / 2
                    sn, mn = noten(gn[r], gz[r], np.array(g), np.asarray(lagen[nr]), w["text"], index)
                    ergebnis[nr] = {"text": w["text"], "lp": float(z[r] - n[r]), "frei": frei, "grenzen": g,
                                    "s": sn, "m": mn}
                    treffer += frei == w["text"]
                    zeich += 1
        print(f"[{f}] ungesehene Wörter exakt gelesen: {treffer}/{zeich} = {treffer / max(zeich, 1):.3f}, "
              f"Handtrennungen ungesehen getroffen: {hand_ok}/{hand}", flush=True)
    pickle.dump({"zeichen": zeichen, "modelle": modelle, "falten": nur, "ergebnis": ergebnis,
                 "schluessel": [w.get("nr") for w in woerter]}, open(ziel, "wb"))
    print("gespeichert", ziel)


if __name__ == "__main__":
    main()
