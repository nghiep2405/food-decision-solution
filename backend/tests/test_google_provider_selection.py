
import pytest

from app.data.contracts import (
    AreaMode,
    CandidateSource,
    GeoPoint,
    SearchArea,
    SearchContext,
    SearchMode,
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

    service = make_service(local, external, fallback=False)
    bundle, source, warnings = service._fetch_candidate_bundle(
        make_context(CandidateSource.AUTO)
    )

    assert source == CandidateSource.EXTERNAL
    assert bundle.candidates == []
    assert local.calls == 0
    assert warnings
