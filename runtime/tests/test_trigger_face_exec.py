"""触发面执法批（批二）——行为钉真跑：考题十一道（watch/timer/watchdog）。

法源：core/law/evolution-policy.toml [watch]／[timer] 段（观察面闭集／投递面自激闸／
      静默参数面／追发 fire-once 带 missed 标志／字段闭集）；
执法面：py/evolution.py（cmd_watch／cmd_timer／cmd_watchdog）。
账：core/law/evolution-wake.ndjson（唤醒账）＋core/law/alarms.ndjson（闹钟账）＋
      core/law/consume.ndjson（消费面——唤醒投递真身，幂等三件照 LSE-08）。
行为钉：runtime/tests/test_trigger_face_exec.py::test_timer_only_emits_event_never_starts_run
      （EVC-06 的真名考题）。

沙箱仓纪律（照 runtime/tests/test_evolution_trigger.py 先例）：本件全在临时沙箱仓里跑
（临时目录＋真文件件），不碰仓内主检出、不联网、不碰 runtime/bench/** 任何文件、
不起任何后台进程。

考题十一道（预注册预期见下方 PRE；实现不得回改 PRE 去迎合实现）：
  ① watch 新行→恰一次 wake（同 idem 二次投递→replay 不重投）
  ② 防抖窗内 5 行→1 唤醒
  ③ timer 到点→due 事件＋delivered=true＋全仓 grep 断言执行路径无 run 直启
  ④ 自激闸：观察面 sources ∩ sources_excluded 非空→拒载（装载面＋运行时面双红）
  ⑤ 投递面闭集：wake 事件只落唤醒账，闭集账字节不变；投递面若指向闭集账→拒载
  ⑥ 停机跨 due：只追发一次带 missed=true；超 max_catch_up 如实报不静默
  ⑦ 心跳超时→missed-heartbeat 事件；重启动作不在引擎路径（grep 断言无进程自启）
  ⑧ 哈希游标：watch 重启后不重放旧行（游标前行数＝0）
  ⑨ quiet_hours 内 wake 降级只记账（delivered=false，不投递）
  ⑩ 日额超限 suggest-only（如实报「日额满」，不静默丢事实）
  ⑪ 装载负例：缺段拒载／sources 交集非空拒载／[timer] 字段越闭集拒载
"""

from __future__ import annotations

import inspect
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import evolution  # noqa: E402 触发面执法面（py/evolution.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_SRC = REPO_ROOT / "core" / "law" / "evolution-policy.toml"
LEASE_SRC = REPO_ROOT / "core" / "law" / "lease-policy.toml"
EVOLUTION_SRC = PATHS.path("file_py_evolution_py")

# ==========================================================================
# 预注册（开考前写死；实现须对上，不得回改本块去迎合实现）
# ==========================================================================
PRE = {
    "watch_exactly_once": {"wake_rows": 1, "replay_wake_rows": 1,
                           "replay_decision": "replayed"},
    "debounce": {"lines": 5, "wake_rows": 1, "consume_rows": 1},
    "timer_due": {"fired": 1, "wake_rows": 1, "delivered": True,
                  "settled_rows": 1, "run_started": False},
    "self_excitation": {"rejected": True},
    "delivery_closed": {"closed_books_unchanged": True, "policy_rejected": True},
    "catch_up": {"fired": 1, "missed": True, "pending_over_cap": 1,
                 "overflow_reported": True, "wake_rows": 1},
    "watchdog": {"missed_heartbeat": 1, "wake_rows": 1, "missed": True,
                 "process_autostart": False},
    "cursor_no_replay": {"second_run_facts": 0, "wake_rows": 1},
    "quiet_hours": {"wake_rows": 1, "delivered": False, "consume_rows": 0},
    "daily_cap": {"wake_rows": 1, "delivered": False, "reason": "日额满"},
    "load_negative": {"rejected": 3, "required_sections": ["watch", "timer"]},
}

CLOSED_DELIVERY_BOOKS = ("core/law/lesions.ndjson", "core/law/taskbook-runs.ndjson",
                         "core/law/material-events.ndjson")
FORBIDDEN_TOKENS = ("start_run", "subprocess", "Popen", "os.system", "os.exec",
                     "start_new_session", "fork(")


# ==========================================================================
# 沙箱工具（临时目录＋真文件件）
# ==========================================================================
def _policy_text(quiet: str | None = None) -> str:
    text = POLICY_SRC.read_text(encoding="utf-8")
    if quiet is not None:
        text = text.replace('quiet_hours = "22:00-08:00"', f'quiet_hours = "{quiet}"')
    return text


def _non_quiet_window() -> str:
    """非静默窗＝当前时刻之后十分钟起的一小时窗（保证不落在静默段——夹具自控）。"""
    now = datetime.now(timezone.utc)
    start = (now + timedelta(minutes=10)).strftime("%H:%M")
    end = (now + timedelta(minutes=70)).strftime("%H:%M")
    return f"{start}-{end}"


def _sandbox(tmp: Path, policy_text: str | None = None) -> Path:
    root = tmp / "repo"
    law = root / "core" / "law"
    law.mkdir(parents=True)
    (law / "evolution-policy.toml").write_text(
        policy_text if policy_text is not None else _policy_text(_non_quiet_window()),
        encoding="utf-8")
    (law / "lease-policy.toml").write_text(LEASE_SRC.read_text(encoding="utf-8"),
                                           encoding="utf-8")
    (law / "lesions.ndjson").write_text("", encoding="utf-8")
    return root


def _policy_file(tmp: Path, text: str) -> Path:
    """只落政策件的沙箱（装载负例用——不落其余件）。"""
    law = tmp / "core" / "law"
    law.mkdir(parents=True, exist_ok=True)
    path = law / "evolution-policy.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _rows(path: Path) -> list[dict]:
    if not Path(path).is_file():
        return []
    out: list[dict] = []
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        out.append(json.loads(ln))
    return out


def _body_rows(path: Path) -> list[dict]:
    """账体行（头行带 schema 注记——头行不是事实行）。"""
    rows = _rows(path)
    if rows and "schema" in rows[0]:
        return rows[1:]
    return rows


def _wake_rows(root: Path) -> list[dict]:
    return _body_rows(root / "core" / "law" / "evolution-wake.ndjson")


def _consume_rows(root: Path) -> list[dict]:
    return _rows(root / "core" / "law" / "consume.ndjson")


def _drop_section(text: str, name: str) -> str:
    """抹掉一个顶层段（照 TOML 顶层段形：行首 '[' 且非 '[['）。"""
    out: list[str] = []
    skip = False
    for ln in text.splitlines(keepends=True):
        if not skip and ln.strip() == f"[{name}]":
            skip = True
            continue
        if skip and ln.startswith("[") and not ln.startswith("[["):
            skip = False
        if not skip:
            out.append(ln)
    return "".join(out)


def _quiet_window_around_now() -> str:
    """静默窗＝包住当前时刻的半小时窗（跨零点即闭区间补夜——政策件形照 HH:MM-HH:MM）。"""
    now = datetime.now(timezone.utc)
    start = (now - timedelta(minutes=30)).strftime("%H:%M")
    end = (now + timedelta(minutes=30)).strftime("%H:%M")
    return f"{start}-{end}"


# ==========================================================================
# ①～② watch 投递面
# ==========================================================================
class WatchDeliveryTest(unittest.TestCase):
    """① 恰一次 wake（含 replay 不重投）② 防抖聚成一次。"""

    def test_watch_new_line_wakes_exactly_once_and_replay_does_not_rewake(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _sandbox(Path(tmp))
            (root / "core/law/lesions.ndjson").write_text(
                json.dumps({"id": "L-1"}) + "\n", encoding="utf-8")
            res = evolution.cmd_watch(root, once=True)
            self.assertEqual(res["status"], "ok")
            wakes = _wake_rows(root)
            self.assertEqual(len(wakes), PRE["watch_exactly_once"]["wake_rows"])
            self.assertTrue(bool(wakes[0]["delivered"]))
            self.assertEqual(wakes[0]["kind"], "watch")
            # 幂等重投：游标复位（＝重启重扫同一批事实）→ 消费面 replay，不重投
            (root / evolution.WAKE_CURSOR_REL).unlink()
            res2 = evolution.cmd_watch(root, once=True)
            self.assertEqual(res2["detail"]["wake"],
                             PRE["watch_exactly_once"]["replay_decision"])
            self.assertEqual(len(_wake_rows(root)),
                             PRE["watch_exactly_once"]["replay_wake_rows"])

    def test_watch_debounce_coalesces_many_lines_into_one_wake(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _sandbox(Path(tmp))
            with (root / "core/law/lesions.ndjson").open("a", encoding="utf-8") as fh:
                for i in range(PRE["debounce"]["lines"]):
                    fh.write(json.dumps({"id": f"L-{i}"}) + "\n")
            res = evolution.cmd_watch(root, once=True)
            self.assertEqual(res["detail"]["facts"], PRE["debounce"]["lines"])
            self.assertEqual(len(_wake_rows(root)), PRE["debounce"]["wake_rows"])
            self.assertEqual(len(_consume_rows(root)), PRE["debounce"]["consume_rows"])


# ==========================================================================
# ③ 行为钉：timer 只投事件、绝不启 run
# ==========================================================================
class TimerEventOnlyTest(unittest.TestCase):
    """③ timer 到点→due 事件＋delivered=true＋结构性断言无 run 直启。"""

    def test_timer_only_emits_event_never_starts_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _sandbox(Path(tmp))
            res = evolution.cmd_timer(root, arm={
                "kind": "follow-up", "deadline": "2020-01-01T00:00:00Z",
                "source_ref": "test:due", "payload_ref": "none"})
            self.assertEqual(res["status"], "ok")
            self.assertEqual(len(res["detail"]["fired"]), PRE["timer_due"]["fired"])
            wakes = _wake_rows(root)
            self.assertEqual(len(wakes), PRE["timer_due"]["wake_rows"])
            self.assertEqual(wakes[0]["kind"], "follow-up")
            self.assertEqual(bool(wakes[0]["delivered"]), PRE["timer_due"]["delivered"])
            alarms = _body_rows(root / "core/law/alarms.ndjson")
            settled = [r for r in alarms if bool(r.get("settled"))]
            self.assertEqual(len(settled), PRE["timer_due"]["settled_rows"])
            # 结构性断言：执行器代码路径无 run 直启（无进程自启、无派单、无巡检直调）
            src = EVOLUTION_SRC.read_text(encoding="utf-8")
            for token in FORBIDDEN_TOKENS:
                self.assertNotIn(token, src,
                                 f"执行器代码路径出现 {token!r}——启 run 违铁律")
            timer_src = inspect.getsource(evolution.cmd_timer)
            self.assertNotIn("dispatch", timer_src)
            self.assertNotIn("patrol(", timer_src)
            self.assertEqual(PRE["timer_due"]["run_started"], False)


# ==========================================================================
# ④ 自激闸（装载面＋运行时面双红）
# ==========================================================================
class SelfExcitationGateTest(unittest.TestCase):
    """④ 观察面 sources ∩ sources_excluded 非空→拒载。"""

    def test_watch_self_excitation_sources_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "repo"
            law = base / "core" / "law"
            law.mkdir(parents=True)
            text = _policy_text()
            bad = text.replace(
                '"core/law/feedback-queue.ndjson"]',
                '"core/law/feedback-queue.ndjson",\n'
                '           "core/law/evolution-wake.ndjson"]', 1)
            self.assertNotEqual(bad, text, "负例构造失败：白名单没插进投递面")
            (law / "evolution-policy.toml").write_text(bad, encoding="utf-8")
            # 装载面：自激即拒载
            with self.assertRaises(evolution.EvolutionError):
                evolution.load_policy(law / "evolution-policy.toml")
            # 运行时面：绕过装载验直接扫面，自激仍红
            policy = evolution.load_policy(POLICY_SRC)
            policy["watch"]["sources"] = ["core/law/evolution-wake.ndjson"]
            with self.assertRaises(evolution.EvolutionError):
                evolution._scan_sources(base, policy, {})
            self.assertEqual(PRE["self_excitation"]["rejected"], True)


# ==========================================================================
# ⑤ 投递面闭集
# ==========================================================================
class DeliverySurfaceClosedTest(unittest.TestCase):
    """⑤ wake 事件只落唤醒账；投递面指向闭集账→拒载。"""

    def test_wake_delivery_surface_is_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _sandbox(Path(tmp))
            before: dict[str, bytes] = {}
            for rel in CLOSED_DELIVERY_BOOKS:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("", encoding="utf-8")
                before[rel] = p.read_bytes()
            # 事实落在另一本观察面源件上（免得自己动了闭集账）
            (root / "core/law/gate-ledger.ndjson").write_text(
                json.dumps({"id": "G-1"}) + "\n", encoding="utf-8")
            evolution.cmd_watch(root, once=True)
            for rel in CLOSED_DELIVERY_BOOKS:
                self.assertEqual((root / rel).read_bytes(), before[rel],
                                 f"wake 事件写进了闭集账 {rel}——投递面闭集破")
                self.assertEqual(len(_body_rows(root / rel)), 0)
            self.assertEqual(len(_wake_rows(root)), 1)
            # 负例：投递面若指向闭集账（病灶账在观察面白名单内）→ 装载即拒
            bad = _policy_text().replace(
                'wake_ledger = "core/law/evolution-wake.ndjson"',
                'wake_ledger = "core/law/lesions.ndjson"', 1)
            self.assertNotEqual(bad, _policy_text())
            with self.assertRaises(evolution.EvolutionError):
                evolution.load_policy(_policy_file(Path(tmp) / "neg", bad))
            self.assertEqual(PRE["delivery_closed"]["closed_books_unchanged"], True)
            self.assertEqual(PRE["delivery_closed"]["policy_rejected"], True)


# ==========================================================================
# ⑥ 停机追发
# ==========================================================================
class CatchUpTest(unittest.TestCase):
    """⑥ 停机跨 due：只追发一次带 missed=true；超上限如实报。"""

    def test_timer_catch_up_fires_once_with_missed_and_reports_over_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _sandbox(Path(tmp))
            evolution.cmd_timer(root, arm={
                "kind": "follow-up", "deadline": "2020-01-01T00:00:00Z",
                "source_ref": "test:miss-1"}, run=False)
            evolution.cmd_timer(root, arm={
                "kind": "follow-up", "deadline": "2020-01-02T00:00:00Z",
                "source_ref": "test:miss-2"}, run=False)
            res = evolution.cmd_timer(root, run=True)
            fired = res["detail"]["fired"]
            self.assertEqual(len(fired), PRE["catch_up"]["fired"])
            self.assertEqual(bool(fired[0]["missed"]), PRE["catch_up"]["missed"])
            self.assertEqual(len(res["detail"]["pending_over_cap"]),
                             PRE["catch_up"]["pending_over_cap"])
            self.assertIn("max_catch_up", str(res["detail"].get("overflow_message", "")))
            wakes = _wake_rows(root)
            self.assertEqual(len(wakes), PRE["catch_up"]["wake_rows"])
            self.assertTrue(bool(wakes[0]["missed"]))
            self.assertEqual(PRE["catch_up"]["overflow_reported"], True)


# ==========================================================================
# ⑦ 看门狗
# ==========================================================================
class WatchdogTest(unittest.TestCase):
    """⑦ 心跳缺失/超期→missed-heartbeat 事件；引擎不自启进程。"""

    def test_watchdog_reports_missed_heartbeat_without_autostart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _sandbox(Path(tmp))
            res = evolution.cmd_watchdog(root)
            self.assertEqual(res["status"], "ok")
            self.assertEqual(len(res["detail"]["missed_heartbeat"]),
                             PRE["watchdog"]["missed_heartbeat"])
            wakes = _wake_rows(root)
            self.assertEqual(len(wakes), PRE["watchdog"]["wake_rows"])
            self.assertEqual(bool(wakes[0]["missed"]), PRE["watchdog"]["missed"])
            # 重启动作归宿主——引擎路径里没有进程自启
            self.assertEqual(res["detail"]["restart_action"], "归宿主（引擎不自启进程）")
            src = EVOLUTION_SRC.read_text(encoding="utf-8")
            for token in FORBIDDEN_TOKENS:
                self.assertNotIn(token, src,
                                 f"引擎路径出现 {token!r}——重启动作不得在引擎内")
            self.assertEqual(PRE["watchdog"]["process_autostart"], False)


# ==========================================================================
# ⑧ 哈希游标不重放
# ==========================================================================
class HashCursorTest(unittest.TestCase):
    """⑧ 重启后从账头扫到游标行——游标前行数＝0，不重放旧行。"""

    def test_watch_restart_does_not_replay_old_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _sandbox(Path(tmp))
            (root / "core/law/lesions.ndjson").write_text(
                json.dumps({"id": "L-1"}) + "\n" + json.dumps({"id": "L-2"}) + "\n",
                encoding="utf-8")
            evolution.cmd_watch(root, once=True)
            res2 = evolution.cmd_watch(root, once=True)
            self.assertEqual(res2["detail"]["facts"],
                             PRE["cursor_no_replay"]["second_run_facts"])
            self.assertEqual(len(_wake_rows(root)),
                             PRE["cursor_no_replay"]["wake_rows"])
            cur = json.loads((root / evolution.WAKE_CURSOR_REL).read_text(encoding="utf-8"))
            self.assertIn("core/law/lesions.ndjson", cur["cursors"])
            self.assertTrue(cur["cursors"]["core/law/lesions.ndjson"])


# ==========================================================================
# ⑨ 静默时段降级
# ==========================================================================
class QuietHoursTest(unittest.TestCase):
    """⑨ quiet_hours 内 wake 降级为只记账不投递（不静默丢事实）。"""

    def test_quiet_hours_downgrades_wake_to_record_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            win = _quiet_window_around_now()
            text = _policy_text().replace('quiet_hours = "22:00-08:00"',
                                          f'quiet_hours = "{win}"')
            self.assertNotEqual(text, _policy_text())
            root = _sandbox(Path(tmp), text)
            (root / "core/law/lesions.ndjson").write_text(
                json.dumps({"id": "L-1"}) + "\n", encoding="utf-8")
            res = evolution.cmd_watch(root, once=True)
            self.assertEqual(res["detail"]["wake"], "recorded-only")
            self.assertIn("静默", str(res["detail"].get("reason", "")))
            wakes = _wake_rows(root)
            self.assertEqual(len(wakes), PRE["quiet_hours"]["wake_rows"])
            self.assertEqual(bool(wakes[0]["delivered"]), PRE["quiet_hours"]["delivered"])
            self.assertEqual(len(_consume_rows(root)),
                             PRE["quiet_hours"]["consume_rows"])


# ==========================================================================
# ⑩ 日额超限 suggest-only
# ==========================================================================
class DailyCapTest(unittest.TestCase):
    """⑩ 日额超限：只记账不投递并如实报「日额满」（不静默）。"""

    def test_max_wakes_per_day_downgrades_to_suggest_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = _policy_text(_non_quiet_window()).replace("max_wakes_per_day = 3",
                                                            "max_wakes_per_day = 1")
            self.assertNotEqual(text, _policy_text())
            root = _sandbox(Path(tmp), text)
            # 预置今日已投递一条 wake-delivery（消费账走真写手——链与 hash 由消费面算）
            qc = evolution._import_queue_consume()
            lease = qc.load_policy(root / evolution.LEASE_POLICY_REL)
            qc.append_row({"scope": "wake-delivery", "key": "pre:1",
                           "req_hash": "prehash", "status": "completed",
                           "result": "", "source_event": "consume.executed",
                           "ts": evolution._utc_now(), "note": "预置"},
                          root / str(lease["consume"]["ledger_path"]),
                          lease["consume"])
            (root / "core/law/lesions.ndjson").write_text(
                json.dumps({"id": "L-1"}) + "\n", encoding="utf-8")
            res = evolution.cmd_watch(root, once=True)
            self.assertEqual(res["detail"]["wake"], "recorded-only")
            self.assertEqual(res["detail"]["reason"], PRE["daily_cap"]["reason"])
            self.assertEqual(res["detail"]["max_wakes_per_day"], 1)
            wakes = _wake_rows(root)
            self.assertEqual(len(wakes), PRE["daily_cap"]["wake_rows"])
            self.assertEqual(bool(wakes[0]["delivered"]),
                             PRE["daily_cap"]["delivered"])


# ==========================================================================
# ⑪ 装载负例（缺段／自激／字段越闭集）
# ==========================================================================
class LoadNegativeTest(unittest.TestCase):
    """⑪ REQUIRED_SECTIONS 缺段拒载／sources 交集非空拒载／[timer] 字段越闭集拒载。"""

    def test_load_rejects_missing_section_and_smuggled_fields(self):
        text = _policy_text()
        with tempfile.TemporaryDirectory() as tmp:
            # ① 缺段：抹掉 [timer] 段 → REQUIRED_SECTIONS 缺段即拒载
            stripped = _drop_section(text, "timer")
            self.assertNotEqual(stripped, text, "负例构造失败：[timer] 段没抹掉")
            with self.assertRaises(evolution.EvolutionError):
                evolution.load_policy(_policy_file(Path(tmp) / "a", stripped))
            # ② 自激闸：观察面白名单 ∩ 排除名单非空
            bad_self = text.replace(
                '"core/law/feedback-queue.ndjson"]',
                '"core/law/feedback-queue.ndjson",\n'
                '           "core/law/evolution-wake.ndjson"]', 1)
            self.assertNotEqual(bad_self, text)
            with self.assertRaises(evolution.EvolutionError):
                evolution.load_policy(_policy_file(Path(tmp) / "b", bad_self))
            # ③ [timer] 字段越闭集（走私字段）
            bad_fields = text.replace(
                '"payload_ref", "settled", "missed"]',
                '"payload_ref", "settled", "missed", "smuggled"]', 1)
            self.assertNotEqual(bad_fields, text)
            with self.assertRaises(evolution.EvolutionError):
                evolution.load_policy(_policy_file(Path(tmp) / "c", bad_fields))
        self.assertEqual(PRE["load_negative"]["rejected"], 3)
        for sec in PRE["load_negative"]["required_sections"]:
            self.assertIn(sec, evolution.REQUIRED_SECTIONS)


if __name__ == "__main__":
    unittest.main()
