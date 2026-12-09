"""判卷供应链身份（P0-6，2026-12-01）——「同一题在不同时间跑的是同一判卷环境」的考题。

判据住 core/law/judge-supply-chain.toml，执法面 runtime/bench/supplychain.py；
判卷路的解析与漂移闸在 bench/judge.py（judge_docker_nodes），成绩行三新列在
bench/runner.py（_score_row），读数闸在 bench/cli.py（scorecard）。

考题五组（照施工总单 P0-6）：

  ① 正例：tag→digest 解析（inspect 臂）、拉取时刻落钉住账、判卷容器**按 digest
     起**、卷面已钉形态（@sha256:）零 docker 调用直接认、成绩行三新列齐、
     供应链身份读数有效（valid）。
  ② tag 漂移负例：同一 bank 条目解析出与钉住账不同的 digest＝fail-closed 拒判
     （JudgeError）——record_resolution 面（TagDriftError）与判卷路各考一道。
  ③ 缺 digest 负例：解析不出（拉取后仍无 RepoDigests）＝判卷照跑但 digest 列
     空——成绩行明确 invalid（读数 digest_missing 点数、valid=False），不静默。
  ④ bank 变化负例：行内 bank_sha256 与重放面现算不符＝invalid；缺 bank 哈希
     ＝invalid；旧账（十三列旧行）装载不红、读数如实点名（兼容）。
  ⑤ 金标端到端账：selfcheck 结果落 gold-e2e 账（复用既有 selfcheck 的读数形）、
     gold_status 现读最近一条、查无＝unknown（不冒充绿）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from bench import bank as bankmod            # noqa: E402
from bench import judge as judgemod          # noqa: E402
from bench import runner as runnermod        # noqa: E402
from bench import supplychain as scm         # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

GOLD_PATCH = (
    "diff --git a/pkg/mod.py b/pkg/mod.py\n"
    "--- a/pkg/mod.py\n"
    "+++ b/pkg/mod.py\n"
    "@@ -1,2 +1,2 @@\n"
    "-def f():\n"
    "-    return 0\n"
    "+def f():\n"
    "+    return 1\n"
)

TEST_PATCH = (
    "diff --git a/pkg/tests/test_a.py b/pkg/tests/test_a.py\n"
    "--- a/pkg/tests/test_a.py\n"
    "+++ b/pkg/tests/test_a.py\n"
    "@@ -0,0 +1,3 @@\n"
    "+def test_one():\n"
    "+    assert True\n"
)

D1 = "sha256:" + "a" * 64
D2 = "sha256:" + "b" * 64
IMAGE = "demo/sweb.eval.demo:latest"
IMAGE_REPO = IMAGE.split(":", 1)[0]

#: 迷你题库册（成绩账字段闭集＝P0-6 扩位后的十六列——与生产册同口径）。
MINI_BANK = """\
[bank]
id = "p06-probe-bank"
ruling = "bench-law"

[schema]
categories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]
env_forms = ["local-venv", "remote-docker"]
gates = ["nodes_pass", "command"]
source_fields = ["origin", "license", "fingerprint"]
gate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }
env_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }
category_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }

[run]
max_tokens = 0
max_rounds = 0
scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "image_digest", "bank_sha256", "gold_e2e", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution", "transport"]
skip_terminals = []
verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]

[terminals]
states = { pending = "pending", awaiting_input = "pending_input" }

[[question]]
id = "p06/remote-demo"
book = "questions/remote-demo.toml"
"""

REMOTE_BOOK = """\
[question]
id = "p06/remote-demo"
source = { origin = "swe-rebench:demo", license = "MIT", fingerprint = "sha256:demo" }
category = "bugfix_nodes"
enabled = true

[question.judge]
gate = "nodes_pass"
fail_to_pass = ["pkg/tests/test_a.py::test_one"]
pass_to_pass = []

[question.env]
form = "remote-docker"
host = "siinfer"
image = "%s"

[task]
text = "demo：修好 pkg/mod.py 让 test_one 过。"

[material]
gold_patch = "unused"
test_patch = "unused"
"""


def _write_mini_bank(tmp: Path) -> Path:
    """迷你题库册（一道 remote-docker 题）落盘，返回 bank.toml 路径。"""
    qdir = tmp / "questions"
    qdir.mkdir(parents=True, exist_ok=True)
    (qdir / "remote-demo.toml").write_text(REMOTE_BOOK % IMAGE, encoding="utf-8")
    bank_path = tmp / "bank.toml"
    bank_path.write_text(MINI_BANK, encoding="utf-8")
    return bank_path


class _Question:
    """题目对象（判卷面按属性取卷面——与 bench.bank.Question 同形）。"""

    def __init__(self, qid="p06/remote-demo", image=IMAGE):
        self.id = qid
        self.judge = {"gate": "nodes_pass",
                      "fail_to_pass": ["pkg/tests/test_a.py::test_one"],
                      "pass_to_pass": []}
        self.env = {"form": "remote-docker", "host": "siinfer", "image": image}
        self.material = {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH}


class StubDocker:
    """假 docker CLI（monkeypatch `bench.judge.subprocess.run`）：录出入参。

    判卷路把 `judge._docker` 缝给供应链件（同一 daemon 纪律）——所以 inspect／
    pull 与 run／exec／cp／rm 走同一只替身。`repo_digests`＝inspect 臂回的
    RepoDigests 清单（空表＝镜像没有 registry 身份）；`pull_succeeds`＝pull 臂
    成败（真 pull 成功后 inspect 再问同一清单）。
    """

    def __init__(self, *, repo_digests=(), pull_succeeds=True,
                 fail_nodes=(), apply_fail=()):
        self.calls: list[list[str]] = []
        self.repo_digests = list(repo_digests)
        self.pull_succeeds = pull_succeeds
        self.pulls = 0
        self.fail_nodes = set(fail_nodes)
        self.apply_fail = set(apply_fail)
        self.applied: dict[str, bool] = {}

    @property
    def docker_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c and c[0] == "docker"]

    def calls_with(self, *words) -> list[list[str]]:
        return [c for c in self.docker_calls
                if all(w in " ".join(c) for w in words)]

    def __call__(self, argv, **kwargs):
        argv = list(argv)
        self.calls.append(argv)
        if not argv or argv[0] != "docker":
            return subprocess.CompletedProcess(argv, 0, "1 passed\n", "")
        verb = argv[1] if len(argv) > 1 else ""
        if verb == "image":
            payload = json.dumps([f"{IMAGE_REPO}@{d}" for d in self.repo_digests])
            return subprocess.CompletedProcess(argv, 0, payload, "")
        if verb == "pull":
            self.pulls += 1
            if self.pull_succeeds:
                return subprocess.CompletedProcess(argv, 0, "Digest: ok\n", "")
            return subprocess.CompletedProcess(argv, 1, "", "pull denied\n")
        if verb == "run":
            return subprocess.CompletedProcess(argv, 0, "c0ffee\n", "")
        if verb in ("rm", "cp"):
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "exec":
            return self._exec(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    def _exec(self, argv):
        command = argv[-1] if argv else ""
        container = argv[2] if len(argv) > 2 else ""
        if "git apply" in command:
            remote = command.split()[-1].strip("'\"")
            if remote.endswith("sih_worker.diff"):
                if remote in self.apply_fail or "sih_worker.diff" in self.apply_fail:
                    return subprocess.CompletedProcess(argv, 1, "",
                                                       "error: patch does not apply\n")
                self.applied[container] = True
                return subprocess.CompletedProcess(argv, 0, "", "")
            return subprocess.CompletedProcess(argv, 0, "", "")
        # pytest 节点（无工人补丁＝官方口径补丁前必红）
        if "pytest" in command:
            if not self.applied.get(container) or container in self.fail_nodes:
                return subprocess.CompletedProcess(
                    argv, 1, "FAILED pkg/tests/test_a.py::test_one\n", "")
            return subprocess.CompletedProcess(argv, 0, "1 passed\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")


class P06Base(unittest.TestCase):
    """基座：账根隔离（SIH_BENCH_ROOT → 临时目录）＋假 docker 装卸。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p06-supply-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "bench"
        env_patcher = mock.patch.dict(os.environ, {"SIH_BENCH_ROOT": str(self.root)})
        env_patcher.start()
        self.addCleanup(env_patcher.stop)

    def _stub(self, **kw) -> StubDocker:
        stub = StubDocker(**kw)
        patcher = mock.patch.object(judgemod.subprocess, "run", stub)
        patcher.start()
        self.addCleanup(patcher.stop)
        return stub


# ══════════════════════════════════════════════════════════════════════
# ① 正例
# ══════════════════════════════════════════════════════════════════════

class ResolveDigestTest(P06Base):
    """正例：tag→digest 解析＋按 digest 起容器＋钉住账落行。"""

    def test_resolve_via_inspect_records_pull_time_shape(self):
        """inspect 臂解析成功：digest＋解析时刻在案、不触发 pull。"""
        stub = self._stub(repo_digests=[D1])
        info = scm.resolve_image_digest(IMAGE, docker=judgemod._docker)
        self.assertEqual(info["digest"], D1)
        self.assertTrue(info["resolved_at"])
        self.assertFalse(info["pulled"])
        self.assertEqual(stub.pulls, 0)

    def test_judge_runs_container_by_digest_and_pins_ledger(self):
        """判卷容器按 digest 起（不认 tag 当下指向）＋钉住账落行（题号×镜像×digest）。"""
        stub = self._stub(repo_digests=[D1])
        out = judgemod.judge(_Question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["image_digest"], D1)
        self.assertTrue(out["image_digest_at"])
        runs = stub.calls_with("docker", "run")
        self.assertEqual(len(runs), 1)
        # 起容器引用带 digest（repo:tag@sha256: 形——docker 按 digest 定位）。
        self.assertTrue(any(str(a).endswith(f"@{D1}") for a in runs[0]), runs[0])
        rows = scm._read_ndjson(scm.image_ledger_path(self.root))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["question"], "p06/remote-demo")
        self.assertEqual(row["image"], IMAGE)             # 钉的是卷面那个可变 tag
        self.assertEqual(row["digest"], D1)
        self.assertTrue(row["resolved_at"])
        self.assertEqual(scm.pinned_digests("p06/remote-demo", IMAGE, self.root),
                         {D1})

    def test_pinned_ref_form_needs_no_docker_call(self):
        """卷面已钉形态（@sha256:）＝身份已在卷面：零 docker 调用，直接认。"""
        stub = self._stub()
        pinned = f"{IMAGE_REPO}@{D1}"
        out = judgemod.judge(_Question(image=pinned), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["image_digest"], D1)
        inspect_calls = [c for c in stub.docker_calls if "inspect" in c]
        self.assertEqual(inspect_calls, [])
        runs = stub.calls_with("docker", "run")
        self.assertIn(pinned, runs[0])                    # 按卷面钉住的引用起

    def test_score_row_carries_three_supply_columns(self):
        """成绩行三新列齐：image_digest（判卷明细带出）＋bank_sha256＋gold_e2e。"""
        bank_path = _write_mini_bank(Path(self.tmp.name) / "bank")
        bank = bankmod.load_bank(bank_path)
        question = bank.question("p06/remote-demo")
        row = runnermod._score_row(
            qid="p06/remote-demo", question=question, rounds=1, tokens_in=0,
            tokens_out=0, verdict="pass", sid="s1", diff="", reason="r",
            abort_kind=None, wall=0.1, image_digest=D1,
            **runnermod._supply_identity(bank, "p06/remote-demo"))
        self.assertEqual(row["image_digest"], D1)
        self.assertTrue(str(row["bank_sha256"]).startswith("sha256:"))
        self.assertTrue(row["gold_e2e"])                  # unknown 或最近自验态
        path = runnermod.append_score(self.root, row,
                                      fields=runnermod.scorecard_fields(bank))
        rows = bankmod.load_rows(bank, path)
        self.assertEqual(rows[0]["image_digest"], D1)
        self.assertEqual(rows[0]["bank_sha256"], row["bank_sha256"])
        # 身份读数：digest 在、bank 哈希对得上 → 有效。
        supply = scm.supply_readout(bank, rows)
        self.assertTrue(supply["valid"], supply)
        self.assertEqual(supply["digest_missing"], 0)
        self.assertEqual(supply["bank_sha256"], row["bank_sha256"])

    def test_bank_sha256_is_content_addressed(self):
        """bank 身份＝内容寻址：同内容同指纹；改任一题目册→指纹变；与检出位置无关。"""
        base = Path(self.tmp.name) / "bank"
        bank_path = _write_mini_bank(base)
        first = scm.bank_sha256(bankmod.load_bank(bank_path))
        second = scm.bank_sha256(bankmod.load_bank(bank_path))
        self.assertEqual(first, second)
        # 挪个位置重放同内容（相对 bank 目录寻址——与检出位置无关）。
        moved = Path(self.tmp.name) / "elsewhere"
        moved_bank = moved / "bank"
        shutil.copytree(base, moved_bank)
        self.assertEqual(scm.bank_sha256(bankmod.load_bank(moved_bank / "bank.toml")),
                         first)
        # 改一道题目册 → 指纹变。
        book = base / "questions" / "remote-demo.toml"
        book.write_text(book.read_text(encoding="utf-8").replace(
            "text = \"demo", "text = \"changed demo"), encoding="utf-8")
        third = scm.bank_sha256(bankmod.load_bank(bank_path))
        self.assertNotEqual(third, first)


# ══════════════════════════════════════════════════════════════════════
# ② tag 漂移负例
# ══════════════════════════════════════════════════════════════════════

class TagDriftTest(P06Base):
    """tag 漂移：同一 bank 条目解析出不同的 digest＝fail-closed 拒判。"""

    def test_record_resolution_second_digest_raises(self):
        """钉住账面：同条目第二个 digest＝TagDriftError（点名旧钉与新解析）。"""
        self._stub()
        scm.record_resolution("p06/remote-demo", IMAGE,
                              {"digest": D1, "resolved_at": "2026-12-01T00:00:00+0800",
                               "pulled": False, "pulled_at": ""}, root=self.root)
        with self.assertRaises(scm.TagDriftError) as ctx:
            scm.record_resolution("p06/remote-demo", IMAGE,
                                  {"digest": D2, "resolved_at": "2026-12-01T01:00:00+0800",
                                   "pulled": False, "pulled_at": ""}, root=self.root)
        self.assertIn(D1, str(ctx.exception))
        self.assertIn(D2, str(ctx.exception))

    def test_judge_refuses_to_judge_after_tag_drift(self):
        """判卷路：同一题第一次钉 D1，tag 被上游换到 D2 → 第二次判卷拒判（fail-closed）。"""
        stub = self._stub(repo_digests=[D1])
        first = judgemod.judge(_Question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(first["verdict"], "pass")
        stub.repo_digests = [D2]                          # 上游把 tag 指到了别的镜像
        with self.assertRaises(judgemod.JudgeError) as ctx:
            judgemod.judge(_Question(), None, patch_text=GOLD_PATCH)
        self.assertIn("供应链身份漂移", str(ctx.exception))
        self.assertIn("fail-closed", str(ctx.exception))
        # 拒判局不起容器（判卷压根没发生）。
        self.assertEqual(len(stub.calls_with("docker", "run")), 1)
        # 同 digest 复判＝不漂（可重入）。
        stub.repo_digests = [D1]
        again = judgemod.judge(_Question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(again["verdict"], "pass")

    def test_different_entries_pin_independently(self):
        """「同一 bank 条目」才是钉的粒度：不同题号共用一个 tag 各自钉，互不误伤。"""
        self._stub(repo_digests=[D1])
        scm.record_resolution("p06/remote-demo", IMAGE,
                              {"digest": D1, "resolved_at": "t", "pulled": False,
                               "pulled_at": ""}, root=self.root)
        scm.record_resolution("p06/another-demo", IMAGE,
                              {"digest": D2, "resolved_at": "t", "pulled": False,
                               "pulled_at": ""}, root=self.root)
        self.assertEqual(scm.pinned_digests("p06/remote-demo", IMAGE, self.root), {D1})
        self.assertEqual(scm.pinned_digests("p06/another-demo", IMAGE, self.root), {D2})


# ══════════════════════════════════════════════════════════════════════
# ③ 缺 digest 负例
# ══════════════════════════════════════════════════════════════════════

class MissingDigestTest(P06Base):
    """缺 digest：判卷照跑但身份缺席——成绩行明确 invalid，不静默出分。"""

    def test_resolve_fails_when_no_repo_digests_even_after_pull(self):
        """拉取后仍无 RepoDigests＝SupplyChainError（不伪造身份）。"""
        stub = self._stub(repo_digests=[])
        with self.assertRaises(scm.SupplyChainError) as ctx:
            scm.resolve_image_digest(IMAGE, docker=judgemod._docker)
        self.assertIn("RepoDigests", str(ctx.exception))
        self.assertEqual(stub.pulls, 1)                   # 拉取臂真跑过（拉取时刻才会产生）

    def test_pull_failure_is_supply_error(self):
        """pull 失败＝SupplyChainError（两臂的错都点名）。"""
        self._stub(repo_digests=[], pull_succeeds=False)
        with self.assertRaises(scm.SupplyChainError) as ctx:
            scm.resolve_image_digest(IMAGE, docker=judgemod._docker)
        self.assertIn("pull 失败", str(ctx.exception))

    def test_judge_proceeds_but_row_is_invalid_without_digest(self):
        """缺身份：判卷照跑（不炸），digest 列空——重放面读数 invalid（不出有效分）。"""
        self._stub(repo_digests=[])
        out = judgemod.judge(_Question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["image_digest"], "")         # 身份缺席（不冒充）
        # 成绩行：remote-docker 真判行缺 digest → 读数 invalid。
        bank_path = _write_mini_bank(Path(self.tmp.name) / "bank")
        bank = bankmod.load_bank(bank_path)
        question = bank.question("p06/remote-demo")
        row = runnermod._score_row(
            qid="p06/remote-demo", question=question, rounds=1, tokens_in=0,
            tokens_out=0, verdict="pass", sid="s1", diff="", reason="r",
            abort_kind=None, wall=0.1, image_digest=None,
            **runnermod._supply_identity(bank, "p06/remote-demo"))
        path = runnermod.append_score(self.root, row,
                                      fields=runnermod.scorecard_fields(bank))
        rows = bankmod.load_rows(bank, path)
        supply = scm.supply_readout(bank, rows)
        self.assertFalse(supply["valid"], supply)
        self.assertEqual(supply["digest_missing"], 1)
        self.assertTrue(supply["problems"])               # 问题点名（不是静默）
        # 处置面现读法源件：missing_digest＝invalid（行照落、分不出有效）。
        self.assertEqual(supply["disposition"]["missing_digest"], "invalid")

    def test_local_venv_rows_do_not_need_digest(self):
        """local-venv 题不认 digest（无镜像）——digest 列空不算 invalid。"""
        self._stub()
        bank_path = _write_mini_bank(Path(self.tmp.name) / "bank")
        bank = bankmod.load_bank(bank_path)
        question = bank.question("p06/remote-demo")
        row = runnermod._score_row(
            qid="p06/remote-demo", question=question, rounds=0, tokens_in=0,
            tokens_out=0, verdict="pass", sid="s1", diff="", reason="r",
            abort_kind=None, wall=0.1, image_digest=None,
            **runnermod._supply_identity(bank, "p06/remote-demo"))
        # 本地题（没有 remote-docker env）→ 不进 digest_required 集。
        question.env = {"form": "local-venv", "repo_url": "file:///x",
                        "base_commit": "abc", "install_cmd": "true"}
        supply = scm.supply_readout(bank, [row])
        self.assertEqual(supply["digest_missing"], 0)


# ══════════════════════════════════════════════════════════════════════
# ④ bank 变化负例＋旧账兼容
# ══════════════════════════════════════════════════════════════════════

class BankChangeTest(P06Base):
    """bank 变化：重放面现算指纹与行内不符＝invalid；缺哈希＝invalid。"""

    def _rowed_bank(self):
        bank_path = _write_mini_bank(Path(self.tmp.name) / "bank")
        bank = bankmod.load_bank(bank_path)
        question = bank.question("p06/remote-demo")
        row = runnermod._score_row(
            qid="p06/remote-demo", question=question, rounds=1, tokens_in=0,
            tokens_out=0, verdict="fail", sid="s1", diff="", reason="r",
            abort_kind=None, wall=0.1, image_digest=D1,
            **runnermod._supply_identity(bank, "p06/remote-demo"))
        return bank, row

    def test_bank_change_makes_rows_invalid(self):
        """bank 变化：判卷之后题库册动过 → 现算指纹不符 → 行 invalid（点名）。"""
        bank, row = self._rowed_bank()
        book = bank.path.parent / "questions" / "remote-demo.toml"
        book.write_text(book.read_text(encoding="utf-8").replace(
            "text = \"demo", "text = \"rewritten demo"), encoding="utf-8")
        bank_now = bankmod.load_bank(bank.path)           # 重放面重新装载
        supply = scm.supply_readout(bank_now, [row])
        self.assertFalse(supply["valid"], supply)
        self.assertEqual(supply["bank_mismatch"], 1)
        self.assertEqual(supply["digest_missing"], 0)
        self.assertEqual(supply["disposition"]["bank_mismatch"], "invalid")

    def test_missing_bank_hash_is_invalid(self):
        """缺 bank 哈希（列空）＝invalid（点名）。"""
        bank, row = self._rowed_bank()
        row["bank_sha256"] = None
        supply = scm.supply_readout(bank, [row])
        self.assertFalse(supply["valid"], supply)
        self.assertEqual(supply["bank_missing"], 1)

    def test_unmatched_bank_hash_and_digest_both_counted(self):
        """两类 invalid 同时在案时各点各的数（不互相盖）。"""
        bank, row = self._rowed_bank()
        row["image_digest"] = None
        row["bank_sha256"] = "sha256:" + "c" * 64
        supply = scm.supply_readout(bank, [row])
        self.assertFalse(supply["valid"], supply)
        self.assertEqual(supply["digest_missing"], 1)
        self.assertEqual(supply["bank_mismatch"], 1)


class OldLedgerCompatTest(P06Base):
    """旧账兼容：十三列旧行装载不红（扩位列按 null 记），读数如实点名。"""

    def test_old_rows_load_and_supply_flags_them_honestly(self):
        bank_path = _write_mini_bank(Path(self.tmp.name) / "bank")
        bank = bankmod.load_bank(bank_path)
        old_row = {"question": "p06/remote-demo", "round": 1, "tokens": 0,
                   "tokens_in": 0, "tokens_out": 0, "verdict": "pass",
                   "source": "swe-rebench:demo", "wall_seconds": 0.1,
                   "session_id": "old", "diff": "", "reason": "旧账一行",
                   "abort_kind": None, "ts": "2026-11-01T00:00:00+0800"}
        path = runnermod.append_score(self.root, old_row,
                                      fields=tuple(old_row))   # 旧册十三列写入
        rows = bankmod.load_rows(bank, path)                    # 新册十六列读回——不红
        self.assertEqual(rows[0]["verdict"], "pass")
        self.assertIsNone(rows[0].get("image_digest"))          # 扩位列缺键＝null，不猜
        self.assertIsNone(rows[0].get("bank_sha256"))
        supply = scm.supply_readout(bank, rows)
        self.assertFalse(supply["valid"])                        # 如实点名（不是静默）
        self.assertEqual(supply["digest_missing"], 1)
        self.assertEqual(supply["bank_missing"], 1)
        # 重放口径：旧行照样进计数（verdict 闭集校验过）。
        replay = runnermod.replay_score(self.root, bank)
        self.assertEqual(replay["total"], 1)
        self.assertEqual(replay["passed"], 1)


# ══════════════════════════════════════════════════════════════════════
# ⑤ 金标端到端账（复用 selfcheck 读数形）＋判据件失败关闭
# ══════════════════════════════════════════════════════════════════════

class GoldLedgerTest(P06Base):
    """gold-e2e 账：selfcheck 结果落账、gold_status 现读最近一条、查无＝unknown。"""

    def test_append_and_read_latest(self):
        """落两条自验 → gold_status 取最近一条；读数来自 selfcheck 行（不另造）。"""
        result = {"total": 1, "passed": 0, "failed": 1, "skipped": 0, "rows": [
            {"id": "p06/remote-demo", "verdict": "fail", "gold_pass": True,
             "nopatch_fail": True, "wrongpatch_fail": False}]}
        path = scm.append_gold_results(result, root=self.root)
        self.assertTrue(path.is_file())
        self.assertEqual(scm.gold_status("p06/remote-demo", self.root), "fail")
        newer = {"rows": [{"id": "p06/remote-demo", "verdict": "pass",
                           "gold_pass": True, "nopatch_fail": True,
                           "wrongpatch_fail": True}]}
        scm.append_gold_results(newer, root=self.root)
        self.assertEqual(scm.gold_status("p06/remote-demo", self.root), "pass")
        latest = scm.latest_gold("p06/remote-demo", self.root)
        self.assertEqual(latest["verdict"], "pass")
        self.assertTrue(latest["gold_pass"])

    def test_unknown_when_no_selfcheck_on_record(self):
        """查无自验记录＝unknown（现读法源件字面量——不冒充绿）。"""
        unknown = str(scm.load_policy()["schema"]["unknown_gold_status"])
        self.assertEqual(scm.gold_status("never/selfchecked", self.root), unknown)
        # 成绩行带的也是这个值（不是空串不是绿）。
        bank_path = _write_mini_bank(Path(self.tmp.name) / "bank")
        bank = bankmod.load_bank(bank_path)
        identity = runnermod._supply_identity(bank, "never/selfchecked")
        self.assertEqual(identity["gold_e2e"], unknown)

    def test_policy_fail_closed_on_missing_or_broken_file(self):
        """法源件缺／坏＝SupplyChainError（不许静默关闸）。"""
        with mock.patch.object(scm, "POLICY_PATH",
                               Path(self.tmp.name) / "no-such.toml"):
            with self.assertRaises(scm.SupplyChainError):
                scm.load_policy()
        broken = Path(self.tmp.name) / "broken.toml"
        broken.write_text("not toml ]]", encoding="utf-8")
        with mock.patch.object(scm, "POLICY_PATH", broken):
            with self.assertRaises(scm.SupplyChainError):
                scm.load_policy()


if __name__ == "__main__":
    unittest.main()
