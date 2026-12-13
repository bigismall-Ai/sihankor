"""誊写员（transcriber）自测：真跑切句、切词、lint、编号、草稿渲染与事件链。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。词册名、断言与事件全在内存给，不读生产册、不写账。
"""
from __future__ import annotations

import pathlib
import sys
import tomllib
import unittest

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import transcriber

_TERMS = ["消息", "闸", "关卡"]


def _event(**over):
    body = {"kind": "logged", "claim": "M-001", "from": "pending", "to": "derived",
            "fact": "F-1", "by": "夹具签名人"}
    body.update(over)
    body["prev"] = transcriber.GENESIS
    body["hash"] = transcriber._event_hash(body, transcriber.GENESIS)
    return body


class TextFaceTest(unittest.TestCase):
    def test_split_on_cjk_punctuation_and_newline(self):
        self.assertEqual(transcriber.split_sentences("甲。乙！丙？丁；戊\n己"), ["甲", "乙", "丙", "丁", "戊", "己"])

    def test_split_drops_blank_chunks(self):
        self.assertEqual(transcriber.split_sentences(" 。\n  "), [])

    def test_cut_terms_keeps_hits_in_first_appearance_order(self):
        hits, unresolved = transcriber.cut_terms("闸要拦消息", _TERMS)
        self.assertEqual(hits, ["闸", "消息"])
        self.assertEqual(unresolved, ["要拦"])

    def test_cut_terms_long_word_wins(self):
        hits, unresolved = transcriber.cut_terms("关卡甲", ["关卡", "关"])
        self.assertEqual(hits, ["关卡"])
        self.assertEqual(unresolved, ["甲"])

    def test_cut_terms_without_hits_leaves_everything_unresolved(self):
        hits, unresolved = transcriber.cut_terms("全部不在册", _TERMS)
        self.assertEqual(hits, [])
        self.assertEqual(unresolved, ["全部不在册"])


class LintAndIdTest(unittest.TestCase):
    def test_single_sentence_is_clean(self):
        self.assertEqual(transcriber.lint_sentence("闸要拦消息"), [])

    def test_composite_sentence_is_rejected(self):
        problems = transcriber.lint_sentence("一句。另一句")
        self.assertTrue(any("不是一句" in p for p in problems), problems)

    def test_empty_sentence_is_rejected(self):
        problems = transcriber.lint_sentence("   ")
        self.assertTrue(any("空句" in p for p in problems), problems)

    def test_next_id_is_max_plus_one(self):
        self.assertEqual(transcriber.next_claim_id([{"id": "M-007"}, {"id": "M-012"}, {"id": "X-1"}]), "M-013")

    def test_next_id_on_empty_book_is_first(self):
        self.assertEqual(transcriber.next_claim_id([]), "M-001")


class DraftRenderTest(unittest.TestCase):
    def test_render_is_valid_toml_and_keeps_pending(self):
        rows = [{"id": "M-001+0", "text": "闸要拦消息", "terms": ["闸"], "unresolved": ["要拦"],
                 "resolved": False, "disposition": "pending", "lint": []}]
        doc = tomllib.loads(transcriber.render_draft(rows, "口述源甲"))
        self.assertEqual(doc["draft"][0]["id"], "M-001+0")
        self.assertEqual(doc["draft"][0]["disposition"], "pending")
        self.assertFalse(doc["draft"][0]["resolved"])
        self.assertIn("待补：要拦", doc["draft"][0]["note"])


class EventChainTest(unittest.TestCase):
    def test_single_event_is_clean(self):
        self.assertEqual(transcriber.verify_events([_event()]), [])

    def test_tampered_event_body_breaks_hash(self):
        event = _event()
        event["by"] = "冒名者"
        problems = transcriber.verify_events([event])
        self.assertTrue(any("重算不符" in p for p in problems), problems)

    def test_unsigned_event_is_red(self):
        problems = transcriber.verify_events([_event(by=" ")])
        self.assertTrue(any("无签名人" in p for p in problems), problems)

    def test_unknown_kind_is_red(self):
        problems = transcriber.verify_events([_event(kind="promoted")])
        self.assertTrue(any("不在闭集" in p for p in problems), problems)

    def test_reconcile_matches_current_state(self):
        claims = [{"id": "M-001", "disposition": "derived", "derived_to": ["F-1"]}]
        self.assertEqual(transcriber.reconcile_events([_event()], claims, {"F-1"}), [])

    def test_reconcile_flags_change_without_event(self):
        claims = [{"id": "M-001", "disposition": "rejected", "derived_to": []}]
        problems = transcriber.reconcile_events([_event()], claims, {"F-1"})
        self.assertTrue(any("被改而无事件" in p for p in problems), problems)

    def test_reconcile_flags_wrong_start_state(self):
        claims = [{"id": "M-001", "disposition": "derived", "derived_to": ["F-1"]}]
        problems = transcriber.reconcile_events([_event(**{"from": "rejected"})], claims, {"F-1"})
        self.assertTrue(any("起点对不上" in p for p in problems), problems)

    def test_reconcile_flags_target_outside_register(self):
        claims = [{"id": "M-001", "disposition": "derived", "derived_to": ["GONE-9"]}]
        problems = transcriber.reconcile_events([_event(fact="GONE-9")], claims, {"F-1"})
        self.assertTrue(any("落点不在册" in p for p in problems), problems)

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()
