"""TDX 条件算子回归：重点守护 LONGCROSS 的“先维持 N 期、本期上穿”语义。"""

from __future__ import annotations

import numpy as np

from easy_tdx.ta.core import LONGCROSS


def test_longcross_uses_previous_n_bars_only() -> None:
    a = np.array([1.0, 1.0, 1.0, 2.0], dtype=float)
    b = np.array([2.0, 2.0, 2.0, 1.5], dtype=float)
    out = LONGCROSS(a, b, 3)
    assert out.tolist() == [False, False, False, True]


def test_longcross_requires_full_quiet_window() -> None:
    a = np.array([1.0, 3.0, 1.0, 2.0], dtype=float)
    b = np.array([2.0, 2.0, 2.0, 1.5], dtype=float)
    assert not LONGCROSS(a, b, 3)[-1]


def test_longcross_empty_and_short_inputs() -> None:
    assert LONGCROSS(np.array([]), np.array([]), 3).size == 0
    assert not LONGCROSS(np.array([1.0]), np.array([2.0]), 3).any()
