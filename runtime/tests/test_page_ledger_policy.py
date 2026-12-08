#!/usr/bin/env python3
"""活页账政策件与公开面考题（test_page_ledger_policy）——A2 席考题面（spec §4／§13）。

八型：
  一、政策装载：仓内 default 件过载、旧 [db]/[chain]/[streams] 原样保留、旧 ledgerdb 装载器零回红；
  二、kind 闭集：恰十六件（v1 九件＋v2 波三签收六件＋W2 冻结水位线 cutover 一件）；
      未知 kind 求值即拒；
  三、字段面：public 与 sensitive 不交叠；semantic/decision ⊆ public；observation 的
      semantic 不含结果（与 decision 不交）；事件 kind 的 terminal_events/conflict_pairs 自洽；
  四、装载即验 fail-closed：缺 [page]／版本越闭集／kind 越闭集或缺件／字段交叠或越界／
      坏 merge_mode／坏 human_by／事件键缺失或越界／ref 前缀越界／drawer 缺键／导出禁词为空——全拒载；
  五、split_public：键面恰为 public ∪ sensitive，多/少即拒；一份拆两，payload 不改；
  六、scan_export：递归值＋键、大小写不敏感、秘密/绝对路径命中红；红单不回显命中原文；
  七、接口形：全文与 [page] 段两形可求值；返回 tuple；
  八、坏件：缺件／TOML 解析失败即拒。

跑法（PY312 绝对路径；从 runtime 跑）：
  env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_policy
坏料全住 tempfile；不碰 ~/.sih、不碰生产库、不碰旧账文件。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import ledgerdb  # noqa: E402
# 待开口：ledgerdb 的函数级读面（load_policy／connect／init_db／append_event／
# count_events／iter_events／verify_chain）无命令口——CLI 注册表「ledgerdb」行
# 只有 init／import／verify 三口（且账路只认本仓默认库）；待设备开口
# 「可指定账路的读写命令口」。
from page_ledger.policy import (  # noqa: E402
    KINDS, MERGE_MODES, REF_PREFIXES, PageLedgerError, decision_fields,
    kind_rule, load_policy, public_fields, semantic_fields,
)
from page_ledger.public import scan_export, split_public  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "ledger-policy.toml"
KIND_SET = set(KINDS)


def _mutate(text: str, old: str, new: str) -> str:
    """按锚点替换一处；锚点不在原文即考题自身坏（不静默）。"""
    if old not in text:
        raise AssertionError(f"政策件原文缺锚点：{old!r}")
    return text.replace(old, new, 1)


def _append_unknown_kind(text: str) -> str:
    return text + (
        "\n[page.kinds.signoff_event]\n"
        'semantic_fields = ["kind"]\n'
        'decision_fields = ["kind"]\n'
        'public_fields = ["kind"]\n'
        'sensitive_fields = []\n'
        'merge_mode = "decision"\n'
        "human_by_required = false\n"
        'ref_prefixes = ["page"]\n'
    )


def _manifest_with_terminal(text: str) -> str:
    old = (
        "[page.kinds.batch_manifest]\n"
        'semantic_fields = ["batch_id"]\n'
        'decision_fields = ["page_count", "page_ids_root"]\n'
        'public_fields = ["batch_id", "page_count", "page_ids_root"]\n'
        "sensitive_fields = []\n"
        'merge_mode = "decision"\n'
        "human_by_required = false\n"
        'ref_prefixes = ["page"]\n'
    )
    new = old + 'terminal_events = ["merged"]\n'
    if old not in text:
        raise AssertionError("政策件原文缺 batch_manifest 块锚点")
    return text.replace(old, new, 1)


class PolicyLoadTest(unittest.TestCase):
    """一、二、三、七：仓内件装载、闭集、字段面、接口形。"""

    @classmethod
    def setUpClass(cls):
        cls.doc = load_policy()
        cls.page = cls.doc["page"]

    def test_repo_policy_loads_and_keeps_old_sections(self):
        self.assertEqual(self.page["version"], "page-v1")
        self.assertEqual(set(self.page["kinds"]), KIND_SET)
        # 旧装载器读同一份政策件必须零回红，且旧三段与 page 段并存、内容一致。
        old = ledgerdb.load_policy()
        for section in ("db", "chain", "streams"):
            self.assertEqual(self.doc[section], old[section], f"旧段 {section} 被 [page] 追加波及")
        self.assertEqual(old["page"], self.page)

    def test_kind_closed_set_is_sixteen(self):
        # v1 九件＋v2 波三 E 席签收六件（spec-page-ledger-v2.md §8）＋W2 冻结水位线一件。
        self.assertEqual(len(KINDS), 16)
        self.assertEqual(self.page["kinds"].keys(), set(KINDS))
        for kind in ("signoff_human", "signoff_auto", "signoff_evidence",
                     "signoff_delegated", "signoff_process", "signoff_retract",
                     "cutover"):
            self.assertIn(kind, self.page["kinds"])

    def test_cutover_kind_declared(self):
        # W2 冻结水位线页：控制页、人签、三流水位入 decision／public、refs 走 archive/page。
        rule = kind_rule(self.doc, "cutover")
        self.assertEqual(self.page["cutover_kind"], "cutover")
        self.assertEqual(rule["merge_mode"], "control")
        self.assertIs(rule["human_by_required"], True)
        self.assertEqual(set(rule["semantic_fields"]), {"archive_root"})
        for field in ("archive_root", "archive_page_count", "frozen_at", "watermarks"):
            self.assertIn(field, rule["public_fields"])
            self.assertIn(field, rule["decision_fields"])
        self.assertLessEqual(set(rule["ref_prefixes"]), {"archive", "page"})

    def test_unknown_kind_rejected(self):
        for bogus in ("signoff_event", "", None, 123):
            with self.subTest(kind=bogus):
                with self.assertRaises(PageLedgerError):
                    kind_rule(self.doc, bogus)

    def test_field_apis_return_tuples_and_match_policy(self):
        for kind in KINDS:
            rule = kind_rule(self.doc, kind)
            with self.subTest(kind=kind):
                pub = public_fields(self.doc, kind)
                sem = semantic_fields(self.doc, kind)
                dec = decision_fields(self.doc, kind)
                self.assertIsInstance(pub, tuple)
                self.assertIsInstance(sem, tuple)
                self.assertIsInstance(dec, tuple)
                self.assertEqual(list(pub), rule["public_fields"])
                self.assertEqual(list(sem), rule["semantic_fields"])
                self.assertEqual(list(dec), rule["decision_fields"])

    def test_field_faces_are_sound(self):
        for kind in KINDS:
            rule = kind_rule(self.doc, kind)
            with self.subTest(kind=kind):
                pub = set(rule["public_fields"])
                sens = set(rule["sensitive_fields"])
                sem = set(rule["semantic_fields"])
                dec = set(rule["decision_fields"])
                self.assertEqual(pub & sens, set(), "public 与 sensitive 交叠")
                self.assertEqual(sem - pub, set(), "semantic 字段越出 public")
                self.assertEqual(dec - pub, set(), "decision 字段越出 public")
                self.assertIn(rule["merge_mode"], MERGE_MODES)
                self.assertIsInstance(rule["human_by_required"], bool)
                self.assertLessEqual(set(rule["ref_prefixes"]), set(REF_PREFIXES))

    def test_gate_observation_semantic_has_no_result(self):
        rule = kind_rule(self.doc, "gate_run")
        self.assertEqual(rule["merge_mode"], "observation")
        self.assertEqual(set(rule["semantic_fields"]), {"commit", "gates_sha"})
        self.assertEqual(set(rule["decision_fields"]), {"dirty", "gates"})
        self.assertEqual(set(rule["semantic_fields"]) & set(rule["decision_fields"]), set())
        self.assertNotIn("dirty", rule["semantic_fields"])
        self.assertNotIn("gates", rule["semantic_fields"])

    def test_lease_taskbook_event_declarations(self):
        for kind in ("lease_event", "taskbook_run"):
            rule = kind_rule(self.doc, kind)
            with self.subTest(kind=kind):
                terminal = set(rule["terminal_events"])
                self.assertGreaterEqual(len(terminal), 2)
                self.assertNotIn("sealed", terminal)
                pairs = [tuple(sorted(pair)) for pair in rule["conflict_pairs"]]
                self.assertEqual(len(pairs), len(set(pairs)), "冲突对有重复")
                for pair in rule["conflict_pairs"]:
                    self.assertEqual(len(pair), 2)
                    self.assertNotEqual(pair[0], pair[1])
                    self.assertEqual(set(pair) - terminal, set(), "冲突对越 terminal 闭集")
                self.assertEqual(rule["merge_mode"], "decision")
                self.assertFalse(rule["human_by_required"])

    def test_merge_modes_and_human_by(self):
        expected = {
            "work_dispatch": ("work", False), "work_result": ("work", False),
            "batch_manifest": ("decision", False), "checkpoint": ("decision", False),
            "conflict_resolved": ("adjudication", True), "genesis": ("control", True),
            "cutover": ("control", True),
        }
        for kind, (mode, human) in expected.items():
            rule = kind_rule(self.doc, kind)
            with self.subTest(kind=kind):
                self.assertEqual(rule["merge_mode"], mode)
                self.assertIs(rule["human_by_required"], human)

    def test_by_human_agent_names(self):
        self.assertIn("moc", self.page["by_names"])
        self.assertEqual(self.page["human_names"], ["moc"])
        self.assertLessEqual(set(self.page["human_names"]), set(self.page["by_names"]))
        self.assertTrue(self.page["agent_names"])

    def test_export_patterns_declared(self):
        patterns = self.page["export"]["forbidden_patterns"]
        for expected in ("-----BEGIN", "sk-", "ghp_", "xoxb", "/Users/", "/home/",
                         "C:\\", ".sih", "password", "secret"):
            self.assertIn(expected, patterns)

    def test_section_form_also_accepted(self):
        # 全文形与 [page] 段形都按同一闭集口径求值（F/writer 传哪形都不歧义）。
        for policy in (self.doc, self.page):
            with self.subTest(shape=type(policy).__name__):
                self.assertEqual(
                    public_fields(policy, "gate_run"),
                    ("commit", "dirty", "gates", "gates_sha"))

    def test_checkpoint_every_batches_declared(self):
        # [page].checkpoint_every_batches（A2 补键）：policy 装载即验其为 ≥1 整数；
        # writer.close_batch 每 N 份清单自动检查点现读本键。
        value = self.page.get("checkpoint_every_batches")
        self.assertIsInstance(value, int)
        self.assertNotIsInstance(value, bool)
        self.assertGreaterEqual(value, 1)
        # 用户 2026-12-04 批准判据修订：100 → 1（已收口必被覆盖，与门「台账」口径同步）。
        self.assertEqual(value, 1, "checkpoint_every_batches 须为 1（每批收口即贴封条）")


class PolicyFailClosedTest(unittest.TestCase):
    """四、八：政策件装载负例——缺段／越闭集／交叠／坏形一律拒载。"""

    @classmethod
    def setUpClass(cls):
        cls.policy_text = POLICY_PATH.read_text(encoding="utf-8")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="page-policy-"))
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for child in sorted(self.tmp.iterdir(), reverse=True):
            child.unlink()
        self.tmp.rmdir()

    def _load_text(self, text: str) -> Path:
        path = self.tmp / "ledger-policy.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_variants_rejected(self):
        cases = [
            ("缺 [page] 段", lambda t: t.split("\n[page]\n", 1)[0]),
            ("版本越闭集", lambda t: _mutate(t, 'version = "page-v1"', 'version = "page-v0"')),
            ("指向未声明 kind",
             lambda t: _mutate(t, 'genesis_kind = "genesis"', 'genesis_kind = "genesis_off"')),
            ("kind 越闭集", _append_unknown_kind),
            ("kind 缺件",
             lambda t: _mutate(t, "[page.kinds.checkpoint]", "[page.kinds.checkpoint_off]")),
            ("page 多键", lambda t: _mutate(
                t, 'agent_names = ["ZCode","mcode","opencode","Qwen","d"]',
                'agent_names = ["ZCode","mcode","opencode","Qwen","d"]\nextra_key = "x"')),
            ("human_names 不在 by_names",
             lambda t: _mutate(t, 'human_names = ["moc"]', 'human_names = ["outsider"]')),
            ("public/sensitive 交叠", lambda t: _mutate(
                t, 'sensitive_fields = []',
                'sensitive_fields = ["commit"]')),
            ("semantic 不在 public", lambda t: _mutate(
                t,
                ("[page.kinds.work_dispatch]\n"
                 "# 工作号精确判同：semantic 只含 work_key（goal/action 原文留在入口工单/派单书，key 是公开派生物）。\n"
                 'semantic_fields = ["work_key"]'),
                ("[page.kinds.work_dispatch]\n"
                 'semantic_fields = ["work_key", "goal"]'))),
            ("decision 不在 public",
             lambda t: _mutate(t, 'decision_fields = ["dirty", "gates"]',
                               'decision_fields = ["dirty", "gates", "note"]')),
            ("observation semantic 掺结果", lambda t: _mutate(
                t, 'semantic_fields = ["commit", "gates_sha"]',
                'semantic_fields = ["commit", "gates_sha", "dirty"]')),
            ("merge_mode 越闭集",
             lambda t: _mutate(t, 'merge_mode = "observation"', 'merge_mode = "semantic"')),
            ("字段重复", lambda t: _mutate(
                t, 'public_fields = ["lease_id", "event", "branch", "base_commit", "holder", "run_id"]',
                'public_fields = ["lease_id", "event", "branch", "base_commit", "holder", "run_id", "holder"]')),
            ("human_by 非布尔",
             lambda t: _mutate(t, "human_by_required = true", 'human_by_required = "yes"')),
            ("事件 kind 缺 terminal_events", lambda t: _mutate(
                t, 'terminal_events = ["cancelled", "expired", "returned"]\n', "")),
            ("冲突对越 terminal 闭集", lambda t: _mutate(
                t,
                ('conflict_pairs = [["returned", "cancelled"], '
                 '["returned", "expired"], ["cancelled", "expired"]]'),
                'conflict_pairs = [["returned", "cancelled"], ["sealed", "returned"]]')),
            ("ref 前缀越闭集",
             lambda t: _mutate(t, 'ref_prefixes = ["archive", "page"]',
                               'ref_prefixes = ["archive", "page", "mystery"]')),
            ("非事件 kind 带事件键", _manifest_with_terminal),
            ("drawer 缺键",
             lambda t: _mutate(t, 'key_file_env = "SIH_DRAWER_KEY_FILE"\n', "")),
            ("导出禁词为空", lambda t: _mutate(
                t,
                ('forbidden_patterns = ["-----BEGIN", "sk-", "ghp_", "xoxb", "/Users/", '
                 '"/home/", "C:\\\\", ".sih", "password", "secret"]'),
                "forbidden_patterns = []")),
        ]
        for label, mutate in cases:
            with self.subTest(label=label):
                path = self._load_text(mutate(self.policy_text))
                with self.assertRaises(PageLedgerError) as ctx:
                    load_policy(path)
                self.assertTrue(str(ctx.exception).startswith("政策件装载红（fail-closed）"),
                                f"错误串口径不合：{ctx.exception}")

    def test_missing_file_rejected(self):
        with self.assertRaises(PageLedgerError):
            load_policy(self.tmp / "no-such.toml")

    def test_bad_toml_rejected(self):
        path = self._load_text("[page\nversion = 1")
        with self.assertRaises(PageLedgerError) as ctx:
            load_policy(path)
        self.assertIn("TOML 解析失败", str(ctx.exception))

    def test_empty_page_section_rejected(self):
        path = self._load_text('[page]\nversion = "page-v1"\n')
        with self.assertRaises(PageLedgerError):
            load_policy(path)


class SplitPublicTest(unittest.TestCase):
    """五：split_public 键面闭集与拆分。"""

    @classmethod
    def setUpClass(cls):
        cls.doc = load_policy()

    def _payload(self, kind: str) -> dict:
        rule = kind_rule(self.doc, kind)
        keys = list(rule["public_fields"]) + list(rule["sensitive_fields"])
        return {key: f"<{key}>" for key in keys}

    def test_all_kinds_split_successfully(self):
        for kind in KINDS:
            rule = kind_rule(self.doc, kind)
            payload = self._payload(kind)
            with self.subTest(kind=kind):
                public, sensitive = split_public(self.doc, kind, payload)
                self.assertEqual(set(public), set(rule["public_fields"]))
                self.assertEqual(set(sensitive), set(rule["sensitive_fields"]))
                self.assertEqual(public, {k: payload[k] for k in rule["public_fields"]})
                self.assertEqual(sensitive, {k: payload[k] for k in rule["sensitive_fields"]})
                self.assertEqual(list(public), list(rule["public_fields"]), "投影顺序须随政策件")

    def test_work_dispatch_split_public_only(self):
        # v2 脱敏（用户 2026-12-03「只脱敏，不锁」）：work_dispatch 键面恰公开五键，
        # goal/action 原文留在入口工单/派单书——payload 里根本没有它们的位。
        payload = self._payload("work_dispatch")
        public, sensitive = split_public(self.doc, "work_dispatch", payload)
        self.assertIn("work_key", public)
        self.assertIn("intent_id", public)
        self.assertEqual(set(sensitive), set(), "v2 脱敏后敏感面恒空")
        self.assertNotIn("goal", public)
        self.assertNotIn("action", public)

    def test_a2_sensitive_faces_all_empty(self):
        # A2 落地面（spec v2 §2）：五 kind sensitive_fields 全置空——原文留原系统，
        # 页只写公开字段＋refs；v2 live 页不再产生 commitment/content_ref。
        for kind in ("lease_event", "taskbook_run", "work_dispatch",
                     "work_result", "conflict_resolved"):
            with self.subTest(kind=kind):
                self.assertEqual(kind_rule(self.doc, kind)["sensitive_fields"], [])

    def test_kind_without_sensitive_fields(self):
        payload = self._payload("gate_run")
        public, sensitive = split_public(self.doc, "gate_run", payload)
        self.assertEqual(set(public), {"commit", "dirty", "gates", "gates_sha"})
        self.assertEqual(sensitive, {})

    def test_missing_key_rejected(self):
        payload = self._payload("gate_run")
        payload.pop("gates_sha")
        with self.assertRaises(PageLedgerError) as ctx:
            split_public(self.doc, "gate_run", payload)
        self.assertIn("缺", str(ctx.exception))
        self.assertIn("gates_sha", str(ctx.exception))

    def test_extra_key_rejected(self):
        payload = self._payload("gate_run")
        payload["note"] = "x"
        with self.assertRaises(PageLedgerError) as ctx:
            split_public(self.doc, "gate_run", payload)
        self.assertIn("多", str(ctx.exception))
        self.assertIn("note", str(ctx.exception))

    def test_non_mapping_rejected(self):
        with self.assertRaises(PageLedgerError):
            split_public(self.doc, "gate_run", [("commit", "abc")])

    def test_payload_not_mutated(self):
        payload = self._payload("lease_event")
        snapshot = dict(payload)
        split_public(self.doc, "lease_event", payload)
        self.assertEqual(payload, snapshot)

    def test_overlapping_fixture_rejected_per_call(self):
        # 即使绕过 load_policy 直接给坏 fixture，split_public 仍 fail-closed。
        fixture = {"page": {"version": "page-v1", "kinds": {
            "odd": {"public_fields": ["a"], "sensitive_fields": ["a"]}}}}
        with self.assertRaises(PageLedgerError):
            split_public(fixture, "odd", {"a": 1})


class ScanExportTest(unittest.TestCase):
    """六：递归扫描、大小写不敏感、秘密/绝对路径命中。"""

    @classmethod
    def setUpClass(cls):
        cls.doc = load_policy()
        cls.page = cls.doc["page"]

    def _problems(self, obj) -> list[str]:
        return scan_export(self.doc, obj)

    def test_clean_page_public_passes(self):
        clean = {"commit": "abc123", "dirty": False,
                 "gates": {"自检": "ok"}, "gates_sha": "deadbeef",
                 "n": 1, "none": None, "ok": True}
        self.assertEqual(self._problems(clean), [])

    def test_secret_value_case_insensitive_and_not_echoed(self):
        problems = self._problems({"note": "GHP_TopSecretValue"})
        self.assertTrue(problems)
        self.assertTrue(any("ghp_" in p for p in problems), "大写 GHP_ 须按小写禁词命中")
        self.assertTrue(any("secret" in p for p in problems), "大小写不敏感的子串命中")
        # 红单只报禁词与路径，绝不回显命中原文。
        self.assertTrue(all("TopSecretValue" not in p for p in problems))
        self.assertTrue(all("$" in p for p in problems))

    def test_absolute_path_in_nested_list(self):
        obj = {"refs": ["page:pg-1", "spec:/Users/moc/private"]}
        problems = self._problems(obj)
        self.assertEqual(len(problems), 1)
        self.assertIn("/Users/", problems[0])
        self.assertIn("$.refs[1]", problems[0])

    def test_windows_path_and_drawer_root(self):
        problems = self._problems({"a": "C:\\Users\\moc\\x", "b": "~/.sih/sihankor/drawer"})
        self.assertEqual(len(problems), 2)
        joined = " ".join(problems)
        self.assertIn("C:\\", joined)
        self.assertIn(".sih", joined)

    def test_dict_key_hit(self):
        problems = self._problems({"password": "x"})
        self.assertEqual(len(problems), 1)
        self.assertIn("password", problems[0])
        self.assertIn("$.password", problems[0])

    def test_nested_dicts_lists_and_tuples(self):
        obj = {"a": [{"b": [("ok", "sk-live-value")]}]}
        problems = self._problems(obj)
        self.assertEqual(len(problems), 1)
        self.assertIn("sk-", problems[0])
        self.assertIn("$.a[0].b[0][1]", problems[0])

    def test_cycle_does_not_hang(self):
        obj = {"a": "ok"}
        obj["self"] = obj
        self.assertEqual(self._problems(obj), [])

    def test_section_form_accepted(self):
        self.assertEqual(scan_export(self.page, {"commit": "abc"}), [])

    def test_missing_export_section_rejected(self):
        with self.assertRaises(PageLedgerError):
            scan_export({"page": {}}, {"commit": "abc"})
        with self.assertRaises(PageLedgerError):
            scan_export({"page": {"export": "not-a-table"}}, {"commit": "abc"})

    def test_empty_patterns_rejected(self):
        with self.assertRaises(PageLedgerError):
            scan_export({"page": {"export": {"forbidden_patterns": []}}}, {"commit": "abc"})


if __name__ == "__main__":
    unittest.main()
