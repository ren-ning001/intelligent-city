from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import networkx as nx
import osmnx as ox
import pytest
from shapely.geometry import LineString, Point

from backend.app.config import Settings
from backend.app.osm_service import OsmService


NODES: dict[int, tuple[float, float]] = {
    0: (120.1500, 30.2500),
    1: (120.1510, 30.2500),
    2: (120.1510, 30.2510),
    3: (120.1500, 30.2510),
}
EDGES = [
    (0, 1),
    (1, 2),
    (2, 3),
    (3, 0),
    (1, 0),
    (2, 1),
    (3, 2),
    (0, 3),
]


@pytest.fixture()
def tiny_datasets(tmp_path: Path) -> Path:
    """生成不依赖 Git LFS 的微型演示数据包。"""
    datasets = tmp_path / "Datasets"
    raw = datasets / "raw"
    processed = datasets / "processed"
    raw.mkdir(parents=True)
    processed.mkdir(parents=True)

    graph = nx.MultiDiGraph(crs="epsg:4326")
    for node, (x, y) in NODES.items():
        graph.add_node(node, x=x, y=y)
    for origin, destination in EDGES:
        graph.add_edge(
            origin,
            destination,
            length=100.0,
            geometry=LineString([NODES[origin], NODES[destination]]),
            highway="footway",
        )
    ox.save_graphml(graph, filepath=raw / "osm_graph.graphml")

    records = [
        {
            "osm_type": "node",
            "osm_id": "1",
            "name": "Tiny Attraction A",
            "tourism": "attraction",
            "geometry": Point(*NODES[0]),
        },
        {
            "osm_type": "node",
            "osm_id": "2",
            "name": "Tiny Attraction B",
            "tourism": "attraction",
            "geometry": Point(*NODES[1]),
        },
        {
            "osm_type": "node",
            "osm_id": "3",
            "name": "Tiny Museum",
            "tourism": "museum",
            "geometry": Point(*NODES[2]),
        },
        {
            "osm_type": "node",
            "osm_id": "4",
            "name": "Tiny Park",
            "leisure": "park",
            "geometry": Point(*NODES[3]),
        },
    ]
    frame = gpd.GeoDataFrame(records, geometry="geometry", crs="EPSG:4326")
    frame.to_file(
        raw / "osm_features.gpkg",
        layer="pois",
        driver="GPKG",
    )

    manifest = {
        "dataset_name": "tiny_test_dataset",
        "center_point": [30.2505, 120.1505],
        "radius_m": 2000,
        "network_type": "walk",
        "files": {
            "graphml": "raw/osm_graph.graphml",
            "features_geopackage": "raw/osm_features.gpkg",
        },
    }
    (processed / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return datasets


@pytest.fixture()
def tiny_service(tiny_datasets: Path) -> OsmService:
    settings = Settings(
        _env_file=None,
        datasets_dir=tiny_datasets,
        dsh_home=tiny_datasets / "dsh",
    )
    return OsmService(settings)
