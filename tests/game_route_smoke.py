"""Browser checks for the real game hosted below /game/.

Run: python3 tests/game_route_smoke.py
Set QRANDUR_TEST_ROOT to check a separate static release directory.
Requires Python Playwright and system Chromium. External HTTPS is blocked;
authentication, database writes and QR redemption are never performed.
"""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shutil
import threading
import unittest
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright, expect


ROOT = Path(os.environ.get("QRANDUR_TEST_ROOT", Path(__file__).resolve().parents[1]))
GAME_TITLE = "QRändurid — linn on mängulaud"
CANONICAL = "https://qrandur.eu"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def end_headers(self):
        # Public game files are eligible for the real worker's installation.
        # The landing page and unknown paths must not enter an HTTP cache.
        path = urlparse(self.path).path
        file = Path(self.translate_path(path))
        cacheable = path.startswith("/game/") and (file.is_file() or path == "/game/")
        self.send_header("Cache-Control", "no-cache, max-age=0, must-revalidate" if cacheable else "no-store")
        super().end_headers()


class GameRouteSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        executable = shutil.which("chromium") or shutil.which("google-chrome")
        if not executable:
            raise RuntimeError("Install system Chromium before running game-route checks")
        cls.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietHandler, directory=str(ROOT))
        )
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            executable_path=executable, headless=True,
            args=["--no-sandbox", "--enable-unsafe-swiftshader"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.context = None
        self.errors = []
        self.local_failures = []
        self.rpc_requests = []
        self.make_context()

    def make_context(self, service_workers="block"):
        if self.context:
            self.context.close()
        self.context = self.browser.new_context(
            viewport={"width": 390, "height": 844},
            reduced_motion="reduce", service_workers=service_workers,
            geolocation={"latitude": 0, "longitude": 0, "accuracy": 10},
        )
        self.context.route("https://**/*", lambda route: route.abort())
        self.context.on("request", lambda request: self.rpc_requests.append(request.url)
                        if "/rest/v1/rpc/" in request.url else None)
        self.page = self.context.new_page()
        self.watch_page(self.page)

    def watch_page(self, page):
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.on("response", lambda response: self.local_failures.append(
            (urlparse(response.url).path, response.status))
            if response.url.startswith(self.origin) and response.status >= 400 else None)

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [], "JavaScript exceptions occurred")
        self.assertEqual(self.local_failures, [], "Local application assets failed")
        self.assertEqual(self.rpc_requests, [], "Guest route checks must not query or change game data")

    def load_game(self, path="/game/"):
        self.page.goto(self.origin + path, wait_until="networkidle")
        expect(self.page).to_have_title(GAME_TITLE)
        self.page.wait_for_function("window.Accounts && !Accounts.initializing")
        expect(self.page.locator("#discoverGrid .discoverCard")).to_have_count(50)

    def progress(self):
        return self.page.evaluate("({xp:state.totalXp,scanned:[...state.scanned],claimed:[...state.claimed]})")

    def test_game_directory_redirect_preserves_query_and_fragment(self):
        self.load_game("/game?from=landing#route-check")
        expect(self.page).to_have_url(self.origin + "/game/?from=landing#route-check")
        self.assertEqual(self.page.evaluate("Object.keys(places).length"), 50)
        expect(self.page.locator("#questFound")).to_have_text("0 / 50")

    def test_real_guest_discovery_search_music_and_account_views(self):
        self.load_game()
        original = self.progress()
        self.assertEqual(original, {"xp": 0, "scanned": [], "claimed": []})
        self.page.locator("#placeSearch").fill("Rotermann")
        expect(self.page.locator("#discoverGrid .discoverCard")).to_have_count(1)
        expect(self.page.locator("#discoverGrid h3")).to_contain_text(re.compile("Rotermann", re.I))
        self.page.locator("#placeSearch").fill("no-such-Tallinn-place-xyz")
        expect(self.page.locator("#discoverGrid .emptyState")).to_be_visible()
        self.page.locator("#placeSearch").fill("")
        expect(self.page.locator("#discoverGrid .discoverCard")).to_have_count(50)

        self.page.locator(".nav button").nth(4).click()
        expect(self.page.locator("#musicSec")).to_be_visible()
        expect(self.page.locator("#musicGrid .musicCard")).to_have_count(45)
        self.page.locator("#musicSearch").fill("nublu")
        expect(self.page.locator("#musicGrid .musicCard")).to_have_count(2)
        for href in self.page.locator("#musicGrid .musicServices a").evaluate_all(
            "links => links.map(link => link.href)"
        ):
            self.assertIn(urlparse(href).hostname, ("open.spotify.com", "music.apple.com", "soundcloud.com"))

        self.page.locator(".nav button").nth(5).click()
        expect(self.page.locator("#profileSec")).to_be_visible()
        expect(self.page.locator("#profileAccountLabel")).to_have_text("KÜLALINE")
        expect(self.page.locator('#accountForm input[name="email"]')).to_be_visible()
        expect(self.page.locator('#accountForm input[name="password"]')).to_be_visible()
        expect(self.page.locator('#accountForm button[type="submit"]')).to_have_text("LOGI SISSE")
        self.page.get_by_role("button", name="Loo uus konto", exact=True).click()
        expect(self.page.locator('#accountForm button[type="submit"]')).to_have_text("LOO KONTO")
        self.page.locator(".nav button").nth(1).click()
        expect(self.page.locator("#leaderGateTitle")).to_be_visible()
        self.assertEqual(self.progress(), original)

    def test_fake_opt_in_location_does_not_award_visits_or_xp(self):
        self.load_game()
        original = self.progress()
        self.context.grant_permissions(["geolocation"])
        self.page.locator("#locateMeBtn").click()
        self.page.wait_for_function("myLocationMarker?.getLatLng().lat === 0")
        self.assertEqual(self.page.evaluate("myLocationMarker.getLatLng().lng"), 0)
        self.assertEqual(self.progress(), original)
        self.page.locator("#locateMeBtn").click()
        self.page.wait_for_function("myLocationWatch === null && myLocationMarker === null")
        self.assertEqual(self.progress(), original)

    def test_local_runtime_assets_manifest_and_public_account_config(self):
        self.load_game()
        manifest_url = self.page.locator('link[rel="manifest"]').evaluate("link => link.href")
        self.assertEqual(manifest_url, self.origin + "/game/manifest.json")
        response = self.context.request.get(manifest_url)
        self.assertEqual(response.status, 200)
        manifest = response.json()
        for field in ("start_url", "scope"):
            self.assertEqual(urljoin(manifest_url, manifest[field]), self.origin + "/game/")
        self.assertGreaterEqual(len(manifest["icons"]), 2)
        for icon in manifest["icons"]:
            icon_url = urljoin(manifest_url, icon["src"])
            self.assertTrue(icon_url.startswith(self.origin + "/game/icons/"))
            image = self.context.request.get(icon_url)
            self.assertEqual(image.status, 200)
            self.assertTrue(image.body().startswith(b"\x89PNG\r\n\x1a\n"))
        # Check copied runtime resources, including artwork not yet visible in the guest UI.
        resources = [path for path in (ROOT / "game").rglob("*") if path.is_file()]
        self.assertGreaterEqual(len(resources), 80)
        for resource in resources:
            path = "/" + resource.relative_to(ROOT).as_posix()
            asset = self.context.request.get(self.origin + path)
            self.assertEqual(asset.status, 200, f"Missing local game resource: {path}")
            self.assertTrue(asset.body(), f"Empty local game resource: {path}")
        public_config = self.page.evaluate("""() => {
          const config = window.QRANDURID_ACCOUNT_CONFIG || {};
          let type = 'invalid';
          if (typeof config.publishableKey === 'string') {
            if (config.publishableKey.startsWith('sb_publishable_')) type = 'publishable';
            else {
              try {
                const claims = JSON.parse(atob(config.publishableKey.split('.')[1].replace(/-/g,'+').replace(/_/g,'/')));
                if (claims.role === 'anon') type = 'anon';
              } catch {}
            }
          }
          return {https: new URL(config.supabaseUrl).protocol === 'https:', keyType:type};
        }""")
        # Return only key classification, never the configured key or account credentials.
        self.assertTrue(public_config["https"])
        self.assertIn(public_config["keyType"], ("publishable", "anon"))

    def test_old_and_canonical_qr_urls_are_parsed_without_redeeming(self):
        # Exercise the actual parser at its HTTPS canonical origin. Every asset is
        # fulfilled from the local checkout; workers and all other HTTPS are blocked.
        def local_asset(route):
            requested = urlparse(route.request.url).path
            path = (ROOT / requested.lstrip("/")).resolve()
            if requested.endswith("/"):
                path = path / "index.html"
            if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
                route.abort()
                return
            route.fulfill(path=path)

        self.context.route(CANONICAL + "/**", local_asset)
        self.page.goto(CANONICAL + "/game/", wait_until="networkidle")
        self.page.wait_for_function("window.Community && window.Accounts && !Accounts.initializing")
        before = self.progress()
        token = "d" * 64  # Non-redeemed parser fixture, not a real voucher.
        candidates = [
            f"https://qrandurid.github.io/qrandurid/#redeem={token}",
            f"{CANONICAL}/game/#redeem={token}",
            f"https://qrandur.eu.attacker.example/game/#redeem={token}",
            f"{CANONICAL}/wrong-path/#redeem={token}",
            f"http://qrandur.eu/game/#redeem={token}",
            f"{CANONICAL}/game/?redeem={token}",
        ]
        results = self.page.evaluate("urls => urls.map(url => Community.tokenFromUrl(url))", candidates)
        self.assertEqual(results, [token, token, None, None, None, None])
        self.assertIsNone(self.page.evaluate("Community.pending"))
        self.assertEqual(self.progress(), before)

    def test_landing_languages_and_both_game_entry_links_return_home(self):
        self.page.set_viewport_size({"width": 1440, "height": 1000})
        self.page.goto(self.origin, wait_until="networkidle")
        self.page.locator('[data-language="en"]').first.click()
        expect(self.page.locator("html")).to_have_attribute("lang", "en")
        expect(self.page.locator("#heroTitle")).to_contain_text(re.compile("city", re.I))
        links = self.page.locator("a.gameLink")
        self.assertGreaterEqual(links.count(), 3)
        for link in links.all():
            expect(link).to_have_attribute("href", "/game/")
        self.page.locator(".navBtn.gameLink").click()
        expect(self.page).to_have_url(self.origin + "/game/")
        expect(self.page).to_have_title(GAME_TITLE)
        expect(self.page.locator(".gameHomeLink")).to_have_attribute("href", "/")
        self.page.locator(".gameHomeLink").click()
        expect(self.page).to_have_url(self.origin + "/")
        expect(self.page.locator("html")).to_have_attribute("lang", "en")
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.locator('[data-language="ru"]').first.click()
        expect(self.page.locator("#heroTitle")).to_contain_text(re.compile("город", re.I))
        self.page.locator("#menuBtn").click()
        self.page.locator("#mobileMenu .gameLink").click()
        expect(self.page).to_have_url(self.origin + "/game/")
        expect(self.page).to_have_title(GAME_TITLE)

    def test_real_game_worker_is_scoped_and_offline_cannot_replace_landing(self):
        self.make_context(service_workers="allow")
        self.page.goto(self.origin, wait_until="networkidle")
        await_sentinel = """async () => {
          const cache = await caches.open('landing-sentinel');
          await cache.put('/sentinel-for-landing', new Response('keep landing data'));
        }"""
        self.page.evaluate(await_sentinel)
        self.load_game()
        self.page.wait_for_function("""async () => (await navigator.serviceWorker.getRegistrations())
          .some(registration => registration.active !== null)""")
        self.page.wait_for_function("navigator.serviceWorker.controller !== null")
        registrations = self.page.evaluate("""async () => (await navigator.serviceWorker.getRegistrations())
          .map(registration => ({scope:registration.scope,script:registration.active?.scriptURL}))""")
        self.assertEqual(registrations, [{
            "scope": self.origin + "/game/", "script": self.origin + "/game/service-worker.js",
        }])
        # A controlled game client may request the landing page, but the game
        # worker must not cache that root response or serve game fallback for it.
        root_html = self.page.evaluate("async () => await (await fetch('/', {cache:'no-store'})).text()")
        self.assertIn('id="heroTitle"', root_html)
        self.assertNotIn('id="questTitle"', root_html)
        landing = self.context.new_page()
        self.watch_page(landing)
        landing.goto(self.origin, wait_until="networkidle")
        self.assertIsNone(landing.evaluate("navigator.serviceWorker.controller"))
        cache_state = self.page.evaluate("""async () => {
          const result = {};
          for (const name of await caches.keys())
            result[name] = (await (await caches.open(name)).keys()).map(request => request.url);
          return result;
        }""")
        self.assertIn("landing-sentinel", cache_state)
        self.assertEqual(cache_state["landing-sentinel"], [self.origin + "/sentinel-for-landing"])
        game_caches = {name: urls for name, urls in cache_state.items() if name.startswith("qrandur-game-")}
        self.assertTrue(game_caches, "Expected the actual game app shell in CacheStorage")
        for urls in game_caches.values():
            self.assertGreater(len(urls), 30)
            self.assertTrue(all(url.startswith(self.origin + "/game/") for url in urls))

        self.context.set_offline(True)
        try:
            for page in (self.page, landing):
                result = page.evaluate("""async () => {
                  try { const response = await fetch('/', {cache:'no-store'});
                    return {failed:false,body:await response.text()}; }
                  catch { return {failed:true}; }
                }""")
                self.assertEqual(result, {"failed": True})
            self.page.goto(self.origin + "/game/offline-route-check", wait_until="domcontentloaded")
            expect(self.page).to_have_title(GAME_TITLE)
            expect(self.page.locator("#discoverGrid .discoverCard")).to_have_count(50)
        finally:
            self.context.set_offline(False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
