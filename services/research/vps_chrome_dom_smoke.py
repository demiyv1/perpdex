"""One-shot headed Chrome DOM feasibility test. No DB, wallet, login, or CAPTCHA handling."""

import json
import os
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

RATE = re.compile(r"[+-]?\d+(?:\.\d+)?%\s*/\s*[+-]?\d+(?:\.\d+)?%")


def main() -> None:
    executable = os.environ["CHROME_EXECUTABLE"]
    with sync_playwright() as runtime:
        context = runtime.chromium.launch_persistent_context(
            "/tmp/carryscope-chrome-profile",
            executable_path=executable,
            headless=False,
            chromium_sandbox=True,
            locale="en-US",
            timezone_id="America/New_York",
            viewport={"width": 1440, "height": 1000},
            args=["--disable-crash-reporter", "--disable-crashpad"],
        )
        try:
            page = context.pages[0]
            response = page.goto(
                "https://omni.variational.io/swap/US100S",
                wait_until="domcontentloaded",
                timeout=30_000,
            )
            page.wait_for_timeout(15_000)
            body = page.locator("body").inner_text(timeout=5_000)
            rate_matches = RATE.findall(body)
            challenged = bool(
                re.search(
                    r"Are you a human\?|complete the Captcha|verify you.re human",
                    body,
                    re.IGNORECASE,
                )
            )
            screenshot_path = Path("/tmp/vps-chrome-dom-smoke.png")
            page.screenshot(path=str(screenshot_path), full_page=False)
            print(
                json.dumps(
                    {
                        "http_status": response.status if response else None,
                        "final_url": page.url,
                        "browser_version": context.browser.version if context.browser else None,
                        "challenge_visible": challenged,
                        "rate_text_matches": rate_matches,
                        "mark_price_loaded": "Mark Price\n-" not in body,
                        "visible_text_excerpt": body[:1500],
                        "screenshot_saved": screenshot_path.exists(),
                    },
                    ensure_ascii=False,
                )
            )
            raise SystemExit(2 if challenged or not rate_matches else 0)
        finally:
            context.close()


if __name__ == "__main__":
    main()
