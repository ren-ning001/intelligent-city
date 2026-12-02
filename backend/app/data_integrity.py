"""检查随项目分发的数据文件是否完整。

项目通过 Git LFS 保存 PBF、GraphML 和 GeoPackage。只检查 ``is_file()``
和文件大小无法区分“真实数据”和 133 字节的 LFS 指针，会导致健康检查
误报可用、接口把底层解析错误直接抛给用户。本模块统一提供轻量、可复用
的文件头检查，供健康检查、离线区域匹配和演示数据回退使用。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"
_GRAPHML_MARKER = b"<graphml"
_GPKG_MAGIC = b"SQLite format 3\x00"
_PBF_MARKERS = (b"OSMHeader", b"OSMData")

Validator = Callable[[Path], tuple[bool, str]]


def _read_head(path: Path, size: int = 8192) -> bytes:
    try:
        with path.open("rb") as file:
            return file.read(size)
    except OSError:
        return b""


def file_size(path: Path) -> int:
    try:
        return int(path.stat().st_size)
    except OSError:
        return 0


def is_lfs_pointer(path: Path) -> bool:
    """Git LFS 指针文件以固定的 version 行开头，且通常只有一百多字节。"""
    if not path.is_file() or file_size(path) > 1024:
        return False
    return _read_head(path, len(LFS_POINTER_PREFIX)).startswith(LFS_POINTER_PREFIX)


def _basic_check(path: Path, label: str) -> tuple[bool, str]:
    if not path.is_file():
        return False, f"{label}不存在：{path}"
    if is_lfs_pointer(path):
        return False, (
            f"{label}是 Git LFS 指针，尚未下载真实数据；"
            "请在仓库中执行 git lfs pull"
        )
    if file_size(path) == 0:
        return False, f"{label}为空：{path}"
    return True, ""


def validate_pbf(path: Path) -> tuple[bool, str]:
    ok, detail = _basic_check(path, "PBF 文件")
    if not ok:
        return ok, detail
    head = _read_head(path, 8192)
    if any(marker in head for marker in _PBF_MARKERS):
        return True, "PBF 文件头正常"
    return False, (
        f"PBF 文件头异常，可能未完整下载或已损坏：{path}"
    )


def validate_graphml(path: Path) -> tuple[bool, str]:
    ok, detail = _basic_check(path, "GraphML 文件")
    if not ok:
        return ok, detail
    if _GRAPHML_MARKER in _read_head(path):
        return True, "GraphML 文件头正常"
    return False, f"GraphML 文件头异常，可能已损坏：{path}"


def validate_gpkg(path: Path) -> tuple[bool, str]:
    ok, detail = _basic_check(path, "GeoPackage 文件")
    if not ok:
        return ok, detail
    if _read_head(path, len(_GPKG_MAGIC)).startswith(_GPKG_MAGIC):
        return True, "GeoPackage 文件头正常"
    return False, f"GeoPackage 文件头异常，可能已损坏：{path}"


def validate_csv(path: Path) -> tuple[bool, str]:
    ok, detail = _basic_check(path, "CSV 文件")
    if not ok:
        return ok, detail
    return True, "CSV 文件存在"


def describe_file(
    path: Path,
    validator: Validator,
    label: str,
) -> dict[str, Any]:
    ok, detail = validator(path)
    if not path.is_file():
        status = "missing"
    elif is_lfs_pointer(path):
        status = "lfs-pointer"
    elif file_size(path) == 0:
        status = "empty"
    elif ok:
        status = "ready"
    else:
        status = "invalid"
    return {
        "label": label,
        "path": str(path),
        "status": status,
        "detail": detail if detail else f"{label}可用",
        "size_bytes": file_size(path),
    }


_DEMO_REQUIRED_FILES: tuple[tuple[str, str, Validator], ...] = (
    ("graphml", "raw/osm_graph.graphml", validate_graphml),
    ("features_geopackage", "raw/osm_features.gpkg", validate_gpkg),
)
_DEMO_OPTIONAL_FILES: tuple[tuple[str, str, Validator], ...] = (
    ("network_geopackage", "processed/network.gpkg", validate_gpkg),
    ("poi_csv", "processed/poi_candidates.csv", validate_csv),
)


def demo_dataset_status(datasets_dir: Path) -> dict[str, Any]:
    """返回西湖演示数据包的整体状态。

    graphml 用于算路，features_geopackage 用于 POI 和地名索引；两者
    必须同时可用。network.gpkg 和 poi_candidates.csv 是辅助产物，
    缺失不影响运行时，但会一并报告。
    """
    manifest_path = datasets_dir / "processed" / "manifest.json"
    files: list[dict[str, Any]] = []
    if not manifest_path.is_file():
        return {
            "ready": False,
            "status": "missing",
            "detail": "缺少西湖演示数据清单 processed/manifest.json",
            "manifest": str(manifest_path),
            "files": files,
        }

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return {
            "ready": False,
            "status": "invalid",
            "detail": f"西湖演示数据清单无法读取：{error}",
            "manifest": str(manifest_path),
            "files": files,
        }

    configured = manifest.get("files")
    if not isinstance(configured, dict):
        configured = {}

    required_ok = True
    statuses: list[str] = []
    for name, default_path, validator in _DEMO_REQUIRED_FILES:
        relative = str(configured.get(name, default_path))
        record = describe_file(datasets_dir / relative, validator, name)
        record["name"] = name
        files.append(record)
        statuses.append(record["status"])
        if record["status"] != "ready":
            required_ok = False

    for name, default_path, validator in _DEMO_OPTIONAL_FILES:
        relative = str(configured.get(name, default_path))
        record = describe_file(datasets_dir / relative, validator, name)
        record["name"] = name
        files.append(record)
        statuses.append(record["status"])

    if required_ok:
        return {
            "ready": True,
            "status": "ready",
            "detail": "西湖演示数据完整",
            "manifest": str(manifest_path),
            "files": files,
        }

    if any(status in {"lfs-pointer", "empty"} for status in statuses):
        status = "placeholder"
        detail = (
            "西湖演示数据只有 Git LFS 指针或空文件；"
            "请执行 git lfs pull，或重新运行 Datasets/prepare_osm.py"
        )
    elif any(status == "missing" for status in statuses):
        status = "missing"
        detail = (
            "西湖演示数据文件缺失；"
            "请执行 git lfs pull，或重新运行 Datasets/prepare_osm.py"
        )
    else:
        status = "invalid"
        detail = (
            "西湖演示数据文件头异常；"
            "请重新运行 Datasets/prepare_osm.py"
        )
    return {
        "ready": False,
        "status": status,
        "detail": detail,
        "manifest": str(manifest_path),
        "files": files,
    }
