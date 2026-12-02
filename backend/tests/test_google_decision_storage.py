
from datetime import datetime, timezone

from app.data.contracts import (
    GeoPoint,
    RankedRestaurant,
    RankedResult,
    RestaurantCandidate,
    SourceInfo,
)
from app.features.recommendation.decision_storage import (
    build_persistable_ranked_result,
)


def make_item(restaurant_id, source_name):
    return RankedRestaurant(
        rank=1,
        score=85,
        explanation="Test ranking",
        restaurant=RestaurantCandidate(
            id=restaurant_id,
            name="Test Restaurant",
            address="Test Address",
            location=GeoPoint(
                lat=10.7693,
                lng=106.6992,
            ),
            rating=4.5,
            review_count=100,
            source=SourceInfo(
                name=source_name,
                collected_at=datetime.now(timezone.utc),
            ),
        ),
    )


def test_google_content_is_not_persisted():
    result = RankedResult(
        decision_run_id="test-google",
        items=[
            make_item(
                "google:test-place",
                "Google Places",
            ),
        ],
    )

    payload = build_persistable_ranked_result(result)

    assert payload["items"] == [
        {
            "restaurant": {
                "id": "google:test-place",
            },
        },
    ]


def test_local_content_is_preserved():
    result = RankedResult(
        decision_run_id="test-local",
        items=[
            make_item(
                "local-test",
                "Local SQLite",
            ),
        ],
    )

    payload = build_persistable_ranked_result(result)

    assert payload == result.model_dump(
        mode="json",
        by_alias=True,
    )


def test_mixed_sources_are_handled_separately():
    result = RankedResult(
        decision_run_id="test-mixed",
        items=[
            make_item(
                "google:test-place",
                "Google Places",
            ),
            make_item(
                "local-test",
                "Local SQLite",
            ),
        ],
    )

    payload = build_persistable_ranked_result(result)

    assert len(payload["items"]) == 2

    assert payload["items"][0] == {
        "restaurant": {
            "id": "google:test-place",
        },
    }

    assert (
        payload["items"][1]["restaurant"]["name"]
        == "Test Restaurant"
    )


def test_storage_does_not_modify_live_result():
    result = RankedResult(
        decision_run_id="test-live",
        items=[
            make_item(
                "google:test-place",
                "Google Places",
            ),
        ],
    )

    before = result.model_dump(
        mode="json",
        by_alias=True,
    )

    build_persistable_ranked_result(result)

    assert result.model_dump(
        mode="json",
        by_alias=True,
    ) == before


def test_empty_result_can_be_persisted():
    result = RankedResult(
        decision_run_id="test-empty",
        items=[],
    )

    payload = build_persistable_ranked_result(result)

    assert payload["items"] == []
