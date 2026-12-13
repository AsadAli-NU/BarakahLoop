"""Make the YouTube thumbnail (1280x720 PNG): two clean app screenshots on a branded background."""
import asyncio
import base64
import sys
from pathlib import Path

import httpx
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
HERE = Path(__file__).parent
BUILD, OUT = HERE / "build", HERE / "out"


def data_uri(path: Path, kind="png") -> str:
    return f"data:image/{kind};base64," + base64.b64encode(path.read_bytes()).decode()


async def main():
    httpx.post(BASE + "/reset", follow_redirects=True, timeout=60)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": 760, "height": 900}, device_scale_factor=2,
                                      timezone_id="Asia/Karachi")
        # 1. Donor: night with the progress bar
        await page.goto(BASE + "/")
        await page.get_by_text("I want to donate").click()
        await page.wait_for_load_state()
        await page.goto(BASE + "/donor/night/7")
        await page.locator(".bl-card").first.screenshot(path=str(BUILD / "thumb_night.png"))
        # 2. Receiver: a reservation with its pickup code
        await page.goto(BASE + "/")
        await page.get_by_text("I need food").click()
        await page.wait_for_load_state()
        await page.goto(BASE + "/receiver/post/1")
        await page.locator("#servings").select_option("5")
        await page.locator("#phone").fill("300 1234567")
        await page.get_by_role("button", name="Reserve and get my code").click()
        await page.wait_for_load_state()
        await page.locator(".bl-code").locator("xpath=ancestor::div[contains(@class,'bl-card')][1]").screenshot(
            path=str(BUILD / "thumb_code.png"))

        html = (HERE / "thumbnail.html").read_text(encoding="utf-8")
        html = (html.replace("LOGO", data_uri(HERE.parent / "static/img/logo.svg", "svg+xml"))
                    .replace("SHOT_NIGHT", data_uri(BUILD / "thumb_night.png"))
                    .replace("SHOT_CODE", data_uri(BUILD / "thumb_code.png")))
        thumb = await browser.new_page(viewport={"width": 1280, "height": 720})
        await thumb.set_content(html)
        await thumb.wait_for_timeout(500)
        await thumb.screenshot(path=str(OUT / "BarakahLoop_thumbnail.png"))
        await browser.close()
    httpx.post(BASE + "/reset", follow_redirects=True, timeout=60)  # leave clean demo data
    print("saved", OUT / "BarakahLoop_thumbnail.png")


asyncio.run(main())
