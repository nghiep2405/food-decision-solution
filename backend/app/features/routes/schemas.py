
"""Request and response contracts for restaurant routing."""

from typing import Literal

from pydantic import BaseModel, Field

from app.data.contracts import GeoPoint


class RouteRequest(BaseModel):
    origin: GeoPoint
    destination: GeoPoint
    travel_mode: Literal["DRIVE"] = "DRIVE"


class RouteResponse(BaseModel):
    status: Literal["available", "unavailable", "error"]
    distance_meters: int | None = Field(default=None, ge=0)
    duration_seconds: int | None = Field(default=None, ge=0)
    encoded_polyline: str | None = None
    travel_mode: Literal["DRIVE"] = "DRIVE"
    provider: str = "google_routes"
    warning: str | None = None
