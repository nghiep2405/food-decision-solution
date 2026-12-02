
import httpx

from app.data.contracts import (
    AreaMode,
    CandidateSource,
    GeoPoint,
    SearchArea,
    SearchContext,
    SearchMode,
)
from app.features.recommendation.google_places_provider import (
    GooglePlacesCandidateProvider,
)


def test_google_places_normalizes_response():
    def fake_google(request: httpx.Request):
        assert request.url.path.endswith("/places:searchText")
        assert request.headers["X-Goog-Api-Key"] == "test-key"

        return httpx.Response(
            200,
            json={
                "places": [
                    {
                        "id": "place-001",
                        "displayName": {"text": "Quán Bún Bò Huế"},
                        "formattedAddress": "Quận 1, TP.HCM",
                        "location": {
                            "latitude": 10.7700,
                            "longitude": 106.7000,
                        },
                        "rating": 4.5,
                        "userRatingCount": 120,
                    }
                ]
            },
        )

    transport = httpx.MockTransport(fake_google)

    with httpx.Client(transport=transport) as client:
        provider = GooglePlacesCandidateProvider(
            api_key="test-key",
            client=client,
        )

        context = SearchContext(
            mode=SearchMode.DIRECT,
            query="bún bò",
            search_center=GeoPoint(
                lat=10.7693,
                lng=106.6992,
            ),
            search_area=SearchArea(
                mode=AreaMode.CIRCLE,
                radius_km=5,
            ),
            candidate_source=CandidateSource.EXTERNAL,
        )

        result = provider.fetch_candidates(context)

    assert len(result.candidates) == 1

    restaurant = result.candidates[0]

    assert restaurant.id == "google:place-001"
    assert restaurant.name == "Quán Bún Bò Huế"
    assert restaurant.rating == 4.5
    assert restaurant.review_count == 120
    assert restaurant.estimated_price_per_person is None
    assert restaurant.distance_km is not None


import pytest

from app.features.recommendation.provider import (
    ExternalCandidateProviderError,
)


def make_context():
    return SearchContext(
        mode=SearchMode.DIRECT,
        query="bún bò",
        search_center=GeoPoint(lat=10.7693, lng=106.6992),
        search_area=SearchArea(
            mode=AreaMode.CIRCLE,
            radius_km=5,
        ),
        candidate_source=CandidateSource.EXTERNAL,
    )


@pytest.mark.parametrize(
    "status_code",
    [429, 500, 503],
)
def test_google_places_http_error(status_code):
    def fake_google(request):
        return httpx.Response(
            status_code,
            json={"error": {"message": "Provider unavailable"}},
        )

    with httpx.Client(
        transport=httpx.MockTransport(fake_google)
    ) as client:
        provider = GooglePlacesCandidateProvider(
            api_key="test-key",
            client=client,
        )

        with pytest.raises(ExternalCandidateProviderError):
            provider.fetch_candidates(make_context())


def test_google_places_timeout():
    def fake_google(request):
        raise httpx.ReadTimeout("Request timed out", request=request)

    with httpx.Client(
        transport=httpx.MockTransport(fake_google)
    ) as client:
        provider = GooglePlacesCandidateProvider(
            api_key="test-key",
            client=client,
        )

        with pytest.raises(ExternalCandidateProviderError):
            provider.fetch_candidates(make_context())


def test_google_places_skips_missing_location():
    def fake_google(request):
        return httpx.Response(
            200,
            json={
                "places": [
                    {
                        "id": "place-missing-location",
                        "displayName": {"text": "Quán thiếu tọa độ"},
                    }
                ]
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(fake_google)
    ) as client:
        provider = GooglePlacesCandidateProvider(
            api_key="test-key",
            client=client,
        )

        result = provider.fetch_candidates(make_context())

    assert result.candidates == []
