/* PrismView service worker: offline-ready app shell and local demo assets. */
const CACHE_NAME = 'prismview-web-v1';
const APP_SHELL = [
  './',
  './app/',
  './app/style.css',
  './app/app.js',
  './manifest.webmanifest',
  './assets/prismview.svg',
  './assets/prismview-192.png',
  './assets/prismview-256.png',
  './assets/prismview-512.png',
  './assets/prismview-screenshot.png',
  './samples/Alpine%20Lake.png',
  './samples/Desert%20Dunes.jpg',
  './samples/Forest%20Mist.jpg',
  './samples/Midnight%20Ridge.png',
  './samples/Prism%20Bubbles.webp',
  './samples/Sakura%20Dusk.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(async () => (
          (await caches.match(request)) ||
          (await caches.match('./app/')) ||
          (await caches.match('./')) ||
          Response.error()
        ))
    );
    return;
  }

  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
        }
        return response;
      });
    })
  );
});
