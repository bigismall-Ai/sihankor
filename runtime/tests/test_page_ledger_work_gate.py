"""活页账 v2 D 席考题面（test_page_ledger_work_gate）——「同一件活只派一次」精确闸。

法源：spec-page-ledger-v2.md §5（用户 2026-12-03 定案「复用入口流量组件——
不新增意图/目标/动作三栏」）＋ core/law/taskbook-policy.toml [work] 段；执法面
py/taskbook.py（dispatch 建场前 work_status 闸／租约 seal 后 emit work_dispatch／
collect/cancel 终局 emit work_result／发射红回滚不留半行）。

考题型（每型红得起来——断言「拒」与「页在/不在」，不抄闭集字面量）：
  一、派单正例：work_dispatch 页恰公开五键（work_key/intent_id/lease_id/fence/status），
      fence=lease_id、batch=batch:run:<run_id>、by=taskbook、运行行随跑 work_key；
  二、同 work_key 换说法（全角/大小写/空白/尾标点）二派＝active 拒且点 run；
  三、done 默认拒：显式 --rerun-of 指到既有 work_dispatch 页才放，新页带 page: 引用；
  四、conflict 拒并点双方：异 fence 双派（并发页）→ work_status=conflict；
  五、unknown 退人：页账坏形（iter 红文）→ 拒派退人，不静默放行；
  六、goal 行缺项 fail-closed：不建场、不落账（复用既有槽位的负例）；
  七、发射红回滚：取消租约＋终止会话＋拆场删分支＋拒派，无半行（无页、无运行行）；
  八、终局结果页：collect merged→done（commit=合并提交）、cancel→cancelled、
      expired→expired；P-227 续收一单恰一张 done 结果页（不造假冲突）；
  九、页账旗 off＝整闸旁路：同活二派两单都成、页根零新页（旧路一字不变）；
  十、政策件增负例：gate 越闭集／goal_slot 点册外新槽位（不新增三栏）／
      outcomes 越运行账事件闭集——装载即拒；
  十一、运行行可选字段 work_key：写落闭集内不红、陌生键仍拒。

跑法（PY312 绝对路径；从 runtime 跑）：
  env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_work_gate
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（按名取命令句柄／按名跑设备）
PATHS = boot.paths(REPO)
import taskbook  # noqa: E402
from tests._tb_cli import tb_cli  # noqa: E402 共享帮手（P3-B11-OPENINGS：四处并一份）
# 待开口：taskbook 的函数级读面（dispatch／collect／cancel／runs 已有登记命令口，
# 本文件已改经 boot.call；其余 load_policy／append_run_event／load_runs／
# summarize_runs／dispatch 的假后端注入无命令口）——待设备开口
# 「可注入替身后端／可指定账路的命令口」。
from page_ledger import writer  # noqa: E402
from page_ledger.dag import heads as dag_heads  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.init import init_root  # noqa: E402
from page_ledger.policy import load_policy as page_load_policy  # noqa: E402

from tests._ledger_mode import ModeSwitch  # noqa: E402
from tests._ledger_mode import mode_session  # noqa: E402  递票通道（带票、子进程可继承）
from page_ledger.store import PageStore  # noqa: E402

from tests.test_taskbook2 import (  # noqa: E402 沙箱仓与假后端夹具同源复用
    _fake_agent, _fake_prober, _git, _sandbox,
)

POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"
PAGE_POLICY = page_load_policy()


def _tb_cli(*argv: str) -> dict:
    """经总台跑 taskbook 子命令（已登记命令口；沙箱仓经 --repo 给）。

    taskbook 的 collect／cancel 已有登记命令（CLI 注册表「taskbook」行），
    故这里改经 ``boot.call`` 走真入口，不再直调设备函数。

    实现并成一份（runtime/tests/_tb_cli.py·P3-B11-OPENINGS）：四处重复的抄本
    会各自漂；回执四格（exit/status/detail/stderr），末行 JSON 解析不出当场红。
    """
    return tb_cli(*argv)
TS = "2026-12-03T00:00:00Z"
ENV_KEYS = ("SIH_LEDGER_DB", "SIH_PAGE_LEDGER", "SIH_LEDGER_HOME",
            "SIH_BATCH_ID", "SIH_SESSION_ID")

# —— 夹具：work 判重考题书（十节既有骨架；goal 行带 ASCII 词供大小写换说法）——
WORK_SPEC = """# workgate 派单判重 · 施工图（mcode 任务书，2026-12-03）

> 你在 /tmp/workgate-sandbox/repo-wt-workgate（git worktree，基线 master，分支 law/workgate）干活。
> 一句话目标：**让 dispatch 走 work gate 只派一次**。
> 用户裁定（2026-12-03）：「同一件活只派一次。」
> 先读：py/taskbook.py、core/law/taskbook-policy.toml。

## 设计（定死，别另起）

1. dispatch 建场前查 work_status；租约 seal 后 emit work_dispatch。
2. collect/cancel 终局 emit work_result。

## 执行受阻协议

宿主闸挡解释器时：绕行命令 `uv run --no-project --python-preference only-system python3` 优先用。

## 考题（先红后绿，新测试件 runtime/tests/test_page_ledger_work_gate.py）

先红：同 work_key 换说法二派必红。

## 验收（照抄进报告）

`cd runtime && python3 -m unittest discover -s tests -k work_gate`；仓根 `python3 py/gates.py` 对照零回归。

## 边界

不 push、不合并、不 sign。commit（--no-verify）：`feat: workgate 派单判重`

## 报告格式

①先红后绿摘录 ②改动清单 ③考题实跑 ④验收照抄 ⑤偏差如实 ⑥遗留

## 补笔条款

重渲落点：AGENTS.md 与 HANDBOOK.md；重渲时序：最终提交之后跑。
"""

# 换说法夹具：同 work_key（全角空白＋大小写＋尾标点差异；H1 改名换分支，
# 让「拒」只能来自 work 闸而不是「分支已在场」）。
WORK_SPEC_REWORD = WORK_SPEC.replace(
    "# workgate 派单判重 · 施工图", "# workgate 派单判重二 · 施工图").replace(
    "> 一句话目标：**让 dispatch 走 work gate 只派一次**。",
    "> 一句话目标：**让 DISPATCH 走　work　gate 只派一次**！！").replace(
    "`cd runtime && python3 -m unittest discover -s tests -k work_gate`；仓根"
    " `python3 py/gates.py` 对照零回归。",
    "`CD RUNTIME && python3  -m unittest discover -s tests -k work_gate`；仓根"
    " `python3 py/gates.py` 对照零回归！")

# goal 行缺项夹具：goal 槽位在场（节标题含「一句话目标」——lint 绿）但全书无
# 「一句话：」目标行——work_key 源缺项，fail-closed 退人。
WORK_SPEC_NO_GOAL = WORK_SPEC.replace(
    "# workgate 派单判重 · 施工图", "# workgate 缺目标行 · 施工图").replace(
    "> 一句话目标：**让 dispatch 走 work gate 只派一次**。\n",
    "\n## 一句话目标＋裁定原话\n\n用户裁定（2026-12-03）：「同一件活只派一次。」\n")


def _genesis(root: Path) -> None:
    """页根 init＋genesis 锚（空账只允许 genesis——双写前提）。"""
    init_root(root)
    ar = "ar:" + "a" * 64
    writer.emit(root=root, kind="genesis", entity_key=ar,
                semantic_key={"archive_root": ar},
                decision={"archive_root": ar, "archive_page_count": 0},
                payload={"archive_root": ar, "archive_page_count": 0,
                         "ledger_version": "page-v1", "created_at": TS},
                parents=[], by="moc", via="work-gate-test",
                batch_id="batch:control", ts=TS, policy=PAGE_POLICY)


class GateBase(unittest.TestCase):
    """共用夹具：沙箱仓（真 git）＋临时页根/临时库；页账旗 on；收尾还原环境。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="work-gate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = _sandbox(self.tmp)
        self.page_root = self.tmp / "pageroot"
        self.db = self.tmp / "ledger.sqlite"
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        self.addCleanup(self._restore_env)
        self.setenv("SIH_LEDGER_DB", str(self.db))
        self.policy = taskbook.load_policy(POLICY_PATH)
        _genesis(self.page_root)
        # 模式开关（沙箱政策件；旧旗已作废——见 runtime/tests/_ledger_mode.py）。
        self._mode_switch = ModeSwitch()
        self.addCleanup(self._mode_switch.close)
        self.flag_on()

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def setenv(self, key: str, value: str | None) -> None:
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value

    def flag_on(self) -> None:
        """双写开着——模式判据走**沙箱政策件**的 [page.mode] 段（旧旗 SIH_PAGE_LEDGER 已作废）。"""
        self._mode_switch.on()
        self.setenv("SIH_LEDGER_HOME", str(self.page_root))

    def flag_off(self) -> None:
        self._mode_switch.off()
        self.setenv("SIH_LEDGER_HOME", None)

    # ── 动作 ─────────────────────────────────────────────────────────────
    def dispatch(self, spec_text: str, *, name: str = "workgate.md",
                 branch: str | None = None, rerun_of: str = "",
                 runner=None) -> dict:
        spec = self.repo / name
        spec.write_text(spec_text, encoding="utf-8")
        return taskbook.dispatch(spec, policy=self.policy, backend="mcode-exec",
                                 seat="g", branch=branch, repo_dir=self.repo,
                                 runner=runner or _fake_agent(True),
                                 prober=_fake_prober, rerun_of=rerun_of)

    def collect(self, run_id: str) -> dict:
        # 已登记命令口：taskbook collect（沙箱仓经 --repo／--main-checkout 给）。
        return _tb_cli("collect", run_id, "--repo", str(self.repo),
                       "--main-checkout", str(self.repo), "--wait", "1")

    def cancel(self, run_id: str) -> dict:
        # 已登记命令口：taskbook cancel（沙箱仓经 --repo 给）。
        # 沙盒约定随调用带过去（B-035）：模式装载缝只对本进程有效——子进程按法源
        # 缺省（页账写路）走会因缺页根 fail-closed；把同一形态经递票通道（带非空票）
        # 传给子进程（设备怎么读票一个字不动）。
        mode = self._mode_switch._current()
        with mode_session(read_mode=mode["read_mode"], write_mode=mode["write_mode"],
                          ticket="b035-workgate-cancel"):
            return _tb_cli("cancel", run_id, "--repo", str(self.repo))

    # ── 读数 ─────────────────────────────────────────────────────────────
    def pages(self) -> list[dict]:
        return list(PageStore(self.page_root, policy=PAGE_POLICY).iter_pages())

    def work_pages(self, kind: str) -> list[dict]:
        return [p for p in self.pages() if p.get("kind") == kind]

    def run_rows(self) -> list[dict]:
        ledger = self.repo / str(self.policy["runs"]["path"])
        rows, problems = taskbook.load_runs(ledger, self.policy)
        self.assertEqual(problems, [], "运行账装载须绿")
        return rows

    def lease_rows(self) -> list[dict]:
        import lease  # noqa: PLC0415
        # 待开口：lease 的函数级读面（load_policy／load_ledger／seal／renew／cancel／
        # derive／append_event 等）无命令口——CLI 注册表「lease」行只有 status／renew／
        # cancel／sweep 四口，且都只认本仓（无 --repo 参数）；待设备开口
        # 「可指定账路/仓位的命令口」。
        lease_policy = lease.load_policy()
        path = self.repo / str(lease_policy["ledger"]["path"])
        rows, problems = lease.load_ledger(path, lease_policy)
        self.assertEqual(problems, [], "租约账装载须绿")
        return rows

    def branches(self) -> list[str]:
        out = _git(self.repo, "branch", "--list", "--format=%(refname:short)",
                   check=True).stdout
        return [ln.strip() for ln in out.splitlines() if ln.strip()]


class DispatchPageTest(GateBase):
    """一：派单正例——work_dispatch 页恰公开五键＋运行行随跑 work_key。"""

    def test_01_dispatch_emits_work_dispatch_page(self) -> None:
        res = self.dispatch(WORK_SPEC)
        self.assertEqual(res["status"], "ok", res.get("detail"))
        wk = res["detail"]["work_key"]
        self.assertRegex(wk, r"^wk:[0-9a-f]{64}$")
        pages = self.work_pages("work_dispatch")
        self.assertEqual(len(pages), 1, "恰一张派工页")
        page = pages[0]
        public = page["public"]
        self.assertEqual(set(public), {"work_key", "intent_id", "lease_id",
                                       "fence", "status"}, "公开恰五键（无原文无 ops）")
        self.assertEqual(public["work_key"], wk)
        self.assertRegex(public["intent_id"], r"^ih:[0-9a-f]{16}$")
        self.assertEqual(public["status"], "active")
        self.assertEqual(public["fence"], public["lease_id"], "fence=lease_id")
        self.assertEqual(page["batch_id"], f"batch:run:{res['detail']['run_id']}")
        self.assertEqual(page["by"], "taskbook")
        self.assertIn(f"lease:{public['lease_id']}", page["refs"])
        # fence 与租约账对表：sealed 行的 lease_id 即 fence
        sealed = [r for r in self.lease_rows() if r.get("event") == "sealed"]
        self.assertIn(public["lease_id"], {str(r.get("lease_id")) for r in sealed})
        # 运行行随跑 work_key（可选字段）
        rows = [r for r in self.run_rows() if r.get("event") == "dispatched"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].get("work_key"), wk)
        self.assertNotIn("commitment", page)
        self.assertNotIn("content_ref", page)
        self.assertNotIn("ops", page)


class ActiveGateTest(GateBase):
    """二：同 work_key（换说法/同文）二派＝active 拒且点 run；不建场不落账。"""

    def test_02_reworded_same_work_blocked_active(self) -> None:
        first = self.dispatch(WORK_SPEC)
        self.assertEqual(first["status"], "ok")
        wt_before = sorted(p.name for p in self.tmp.iterdir() if p.is_dir())
        second = self.dispatch(WORK_SPEC_REWORD, name="reword.md",
                               branch="law/workgate-alt")
        self.assertEqual(second["status"], "reject")
        detail = second["detail"]
        self.assertEqual(detail["status"], "active")
        self.assertIn("active", detail["reason"])
        self.assertEqual(detail["work_key"], first["detail"]["work_key"],
                         "换说法同键（wk-v1 规范形）")
        self.assertIn(first["detail"]["run_id"], detail["runs"], "点 run")
        self.assertTrue(detail["pages"], "点名既有派工页")
        self.assertEqual(len([r for r in self.run_rows()
                              if r.get("event") == "dispatched"]), 1, "无第二单运行行")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir() if p.is_dir()),
                         wt_before, "不建新场")
        self.assertEqual(len(self.work_pages("work_dispatch")), 1, "无第二张派工页")

    def test_03_identical_respec_blocked_active(self) -> None:
        first = self.dispatch(WORK_SPEC)
        self.assertEqual(first["status"], "ok")
        again = self.dispatch(WORK_SPEC, name="again.md", branch="law/workgate-again")
        self.assertEqual(again["status"], "reject")
        self.assertEqual(again["detail"]["status"], "active")


class DoneGateTest(GateBase):
    """三：done 默认拒；显式 --rerun-of 指到既有 work_dispatch 页才放。"""

    def test_04_done_requires_rerun_of(self) -> None:
        first = self.dispatch(WORK_SPEC)
        run_id = first["detail"]["run_id"]
        dispatch_page = self.work_pages("work_dispatch")[0]
        col = self.collect(run_id)
        self.assertEqual(col["status"], "ok", col.get("detail"))
        results = self.work_pages("work_result")
        self.assertEqual(len(results), 1, "一单恰一张结果页")
        self.assertEqual(results[0]["public"]["outcome"], "done")
        # 结果页 commit＝合并提交（合并收尾后续还有台账清位/运行行提交——按提交信息定位）
        log = _git(self.repo, "log", "--format=%H %s", check=True).stdout
        merge_commit = next(ln.split()[0] for ln in log.splitlines()
                            if "taskbook 合并收尾" in ln)
        self.assertEqual(results[0]["public"]["commit"], merge_commit, "commit=合并提交")
        self.assertIn(f"page:{dispatch_page['page_id']}", results[0]["refs"])
        # done 默认拒
        denied = self.dispatch(WORK_SPEC, name="again.md", branch="law/workgate-again")
        self.assertEqual(denied["status"], "reject")
        self.assertEqual(denied["detail"]["status"], "done")
        self.assertIn("rerun", denied["detail"]["reason"])
        # 显式 rerun_of 指错（不在册页 id）仍拒
        bad = self.dispatch(WORK_SPEC, name="again2.md", branch="law/workgate-again2",
                            rerun_of="pg:" + "9" * 64)
        self.assertEqual(bad["status"], "reject")
        self.assertEqual(bad["detail"]["status"], "done")
        # 指对才放：新派工页带 page: 引用指回旧页（替身写新考题件——master 已并入
        # 首单产物，替身必须留新改动才有的可提交）
        def rerun_agent(argv, cwd, out_path, err_path):
            (cwd / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
            (cwd / "runtime" / "tests" / "test_tb2_probe_r2.py").write_text(
                "import unittest\n\n\nclass T2(unittest.TestCase):\n"
                "    def test_green(self):\n        self.assertTrue(True)\n",
                encoding="utf-8")
            _git(cwd, "add", "-A")
            _git(cwd, "commit", "--no-verify", "-m", "feat: workgate rerun 微批（考题件＋补笔）")
            out_path.write_text("rerun done\n", encoding="utf-8")
            err_path.write_text("", encoding="utf-8")
            return 0

        rerun = self.dispatch(WORK_SPEC, name="rerun.md", branch="law/workgate-r2",
                              rerun_of=dispatch_page["page_id"], runner=rerun_agent)
        self.assertEqual(rerun["status"], "ok", rerun.get("detail"))
        self.assertEqual(rerun["detail"].get("rerun_of"), dispatch_page["page_id"])
        dispatches = self.work_pages("work_dispatch")
        self.assertEqual(len(dispatches), 2)
        second = next(p for p in dispatches
                      if p["batch_id"] == f"batch:run:{rerun['detail']['run_id']}")
        self.assertIn(f"page:{dispatch_page['page_id']}", second["refs"])
        self.assertEqual(second["public"]["status"], "active")


class ConflictGateTest(GateBase):
    """四：异 fence 双派（并发页）→ conflict 拒并点双方。"""

    def test_05_conflict_names_both_sides(self) -> None:
        first = self.dispatch(WORK_SPEC)
        self.assertEqual(first["status"], "ok")
        wk = first["detail"]["work_key"]
        sources = taskbook._work_sources(WORK_SPEC, self.policy)
        genesis_id = next(p["page_id"] for p in self.pages()
                          if p.get("kind") == "genesis")
        # 旁路双派（并发：同落 genesis 后，互不为祖先）——模拟闸前竞态
        race_ctx = {"work_key": wk, "intent_id": sources["intent_id"], "rerun_of": ""}
        draft = taskbook._work_dispatch_draft(
            race_ctx, lease_row={"lease_id": "lease-race-2"}, run_id="run-race",
            ts="2026-12-03T00:01:00Z", policy=self.policy)
        writer.emit(root=self.page_root, policy=PAGE_POLICY, parents=(genesis_id,),
                    **draft)
        denied = self.dispatch(WORK_SPEC, name="again.md", branch="law/workgate-again")
        self.assertEqual(denied["status"], "reject")
        detail = denied["detail"]
        self.assertEqual(detail["status"], "conflict")
        self.assertIn("conflict", detail["reason"])
        self.assertEqual(len(detail["pages"]), 2, "点双方")
        self.assertIn(self.work_pages("work_dispatch")[0]["page_id"], detail["pages"])


class UnknownGateTest(GateBase):
    """五：页账坏形（iter 红文）→ unknown 退人，不静默放行。"""

    def test_06_corrupt_page_returns_to_human(self) -> None:
        sources = taskbook._work_sources(WORK_SPEC, self.policy)
        ctx = {"work_key": taskbook._work_key_of(WORK_SPEC, self.policy),
               "intent_id": sources["intent_id"], "rerun_of": ""}
        draft = taskbook._work_dispatch_draft(
            ctx, lease_row={"lease_id": "lease-bad"}, run_id="run-bad",
            ts="2026-12-03T00:01:00Z", policy=self.policy)
        writer.emit(root=self.page_root, policy=PAGE_POLICY, **draft)
        page = [p for p in self.pages()
                if p["public"].get("lease_id") == "lease-bad"][0]
        path = PageStore(self.page_root, policy=PAGE_POLICY).path_for(page["page_id"])
        broken = json.loads(path.read_text(encoding="utf-8"))
        broken["public"]["status"] = 42          # 坏形（非 canonical、page_id 不符）
        path.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
        res = self.dispatch(WORK_SPEC)
        self.assertEqual(res["status"], "reject")
        self.assertEqual(res["detail"]["status"], "unknown")
        self.assertIn("退人", res["detail"]["reason"])


class FailClosedSourceTest(GateBase):
    """六：goal 行缺项 fail-closed——不建场、不落账、不落页。"""

    def test_07_missing_goal_line_rejected(self) -> None:
        res = self.dispatch(WORK_SPEC_NO_GOAL, name="nogoal.md")
        self.assertEqual(res["status"], "reject")
        detail = res["detail"]
        self.assertIn("fail-closed", detail["reason"])
        self.assertIn("intent_id", detail["missing"])
        self.assertIn("goal", detail["missing"])
        self.assertNotIn("action", detail["missing"], "验收槽在场不算缺")
        self.assertEqual([r for r in self.run_rows()
                          if r.get("event") == "dispatched"], [], "无运行行")
        self.assertNotIn("law/nogoal", self.branches(), "不建场（分支未起）")
        self.assertEqual(self.work_pages("work_dispatch"), [], "无派工页")


class RollbackTest(GateBase):
    """七：发射红回滚——取消租约＋拆场删分支＋拒派，无半行。"""

    def test_08_emit_failure_rolls_back(self) -> None:
        original = writer.emit

        def boom(*, root, kind, **kwargs):
            if kind == "work_dispatch":
                raise PageLedgerError("注入红：work_dispatch 发射失败")
            return original(root=root, kind=kind, **kwargs)

        writer.emit = boom
        self.addCleanup(setattr, writer, "emit", original)
        # 零提交替身（租约纪律：基线后有提交的租约不许取消——改走 collect 验收；
        # 发射红回滚的形态＝会话刚起、零提交，与替身形状一致）
        res = self.dispatch(WORK_SPEC, runner=_fake_agent(False))
        self.assertEqual(res["status"], "reject")
        detail = res["detail"]
        self.assertIn("work_dispatch 页发射红", detail["reason"])
        self.assertIn("不留半行", detail["reason"])
        steps = detail["rollback"]["steps"]
        self.assertTrue(any("租约已取消" in s for s in steps), steps)
        self.assertTrue(any("工地已拆" in s for s in steps), steps)
        self.assertTrue(any("分支已删" in s or "分支已不在场" in s for s in steps), steps)
        self.assertEqual(self.work_pages("work_dispatch"), [], "无派工页")
        self.assertEqual([r for r in self.run_rows()
                          if r.get("event") == "dispatched"], [], "无运行行")
        cancelled = [r for r in self.lease_rows()
                     if r.get("event") == "cancelled"
                     and str(r.get("note", "")).startswith("work_dispatch 页发射红")]
        self.assertEqual(len(cancelled), 1, "租约已落取消行（不留无主工地）")
        self.assertNotIn("law/workgate", self.branches(), "分支已删（重派可走）")
        wt_dir = self.tmp / "repo-wt-workgate"
        self.assertFalse(wt_dir.exists(), "工地已拆")


class ResultPageTest(GateBase):
    """八：终局结果页——merged→done／cancel→cancelled／expired→expired／P-227 恰一张。"""

    def _other_spec(self, title: str) -> str:
        return (WORK_SPEC.replace("workgate 派单判重", title)
                .replace("**让 dispatch 走 work gate 只派一次**。",
                         f"**{title} 的活**。"))

    def test_09_cancel_emits_cancelled_result(self) -> None:
        # 零提交替身（租约纪律：有提交的租约不许取消——正规取消的形态＝废弃零提交工单）
        res = self.dispatch(WORK_SPEC, runner=_fake_agent(False))
        run_id = res["detail"]["run_id"]
        self.assertEqual(self.cancel(run_id)["status"], "ok")
        results = self.work_pages("work_result")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["public"]["outcome"], "cancelled")
        self.assertEqual(results[0]["public"]["commit"], "")
        dispatch_page = self.work_pages("work_dispatch")[0]
        self.assertIn(f"page:{dispatch_page['page_id']}", results[0]["refs"])
        manifest = [p for p in self.pages() if p.get("kind") == "batch_manifest"]
        self.assertEqual(len(manifest), 1, "终局后批收口恰一份清单")
        self.assertEqual(manifest[0]["batch_id"], f"batch:run:{run_id}")

    def test_10_expired_emits_expired_result(self) -> None:
        def empty_agent(argv, cwd, out_path, err_path):
            out_path.write_text("", encoding="utf-8")
            err_path.write_text("", encoding="utf-8")
            return 0

        res = self.dispatch(self._other_spec("workgate 零产"), runner=empty_agent)
        run_id = res["detail"]["run_id"]
        col = self.collect(run_id)
        self.assertEqual(col["status"], "reject")
        self.assertIn("expired", col["detail"]["reason"])
        results = self.work_pages("work_result")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["public"]["outcome"], "expired")

    def test_11_p227_resume_single_done_result(self) -> None:
        """stdout 空但分支有提交（P-227 续收）→ 恰一张 done 结果页，无 expired 页。"""
        def silent_agent(argv, cwd, out_path, err_path):
            (cwd / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
            (cwd / "runtime" / "tests" / "test_tb2_probe.py").write_text(
                "import unittest\n\n\nclass T(unittest.TestCase):\n"
                "    def test_green(self):\n        self.assertTrue(True)\n",
                encoding="utf-8")
            (cwd / "AGENTS.md").write_text("AGENTS-STUB-CANONICAL\n", encoding="utf-8")
            (cwd / "docs").mkdir(parents=True, exist_ok=True)
            (cwd / "docs" / "HANDBOOK.md").write_text(
                "HANDBOOK-STUB-CANONICAL\n", encoding="utf-8")
            _git(cwd, "add", "-A")
            _git(cwd, "commit", "--no-verify", "-m", "feat: tb2 假后端微批（考题件＋补笔）")
            out_path.write_text("", encoding="utf-8")   # stdout 空＝P-227 触发形
            err_path.write_text("", encoding="utf-8")
            return 0

        res = self.dispatch(self._other_spec("workgate 续收"), runner=silent_agent)
        run_id = res["detail"]["run_id"]
        col = self.collect(run_id)
        self.assertEqual(col["status"], "ok", col.get("detail"))
        results = self.work_pages("work_result")
        self.assertEqual(len(results), 1, "一单恰一张结果页（续收不留痕页）")
        self.assertEqual(results[0]["public"]["outcome"], "done")


class GateOffTest(GateBase):
    """九：页账旗 off＝整闸旁路（同活二派两单都成、页根零新页）。"""

    def test_12_flag_off_bypasses_gate(self) -> None:
        self.flag_off()
        first = self.dispatch(WORK_SPEC)
        self.assertEqual(first["status"], "ok")
        second = self.dispatch(WORK_SPEC_REWORD, name="reword.md",
                               branch="law/workgate-alt")
        self.assertEqual(second["status"], "ok", "旁路：不判重（旧行为）")
        self.assertNotIn("work_key", first["detail"])
        self.assertEqual([p for p in self.pages() if p.get("kind") != "genesis"],
                         [], "页根零新页")


class PolicyClosureTest(GateBase):
    """十：政策件增负例（装载即拒）＋十一：运行行可选字段闭集。"""

    def _mutated_policy(self, old: str, new: str) -> Path:
        text = POLICY_PATH.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path = self.tmp / "policy-mutated.toml"
        path.write_text(text.replace(old, new), encoding="utf-8")
        return path

    def test_13_gate_value_out_of_closure_rejected(self) -> None:
        path = self._mutated_policy('gate = "hard"', 'gate = "soft"')
        with self.assertRaises(taskbook.PolicyError):
            taskbook.load_policy(path)

    def test_14_new_column_slot_rejected(self) -> None:
        """不新增三栏的负例：goal_slot 点册外新槽位＝拒载。"""
        path = self._mutated_policy('goal_slot = "goal"',
                                    'goal_slot = "new_intent_column"')
        with self.assertRaises(taskbook.PolicyError) as ctx:
            taskbook.load_policy(path)
        self.assertIn("骨架槽位册", str(ctx.exception))

    def test_15_outcome_out_of_events_closure_rejected(self) -> None:
        path = self._mutated_policy('cancelled = "cancelled"',
                                    'cancelled = "cancelled"\nexploded = "boom"')
        with self.assertRaises(taskbook.PolicyError):
            taskbook.load_policy(path)

    def test_16_run_row_work_key_in_closure_and_stray_key_rejected(self) -> None:
        ledger = self.repo / str(self.policy["runs"]["path"])
        row = taskbook.append_run_event(
            {"run_id": "r-field", "event": "dispatched", "ts": "2026-12-03T00:00:00Z",
             "spec_path": "spec.md", "spec_sha256": "sha", "branch": "b",
             "worktree": "/tmp/wt", "backend": "mcode-exec", "seat": "g",
             "session_pid": 0, "output_file": "out.txt", "note": "", "steps": [],
             "work_key": "wk:" + "a" * 64},
            ledger, self.policy)
        self.assertEqual(row["work_key"], "wk:" + "a" * 64)
        rows, problems = taskbook.load_runs(ledger, self.policy)
        self.assertEqual(problems, [])
        self.assertTrue(any(r.get("work_key") == "wk:" + "a" * 64 for r in rows))
        with self.assertRaises(taskbook.PolicyError):
            taskbook.append_run_event(
                {"run_id": "r-stray", "event": "dispatched", "ts": "2026-12-03T00:00:01Z",
                 "spec_path": "spec.md", "spec_sha256": "sha", "branch": "b",
                 "worktree": "/tmp/wt", "backend": "mcode-exec", "seat": "g",
                 "session_pid": 0, "output_file": "out.txt", "note": "", "steps": [],
                 "goal_text": "越闭集的陌生键"},
                ledger, self.policy)


if __name__ == "__main__":
    unittest.main()
