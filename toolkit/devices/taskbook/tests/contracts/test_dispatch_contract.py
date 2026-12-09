"""派工合同面执法面（dispatch contract）——失败熔断闸 ＋ 派单/租约两账对表。

法源：core/law/taskbook-policy.toml（[dispatch].failure_circuit_max 阈值现读／
[runs] 事件型闭集与字段闭集）；租约面 core/law/lease-policy.toml（[wiring] 建场即签约／
基线钉死 LSE-02）。失败熔断律本体＝LSE-13（core/mathematical-model/lease.toml：
dispatch(b) → count(expired(b)) < failure_circuit_max(b)）——本件即该条的机核钉面
（法条 ID 落在本文件里，门跑时真执行该条）。

本件考的六件事（每件都能红起来——断言「拒」／「对表得上」，不是断言「没发生」）：

  ① 同 spec 连续 expired 到阈值 → **建场前**拒派：不建工地、不起分支、不落 dispatched；
  ② 不同 spec 不受牵连：同一本账里的 expired 不影响别的 spec 派单；
  ③ merged 不计失败（走了 P-227「分支有提交→续收」而后 merged 的那一单，
     其 expired 只是留痕）；collected（红）同样不计失败；
  ④ 阈值现读法源：改册子即改行为（码里零阈值字面量）；
  ⑤ lease.renew 基线对齐：续约行基线＝主分支尖，不是旧基线；
  ⑥ dispatch note 与租约 sealed 行的**建场基线**逐字对得上（两账可对表）。

诚实面（前置说明，不藏）：本件在沙箱仓里跑真 git（真 worktree＋真分支＋真账），
后端会话用替身（假 runner，不烧 token、不起真模型）；close 五项与真 gates 两趟不在
单测里跑，在批次验收段实跑。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import lease      # noqa: E402 租约工具执法面（py/lease.py）
import taskbook   # noqa: E402 任务书闸执法面（py/taskbook.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin  # noqa: E402 形态钉住（R128.1）〔账本线侧：形态钉住保留〕

POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"
LEASE_POLICY_PATH = PATHS.get("core_law") / "lease-policy.toml"

# —— 夹具一：lint 正样本（施工型书：十节齐、零唠叨词、零红蓝交叉）——
GOOD_SPEC = """# 派工合同微批 · 施工图（mcode 任务书，2026-12-01）

> 你在 /tmp/dc-sandbox/repo-wt-dc（git worktree，基线 master，分支 law/dc）干活。
> 一句话目标：**把派单合同面的失败熔断闸补上，并留一行可查的账**。
> 用户裁定（2026-12-01）：「同一本书连炸三次就别再派了。」
> 先读：py/taskbook.py、core/law/taskbook-policy.toml。

## 设计（定死，别另起）

1. 熔断闸：同 spec_sha256 的 expired 计数达阈值即拒派，执法点在建场前。
2. 阈值现读政策件，码里零字面量。

## 执行受阻协议

宿主闸挡解释器时：绕行命令 `uv run --no-project --python-preference only-system python3` 优先用。

## 考题（先红后绿，新测试件 runtime/tests/test_dispatch_contract.py）

先红：熔断闸缺件时 dispatch 不拒派；修前实测红点＝连炸三单仍能派出去。

## 验收（照抄进报告）

`cd runtime && python3 -m unittest discover -s tests`；仓根 `python3 py/gates.py` 对照零回归。

## 边界

不 push、不合并、不 sign。commit（--no-verify）：`feat: 派工合同微批`

## 报告格式

①先红后绿摘录 ②改动清单 ③考题实跑 ④验收照抄 ⑤偏差如实 ⑥遗留

## 补笔条款

重渲落点：AGENTS.md 与 HANDBOOK.md；重渲时序：最终提交之后跑。
"""

# —— 夹具二：另一本书（不同 spec_sha256）——
OTHER_SPEC = GOOD_SPEC.replace("# 派工合同微批 · 施工图（mcode 任务书，2026-12-01）",
                               "# 另一本书 · 施工图（mcode 任务书，2026-12-01）")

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
                  "detail": {"failed": []}}, ensure_ascii=False))
'''


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 红：{proc.stdout}{proc.stderr}")
    return proc


def _sha(repo: Path, ref: str = "HEAD") -> str:
    return _git(repo, "rev-parse", ref).stdout.strip()


def _ledger_row(ts: str, commit: str) -> str:
    return json.dumps({"ts": ts, "commit": commit, "dirty": False,
                       "gates": {"自检": "ok"}, "gates_sha": "stub"}, ensure_ascii=False)


def _sandbox(tmp: Path) -> Path:
    """造沙箱仓：master 分支＋替身件＋空运行账＋空租约账。"""
    repo = tmp / "repo"
    (repo / "py").mkdir(parents=True)
    (repo / "runtime" / "bin").mkdir(parents=True)
    (repo / "core" / "law").mkdir(parents=True)
    (repo / "py" / "guide.py").write_text(GUIDE_STUB, encoding="utf-8")
    (repo / "py" / "gates.py").write_text(GATES_STUB, encoding="utf-8")
    (repo / "runtime" / "bin" / "sih").write_text(SIH_STUB, encoding="utf-8")
    (repo / "runtime" / "bin" / "sih").chmod(0o755)
    (repo / "core" / "law" / "gate-ledger.ndjson").write_text(
        _ledger_row("2026-12-01T00:00:00Z", "0" * 40) + "\n", encoding="utf-8")
    (repo / "core" / "law" / "taskbook-runs.ndjson").write_text("", encoding="utf-8")
    (repo / "core" / "law" / "lease.ndjson").write_text("", encoding="utf-8")
    _git(repo, "init", "-b", "master")
    _git(repo, "config", "user.email", "dc@example.com")
    _git(repo, "config", "user.name", "dc")
    _git(repo, "add", "-A")
    _git(repo, "commit", "--no-verify", "-m", "chore: 沙箱基线")
    return repo


def _fake_prober(argv: list[str]) -> tuple[int, str, str]:
    """替身探活（单测用）：零 token 恒绿。"""
    return 0, "stub", ""


def _fake_agent(argv: list[str], cwd: Path, out_path: Path, err_path: Path) -> int:
    """假后端（单测用）：造一单「完工」的工作并写会话产物（不烧 token）。"""
    (cwd / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
    (cwd / "runtime" / "tests" / "test_dc_probe.py").write_text(
        "def test_probe():\n    assert True\n", encoding="utf-8")
    (cwd / "AGENTS.md").write_text("AGENTS-STUB-CANONICAL\n", encoding="utf-8")
    (cwd / "docs").mkdir(parents=True, exist_ok=True)
    (cwd / "docs" / "HANDBOOK.md").write_text("HANDBOOK-STUB-CANONICAL\n", encoding="utf-8")
    _git(cwd, "add", "-A")
    _git(cwd, "commit", "--no-verify", "-m", "feat: dc 假后端微批")
    out_path.write_text("dc stub session done\n", encoding="utf-8")
    err_path.write_text("", encoding="utf-8")
    return 0


def _policy() -> dict:
    return taskbook.load_policy(POLICY_PATH)


def _spec_sha(text: str) -> str:
    return taskbook._sha256_text(text)


def _run_row(policy: dict, *, run_id: str, event: str, spec_sha: str,
             ts: str = "2026-12-01T00:00:00Z", branch: str = "law/dc",
             note: str = "") -> dict:
    """按 [runs] 字段闭集造一行运行账（缺键即越型——夹具自己守闭集）。"""
    fields = list(policy["runs"]["fields"])
    row = {"run_id": run_id, "event": event, "ts": ts,
           "spec_path": "spec.md", "spec_sha256": spec_sha, "branch": branch,
           "worktree": "/tmp/dc-sandbox/wt", "backend": "mcode-exec", "seat": "g",
           "session_pid": 0, "output_file": "/tmp/dc-sandbox/out.txt",
           "note": note, "steps": []}
    assert set(row) == set(fields), f"夹具行越字段闭集：{sorted(set(row) ^ set(fields))}"
    return row


def _append_runs(repo: Path, policy: dict, rows: list[dict]) -> Path:
    ledger = repo / str(policy["runs"]["path"])
    for row in rows:
        taskbook.append_run_event(row, ledger, policy)
    return ledger


def _read_runs(repo: Path, policy: dict) -> list[dict]:
    rows, problems = taskbook.load_runs(repo / str(policy["runs"]["path"]), policy)
    assert problems == [], problems
    return rows


def _read_leases(repo: Path) -> list[dict]:
    policy = lease.load_policy(LEASE_POLICY_PATH)
    rows, problems = lease.load_ledger(repo / policy["ledger"]["path"], policy)
    assert problems == [], problems
    return rows


def _dispatch(repo: Path, spec_text: str, *, name: str = "spec.md",
              branch: str | None = None, policy: dict | None = None) -> dict:
    policy = policy or _policy()
    spec = repo / name
    spec.write_text(spec_text, encoding="utf-8")
    return taskbook.dispatch(spec, policy=policy, backend="mcode-exec", seat="g",
                             branch=branch, repo_dir=repo, runner=_fake_agent,
                             prober=_fake_prober)


class DispatchContractTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """派工合同面六件。"""

    # —— ① 同 spec 连炸到阈值 → 建场前拒派 ——
    def test_01_same_spec_three_expired_refuses_before_site(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            sha = _spec_sha(GOOD_SPEC)
            threshold = int(policy["dispatch"]["failure_circuit_max"])
            self.assertGreaterEqual(threshold, 1, "政策件阈值缺")
            _append_runs(repo, policy, [
                _run_row(policy, run_id=f"run-x{i}", event="expired", spec_sha=sha)
                for i in range(threshold)])

            res = _dispatch(repo, GOOD_SPEC, branch="law/dc")
            self.assertEqual(res["status"], "reject", res)
            detail = res["detail"]
            self.assertIn("熔断", str(detail.get("reason", "")), detail)
            self.assertEqual(detail.get("failures"), threshold, detail)
            self.assertEqual(detail.get("threshold"), threshold, detail)
            self.assertEqual(len(detail.get("failed_run_ids", [])), threshold, detail)
            # 建场前拒：工地没起、分支没起、dispatched 没落账
            self.assertNotEqual(_git(repo, "rev-parse", "--verify", "refs/heads/law/dc",
                                     check=False).returncode, 0, "拒派后分支竟在场")
            self.assertFalse(any(p.name.startswith("repo-wt-")
                                 for p in Path(td).iterdir()), "拒派后工地竟在场")
            self.assertEqual([r["event"] for r in _read_runs(repo, policy)],
                             ["expired"] * threshold, "拒派后竟落了 dispatched 账")

    # —— ② 不同 spec 不受牵连 ——
    def test_02_other_spec_still_dispatches(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            sha_bad = _spec_sha(GOOD_SPEC)
            _append_runs(repo, policy, [
                _run_row(policy, run_id=f"run-x{i}", event="expired", spec_sha=sha_bad)
                for i in range(5)])
            res = _dispatch(repo, OTHER_SPEC, name="other.md", branch="law/other")
            self.assertEqual(res["status"], "ok", res)
            events = [r["event"] for r in _read_runs(repo, policy)]
            self.assertEqual(events.count("dispatched"), 1, events)
            self.assertEqual(_git(repo, "rev-parse", "--verify",
                                  "refs/heads/law/other").returncode, 0)

    # —— ③ merged 不计失败（collected 红同样不计）——
    def test_03_merged_and_collected_do_not_count_as_failure(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            sha = _spec_sha(GOOD_SPEC)
            threshold = int(policy["dispatch"]["failure_circuit_max"])
            # 同一单：先 expired（留痕）后 merged（做成了）→ 不计失败
            rows = [_run_row(policy, run_id=f"run-m{i}", event="expired", spec_sha=sha)
                    for i in range(threshold)]
            rows += [_run_row(policy, run_id=f"run-m{i}", event="merged", spec_sha=sha)
                     for i in range(threshold)]
            # 另一批：collected（红态）——不算失败
            rows += [_run_row(policy, run_id=f"run-c{i}", event="collected", spec_sha=sha)
                     for i in range(threshold)]
            _append_runs(repo, policy, rows)

            circuit = taskbook.failure_circuit(sha, policy=policy, repo=repo)
            self.assertEqual(circuit["failures"], 0, circuit)
            self.assertFalse(circuit["tripped"], circuit)

            res = _dispatch(repo, GOOD_SPEC, branch="law/dc")
            self.assertEqual(res["status"], "ok", res)

    # —— ④ 阈值现读法源（改册子即改行为）——
    def test_04_threshold_read_from_policy_live(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            sha = _spec_sha(GOOD_SPEC)
            default_threshold = int(policy["dispatch"]["failure_circuit_max"])
            _append_runs(repo, policy, [
                _run_row(policy, run_id="run-t1", event="expired", spec_sha=sha)])

            # 册子现值（默认阈值）⇒ 一次失败不够 ⇒ 不熔断
            circuit = taskbook.failure_circuit(sha, policy=policy, repo=repo)
            self.assertEqual(circuit["threshold"], default_threshold, circuit)
            self.assertEqual(circuit["failures"], 1, circuit)
            if default_threshold > 1:
                self.assertFalse(circuit["tripped"], circuit)

            # 改册子（阈值＝1）⇒ 同一本账立刻熔断——证明阈值现读、码里零字面量
            src = POLICY_PATH.read_text(encoding="utf-8")
            self.assertIn("failure_circuit_max", src)
            patched = src.replace(f"failure_circuit_max = {default_threshold}",
                                  "failure_circuit_max = 1")
            self.assertNotEqual(patched, src, "政策件阈值行没找到（现读锚点丢了）")
            tmp_policy = Path(td) / "taskbook-policy.threshold1.toml"
            tmp_policy.write_text(patched, encoding="utf-8")
            hot = taskbook.load_policy(tmp_policy)
            circuit_hot = taskbook.failure_circuit(sha, policy=hot, repo=repo)
            self.assertEqual(circuit_hot["threshold"], 1, circuit_hot)
            self.assertTrue(circuit_hot["tripped"], circuit_hot)

            res = _dispatch(repo, GOOD_SPEC, branch="law/dc", policy=hot)
            self.assertEqual(res["status"], "reject", res)
            self.assertIn("熔断", str(res["detail"].get("reason", "")), res["detail"])

    # —— ⑤ lease.renew 基线对齐（续约行基线＝主分支尖）——
    def test_05_lease_renew_baseline_aligns_to_master_tip(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            res = _dispatch(repo, GOOD_SPEC, branch="law/dc")
            self.assertEqual(res["status"], "ok", res)
            lease_id = str(res["detail"].get("lease_id", ""))
            self.assertTrue(lease_id, res["detail"])

            lease_policy = lease.load_policy(LEASE_POLICY_PATH)
            master_tip = _sha(repo, "master")
            # 待开口：lease renew 的命令口只认本仓（CLI 注册表「lease」行无 --repo 参数），
            # 沙箱仓续约改经命令口需设备开口一个「账路/仓位」参数（现只能直调函数）。
            renewed = lease.renew(lease_id, policy=lease_policy, repo=repo,
                                  note="测试续约：基线对齐")
            self.assertEqual(str(renewed.get("base_commit", "")), master_tip, renewed)
            rows = _read_leases(repo)
            self.assertEqual(rows[-1]["event"], "renewed", rows[-1])
            self.assertEqual(str(rows[-1]["base_commit"]), master_tip, rows[-1])

    # —— ⑥ dispatch note 与租约 sealed 行：建场基线逐字对得上 ——
    def test_06_dispatch_note_carries_site_base_matching_lease(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            res = _dispatch(repo, GOOD_SPEC, branch="law/dc")
            self.assertEqual(res["status"], "ok", res)
            worktree = Path(str(res["detail"]["worktree"]))
            self.assertTrue(worktree.is_dir(), worktree)

            rows = _read_runs(repo, policy)
            dispatched = [r for r in rows if r["event"] == "dispatched"]
            self.assertEqual(len(dispatched), 1, rows)
            note = str(dispatched[0].get("note", ""))
            self.assertIn("建场基线=", note, note)
            site_base = note.split("建场基线=")[1].split("；")[0].strip()
            self.assertEqual(len(site_base), 40, note)

            lrows = _read_leases(repo)
            sealed = [r for r in lrows if r["event"] == "sealed"]
            self.assertEqual(len(sealed), 1, lrows)
            self.assertEqual(str(sealed[0]["base_commit"]), site_base, sealed[0])
            # 建场基线＝建场那一刻的 master 尖（真值，不是抄来的字面量）
            self.assertEqual(site_base, _sha(repo, "master"), site_base)
            # 且是工地 HEAD 的祖先（施工后的 HEAD 往前走了，基线仍在历史里）
            self.assertEqual(_git(worktree, "merge-base", "--is-ancestor", site_base,
                                  "HEAD", check=False).returncode, 0,
                             "建场基线不在工地历史里")
            self.assertEqual(str(sealed[0]["run_id"]), str(dispatched[0]["run_id"]),
                             "租约行与派单行的 run_id 对不上")
            self.assertEqual(str(sealed[0]["branch"]), str(dispatched[0]["branch"]),
                             "租约行与派单行的分支对不上")


if __name__ == "__main__":
    unittest.main()
