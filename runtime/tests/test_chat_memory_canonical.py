"""生成面规范形对齐（chat-memory 生成面漂移对齐小批，2026-12-02）。

病根：core/law/chat-memory.toml 是运行时生成面——py/chat_entry.py ChatMemory._flush 全量
重渲 [params] 段（注释为代码内写死的短版、阈值走 _toml_str 写引号串）；提交版若与生成器
规范形不同，任何可写会话（remember_history／remember_rejected／forget_history）回写都会
把该件改脏（每次回写重渲成另一形＝持续漂移）。

三型（先红后绿）：
  ① 规范形：提交版装载后 _flush（只动临时副本）→ 与提交版逐字节相同。
     基线应红——提交版是更长的历史注释＋裸 float，非生成器规范形。
  ② 幂等：flush 后再装载再 flush，字节不变。
  ③ 数据面哨：flush 前后 history／rejected／tombstones 条目数不变（防规范化吞数据）。
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "py"))

import chat_entry  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

MEMORY = PATHS.get("state_chat_memory")


def _tmp_copy(td: str) -> Path:
    """仓内件拷到临时目录（测试只动副本，不碰提交版）。"""
    path = Path(td) / "chat-memory.toml"
    shutil.copyfile(MEMORY, path)
    return path


def _counts(mem) -> tuple[int, int, int]:
    return (len(mem.history), len(mem.rejected), len(mem.tombstones))


class CanonicalForm(unittest.TestCase):
    """① 提交版＝生成器规范形（基线红：提交版非规范形）。"""

    maxDiff = None                                   # 红时出全文 diff（格式漂移逐行可读）

    def test_flush_reproduces_committed_bytes(self):
        want = MEMORY.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            path = _tmp_copy(td)
            mem = chat_entry.ChatMemory(path, writable=True)
            mem._flush()
            got = path.read_text(encoding="utf-8")
            got_bytes = path.read_bytes()
        self.assertEqual(
            got, want,
            "提交版与 ChatMemory._flush 生成规范形不一致——任何可写会话都会把该件改脏")
        self.assertEqual(got_bytes, MEMORY.read_bytes(), "flush 产物与提交版非逐字节相同")


class Idempotent(unittest.TestCase):
    """② 幂等：flush 后再装载再 flush，字节不变。"""

    def test_flush_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            path = _tmp_copy(td)
            chat_entry.ChatMemory(path, writable=True)._flush()
            once = path.read_bytes()
            chat_entry.ChatMemory(path, writable=True)._flush()
            twice = path.read_bytes()
        self.assertEqual(twice, once, "二次 flush 字节变化——生成器非幂等")


class DataSurface(unittest.TestCase):
    """③ 数据面哨：flush 前后条目数不变（防规范化吞数据）。"""

    def test_flush_preserves_entry_counts(self):
        with tempfile.TemporaryDirectory() as td:
            path = _tmp_copy(td)
            mem = chat_entry.ChatMemory(path, writable=True)
            before = _counts(mem)
            mem._flush()
            after = _counts(chat_entry.ChatMemory(path, writable=True))
        self.assertEqual(after, before, "flush 前后条目数变化——规范化吞数据")


if __name__ == "__main__":
    unittest.main()
