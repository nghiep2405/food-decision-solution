"""Use-case service for computing and short-term caching routes."""

import time

from app.features.routes.provider import OsrmRoutesProvider, RoutesProvider
from app.features.routes.schemas import RouteRequest, RouteResponse

RouteCacheKey = tuple[float, float, float, float, str]


class RouteService:
    def __init__(
        self,
        provider: RoutesProvider | None = None,
        *,
        cache_ttl_seconds: float = 300.0,
        max_cache_entries: int = 256,
    ):
        self.provider = provider or OsrmRoutesProvider()
        self.cache_ttl_seconds = cache_ttl_seconds
        self.max_cache_entries = max_cache_entries
        self._cache: dict[RouteCacheKey, tuple[float, RouteResponse]] = {}

    def _make_cache_key(self, request: RouteRequest) -> RouteCacheKey:
        return (
            round(request.origin.lat, 5),
            round(request.origin.lng, 5),
            round(request.destination.lat, 5),
            round(request.destination.lng, 5),
            request.travel_mode,
        )

    def _evict_expired(self, now: float) -> None:
        expired_keys = [
            key
            for key, (expires_at, _) in self._cache.items()
            if now >= expires_at
        ]
        for key in expired_keys:
            self._cache.pop(key, None)

    def compute_route(self, request: RouteRequest) -> RouteResponse:
        key = self._make_cache_key(request)
        now = time.monotonic()

        cached = self._cache.get(key)
        if cached is not None:
            expires_at, response = cached
            if now < expires_at:
                return response
            self._cache.pop(key, None)

        result = self.provider.compute_route(request)

        if (
            result.status == "available"
            and self.cache_ttl_seconds > 0
            and self.max_cache_entries > 0
        ):
            self._evict_expired(now)
            if len(self._cache) >= self.max_cache_entries:
                oldest_key = next(iter(self._cache))
                self._cache.pop(oldest_key, None)
            self._cache[key] = (now + self.cache_ttl_seconds, result)

        return result