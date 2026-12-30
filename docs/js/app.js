// Oberfläche: Schriftpaket verwalten, Text einfügen, schreiben, Vorschau, PDF/PNG teilen.

import { Schrift } from "./schrift.js";
import { setzen } from "./layout.js";
import { ausHTML, ausText, bloeckeZuHTML } from "./eingabe.js";
import { pdfErstellen } from "./pdf.js";
import { regler } from "./regler.js";
import { vorschau, pngErstellen } from "./render.js";

const APP_VERSION = "11 (30.12.2026)";
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------------------
// Speicher (IndexedDB für das Schriftpaket, localStorage für Einstellungen)
// ---------------------------------------------------------------------------

function datenbank() {
  return new Promise((ok, fehler) => {
    const r = indexedDB.open("handschrift", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("daten");
    r.onsuccess = () => ok(r.result);
    r.onerror = () => fehler(r.error);
  });
}

async function speicherLesen(schluessel) {
  const db = await datenbank();
  return new Promise((ok, fehler) => {
    const r = db.transaction("daten").objectStore("daten").get(schluessel);
    r.onsuccess = () => ok(r.result);
    r.onerror = () => fehler(r.error);
  });
}

async function speicherSchreiben(schluessel, wert) {
  const db = await datenbank();
  return new Promise((ok, fehler) => {
    const tx = db.transaction("daten", "readwrite");
    tx.objectStore("daten").put(wert, schluessel);
    tx.oncomplete = () => ok();
    tx.onerror = () => fehler(tx.error);
  });
}

const STANDARD = { vorlage: "liniert", schnell: 35, groesse: 100, dpi: 600, pngLinien: false };
let einstellungen = { ...STANDARD };
try {
  einstellungen = { ...STANDARD, ...JSON.parse(localStorage.getItem("einstellungen") || "{}") };
} catch {
  /* ungültige Einstellungen ignorieren */
}
if (einstellungen.stand !== 2) {
  // Voreinstellung wurde ordentlicher; nur ändern, wenn der Regler noch auf der alten Voreinstellung steht
  if (einstellungen.schnell === 50) einstellungen.schnell = 35;
  einstellungen.stand = 2;
}
// Ordentlich–Schnell: Der Regler geht von 0 bis 100 %, alle 25 % liegt eine Stufe mit Namen; dazwischen wird
// gleichmäßig umgerechnet. "normal" ist die bisherige Voreinstellung.
const STUFEN = [["sehr ordentlich", 0], ["ordentlich", 18], ["normal", 35], ["zügig", 65], ["schnell", 100]];
const ausRegler = (r) => {
  const i = Math.min(3, Math.floor(r / 25));
  const [a, b] = [STUFEN[i][1], STUFEN[i + 1][1]];
  return Math.round((a + ((b - a) * (r - 25 * i)) / 25) * 100) / 100;
};
const zuRegler = (v) => {
  const i = Math.max(0, Math.min(3, STUFEN.findIndex((s) => s[1] > v) - 1 + (v >= 100 ? 5 : 0)));
  const [a, b] = [STUFEN[i][1], STUFEN[i + 1][1]];
  return Math.round(25 * (i + (v - a) / (b - a)));
};
einstellungen.groesse = Math.max(75, Math.min(125, einstellungen.groesse));
const merken = () => localStorage.setItem("einstellungen", JSON.stringify(einstellungen));

// ---------------------------------------------------------------------------
// Zustand
// ---------------------------------------------------------------------------

let schrift = null;
let paketInfo = "";
let paketName = "";
let startwert = (Math.random() * 2 ** 31) >>> 0;
let ergebnis = null;
let pdfDatei = null;
let pngDateien = null;
let pngAuftrag = 0;
let schreibAuftrag = 0;

function hinweis(text, warnung = false) {
  const h = $("hinweis");
  h.textContent = text;
  h.classList.toggle("warnung", warnung);
}

const pause = () => new Promise((r) => setTimeout(r, 30));

// ---------------------------------------------------------------------------
// Schriftpaket
// ---------------------------------------------------------------------------

async function paketAusBytes(bytes) {
  const u8 = new Uint8Array(bytes);
  let text;
  if (u8[0] === 0x1f && u8[1] === 0x8b) {
    const strom = new Blob([u8]).stream().pipeThrough(new DecompressionStream("gzip"));
    text = await new Response(strom).text();
  } else {
    text = new TextDecoder().decode(u8);
  }
  let paket;
  try {
    paket = JSON.parse(text);
  } catch {
    throw new Error("Diese Datei ist kein Schriftpaket.");
  }
  if (!paket.woerter || !paket.statistik) throw new Error("Diese Datei ist kein Schriftpaket.");
  return paket;
}

function paketKnopf() {
  $("paket-knopf").textContent = schrift ? `Schrift: ${paketName} ✓` : "Kein Schriftpaket";
}

function paketDialogFuellen(meldung = "") {
  $("paket-meldung").textContent = meldung;
  $("paket-meldung").hidden = !meldung;
  $("paket-name").textContent = schrift ? paketName : "";
  $("paket-info").textContent = schrift ? paketInfo : "Noch kein Schriftpaket geladen.";
  $("app-version").textContent = `App-Version ${APP_VERSION}`;
}

// datei: { name, geladen } der gewählten Datei (fehlt bei Paketen, die eine ältere App-Version gespeichert hat)
async function paketAktivieren(bytes, datei) {
  $("paket-knopf").textContent = "Schrift wird geladen …";
  await pause();
  const paket = await paketAusBytes(bytes);
  schrift = new Schrift(paket);
  const zeichen = new Set(schrift.woerter.flatMap((w) => w.z));
  const stand = paket.stand;
  paketName = datei?.name?.replace(/(\.json)?(\.gz)?$/i, "") || (stand ? `Version ${stand.name}` : "geladen");
  const zeilen = [];
  if (datei?.name) zeilen.push(`Datei: ${datei.name}`);
  zeilen.push(stand ? `Version im Paket: ${stand.name} vom ${stand.datum}` : "Version im Paket: ältere (ohne Nummer)");
  if (datei?.geladen) zeilen.push(`Geladen am ${new Date(datei.geladen).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" })}`);
  zeilen.push(`${schrift.woerter.length.toLocaleString("de-DE")} Wörter deiner Schrift, ${zeichen.size} verschiedene Zeichen, ${schrift.unterstriche.length} Unterstriche`);
  paketInfo = zeilen.join("\n");
  paketKnopf();
  $("willkommen").hidden = true;
}

async function paketDateiGewaehlt(ereignis) {
  const datei = ereignis.target.files?.[0];
  ereignis.target.value = "";
  if (!datei) return;
  try {
    const bytes = await datei.arrayBuffer();
    const info = { name: datei.name, geladen: Date.now() };
    await paketAktivieren(bytes, info);
    await speicherSchreiben("paket", bytes);
    await speicherSchreiben("paket-datei", info);
    if ($("paket-dialog").open) paketDialogFuellen("✓ Neu geladen und gespeichert");
    if (ergebnis) await schreiben(); // Vorschau gleich mit der neuen Schrift
    else hinweis(`„${datei.name}“ ist geladen. Du kannst jetzt Text einfügen und auf „Schreiben“ tippen.`);
  } catch (e) {
    console.error(e);
    hinweis(`Das Schriftpaket konnte nicht geladen werden: ${e.message}`, true);
    paketKnopf();
    if ($("paket-dialog").open) paketDialogFuellen(`Nicht geladen: ${e.message}`);
  }
}

async function start() {
  einstellungenAnzeigen();
  const gespeichert = localStorage.getItem("text");
  if (gespeichert) $("editor").innerHTML = gespeichert;
  try {
    const bytes = await speicherLesen("paket");
    if (bytes) {
      await paketAktivieren(bytes, await speicherLesen("paket-datei"));
    } else {
      $("paket-knopf").textContent = "Kein Schriftpaket";
      $("willkommen").hidden = false;
    }
  } catch (e) {
    console.error(e);
    $("paket-knopf").textContent = "Kein Schriftpaket";
    $("willkommen").hidden = false;
    hinweis(e.message.includes("veraltet") ? e.message : `Gespeichertes Schriftpaket defekt: ${e.message}`, true);
  }
  vorschauLeer();
  if ("serviceWorker" in navigator && location.protocol === "https:") {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
}

// ---------------------------------------------------------------------------
// Einstellungen
// ---------------------------------------------------------------------------

function segmentSetzen(id, wert) {
  for (const b of $(id).querySelectorAll("button")) b.setAttribute("aria-checked", String(b.dataset.wert === String(wert)));
}

function einstellungenAnzeigen() {
  segmentSetzen("vorlage", einstellungen.vorlage);
  segmentSetzen("dpi", einstellungen.dpi);
  reglerSchnell.setzen(zuRegler(einstellungen.schnell));
  reglerGroesse.setzen(einstellungen.groesse);
  $("groesse-wert").textContent = `${einstellungen.groesse} %`;
  $("png-linien").checked = einstellungen.pngLinien;
}

function segmentKlick(id, schluessel, umwandeln = (v) => v) {
  $(id).addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    einstellungen[schluessel] = umwandeln(b.dataset.wert);
    segmentSetzen(id, einstellungen[schluessel]);
    merken();
    if (schluessel === "vorlage") neuSchreibenWennVorhanden();
    if (schluessel === "dpi") pngVorbereiten();
  });
}

// Regler: beim Schieben nur anzeigen, erst beim Loslassen übernehmen und neu schreiben.
// Solange ein Finger einen Regler hält, ruht alle Rechenarbeit im Hintergrund.
let reglerAktiv = false;
let reglerTimer = 0;
function reglerEinrichten(id, { umrechnen = (v) => v, ...optionen } = {}) {
  return regler($(id), {
    ...optionen,
    start: () => {
      reglerAktiv = true;
      clearTimeout(reglerTimer);
    },
    fertig: (roh) => {
      reglerAktiv = false;
      const wert = umrechnen(roh);
      if (einstellungen[id] === wert) return;
      einstellungen[id] = wert;
      merken();
      neuSchreibenWennVorhanden();
    },
  });
}

const prozent = (v) => `${v} %`;
const reglerSchnell = reglerEinrichten("schnell", {
  raste: 25, // beim Schieben von Stufe zu Stufe, nach kurzem Halten einzelne Prozent
  mitte: 50,
  feinWeg: 5,
  feinStriche: 5,
  stufe: true,
  feinSichtbar: true,
  text: (r, fein) => (fein || r % 25 ? "" : STUFEN[r / 25][0]), // zwischen den Stufen steht nichts
  vorlesen: (r) => (r % 25 ? `zwischen ${STUFEN[Math.floor(r / 25)][0]} und ${STUFEN[Math.ceil(r / 25)][0]}` : STUFEN[r / 25][0]),
  umrechnen: ausRegler,
});
const reglerGroesse = reglerEinrichten("groesse", {
  raste: 5, // beim Schieben alle 5 %, nach kurzem Halten einzelne Prozent
  mitte: 100,
  text: prozent,
  bewegt: (v) => { $("groesse-wert").textContent = prozent(v); },
});

function neuSchreibenWennVorhanden() {
  if (!ergebnis) return;
  clearTimeout(reglerTimer);
  reglerTimer = setTimeout(schreiben, 60);
}

// ---------------------------------------------------------------------------
// Eingabefeld
// ---------------------------------------------------------------------------

function textMerken() {
  localStorage.setItem("text", $("editor").innerHTML);
}

$("editor").addEventListener("paste", (e) => {
  const html = e.clipboardData?.getData("text/html");
  const text = e.clipboardData?.getData("text/plain");
  if (!html && !text) return;
  e.preventDefault();
  let bloecke;
  if (html) {
    const doc = new DOMParser().parseFromString(html, "text/html");
    bloecke = ausHTML(doc.body);
    if (!bloecke.length && text) bloecke = ausText(text);
  } else {
    bloecke = ausText(text);
  }
  document.execCommand("insertHTML", false, bloeckeZuHTML(bloecke));
  textMerken();
});

$("editor").addEventListener("input", textMerken);

$("leeren").addEventListener("click", () => {
  $("editor").innerHTML = "";
  textMerken();
  $("editor").focus();
});

// ---------------------------------------------------------------------------
// Schreiben, Vorschau, Dateien
// ---------------------------------------------------------------------------

function vorschauLeer() {
  const v = $("vorschau");
  v.innerHTML = "";
  const p = document.createElement("p");
  p.className = "leer";
  p.textContent = schrift ? "Hier erscheint die Vorschau." : "Zuerst das Schriftpaket laden.";
  v.append(p);
}

function vorschauBreite() {
  const v = $("vorschau");
  return Math.max(280, Math.min(v.clientWidth || 600, 900));
}

async function schreiben() {
  if (!schrift) {
    hinweis("Bitte zuerst das Schriftpaket laden.", true);
    $("willkommen").hidden = false;
    return;
  }
  const bloecke = ausHTML($("editor"));
  if (!bloecke.length) {
    hinweis("Bitte zuerst Text einfügen.", true);
    return;
  }
  const auftrag = ++schreibAuftrag;
  pngAuftrag += 1; // hält eine noch laufende PNG-Erstellung sofort an
  $("png").disabled = true;
  $("schreiben").disabled = true;
  hinweis("Schreibe …");
  await pause();
  if (auftrag !== schreibAuftrag) return;
  try {
    const t0 = performance.now();
    ergebnis = setzen(schrift, bloecke, {
      vorlage: einstellungen.vorlage,
      startwert,
      schnell: einstellungen.schnell / 100,
      groesse: einstellungen.groesse / 100,
    });
    const dauer = Math.round(performance.now() - t0);
    const v = $("vorschau");
    v.innerHTML = "";
    const breite = vorschauBreite();
    ergebnis.seiten.forEach((seite, i) => {
      const c = document.createElement("canvas");
      v.append(c);
      vorschau(c, seite, breite);
      if (ergebnis.seiten.length > 1) {
        const n = document.createElement("div");
        n.className = "seitenzahl";
        n.textContent = `Seite ${i + 1} von ${ergebnis.seiten.length}`;
        v.append(n);
      }
    });
    const seitenText = ergebnis.seiten.length === 1 ? "1 Seite" : `${ergebnis.seiten.length} Seiten`;
    if (ergebnis.fehlend.length) {
      hinweis(`${seitenText}. Diese Zeichen gibt es in deiner Schrift noch nicht und wurden ausgelassen: ${ergebnis.fehlend.join(" ")}`, true);
    } else {
      hinweis(`${seitenText} geschrieben (${dauer} ms).`);
    }
    $("wuerfeln").disabled = false;
    pdfDatei = null;
    $("pdf").disabled = true;
    const pdf = new File([await pdfErstellen(ergebnis.seiten)], "Handschrift.pdf", { type: "application/pdf" });
    if (auftrag !== schreibAuftrag) return; // inzwischen neu geschrieben
    pdfDatei = pdf;
    $("pdf").disabled = false;
    pngVorbereiten();
  } catch (e) {
    console.error(e);
    hinweis(`Fehler beim Schreiben: ${e.message}`, true);
  } finally {
    if (auftrag === schreibAuftrag) $("schreiben").disabled = false;
  }
}

async function pngVorbereiten() {
  if (!ergebnis) return;
  const auftrag = ++pngAuftrag;
  pngDateien = null;
  const knopf = $("png");
  knopf.disabled = true;
  knopf.textContent = "PNG …";
  const dateien = [];
  const seiten = ergebnis.seiten;
  const n = seiten.length;
  // Zwischen den Streifen Luft für die Bedienung lassen, bei bewegtem Regler warten, überholte Aufträge abbrechen
  const weiter = async () => {
    do await new Promise((r) => setTimeout(r, reglerAktiv ? 80 : 4));
    while (auftrag === pngAuftrag && reglerAktiv);
    return auftrag === pngAuftrag;
  };
  for (let i = 0; i < n; i++) {
    const blob = await pngErstellen(seiten[i], einstellungen.dpi, {
      weiter,
      mitVorlage: einstellungen.pngLinien,
      fortschritt: (f) => {
        if (auftrag === pngAuftrag) knopf.textContent = `PNG … ${Math.round(((i + f) / n) * 100)} %`;
      },
    });
    if (!blob || auftrag !== pngAuftrag) return; // inzwischen neu geschrieben
    const name = n === 1 ? "Handschrift.png" : `Handschrift-Seite-${i + 1}.png`;
    dateien.push(new File([blob], name, { type: "image/png" }));
  }
  pngDateien = dateien;
  knopf.textContent = n === 1 ? "PNG teilen" : `${n} PNGs teilen`;
  knopf.disabled = false;
}

async function teilen(dateien) {
  if (!dateien?.length) return;
  if (navigator.canShare && navigator.canShare({ files: dateien })) {
    try {
      await navigator.share({ files: dateien });
      return;
    } catch (e) {
      if (e.name === "AbortError") return;
      console.warn(e);
    }
  }
  // Rückfall: herunterladen
  for (const d of dateien) {
    const url = URL.createObjectURL(d);
    const a = Object.assign(document.createElement("a"), { href: url, download: d.name });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  }
}

// ---------------------------------------------------------------------------
// Ereignisse
// ---------------------------------------------------------------------------

segmentKlick("vorlage", "vorlage");
segmentKlick("dpi", "dpi", Number);
$("png-linien").addEventListener("change", (e) => {
  einstellungen.pngLinien = e.target.checked;
  merken();
  pngVorbereiten();
});

$("schreiben").addEventListener("click", schreiben);
$("wuerfeln").addEventListener("click", () => {
  startwert = (Math.random() * 2 ** 31) >>> 0;
  schreiben();
});
$("pdf").addEventListener("click", () => teilen(pdfDatei ? [pdfDatei] : null));
$("png").addEventListener("click", () => teilen(pngDateien));

$("paket-datei-1").addEventListener("change", paketDateiGewaehlt);
$("paket-datei-2").addEventListener("change", paketDateiGewaehlt);
$("paket-knopf").addEventListener("click", () => {
  paketDialogFuellen();
  $("paket-dialog").showModal();
});

let breiteAlt = 0;
window.addEventListener("resize", () => {
  const b = vorschauBreite();
  if (!ergebnis || Math.abs(b - breiteAlt) < 40) return;
  breiteAlt = b;
  const canvases = $("vorschau").querySelectorAll("canvas");
  ergebnis.seiten.forEach((s, i) => canvases[i] && vorschau(canvases[i], s, b));
});

start();
