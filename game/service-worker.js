const CACHE_PREFIX = 'qrandur-game-release-';
const CACHE_NAME = CACHE_PREFIX + 'v1';
const SCOPE_URL = new URL(self.registration.scope);
const INDEX_URL = new URL('index.html', SCOPE_URL).href;
const APP_SHELL = [
  './', './index.html', './styles.css', './theme.css', './site-integration.css',
  './favicon.svg', './manifest.json', './icons/icon-192.png',
  './icons/icon-512.png', './icons/apple-touch-icon.png',
  './cosmetics.js', './cosmetics.css', './art/tallinn-posters-1.png',
  './art/tallinn-posters-2.png', './features.js', './music-preview.js',
  './community.js', './vendor/leaflet/leaflet.js', './vendor/leaflet/leaflet.css',
  './vendor/leaflet/images/marker-icon.png',
  './vendor/leaflet/images/marker-icon-2x.png',
  './vendor/leaflet/images/marker-shadow.png',
  './vendor/leaflet/images/layers.png', './vendor/leaflet/images/layers-2x.png',
  './places.js', './progress.js', './account.css', './account.js',
  './account-config.js', './vendor/supabase-2.118.0.js',
  './vendor/html5-qrcode-2.3.8.min.js',
  ...Array.from({ length: 24 }, (_, i) => `./art/f${i + 1}.svg`)
].map(path => new URL(path, SCOPE_URL).href);
const SHELL_URLS = new Set(APP_SHELL);

function publicShellResponse(response, url) {
  const privateResponse = /(?:^|,)\s*(?:no-store|private)(?:\s|,|=|$)/i
    .test(response.headers.get('Cache-Control') || '');
  return response.ok && !response.redirected && !privateResponse &&
    (!response.url || response.url === url);
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    // Validate every shell response before writing: addAll() would follow a
    // deployment redirect and could store the root website as the game index.
    const shell = await Promise.all(APP_SHELL.map(async url => {
      const response = await fetch(url, { cache: 'reload', redirect: 'error' });
      if (!publicShellResponse(response, url)) throw new Error('Invalid game shell response');
      return [url, response];
    }));
    const cache = await caches.open(CACHE_NAME);
    await Promise.all(shell.map(([url, response]) => cache.put(url, response)));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  // CacheStorage belongs to the whole origin. Never delete the website's or
  // the original game's caches while updating this /game/ installation.
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys
        .filter(key => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
        .map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  // A controlled game page can also request root website resources. Leave
  // those, external services and query-bearing/auth callback URLs to the browser.
  if (
    request.method !== 'GET' || url.origin !== SCOPE_URL.origin ||
    !url.pathname.startsWith(SCOPE_URL.pathname) || url.search
  ) return;

  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);
    try {
      const response = await fetch(request);
      // Only known public shell URLs may enter this cache. In particular, do
      // not cache redirected root pages, arbitrary paths or private responses.
      if (SHELL_URLS.has(url.href) && publicShellResponse(response, url.href)) {
        const copy = response.clone();
        event.waitUntil(cache.put(request, copy).catch(() => {}));
      }
      return response;
    } catch (_) {
      const cached = await cache.match(request);
      if (cached) return cached;
      if (request.mode === 'navigate') return (await cache.match(INDEX_URL)) || Response.error();
      return Response.error();
    }
  })());
});
