"""Request and response contracts for restaurant routing."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.data.contracts import GeoPoint


class RouteBaseModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RouteRequest(RouteBaseModel):
    origin: GeoPoint
    destination: GeoPoint
    travel_mode: Literal["DRIVE"] = "DRIVE"


class RouteResponse(RouteBaseModel):
    status: Literal["available", "unavailable", "error"]
    distance_meters: int | None = Field(default=None, ge=0)
    duration_seconds: int | None = Field(default=None, ge=0)
    encoded_polyline: str | None = None
    geometry: list[list[float]] | None = None
    travel_mode: Literal["DRIVE"] = "DRIVE"
    provider: str = "osrm"
    warning: str | None = None