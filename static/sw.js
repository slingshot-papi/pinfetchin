/**
 * PinFetch Service Worker
 * Uses network-first for HTML/CSS/JS so UI updates apply immediately.
 */

const CACHE_NAME = 'pinfetch-v7';
const STATIC_ASSETS = [
    '/static/css/style.css?v=7',
    '/static/js/state.js?v=7',
    '/static/js/api.js?v=7',
    '/static/js/ui.js?v=7',
    '/static/js/app.js?v=7',
    '/static/js/pwa.js?v=2',
    '/static/icons/favicon.svg',
    '/static/icons/icon-192.svg',
    '/manifest.json'
];

self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS)).catch(() => {})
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
    const requestUrl = new URL(event.request.url);
    if (event.request.method !== 'GET' || requestUrl.pathname.startsWith('/api/')) {
        return;
    }

    // Network-first strategy: always get fresh CSS/HTML/JS when online, fall back to cache offline
    event.respondWith(
        fetch(event.request)
            .then((networkResponse) => {
                if (networkResponse && networkResponse.status === 200 && requestUrl.origin === self.location.origin) {
                    const clone = networkResponse.clone();
                    caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
                }
                return networkResponse;
            })
            .catch(() => caches.match(event.request))
    );
});
