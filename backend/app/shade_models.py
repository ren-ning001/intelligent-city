from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from .models import (
    Coordinate,
    NetworkType,
    RouteResult,
    WeightKind,
)


class SolarPosition(BaseModel):
    local_datetime: datetime
    timezone: str
    altitude_deg: float
    azimuth_deg: float
    is_daylight: bool


class ShadeRouteRequest(BaseModel):
    start: Coordinate
    end: Coordinate
    waypoints: list[Coordinate] = Field(default_factory=list, max_length=16)
    network_type: NetworkType = "walk"
    weight: WeightKind = "length"
    closed_loop: bool = False
    stay_minutes_per_stop: float = Field(default=0.0, ge=0.0, le=1440.0)
    stay_minutes: list[float] | None = Field(default=None, max_length=17)
    max_duration_min: float | None = Field(default=None, ge=1.0)
    search_radius_m: int = Field(default=5000, ge=500, le=10_000)
    local_datetime: datetime | None = None
    max_detour_percent: float = Field(default=20.0, ge=0.0, le=80.0)
    sample_interval_m: float = Field(default=12.0, ge=5.0, le=40.0)

    @model_validator(mode="after")
    def validate_stay_minutes(self) -> "ShadeRouteRequest":
        if self.stay_minutes is None:
            return self
        expected = len(self.waypoints) + 1
        if len(self.stay_minutes) != expected:
            raise ValueError(
                f"stay_minutes 需要{expected}个值（每个途经点和终点一个），"
                f"实际{len(self.stay_minutes)}个"
            )
        if any(value < 0 or value > 1440 for value in self.stay_minutes):
            raise ValueError("stay_minutes 必须是0到1440分钟之间的数字")
        return self


class ShadeRouteMetrics(BaseModel):
    distance_m: float
    duration_min: float
    shade_coverage_percent: float
    shaded_distance_m: float
    sunlit_distance_m: float


class ShadePlanResult(BaseModel):
    baseline_route: RouteResult
    shaded_route: RouteResult
    shade_areas: dict[str, Any]
    solar: SolarPosition
    baseline_metrics: ShadeRouteMetrics
    shaded_metrics: ShadeRouteMetrics
    distance_delta_m: float
    distance_delta_percent: float
    duration_delta_min: float
    max_detour_percent: float
    selected_penalty: float
    building_count: int
    shade_polygon_count: int
    source: Literal[
        "demo-cache",
        "offline-pbf",
        "openstreetmap",
        "cache",
    ]
    warnings: list[str] = Field(default_factory=list)
    attribution: str = "© OpenStreetMap contributors"
