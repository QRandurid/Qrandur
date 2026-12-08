import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { createContext, runInContext } from 'node:vm';

const source = await readFile(new URL('../game/service-worker.js', import.meta.url), 'utf8');
const CACHE = 'qrandur-game-release-v1';

function fixture(scope = 'https://qrandur.eu/game/') {
  const handlers = new Map();
  const stores = new Map();
  const deleted = [];
  const network = [];
  const fetchOptions = [];
  let fetchResponse = async request => new Response(`shell:${request.url}`);
  let skipped = 0;
  let claimed = 0;
  const absolute = request => new URL(typeof request === 'string' ? request : request.url, scope).href;
  const caches = {
    async open(name) {
      if (!stores.has(name)) stores.set(name, new Map());
      const entries = stores.get(name);
      return {
        async addAll(urls) {
          for (const url of urls) entries.set(absolute(url), new Response(`shell:${absolute(url)}`));
        },
        async put(request, response) { entries.set(absolute(request), response.clone()); },
        async match(request) { return entries.get(absolute(request))?.clone(); }
      };
    },
    async keys() { return [...stores.keys()]; },
    async delete(name) { deleted.push(name); return stores.delete(name); },
    async match() { throw new Error('Origin-wide cache lookup must not be used'); }
  };
  const self = {
    registration: { scope },
    location: new URL('service-worker.js', scope),
    addEventListener(name, handler) { handlers.set(name, handler); },
    skipWaiting() { skipped++; },
    clients: { claim() { claimed++; } }
  };
  runInContext(source, createContext({
    self, caches, URL, Response,
    fetch: async (request, options) => {
      const url = absolute(request);
      network.push(url);
      fetchOptions.push(options);
      return fetchResponse(typeof request === 'string' ? { url } : request);
    }
  }));

  async function lifecycle(name) {
    const pending = [];
    handlers.get(name)({ waitUntil(promise) { pending.push(Promise.resolve(promise)); } });
    await Promise.all(pending);
  }

  async function request(url, { method = 'GET', mode = 'cors' } = {}) {
    const pending = [];
    let response;
    handlers.get('fetch')({
      request: { url: absolute(url), method, mode },
      waitUntil(promise) { pending.push(Promise.resolve(promise)); },
      respondWith(promise) { response = Promise.resolve(promise); }
    });
    if (!response) return { intercepted: false };
    const result = await response;
    await Promise.all(pending);
    return { intercepted: true, response: result };
  }

  return {
    stores, deleted, network, fetchOptions, caches, lifecycle, request,
    get skipped() { return skipped; },
    get claimed() { return claimed; },
    respondWith(callback) { fetchResponse = callback; },
    offline() { fetchResponse = async () => { throw new TypeError('Offline'); }; }
  };
}

test('install precaches only absolute game shell URLs, including integration CSS', async () => {
  const f = fixture();
  await f.lifecycle('install');
  const keys = [...f.stores.get(CACHE).keys()];
  assert.equal(keys.length, 55);
  assert(keys.every(url => url.startsWith('https://qrandur.eu/game/')));
  assert(keys.includes('https://qrandur.eu/game/site-integration.css'));
  assert(keys.includes('https://qrandur.eu/game/index.html'));
  assert(keys.includes('https://qrandur.eu/game/art/f24.svg'));
  assert(f.fetchOptions.every(options => options.redirect === 'error' && options.cache === 'reload'));
  assert.equal(f.skipped, 1);
});

test('install refuses redirected, private or missing shell responses before writing any cache', async () => {
  const redirected = new Response('ROOT WEBSITE');
  Object.defineProperty(redirected, 'redirected', { value: true });
  for (const invalid of [
    redirected,
    new Response('missing', { status: 404 }),
    new Response('private', { headers: { 'Cache-Control': 'private' } })
  ]) {
    const f = fixture();
    f.respondWith(async request => request.url.endsWith('/game/index.html')
      ? invalid : new Response('public shell'));
    await assert.rejects(f.lifecycle('install'), /Invalid game shell response/);
    assert.equal(f.stores.size, 0);
    assert.equal(f.skipped, 0);
  }
});

test('activation removes only older caches in this game namespace', async () => {
  const f = fixture();
  const preserved = ['website-v1', 'qrandurid-release-v24', 'qrandurid-demo-social-v1', CACHE];
  for (const name of [...preserved, 'qrandur-game-release-v0']) await f.caches.open(name);
  const root = await f.caches.open('website-v1');
  await root.put('https://qrandur.eu/', new Response('ROOT WEBSITE'));
  await f.lifecycle('activate');
  assert.deepEqual(f.deleted, ['qrandur-game-release-v0']);
  assert.deepEqual([...f.stores.keys()], preserved);
  assert.equal(await (await root.match('https://qrandur.eu/')).text(), 'ROOT WEBSITE');
  assert.equal(f.claimed, 1);
});

test('root resources, sibling paths, other origins and non-GET requests are not intercepted', async () => {
  const f = fixture();
  for (const url of [
    'https://qrandur.eu/', 'https://qrandur.eu/index.html', 'https://qrandur.eu/styles.css',
    'https://qrandur.eu/game', 'https://qrandur.eu/gameover/styles.css',
    'https://other.example/game/index.html'
  ]) assert.equal((await f.request(url, { mode: 'navigate' })).intercepted, false, url);
  assert.equal((await f.request('https://qrandur.eu/game/index.html', { method: 'POST' })).intercepted, false);
  assert.equal(f.network.length, 0);
  assert.equal(f.stores.size, 0);
});

test('query-bearing URLs and auth callback requests are left to the browser, even offline', async () => {
  const f = fixture();
  await f.lifecycle('install');
  f.network.length = 0;
  f.offline();
  for (const path of ['?code=private-auth-code', 'index.html?token=private', 'styles.css?v=1']) {
    assert.equal((await f.request(`https://qrandur.eu/game/${path}`, { mode: 'navigate' })).intercepted, false);
  }
  assert.equal(f.network.length, 0);
  assert([...f.stores.get(CACHE).keys()].every(url => !url.includes('?')));
});

test('successful public shell requests refresh their own named cache', async () => {
  const f = fixture();
  const url = 'https://qrandur.eu/game/styles.css';
  f.respondWith(async () => new Response('NEW GAME CSS'));
  const result = await f.request(url);
  assert.equal(result.intercepted, true);
  assert.equal(await result.response.text(), 'NEW GAME CSS');
  assert.equal(await f.stores.get(CACHE).get(url).clone().text(), 'NEW GAME CSS');
  assert.deepEqual(f.network, [url]);
});

test('unlisted scoped responses, redirects, failures and private responses are not cached', async () => {
  const f = fixture();
  for (const path of ['private-profile', 'unknown.css']) {
    assert.equal((await f.request(`https://qrandur.eu/game/${path}`)).response.status, 200);
  }
  for (const response of [
    new Response('not found', { status: 404 }),
    new Response('private data', { headers: { 'Cache-Control': 'private, max-age=60' } }),
    new Response('do not store', { headers: { 'Cache-Control': 'no-store' } })
  ]) {
    f.respondWith(async () => response);
    await f.request('https://qrandur.eu/game/index.html');
  }
  const redirected = new Response('root website after redirect');
  Object.defineProperty(redirected, 'redirected', { value: true });
  f.respondWith(async () => redirected);
  await f.request('https://qrandur.eu/game/index.html');
  assert.equal(f.stores.get(CACHE).size, 0);
});

test('offline shell assets come from the game cache and scoped navigation falls back to game index', async () => {
  const f = fixture();
  await f.lifecycle('install');
  f.offline();
  const css = await f.request('https://qrandur.eu/game/styles.css');
  assert.equal(await css.response.text(), 'shell:https://qrandur.eu/game/styles.css');
  const navigation = await f.request('https://qrandur.eu/game/unknown-route', { mode: 'navigate' });
  assert.equal(await navigation.response.text(), 'shell:https://qrandur.eu/game/index.html');
  const missingAsset = await f.request('https://qrandur.eu/game/not-installed.png');
  assert.equal(missingAsset.response.type, 'error');
  assert.equal((await f.request('https://qrandur.eu/', { mode: 'navigate' })).intercepted, false);
});

test('offline fallback never reads a matching entry from another cache', async () => {
  const f = fixture();
  const unrelated = await f.caches.open('website-v1');
  await unrelated.put('https://qrandur.eu/game/index.html', new Response('UNRELATED HTML'));
  f.offline();
  const navigation = await f.request('https://qrandur.eu/game/unknown-route', { mode: 'navigate' });
  assert.equal(navigation.response.type, 'error');
  assert.equal(await (await unrelated.match('https://qrandur.eu/game/index.html')).text(), 'UNRELATED HTML');
});

test('shell and fallback resolution follow the registration directory without hardcoded root paths', async () => {
  const scope = 'https://qrandur.eu/nested/play/';
  const f = fixture(scope);
  await f.lifecycle('install');
  assert([...f.stores.get(CACHE).keys()].every(url => url.startsWith(scope)));
  f.offline();
  const navigation = await f.request(scope + 'unknown', { mode: 'navigate' });
  assert.equal(await navigation.response.text(), 'shell:' + scope + 'index.html');
  assert.equal((await f.request('https://qrandur.eu/game/index.html')).intercepted, false);
});
