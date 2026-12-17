"""Tests for the baseline HTTP security headers middleware in app.main."""

import asyncio

import pytest
from fastapi import Request
from fastapi.responses import Response
from fastapi.testclient import TestClient

from app.main import SECURITY_HEADERS, SecurityHeadersApp, SecurityHeadersMiddleware, app, security_headers

EXPECTED_HEADER_NAMES = [
    "X-Content-Type-Options",
    "Referrer-Policy",
    "X-Frame-Options",
    "Content-Security-Policy",
]

RESPONSE_PATHS = [
    pytest.param("/", 200, id="home-200"),
    pytest.param("/static/js/api.js", 200, id="static-asset-200"),
    pytest.param("/api/tts-server", 200, id="tts-server-200"),
    pytest.param("/this-route-does-not-exist", 404, id="missing-route-404"),
]


@pytest.mark.parametrize("path,expected_status", RESPONSE_PATHS)
def test_security_headers_present_on_all_responses(client, path, expected_status):
    response = client.get(path)
    assert response.status_code == expected_status, f"expected {expected_status} on {path}, got {response.status_code}"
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


def test_csp_allows_blob_media_for_tts_playback(client):
    """TTS playback assigns a ``URL.createObjectURL`` blob to ``new Audio(...)``.

    Without an explicit ``media-src`` the ``default-src 'self'`` fallback blocks
    the blob URL and playback fails with "The media resource indicated by the
    src attribute ... was not suitable".
    """
    response = client.get("/")
    csp = response.headers["Content-Security-Policy"]
    directives = {
        part.split(" ", 1)[0]: part.split(" ", 1)[1].split()
        for part in csp.split("; ")
        if " " in part
    }
    assert "media-src" in directives, "CSP must declare media-src for blob: audio playback"
    assert "blob:" in directives["media-src"]
    assert "'self'" in directives["media-src"]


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


def test_unhandled_exception_500_has_security_headers():
    fresh_app = SecurityHeadersApp()

    @fresh_app.get("/boom")
    async def boom():
        raise RuntimeError("boom")

    with TestClient(fresh_app, raise_server_exceptions=False) as client:
        response = client.get("/boom")
        assert response.status_code == 500
        for name in EXPECTED_HEADER_NAMES:
            assert name in response.headers, f"missing {name} on unhandled 500"


def test_module_app_unhandled_exception_500_has_security_headers():
    @app.get("/__unhandled_500__")
    async def boom():
        raise RuntimeError("boom")

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/__unhandled_500__")
            assert response.status_code == 500
            for name in EXPECTED_HEADER_NAMES:
                assert name in response.headers, f"missing {name} on unhandled 500"
    finally:
        app.router.routes[:] = [
            route for route in app.router.routes
            if getattr(route, "path", None) != "/__unhandled_500__"
        ]


def test_wrapper_preserves_existing_header():
    fresh_app = SecurityHeadersApp()

    @fresh_app.get("/with-header")
    async def with_header():
        return Response("ok", headers={"X-Frame-Options": "SAMEORIGIN"})

    with TestClient(fresh_app) as client:
        response = client.get("/with-header")
        assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert response.headers["Content-Security-Policy"] == SECURITY_HEADERS["Content-Security-Policy"]


def test_middleware_wrapper_passes_non_http_scope_through():
    seen = {}

    async def inner_app(scope, receive, send):
        seen["scope"] = scope
        await send({"type": "lifespan.startup.complete"})

    middleware = SecurityHeadersMiddleware(inner_app)
    scope = {"type": "lifespan", "state": {}}

    async def run():
        sent = []

        async def receive():
            return {"type": "lifespan.startup"}

        async def send(message):
            sent.append(message)

        await middleware(scope, receive, send)
        return sent

    sent = asyncio.run(run())
    assert seen["scope"] == scope
    assert sent == [{"type": "lifespan.startup.complete"}]
