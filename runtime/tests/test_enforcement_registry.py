"""执法登记批考题（law/enforcement-registry，VERDICT-r2 落地）——十问先红后绿。

一 不变量：每条模型书公式恰一行登记（删任一行→第 24 道门红点名）；
二 status 谎报（enforced 但执法点不在场／指到借用面）→红；
三 runned_by 指空（不在 GATES 门名闭集）→红；
四 裸 broken（缺 note／缺 deadline）→红；
五 pure_law 无 upgrade_when→红（structural-acknowledged 是合法值不红）；
六 AGT-14 第 8 检 spent_tokens_sums_ledger：合成账本正例绿＋自报篡改负例被钉；
七 门禁台账：无台账／最新行 commit≠HEAD／dirty=true →覆盖门红三态（干净行不红）；
八 错误码借用甄别：Reject("AGT-05") 字面量判「引用非执法」；把借用面当执法点登记→红；
九 双面：staged 坏 schema 拒＋单行 revert 指引；HEAD 面改 status/enforcers/tests 无 ruling→红；
十 扫描器：candidates.tsv 手改→自证红；种子集漏一→观察项报告不红。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests`
坏料全住 tempfile／内存（照 claim_checks 先例：跑考题不改盘上法册）。
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent
sys.path.insert(0, str(ROOT / "py"))
sys.path.insert(0, str(ROOT))

import enforcement_registry as er  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
# 待开口：enforcement-registry 的函数级读面无命令口——CLI 注册表
# 「enforcement-registry」行只有 scan／stats／verify／--staged 四口，
# 且都只认本仓；待设备开口「可传仓根与账路的命令口」。
# 待开口：enforcement-registry 的函数级读面（verify_problems／staged_check／
# authority_problems／candidates_freshness_problems／ledger_freshness_problems／
# is_borrow_line／load_ledger／load_formulas／sum_events_like_gateway／
# gate_names_excluding_self）无命令口——CLI 注册表「enforcement-registry」行只有
# scan／stats／verify／--staged 四口，且都只认本仓（不能传仓根/账路/模型目录），
# 故本文件的夹具级断言只能直 import；待设备开口「可传仓根与账路的命令口」。


def _real_registry_doc() -> dict:
    return tomllib.loads((PATHS.get("core_law") / "enforcement-registry.toml")
                         .read_text(encoding="utf-8"))


def _toml_val(x) -> str:
    """TOML 值序列化（json 字符串转义兼容 basic string；inline table 用 = 不用 :）。"""
    if isinstance(x, str):
        return json.dumps(x, ensure_ascii=False)
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, list):
        return "[" + ", ".join(_toml_val(i) for i in x) + "]"
    if isinstance(x, dict):
        return "{ " + ", ".join(f"{k} = {_toml_val(i)}" for k, i in x.items()) + " }"
    return str(x)


def _write_registry(doc: dict, td: Path) -> Path:
    """把 doc 手写回 TOML（只写测试需要的字段序；够 verify 读就行）。"""
    out: list[str] = []
    out.append("[registry]")
    for k, v in doc.get("registry", {}).items():
        out.append(f"{k} = {_toml_val(v)}")
    for sec in ("schema", "discriminator", "gate"):
        body = doc.get(sec)
        if isinstance(body, dict) and body:
            out.append("")
            out.append(f"[{sec}]")
            for k, v in body.items():
                out.append(f"{k} = {_toml_val(v)}")
    for row in doc.get("entry", []):
        out.append("")
        out.append("[[entry]]")
        for k, v in row.items():
            out.append(f"{k} = {_toml_val(v)}")
    path = td / "enforcement-registry.toml"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def _real_model_dir() -> Path:
    return PATHS.get("core_mathematical_model")


class InvariantOneRowPerFormula(unittest.TestCase):
    """一 不变量：每条模型书公式恰一行登记；删行→verify 红点名。"""

    def test_real_registry_covers_all_formulas_exactly(self):
        doc = _real_registry_doc()
        formulas = er.load_formulas(_real_model_dir())
        rows = doc.get("entry", [])
        ids = [r["fact_id"] for r in rows]
        self.assertEqual(sorted(ids), sorted(formulas),
                         "登记面与模型书公式集必须恰好互为同集（一行不少一行不多）")
        self.assertEqual(len(ids), len(set(ids)), "fact_id 不得重复")

    def test_dropped_row_is_named_red(self):
        doc = _real_registry_doc()
        victim = doc["entry"][7]["fact_id"]
        bad = copy.deepcopy(doc)
        bad["entry"] = [r for r in bad["entry"] if r["fact_id"] != victim]
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            path = _write_registry(bad, td)
            problems = er.verify_problems(
                registry_path=path, model_dir=_real_model_dir(),
                ledger_path=td / "no-ledger.ndjson",
                head="0" * 40, borrow_ids=frozenset())
        self.assertTrue(any(victim in p for p in problems),
                         f"删行 {victim} 必须被点名，实得：{problems[:3]}")


class StatusLies(unittest.TestCase):
    """二 status 谎报：enforced 三查①执法点不在场→红；借用面冒充执法点→红（与八合流）。"""

    def test_enforced_with_missing_enforcer_symbol_is_red(self):
        doc = _real_registry_doc()
        bad = copy.deepcopy(doc)
        target = next(r for r in bad["entry"] if r["status"] == "enforced")
        target["enforcers"] = ["py/no_such_file.py:no_such_symbol"]
        with tempfile.TemporaryDirectory() as tds:
            path = _write_registry(bad, Path(tds))
            problems = er.verify_problems(
                registry_path=path, model_dir=_real_model_dir(),
                ledger_path=Path(tds) / "no-ledger.ndjson",
                head="0" * 40, borrow_ids=frozenset())
        self.assertTrue(any(target["fact_id"] in p and "执法点" in p for p in problems),
                         f"执法点不在场必须红点名，实得：{problems[:3]}")


class RunnedByDangles(unittest.TestCase):
    """三 runned_by 指空（不在 GATES 门名闭集）→红。"""

    def test_runned_by_unknown_gate_is_red(self):
        doc = _real_registry_doc()
        bad = copy.deepcopy(doc)
        target = next(r for r in bad["entry"] if r["status"] == "enforced")
        target["tests"][0]["runned_by"] = "不存在的门"
        with tempfile.TemporaryDirectory() as tds:
            path = _write_registry(bad, Path(tds))
            problems = er.verify_problems(
                registry_path=path, model_dir=_real_model_dir(),
                ledger_path=Path(tds) / "no-ledger.ndjson",
                head="0" * 40, borrow_ids=frozenset())
        self.assertTrue(any("runned_by" in p and target["fact_id"] in p for p in problems),
                         f"runned_by 指空必须红，实得：{problems[:3]}")


class BareBroken(unittest.TestCase):
    """四 裸 broken（缺 note／缺 deadline）→红；带齐不红。"""

    def _problems(self, mutate) -> list[str]:
        doc = copy.deepcopy(_real_registry_doc())
        mutate(doc)
        with tempfile.TemporaryDirectory() as tds:
            path = _write_registry(doc, Path(tds))
            return er.verify_problems(
                registry_path=path, model_dir=_real_model_dir(),
                ledger_path=Path(tds) / "no-ledger.ndjson",
                head="0" * 40, borrow_ids=frozenset())

    def test_broken_without_deadline_is_red(self):
        def mut(doc):
            row = doc["entry"][0]
            row.update(status="broken", note="x", deadline="")
        problems = self._problems(mut)
        self.assertTrue(any("deadline" in p for p in problems),
                         f"裸 broken（缺 deadline）必须红，实得：{problems[:3]}")

    def test_broken_without_note_is_red(self):
        def mut(doc):
            row = doc["entry"][0]
            row.update(status="broken", note="", deadline="补钉批")
        problems = self._problems(mut)
        self.assertTrue(any("note" in p for p in problems),
                         f"裸 broken（缺 note）必须红，实得：{problems[:3]}")

    def test_broken_with_note_and_deadline_not_red_for_schema(self):
        def mut(doc):
            row = doc["entry"][0]
            row.update(status="broken", note="有账有期", deadline="补钉批")
        problems = [p for p in self._problems(mut) if ("note" in p or "deadline" in p)]
        self.assertEqual(problems, [], f"带齐的 broken 不该吃 note/deadline 红：{problems}")


class PureLawClock(unittest.TestCase):
    """五 pure_law 无 upgrade_when→红；structural-acknowledged 合法不红。"""

    def _problems(self, mutate) -> list[str]:
        doc = copy.deepcopy(_real_registry_doc())
        mutate(doc)
        with tempfile.TemporaryDirectory() as tds:
            path = _write_registry(doc, Path(tds))
            return er.verify_problems(
                registry_path=path, model_dir=_real_model_dir(),
                ledger_path=Path(tds) / "no-ledger.ndjson",
                head="0" * 40, borrow_ids=frozenset())

    def test_pure_law_without_upgrade_when_is_red(self):
        def mut(doc):
            doc["entry"][0].update(status="pure_law", upgrade_when="")
        problems = self._problems(mut)
        self.assertTrue(any("upgrade_when" in p for p in problems),
                         f"pure_law 无 upgrade_when 必须红，实得：{problems[:3]}")

    def test_structural_acknowledged_is_legal_value(self):
        def mut(doc):
            doc["entry"][0].update(status="pure_law",
                                   upgrade_when="structural-acknowledged")
        problems = [p for p in self._problems(mut) if "upgrade_when" in p]
        self.assertEqual(problems, [], f"structural-acknowledged 不该红：{problems}")

    def test_unknown_predicate_value_is_red(self):
        def mut(doc):
            doc["entry"][0].update(status="pure_law", upgrade_when="明天再说")
        problems = self._problems(mut)
        self.assertTrue(any("upgrade_when" in p for p in problems))


class ClaimCheck8(unittest.TestCase):
    """六 AGT-14 第 8 检：合成账本正例绿＋自报篡改负例被钉。

    指针：「第 8 检在 claim_checks 登记＋检真跑是绿」两条断言**已移入
    claim_checks 自己的自测面**（runtime/tests/test_product_lab_boundary.py，
    owner＝py/claim_checks.py）——「检在不在册＋检真跑是绿」是声明检查登记处
    自己的契约，由登记处自证；本件不再 import claim_checks（那是一对 cross 对：
    被 import 的那台只作参照系、断言的被测对象是登记处自己的契约——
    见设计件 device-openings-design.md §3.3 栏三第二对）。
    """

    def test_summer_detector_catches_self_report_counterfeiter(self):
        """自报篡改负例：把自报总数当账的「假实现」必须被检测器抓出来。"""
        events = [
            {"type": "model.requested", "payload": {"actor": "a", "input_tokens": 30}},
            {"type": "model.responded", "payload": {"actor": "a", "tokens": 12}},
            {"type": "spend.total", "payload": {"actor": "a", "tokens": 99999}},
        ]
        good = er.sum_events_like_gateway(events)          # 实付相加＝12（估算 30 出判死面），自报 99999 不入账
        self.assertEqual(good, 12, f"实付相加口径：12，实得 {good}")
        counterfeit = sum(int(e["payload"].get("tokens", e["payload"].get("input_tokens", 0)))
                          for e in events)                 # 自报面被当账＝99999+
        self.assertNotEqual(good, counterfeit,
                            "实付相加结果与自报面必须可分辨（否则第 8 检是假门）")


class GateLedgerFreshness(unittest.TestCase):
    """七 台账：无台账／commit≠HEAD／dirty→红三态；干净最新行不红。"""

    HEAD = "a" * 40
    GATE_OK = {name: "ok" for name in er.gate_names_excluding_self()}

    def _ledger(self, td: Path, row: dict) -> Path:
        path = td / "gate-ledger.ndjson"
        path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    def _fresh_problems(self, ledger: Path | None) -> list[str]:
        return er.ledger_freshness_problems(
            ledger_path=ledger, head=self.HEAD, needed_gates=set(self.GATE_OK))

    def test_missing_ledger_is_red(self):
        problems = self._fresh_problems(None)
        self.assertTrue(problems and "台账" in problems[0])

    def test_stale_commit_is_red(self):
        with tempfile.TemporaryDirectory() as tds:
            path = self._ledger(Path(tds), {
                "ts": "2026-11-15T00:00:00Z", "commit": "b" * 40, "dirty": False,
                "gates": self.GATE_OK, "gates_sha": "x"})
            problems = self._fresh_problems(path)
        self.assertTrue(any("commit" in p for p in problems),
                         f"commit≠HEAD 必须红，实得：{problems}")

    def test_dirty_is_red(self):
        with tempfile.TemporaryDirectory() as tds:
            path = self._ledger(Path(tds), {
                "ts": "2026-11-15T00:00:00Z", "commit": self.HEAD, "dirty": True,
                "gates": self.GATE_OK, "gates_sha": "x"})
            problems = self._fresh_problems(path)
        self.assertTrue(any("dirty" in p for p in problems),
                         f"dirty=true 必须红，实得：{problems}")

    def test_clean_fresh_row_not_red(self):
        with tempfile.TemporaryDirectory() as tds:
            path = self._ledger(Path(tds), {
                "ts": "2026-11-15T00:00:00Z", "commit": self.HEAD, "dirty": False,
                "gates": self.GATE_OK, "gates_sha": "x"})
            self.assertEqual(self._fresh_problems(path), [],
                             "干净且在 HEAD 的最新行不该红")

    def test_needed_gate_reject_in_fresh_row_is_red(self):
        gates = dict(self.GATE_OK)
        gates[next(iter(gates))] = "reject"
        with tempfile.TemporaryDirectory() as tds:
            path = self._ledger(Path(tds), {
                "ts": "2026-11-15T00:00:00Z", "commit": self.HEAD, "dirty": False,
                "gates": gates, "gates_sha": "x"})
            problems = er.ledger_freshness_problems(
                ledger_path=path, head=self.HEAD, needed_gates=set(self.GATE_OK))
        self.assertTrue(any("红" in p or "reject" in p for p in problems),
                         f"钉所指的门在最新行 reject 必须红，实得：{problems}")

    def test_ledger_dedups_identical_lines_and_keeps_conflicts(self):
        """台账冲突（并行分支）＝末行追加、读方并集去重（考题钉）。"""
        with tempfile.TemporaryDirectory() as tds:
            path = Path(tds) / "l.ndjson"
            row = {"ts": "t", "commit": self.HEAD, "dirty": False,
                   "gates": self.GATE_OK, "gates_sha": "x"}
            line = json.dumps(row, ensure_ascii=False)
            path.write_text(line + "\n" + line + "\n", encoding="utf-8")
            rows = er.load_ledger(path)
            self.assertEqual(len(rows), 1, "逐字节相同行读方去重")
            path.write_text(line + "\n"
                            + json.dumps(dict(row, gates_sha="y"), ensure_ascii=False) + "\n",
                            encoding="utf-8")
            rows = er.load_ledger(path)
            self.assertEqual(len(rows), 2, "冲突行（同 commit 不同 gates_sha）都保留")


class BorrowDiscriminator(unittest.TestCase):
    """八 错误码借用甄别：Reject 字面量＝引用非执法；借用面登记 enforced→红。"""

    def test_reject_literal_is_classified_borrow(self):
        line = 'raise Reject("AGT-05", f"模型调用失败：{exc}", reason_code="network")'
        self.assertTrue(er.is_borrow_line(line),
                        "Reject(\"AGT-05\", …) 字面量必须判「引用非执法」")
        self.assertFalse(er.is_borrow_line("spend = self._spent_tokens(actor)  # AGT-14"),
                         "非字面量引用不判借用")

    def test_rule_literal_is_classified_borrow(self):
        line = '"rule": "AGT-08", "reason": "验收未过"'
        self.assertTrue(er.is_borrow_line(line))

    def test_registering_borrow_site_as_enforced_is_red(self):
        doc = copy.deepcopy(_real_registry_doc())
        target = next(r for r in doc["entry"] if r["fact_id"] == "AGT-05")
        target["status"] = "enforced"
        target["enforcers"] = ["runtime/sihruntime/gateway.py:Gateway"]
        target["tests"] = [{"type": "gate-selftest", "ref": "负例（假）",
                            "runned_by": "自检"}]
        target.pop("deadline", None)
        with tempfile.TemporaryDirectory() as tds:
            path = _write_registry(doc, Path(tds))
            problems = er.verify_problems(
                registry_path=path, model_dir=_real_model_dir(),
                ledger_path=Path(tds) / "no-ledger.ndjson",
                head="0" * 40,
                borrow_ids=frozenset({"AGT-05", "AGT-08"}))
        self.assertTrue(any("AGT-05" in p and ("借用" in p or "谎报" in p) for p in problems),
                         f"借用面冒充执法点必须红，实得：{problems[:4]}")


class TwoFaceChecks(unittest.TestCase):
    """九 双面：staged 坏 schema 拒＋单行 revert 指引；HEAD 改三键无 ruling→红。"""

    def test_staged_bad_schema_rejected_with_single_line_hint(self):
        bad = "core/law/enforcement-registry.toml\n"
        ok, message = er.staged_check(bad, b"[registry]\nschema = 1\n")
        self.assertFalse(ok, "staged 坏 schema 必须拒")
        self.assertEqual(len(message.strip().splitlines()), 1,
                         f"revert 指引必须单行：{message!r}")

    def test_staged_good_schema_passes(self):
        doc = _real_registry_doc()
        ok, message = er.staged_check("core/law/enforcement-registry.toml\n",
                                      _write_registry(doc, Path(tempfile.mkdtemp()))
                                      .read_bytes())
        self.assertTrue(ok, f"staged 正册不该拒：{message}")

    def test_head_change_without_ruling_is_red(self):
        old = copy.deepcopy(_real_registry_doc())
        new = copy.deepcopy(old)
        target = next(r for r in new["entry"] if r["status"] == "enforced")
        target["status"] = "pure_law"
        target["upgrade_when"] = "structural-acknowledged"
        problems = er.authority_problems(old, new, signed_rulings=frozenset())
        self.assertTrue(any(target["fact_id"] in p and "ruling" in p for p in problems),
                         f"改 status 不挂裁定必须红，实得：{problems[:3]}")

    def test_head_change_with_signed_ruling_not_red(self):
        old = copy.deepcopy(_real_registry_doc())
        new = copy.deepcopy(old)
        target = next(r for r in new["entry"] if r["status"] == "enforced")
        target["status"] = "pure_law"
        target["upgrade_when"] = "structural-acknowledged"
        target["ruling"] = "enforcement-registry-law"
        problems = er.authority_problems(old, new,
                                         signed_rulings=frozenset({"enforcement-registry-law"}))
        self.assertEqual([p for p in problems if target["fact_id"] in p], [],
                         "挂了已签裁定的变更不该红")

    def test_birth_batch_exempt(self):
        """出生批（HEAD~ 无登记册）不红——全部条目是新户，挂册头 ruling。"""
        doc = _real_registry_doc()
        self.assertEqual(er.authority_problems(None, doc, signed_rulings=frozenset()), [])


class ScannerSelfCheck(unittest.TestCase):
    """十 扫描器：candidates 手改→自证红；种子集漏一→观察项报告不红。"""

    def test_tampered_candidates_detected(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            path = td / "enforcement-candidates.tsv"
            path.write_text(er.render_candidates(_real_model_dir()), encoding="utf-8")
            self.assertEqual(er.candidates_freshness_problems(path, _real_model_dir()), [],
                             "刚渲出的候选面不该红")
            path.write_text(path.read_text(encoding="utf-8") + "AGT-99\thand-edited\n",
                            encoding="utf-8")
            problems = er.candidates_freshness_problems(path, _real_model_dir())
        self.assertTrue(problems, "手改 candidates.tsv 必须被自证抓出")

    def test_seed_miss_reported_not_red(self):
        report = er.seed_recall_report(_real_model_dir(),
                                       seeds=("AGT-99",))   # 栽一个 corpus 里没有的种子
        self.assertTrue(report["misses"], "漏掉的种子必须进观察项报告")
        self.assertFalse(report["red"], "召回自证降为观察项：漏一不红（R2-3）")

    def test_real_seed_set_all_hit(self):
        report = er.seed_recall_report(_real_model_dir(), seeds=er.SEED_FACTS)
        self.assertEqual([m["fact_id"] for m in report["misses"]], [],
                         f"真实种子集不许漏：{report['misses'][:3]}")

    def test_prefix_overlapping_ids_both_hit_once_per_line(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            model_dir = td / "model"
            model_dir.mkdir()
            (model_dir / "book.toml").write_text(
                '[[formula]]\nfact_id = "CTX-23"\n\n'
                '[[formula]]\nfact_id = "CTX-23-full"\n', encoding="utf-8")
            site = td / "site.py"
            site.write_text('first = "CTX-23-full CTX-23-full"\n'
                            'second = "CTX-231 xCTX-23"\n', encoding="utf-8")
            with mock.patch.object(er, "ROOT", td), \
                    mock.patch.object(er, "_scan_sites", return_value=[site]):
                _, stats = er.scan_formulas(model_dir)
        self.assertEqual(stats["CTX-23"]["hits"], 1)
        self.assertEqual(stats["CTX-23-full"]["hits"], 1)
        self.assertEqual(stats["CTX-23"]["example"], "site.py:1")
        self.assertEqual(stats["CTX-23-full"]["example"], "site.py:1")

    def test_precomputed_candidate_stats_do_not_rescan(self):
        stats = {"AGT-05": {"book": "book.toml", "hits": 1,
                            "borrow": 0, "example": "site.py:1"}}
        with tempfile.TemporaryDirectory() as tds:
            path = Path(tds) / "enforcement-candidates.tsv"
            with mock.patch.object(er, "scan_formulas",
                                   side_effect=AssertionError("不应重复扫描")) as scan:
                path.write_text(er.render_candidates(_real_model_dir(), stats=stats),
                                encoding="utf-8")
                self.assertEqual(er.candidates_freshness_problems(
                    path, _real_model_dir(), stats=stats), [])
                report = er.seed_recall_report(_real_model_dir(),
                                               seeds=("AGT-05",), stats=stats)
                self.assertEqual(report["misses"], [])
            scan.assert_not_called()

    def test_cmd_verify_scans_once_and_reuses_stats(self):
        stats = {"AGT-05": {"book": "book.toml", "hits": 1,
                            "borrow": 0, "example": "site.py:1"}}
        with mock.patch.object(er, "load_registry", return_value={"entry": []}), \
                mock.patch.object(er, "scan_formulas", return_value=({}, stats)) as scan, \
                mock.patch.object(er, "borrow_only_ids", return_value=set()) as borrow, \
                mock.patch.object(er, "verify_problems", return_value=[]) as verify, \
                mock.patch.object(er, "git_head", return_value="head"), \
                mock.patch("builtins.print"):
            self.assertEqual(er.cmd_verify(), 0)
        scan.assert_called_once_with()
        borrow.assert_called_once_with(stats)
        self.assertIs(verify.call_args.kwargs["stats"], stats)

    def test_cmd_scan_scans_once_and_reuses_stats(self):
        books = {"AGT-05": "book.toml"}
        stats = {"AGT-05": {"book": "book.toml", "hits": 1,
                            "borrow": 0, "example": "site.py:1"}}
        diff = {"red": [], "counts": {"explicit": 0, "implicit": 0, "broken": 0},
                "implicit": [], "broken": []}
        with tempfile.TemporaryDirectory() as tds:
            candidates = Path(tds) / "enforcement-candidates.tsv"
            with mock.patch.object(er, "scan_formulas",
                                   return_value=(books, stats)) as scan, \
                    mock.patch.object(er, "CANDIDATES", candidates), \
                    mock.patch.object(er, "load_registry", return_value={"entry": []}), \
                    mock.patch.object(er, "redlist_diff", return_value=diff), \
                    mock.patch("builtins.print"):
                self.assertEqual(er.cmd_scan(), 0)
            scan.assert_called_once_with()
            self.assertEqual(
                candidates.read_text(encoding="utf-8"),
                "fact_id\tbook\thits\tborrow\texample\n"
                "AGT-05\tbook.toml\t1\t0\tsite.py:1\n")


class GateWiring(unittest.TestCase):
    """门面接线：执法登记门在 GATES 表、注册表行在场、台账由 gates 落行。

    门序断言改现算（正式台账门批改）：执法登记门在表且恰一次＝承重不变量；
    位次不再钉死（门表随批增门——接门批后补真机运行时/接门两道，正式台账门批
    又在执法登记前插台账门，names[-1] 死断言与门表脱节转 known-red）。
    """

    def test_gate24_in_gates_table(self):
        src = (PATHS.get("gates_src")).read_text(encoding="utf-8")
        self.assertIn('("执法登记", "enforcement-registry", ["verify"])', src,
                      "执法登记门必须进 GATES 表（每批必跑）")
        # 门名真身经**本设备自己的读面**取（enforcement_registry.gate_names()：
        # 从 py/gates.py 的 GATES 表机械抽，单一事实源＝gates.py）——本件不再
        # import gates：那是一对 cross 对（门表只作参照系、断言的被测对象是
        # 登记册自己的门名闭集——设计件 device-openings-design.md §3.3 栏三
        # 第二对，此对改判为 selftest）。
        names = list(er.gate_names())
        self.assertEqual(names.count("执法登记"), 1,
                         "执法登记门在 GATES 恰一次（一门一 CLI）")

    def test_cli_registry_row_present(self):
        doc = tomllib.loads((PATHS.get("core_law") / "cli-registry.toml")
                            .read_text(encoding="utf-8"))
        row = next(c for c in doc["cli"] if c["name"] == "enforcement-registry")
        self.assertTrue(row["in_gates"], "执法登记 CLI 必须 in_gates=true")

    def test_hook_checks_registry_schema(self):
        src = (PATHS.get("file_py_hooks_pre_commit")).read_text(encoding="utf-8")
        self.assertIn("enforcement_registry.py --staged", src,
                      "pre-commit 钩子面必须挂登记册 staged 校验")

    def test_ledger_path_committed(self):
        self.assertTrue((PATHS.path("gate_ledger")).is_file(),
                        "台账必须在场且进 git")


class RegistryKeyClosure(unittest.TestCase):
    """登记册键闭集自证面（登记册自己的契约——owner＝py/enforcement_registry.py）。

    「登记册每条必带哪些键」是**登记册自己的**契约（schema 段键闭集：多键即红），
    由登记册自己的自测面自证——原在 runtime/tests/test_gate_wiring.py 的
    「⑤-3 登记册 schema 闭集仍破」段，按设计件 device-openings-design.md
    §3.3 栏三第五对移入本面（那对 cross 对：登记册只作参照系，断言的被测对象
    是登记册自己的键闭集）。
    """

    def test_entry_keys_closure_keeps_two_keys(self):
        """登记册条目必带键闭集含 deadline／upgrade_when（缺一即红，多键即红）。"""
        self.assertIn("deadline", er.ENTRY_KEYS)
        self.assertIn("upgrade_when", er.ENTRY_KEYS)


if __name__ == "__main__":
    unittest.main()
