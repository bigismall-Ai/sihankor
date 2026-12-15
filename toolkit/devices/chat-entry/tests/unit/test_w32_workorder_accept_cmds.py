"""R44-W32 E1 工单验收命令回归考题（chat_entry）：doc 族不再是纯大小检查。

`_birth_workorder` 编译的 doc 族 accept_cmds 命令改用同一 DOC_CHECK_CODE（非空＋
无占位字样＋任务句声明字段齐），命令串保留 `os.path.getsize` 字样（既有 selftest
依赖），字段 token 只来自 `chat_worker.declared_fields`（安全 ASCII）。

夹具只落 tempfile 临时目录；意图事件账走 SIH_INTENT_EVENTS 覆盖（不碰真账）。
"""
from __future__ import annotations

import desk_wake as _wake

import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import chat_entry as ce  # noqa: E402
import chat_worker as cw  # noqa: E402


class WorkorderDocAcceptCmdTest(unittest.TestCase):
    """doc 族工单验收命令＝内容检查（含 getsize 且不再是纯大小；声明字段作参数）。"""

    def test_doc_cmd_compiles_content_check_with_fields(self):
        with tempfile.TemporaryDirectory() as td:
            intent_text = "给 docs 加一份说明"
            iep = Path(td) / "intent-events.ndjson"
            old = os.environ.get("SIH_INTENT_EVENTS")
            os.environ["SIH_INTENT_EVENTS"] = str(iep)
            try:
                import intent_events as ie
                h = ce.hyp_id(intent_text)
                ie.append_event(ie.KIND_OF_ROLE["opened"],
                                {"h": h, "kappa": "1/2", "state": "U"}, path=iep)
                ie.append_event(ie.KIND_OF_ROLE["transitioned"],
                                {"h": h, "kappa": "1/2", "state": "C"}, path=iep)
                sess = ce.Session(Path(td) / "wo.ndjson", clock=lambda: 1.0)
                sess.append("session.opened", {"sid": "wo32", "source": "scripted"})
                sess.append("intent.received", {"text": intent_text})
                errs: list[str] = []
                eng = ce.ChatEngine(
                    sess,
                    ce.DecomposerSeat(ce.ScriptedDecomposer(), ce.ScriptedDecomposer(),
                                      lambda t: None),
                    errs.append, root=Path(td))
                plan = {"plan": 1, "edges": [],
                        "tasks": [{"no": 1, "anchor": "a1", "text": "表格两列 name/value",
                                   "tau": "doc", "target": "a.md"}]}
                eng._birth_workorder(plan)
                sealed = [e["payload"] for e in sess.events if e["type"] == "workorder.sealed"]
                self.assertTrue(sealed, f"未封口：{errs}")
                env = json.loads((Path(td) / "workorder-p1.json").read_text(encoding="utf-8"))
                cmd = env["accept_cmds"][0]["cmd"]
                self.assertIn("os.path.getsize", cmd)      # 非空仍查（既有字样依赖）
                self.assertIn("命中占位字样", cmd)          # 不再是纯大小检查
                self.assertIn("缺声明字段", cmd)
                self.assertTrue(cmd.endswith("a.md name value"), cmd)
            finally:
                if old is None:
                    os.environ.pop("SIH_INTENT_EVENTS", None)
                else:
                    os.environ["SIH_INTENT_EVENTS"] = old


if __name__ == "__main__":
    unittest.main()
__wake__ = {"tool": "runtime-tests", "env": {}, "ledger": "sandbox"}
