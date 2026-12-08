"""排队与恰好一次消费面（queue-consume）执法面：考题七型——纯机械面。

法源：core/mathematical-model/lease.toml（LSE-07 序律、LSE-08 恰好一次消费律）；
判据：core/law/lease-policy.toml（[queue] 容量／排队位寿命／队列账，
      [consume] 作用域闭集／状态闭集／消费账）。
测试里不抄闭集进断言字面量——闭集的真身在政策件。

考题七型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① FIFO：夹具三请求同键先后入队，服务序＝到达序；
  ② 取消偏序：cancel 挂在目标准入后执行（先准入后取消可序，反过来不可）；
  ③ 幂等重放：同键同 hash 二次消费→回原结果、执行计数不增；
  ④ hash 不符：同键换 hash→冲突红；
  ⑤ 确定性授知：无完成记录＋租约到期→重派合法且旧请求不再复活；
  ⑥ scope 越闭集拒载；
  ⑦ 不带排队位请求→照旧拒签（fail-fast 兼容性不破）。

诚实面（前置说明，不藏）：本件走真文件账（临时目录里的队列账＋消费账），
不碰仓内主检出，不联网；不借真 git（准入面不需 git 事实——互斥与押金由队面
与既有租约工具分别执法）。真 gates 两趟（含 Rust 核心构建与 Lean 证书链）
不在单测里跑，在批次验收段实跑，读数见交付报告。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import queue_consume as qc  # noqa: E402 排队与消费执法面（py/queue_consume.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "lease-policy.toml"


def _toml_dump(doc: dict) -> str:
    """最小 TOML 序列器（标准库 tomllib 只读不写）——夹具改政策件用。

    只支持本夹具用到的类型（str／int／bool／list／dict），不做通用 TOML 写面。
    """
    def fmt(v) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, int):
            return str(v)
        if isinstance(v, str):
            return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
        if isinstance(v, list):
            return "[" + ", ".join(fmt(x) for x in v) + "]"
        if isinstance(v, dict):
            return "{" + ", ".join(f"{fmt(k)} = {fmt(x)}" for k, x in v.items()) + "}"
        raise TypeError(f"夹具不支持的类型：{type(v)!r}")

    out: list[str] = []
    tables = [(k, v) for k, v in doc.items() if isinstance(v, dict)]
    scalars = [(k, v) for k, v in doc.items() if not isinstance(v, dict)]
    for k, v in scalars:
        out.append(f"{k} = {fmt(v)}")
    for name, table in tables:
        out.append(f"\n[{name}]")
        for k, v in table.items():
            if isinstance(v, dict):
                continue
            out.append(f"{k} = {fmt(v)}")
    return "\n".join(out) + "\n"


class QueueConsumeBase(unittest.TestCase):
    """公共夹具：临时目录当仓根（账落临时目录，不碰仓内主检出）。"""

    def setUp(self) -> None:
        self.policy = qc.load_policy(POLICY_PATH)
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def scope(self) -> str:
        """作用域闭集里的第一项（真身在政策件，测试不抄字面量）。"""
        return str(self.policy["consume"]["scope_closed_set"][0])


class TestQueueOrder(QueueConsumeBase):
    """① FIFO：同键先来先服务。"""

    def test_fifo_service_order_is_arrival_order(self) -> None:
        """三请求同键先后入队→服务序＝到达序（先来先服务）。"""
        # 先占住准入位，让后续三个请求都进队列
        first = qc.admit(key="k-fifo", policy=self.policy, repo=self.repo,
                         has_slot=True, note="占位")
        self.assertEqual(first["decision"], "admitted")
        for i in range(3):
            res = qc.admit(key="k-fifo", policy=self.policy, repo=self.repo,
                           has_slot=True, note=f"请求{i}")
            self.assertEqual(res["decision"], "queued", f"第{i}个请求应入队")
        order = qc.serve_order(self.policy, self.repo, "k-fifo")
        self.assertEqual(len(order), 3, "三个请求都在队里")
        self.assertEqual(order, sorted(order), "服务序必须按到达序（seq 升序）")
        # 服务序的序位必须逐个对应入队行（不重不漏）
        rows, problems = qc.load_book(qc._queue_path(self.policy, self.repo),
                                      self.policy["queue"])
        self.assertEqual(problems, [], "队列账须自洽")
        enq = [int(r["seq"]) for r in rows if str(r.get("event")) == "enqueued"]
        self.assertEqual(order, enq, "服务序＝入队序")
        self.assertEqual(enq, sorted(enq), "入队序单调递增")

    def test_head_of_queue_admitted_first(self) -> None:
        """队首（seq 最小者）先转准入——先来先服务不倒序。"""
        adm = qc.admit(key="k-head", policy=self.policy, repo=self.repo, has_slot=True)
        qc.admit(key="k-head", policy=self.policy, repo=self.repo, has_slot=True)
        qc.admit(key="k-head", policy=self.policy, repo=self.repo, has_slot=True)
        qc.release(key="k-head", target_seq=int(adm["seq"]),
                   policy=self.policy, repo=self.repo)
        res = qc.serve_next(key="k-head", policy=self.policy, repo=self.repo)
        self.assertEqual(res["decision"], "admitted")
        rows, _ = qc.load_book(qc._queue_path(self.policy, self.repo),
                               self.policy["queue"])
        admitted = [int(r["seq"]) for r in rows if str(r.get("event")) == "admitted"]
        enq = [int(r["seq"]) for r in rows if str(r.get("event")) == "enqueued"]
        self.assertEqual(admitted[-1], min(enq), "先转准入的必须是队首")


class TestCancelPrecedence(QueueConsumeBase):
    """② 取消偏序：先准入后取消可序，反过来不可。"""

    def test_cancel_after_target_admit_is_ok(self) -> None:
        """先准入后取消——可序（追认不越它要取消的准入）。"""
        adm = qc.admit(key="k-c1", policy=self.policy, repo=self.repo, has_slot=True)
        self.assertEqual(adm["decision"], "admitted")
        res = qc.cancel(key="k-c1", target_seq=int(adm["seq"]),
                        policy=self.policy, repo=self.repo)
        self.assertEqual(res["decision"], "cancelled")

    def test_cancel_before_target_admit_is_rejected(self) -> None:
        """反过来（取消抢在准入之前）——拒（追认永不越过它要取消的准入）。"""
        adm = qc.admit(key="k-c2", policy=self.policy, repo=self.repo, has_slot=True)
        with self.assertRaises(qc.QueueConsumeError) as cm:
            qc.cancel(key="k-c2", target_seq=int(adm["seq"]) + 99,
                      policy=self.policy, repo=self.repo)
        self.assertIn("拒", str(cm.exception))

    def test_cancel_of_absent_target_is_rejected(self) -> None:
        """取消一个还没准入的序位——拒（目标准入不在场）。"""
        qc.admit(key="k-c3", policy=self.policy, repo=self.repo, has_slot=True)
        with self.assertRaises(qc.QueueConsumeError) as cm:
            qc.cancel(key="k-c3", target_seq=999, policy=self.policy, repo=self.repo)
        self.assertIn("拒", str(cm.exception))


class TestExactlyOnceConsume(QueueConsumeBase):
    """③④⑤ 恰好一次消费：幂等重放、冲突红、确定性授知。"""

    def test_same_key_same_hash_replays_without_reexecute(self) -> None:
        """同键同 hash 二次消费→回原结果、执行计数不增。"""
        calls = {"n": 0}

        def _exec(scope, key, req_hash):
            calls["n"] += 1
            return f"result-{calls['n']}"

        first = qc.consume(scope=self.scope(), key="k-e1", req_hash="h1",
                           policy=self.policy, repo=self.repo, execute=_exec)
        self.assertEqual(first["executed"], True)
        second = qc.consume(scope=self.scope(), key="k-e1", req_hash="h1",
                            policy=self.policy, repo=self.repo, execute=_exec)
        self.assertEqual(second["decision"], "replayed", "第二次必须重放")
        self.assertEqual(second["result"], first["result"], "重放原结果")
        self.assertEqual(calls["n"], 1, "执行计数不许增（不重执行）")

    def test_same_key_different_hash_is_conflict(self) -> None:
        """同键换请求哈希→冲突红。"""
        qc.consume(scope=self.scope(), key="k-e2", req_hash="h1",
                   policy=self.policy, repo=self.repo, execute=lambda s, k, h: "r")
        with self.assertRaises(qc.QueueConsumeError) as cm:
            qc.consume(scope=self.scope(), key="k-e2", req_hash="h2",
                       policy=self.policy, repo=self.repo, execute=lambda s, k, h: "r")
        self.assertIn("冲突", str(cm.exception))

    def test_expired_lease_grants_legitimate_redispatch(self) -> None:
        """无完成记录＋租约已确定性到期→重派合法，且旧请求不再复活。"""
        calls = {"n": 0}

        def _exec(scope, key, req_hash):
            calls["n"] += 1
            return "r"

        res = qc.consume(scope=self.scope(), key="k-e3", req_hash="h1",
                         policy=self.policy, repo=self.repo, execute=_exec,
                         lease_expired=True)
        self.assertEqual(res["decision"], "dispatched", "到期即授知→重派合法")
        self.assertEqual(res["executed"], True)
        self.assertEqual(calls["n"], 1, "重派只执行一次")
        rows, problems = qc.load_book(qc._consume_path(self.policy, self.repo),
                                      self.policy["consume"])
        self.assertEqual(problems, [])
        done = [r for r in rows if str(r.get("key")) == "k-e3"]
        self.assertEqual(len(done), 1, "只落一行（旧请求不复活）")

    def test_expired_redispatch_then_same_hash_replays(self) -> None:
        """到期重派后同键同 hash 再来→重放（恰一次，不重执行）。"""
        calls = {"n": 0}

        def _exec(scope, key, req_hash):
            calls["n"] += 1
            return "r"

        first = qc.consume(scope=self.scope(), key="k-e4", req_hash="h1",
                           policy=self.policy, repo=self.repo, execute=_exec,
                           lease_expired=True)
        second = qc.consume(scope=self.scope(), key="k-e4", req_hash="h1",
                            policy=self.policy, repo=self.repo, execute=_exec)
        self.assertEqual(second["decision"], "replayed")
        self.assertEqual(second["result"], first["result"])
        self.assertEqual(calls["n"], 1)


class TestScopeClosedSet(QueueConsumeBase):
    """⑥ 作用域越闭集拒载。"""

    def test_scope_outside_closed_set_is_rejected(self) -> None:
        """作用域越闭集→拒载（闭集空位不预授权）。"""
        closed = list(self.policy["consume"]["scope_closed_set"])
        outside = "scope-not-in-closed-set"
        self.assertNotIn(outside, closed)
        with self.assertRaises(qc.QueueConsumeError) as cm:
            qc.consume(scope=outside, key="k-s1", req_hash="h1",
                       policy=self.policy, repo=self.repo,
                       execute=lambda s, k, h: "r")
        self.assertIn("越闭集", str(cm.exception))

    def test_scope_inside_closed_set_is_accepted(self) -> None:
        """闭集内的作用域照常消费（不误伤）。"""
        res = qc.consume(scope=self.scope(), key="k-s2", req_hash="h1",
                         policy=self.policy, repo=self.repo,
                         execute=lambda s, k, h: "r")
        self.assertEqual(res["executed"], True)


class TestFailFastCompatibility(QueueConsumeBase):
    """⑦ 不带排队位请求→照旧拒签（fail-fast 兼容性不破）。"""

    def test_request_without_queue_slot_is_refused(self) -> None:
        """位占满且不带排队位→拒签（老行为不破）。"""
        first = qc.admit(key="k-f1", policy=self.policy, repo=self.repo, has_slot=True)
        self.assertEqual(first["decision"], "admitted", "第一位直接准入")
        with self.assertRaises(qc.QueueConsumeError) as cm:
            qc.admit(key="k-f1", policy=self.policy, repo=self.repo, has_slot=False)
        self.assertIn("拒签", str(cm.exception))

    def test_free_slot_admits_without_queue_slot(self) -> None:
        """位空→照旧直接准入（不误伤）。"""
        res = qc.admit(key="k-f2", policy=self.policy, repo=self.repo, has_slot=False)
        self.assertEqual(res["decision"], "admitted")

    def test_queued_request_then_head_admitted(self) -> None:
        """带排队位的请求入队→位空时队首转准入（排队机制不与 fail-fast 打架）。"""
        adm = qc.admit(key="k-f3", policy=self.policy, repo=self.repo, has_slot=True)
        self.assertEqual(adm["decision"], "admitted")
        qc.admit(key="k-f3", policy=self.policy, repo=self.repo, has_slot=True)
        qc.release(key="k-f3", target_seq=int(adm["seq"]),
                   policy=self.policy, repo=self.repo)
        res = qc.serve_next(key="k-f3", policy=self.policy, repo=self.repo)
        self.assertEqual(res["decision"], "admitted")


class TestPolicyFailClosed(QueueConsumeBase):
    """⑧ 政策件缺段／越闭集拒载（fail-closed）。"""

    def test_missing_section_is_rejected(self) -> None:
        """政策件缺 [consume] 段→拒载（不猜默认值）。"""
        import tomllib
        doc = tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))
        doc.pop("consume", None)
        tmp = Path(self._tmp.name) / "broken-policy.toml"
        tmp.write_text(_toml_dump(doc), encoding="utf-8")
        with self.assertRaises(qc.QueueConsumeError) as cm:
            qc.load_policy(tmp)
        self.assertIn("缺段", str(cm.exception))

    def test_scope_closed_set_empty_is_rejected(self) -> None:
        """作用域闭集为空→拒载（闭集空位不预授权）。"""
        import tomllib
        doc = tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))
        doc["consume"]["scope_closed_set"] = []
        tmp = Path(self._tmp.name) / "empty-scope.toml"
        tmp.write_text(_toml_dump(doc), encoding="utf-8")
        with self.assertRaises(qc.QueueConsumeError):
            qc.load_policy(tmp)


if __name__ == "__main__":
    unittest.main()
