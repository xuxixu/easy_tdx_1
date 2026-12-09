"""全局测试夹具。

- 默认关闭回测任务的 SQLite 持久化（``EASY_TDX_NO_TASK_DB=1``）：
  大量单测直接实例化 ``BacktestTaskRunner``，若不关闭会写真实的
  ``~/.easy_tdx/tasks.db`` 污染用户数据。task_store 专属测试通过
  ``monkeypatch.delenv`` + ``EASY_TDX_CONFIG_DIR`` 指向 ``tmp_path``
  显式重新开启（见 ``test_task_store.py``）。
"""

from __future__ import annotations

import os
import shutil
import tempfile

#: 本次测试会话专用的配置目录；不覆盖用户真实的 ~/.easy_tdx。
_TEST_CONFIG_DIR = ""


def pytest_configure() -> None:
    global _TEST_CONFIG_DIR
    _TEST_CONFIG_DIR = tempfile.mkdtemp(prefix="easy_tdx-test-config-")
    os.environ["EASY_TDX_CONFIG_DIR"] = _TEST_CONFIG_DIR
    os.environ.setdefault("EASY_TDX_NO_TASK_DB", "1")
    # 测试里每个 TestClient 都会进 lifespan；雷达重建默认开启且快照过期时会
    # 立刻抓 291 只美股日线，多个测试并发重建会拖死全量套件。统一关闭后台重建，
    # 专属用例通过显式 enabled=True 覆盖。
    os.environ.setdefault("EASY_TDX_RADAR_REBUILD", "0")


def pytest_unconfigure(config) -> None:  # noqa: ANN001, ARG001 — pytest hook 签名固定
    if _TEST_CONFIG_DIR:
        shutil.rmtree(_TEST_CONFIG_DIR, ignore_errors=True)
