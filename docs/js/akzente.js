// Akzente (é, è, ê, ç, ñ ...): Der Buchstabe kommt aus der eigenen Schrift, das Zeichen darüber oder darunter
// ist ein eigener Kommastrich, der auf Länge und Richtung des Akzents gebracht wird.

const ARTEN = { "\u0301": "akut", "\u0300": "gravis", "\u0302": "dach", "\u0327": "cedille", "\u0303": "tilde" };

function zerlegen(z) {
  const [b, m, ...rest] = Array.from(z.normalize("NFD"));
  if (!m || rest.length || !ARTEN[m] || !/[a-zA-Z]/.test(b) || /[ijIJ]/.test(b)) return null;
  return { buchstabe: b, art: ARTEN[m] };
}
export const kannAkzent = (z) => zerlegen(z) !== null;

// Text → Buchstaben ohne Akzent und Liste der Akzente { i, art }
export function akzenteTrennen(zeichen) {
  const akzente = [];
  const z = zeichen.map((c, i) => {
    const a = zerlegen(c);
    if (!a) return c;
    akzente.push({ i, art: a.art });
    return a.buchstabe;
  });
  return { z, akzente };
}

// Strich p so drehen und strecken, dass er von (x0, y0) nach (x1, y1) führt
function legen(p, x0, y0, x1, y1) {
  const n = p.length;
  const ux = p[n - 2] - p[0];
  const uy = p[n - 1] - p[1];
  const l = ux * ux + uy * uy;
  if (l < 1e-6) return Float32Array.from([x0, y0, x1, y1]);
  const vx = x1 - x0;
  const vy = y1 - y0;
  const c = (ux * vx + uy * vy) / l;
  const s = (ux * vy - uy * vx) / l;
  const q = new Float32Array(n);
  for (let i = 0; i < n; i += 2) {
    const a = p[i] - p[0];
    const b = p[i + 1] - p[1];
    q[i] = x0 + c * a - s * b;
    q[i + 1] = y0 + s * a + c * b;
  }
  return q;
}

// koerper: Linien des Buchstabens, entschrägt und an seinem Platz; komma(): ein Kommastrich von oben nach unten
export function akzentZeichnen(art, koerper, komma, neigung, rng) {
  let oben = Infinity;
  for (const p of koerper) for (let i = 1; i < p.length; i += 2) oben = Math.min(oben, p[i]);
  if (!Number.isFinite(oben)) return [];
  // Mitte des Buchstabens in der oberen Hälfte (An- und Ausstriche liegen unten)
  let a = Infinity;
  let b = -Infinity;
  for (const p of koerper) {
    for (let i = 0; i < p.length; i += 2) {
      if (p[i + 1] > oben * 0.45) continue;
      a = Math.min(a, p[i]);
      b = Math.max(b, p[i]);
    }
  }
  const g = rng.normal(1, 0.08);
  const mx = (a + b) / 2 + rng.normal(0, 0.05);
  const my = oben - 0.2 + rng.normal(0, 0.04);
  // Ecken in der fertigen (schrägen) Lage relativ zur Mitte unten am Akzent, zurückgerechnet auf entschrägt
  const X = (x, y) => mx + (x + neigung * y) * g;
  const Y = (y) => my + y * g;
  const strich = (x0, y0, x1, y1) => legen(komma(), X(x0, y0), Y(y0), X(x1, y1), Y(y1));
  if (art === "akut") return [strich(0.3, -0.42, 0.02, 0)];
  if (art === "gravis") return [strich(-0.18, -0.4, 0.12, 0)];
  if (art === "cedille") return [legen(komma(), mx - 0.02, 0.06, mx - 0.1, 0.06 + 0.42 * g)];
  const punkte = art === "dach"
    ? [[-0.2, 0], [-0.08, -0.16], [0.06, -0.32], [0.14, -0.18], [0.24, -0.02]]
    : [[-0.28, -0.08], [-0.18, -0.2], [-0.06, -0.19], [0.06, -0.09], [0.18, -0.08], [0.3, -0.22]];
  return [Float32Array.from(punkte.flatMap(([x, y]) => [X(x + rng.normal(0, 0.012), y), Y(y + rng.normal(0, 0.012))]))];
}
