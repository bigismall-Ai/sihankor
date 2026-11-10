"""常驻绊线：docs/HANDBOOK.md 必须是 `sih handbook` 的现算投影。

文档过期（有人手改、或输入件变了没重算）→ 本条红。修法只有一条：
跑 `sih handbook` 重算，不手改文档。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))

from sihruntime import handbook  # noqa: E402


class HandbookFreshnessTest(unittest.TestCase):
    def test_docs_handbook_is_current_projection(self):
        out = REPO / handbook.DEFAULT_OUT
        self.assertTrue(out.is_file(), f"缺生成物：{handbook.DEFAULT_OUT}")
        self.assertEqual(out.read_text(encoding="utf-8"), handbook.render(REPO))


if __name__ == "__main__":
    unittest.main()
