
import sqlite3
from datetime import datetime, timezone

import httpx
import pytest

from app.data.contracts import (
    AreaMode,
    CandidateSource,
    GeoPoint,
    RestaurantCandidate,
    SearchArea,
    SearchContext,
    SearchMode,
    SourceInfo,
)
from app.features.recommendation.google_places_provider import (
    GooglePlacesCandidateProvider,
)
from app.features.recommendation.provider import (
    CandidateFetchBundle,
    ExternalCandidateProviderError,
)
from app.features.recommendation.service import RecommendationService


class FakeProvider:
    def __init__(self, source, error=False):
        self.source = source
        self.error = error
        self.calls = 0

    def fetch_candidates(self, context):
        self.calls += 1

        if self.error:
            raise ExternalCandidateProviderError(
                "Simulated provider failure"
            )

        return CandidateFetchBundle(
            source=self.source,
            candidates=[],
        )


def make_context(source):
    return SearchContext(
        mode=SearchMode.DIRECT,
        query="bun bo",
        search_center=GeoPoint(
            lat=10.7693,
            lng=106.6992,
        ),
        search_area=SearchArea(
            mode=AreaMode.CIRCLE,
            radius_km=5,
        ),
        candidate_source=source,
    )


def make_service(local, external, fallback=True):
    return RecommendationService(
        local_provider=local,
        external_provider=external,
        allow_local_fallback_on_external_error=fallback,
    )


def test_local_always_uses_sqlite(monkeypatch):
    monkeypatch.setenv("RESTAURANT_PROVIDER", "google")
    monkeypatch.setenv("ENABLE_GOOGLE_PLACES", "true")
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "fake-key")

    local = FakeProvider(CandidateSource.LOCAL)
    external = FakeProvider(CandidateSource.EXTERNAL)

    service = make_service(local, external)
    _, source, _ = service._fetch_candidate_bundle(
        make_context(CandidateSource.LOCAL)
    )

    assert source == CandidateSource.LOCAL
    assert local.calls == 1
    assert external.calls == 0


def test_auto_uses_external_when_google_ready(monkeypatch):
    monkeypatch.setenv("RESTAURANT_PROVIDER", "auto")
    monkeypatch.setenv("ENABLE_GOOGLE_PLACES", "true")
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "fake-key")

    local = FakeProvider(CandidateSource.LOCAL)
    external = FakeProvider(CandidateSource.EXTERNAL)

    service = make_service(local, external)
    _, source, _ = service._fetch_candidate_bundle(
        make_context(CandidateSource.AUTO)
    )

    assert source == CandidateSource.EXTERNAL
    assert external.calls == 1
    assert local.calls == 0


@pytest.mark.parametrize(
    "enabled,key",
    [
        ("false", "fake-key"),
        ("true", ""),
    ],
)
def test_auto_without_google_uses_local(
    monkeypatch, enabled, key
):
    monkeypatch.setenv("RESTAURANT_PROVIDER", "auto")
    monkeypatch.setenv("ENABLE_GOOGLE_PLACES", enabled)
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", key)

    local = FakeProvider(CandidateSource.LOCAL)
    external = FakeProvider(CandidateSource.EXTERNAL)

    service = make_service(local, external)
    _, source, _ = service._fetch_candidate_bundle(
        make_context(CandidateSource.AUTO)
    )

    assert source == CandidateSource.LOCAL
    assert local.calls == 1
    assert external.calls == 0


def test_external_failure_falls_back_to_local(monkeypatch):
    monkeypatch.setenv("RESTAURANT_PROVIDER", "auto")
    monkeypatch.setenv("ENABLE_GOOGLE_PLACES", "true")
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "fake-key")

    local = FakeProvider(CandidateSource.LOCAL)
    external = FakeProvider(
        CandidateSource.EXTERNAL,
        error=True,
    )

    service = make_service(local, external)
    _, source, warnings = service._fetch_candidate_bundle(
        make_context(CandidateSource.AUTO)
    )

    assert source == CandidateSource.LOCAL
    assert external.calls == 1
    assert local.calls == 1
    assert warnings


def test_google_missing_key_falls_back(monkeypatch):
    monkeypatch.setenv("RESTAURANT_PROVIDER", "google")
    monkeypatch.setenv("ENABLE_GOOGLE_PLACES", "true")
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)

    local = FakeProvider(CandidateSource.LOCAL)
    external = FakeProvider(CandidateSource.EXTERNAL)

    service = make_service(local, external)
    _, source, warnings = service._fetch_candidate_bundle(
        make_context(CandidateSource.EXTERNAL)
    )

    assert source == CandidateSource.LOCAL
    assert external.calls == 0
    assert local.calls == 1
    assert any("Google Places" in item for item in warnings)


def test_overpass_auto_uses_external(monkeypatch):
    monkeypatch.setenv("RESTAURANT_PROVIDER", "overpass")

    local = FakeProvider(CandidateSource.LOCAL)
    external = FakeProvider(CandidateSource.EXTERNAL)

    service = make_service(local, external)
    _, source, _ = service._fetch_candidate_bundle(
        make_context(CandidateSource.AUTO)
    )

    assert source == CandidateSource.EXTERNAL
    assert external.calls == 1


def test_fallback_can_be_disabled(monkeypatch):
    monkeypatch.setenv("RESTAURANT_PROVIDER", "auto")
    monkeypatch.setenv("ENABLE_GOOGLE_PLACES", "true")
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "fake-key")

    local = FakeProvider(CandidateSource.LOCAL)
    external = FakeProvider(
        CandidateSource.EXTERNAL,
        error=True,
    )

    service = make_service(
        local,
        external,
        fallback=False,
    )

    bundle, source, warnings = (
        service._fetch_candidate_bundle(
            make_context(CandidateSource.AUTO)
        )
    )

    assert source == CandidateSource.EXTERNAL
    assert bundle.candidates == []
    assert local.calls == 0
    assert warnings


@pytest.mark.parametrize("fallback", [True, False])
@pytest.mark.parametrize(
    "source",
    [CandidateSource.AUTO, CandidateSource.EXTERNAL],
)
def test_google_empty_result(monkeypatch, fallback, source):
    monkeypatch.setenv("RESTAURANT_PROVIDER", "auto")
    monkeypatch.setenv("ENABLE_GOOGLE_PLACES", "true")
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "fake-key")

    local = FakeProvider(CandidateSource.LOCAL)

    def handler(request):
        return httpx.Response(
            200,
            json={"places": []},
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:
        external = GooglePlacesCandidateProvider(
            api_key="fake-key",
            client=client,
        )

        service = make_service(
            local,
            external,
            fallback=fallback,
        )

        bundle, effective_source, warnings = (
            service._fetch_candidate_bundle(
                make_context(source)
            )
        )

    if fallback and source == CandidateSource.AUTO:
        assert effective_source == CandidateSource.LOCAL
        assert local.calls == 1
        assert warnings
    else:
        assert effective_source == CandidateSource.EXTERNAL
        assert local.calls == 0

    assert bundle.candidates == []


@pytest.mark.parametrize(
    "records,expected_id",
    [
        (
            [],
            "google:test-place",
        ),
        (
            [
                ("local-test", "google", "test-place", 1),
            ],
            "local-test",
        ),
        (
            [
                ("local-test", "google", "test-place", 1),
                ("duplicate", "google", "test-place", 1),
            ],
            "google:test-place",
        ),
        (
            [
                ("local-test", "synthetic", "test-place", 1),
            ],
            "google:test-place",
        ),
        (
            [
                ("local-test", "google", "test-place", 0),
            ],
            "google:test-place",
        ),
    ],
)
def test_google_local_enrichment(records, expected_id):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row

    try:
        connection.execute(
            """
            CREATE TABLE restaurants (
                id TEXT,
                external_provider TEXT,
                external_id TEXT,
                is_active INTEGER
            )
            """
        )

        connection.executemany(
            """
            INSERT INTO restaurants
            VALUES (?, ?, ?, ?)
            """,
            records,
        )

        now = datetime.now(timezone.utc)

        google_candidate = RestaurantCandidate(
            id="google:test-place",
            name="Google Restaurant",
            source=SourceInfo(
                name="Google Places",
                collected_at=now,
            ),
        )

        local_candidate = RestaurantCandidate(
            id="local-test",
            name="Local Restaurant",
            estimated_price_per_person=50000,
            source=SourceInfo(
                name="Local SQLite",
                collected_at=now,
            ),
        )

        class LocalProvider:
            def fetch_candidates(self, context):
                return CandidateFetchBundle(
                    source=CandidateSource.LOCAL,
                    candidates=[local_candidate],
                    tags_by_restaurant_id={
                        "local-test": ["vietnamese"],
                    },
                    has_active_menu_by_id={
                        "local-test": True,
                    },
                )

        service = RecommendationService(
            connection=connection,
            local_provider=LocalProvider(),
            external_provider=FakeProvider(
                CandidateSource.EXTERNAL
            ),
        )

        bundle = CandidateFetchBundle(
            source=CandidateSource.EXTERNAL,
            candidates=[google_candidate],
        )

        result = service._enrich_google_candidates(
            bundle,
            make_context(CandidateSource.AUTO),
        )

        assert len(result.candidates) == 1
        assert result.candidates[0].id == expected_id

        if expected_id == "local-test":
            assert (
                result.candidates[0].estimated_price_per_person
                == 50000
            )

            assert (
                result.has_active_menu_by_id["local-test"]
                is True
            )

            assert (
                result.tags_by_restaurant_id["local-test"]
                == ["vietnamese"]
            )

            assert (
                result.candidates[0].source.name
                == "Local SQLite"
            )

        else:
            assert (
                result.candidates[0].estimated_price_per_person
                is None
            )

            assert (
                result.candidates[0].source.name
                == "Google Places"
            )

    finally:
        connection.close()
