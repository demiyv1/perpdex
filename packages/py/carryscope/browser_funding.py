"""Observe public Swap page text. Displayed upcoming rates are never applied events."""

from __future__ import annotations

import base64
import hashlib
import importlib
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from .config import Settings
from .long_hold import VariationalFundingEnvelope, VariationalSwapFundingProvider
from .providers import ProviderUnavailable

PARSER_VERSION = "variational-visible-funding-v1"
RATE_BUTTON = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)%\s*\/\s*([+-]?\d+(?:\.\d+)?)%"
    r"\s*\/\s*(\d{1,3}:\d{2}:\d{2})\s*$"
)


class BrowserFundingUnavailable(ProviderUnavailable):
    def __init__(self, reason: str, evidence: dict[str, Any]) -> None:
        super().__init__(reason)
        self.evidence = evidence


def parse_visible_funding(
    ticker: str,
    button_text: str,
    direction_text: str,
    observed_at: datetime,
) -> dict[str, Any]:
    match = RATE_BUTTON.fullmatch(button_text)
    long_matches = re.findall(r"Longs\s+(Pay|Receive)\s+(\d+(?:\.\d+)?)%\s+APR", direction_text)
    short_matches = re.findall(r"Shorts\s+(Pay|Receive)\s+(\d+(?:\.\d+)?)%\s+APR", direction_text)
    if not match or len(long_matches) != 1 or len(short_matches) != 1:
        raise ProviderUnavailable("BROWSER_FUNDING_SCHEMA_CHANGED")
    if not re.search(r"Funding Interval:\s*Daily\*?", direction_text):
        raise ProviderUnavailable("BROWSER_FUNDING_INTERVAL_UNVERIFIED")
    rates = [Decimal(match[1]), Decimal(match[2])]
    if any(not rate.is_finite() or rate < 0 for rate in rates):
        raise ProviderUnavailable("BROWSER_FUNDING_SIGN_AMBIGUOUS")
    hours, minutes, seconds = (int(v) for v in match[3].split(":"))
    if minutes >= 60 or seconds >= 60:
        raise ProviderUnavailable("BROWSER_FUNDING_COUNTDOWN_INVALID")
    # Rates and APR are independently displayed rounded observations; do not derive one from the other.
    return {
        "source_type": "BROWSER_DISPLAY",
        "parser_version": PARSER_VERSION,
        "source_url": f"https://omni.variational.io/swap/{ticker}",
        "ticker": ticker,
        "observed_at": observed_at.astimezone(UTC).isoformat(),
        "rate_status": "DISPLAYED_UPCOMING",
        "settlement_verified": False,
        "long_rate_percent": str(rates[0]),
        "short_rate_percent": str(rates[1]),
        "long_direction": long_matches[0][0].upper(),
        "short_direction": short_matches[0][0].upper(),
        "long_cost_rate": str(rates[0] / 100 * (1 if long_matches[0][0] == "Pay" else -1)),
        "short_cost_rate": str(rates[1] / 100 * (1 if short_matches[0][0] == "Pay" else -1)),
        "long_apr_percent": long_matches[0][1],
        "short_apr_percent": short_matches[0][1],
        "interval_label": "Daily",
        "countdown_display": match[3],
        "apply_time": None,
        "close_price": None,
        "na_reason": "WAITING_VARIATIONAL_APPLIED_EVENT",
        "button_text": button_text,
        "direction_text": direction_text,
        "text_hash": hashlib.sha256((button_text + "\n" + direction_text).encode()).hexdigest(),
    }


class VariationalBrowserFundingProvider(VariationalSwapFundingProvider):
    """Fresh, unauthenticated browser. Read visible widgets only; stop on challenges."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)

    def get(self, ticker: str) -> VariationalFundingEnvelope:
        if not re.fullmatch(r"[A-Z0-9-]{1,32}", ticker):
            raise ProviderUnavailable("INVALID_SWAP_TICKER")
        try:
            sync_playwright = importlib.import_module("playwright.sync_api").sync_playwright
        except ImportError as error:
            raise ProviderUnavailable("BROWSER_RUNTIME_UNAVAILABLE") from error
        with sync_playwright() as runtime:
            try:
                browser = runtime.chromium.launch(headless=True, chromium_sandbox=True)
            except Exception as error:
                raise ProviderUnavailable("BROWSER_SANDBOX_OR_LAUNCH_UNAVAILABLE") from error
            try:
                context = browser.new_context(locale="en-US", timezone_id="America/New_York")
                page = context.new_page()
                page.set_default_timeout(20000)
                response = page.goto(
                    f"https://omni.variational.io/swap/{ticker}", wait_until="domcontentloaded"
                )
                if response and response.status in (403, 429):
                    raise ProviderUnavailable("BROWSER_ACCESS_CHALLENGE")
                if page.url != f"https://omni.variational.io/swap/{ticker}":
                    raise ProviderUnavailable("BROWSER_MARKET_REDIRECT")
                # Locate the observed visible rate button; never read API responses or hidden state.
                button = page.get_by_role("button", name=RATE_BUTTON)
                button.wait_for(state="visible")
                page.get_by_text("Funding (L) / Funding (S) / Countdown", exact=True).wait_for()
                button.click()
                long_label = page.get_by_text(re.compile(r"^Longs (Pay|Receive) [\d.]+% APR$"))
                short_label = page.get_by_text(re.compile(r"^Shorts (Pay|Receive) [\d.]+% APR$"))
                interval = page.get_by_text(re.compile(r"^Funding Interval:\s*Daily"))
                long_label.wait_for(state="visible")
                short_label.wait_for(state="visible")
                interval.wait_for(state="visible")
                direction_text = "\n".join(
                    [
                        long_label.inner_text(),
                        short_label.inner_text(),
                        interval.inner_text(),
                    ]
                )
                observation = parse_visible_funding(
                    ticker, button.inner_text(), direction_text, datetime.now(UTC)
                )
                screenshot = page.screenshot(full_page=False)
                observation["screenshot_sha256"] = hashlib.sha256(screenshot).hexdigest()
                observation["screenshot_png_base64"] = base64.b64encode(screenshot).decode()
                return VariationalFundingEnvelope.model_validate(
                    {"browser_observation": observation}
                )
            except ProviderUnavailable:
                raise
            except Exception as error:
                evidence: dict[str, Any] = {"observed_at": datetime.now(UTC).isoformat()}
                try:
                    evidence["visible_text"] = page.locator("body").inner_text(timeout=3000)[:8000]
                    screenshot = page.screenshot(timeout=3000)
                    evidence["screenshot_sha256"] = hashlib.sha256(screenshot).hexdigest()
                    evidence["screenshot_png_base64"] = base64.b64encode(screenshot).decode()
                except Exception:
                    pass
                challenged = bool(
                    re.search(
                        r"Are you a human\?|complete the Captcha|verify you.re human",
                        str(evidence.get("visible_text", "")),
                        re.IGNORECASE,
                    )
                )
                raise BrowserFundingUnavailable(
                    "BROWSER_ACCESS_CHALLENGE"
                    if challenged
                    else "BROWSER_PAGE_UNAVAILABLE_OR_SCHEMA_CHANGED",
                    evidence,
                ) from error
            finally:
                browser.close()
