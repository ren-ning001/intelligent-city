"""Sun-aware walking route analysis.

This module is intentionally additive. It reads the existing OSM graph through
OsmService and never mutates the graph or the legacy planning route.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import networkx as nx
from pyproj import CRS, Transformer
from shapely import affinity
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiPolygon,
    Point,
    Polygon,
    mapping,
    shape,
)
from shapely.ops import transform, unary_union

from .models import Coordinate, RouteRequest, RouteResult
from .shade_models import (
    ShadePlanResult,
    ShadeRouteMetrics,
    ShadeRouteRequest,
    SolarPosition,
)


LOCAL_TZ = ZoneInfo("Asia/Shanghai")
SHADE_VERSION = 1
SPEED_PROFILE_ID = "highway-speed-v1"
DEFAULT_BUILDING_HEIGHT_M = 10.0
DEFAULT_BUILDING_LEVEL_M = 3.2
MAX_SHADOW_LENGTH_M = 90.0
MAX_BUILDING_QUERY_RADIUS_M = 5000
SHADE_PENALTIES = (1.0, 3.0, 6.0, 10.0)


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def _haversine_m(first: Coordinate, second: Coordinate) -> float:
    radius = 6_371_009.0
    lat1 = math.radians(first.latitude)
    lat2 = math.radians(second.latitude)
    d_lat = lat2 - lat1
    d_lon = math.radians(second.longitude - first.longitude)
    value = (
        math.sin(d_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(value))


def _unique_points(points: list[Coordinate]) -> list[Coordinate]:
    unique: list[Coordinate] = []
    for point in points:
        if all(_haversine_m(point, item) > 0.01 for item in unique):
            unique.append(point)
    return unique


def _local_moment(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(LOCAL_TZ).replace(second=0, microsecond=0)
    if value.tzinfo is None:
        return value.replace(tzinfo=LOCAL_TZ)
    return value.astimezone(LOCAL_TZ)


def solar_position(
    moment: datetime,
    latitude: float,
    longitude: float,
) -> SolarPosition:
    """Return a compact NOAA-style solar position for the requested instant."""
    local = _local_moment(moment)
    day = local.timetuple().tm_yday
    fractional_year = 2 * math.pi / 365.0 * (day - 1 + (local.hour - 12) / 24.0)

    equation_of_time = 229.18 * (
        0.000075
        + 0.001868 * math.cos(fractional_year)
        - 0.032077 * math.sin(fractional_year)
        - 0.014615 * math.cos(2 * fractional_year)
        - 0.040849 * math.sin(2 * fractional_year)
    )
    declination = (
        0.006918
        - 0.399912 * math.cos(fractional_year)
        + 0.070257 * math.sin(fractional_year)
        - 0.006758 * math.cos(2 * fractional_year)
        + 0.000907 * math.sin(2 * fractional_year)
        - 0.002697 * math.cos(3 * fractional_year)
        + 0.00148 * math.sin(3 * fractional_year)
    )

    offset = local.utcoffset()
    timezone_hours = (offset.total_seconds() / 3600.0) if offset else 8.0
    clock_minutes = local.hour * 60 + local.minute + local.second / 60.0
    true_solar_minutes = (
        clock_minutes + equation_of_time + 4.0 * longitude - 60.0 * timezone_hours
    ) % 1440.0
    hour_angle = math.radians(true_solar_minutes / 4.0 - 180.0)
    latitude_rad = math.radians(latitude)

    cosine_zenith = (
        math.sin(latitude_rad) * math.sin(declination)
        + math.cos(latitude_rad) * math.cos(declination) * math.cos(hour_angle)
    )
    cosine_zenith = _clamp(cosine_zenith, -1.0, 1.0)
    altitude = math.asin(cosine_zenith)
    azimuth = math.atan2(
        math.sin(hour_angle),
        math.cos(hour_angle) * math.sin(latitude_rad)
        - math.tan(declination) * math.cos(latitude_rad),
    )
    azimuth_deg = (math.degrees(azimuth) + 180.0) % 360.0
    altitude_deg = math.degrees(altitude)
    return SolarPosition(
        local_datetime=local,
        timezone="Asia/Shanghai",
        altitude_deg=round(altitude_deg, 3),
        azimuth_deg=round(azimuth_deg, 3),
        is_daylight=altitude_deg > 0.0,
    )


def _utm_crs(latitude: float, longitude: float) -> CRS:
    zone = int((longitude + 180.0) // 6.0) + 1
    epsg = (32600 if latitude >= 0 else 32700) + zone
    return CRS.from_epsg(epsg)


def _to_local_transformer(latitude: float, longitude: float) -> Transformer:
    return Transformer.from_crs(
        "EPSG:4326",
        _utm_crs(latitude, longitude),
        always_xy=True,
    )


def _transform_geometry(geometry, transformer: Transformer):
    return transform(transformer.transform, geometry)


def parse_building_height(properties: dict[str, Any]) -> float:
    raw_height = properties.get("height")
    if raw_height is not None:
        text = str(raw_height).strip().lower().replace(",", ".")
        numeric = ""
        for character in text:
            if character.isdigit() or character in ".-":
                numeric += character
            elif numeric:
                break
        try:
            height = float(numeric)
            if "ft" in text or "feet" in text:
                height *= 0.3048
            if math.isfinite(height) and 2.0 <= height <= 300.0:
                return height
        except ValueError:
            pass

    for key in ("building:levels", "building:levels:underground"):
        if key == "building:levels:underground":
            continue
        raw_levels = properties.get(key)
        try:
            levels = float(str(raw_levels).split(";")[0])
            if math.isfinite(levels) and 1.0 <= levels <= 100.0:
                return levels * DEFAULT_BUILDING_LEVEL_M
        except (TypeError, ValueError):
            continue
    return DEFAULT_BUILDING_HEIGHT_M


def building_shadow(
    footprint: Polygon,
    height_m: float,
    solar: SolarPosition,
) -> Polygon | None:
    if not solar.is_daylight or footprint.is_empty:
        return None
    altitude = math.radians(max(solar.altitude_deg, 2.0))
    azimuth = math.radians(solar.azimuth_deg)
    shadow_length = min(MAX_SHADOW_LENGTH_M, height_m / math.tan(altitude))
    dx = -shadow_length * math.sin(azimuth)
    dy = -shadow_length * math.cos(azimuth)
    translated = affinity.translate(footprint, xoff=dx, yoff=dy)
    shadow = unary_union([footprint, translated]).convex_hull
    if shadow.is_empty or shadow.area < 1.0:
        return None
    return shadow


def _polygon_parts(geometry) -> Iterable[Polygon]:
    if geometry is None or geometry.is_empty:
        return
    if isinstance(geometry, Polygon):
        yield geometry
        return
    if isinstance(geometry, MultiPolygon):
        yield from geometry.geoms
        return
    if isinstance(geometry, GeometryCollection):
        for part in geometry.geoms:
            yield from _polygon_parts(part)


def _sample_line_shade(
    line: LineString,
    shade_union,
    sample_interval_m: float,
) -> float:
    if line.is_empty or line.length <= 0.01:
        return 1.0 if shade_union.covers(line.centroid) else 0.0
    sample_count = max(2, math.ceil(line.length / sample_interval_m) + 1)
    shaded = 0
    for index in range(sample_count):
        distance = line.length * index / (sample_count - 1)
        if shade_union.covers(line.interpolate(distance)):
            shaded += 1
    return shaded / sample_count


def _edge_geometry(graph, first, second, edge: dict[str, Any]) -> LineString:
    geometry = edge.get("geometry")
    if geometry is not None:
        coordinates = list(geometry.coords)
        first_xy = (
            float(graph.nodes[first]["x"]),
            float(graph.nodes[first]["y"]),
        )
        forward_error = (
            (coordinates[0][0] - first_xy[0]) ** 2
            + (coordinates[0][1] - first_xy[1]) ** 2
        )
        reverse_error = (
            (coordinates[-1][0] - first_xy[0]) ** 2
            + (coordinates[-1][1] - first_xy[1]) ** 2
        )
        if reverse_error < forward_error:
            coordinates.reverse()
        return LineString(coordinates)
    return LineString(
        [
            (
                float(graph.nodes[first]["x"]),
                float(graph.nodes[first]["y"]),
            ),
            (
                float(graph.nodes[second]["x"]),
                float(graph.nodes[second]["y"]),
            ),
        ]
    )


def _edge_base_weight(edge: dict[str, Any], weight: str) -> float:
    if weight == "time":
        value = edge.get("travel_time_s")
        if value is None:
            length = float(edge.get("length", 0.0))
            speed = float(edge.get("speed_kmh") or 4.8)
            value = length / (speed / 3.6) if length > 0 else 0.0
        return max(0.0, float(value))
    return max(0.0, float(edge.get("length", 0.0)))


def _edge_travel_seconds(edge: dict[str, Any]) -> float:
    value = edge.get("travel_time_s")
    if value is not None:
        return max(0.0, float(value))
    length = float(edge.get("length", 0.0))
    speed = float(edge.get("speed_kmh") or 4.8)
    return length / (speed / 3.6) if speed > 0 else 0.0


def _routing_graph(
    graph,
    shade_union,
    transformer: Transformer,
    request: ShadeRouteRequest,
    penalty: float,
) -> tuple[nx.DiGraph, dict[tuple[Any, Any], dict[str, Any]]]:
    routing = nx.DiGraph()
    routing.add_nodes_from(graph.nodes(data=True))
    selected_edges: dict[tuple[Any, Any], dict[str, Any]] = {}

    for first, second, key, edge in graph.edges(keys=True, data=True):
        line_wgs84 = _edge_geometry(graph, first, second, edge)
        line_local = _transform_geometry(line_wgs84, transformer)
        shade = _sample_line_shade(
            line_local,
            shade_union,
            request.sample_interval_m,
        )
        base = _edge_base_weight(edge, request.weight)
        shade_weight = base * (1.0 + penalty * (1.0 - shade))
        existing = selected_edges.get((first, second))
        if existing is None or shade_weight < float(existing["shade_weight"]):
            selected = dict(edge)
            selected["_geometry"] = line_wgs84
            selected["_shade_fraction"] = shade
            selected["_base_weight"] = base
            selected["shade_weight"] = shade_weight
            selected_edges[(first, second)] = selected

    for (first, second), edge in selected_edges.items():
        routing.add_edge(first, second, **edge)
    return routing, selected_edges


def _route_from_graph(
    service,
    graph,
    routing: nx.DiGraph,
    request: ShadeRouteRequest,
) -> RouteResult:
    points = [request.start, *request.waypoints, request.end]
    coverage_points = _unique_points(points)
    nodes = [
        int(node)
        for node in _nearest_nodes(
            graph,
            [point.longitude for point in points],
            [point.latitude for point in points],
        )
    ]

    all_coordinates: list[list[float]] = []
    segments: list[dict[str, Any]] = []
    total_distance = 0.0
    total_time_s = 0.0
    for index, (origin, destination) in enumerate(
        zip(nodes[:-1], nodes[1:], strict=True)
    ):
        try:
            path = nx.shortest_path(
                routing,
                origin,
                destination,
                weight="shade_weight",
            )
        except nx.NetworkXNoPath as error:
            raise ValueError(
                f"阴凉路线第{index + 1}段没有可达路径，请缩小范围或取消阴凉优先"
            ) from error
        segment_coordinates: list[list[float]] = []
        segment_distance = 0.0
        segment_time_s = 0.0
        for first, second in zip(path[:-1], path[1:], strict=True):
            edge = routing.edges[first, second]
            line: LineString = edge["_geometry"]
            coordinates = [[float(x), float(y)] for x, y in line.coords]
            if segment_coordinates and coordinates:
                coordinates = coordinates[1:]
            segment_coordinates.extend(coordinates)
            segment_distance += float(edge.get("length", 0.0))
            segment_time_s += _edge_travel_seconds(edge)
        if all_coordinates and segment_coordinates:
            segment_coordinates = segment_coordinates[1:]
        all_coordinates.extend(segment_coordinates)
        total_distance += segment_distance
        total_time_s += segment_time_s
        segments.append(
            {
                "index": index,
                "distance_m": round(segment_distance, 1),
                "duration_min": round(segment_time_s / 60.0, 2),
                "from": points[index].model_dump(),
                "to": points[index + 1].model_dump(),
            }
        )

    duration_min = (
        total_time_s / 60.0
        if total_time_s > 0
        else total_distance / 1000.0 / 4.8 * 60.0
    )
    stay_minutes = _resolve_stay_minutes(
        request.stay_minutes,
        request.stay_minutes_per_stop,
        len(points) - 1,
    )
    visited_points = points
    if (
        len(points) >= 2
        and _haversine_m(points[0], points[-1]) < 0.01
    ):
        visited_points = points[:-1]
    total_stay = round(sum(stay_minutes), 1)
    total_duration = round(duration_min + total_stay, 1)
    within_budget = (
        None
        if request.max_duration_min is None
        else total_duration <= request.max_duration_min + 1e-6
    )
    over_budget = (
        round(max(0.0, total_duration - request.max_duration_min), 1)
        if request.max_duration_min is not None
        else 0.0
    )
    return RouteResult(
        distance_m=round(total_distance, 1),
        estimated_duration_min=round(duration_min, 1),
        stay_minutes_per_stop=request.stay_minutes_per_stop,
        stay_minutes_by_stop=stay_minutes,
        total_stay_minutes=total_stay,
        total_duration_min=total_duration,
        max_duration_min=request.max_duration_min,
        within_budget=within_budget,
        over_budget_min=over_budget,
        network_type=request.network_type,
        weight=request.weight,
        closed_loop=request.closed_loop,
        speed_profile=SPEED_PROFILE_ID,
        visited_points=visited_points,
        geometry={"type": "LineString", "coordinates": all_coordinates},
        segments=segments,
        transfers=[],
    )


def _nearest_nodes(graph, xs: list[float], ys: list[float]) -> list[int]:
    import osmnx as ox

    return [
        int(node)
        for node in ox.nearest_nodes(graph, X=xs, Y=ys)
    ]


def _resolve_stay_minutes(
    values: list[float] | None,
    per_stop: float,
    count: int,
) -> list[float]:
    if values is not None:
        return [round(float(value), 1) for value in values]
    return [round(float(per_stop), 1) for _ in range(count)]


def _route_line_wgs84(route: RouteResult) -> list[LineString]:
    geometry = route.geometry
    coordinates = geometry.get("coordinates", [])
    if geometry.get("type") == "MultiLineString":
        return [
            LineString(item)
            for item in coordinates
            if isinstance(item, list) and len(item) >= 2
        ]
    if geometry.get("type") == "LineString" and len(coordinates) >= 2:
        return [LineString(coordinates)]
    return []


def _route_metrics(
    route: RouteResult,
    transformer: Transformer,
    shade_union,
    sample_interval_m: float,
) -> ShadeRouteMetrics:
    lines = _route_line_wgs84(route)
    local_lines = [_transform_geometry(line, transformer) for line in lines]
    total_length = sum(max(line.length, 0.0) for line in local_lines)
    if total_length <= 0.0:
        coverage = 0.0
    else:
        weighted = 0.0
        for local in local_lines:
            ratio = _sample_line_shade(local, shade_union, sample_interval_m)
            weighted += ratio * local.length
        coverage = weighted / total_length if total_length else 0.0
    shaded_distance = route.distance_m * coverage
    return ShadeRouteMetrics(
        distance_m=round(route.distance_m, 1),
        duration_min=round(route.estimated_duration_min, 1),
        shade_coverage_percent=round(coverage * 100.0, 1),
        shaded_distance_m=round(shaded_distance, 1),
        sunlit_distance_m=round(max(0.0, route.distance_m - shaded_distance), 1),
    )


def _detour_percent(baseline: RouteResult, candidate: RouteResult) -> float:
    if baseline.distance_m <= 1e-6:
        return 0.0
    return (candidate.distance_m - baseline.distance_m) / baseline.distance_m * 100.0


def _building_cache_path(
    datasets_dir: Path,
    center: Coordinate,
    radius_m: int,
) -> Path:
    payload = {
        "shade_version": SHADE_VERSION,
        "latitude": round(center.latitude, 5),
        "longitude": round(center.longitude, 5),
        "radius_m": radius_m,
    }
    key = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode("utf-8")
    ).hexdigest()[:20]
    return datasets_dir / "runtime" / "shade" / f"{key}.json"


def _load_cached_buildings(path: Path) -> list[tuple[Polygon, float]]:
    if not path.is_file():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    buildings: list[tuple[Polygon, float]] = []
    for feature in payload.get("features", []):
        geometry = shape(feature.get("geometry"))
        height = float(feature.get("properties", {}).get("height_m", 10.0))
        for polygon in _polygon_parts(geometry):
            buildings.append((polygon, height))
    return buildings


def _save_building_cache(
    path: Path,
    buildings: list[tuple[Polygon, float]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    features = [
        {
            "type": "Feature",
            "properties": {
                "height_m": round(height, 2),
                "height_source": "osm-or-default",
            },
            "geometry": mapping(polygon),
        }
        for polygon, height in buildings
    ]
    path.write_text(
        json.dumps(
            {
                "shade_version": SHADE_VERSION,
                "attribution": "© OpenStreetMap contributors",
                "features": features,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _load_offline_buildings(
    service,
    center: Coordinate,
    radius_m: int,
) -> list[tuple[Polygon, float]] | None:
    region = service.offline_regions.find(center, radius_m)
    if region is None:
        return None
    try:
        osm_class = service._pyrosm_class()
        osm = osm_class(
            str(region.pbf_path),
            bounding_box=service._query_bounds(center, radius_m),
            keep_metadata=False,
            engine="out_of_core",
        )
        frame = osm.get_buildings()
    except Exception:
        return None
    if frame is None or frame.empty:
        return []
    buildings: list[tuple[Polygon, float]] = []
    for _, row in frame.iterrows():
        for polygon in _polygon_parts(row.geometry):
            properties = {
                key: row.get(key)
                for key in ("height", "building:levels")
                if row.get(key) is not None
            }
            buildings.append((polygon, parse_building_height(properties)))
    return buildings


def _load_demo_buildings(
    service,
    center: Coordinate,
    radius_m: int,
) -> list[tuple[Polygon, float]] | None:
    path = service.datasets_dir / "raw" / "osm_features.gpkg"
    if not path.is_file():
        return None
    try:
        import geopandas as gpd

        frame = gpd.read_file(path, layer="pois")
    except Exception:
        return None
    if frame.empty or "building" not in frame.columns:
        return None
    frame = frame[
        frame["building"].notna()
        & frame.geometry.notna()
        & ~frame.geometry.is_empty
        & frame.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
    ].copy()
    if frame.empty:
        return []
    try:
        projected = frame.to_crs(frame.estimate_utm_crs())
        center_point = gpd.GeoSeries(
            [Point(center.longitude, center.latitude)],
            crs="EPSG:4326",
        ).to_crs(projected.crs).iloc[0]
        frame = frame.loc[
            projected.geometry.distance(center_point) <= radius_m + 250.0
        ]
    except Exception:
        pass

    buildings: list[tuple[Polygon, float]] = []
    for _, row in frame.iterrows():
        for polygon in _polygon_parts(row.geometry):
            properties = {
                key: row.get(key)
                for key in ("height", "building:levels")
                if row.get(key) is not None
            }
            buildings.append((polygon, parse_building_height(properties)))
    return buildings


def _load_online_buildings(
    service,
    center: Coordinate,
    radius_m: int,
) -> list[tuple[Polygon, float]]:
    import osmnx as ox

    frame = service._run_overpass(
        lambda: ox.features_from_point(
            (center.latitude, center.longitude),
            tags={"building": True},
            dist=radius_m,
        ),
        "获取建筑轮廓",
    )
    buildings: list[tuple[Polygon, float]] = []
    if frame is None or frame.empty:
        return buildings
    for _, row in frame.iterrows():
        for polygon in _polygon_parts(row.geometry):
            buildings.append((polygon, parse_building_height(dict(row)) ))
    return buildings


def _load_buildings(
    service,
    center: Coordinate,
    radius_m: int,
) -> tuple[list[tuple[Polygon, float]], str, list[str]]:
    warnings: list[str] = []
    cache_path = _building_cache_path(service.datasets_dir, center, radius_m)
    cached = _load_cached_buildings(cache_path)
    if cached:
        return cached, "cache", warnings

    demo = _load_demo_buildings(service, center, radius_m)
    if demo is not None:
        _save_building_cache(cache_path, demo)
        return demo, "demo-cache", warnings

    offline = _load_offline_buildings(service, center, radius_m)
    if offline is not None:
        _save_building_cache(cache_path, offline)
        return offline, "offline-pbf", warnings

    try:
        online = _load_online_buildings(service, center, radius_m)
        _save_building_cache(cache_path, online)
        return online, "openstreetmap", warnings
    except Exception as error:
        warnings.append(f"建筑轮廓获取失败：{error}")
        return [], "openstreetmap", warnings


def _shadow_features(
    buildings: list[tuple[Polygon, float]],
    solar: SolarPosition,
    to_local: Transformer,
    to_wgs84: Transformer,
) -> tuple[list[Polygon], list[dict[str, Any]]]:
    local_shadows: list[Polygon] = []
    features: list[dict[str, Any]] = []
    for footprint, height in buildings:
        local = _transform_geometry(footprint, to_local)
        shadow = building_shadow(local, height, solar)
        if shadow is None:
            continue
        for polygon in _polygon_parts(shadow):
            local_shadows.append(polygon)
            wgs84 = _transform_geometry(polygon, to_wgs84)
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "kind": "building-shadow",
                        "height_m": round(height, 1),
                    },
                    "geometry": mapping(wgs84),
                }
            )
    return local_shadows, features


def _near_route_features(
    features: list[dict[str, Any]],
    route_lines: list[LineString],
    to_local: Transformer,
) -> list[dict[str, Any]]:
    local_lines = [_transform_geometry(line, to_local) for line in route_lines]
    if not local_lines:
        return []
    corridor = unary_union(local_lines).buffer(90.0)
    visible: list[dict[str, Any]] = []
    for feature in features:
        geometry = _transform_geometry(shape(feature["geometry"]), to_local)
        if geometry.intersects(corridor):
            visible.append(feature)
    return visible


class ShadeService:
    def __init__(self, service=None) -> None:
        if service is None:
            from .osm_service import get_osm_service

            service = get_osm_service()
        self.service = service
        self._lock = __import__("threading").Lock()

    def plan(self, request: ShadeRouteRequest) -> ShadePlanResult:
        started = time.perf_counter()
        points = [request.start, *request.waypoints, request.end]
        unique = _unique_points(points)
        center = Coordinate(
            latitude=sum(point.latitude for point in unique) / len(unique),
            longitude=sum(point.longitude for point in unique) / len(unique),
        )
        required_radius = max(
            _haversine_m(center, point) for point in unique
        ) + 750.0
        radius_m = max(float(request.search_radius_m), required_radius)
        if radius_m > self.service.settings.max_query_radius_m:
            raise ValueError(
                f"路线跨度需要约{radius_m:.0f}米查询半径，超过上限"
                f"{self.service.settings.max_query_radius_m}米"
            )

        graph, _ = self.service.ensure_network(
            center,
            math.ceil(radius_m),
            request.network_type,
            coverage_points=unique,
        )
        local_moment = _local_moment(request.local_datetime)
        sun = solar_position(
            local_moment,
            center.latitude,
            center.longitude,
        )
        if not sun.is_daylight:
            raise ValueError("所选时间太阳位于地平线以下，无法计算日照阴影")

        to_local = _to_local_transformer(center.latitude, center.longitude)
        to_wgs84 = Transformer.from_crs(
            to_local.target_crs,
            "EPSG:4326",
            always_xy=True,
        )
        point_span_m = max(
            _haversine_m(center, point) for point in unique
        )
        building_radius = min(
            MAX_BUILDING_QUERY_RADIUS_M,
            max(800, int(math.ceil(point_span_m + 300.0))),
        )
        buildings, source, warnings = _load_buildings(
            self.service,
            center,
            building_radius,
        )
        if not buildings:
            warnings.append(
                "当前区域没有可用建筑轮廓，阴凉覆盖率无法可靠计算；已保留原路线。"
            )

        shadows, shadow_features = _shadow_features(
            buildings,
            sun,
            to_local,
            to_wgs84,
        )
        shade_union = unary_union(shadows) if shadows else GeometryCollection()

        baseline_request = RouteRequest(
            start=request.start,
            end=request.end,
            waypoints=request.waypoints,
            network_type=request.network_type,
            weight=request.weight,
            closed_loop=request.closed_loop,
            stay_minutes_per_stop=request.stay_minutes_per_stop,
            stay_minutes=request.stay_minutes,
            max_duration_min=request.max_duration_min,
            search_radius_m=request.search_radius_m,
        )
        baseline_route = self.service.plan_route(baseline_request)
        baseline_metrics = _route_metrics(
            baseline_route,
            to_local,
            shade_union,
            request.sample_interval_m,
        )

        candidates: list[tuple[float, RouteResult, ShadeRouteMetrics]] = []
        for penalty in SHADE_PENALTIES:
            routing, _ = _routing_graph(
                graph,
                shade_union,
                to_local,
                request,
                penalty,
            )
            routed = _route_from_graph(
                self.service,
                graph,
                routing,
                request,
            )
            metrics = _route_metrics(
                routed,
                to_local,
                shade_union,
                request.sample_interval_m,
            )
            candidates.append((penalty, routed, metrics))

        within_budget = [
            item
            for item in candidates
            if _detour_percent(baseline_route, item[1])
            <= request.max_detour_percent + 1e-6
        ]
        pool = within_budget or candidates
        selected_penalty, shaded_route, shaded_metrics = max(
            pool,
            key=lambda item: (
                item[2].shade_coverage_percent,
                -item[1].distance_m,
            ),
        )
        if not within_budget:
            warnings.append(
                "在给定绕行上限内没有找到更阴凉的可行路线，已选择最小代价候选。"
            )
        if shaded_metrics.shade_coverage_percent <= baseline_metrics.shade_coverage_percent + 0.1:
            selected_penalty, shaded_route, shaded_metrics = (
                min(SHADE_PENALTIES),
                baseline_route,
                baseline_metrics,
            )
            warnings.append(
                "该时段建筑阴影没有形成明显替代路线，阴凉路线与原路线基本一致。"
            )

        route_lines = [
            *_route_line_wgs84(baseline_route),
            *_route_line_wgs84(shaded_route),
        ]
        visible_features = _near_route_features(
            shadow_features,
            route_lines,
            to_local,
        )
        distance_delta = shaded_route.distance_m - baseline_route.distance_m
        return ShadePlanResult(
            baseline_route=baseline_route,
            shaded_route=shaded_route,
            shade_areas={
                "type": "FeatureCollection",
                "features": visible_features,
            },
            solar=sun,
            baseline_metrics=baseline_metrics,
            shaded_metrics=shaded_metrics,
            distance_delta_m=round(distance_delta, 1),
            distance_delta_percent=round(
                _detour_percent(baseline_route, shaded_route),
                1,
            ),
            duration_delta_min=round(
                shaded_route.estimated_duration_min
                - baseline_route.estimated_duration_min,
                1,
            ),
            max_detour_percent=request.max_detour_percent,
            selected_penalty=selected_penalty,
            building_count=len(buildings),
            shade_polygon_count=len(visible_features),
            source=source,
            warnings=warnings,
        )


_SHADE_SERVICE: ShadeService | None = None


def get_shade_service() -> ShadeService:
    global _SHADE_SERVICE
    if _SHADE_SERVICE is None:
        _SHADE_SERVICE = ShadeService()
    return _SHADE_SERVICE
