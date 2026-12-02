
import httpx
import pytest

from app.data.contracts import GeoPoint
from app.features.routes.google_routes_provider import (
    GoogleRoutesProvider,
)
from app.features.routes.schemas import RouteRequest


def make_request():
    return RouteRequest(
        origin=GeoPoint(lat=10.7693, lng=106.6992),
        destination=GeoPoint(lat=10.7800, lng=106.7100),
    )


def make_provider(monkeypatch, handler):
    monkeypatch.setenv("ENABLE_GOOGLE_ROUTES", "true")
    client = httpx.Client(
        transport=httpx.MockTransport(handler)
    )
    return GoogleRoutesProvider(
        api_key="fake-test-key",
        client=client,
    ), client


def test_google_routes_success(monkeypatch):
    def fake_google(request):
        assert request.method == "POST"
        assert request.headers["X-Goog-Api-Key"] == "fake-test-key"
        assert "routes.distanceMeters" in request.headers["X-Goog-FieldMask"]

        return httpx.Response(
            200,
            json={
                "routes": [
                    {
                        "distanceMeters": 2450,
                        "duration": "420s",
                        "polyline": {
                            "encodedPolyline": "mock_encoded_polyline"
                        },
                    }
                ]
            },
        )

    provider, client = make_provider(monkeypatch, fake_google)

    with client:
        result = provider.compute_route(make_request())

    assert result.status == "available"
    assert result.distance_meters == 2450
    assert result.duration_seconds == 420
    assert result.encoded_polyline == "mock_encoded_polyline"


def test_google_routes_no_route(monkeypatch):
    def fake_google(request):
        return httpx.Response(200, json={"routes": []})

    provider, client = make_provider(monkeypatch, fake_google)

    with client:
        result = provider.compute_route(make_request())

    assert result.status == "unavailable"
    assert result.distance_meters is None
    assert result.duration_seconds is None


@pytest.mark.parametrize("status_code", [429, 500, 503])
def test_google_routes_http_errors(monkeypatch, status_code):
    def fake_google(request):
        return httpx.Response(
            status_code,
            json={"error": {"message": "Provider unavailable"}},
        )

    provider, client = make_provider(monkeypatch, fake_google)

    with client:
        result = provider.compute_route(make_request())

    assert result.status == "error"
    assert result.distance_meters is None
    assert result.encoded_polyline is None


def test_google_routes_timeout(monkeypatch):
    def fake_google(request):
        raise httpx.ReadTimeout(
            "Request timed out",
            request=request,
        )

    provider, client = make_provider(monkeypatch, fake_google)

    with client:
        result = provider.compute_route(make_request())

    assert result.status == "error"
    assert result.distance_meters is None


def test_google_routes_disabled(monkeypatch):
    monkeypatch.setenv("ENABLE_GOOGLE_ROUTES", "false")

    provider = GoogleRoutesProvider(api_key="fake-test-key")
    result = provider.compute_route(make_request())

    assert result.status == "unavailable"
    assert result.distance_meters is None


def test_google_routes_missing_key(monkeypatch):
    monkeypatch.setenv("ENABLE_GOOGLE_ROUTES", "true")

    provider = GoogleRoutesProvider(api_key="")
    result = provider.compute_route(make_request())

    assert result.status == "unavailable"


def test_google_routes_invalid_response(monkeypatch):
    def fake_google(request):
        return httpx.Response(
            200,
            json={
                "routes": [
                    {
                        "distanceMeters": 2450,
                        "duration": "420s",
                    }
                ]
            },
        )

    provider, client = make_provider(monkeypatch, fake_google)

    with client:
        result = provider.compute_route(make_request())

    assert result.status == "error"
    assert result.encoded_polyline is None
