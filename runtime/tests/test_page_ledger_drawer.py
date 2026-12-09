#!/usr/bin/env python3
"""活页账抽屉考题（test_page_ledger_drawer）——承诺／加密往返／篡改／错钥／披露（spec §10／§13）。

七型（D 席验收口径）：
  一、承诺算式：cm = "cm:"+sha256(salt_hex+"\\n"+canon(payload))；盐 32 字节；随机盐两算不同；
  二、承诺验证：同盐同文 True；错盐／错文 False；坏形（坏 cm／坏盐 hex／非对象）即拒；
  三、加密往返：put→get 同 payload；文件 dr-<hex>.json.enc 恰六字段封层；明文与秘密不出现在文件；
  四、篡改红：MAC／密文／KDF 盐／IV／版本／封层多键／坏 JSON／截断密文一律 PageLedgerError；
  五、错钥红：另一把 32 字节钥取同一抽屉文件即拒；坏钥材料（短钥／str／None）构造即拒；
  六、错盐／错文红：把另一条有效记录搬到本 content_ref 名下（MAC 自洽）→ 承诺校验拒；
  七、选择性披露：disclose 返回 {payload,salt_hex,commitment}，承诺可外部复算，content_ref 同 hex；
  另测：openssl 缺失 fail-closed；钥环境两条路（SIH_DRAWER_KEY／SIH_DRAWER_KEY_FILE 0600）。

跑法（PY312 绝对路径；从 runtime 跑）：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

全部落 tempfile 临时根；不碰 ~/.sih、不碰生产库。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


from page_ledger import drawer as drawer_mod  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.drawer import (  # noqa: E402
    Drawer,
    load_key_from_env,
    load_root_from_env,
    make_commitment,
    verify_commitment,
)
from page_ledger.errors import PageLedgerError  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

HEX_RE_CACHE: dict[int, re.Pattern] = {}


def _assert_hex(value: str, length: int = 64) -> None:
    pattern = HEX_RE_CACHE.setdefault(
        length, re.compile(r"[0-9a-f]{%d}" % length))
    if not isinstance(value, str) or not pattern.fullmatch(value.lower()):
        raise AssertionError(f"不是 {length} 位 hex 串：{value!r}")


def _flip_hex(value: str) -> str:
    """改一位 hex（保持合法形）：用于篡改测试。"""
    first = value[0]
    return ("1" if first == "0" else "0") + value[1:]


def _rewrite(path: Path, mutate) -> None:
    envelope = json.loads(path.read_text(encoding="utf-8"))
    mutate(envelope)
    path.write_text(canonical_json(envelope), encoding="utf-8")


PAYLOAD = {
    "worktree": "/Users/moc/private/worktree",
    "note": "password=hunter2 and sk-live-abc",
    "items": [1, {"x": "y"}],
    "unicode": "中文原文",
}


class CommitmentTest(unittest.TestCase):
    """一、二：承诺算式与验证。"""

    def test_formula_matches_spec(self):
        salt = bytes(range(32))
        cm, salt_hex = make_commitment(PAYLOAD, salt)
        self.assertEqual(salt_hex, salt.hex())
        _assert_hex(salt_hex)
        text = salt_hex + "\n" + canonical_json(PAYLOAD)
        expected = "cm:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.assertEqual(cm, expected)
        _assert_hex(cm[3:])
        # 同盐同文必同承诺（确定性）。
        self.assertEqual(make_commitment(PAYLOAD, salt)[0], cm)

    def test_random_salt_each_call(self):
        first = make_commitment(PAYLOAD)
        second = make_commitment(PAYLOAD)
        self.assertNotEqual(first[1], second[1])
        self.assertNotEqual(first[0], second[0])
        for cm, salt_hex in (first, second):
            _assert_hex(cm[3:])
            _assert_hex(salt_hex)

    def test_verify_true_and_false(self):
        salt = bytes(range(32))
        cm, salt_hex = make_commitment(PAYLOAD, salt)
        self.assertTrue(verify_commitment(cm, PAYLOAD, salt_hex))
        other_salt = bytes(range(1, 33))
        self.assertFalse(verify_commitment(cm, PAYLOAD, other_salt.hex()))
        self.assertFalse(verify_commitment(cm, {"note": "other"}, salt_hex))
        # 空 payload 也是合法对象。
        empty_cm, empty_salt = make_commitment({})
        self.assertTrue(verify_commitment(empty_cm, {}, empty_salt))

    def test_bad_forms_raise(self):
        salt = bytes(range(32))
        cm, salt_hex = make_commitment(PAYLOAD, salt)
        cases = [
            ("payload 非对象", lambda: make_commitment(["not", "a", "dict"])),
            ("盐短", lambda: make_commitment(PAYLOAD, b"\x00" * 31)),
            ("盐长", lambda: make_commitment(PAYLOAD, b"\x00" * 33)),
            ("盐非 bytes", lambda: make_commitment(PAYLOAD, "0" * 64)),
            ("坏 cm", lambda: verify_commitment("xx:" + "0" * 64, PAYLOAD, salt_hex)),
            ("cm 短", lambda: verify_commitment("cm:abc", PAYLOAD, salt_hex)),
            ("坏盐 hex", lambda: verify_commitment(cm, PAYLOAD, "zz" * 32)),
            ("盐短 hex", lambda: verify_commitment(cm, PAYLOAD, "0" * 62)),
            ("空 cm", lambda: verify_commitment("", PAYLOAD, salt_hex)),
        ]
        for label, call in cases:
            with self.subTest(label), self.assertRaises(PageLedgerError):
                call()


class DrawerRoundTripTest(unittest.TestCase):
    """三、四、五、六、七：抽屉往返、篡改、错钥、错盐错文、披露。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="pl-drawer-")
        self.root = Path(self._tmp.name) / "drawer"
        self.key = bytes(range(32))
        self.drawer = Drawer(self.root, self.key)

    def tearDown(self):
        self._tmp.cleanup()

    # ── 三、往返与封层 ─────────────────────────────────────────────────────
    def test_put_get_roundtrip_and_envelope_shape(self):
        cm, dr = self.drawer.put(PAYLOAD)
        self.assertEqual(dr, "dr:" + cm[3:])
        self.assertEqual(self.drawer.get(dr), PAYLOAD)
        path = self.drawer.path_for(dr)
        self.assertTrue(path.exists())
        self.assertEqual(path.name, f"dr-{cm[3:]}.json.enc")
        raw = path.read_text(encoding="utf-8")
        envelope = json.loads(raw)
        self.assertEqual(set(envelope), {"v", "kdf", "salt", "iv", "ct", "mac"})
        self.assertEqual(envelope["v"], drawer_mod.DRAWER_VERSION)
        self.assertEqual(envelope["kdf"], drawer_mod.KDF_NAME)
        _assert_hex(envelope["salt"], 32)
        _assert_hex(envelope["iv"], 32)
        _assert_hex(envelope["mac"], 64)
        self.assertGreater(len(envelope["ct"]), 0)
        self.assertEqual(len(envelope["ct"]) % 2, 0)
        # 明文与秘密不得在文件里露面（密文只出 hex）。
        for secret in ("/Users/moc/private/worktree", "hunter2", "sk-live-abc", "中文原文"):
            self.assertNotIn(secret, raw)
        self.assertNotIn("cm:", raw)
        # 抽屉文件权限 0600。
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_content_ref_and_commitment_same_hex(self):
        cm, dr = self.drawer.put({"note": "x"})
        self.assertEqual(cm[3:], dr[3:])
        _assert_hex(cm[3:])
        _assert_hex(dr[3:])
        self.assertEqual(dr, "dr:" + cm[3:])

    def test_put_twice_same_payload_different_records(self):
        cm1, dr1 = self.drawer.put(PAYLOAD)
        cm2, dr2 = self.drawer.put(PAYLOAD)
        self.assertNotEqual(dr1, dr2)
        self.assertNotEqual(cm1, cm2)
        self.assertEqual(self.drawer.get(dr1), PAYLOAD)
        self.assertEqual(self.drawer.get(dr2), PAYLOAD)

    def test_missing_and_bad_content_ref_red(self):
        self.drawer.put({"note": "x"})
        for bad in ("dr:" + "0" * 64, "dr:xyz", "cm:" + "0" * 64, "", None):
            with self.subTest(bad=bad), self.assertRaises(PageLedgerError):
                self.drawer.get(bad)

    # ── 四、篡改红 ─────────────────────────────────────────────────────────
    def _fresh_path(self):
        _, dr = self.drawer.put(PAYLOAD)
        return self.drawer.path_for(dr), dr

    def test_tamper_mac_red(self):
        path, dr = self._fresh_path()
        _rewrite(path, lambda env: env.update(mac="0" * 64))
        with self.assertRaises(PageLedgerError) as caught:
            self.drawer.get(dr)
        self.assertIn("MAC", str(caught.exception))

    def test_tamper_ciphertext_red(self):
        path, dr = self._fresh_path()
        _rewrite(path, lambda env: env.update(ct=_flip_hex(env["ct"])))
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)

    def test_tamper_kdf_salt_red(self):
        path, dr = self._fresh_path()
        _rewrite(path, lambda env: env.update(salt=_flip_hex(env["salt"])))
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)

    def test_tamper_iv_red(self):
        path, dr = self._fresh_path()
        _rewrite(path, lambda env: env.update(iv=_flip_hex(env["iv"])))
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)

    def test_tamper_version_and_kdf_red(self):
        path, dr = self._fresh_path()
        _rewrite(path, lambda env: env.update(v="drawer-v0"))
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)
        _rewrite(path, lambda env: env.update(v=drawer_mod.DRAWER_VERSION,
                                               kdf="md5"))
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)

    def test_envelope_extra_key_and_bad_json_red(self):
        path, dr = self._fresh_path()
        _rewrite(path, lambda env: env.update(extra="smuggled"))
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)
        path.write_text("[]", encoding="utf-8")
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)

    def test_truncated_ciphertext_red(self):
        path, dr = self._fresh_path()
        _rewrite(path, lambda env: env.update(ct=env["ct"][:-1]))
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr)

    # ── 五、错钥红 ─────────────────────────────────────────────────────────
    def test_wrong_key_red(self):
        cm, dr = self.drawer.put(PAYLOAD)
        other = Drawer(self.root, bytes((b ^ 0xFF) for b in self.key))
        with self.assertRaises(PageLedgerError) as caught:
            other.get(dr)
        self.assertIn("MAC", str(caught.exception))
        # 原钥仍可读，文件未被破坏。
        self.assertEqual(self.drawer.get(dr), PAYLOAD)

    def test_bad_key_material_red(self):
        for key in (b"short", b"\x00" * 33, "0" * 64, None, bytearray(b"\x00" * 31)):
            with self.subTest(key=type(key).__name__), self.assertRaises(PageLedgerError):
                Drawer(self.root, key)

    def test_openssl_missing_fail_closed(self):
        with patch.object(drawer_mod.shutil, "which", return_value=None):
            with self.assertRaises(PageLedgerError):
                Drawer(Path(self._tmp.name) / "no-openssl", self.key)

    # ── 六、错盐／错文红（MAC 自洽也拒） ───────────────────────────────────
    def test_wrong_commitment_salt_under_other_ref_red(self):
        """同一 payload 两条记录（盐不同）：把 B 的封层搬到 A 名下 → 承诺盐不符即红。"""
        cm_a, dr_a = self.drawer.put(PAYLOAD)
        _, dr_b = self.drawer.put(PAYLOAD)
        path_a = self.drawer.path_for(dr_a)
        path_b = self.drawer.path_for(dr_b)
        path_a.write_bytes(path_b.read_bytes())  # MAC 与密文自洽，只有 content_ref 名不符
        with self.assertRaises(PageLedgerError) as caught:
            self.drawer.get(dr_a)
        self.assertIn("承诺", str(caught.exception))
        self.assertNotEqual(cm_a[3:], dr_b[3:])

    def test_wrong_plaintext_under_other_ref_red(self):
        """把别条有效记录搬到本 content_ref 名下 → 解密文与承诺不符即红。"""
        _, dr_a = self.drawer.put({"note": "original"})
        _, dr_c = self.drawer.put({"note": "changed"})
        path_a = self.drawer.path_for(dr_a)
        path_a.write_bytes(self.drawer.path_for(dr_c).read_bytes())
        with self.assertRaises(PageLedgerError):
            self.drawer.get(dr_a)

    # ── 七、选择性披露 ─────────────────────────────────────────────────────
    def test_disclose_returns_recomputable_commitment(self):
        cm, dr = self.drawer.put(PAYLOAD)
        disclosed = self.drawer.disclose(dr)
        self.assertEqual(set(disclosed), {"payload", "salt_hex", "commitment"})
        self.assertEqual(disclosed["payload"], PAYLOAD)
        self.assertEqual(disclosed["commitment"], cm)
        self.assertEqual(disclosed["commitment"][3:], dr[3:])
        _assert_hex(disclosed["salt_hex"])
        self.assertTrue(verify_commitment(
            disclosed["commitment"], disclosed["payload"], disclosed["salt_hex"]))
        # 披露盐是承诺盐（32B），不是 KDF 盐（16B）。
        self.assertEqual(len(bytes.fromhex(disclosed["salt_hex"])), 32)

    def test_disclose_tampered_red(self):
        path, dr = self._fresh_path()
        _rewrite(path, lambda env: env.update(ct=_flip_hex(env["ct"])))
        with self.assertRaises(PageLedgerError):
            self.drawer.disclose(dr)

    def test_put_rejects_bad_payload(self):
        for payload in (["x"], "text", {"bad": object()}, {"bad": {1, 2}}):
            with self.subTest(payload=type(payload).__name__), \
                    self.assertRaises(PageLedgerError):
                self.drawer.put(payload)


class EnvKeyTest(unittest.TestCase):
    """钥装载两条路：64 hex 环境变量／0600 钥文件；并存须一致；坏形一律红。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="pl-key-")
        self.tmp = Path(self._tmp.name)
        self.key = bytes(range(32))

    def tearDown(self):
        self._tmp.cleanup()

    def test_env_key_ok(self):
        self.assertEqual(
            load_key_from_env({drawer_mod.KEY_ENV: self.key.hex()}), self.key)

    def test_env_key_bad_red(self):
        for value in ("xyz", "0" * 62, "0" * 66, ""):
            with self.subTest(value=value), self.assertRaises(PageLedgerError):
                load_key_from_env({drawer_mod.KEY_ENV: value})

    def test_key_file_0600_ok(self):
        key_file = self.tmp / "drawer.key"
        key_file.write_text(self.key.hex() + "\n", encoding="utf-8")
        os.chmod(key_file, 0o600)
        self.assertEqual(
            load_key_from_env({drawer_mod.KEY_FILE_ENV: str(key_file)}), self.key)

    def test_key_file_bad_mode_red(self):
        key_file = self.tmp / "drawer.key"
        key_file.write_text(self.key.hex(), encoding="utf-8")
        os.chmod(key_file, 0o644)
        with self.assertRaises(PageLedgerError):
            load_key_from_env({drawer_mod.KEY_FILE_ENV: str(key_file)})

    def test_key_file_symlink_red(self):
        real = self.tmp / "real.key"
        real.write_text(self.key.hex(), encoding="utf-8")
        os.chmod(real, 0o600)
        link = self.tmp / "link.key"
        os.symlink(real, link)
        with self.assertRaises(PageLedgerError):
            load_key_from_env({drawer_mod.KEY_FILE_ENV: str(link)})

    def test_no_key_red(self):
        with self.assertRaises(PageLedgerError):
            load_key_from_env({})

    def test_env_key_and_file_same_content_ok(self):
        key_file = self.tmp / "same.key"
        key_file.write_text(self.key.hex(), encoding="utf-8")
        os.chmod(key_file, 0o600)
        self.assertEqual(
            load_key_from_env({
                drawer_mod.KEY_ENV: self.key.hex(),
                drawer_mod.KEY_FILE_ENV: str(key_file),
            }),
            self.key,
        )

    def test_env_key_and_file_conflict_red(self):
        other_key = bytes((b ^ 0xFF) for b in self.key)
        key_file = self.tmp / "other.key"
        key_file.write_text(other_key.hex(), encoding="utf-8")
        os.chmod(key_file, 0o600)
        with self.assertRaises(PageLedgerError) as caught:
            load_key_from_env({
                drawer_mod.KEY_ENV: self.key.hex(),
                drawer_mod.KEY_FILE_ENV: str(key_file),
            })
        self.assertIn("不同", str(caught.exception))

    def test_root_from_env_or_default(self):
        self.assertEqual(
            load_root_from_env({drawer_mod.ROOT_ENV: str(self.tmp / "env-root")}),
            self.tmp / "env-root")
        self.assertEqual(load_root_from_env({}, self.tmp / "default-root"),
                         self.tmp / "default-root")
        with self.assertRaises(PageLedgerError):
            load_root_from_env({}, None)


if __name__ == "__main__":
    unittest.main()
