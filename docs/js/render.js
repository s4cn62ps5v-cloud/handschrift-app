// Zeichnen auf Canvas (Vorschau) und PNG-Export in Streifen (iPad-Canvas-Grenzen umgehen).

import { VORLAGEN } from "./layout.js";

const rgb = ([r, g, b], a = 1) => `rgba(${Math.round(r * 255)},${Math.round(g * 255)},${Math.round(b * 255)},${a})`;

// gleiche Glättung wie im PDF: Mittelpunkte als Anker, Punkte als Kontrollpunkte
function pfad(ctx, pts) {
  const n = pts.length / 2;
  ctx.beginPath();
  ctx.moveTo(pts[0], pts[1]);
  if (n === 1) {
    ctx.lineTo(pts[0] + 0.01, pts[1]);
  } else if (n === 2) {
    ctx.lineTo(pts[2], pts[3]);
  } else {
    for (let i = 1; i < n - 1; i++) {
      const ex = i === n - 2 ? pts[2 * (n - 1)] : (pts[2 * i] + pts[2 * i + 2]) / 2;
      const ey = i === n - 2 ? pts[2 * (n - 1) + 1] : (pts[2 * i + 1] + pts[2 * i + 3]) / 2;
      ctx.quadraticCurveTo(pts[2 * i], pts[2 * i + 1], ex, ey);
    }
  }
  ctx.stroke();
}

export function vorlageZeichnen(ctx, V) {
  ctx.fillStyle = rgb(V.hintergrund);
  ctx.fillRect(0, 0, V.breite, V.hoehe);
  ctx.lineWidth = V.linienBreite;
  ctx.lineCap = "butt";
  ctx.strokeStyle = rgb(V.linienFarbe, V.linienAlpha);
  // Linien einzeln wie im Original (Kreuzungen im Karo sind dadurch etwas dunkler)
  ctx.beginPath();
  for (const y of V.horizontal) {
    ctx.moveTo(0, y);
    ctx.lineTo(V.breite, y);
  }
  ctx.stroke();
  if (V.vertikal.length) {
    ctx.beginPath();
    for (const x of V.vertikal) {
      ctx.moveTo(x, 0);
      ctx.lineTo(x, V.hoehe);
    }
    ctx.stroke();
  }
}

function grenzen(st) {
  if (!st.bbox) {
    let y0 = Infinity;
    let y1 = -Infinity;
    for (let i = 1; i < st.pts.length; i += 2) {
      if (st.pts[i] < y0) y0 = st.pts[i];
      if (st.pts[i] > y1) y1 = st.pts[i];
    }
    st.bbox = [y0 - st.breite, y1 + st.breite];
  }
  return st.bbox;
}

export function schriftZeichnen(ctx, seite, yVon = -Infinity, yBis = Infinity) {
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const st of seite.striche) {
    const [a, b] = grenzen(st);
    if (b < yVon || a > yBis) continue;
    ctx.strokeStyle = st.farbe;
    ctx.lineWidth = st.breite;
    pfad(ctx, st.pts);
  }
}

// Vorschau einer Seite in ein Canvas (Breite in CSS-Pixeln)
export function vorschau(canvas, seite, cssBreite) {
  const V = VORLAGEN[seite.vorlage];
  const dpr = Math.min(window.devicePixelRatio || 1, 3);
  const s = (cssBreite * dpr) / V.breite;
  canvas.width = Math.round(V.breite * s);
  canvas.height = Math.round(V.hoehe * s);
  canvas.style.width = `${cssBreite}px`;
  canvas.style.height = `${Math.round((cssBreite * V.hoehe) / V.breite)}px`;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(s, 0, 0, s, 0, 0);
  vorlageZeichnen(ctx, V);
  schriftZeichnen(ctx, seite);
}

// ---------------------------------------------------------------------------
// PNG-Kodierung
// ---------------------------------------------------------------------------

const CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(teile) {
  let c = 0xffffffff;
  for (const d of teile) for (let i = 0; i < d.length; i++) c = CRC[(c ^ d[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function chunk(typ, daten) {
  const kopf = new Uint8Array(8);
  const dv = new DataView(kopf.buffer);
  dv.setUint32(0, daten.length);
  const typBytes = new TextEncoder().encode(typ);
  kopf.set(typBytes, 4);
  const fuss = new Uint8Array(4);
  new DataView(fuss.buffer).setUint32(0, crc32([typBytes, daten]));
  return [kopf, daten, fuss];
}

// Eine Seite als PNG (transparent oder mit Vorlage). fortschritt(0..1) optional.
// weiter(): wird vor jedem Streifen abgewartet; liefert es false, bricht die Erstellung ab (Ergebnis null).
export async function pngErstellen(seite, dpi, { mitVorlage = false, fortschritt, weiter } = {}) {
  const V = VORLAGEN[seite.vorlage];
  const s = dpi / 72;
  const W = Math.round(V.breite * s);
  const H = Math.round(V.hoehe * s);
  const streifen = Math.max(32, Math.min(H, Math.floor(1_000_000 / W)));
  const canvas = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(W, streifen) : Object.assign(document.createElement("canvas"), { width: W, height: streifen });
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const cs = new CompressionStream("deflate");
  const schreiber = cs.writable.getWriter();
  const ausgabe = new Response(cs.readable).arrayBuffer();
  const zeile = W * 4 + 1;
  for (let y0 = 0; y0 < H; y0 += streifen) {
    if (weiter && !(await weiter())) {
      ausgabe.catch(() => {});
      schreiber.abort().catch(() => {});
      return null;
    }
    const h = Math.min(streifen, H - y0);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, W, streifen);
    ctx.setTransform(s, 0, 0, s, 0, -y0);
    if (mitVorlage) vorlageZeichnen(ctx, V);
    schriftZeichnen(ctx, seite, y0 / s - 3, (y0 + h) / s + 3);
    const px = ctx.getImageData(0, 0, W, h).data;
    const roh = new Uint8Array(h * zeile);
    for (let r = 0; r < h; r++) roh.set(px.subarray(r * W * 4, (r + 1) * W * 4), r * zeile + 1);
    await schreiber.write(roh);
    fortschritt?.(Math.min(1, (y0 + h) / H));
  }
  await schreiber.close();
  const idat = new Uint8Array(await ausgabe);
  const ihdr = new Uint8Array(13);
  const dv = new DataView(ihdr.buffer);
  dv.setUint32(0, W);
  dv.setUint32(4, H);
  ihdr[8] = 8; // Bittiefe
  ihdr[9] = 6; // RGBA
  const phys = new Uint8Array(9);
  const ppm = Math.round(dpi / 0.0254);
  new DataView(phys.buffer).setUint32(0, ppm);
  new DataView(phys.buffer).setUint32(4, ppm);
  phys[8] = 1;
  const teile = [
    new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
    ...chunk("IHDR", ihdr),
    ...chunk("pHYs", phys),
    ...chunk("IDAT", idat),
    ...chunk("IEND", new Uint8Array(0)),
  ];
  return new Blob(teile, { type: "image/png" });
}
