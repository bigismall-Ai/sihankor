"""test_w49_portable_defaults —— R22 跨平台默认路径（默认改空串，桥如实缺席）。

离线：不设 env、不联网、不读密钥。
覆盖点：源码不再含 /Users/moc 默认；TOWER_PYTHON_DEFAULT / FILL_PYTHON_DEFAULT 为空串；
空即如实缺席（FillBridge._ensure False、TowerBridge.scores 缺席）；显式 env 仍可用。
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import _wake_stub

_wake_stub.ensure()

# 隔离：会话账的意图侧账不许落到仓内 core/law（每次测试进程用临时账位）
import atexit as _atexit
import os as _os
import tempfile as _tf

_IE_TMP = _tf.TemporaryDirectory()
_atexit.register(_IE_TMP.cleanup)
_os.environ["SIH_INTENT_EVENTS"] = _os.path.join(_IE_TMP.name, "intent-events.ndjson")

import chat_entry as ce


def _need(obj, name, hint=""):
    got = getattr(obj, name, None)
    if got is None:
        raise AssertionError("接口缺口（方案要求、当前树未实现）：%s.%s —— %s"
                             % (getattr(obj, "__name__", obj), name, hint))
    return got


class W49PortableDefaults(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_no_machine_specific_path_in_sources(self):
        src = Path(ce.__file__).parent
        bad = []
        for p in src.glob("*.py"):
            text = p.read_text(encoding="utf-8", errors="replace")
            if "/Users/moc" in text:
                bad.append(p.name)
        self.assertEqual([], bad, "源码默认不得含本机绝对路径（R22：克隆者拿到的不能是坏的）")

    def test_02_defaults_are_empty(self):
        self.assertEqual("", _need(ce, "TOWER_PYTHON_DEFAULT", "R22 塔桥解释器默认改空"))
        self.assertEqual("", _need(ce, "FILL_PYTHON_DEFAULT", "R22 填卡桥解释器默认改空"))

    def test_03_fill_bridge_absent_without_env(self):
        os.environ.pop("SIH_CHAT_FILL_PYTHON", None)
        try:
            bridge = ce.FillBridge()
        except TypeError:
            bridge = ce.FillBridge(python="")
        self.assertFalse(bridge._ensure(), "默认空 ⇒ 如实缺席（端点未配置），不硬编码路径")

    def test_04_tower_scores_absent_without_env(self):
        os.environ.pop("SIH_CHAT_TOWER_PYTHON", None)
        bridge = ce.TowerBridge()
        scores = bridge.scores([("a", "b")])
        self.assertIn(scores, (None, []), "默认空 ⇒ 桥如实缺席（不抛真网络/真模型）")

    def test_05_explicit_env_still_works(self):
        os.environ["SIH_CHAT_FILL_PYTHON"] = "/bin/true"
        try:
            bridge = ce.FillBridge()
        except TypeError:
            bridge = ce.FillBridge(python="")
        self.assertTrue(bridge._ensure(), "显式 env 仍可用（不因改默认而断能力）")
        os.environ.pop("SIH_CHAT_FILL_PYTHON", None)


if __name__ == "__main__":
    unittest.main()
