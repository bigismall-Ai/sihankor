"""CHAT-1：离线开关把端点与钥匙一起清（离线＝整席拔线·真未配置语义）。

病灶（2026-12-02 用户裁定原话「修一下」）：隔离开关 SIH_EYE_OFFLINE=1 原先只清
**钥匙**——env 级与接入级的端点（base_url）与模型名照旧。于是离线考试仍拿着真地址
去敲真端点（401 收场），缺席理由报「钥匙未配置」而不是「端点未配置」，8 道兜底考题
听不到真未配置语义。修后语义＝端点＋模型＋钥匙一起清＝真未配置。

本考卷钉死四件事（一表到底）：
  ① 离线＋接入件有真 base/model → 解析结果 base/model/key 全空、source=unconfigured；
  ② 不离线＋同一接入件          → 三值照旧有值（防修过头）；
  ③ 离线＋本地模型件席          → 本地路径行为不变（件在则照常在；件真不在说
                                  「模型件不在场」，不说「端点未配置」）；
  ④ chat_proposer.resolve_endpoint() 离线时返 ("", "", "", "unconfigured")。

夹具全是合成件（假域名·假钥匙·临时目录·不进 git）：不碰本机接入件、不读真钥匙值。
python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
import os
import sys
import tempfile
import unittest
from pathlib import Path


import chat_proposer          # noqa: E402  （须在 sys.path 之后再导）
import seats                  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

# 夹具接入件（合成件·假域名·假钥匙）：远端一条＋本地件一条。
FIXTURE_ACCESS = """[fx-cloud]
vendor        = "FxCloud"
protocol      = "openai-compatible"
base_url      = "https://cloud.example/v1"
api_key       = "k-fx-not-a-real-key"
default_model = "fx.cloud-v1"

[fx-cloud.model."fx.cloud-v1"]
note = "远端主力"

[fx-local]
vendor        = "FxLocal"
protocol      = "local-runner"
files         = { tower_onnx = "fx-models/tower.onnx", tower_tok = "fx-models/tower.tok" }
default_model = "fx-local-model"

[fx-local.model."fx-local-model"]
note = "本地件"
"""

# 夹具派席表（纯映射表：角色→接入名 或 接入名/模型名）。
FIXTURE_SEATS = """[seats]
chat-decomposer = "fx-cloud/fx.cloud-v1"
chat-router     = "fx-cloud"
chat-worker     = "fx-local"
"""


def _fixture_root(td: str, *, local_files: bool = True) -> Path:
    """造夹具两面：.sih/seats.toml（派席表）＋.sih/keys.toml（接入件）。"""
    p = Path(td) / ".sih"
    p.mkdir(parents=True, exist_ok=True)
    (p / "seats.toml").write_text(FIXTURE_SEATS, encoding="utf-8")
    (p / "keys.toml").write_text(FIXTURE_ACCESS, encoding="utf-8")
    if local_files:
        models = Path(td) / "fx-models"
        models.mkdir(parents=True, exist_ok=True)
        (models / "tower.onnx").write_bytes(b"onnx-bytes")
        (models / "tower.tok").write_bytes(b"tok-bytes")
    return Path(td)


class ChatOfflineSwitchTest(unittest.TestCase):
    """离线开关＝整席拔线（端点＋模型＋钥匙一起清）。"""

    def test_offline_clears_endpoint_model_and_key(self):
        """① 离线＋接入件有真 base/model → base/model/key 全空、source=unconfigured。"""
        with tempfile.TemporaryDirectory() as td:
            root = _fixture_root(td)
            doc = seats.load_registry(root=root)
            r = seats.resolve("fx-cloud/fx.cloud-v1", env={seats.OFFLINE_ENV: "1"}, doc=doc)
            self.assertEqual(r.base_url, "", "离线时接入级端点未清（仍会拿真地址敲真端点）")
            self.assertEqual(r.model, "", "离线时接入级模型名未清")
            self.assertEqual(r.api_key, "", "离线时接入级钥匙未清")
            self.assertEqual(r.source, "absent", "离线时端点来源仍报在场（不静默）")
            self.assertEqual(seats.legacy_source(r.source, doc=doc), "unconfigured")
            self.assertEqual(r.absent_reason, "端点未配置")

    def test_online_keeps_endpoint_model_and_key(self):
        """② 不离线＋同一接入件 → 三值照旧有值（防修过头）。"""
        with tempfile.TemporaryDirectory() as td:
            root = _fixture_root(td)
            doc = seats.load_registry(root=root)
            r = seats.resolve("fx-cloud/fx.cloud-v1", env={}, doc=doc)
            self.assertEqual(r.base_url, "https://cloud.example/v1")
            self.assertEqual(r.model, "fx.cloud-v1")
            self.assertEqual(r.api_key, "k-fx-not-a-real-key")
            self.assertEqual(r.source, "access-file")
            self.assertEqual(r.key_source, "access-file")
            self.assertEqual(r.absent_reason, "")

    def test_offline_leaves_local_model_file_path_unchanged(self):
        """③ 离线＋本地模型件席 → 本地路径行为不变（本地件不走端点·不许顺手改）。"""
        with tempfile.TemporaryDirectory() as td:
            root = _fixture_root(td)
            doc = seats.load_registry(root=root)
            r = seats.resolve("fx-local", env={seats.OFFLINE_ENV: "1"}, doc=doc)
            self.assertEqual(r.absent_reason, "", "本地件在场却报缺席")
            self.assertNotEqual(r.absent_reason, "端点未配置")
            self.assertEqual(r.files.get("tower_onnx"), "fx-models/tower.onnx")
            self.assertEqual(r.files.get("tower_tok"), "fx-models/tower.tok")
            self.assertTrue((root / r.files["tower_onnx"]).is_file(), "本地模型件路径指不到实文件")
            self.assertEqual(r.key_source, "absent", "本地件不涉钥匙（本地模型件）")
        # 件真不在场时：缺席理由是「模型件不在场」，不是「端点未配置」。
        with tempfile.TemporaryDirectory() as td:
            root = _fixture_root(td, local_files=False)
            doc = seats.load_registry(root=root)
            r = seats.resolve("fx-local", env={seats.OFFLINE_ENV: "1"}, doc=doc)
            self.assertEqual(r.absent_reason, "模型件不在场")
            self.assertNotEqual(r.absent_reason, "端点未配置")

    def test_resolve_endpoint_offline_returns_unconfigured(self):
        """④ chat_proposer.resolve_endpoint() 离线时返 ("", "", "", "unconfigured")。"""
        with tempfile.TemporaryDirectory() as td:
            root = _fixture_root(td)
            doc = seats.load_registry(root=root)
            orig_loader = seats.load_registry
            prev = os.environ.get(seats.OFFLINE_ENV)
            os.environ[seats.OFFLINE_ENV] = "1"
            try:
                seats.load_registry = lambda *a, **k: doc     # 夹具册子替身（只在本段内）
                self.assertEqual(chat_proposer.resolve_endpoint(),
                                 ("", "", "", "unconfigured"))
            finally:
                seats.load_registry = orig_loader
                if prev is None:
                    os.environ.pop(seats.OFFLINE_ENV, None)
                else:
                    os.environ[seats.OFFLINE_ENV] = prev


if __name__ == "__main__":
    unittest.main()
