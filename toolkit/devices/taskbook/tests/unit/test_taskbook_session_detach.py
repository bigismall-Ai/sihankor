"""会话脱离（session detach）考题面——派单后端自成会话，不被总台按作业组回收误杀。

现场：py/desk_gateway.py 的 ``_run_job`` 起设备用 ``start_new_session=True``（设备自成组），
设备进程退出后若组里还有后代就 ``kill_group(pgid)`` 收尾（避免超时孙进程成孤儿）。
``taskbook.dispatch`` 返回后其异步后端仍在 taskbook 的进程组里 ⇒ 总台收尾按组一杀，
施工后端（opencode／doubao）被连带杀死（2026-12-16 两次派单零输出实锤，此前只靠 rig
旁路 ``backend_detach.py`` 绕行）。本件钉三事（每件都能红起来）：

  ① ``_default_session_runner`` 起的后端子进程自成会话（pgid == 自身 pid）；
  ② 父进程（模拟派单进程）退出并被按**原进程组** killpg 回收后，后端仍活着；
  ③ ``session_pid``／会话句柄记录与按 pid 终止（cancel／expire／回滚）路径不回退。

诚实面：真子进程、真进程组，不联网、不调真模型；测试自己起的子进程一律清理（不留孤儿）。
"""
from __future__ import annotations
import desk_wake as _wake
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = _wake.project_dir()
PY_DIR = _wake.path('py_face')
sys.path.insert(0, str(PY_DIR))
import taskbook

#: 后端子进程：长睡，等测试按 pid 清掉（不联网、不碰模型）。
BACKEND_SCRIPT = "import time\ntime.sleep(600)\n"

#: 派单父进程：模拟 taskbook dispatch 进程——真调产品码起异步后端，写 pid 后即退出。
PARENT_SCRIPT = '''
import sys
from pathlib import Path
py_dir, root_dir, taskbook_src, backend, out_path, err_path, pid_path = sys.argv[1:8]
sys.path.insert(0, py_dir)
import boot
import desk_wake
root = Path(root_dir)
desk_wake.wake(project_dir=root, paths=boot.paths(root))
sys.path.insert(0, taskbook_src)
import taskbook
pid = int(taskbook._default_session_runner(
    [sys.executable, backend], root, Path(out_path), Path(err_path)))
Path(pid_path).write_text(str(pid), encoding='utf-8')
'''.lstrip()


def _alive(pid: int) -> bool:
    try:
        reaped, _ = os.waitpid(pid, os.WNOHANG)   # 自己是父进程时：顺手收尸，僵尸不算活
    except ChildProcessError:
        pass                                       # 不是自己的孩子（已托孤给 init）
    except OSError:
        pass
    else:
        if reaped == pid:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _wait_dead(pid: int, timeout: float=10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.05)
    return not _alive(pid)


class SessionDetachTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='tb-session-detach-'))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self._pids: list[int] = []
        self.addCleanup(self._reap_pids)
        self.backend = self.tmp / 'backend_sleep.py'
        self.backend.write_text(BACKEND_SCRIPT, encoding='utf-8')

    def _reap_pids(self) -> None:
        """测试末清自己起的子进程（SIGKILL＋等死）——不留孤儿。"""
        for pid in list(self._pids):
            proc = None
            for cand in list(taskbook._SESSIONS.values()):
                if int(cand.pid) == int(pid):
                    proc = cand
                    break
            try:
                os.kill(int(pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            if proc is not None:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            _wait_dead(int(pid))

    def _start_session(self, name: str) -> tuple[int, Path]:
        out = self.tmp / f'{name}.out'
        err = self.tmp / f'{name}.err'
        pid = int(taskbook._default_session_runner(
            [sys.executable, str(self.backend)], self.tmp, out, err))
        self._pids.append(pid)
        return pid, out

    def test_01_runner_starts_backend_in_own_session(self):
        """后端子进程自成会话：pgid == 自身 pid，且不等于调用方进程组。"""
        pid, out = self._start_session('own-session')
        self.assertGreater(pid, 0, 'runner 没回 pid')
        self.assertTrue(_alive(pid), '后端子进程没起来（或起即死）')
        child_pgid = os.getpgid(pid)
        self.assertEqual(child_pgid, pid,
                         f'后端子进程没自成会话：pgid={child_pgid} pid={pid}——'
                         '它仍在派单进程的组里，总台按组回收会连带杀掉')
        self.assertNotEqual(child_pgid, os.getpgid(0),
                            '后端与调用方同组（脱离没生效）')
        handle = taskbook._SESSIONS.get(str(out))
        self.assertIsNotNone(handle, '会话句柄没登记（cancel/回滚路径依赖它）')
        self.assertEqual(int(handle.pid), pid, '登记句柄的 pid 与 runner 回的 pid 不一致')
        self.assertTrue(taskbook._pid_alive(pid),
                        'collect/expire 用的 pid 探活看不见这只会话')

    def test_02_backend_survives_parent_group_reap(self):
        """父进程退出后总台按原进程组 killpg 收尾——后端仍活着并可按 pid 清理。"""
        parent_script = self.tmp / 'dispatch_parent.py'
        parent_script.write_text(PARENT_SCRIPT, encoding='utf-8')
        pid_file = self.tmp / 'backend.pid'
        out = self.tmp / 'parent-child.out'
        err = self.tmp / 'parent-child.err'
        taskbook_src = str(Path(taskbook.__file__).resolve().parent)
        parent = subprocess.Popen(
            [sys.executable, str(parent_script), str(PY_DIR), str(REPO),
             taskbook_src, str(self.backend), str(out), str(err), str(pid_file)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True)          # 与 desk_gateway `_run_job` 同形：设备自成组
        try:
            _pout, perr = parent.communicate(timeout=60)
        finally:
            if parent.poll() is None:
                parent.kill()
                parent.communicate()
        self.assertEqual(parent.returncode, 0, f'派单父进程自己红了：{perr}')
        self.assertTrue(pid_file.is_file(), '父进程没写出后端 pid（后端没起来）')
        child_pid = int(pid_file.read_text(encoding='utf-8').strip())
        self._pids.append(child_pid)
        parent_pgid = int(parent.pid)        # start_new_session ⇒ 父进程即组长，pgid == pid

        # 先记脱离证据（先红点就在这：修前后端与父进程同组）
        self.assertIsNotNone(child_pid)
        child_pgid_before = os.getpgid(child_pid)
        self.assertNotEqual(
            child_pgid_before, parent_pgid,
            f'后端子进程还在派单父进程的组里：child_pgid={child_pgid_before} '
            f'parent_pgid={parent_pgid}——总台收尾会连带杀掉')

        # 复刻总台收尾：父进程已退出、组里若还有后代即 killpg 整组
        try:
            os.killpg(parent_pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        time.sleep(0.2)
        self.assertTrue(_alive(child_pid), '父组回收后后端不在了——派单后施工无人干活')

    def test_03_session_pid_termination_path_still_works(self):
        """cancel／expire／回滚按 pid 终止会话的路子没被脱离改坏（SIGTERM 即退）。"""
        pid, _out = self._start_session('pid-kill')
        os.kill(pid, signal.SIGTERM)
        self.assertTrue(_wait_dead(pid, timeout=10),
                        f'按 pid SIGTERM 后会话 {pid} 仍活着——cancel/expire 路径回退')
        self.assertFalse(_alive(pid), f'会话 {pid} 没退，清理路径失效')


if __name__ == '__main__':
    unittest.main()
