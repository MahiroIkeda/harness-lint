"""テスト共通の準備。"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from hypothesis import settings

from .support import EXAMPLE

# 性質ベースのテスト（test_properties.py）の設定。
# CI では Hypothesis が自動で「ci」の設定を使う（毎回同じ入力を試す。時間制限なし）。
# 手元では入力を毎回変えて試す。遅い PC でも1件ごとの時間制限で落ちないよう、制限だけ外す。
settings.register_profile("dev", deadline=None)
if not os.environ.get("CI"):
    settings.load_profile("dev")


@pytest.fixture
def library(tmp_path: Path) -> Path:
    """検査にすべて合格するサンプル（examples/library）の写し。テストごとに壊して使う。

    教訓はテストごとに登録するので、サンプルに付いている教訓は外しておく。
    """
    target = tmp_path / "library"
    shutil.copytree(EXAMPLE, target)
    (target / "harness" / "wisdom.jsonl").unlink()
    return target
