from __future__ import annotations

import pytest

from backend.app.agent_service import _route_context_block
from backend.app.models import (
    Coordinate,
    ItineraryRequest,
    OptimizeRequest,
    RouteContext,
    RouteContextSegment,
    RouteContextStop,
    RouteRequest,
)
from backend.app.order_optimizer import optimize_open_tour


START = Coordinate(latitude=30.2500, longitude=120.1500)
WAYPOINT = Coordinate(latitude=30.2500, longitude=120.1510)
END = Coordinate(latitude=30.2510, longitude=120.1510)
SOUTH = Coordinate(latitude=30.2510, longitude=120.1500)


def test_location_search_uses_scenic_catalog_metadata(tiny_service) -> None:
    result = tiny_service.search_locations("西溪湿地", limit=5)

    assert result.results
    first = result.results[0]
    assert "西溪湿地" in first.display_name
    assert first.suggested_stay_minutes == 180
    assert first.opening_hours == "08:00-17:30"
    assert all("江门" not in item.display_name for item in result.results)


def test_location_search_keeps_alias_metadata(tiny_service) -> None:
    result = tiny_service.search_locations("苏堤", limit=5)

    assert result.results
    first = result.results[0]
    assert first.display_name.split(",")[0] == "苏堤春晓"
    assert first.suggested_stay_minutes == 90


def test_route_uses_per_stop_stay_minutes(tiny_service) -> None:
    route = tiny_service.plan_route(
        RouteRequest(
            start=START,
            end=END,
            waypoints=[WAYPOINT],
            stay_minutes=[10, 25],
            search_radius_m=500,
        )
    )

    assert route.stay_minutes_by_stop == [10.0, 25.0]
    assert route.total_stay_minutes == 35.0
    assert route.total_duration_min == pytest.approx(
        route.estimated_duration_min + 35,
        abs=0.2,
    )


def test_manual_closed_loop_per_stop_stay_ignores_return(tiny_service) -> None:
    route = tiny_service.plan_route(
        RouteRequest(
            start=START,
            end=START,
            waypoints=[END],
            stay_minutes=[10, 0],
            search_radius_m=500,
        )
    )

    assert route.stay_minutes_by_stop == [10.0]
    assert route.total_stay_minutes == 10.0
    assert len(route.visited_points) == 2


def test_optimizer_permutes_per_stop_stays_with_order(tiny_service) -> None:
    result = optimize_open_tour(
        OptimizeRequest(
            start=START,
            start_name="起点",
            attractions=[WAYPOINT, END],
            attraction_names=["A", "B"],
            stay_minutes=[10, 25],
            search_radius_m=500,
        ),
        tiny_service,
    )

    assert result.total_stay_minutes == 35.0
    for item in result.algorithms:
        assert item.route.stay_minutes_by_stop == [
            [10, 25][index] for index in item.order
        ]
        assert item.route.total_stay_minutes == 35.0


def test_publish_uses_per_stop_stays_at_break_boundary(tiny_service) -> None:
    route = tiny_service.publish_itinerary(
        ItineraryRequest(
            points=[START, WAYPOINT, END, SOUTH],
            break_before_indexes=[2],
            stay_minutes=[5, 10, 15],
            search_radius_m=500,
        )
    )

    assert route.stay_minutes_by_stop == [5.0, 10.0, 15.0]
    assert route.total_stay_minutes == 30.0
    assert route.total_duration_min == pytest.approx(
        route.estimated_duration_min + 30,
        abs=0.2,
    )


def test_route_context_block_lists_per_stop_stays() -> None:
    context = RouteContext(
        distance_m=1200,
        estimated_duration_min=20,
        stay_minutes_per_stop=0,
        stay_minutes_by_stop=[30, 60],
        total_duration_min=110,
        network_type="walk",
        weight="length",
        closed_loop=False,
        source="planner",
        stops=[
            RouteContextStop(
                index=1,
                name="断桥残雪",
                latitude=30.26,
                longitude=120.14,
            ),
            RouteContextStop(
                index=2,
                name="苏堤春晓",
                latitude=30.24,
                longitude=120.13,
                stay_minutes=30,
            ),
            RouteContextStop(
                index=3,
                name="花港观鱼",
                latitude=30.23,
                longitude=120.13,
                stay_minutes=60,
            ),
        ],
        segments=[
            RouteContextSegment(index=0, distance_m=600, duration_min=10),
            RouteContextSegment(index=1, distance_m=600, duration_min=10),
        ],
    )

    text = _route_context_block(context)

    assert "各站停留" in text
    assert "苏堤春晓 30 分钟" in text
    assert "花港观鱼 60 分钟" in text
