import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "refresh_session_cookie",
    Path(__file__).parent.parent / "scripts" / "refresh_session_cookie.py",
)
assert _spec and _spec.loader
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


def _c(name: str, domain: str = ".uw.co.uk") -> dict[str, str]:
    return {"name": name, "value": f"{name}-v", "domain": domain}


def test_builds_header_from_wanted_cookies() -> None:
    cookies = [_c("other"), _c("_csrf"), _c("uw-user-session"), _c("uw-access-token")]
    assert script.build_cookie_header(cookies) == (
        "uw-user-session=uw-user-session-v; uw-access-token=uw-access-token-v; _csrf=_csrf-v"
    )


def test_ignores_foreign_domain() -> None:
    with pytest.raises(ValueError, match="_csrf"):
        script.build_cookie_header([_c("_csrf", "evil.example"), _c("uw-user-session")])


def test_requires_session_cookie() -> None:
    with pytest.raises(ValueError, match="session"):
        script.build_cookie_header([_c("_csrf")])
