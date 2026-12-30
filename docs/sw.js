// Offline-Fähigkeit: App-Dateien zwischenspeichern. Online wird immer zuerst die neueste Version geholt.
const CACHE = "handschrift-v12";
const DATEIEN = [
  "./",
  "index.html",
  "css/app.css",
  "js/app.js",
  "js/schrift.js",
  "js/uebergang.js",
  "js/layout.js",
  "js/eingabe.js",
  "js/pdf.js",
  "js/render.js",
  "js/regler.js",
  "js/akzente.js",
  "js/zufall.js",
  "manifest.webmanifest",
  "icons/icon-180.png",
  "icons/icon-192.png",
  "icons/icon-512.png",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(DATEIEN.map((d) => new Request(d, { cache: "reload" })))));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(
    fetch(e.request, { cache: "no-cache" })
      .then((antwort) => {
        if (antwort.ok) {
          const kopie = antwort.clone();
          caches.open(CACHE).then((c) => c.put(e.request, kopie));
        }
        return antwort;
      })
      .catch(() => caches.match(e.request, { ignoreSearch: true })),
  );
});
