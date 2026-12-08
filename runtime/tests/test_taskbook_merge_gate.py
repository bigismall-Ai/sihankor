"""补合并绊线（P-225，用户 2026-12-01 令「最重要的是要防止补合并的活」）。

病根（2026-12-01 实测）：collect 拒收后手动 `git merge` 把分支并进 master——
租约账上还是「未归还」，分支却已合并 ⇒ 那张租约成为**永占押金位的死锁租约**
（derive 漂移判定把 expired 改回 stale；returned 只由 collect 落，而 collect 对
已合并分支必红）。五张死租约占死押金位，新派工全拒。

本绊线读**真账**（core/law/lease.ndjson）：凡「非 returned 租约」其分支已合并进
master ⇒ 红、逐张点名——补合并的活在这道线上一字永红，直到正规归还
（collect 收稿，或扫场 --fix 对已合并者的归还——P-225 面）。

读不到账（沙箱/无租约环境）＝绿：没有租约就没有违规。
"""
from __future__ import annotations

import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import lease  # noqa: E402  租约执法面（derive 等现读政策件）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
# 待开口：lease 的函数级读面（load_policy／load_ledger／seal／renew／cancel／
# derive／append_event 等）无命令口——CLI 注册表「lease」行只有 status／renew／
# cancel／sweep 四口，且都只认本仓（无 --repo 参数）；待设备开口
# 「可指定账路/仓位的命令口」。

POLICY_PATH = PATHS.get("core_law") / "lease-policy.toml"
LEDGER = PATHS.path("lease")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True)


def _authoritative_repo() -> Path:
    """worktree 的账本文件是历史快照；主检出的租约账才是权威现势。"""
    proc = _git(REPO, "rev-parse", "--git-common-dir")
    if proc.returncode == 0:
        common = Path(proc.stdout.strip())
        if not common.is_absolute():
            common = (REPO / common).resolve()
        if common.name == ".git":
            return common.parent
    return REPO


AUTH_REPO = _authoritative_repo()


class MergeGateExam(unittest.TestCase):
    """补合并绊线：已合并分支的租约必须已归还（returned），否则点名红。"""

    def test_no_merged_branch_with_unreturned_lease(self):
        if not POLICY_PATH.is_file() or not LEDGER.is_file():
            self.skipTest("无租约政策/账（非施工环境）——无租约即无违规")
        policy = tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))
        ledger = AUTH_REPO / "core" / "law" / "lease.ndjson"
        rows, problems = lease.load_ledger(ledger, policy)
        self.assertEqual(problems, [], "租约账装载红（链损是另一道闸的事，这里只绊补合并）")
        master_ref = str(policy.get("params", {}).get("master_ref", "master"))
        ahead = lease.ahead_fn(AUTH_REPO, master_ref)
        leases = lease.derive(rows, policy, ahead)
        terminal = set(policy.get("states", {}).get("terminal_states", []))
        alive = [L for L in leases if str(L.get("state")) not in terminal]
        stale_merged: list[str] = []
        for L in alive:
            m = _git(AUTH_REPO, "merge-base", "--is-ancestor",
                     str(L["branch"]), master_ref)
            if m.returncode != 0:
                continue
            # 空工地（尚无施工提交）的分支起点本就在 master，不能误报成
            # 补合并；分支 reflog 有至少两枚不同 HEAD＝历史上确实干过活。
            rl = _git(AUTH_REPO, "reflog", "show", "--format=%H",
                      f"refs/heads/{L['branch']}")
            hashes = {x for x in rl.stdout.splitlines() if x.strip()}
            if len(hashes) < 2:
                continue
            stale_merged.append(
                    f"{L['lease_id']}（分支 {L['branch']} 已合并进 {master_ref}，"
                    f"state={L['state']}——补合并未归还）")
        self.assertEqual(
            stale_merged, [],
            "存在「分支已合并但租约未归还」的补合并活（"
            + "；".join(stale_merged)
            + "）——正规出路：taskbook collect 补办验收（旧账用 --base-commit "
              "声明施工前基线），close 五项全绿才归还；不许再手动合并新活")


if __name__ == "__main__":
    unittest.main()
