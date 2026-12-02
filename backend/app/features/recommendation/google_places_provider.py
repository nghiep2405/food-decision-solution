
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from app.data.contracts import (
    AreaMode,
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
from app.features.recommendation.algorithm import (
    haversine_distance_km,
    is_within_search_area,
)
from app.features.recommendation.provider import (
    CandidateFetchBundle,
    ExternalCandidateProviderError,
)


class GooglePlacesCandidateProvider:
    def __init__(self, *, api_key=None, client=None, base_url=None):
        self.api_key = api_key if api_key is not None else os.getenv(
            "GOOGLE_MAPS_API_KEY", ""
        )
        self.client = client
        self.base_url = (
            base_url or os.getenv(
                "GOOGLE_PLACES_API_URL",
                "https://places.googleapis.com/v1",
            )
        ).rstrip("/")

    def fetch_candidates(self, search_context: SearchContext):
        if not self.api_key:
            raise ExternalCandidateProviderError(
                "Google Places API key is not configured."
            )

        area = search_context.search_area
        center = search_context.search_center

        if area.mode == AreaMode.BBOX:
            bounds = area.bounds
            search_center = GeoPoint(
                lat=(bounds.south + bounds.north) / 2,
                lng=(bounds.west + bounds.east) / 2,
            )

            corners = (
                GeoPoint(lat=bounds.south, lng=bounds.west),
                GeoPoint(lat=bounds.south, lng=bounds.east),
                GeoPoint(lat=bounds.north, lng=bounds.west),
                GeoPoint(lat=bounds.north, lng=bounds.east),
            )

            radius = min(
                50000,
                max(
                    100,
                    max(
                        haversine_distance_km(search_center, point)
                        for point in corners
                    ) * 1000,
                ),
            )

            rectangle = {
                "low": {
                    "latitude": bounds.south,
                    "longitude": bounds.west,
                },
                "high": {
                    "latitude": bounds.north,
                    "longitude": bounds.east,
                },
            }
        else:
            search_center = center
            radius = min(
                50000,
                (area.radius_km or 3.0) * 1000,
            )
            rectangle = None

        circle = {
            "center": {
                "latitude": search_center.lat,
                "longitude": search_center.lng,
            },
            "radius": radius,
        }

        query = (search_context.query or "").strip()

        if query:
            endpoint = "/places:searchText"
            body = {
                "textQuery": query,
                "languageCode": "vi",
                "pageSize": 20,
            }

            if rectangle:
                body["locationBias"] = {
                    "rectangle": rectangle
                }
            else:
                body["locationBias"] = {
                    "circle": circle
                }
        else:
            endpoint = "/places:searchNearby"
            body = {
                "includedTypes": ["restaurant"],
                "locationRestriction": {
                    "circle": circle
                },
                "maxResultCount": 20,
                "languageCode": "vi",
            }

        fields = (
            "places.id,"
            "places.displayName,"
            "places.formattedAddress,"
            "places.location,"
            "places.rating,"
            "places.userRatingCount,"
            "places.types,"
            "places.websiteUri,"
            "places.currentOpeningHours.openNow,"
            "places.priceLevel"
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
            payload = response.json()

            if not isinstance(payload, dict):
                raise ValueError("Invalid Places response.")

            places = payload.get("places", [])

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
            if not isinstance(place, dict):
                continue

            location_data = place.get("location")
            display_name = place.get("displayName")

            if (
                not isinstance(location_data, dict)
                or not isinstance(display_name, dict)
            ):
                continue

            place_id = place.get("id")
            name = display_name.get("text")

            if (
                not isinstance(place_id, str)
                or not place_id
                or not isinstance(name, str)
                or not name.strip()
            ):
                continue

            try:
                location = GeoPoint(
                    lat=location_data["latitude"],
                    lng=location_data["longitude"],
                )
            except (KeyError, TypeError, ValueError):
                continue

            inside, distance = is_within_search_area(
                location,
                search_context,
            )

            if not inside:
                continue

            rating = place.get("rating")

            if (
                isinstance(rating, bool)
                or not isinstance(rating, (int, float))
                or not 0 <= rating <= 5
            ):
                rating = None

            review_count = place.get("userRatingCount")

            if (
                isinstance(review_count, bool)
                or not isinstance(review_count, int)
                or review_count < 0
            ):
                review_count = None

            opening_data = place.get("currentOpeningHours")
            open_now = (
                opening_data.get("openNow")
                if isinstance(opening_data, dict)
                else None
            )

            if isinstance(open_now, bool):
                opening_status = (
                    OpeningStatus.OPEN
                    if open_now
                    else OpeningStatus.CLOSED
                )
            else:
                opening_status = OpeningStatus.UNKNOWN

            website = place.get("websiteUri")

            if (
                not isinstance(website, str)
                or urlsplit(website).scheme not in ("http", "https")
            ):
                website = None

            warnings = [
                "Chưa có menu và giá món được xác minh.",
                "Chưa có tuyến đường thực tế.",
            ]

            price_levels = {
                "PRICE_LEVEL_FREE": "Miễn phí",
                "PRICE_LEVEL_INEXPENSIVE": "Bình dân",
                "PRICE_LEVEL_MODERATE": "Trung bình",
                "PRICE_LEVEL_EXPENSIVE": "Cao",
                "PRICE_LEVEL_VERY_EXPENSIVE": "Rất cao",
            }

            price_level = price_levels.get(
                place.get("priceLevel")
            )

            if price_level:
                warnings.append(
                    f"Mức giá tương đối theo Google: {price_level}; không phải giá món."
                )

            candidate_id = f"google:{place_id}"

            candidate = RestaurantCandidate(
                id=candidate_id,
                name=name.strip(),
                address=(
                    place.get("formattedAddress")
                    if isinstance(place.get("formattedAddress"), str)
                    else None
                ),
                location=location,
                rating=rating,
                review_count=review_count,
                opening_status=opening_status,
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
                    url=website,
                    collected_at=datetime.now(timezone.utc),
                ),
                warnings=warnings,
            )

            candidates.append(candidate)

            types = place.get("types")

            tags_by_id[candidate_id] = (
                [
                    value
                    for value in types
                    if isinstance(value, str)
                ]
                if isinstance(types, list)
                else []
            )

            has_menu_by_id[candidate_id] = False

        return CandidateFetchBundle(
            source=CandidateSource.EXTERNAL,
            candidates=candidates,
            tags_by_restaurant_id=tags_by_id,
            has_active_menu_by_id=has_menu_by_id,
            warnings=[],
        )
