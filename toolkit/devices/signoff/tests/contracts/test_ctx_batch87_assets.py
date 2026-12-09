"""批 87：资产签核面（参数值／数据件也能签，不只法条 fact_id）。

钉八件事：
  一 声明与现盘逐项一致 → 包可产、可签，`check` 零红；
  二 签后字段被改（声明同步改）→ `check` 报「资产漂移」，该条不算已签；
  三 签后文件里别的字段变了（文件 sha 变）→ 漂移；
  四 整件 sha 资产：任一字节日变 → 漂移；
  五 声明 path 不存在／pointer 读不到 → 失败关闭（不产包、check 报缺失）；
  六 声明值与现盘不符 → 拒产包（不带病签）；
  七 手册资产表含 5 条且计数与模型自洽；
  八 手改台账（凭空追加人签事件）不能通过 check；测试不写生产台账。

离线：只用临时目录与包内副本，不联网、不碰生产 signoffs.ndjson。
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(REPO / "runtime"))

import signoff  # noqa: E402
from sihruntime import handbook  # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin  # noqa: E402 形态钉住（R128.1）

PROD_LEDGER = REPO / "core/law/signoffs.ndjson"


def _decl(path: Path, *, aid: str = "A1", rel: str = "data.toml",
          pointer: str = "profile.p.tokens", value=32000) -> Path:
    text = f'''[[asset]]
id = "{aid}"
path = "{rel}"
pointer = "{pointer}"
value = {json.dumps(value)}
basis = "夹具：临时读数"
note = "临时夹具"
'''
    path.write_text(text, encoding="utf-8")
    return path


def _fixture(root: Path, *, tokens=32000, declared=None) -> tuple[Path, Path]:
    (root / "data.toml").write_text(
        f"[profile.p]\ntokens = {tokens}\nlabel = \"x\"\n", encoding="utf-8")
    decl = _decl(root / "assets.toml", value=tokens if declared is None else declared)
    return root, decl


def _whole_fixture(root: Path) -> tuple[Path, Path]:
    target = root / "whole.toml"
    target.write_text("kind = \"task\"\nto = \"user\"\n", encoding="utf-8")
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    decl = _decl(root / "assets.toml", rel="whole.toml",
                 pointer="<whole-file>", value="sha256:" + sha)
    return root, decl


def _produce_and_sign(root: Path, decl: Path, aid: str = "A1"):
    pol = signoff.load_policy()
    store = root / "packets"
    led = root / "ledger.ndjson"
    packet, _path = signoff.write_asset_packet(
        aid, decl, pol, root=root, store=store)
    result = signoff.sign_packet(packet["packet_hash"], "moc", "夹具：资产签核",
                                 policy=pol, ledger_path=led, packet_dir=store)
    return pol, store, led, packet, result


def _check(root: Path, decl: Path, pol, store: Path, led: Path):
    return signoff.check(ledger_path=led, policy=pol, packet_dir=store,
                         is_committed=lambda _rel: False,
                         assets_path=decl, asset_root=root)


class AssetSignoffBatch87Test(unittest.TestCase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    def test_declared_values_match_disk(self):
        entries = signoff.load_assets()
        self.assertEqual(sorted(entries), ["A1", "A2", "A3", "A4", "A5"])
        for aid, entry in entries.items():
            current = signoff.asset_current(entry)
            self.assertEqual(current["value"], entry["value"], aid)

    def test_asset_packet_shape_and_hashes(self):
        packet = signoff.build_asset_packet("A1")
        self.assertEqual(set(packet), signoff.PACKET_FIELDS)
        self.assertEqual(signoff.check_packet_file(packet, "assert-A1"), [])
        detail = signoff._asset_detail(packet)
        self.assertEqual(detail["asset_id"], "A1")
        self.assertEqual(detail["value"], 32000)
        self.assertEqual(detail["pointer"],
                         "profile.long_horizon_bugfix.context_tokens")
        self.assertEqual(len(detail["file_sha256"]), 64)
        self.assertTrue(detail["basis"])

    def test_produce_sign_and_check_green(self):
        with tempfile.TemporaryDirectory() as td:
            root, decl = _fixture(Path(td))
            pol, store, led, packet, result = _produce_and_sign(root, decl)
            self.assertEqual(result["decision"], "SIGNED", result)
            self.assertEqual(result["event"]["kind"], "human_signed")
            problems, stats = _check(root, decl, pol, store, led)
            self.assertEqual(problems, [])
            self.assertEqual(stats["assets"]["signed"], 1)
            self.assertEqual(stats["assets"]["drift"], 0)

    def test_field_changed_after_sign_reports_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root, decl = _fixture(Path(td))
            pol, store, led, packet, _r = _produce_and_sign(root, decl)
            (root / "data.toml").write_text(
                "[profile.p]\ntokens = 64000\nlabel = \"x\"\n", encoding="utf-8")
            _decl(decl, value=64000)      # 连声明一起改，仍必须报签后漂移
            problems, rows = signoff.check_assets(
                declaration_path=decl, ledger_path=led, packet_dir=store,
                policy=pol, root=root)
            self.assertEqual(rows[0]["status"], "drift")
            self.assertTrue(any("资产漂移" in p and "签后目标已变" in p
                                for p in problems), problems)
            self.assertNotEqual(rows[0]["status"], "signed")

    def test_file_sha_change_reports_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root, decl = _fixture(Path(td))
            pol, store, led, packet, _r = _produce_and_sign(root, decl)
            # 指针值不动，只改同文件别的字段：文件 sha 变＝签名失效
            (root / "data.toml").write_text(
                "[profile.p]\ntokens = 32000\nlabel = \"changed\"\n", encoding="utf-8")
            problems, rows = signoff.check_assets(
                declaration_path=decl, ledger_path=led, packet_dir=store,
                policy=pol, root=root)
            self.assertEqual(rows[0]["status"], "drift")
            self.assertTrue(any("文件 sha" in p for p in problems), problems)

    def test_whole_file_sha_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root, decl = _whole_fixture(Path(td))
            pol, store, led, packet, _r = _produce_and_sign(root, decl)
            self.assertEqual(signoff._asset_detail(packet)["value"][:7], "sha256:")
            (root / "whole.toml").write_text("kind = \"system\"\n", encoding="utf-8")
            problems, rows = signoff.check_assets(
                declaration_path=decl, ledger_path=led, packet_dir=store,
                policy=pol, root=root)
            self.assertEqual(rows[0]["status"], "drift")
            self.assertTrue(any("资产漂移" in p for p in problems), problems)

    def test_missing_path_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            decl = _decl(root / "assets.toml", rel="nope.toml")
            with self.assertRaises(signoff.AssetError):
                signoff.build_asset_packet("A1", decl, root=root)
            problems, rows = signoff.check_assets(
                declaration_path=decl, ledger_path=root / "led.ndjson",
                packet_dir=root / "packets", policy=signoff.load_policy(),
                root=root)
            self.assertEqual(rows[0]["status"], "missing")
            self.assertTrue(any("资产声明缺失" in p for p in problems), problems)

    def test_missing_pointer_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "data.toml").write_text("[profile.p]\ntokens = 32000\n",
                                            encoding="utf-8")
            decl = _decl(root / "assets.toml", pointer="profile.p.nope")
            with self.assertRaises(signoff.AssetError):
                signoff.build_asset_packet("A1", decl, root=root)
            problems, rows = signoff.check_assets(
                declaration_path=decl, ledger_path=root / "led.ndjson",
                packet_dir=root / "packets", policy=signoff.load_policy(),
                root=root)
            self.assertEqual(rows[0]["status"], "missing")
            self.assertTrue(any("pointer" in p for p in problems), problems)

    def test_declaration_value_mismatch_refuses_packet(self):
        with tempfile.TemporaryDirectory() as td:
            root, decl = _fixture(Path(td), tokens=32000, declared=64000)
            with self.assertRaises(signoff.AssetError):
                signoff.build_asset_packet("A1", decl, root=root)

    def test_handbook_asset_table_five_rows_and_counts(self):
        text = handbook.render(REPO)
        model = handbook.build_model(REPO)
        # 只切资产表那一节（后面还有第九节「题库跑批器」——它也有表，不算资产行）。
        section = text[text.index(handbook.SECTIONS[7]):]
        nxt = section.find("\n## ", 1)
        if nxt >= 0:
            section = section[:nxt]
        rows = [line for line in section.splitlines() if line.startswith("|")][2:]
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(model["assets"]), 5)
        counts = model["asset_counts"]
        self.assertEqual(sum(counts[k] for k in
                             ("signed", "drift", "unsigned", "missing")), 5)
        overview = text[:text.index(handbook.SECTIONS[1])]
        self.assertIn("- 资产数：5", overview)
        self.assertIn(f"- 资产已签：{counts['signed']}", overview)
        self.assertIn(f"- 资产漂移：{counts['drift']}", overview)

    def test_forged_ledger_event_is_red_and_production_untouched(self):
        before = PROD_LEDGER.read_bytes() if PROD_LEDGER.exists() else b""
        with tempfile.TemporaryDirectory() as td:
            root, decl = _fixture(Path(td))
            pol, store, led, packet, _r = _produce_and_sign(root, decl)
            # 手改台账：凭空追加一条引用不存在包的人签（测试只读生产账）
            forged = {"kind": "human_signed",
                      "policy": {"id": pol["policy"]["id"],
                                 "version": pol["_version"]},
                      "packet_hash": "ph:" + "f" * 16,
                      "signer": "moc", "reason": "手改？",
                      "prev": packet["packet_hash"]}
            with open(led, "a", encoding="utf-8") as f:
                f.write(json.dumps(forged, ensure_ascii=False, sort_keys=True) + "\n")
            problems, _stats = _check(root, decl, pol, store, led)
            self.assertTrue(any("不在包仓（指空）" in p for p in problems), problems)
        after = PROD_LEDGER.read_bytes() if PROD_LEDGER.exists() else b""
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
