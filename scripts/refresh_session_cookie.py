#!/usr/bin/env python3
"""Refresh a UW browser session cookie by logging in with a real browser.

UW's login is gated by Castle (browser fingerprinting), which uw_api's login()
cannot pass. This drives the real login page in Chromium via Playwright and
prints a Cookie: header string plus the user agent, for pasting into the uw-hass
config flow / reauth (CONF_SESSION_COOKIE / CONF_USER_AGENT).

Setup (once):
    uv pip install -e ".[browser]" && playwright install chromium

Usage:
    UW_EMAIL=you@example.com UW_PASSWORD=... python scripts/refresh_session_cookie.py
    python scripts/refresh_session_cookie.py --email you@example.com   # prompts for password
    python scripts/refresh_session_cookie.py --headed    # use if headless is blocked, or for MFA

Output (stdout only; never written to a file):
    Cookie: <name=value; ...>
    User-Agent: <ua>
Paste the value after "Cookie: " into "Session cookie" and the value after
"User-Agent: " into "User agent". Diagnostics go to stderr. Exit code is non-zero
if login does not complete or expected cookies are missing.

Whether Castle accepts headless Chromium is unverified; if login times out, retry
with --headed (complete any MFA/challenge in the window; the script waits for it).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from typing import Any

# Entry must be myaccount: hitting account.uw.co.uk/v2/login directly lands on /error.
LOGIN_URL = "https://myaccount.uw.co.uk/login"
COOKIE_DOMAIN_SUFFIX = "uw.co.uk"
CSRF_COOKIE = "_csrf"
SESSION_COOKIES = ("uw-user-session", "uw-access-token")
WANTED = (*SESSION_COOKIES, CSRF_COOKIE)


def build_cookie_header(cookies: list[dict[str, Any]]) -> str:
    """Return 'name=value; ...' for wanted uw.co.uk cookies.

    Raises ValueError if _csrf or every session cookie is missing.
    """
    found = {
        c["name"]: c["value"]
        for c in cookies
        if c["name"] in WANTED and c.get("domain", "").lstrip(".").endswith(COOKIE_DOMAIN_SUFFIX)
    }
    if CSRF_COOKIE not in found:
        raise ValueError(f"missing {CSRF_COOKIE} cookie")
    if not any(name in found for name in SESSION_COOKIES):
        raise ValueError("missing session cookie (one of: " + ", ".join(SESSION_COOKIES) + ")")
    return "; ".join(f"{name}={found[name]}" for name in WANTED if name in found)


def _log(msg: str) -> None:
    print(msg, file=sys.stderr)


def fetch_cookies(email: str, password: str, *, headed: bool, timeout_s: int) -> tuple[str, str]:
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit(
            "playwright not installed: uv pip install -e '.[browser]' "
            "&& playwright install chromium"
        ) from None

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=not headed)
        except PlaywrightError as exc:
            raise SystemExit(f"cannot launch Chromium (run playwright install): {exc}") from None
        try:
            context = browser.new_context()
            page = context.new_page()
            page.goto(LOGIN_URL)
            try:
                page.get_by_label("Email", exact=False).first.wait_for(timeout=15000)
            except PlaywrightTimeout:
                raise SystemExit(
                    f"login form did not appear (on {page.url.split('?')[0]})"
                    + ("; UW served its error page" if "/error" in page.url else "")
                ) from None
            page.get_by_label("Email", exact=False).first.fill(email)
            page.get_by_label("Password", exact=False).first.fill(password)
            page.get_by_role("button", name="Log in", exact=False).first.click()
            _log(
                "Submitted login. If an MFA/challenge screen appears, complete it"
                + ("" if headed else " (headless cannot: rerun with --headed)")
                + "."
            )
            deadline_ms = timeout_s * 1000
            try:
                page.wait_for_function(
                    "() => !location.pathname.includes('/login')", timeout=deadline_ms
                )
            except PlaywrightTimeout:
                raise SystemExit(
                    f"login did not complete within {timeout_s}s (still on {page.url}); "
                    "possible MFA/challenge or Castle block"
                    + ("" if headed else ", retry with --headed")
                ) from None
            page.wait_for_load_state("networkidle")
            cookies = context.cookies()
            user_agent = str(page.evaluate("navigator.userAgent"))
        except PlaywrightError as exc:
            raise SystemExit(f"browser login failed: {exc}") from None
        finally:
            browser.close()
    try:
        return build_cookie_header(cookies), user_agent
    except ValueError as exc:
        raise SystemExit(f"login finished but {exc}") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--email", default=os.environ.get("UW_EMAIL"), help="or env UW_EMAIL")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument("--timeout", type=int, default=120, help="seconds to wait for login")
    args = parser.parse_args(argv)

    # Password only via env or prompt: never a CLI arg (visible in process lists).
    email = args.email or input("UW email: ")
    password = os.environ.get("UW_PASSWORD") or getpass.getpass("UW password: ")
    if not email or not password:
        _log("email and password are required")
        return 2

    cookie, user_agent = fetch_cookies(email, password, headed=args.headed, timeout_s=args.timeout)
    print(f"Cookie: {cookie}")
    print(f"User-Agent: {user_agent}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
