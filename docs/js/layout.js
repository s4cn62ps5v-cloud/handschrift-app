// Seitenlayout: Text (Blöcke mit Läufen) auf GoodNotes-Vorlagen setzen.
// Alle Maße in PDF-Punkten (1 pt = 1/72 Zoll), y nach unten.

import { zufall } from "./zufall.js";
import { kannAkzent } from "./akzente.js";

export const VORLAGEN = {
  liniert: {
    name: "Liniert (schmal)",
    breite: 595.276,
    hoehe: 841.89,
    hintergrund: [0.973, 0.969, 0.91],
    linienFarbe: [0.816, 0.824, 0.827],
    linienAlpha: 1,
    linienBreite: 0.544,
    horizontal: Array.from({ length: 43 }, (_, k) => 58.869 + 17.865 * k),
    vertikal: [],
    zeilenAbstand: 17.865,
  },
  kariert: {
    name: "Kariert (klein)",
    breite: 595.44,
    hoehe: 841.68,
    hintergrund: [0.9686275, 0.9647059, 0.9098039],
    linienFarbe: [0, 0, 0],
    linienAlpha: 0.1,
    linienBreite: 0.5454545,
    horizontal: Array.from({ length: 53 }, (_, k) => -4.342 + 16.36364 * k).filter((y) => y > -1 && y < 842),
    vertikal: Array.from({ length: 38 }, (_, k) => -4.73 + 16.36364 * k).filter((x) => x > -1 && x < 596),
    zeilenAbstand: 27.5,
  },
};

const KUGELSCHREIBER = 0.992; // 0,35 mm
const UEBERSCHRIFT_STIFT = 1.701; // 0,6 mm
export const BLAU = "#03468F";

const ABKUERZUNGEN = new Set(["z.B.", "ca.", "bzw.", "usw.", "d.h.", "u.a.", "vgl.", "bspw.", "evtl.", "ggf.",
  "Nr.", "S.", "Jh.", "v.", "Chr.", "n.", "etc.", "e.g.", "i.e.", "Mr.", "Mrs.", "Dr.", "St."]);

// ---------------------------------------------------------------------------
// Text in Wörter zerlegen
// ---------------------------------------------------------------------------

function zeichenNormalisieren(t) {
  t = t.replace(/-->|->/g, "→").replace(/==>|=>/g, "⇒").replace(/[–—]/g, "-").replace(/•/g, "-");
  t = t.replace(/…/g, "...").replace(/[’‘‚´`]/g, "'").replace(/[“”«»″]/g, '"'); // „ bleibt: steht unten
  // ä, ö, ü, ß und die Akzente, die schrift.js zeichnen kann, bleiben; andere entfernen
  return t.normalize("NFD").replace(/([a-zA-Z])[̀-ͯ]+/g, (m, b) => {
    const ganz = m.normalize("NFC");
    return "äöüÄÖÜ".includes(ganz) || (ganz.length === 1 && kannAkzent(ganz)) ? ganz : b;
  }).normalize("NFC");
}

const VORNE = /^[„"(\[‚']+/;
const HINTEN = /[.,:;!?)\]"“‘'…]+$/;

export function woerterAusLaeufen(laeufe) {
  const woerter = [];
  let neuesWort = true;
  for (const lauf of laeufe) {
    const text = zeichenNormalisieren(lauf.text);
    const teile = text.split(/(\s+)/);
    for (const teil of teile) {
      if (!teil) continue;
      if (/^\s+$/.test(teil)) {
        neuesWort = true;
        continue;
      }
      const stil = { fett: !!lauf.fett, farbe: lauf.farbe || null };
      // Wörter, die über einen Stilwechsel gehen, zusammenhängen
      const anhaengen = !neuesWort && woerter.length > 0;
      let rest = teil;
      const vorn = rest.match(VORNE);
      const vorneZ = vorn ? vorn[0] : "";
      rest = rest.slice(vorneZ.length);
      let hintenZ = "";
      if (!ABKUERZUNGEN.has(rest)) {
        const h = rest.match(HINTEN);
        if (h && h[0].length < rest.length) {
          hintenZ = h[0];
          rest = rest.slice(0, rest.length - hintenZ.length);
        } else if (h && !rest.replace(HINTEN, "")) {
          hintenZ = rest;
          rest = "";
        }
      }
      let erstes = true;
      for (const z of vorneZ) {
        woerter.push({ text: z, ...stil, haengtAn: anhaengen && erstes, zeichen: true, vorZeichen: true });
        erstes = false;
      }
      if (rest) {
        woerter.push({ text: rest, ...stil, haengtAn: (anhaengen && erstes) || (!erstes) });
        erstes = false;
      }
      for (const z of hintenZ) {
        woerter.push({ text: z, ...stil, haengtAn: anhaengen || !erstes || woerter.length > 0, zeichen: true });
        erstes = false;
      }
      if (/[.!?]$/.test(hintenZ) && !ABKUERZUNGEN.has(teil)) woerter[woerter.length - 1].satzEnde = true;
      neuesWort = false;
    }
  }
  // haengtAn am Anfang eines Blocks nie
  if (woerter.length) woerter[0].haengtAn = false;
  return woerter;
}

// ---------------------------------------------------------------------------
// Layout
// ---------------------------------------------------------------------------

export function setzen(schrift, bloecke, opt = {}) {
  const vorlageName = opt.vorlage || "liniert";
  const V = VORLAGEN[vorlageName];
  const rng = zufall(opt.startwert ?? 1);
  const schnell = opt.schnell ?? 0.35;
  const f = 0.3 + 1.4 * schnell;                       // Streuungsfaktor (1 = wie in deinen Daten)
  const st = schrift.stat;
  const sl = st.liniert_schmal;
  const groesse = opt.groesse ?? 1;
  const xhBasis = (vorlageName === "kariert" ? st.kariert.xh_median : sl.xh_median) * groesse;
  const neigBasis = rng.quantil(sl.neigung_zeile_q, 0.3, 0.3);
  const seitenSkala = Math.exp(rng.normal(0, 0.04 * f));
  const rand = { links: 15 + rng.normal(0, 2.5), rechts: 568 + rng.normal(0, 3) };
  schrift.nutzung = new Map();

  const seiten = [];
  const fehlend = new Set();
  let seite = null;
  let zeilenIndex = 0;   // Index der Schreibzeile auf der Seite
  let zeile = null;      // aktuelle Zeile {y, xh, neigung, schraege, abdrift, x, woerter: []}
  let abweichung = 0;    // kleine Abweichung einzelner Wörter von der Zeile (in x-Höhen)

  // erste beschriebene Linie: in deinen Notizen meist die erste oder zweite
  const startZeile = Math.max(0, opt.startzeile ?? (rng.zahl() < 0.55 ? 0 : 1));
  // Karo: Zeilenabstand der Schrift (in deinen Notizen ca. 28 pt, also etwa 1,7 Kästchen)
  const karoAbstand = () => Math.min(33, Math.max(23.5, rng.quantil(st.kariert.zeilenabstand_q, 0.5 * f, 0.15))) * Math.sqrt(groesse);
  const karoMittel = 28 * Math.sqrt(groesse);
  let karoY = 0;
  const zeilenY = (i) => {
    if (vorlageName === "liniert") return V.horizontal[startZeile + i];
    karoY = i === 0 ? 40 + rng.normal(0, 3) : karoY + karoAbstand();
    return karoY;
  };
  const KARO_UNTEN = V.hoehe - 26;
  // freie Zeilen auf der Seite (inklusive der nächsten)
  const restZeilen = () => {
    if (vorlageName === "liniert") return V.horizontal.length - startZeile - zeilenIndex;
    if (zeilenIndex === 0) return Math.floor((KARO_UNTEN - 40) / karoMittel) + 1;
    return Math.floor((KARO_UNTEN - karoY) / karoMittel);
  };
  const zeilenProSeite = () => (vorlageName === "liniert" ? V.horizontal.length - startZeile : Math.floor((KARO_UNTEN - 40) / karoMittel) + 1);

  function neueSeite() {
    seite = { vorlage: vorlageName, breite: V.breite, hoehe: V.hoehe, striche: [] };
    seiten.push(seite);
    zeilenIndex = 0;
    zeile = null;
  }

  function neueZeile(einzug = 0) {
    if (!seite || restZeilen() <= 0) neueSeite();
    const y = zeilenY(zeilenIndex);
    const xh = xhBasis * seitenSkala * Math.exp(rng.normal(0, 0.055 * f));
    // Lage zur Linie: Die ganze Zeile liegt etwas daneben und läuft leicht schräg, bei schnellem Schreiben
    // sinkt (seltener steigt) sie manchmal zum Ende hin. Einzelne Wörter springen kaum heraus.
    // In deinen Notizen: Zeile -0,6 bis 0, Anfang zu Ende ±0,25, Wort ±0,16 x-Höhen.
    const linienVersatz = clamp(rng.quantil(sl.grundlinie_zeile_q, 0.6 + 0.8 * schnell, 0.08), -0.8, 0.35) * xh;
    const abdrift = rng.zahl() < 0.1 + 0.45 * schnell ? rng.normal(0.12, 0.16) * (0.5 + schnell) : 0;
    zeile = {
      y: y + linienVersatz,
      xh,
      neigung: neigBasis + rng.normal(0, 0.03 * f),
      schraege: clamp(rng.normal(0, 0.07 + 0.11 * schnell), -0.4, 0.4),
      abdrift: clamp(abdrift, -0.35, 0.5),
      abdriftAb: rng.bereich(0.35, 0.75),
      x0: rand.links + einzug + rng.normal(0, 1.4 * f),
      x: 0,
      woerter: [],
    };
    zeile.x = zeile.x0;
    zeilenIndex += 1;
    abweichung *= 0.3;
    return zeile;
  }

  function wortBauen(token, ueberschrift) {
    const neigung = (zeile?.neigung ?? neigBasis) + rng.normal(0, 0.05 * f);
    const w = schrift.wort(token.text, rng, { neigung, sorgfalt: 1.7 - 1.2 * schnell });
    for (const z of w.fehlend) fehlend.add(z);
    const faktor = (ueberschrift ? st.ueberschrift_xh_faktor || 1.14 : 1) * Math.exp(clamp(rng.normal(0, 0.025 + 0.03 * schnell), -0.1, 0.1));
    return { ...w, faktor };
  }

  function platzieren(token, w, ueberschrift) {
    const xh = zeile.xh * w.faktor;
    abweichung = clamp(0.6 * abweichung + rng.normal(0, 0.03 + 0.05 * schnell), -0.2, 0.2);
    const u = clamp((zeile.x - zeile.x0) / (rand.rechts - rand.links), 0, 1);
    const spaet = Math.max(0, (u - zeile.abdriftAb) / (1 - zeile.abdriftAb));
    const verlauf = zeile.schraege * u + zeile.abdrift * spaet;
    const zeichenTok = token.zeichen;
    const y = zeile.y + verlauf * zeile.xh + (zeichenTok ? abweichung * 0.5 : abweichung) * zeile.xh;
    const x = zeile.x;
    const stift = token.fett || ueberschrift ? UEBERSCHRIFT_STIFT : KUGELSCHREIBER;
    const farbe = token.farbe || BLAU;
    for (const p of [...w.haupt, ...w.nach]) {
      const q = new Float32Array(p.length);
      for (let i = 0; i < p.length; i += 2) {
        q[i] = x + p[i] * xh;
        q[i + 1] = y + p[i + 1] * xh;
      }
      seite.striche.push({ pts: q, breite: stift, farbe });
    }
    const eintrag = { x0: x, x1: x + w.breite * xh, y, xh, fett: token.fett || ueberschrift, farbe, stift };
    zeile.woerter.push(eintrag);
    zeile.x = eintrag.x1;
    return eintrag;
  }

  function unterstreichen(laeufe) {
    for (const lauf of laeufe) {
      const u = schrift.unterstrich(rng);
      const xh = lauf.xh;
      const links = (u ? clamp(u.links, -1, 1.5) : 0.3) * xh * 0.8 + rng.normal(0, 0.3 * xh);
      const rechts = (u ? clamp(u.rechts, -1, 2) : 0.4) * xh * 0.8 + rng.normal(0, 0.4 * xh);
      const ux0 = Math.max(5, lauf.x0 - links); // nicht bis an den Blattrand
      const ux1 = lauf.x1 + rechts;
      const basisY = lauf.y + xh * (0.45 + rng.normal(0, 0.08));
      const schief = rng.normal(0, 0.006) * (ux1 - ux0);
      let pts;
      if (u) {
        const n = u.pts.length / 2;
        // y der Vorlage um ihren Mittelwert zentrieren
        let ym = 0;
        for (let i = 0; i < n; i++) ym += u.pts[2 * i + 1];
        ym /= n;
        pts = new Float32Array(u.pts.length);
        for (let i = 0; i < n; i++) {
          const t = u.pts[2 * i];
          pts[2 * i] = ux0 + t * (ux1 - ux0);
          pts[2 * i + 1] = basisY + (u.pts[2 * i + 1] - ym) * xh * 0.8 + t * schief;
        }
      } else {
        pts = Float32Array.from([ux0, basisY, ux1, basisY + schief]);
      }
      seite.striche.push({ pts, breite: lauf.stift, farbe: lauf.farbe });
    }
  }

  function zeileAbschliessen() {
    if (!zeile || zeile.fertig) return; // jede Zeile nur einmal, sonst gäbe es zwei Unterstriche
    zeile.fertig = true;
    // fette Läufe unterstreichen
    const laeufe = [];
    let akt = null;
    for (const w of zeile.woerter) {
      if (w.fett) {
        if (akt && akt.farbe === w.farbe) {
          akt.x1 = w.x1;
          akt.y = Math.max(akt.y, w.y);
          akt.xh = Math.max(akt.xh, w.xh);
        } else {
          akt = { ...w };
          laeufe.push(akt);
        }
      } else {
        akt = null;
      }
    }
    if (laeufe.length) unterstreichen(laeufe);
  }

  // passt der Satz (Breiten in pt) noch auf die restlichen Zeilen der Seite?
  function satzPasst(breiten) {
    if (!zeile) return true;
    let zeilen = 1;
    let x = zeile.x;
    const xh = zeile.xh;
    for (const [b, anhaengen] of breiten) {
      const luecke = anhaengen ? 0.4 * xh : 1.45 * xh;
      if (x + luecke + b > rand.rechts && x > zeile.x0 + 1) {
        zeilen += 1;
        x = zeile.x0 + b;
      } else {
        x += (x > zeile.x0 + 1 ? luecke : 0) + b;
      }
    }
    return zeilen <= restZeilen() + 1;
  }

  let ersterBlock = true;
  let nachUeberschrift = false;
  for (const block of bloecke) {
    if (block.typ === "leer") {
      zeileAbschliessen();
      if (seite && zeilenIndex > 0 && !nachUeberschrift) neueZeile();
      zeile = null;
      continue;
    }
    const ueberschrift = block.typ === "ueberschrift";
    const tokens = woerterAusLaeufen(block.laeufe);
    if (!tokens.length) continue;
    zeileAbschliessen();
    // Leerzeile vor Überschriften (nicht am Seitenanfang)
    if (ueberschrift && !ersterBlock && seite && zeilenIndex > 0 && restZeilen() > 3) {
      neueZeile();
    }
    // nach einer Überschrift lässt du meist eine Zeile frei
    if (nachUeberschrift && !ueberschrift && seite && zeilenIndex > 0 && restZeilen() > 2) neueZeile();
    // Überschrift nicht allein unten auf der Seite
    if (ueberschrift && seite && restZeilen() <= 3) neueSeite();
    ersterBlock = false;
    nachUeberschrift = ueberschrift;

    let einzug = 0;
    let haengend = 0;
    const praefix = [];
    if (block.typ === "liste") {
      einzug = (block.ebene || 0) * 22;
      praefix.push({ text: block.zeichen || "-", zeichen: true, farbe: tokens[0].farbe });
    }
    neueZeile(einzug);
    if (praefix.length) {
      const w = wortBauen(praefix[0], false);
      platzieren(praefix[0], w, false);
      zeile.x += zeile.xh * (1.0 + rng.normal(0, 0.15 * f));
      haengend = zeile.x - zeile.x0;
      zeile.woerter.length = 0;
    }
    // Wörter vorbereiten (mit Breiten, für Satzumbruch-Prüfung)
    const gebaut = tokens.map((t) => ({ t, w: wortBauen(t, ueberschrift) }));
    let satzStart = 0;
    for (let i = 0; i < gebaut.length; i++) {
      const { t, w } = gebaut[i];
      // Satzanfang: passt der ganze Satz noch auf die Seite?
      if (i === satzStart) {
        let ende = i;
        while (ende < gebaut.length - 1 && !gebaut[ende].t.satzEnde) ende++;
        const breiten = gebaut.slice(i, ende + 1).map((g) => [g.w.breite * zeile.xh * g.w.faktor, g.t.haengtAn]);
        const gesamt = breiten.reduce((s, [b]) => s + b, 0);
        if (!satzPasst(breiten) && gesamt < (rand.rechts - rand.links) * (zeilenProSeite() - 2) && zeilenIndex > 2) {
          zeileAbschliessen();
          neueSeite();
          neueZeile(einzug + haengend);
        }
        satzStart = ende + 1;
      }
      const breitePt = w.breite * zeile.xh * w.faktor;
      let luecke;
      if (t.haengtAn) luecke = rng.quantil(sl.satzzeichen_abstand_q, 0.6, 0.15) * zeile.xh;
      else if (zeile.woerter.length === 0) luecke = 0;
      else luecke = rng.quantil(sl.wortabstand_q, 0.6 + 0.4 * f, 0.1) * zeile.xh;
      const vorherZeichen = zeile.woerter.length && gebaut[i - 1]?.t.vorZeichen;
      if (vorherZeichen) luecke = (/[„"]/.test(gebaut[i - 1].t.text) ? clamp(rng.normal(0.45, 0.1), 0.25, 0.7) : rng.normal(0.15, 0.08)) * zeile.xh;
      if (zeile.x + luecke + breitePt > rand.rechts + rng.normal(0, 3) && zeile.woerter.length > 0 && !t.haengtAn) {
        zeileAbschliessen();
        neueZeile(einzug + haengend);
        luecke = 0;
      }
      zeile.x += luecke;
      platzieren(t, w, ueberschrift);
    }
    zeileAbschliessen();
  }
  return { seiten, fehlend: [...fehlend] };
}

function clamp(v, a, b) {
  return Math.max(a, Math.min(b, v));
}
