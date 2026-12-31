// Network first so updates show up immediately; the saved copy when there is no signal, or too little of it.
// The offline translator is not in here: offline.js keeps it in IndexedDB, so an update leaves it alone.
const CACHE = "orale-v13", PATIENCE = 2500;
let slowUntil = 0; // one file that never came is enough: do not wait again for each of the others
const FILES = ["./", "index.html", "style.css", "spell.js", "sound.js", "app.js", "talk.js", "offline.js", "offline/pack.js", "offline/store.js", "phrases.js", "fonts/gabarito.woff2", "icon.svg", "manifest.webmanifest"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES.map((f) => new Request(f, { cache: "reload" })))));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  // The offline pack and the phrase recordings: offline.js and sound.js store them. Answer all the same: when a service worker lets big downloads pass
  // without answering, WebKit stalls them for 20 seconds at a time.
  if (url.origin !== location.origin || /\/audio\/|\/offline\/(?!pack\.js|store\.js)/.test(url.pathname)) return e.respondWith(fetch(e.request));
  e.respondWith((async () => {
    const c = await caches.open(CACHE), kept = await c.match(e.request, { ignoreSearch: true });
    if (kept && (!navigator.onLine || Date.now() < slowUntil)) return kept;
    const net = fetch(e.request).then((res) => {
      if (res.ok) c.put(url.origin + url.pathname, res.clone()).catch(() => {});
      return res.ok || !kept ? res : kept;
    });
    e.waitUntil(net.catch(() => {}));
    if (!kept) return net;
    let came = false;
    net.then(() => (came = true), () => {});
    setTimeout(() => { if (!came) slowUntil = Date.now() + 20000; }, PATIENCE);
    return Promise.race([net.catch(() => kept), new Promise((ok) => setTimeout(() => ok(kept), PATIENCE))]);
  })());
});
