"""任务书二期面执法面（dispatch／collect／机械合并收尾）：考题九型——纯机械面。

法源：core/law/taskbook-policy.toml（三期面判据：[dispatch] 建场与硬闸／[collect] 冲突分类
处置闭集与中止条件闭集／[runs] 事件型闭集与字段闭集）；后端闭集引 core/law/redblue-tool.toml
（单一事实源，不抄）。测试里不抄闭集进断言字面量——闭集的真身在政策件。

考题九型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① dispatch 硬闸：lint 红的书→拒派并逐条点名；不建场、不落账；
  ② dispatch 正例：好书（夹具）→建场（worktree＋分支）＋落账 dispatched（假后端夹具）；
  ③ collect 收口红：close 五项有一红→停 collected(红) 态，不进合并，主检出不动；
  ④ 机械合并收尾·台账冲突：双侧台账行冲突→自动并集解（行数＝双侧并集、按 ts 排序、无标记残留）；
  ⑤ 机械合并收尾·生成物冲突：AGENTS 冲突→取侧＋重渲＋渲后 diff 空；
  ⑥ 机械合并收尾·代码冲突：engine.py 冲突→中止退人（master 不动、报告点名）；
  ⑦ 主检出脏检查：非台账随跑行的未提交改动→dispatch／collect 双向都拒（防卷入）；
  ⑧ 事件账闭集：越型事件／缺字段拒载；重放可算汇总；
  ⑨ 冒烟（真调一单）：走真 mcode-exec 后端的全链——烧 token 且要真后端，
     默认跳过；开跑：`SIH_TASKBOOK2_SMOKE=1 python3 -m unittest ... -k smoke`（真调实录见交付报告）。
  ⑩ merge-review-shadow 件1 接进：commit 主题行还须过固定模板 lint
     （判据住 core/law/merge-review-policy.toml；接进点 py/taskbook.py check_commit_prefix）。

诚实面（前置说明，不藏）：本件的 close 五项在沙箱仓里跑的是**替身**（py/gates.py 替身出与
真 gates 同形的末行 JSON；py/guide.py 替身渲 AGENTS；runtime/bin/sih 替身渲 HANDBOOK）——
真 gates 两趟（含 Rust 核心构建与 Lean 证书链）不在单测里跑，在批次验收段实跑，读数见交付报告。
替身与真件出同形末行 JSON（tool/status/detail.failed），走的判定代码是同一条。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import taskbook  # noqa: E402 任务书闸执法面（py/taskbook.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin  # noqa: E402 形态钉住（R128.1）〔账本线侧：形态钉住保留〕

POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"

# —— 夹具一：lint 正样本（施工型书：十节齐、零唠叨词、零红蓝交叉）——
GOOD_SPEC = """# tb2 派单微批 · 施工图（mcode 任务书，2026-11-16）

> 你在 /tmp/tb2-sandbox/repo-wt-tb2（git worktree，基线 master，分支 law/tb2）干活。
> 一句话目标：**把派单链的二期待遇补上，并留一行可查的账**。
> 用户裁定（2026-11-16）：「这段流程必须机械。」
> 先读：py/taskbook.py、core/law/taskbook-policy.toml。

## 设计（定死，别另起）

1. 派单面：lint 硬闸 → 建场 → 异步起会话 → 落账 dispatched。
2. 收尾面：close 五项自动跑 → 机械合并收尾五步。

## 执行受阻协议

宿主闸挡解释器时：绕行命令 `uv run --no-project --python-preference only-system python3` 优先用。

## 考题（先红后绿，新测试件 runtime/tests/test_tb2_probe.py）

先红：派单面与收尾面各自缺件时报红；修前实测红点＝lint 红不拒派。

## 验收（照抄进报告）

`cd runtime && python3 -m unittest discover -s tests`；仓根 `python3 py/gates.py` 对照零回归。

## 边界

不 push、不合并、不 sign。commit（--no-verify）：`feat: tb2 派单微批`

## 报告格式

①先红后绿摘录 ②改动清单 ③考题实跑 ④验收照抄 ⑤偏差如实 ⑥遗留

## 补笔条款

重渲落点：AGENTS.md 与 HANDBOOK.md；重渲时序：最终提交之后跑。
"""

# —— 夹具二：lint 负样本（缺受阻协议节＋唠叨词——两条红都要点名）——
BAD_SPEC = """# tb2 坏书 · 施工图（mcode 任务书，2026-11-16）

> 你在 /tmp/tb2-sandbox/repo-wt-bad（git worktree，基线 master，分支 law/bad）干活。
> 一句话目标：**造两处红**：缺受阻协议节，再加一个唠叨词**。用户裁定（2026-11-16）：「机械。」
> 先读：py/taskbook.py。

## 设计（定死，别另起）

务必先对表 master 再动手。

## 考题（先红后绿，新测试件 runtime/tests/test_tb2_probe.py）

先红：lint 两条红。

## 验收（照抄进报告）

`cd runtime && python3 -m unittest discover -s tests`。

## 边界

不 push、不合并、不 sign。commit（--no-verify）：`feat: tb2 坏书`

## 报告格式

①先红后绿摘录 ②改动清单 ③考题实跑 ④验收照抄 ⑤偏差如实 ⑥遗留

## 补笔条款

重渲落点：AGENTS.md 与 HANDBOOK.md；重渲时序：最终提交之后跑。
"""

# —— 夹具三：沙箱仓的替身件（出与真件同形的产物／末行 JSON）——
GUIDE_STUB = '''#!/usr/bin/env python3
"""替身 guide（单测用）：渲 AGENTS.md。"""
from pathlib import Path

Path("AGENTS.md").write_text("AGENTS-STUB-CANONICAL\\n", encoding="utf-8")
'''

SIH_STUB = '''#!/usr/bin/env python3
"""替身 runtime/bin/sih（单测用）：渲 HANDBOOK（--check ＝ 逐字节对表）。"""
import sys
from pathlib import Path

CANON = "HANDBOOK-STUB-CANONICAL\\n"
p = Path("docs/HANDBOOK.md")
if "--check" in sys.argv:
    sys.exit(0 if p.is_file() and p.read_text(encoding="utf-8") == CANON else 1)
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(CANON, encoding="utf-8")
'''

GATES_STUB = '''#!/usr/bin/env python3
"""替身 gates（单测用）：出与真 gates 同形的末行 JSON。"""
import json

print("  [stub] gates 替身跑完")
print(json.dumps({"tool": "gates", "status": "ok",
                  "detail": {"failed": []}, "forms_pending": []}, ensure_ascii=False))
'''

PROBE_GREEN = '''"""收口闸探针（二期面沙箱夹具）：一行绿。"""

import unittest


class Taskbook2ProbeTest(unittest.TestCase):
    def test_probe_green(self):
        self.assertTrue(True)
'''

CANNED_OUTPUT = """假后端产出：一单完工的工作（提交＋考题件＋补笔重渲）。
"""


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 红：{proc.stdout}{proc.stderr}")
    return proc


def _ledger_row(ts: str, commit: str) -> str:
    return json.dumps({"ts": ts, "commit": commit, "dirty": False,
                       "gates": {"自检": "ok"}, "gates_sha": "stub"}, ensure_ascii=False)


def _sandbox(tmp: Path) -> Path:
    """造沙箱仓：master 分支＋替身件＋基线台账行（够跑 dispatch／collect 与合并收尾）。"""
    repo = tmp / "repo"
    (repo / "py").mkdir(parents=True)
    (repo / "runtime" / "bin").mkdir(parents=True)
    (repo / "core" / "law").mkdir(parents=True)
    (repo / "py" / "guide.py").write_text(GUIDE_STUB, encoding="utf-8")
    (repo / "py" / "gates.py").write_text(GATES_STUB, encoding="utf-8")
    (repo / "runtime" / "bin" / "sih").write_text(SIH_STUB, encoding="utf-8")
    (repo / "core" / "law" / "gate-ledger.ndjson").write_text(
        _ledger_row("2026-11-16T00:00:00Z", "0" * 40) + "\n", encoding="utf-8")
    _git(repo, "init", "-b", "master")
    _git(repo, "config", "user.email", "tb2@example.com")
    _git(repo, "config", "user.name", "tb2")
    _git(repo, "add", "-A")
    _git(repo, "commit", "--no-verify", "-m", "chore: 沙箱基线")
    return repo


def _fake_prober(argv: list[str]) -> tuple[int, str, str]:
    """替身探活（单测用）：零 token 恒绿。"""
    return 0, "stub", ""


def _fake_agent(with_commit: bool = True,
                msg: str = "feat: tb2 假后端微批（考题件＋补笔）"):
    """假后端（单测用）：在 worktree 里造一单「完工」的工作，并写会话产物。

    with_commit=False 时不提交——用来造 close 五项有红的场景。
    msg 可换提交信息——造「主题行不合固定模板」的负例（merge-review 件1 接进考题用）。
    """
    def runner(argv: list[str], cwd: Path, out_path: Path, err_path: Path) -> int:
        if with_commit:
            (cwd / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
            (cwd / "runtime" / "tests" / "test_tb2_probe.py").write_text(
                PROBE_GREEN, encoding="utf-8")
            (cwd / "AGENTS.md").write_text("AGENTS-STUB-CANONICAL\n", encoding="utf-8")
            (cwd / "docs").mkdir(parents=True, exist_ok=True)
            (cwd / "docs" / "HANDBOOK.md").write_text(
                "HANDBOOK-STUB-CANONICAL\n", encoding="utf-8")
            _git(cwd, "add", "-A")
            _git(cwd, "commit", "--no-verify", "-m", msg)
        out_path.write_text(CANNED_OUTPUT, encoding="utf-8")
        err_path.write_text("", encoding="utf-8")
        return 0
    return runner


def _dispatch(repo: Path, spec_text: str, name: str = "spec.md",
              with_commit: bool = True, branch: str | None = None,
              commit_msg: str | None = None) -> dict:
    """在沙箱仓里派一单（假后端）——回 dispatch 的结果字典。"""
    policy = taskbook.load_policy(POLICY_PATH)
    spec = repo / name
    spec.write_text(spec_text, encoding="utf-8")
    runner = (_fake_agent(with_commit, commit_msg) if commit_msg is not None
              else _fake_agent(with_commit))
    return taskbook.dispatch(spec, policy=policy, backend="mcode-exec", seat="g",
                             branch=branch, repo_dir=repo, runner=runner,
                             prober=_fake_prober)


class Taskbook2DispatchTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """① lint 硬闸拒派 ② 建场＋落账 dispatched。"""

    def test_01_lint_red_refuses_dispatch(self):
        """lint 红的书→拒派且逐条点名；不建场、不落账。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            res = _dispatch(repo, BAD_SPEC, name="bad.md")
            self.assertEqual(res["status"], "reject", "lint 红的书没被拒派")
            vids = [v.get("id") for v in res["detail"].get("violations", [])]
            self.assertTrue(vids, "拒派时没有点名任何 violation")
            self.assertIn("no_blocked_protocol", vids)
            self.assertIn("nagging", vids)
            # 不建场：仓里没有新分支
            branches = _git(repo, "branch", "--list").stdout
            self.assertNotIn("law/", branches, "拒派时仍建了场")
            # 不落账：运行账不在场
            self.assertFalse((repo / "core" / "law" / "taskbook-runs.ndjson").exists(),
                             "拒派时仍落了运行账")

    def test_02_good_spec_builds_site_and_ledger(self):
        """好书→建场（worktree＋分支）＋落账 dispatched（假后端）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            res = _dispatch(repo, GOOD_SPEC)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            detail = res["detail"]
            wt = Path(detail["worktree"])
            self.assertTrue(wt.is_dir(), "worktree 没建起来")
            self.assertEqual(detail["branch"], "law/tb2")
            code = _git(repo, "rev-parse", "--verify", "refs/heads/law/tb2").returncode
            self.assertEqual(code, 0, "分支没建起来")
            # 会话产物落盘（异步起完即返回）
            self.assertTrue(Path(detail["output_file"]).is_file(), "会话产物没落盘")
            # 运行账落一行 dispatched
            ledger = repo / "core" / "law" / "taskbook-runs.ndjson"
            rows, problems = taskbook.load_runs(ledger, taskbook.load_policy(POLICY_PATH))
            self.assertEqual(problems, [], "运行账装载即验没过")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["event"], "dispatched")
            self.assertEqual(rows[0]["run_id"], detail["run_id"])
            self.assertEqual(rows[0]["branch"], "law/tb2")
            self.assertTrue(rows[0]["spec_sha256"])
            # 纪律三行随书喂入：会话提示里有三行
            session = json.loads(
                (Path(detail["output_file"]).parent / "session.json").read_text(encoding="utf-8"))
            self.assertTrue(session["prompt_sha256"])
            self.assertTrue(Path(detail["output_file"]).read_text(encoding="utf-8").strip())


class Taskbook2CollectTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """③ close 有红不进合并 ⑦ 主检出脏双向拒 ＋ 全链绿样例。"""

    def test_03b_empty_stdout_with_branch_commits_still_collects(self):
        """P-227：会话 stdout 空（超时/断流写 stderr）但**分支有提交** ⇒ 按分支
        产物续收——close 五项照跑、走通合并，不再「会话无产物」退人（那正是
        逼出「补合并」的口子，用户 2026-12-01 令堵住）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))

            def silent_agent(argv, cwd, out_path, err_path):
                """假后端：干真活（提交）但 stdout 空、stderr 记超时——r3 棒实况。"""
                (cwd / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
                (cwd / "runtime" / "tests" / "test_tb2_probe.py").write_text(
                    PROBE_GREEN, encoding="utf-8")
                (cwd / "AGENTS.md").write_text("AGENTS-STUB-CANONICAL\n", encoding="utf-8")
                (cwd / "docs").mkdir(parents=True, exist_ok=True)
                (cwd / "docs" / "HANDBOOK.md").write_text(
                    "HANDBOOK-STUB-CANONICAL\n", encoding="utf-8")
                _git(cwd, "add", "-A")
                _git(cwd, "commit", "--no-verify",
                     "-m", "feat: tb2 假后端微批（考题件＋补笔）")
                out_path.write_text("", encoding="utf-8")
                err_path.write_text("mcode exec timeout: The run timed out.\n",
                                    encoding="utf-8")
                return 0

            policy = taskbook.load_policy(POLICY_PATH)
            spec = repo / "spec.md"
            spec.write_text(GOOD_SPEC, encoding="utf-8")
            res = taskbook.dispatch(spec, policy=policy, backend="mcode-exec",
                                    seat="g", branch="law/tb2p227", repo_dir=repo,
                                    runner=silent_agent, prober=_fake_prober)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            cres = taskbook.collect(res["detail"]["run_id"], policy=policy,
                                    repo_dir=repo)
            self.assertEqual(cres["status"], "ok",
                             f"stdout 空＋分支有提交却被拒收（P-227 未生效）：{cres.get('detail')}")
            self.assertIn("law/tb2p227", _git(repo, "log", "--oneline", "-3").stdout,
                          "分支活没被合并")

    def test_03d_manually_merged_can_regularize_but_not_skip_checks(self):
        """P-225：历史「补合并」活可补办验收——close 五项仍真跑，全绿才归还；
        不许因已合并直接放行（对照 test_03c 双空仍拒）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))

            def silent_agent(argv, cwd, out_path, err_path):
                (cwd / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
                (cwd / "runtime" / "tests" / "test_tb2_probe.py").write_text(
                    PROBE_GREEN, encoding="utf-8")
                (cwd / "AGENTS.md").write_text("AGENTS-STUB-CANONICAL\n", encoding="utf-8")
                (cwd / "docs").mkdir(parents=True, exist_ok=True)
                (cwd / "docs" / "HANDBOOK.md").write_text(
                    "HANDBOOK-STUB-CANONICAL\n", encoding="utf-8")
                _git(cwd, "add", "-A")
                _git(cwd, "commit", "--no-verify",
                     "-m", "feat: tb2 假后端微批（考题件＋补笔）")
                out_path.write_text("", encoding="utf-8")
                err_path.write_text("mcode exec timeout\n", encoding="utf-8")
                return 0

            policy = taskbook.load_policy(POLICY_PATH)
            spec = repo / "spec.md"
            spec.write_text(GOOD_SPEC, encoding="utf-8")
            res = taskbook.dispatch(spec, policy=policy, backend="mcode-exec",
                                    seat="g", branch="law/tb2p225", repo_dir=repo,
                                    runner=silent_agent, prober=_fake_prober)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            # 模拟历史补合并：分支已进 master，但 taskbook 没有 merged 事件。
            _git(repo, "merge", "--ff-only", "law/tb2p225")
            cres = taskbook.collect(res["detail"]["run_id"], policy=policy,
                                    repo_dir=repo)
            self.assertEqual(cres["status"], "ok",
                             f"已合并旧活无法补办验收：{cres.get('detail')}")
            # 补办不是免检：close 检查项必须逐件出现在收稿步骤里（件数＝政策件闭集现数）。
            close_steps = [s for s in cres["detail"]["steps"]
                           if str(s.get("step", "")).startswith("close:")]
            self.assertEqual(len(close_steps), len(policy.get("close_checks", [])),
                             "补合并补办时 close 检查项没真跑")

    def test_03e_dispatch_uses_checkpoint_and_stream_diagnostics(self):
        """施工超时30分钟、长测前检查点、mcode流式诊断真进argv。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            res = _dispatch(repo, GOOD_SPEC, branch="law/tb2resilience")
            self.assertEqual(res["status"], "ok", res.get("detail"))
            rec = Path(res["detail"]["output_file"]).parent / "session.json"
            sess = json.loads(rec.read_text(encoding="utf-8"))
            argv = sess["argv_head"]
            self.assertIn("--timeout", argv)
            self.assertEqual(argv[argv.index("--timeout") + 1], "1800s")
            self.assertIn("--output-format", argv)
            self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
            self.assertIn("--diagnostics-dir", argv)
            self.assertTrue(str(sess.get("diagnostics_dir", "")).endswith("/diagnostics"))
            policy = taskbook.load_policy(POLICY_PATH)
            self.assertEqual(policy["dispatch"]["timeout_seconds"], 1800)
            self.assertTrue(any("检查点" in line
                                for line in policy["dispatch"]["discipline_lines"]),
                            "派工纪律缺长测前提交检查点")

    def test_03c_empty_stdout_no_commits_still_refused(self):
        """P-227 负例：stdout 空**且**分支零提交 ⇒ 照旧退人（失败关闭不变松）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))

            def empty_agent(argv, cwd, out_path, err_path):
                out_path.write_text("", encoding="utf-8")
                err_path.write_text("mcode exec timeout\n", encoding="utf-8")
                return 0

            policy = taskbook.load_policy(POLICY_PATH)
            spec = repo / "spec.md"
            spec.write_text(GOOD_SPEC, encoding="utf-8")
            res = taskbook.dispatch(spec, policy=policy, backend="mcode-exec",
                                    seat="g", branch="law/tb2empty", repo_dir=repo,
                                    runner=empty_agent, prober=_fake_prober)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            cres = taskbook.collect(res["detail"]["run_id"], policy=policy,
                                    repo_dir=repo)
            self.assertEqual(cres["status"], "reject", "双空（无 stdout 无提交）却收了")
            self.assertIn("会话无产物", cres["detail"]["reason"])

    def test_03_close_red_stops_without_merge(self):
        """close 五项有一红→停 collected(红) 态，不进合并，主检出不动。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            res = _dispatch(repo, GOOD_SPEC, with_commit=False)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            head_before = _git(repo, "rev-parse", "HEAD").stdout.strip()
            cres = taskbook.collect(res["detail"]["run_id"],
                                    policy=taskbook.load_policy(POLICY_PATH), repo_dir=repo)
            self.assertEqual(cres["status"], "reject", "close 有红却进了合并")
            self.assertTrue(cres["detail"].get("failed"), "没点名哪些项红")
            ledger = repo / "core" / "law" / "taskbook-runs.ndjson"
            rows, problems = taskbook.load_runs(ledger, taskbook.load_policy(POLICY_PATH))
            self.assertEqual(problems, [])
            events = [r["event"] for r in rows]
            self.assertIn("collected", events)
            self.assertNotIn("merged", events, "close 有红却落了 merged")
            self.assertEqual(_git(repo, "rev-parse", "HEAD").stdout.strip(), head_before,
                             "close 有红时主检出动了")

    def test_07_dirty_main_warn_dispatch_refuse_collect(self):
        """主检出脏：dispatch 只警告不拒（主编排口味裁定 2026-11-16——建场不碰主检出），
        collect 合并前仍硬拒（防卷入的硬闸归合并口）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            (repo / "py" / "engine.py").write_text("# 并行在途的改动\n", encoding="utf-8")
            res = _dispatch(repo, GOOD_SPEC)
            self.assertEqual(res["status"], "ok",
                             "主检出脏不应再阻塞派单（警告制）——口径变更 2026-11-16")
            # collect 侧：脏面收稿必须退人（硬闸在合并口）
            cres = taskbook.collect(res["detail"]["run_id"],
                                    policy=taskbook.load_policy(POLICY_PATH), repo_dir=repo)
            self.assertEqual(cres["status"], "reject", "主检出脏却合进去了")
            self.assertTrue(cres["detail"].get("reason"))

    def test_08_collect_happy_path_merges(self):
        """全链绿样例：close 绿→机械合并收尾五步绿→落账 merged（不 push）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            res = _dispatch(repo, GOOD_SPEC)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            cres = taskbook.collect(res["detail"]["run_id"],
                                    policy=taskbook.load_policy(POLICY_PATH), repo_dir=repo)
            self.assertEqual(cres["status"], "ok", cres.get("detail"))
            step_names = [s["step"] for s in cres["detail"]["steps"]]
            for want in taskbook.load_policy(POLICY_PATH)["collect"]["steps"]:
                self.assertIn(want, step_names, f"步 {want} 没落账")
            ledger = repo / "core" / "law" / "taskbook-runs.ndjson"
            rows, problems = taskbook.load_runs(ledger, taskbook.load_policy(POLICY_PATH))
            self.assertEqual(problems, [])
            self.assertEqual([r["event"] for r in rows], ["dispatched", "collected", "merged"])
            # 合到 master 上了
            self.assertIn("law/tb2", _git(repo, "log", "--oneline", "-3").stdout)
            # 重跑 collect（上一趟已合过）：close 的「分支相对 master 有提交」必红
            #   （master..HEAD 空＝没东西可收了）——收在 close 红态，master 不许再动。
            head_after = _git(repo, "rev-parse", "HEAD").stdout.strip()
            again = taskbook.collect(res["detail"]["run_id"],
                                     policy=taskbook.load_policy(POLICY_PATH), repo_dir=repo)
            self.assertEqual(again["status"], "reject", "已合过的单子重收却报绿")
            self.assertIn("commits", again["detail"].get("failed", []),
                          "重收没点名「分支相对 master 没提交」这条红")
            self.assertEqual(_git(repo, "rev-parse", "HEAD").stdout.strip(), head_after,
                             "重收把 master 动了")


class Taskbook2MergeFinishTest(unittest.TestCase):
    """④台账冲突并集解 ⑤生成物冲突取侧重渲 ⑥代码冲突中止退人。"""

    def _conflicting_repo(self, tmp: Path, path: str, ours: str, theirs: str) -> Path:
        """造一个双侧同文件冲突的沙箱仓（master 一侧／分支一侧）。"""
        repo = _sandbox(tmp)
        base = repo / path
        base.parent.mkdir(parents=True, exist_ok=True)
        base.write_text("BASE\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "--no-verify", "-m", "chore: 基线补件")
        _git(repo, "checkout", "-b", "law/conflict")
        base.write_text(theirs, encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "--no-verify", "-m", "feat: 分支侧改件")
        _git(repo, "checkout", "master")
        base.write_text(ours, encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "--no-verify", "-m", "feat: master 侧改件")
        return repo

    def test_04_ledger_conflict_union_resolved(self):
        """台账冲突→自动并集解：行数＝双侧并集、按 ts 排序、无标记残留。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = self._conflicting_repo(tmp, "core/law/gate-ledger.ndjson",
                                          ours="", theirs="")
            ledger = repo / "core" / "law" / "gate-ledger.ndjson"
            base_row = _ledger_row("2026-11-16T00:00:00Z", "0" * 40)
            _git(repo, "checkout", "law/conflict")
            ledger.write_text(base_row + "\n" + _ledger_row("2026-11-16T00:02:00Z", "1" * 40) + "\n",
                             encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "--no-verify", "-m", "feat: 分支侧加台账行")
            _git(repo, "checkout", "master")
            ledger.write_text(base_row + "\n" + _ledger_row("2026-11-16T00:05:00Z", "2" * 40) + "\n",
                             encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "--no-verify", "-m", "feat: master 侧加台账行")

            policy = taskbook.load_policy(POLICY_PATH)
            res = taskbook.merge_finish(policy=policy, main_dir=repo, branch="law/conflict",
                                        base="master")
            self.assertTrue(res["ok"], res.get("detail"))
            text = ledger.read_text(encoding="utf-8")
            self.assertNotIn("<<<<<<<", text, "并集解后残留冲突标记")
            self.assertNotIn(">>>>>>>", text, "并集解后残留冲突标记")
            rows = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
            self.assertEqual(len(rows), 3, f"并集行数不对：{len(rows)}")
            self.assertEqual([r["ts"] for r in rows],
                             sorted(r["ts"] for r in rows), "并集没按 ts 排序")
            self.assertEqual({r["ts"] for r in rows},
                             {"2026-11-16T00:00:00Z", "2026-11-16T00:02:00Z",
                              "2026-11-16T00:05:00Z"}, "并集内容不对")

    def test_05_generated_conflict_take_side_and_rerender(self):
        """生成物冲突→取一侧后重渲；渲后 diff 空。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = self._conflicting_repo(tmp, "AGENTS.md", ours="MASTER-SIDE\n",
                                          theirs="BRANCH-SIDE\n")
            policy = taskbook.load_policy(POLICY_PATH)
            res = taskbook.merge_finish(policy=policy, main_dir=repo, branch="law/conflict",
                                        base="master")
            self.assertTrue(res["ok"], res.get("detail"))
            text = (repo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertEqual(text, "AGENTS-STUB-CANONICAL\n", "重渲后不是机械投影的内容")
            code = _git(repo, "diff", "--exit-code", "--", "AGENTS.md").returncode
            self.assertEqual(code, 0, "渲后 diff 非空")
            step = next(s for s in res["steps"] if s["step"] == "rerender_supplement")
            self.assertTrue(step["ok"], step["detail"])

    def test_06_code_conflict_aborts_and_leaves_master(self):
        """代码冲突→中止退人：master 不动、报告点名。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = self._conflicting_repo(tmp, "py/engine.py", ours="MASTER-SIDE\n",
                                          theirs="BRANCH-SIDE\n")
            head_before = _git(repo, "rev-parse", "HEAD").stdout.strip()
            policy = taskbook.load_policy(POLICY_PATH)
            res = taskbook.merge_finish(policy=policy, main_dir=repo, branch="law/conflict",
                                        base="master")
            self.assertFalse(res["ok"], "代码冲突竟自动合了")
            self.assertEqual(res["abort"], "conflict_human_kind")
            self.assertEqual(_git(repo, "rev-parse", "HEAD").stdout.strip(), head_before,
                             "中止后 master 动了")
            self.assertEqual((repo / "py" / "engine.py").read_text(encoding="utf-8"),
                             "MASTER-SIDE\n", "中止后盘上内容被改")
            step = next(s for s in res["steps"] if s["step"] == "merge")
            self.assertFalse(step["ok"])
            self.assertIn("py/engine.py", step["detail"], "中止报告没点名冲突文件")


class Taskbook2RunsLedgerTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """⑧ 事件账闭集：越型事件／缺字段拒载；重放可算汇总。"""

    def test_09_runs_ledger_closure_and_summary(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            policy = taskbook.load_policy(POLICY_PATH)
            path = tmp / "runs.ndjson"
            row = {f: "" for f in policy["runs"]["fields"]}
            row.update({"run_id": "tb-x", "event": "dispatched", "ts": "2026-11-16T00:00:00Z",
                        "spec_path": "s.md", "spec_sha256": "a" * 64, "branch": "law/x",
                        "worktree": "/tmp/x", "backend": "mcode-exec", "seat": "g",
                        "session_pid": 1, "output_file": "/tmp/x/out.txt",
                        "note": "", "steps": []})
            taskbook.append_run_event(dict(row), path, policy)
            rows, problems = taskbook.load_runs(path, policy)
            self.assertEqual(problems, [])
            self.assertEqual(len(rows), 1)
            # 越型事件即拒载
            bad = dict(row)
            bad["event"] = "bogus"
            path.write_text(json.dumps(bad, ensure_ascii=False) + "\n", encoding="utf-8")
            _, problems = taskbook.load_runs(path, policy)
            self.assertTrue(problems, "越型事件没被拒载")
            self.assertTrue(any("事件越闭集" in p for p in problems))
            # 缺字段即拒载
            missing = dict(row)
            missing.pop("seat")
            path.write_text(json.dumps(missing, ensure_ascii=False) + "\n", encoding="utf-8")
            _, problems = taskbook.load_runs(path, policy)
            self.assertTrue(problems, "缺字段没被拒载")
            self.assertTrue(any("缺键" in p for p in problems))
            # 重放可算汇总
            path.write_text(
                json.dumps(dict(row, event="dispatched"), ensure_ascii=False) + "\n"
                + json.dumps(dict(row, event="collected"), ensure_ascii=False) + "\n"
                + json.dumps(dict(row, event="merged"), ensure_ascii=False) + "\n",
                encoding="utf-8")
            rows, problems = taskbook.load_runs(path, policy)
            self.assertEqual(problems, [])
            summary = taskbook.summarize_runs(rows, policy)
            self.assertEqual(summary["rows"], 3)
            self.assertEqual(summary["by_event"]["dispatched"], 1)
            self.assertEqual(summary["by_event"]["collected"], 1)
            self.assertEqual(summary["by_event"]["merged"], 1)
            self.assertEqual(len(summary["runs"]), 1)

    def test_09b_cancelled_event_in_closure(self):
        """cancelled 入事件型闭集：作废行**可装载**；越型事件**仍拒**。

        P-228 历史废弃工地留下的 cancelled 行若装不进账 → 整本账装载即验红 →
        所有 collect 退人（两行作废堵死整条链）。本型钉两件事：
          一 cancelled 行能写能装（闭集认它）；
          二 闭集没扩容到「什么都收」——越型事件照样拒载。
        """
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            policy = taskbook.load_policy(POLICY_PATH)
            path = tmp / "runs.ndjson"
            row = {f: "" for f in policy["runs"]["fields"]}
            row.update({"run_id": "tb-cancel", "event": "cancelled",
                        "ts": "2026-12-01T13:30:21Z",
                        "spec_path": "s.md", "spec_sha256": "b" * 64, "branch": "law/x",
                        "worktree": "/tmp/x", "backend": "mcode-exec", "seat": "g",
                        "session_pid": 1, "output_file": "/tmp/x/out.txt",
                        "note": "P-228 历史废弃工地", "steps": []})
            # 一 cancelled 行：可写（append 不拒）且可装（装载即验零红）
            taskbook.append_run_event(dict(row), path, policy)
            rows, problems = taskbook.load_runs(path, policy)
            self.assertEqual(problems, [], f"cancelled 行没装进账：{problems}")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["event"], "cancelled")
            summary = taskbook.summarize_runs(rows, policy)
            self.assertEqual(summary["by_event"]["cancelled"], 1)
            # 二 越型事件**仍拒**（闭集没被撑大）
            bad = dict(row)
            bad["event"] = "bogus"
            path.write_text(json.dumps(bad, ensure_ascii=False) + "\n", encoding="utf-8")
            _, problems = taskbook.load_runs(path, policy)
            self.assertTrue(problems, "越型事件没被拒载")
            self.assertTrue(any("事件越闭集" in p for p in problems))
            # 三 写侧同样按闭集拒（append 越型即拒，不许绕装载面写进账）
            with self.assertRaises(taskbook.PolicyError):
                taskbook.append_run_event(dict(bad), path, policy)


class Taskbook2CommitMsgLintTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """⑩ merge-review-shadow 件1 接进：commit 主题行还须过固定模板 lint
    （判据住 core/law/merge-review-policy.toml；接进点 py/taskbook.py check_commit_prefix）。"""

    def test_11_commit_msg_template_lint_wired(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            # 正例：主题行合模板（<类型>: <批号> <一句话>）→ 接进后仍绿
            res = _dispatch(repo, GOOD_SPEC)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            cres = taskbook.collect(res["detail"]["run_id"],
                                    policy=taskbook.load_policy(POLICY_PATH), repo_dir=repo)
            self.assertEqual(cres["status"], "ok", cres.get("detail"))
            # 负例：前缀在、批号在，但主题行不合固定模板（缺冒号）→ 接进点名红
            # （假工人带坏信息提交——末笔提交即坏模板，collect 须点名 commit_prefix 红）
            repo2 = _sandbox(tmp / "r2")
            res2 = _dispatch(repo2, GOOD_SPEC,
                             commit_msg="feat tb2 坏模板批（前缀在但缺冒号）")
            self.assertEqual(res2["status"], "ok", res2.get("detail"))
            cres2 = taskbook.collect(res2["detail"]["run_id"],
                                     policy=taskbook.load_policy(POLICY_PATH), repo_dir=repo2)
            self.assertEqual(cres2["status"], "reject", "模板不合竟收了")
            self.assertIn("commit_prefix", cres2["detail"].get("failed", []),
                          "接进没点名 commit_prefix 这条红")


@unittest.skipUnless(os.environ.get("SIH_TASKBOOK2_SMOKE") == "1",
                     "冒烟真调默认跳过（烧 token 且要真后端）：SIH_TASKBOOK2_SMOKE=1 开跑")
class Taskbook2SmokeTest(unittest.TestCase):
    """⑨ 冒烟：真 mcode-exec 后端走全链（真调实录见交付报告）。"""

    def test_10_smoke_real_backend_full_chain(self):
        policy = taskbook.load_policy(POLICY_PATH)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            spec = repo / "spec.md"
            spec.write_text(GOOD_SPEC, encoding="utf-8")
            res = taskbook.dispatch(spec, policy=policy, backend="mcode-exec", seat="g",
                                    repo_dir=repo)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            cres = taskbook.collect(res["detail"]["run_id"], policy=policy, repo_dir=repo,
                                    wait_seconds=1800)
            self.assertEqual(cres["status"], "ok", cres.get("detail"))


if __name__ == "__main__":
    unittest.main()
