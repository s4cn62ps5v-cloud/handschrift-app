// Minimaler PDF-Schreiber: GoodNotes-Vorlage (Hintergrund + Linien) und Schrift als Vektor.
// Striche: Mittellinie mit runden Enden/Ecken, geglättet (Quadratik → kubische Bézier).

import { VORLAGEN } from "./layout.js";

const enc = new TextEncoder();

async function deflate(bytes) {
  if (typeof CompressionStream === "undefined") return null;
  const cs = new CompressionStream("deflate");
  const stream = new Blob([bytes]).stream().pipeThrough(cs);
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

function zahl(v) {
  const r = Math.round(v * 1000) / 1000;
  return Object.is(r, -0) ? "0" : String(r);
}

function farbeRGB(hex) {
  const h = hex.replace("#", "");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
}

// geglätteter Pfad durch die Punkte: Mittelpunkte als Ankerpunkte, Punkte als Kontrollpunkte
export function pfadPDF(pts, H) {
  const n = pts.length / 2;
  const X = (i) => pts[2 * i];
  const Y = (i) => H - pts[2 * i + 1];
  if (n === 1) return `${zahl(X(0))} ${zahl(Y(0))} m ${zahl(X(0) + 0.01)} ${zahl(Y(0))} l S\n`;
  if (n === 2) return `${zahl(X(0))} ${zahl(Y(0))} m ${zahl(X(1))} ${zahl(Y(1))} l S\n`;
  let s = `${zahl(X(0))} ${zahl(Y(0))} m `;
  let px = X(0);
  let py = Y(0);
  for (let i = 1; i < n - 1; i++) {
    const cx = X(i);
    const cy = Y(i);
    const ex = i === n - 2 ? X(n - 1) : (X(i) + X(i + 1)) / 2;
    const ey = i === n - 2 ? Y(n - 1) : (Y(i) + Y(i + 1)) / 2;
    // quadratische Kurve P0, C, E als kubische
    const c1x = px + (2 / 3) * (cx - px);
    const c1y = py + (2 / 3) * (cy - py);
    const c2x = ex + (2 / 3) * (cx - ex);
    const c2y = ey + (2 / 3) * (cy - ey);
    s += `${zahl(c1x)} ${zahl(c1y)} ${zahl(c2x)} ${zahl(c2y)} ${zahl(ex)} ${zahl(ey)} c `;
    px = ex;
    py = ey;
  }
  return s + "S\n";
}

function vorlageInhalt(V) {
  const H = V.hoehe;
  const [r, g, b] = V.hintergrund;
  let s = `q ${zahl(r)} ${zahl(g)} ${zahl(b)} rg 0 0 ${zahl(V.breite)} ${zahl(H)} re f Q\n`;
  const [lr, lg, lb] = V.linienFarbe;
  s += "q ";
  if (V.linienAlpha < 1) s += "/GSl gs ";
  s += `${zahl(lr)} ${zahl(lg)} ${zahl(lb)} RG ${zahl(V.linienBreite)} w 0 J\n`;
  for (const y of V.horizontal) s += `0 ${zahl(H - y)} m ${zahl(V.breite)} ${zahl(H - y)} l S\n`;
  for (const x of V.vertikal) s += `${zahl(x)} 0 m ${zahl(x)} ${zahl(H)} l S\n`;
  return s + "Q\n";
}

function schriftInhalt(seite) {
  const H = seite.hoehe;
  let s = "q 1 J 1 j\n";
  let farbe = null;
  let breite = null;
  for (const st of seite.striche) {
    if (st.farbe !== farbe) {
      const [r, g, b] = farbeRGB(st.farbe);
      s += `${zahl(r)} ${zahl(g)} ${zahl(b)} RG\n`;
      farbe = st.farbe;
    }
    if (st.breite !== breite) {
      s += `${zahl(st.breite)} w\n`;
      breite = st.breite;
    }
    s += pfadPDF(st.pts, H);
  }
  return s + "Q\n";
}

// seiten: Ausgabe von setzen(). mitVorlage: Hintergrund und Linien mitzeichnen.
export async function pdfErstellen(seiten, { mitVorlage = true, titel = "Handschrift" } = {}) {
  const objekte = []; // [nummer] = Uint8Array | string
  const neu = () => objekte.push(null);
  const katalog = neu();
  const seitenBaum = neu();
  const info = neu();
  const gsAlpha = neu();
  objekte[gsAlpha - 1] = "<< /Type /ExtGState /CA 0.1 /ca 0.1 >>";
  const kinder = [];
  for (const seite of seiten) {
    const V = VORLAGEN[seite.vorlage];
    const inhalt = (mitVorlage ? vorlageInhalt(V) : "") + schriftInhalt(seite);
    const roh = enc.encode(inhalt);
    const gepackt = await deflate(roh);
    const strom = neu();
    const kopf = gepackt
      ? `<< /Length ${gepackt.length} /Filter /FlateDecode >>\nstream\n`
      : `<< /Length ${roh.length} >>\nstream\n`;
    objekte[strom - 1] = [enc.encode(kopf), gepackt || roh, enc.encode("\nendstream")];
    const s = neu();
    objekte[s - 1] =
      `<< /Type /Page /Parent ${seitenBaum} 0 R /MediaBox [0 0 ${zahl(seite.breite)} ${zahl(seite.hoehe)}] ` +
      `/Resources << /ExtGState << /GSl ${gsAlpha} 0 R >> >> /Contents ${strom} 0 R >>`;
    kinder.push(s);
  }
  objekte[katalog - 1] = `<< /Type /Catalog /Pages ${seitenBaum} 0 R >>`;
  objekte[seitenBaum - 1] = `<< /Type /Pages /Kids [${kinder.map((k) => `${k} 0 R`).join(" ")}] /Count ${kinder.length} >>`;
  objekte[info - 1] = `<< /Title (${titel.replace(/[()\\]/g, "")}) /Producer (Handschrift-App) >>`;

  const teile = [enc.encode("%PDF-1.4\n%\xE2\xE3\xCF\xD3\n")];
  let pos = teile[0].length;
  const versatz = [];
  objekte.forEach((o, i) => {
    versatz.push(pos);
    const kopf = enc.encode(`${i + 1} 0 obj\n`);
    const fuss = enc.encode("\nendobj\n");
    const koerper = Array.isArray(o) ? o : [enc.encode(o)];
    for (const t of [kopf, ...koerper, fuss]) {
      teile.push(t);
      pos += t.length;
    }
  });
  let xref = `xref\n0 ${objekte.length + 1}\n0000000000 65535 f \n`;
  for (const v of versatz) xref += `${String(v).padStart(10, "0")} 00000 n \n`;
  xref += `trailer\n<< /Size ${objekte.length + 1} /Root ${katalog} 0 R /Info ${info} 0 R >>\nstartxref\n${pos}\n%%EOF\n`;
  teile.push(enc.encode(xref));
  return new Blob(teile, { type: "application/pdf" });
}
