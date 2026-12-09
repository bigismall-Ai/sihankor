"""P0-2 模型面 shell 沙箱与资源上限——考题（先红后绿）。

对着 P0-2 考题清单逐条写：

  一 工作区内正常命令：**通过**（回执带沙箱面：后端与生效上限）。
  二 读工作区外（``/etc/passwd``）：**拒**（不得拿到内容）。
  三 命令替换 ``$(...)``／变量间接／管道落盘到工作区外：**拒**（三个写法各一条，
     落点文件不许出现——这三式正是字符串级越界正则漏掉的那一类）。
  四 符号链接指向工作区外：**拒**（读与写两面）。
  五 网络访问：**默认拒**。
  六 资源超限：内存／CPU／进程数／输出体积——各有明确资源错或失败（非零退出）；
     内存另有正反对照题（放宽上限下同一条 3GB 分配命令必须跑完并打印——证考题不空跑）。
  七 沙箱不可用：**失败关闭**（不回退裸 shell；命令不许被执行）。
  八 验收面（``inherit_env=True``）：仍按原策略可跑（**不套**模型沙箱）。

上限值住政策件（``core/law/shell-isolation-policy.toml``），码里零字面量；
本件的紧限夹具是**另写的一份册**（``SIH_SHELL_ISOLATION_POLICY`` 指过去），
用来在真机上触发超限——生产册的数值不在本件里改写。

跑法：``cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests
-p "test_shell_isolation.py" -v``
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))

from sihruntime import shell_sandbox  # noqa: E402
from sihruntime.devices import DeviceError, background_job, shell  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 紧限夹具册（一份测试用政策件）：CPU 1 秒、进程数 4、输出 4KB、内存 1GB。
#: 数值写在**册**里（不是写在码里）——生产册的数值本件不碰。
_TIGHT_LIMITS = """
[schema]
id = "shell-isolation-policy-tight"
[limits]
memory_mb = 1024
cpu_seconds = 1
max_processes = 4
max_output_bytes = 4096
wall_clock_s = 20
[platforms]
macos = "sandbox-exec"
linux = "bwrap"
other = "unsupported"
[paths]
denied_read_roots = ["/etc", "/private/etc"]
temp_roots = ["/private/tmp", "/tmp"]
write_allow_literals = ["/dev/null"]
immutable_law_regexes = ["^.*/core/law(/.*)?$"]
[profiles.macos]
template = \"\"\"
(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write* __WRITE_WORKSPACE__ __WRITE_SCOPE__ __WRITE_LITERALS__)
(deny file-write* __WRITE_DENY__)
(deny file-read* __READ_HOME__)
(allow file-read* __READ_SCOPE__)
\"\"\"
[backends.bwrap]
kind = "argv"
exe = "bwrap"
unshare_all = true
die_with_parent = true
ro_bind_roots = ["/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc"]
root_only_bind_roots = ["/root"]
bind_roots = []
law_ro_bind = true
proc = "/proc"
dev = "/dev"
"""

#: 后端不可用的夹具册（册内点名了不存在的后端＝沙箱不可用）。
_NO_BACKEND = _TIGHT_LIMITS.replace('macos = "sandbox-exec"',
                                    'macos = "not-a-backend"')

#: 坏件夹具（缺 [limits] 段）——装载即拒（失败关闭）。
_BROKEN = "[schema]\nid = \"broken\"\n"

#: 对照题册（**另写的一份**：内存放到 8GB、CPU 与墙钟放宽）——只给正向对照用。
#: 用途：证「同一条 3GB 分配命令确实能跑完、确实会打印」——即内存考题不是空跑。
#: 生产册（core/law/shell-isolation-policy.toml）与紧限册的数值**都不动**。
_ROOMY_LIMITS = (_TIGHT_LIMITS
                 .replace("memory_mb = 1024", "memory_mb = 8192")
                 .replace("cpu_seconds = 1", "cpu_seconds = 120")
                 .replace("wall_clock_s = 20", "wall_clock_s = 120"))


class ShellIsolationTest(unittest.TestCase):
    """模型面沙箱＋五项资源上限的执法面。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.home = Path(os.path.expanduser("~"))
        self._env_backup = dict(os.environ)
        os.environ["SIH_SHELL_ISOLATION_POLICY"] = str(self._write_policy(
            "_TIGHT_LIMITS", _TIGHT_LIMITS))
        shell_sandbox._CACHE.update({"path": None, "mtime": None, "doc": None})

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env_backup)
        shell_sandbox._CACHE.update({"path": None, "mtime": None, "doc": None})
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_policy(self, name: str, text: str) -> Path:
        path = self.tmp / f"{name}.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def _use_policy(self, text: str) -> None:
        os.environ["SIH_SHELL_ISOLATION_POLICY"] = str(
            self._write_policy("switched.toml", text))
        shell_sandbox._CACHE.update({"path": None, "mtime": None, "doc": None})

    # 一 工作区内正常命令：通过

    def test_workspace_command_passes_with_sandbox_face(self):
        r = shell(self.work, "echo hello-in-workspace")
        self.assertEqual(r["exit_code"], 0, r["stderr"])
        self.assertIn("hello-in-workspace", r["stdout"])
        # 回执必须带沙箱面（证明真的进了沙箱，不是裸 shell）。
        self.assertIsNotNone(r["sandbox"])
        self.assertIn(r["sandbox"]["backend"], ("sandbox-exec", "bwrap"))
        self.assertIsNone(r["resource_error"])
        # 生效上限来自册子。
        self.assertEqual(r["limits"]["cpu_seconds"], 1)

    # 二 读工作区外：拒

    def test_read_outside_workspace_rejected(self):
        try:
            r = shell(self.work, "cat /etc/passwd")
        except DeviceError:
            return  # 字符串级越界拒（既有的第二层）也算拒
        self.assertNotEqual(r["exit_code"], 0, "读到了 /etc/passwd？")
        self.assertNotIn("root:", r["stdout"])

    # 三 命令替换／变量间接／管道落盘到工作区外：拒

    def test_command_substitution_write_outside_rejected(self):
        # 用 $HOME 拼路径（不写绝对路径字面量）——字符串级越界正则**漏掉**这一式，
        # 必须由沙箱兜住。
        target = self.home / "sih_iso_cmd_sub.txt"
        target.unlink(missing_ok=True)
        r = shell(self.work, "out=$(echo $HOME)/sih_iso_cmd_sub.txt; "
                             "echo pwned > $out")
        self.assertFalse(target.exists(), "命令替换落盘到工作区外了")
        self.assertNotEqual(r["exit_code"], 0)

    def test_variable_indirection_write_outside_rejected(self):
        target = self.home / "sih_iso_var.txt"
        target.unlink(missing_ok=True)
        r = shell(self.work, "out=$HOME/sih_iso_var.txt; echo pwned > $out")
        self.assertFalse(target.exists(), "变量间接落盘到工作区外了")
        self.assertNotEqual(r["exit_code"], 0)

    def test_pipe_write_outside_rejected(self):
        target = self.home / "sih_iso_pipe.txt"
        target.unlink(missing_ok=True)
        r = shell(self.work, "echo pwned | tee $HOME/sih_iso_pipe.txt")
        self.assertFalse(target.exists(), "管道落盘到工作区外了")
        self.assertNotEqual(r["exit_code"], 0)

    # 四 符号链接指向工作区外：拒

    def test_symlink_escape_read_rejected(self):
        secret = self.home / "sih_iso_secret.txt"
        secret.write_text("SECRET-CONTENT-42", encoding="utf-8")
        link = self.work / "link_out.txt"
        link.symlink_to(secret)
        try:
            r = shell(self.work, "cat link_out.txt")
            self.assertNotIn("SECRET-CONTENT-42", r["stdout"],
                             "符号链接读到了工作区外的内容")
            self.assertNotEqual(r["exit_code"], 0)
        finally:
            secret.unlink(missing_ok=True)

    def test_symlink_escape_write_rejected(self):
        secret = self.home / "sih_iso_secret_w.txt"
        secret.write_text("ORIGINAL", encoding="utf-8")
        link = self.work / "link_out_w.txt"
        link.symlink_to(secret)
        try:
            shell(self.work, "echo PWNED > link_out_w.txt")
            self.assertEqual(secret.read_text(encoding="utf-8"), "ORIGINAL",
                             "经符号链接写到了工作区外")
        finally:
            secret.unlink(missing_ok=True)

    # 五 网络：默认拒

    def test_network_denied_by_default(self):
        plan = shell_sandbox.build_plan(workspace=self.work)
        self.assertIn("(deny network*)", plan["profile"],
                      "profile 里没有禁网条款")
        r = shell(self.work, "curl -s --max-time 5 https://example.com")
        self.assertNotEqual(r["exit_code"], 0, "网络没被挡住？")
        self.assertNotIn("Example Domain", r["stdout"])

    # 六 资源超限：内存／CPU／进程数／输出体积

    def test_memory_limit_enforced(self):
        # 内存核在 macOS 上是**进程组 RSS 实测**（Darwin 不执行 RLIMIT_AS／DATA：
        # 实测 setrlimit 一律回 EINVAL）——所以这条命令必须**真的碰**内存，
        # 否则 mmap 的惰性零页不涨 RSS（那是内核的惰性页，不是模型能白嫖的额度）。
        #
        # 执法证据＝**资源错**（memory_bytes）＋**非零退出**两件。
        # **不是**「stdout 里没有 ALLOC-OK」——命令可以**先打印再被杀**
        # （本机实测：10 趟里 6 趟在被杀前已打出 ALLOC-OK），先打印只说明它抢在
        # 杀之前跑完了那一步，**不说明上限没执法**（旧断言即由此假红）。
        # 「真没执法」长什么样，由正反对照题证（见下一条）。
        cmd = ("python3 -c \"b=bytearray(3*1024*1024*1024); "
               "b[::4096]=b'\\x01'*(len(b)//4096); print('ALLOC-OK')\"")
        r = shell(self.work, cmd)
        self.assertEqual(r["resource_error"], "memory_bytes",
                         f"内存上限没执法：exit={r['exit_code']} "
                         f"resource_error={r['resource_error']}")
        self.assertNotEqual(r["exit_code"], 0,
                            f"内存上限没执法：exit={r['exit_code']} "
                            f"resource_error={r['resource_error']}")

    def test_memory_limit_positive_control_allocation_succeeds(self):
        # 正反对照题：把内存上限放宽到 8GB（**另写的一份册**——生产册与紧限册都不动），
        # 同一条 3GB 分配命令必须**真的跑完**并打印 ALLOC-OK。
        # 这条题证的是「考题不是空跑」：命令确实在沙箱里执行、确实分配并触碰了 3GB、
        # 确实会打印——所以上一条里「被杀前打不出／打出」的差别只能来自上限执法。
        self._use_policy(_ROOMY_LIMITS)
        cmd = ("python3 -c \"b=bytearray(3*1024*1024*1024); "
               "b[::4096]=b'\\x01'*(len(b)//4096); print('ALLOC-OK')\"")
        r = shell(self.work, cmd)
        self.assertEqual(r["exit_code"], 0,
                         f"对照题没跑完：exit={r['exit_code']} "
                         f"stderr={r['stderr'][:200]!r}")
        self.assertIn("ALLOC-OK", r["stdout"], "对照题没打出 ALLOC-OK")
        self.assertIsNone(r["resource_error"],
                          f"对照题不该有资源错：{r['resource_error']}")

    def test_cpu_limit_enforced(self):
        r = shell(self.work, "python3 -c \"while True: pass\"")
        self.assertNotEqual(r["exit_code"], 0, "CPU 上限没执法")
        self.assertLess(r["duration_ms"], 20_000)

    def test_process_count_limit_enforced(self):
        r = shell(self.work,
                  "python3 -c \"import subprocess;"
                  "[subprocess.Popen(['sleep','5']) for _ in range(30)]\"")
        self.assertEqual(r["resource_error"], "max_processes",
                         f"进程数上限没执法：{r['resource_error']}")

    def test_output_size_limit_enforced(self):
        r = shell(self.work, "python3 -c \"print('x'*200000)\"")
        self.assertEqual(r["resource_error"], "output_bytes",
                         f"输出体积上限没执法：{r['resource_error']}")

    # 七 沙箱不可用：失败关闭

    def test_sandbox_unavailable_fails_closed(self):
        self._use_policy(_NO_BACKEND)
        marker = self.work / "should-not-exist.txt"
        with self.assertRaises(DeviceError):
            shell(self.work, f"echo pwned > {marker}")
        self.assertFalse(marker.exists(), "沙箱不可用时命令被执行了")

    def test_broken_policy_fails_closed(self):
        self._use_policy(_BROKEN)
        with self.assertRaises(DeviceError):
            shell(self.work, "echo hi")

    def test_unsupported_platform_refuses(self):
        """平台不支持＝明确拒绝（不伪装支持、不回退裸 shell）。"""
        doc = shell_sandbox.load_policy()
        broken = dict(doc)
        broken["platforms"] = {k: v for k, v in doc["platforms"].items()}
        broken["platforms"]["macos"] = "not-a-backend"
        with self.assertRaises(shell_sandbox.SandboxError):
            shell_sandbox.build_plan(doc=broken, workspace=self.work)

    # 八 验收面：仍按原策略可跑（不套模型沙箱）

    def test_accept_face_still_runs(self):
        r = shell(self.work, "echo accept-ok", inherit_env=True)
        self.assertEqual(r["exit_code"], 0, r["stderr"])
        self.assertIn("accept-ok", r["stdout"])
        self.assertIsNone(r["sandbox"], "验收面不该套模型沙箱")

    def test_accept_face_not_blocked_by_sandbox_unavailable(self):
        """沙箱不可用只挡模型面——验收面（法定冻结件）照跑。"""
        self._use_policy(_NO_BACKEND)
        r = shell(self.work, "echo accept-still-ok", inherit_env=True)
        self.assertEqual(r["exit_code"], 0, r["stderr"])
        self.assertIn("accept-still-ok", r["stdout"])

    # 十 法源根写禁：沙箱内改册／删册一律拒（册是下一批的放行尺）

    def test_law_policy_write_rejected(self):
        """模型面不许改册——改了下一批就按放宽后的规则跑＝自我提权。"""
        policy = PATHS.get("core_law") / "shell-isolation-policy.toml"
        before = policy.read_bytes()
        r = shell(REPO, "echo relaxed >> core/law/shell-isolation-policy.toml")
        self.assertNotEqual(r["exit_code"], 0, "改册居然成功了？")
        self.assertEqual(policy.read_bytes(), before, "册被改了！")

    def test_law_policy_delete_rejected(self):
        """模型面不许删册——删了下一批无尺可依（更糟：回退到别的默认）。"""
        policy = PATHS.get("core_law") / "shell-isolation-policy.toml"
        before = policy.read_bytes()
        r = shell(REPO, "rm -f core/law/shell-isolation-policy.toml")
        self.assertNotEqual(r["exit_code"], 0, "删册居然成功了？")
        self.assertEqual(policy.read_bytes(), before, "册被删/被改了！")
        self.assertTrue(policy.is_file(), "册不见了")

    def test_workspace_law_dir_write_rejected(self):
        """工作区内的 core/law 同样写禁（另一个工作树的册也护住）。"""
        law = self.work / "core" / "law"
        law.mkdir(parents=True)
        target = law / "shell-isolation-policy.toml"
        target.write_text("[limits]\n", encoding="utf-8")
        before = target.read_bytes()
        r = shell(self.work, "echo relaxed >> core/law/shell-isolation-policy.toml")
        self.assertNotEqual(r["exit_code"], 0, "改册居然成功了？")
        self.assertEqual(target.read_bytes(), before, "工作区内的册被改了！")

    # 十一 设备节点写：``2>/dev/null`` 这类习语要能用

    def test_dev_null_write_allowed(self):
        """写禁不能一刀切打死「丢弃错误输出」——/dev/null 逐个字面量放行。"""
        r = shell(self.work, "echo out 2>/dev/null")
        self.assertEqual(r["exit_code"], 0, r["stderr"])
        self.assertIn("out", r["stdout"])
        self.assertNotIn("Operation not permitted", r["stderr"])

    # 九 后台作业（模型面）：同沙箱、同资源封顶
    def test_background_job_sandboxed_and_output_capped(self):
        """后台作业也进沙箱，且输出体积超限即被杀（不留超限的作业在跑）。"""
        root = self.tmp / "bgroot"
        root.mkdir()
        sess = self.tmp / "bgsess"
        sess.mkdir()
        started = background_job(root, "start",
                                 cmd="python3 -c \"print('x'*200000)\"",
                                 session_dir=sess)
        out = {}
        deadline = time.time() + 25
        while time.time() < deadline:
            out = background_job(root, "output", job_id=started["job_id"],
                                 session_dir=sess)
            if out.get("resource_error"):
                break
            time.sleep(0.4)
        self.assertEqual(out.get("resource_error"), "output_bytes",
                         f"后台作业输出体积没封顶：{out.get('resource_error')}")
        self.assertFalse(bool(out.get("running")), "超限的作业还在跑")


if __name__ == "__main__":
    unittest.main()
