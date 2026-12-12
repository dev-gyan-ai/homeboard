"""S1-006 AC11: only the hosted form (`/f/*`) may be framed by other sites.

`vercel.json` route sources are path-to-regexp patterns; the ones used here are plain regex
groups, so `^{source}$` with Python's `re` gives the same matches."""

import json
import re
from pathlib import Path
from typing import Any

VERCEL_JSON = Path(__file__).parents[4] / "vercel.json"
FORM_SOURCE = "/f/(.*)"
APP_CSP_ANCESTORS = "frame-ancestors 'none'"


def _entries() -> list[dict[str, Any]]:
    data = json.loads(VERCEL_JSON.read_text(encoding="utf-8"))
    entries: list[dict[str, Any]] = data.get("headers", [])
    return entries


def _matches(source: str, path: str) -> bool:
    return re.fullmatch(source, path) is not None


def _headers_for(path: str) -> dict[str, str]:
    """Effective headers: later matching entries override earlier ones (Vercel's rule)."""
    out: dict[str, str] = {}
    for entry in _entries():
        if _matches(entry["source"], path):
            for header in entry["headers"]:
                out[header["key"].lower()] = header["value"]
    return out


def _directives(csp: str) -> dict[str, str]:
    parts = (p.strip() for p in csp.split(";"))
    return {p.split(" ", 1)[0]: p for p in parts if p}


def test_form_entry_allows_framing_without_x_frame_options() -> None:
    entries = [e for e in _entries() if e["source"] == FORM_SOURCE]
    assert len(entries) == 1
    csp = _directives(_headers_for("/f/AbCdEfGhIjKlMnOpQrStUv")["content-security-policy"])
    assert csp["frame-ancestors"] == "frame-ancestors *"
    assert csp["default-src"] == "default-src 'self'"
    assert csp["script-src"] == "script-src 'self'"
    assert csp["object-src"] == "object-src 'none'"
    for entry in _entries():
        if _matches(entry["source"], "/f/x"):
            keys = {h["key"].lower() for h in entry["headers"]}
            assert "x-frame-options" not in keys, entry["source"]


def test_form_csp_otherwise_equals_the_app_csp() -> None:
    """Once the app policy entry exists (S0-011), the form CSP differs only in frame-ancestors,
    and the builder app itself is never frameable."""
    app_headers = _headers_for("/")
    if "content-security-policy" not in app_headers:
        return  # S0-011 has not added the app policy yet
    app_csp = _directives(app_headers["content-security-policy"])
    form_csp = _directives(_headers_for("/f/x")["content-security-policy"])
    assert app_csp.pop("frame-ancestors") == APP_CSP_ANCESTORS
    form_csp.pop("frame-ancestors")
    assert form_csp == app_csp
    assert app_headers.get("x-frame-options") == "DENY"
    for path in ("/projects/1", "/leads", "/api/v1/x"):
        assert "frame-ancestors *" not in _headers_for(path).get("content-security-policy", "")


def test_form_entry_matches_only_form_paths() -> None:
    assert _matches(FORM_SOURCE, "/f/abc")
    for path in ("/", "/leads", "/fx/abc", "/api/v1/public/lead-forms/abc", "/projects/f/1"):
        assert not _matches(FORM_SOURCE, path), path
