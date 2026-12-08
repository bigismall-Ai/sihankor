#!/usr/bin/env python3
"""总门禁自测面（test_gates）——门表与门面册的**门表侧**契约。

为什么有这一面：§3.3 那批 cross 对里，「门表读面」的三对（执法登记册考题面／
台账门考题面／自举桥考题面）断言的被测对象是**门表本身**——GATES 表的逐行内容、
门与注册表的双向对齐、门面册的选门与拒载、门命令的构造与真跑。门表是
py/gates.py 自己的产物，故这些断言归**门表自己的自测面**（本件，owner＝
py/gates.py），原三处各留指针（不弱化、不删除断言——见设计件
device-openings-design.md §3.3 栏三第二／三／四对）。

本件只 import gates 一台设备（门表自测面＝门自己的面）；注册表行经
``gates.cr`` 取（py/gates.py 自己 import cli_registry——三方共用同一读法，
经门自己的命名空间取，不在本件另起一份 import 面）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    cd runtime && env PYTHONPATH=.:../py python3 -m unittest tests.test_gates
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 台账门的固定参数（照 core/law/gate-wiring.toml 的门表行逐字；W3 诚实门口径）。
GATE_CMD = ["verify", "--root", "ledger", "--require-checkpoint"]


def _fake_run(returncodes):
    """造 subprocess.run 替身：按命令路径尾段给退出码（缺省 0），并留调用记录。"""
    calls: list[tuple[list, dict]] = []

    def run(cmd, **kwargs):
        calls.append((list(cmd), kwargs))
        code = 0
        for tail, rc in returncodes.items():
            if str(cmd[1]).endswith(tail):
                code = rc
        return SimpleNamespace(returncode=code, stdout="ok\n", stderr="")

    run.calls = calls
    return run


class GateTableContract(unittest.TestCase):
    """门表侧契约一：GATES 表的逐行内容、序与唯一性。"""

    def test_40_gates_row_and_order(self):
        """GATES「台账」行逐字、序在执法登记前、总门数现算（不抄死数）。"""
        import gates as gates_mod
        row = next((g for g in gates_mod.GATES if g[0] == "台账"), None)
        self.assertIsNotNone(row, "GATES 缺「台账」行")
        self.assertEqual(row[1], "page-ledger")
        self.assertEqual(row[2], GATE_CMD,
                         "W3 诚实门：门仍是一条命令（判据落 verify 内部，门方参数不变）")
        names = [g[0] for g in gates_mod.GATES]
        # 门数不抄死数：写死 30 会随每次新门接入假红（F1 接入时 29→30，
        # 法源覆盖／方向受理／语句链接接入后→33）。这里核「表与注册表对得上」
        # 与行唯一性，门总数由 alignment_problems 全表对齐覆盖。
        self.assertGreater(len(names), 25)
        self.assertIn("台账", names)
        self.assertLess(names.index("台账"), names.index("执法登记"),
                        "门序照 plan W7：台账在执法登记之前（不动既有门执法依赖）")
        self.assertEqual(names.count("台账"), 1)

    def test_41_registry_alignment_has_no_problems(self):
        """门与注册表双向对齐无红＋对齐查的负例自证抓得住（三型坏料自证）。"""
        import gates as gates_mod
        rows, problems = gates_mod.cr.load()
        self.assertEqual(problems, [])
        self.assertEqual(gates_mod.alignment_problems(rows), [])
        self.assertEqual(gates_mod.alignment_selftest(rows), [])


class GateCmdContract(unittest.TestCase):
    """门表侧契约二：门命令的构造（子包件机械转 -m 形）。"""

    def test_50_gate_cmd_module_form(self):
        """_gate_cmd 对子包件机械转 -m 形（直跑必 ImportError）。

        该门命令在生产页根跑出的读数（诚实门如实红）在活页账自己的考题面
        （runtime/tests/test_page_ledger_gate.py::test_50…）——本件只验构造。
        """
        import gates as gates_mod
        cmd = gates_mod._gate_cmd("py/page_ledger/cli.py", GATE_CMD)
        self.assertEqual(cmd[1], "-m", "py/ 子包件必须转模块形（直跑必 ImportError）")
        self.assertEqual(cmd[2], "page_ledger.cli")
        self.assertEqual(cmd[3:], GATE_CMD, "门命令参数原样透传（门方参数不变）")


class ExamSessionFace(unittest.TestCase):
    """门表侧契约三：gates --face session 的跳 4 跑 20、明标、拒载与 reject 照旧。

    （原在 runtime/tests/test_selfhost_bridge.py——门面选门与拒载是门表自己的
    契约，按设计件 §3.3 栏三第四对归门表自测面。）
    """

    def setUp(self):
        self.faces_path = PATHS.get("core_law") / "gate-faces.toml"

    def _main(self, argv, returncodes=None):
        """夹具跑 gates.main：替换 subprocess（不真跑门）与台账写手（不真落行）。"""
        import gates as gatesmod
        fake = _fake_run(returncodes or {})
        ledger_mock = mock.MagicMock()
        out = io.StringIO()
        with mock.patch.object(gatesmod, "subprocess") as sub, \
                mock.patch.object(gatesmod.ereg, "append_ledger_row", ledger_mock), \
                contextlib.redirect_stdout(out):
            sub.run = fake
            rc = gatesmod.main(list(argv))
        return rc, out.getvalue(), fake.calls, ledger_mock

    def test_face_session_skips_exactly_four_with_banner(self):
        """考题①：--face session 跳过恰 4 道（跳过清单住数据件）且输出带明标；
        台账不落行（会话克隆里的台账行无执法位、还会污染交付对账集合）。

        门数现算（正式台账门批改）：跳过清单照数据件逐字点名（四道是语义钉），
        跑几道＝GATES 总数减跳过数，不再手抄死数——门表增门考题不回红。
        """
        import gates as gatesmod
        faces, problems = gatesmod.load_gate_faces(self.faces_path)
        self.assertEqual(problems, [])
        self.assertEqual(set(faces), {"session"})
        skip = faces["session"]
        self.assertEqual(set(skip),
                         {"执法登记", "核签", "提交门", "自报"})   # 施工图定死四道
        selected, skipped = gatesmod.gates_for_face("session", faces)
        self.assertEqual(len(selected), len(gatesmod.GATES) - len(skip))
        self.assertEqual(skipped, skip)
        self.assertTrue({g[0] for g in selected}.isdisjoint(skip))
        rc, output, calls, ledger = self._main(["--face", "session"])
        self.assertEqual(rc, 0, output)
        self.assertEqual(len(calls), len(selected))
        self.assertIn(f"会话面：跳过 {len(skip)} 道", output)
        self.assertIn("（合并时点跑全量面）", output)
        last = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(last["status"], "ok")
        self.assertEqual(last["detail"]["face"], "session")
        self.assertEqual(last["detail"]["skipped"], skip)
        ledger.assert_not_called()                        # 会话面不落台账行

    def test_default_face_unchanged(self):
        """考题②：缺省全量面行为逐字节不变——GATES 全表命令原序原参、台账照落、
        JSON detail 形不变、无会话面明标（门数现算，正式台账门批改）。"""
        import gates as gatesmod
        rows, problems = gatesmod.cr.load()
        self.assertEqual(problems, [])
        by_name = {r["name"]: r for r in rows}
        expected = [gatesmod._gate_cmd(by_name[cli]["path"], args)
                    for _, cli, args in gatesmod.GATES]
        rc, output, calls, ledger = self._main([])
        self.assertEqual(rc, 0, output)
        self.assertEqual(len(calls), len(gatesmod.GATES))
        self.assertEqual([cmd for cmd, _ in calls], expected)   # 命令与顺序不变
        self.assertEqual(calls[0][1].get("cwd"), gatesmod.ROOT)
        self.assertEqual(calls[0][1].get("timeout"), 1800)
        self.assertNotIn("会话面", output)
        total = len(gatesmod.GATES)
        self.assertIn(f"  {total} 道门：{total}/{total} 绿", output)
        last = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(last["detail"], {"failed": []})        # detail 形逐键不变
        self.assertEqual(ledger.call_count, 1)                  # 台账照落
        self.assertEqual(set(ledger.call_args[0][0]), {g[0] for g in gatesmod.GATES})

    def test_unknown_gate_in_faces_rejected(self):
        """考题③：gate-faces.toml 点名不存在的门 → 拒载（fail-closed，一道门都不跑）。"""
        import gates as gatesmod
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "gate-faces.toml"
            bad.write_text('[face.session]\nskip = ["不存在门"]\n', encoding="utf-8")
            faces, problems = gatesmod.load_gate_faces(bad)
            self.assertEqual(faces, {})
            self.assertTrue(any("点名不存在" in p for p in problems))
            with mock.patch.object(gatesmod, "GATE_FACES_PATH", bad):
                rc, output, calls, _ = self._main(["--face", "session"])
        self.assertEqual(rc, 1, output)
        self.assertEqual(calls, [])                       # 拒载先于任何一道门
        self.assertIn("门面册", output)
        last = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(last["status"], "reject")

    def test_red_gate_still_rejects_whole_face(self):
        """考题④：面内某门红 → 整体 reject 照旧（failed 点名红门、台账不落行；
        跑门数现算＝GATES 总数减跳过清单，正式台账门批改）。"""
        import gates as gatesmod
        rc, output, calls, ledger = self._main(
            ["--face", "session"], returncodes={"py/coverage.py": 1})
        self.assertEqual(rc, 1, output)
        self.assertEqual(len(calls), len(gatesmod.GATES) - 4)
        self.assertIn("[FAIL] 覆盖", output)
        last = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(last["status"], "reject")
        self.assertEqual(last["detail"]["failed"], ["覆盖"])
        self.assertEqual(last["detail"]["skipped"],
                         ["核签", "提交门", "自报", "执法登记"])
        ledger.assert_not_called()

    def test_usage_contract_unchanged(self):
        """用法面不回退：非 --face 形的 argv 照旧 usage 2；--face 缺参同。"""
        import gates as gatesmod
        for argv in (["bogus"], ["--face"], ["--face", "session", "extra"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = gatesmod.main(list(argv))
            self.assertEqual(rc, 2, argv)
            self.assertEqual(json.loads(out.getvalue().strip().splitlines()[-1])
                             ["status"], "usage")


if __name__ == "__main__":
    unittest.main()
