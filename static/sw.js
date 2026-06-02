const CACHE_NAME = 'claude-kontrol-v9';
const STATIC_ASSETS = [
  '/static/manifest.json',
  '/static/icon-192.png',
  '/static/icon-512.png',
  '/static/apple-touch-icon.png',
  '/static/styles.css',
  '/static/app.js'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);

  if (event.request.method !== 'GET') return;

  // Don't intercept dynamic/streaming endpoints
  if (
    url.pathname.startsWith('/chat') ||
    url.pathname.startsWith('/login') ||
    url.pathname.startsWith('/conversations') ||
    url.pathname.startsWith('/stats') ||
    url.pathname.startsWith('/screen-') ||
    url.pathname.startsWith('/upload') ||
    url.pathname.startsWith('/mouse') ||
    url.pathname.startsWith('/keyboard') ||
    url.pathname.startsWith('/d/') ||
    url.pathname.startsWith('/macros') ||
    url.pathname.startsWith('/messages') ||
    url.pathname.startsWith('/ws/')
  ) {
    return;
  }

  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.match(event.request).then((cached) => cached || fetch(event.request))
    );
    return;
  }

  // Network first for HTML, fallback to cache only on offline
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
