from __future__ import annotations

from datetime import datetime

import pytest
from shapely.geometry import LineString, Polygon

from backend.app.shade_models import ShadeRouteRequest, SolarPosition
from backend.app.shade_service import (
    LOCAL_TZ,
    _sample_line_shade,
    building_shadow,
    parse_building_height,
    solar_position,
)


def test_solar_position_is_daylight_at_shanghai_summer_noon() -> None:
    moment = datetime(2026, 7, 1, 12, 0, tzinfo=LOCAL_TZ)
    result = solar_position(moment, 30.2525, 120.1552)

    assert result.is_daylight
    assert result.altitude_deg > 60
    assert 0 <= result.azimuth_deg < 360


def test_building_shadow_extends_away_from_southern_sun() -> None:
    footprint = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    sun = SolarPosition(
        local_datetime=datetime(2026, 7, 1, 12, 0, tzinfo=LOCAL_TZ),
        timezone="Asia/Shanghai",
        altitude_deg=45,
        azimuth_deg=180,
        is_daylight=True,
    )

    shadow = building_shadow(footprint, 20, sun)

    assert shadow is not None
    min_x, min_y, max_x, max_y = shadow.bounds
    assert min_x == pytest.approx(0, abs=0.1)
    assert min_y == pytest.approx(0, abs=0.1)
    assert max_x == pytest.approx(10, abs=0.1)
    assert max_y > 15


def test_shade_sampling_reports_half_covered_line() -> None:
    shade = Polygon([(0, -2), (10, -2), (10, 2), (0, 2)])
    line = LineString([(0, 0), (20, 0)])

    ratio = _sample_line_shade(line, shade, sample_interval_m=2)

    assert ratio == pytest.approx(0.5, abs=0.05)


def test_building_height_uses_levels_or_default() -> None:
    assert parse_building_height({"height": "18 m"}) == pytest.approx(18)
    assert parse_building_height({"building:levels": "4"}) == pytest.approx(12.8)
    assert parse_building_height({}) == pytest.approx(10)


def test_shade_request_requires_matching_stay_values() -> None:
    with pytest.raises(ValueError):
        ShadeRouteRequest.model_validate(
            {
                "start": {"latitude": 30.25, "longitude": 120.15},
                "end": {"latitude": 30.26, "longitude": 120.16},
                "waypoints": [{"latitude": 30.255, "longitude": 120.155}],
                "stay_minutes": [10],
            }
        )
