// Kern der Handschrift: Wörter aus echten Strich-Stücken des Schriftpakets zusammensetzen.
//
// Jedes Wort im Paket besteht aus Hauptstrichen (Polylinien), Buchstabengrenzen
// (Punkt-Indizes) mit Grenztyp und nachträglichen Strichen (i-Punkte, t-Striche ...).
// Koordinaten: x-Höhen-Einheiten, x ab linkem Wortrand, y ab Grundlinie (nach unten positiv).
//
// Ein neues Wort wird wie bei der Sprachsynthese per "Unit Selection" gebaut:
// Kandidaten sind echte Teilstücke (ganze Wörter, Silben, Buchstabengruppen) mit sicher
// erkannten Grenzen. Gewählt wird die Folge mit den geringsten Kosten aus
//   - Stückkosten (wenige, lange, sauber erkannte Stücke; Abwechslung),
//   - Nahtkosten (passen Schreibrichtung und Höhe an der Schnittstelle zusammen?).
// Passen zwei Stücke nicht direkt zusammen, verbindet sie ein echter Überleitungsstrich (uebergang.js). Abgesetzt
// wird nur dort, wo es auch in den Notizen üblich ist (nach i, Umlauten, vielen Großbuchstaben).

import { akzenteTrennen, akzentZeichnen } from "./akzente.js";
import { Uebergaenge, QUER } from "./uebergang.js";

const SATZ = new Set([...".,:;!?-()[]\"'„“‚‘/"]);

const MAX_STUECK = 16;     // längstes gesuchtes Teilstück (Zeichen)
const MAX_KANDIDATEN = 16; // pro Teilstück geprüfte Fundstellen
// Noten 0..100 aus dem Schriftpaket: s = "dieses Teilstück ist eindeutig genau dieser Buchstabe",
// m = "die Buchstabengrenze liegt genau hier".
const GRENZE_MIN = 80;     // Schnittstellen müssen sicher sein
const S_RAND_MIN = 80;     // Buchstaben direkt an einer Schnittstelle
const S_INNEN_MIN = 50;    // übrige Buchstaben eines Teilstücks
const S_GANZ_MIN = 15;     // ganze Wörter (die Trennung spielt dort keine Rolle)
const MIN_PROBEN = 4;      // gibt es weniger saubere Proben eines Zeichens, helfen die besten übrigen aus
const RICHTUNG_LAENGE = 0.3; // Bogenlänge (x-Höhen) für die Schreibrichtung an einer Grenze
const OBEN_KOSTEN = 1.5;   // Naht nach oben endenden Buchstaben mit unpassendem Folgestück
const UEBERGANG_KOSTEN = 0.5; // Naht mit einem neuen Überleitungsstrich aus echten Übergängen
const DEUTLICH = 0.75;     // so oft wird statt einer leicht verwechselbaren Form eine klare gesucht
const LOCH_MAX = 0.35;     // größter Abstand zwischen zwei Kleinbuchstaben beim Absetzen (x-Höhen)
const NAHT_RADIUS = 0.16;  // so viel wird an einer Naht weich neu gezogen (x-Höhen)

const RUND = new Set([..."acdgoqäö"]);

const KLEIN = /[a-zäöüß]/;

function klasseAusgang(z) {
  if (!z) return "rand";
  if ("bovwBOVWö".includes(z)) return "oben";
  if (/[a-zäüß]/.test(z)) return "unten";
  if (/[A-ZÄÖÜ]/.test(z)) return "gross";
  if (/[0-9]/.test(z)) return "ziffer";
  return "zeichen";
}

function klasseEingang(z) {
  if (!z) return "rand";
  if ("acdgoqäö".includes(z)) return "rund";
  if ("bfhklt".includes(z)) return "schlaufe";
  if ("es".includes(z)) return "tief";
  if (/[a-zß]/.test(z) || "ü".includes(z)) return "stamm";
  if (/[A-ZÄÖÜ]/.test(z)) return "gross";
  if (/[0-9]/.test(z)) return "ziffer";
  return "zeichen";
}

function kontextKosten(quelle, ziel, klasse) {
  if (quelle === ziel) return 0;
  const a = klasse(quelle);
  const b = klasse(ziel);
  if (a === b) return 0.2;
  // o, v, w, b enden oben: Folgebuchstaben aus anderem Zusammenhang setzen unten an ("o" sähe aus wie "a")
  if (a === "oben" || b === "oben") return OBEN_KOSTEN;
  return 0.5;
}

function winkelDiff(a, b) {
  if (!Number.isFinite(a) || !Number.isFinite(b)) return 1;
  let d = Math.abs(a - b) % (2 * Math.PI);
  if (d > Math.PI) d = 2 * Math.PI - d;
  return d;
}

export class Schrift {
  constructor(paket) {
    this.skala = paket.skala;
    this.stat = paket.statistik;
    if ((paket.version ?? 1) < 2) throw new Error("Dieses Schriftpaket ist veraltet. Bitte einmal das neue Schriftpaket laden.");
    this.stiftBreite = paket.stift?.breite_pt ?? 0.992;
    this.woerter = paket.woerter.map((w) => this.#dekodieren(w));
    this.unterstriche = (paket.unterstriche || []).map((u) => {
      const pts = new Float32Array(u.p.length);
      for (let i = 0; i < u.p.length; i++) pts[i] = u.p[i] / this.skala;
      return { pts, links: u.links, rechts: u.rechts, dick: u.dick };
    });
    for (const w of this.woerter) this.#grenzMerkmale(w);
    this.#indexBauen();
    this.#lueckenSammeln();
    this.uebergaenge = new Uebergaenge(this, (w, i) => this.#sicher(w, i), entschraegen);
    this.nutzung = new Map();
  }

  #dekodieren(w) {
    const s = this.skala;
    const teile = w.p.map((t) => Float32Array.from(t, (v) => v / s));
    const vStart = [];
    let n = 0;
    for (const t of teile) {
      vStart.push(n);
      n += t.length / 2;
    }
    return {
      t: w.t,
      z: Array.from(w.t),
      s: w.s,
      m: w.m,
      xh: w.xh,
      nb: w.nb,
      teile,
      vStart,
      vGesamt: n,
      g: w.g,
      gt: w.gt,
      u: w.u || [],
      d: w.d.map(([b, p]) => ({ b, pts: Float32Array.from(p, (v) => v / s) })),
    };
  }

  // Teil (Strich) und lokaler Index eines globalen Punktindex
  #finde(w, V) {
    let ti = w.vStart.length - 1;
    while (ti > 0 && w.vStart[ti] > V) ti--;
    return [ti, V - w.vStart[ti]];
  }

  // Schreibrichtung (entschrägt) vor bzw. nach einem Punkt, innerhalb desselben Strichs
  #richtung(w, V, rueckwaerts) {
    const [ti, li] = this.#finde(w, V);
    const p = w.teile[ti];
    const n = p.length / 2;
    const X = (i) => p[2 * i] + w.nb * p[2 * i + 1];
    const Y = (i) => p[2 * i + 1];
    let s = 0;
    let i = li;
    const schritt = rueckwaerts ? -1 : 1;
    while (s < RICHTUNG_LAENGE && i + schritt >= 0 && i + schritt < n) {
      s += Math.hypot(X(i + schritt) - X(i), Y(i + schritt) - Y(i));
      i += schritt;
    }
    if (i === li) return NaN;
    const dx = rueckwaerts ? X(li) - X(i) : X(i) - X(li);
    const dy = rueckwaerts ? Y(li) - Y(i) : Y(i) - Y(li);
    return Math.atan2(dy, dx);
  }

  #grenzMerkmale(w) {
    const n = w.z.length;
    w.gIn = new Float32Array(n + 1).fill(NaN);
    w.gOut = new Float32Array(n + 1).fill(NaN);
    w.gY = new Float32Array(n + 1).fill(NaN);
    for (let g = 1; g < n; g++) {
      const V = w.g[g - 1];
      const typ = w.gt[g - 1];
      if (V === undefined || V <= 0 || V >= w.vGesamt) continue;
      const ende = typ === "a" ? V - 1 : V;
      w.gIn[g] = this.#richtung(w, ende, true);
      w.gOut[g] = this.#richtung(w, V, false);
      const [ti, li] = this.#finde(w, V);
      w.gY[g] = w.teile[ti][2 * li + 1];
    }
  }

  // Grenze i (zwischen Buchstabe i-1 und i) gilt als sicher?
  #sicher(w, i) {
    if (i <= 0 || i >= w.z.length) return true;
    return w.m[i - 1] >= GRENZE_MIN && Math.min(w.s[i - 1], w.s[i]) >= S_RAND_MIN;
  }

  #indexBauen() {
    this.index = new Map();
    const eintragen = (key, wi, a, b) => {
      let liste = this.index.get(key);
      if (!liste) this.index.set(key, (liste = []));
      liste.push(wi, a, b);
    };
    const reserve = new Map(); // Zeichen → weniger sichere Einzelproben
    this.woerter.forEach((w, wi) => {
      const n = w.z.length;
      const sicher = [];
      for (let i = 0; i <= n; i++) sicher.push(this.#sicher(w, i));
      for (let a = 0; a < n; a++) {
        if (!(sicher[a] && sicher[a + 1]) && n > 1) {
          const note = w.s[a] + 0.5 * Math.min(a ? w.m[a - 1] : 100, a < n - 1 ? w.m[a] : 100);
          if (!reserve.has(w.z[a])) reserve.set(w.z[a], []);
          reserve.get(w.z[a]).push([note, wi, a]);
        }
        if (!sicher[a]) continue;
        let key = "";
        let sMin = 100;
        for (let b = a + 1; b <= Math.min(n, a + MAX_STUECK); b++) {
          key += w.z[b - 1];
          sMin = Math.min(sMin, w.s[b - 1]);
          if (!sicher[b]) continue;
          if (sMin < (a === 0 && b === n ? S_GANZ_MIN : S_INNEN_MIN)) continue;
          eintragen(key, wi, a, b);
        }
      }
    });
    for (const [z, liste] of reserve) {
      const fehlen = MIN_PROBEN - (this.index.get(z)?.length ?? 0) / 3;
      if (fehlen <= 0) continue;
      liste.sort((x, y) => y[0] - x[0]);
      for (const [, wi, a] of liste.slice(0, fehlen)) eintragen(z, wi, a, a + 1);
    }
  }

  // Abstände an echten Absetz-Stellen innerhalb von Wörtern (für Lücken zwischen Stücken)
  #lueckenSammeln() {
    const luecken = [];
    for (const w of this.woerter) {
      for (let i = 1; i < w.z.length; i++) {
        if (w.gt[i - 1] !== "a" || !this.#sicher(w, i)) continue;
        const links = this.stueck(w, 0, i);
        const rechts = this.stueck(w, i, w.z.length);
        const lx = maxX(links.haupt, w.nb);
        const rx = minX(rechts.haupt, w.nb);
        if (Number.isFinite(lx) && Number.isFinite(rx)) luecken.push(rx - lx);
      }
    }
    luecken.sort((a, b) => a - b);
    const q = [];
    for (let i = 0; i <= 20; i++) q.push(luecken[Math.floor((i / 20) * (luecken.length - 1))] ?? 0.1);
    this.absetzLuecke = q;
  }

  hat(zeichen) {
    return this.index.has(zeichen);
  }

  // Teilstück aus Buchstaben a..b-1 eines Paketworts (Quellkoordinaten)
  stueck(w, a, b) {
    const n = w.z.length;
    const S = a === 0 ? 0 : w.g[a - 1];
    const startTyp = a === 0 ? "start" : w.gt[a - 1];
    let E;
    let endTyp;
    if (b === n) {
      E = w.vGesamt - 1;
      endTyp = "ende";
    } else {
      endTyp = w.gt[b - 1];
      E = endTyp === "a" ? w.g[b - 1] - 1 : w.g[b - 1];
    }
    const haupt = [];
    w.teile.forEach((t, ti) => {
      const vs = w.vStart[ti];
      const ve = vs + t.length / 2 - 1;
      const von = Math.max(S, vs);
      const bis = Math.min(E, ve);
      if (bis < von) return;
      haupt.push(t.slice((von - vs) * 2, (bis - vs + 1) * 2));
    });
    const nach = w.d.filter((d) => d.b >= a && d.b < b).map((d) => d.pts);
    return { haupt, nach, startTyp, endTyp };
  }

  // Kosten der Naht zwischen linkem Stück (endet bei Grenze bL von wL) und rechtem (beginnt bei aR von wR)
  // absetzen: Setzt die Hand zwischen diesen beiden Buchstaben ab?
  #naht(wL, bL, wR, aR, zielLinks, zielRechts, absetzen) {
    const tL = bL === wL.z.length ? "e" : wL.gt[bL - 1];
    const tR = aR === 0 ? "s" : wR.gt[aR - 1];
    const offenL = tL === "e" || tL === "a";
    const offenR = tR === "s" || tR === "a";
    if (/[a-zäöüß]/.test(zielRechts) && /[A-Za-zÄÖÜäöüß]/.test(zielLinks)) {
      if (absetzen) return (offenL ? 0 : 0.35) + (offenR ? 0.1 : 0.35);
      // f, A, H ... ohne ihren durchgezogenen Querstrich lassen sich nicht verbinden
      if (offenL && QUER.has(zielLinks)) return 1.6;
      const neu = UEBERGANG_KOSTEN + (offenL ? 0.1 : 0) + (offenR ? 0.1 : 0);
      return offenL || offenR ? neu : Math.min(neu, this.#direkt(wL, bL, wR, aR, zielLinks, zielRechts));
    }
    if (offenL && offenR) return SATZ.has(zielLinks) || SATZ.has(zielRechts) ? 0 : 0.15;
    if (offenL !== offenR) return SATZ.has(zielLinks) || SATZ.has(zielRechts) ? 0.1 : 0.7;
    return this.#direkt(wL, bL, wR, aR, zielLinks, zielRechts);
  }

  // Kosten, zwei auf dem Verbindungsstrich geschnittene Stücke direkt aneinanderzusetzen
  #direkt(wL, bL, wR, aR, zielLinks, zielRechts) {
    const tL = wL.gt[bL - 1];
    const tR = wR.gt[aR - 1];
    let c =
      (tL === tR ? 0 : 0.4) +
      (tL === "t" ? 0 : 0.2) +
      0.75 * winkelDiff(wL.gIn[bL], wR.gIn[aR]) +
      0.75 * winkelDiff(wR.gOut[aR], wL.gOut[bL]) +
      1.6 * Math.abs((wL.gY[bL] || 0) - (wR.gY[aR] || 0));
    // Buchstaben-Kontext: was stand im Original links von R bzw. rechts von L?
    c += kontextKosten(wR.z[aR - 1], zielLinks, klasseAusgang);
    c += kontextKosten(wL.z[bL], zielRechts, klasseEingang);
    return c;
  }

  // Wort bauen. rng: Zufallsquelle. Rückgabe in x-Höhen-Einheiten mit Zielneigung.
  wort(text, rng, { neigung = 0.35, sorgfalt = 1 } = {}) {
    if (text === "„" && !this.index.has("„") && this.index.has('"')) {
      // älteres Schriftpaket: die oberen Anführungszeichen nach unten setzen
      const e = this.wort('"', rng, { neigung, sorgfalt });
      const tiefer = 0.1 - (e.oben + e.unten) / 2;
      return { ...e, haupt: e.haupt.map((p) => verschieben(p, 0, tiefer)), nach: e.nach.map((p) => verschieben(p, 0, tiefer)), oben: e.oben + tiefer, unten: e.unten + tiefer };
    }
    const { z, akzente } = akzenteTrennen(Array.from(text));
    const deutlich = rng.zahl() < DEUTLICH; // leicht verwechselbare Formen (L mit Schlaufe) diesmal meiden?
    const N = z.length;
    // 1. Kandidaten (Knoten) sammeln
    const beginnt = Array.from({ length: N + 1 }, () => []);
    for (let i = 0; i < N; i++) {
      let key = "";
      for (let j = i + 1; j <= Math.min(N, i + MAX_STUECK); j++) {
        key += z[j - 1];
        const liste = this.index.get(key);
        if (!liste) continue;
        const anzahl = liste.length / 3;
        const proben = Math.min(MAX_KANDIDATEN, anzahl);
        const start = anzahl <= MAX_KANDIDATEN ? 0 : rng.ganz(anzahl);
        const schritt = anzahl <= MAX_KANDIDATEN ? 1 : 1 + 2 * rng.ganz(Math.max(1, Math.floor(anzahl / proben)));
        for (let p = 0; p < proben; p++) {
          const k = (start + p * schritt) % anzahl;
          const wi = liste[3 * k];
          const a = liste[3 * k + 1];
          const b = liste[3 * k + 2];
          const w = this.woerter[wi];
          const n = w.z.length;
          const ganz = a === 0 && b === n;
          let c = 1.3 - 0.05 * (j - i);
          let summe = 0;
          let sMin = 100;
          for (let q = a; q < b; q++) {
            summe += w.s[q];
            sMin = Math.min(sMin, w.s[q]);
          }
          c += sorgfalt * (0.8 * (1 - summe / (100 * (b - a))) + (ganz ? 0.3 : 0.6) * (1 - sMin / 100));
          // Wortanfang / Wortende
          if (i === 0 && a > 0) {
            const t = w.gt[a - 1];
            c += t === "a" ? 0.15 : RUND.has(z[0]) ? 1.6 : 0.7;
          }
          if (j === N && b < n) {
            const t = w.gt[b - 1];
            c += t === "a" ? 0.15 : t === "t" ? 0.4 : 0.9;
          }
          // Abwechslung; ganze, echte Wörter dürfen sich aber eher wiederholen als zerstückelt werden
          c += 0.35 * Math.min(ganz ? 2 : 5, this.nutzung.get(wi * 64 + a) || 0);
          c += rng.zahl() * 0.3;
          if (deutlich && w.u.some((q) => q >= a && q < b)) c += 2.5;
          beginnt[i].push({ i, j, wi, a, b, c, best: Infinity, vor: null });
        }
      }
      if (!beginnt[i].length) beginnt[i].push({ i, j: i + 1, wi: -1, fehlt: z[i], c: 40, best: Infinity, vor: null });
    }
    // Wo würde die Hand absetzen? (nach i, Umlauten und vielen Großbuchstaben meistens, sonst selten)
    const absetzen = z.map((b, i) => {
      if (!i) return true;
      const p = this.uebergaenge.absetzAnteil(z[i - 1], b);
      // zwischen Kleinbuchstaben nur, wo die Hand fast immer absetzt: sonst sieht es nach einer Lücke aus
      if (KLEIN.test(z[i - 1]) && !"iäöü".includes(z[i - 1])) return p > 0.8;
      return p > 0.8 || (p > 0.2 && rng.zahl() < p);
    });
    // 2. Bester Pfad (Viterbi über die Knoten)
    const endet = Array.from({ length: N + 1 }, () => []);
    for (let i = 0; i < N; i++) {
      for (const k of beginnt[i]) {
        if (i === 0) {
          k.best = k.c;
        } else {
          let best = Infinity;
          let vor = null;
          for (const p of endet[i]) {
            if (p.best === Infinity) continue;
            let naht;
            if (p.wi < 0 || k.wi < 0) naht = 0.15;
            else naht = this.#naht(this.woerter[p.wi], p.b, this.woerter[k.wi], k.a, z[i - 1], z[i], absetzen[i]);
            const v = p.best + naht;
            if (v < best) {
              best = v;
              vor = p;
            }
          }
          if (vor === null) continue;
          k.best = best + k.c;
          k.vor = vor;
        }
        endet[k.j].push(k);
      }
    }
    let ende = null;
    for (const k of endet[N]) if (k.best !== Infinity && (!ende || k.best < ende.best)) ende = k;
    const stuecke = [];
    const fehlend = [];
    for (let k = ende; k; k = k.vor) {
      if (k.wi < 0) fehlend.push(k.fehlt);
      else stuecke.push(k);
    }
    stuecke.reverse();
    fehlend.reverse();
    for (const s of stuecke) {
      const key = s.wi * 64 + s.a;
      this.nutzung.set(key, (this.nutzung.get(key) || 0) + 1);
    }
    const erg = this.#zusammensetzen(stuecke, rng, neigung, absetzen, akzente);
    if (text === '"' && erg.haupt.length) {
      // manche Proben hängen so hoch, dass sie in die Zeile darüber ragen
      const mitte = (erg.oben + erg.unten) / 2;
      const dy = Math.max(-1.75, Math.min(-1.25, mitte)) - mitte;
      erg.haupt = erg.haupt.map((p) => verschieben(p, 0, dy));
      erg.nach = erg.nach.map((p) => verschieben(p, 0, dy));
      erg.oben += dy;
      erg.unten += dy;
    }
    erg.fehlend = fehlend;
    erg.stuecke = stuecke.length;
    erg.quellen = stuecke.map(({ wi, a, b }) => ({ wi, a, b }));
    return erg;
  }

  // Ein eigener Kommastrich (entschrägt, von oben nach unten), für Akzente
  #komma(rng) {
    const liste = this.index.get(",");
    if (!liste) return Float32Array.from([0.1, 0, 0, 0.4]);
    const k = 3 * rng.ganz(liste.length / 3);
    const w = this.woerter[liste[k]];
    const st = this.stueck(w, liste[k + 1], liste[k + 2]).haupt.map((p) => entschraegen(p, w.nb));
    const p = st.reduce((a, b) => (b.length > a.length ? b : a), st[0] ?? Float32Array.from([0.1, 0, 0, 0.4]));
    if (p[1] <= p[p.length - 1]) return p;
    const q = new Float32Array(p.length);
    for (let i = 0; i < p.length; i += 2) {
      q[i] = p[p.length - 2 - i];
      q[i + 1] = p[p.length - 1 - i];
    }
    return q;
  }

  // Die meisten Striche im Schriftpaket sind Aufzählungsstriche. Im Wort ist ein Bindestrich viel kürzer,
  // und nach beiden Seiten bleibt Luft (gemessen an „Österreich-Ungarn“, „Schwarz-Weiß“, „Ich-Erzähler“ ...).
  #strichKuerzen(h, imWort, rng) {
    const breite = maxX(h, 0) - minX(h, 0);
    const ziel = imWort ? 0.4 + 0.3 * rng.zahl() : Math.min(breite, 0.9 + 0.35 * rng.zahl());
    const f = Math.min(1, ziel / Math.max(0.05, breite));
    const [o, u] = hoehenBereich(h);
    const mitte = (o + u) / 2;
    const hoehe = imWort ? Math.max(-0.85, Math.min(-0.5, mitte)) : mitte;
    for (const p of h) {
      for (let i = 0; i < p.length; i += 2) {
        p[i] *= f;
        p[i + 1] = hoehe + (p[i + 1] - mitte) * f;
      }
    }
  }

  #zusammensetzen(stuecke, rng, neigung, absetzen, akzente) {
    const haupt = [];
    const nach = [];
    let letzter = null; // letzter Punkt [x, y]
    let maxXbisher = -Infinity;
    let vorTyp = null;
    let vorStueck = null;
    this.naehte = [];
    let vorZeichen = "";
    let zahlHoehe = null;
    for (const s of stuecke) {
      const w = this.woerter[s.wi];
      const st = this.stueck(w, s.a, s.b);
      // entschrägen
      const h = st.haupt.map((p) => entschraegen(p, w.nb));
      const d = st.nach.map((p) => entschraegen(p, w.nb));
      // Ziffern einer Zahl auf gleiche Höhe und Grundlinie bringen
      if (h.length && w.z.slice(s.a, s.b).every((c) => /[0-9]/.test(c))) {
        const [o, u] = hoehenBereich(h);
        if (zahlHoehe === null) zahlHoehe = Math.min(2.1, Math.max(1.5, u - o));
        const f = Math.min(1.8, Math.max(0.55, zahlHoehe / Math.max(0.2, u - o)));
        for (const p of [...h, ...d]) {
          for (let i = 0; i < p.length; i += 2) {
            p[i] *= f;
            p[i + 1] = (p[i + 1] - u) * f + 0.05;
          }
        }
      }
      if (!h.length) continue;
      const strich = s.b === s.a + 1 && w.z[s.a] === "-";
      if (strich) this.#strichKuerzen(h, stuecke.length > 1, rng);
      const mnx = minX(h, 0);
      const mxx = maxX(h, 0);
      let dx;
      let verbinden = false;
      let dy = 0;
      let neu = null;
      if (letzter === null) {
        dx = -mnx;
      } else if (!absetzen[s.i] && KLEIN.test(w.z[s.a]) && vorStueck.j === s.i
        && (!"thc".includes(vorTyp) || !"thc".includes(st.startTyp) || this.#direkt(this.woerter[vorStueck.wi], vorStueck.b, w, s.a, vorZeichen, w.z[s.a]) > UEBERGANG_KOSTEN)) {
        neu = this.uebergaenge.verbinden(haupt[haupt.length - 1], h[0], vorZeichen, w.z[s.a], rng);
        if (neu) dx = neu.dx;
      } else if ("thc".includes(vorTyp) && "thc".includes(st.startTyp)) {
        dx = letzter[0] - h[0][0];
        dy = letzter[1] - h[0][1];
        verbinden = Math.abs(dy) < 0.55 && mnx + dx > maxXbisher - 1.2;
      }
      if (letzter !== null && !verbinden && !neu) {
        const echt = KLEIN.test(w.z[s.a]) && /[A-Za-zÄÖÜäöüß]/.test(vorZeichen) && vorStueck.j === s.i
          ? this.uebergaenge.versatz(haupt, h, vorZeichen, w.z[s.a], rng) : null;
        let luecke = Math.max(0.08, rng.quantil(this.absetzLuecke, 0.8, 0.1));
        // Ziffern einer Zahl gehören dicht zusammen
        if (/[0-9]/.test(vorZeichen) && /[0-9]/.test(w.z[s.a])) luecke = Math.min(luecke, 0.35);
        if (strich || vorZeichen === "-") luecke = 0.35 + 0.25 * rng.zahl();
        dx = echt ?? maxXbisher + luecke - mnx;
        // zwischen Kleinbuchstaben (meist nach dem i) darf kein Loch bleiben
        if (echt !== null && KLEIN.test(vorZeichen)) dx = Math.min(dx, maxXbisher + LOCH_MAX - mnx);
        dy = 0;
      }
      const verschoben = h.map((p) => verschieben(p, dx, 0));
      if (verbinden && Math.abs(dy) > 1e-4) angleichen(verschoben[0], dy, 0.5);
      if (letzter !== null) this.naehte.push(neu ? "neu" : verbinden ? "direkt" : "ab");
      if (neu) {
        haupt[haupt.length - 1] = neu.linie;
        for (let k = 1; k < verschoben.length; k++) haupt.push(verschoben[k]);
      } else if (verbinden) {
        haupt[haupt.length - 1] = nahtGlaetten(haupt[haupt.length - 1], verschoben[0], NAHT_RADIUS);
        for (let k = 1; k < verschoben.length; k++) haupt.push(verschoben[k]);
      } else {
        haupt.push(...verschoben);
      }
      for (const p of d) nach.push(verschieben(p, dx, 0));
      for (const { i, art } of akzente) {
        if (i < s.i || i >= s.j) continue;
        const q = s.a + i - s.i;
        const koerper = this.stueck(w, q, q + 1).haupt.map((p) => verschieben(entschraegen(p, w.nb), dx, 0));
        nach.push(...akzentZeichnen(art, koerper, () => this.#komma(rng), neigung, rng));
      }
      const l = haupt[haupt.length - 1];
      letzter = [l[l.length - 2], l[l.length - 1]];
      maxXbisher = Math.max(maxXbisher, mxx + dx);
      vorTyp = st.endTyp;
      vorStueck = s;
      vorZeichen = w.z[s.b - 1];
    }
    // Zielneigung anwenden und auf x = 0 schieben
    const alle = [...haupt, ...nach].map((p) => schraegen(p, neigung));
    const hN = alle.slice(0, haupt.length);
    const dN = alle.slice(haupt.length);
    let x0 = Infinity;
    let x1 = -Infinity;
    let y0 = Infinity;
    let y1 = -Infinity;
    for (const p of hN) {
      for (let i = 0; i < p.length; i += 2) {
        if (p[i] < x0) x0 = p[i];
        if (p[i] > x1) x1 = p[i];
        if (p[i + 1] < y0) y0 = p[i + 1];
        if (p[i + 1] > y1) y1 = p[i + 1];
      }
    }
    if (!Number.isFinite(x0)) return { haupt: [], nach: [], breite: 0, oben: 0, unten: 0 };
    for (const p of alle) for (let i = 0; i < p.length; i += 2) p[i] -= x0;
    return { haupt: hN, nach: dN, breite: x1 - x0, oben: y0, unten: y1 };
  }

  // Unterstrich-Vorlage ziehen
  unterstrich(rng) {
    if (!this.unterstriche.length) return null;
    return rng.wahl(this.unterstriche);
  }
}

// Zwei Linien verbinden (L endet dort, wo R beginnt) und die Naht weich neu ziehen:
// je `radius` Bogenlänge vor und nach der Naht wird durch eine Hermite-Kurve ersetzt.
function nahtGlaetten(L, R, radius) {
  const nL = L.length / 2;
  const nR = R.length / 2;
  let s = 0;
  let iL = nL - 1;
  while (iL > 1 && s < radius) {
    s += Math.hypot(L[2 * iL] - L[2 * iL - 2], L[2 * iL + 1] - L[2 * iL - 1]);
    iL--;
  }
  s = 0;
  let iR = 0;
  while (iR < nR - 2 && s < radius) {
    s += Math.hypot(R[2 * iR + 2] - R[2 * iR], R[2 * iR + 3] - R[2 * iR + 1]);
    iR++;
  }
  const p0x = L[2 * iL];
  const p0y = L[2 * iL + 1];
  const p1x = R[2 * iR];
  const p1y = R[2 * iR + 1];
  const sehne = Math.hypot(p1x - p0x, p1y - p0y);
  const kurve = [];
  if (sehne > 1e-4 && iL > 0 && iR < nR - 1) {
    let t0x = L[2 * iL] - L[2 * iL - 2];
    let t0y = L[2 * iL + 1] - L[2 * iL - 1];
    let t1x = R[2 * iR + 2] - R[2 * iR];
    let t1y = R[2 * iR + 3] - R[2 * iR + 1];
    const l0 = Math.hypot(t0x, t0y) || 1;
    const l1 = Math.hypot(t1x, t1y) || 1;
    t0x = (t0x / l0) * sehne;
    t0y = (t0y / l0) * sehne;
    t1x = (t1x / l1) * sehne;
    t1y = (t1y / l1) * sehne;
    const schritte = 6;
    for (let k = 1; k < schritte; k++) {
      const t = k / schritte;
      const h00 = 2 * t ** 3 - 3 * t ** 2 + 1;
      const h10 = t ** 3 - 2 * t ** 2 + t;
      const h01 = -2 * t ** 3 + 3 * t ** 2;
      const h11 = t ** 3 - t ** 2;
      kurve.push(h00 * p0x + h10 * t0x + h01 * p1x + h11 * t1x, h00 * p0y + h10 * t0y + h01 * p1y + h11 * t1y);
    }
  }
  const neu = new Float32Array((iL + 1) * 2 + kurve.length + (nR - iR) * 2);
  neu.set(L.subarray(0, (iL + 1) * 2), 0);
  neu.set(kurve, (iL + 1) * 2);
  neu.set(R.subarray(iR * 2), (iL + 1) * 2 + kurve.length);
  return neu;
}

function entschraegen(p, nb) {
  const q = new Float32Array(p.length);
  for (let i = 0; i < p.length; i += 2) {
    q[i] = p[i] + nb * p[i + 1];
    q[i + 1] = p[i + 1];
  }
  return q;
}

function schraegen(p, s) {
  const q = new Float32Array(p.length);
  for (let i = 0; i < p.length; i += 2) {
    q[i] = p[i] - s * p[i + 1];
    q[i + 1] = p[i + 1];
  }
  return q;
}

function verschieben(p, dx, dy) {
  const q = new Float32Array(p.length);
  for (let i = 0; i < p.length; i += 2) {
    q[i] = p[i] + dx;
    q[i + 1] = p[i + 1] + dy;
  }
  return q;
}

// Anfang einer Linie um dy anheben/senken, Wirkung klingt über laenge (x-Höhen) weich aus
function angleichen(p, dy, laenge) {
  let s = 0;
  for (let i = 0; i < p.length; i += 2) {
    if (i > 0) s += Math.hypot(p[i] - p[i - 2], p[i + 1] - p[i - 1]);
    const t = Math.min(1, s / laenge);
    const g = 1 - t * t * (3 - 2 * t);
    if (g <= 0) break;
    p[i + 1] += dy * g;
  }
}

function hoehenBereich(linien) {
  let o = Infinity;
  let u = -Infinity;
  for (const p of linien) {
    for (let i = 1; i < p.length; i += 2) {
      if (p[i] < o) o = p[i];
      if (p[i] > u) u = p[i];
    }
  }
  return [o, u];
}

function minX(linien, nb) {
  let m = Infinity;
  for (const p of linien) for (let i = 0; i < p.length; i += 2) m = Math.min(m, p[i] + nb * p[i + 1]);
  return m;
}

function maxX(linien, nb) {
  let m = -Infinity;
  for (const p of linien) for (let i = 0; i < p.length; i += 2) m = Math.max(m, p[i] + nb * p[i + 1]);
  return m;
}
