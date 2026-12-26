/* NARI PWA Service Worker v2.2
 * - 앱 셸(HTML/CSS/JS/manifest/icons/자체 호스팅 Pretendard woff2)만 캐시
 * - /playlist.json, /stream/*, /lyrics/*, /request(s) 는 항상 네트워크(no-store)
 * - 모든 경로는 상대(./) 기준 → /nari/<TOKEN>/ 아래 어디서든 동작
 */
const VERSION = 'nari-shell-v2.2.1';
const SHELL = [
  './',
  './index.html',
  './app.css',
  './app.js',
  './manifest.json',
  './icon-192.png',
  './icon-512.png',
  './icon-512-maskable.png',
  './fonts/PretendardVariable.woff2'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(VERSION)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function isDynamic(url) {
  const p = url.pathname;
  return p.endsWith('/playlist.json') ||
    p === '/playlist.json' ||
    p.includes('/stream/') ||
    p.includes('/lyrics/') ||
    p.endsWith('/request') ||
    p.endsWith('/requests');
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // 노래 목록·음원·가사·요청 API는 절대 캐시하지 않는다 (항상 네트워크 우선, no-store).
  if (isDynamic(url)) {
    event.respondWith(fetch(new Request(request, { cache: 'no-store' })));
    return;
  }

  // 앱 셸: 캐시 우선 + 뒤에서 조용히 새 버전으로 갱신 (stale-while-revalidate)
  event.respondWith((async () => {
    const cache = await caches.open(VERSION);
    const cached = await cache.match(request, { ignoreSearch: true });
    const network = fetch(request)
      .then((res) => {
        if (res && res.ok && res.type === 'basic') {
          cache.put(request, res.clone()).catch(() => {});
        }
        return res;
      })
      .catch(() => null);
    if (cached) {
      event.waitUntil(network.then(() => undefined));
      return cached;
    }
    const fresh = await network;
    if (fresh) return fresh;
    if (request.mode === 'navigate') {
      const fallback = await cache.match('./index.html');
      if (fallback) return fallback;
    }
    return new Response('NARI offline', { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
  })());
});
