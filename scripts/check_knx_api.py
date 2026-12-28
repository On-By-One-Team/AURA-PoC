"""Diagnostic: where does the connection to the KNX API break? Never prints the token.
AURA_KNX_BASE_URL=https://... AURA_KNX_ACCESS_TOKEN=... uv run scripts/check_knx_api.py
Or, after `uv run aura-login`, with the AURA_OAUTH_* variables instead of the fixed token.
"""

import os
import sys

import httpx

from aura.backends.knx_api import build_token_provider
from aura.errors import AuraError

PATHS = ["/.well-known/knx", "/locations", "/functions", "/datapoints"]


def main() -> None:
    base_url = os.environ.get("AURA_KNX_BASE_URL", "").rstrip("/")
    if not base_url:
        sys.exit("Set AURA_KNX_BASE_URL")
    try:
        token = build_token_provider()()
    except AuraError as e:
        sys.exit(f"No token: {e}")
    for path in PATHS:
        try:
            response = httpx.get(
                base_url + path,
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
            print(
                f"{path:18} -> {response.status_code}  {response.headers.get('content-type', '')}"
            )
            print("   ", response.text[:300].replace("\n", " "))
        except httpx.HTTPError as e:
            print(f"{path:18} -> network error: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
