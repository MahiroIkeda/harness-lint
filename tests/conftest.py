"""テスト共通の準備。"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from .support import EXAMPLE


@pytest.fixture
def library(tmp_path: Path) -> Path:
    """検査にすべて合格するサンプル（examples/library）の写し。テストごとに壊して使う。"""
    target = tmp_path / "library"
    shutil.copytree(EXAMPLE, target)
    return target
