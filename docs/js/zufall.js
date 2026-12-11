// Reproduzierbarer Zufall (gleicher Startwert = gleiches Ergebnis)

export function zufall(startwert) {
  let a = startwert >>> 0;
  const naechste = () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const z = {
    zahl: naechste,
    bereich: (a, b) => a + (b - a) * naechste(),
    ganz: (n) => Math.floor(naechste() * n),
    normal: (mittel = 0, sd = 1) => {
      let u = 0;
      while (u === 0) u = naechste();
      const v = naechste();
      return mittel + sd * Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
    },
    wahl: (liste) => liste[Math.floor(naechste() * liste.length)],
    // Ziehen aus einer Verteilung, die als Quantile (gleichmäßige Stufen) gegeben ist.
    // streuung skaliert die Abweichung vom Median (1 = wie in den Daten).
    quantil: (q, streuung = 1, rand = 0.05) => {
      if (!q || !q.length) return 0;
      const p = rand + (1 - 2 * rand) * naechste();
      const pos = p * (q.length - 1);
      const i = Math.floor(pos);
      const f = pos - i;
      const wert = q[i] + (q[Math.min(i + 1, q.length - 1)] - q[i]) * f;
      const median = q[Math.floor((q.length - 1) / 2)];
      return median + (wert - median) * streuung;
    },
    gewichtet: (liste, gewichte) => {
      let summe = 0;
      for (const g of gewichte) summe += g;
      let r = naechste() * summe;
      for (let i = 0; i < liste.length; i++) {
        r -= gewichte[i];
        if (r <= 0) return liste[i];
      }
      return liste[liste.length - 1];
    },
  };
  return z;
}

export function hash(text) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h;
}
