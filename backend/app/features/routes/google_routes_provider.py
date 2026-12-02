
import math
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

            if not isinstance(payload, dict):
                raise ValueError("Invalid Routes response.")

            routes = payload.get("routes", [])
            if not isinstance(routes, list):
                raise ValueError("Invalid routes list.")

            if not routes:
                return RouteResponse(
                    status="unavailable",
                    warning="No route was found.",
                )

            route = routes[0]
            if not isinstance(route, dict):
                raise ValueError("Invalid route data.")

            polyline_data = route.get("polyline")
            if not isinstance(polyline_data, dict):
                raise ValueError("Invalid polyline data.")

            distance = route.get("distanceMeters")
            duration_text = route.get("duration")
            encoded_polyline = polyline_data.get("encodedPolyline")

            if (
                isinstance(distance, bool)
                or not isinstance(distance, int)
                or distance < 0
                or not isinstance(duration_text, str)
                or not re.fullmatch(r"\d+(?:\.\d+)?s", duration_text)
                or not isinstance(encoded_polyline, str)
                or not encoded_polyline.strip()
            ):
                raise ValueError("Invalid route fields.")

            duration = float(duration_text[:-1])

            if not math.isfinite(duration):
                raise ValueError("Invalid route duration.")

            return RouteResponse(
                status="available",
                distance_meters=distance,
                duration_seconds=round(duration),
                encoded_polyline=encoded_polyline,
                travel_mode=request.travel_mode,
            )

        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            OverflowError,
        ):
            return RouteResponse(
                status="error",
                warning="Google Routes request failed or returned invalid data.",
            )
