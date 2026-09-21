"""Manual one-market browser smoke; no database writes or credentials required."""
import json

from carryscope.browser_funding import BrowserFundingUnavailable, VariationalBrowserFundingProvider
from carryscope.config import Settings
from carryscope.providers import ProviderUnavailable

try:
    value = VariationalBrowserFundingProvider(Settings()).get("US100S")
    observation = value.model_dump()["browser_observation"]
    print(json.dumps({key: observation[key] for key in (
        "ticker", "rate_status", "observed_at", "long_rate_percent", "short_rate_percent",
        "long_direction", "short_direction", "screenshot_sha256",
    )}))
except BrowserFundingUnavailable as error:
    print(json.dumps({"status": "FAIL", "reason": str(error), "visible_text": error.evidence.get("visible_text")}))
    raise SystemExit(1) from None
except ProviderUnavailable as error:
    print(json.dumps({"status": "FAIL", "reason": str(error)}))
    raise SystemExit(1) from None
