/* CoinPilot service worker: makes the app installable and opens instantly.
   App shell = network-first with cache fallback; live data (/api) always goes to the network. */
const CACHE = "cp-v21";
const SHELL = ["/", "/static/app.css?v=20", "/static/ind.js?v=20", "/static/v9.js?v=20", "/static/v10.js?v=20", "/static/v11.js?v=20", "/static/v12.js?v=20", "/static/app.js?v=20", "/static/viewer.js?v=20", "/static/lwc.js?v=20", "/static/v14.js?v=20", "/static/v17.js?v=20", "/static/v18.js?v=20", "/static/icon-192.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).catch(() => {})); self.skipWaiting(); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api")) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const cp = r.clone(); caches.open(CACHE).then(c => c.put(e.request, cp)); } return r; })
    .catch(() => caches.match(e.request).then(r => r || caches.match("/"))));
});
self.addEventListener("notificationclick", e => { e.notification.close(); e.waitUntil(self.clients.matchAll({ type: "window" }).then(cs => cs.length ? cs[0].focus() : self.clients.openWindow("/"))); });
