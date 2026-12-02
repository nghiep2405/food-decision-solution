
"""Google Places (New) candidate provider for FINAL-02."""

import os
from datetime import datetime, timezone

import httpx

from app.data.contracts import (
    CandidateSource,
    EvidenceStatus,
    GeoPoint,
    OpeningStatus,
    RestaurantCandidate,
    ReviewReliabilitySummary,
    RouteStatus,
    SearchContext,
    SourceInfo,
    VerificationStatus,
)
from app.features.recommendation.algorithm import haversine_distance_km
from app.features.recommendation.provider import (
    CandidateFetchBundle,
    ExternalCandidateProviderError,
)


class GooglePlacesCandidateProvider:
    def __init__(
        self,
        *,
        api_key=None,
        client=None,
        base_url=None,
    ):
        self.api_key = api_key if api_key is not None else os.getenv(
            "GOOGLE_MAPS_API_KEY", ""
        )
        self.client = client
        self.base_url = (
            base_url
            or os.getenv(
                "GOOGLE_PLACES_API_URL",
                "https://places.googleapis.com/v1",
            )
        ).rstrip("/")

    def fetch_candidates(self, search_context: SearchContext):
        if not self.api_key:
            raise ExternalCandidateProviderError(
                "Google Places API key is not configured."
            )

        center = search_context.search_center
        radius = min(
            (search_context.search_area.radius_km or 3.0) * 1000,
            50000,
        )

        circle = {
            "center": {
                "latitude": center.lat,
                "longitude": center.lng,
            },
            "radius": radius,
        }

        query = (search_context.query or "").strip()

        if query:
            endpoint = "/places:searchText"
            body = {
                "textQuery": query,
                "languageCode": "vi",
                "locationBias": {"circle": circle},
                "pageSize": 20,
            }
        else:
            endpoint = "/places:searchNearby"
            body = {
                "includedTypes": ["restaurant"],
                "locationRestriction": {"circle": circle},
                "maxResultCount": 20,
                "languageCode": "vi",
            }

        fields = (
            "places.id,"
            "places.displayName,"
            "places.formattedAddress,"
            "places.location,"
            "places.rating,"
            "places.userRatingCount"
        )

        headers = {
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": fields,
            "Content-Type": "application/json",
        }

        try:
            if self.client is not None:
                response = self.client.post(
                    self.base_url + endpoint,
                    json=body,
                    headers=headers,
                )
            else:
                timeout = float(
                    os.getenv("GOOGLE_API_TIMEOUT_SECONDS", "6")
                )
                with httpx.Client(timeout=timeout) as client:
                    response = client.post(
                        self.base_url + endpoint,
                        json=body,
                        headers=headers,
                    )

            response.raise_for_status()
            places = response.json().get("places", [])

            if not isinstance(places, list):
                raise ValueError("Invalid Places response.")

        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise ExternalCandidateProviderError(
                "Google Places request failed."
            ) from exc

        candidates = []
        tags_by_id = {}
        has_menu_by_id = {}

        for place in places:
            location_data = place.get("location") or {}
            place_id = place.get("id")
            name = (place.get("displayName") or {}).get("text")

            if (
                not place_id
                or not name
                or "latitude" not in location_data
                or "longitude" not in location_data
            ):
                continue

            try:
                location = GeoPoint(
                    lat=location_data["latitude"],
                    lng=location_data["longitude"],
                )
            except ValueError:
                continue

            distance = haversine_distance_km(center, location)

            if distance > radius / 1000:
                continue

            candidate_id = f"google:{place_id}"

            candidate = RestaurantCandidate(
                id=candidate_id,
                name=name,
                address=place.get("formattedAddress"),
                location=location,
                rating=place.get("rating"),
                review_count=place.get("userRatingCount"),
                opening_status=OpeningStatus.UNKNOWN,
                distance_km=distance,
                travel_minutes=None,
                route_status=RouteStatus.UNAVAILABLE,
                estimated_price_per_person=None,
                verification_status=VerificationStatus.UNVERIFIED,
                matching_dishes=[],
                review_summary=ReviewReliabilitySummary(
                    status="insufficient_evidence",
                    risk_level=None,
                    confidence=None,
                    reasons=[
                        "Chưa có dữ liệu review chi tiết để phân tích."
                    ],
                    methods=[],
                    analyzed_count=0,
                    evidence_status=EvidenceStatus.INSUFFICIENT,
                ),
                source=SourceInfo(
                    name="Google Places",
                    url=None,
                    collected_at=datetime.now(timezone.utc),
                ),
                warnings=[
                    "Chưa có menu và giá món được xác minh.",
                    "Chưa có tuyến đường thực tế.",
                ],
            )

            candidates.append(candidate)
            tags_by_id[candidate_id] = []
            has_menu_by_id[candidate_id] = False

        return CandidateFetchBundle(
            source=CandidateSource.EXTERNAL,
            candidates=candidates,
            tags_by_restaurant_id=tags_by_id,
            has_active_menu_by_id=has_menu_by_id,
            warnings=[],
        )
