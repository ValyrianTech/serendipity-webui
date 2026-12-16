"""Tests for the baseline HTTP security headers middleware in app.main."""

import asyncio

import pytest
from fastapi import Request
from fastapi.responses import Response

from app.main import SECURITY_HEADERS, security_headers

EXPECTED_HEADER_NAMES = [
    "X-Content-Type-Options",
    "Referrer-Policy",
    "X-Frame-Options",
    "Content-Security-Policy",
]

RESPONSE_PATHS = [
    "/",
    "/static/js/api.js",
    "/this-route-does-not-exist",
    "/api/tts-server",
]


@pytest.mark.parametrize("path", RESPONSE_PATHS)
def test_security_headers_present_on_all_responses(client, path):
    response = client.get(path)
    for name in EXPECTED_HEADER_NAMES:
        assert name in response.headers, f"missing {name} on {path}"


def test_security_header_values_are_correct(client):
    response = client.get("/")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Content-Security-Policy"] == SECURITY_HEADERS["Content-Security-Policy"]


def test_tts_server_json_response_status_200(client):
    response = client.get("/api/tts-server")
    assert response.status_code == 200


def test_csp_contains_required_directives(client):
    response = client.get("/")
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "base-uri 'self'" in csp


def test_middleware_preserves_existing_header():
    async def run():
        async def call_next(request):
            return Response("ok", headers={"X-Frame-Options": "SAMEORIGIN"})

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [],
        }
        request = Request(scope)
        return await security_headers(request, call_next)

    response = asyncio.run(run())
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["Content-Security-Policy"] == SECURITY_HEADERS["Content-Security-Policy"]
