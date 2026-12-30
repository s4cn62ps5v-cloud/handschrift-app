// Überleitungsstriche: Buchstaben, die im Original nicht nebeneinander standen, so verbinden, wie es in der
// eigenen Schrift geschieht. Jeder echte Übergang im Schriftpaket (vom Tiefpunkt des einen Buchstabens bis zum
// ersten Hochpunkt des nächsten) ist ein Muster. An einer Naht werden Aus- und Anstrich der beiden Stücke
// entfernt und durch ein passendes Muster ersetzt, dessen Ende auf den Anfang des nächsten Buchstabens rückt.
// Alle Koordinaten entschrägt, in x-Höhen, y nach unten positiv.

export const QUER = new Set([..."AÄHFf"]); // der Querstrich geht in den nächsten Buchstaben über
const KLEIN = /[a-zäöüß]/;
const HUB = 0.08;          // so weit muss die Linie zurücklaufen, damit ein Hoch-/Tiefpunkt zählt
const MAX_MUSTER = 60;     // geprüfte Muster je Naht

const AUSGANG = (z) => ("ovwböO".includes(z) ? "oben" : z === "r" ? "r" : QUER.has(z) ? "quer" : z === "t" ? "t" : /[A-ZÄÖÜ]/.test(z) ? "gross" : "unten");
const EINGANG = (z) => {
  if ("acdgoqäö".includes(z)) return "rund";
  if ("bhklfß".includes(z)) return "schlaufe";
  if ("t".includes(z)) return "t";
  if ("e".includes(z)) return "e";
  if ("s".includes(z)) return "s";
  return "stamm";
};

// Index des letzten Tiefpunkts einer Linie: dort endet der Buchstabe, danach kommt nur noch der Ausstrich
export function ankerLinks(p, zeichen) {
  const n = p.length / 2;
  if (QUER.has(zeichen)) return n - 1;
  let m = n - 1;
  let s = 0;
  for (let i = n - 1; i >= 0; i--) {
    if (i < n - 1) s += Math.hypot(p[2 * i] - p[2 * i + 2], p[2 * i + 1] - p[2 * i + 3]);
    if (p[2 * i + 1] > p[2 * m + 1]) m = i;
    else if (p[2 * i + 1] < p[2 * m + 1] - HUB) break;
    if (s > 2.2) return n - 1;
  }
  return m;
}

// Index des ersten Hochpunkts: dort beginnt der Buchstabe, davor liegt nur der Anstrich
export function ankerRechts(p) {
  const n = p.length / 2;
  let m = 0;
  let s = 0;
  for (let i = 0; i < n; i++) {
    if (i) s += Math.hypot(p[2 * i] - p[2 * i - 2], p[2 * i + 1] - p[2 * i - 1]);
    if (p[2 * i + 1] < p[2 * m + 1]) m = i;
    else if (p[2 * i + 1] > p[2 * m + 1] + HUB) {
      // noch tief unten: das war nur ein geschwungener Anstrich, der Buchstabe kommt erst
      if (p[2 * m + 1] > -0.45 && s < 2.5) {
        m = i;
        continue;
      }
      // kleiner Haken am Anfang (erst kurz abwärts, dann hoch)?
      if (s < 0.5) {
        let k = i;
        let t = 0;
        while (k + 1 < n && t < 0.7 && p[2 * k + 1] >= p[2 * m + 1] - 0.15) {
          k++;
          t += Math.hypot(p[2 * k] - p[2 * k - 2], p[2 * k + 1] - p[2 * k - 1]);
        }
        if (k < n && p[2 * k + 1] < p[2 * m + 1] - 0.15) {
          m = k;
          i = k;
          s = 1;
          continue;
        }
      }
      break;
    }
  }
  return p[2 * m + 1] > -0.45 ? 0 : m; // kein Hochpunkt gefunden: nichts abschneiden
}

function richtung(p, i, weite, vor) {
  const n = p.length / 2;
  let j = i;
  let s = 0;
  const d = vor ? 1 : -1;
  while (s < weite && j + d >= 0 && j + d < n) {
    s += Math.hypot(p[2 * (j + d)] - p[2 * j], p[2 * (j + d) + 1] - p[2 * j + 1]);
    j += d;
  }
  if (j === i) return NaN;
  return vor ? Math.atan2(p[2 * j + 1] - p[2 * i + 1], p[2 * j] - p[2 * i]) : Math.atan2(p[2 * i + 1] - p[2 * j + 1], p[2 * i] - p[2 * j]);
}

function winkel(a, b) {
  if (!Number.isFinite(a) || !Number.isFinite(b)) return 0.6;
  const d = Math.abs(a - b) % (2 * Math.PI);
  return d > Math.PI ? 2 * Math.PI - d : d;
}

// Umriss eines Buchstabens zur Nachbarseite hin: je Höhenstufe das äußerste x (seite 1 = rechts, -1 = links)
// (nur oberhalb der Grundlinie: unten liegen Aus- und Anstriche oft übereinander)
const STUFEN = 10; // Höhe -1.25 bis -0.25, je 0.1
function umriss(linien, seite) {
  const u = new Float32Array(STUFEN).fill(NaN);
  const setzen = (x, y) => {
    const k = Math.floor((y + 1.25) * 10);
    if (k >= 0 && k < STUFEN && !(u[k] * seite >= x * seite)) u[k] = x;
  };
  for (const p of linien) {
    for (let i = 0; i + 3 < p.length; i += 2) {
      const n = Math.max(1, Math.ceil(Math.abs(p[i + 3] - p[i + 1]) / 0.07));
      for (let k = 0; k <= n; k++) setzen(p[i] + ((p[i + 2] - p[i]) * k) / n, p[i + 1] + ((p[i + 3] - p[i + 1]) * k) / n);
    }
  }
  return u;
}

// Freier Platz zwischen zwei Umrissen (engste Stelle, auch schräg über eine Stufe)
function luft(l, r) {
  let m = Infinity;
  for (let k = 0; k < STUFEN; k++) {
    for (let d = -1; d <= 1; d++) {
      const v = r[k + d] - l[k];
      if (v < m) m = v;
    }
  }
  return Number.isFinite(m) ? m : null;
}

// letzte/erste `weite` Bogenlänge der Linie ab Index i (Körper des Buchstabens am Übergang)
function koerper(p, i, weite, vor) {
  let s = 0;
  let j = i;
  const n = p.length / 2;
  const d = vor ? 1 : -1;
  while (s < weite && j + d >= 0 && j + d < n) {
    s += Math.hypot(p[2 * (j + d)] - p[2 * j], p[2 * (j + d) + 1] - p[2 * j + 1]);
    j += d;
  }
  return vor ? p.subarray(2 * i, 2 * j + 2) : p.subarray(2 * j, 2 * i + 2);
}
const KOERPER = 4;

// Buchstabenkörper ohne den Strich, der zum Nachbarn führt (bei Kleinbuchstaben)
function ohneAusstrich(linien, zeichen) {
  return linien.map((p, k) => koerper(p, k === linien.length - 1 && KLEIN.test(zeichen) ? ankerLinks(p, zeichen) : p.length / 2 - 1, KOERPER, false));
}
function ohneAnstrich(linien) {
  return linien.map((p, k) => koerper(p, k === 0 ? ankerRechts(p) : 0, KOERPER, true));
}

// Großes L: Der Fuß muss flach bleiben, sonst sieht es aus wie C oder l.
const L_FUSS = [0.5, 0.8];  // Stellen rechts der Ecke, an denen die Höhe geprüft wird (x-Höhen)
// So viel Fuß (waagrecht ab der Ecke) hat die Linie bis zum Punkt i schon
function fussLaenge(p, i) {
  let x = p[2 * i];
  for (let k = i; k >= 0 && p[2 * k + 1] > p[2 * i + 1] - 0.2; k--) x = Math.min(x, p[2 * k]);
  return p[2 * i] - x;
}
// Wie weit steigt ein Muster (beginnt bei 0/0) dort an, wenn der Fuß schon `da` lang ist?
function fussAnstieg(pts, da) {
  const n = pts.length / 2;
  let s = 0;
  for (const w of L_FUSS) {
    let k = 0;
    while (k < n - 1 && pts[2 * k] < w - da) k++;
    s -= pts[2 * k + 1];
  }
  return s / 2;
}

export class Uebergaenge {
  // schrift: Schrift mit woerter, stueck(); sicher(w, i): Grenze i verlässlich?
  constructor(schrift, sicher, entschraegen) {
    this.muster = new Map();     // Schlüssel → Muster
    this.absetzen = new Map();   // Buchstabe oder Paar → [abgesetzt, gesamt]
    this.luecken = new Map();    // Buchstabe oder Paar → Abstände Ende → Neubeginn beim Absetzen
    for (const w of schrift.woerter) {
      for (let i = 1; i < w.z.length; i++) {
        const a = w.z[i - 1];
        const b = w.z[i];
        if (!/[A-Za-zäöüßÄÖÜ]/.test(a) || !KLEIN.test(b)) continue;
        const ab = w.gt[i - 1] === "a";
        for (const k of [a, a + b]) {
          const z = this.absetzen.get(k) ?? [0, 0];
          z[0] += ab ? 1 : 0;
          z[1] += 1;
          this.absetzen.set(k, z);
        }
        if (!sicher(w, i)) continue;
        const L = schrift.stueck(w, i - 1, i).haupt.map((p) => entschraegen(p, w.nb));
        const R = schrift.stueck(w, i, i + 1).haupt.map((p) => entschraegen(p, w.nb));
        if (!L.length || !R.length) continue;
        if (ab) this.#luecke(a, b, L, R);
        else this.#aufnehmen(a, b, L[L.length - 1], R[0]);
      }
    }
  }

  #luecke(a, b, L, R) {
    const v = luft(umriss(ohneAusstrich(L, a), 1), umriss(ohneAnstrich(R), -1));
    if (v === null) return;
    for (const k of [a + b, a + "|" + EINGANG(b), a]) {
      if (!this.luecken.has(k)) this.luecken.set(k, []);
      this.luecken.get(k).push(v);
    }
  }

  #aufnehmen(a, b, l, r) {
    const i = ankerLinks(l, a);
    const j = ankerRechts(r);
    const nl = l.length / 2;
    const pts = new Float32Array((nl - i) * 2 + j * 2);
    pts.set(l.subarray(2 * i), 0);
    pts.set(r.subarray(2, 2 * j + 2), (nl - i) * 2);
    const n = pts.length / 2;
    if (n < 3) return;
    const frei = luft(umriss([koerper(l, i, KOERPER, false)], 1), umriss([koerper(r, j, KOERPER, true)], -1));
    const x0 = pts[0];
    const y0 = pts[1];
    let bogen = 0;
    let rueck = 0;
    for (let k = 0; k < n; k++) {
      pts[2 * k] -= x0;
      pts[2 * k + 1] -= y0;
      if (k) {
        bogen += Math.hypot(pts[2 * k] - pts[2 * k - 2], pts[2 * k + 1] - pts[2 * k - 1]);
        rueck += Math.max(0, pts[2 * k - 2] - pts[2 * k]);
      }
    }
    const dx = pts[2 * n - 2];
    if (dx < -0.2 || dx > 2.6 || bogen > 4 || rueck > 0.8) return; // kein sauberer Übergang
    const m = { pts, dx, dy: pts[2 * n - 1], y0, ein: richtung(l, i, 0.25, false), aus: richtung(r, j, 0.25, true), frei };
    for (const [k, stufe] of [[a + b, 0], [a + "|" + EINGANG(b), 1], [AUSGANG(a) + "|" + b, 2], [AUSGANG(a) + "||" + EINGANG(b), 3]]) {
      if (!this.muster.has(k)) this.muster.set(k, { stufe, liste: [] });
      this.muster.get(k).liste.push(m);
    }
  }

  // Wie oft setzt die Hand zwischen a und b ab (0..1)?
  absetzAnteil(a, b) {
    if (!KLEIN.test(b) || !/[A-Za-zäöüßÄÖÜ]/.test(a)) return 1;
    const l = this.absetzen.get(a) ?? [0.5, 1];
    const grund = (l[0] + 0.2) / (l[1] + 0.4);
    const p = this.absetzen.get(a + b) ?? [0, 0];
    return (p[0] + 3 * grund) / (p[1] + 3);
  }

  // Absetzen: Verschiebung des rechten Stücks, damit zwischen den Buchstaben so viel Luft bleibt wie im Original
  versatz(links, rechts, a, b, rng) {
    const frei = luft(umriss(ohneAusstrich(links.slice(-2), a), 1), umriss(ohneAnstrich(rechts.slice(0, 2)), -1));
    if (frei === null) return null;
    for (const k of [a + b, a + "|" + EINGANG(b), a]) {
      const v = this.luecken.get(k);
      if (v && v.length >= 5) {
        const s = v.sortiert ? v : Object.assign(v.sort((x, y) => x - y), { sortiert: true });
        return s[Math.floor((0.45 + 0.4 * rng.zahl()) * s.length)] - frei;
      }
    }
    return null;
  }

  // Linke Linie l (fest platziert) und rechte Linie r (y stimmt, x noch frei) verbinden.
  // Ergebnis: { linie, dx } mit der durchgehenden Linie und der Verschiebung des rechten Stücks, oder null.
  verbinden(l, r, a, b, rng) {
    const i = ankerLinks(l, a);
    const j = ankerRechts(r);
    const soll = r[2 * j + 1] - l[2 * i + 1];
    const ein = richtung(l, i, 0.25, false);
    const aus = richtung(r, j, 0.25, true);
    // Luft zwischen den Buchstabenkörpern, wenn beide Anker übereinander lägen
    const uL = umriss([koerper(l, i, KOERPER, false)], 1);
    const uR = umriss([koerper(r, j, KOERPER, true)], -1);
    const frei0 = luft(uL, uR);
    const versatz0 = r[2 * j] - l[2 * i];
    const korrektur = (m) => (m.frei === null || frei0 === null ? 0 : m.frei - (frei0 - versatz0 + m.dx));
    const fuss = a === "L" ? fussLaenge(l, i) : 0;
    let best = null;
    let bk = Infinity;
    const schluessel = [a + b, a + "|" + EINGANG(b), AUSGANG(a) + "|" + b, AUSGANG(a) + "||" + EINGANG(b)];
    if (a === "L") schluessel.push("unten|" + b, "unten||" + EINGANG(b)); // unter mehr Mustern nach einem flachen suchen
    for (const k of schluessel) {
      const e = this.muster.get(k);
      if (!e) continue;
      const n = Math.min(a === "L" ? 5 * MAX_MUSTER : MAX_MUSTER, e.liste.length);
      const start = rng.ganz(e.liste.length);
      const schritt = Math.max(1, Math.floor(e.liste.length / n));
      for (let q = 0; q < n; q++) {
        const m = e.liste[(start + q * schritt) % e.liste.length];
        const c = 0.25 * e.stufe + 2 * Math.abs(m.dy - soll) + 2 * Math.abs(m.y0 - l[2 * i + 1])
          + 0.4 * winkel(m.ein, ein) + 0.4 * winkel(m.aus, aus) + 0.5 * Math.min(1, Math.abs(korrektur(m))) + 0.25 * rng.zahl()
          + (a === "L" ? 4 * Math.max(0, fussAnstieg(m.pts, fuss) - 0.2) : 0);
        if (c < bk) {
          bk = c;
          best = m;
        }
      }
      if (a !== "L" && best && e.liste.length >= 12 && bk < 0.7) break; // gute eigene Muster reichen
    }
    if (!best) return null;
    const m = best.pts;
    const n = m.length / 2;
    // Ende des Musters auf den Hochpunkt des nächsten Buchstabens ziehen; der Versatz wächst weich entlang der Linie
    const ex = Math.max(-0.4, Math.min(0.8, korrektur(best)));
    const ey = soll - best.dy;
    const bogen = new Float32Array(n);
    for (let k = 1; k < n; k++) bogen[k] = bogen[k - 1] + Math.hypot(m[2 * k] - m[2 * k - 2], m[2 * k + 1] - m[2 * k - 1]);
    const ax = l[2 * i];
    const ay = l[2 * i + 1];
    const dx = ax + best.dx + ex - r[2 * j];
    const nr = r.length / 2;
    const linie = new Float32Array(2 * (i + n + nr - j - 1));
    linie.set(l.subarray(0, 2 * i), 0);
    for (let k = 0; k < n; k++) {
      const t = bogen[k] / (bogen[n - 1] || 1);
      const g = t * t * (3 - 2 * t);
      linie[2 * (i + k)] = ax + m[2 * k] + g * ex;
      linie[2 * (i + k) + 1] = ay + m[2 * k + 1] + g * ey;
    }
    for (let k = j + 1; k < nr; k++) {
      const o = 2 * (i + n + k - j - 1);
      linie[o] = r[2 * k] + dx;
      linie[o + 1] = r[2 * k + 1];
    }
    return { linie, dx, kosten: bk, von: i, bis: i + n - 1 };
  }
}
