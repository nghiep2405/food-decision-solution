import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.data.contracts import GeoPoint
from app.features.routes.algorithm import decode_polyline
from app.features.routes.provider import OsrmRoutesProvider
from app.features.routes.router import get_route_service, router
from app.features.routes.schemas import RouteRequest
from app.features.routes.service import RouteService

SAMPLE_POLYLINE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def _sample_request() -> RouteRequest:
    return RouteRequest(
        origin=GeoPoint(lat=10.762622, lng=106.660172),
        destination=GeoPoint(lat=10.776889, lng=106.700806),
        travel_mode="DRIVE",
    )


def test_decode_polyline_returns_lat_lng_pairs():
    points = decode_polyline(SAMPLE_POLYLINE)
    assert points == [
        [38.5, -120.2],
        [40.7, -120.95],
        [43.252, -126.453],
    ]


@pytest.mark.parametrize("bad_input", ["", "   ", "_p~iF"])
def test_decode_polyline_rejects_invalid_input(bad_input: str):
    with pytest.raises(ValueError):
        decode_polyline(bad_input)


def test_osrm_provider_available(monkeypatch):
    monkeypatch.setenv("ENABLE_OSRM_ROUTES", "true")

    def handler(request: httpx.Request) -> httpx.Response:
        assert "106.660172,10.762622;106.700806,10.776889" in str(request.url)
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "distance": 5120.4,
                        "duration": 780.6,
                        "geometry": SAMPLE_POLYLINE,
                    }
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutesProvider(client=client)
    result = provider.compute_route(_sample_request())

    assert result.status == "available"
    assert result.distance_meters == 5120
    assert result.duration_seconds == 781
    assert result.encoded_polyline == SAMPLE_POLYLINE
    assert result.geometry is not None and len(result.geometry) == 3
    assert result.provider == "osrm"
    assert result.warning is None


def test_osrm_provider_no_route(monkeypatch):
    monkeypatch.setenv("ENABLE_OSRM_ROUTES", "true")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": "NoRoute", "routes": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutesProvider(client=client)
    result = provider.compute_route(_sample_request())

    assert result.status == "unavailable"
    assert result.distance_meters is None
    assert result.duration_seconds is None
    assert result.encoded_polyline is None
    assert result.geometry is None
    assert result.warning is not None


def test_osrm_provider_disabled(monkeypatch):
    monkeypatch.setenv("ENABLE_OSRM_ROUTES", "false")
    provider = OsrmRoutesProvider()
    result = provider.compute_route(_sample_request())

    assert result.status == "unavailable"
    assert result.distance_meters is None
    assert result.geometry is None


def test_osrm_provider_http_error(monkeypatch):
    monkeypatch.setenv("ENABLE_OSRM_ROUTES", "true")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutesProvider(client=client)
    result = provider.compute_route(_sample_request())

    assert result.status == "error"
    assert result.distance_meters is None
    assert result.geometry is None
    assert result.warning is not None


def test_osrm_provider_invalid_payload(monkeypatch):
    monkeypatch.setenv("ENABLE_OSRM_ROUTES", "true")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "distance": -10,
                        "duration": 100,
                        "geometry": SAMPLE_POLYLINE,
                    }
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutesProvider(client=client)
    result = provider.compute_route(_sample_request())

    assert result.status == "error"
    assert result.distance_meters is None
    assert result.geometry is None


def test_route_service_caches_available_response(monkeypatch):
    monkeypatch.setenv("ENABLE_OSRM_ROUTES", "true")
    call_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1500,
                        "duration": 240,
                        "geometry": SAMPLE_POLYLINE,
                    }
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    service = RouteService(provider=OsrmRoutesProvider(client=client))

    first = service.compute_route(_sample_request())
    second = service.compute_route(_sample_request())

    assert first.status == "available"
    assert second.status == "available"
    assert call_count == 1


def test_route_service_does_not_cache_error_response(monkeypatch):
    monkeypatch.setenv("ENABLE_OSRM_ROUTES", "true")
    call_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(503, text="Service Unavailable")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    service = RouteService(provider=OsrmRoutesProvider(client=client))

    first = service.compute_route(_sample_request())
    second = service.compute_route(_sample_request())

    assert first.status == "error"
    assert second.status == "error"
    assert call_count == 2


def test_routes_endpoint_returns_camel_case(monkeypatch):
    monkeypatch.setenv("ENABLE_OSRM_ROUTES", "true")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "distance": 2300,
                        "duration": 410,
                        "geometry": SAMPLE_POLYLINE,
                    }
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    fake_service = RouteService(provider=OsrmRoutesProvider(client=client))

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_route_service] = lambda: fake_service

    test_client = TestClient(app)
    response = test_client.post(
        "/api/v1/routes/compute",
        json={
            "origin": {"lat": 10.762622, "lng": 106.660172},
            "destination": {"lat": 10.776889, "lng": 106.700806},
            "travelMode": "DRIVE",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "available"
    assert body["distanceMeters"] == 2300
    assert body["durationSeconds"] == 410
    assert body["encodedPolyline"] == SAMPLE_POLYLINE
    assert len(body["geometry"]) == 3
    assert body["travelMode"] == "DRIVE"
    assert body["provider"] == "osrm"