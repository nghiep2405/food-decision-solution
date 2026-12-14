"""External routing provider interface and OSRM implementation."""

import math
import os
from typing import Protocol

import httpx

from app.features.routes.algorithm import decode_polyline
from app.features.routes.schemas import RouteRequest, RouteResponse


class RoutesProvider(Protocol):
    def compute_route(self, request: RouteRequest) -> RouteResponse: ...


class OsrmRoutesProvider:
    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        api_url: str | None = None,
        timeout_seconds: float | None = None,
    ):
        self.client = client
        self.api_url = (
            api_url
            or os.getenv(
                "OSRM_API_URL",
                "https://router.project-osrm.org/route/v1/driving",
            )
        ).rstrip("/")
        self.timeout_seconds = timeout_seconds

    def compute_route(self, request: RouteRequest) -> RouteResponse:
        enabled = (
            os.getenv("ENABLE_OSRM_ROUTES", "true").strip().lower() == "true"
        )
        if not enabled:
            return RouteResponse(
                status="unavailable",
                travel_mode=request.travel_mode,
                provider="osrm",
                warning="OSRM routing is disabled.",
            )

        coords = (
            f"{request.origin.lng},{request.origin.lat};"
            f"{request.destination.lng},{request.destination.lat}"
        )
        url = f"{self.api_url}/{coords}"
        params = {
            "overview": "full",
            "geometries": "polyline",
        }

        headers = {
            "User-Agent": "FoodDecisionSystem/1.0 (HCMUS Group 6)"
        }

        try:
            if self.client is not None:
                response = self.client.get(
                    url, params=params, headers=headers
                )
            else:
                timeout = (
                    self.timeout_seconds
                    if self.timeout_seconds is not None
                    else float(os.getenv("ROUTES_TIMEOUT_SECONDS", "6"))
                )
                with httpx.Client(timeout=timeout) as client:
                    response = client.get(
                        url, params=params, headers=headers
                    )

            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict):
                raise ValueError("Invalid OSRM response payload.")

            code = payload.get("code")
            if code in {"NoRoute", "NoSegment"}:
                return RouteResponse(
                    status="unavailable",
                    travel_mode=request.travel_mode,
                    provider="osrm",
                    warning="No route was found.",
                )

            if code != "Ok":
                raise ValueError("Unexpected OSRM status code.")

            routes = payload.get("routes")
            if not isinstance(routes, list) or not routes:
                return RouteResponse(
                    status="unavailable",
                    travel_mode=request.travel_mode,
                    provider="osrm",
                    warning="No route was found.",
                )

            route = routes[0]
            if not isinstance(route, dict):
                raise ValueError("Invalid route entry.")

            distance = route.get("distance")
            duration = route.get("duration")
            encoded_polyline = route.get("geometry")

            if (
                isinstance(distance, bool)
                or not isinstance(distance, (int, float))
                or not math.isfinite(distance)
                or distance < 0
                or isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or not math.isfinite(duration)
                or duration < 0
                or not isinstance(encoded_polyline, str)
                or not encoded_polyline.strip()
            ):
                raise ValueError("Invalid route fields.")

            decoded_geometry = decode_polyline(encoded_polyline)

            return RouteResponse(
                status="available",
                distance_meters=round(distance),
                duration_seconds=round(duration),
                encoded_polyline=encoded_polyline,
                geometry=decoded_geometry,
                travel_mode=request.travel_mode,
                provider="osrm",
            )

        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            OverflowError,
        ):
            return RouteResponse(
                status="error",
                travel_mode=request.travel_mode,
                provider="osrm",
                warning="OSRM route request failed or returned invalid data.",
            )
