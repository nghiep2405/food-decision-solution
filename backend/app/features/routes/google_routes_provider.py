
"""Google Routes API provider for FINAL-02."""

import os
import re

import httpx

from app.features.routes.schemas import RouteRequest, RouteResponse


class GoogleRoutesProvider:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        client: httpx.Client | None = None,
        api_url: str | None = None,
    ):
        self.api_key = (
            api_key
            if api_key is not None
            else os.getenv("GOOGLE_MAPS_API_KEY", "")
        )
        self.client = client
        self.api_url = api_url or os.getenv(
            "GOOGLE_ROUTES_API_URL",
            "https://routes.googleapis.com/directions/v2:computeRoutes",
        )

    def compute_route(self, request: RouteRequest) -> RouteResponse:
        enabled = (
            os.getenv("ENABLE_GOOGLE_ROUTES", "false").strip().lower()
            == "true"
        )

        if not enabled or not self.api_key:
            return RouteResponse(
                status="unavailable",
                warning="Google Routes is disabled or not configured.",
            )

        body = {
            "origin": {
                "location": {
                    "latLng": {
                        "latitude": request.origin.lat,
                        "longitude": request.origin.lng,
                    }
                }
            },
            "destination": {
                "location": {
                    "latLng": {
                        "latitude": request.destination.lat,
                        "longitude": request.destination.lng,
                    }
                }
            },
            "travelMode": request.travel_mode,
            "polylineQuality": "OVERVIEW",
        }

        headers = {
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": (
                "routes.distanceMeters,"
                "routes.duration,"
                "routes.polyline.encodedPolyline"
            ),
            "Content-Type": "application/json",
        }

        try:
            if self.client is not None:
                response = self.client.post(
                    self.api_url,
                    json=body,
                    headers=headers,
                )
            else:
                timeout = float(
                    os.getenv("GOOGLE_API_TIMEOUT_SECONDS", "6")
                )
                with httpx.Client(timeout=timeout) as client:
                    response = client.post(
                        self.api_url,
                        json=body,
                        headers=headers,
                    )

            response.raise_for_status()
            payload = response.json()

            routes = payload.get("routes", [])
            if not isinstance(routes, list):
                raise ValueError("Invalid routes response.")

            if not routes:
                return RouteResponse(
                    status="unavailable",
                    warning="No route was found.",
                )

            route = routes[0]
            distance = route["distanceMeters"]
            duration_text = route["duration"]
            encoded_polyline = route["polyline"]["encodedPolyline"]

            if (
                isinstance(distance, bool)
                or not isinstance(distance, int)
                or not isinstance(duration_text, str)
                or not re.fullmatch(r"\d+(?:\.\d+)?s", duration_text)
                or not isinstance(encoded_polyline, str)
                or not encoded_polyline
            ):
                raise ValueError("Invalid route fields.")

            duration_seconds = round(float(duration_text[:-1]))

            return RouteResponse(
                status="available",
                distance_meters=distance,
                duration_seconds=duration_seconds,
                encoded_polyline=encoded_polyline,
                travel_mode=request.travel_mode,
            )

        except (
            httpx.HTTPError,
            KeyError,
            TypeError,
            ValueError,
        ):
            return RouteResponse(
                status="error",
                warning="Google Routes request failed or returned invalid data.",
            )
