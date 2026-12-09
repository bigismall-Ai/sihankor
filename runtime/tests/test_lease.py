"""租约面执法面（lease）：考题八型——纯机械面。

法源：core/mathematical-model/lease.toml（LSE-01..06 六法条）；
判据：core/law/lease-policy.toml（态闭集／事件闭集／参数／扫场三态／接线／账字段闭集）。
测试里不抄闭集进断言字面量——闭集的真身在政策件。

考题八型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 排他：同 branch 二次 sealed→拒＋点名既有租约（负例）；
  ② 基线钉死：sealed 行带真 commit（对 worktree HEAD 逐字断言）；
  ③ 漂移：master 前进 θ+1（夹具 commit）→ 推导=stale；续约（base 对齐）→ active；
  ④ 到期三态：sweep 夹具三分支（不在盘／未合在盘／已合未拆）→ 三态各归其位；
     --fix 只动该动的两类，human_decide 分支零动作（worktree／branch 都在）；
  ⑤ 押金：造 N+1 张活跃→第 N+1 张拒签（点名超限）；
  ⑥ 账重放：造账→单遍推导现势＝手算；篡改中间行→链验红；
  ⑦ 接线：dispatch 冒烟夹具（假后端）→ sealed 行在场带 run_id；collect merged→returned 行；
  ⑧ 政策件缺段／越闭集拒载。
  ⑨ 作废事件（cancelled，P-228 清场）：作废行**可写可装**；作废租约是**终态**——
     不占分支、不占押金；越型事件仍拒（闭集没被撑大）。
  ⑩ 漂移覆盖只打在途态（drift_override_states）：sealed 后漂移超阈再落 expired 行
     → 终算＝expired（不被打回 stale），不占押金；sealed 在途漂移超阈 → 仍判 stale；
     政策件该键越闭集／含终态／缺键 → 拒载。

诚实面（前置说明，不藏）：本件的扫场三态与漂移判定要真 git 事实，故在沙箱仓里跑真 git
（沙箱仓＝临时目录里的真仓，master 分支＋真 worktree）；不碰仓内主检出，不联网。
taskbook 接线面（⑦）沿用 taskbook2 的替身件（py/gates.py／py/guide.py／runtime/bin/sih
替身出与真件同形产物）——真 gates 两趟（含 Rust 核心构建与 Lean 证书链）不在单测里跑，
在批次验收段实跑，读数见交付报告。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import boot  # noqa: E402  唯一引导件（按名取命令句柄／按名跑设备）
import lease  # noqa: E402 租约工具执法面（py/lease.py）
from tests._tb_cli import tb_cli  # noqa: E402 共享帮手（P3-B11-OPENINGS：四处并一份）

REPO = REPO_ROOT
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "lease-policy.toml"


def _tb_cli(*argv: str) -> dict:
    """经总台跑 taskbook 子命令（已登记命令口；沙箱仓经 --repo 给）。

    taskbook 的 collect 已有登记命令（CLI 注册表「taskbook」行），
    故这里改经 ``boot.call`` 走真入口，不再直调设备函数。

    实现并成一份（runtime/tests/_tb_cli.py·P3-B11-OPENINGS）：四处重复的抄本
    会各自漂；回执四格（exit/status/detail/stderr），末行 JSON 解析不出当场红。
    """
    return tb_cli(*argv)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin  # noqa: E402 形态钉住（R128.1）

POLICY_PATH = REPO_ROOT / "core" / "law" / "lease-policy.toml"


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
    """造沙箱仓：master 分支＋替身件＋基线台账行＋租约账空件（够跑租约与 taskbook 接线）。"""
    repo = tmp / "repo"
    (repo / "py").mkdir(parents=True)
    (repo / "runtime" / "bin").mkdir(parents=True)
    (repo / "core" / "law").mkdir(parents=True)
    (repo / "py" / "guide.py").write_text(_GUIDE_STUB, encoding="utf-8")
    (repo / "py" / "gates.py").write_text(_GATES_STUB, encoding="utf-8")
    (repo / "runtime" / "bin" / "sih").write_text(_SIH_STUB, encoding="utf-8")
    (repo / "runtime" / "bin" / "sih").chmod(0o755)
    (repo / "core" / "law" / "gate-ledger.ndjson").write_text(
        _ledger_row("2026-11-16T00:00:00Z", "0" * 40) + "\n", encoding="utf-8")
    (repo / "core" / "law" / "lease.ndjson").write_text("", encoding="utf-8")
    _git(repo, "init", "-b", "master")
    _git(repo, "config", "user.email", "lease@example.com")
    _git(repo, "config", "user.name", "lease")
    _git(repo, "add", "-A")
    _git(repo, "commit", "--no-verify", "-m", "chore: 沙箱基线")
    return repo


def _policy() -> dict:
    return lease.load_policy(POLICY_PATH)


def _params(policy: dict) -> dict:
    return policy["params"]


def _seal(repo: Path, policy: dict, branch: str, *, holder: str = "g",
          worktree: str = "", base: str = "", run_id: str = "run-1") -> dict:
    """签一张租约（走真闸：排他＋押金）。"""
    base = base or _sha(repo, "master")
    return lease.seal(branch=branch, base_commit=base, holder=holder,
                      worktree=worktree or str(repo / "wt" / branch.replace("/", "-")),
                      run_id=run_id, policy=policy, repo=repo)


class LeaseExclusiveTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """① 排他（LSE-01）：同 branch 至多一张未归还租约。"""

    def test_01_same_branch_second_seal_refused_and_named(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            first = _seal(repo, policy, "law/one")
            with self.assertRaises(lease.LeaseError) as ctx:
                _seal(repo, policy, "law/one", run_id="run-2")
            msg = str(ctx.exception)
            self.assertIn("law/one", msg, "拒签时没点名分支")
            self.assertIn(first["lease_id"], msg, "拒签时没点名既有租约")
            # 只落了一行：被拒的那次不许落账
            ledger = repo / policy["ledger"]["path"]
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [])
            self.assertEqual(len(rows), 1, "被拒的签约仍落了账")


class LeaseBaselineTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """② 基线钉死（LSE-02）：sealed 行带真 commit。"""

    def test_02_sealed_row_carries_real_worktree_head(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            wt = Path(td) / "wt-one"
            _git(repo, "worktree", "add", "-b", "law/one", str(wt), "master")
            head = _sha(wt, "HEAD")
            lease.seal(branch="law/one", base_commit=head, holder="g",
                       worktree=str(wt), run_id="run-1", policy=policy, repo=repo)
            ledger = repo / policy["ledger"]["path"]
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [])
            self.assertEqual(rows[0]["event"], "sealed")
            self.assertEqual(rows[0]["base_commit"], head,
                             "sealed 行记的基线不是 worktree 的 HEAD")
            self.assertTrue(rows[0]["sealed_at"], "sealed 行缺签约时间")
            self.assertTrue(rows[0]["holder"], "sealed 行缺持有者")


class LeaseDriftTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """③ 漂移即滞涨（LSE-03）＋续约回到 active。"""

    def test_03_drift_then_renew(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            theta = int(_params(policy)["drift_threshold_commits"])
            wt = Path(td) / "wt-one"
            _git(repo, "worktree", "add", "-b", "law/one", str(wt), "master")
            head = _sha(wt, "HEAD")
            sealed = lease.seal(branch="law/one", base_commit=head, holder="g",
                                worktree=str(wt), run_id="run-1", policy=policy, repo=repo)
            # master 前进 θ+1 个提交
            for i in range(theta + 1):
                (repo / "work.txt").write_text(f"m{i}\n", encoding="utf-8")
                _git(repo, "add", "-A")
                _git(repo, "commit", "--no-verify", "-m", f"chore: master {i}")
            states = {L["lease_id"]: L for L in lease.derive(
                lease.load_ledger(repo / policy["ledger"]["path"], policy)[0],
                policy, lease.ahead_fn(repo))}
            self.assertEqual(states[sealed["lease_id"]]["state"], "stale",
                             "master 前进 θ+1 之后没判滞涨")
            # 续约：真 git 操作在调用方 worktree（把 master 合进来），工具只记账＋校验
            _git(wt, "merge", "--no-edit", "master")
            renewed = lease.renew(sealed["lease_id"], policy=policy, repo=repo)
            self.assertEqual(renewed["event"], "renewed")
            states = {L["lease_id"]: L for L in lease.derive(
                lease.load_ledger(repo / policy["ledger"]["path"], policy)[0],
                policy, lease.ahead_fn(repo))}
            self.assertEqual(states[sealed["lease_id"]]["state"], "active",
                             "续约（base 对齐）之后没回到 active")

    def test_03b_renew_refused_when_branch_not_aligned(self):
        """没真对齐 master 就续约→拒（工具只记账＋校验，不替人 rebase）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            theta = int(_params(policy)["drift_threshold_commits"])
            wt = Path(td) / "wt-one"
            _git(repo, "worktree", "add", "-b", "law/one", str(wt), "master")
            sealed = lease.seal(branch="law/one", base_commit=_sha(wt, "HEAD"), holder="g",
                                worktree=str(wt), run_id="run-1", policy=policy, repo=repo)
            for i in range(theta + 1):
                (repo / "work.txt").write_text(f"m{i}\n", encoding="utf-8")
                _git(repo, "add", "-A")
                _git(repo, "commit", "--no-verify", "-m", f"chore: master {i}")
            with self.assertRaises(lease.LeaseError) as ctx:
                lease.renew(sealed["lease_id"], policy=policy, repo=repo)
            self.assertIn("law/one", str(ctx.exception), "拒续时没点名分支")


class LeaseSweepTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """④ 到期三态（LSE-04）：扫场三态判定＋--fix 只动该动的。"""

    def _make_lease(self, repo: Path, policy: dict, name: str, own_commit: bool = False) -> dict:
        wt = Path(repo.parent / f"wt-{name}")
        _git(repo, "worktree", "add", "-b", f"law/{name}", str(wt), "master")
        if own_commit:
            # 这张分支自己带了没合进主分支的活——「盘在＋分支未合」的真件
            (wt / "work.txt").write_text(f"{name}-own\n", encoding="utf-8")
            _git(wt, "add", "-A")
            _git(wt, "commit", "--no-verify", "-m", f"feat: {name} 分支侧在途活")
        return lease.seal(branch=f"law/{name}", base_commit=_sha(wt, "HEAD"), holder="g",
                          worktree=str(wt), run_id=f"run-{name}", policy=policy, repo=repo)

    def test_04_sweep_three_way_and_fix_touches_only_two(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            theta = int(_params(policy)["drift_threshold_commits"])
            gone = self._make_lease(repo, policy, "gone")
            unmerged = self._make_lease(repo, policy, "unmerged", own_commit=True)
            merged = self._make_lease(repo, policy, "merged")
            # 让三张租约都漂到滞涨
            for i in range(theta + 1):
                (repo / "work.txt").write_text(f"m{i}\n", encoding="utf-8")
                _git(repo, "add", "-A")
                _git(repo, "commit", "--no-verify", "-m", f"chore: master {i}")
            # 「已合未拆」：把合并分支合进 master（工地还在盘上）
            _git(repo, "merge", "--no-edit", "law/merged")
            # 「不在盘」：把工地目录删掉
            shutil.rmtree(str(Path(repo.parent / "wt-gone")))

            report = lease.sweep(policy=policy, repo=repo, fix=False)
            disp = {L["lease_id"]: L["disposition"] for L in report["leases"]}
            self.assertEqual(disp[gone["lease_id"]], "auto_clean")
            self.assertEqual(disp[unmerged["lease_id"]], "human_decide")
            self.assertEqual(disp[merged["lease_id"]], "clean")
            # 只报不执：报告模式下什么也不动
            self.assertTrue(Path(repo.parent / "wt-unmerged").is_dir(),
                            "报告模式动了 human_decide 的工地")
            self.assertEqual(report["actions"], [], "报告模式执行了动作")

            fixed = lease.sweep(policy=policy, repo=repo, fix=True)
            acted = {a["lease_id"]: a for a in fixed["actions"]}
            self.assertNotIn(unmerged["lease_id"], acted, "human_decide 被动手了")
            hud = next(L for L in fixed["leases"] if L["lease_id"] == unmerged["lease_id"])
            self.assertEqual(hud["actions"], [], "human_decide 有动作")
            self.assertTrue(Path(repo.parent / "wt-unmerged").is_dir(),
                            "human_decide 的工地被拆了")
            code = _git(repo, "rev-parse", "--verify", "refs/heads/law/unmerged",
                        check=False).returncode
            self.assertEqual(code, 0, "human_decide 的分支被删了")
            # clean 类：工地拆了、分支删了
            self.assertFalse(Path(repo.parent / "wt-merged").exists(),
                             "clean 类的工地没拆")
            self.assertEqual(acted[merged["lease_id"]]["actions"], ["git-worktree-remove",
                                                                     "git-branch-delete"])


class LeaseDepositTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """⑤ 押金（LSE-06）：在手租约数不许超上限。"""

    def test_05_over_limit_refused_and_named(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            limit = int(_params(policy)["deposit_max_active"])
            for i in range(limit):
                _seal(repo, policy, f"law/ok{i}", run_id=f"run-{i}")
            with self.assertRaises(lease.LeaseError) as ctx:
                _seal(repo, policy, "law/over", run_id="run-over")
            msg = str(ctx.exception)
            self.assertIn(str(limit), msg, "拒签时没点名上限")
            ledger = repo / policy["ledger"]["path"]
            rows, _ = lease.load_ledger(ledger, policy)
            self.assertEqual(len(rows), limit, "超限的那张仍落了账")


class LeaseReplayTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """⑥ 账重放：单遍推导现势＝手算；篡改中间行→链验红。"""

    def test_06_replay_matches_hand_calc_and_chain_catches_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            theta = int(_params(policy)["drift_threshold_commits"])
            wt = Path(td) / "wt-one"
            _git(repo, "worktree", "add", "-b", "law/one", str(wt), "master")
            sealed = lease.seal(branch="law/one", base_commit=_sha(wt, "HEAD"), holder="g",
                                worktree=str(wt), run_id="run-1", policy=policy, repo=repo)
            for i in range(theta + 1):
                (repo / "work.txt").write_text(f"m{i}\n", encoding="utf-8")
                _git(repo, "add", "-A")
                _git(repo, "commit", "--no-verify", "-m", f"chore: master {i}")
            ledger = repo / policy["ledger"]["path"]
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [], "账装载即验没过")
            self.assertEqual(lease.check_chain(ledger, policy), [], "新账链验就红")
            states = {L["lease_id"]: L["state"] for L in
                      lease.derive(rows, policy, lease.ahead_fn(repo))}
            self.assertEqual(states, {sealed["lease_id"]: "stale"},
                             "单遍推导现势与手算不符")

            # 篡改中间行：改 base_commit（链上的 hash 对不上）
            lines = ledger.read_text(encoding="utf-8").splitlines()
            row = json.loads(lines[0])
            row["base_commit"] = "0" * 40
            lines[0] = json.dumps(row, ensure_ascii=False, sort_keys=True)
            ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")
            chain = lease.check_chain(ledger, policy)
            self.assertTrue(chain, "篡改中间行后链验没红")
            self.assertTrue(any("hash" in p for p in chain), "链验没点名 hash 对不上")


class LeaseWiringTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """⑦ 接线：dispatch 建场→sealed 行；collect 合并成功→returned 行；collect 红→不落。"""

    def _dispatch(self, repo: Path, with_commit: bool = True) -> dict:
        import taskbook  # noqa: E402  # 待开口：任务书闸 collect 的沙箱仓可指读面（登记命令 taskbook 覆盖不了：需指定沙箱 repo_dir）  # 待开口：任务书闸 collect 的沙箱仓可指读面（登记命令 taskbook 覆盖不了：需指定沙箱 repo_dir） 任务书闸（接线对象）｜待开口：任务书闸 dispatch/collect 的沙箱仓可指读面（登记命令 taskbook 覆盖不了：dispatch 需注入假 agent/prober、collect 需指定沙箱 repo_dir）
        tb_policy = taskbook.load_policy(PATHS.get("core_law") / "taskbook-policy.toml")
        spec = repo / "spec.md"
        spec.write_text(_GOOD_SPEC, encoding="utf-8")
        # 待开口：taskbook dispatch 的命令口无「注入假后端（runner／prober）」参数——
        # 本件要的是替身后端（造完工提交），登记命令口给不了（须设备开口一个注入参数）。
        return taskbook.dispatch(spec, policy=tb_policy, backend="mcode-exec", seat="g",
                                  branch="law/lease", repo_dir=repo,
                                  runner=_fake_agent(repo, with_commit),
                                  prober=_fake_prober)

    def test_07_dispatch_seals_lease_with_run_id(self):
        """dispatch 建场成功→sealed 行在场，带 run_id 与基线 commit。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            res = self._dispatch(repo)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            ledger = repo / policy["ledger"]["path"]
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [], "租约账装载即验没过")
            sealed_rows = [r for r in rows if r["event"] == "sealed"]
            self.assertEqual(len(sealed_rows), 1, "dispatch 没落 sealed 行")
            self.assertEqual(sealed_rows[0]["run_id"], res["detail"]["run_id"],
                             "sealed 行没带 run_id")
            self.assertEqual(sealed_rows[0]["branch"], "law/lease")
            self.assertTrue(sealed_rows[0]["base_commit"], "sealed 行没带基线 commit")
            self.assertTrue(sealed_rows[0]["worktree"], "sealed 行没带工地路径")
            # P-225：基线必须是**施工前**的 master，不是施工代理跑完后的工地 HEAD
            # （旧实现把完工 HEAD 误当基线，已合并旧活因此无法补办验收）。
            base = _sha(repo, "master")
            head = _sha(Path(res["detail"]["worktree"]), "HEAD")
            self.assertNotEqual(base, head, "夹具没有产生施工提交，测不到旧病")
            self.assertEqual(sealed_rows[0]["base_commit"], base,
                             "sealed 行的基线不是施工前 master")

    def test_07b_collect_merged_writes_returned_row(self):
        """collect 合并成功→returned 行在场（LSE-05 的归还行由 collect 落）。"""
        import taskbook  # noqa: E402
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            res = self._dispatch(repo)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            tb_policy = taskbook.load_policy(PATHS.get("core_law") / "taskbook-policy.toml")
            # 已登记命令口：taskbook collect（沙箱仓经 --repo 给）。
            cres = _tb_cli("collect", res["detail"]["run_id"], "--repo", str(repo))
            self.assertEqual(cres["status"], "ok", cres.get("detail"))
            ledger = repo / policy["ledger"]["path"]
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [], "租约账装载即验没过")
            returned_rows = [r for r in rows if r["event"] == "returned"]
            self.assertEqual(len(returned_rows), 1, "collect 合并成功却没落 returned 行")
            self.assertEqual(returned_rows[0]["run_id"], res["detail"]["run_id"])
            # 归还后该租约是终态
            states = {L["lease_id"]: L["state"] for L in
                      lease.derive(rows, policy, lease.ahead_fn(repo))}
            self.assertEqual(list(states.values()), ["returned"], "归还后租约不是终态")

    def test_07c_collect_red_keeps_lease_unreturned(self):
        """collect 红→不落 returned 行（租约保持非终态，下趟 sweep 会现形）。"""
        import taskbook  # noqa: E402
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            res = self._dispatch(repo, with_commit=False)
            self.assertEqual(res["status"], "ok", res.get("detail"))
            tb_policy = taskbook.load_policy(PATHS.get("core_law") / "taskbook-policy.toml")
            # 已登记命令口：taskbook collect（沙箱仓经 --repo 给；close 有红应拒）。
            cres = _tb_cli("collect", res["detail"]["run_id"], "--repo", str(repo))
            self.assertEqual(cres["status"], "reject", "close 有红却收了稿")
            ledger = repo / policy["ledger"]["path"]
            rows, _ = lease.load_ledger(ledger, policy)
            self.assertEqual([r for r in rows if r["event"] == "returned"], [],
                             "collect 红却落了 returned 行")
            states = {L["lease_id"]: L["state"] for L in
                      lease.derive(rows, policy, lease.ahead_fn(repo))}
            self.assertNotIn("returned", states.values(), "collect 红却把租约判成归还")


class LeasePolicyTest(unittest.TestCase):
    """⑧ 政策件缺段／越闭集拒载（fail-closed）。"""

    def test_08_missing_section_and_out_of_set_refused(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            base = POLICY_PATH.read_text(encoding="utf-8")
            # 缺 [sweep] 段
            trimmed = "\n".join(l for l in base.splitlines()
                                if not l.startswith("[sweep]")) + "\n"
            p = tmp / "no-sweep.toml"
            p.write_text(trimmed, encoding="utf-8")
            with self.assertRaises(lease.LeaseError) as ctx:
                lease.load_policy(p)
            self.assertIn("sweep", str(ctx.exception), "缺段时没点名哪一段")
            # 越闭集：事件态映射到闭集外的态
            bad = base.replace('drift_state = "stale"', 'drift_state = "not_a_state"')
            p2 = tmp / "bad-set.toml"
            p2.write_text(bad, encoding="utf-8")
            with self.assertRaises(lease.LeaseError) as ctx2:
                lease.load_policy(p2)
            self.assertIn("not_a_state", str(ctx2.exception), "越闭集时没点名越界的值")
            # 正常件装载即过
            self.assertTrue(lease.load_policy(POLICY_PATH))


class LeaseCancelledEventTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """⑨ 作废事件（cancelled）：作废行可装载；作废租约是终态——不占分支、不占押金。

    P-228 清场在租约账里落了两行 cancelled：闭集不收它 ⇒ 租约账装载红 ⇒
    precheck 抛「租约账装载红」⇒ **建场/派单全线退人**。本型钉四件事：
      一 作废行能写能装（装载零红、链验零红）；
      二 推导出的末态＝cancelled 且是终态（终态集合现读政策件）；
      三 不占分支（排他闸放行）＋不占押金（不在「在手租约」集里）；
      四 越型事件**仍拒**——闭集没被撑大到「什么都收」。
    """

    def test_09_cancelled_row_loads_and_is_terminal(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            wt = Path(td) / "wt-cancel"
            _git(repo, "worktree", "add", "-b", "law/cancel", str(wt), "master")
            sealed = lease.seal(branch="law/cancel", base_commit=_sha(wt, "HEAD"),
                                holder="g", worktree=str(wt), run_id="run-c",
                                policy=policy, repo=repo)
            ledger = repo / policy["ledger"]["path"]
            # 一 作废行：走真写面（prev/hash 由工具补）
            draft = {f: "" for f in lease.body_fields(policy)}
            draft.update({"lease_id": sealed["lease_id"], "event": "cancelled",
                          "ts": "2026-12-01T13:30:21Z", "branch": "law/cancel",
                          "base_commit": sealed["base_commit"], "worktree": str(wt),
                          "holder": "g", "sealed_at": sealed["sealed_at"],
                          "run_id": "run-c", "note": "P-228 清场"})
            lease.append_event(draft, ledger, policy)
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [], f"cancelled 行没装进账：{problems}")
            self.assertEqual(lease.check_chain(ledger, policy), [], "作废行链验就红")
            # 二 推导：末态＝cancelled，且是终态
            leases = lease.derive(rows, policy, lease.ahead_fn(repo))
            state = {L["lease_id"]: L for L in leases}
            L = state[sealed["lease_id"]]
            self.assertEqual(L["state"], "cancelled", "作废行没落在 cancelled 态")
            self.assertTrue(L["terminal"], "作废租约不是终态")
            self.assertIn("cancelled", list(policy["states"]["terminal_states"]),
                          "终态集合里没有 cancelled")
            # 三 不占分支：作废租约在场的同分支仍可再签（排他闸不拦）
            self.assertEqual(lease.check_exclusive(leases, "law/cancel"), "",
                             "作废租约仍占着分支")
            # 四 不占押金：作废态不在「在手租约」集里
            active = list(_params(policy)["deposit_active_states"])
            held = [x["lease_id"] for x in leases if str(x["state"]) in active]
            self.assertNotIn(sealed["lease_id"], held, "作废租约仍占着押金")
            # 五 越型事件仍拒（闭集没被撑大）
            bad = dict(draft)
            bad["event"] = "bogus"
            with self.assertRaises(lease.LeaseError):
                lease.append_event(bad, ledger, policy)

    def test_10_terminal_leases_cannot_renew(self):
        """终态租约不许续约：作废（cancelled）拒、已归还（returned）拒、活跃（active）仍可续。

        续约闸按政策件 ``[states].terminal_states`` 判（不钉字面量）：作废租约被续约
        会「复活」回 active——重新占分支、重新占押金，作废必须是真的作废。
        """
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            terminal = list(policy["states"]["terminal_states"])
            wt = Path(td) / "wt-renew"
            _git(repo, "worktree", "add", "-b", "law/renew", str(wt), "master")
            sealed = lease.seal(branch="law/renew", base_commit=_sha(wt, "HEAD"),
                                holder="g", worktree=str(wt), run_id="run-r",
                                policy=policy, repo=repo)
            lid = sealed["lease_id"]
            ledger = repo / policy["ledger"]["path"]

            def _cancel(lid: str) -> None:
                draft = {f: "" for f in lease.body_fields(policy)}
                draft.update({"lease_id": lid, "event": "cancelled",
                              "ts": "2026-12-01T13:30:21Z", "branch": "law/renew",
                              "base_commit": sealed["base_commit"], "worktree": str(wt),
                              "holder": "g", "sealed_at": sealed["sealed_at"],
                              "run_id": "run-r", "note": "P-228 清场"})
                lease.append_event(draft, ledger, policy)

            # 一 作废租约：续约即拒（且不许被「复活」回 active）
            _cancel(lid)
            with self.assertRaises(lease.LeaseError) as ctx:
                lease.renew(lid, policy=policy, repo=repo, note="探针")
            self.assertIn("终态", str(ctx.exception), "续约拒时没点名终态")
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [])
            states = {L["lease_id"]: L["state"] for L in
                      lease.derive(rows, policy, lease.ahead_fn(repo))}
            self.assertEqual(states[lid], "cancelled", "作废租约被续约复活了")
            self.assertNotIn("renewed", [r["event"] for r in rows],
                             "作废租约竟落了 renewed 行")

            # 二 已归还租约：续约仍拒（老口径不许被新改动放松）
            _git(repo, "branch", "law/renew2", "master")
            lid2 = lease.seal(branch="law/renew2", base_commit=_sha(wt, "HEAD"),
                              holder="g", worktree=str(wt), run_id="run-r2",
                              policy=policy, repo=repo)["lease_id"]
            lease.returned(lid2, policy=policy, repo=repo, note="已收工")
            with self.assertRaises(lease.LeaseError) as ctx2:
                lease.renew(lid2, policy=policy, repo=repo, note="探针")
            self.assertIn("终态", str(ctx2.exception), "已归还租约的续约拒没点名终态")

            # 三 非终态租约：续约**仍可**（终态判定不许误伤活租约）
            #   刚签＝sealed（非终态）→ 续约 → active → 再续约仍可
            _git(repo, "branch", "law/renew3", "master")
            lid3 = lease.seal(branch="law/renew3", base_commit=_sha(wt, "HEAD"),
                              holder="g", worktree=str(wt), run_id="run-r3",
                              policy=policy, repo=repo)["lease_id"]
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [])
            states = {L["lease_id"]: L["state"] for L in
                      lease.derive(rows, policy, lease.ahead_fn(repo))}
            self.assertEqual(states[lid3], "sealed", "刚签的租约态不是 sealed")
            self.assertNotIn(states[lid3], terminal, "sealed 不该是终态")
            renewed = lease.renew(lid3, policy=policy, repo=repo, note="续约探针")
            self.assertEqual(renewed["event"], "renewed")
            rows, problems = lease.load_ledger(ledger, policy)
            self.assertEqual(problems, [])
            states = {L["lease_id"]: L["state"] for L in
                      lease.derive(rows, policy, lease.ahead_fn(repo))}
            self.assertEqual(states[lid3], "active", "续约后态不是 active")
            self.assertNotIn("active", terminal, "active 不该是终态")
            renewed2 = lease.renew(lid3, policy=policy, repo=repo, note="再续约探针")
            self.assertEqual(renewed2["event"], "renewed", "active 租约续约被拒＝误伤")


class LeaseDriftOverrideTest(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """⑩ 漂移覆盖只打在途态（drift_override_states）：终局态不许被打回 stale。

    旧病：状态重算只要「非终态＋漂移超阈」就无条件覆盖成 stale——扫场 --fix 落下的
    expired 行被同一状态机重算打回，已拆场的死租约永远算「在手」，押金被占满、
    新派单被拒、--fix 每趟重复落 expired 行。本型钉三件事：
      一 sealed 后漂移超阈、再落 expired 行 → 终算＝expired（不是 stale），
        且押金闸不把这张死租约计入「在手」（check_deposit 不点名它）；
      二 sealed 在途＋漂移超阈 → 仍覆盖为 stale（原行为保留，防修过头）；
      三 政策件 drift_override_states 缺键／越态闭集／含终态 → 拒载（fail-closed）。
    """

    def _advance_master(self, repo: Path, policy: dict) -> None:
        """master 前进 θ+1 个提交：所有租约漂移超阈。"""
        theta = int(_params(policy)["drift_threshold_commits"])
        for i in range(theta + 1):
            (repo / "work.txt").write_text(f"m{i}\n", encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "--no-verify", "-m", f"chore: master {i}")

    def _states(self, repo: Path, policy: dict) -> dict:
        rows, problems = lease.load_ledger(repo / policy["ledger"]["path"], policy)
        self.assertEqual(problems, [], "账装载即验没过")
        return {L["lease_id"]: L for L in lease.derive(rows, policy, lease.ahead_fn(repo))}

    def test_11_expired_row_survives_drift_and_frees_deposit(self):
        """sealed→漂移超阈→落 expired 行：终算＝expired，不占押金。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            wt = Path(td) / "wt-exp"
            _git(repo, "worktree", "add", "-b", "law/exp", str(wt), "master")
            sealed = lease.seal(branch="law/exp", base_commit=_sha(wt, "HEAD"), holder="g",
                                worktree=str(wt), run_id="run-exp", policy=policy, repo=repo)
            lid = sealed["lease_id"]
            # 填到「差一张就超限」：若死租约仍算在手，押金闸必点名它
            limit = int(_params(policy)["deposit_max_active"])
            for i in range(limit - 1):
                _seal(repo, policy, f"law/filler{i}", run_id=f"run-f{i}")
            self._advance_master(repo, policy)
            # 落 expired 行（与扫场 --fix 同一写面 append_event；事件名取政策件）
            ev = str(policy["sweep"]["expired_event"])
            draft = {f: "" for f in lease.body_fields(policy)}
            draft.update({"lease_id": lid, "event": ev, "ts": "2026-12-02T00:00:00Z",
                          "branch": "law/exp", "base_commit": sealed["base_commit"],
                          "worktree": str(wt), "holder": "g",
                          "sealed_at": sealed["sealed_at"], "run_id": "run-exp",
                          "note": "扫场处置 auto_clean（考题夹具）"})
            lease.append_event(draft, repo / policy["ledger"]["path"], policy)
            states = self._states(repo, policy)
            expected = str(policy["states"]["event_state"][ev])
            self.assertEqual(states[lid]["state"], expected,
                             "expired 行被状态机重算打回了别的态（死租约没死成）")
            self.assertNotEqual(states[lid]["state"], str(policy["states"]["drift_state"]),
                                "终局态不许被漂移覆盖成 stale")
            # 押金闸不点名死租约：其余 limit-1 张在手（stale），死租约不计入则押金零红；
            # 若被计入则 held＝limit 达上限必点名——两断言一起钉死「不计入」
            rows, _ = lease.load_ledger(repo / policy["ledger"]["path"], policy)
            leases = lease.derive(rows, policy, lease.ahead_fn(repo))
            dep = lease.check_deposit(leases, policy)
            self.assertNotIn(lid, dep, "押金闸仍点名死租约（死租约还在占押金）")
            self.assertEqual(dep, "", "押金闸误红（与「不计入死租约」矛盾）")

    def test_11b_sealed_inflight_still_overridden_to_stale(self):
        """sealed 在途＋漂移超阈 → 仍判 stale（原行为保留，防修过头）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _sandbox(Path(td))
            policy = _policy()
            wt = Path(td) / "wt-hot"
            _git(repo, "worktree", "add", "-b", "law/hot", str(wt), "master")
            sealed = lease.seal(branch="law/hot", base_commit=_sha(wt, "HEAD"), holder="g",
                                worktree=str(wt), run_id="run-hot", policy=policy, repo=repo)
            self._advance_master(repo, policy)
            states = self._states(repo, policy)
            self.assertEqual(states[sealed["lease_id"]]["state"],
                             str(policy["states"]["drift_state"]),
                             "在途工作态漂移超阈没被判滞涨（修过头误伤了原行为）")

    def test_11c_policy_override_key_missing_out_of_set_or_terminal_refused(self):
        """政策件 drift_override_states 缺键／越闭集／含终态 → 拒载。"""
        base = POLICY_PATH.read_text(encoding="utf-8")
        needle = 'drift_override_states = ["sealed", "active"]'
        self.assertIn(needle, base, "政策件法面键不在（考题夹具与政策件失配）")
        terminal = str(_policy()["states"]["terminal_states"][0])
        cases = [("缺键", "\n".join(l for l in base.splitlines()
                                   if not l.startswith("drift_override_states")) + "\n",
                  "drift_override_states", True),
                 ("越态闭集", base.replace(needle, 'drift_override_states = ["sealed", "ghost_state"]'),
                  "ghost_state", False),
                 ("含终态", base.replace(needle, f'drift_override_states = ["sealed", "{terminal}"]'),
                  terminal, False)]
        for name, text, expect_named, key_only in cases:
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "bad-override.toml"
                p.write_text(text, encoding="utf-8")
                with self.assertRaises(lease.LeaseError) as ctx:
                    lease.load_policy(p)
                msg = str(ctx.exception)
                self.assertIn("drift_override_states", msg, f"{name} 拒载时没点名法面键")
                if not key_only:
                    self.assertIn(expect_named, msg, f"{name} 拒载时没点名越界的值")


# —— 替身件（⑦ 接线面沿用 taskbook2 同款：出与真件同形产物／末行 JSON）——
_GUIDE_STUB = '''#!/usr/bin/env python3
"""替身 guide（单测用）：渲 AGENTS.md。"""
from pathlib import Path

Path("AGENTS.md").write_text("AGENTS-STUB-CANONICAL\\n", encoding="utf-8")
'''

_SIH_STUB = '''#!/usr/bin/env python3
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

_GATES_STUB = '''#!/usr/bin/env python3
"""替身 gates（单测用）：出与真 gates 同形的末行 JSON。"""
import json

print("  [stub] gates 替身跑完")
print(json.dumps({"tool": "gates", "status": "ok",
                  "detail": {"failed": []}, "forms_pending": []}, ensure_ascii=False))
'''

_PROBE_GREEN = '''"""收口闸探针（租约接线面沙箱夹具）：一行绿。"""

import unittest


class LeaseProbeTest(unittest.TestCase):
    def test_probe_green(self):
        self.assertTrue(True)
'''

_GOOD_SPEC = """# 租约接线微批 · 施工图（mcode 任务书，2026-11-16）

> 你在 /tmp/lease-sandbox/repo-wt-lease（git worktree，基线 master，分支 law/lease）干活。
> 一句话目标：**把租约接上任务书的建场与收工**。用户裁定（2026-11-16）：「按你的建议。」
> 先读：py/taskbook.py、core/law/lease-policy.toml。

## 设计（定死，别另起）

1. 建场即签约：dispatch 建场成功后落一行 sealed。
2. 收工即归还：collect 合并成功后落一行 returned。

## 执行受阻协议

宿主闸挡解释器时：绕行命令 `uv run --no-project --python-preference only-system python3` 优先用。

## 考题（先红后绿，新测试件 runtime/tests/test_lease.py）

先红：接线面无 sealed 行／returned 行。

## 验收（照抄进报告）

`cd runtime && python3 -m unittest discover -s tests`；仓根 `python3 py/gates.py` 对照零回归。

## 边界

不 push、不合并、不 sign。commit（--no-verify）：`feat: 租约接线微批`

## 报告格式

①先红后绿摘录 ②改动清单 ③考题实跑 ④验收照抄 ⑤偏差如实 ⑥遗留

## 补笔条款

重渲落点：AGENTS.md 与 HANDBOOK.md；重渲时序：最终提交之后跑。
"""


def _fake_prober(argv: list[str]) -> tuple[int, str, str]:
    """替身探活（单测用）：零 token 恒绿。"""
    return 0, "stub", ""


def _fake_agent(repo: Path, with_commit: bool = True):
    """假后端（单测用）：在 worktree 里造一单「完工」的工作，并写会话产物。

    with_commit=False 时不提交——用来造 close 五项有红的场景。
    """
    def runner(argv: list[str], cwd: Path, out_path: Path, err_path: Path) -> int:
        if with_commit:
            (cwd / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
            (cwd / "runtime" / "tests" / "test_lease_probe.py").write_text(
                _PROBE_GREEN, encoding="utf-8")
            (cwd / "AGENTS.md").write_text("AGENTS-STUB-CANONICAL\n", encoding="utf-8")
            (cwd / "docs").mkdir(parents=True, exist_ok=True)
            (cwd / "docs" / "HANDBOOK.md").write_text("HANDBOOK-STUB-CANONICAL\n", encoding="utf-8")
            _git(cwd, "add", "-A")
            _git(cwd, "commit", "--no-verify", "-m",
                 "feat: lease 假后端微批（考题件＋补笔）")
        out_path.write_text("假后端产出：一单完工的工作。\n")
        err_path.write_text("", encoding="utf-8")
        return 0
    return runner


if __name__ == "__main__":
    unittest.main()
