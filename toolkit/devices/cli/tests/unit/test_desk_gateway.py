"""仓务总台薄壳自测（搬后布局）：单子进信封出／名册门／两副面孔／退码域。

落位：``toolkit/devices/cli/tests/unit/``（cli 设备＝入口面家族；归 owner 行见归属表）。
口径同 v3 自测：验形八负例＋未知键宽容＋名册门＋两副面孔同构＋退码域＋
``face=api`` 缺栏按定死文案拒（名册现在没有 import_name／entry 栏——补栏是另一笔）。
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import boot  # noqa: E402 唯一引导件（根／路径句柄）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
import desk_gateway as dg  # noqa: E402 仓务总台薄壳（本批新增件）

PROJECT = str(REPO)


def spec(**over):
    base = {"tool": "sih", "payload": {"project_dir": PROJECT}, "face": "cli",
            "cli": {"argv": ["sih"]}}
    base.update(over)
    return base


class SpecShapeTest(unittest.TestCase):
    def test_not_dict(self):
        self.assertTrue(dg.call(["tool"])["reason"].startswith("调用单须为 dict"))

    def test_missing_tool(self):
        self.assertEqual(dg.call({"payload": {"project_dir": PROJECT}})["reason"],
                         dg.MSG_TOOL_MISSING)

    def test_missing_payload(self):
        self.assertEqual(dg.call({"tool": "sih"})["reason"], dg.MSG_PAYLOAD_MISSING)

    def test_bad_face(self):
        self.assertTrue(dg.call(spec(face="socket"))["reason"].startswith("face 给了不认识的值"))

    def test_missing_project_dir(self):
        self.assertEqual(dg.call(spec(payload={}))["reason"], dg.MSG_PROJDIR_MISSING)

    def test_cli_argv_bad(self):
        self.assertEqual(dg.call(spec(cli={"argv": []}))["reason"], dg.MSG_CLI_ARGV_BAD)

    def test_cli_env_bad(self):
        self.assertEqual(dg.call(spec(cli={"argv": ["sih"], "env": {"K": 1}}))["reason"],
                         dg.MSG_CLI_ENV_BAD)

    def test_cli_timeout_bad(self):
        self.assertEqual(dg.call(spec(cli={"argv": ["sih"], "timeout": 0}))["reason"],
                         dg.MSG_CLI_TIMEOUT_BAD)

    def test_face_cli_without_cli_pkg(self):
        env = dg.call({"tool": "sih", "payload": {"project_dir": PROJECT}, "face": "cli"})
        self.assertEqual(env["reason"], dg.MSG_CLI_MISSING)

    def test_unknown_keys_tolerated(self):
        env = dg.call(spec(extra_key=1))
        self.assertEqual(env["status"], "ok")
        self.assertEqual(env["device_exit_code"], 0)


class RosterTest(unittest.TestCase):
    def test_unknown_device(self):
        env = dg.call(spec(tool="no-such-device"))
        self.assertEqual(env["reason"], "台账无名册：no-such-device——先点名")
        self.assertIn("未登记命令", env["detail"])
        self.assertEqual(dg.relay_exit(env), 2)

    def test_roster_override_broken(self):
        env = dg.call(spec(registry=str(REPO / "no" / "such.toml")))
        self.assertTrue(env["reason"].startswith("名册不合写法："))


class DispatchTest(unittest.TestCase):
    def test_cli_face_runs_device(self):
        env = dg.call(spec())
        self.assertEqual(env["status"], "ok")
        self.assertEqual(env["route"], "cli")
        self.assertEqual(env["device_exit_code"], 0)
        self.assertEqual(env["device_envelope"]["tool"], "sih")

    def test_env_and_cwd_reach_child(self):
        fake = subprocess.CompletedProcess(["x"], 0, '{"status": "ok"}\n', "")
        with mock.patch.object(dg.subprocess, "run", return_value=fake) as run:
            dg.call(spec(cli={"argv": ["--x"], "env": {"SIH_LEDGER_HOME": "/sandbox"}}))
        argv, kwargs = run.call_args[0][0], run.call_args[1]
        self.assertEqual(kwargs["cwd"], PROJECT)
        self.assertEqual(kwargs["env"]["SIH_LEDGER_HOME"], "/sandbox")
        self.assertTrue(str(argv[1]).endswith("sih.py"), argv)

    def test_api_face_requires_entry_columns(self):
        env = dg.call(spec(face="api"))
        self.assertEqual(env["status"], "error")
        self.assertIn("import_name", env["reason"])


class ExitDomainTest(unittest.TestCase):
    def _env(self, status, device_status=None):
        return {"status": status,
                "device_envelope": None if device_status is None else {"status": device_status}}

    def test_domain(self):
        self.assertEqual(dg.relay_exit(self._env("ok", "ok")), 0)
        self.assertEqual(dg.relay_exit(self._env("ok", "reject")), 1)
        self.assertEqual(dg.relay_exit(self._env("error")), 2)
        self.assertEqual(dg.relay_exit({"status": "ok", "device_exit_code": 2,
                                        "device_envelope": {"status": "usage"}}), 3)
        self.assertEqual(dg.relay_exit({"status": "ok", "device_exit_code": 0,
                                        "device_envelope": {"status": "usage"}}), 0)
        self.assertEqual(dg.relay_exit("not-a-dict"), 2)


class TwoFacesTest(unittest.TestCase):
    def _cli(self, spec_doc):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "spec.json"
            path.write_text(json.dumps(spec_doc, ensure_ascii=False), encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(Path(dg.__file__)), "call", str(path)],
                cwd=PROJECT, capture_output=True, text=True, timeout=300)

    def test_same_envelope_and_exit_ok(self):
        proc = self._cli(spec())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        envelope = dg._last_json(proc.stdout)
        api = dg.call(spec())
        self.assertEqual(set(envelope), set(api))
        self.assertEqual(envelope["device_envelope"], api["device_envelope"])

    def test_exit_two_unknown_roster(self):
        self.assertEqual(self._cli(spec(tool="no-such-device")).returncode, 2)

    def test_exit_three_device_usage(self):
        self.assertEqual(self._cli(spec(cli={"argv": ["no-such-command"]})).returncode, 3)

    def test_exit_one_device_reject(self):
        proc = self._cli(spec(tool="models", cli={"argv": ["list"]}))
        self.assertEqual(proc.returncode, 1, proc.stderr)


class WakeContextTest(unittest.TestCase):
    """唤醒面：唤醒态可取值；未唤醒失败关闭（与 v3 同一口径）。"""

    def test_asleep_fails_closed(self):
        import desk_wake
        desk_wake.asleep()
        with self.assertRaises(desk_wake.WakeError):
            desk_wake.path("core_law")
        desk_wake.wake(project_dir=REPO, paths=PATHS)
        self.assertEqual(desk_wake.path("core_law").name, "law")


if __name__ == "__main__":
    unittest.main()
