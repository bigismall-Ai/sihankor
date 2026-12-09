#!/usr/bin/env python3
"""活页账加盐承诺与加密抽屉（page_ledger.drawer）——敏感原文只进抽屉，页上只留承诺。

按施工契约 §10（D 席）实现两件事：
  一、加盐承诺（make_commitment／verify_commitment）
      cm = "cm:" + sha256(salt_hex + "\n" + canonical_json(payload))；salt 32 字节；
      content_ref = "dr:" + cm[3:]（同一 hex，页上两条同派生）。
  二、加密抽屉（Drawer）
      主钥 32 字节（调用方给 bytes；可用 SIH_DRAWER_KEY 64 hex 或
      SIH_DRAWER_KEY_FILE 0600 经 load_key_from_env 装载；两条并存须内容一致）；
      每条记录随机 16 字节 KDF 盐，PBKDF2-HMAC-SHA256 100k 派生 enc／mac 两钥；
      AES-256-CTR（openssl CLI：`openssl enc -aes-256-ctr -nosalt -K <hex> -iv <hex>`）
      ＋ HMAC-SHA256 encrypt-then-MAC；文件 `dr-<hex>.json.enc`。

抽屉文件封层恰六字段 `{v,kdf,salt,iv,ct,mac}`：
  salt＝KDF 盐（16 字节）；iv＝CTR IV（16 字节）；ct＝密文 hex；mac＝对封层其余
  五字段的 canonical_json 求 HMAC。解密后的明文体是 `{"payload":...,"salt":...}`，
  其中 salt＝承诺用的 32 字节盐（披露时随 payload／commitment 一并给出，供外部复算承诺）。

失败语义（fail-closed）：缺 openssl／坏钥（非 32 字节）／坏 MAC／坏 KDF 盐或 IV／
错盐（承诺不符）／错文（解密文与 content_ref 不符）——一律抛 PageLedgerError，
绝不静默明文降级、绝不返回空结果冒充成功。

边界：抽屉根由调用方给（SIH_DRAWER_ROOT 或政策件 default_root，落位在共享页仓之外）；
本件不做同步器、不做密钥轮换、不做 PKI——信任模型见 spec §1。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §10 → 本件
→ runtime/tests/test_page_ledger_drawer.py（考题面）。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

from .canon import canonical_json
from .errors import PageLedgerError

# ── 常量闭集（v1 只认这一套；改算法＝改版本，不在 v1 内静默扩） ──────────────
DRAWER_VERSION = "drawer-v1"
KDF_NAME = "pbkdf2-hmac-sha256-100k"
PBKDF2_ITERATIONS = 100_000
KEY_BYTES = 32                 # 主钥 32 字节
COMMIT_SALT_BYTES = 32         # 承诺盐 32 字节
KDF_SALT_BYTES = 16            # 每记录 KDF 盐 16 字节
IV_BYTES = 16                  # AES-CTR IV 16 字节
MAC_BYTES = 32                 # HMAC-SHA256 输出 32 字节
ENVELOPE_KEYS = ("v", "kdf", "salt", "iv", "ct", "mac")
PLAINTEXT_KEYS = ("payload", "salt")

KEY_ENV = "SIH_DRAWER_KEY"
KEY_FILE_ENV = "SIH_DRAWER_KEY_FILE"
ROOT_ENV = "SIH_DRAWER_ROOT"

_HEX_RE = re.compile(r"[0-9a-fA-F]+")


# ── 小工具：hex／盐校验（坏形即拒，不猜） ───────────────────────────────────
def _hex_string(value, *, length: int, field: str) -> str:
    """验 value 为恰好 length 字节的 hex 串，返回小写规范化形。"""
    if not isinstance(value, str) or len(value) != length * 2:
        raise PageLedgerError(
            f"{field} 须为 {length * 2} 位 hex 串（实得 {value!r}）")
    if not _HEX_RE.fullmatch(value):
        raise PageLedgerError(f"{field} 不是合法 hex 串：{value!r}")
    return value.lower()


def _hex_blob(value, *, field: str, allow_empty: bool = False) -> str:
    """验 value 为任意偶数长度的 hex 串（密文等不定长载荷），返回小写规范化形。"""
    if not isinstance(value, str) or len(value) % 2:
        raise PageLedgerError(f"{field} 须为偶数位 hex 串（实得 {value!r}）")
    if not value and not allow_empty:
        raise PageLedgerError(f"{field} 不得为空")
    if not _HEX_RE.fullmatch(value):
        raise PageLedgerError(f"{field} 不是合法 hex 串：{value!r}")
    return value.lower()


def _commit_salt(salt) -> bytes:
    """承诺盐：None 时随机 32 字节；给了就必须恰为 32 字节 bytes。"""
    if salt is None:
        return os.urandom(COMMIT_SALT_BYTES)
    if isinstance(salt, (bytes, bytearray)) and len(bytes(salt)) == COMMIT_SALT_BYTES:
        return bytes(salt)
    raise PageLedgerError(
        f"承诺盐必须恰为 {COMMIT_SALT_BYTES} 字节 bytes（实得 {type(salt).__name__}"
        f"{'' if not isinstance(salt, (bytes, bytearray)) else f'，{len(salt)} 字节'}）")


def _canonical_payload(payload, *, field: str) -> str:
    if not isinstance(payload, dict):
        raise PageLedgerError(f"{field} 必须是 JSON 对象（实得 {type(payload).__name__}）")
    try:
        return canonical_json(payload)
    except (TypeError, ValueError) as exc:
        raise PageLedgerError(f"{field} 含不可规范化值：{exc}") from exc


# ── 一、加盐承诺 ───────────────────────────────────────────────────────────
def make_commitment(payload: dict, salt: bytes | None = None) -> tuple[str, str]:
    """算加盐承诺：返回（commitment, salt_hex）。

    cm = "cm:" + sha256(salt_hex + "\\n" + canonical_json(payload))；
    salt 缺省随机 32 字节；salt_hex 为小写 64 位 hex（复算承诺的公开输入之一）。
    """
    salt_raw = _commit_salt(salt)
    salt_hex = salt_raw.hex()
    text = salt_hex + "\n" + _canonical_payload(payload, field="承诺 payload")
    return "cm:" + hashlib.sha256(text.encode("utf-8")).hexdigest(), salt_hex


def verify_commitment(commitment: str, payload: dict, salt_hex: str) -> bool:
    """复算承诺：相符 True，不符 False；坏形（非 cm:<64hex>／盐非 64hex）抛 PageLedgerError。

    salt_hex 是承诺盐（32 字节的 64 位 hex），不是抽屉 KDF 盐。
    口径写死：坏形抛错（fail-closed，不把坏输入当「不符」静默吞掉）；形好但值不符返回 False。
    """
    if not isinstance(commitment, str) or not commitment.lower().startswith("cm:"):
        raise PageLedgerError(f"commitment 须形如 cm:<64hex>（实得 {commitment!r}）")
    expected_hex = _hex_string(commitment[3:], length=COMMIT_SALT_BYTES, field="commitment")
    expected = "cm:" + expected_hex
    salt_value = _hex_string(salt_hex, length=COMMIT_SALT_BYTES, field="承诺盐 salt_hex")
    recomputed, _ = make_commitment(payload, bytes.fromhex(salt_value))
    return hmac.compare_digest(commitment.lower(), recomputed)


# ── 二、加密抽屉 ───────────────────────────────────────────────────────────
class Drawer:
    """加密抽屉：`put` 落加密文件，`get` 验 MAC＋承诺后取回，`disclose` 选择性披露。

    抽屉根由调用方给；主钥 32 字节 bytes。每次 put 随机承诺盐（32B）与 KDF 盐（16B），
    同 payload 两次 put 得到不同 commitment／content_ref／密文（不可比对去重）。
    """

    def __init__(self, root: Path, key: bytes):
        if not isinstance(root, (str, os.PathLike)):
            raise PageLedgerError(f"抽屉根必须是路径（实得 {type(root).__name__}）")
        if not isinstance(key, (bytes, bytearray)) or len(bytes(key)) != KEY_BYTES:
            raise PageLedgerError(
                f"抽屉主钥必须恰为 {KEY_BYTES} 字节 bytes（实得 {type(key).__name__}"
                f"{'' if not isinstance(key, (bytes, bytearray)) else f'，{len(key)} 字节'}）")
        self.root = Path(root).expanduser()
        self._key = bytes(key)
        self._openssl = shutil.which("openssl")
        if not self._openssl:
            raise PageLedgerError("找不到 openssl CLI（AES-256-CTR 无处可跑，fail-closed）")
        try:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError as exc:
            raise PageLedgerError(f"抽屉根不可建／不可用（{self.root}）：{exc}") from exc
        if not self.root.is_dir():
            raise PageLedgerError(f"抽屉根不是目录：{self.root}")

    # ── 路径与派生 ─────────────────────────────────────────────────────────
    @staticmethod
    def _content_ref_hex(content_ref: str) -> str:
        """验 content_ref 形如 dr:<64hex>，返回小写 hex。"""
        if not isinstance(content_ref, str) or not content_ref.lower().startswith("dr:"):
            raise PageLedgerError(f"content_ref 须形如 dr:<64hex>（实得 {content_ref!r}）")
        return _hex_string(content_ref[3:], length=COMMIT_SALT_BYTES,
                           field="content_ref")

    def path_for(self, content_ref: str) -> Path:
        """抽屉文件路径：<root>/dr-<hex>.json.enc（hex 与 content_ref 同一 hex）。"""
        ref_hex = self._content_ref_hex(content_ref)
        return self.root / f"dr-{ref_hex}.json.enc"

    def _derive(self, kdf_salt: bytes) -> tuple[bytes, bytes]:
        """PBKDF2-HMAC-SHA256 100k，dklen=64 →（enc 32B, mac 32B）。"""
        if len(kdf_salt) != KDF_SALT_BYTES:
            raise PageLedgerError(f"KDF 盐必须恰为 {KDF_SALT_BYTES} 字节")
        dk = hashlib.pbkdf2_hmac(
            "sha256", self._key, kdf_salt, PBKDF2_ITERATIONS,
            dklen=KEY_BYTES * 2,
        )
        return dk[:KEY_BYTES], dk[KEY_BYTES:]

    def _openssl_ctr(self, data: bytes, enc_key: bytes, iv: bytes, *,
                     decrypt: bool) -> bytes:
        """AES-256-CTR 经 openssl CLI 加/解密；坏退出即红（不回退别的实现）。"""
        if len(enc_key) != KEY_BYTES or len(iv) != IV_BYTES:
            raise PageLedgerError("AES 密钥或 IV 长度不合（32B／16B）")
        cmd = [self._openssl, "enc"]
        if decrypt:
            cmd.append("-d")
        cmd += [
            "-aes-256-ctr", "-nosalt",
            "-K", enc_key.hex(), "-iv", iv.hex(),
        ]
        try:
            proc = subprocess.run(
                cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                check=False,
            )
        except OSError as exc:
            raise PageLedgerError(f"openssl 调用失败：{exc}") from exc
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", "replace").strip()
            raise PageLedgerError(
                f"openssl AES-256-CTR {'解密' if decrypt else '加密'}红"
                f"（退出码 {proc.returncode}）：{stderr}")
        return proc.stdout

    # ── 落盘／读盘 ─────────────────────────────────────────────────────────
    def _write_atomic(self, path: Path, data: bytes) -> None:
        """临时文件 fsync 后 os.replace；已存在且字节相同＝幂等，异字节＝拒覆盖。"""
        if path.exists():
            try:
                existing = path.read_bytes()
            except OSError as exc:
                raise PageLedgerError(f"抽屉文件不可读（{path}）：{exc}") from exc
            if existing == data:
                return
            raise PageLedgerError(
                f"抽屉文件已存在且字节不同（拒绝覆盖）：{path}")
        tmp = path.with_name(
            f".{path.name}.tmp-{os.getpid()}-{os.urandom(6).hex()}")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass
            raise
        # 目录条目落盘（尽力而为；失败不回滚已落文件，但不吞异常）。
        try:
            dir_fd = os.open(path.parent, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(dir_fd)
        except OSError:
            pass
        finally:
            os.close(dir_fd)

    def put(self, payload: dict) -> tuple[str, str]:
        """加密落抽屉：返回（commitment, content_ref）。

        每记录随机承诺盐 32B＋KDF 盐 16B＋IV 16B；明文＝canon({"payload","salt"})；
        封层六字段 `{v,kdf,salt,iv,ct,mac}`；MAC 覆盖其余五字段的 canonical_json。
        """
        _canonical_payload(payload, field="抽屉 payload")
        commit_salt = os.urandom(COMMIT_SALT_BYTES)
        commitment, commit_salt_hex = make_commitment(payload, commit_salt)
        content_ref = "dr:" + commitment[3:]
        kdf_salt = os.urandom(KDF_SALT_BYTES)
        iv = os.urandom(IV_BYTES)
        enc_key, mac_key = self._derive(kdf_salt)

        plaintext = canonical_json(
            {"payload": payload, "salt": commit_salt_hex}
        ).encode("utf-8")
        ciphertext = self._openssl_ctr(plaintext, enc_key, iv, decrypt=False)
        envelope = {
            "v": DRAWER_VERSION,
            "kdf": KDF_NAME,
            "salt": kdf_salt.hex(),
            "iv": iv.hex(),
            "ct": ciphertext.hex(),
        }
        envelope["mac"] = hmac.new(
            mac_key, canonical_json(envelope).encode("utf-8"), hashlib.sha256
        ).hexdigest()
        path = self.path_for(content_ref)
        self._write_atomic(path, canonical_json(envelope).encode("utf-8"))
        return commitment, content_ref

    def _load_verified(self, content_ref: str) -> dict:
        """读封层 → 验形 → 验 MAC → 解密 → 验承诺；任一步不合即 PageLedgerError。"""
        ref_hex = self._content_ref_hex(content_ref)
        expected_commitment = "cm:" + ref_hex
        path = self.root / f"dr-{ref_hex}.json.enc"
        try:
            raw = path.read_bytes()
        except FileNotFoundError as exc:
            raise PageLedgerError(f"抽屉文件不存在：{path}") from exc
        except OSError as exc:
            raise PageLedgerError(f"抽屉文件不可读（{path}）：{exc}") from exc

        try:
            envelope = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise PageLedgerError(f"抽屉文件不是合法 JSON（{path}）：{exc}") from exc
        if not isinstance(envelope, dict):
            raise PageLedgerError(f"抽屉封层必须是 JSON 对象（{path}）")
        if set(envelope) != set(ENVELOPE_KEYS):
            missing = [k for k in ENVELOPE_KEYS if k not in envelope]
            extra = sorted(str(k) for k in set(envelope) - set(ENVELOPE_KEYS))
            raise PageLedgerError(
                f"抽屉封层键面不合（{path}）：缺 {missing}；多 {extra}")
        if envelope["v"] != DRAWER_VERSION:
            raise PageLedgerError(f"抽屉版本越闭集（{path}）：{envelope['v']!r}")
        if envelope["kdf"] != KDF_NAME:
            raise PageLedgerError(f"抽屉 KDF 越闭集（{path}）：{envelope['kdf']!r}")
        kdf_salt_hex = _hex_string(envelope["salt"], length=KDF_SALT_BYTES,
                                   field="抽屉 KDF 盐")
        iv_hex = _hex_string(envelope["iv"], length=IV_BYTES, field="抽屉 IV")
        ct_hex = _hex_blob(envelope["ct"], field="抽屉密文")
        mac_hex = _hex_string(envelope["mac"], length=MAC_BYTES, field="抽屉 MAC")

        enc_key, mac_key = self._derive(bytes.fromhex(kdf_salt_hex))
        mac_input = canonical_json(
            {key: envelope[key] for key in ENVELOPE_KEYS if key != "mac"}
        ).encode("utf-8")
        computed = hmac.new(mac_key, mac_input, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac_hex, computed):
            raise PageLedgerError(
                f"抽屉 MAC 校验红（封层或密文被改；{path}）——拒绝解密")

        plaintext = self._openssl_ctr(
            bytes.fromhex(ct_hex), enc_key, bytes.fromhex(iv_hex), decrypt=True)
        try:
            body = json.loads(plaintext.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise PageLedgerError(f"抽屉明文不是合法 JSON（{path}）：{exc}") from exc
        if not isinstance(body, dict) or set(body) != set(PLAINTEXT_KEYS):
            raise PageLedgerError(
                f"抽屉明文键面不合（应恰为 {list(PLAINTEXT_KEYS)}；{path}）")
        payload = body["payload"]
        if not isinstance(payload, dict):
            raise PageLedgerError(f"抽屉明文 payload 不是对象（{path}）")
        commit_salt_hex = _hex_string(body["salt"], length=COMMIT_SALT_BYTES,
                                      field="抽屉承诺盐")

        recomputed, _ = make_commitment(payload, bytes.fromhex(commit_salt_hex))
        if not hmac.compare_digest(recomputed, expected_commitment):
            raise PageLedgerError(
                f"抽屉承诺校验红：解密文与 content_ref 不符（{path}）")
        return {
            "payload": payload,
            "salt_hex": commit_salt_hex,
            "commitment": expected_commitment,
        }

    def get(self, content_ref: str) -> dict:
        """取回 payload：先验 MAC、再解密、再验承诺；任何一步不合即红。"""
        return self._load_verified(content_ref)["payload"]

    def disclose(self, content_ref: str) -> dict:
        """选择性披露：返回 {payload, salt_hex, commitment}，供外部逐条复算承诺。"""
        return self._load_verified(content_ref)


# ── 钥装载（env 两条路；仅便利入口，核心接口仍是 Drawer(root, key)） ─────────
def _key_from_file(path_value: str) -> bytes:
    """从 0600 钥文件装载主钥：常规文件、非符号链接、权限恰 0600、内容恰一行 64 hex。"""
    path = Path(path_value).expanduser()
    try:
        st = path.lstat()
    except OSError as exc:
        raise PageLedgerError(f"钥文件不可用（{path}）：{exc}") from exc
    if stat.S_ISLNK(st.st_mode):
        raise PageLedgerError(f"钥文件不得是符号链接：{path}")
    if not stat.S_ISREG(st.st_mode):
        raise PageLedgerError(f"钥文件不是常规文件：{path}")
    if stat.S_IMODE(st.st_mode) != 0o600:
        raise PageLedgerError(
            f"钥文件权限须恰为 0600（实得 {oct(stat.S_IMODE(st.st_mode))}）：{path}")
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise PageLedgerError(f"钥文件不可读（{path}）：{exc}") from exc
    return bytes.fromhex(_hex_string(text, length=KEY_BYTES,
                                     field=f"钥文件 {path}"))


def load_key_from_env(environ=None) -> bytes:
    """从环境装载主钥：SIH_DRAWER_KEY（64 hex）与 SIH_DRAWER_KEY_FILE（0600）可并存。

    口径：只设一条即用该条；两条都设则必须内容相同（相同放行，不同 fail-closed 即拒）。
    钥文件须为常规文件、非符号链接、权限恰 0600、内容恰一行 64 hex；
    两条路都没有／坏形即 PageLedgerError（fail-closed，不生成临时钥）。
    """
    env = os.environ if environ is None else environ
    env_value = env.get(KEY_ENV)
    file_value = env.get(KEY_FILE_ENV)
    key_env = None
    key_file = None
    if isinstance(env_value, str) and env_value.strip():
        key_env = bytes.fromhex(_hex_string(env_value.strip(), length=KEY_BYTES,
                                            field=f"环境 {KEY_ENV}"))
    if isinstance(file_value, str) and file_value.strip():
        key_file = _key_from_file(file_value.strip())
    if key_env is not None and key_file is not None:
        if not hmac.compare_digest(key_env, key_file):
            raise PageLedgerError(
                f"{KEY_ENV} 与 {KEY_FILE_ENV} 同时设置但内容不同（fail-closed）")
        return key_env
    if key_env is not None:
        return key_env
    if key_file is not None:
        return key_file
    raise PageLedgerError(
        f"缺抽屉主钥（{KEY_ENV} 64 hex 或 {KEY_FILE_ENV} 0600 二者须有其一）")


def load_root_from_env(environ=None, default_root=None) -> Path:
    """从环境取抽屉根：SIH_DRAWER_ROOT 优先，否则用调用方给的 default_root。

    本件不内置默认路径（政策件 [page.drawer].default_root 由调用方读入后传入）；
    两条都没有即 PageLedgerError（fail-closed）。
    """
    env = os.environ if environ is None else environ
    value = env.get(ROOT_ENV)
    if isinstance(value, str) and value.strip():
        return Path(value.strip()).expanduser()
    if default_root is not None and str(default_root).strip():
        return Path(default_root).expanduser()
    raise PageLedgerError(
        f"缺抽屉根（{ROOT_ENV} 或 [page.drawer].default_root 须有其一）")
