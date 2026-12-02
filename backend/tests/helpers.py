from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.data_integrity import demo_dataset_status


DATASETS_DIR = Path(__file__).resolve().parents[2] / "Datasets"


def demo_data_ready() -> bool:
    return bool(demo_dataset_status(DATASETS_DIR)["ready"])


requires_demo = pytest.mark.skipif(
    not demo_data_ready(),
    reason=(
        "需要完整的西湖演示数据；当前目录只有 Git LFS 指针。"
        "请执行 git lfs pull，或重新运行 Datasets/prepare_osm.py"
    ),
)
