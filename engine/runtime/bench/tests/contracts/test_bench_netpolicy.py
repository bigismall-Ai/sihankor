"""判卷容器网络整改（2026-12-04 用户裁定）——考题。

**出处与病根**：siinfer 上代理只配给 Docker daemon（7898＝sshd 反向隧道＝
Mac Clash 7897，**只绑 127.0.0.1**）——判卷容器无 proxy env，直连国外 pypi
5–18KB/s、间歇破 15s 超时（marshmallow-1359／2271 实锤）。用户裁定：直接上
方案 2（容器走现有代理通道）＋方案 3（国内 pypi 镜像），不改基准题面、不抽
回归；pip 网络属基建。

**被考的那块**：
  * 政策件 `bench/judge-network.toml` ＋ 装载件 `bench/netpolicy.py`
    （fail-closed：缺件/缺段/坏形拒载，判据住数据件、码零字面量）；
  * 三处容器创建点的统一注入：判卷容器（judge.py `judge_docker_nodes` 的
    `docker run`）＋ 会话容器两处（runner.py `ensure_session_workspace` /
    `ensure_session_container` 的 `docker create`）；
  * 账面投影：判卷明细带 `network_route`（proxy/mirror/direct 与 index
    host），成绩行新增 `network_route` 列——只记路，不改判卷语义。

**五组考题**（照施工单 §B.4）：

  ① 政策装载：缺省件装载即验；缺件／缺段（proxy/roles/pip）／坏形（坏 url、
     越闭集角色、非布尔开关、坏超时）一律拒载（fail-closed，不默认不猜）。
  ② docker run／create 参数含 env 注入（合成 argv 断言）：`-e K=V` 段在
     子命令之后、`--name` 与镜像名之前；判卷容器与会话容器两路都验。
  ③ NO_PROXY 含镜像域名（tuna）与内网（10.0.2.6／siinfer／docker0 网关／
     本机）；大小写两份同值。
  ④ 不需要网络的角色不注入：政策按容器角色开关——关掉的角色 env 空表、
     argv 空、route=direct；总开关关＝全角色不注入。
  ⑤ 账上 network_route 如实：判卷明细带投影；成绩行闭集扩位后行键对表；
     append_score 落账读得回；没进判卷的行 route＝null（不冒充）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


from bench import judge as judgemod          # noqa: E402
from bench import netpolicy                  # noqa: E402
from bench import bank as bankmod            # noqa: E402
from bench import runner as runnermod        # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 官方跑测命令与输出（假名——零题目知识： argv 断言不读命令内容）。
OFFICIAL_CMD = "pytest -rA pkg/tests/test_a.py"
PYTEST_RA_OUTPUT = (
    "pkg/tests/test_a.py::test_one PASSED                                  [100%]\n"
    "PASSED pkg/tests/test_a.py::test_one\n"
    "1 passed in 0.01s\n"
)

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


def _question(**over) -> dict:
    """一道 remote-docker ＋ nodes_pass 的卷（形制照 swebench-verified 卷）。"""
    q = {
        "id": "swebench-verified/demo__demo-net",
        "judge": {"gate": "nodes_pass",
                  "fail_to_pass": ["pkg/tests/test_a.py::test_one"],
                  "pass_to_pass": []},
        "env": {"form": "remote-docker", "host": "siinfer",
                "image": "swebench/sweb.eval.x86_64.demo:latest"},
        "material": {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                     "judge_test_cmd": OFFICIAL_CMD},
    }
    q.update(over)
    return q


def _toml(text: str) -> dict:
    """一段 TOML 文本 → 临时政策件（返回路径；测完即弃）。"""
    fd = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
    fd.write(text)
    fd.close()
    return Path(fd.name)


#: 缺省政策的**改写器**：把仓里政策件读出来改一段再落临时件（考坏形不碰原件）。
def _policy_variant(**over) -> Path:
    import tomllib
    doc = tomllib.loads(netpolicy.POLICY_PATH.read_text(encoding="utf-8"))
    for dotted, value in over.items():
        section, _, key = dotted.rpartition(".")
        doc.setdefault(section, {})[key] = value
    return _toml(_render_toml(doc))


def _render_toml(doc) -> str:
    """极简 TOML 渲染（考题够用：表头＋标量／布尔／字符串清单）。"""
    lines: list[str] = []

    def emit(table: dict, prefix: str = "") -> None:
        scalars = {k: v for k, v in table.items()
                   if not isinstance(v, dict)}
        nested = {k: v for k, v in table.items() if isinstance(v, dict)}
        for key, value in scalars.items():
            if isinstance(value, bool):
                lines.append(f"{key} = {'true' if value else 'false'}")
            elif isinstance(value, (int, float)):
                lines.append(f"{key} = {value}")
            elif isinstance(value, list):
                items = ", ".join(f'"{v}"' if isinstance(v, str) else str(v)
                                  for v in value)
                lines.append(f"{key} = [{items}]")
            else:
                lines.append(f'{key} = "{value}"')
        for key, sub in nested.items():
            head = f"{prefix}{key}"
            lines.append("")
            lines.append(f"[{head}]")
            emit(sub, prefix=f"{head}.")

    emit(doc)
    return "\n".join(lines) + "\n"


def _parse_env_args(argv: list[str]) -> dict:
    """docker run/create argv 里的 `-e K=V` 段 → dict（断言注入内容用）。"""
    env: dict = {}
    for i, token in enumerate(argv):
        if token == "-e" and i + 1 < len(argv) and "=" in argv[i + 1]:
            key, _, value = argv[i + 1].partition("=")
            env[key] = value
    return env


# ══════════════════════════════════════════════════════════════════════
# ① 政策装载／缺段拒载（fail-closed）
# ══════════════════════════════════════════════════════════════════════

class PolicyLoadTest(unittest.TestCase):
    """① 缺省件装载即验；缺件/缺段/坏形一律拒载。"""

    def tearDown(self):
        netpolicy.clear_network_policy_cache()

    def test_default_policy_loads_and_validates(self):
        """缺省政策件在仓里、装载过验、判卷与会话两角色都开着。"""
        doc = netpolicy.load_network_policy()
        self.assertTrue(doc["policy"]["enabled"])
        self.assertTrue(doc["policy"]["roles"]["judge"])
        self.assertTrue(doc["policy"]["roles"]["session"])

    def test_missing_file_rejects(self):
        """缺件拒载：政策件不在场＝红，不默认、不猜。"""
        with self.assertRaises(netpolicy.NetPolicyError):
            netpolicy.load_network_policy("/nonexistent/judge-network.toml")

    def test_missing_proxy_section_rejects(self):
        """缺 [proxy] 段拒载。"""
        import tomllib
        doc = tomllib.loads(netpolicy.POLICY_PATH.read_text(encoding="utf-8"))
        doc.pop("proxy")
        with self.assertRaises(netpolicy.NetPolicyError):
            netpolicy.load_network_policy(_toml(_render_toml(doc)))

    def test_missing_roles_section_rejects(self):
        """缺 [policy.roles] 段拒载（角色表不许猜）。"""
        import tomllib
        doc = tomllib.loads(netpolicy.POLICY_PATH.read_text(encoding="utf-8"))
        doc["policy"].pop("roles")
        with self.assertRaises(netpolicy.NetPolicyError):
            netpolicy.load_network_policy(_toml(_render_toml(doc)))

    def test_missing_pip_section_rejects(self):
        """缺 [pip] 段拒载（镜像源口径不许猜）。"""
        import tomllib
        doc = tomllib.loads(netpolicy.POLICY_PATH.read_text(encoding="utf-8"))
        doc.pop("pip")
        with self.assertRaises(netpolicy.NetPolicyError):
            netpolicy.load_network_policy(_toml(_render_toml(doc)))

    def test_bad_url_rejects(self):
        """坏形：proxy.url 不是 http(s) 形＝拒载。"""
        with self.assertRaises(netpolicy.NetPolicyError):
            netpolicy.load_network_policy(
                _policy_variant(**{"proxy.url": "ftp://172.17.0.1:7898"}))

    def test_unknown_role_rejects(self):
        """坏形：角色越闭集（码认不出的角色不能瞎注入）＝拒载。"""
        with self.assertRaises(netpolicy.NetPolicyError):
            netpolicy.load_network_policy(
                _policy_variant(**{"policy.roles.worker": True}))

    def test_non_bool_enabled_rejects(self):
        """坏形：总开关不是布尔＝拒载（开关不许猜）。"""
        with self.assertRaises(netpolicy.NetPolicyError):
            netpolicy.load_network_policy(
                _policy_variant(**{"policy.enabled": "yes"}))

    def test_bad_pip_timeout_rejects(self):
        """坏形：pip 超时不是正整数（0／字符串）＝拒载。"""
        for bad in (0, "60"):
            with self.assertRaises(netpolicy.NetPolicyError):
                netpolicy.load_network_policy(
                    _policy_variant(**{"pip.default_timeout": bad}))

    def test_missing_build_section_rejects(self):
        """缺 [build] 段拒载（构建时间戳锚不许猜）。"""
        import tomllib
        doc = tomllib.loads(netpolicy.POLICY_PATH.read_text(encoding="utf-8"))
        doc.pop("build")
        with self.assertRaises(netpolicy.NetPolicyError):
            netpolicy.load_network_policy(_toml(_render_toml(doc)))

    def test_bad_source_date_epoch_rejects(self):
        """坏形：source_date_epoch 不是正整数＝拒载。"""
        for bad in (0, -1, "now"):
            with self.assertRaises(netpolicy.NetPolicyError):
                netpolicy.load_network_policy(
                    _policy_variant(**{"build.source_date_epoch": bad}))

    def test_cache_roundtrip(self):
        """缓存面：同一件两次装载走缓存；清缓存后重读（换册子时用）。"""
        first = netpolicy.load_network_policy()
        second = netpolicy.load_network_policy()
        self.assertEqual(first["policy"]["enabled"],
                         second["policy"]["enabled"])
        netpolicy.clear_network_policy_cache()
        third = netpolicy.load_network_policy()
        self.assertEqual(third["pip"]["index_url"], first["pip"]["index_url"])


# ══════════════════════════════════════════════════════════════════════
# ② docker run／create 参数含 env 注入（合成 argv 断言）
# ══════════════════════════════════════════════════════════════════════

def _fake_judge_docker(calls: list) -> object:
    """假 `_docker`：录调用面；按命令分派回读数（run 给容器 id、官方命令给
    pytest `-rA` 读数、其余成功空读数——含 P0-6 镜像身份解析）。"""

    def fake_docker(argv, **kwargs):
        argv = list(argv)
        calls.append(argv)
        verb = argv[0] if argv else ""
        joined = " ".join(argv)
        ok = {"returncode": 0, "timed_out": False, "argv": argv, "output": ""}
        if verb == "run":
            return dict(ok, output="c0ffee\n", stdout="c0ffee\n")
        if verb == "exec":
            if judgemod.CONDA_PROBE_MARK in joined:
                return dict(ok)                   # 探不到 → 退官方路径（逐字节不变）
            if OFFICIAL_CMD in joined:
                return dict(ok, output=PYTEST_RA_OUTPUT)
            return dict(ok)
        return dict(ok)

    return fake_docker


class JudgeRunArgvTest(unittest.TestCase):
    """② 判卷容器创建点：`docker run` argv 带 `-e` 注入段（合成 argv 断言）。"""

    def setUp(self):
        judgemod.clear_conda_layout_cache()
        self.addCleanup(judgemod.clear_conda_layout_cache)

    def test_judge_run_injects_network_env(self):
        """判卷容器 `docker run -d -e ... --name ... <镜像>`：env 段在
        `-d` 之后、`--name` 之前；内容含代理与 pip 镜像两件。"""
        calls: list = []
        original = judgemod._docker
        judgemod._docker = _fake_judge_docker(calls)
        try:
            out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        finally:
            judgemod._docker = original
        runs = [c for c in calls if c[:1] == ["run"]]
        self.assertEqual(len(runs), 1, [" ".join(c) for c in calls])
        run_argv = runs[0]
        self.assertEqual(run_argv[:2], ["run", "-d"])
        self.assertEqual(run_argv[2], "-e", run_argv)   # env 段紧跟 `-d`
        self.assertIn("--name", run_argv)
        self.assertLess(run_argv.index("-e"), run_argv.index("--name"))
        env = _parse_env_args(run_argv)
        self.assertEqual(env.get("HTTPS_PROXY"),
                         netpolicy.container_env("judge")["HTTPS_PROXY"])
        self.assertEqual(env.get("PIP_INDEX_URL"),
                         netpolicy.container_env("judge")["PIP_INDEX_URL"])
        self.assertEqual(env.get("SOURCE_DATE_EPOCH"),
                         netpolicy.container_env("judge")["SOURCE_DATE_EPOCH"])
        self.assertIn("NO_PROXY", env)
        # 判卷本身照常（注入不改判卷语义）：官方命令真跑了读数 → pass。
        self.assertEqual(out["verdict"], "pass", out.get("reason"))

    def test_judge_out_records_network_route(self):
        """⑤（判卷侧）判卷明细带 network_route 投影：mode／镜像 host 如实。"""
        calls: list = []
        original = judgemod._docker
        judgemod._docker = _fake_judge_docker(calls)
        try:
            out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        finally:
            judgemod._docker = original
        route = out.get("network_route") or {}
        self.assertEqual(route.get("mode"), "proxy_mirror")
        self.assertTrue(route.get("injected_env"))
        self.assertEqual(route.get("index_host"), "pypi.tuna.tsinghua.edu.cn")
        self.assertEqual(route.get("pip_index"),
                         "https://pypi.tuna.tsinghua.edu.cn/simple")


class SessionCreateArgvTest(unittest.TestCase):
    """② 会话容器两处创建点：`docker create` argv 带 `-e` 注入段。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-netpol-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        self.question = SimpleNamespace(
            id="probe/remote-net",
            env={"form": "remote-docker", "host": "siinfer",
                 "image": "swebench/sweb.eval.x86_64.demo:latest"})

    def _record_cli(self):
        """假 `_docker_cli`：录 argv、一律成功（create 给容器 id）。"""
        calls: list = []

        def fake_cli(argv, *, timeout=None):
            argv = list(argv)
            calls.append(argv)
            verb = argv[1] if len(argv) > 1 else ""
            out = "c0ffee1234\n" if verb == "create" else ""
            return {"returncode": 0, "timed_out": False, "argv": argv,
                    "stdout": out, "stderr": "", "output": out}

        return mock.patch.object(runnermod, "_docker_cli", fake_cli), calls

    def test_workspace_create_injects_network_env(self):
        """抽取容器（留作会话活容器）的 `docker create`：env 段在 `create`
        之后、`--name` 之前；NO_PROXY／PIP 两件都在。"""
        patcher, calls = self._record_cli()
        patcher.start()
        self.addCleanup(patcher.stop)
        out = runnermod.ensure_session_workspace(self.question, self.tmp / "tgt")
        creates = [c for c in calls if c[:1] == ["create"]]
        self.assertEqual(len(creates), 1, [" ".join(c) for c in calls])
        argv = creates[0]
        self.assertEqual(argv[0], "create")
        self.assertEqual(argv[1], "-e", argv)
        self.assertIn("--name", argv)
        self.assertLess(argv.index("-e"), argv.index("--name"))
        env = _parse_env_args(argv)
        self.assertEqual(env.get("HTTP_PROXY"),
                         netpolicy.container_env("session")["HTTP_PROXY"])
        self.assertIn("PIP_EXTRA_INDEX_URL", env)
        _ = out                                    # 抽取后续步骤被假件截断，不判

    def test_rebuilt_session_create_injects_network_env(self):
        """补建的会话容器（`ensure_session_container` 另起路）同款注入。"""
        patcher, calls = self._record_cli()
        patcher.start()
        self.addCleanup(patcher.stop)
        out = runnermod.ensure_session_container(self.question, self.tmp / "tgt2",
                                                 session_id="s1")
        self.assertTrue(out.get("ok"), out)
        creates = [c for c in calls if c[:1] == ["create"]]
        self.assertEqual(len(creates), 1, [" ".join(c) for c in calls])
        argv = creates[0]
        self.assertEqual(argv[1], "-e", argv)
        self.assertLess(argv.index("-e"), argv.index("--name"))
        env = _parse_env_args(argv)
        self.assertEqual(env.get("HTTPS_PROXY"),
                         netpolicy.container_env("session")["HTTPS_PROXY"])


# ══════════════════════════════════════════════════════════════════════
# ③ NO_PROXY 含镜像域名与内网
# ══════════════════════════════════════════════════════════════════════

class NoProxyTest(unittest.TestCase):
    """③ 直连名单：镜像域名与内网都在、大小写两份同值。"""

    def test_no_proxy_contains_mirror_domain(self):
        """NO_PROXY 含 TUNA 镜像域（后缀形 .tuna.tsinghua.edu.cn）——镜像直连快路。"""
        entries = netpolicy.container_env("judge")["NO_PROXY"].split(",")
        self.assertTrue(any(e.endswith("tuna.tsinghua.edu.cn") for e in entries),
                        entries)

    def test_no_proxy_contains_intranet_and_gateway(self):
        """NO_PROXY 含内网（10.0.2.6／siinfer）、docker0 网关与本机三形。"""
        entries = netpolicy.container_env("judge")["NO_PROXY"].split(",")
        for need in ("10.0.2.6", "siinfer", "172.17.0.1", "localhost",
                     "127.0.0.1", "::1"):
            self.assertIn(need, entries, entries)

    def test_case_pairs_are_identical(self):
        """大小写双轨同值（HTTP_PROXY＝http_proxy、NO_PROXY＝no_proxy）。"""
        env = netpolicy.container_env("session")
        for upper, lower in (("HTTP_PROXY", "http_proxy"),
                             ("HTTPS_PROXY", "https_proxy"),
                             ("ALL_PROXY", "all_proxy"),
                             ("NO_PROXY", "no_proxy")):
            self.assertEqual(env[upper], env[lower])

    def test_run_env_args_shape(self):
        """argv 段形：扁平 `-e K=V` 对；键排序稳定（合成 argv 可复算）。"""
        args = netpolicy.docker_run_env_args("judge")
        self.assertEqual(len(args) % 2, 0, args)
        self.assertTrue(all(a == "-e" for a in args[0::2]), args)
        self.assertEqual(args[1].partition("=")[0], "ALL_PROXY")   # 排序首键


# ══════════════════════════════════════════════════════════════════════
# ④ 不需要网络的角色不注入（政策按角色开关）
# ══════════════════════════════════════════════════════════════════════

class RoleSwitchTest(unittest.TestCase):
    """④ 角色开关：关＝空表（不注入）；总开关关＝全角色不注入。"""

    def tearDown(self):
        netpolicy.clear_network_policy_cache()

    def test_disabled_role_gets_no_injection(self):
        """session 关：该角色 env 空表、argv 空、route=direct；judge 照常注入。"""
        import tomllib
        doc = tomllib.loads(netpolicy.POLICY_PATH.read_text(encoding="utf-8"))
        doc["policy"]["roles"]["session"] = False
        policy = netpolicy.load_network_policy(_toml(_render_toml(doc)))
        self.assertEqual(netpolicy.container_env("session", policy), {})
        self.assertEqual(netpolicy.docker_run_env_args("session", policy), [])
        self.assertEqual(netpolicy.docker_run_env_args("judge", policy),
                         netpolicy.docker_run_env_args("judge"))
        route = netpolicy.network_route("session", policy)
        self.assertEqual(route["mode"], "direct")
        self.assertFalse(route["injected_env"])
        self.assertEqual(route["proxy"], "")

    def test_master_switch_off_disables_all_roles(self):
        """总开关关：全角色不注入，route 全 direct（如实记，不冒充走了代理）。"""
        import tomllib
        doc = tomllib.loads(netpolicy.POLICY_PATH.read_text(encoding="utf-8"))
        doc["policy"]["enabled"] = False
        policy = netpolicy.load_network_policy(_toml(_render_toml(doc)))
        for role in netpolicy.ROLES:
            self.assertEqual(netpolicy.container_env(role, policy), {})
            self.assertEqual(netpolicy.network_route(role, policy)["mode"],
                             "direct")

    def test_enabled_role_route_is_proxy_mirror(self):
        """开的角色 route＝proxy_mirror：代理兜底＋镜像直连，host 照件如实。"""
        route = netpolicy.network_route("judge")
        self.assertEqual(route["mode"], "proxy_mirror")
        self.assertTrue(route["injected_env"])
        self.assertEqual(route["index_host"], "pypi.tuna.tsinghua.edu.cn")


# ══════════════════════════════════════════════════════════════════════
# ⑤ 账上 network_route 如实（成绩行新列）
# ══════════════════════════════════════════════════════════════════════

class LedgerNetworkRouteTest(unittest.TestCase):
    """⑤ 成绩行 network_route 列：行键对表、落账读得回、没进判卷＝null。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-netpol-ledger-"))
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(self.tmp)

        def _restore():
            if old is None:
                os.environ.pop("SIH_BENCH_ROOT", None)
            else:
                os.environ["SIH_BENCH_ROOT"] = old

        self.addCleanup(_restore)
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))

    def _row(self, **over):
        question = SimpleNamespace(origin="self:probe")
        kwargs = dict(qid="probe/net", question=question, rounds=1,
                      tokens_in=1, tokens_out=0, verdict="fail", sid="s",
                      diff="", reason="r", abort_kind=None, wall=0.1)
        kwargs.update(over)
        return runnermod._score_row(**kwargs)

    def test_score_row_key_set_matches_closed_set(self):
        """行键闭集对表：network_route 在兜底闭集内、行键与闭集一致。

        （兜底闭集与**生产册**的跨面对表归 batch21 考题 ⑪——本件不重复钉；
        运行位的生产题库册与主仓分叉是既有部署态，别在本件错怪。）
        """
        row = self._row(network_route={"mode": "proxy_mirror"})
        self.assertEqual(set(row), set(runnermod.SCORECARD_FIELDS), row)
        self.assertIn("network_route", runnermod.SCORECARD_FIELDS)

    def test_append_score_persists_network_route(self):
        """落账读得回：network_route 列原样进 ndjson（dict 形不塌方）。"""
        route = {"mode": "proxy_mirror", "proxy": "http://172.17.0.1:7898",
                 "index_host": "pypi.tuna.tsinghua.edu.cn"}
        row = self._row(network_route=route)
        fields = runnermod.scorecard_fields(bankmod.load_bank())
        runnermod.append_score(None, row, fields=fields)
        lines = (self.tmp / "scorecard.ndjson").read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        saved = json.loads(lines[0])
        self.assertEqual(saved.get("network_route"), route)

    def test_row_without_judging_has_null_route(self):
        """没进判卷的行 route＝null（不冒充走了代理）。"""
        self.assertIsNone(self._row()["network_route"])
