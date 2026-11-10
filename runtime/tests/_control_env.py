"""测试用对照名单（批 23，E-FINAL V5）：免签凭据＝一份跑前写好的文件。

引擎读 `SIH_CONTROL_ROSTER`（缺省 runtime/agents/control-sessions.txt）。测试在
import 时把名单写进临时件并把变量指向它——**不再用 `--arm C`** 换免签。

工单批（AGT-17，2026-11-10）追加：旧 str 任务白名单。不带工单的 create() 只认
`SIH_WO_LEGACY_WHITELIST` 指向的仓内 TOML（条目 task_sha16+why+signed_by），
变量不设＝名单空＝一律拒（fail-closed）。测试夹具在 import 时扫描本目录所有
测试件里 `create("…")` 的字面任务文本，逐条登记进临时白名单并把变量指向它——
存量测试全部是旧式 str 任务，照旧绿；新测试用工单或自管环境变量。
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path

CONTROL_ID = "test:batch23-control"

_DIR = Path(tempfile.mkdtemp(prefix="sih-control-"))
ROSTER = _DIR / "control-sessions.txt"
ROSTER.write_text("# 测试对照名单\n" + CONTROL_ID + "\n", encoding="utf-8")
os.environ.setdefault("SIH_CONTROL_ROSTER", str(ROSTER))

# ---- 工单批：旧 str 任务白名单（测试夹具面）----
_CREATE_LITERALS = re.compile(r"\.create\(\s*(['\"])((?:(?!\1).)*)\1")
_WO_WHITELIST = _DIR / "legacy-workorder-whitelist.toml"


def _fixture_task_texts() -> list[str]:
    """扫本目录测试件里 create(\"…\") 的字面任务文本（夹具自持，免手工抄单）。"""
    texts: list[str] = []
    for path in sorted(Path(__file__).resolve().parent.glob("*.py")):
        if path.name.startswith("_"):
            continue
        for match in _CREATE_LITERALS.finditer(path.read_text(encoding="utf-8")):
            text = match.group(2)
            if text and text not in texts:
                texts.append(text)
    return texts


def _write_wo_whitelist() -> None:
    lines = ["# 测试夹具白名单：存量测试的旧式 str 任务（无工单）——why 必填（fail-closed）\n"]
    for text in _fixture_task_texts():
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        lines.append('[[legacy]]\n')
        lines.append(f'task_sha16 = "{digest}"\n')
        lines.append('why = "测试夹具：旧式 str 任务（无工单）——工单批过渡豁免"\n')
        lines.append('signed_by = "test-fixture"\n\n')
    _WO_WHITELIST.write_text("".join(lines), encoding="utf-8")


_write_wo_whitelist()
os.environ.setdefault("SIH_WO_LEGACY_WHITELIST", str(_WO_WHITELIST))
