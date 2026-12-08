"""ET/EN/RU browser checks, including localized email drafts.

Run: python3 tests/i18n_smoke.py
Optionally set QRANDUR_TEST_ROOT to an isolated static release directory.
Requires Python Playwright and system Chromium. No email or external request is sent.
"""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shutil
import threading
import unittest
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright, expect


ROOT = Path(os.environ.get("QRANDUR_TEST_ROOT", Path(__file__).resolve().parents[1]))
RECIPIENT = "of.qrandur@gmail.com"
LANGUAGES = ("et", "en", "ru")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class I18nSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        executable = shutil.which("chromium") or shutil.which("google-chrome")
        if not executable:
            raise RuntimeError("Install system Chromium before running language checks")
        cls.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietHandler, directory=str(ROOT))
        )
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            executable_path=executable,
            headless=True,
            args=["--no-sandbox", "--enable-unsafe-swiftshader"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        # A fresh page context keeps local storage independent between tests.
        self.page = self.browser.new_page(
            viewport={"width": 1440, "height": 1000}, reduced_motion="reduce"
        )
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.add_init_script("""(() => {
          window.__mailDrafts = [];
          const originalClick = HTMLAnchorElement.prototype.click;
          HTMLAnchorElement.prototype.click = function (...args) {
            if (this.href.startsWith('mailto:')) {
              window.__mailDrafts.push(this.href);
              return;
            }
            return originalClick.apply(this, args);
          };
          Object.defineProperty(navigator, 'clipboard', { configurable: true, value: {
            writeText: async text => { window.__copiedDraft = text; }
          }});
        })();""")
        self.page.route("https://**/*", lambda route: route.abort())
        # Work on the usable email flow, regardless of optional payment settings.
        self.page.route(
            "**/checkout-config.js*",
            lambda route: route.fulfill(
                content_type="application/javascript",
                body="window.QRANDUR_CHECKOUT = {apiBaseUrl:'',allowedPaymentHosts:[]};",
            ),
        )

    def tearDown(self):
        self.page.close()

    def load(self):
        self.page.goto(self.origin, wait_until="domcontentloaded")
        expect(self.page.locator(".languageSwitcher").first).to_be_visible()
        expect(self.page.locator("#orderForm")).to_have_attribute("data-order-mode", "email")

    def switch(self, language):
        self.page.locator(f'.languageSwitcher [data-language="{language}"]').first.click()
        expect(self.page.locator("html")).to_have_attribute("lang", language)
        self.assertEqual(self.page.evaluate("window.QRANDUR_I18N.language"), language)
        for choice in LANGUAGES:
            for button in self.page.locator(
                f'.languageSwitcher [data-language="{choice}"]'
            ).all():
                expect(button).to_have_attribute("aria-pressed", str(choice == language).lower())

    def fill_order(self):
        values = {
            "#orderName": "Õie & Мария",
            "#orderEmail": "order+languages@example.com",
            "#orderPhone": "+37255555555",
            "#orderMessage": "Palun helistage / Please call / Пожалуйста, позвоните & ? # +",
        }
        for selector, value in values.items():
            self.page.locator(selector).fill(value)
        return values

    def check_amount(self, selector, euros):
        value = self.page.locator(selector).inner_text()
        amounts = re.findall(r"\d+(?:[,.]\d+)?", value)
        self.assertEqual(len(amounts), 1, f"Expected one monetary amount in {selector}")
        self.assertEqual(float(amounts[0].replace(",", ".")), euros)
        self.assertIn("€", value)

    def last_mail(self):
        drafts = self.page.evaluate("window.__mailDrafts")
        self.assertTrue(drafts, "Expected a deliberate user-triggered mail action")
        parsed = urlparse(drafts[-1])
        query = parse_qs(parsed.query, keep_blank_values=True)
        self.assertEqual(parsed.scheme, "mailto")
        self.assertEqual(parsed.path, RECIPIENT)
        self.assertEqual(set(query), {"subject", "body"})
        self.assertFalse(parsed.fragment)
        return query["subject"][0], query["body"][0]

    def test_default_estonian_and_accessible_language_selection(self):
        self.load()
        expect(self.page.locator("html")).to_have_attribute("lang", "et")
        for choice in LANGUAGES:
            button = self.page.locator(f'.languageSwitcher [data-language="{choice}"]').first
            expect(button).to_be_visible()
            self.assertEqual(button.evaluate("element => element.tagName"), "BUTTON")
            expect(button).to_have_attribute("aria-pressed", str(choice == "et").lower())
        expect(self.page.locator("#heroTitle")).to_contain_text("Linn on")
        expect(self.page.locator("#checkoutSubmit")).to_have_text("Koosta tellimus e-postiga")
        self.assertEqual(self.errors, [])

    def test_english_and_russian_translate_representative_whole_page_content(self):
        self.load()
        for language, words in (
            ("en", {"city": r"city", "header": r"Play|Find your pack", "faq": r"app", "name": r"Name", "cards": r"10 cards"}),
            ("ru", {"city": r"город", "header": r"Играть|Найди свой набор", "faq": r"приложен", "name": r"Имя", "cards": r"10 карт"}),
        ):
            with self.subTest(language=language):
                self.switch(language)
                expect(self.page.locator("#heroTitle")).to_contain_text(re.compile(words["city"], re.I))
                # The isolated live release retains its existing order CTA;
                # development also contains the separately prepared game CTA.
                expect(self.page.locator(".navBtn")).to_contain_text(re.compile(words["header"], re.I))
                expect(self.page.locator(".faqQ").first).to_contain_text(re.compile(words["faq"], re.I))
                expect(self.page.locator('label[for="orderName"]')).to_have_text(re.compile(words["name"], re.I))
                expect(self.page.locator("#bigDesc")).to_contain_text(re.compile(words["cards"], re.I))
                self.assertNotIn("e-postiga", self.page.locator("#checkoutSubmit").inner_text())
                self.assertNotIn("Kiri tuleb", self.page.locator("#formNote").inner_text())
        self.assertEqual(self.errors, [])

    def test_selected_language_is_persisted_after_reload(self):
        self.load()
        self.switch("ru")
        self.assertEqual(self.page.evaluate("localStorage.getItem('qrandur-language')"), "ru")
        self.page.reload(wait_until="domcontentloaded")
        expect(self.page.locator("html")).to_have_attribute("lang", "ru")
        expect(self.page.locator("#heroTitle")).to_contain_text(re.compile("город", re.I))
        expect(self.page.locator('.languageSwitcher [data-language="ru"]').first).to_have_attribute("aria-pressed", "true")
        self.assertEqual(self.errors, [])

    def test_switching_back_restores_estonian_and_preserves_original_nodes(self):
        self.load()
        snapshot = self.page.evaluate("""() => {
          window.__originalHeroTitle = document.getElementById('heroTitle');
          window.__originalNameInput = document.getElementById('orderName');
          return {
            hero: document.getElementById('heroTitle').innerHTML,
            faq: document.querySelector('.faqQ').innerHTML,
            placeholder: document.getElementById('orderName').placeholder,
            alt: document.getElementById('heroImg').alt,
            button: document.getElementById('checkoutSubmit').textContent.trim()
          };
        }""")
        self.switch("en")
        self.switch("ru")
        self.switch("et")
        restored = self.page.evaluate("""() => ({
          hero: document.getElementById('heroTitle').innerHTML,
          faq: document.querySelector('.faqQ').innerHTML,
          placeholder: document.getElementById('orderName').placeholder,
          alt: document.getElementById('heroImg').alt,
          button: document.getElementById('checkoutSubmit').textContent.trim()
        })""")
        self.assertEqual(restored, snapshot)
        self.assertTrue(self.page.evaluate("window.__originalHeroTitle === document.getElementById('heroTitle')"))
        self.assertTrue(self.page.evaluate("window.__originalNameInput === document.getElementById('orderName')"))
        self.assertEqual(self.errors, [])

    def test_dynamic_quantity_card_alt_and_menu_labels_follow_language(self):
        self.load()
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.switch("en")
        self.page.locator("#qtySelect").select_option("25")
        expect(self.page.locator("#bigDesc")).to_contain_text("25 cards")
        expect(self.page.locator("#orderQty")).to_have_text("25 cards")
        self.check_amount("#bigPrice", 55)
        self.check_amount("#orderPrice", 55)
        self.page.locator('[data-side="back"]').click()
        expect(self.page.locator("#heroImg")).to_have_attribute("alt", re.compile("back", re.I))
        expect(self.page.locator('[data-side="back"]')).to_have_attribute("aria-pressed", "true")
        self.page.locator("#menuBtn").click()
        expect(self.page.locator("#menuBtn")).to_have_attribute("aria-label", re.compile("close", re.I))
        self.page.keyboard.press("Escape")
        expect(self.page.locator("#menuBtn")).to_have_attribute("aria-label", re.compile("open", re.I))
        self.switch("ru")
        expect(self.page.locator("#bigDesc")).to_contain_text("25 карт")
        expect(self.page.locator("#orderQty")).to_have_text("25 карточек")
        self.check_amount("#orderPrice", 55)
        expect(self.page.locator("#heroImg")).to_have_attribute("alt", re.compile("оборот|обратн", re.I))
        self.page.locator('.package[data-qty="1"]').click()
        expect(self.page.locator("#qtySelect")).to_have_value("1")
        expect(self.page.locator("#orderQty")).to_have_text("1 карточка")
        self.check_amount("#bigPrice", 3)
        self.check_amount("#orderPrice", 3)
        self.page.locator("#menuBtn").click()
        expect(self.page.locator("#menuBtn")).to_have_attribute("aria-label", re.compile("закрыть", re.I))
        self.page.keyboard.press("Escape")
        expect(self.page.locator("#menuBtn")).to_have_attribute("aria-label", re.compile("открыть", re.I))
        self.switch("et")
        expect(self.page.locator("#bigDesc")).to_contain_text("1 kaart")
        expect(self.page.locator("#heroImg")).to_have_attribute("alt", "QRänduri kaardi tagakülg")
        self.assertEqual(self.errors, [])

    def test_typing_is_preserved_and_localized_email_has_fixed_recipient(self):
        self.load()
        values = self.fill_order()
        self.page.locator("#qtySelect").select_option("25")
        for language in ("en", "ru"):
            with self.subTest(language=language):
                self.switch(language)
                for selector, value in values.items():
                    expect(self.page.locator(selector)).to_have_value(value)
                self.page.locator("#checkoutSubmit").click()
                subject, body = self.last_mail()
                self.assertNotIn("kaartide tellimus", subject)
                self.assertNotIn("Kogus:", body)
                self.assertRegex(body, re.compile(r"25\s+(?:cards|карт)", re.I))
                self.assertIn("55", body)
                self.assertIn("€", body)
                for value in values.values():
                    self.assertIn(value, body)
                if language == "en":
                    self.assertRegex(subject, re.compile("order", re.I))
                    self.assertRegex(body, re.compile(r"Quantity:\s*25 cards", re.I))
                    self.assertIn("Name:", body)
                else:
                    self.assertRegex(subject, re.compile("заказ", re.I))
                    self.assertRegex(body, re.compile(r"Количество:\s*25 карт", re.I))
                    self.assertIn("Имя:", body)
        self.assertEqual(self.errors, [])

    def test_existing_draft_regenerates_without_reopening_mail(self):
        self.load()
        self.fill_order()
        self.page.locator("#checkoutSubmit").click()
        expect(self.page.locator("#emailOrderDraft")).to_be_visible()
        self.assertEqual(len(self.page.evaluate("window.__mailDrafts")), 1)
        expect(self.page.locator("#emailOrderText")).to_have_value(re.compile("Teema: QRänduri kaartide tellimus"))
        self.switch("en")
        expect(self.page.locator("#emailOrderDraft")).to_be_visible()
        expect(self.page.locator("#emailOrderText")).to_have_value(re.compile("Subject:", re.I))
        self.assertEqual(len(self.page.evaluate("window.__mailDrafts")), 1)
        draft = self.page.locator("#emailOrderText").input_value()
        self.assertNotIn("Kogus:", draft)
        self.switch("ru")
        expect(self.page.locator("#emailOrderText")).to_have_value(re.compile("Тема:", re.I))
        self.assertEqual(len(self.page.evaluate("window.__mailDrafts")), 1)
        self.page.locator("#emailOrderCopy").click()
        expect(self.page.locator("#emailOrderText")).to_have_value(self.page.evaluate("window.__copiedDraft"))
        self.assertEqual(len(self.page.evaluate("window.__mailDrafts")), 1)
        self.assertEqual(self.errors, [])

    def test_language_change_alone_never_creates_or_opens_an_email_draft(self):
        self.load()
        self.fill_order()
        for language in ("en", "ru", "et"):
            self.switch(language)
            expect(self.page.locator("#emailOrderDraft")).to_be_hidden()
            self.assertEqual(self.page.evaluate("window.__mailDrafts"), [])
        self.assertEqual(self.errors, [])

    def test_switcher_and_page_fit_mobile_and_desktop_widths(self):
        self.load()
        for width in (360, 390, 1024, 1440):
            self.page.set_viewport_size({"width": width, "height": 900})
            for language in ("en", "ru", "et"):
                with self.subTest(width=width, language=language):
                    self.switch(language)
                    for button in self.page.locator(".languageSwitcher [data-language]").all():
                        expect(button).to_be_visible()
                        box = button.bounding_box()
                        self.assertGreaterEqual(box["x"], 0)
                        self.assertLessEqual(box["x"] + box["width"], width + 1)
                    self.assertFalse(self.page.evaluate(
                        "document.documentElement.scrollWidth > window.innerWidth"
                    ), "Localized content causes horizontal overflow")
        self.assertEqual(self.errors, [])

    def test_blocked_local_storage_still_defaults_to_estonian_and_can_switch(self):
        self.page.add_init_script("""Object.defineProperty(window, 'localStorage', {
          configurable: true, get() { throw new DOMException('Storage blocked', 'SecurityError'); }
        });""")
        self.load()
        expect(self.page.locator("html")).to_have_attribute("lang", "et")
        self.switch("en")
        expect(self.page.locator("#heroTitle")).to_contain_text(re.compile("city", re.I))
        self.switch("ru")
        expect(self.page.locator("#heroTitle")).to_contain_text(re.compile("город", re.I))
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
