from __future__ import annotations

import pytest

from backend.app.models import (
    Coordinate,
    GeocodeResult,
    ItineraryRequest,
    OptimizeRequest,
    PoiSearchRequest,
    RouteRequest,
)
from backend.app.order_optimizer import optimize_open_tour


def test_tiny_demo_pois_use_demo_cache(tiny_service) -> None:
    result = tiny_service.search_pois(
        PoiSearchRequest(
            center=Coordinate(latitude=30.2505, longitude=120.1505),
            radius_m=500,
            categories=["attraction"],
            limit=10,
        )
    )

    assert result.source == "demo-cache"
    assert result.total == 2
    assert {poi.name for poi in result.pois} == {
        "Tiny Attraction A",
        "Tiny Attraction B",
    }


def test_tiny_graph_plans_real_route_geometry(tiny_service) -> None:
    result = tiny_service.plan_route(
        RouteRequest(
            start=Coordinate(latitude=30.2500, longitude=120.1500),
            end=Coordinate(latitude=30.2510, longitude=120.1510),
            search_radius_m=500,
        )
    )

    assert result.distance_m == 200.0
    assert result.geometry["type"] == "LineString"
    assert len(result.geometry["coordinates"]) == 3
    assert len(result.segments) == 1
    assert result.segments[0]["distance_m"] == 200.0
    assert result.estimated_duration_min > 0


def test_closed_loop_coverage_uses_unique_points(tiny_service, monkeypatch) -> None:
    start = Coordinate(latitude=30.2500, longitude=120.1500)
    waypoint = Coordinate(latitude=30.2510, longitude=120.1510)
    calls: list[dict] = []
    original = tiny_service.ensure_network

    def recording(center, radius_m, network_type, coverage_points=None):
        calls.append(
            {
                "center": (center.latitude, center.longitude),
                "radius_m": radius_m,
                "coverage": [
                    (point.latitude, point.longitude)
                    for point in coverage_points or []
                ],
            }
        )
        return original(
            center,
            radius_m,
            network_type,
            coverage_points=coverage_points,
        )

    monkeypatch.setattr(tiny_service, "ensure_network", recording)
    result = tiny_service.plan_route(
        RouteRequest(
            start=start,
            end=start,
            waypoints=[waypoint],
            closed_loop=True,
            search_radius_m=500,
        )
    )

    assert result.closed_loop is True
    assert result.total_stay_minutes == 0.0
    assert len(calls) == 1
    assert calls[0]["coverage"] == [
        (start.latitude, start.longitude),
        (waypoint.latitude, waypoint.longitude),
    ]
    assert calls[0]["center"] == pytest.approx((30.2505, 120.1505))


def test_manual_closed_loop_does_not_count_start_as_extra_stay(tiny_service) -> None:
    start = Coordinate(latitude=30.2500, longitude=120.1500)
    waypoint = Coordinate(latitude=30.2510, longitude=120.1510)

    result = tiny_service.plan_route(
        RouteRequest(
            start=start,
            end=start,
            waypoints=[waypoint],
            stay_minutes_per_stop=10,
            search_radius_m=500,
        )
    )

    assert result.closed_loop is False
    assert len(result.visited_points) == 2
    assert result.total_stay_minutes == 10.0
    assert result.total_duration_min == pytest.approx(
        result.estimated_duration_min + 10,
        abs=0.2,
    )


def test_tiny_demo_location_index_is_usable(tiny_service) -> None:
    result = tiny_service.search_locations("Tiny Attraction A", limit=5)

    assert result.results
    assert result.results[0].display_name == "Tiny Attraction A"
    assert result.results[0].latitude == pytest.approx(30.25)
    assert result.results[0].longitude == pytest.approx(120.15)


def test_location_search_merges_near_duplicate_names(tiny_service, monkeypatch) -> None:
    first = GeocodeResult(
        query="测试同名景点",
        display_name="测试同名景点",
        latitude=30.2300,
        longitude=120.1400,
    )
    second = GeocodeResult(
        query="测试同名景点",
        display_name="测试同名景点",
        latitude=30.2320,
        longitude=120.1420,
    )
    monkeypatch.setattr(
        tiny_service,
        "_search_demo_locations",
        lambda query, limit: [first, second],
    )
    monkeypatch.setattr(
        tiny_service,
        "_search_offline_locations",
        lambda query, limit: [],
    )

    result = tiny_service.search_locations("测试同名景点", limit=5)

    assert [item.display_name for item in result.results] == ["测试同名景点"]
    assert result.results[0].latitude == pytest.approx(30.2300)


def test_tiny_graph_order_optimizer_runs_all_algorithms(tiny_service) -> None:
    result = optimize_open_tour(
        OptimizeRequest(
            start=Coordinate(latitude=30.2500, longitude=120.1500),
            start_name="Tiny Start",
            attractions=[
                Coordinate(latitude=30.2500, longitude=120.1510),
                Coordinate(latitude=30.2510, longitude=120.1510),
            ],
            attraction_names=["Tiny Attraction B", "Tiny Museum"],
            search_radius_m=500,
        ),
        tiny_service,
    )

    assert result.cache_hit is False
    assert len(result.algorithms) == 4
    assert {item.algorithm for item in result.algorithms} == {
        "given_order",
        "nearest_neighbor",
        "nearest_neighbor_2opt",
        "held_karp",
    }
    assert all(item.route.distance_m > 0 for item in result.algorithms)
    assert result.component is not None
    assert result.component.strongly_connected is True


def test_tiny_graph_stay_time_and_budget(tiny_service) -> None:
    within = tiny_service.plan_route(
        RouteRequest(
            start=Coordinate(latitude=30.2500, longitude=120.1500),
            end=Coordinate(latitude=30.2510, longitude=120.1510),
            stay_minutes_per_stop=30,
            max_duration_min=40,
            search_radius_m=500,
        )
    )

    assert within.total_stay_minutes == 30.0
    assert within.total_duration_min == pytest.approx(
        within.estimated_duration_min + 30,
        abs=0.2,
    )
    assert within.within_budget is True
    assert within.over_budget_min == 0.0

    over = tiny_service.plan_route(
        RouteRequest(
            start=Coordinate(latitude=30.2500, longitude=120.1500),
            end=Coordinate(latitude=30.2510, longitude=120.1510),
            stay_minutes_per_stop=30,
            max_duration_min=10,
            search_radius_m=500,
        )
    )

    assert over.within_budget is False
    assert over.over_budget_min == pytest.approx(
        over.total_duration_min - 10,
        abs=0.2,
    )


def test_tiny_graph_stay_and_budget_in_optimizer(tiny_service) -> None:
    result = optimize_open_tour(
        OptimizeRequest(
            start=Coordinate(latitude=30.2500, longitude=120.1500),
            start_name="Tiny Start",
            attractions=[
                Coordinate(latitude=30.2500, longitude=120.1510),
                Coordinate(latitude=30.2510, longitude=120.1510),
            ],
            attraction_names=["Tiny Attraction B", "Tiny Museum"],
            stay_minutes_per_stop=20,
            max_duration_min=30,
            search_radius_m=500,
        ),
        tiny_service,
    )

    assert result.stay_minutes_per_stop == 20.0
    assert result.total_stay_minutes == 40.0
    assert result.within_budget is False
    for item in result.algorithms:
        assert item.stay_minutes == 40.0
        assert item.total_duration_min == pytest.approx(
            item.cost_s / 60 + 40,
            abs=0.3,
        )
        assert item.within_budget is False
        assert item.over_budget_min > 0


def test_tiny_graph_publish_counts_stay_at_break_boundaries(tiny_service) -> None:
    result = tiny_service.publish_itinerary(
        ItineraryRequest(
            points=[
                Coordinate(latitude=30.2500, longitude=120.1500),
                Coordinate(latitude=30.2500, longitude=120.1510),
                Coordinate(latitude=30.2510, longitude=120.1510),
                Coordinate(latitude=30.2510, longitude=120.1500),
            ],
            break_before_indexes=[2],
            stay_minutes_per_stop=10,
            max_duration_min=30,
            search_radius_m=500,
        )
    )

    assert result.total_stay_minutes == 30.0
    assert result.total_duration_min == pytest.approx(
        result.estimated_duration_min + 30,
        abs=0.2,
    )
    assert result.within_budget is False
    assert result.over_budget_min > 0
    assert result.geometry["type"] == "MultiLineString"
