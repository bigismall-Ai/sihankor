#!/usr/bin/env python3
"""L1 最小泛型（`set *`）命门负例——真跑 py/lean_sketch.py 的装载器与合一器。

用法（仓根）：env PYTHONPATH=py python3 experiments/rigs/l1-minigen/negatives.py
退出码 0＝该拒都拒、该绿都绿；1＝有预期落空。

F1 类型真值守卫修复后：`set *` 语法已废（由 `∀ α` 取代），本件不再自带一份探针，
改为薄壳转调仓内唯一执法面 `py/type_negatives.py`（门「类型层负例」跑的同一份），
避免 rig 与闸各写一套、漂成两本账。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))

import type_negatives  # noqa: E402

if __name__ == "__main__":
    sys.exit(type_negatives.main(sys.argv[1:]))
