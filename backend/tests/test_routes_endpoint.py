from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.data.contracts import GeoPoint
from app.features.routes.router import compute_route, get_route_service
from app.features.routes.schemas import RouteRequest, RouteResponse


class FakeRouteService:
    def compute_route(self, request):
        return RouteResponse(
            status="available",
            distance_meters=2450,
            duration_seconds=420,
            geometry=[
                (request.origin.lat, request.origin.lng),
                (request.destination.lat, request.destination.lng),
            ],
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
    response = compute_route(request, service=FakeRouteService())

    assert response.status == "available"
    assert response.distance_meters == 2450
    assert response.duration_seconds == 420
    assert response.geometry is not None
    assert len(response.geometry) == 2


def test_compute_route_endpoint_invalid_request():
    with pytest.raises(ValidationError):
        RouteRequest.model_validate(
            {
                "origin": {"lat": 999, "lng": 106.6992},
                "destination": {"lat": 10.7800, "lng": 106.7100},
            }
        )


def test_compute_route_endpoint_unavailable():
    mock_service = MagicMock()
    mock_service.compute_route.return_value = RouteResponse(
        status="unavailable",
        distance_meters=None,
        duration_seconds=None,
        geometry=None,
    )

    request = RouteRequest.model_validate(
        {
            "origin": {"lat": 10.7693, "lng": 106.6992},
            "destination": {"lat": 10.7800, "lng": 106.7100},
        }
    )
    response = compute_route(request, service=mock_service)

    assert response.status == "unavailable"
    assert response.geometry is None


def test_get_route_service_dependency():
    service = get_route_service()
    assert service is not None