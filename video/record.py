"""Step 2: record every scene in a real browser, with clicks synced to the narration.

Usage:  python record.py [base_url]      (default http://localhost:8765)
Writes build/<scene>.webm and build/<scene>.offset (seconds of video before the narration starts).
"""
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
from playwright.async_api import async_playwright

from script import SCENES

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
HERE = Path(__file__).parent
BUILD = HERE / "build"
SIZE = {"width": 1280, "height": 720}
TAIL = 0.8  # seconds of picture after the narration ends

# A visible mouse pointer and click ripple (headless recordings have no cursor).
CURSOR_JS = """
(() => {
  if (window.__blCursor || location.protocol === 'file:') return; window.__blCursor = true;  // no pointer on title cards
  const add = () => {
    const c = document.createElement('div'); c.id = 'bl-cursor';
    c.style.cssText = 'position:fixed;z-index:99999;width:26px;height:26px;pointer-events:none;left:0;top:0;' +
      'transition:transform .55s cubic-bezier(.25,.8,.3,1);transform:translate(' + (sessionStorage.cx||640) + 'px,' + (sessionStorage.cy||400) + 'px)';
    c.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2l16 9-7 2-3 7z" fill="#111" stroke="#fff" stroke-width="1.6"/></svg>';
    document.body.appendChild(c);
  };
  if (document.body) add(); else document.addEventListener('DOMContentLoaded', add);
  window.blMove = (x, y) => { const c = document.getElementById('bl-cursor'); sessionStorage.cx = x; sessionStorage.cy = y;
    if (c) c.style.transform = 'translate(' + x + 'px,' + y + 'px)'; };
  window.blRipple = (x, y) => { const r = document.createElement('div');
    r.style.cssText = 'position:fixed;z-index:99998;left:' + (x-22) + 'px;top:' + (y-22) + 'px;width:44px;height:44px;border-radius:50%;' +
      'border:3px solid #c9962c;pointer-events:none;transition:all .5s;opacity:1';
    document.body.appendChild(r); requestAnimationFrame(() => { r.style.transform = 'scale(1.8)'; r.style.opacity = '0'; });
    setTimeout(() => r.remove(), 600); };
})();
"""


def words_of(scene_id):
    return json.loads((BUILD / f"{scene_id}.json").read_text())["words"]


class Scene:
    """Helpers for one recorded scene. Times are seconds from the start of the narration."""

    def __init__(self, page, scene_id):
        self.page, self.words, self.t0 = page, words_of(scene_id), None
        self.duration = self.words[-1]["end"] + TAIL

    def start(self):
        self.t0 = time.monotonic()

    def when(self, phrase, after=False):
        """Time at which the narrator starts (or finishes) saying `phrase`."""
        target = phrase.lower().split()
        texts = [w["text"].lower().strip(".,:!?'\"") for w in self.words]
        for i in range(len(texts) - len(target) + 1):
            if all(texts[i + k].startswith(target[k].strip(".,:!?'\"")) for k in range(len(target))):
                return self.words[i + len(target) - 1]["end"] if after else self.words[i]["start"]
        raise ValueError(f"phrase not found: {phrase}")

    async def at(self, t):
        delay = self.t0 + t - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)

    async def until(self, phrase, after=False, shift=0.0):
        await self.at(self.when(phrase, after) + shift)

    async def point(self, locator):
        await locator.scroll_into_view_if_needed()
        box = await locator.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        await self.page.evaluate(f"window.blMove && blMove({x - 4}, {y - 4})")
        await asyncio.sleep(0.6)
        return x, y

    async def click(self, locator):
        x, y = await self.point(locator)
        await self.page.evaluate(f"window.blRipple && blRipple({x}, {y})")
        await locator.click()
        await self.page.wait_for_load_state("domcontentloaded")

    async def type(self, locator, text):
        await self.click(locator)
        await locator.press_sequentially(text, delay=55)

    async def scroll(self, y):
        await self.page.evaluate(f"window.scrollTo({{top: {y}, behavior: 'smooth'}})")

    async def finish(self):
        await self.at(self.duration)


# ---------------------------------------------------------------- scenes
async def card(s: Scene, scene_id):
    w = s.when
    delays = {  # lambdas so only this card's phrases are looked up
        "intro": lambda: [0.2, 0.9, w("Fund"), w("Fund") + 1.2],
        "problem": lambda: [0.1, w("masjids cook"), w("Donors"), w("And after"), w("BarakahLoop solves")],
        "tech": lambda: [0.1, w("FastAPI"), w("eighty-five"), w("covering"), w("expired"), w("double")],
        "outro": lambda: [0.1, 0.5, w("Fund"), w("Try"), w("Try") + 0.8],
    }[scene_id]()
    await s.page.goto((HERE / "cards.html").as_uri() + "#" + scene_id + ";" + ";".join(f"{d:.2f}" for d in delays))
    s.start()
    await s.finish()


async def home(s: Scene):
    p = s.page
    await p.goto(BASE + "/")
    s.start()
    await s.until("You just pick")
    await s.point(p.get_by_text("I want to donate"))
    await s.until("someone who needs food")
    await s.point(p.get_by_text("I need food"))
    await s.until("or a masjid")
    await s.point(p.get_by_text("I run a masjid"))
    await s.until("light or dark")
    await s.click(p.locator("#themeToggle"))
    await s.until("on a phone")
    await s.click(p.locator("#themeToggle"))
    await s.scroll(420)
    await s.finish()


async def masjid_night(s: Scene):
    p = s.page
    await p.goto(BASE + "/")
    s.start()
    await s.click(p.get_by_text("I run a masjid"))
    await s.until("posts an iftar night", shift=-0.6)
    await s.click(p.get_by_role("link", name="+ New night"))
    await s.until("the date")
    await s.type(p.locator("#night_date"), "12152026")
    await s.until("the dish")
    await s.type(p.locator("#dish"), "Chicken Karahi")
    await s.until("the price")
    await s.point(p.locator("#price"))
    await s.until("suggests a target")
    await s.click(p.get_by_role("button", name="use it"))
    await s.until("Tonight", shift=-0.4)
    await s.click(p.locator(".bl-nav").get_by_role("link", name="Dashboard"))
    await s.finish()


async def donor(s: Scene):
    p = s.page
    await p.goto(BASE + "/")
    s.start()
    await s.click(p.get_by_text("I want to donate"))
    await s.click(p.get_by_role("heading", name="Masjid Al-Noor, Islamabad"))
    await s.click(p.locator("a.bl-card-link").filter(has_text="Night 12"))
    await s.until("a hundred and fifty")
    await s.point(p.locator(".bl-progress"))
    await s.until("I'll sponsor", shift=-0.3)
    await s.click(p.get_by_role("link", name="Sponsor plates"))
    await s.until("with a dedication")
    await s.type(p.locator("#dedication"), "For my mother")
    await s.until("held for two hours", shift=-0.5)
    await s.click(p.get_by_role("button", name="Hold these plates for 2 hours"))
    await s.until("including the IBAN")
    await s.point(p.get_by_text("IBAN", exact=True))
    await s.until("pays the masjid directly", shift=-0.2)
    await s.click(p.get_by_role("link", name="I have paid: upload receipt"))
    await s.until("uploads the receipt")
    await s.click(p.get_by_label("Use sample receipt (demo)"))
    await s.until("the transaction ID")
    await s.point(p.locator("#transaction_id"))
    await s.until("Each ID", shift=-0.2)
    await s.click(p.get_by_role("button", name="Send proof to the masjid"))
    await s.finish()


async def verify(s: Scene):
    p = s.page
    await p.goto(BASE + "/")
    s.start()
    await s.click(p.get_by_text("I run a masjid"))
    await s.click(p.locator(".bl-nav").get_by_role("link", name="Donations"))
    card_ = p.locator(".bl-card").filter(has_text="For my mother")
    await s.until("verifies the donation", shift=-0.4)
    await s.click(card_.get_by_role("button", name="Verify 10 plates"))
    await s.until("could also verify fewer")
    await s.point(p.get_by_role("button", name="Verify fewer").first)
    await s.until("reject with a reason")
    await s.point(p.get_by_role("button", name="Reject").first)
    await s.until("progress bar", shift=-0.4)
    await s.click(p.locator(".bl-nav").get_by_role("link", name="Dashboard"))
    await s.until("activity log", shift=-0.4)
    await s.click(p.locator(".bl-nav").get_by_role("link", name="Activity log"))
    await s.finish()


async def leftovers(s: Scene, state):
    p = s.page
    await p.goto(BASE + "/masjid/leftovers")
    s.start()
    await s.point(p.get_by_text("Chicken Biryani · 30 servings"))
    await s.until("Someone nearby", shift=-0.5)
    await p.goto(BASE + "/")
    await s.click(p.get_by_text("I need food"))
    await s.click(p.locator(".bl-card").filter(has_text="Chicken Biryani").get_by_role("link", name="Reserve"))
    await p.locator("#servings").select_option("5")
    await s.until("phone number")
    await s.type(p.locator("#phone"), "300 1234567")
    await s.until("one-time pickup code", shift=-0.8)
    await s.click(p.get_by_role("button", name="Reserve and get my code"))
    state["code"] = (await p.locator(".bl-code").inner_text()).strip()
    await s.until("People collect")
    await s.point(p.locator(".bl-code"))
    await s.finish()


async def collect(s: Scene, state):
    p = s.page
    await p.goto(BASE + "/")
    s.start()
    await s.click(p.get_by_text("I run a masjid"))
    await s.click(p.locator(".bl-nav").get_by_role("link", name="Leftovers"))
    await s.until("types the code", shift=-0.3)
    await s.type(p.get_by_label("Pickup code"), state["code"])
    await s.until("marks it collected", shift=-0.2)
    await s.click(p.get_by_role("button", name="Mark collected").first)
    await s.until("works only once", shift=-0.5)
    await s.type(p.get_by_label("Pickup code"), state["code"])
    await s.click(p.get_by_role("button", name="Mark collected").first)
    await s.finish()


async def international(s: Scene):
    p = s.page
    await p.goto(BASE + "/")
    s.start()
    await s.click(p.get_by_text("I want to donate"))
    await s.until("its own currency", shift=-0.6)
    await s.click(p.get_by_role("heading", name="Masjid As-Salam, London"))
    await s.point(p.get_by_text("≈ Rs").first)
    await s.until("Now I'll switch", shift=-0.2)
    await s.click(p.get_by_role("button", name="Country and currency"))
    await asyncio.sleep(0.5)
    await p.locator("#prefCurrency").select_option("GBP")
    await s.point(p.locator("#prefCurrency"))
    await s.until("British pounds", after=True)
    await s.click(p.locator(".dropdown-menu").get_by_role("button", name="Save"))
    await s.until("a plate in Islamabad", shift=-0.3)
    await p.goto(BASE + "/donor/night/7")
    await s.point(p.get_by_text("≈ £").first)
    await s.until("Near me", shift=-0.6)
    await p.goto(BASE + "/donor")
    await s.click(p.get_by_role("button", name="📍 Near me"))
    await s.until("Your location never")
    await s.point(p.locator("#nearStatus"))
    await s.finish()


# ---------------------------------------------------------------- runner
async def main():
    httpx.post(BASE + "/reset", follow_redirects=True, timeout=60)  # clean demo data
    state, storage = {}, None
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        for scene_id, kind, _ in SCENES:
            context = await browser.new_context(
                viewport=SIZE, record_video_dir=str(BUILD / "raw"), record_video_size=SIZE,
                storage_state=storage, timezone_id="Asia/Karachi", locale="en-US", color_scheme="light",
                geolocation={"latitude": 51.5072, "longitude": -0.1276}, permissions=["geolocation"])
            await context.add_init_script(CURSOR_JS)
            page = await context.new_page()
            video_start = time.monotonic()
            s = Scene(page, scene_id)
            if kind == "card":
                await card(s, scene_id)
            elif scene_id in ("leftovers", "collect"):
                await globals()[scene_id](s, state)
            else:
                await globals()[scene_id](s)
            offset = s.t0 - video_start
            storage = await context.storage_state()
            await context.close()
            raw = Path(await page.video.path())
            target = BUILD / f"{scene_id}.webm"
            target.unlink(missing_ok=True)
            raw.rename(target)
            (BUILD / f"{scene_id}.offset").write_text(f"{offset:.3f}")
            print(f"recorded {scene_id}: narration starts at {offset:.2f}s, length {s.duration:.1f}s")
        await browser.close()
    print("pickup code used:", state.get("code"))


asyncio.run(main())
