
from fastapi.testclient import TestClient

from app.main import app
from app.features.routes.router import get_routes_provider
from app.features.routes.schemas import RouteResponse


class FakeRoutesProvider:
    def compute_route(self, request):
        return RouteResponse(
            status="available",
            distance_meters=2450,
            duration_seconds=420,
            encoded_polyline="test_polyline",
            travel_mode=request.travel_mode,
        )


def test_compute_route_endpoint_success():
    app.dependency_overrides[get_routes_provider] = (
        lambda: FakeRoutesProvider()
    )

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/routes/compute",
                json={
                    "origin": {
                        "lat": 10.7693,
                        "lng": 106.6992
                    },
                    "destination": {
                        "lat": 10.7800,
                        "lng": 106.7100
                    },
                    "travel_mode": "DRIVE"
                },
            )

        assert response.status_code == 200

        data = response.json()

        assert data["status"] == "available"
        assert data["distance_meters"] == 2450
        assert data["duration_seconds"] == 420
        assert data["encoded_polyline"] == "test_polyline"

    finally:
        app.dependency_overrides.clear()


def test_compute_route_endpoint_invalid_request():
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/routes/compute",
            json={
                "origin": {"lat": 999, "lng": 106.6992},
                "destination": {
                    "lat": 10.7800,
                    "lng": 106.7100
                }
            },
        )

    assert response.status_code == 422


def test_compute_route_endpoint_disabled(monkeypatch):
    monkeypatch.setenv("ENABLE_GOOGLE_ROUTES", "false")

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/routes/compute",
            json={
                "origin": {
                    "lat": 10.7693,
                    "lng": 106.6992
                },
                "destination": {
                    "lat": 10.7800,
                    "lng": 106.7100
                }
            },
        )

    assert response.status_code == 200
    assert response.json()["status"] == "unavailable"
