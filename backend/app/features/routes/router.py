
"""FastAPI endpoints for Google Routes."""

from fastapi import APIRouter, Depends

from app.features.routes.google_routes_provider import GoogleRoutesProvider
from app.features.routes.schemas import RouteRequest, RouteResponse


router = APIRouter(prefix="/routes", tags=["routes"])


def get_routes_provider() -> GoogleRoutesProvider:
    return GoogleRoutesProvider()


@router.post(
    "/compute",
    response_model=RouteResponse,
    summary="Compute driving route to a selected restaurant",
)
def compute_route(
    request: RouteRequest,
    provider: GoogleRoutesProvider = Depends(get_routes_provider),
) -> RouteResponse:
    return provider.compute_route(request)
