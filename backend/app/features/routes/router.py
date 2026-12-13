"""FastAPI endpoints for restaurant routing."""

from fastapi import APIRouter, Depends

from app.features.routes.schemas import RouteRequest, RouteResponse
from app.features.routes.service import RouteService

router = APIRouter(prefix="/routes", tags=["routes"])

_route_service = RouteService()


def get_route_service() -> RouteService:
    return _route_service


@router.post(
    "/compute",
    response_model=RouteResponse,
    summary="Compute driving route to a selected restaurant",
)
def compute_route(
    request: RouteRequest,
    service: RouteService = Depends(get_route_service),
) -> RouteResponse:
    return service.compute_route(request)