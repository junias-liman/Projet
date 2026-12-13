// Service worker de ComptaSc : garde l'interface en cache pour qu'elle s'ouvre même sans réseau.
const CACHE = "comptasc-v1";
const A_GARDER = [
  "/hors-ligne/",
  "/static/vendor/bootstrap/bootstrap.min.css",
  "/static/vendor/bootstrap/bootstrap.bundle.min.js",
  "/static/pieces/import.js",
  "/static/pieces/icones/comptasc-192.png",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(A_GARDER)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((cles) => Promise.all(cles.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith("/static/")) {
    // Fichiers statiques : le cache d'abord.
    e.respondWith(caches.match(req).then((r) => r || fetch(req).then((rep) => {
      const copie = rep.clone();
      caches.open(CACHE).then((c) => c.put(req, copie));
      return rep;
    })));
  } else if (req.mode === "navigate") {
    // Pages : le réseau d'abord, la page « hors ligne » en secours.
    e.respondWith(fetch(req).catch(() => caches.match("/hors-ligne/")));
  }
});
