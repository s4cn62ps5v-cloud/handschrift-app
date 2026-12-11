// Eingabe zerlegen: eingefügter Rich-Text (HTML) oder Markdown/Klartext → Blöcke mit Läufen.
//
// Block: { typ: "absatz" | "ueberschrift" | "liste" | "leer", laeufe: [{text, fett, farbe}],
//          zeichen?: "-" | "→" | "⇒" | "↳" | "=" | "1.", ebene?: 0.. }

export const ROT = "#C8201E";

// Farbe aus CSS-Wert grob einordnen: rot bleibt rot, alles andere wird Stiftblau
function farbeEinordnen(css) {
  if (!css) return null;
  const m = css.match(/rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)/i);
  let r;
  let g;
  let b;
  if (m) {
    [r, g, b] = [Number(m[1]), Number(m[2]), Number(m[3])];
  } else {
    const h = css.trim().replace("#", "");
    if (/^[0-9a-f]{6}$/i.test(h)) {
      r = parseInt(h.slice(0, 2), 16);
      g = parseInt(h.slice(2, 4), 16);
      b = parseInt(h.slice(4, 6), 16);
    } else if (/^[0-9a-f]{3}$/i.test(h)) {
      r = parseInt(h[0] + h[0], 16);
      g = parseInt(h[1] + h[1], 16);
      b = parseInt(h[2] + h[2], 16);
    } else if (/^red|crimson|firebrick|darkred|tomato$/i.test(css.trim())) {
      return ROT;
    } else {
      return null;
    }
  }
  if (r > 140 && r > 1.6 * g && r > 1.6 * b) return ROT;
  return null;
}

const BLOCK_TAGS = new Set(["P", "DIV", "H1", "H2", "H3", "H4", "H5", "H6", "LI", "BLOCKQUOTE", "PRE", "TR", "SECTION", "ARTICLE"]);

// Markdown-Inline: **fett**, __fett__, <span style=color:red>
function inlineMarkdown(text, basis) {
  const laeufe = [];
  const re = /(\*\*|__)(.+?)\1/g;
  let pos = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > pos) laeufe.push({ ...basis, text: text.slice(pos, m.index) });
    laeufe.push({ ...basis, text: m[2], fett: true });
    pos = m.index + m[0].length;
  }
  if (pos < text.length) laeufe.push({ ...basis, text: text.slice(pos) });
  // einzelne *kursiv* Sterne entfernen
  for (const l of laeufe) l.text = l.text.replace(/(^|\s)\*(\S[^*]*\S|\S)\*(?=\s|$|[.,;:!?])/g, "$1$2").replace(/`/g, "");
  return laeufe;
}

const LISTEN_MUSTER = [
  [/^\s*(?:->|→)\s*/, "→"],
  [/^\s*(?:=>|⇒)\s*/, "⇒"],
  [/^\s*(?:↳|\|_)\s*/, "↳"],
  [/^\s*=\s+/, "="],
  [/^\s*[-–•*+]\s+/, "-"],
];

// Klartext/Markdown-Zeilen in Blöcke
export function ausText(text) {
  const bloecke = [];
  const zeilen = text.replace(/\r\n?/g, "\n").split("\n");
  let absatz = null;
  let leerzeilen = 0;
  const absatzEnde = () => {
    if (absatz) bloecke.push(absatz);
    absatz = null;
  };
  for (const roh of zeilen) {
    const zeile = roh.replace(/\s+$/, "");
    if (!zeile.trim()) {
      // eine Leerzeile = neuer Absatz (neue Zeile), erst zwei oder mehr = freie Zeile
      absatzEnde();
      leerzeilen += 1;
      continue;
    }
    if (leerzeilen >= 2 && bloecke.length && bloecke[bloecke.length - 1].typ !== "leer") bloecke.push({ typ: "leer" });
    leerzeilen = 0;
    if (/^\s*(---+|\*\*\*+|___+)\s*$/.test(zeile)) continue;
    const ue = zeile.match(/^\s*(#{1,6})\s+(.*)$/);
    if (ue) {
      absatzEnde();
      bloecke.push({ typ: "ueberschrift", laeufe: inlineMarkdown(ue[2].replace(/\*\*/g, ""), { fett: true }) });
      continue;
    }
    const einzug = (zeile.match(/^\s*/)[0].replace(/\t/g, "  ").length / 2) | 0;
    let liste = null;
    for (const [re, zeichen] of LISTEN_MUSTER) {
      const m = zeile.match(re);
      if (m) {
        liste = { zeichen, rest: zeile.slice(m[0].length) };
        break;
      }
    }
    const num = zeile.match(/^\s*(\d{1,2}|[a-z])[.)]\s+/);
    if (!liste && num) liste = { zeichen: num[1] + (zeile.includes(num[1] + ")") ? ")" : "."), rest: zeile.slice(num[0].length) };
    if (liste) {
      absatzEnde();
      bloecke.push({ typ: "liste", zeichen: liste.zeichen, ebene: Math.min(einzug, 3), laeufe: inlineMarkdown(liste.rest, {}) });
      continue;
    }
    // ganze Zeile fett → Überschrift
    const ganzFett = zeile.trim().match(/^(\*\*|__)([^*_]+)\1:?$/);
    if (ganzFett) {
      absatzEnde();
      bloecke.push({ typ: "ueberschrift", laeufe: [{ text: zeile.trim().replace(/\*\*|__/g, ""), fett: true }] });
      continue;
    }
    if (!absatz) absatz = { typ: "absatz", laeufe: [] };
    else absatz.laeufe.push({ text: " " });
    absatz.laeufe.push(...inlineMarkdown(zeile.trim(), {}));
  }
  absatzEnde();
  while (bloecke.length && bloecke[bloecke.length - 1].typ === "leer") bloecke.pop();
  return bloecke;
}

// HTML (aus contenteditable / Zwischenablage) in Blöcke
export function ausHTML(wurzel) {
  const bloecke = [];
  let akt = null;
  const hatText = (b) => b && b.laeufe.some((l) => l.text.trim());
  const abschliessen = () => {
    if (hatText(akt)) bloecke.push(akt);
    akt = null;
  };

  function gehen(knoten, stil, tiefe) {
    if (knoten.nodeType === 3) {
      const text = knoten.nodeValue.replace(/[\s\u00a0]+/g, " ");
      if (!text) return;
      if (!akt) akt = { typ: "absatz", laeufe: [] };
      akt.laeufe.push({ text, fett: stil.fett, farbe: stil.farbe });
      return;
    }
    if (knoten.nodeType !== 1) return;
    const tag = knoten.tagName;
    if (["STYLE", "SCRIPT", "HEAD", "META", "TITLE", "NOSCRIPT"].includes(tag)) return;
    if (tag === "BR") {
      if (hatText(akt)) {
        bloecke.push(akt);
        akt = null;
      } else {
        bloecke.push({ typ: "leer" });
      }
      return;
    }
    const neu = { ...stil };
    const st = knoten.style || {};
    if (tag === "B" || tag === "STRONG" || /^H[1-6]$/.test(tag) || tag === "TH") neu.fett = true;
    const gewicht = st.fontWeight;
    if (gewicht === "bold" || gewicht === "bolder" || Number(gewicht) >= 600) neu.fett = true;
    else if (gewicht === "normal" || (Number(gewicht) && Number(gewicht) < 600)) neu.fett = /^H[1-6]$/.test(tag);
    const farbe = farbeEinordnen(st.color || (knoten.getAttribute && knoten.getAttribute("color")));
    if (farbe) neu.farbe = farbe;
    else if (st.color) neu.farbe = null;

    const liste = tag === "UL" || tag === "OL";
    const istBlock = BLOCK_TAGS.has(tag) || liste || tag === "TABLE";
    const t = liste ? tiefe + 1 : tiefe;
    if (istBlock) abschliessen();
    if (tag === "LI") {
      const eltern = knoten.parentElement;
      const ol = eltern && eltern.tagName === "OL";
      const nr = ol ? Array.prototype.indexOf.call(eltern.children, knoten) + Number(eltern.getAttribute("start") || 1) : 0;
      akt = { typ: "liste", zeichen: ol ? `${nr}.` : "-", ebene: Math.min(3, Math.max(0, tiefe - 1)), laeufe: [] };
    } else if (/^H[1-6]$/.test(tag)) {
      akt = { typ: "ueberschrift", laeufe: [] };
    } else if (BLOCK_TAGS.has(tag)) {
      akt = { typ: "absatz", laeufe: [], ebene: Number((knoten.dataset && knoten.dataset.ebene) || 0) };
    }
    if ((tag === "TD" || tag === "TH") && akt && hatText(akt)) akt.laeufe.push({ text: "  ", fett: false, farbe: null });
    const vorher = bloecke.length;
    for (const kind of knoten.childNodes) gehen(kind, neu, t);
    if (istBlock) {
      const leer = !hatText(akt) && bloecke.length === vorher;
      abschliessen();
      if (leer && (tag === "P" || tag === "DIV")) bloecke.push({ typ: "leer" });
    }
  }
  gehen(wurzel, { fett: false, farbe: null }, 0);
  abschliessen();

  // Nachbearbeitung: Listenzeichen, Markdown-Überschriften und **fett** im Text erkennen
  const erg = [];
  for (const b of bloecke) {
    if (b.typ === "leer") {
      if (erg.length && erg[erg.length - 1].typ !== "leer") erg.push(b);
      continue;
    }
    let laeufe = b.laeufe.filter((l) => l.text);
    // führende Leerzeichen entfernen
    while (laeufe.length && !laeufe[0].text.trim()) laeufe.shift();
    if (!laeufe.length) continue;
    laeufe[0] = { ...laeufe[0], text: laeufe[0].text.replace(/^\s+/, "") };
    let block = { ...b };
    if (block.typ === "absatz") {
      const t0 = laeufe[0].text;
      const ue = t0.match(/^#{1,6}\s+/);
      let gefunden = false;
      if (ue) {
        block = { typ: "ueberschrift" };
        laeufe[0] = { ...laeufe[0], text: t0.slice(ue[0].length) };
        laeufe = laeufe.map((l) => ({ ...l, fett: true }));
        gefunden = true;
      }
      for (const [re, zeichen] of LISTEN_MUSTER) {
        if (gefunden) break;
        const m = t0.match(re);
        if (m) {
          block = { typ: "liste", zeichen, ebene: b.ebene || 0 };
          laeufe[0] = { ...laeufe[0], text: t0.slice(m[0].length) };
          gefunden = true;
        }
      }
      const num = !gefunden && t0.match(/^(\d{1,2})[.)]\s+/);
      if (num) {
        block = { typ: "liste", zeichen: num[1] + ".", ebene: b.ebene || 0 };
        laeufe[0] = { ...laeufe[0], text: t0.slice(num[0].length) };
      }
    } else if (block.typ === "liste" && block.zeichen === "-") {
      const t0 = laeufe[0].text;
      for (const [re, zeichen] of LISTEN_MUSTER.slice(0, 3)) {
        const m = t0.match(re);
        if (m) {
          block.zeichen = zeichen;
          laeufe[0] = { ...laeufe[0], text: t0.slice(m[0].length) };
          break;
        }
      }
    }
    // Markdown-Fett in Läufen auflösen
    const aufgeloest = [];
    for (const l of laeufe) aufgeloest.push(...inlineMarkdown(l.text, { fett: l.fett, farbe: l.farbe }));
    block.laeufe = aufgeloest.filter((l) => l.text);
    // Absatz nur aus fettem Text (kurz) → Überschrift
    const inhalt = block.laeufe.filter((l) => l.text.trim());
    if (block.typ === "absatz" && inhalt.length && inhalt.every((l) => l.fett) && inhalt.map((l) => l.text).join("").length < 90) {
      block = { typ: "ueberschrift", laeufe: block.laeufe };
    }
    if (block.laeufe.some((l) => l.text.trim())) erg.push(block);
  }
  while (erg.length && erg[erg.length - 1].typ === "leer") erg.pop();
  while (erg.length && erg[0].typ === "leer") erg.shift();
  return erg;
}

// Blöcke wieder als einfaches HTML für das Eingabefeld (zeigt, was geschrieben wird)
export function bloeckeZuHTML(bloecke) {
  const esc = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const laeufe = (ls, ohneFett) =>
    ls
      .map((l) => {
        let t = esc(l.text);
        if (l.fett && !ohneFett) t = `<b>${t}</b>`;
        if (l.farbe) t = `<span style="color:${l.farbe}">${t}</span>`;
        return t;
      })
      .join("");
  return bloecke
    .map((b) => {
      if (b.typ === "leer") return "<p><br></p>";
      if (b.typ === "ueberschrift") return `<h3>${laeufe(b.laeufe, true)}</h3>`;
      if (b.typ === "liste") return `<p data-ebene="${b.ebene || 0}">${esc(b.zeichen)} ${laeufe(b.laeufe)}</p>`;
      return `<p>${laeufe(b.laeufe)}</p>`;
    })
    .join("");
}
