"""测试用对照名单（批 23，E-FINAL V5）：免签凭据＝一份跑前写好的文件。

引擎读 `SIH_CONTROL_ROSTER`（缺省 runtime/agents/control-sessions.txt）。测试在
import 时把名单写进临时件并把变量指向它——**不再用 `--arm C`** 换免签。
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

CONTROL_ID = "test:batch23-control"

_DIR = Path(tempfile.mkdtemp(prefix="sih-control-"))
ROSTER = _DIR / "control-sessions.txt"
ROSTER.write_text("# 测试对照名单\n" + CONTROL_ID + "\n", encoding="utf-8")
os.environ.setdefault("SIH_CONTROL_ROSTER", str(ROSTER))
