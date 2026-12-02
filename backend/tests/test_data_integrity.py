from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.data_integrity import (
    demo_dataset_status,
    is_lfs_pointer,
    validate_gpkg,
    validate_pbf,
)
from backend.app.main import app
from backend.app.models import Coordinate, PoiSearchRequest
from backend.app.offline_regions import OfflineRegionCatalog

PBF_HEADER = b"\x00\x00\x00\x0d\x0a\x07OSMHeader" + b"\x00" * 128
LFS_POINTER = (
    b"version https://git-lfs.github.com/spec/v1\n"
    b"oid sha256:38d469c92c52f4d1f2f5c3fe1fadf38281750d6ecbb526101bcb2e3c34023cb6\n"
    b"size 17897202\n"
)


def test_lfs_pointer_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "data.graphml"
    path.write_bytes(LFS_POINTER)

    assert is_lfs_pointer(path)
    ok, detail = validate_pbf(path)
    assert not ok
    assert "git lfs pull" in detail


def test_demo_status_marks_lfs_placeholders(tmp_path: Path) -> None:
    datasets = tmp_path / "Datasets"
    (datasets / "processed").mkdir(parents=True)
    (datasets / "raw").mkdir(parents=True)
    (datasets / "raw" / "osm_graph.graphml").write_bytes(LFS_POINTER)
    (datasets / "raw" / "osm_features.gpkg").write_bytes(LFS_POINTER)
    (datasets / "processed" / "manifest.json").write_text(
        json.dumps(
            {
                "center_point": [30.2525, 120.1552],
                "radius_m": 5000,
                "files": {
                    "graphml": "raw/osm_graph.graphml",
                    "features_geopackage": "raw/osm_features.gpkg",
                },
            }
        ),
        encoding="utf-8",
    )

    status = demo_dataset_status(datasets)

    assert status["ready"] is False
    assert status["status"] == "placeholder"
    assert "git lfs pull" in status["detail"]
    required = [
        item
        for item in status["files"]
        if item["name"] in {"graphml", "features_geopackage"}
    ]
    assert {item["status"] for item in required} == {"lfs-pointer"}


def test_offline_region_rejects_placeholder_and_accepts_pbf_header(
    tmp_path: Path,
) -> None:
    regions = tmp_path / "regions"
    (regions / "valid").mkdir(parents=True)
    (regions / "valid" / "valid.osm.pbf").write_bytes(PBF_HEADER)
    (regions / "catalog.json").write_text(
        json.dumps(
            {
                "regions": [
                    {
                        "id": "valid",
                        "name": "测试区域",
                        "pbf": "valid/valid.osm.pbf",
                        "bounds": [120.0, 30.0, 121.0, 31.0],
                        "sample_center": [30.5, 120.5],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    catalog = OfflineRegionCatalog(regions)
    region = catalog.get("valid")

    assert region is not None
    assert region.available is True
    assert region.status["status"] == "ready"
    assert catalog.find(Coordinate(latitude=30.5, longitude=120.5), 1000)

    region.pbf_path.write_bytes(b"pbf")
    assert region.available is False
    assert region.status["status"] == "invalid"


def test_gpkg_header_validation(tmp_path: Path) -> None:
    path = tmp_path / "data.gpkg"
    path.write_bytes(b"SQLite format 3\x00" + b"\x00" * 64)

    ok, _ = validate_gpkg(path)
    assert ok

    path.write_bytes(LFS_POINTER)
    ok, detail = validate_gpkg(path)
    assert not ok
    assert "git lfs pull" in detail


def test_invalid_demo_cache_falls_back_to_online_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.app.config import Settings
    from backend.app.osm_service import OsmService

    datasets = tmp_path / "Datasets"
    (datasets / "processed").mkdir(parents=True)
    (datasets / "raw").mkdir(parents=True)
    (datasets / "raw" / "osm_graph.graphml").write_bytes(LFS_POINTER)
    (datasets / "raw" / "osm_features.gpkg").write_bytes(LFS_POINTER)
    (datasets / "processed" / "manifest.json").write_text(
        json.dumps(
            {
                "center_point": [30.2525, 120.1552],
                "radius_m": 5000,
                "files": {
                    "graphml": "raw/osm_graph.graphml",
                    "features_geopackage": "raw/osm_features.gpkg",
                },
            }
        ),
        encoding="utf-8",
    )
    settings = Settings(
        _env_file=None,
        datasets_dir=datasets,
        dsh_home=tmp_path / "dsh",
    )
    service = OsmService(settings)
    assert service._load_demo_location_index() == []

    def unavailable(*args, **kwargs):
        raise RuntimeError("在线数据源当前不可用")

    monkeypatch.setattr(service, "_run_overpass", unavailable)

    with pytest.raises(RuntimeError, match="在线数据源当前不可用"):
        service.search_pois(
            PoiSearchRequest(
                center=Coordinate(latitude=30.2525, longitude=120.1552),
                radius_m=1000,
            )
        )


def test_health_reports_data_and_agent_status() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert "data_ready" in payload
    assert "data_warnings" in payload
    assert "demo_cache" in payload
    assert "agent_ready" in payload
    assert "agent_checks" in payload
    assert "api_key" not in response.text
    assert "DEEPSEEK_API_KEY" not in response.text
    for region in payload["offline_regions"]:
        assert {"id", "name", "available", "status", "detail"} <= set(region)
