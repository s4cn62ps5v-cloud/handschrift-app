// Schieberegler mit Einrasten und Feineinstellung.
//
// Beim zügigen Schieben springt der Wert in Rasten (z. B. alle 3 %). Bleibt der Finger kurz auf einer Stelle,
// beginnt die Feineinstellung: Dann zählt jeder einzelne Schritt, und der Finger hat dafür mehr Weg.
// Wird der Finger wieder schneller, rastet der Regler in Schieberichtung ein und springt weiter in Rasten.
// Das <input type="range"> bleibt für Tastatur und Bedienungshilfen erhalten; Finger und Stift steuert die Schiene.

const GRIFF = 24;          // Durchmesser des Griffs (wie in app.css)
const HALTEN = 450;        // ms auf einer Stelle bis zur Feineinstellung
const RUHE = 5;            // so viel darf der Finger beim Halten wackeln (px)
const FEIN_START = 6;      // bei sehr kleinen Schritten: erst nach diesem Weg (px) ändert sich etwas,
                           // damit ein ruhender Finger den Wert nicht verstellt
const SCHNELL = 0.3;       // px/ms, ab hier wieder grob
const MESSZEIT = 70;       // ms, über die das Tempo gemessen wird (ruhig genug gegen Zittern)

// optionen: raste (Schrittweite beim Schieben, 0 = stufenlos), mitte (hervorgehobener Wert, liegt auf dem Raster),
// feinWeg (Fingerweg je Schritt in der Feineinstellung, px),
// feinStriche (Abstand der feinen Striche), feinSichtbar (true = feine Striche immer zeigen),
// text(wert, fein) für die Anzeige über dem Griff (leer = keine), vorlesen(wert) für Bedienungshilfen,
// stufe (true = Text steht in Ruhe auch klein unter dem Griff), start(), bewegt(wert), fertig(wert)
export function regler(input, { raste = 0, mitte = 0, feinWeg = 14, feinStriche = 1, feinSichtbar = false, text = null, vorlesen = null, stufe = false, start, bewegt, fertig }) {
  const min = Number(input.min);
  const max = Number(input.max);
  const schiene = document.createElement("div");
  schiene.className = "schiene";
  input.replaceWith(schiene);
  schiene.append(input);

  const klemmen = (v) => Math.max(min, Math.min(max, v));
  const anteil = (v) => (v - min) / (max - min);
  const rasten = (v) => (raste ? klemmen(mitte + raste * Math.round((v - mitte) / raste)) : klemmen(Math.round(v)));

  if (raste) {
    schiene.classList.add("mit-rasten");
    if (feinSichtbar) schiene.classList.add("fein-sichtbar");
    const striche = document.createElement("div");
    striche.className = "striche";
    striche.setAttribute("aria-hidden", "true");
    for (let v = min; v <= max; v++) {
      if ((v - mitte) % raste && (v - mitte) % feinStriche) continue;
      const s = document.createElement("i");
      s.style.setProperty("--ort", anteil(v));
      s.className = v === mitte ? "mitte" : (v - mitte) % raste === 0 ? "raste" : "einzeln";
      striche.append(s);
    }
    schiene.append(striche);
  }
  let blase = null;
  if (text) {
    blase = document.createElement("div");
    blase.className = "blase";
    blase.setAttribute("aria-hidden", "true");
    schiene.append(blase);
  }
  let schild = null;
  if (text && stufe) {
    schiene.classList.add("mit-schild");
    schild = document.createElement("div");
    schild.className = "schild";
    schild.setAttribute("aria-hidden", "true");
    schiene.append(schild);
  }

  const zeigen = () => {
    const v = Number(input.value);
    schiene.style.setProperty("--anteil", anteil(v));
    if (!text) return;
    const oben = text(v, Boolean(zug?.fein));
    if (oben) blase.textContent = oben;
    blase.hidden = !oben;
    input.setAttribute("aria-valuetext", vorlesen ? vorlesen(v) : text(v, false));
    if (schild) schild.textContent = text(v, false);
  };

  let zug = null; // laufende Bewegung
  let haltUhr = 0;

  const setzen = (v) => {
    if (v === Number(input.value)) return;
    input.value = v;
    zeigen();
    bewegt?.(v);
  };

  const haltenStarten = () => {
    clearTimeout(haltUhr);
    if (!raste || zug.fein) return;
    zug.haltX = zug.x;
    haltUhr = setTimeout(() => {
      if (!zug) return;
      zug.fein = { x: zug.x, wert: Number(input.value) };
      schiene.classList.add("fein");
      zeigen();
    }, HALTEN);
  };

  schiene.addEventListener("pointerdown", (e) => {
    if (zug || (e.pointerType === "mouse" && e.button !== 0)) return;
    e.preventDefault();
    const r = schiene.getBoundingClientRect();
    const weg = r.width - GRIFF;
    const griffX = r.left + GRIFF / 2 + anteil(Number(input.value)) * weg;
    const amGriff = Math.abs(e.clientX - griffX) < 26;
    zug = {
      id: e.pointerId,
      vorher: Number(input.value),
      proPx: (max - min) / weg,
      // am Griff angefasst: nichts springt; daneben getippt: Griff kommt zum Finger
      nullX: amGriff ? e.clientX - (griffX - r.left - GRIFF / 2) : r.left + GRIFF / 2,
      startX: e.clientX,
      los: !amGriff,
      x: e.clientX,
      spur: [[e.timeStamp, e.clientX]],
      fein: null,
    };
    try {
      schiene.setPointerCapture(e.pointerId);
    } catch {
      /* Zeiger schon wieder weg */
    }
    schiene.classList.add("aktiv");
    start?.();
    if (zug.los) setzen(rasten(min + (zug.x - zug.nullX) * zug.proPx));
    haltenStarten();
  });

  schiene.addEventListener("pointermove", (e) => {
    if (!zug || e.pointerId !== zug.id) return;
    zug.x = e.clientX;
    zug.spur.push([e.timeStamp, e.clientX]);
    while (zug.spur.length > 2 && zug.spur[1][0] <= e.timeStamp - MESSZEIT) zug.spur.shift();
    const weg = e.clientX - zug.spur[0][1]; // in der Messzeit zurückgelegt
    if (zug.fein) {
      if (Math.abs(weg) / MESSZEIT < SCHNELL) {
        const dx = zug.x - zug.fein.x;
        const d = Math.sign(dx) * Math.max(0, Math.abs(dx) - (feinWeg < 10 ? FEIN_START : 0));
        setzen(klemmen(zug.fein.wert + Math.round(d / feinWeg)));
        return;
      }
      // schneller geworden: in Schieberichtung einrasten, von dort geht es grob weiter
      zug.fein = null;
      zug.los = true;
      schiene.classList.remove("fein");
      const n = (Number(input.value) - mitte) / raste;
      setzen(klemmen(mitte + raste * (weg > 0 ? Math.ceil(n) : Math.floor(n))));
      zeigen();
      zug.nullX = zug.x - (Number(input.value) - min) / zug.proPx;
      haltenStarten();
      return;
    }
    if (!zug.los && Math.abs(zug.x - zug.startX) < RUHE) return;
    zug.los = true;
    setzen(rasten(min + (zug.x - zug.nullX) * zug.proPx));
    if (Math.abs(zug.x - zug.haltX) > RUHE) haltenStarten();
  });

  const ende = (e) => {
    if (!zug || e.pointerId !== zug.id) return;
    const vorher = zug.vorher;
    zug = null;
    clearTimeout(haltUhr);
    schiene.classList.remove("aktiv", "fein");
    zeigen();
    const v = Number(input.value);
    fertig?.(v, v !== vorher);
  };
  for (const n of ["pointerup", "pointercancel", "lostpointercapture"]) schiene.addEventListener(n, ende);

  // Tastatur und Bedienungshilfen
  input.addEventListener("input", () => {
    zeigen();
    bewegt?.(Number(input.value));
  });
  input.addEventListener("change", () => fertig?.(Number(input.value), true));
  zeigen();
  return { setzen: (v) => { input.value = v; zeigen(); } };
}
