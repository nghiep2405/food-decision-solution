
import pytest
from pydantic import ValidationError

from app.features.routes.router import compute_route, get_routes_provider
from app.features.routes.schemas import RouteRequest, RouteResponse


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
    request = RouteRequest.model_validate(
        {
            "origin": {"lat": 10.7693, "lng": 106.6992},
            "destination": {"lat": 10.7800, "lng": 106.7100},
            "travel_mode": "DRIVE",
        }
    )
    response = compute_route(request, provider=FakeRoutesProvider())

    assert response.status == "available"
    assert response.distance_meters == 2450
    assert response.duration_seconds == 420
    assert response.encoded_polyline == "test_polyline"


def test_compute_route_endpoint_invalid_request():
    with pytest.raises(ValidationError):
        RouteRequest.model_validate(
            {
                "origin": {"lat": 999, "lng": 106.6992},
                "destination": {"lat": 10.7800, "lng": 106.7100},
            }
        )


def test_compute_route_endpoint_disabled(monkeypatch):
    monkeypatch.setenv("ENABLE_GOOGLE_ROUTES", "false")
    request = RouteRequest.model_validate(
        {
            "origin": {"lat": 10.7693, "lng": 106.6992},
            "destination": {"lat": 10.7800, "lng": 106.7100},
        }
    )

    response = compute_route(request, provider=get_routes_provider())

    assert response.status == "unavailable"
