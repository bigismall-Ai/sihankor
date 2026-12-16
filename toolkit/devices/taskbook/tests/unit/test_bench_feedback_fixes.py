"""bench-feedback-fix 批回归件（2026-12-15）：上批 warmup20 失败归因审计反馈的四条引擎侧工程缺口，
各一组先红后绿考题（纯 mock／本地假端口——不联网、不调真模型、不连真 docker）。

  ① 填卡／塔／判桥 runner 仓内导入面：PYTHONPATH 首放同名坏 model_assets（缺 chat_raw_values），
     三个 runner 子进程仍选中仓内 canonical 件——不报 AttributeError／ModuleNotFoundError。
  ② 回退 diff 判卷前置预检＋补丁指纹对账：坏 hunk 在判卷容器 `git apply --check` 预演失败 →
     rejected／覆盖类 patch_error／无 not_found／未起测；判卷器回传指纹不符 → rejected 且理由点名；
     正常补丁路径不回归。
  ③ 长请求传输韧性：本地假 SSE 端口持续小间隔发 chunk（总时长超 timeout）仍成功；真停滞超
     timeout 仍超时；Q 席席卡解析走流式；usage／工具分片／reasoning 出口归一同形。
  ④ reasoning 全文落盘：长 reasoning 经响应 → model.answered 的 response_ref 物件可取回全文；
     model.responded.responded 无全文、reasoning_head 仍截 80、reasoning_len／reasoning_sha256 对表。

收集闸命令（cwd＝仓根；PYTHONPATH 带 runtime 根与引导件根）：
  python3 -m unittest discover -s <taskbook 单测目录> -p "test_bench_feedback_fixes.py" -v
"""
from __future__ import annotations

import hashlib
import http.server
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import boot
import desk_wake as _wake

_ROOT = boot.repo_root(Path(__file__).resolve())
if not _wake.is_awake():
    _wake.wake(project_dir=_ROOT, paths=boot.paths(_ROOT))
for _dir in boot.import_surface_dirs(_ROOT):
    if _dir not in sys.path:
        sys.path.append(_dir)

from bench import judge as judgemod  # noqa: E402
from bench import runner as runnermod  # noqa: E402
from sihruntime import providers  # noqa: E402
from sihruntime import tools as sitools  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import Engine, Session  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402

REQUEST = {'agent': 'writer', 'charter': '你是写手。', 'task': '读一下 a.txt 再说。', 'turn': 1, 'history': [], 'tools': []}
GOLD_PATCH = 'diff --git a/pkg/mod.py b/pkg/mod.py\n--- a/pkg/mod.py\n+++ b/pkg/mod.py\n@@ -1,2 +1,2 @@\n-def f():\n-    return 0\n+def f():\n+    return 1\n'
BAD_HUNK = 'diff --git a/pkg/mod.py b/pkg/mod.py\n--- a/pkg/mod.py\n+++ b/pkg/mod.py\n@@ -1,2 +1,2 @@\n-def f():\n-    return 7\n+def f():\n+    return 1\n'
TEST_PATCH = 'diff --git a/pkg/cases/test_a.py b/pkg/cases/test_a.py\nnew file mode 100644\n--- /dev/null\n+++ b/pkg/cases/test_a.py\n@@ -0,0 +1,6 @@\n+def test_one():\n+    assert True\n+\n+\n+def test_regress():\n+    assert True\n'
REASONING = '先读文件再回答，' * 24          # 216 字（> 80，head 截不到全文）


def _chat_src() -> Path:
    return _wake.path('file_py_chat_worker_py').parent


def _canonical_model_assets() -> Path:
    entry = Path(boot.paths(_ROOT).get('seats_src'))
    return (entry.parent if entry.is_file() else entry) / 'model_assets.py'


def _question():
    """一道 remote-docker＋nodes_pass 的卷（属性形——跑批面 `getattr(question, 'env'/'judge')` 现读）。"""
    return types.SimpleNamespace(id='swebench-verified/demo__demo-1', judge={'gate': 'nodes_pass', 'fail_to_pass': ['pkg/cases/test_a.py::test_one', 'pkg/cases/test_a.py::test_two'], 'pass_to_pass': ['pkg/cases/test_a.py::test_regress']}, env={'form': 'remote-docker', 'host': 'siinfer', 'image': 'swebench/sweb.eval.x86_64.demo:latest'}, material={'gold_patch': GOLD_PATCH, 'test_patch': TEST_PATCH})


_REAL_RUN = subprocess.run  # 假 docker 真跑 git 时用——不被自己拦下


def _clean_base(tmp: Path) -> Path:
    """判卷基底的干净副本（临时 git 仓：pkg/mod.py 在基底态、测试文件尚不存在）。"""
    base = tmp / 'base'
    (base / 'pkg').mkdir(parents=True)
    (base / 'pkg' / 'mod.py').write_text('def f():\n    return 0\n', encoding='utf-8')
    git = ['git', '-C', str(base), '-c', 'user.name=t', '-c', 'user.email=t@t']
    subprocess.run(['git', 'init', '-q', str(base)], check=True)
    subprocess.run(git + ['add', '-A'], check=True)
    subprocess.run(git + ['commit', '-q', '-m', 'base'], check=True)
    return base


class _DockerFake:
    """假 docker（拦 judgemod.subprocess.run，返回 CompletedProcess）。

    预演命令 `git apply --check` 与应用命令 `git apply` **都不按剧本**——在真干净基底
    （临时 git 仓）上真跑 git，坏 hunk 真的打不上（真跑走 `_REAL_RUN`，不被自己拦下）；
    其余按剧本：cp 记下容器内路径→本地补丁件，checkout／conda 探测回 0，pytest 回
    1 passed 并计数（起测即可数）。
    """

    def __init__(self, base: Path):
        self.base = base
        self.calls: list[list[str]] = []
        self.copied: dict[str, Path] = {}
        self.tests_started = 0

    def texts(self) -> list[str]:
        return [' '.join(c) for c in self.calls]

    def __call__(self, argv, **kwargs):
        argv = list(argv)
        self.calls.append(argv)
        if not argv or argv[0] != 'docker':
            return subprocess.CompletedProcess(argv, 0, '', '')
        verb = argv[1] if len(argv) > 1 else ''
        if verb == 'run':
            return subprocess.CompletedProcess(argv, 0, 'c0ffee\n', '')
        if verb == 'cp':
            self.copied[argv[-1].split(':', 1)[1]] = Path(argv[-2])
            return subprocess.CompletedProcess(argv, 0, '', '')
        if verb == 'exec':
            return self._exec(argv)
        return subprocess.CompletedProcess(argv, 0, '', '')

    def _exec(self, argv):
        command = argv[-1] if argv else ''
        if 'git apply' in command:
            # 预演（--check）与应用两路都**真跑** git：坏 hunk 在干净基底上真的打不上
            # ——预演与应用的读数一致（真容器里两者也是同一份补丁对同一基底）。
            remote = command.split()[-1].strip('\'"')
            local = self.copied.get(remote)
            if local is None:
                return subprocess.CompletedProcess(argv, 1, '', 'error: 补丁件没 cp 进容器\n')
            res = _REAL_RUN(['git', '-C', str(self.base), 'apply', '--check', '--whitespace=nowarn', str(local)], capture_output=True, text=True)
            return subprocess.CompletedProcess(argv, res.returncode, res.stdout, res.stderr)
        if 'checkout --' in command or judgemod.CONDA_PROBE_MARK in command:
            return subprocess.CompletedProcess(argv, 0, '', '')
        if 'pytest' in command:
            self.tests_started += 1
            return subprocess.CompletedProcess(argv, 0, '1 passed\n', '')
        return subprocess.CompletedProcess(argv, 0, '', '')


class _FakeSseServer:
    """本地假 SSE 端口（纯标准库）：按 gap 间隔逐块发 data: 行；可在第 stall_after 块前停顿 stall 秒。"""

    def __init__(self, chunks: list[str], *, gap: float = 0.0, stall_after: int | None = None, stall: float = 0.0):
        outer = self
        self.chunks = list(chunks)
        self.gap = gap
        self.stall_after = stall_after
        self.stall = stall
        self.requests: list[dict] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                body = self.rfile.read(n)
                try:
                    outer.requests.append(json.loads(body.decode('utf-8')))
                except ValueError:
                    outer.requests.append({'_raw': body.decode('utf-8', 'replace')})
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Transfer-Encoding', 'chunked')
                self.end_headers()
                try:
                    for i, line in enumerate(outer.chunks):
                        if outer.stall_after is not None and i == outer.stall_after:
                            time.sleep(outer.stall)
                        if outer.gap:
                            time.sleep(outer.gap)
                        payload = (line + '\n').encode('utf-8')
                        self.wfile.write(f'{len(payload):x}\r\n'.encode('ascii') + payload + b'\r\n')
                        self.wfile.flush()
                    self.wfile.write(b'0\r\n\r\n')
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

            def log_message(self, *args):
                pass

        self._httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._httpd.shutdown()
        self._httpd.server_close()
        return False

    def url(self) -> str:
        return f'http://127.0.0.1:{self.port}/v1'


def _sse(obj: dict) -> str:
    return 'data: ' + json.dumps(obj, ensure_ascii=False)


def _content_stream(text: str, *, per_chunk: int = 4, usage: bool = True) -> list[str]:
    """一段 final 回答拆成多块 content delta（总时长靠块数与 gap 拉长）。"""
    lines = [_sse({'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': ''}}]})]
    for i in range(0, len(text), per_chunk):
        lines.append(_sse({'choices': [{'index': 0, 'delta': {'content': text[i:i + per_chunk]}}]}))
    last = {'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]}
    if usage:
        last['usage'] = {'prompt_tokens': 5, 'completion_tokens': 7, 'total_tokens': 12}
    lines.append(_sse(last))
    lines.append('data: [DONE]')
    return lines


def _tool_message(reasoning: str) -> dict:
    return {'role': 'assistant', 'content': '看完了。', 'reasoning_content': reasoning, 'tool_calls': [{'id': 'call_0', 'type': 'function', 'function': {'name': 'read_file', 'arguments': '{"path": "a.txt"}'}}]}


def _tool_stream(reasoning: str, *, usage: bool = True) -> list[str]:
    lines = [_sse({'choices': [{'index': 0, 'delta': {'role': 'assistant', 'reasoning_content': reasoning[:100]}}]})]
    lines.append(_sse({'choices': [{'index': 0, 'delta': {'content': '看'}}]}))
    lines.append(_sse({'choices': [{'index': 0, 'delta': {'content': '完了。'}}]}))
    lines.append(_sse({'choices': [{'index': 0, 'delta': {'tool_calls': [{'index': 0, 'id': 'call_0', 'type': 'function', 'function': {'name': 'read_file', 'arguments': ''}}]}}]}))
    lines.append(_sse({'choices': [{'index': 0, 'delta': {'reasoning_content': reasoning[100:]}}]}))
    lines.append(_sse({'choices': [{'index': 0, 'delta': {'tool_calls': [{'index': 0, 'function': {'arguments': '{"path": "a.txt"}'}}]}}]}))
    last = {'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'tool_calls'}]}
    if usage:
        last['usage'] = {'prompt_tokens': 11, 'completion_tokens': 7, 'total_tokens': 18}
    lines.append(_sse(last))
    lines.append('data: [DONE]')
    return lines


# ---------------------------------------------------------------- ① runner 仓内导入面
class RunnerImportSurfaceTest(unittest.TestCase):
    RUNNERS = ('chat_fill_runner.py', 'chat_tower_runner.py', 'chat_judge_runner.py')

    def _bad_surface(self, tmp: Path) -> Path:
        """同名坏件：runtime 同文持有件的样子（缺 chat_raw_values）——放在 PYTHONPATH 首。"""
        bad = tmp / 'shadow'
        bad.mkdir()
        (bad / 'model_assets.py').write_text('class ModelAssetError(Exception):\n    pass\n', encoding='utf-8')
        return bad

    def test_runners_import_canonical_model_assets(self):
        """自搭导入面：坏件在 sys.path 首位，三个 runner 的 `_import_model_assets()` 仍回 canonical 件。"""
        canonical = _canonical_model_assets().resolve()
        with tempfile.TemporaryDirectory() as td:
            bad = self._bad_surface(Path(td))
            sys.path.insert(0, str(bad))
            sys.modules.pop('model_assets', None)
            try:
                for name in self.RUNNERS:
                    with self.subTest(runner=name):
                        spec = importlib.util.spec_from_file_location(name[:-3], _chat_src() / name)
                        mod = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(mod)
                        ma = mod._import_model_assets()
                        self.assertTrue(hasattr(ma, 'chat_raw_values'), f'{name} 导入的 model_assets 缺 chat_raw_values：{getattr(ma, "__file__", None)}')
                        self.assertEqual(Path(ma.__file__).resolve(), canonical)
            finally:
                sys.path.remove(str(bad))
                sys.modules.pop('model_assets', None)

    def _run_runner(self, name: str, tmp: Path, pythonpath: Path, extra: dict | None = None, stdin: str = '') -> subprocess.CompletedProcess:
        home = tmp / 'home'
        home.mkdir(exist_ok=True)
        env = {'PATH': os.environ.get('PATH', ''), 'HOME': str(home), 'TMPDIR': str(tmp), 'PYTHONPATH': str(pythonpath), 'PYTHONDONTWRITEBYTECODE': '1', 'LC_ALL': 'C.UTF-8'}
        env.update(extra or {})
        return subprocess.run([sys.executable, str(_chat_src() / name)], input=stdin, capture_output=True, text=True, timeout=180, env=env)

    def test_fill_runner_subprocess_ignores_shadow(self):
        """填卡桥子进程：坏件在 PYTHONPATH 首，接线件里 import 的 model_assets 仍是 canonical（守卫按册点名拒载），不报 AttributeError。

        wiring 落在树外临时目录——canonical `model_assets.resolve_asset` 的守卫按册拒载仓外绝对路径
        （stderr 点名「[model-assets] 拒载点名」→ 退出码 3）；坏件根本没有 load_law，改前在这里就 AttributeError。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bad = self._bad_surface(tmp)
            wiring = tmp / 'wiring'
            wiring.mkdir()
            (wiring / 'fill_ort_server.py').write_text('', encoding='utf-8')
            proc = self._run_runner('chat_fill_runner.py', tmp, bad, {'SIH_CHAT_FILL_WIRING': str(wiring)}, stdin='{"prompt": "x"}\n')
            self.assertNotIn('AttributeError', proc.stderr, proc.stderr)
            self.assertNotIn('ModuleNotFoundError', proc.stderr, proc.stderr)
            self.assertEqual(proc.returncode, 3, proc.stderr)
            self.assertIn('[model-assets] 拒载点名', proc.stderr, proc.stderr)
            self.assertNotIn('load_law', proc.stderr, proc.stderr)

    def test_tower_runner_subprocess_ignores_shadow(self):
        """判同塔子进程：坏件在 PYTHONPATH 首，走到 canonical 的缺席闭集（退出码 3 点名模型件不在场），不报 AttributeError。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bad = self._bad_surface(tmp)
            proc = self._run_runner('chat_tower_runner.py', tmp, bad)
            self.assertNotIn('AttributeError', proc.stderr, proc.stderr)
            self.assertNotIn('ModuleNotFoundError', proc.stderr, proc.stderr)
            self.assertEqual(proc.returncode, 3, proc.stderr)
            self.assertTrue('模型件不在场' in proc.stderr or '依赖不在' in proc.stderr, proc.stderr)

    def test_judge_runner_subprocess_ignores_shadow(self):
        """判桥子进程：onnx 依赖以同名桩件满足，坏 model_assets 在 PYTHONPATH 首——走到 canonical 的缺席闭集，不报 AttributeError。

        桩 onnxruntime 的 InferenceSession 一装即抛 FileNotFoundError（桩不装真模型）→ 两席都落
        「模型件不在场／装载失败」缺席闭集 → 退出码 3；全程不出现 model_assets 的 AttributeError。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bad = self._bad_surface(tmp)
            (bad / 'numpy.py').write_text('', encoding='utf-8')
            (bad / 'onnxruntime.py').write_text('def set_default_logger_severity(level):\n    pass\n\n\nclass SessionOptions:\n    pass\n\n\nclass InferenceSession:\n    def __init__(self, *a, **k):\n        raise FileNotFoundError("模型件不在场（桩：onnxruntime 假件不装真模型）")\n', encoding='utf-8')
            (bad / 'tokenizers.py').write_text('class Tokenizer:\n    pass\n', encoding='utf-8')
            proc = self._run_runner('chat_judge_runner.py', tmp, bad)
            self.assertNotIn('AttributeError', proc.stderr, proc.stderr)
            self.assertNotIn('ModuleNotFoundError', proc.stderr, proc.stderr)
            self.assertEqual(proc.returncode, 3, proc.stderr)
            self.assertIn('模型件不在场', proc.stderr, proc.stderr)


# ---------------------------------------------------------------- ② 回退 diff 预检＋指纹对账
class PatchPreflightTest(unittest.TestCase):

    def _judge(self, tmp: Path, patch: str, fake: _DockerFake) -> tuple:
        target = tmp / 'target'
        target.mkdir(exist_ok=True)
        with mock.patch.object(judgemod.subprocess, 'run', fake):
            return runnermod._judge_model_patch(_question(), target, patch, '', session_id='s1')

    def test_bad_hunk_rejected_before_tests(self):
        """坏 hunk：容器内 `git apply --check` 预演失败 → rejected／覆盖类 patch_error／无 not_found／未起测。"""
        with tempfile.TemporaryDirectory() as td:
            fake = _DockerFake(_clean_base(Path(td)))
            verdict, reason, judged, kind = self._judge(Path(td), BAD_HUNK, fake)
        self.assertEqual(verdict, 'rejected', (reason, judged))
        self.assertEqual(judged.get('coverage_class'), 'patch_error', judged)
        self.assertNotIn('not_found', json.dumps(judged, ensure_ascii=False), judged)
        self.assertNotIn('not_found', reason, reason)
        self.assertFalse(judged.get('patch_applied'), judged)
        self.assertEqual(fake.tests_started, 0, fake.texts())
        self.assertTrue(any('git apply --check' in text for text in fake.texts()), fake.texts())

    def test_judge_fingerprint_mismatch_rejected(self):
        """判卷器回传的补丁指纹与抽取处不符 → rejected，理由点名指纹。"""
        forged = {'verdict': 'pass', 'nodes': [{'node': 'pkg/cases/test_a.py::test_one', 'status': 'passed'}], 'failure_class': '', 'reason': '节点全过', 'patch_applied': True, 'judge_patch_sha256': 'f' * 64}
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(judgemod, 'judge_docker_nodes', lambda *a, **k: dict(forged)):
                verdict, reason, judged, kind = runnermod._judge_model_patch(_question(), Path(td), GOLD_PATCH, '', session_id='s1')
        self.assertEqual(verdict, 'rejected', (reason, judged))
        self.assertIn('指纹', reason, reason)
        self.assertEqual(judged.get('coverage_class'), 'patch_error', judged)
        self.assertEqual(judged.get('patch_sha256'), hashlib.sha256(GOLD_PATCH.encode('utf-8')).hexdigest(), judged)

    def test_good_patch_path_unchanged(self):
        """正常补丁：预演过 → 打得上 → 起测 → pass；指纹两处对账一致。"""
        with tempfile.TemporaryDirectory() as td:
            fake = _DockerFake(_clean_base(Path(td)))
            verdict, reason, judged, kind = self._judge(Path(td), GOLD_PATCH, fake)
        self.assertEqual(verdict, 'pass', (reason, judged))
        self.assertTrue(judged.get('patch_applied'), judged)
        self.assertEqual(fake.tests_started, 3, fake.texts())
        self.assertEqual(judged.get('coverage_class'), 'judged', judged)
        want = hashlib.sha256(GOLD_PATCH.encode('utf-8')).hexdigest()
        self.assertEqual(judged.get('patch_sha256'), want, judged)
        self.assertEqual(judged.get('judge_patch_sha256'), want, judged)

    def test_disk_diff_fingerprint_reconciled(self):
        """落盘的 patches/<slug>.diff 与待判 patch_text 对账：字节不一致 → rejected 点名指纹；一致 → 原判不动。"""
        with tempfile.TemporaryDirectory() as td:
            diff_path = Path(td) / 'patches' / 'demo.diff'
            diff_path.parent.mkdir(parents=True)
            judged = {'verdict': 'pass', 'failure_class': '', 'reason': '节点全过', 'coverage_class': 'judged'}
            diff_path.write_text(GOLD_PATCH, encoding='utf-8')
            verdict, reason, out = runnermod._reconcile_disk_patch('pass', '节点全过', dict(judged), GOLD_PATCH, diff_path)
            self.assertEqual((verdict, reason, out), ('pass', '节点全过', judged))
            diff_path.write_text(BAD_HUNK, encoding='utf-8')
            verdict, reason, out = runnermod._reconcile_disk_patch('pass', '节点全过', dict(judged), GOLD_PATCH, diff_path)
            self.assertEqual(verdict, 'rejected', (reason, out))
            self.assertIn('指纹', reason, reason)
            self.assertEqual(out.get('coverage_class'), 'patch_error', out)
            self.assertEqual(out.get('patch_sha256'), hashlib.sha256(GOLD_PATCH.encode('utf-8')).hexdigest(), out)
            self.assertEqual(out.get('diff_sha256'), hashlib.sha256(BAD_HUNK.encode('utf-8')).hexdigest(), out)


# ---------------------------------------------------------------- ③ 长请求传输韧性
class LongRequestTransportTest(unittest.TestCase):

    def test_q_seat_card_parses_streaming(self):
        """Q 席席卡声明流式：装载面读到 stream=True，端口实例走 SSE 出口、时限仍是 900s。"""
        rows = Engine._load_providers(_wake.path_join('runtime_config', 'providers.toml'))
        self.assertTrue(rows['local-qwen'].get('stream'), rows['local-qwen'])
        self.assertEqual(int(rows['local-qwen'].get('timeout_s') or 0), 900, rows['local-qwen'])
        with tempfile.TemporaryDirectory() as td:
            eng = Engine(Path(td) / 'run', agents_path=_wake.path_join('runtime_config', 'agents.go.toml'))
            prov = eng._provider({'provider': 'local-qwen', 'model': 'x'})
        self.assertIs(prov.transport, providers._http_sse)
        self.assertTrue(prov.stream)
        self.assertEqual(prov.timeout, 900)

    def test_progress_keeps_long_stream_alive_beyond_timeout(self):
        """持续有 chunk 到达就不掐：块间隔 < timeout、总时长 > timeout 仍成功，usage 照常记账。"""
        text = '长' * 36
        with _FakeSseServer(_content_stream(text, per_chunk=4, usage=True), gap=0.2) as server:
            prov = providers.OpenAICompatible(server.url(), '', 'm', transport=providers._http_sse, stream=True, timeout=1)
            t0 = time.monotonic()
            resp = prov.complete(REQUEST)
            elapsed = time.monotonic() - t0
        self.assertGreater(elapsed, 1.0, elapsed)
        self.assertEqual(resp['action'], 'final')
        self.assertEqual(resp['text'], text)
        self.assertEqual(resp['usage']['tokens'], 12)
        body = server.requests[0]
        self.assertTrue(body.get('stream'), body)
        self.assertEqual(body.get('stream_options'), {'include_usage': True}, body)

    def test_real_stall_still_times_out(self):
        """真停滞（连续 timeout 秒无任何字节）仍按传输层超时处理。"""
        with _FakeSseServer(_content_stream('x' * 8, usage=False), gap=0.05, stall_after=2, stall=1.5) as server:
            prov = providers.OpenAICompatible(server.url(), '', 'm', transport=providers._http_sse, stream=True, timeout=1)
            with mock.patch.object(providers, 'RETRY_SLEEPS', (0, 0, 0)), mock.patch.object(providers, 'TIMEOUT_RETRY_LIMIT', 1):
                with self.assertRaises(providers.TransportError) as caught:
                    prov.complete(REQUEST)
        self.assertIn('timed out', str(caught.exception), caught.exception)

    def test_stream_without_usage_does_not_zero_token_ledger(self):
        """流式服务端不回 usage：token 账不静默归零——走既有估算口径（output_source=estimate）。"""
        with _FakeSseServer(_content_stream('答', usage=False), gap=0.0) as server, tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            (tmp / 'work').mkdir()
            prov = providers.OpenAICompatible(server.url(), '', 'm', transport=providers._http_sse, stream=True, timeout=5)
            gw = sitools.Tools(Ledger(tmp / 'ledger.ndjson'), Artifacts(tmp / 'artifacts'), {'writer': {'id': 'writer', 'budget': {'tokens': 0}}}, tmp / 'work')
            resp = gw.model_call('writer', 1, prov, dict(REQUEST, estimate_tokens=321))
            row = next(ev['payload'] for ev in gw.ledger.events if ev['type'] == 'model.responded')
        self.assertNotIn('tokens', resp['usage'], resp['usage'])
        self.assertEqual(row['output_source'], 'estimate', row)
        self.assertEqual(row['tokens'], 321, row)

    def test_stream_exit_normalized_same_as_plain_json(self):
        """出口归一同形：流式（含 reasoning／工具分片）与非流式同一份 message → say／args／call_id／usage／responded 逐字段同。"""
        raw = {'model': 'm', 'choices': [{'index': 0, 'message': _tool_message(REASONING), 'finish_reason': 'tool_calls'}], 'usage': {'prompt_tokens': 11, 'completion_tokens': 7, 'total_tokens': 18}}
        plain = providers.OpenAICompatible('http://x/v1', '', 'm', transport=lambda *a, **k: json.loads(json.dumps(raw)))
        base = plain.complete(REQUEST)
        with _FakeSseServer(_tool_stream(REASONING, usage=True), gap=0.0) as server:
            streamed = providers.OpenAICompatible(server.url(), '', 'm', transport=providers._http_sse, stream=True, timeout=5).complete(REQUEST)
        for key in ('action', 'tool', 'args', 'say', 'call_id', 'usage', 'responded', 'reasoning_text'):
            self.assertEqual(streamed[key], base[key], key)
        self.assertEqual(streamed['action'], 'tool')
        self.assertEqual(streamed['args'], {'path': 'a.txt'})


# ---------------------------------------------------------------- ④ reasoning 全文落盘
class ReasoningFullTextTest(unittest.TestCase):

    def test_final_turn_reasoning_full_text_retrievable_via_response_ref(self):
        """final 回合：全文随响应入物件库（model.answered.response_ref 可取回）；账行只留判别位＋全宽指纹。"""
        raw = {'model': 'm', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': '答完了。', 'reasoning_content': REASONING}, 'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 5, 'completion_tokens': 7, 'total_tokens': 12}}
        prov = providers.OpenAICompatible('http://x/v1', '', 'm', transport=lambda *a, **k: json.loads(json.dumps(raw)))
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            (tmp / 'work').mkdir()
            gw = sitools.Tools(Ledger(tmp / 'ledger.ndjson'), Artifacts(tmp / 'artifacts'), {'writer': {'id': 'writer', 'budget': {'tokens': 0}}}, tmp / 'work')
            resp = gw.model_call('writer', 1, prov, dict(REQUEST))
            eng = Engine(tmp / 'run', agents_path=_wake.path_join('runtime_config', 'agents.go.toml'))
            (tmp / 'sess').mkdir()
            s = Session(tmp / 'sess', Artifacts(tmp / 'sess-artifacts'))
            eng._record_answer(s, {'id': 'writer'}, {'id': 's1'}, 1, resp)
            answered = next(ev['payload'] for ev in s.ledger.events if ev['type'] == 'model.answered')
            back = s.artifacts.get(answered['response_ref'])
            row = next(ev['payload'] for ev in gw.ledger.events if ev['type'] == 'model.responded')
        self.assertEqual(resp['reasoning_text'], REASONING)
        self.assertEqual(back['reasoning_text'], REASONING)
        disc = resp['responded']
        self.assertEqual(disc['reasoning_head'], REASONING[:80])
        self.assertEqual(disc['reasoning_len'], len(REASONING))
        self.assertEqual(disc['reasoning_sha256'], hashlib.sha256(REASONING.encode('utf-8')).hexdigest())
        self.assertNotIn(REASONING, json.dumps(disc, ensure_ascii=False))
        self.assertNotIn(REASONING, json.dumps(row, ensure_ascii=False))
        self.assertEqual(row['responded']['reasoning_sha256'], hashlib.sha256(REASONING.encode('utf-8')).hexdigest())

    def test_tool_turn_reasoning_full_text_retrievable_via_response_ref(self):
        """工具回合同理：reasoning 全文随响应入物件库。"""
        raw = {'model': 'm', 'choices': [{'index': 0, 'message': _tool_message(REASONING), 'finish_reason': 'tool_calls'}], 'usage': {'prompt_tokens': 11, 'completion_tokens': 7, 'total_tokens': 18}}
        prov = providers.OpenAICompatible('http://x/v1', '', 'm', transport=lambda *a, **k: json.loads(json.dumps(raw)))
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            eng = Engine(tmp / 'run', agents_path=_wake.path_join('runtime_config', 'agents.go.toml'))
            (tmp / 'sess').mkdir()
            s = Session(tmp / 'sess', Artifacts(tmp / 'sess-artifacts'))
            eng._record_answer(s, {'id': 'writer'}, {'id': 's1'}, 2, prov.complete(REQUEST))
            answered = next(ev['payload'] for ev in s.ledger.events if ev['type'] == 'model.answered')
            back = s.artifacts.get(answered['response_ref'])
        self.assertEqual(back['action'], 'tool')
        self.assertEqual(back['reasoning_text'], REASONING)

    def test_failed_response_reasoning_keeps_pointer(self):
        """失败回包（零输出）：provider 已拿到的 reasoning 全文留等价指针（model.failed.reasoning_ref 可取回）。"""
        raw = {'model': 'm', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': '', 'reasoning_content': REASONING}, 'finish_reason': 'length'}]}
        prov = providers.OpenAICompatible('http://x/v1', '', 'm', transport=lambda *a, **k: json.loads(json.dumps(raw)))
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            (tmp / 'work').mkdir()
            gw = sitools.Tools(Ledger(tmp / 'ledger.ndjson'), Artifacts(tmp / 'artifacts'), {'writer': {'id': 'writer', 'budget': {'tokens': 0}}}, tmp / 'work')
            with self.assertRaises(sitools.Reject) as caught:
                gw.model_call('writer', 1, prov, dict(REQUEST))
            failed = next(ev['payload'] for ev in gw.ledger.events if ev['type'] == 'model.failed')
            # 物件库（sqlite＋镜像件）住在临时目录里：取回必须在 with 内——目录清理后再读只是靠已删文件的
            # fd 偶然放行（本机偶绿、他机 disk I/O error 的假绿），不是契约。
            back = gw.artifacts.get(failed['reasoning_ref'])
        self.assertEqual(caught.exception.rule, 'AGT-05')
        self.assertEqual(failed['responded']['finish_reason'], 'length')
        self.assertIn('reasoning_ref', failed, failed)
        self.assertEqual(back['reasoning_text'], REASONING)


if __name__ == '__main__':
    unittest.main()
