"""审批认证（P0-1）——把「自称人名」变成「可验证身份」。

裁定原话：审批从「自称人名」变成「可验证身份」，执行前拒绝冒名签，
审计分子只认真实授权。

判据形状（`approval.granted` 载荷里的 `auth` 字段）：

    {
      "v": "hmac-sha256@1",      # 认证方案版本
      "alg": "hmac-sha256",      # 签名算法
      "kid": "moc-2026",         # 密钥环里的钥匙号
      "owner": "moc",            # 钥匙登记的主人（`by` 的认证来源）
      "approval_id": "ap:…",     # 绑：批哪一件
      "action_hash": "…",        # 绑定：批哪个动作（args 指纹）
      "nonce": "…",              # 绑定：哪一节会话（开档随机数）
      "receipt": "…",            # 回执号（同会话一次性，防重放）
      "issued_at": "…",          # 签发时刻（UTC ISO）
      "sig": "<hex>"             # HMAC-SHA256(secret, canonical_json(除 sig 外全部字段))
    }

信任边界（写在这里，别处不许私设）：
  * **授权根＝本地密钥环文件**（默认 `<仓根>/.sih/approval-keys.toml`，仓外、不入
    git、0600）。能读该文件者即视为授权人。防的是「冒名自报」「跨动作冒用」
    「重放」，**不防**同用户下的恶意进程；要抗那个得走 OS 级密钥隔离（后续批）。
  * 密钥**永不进 git**：`.sih/` 已在 .gitignore 里；`keygen` 只写仓外文件。
  * 审计面（exec_audit）用同一把钥匙**离线验签**——不联网、不调模型。

旧账迁移：开档时没有 `approval_auth` 标记的会话（＝本件之前开的）按旧口径读，
不追溯重分类（见 exec_audit.py）。
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .canon import canonical_json

#: 认证方案版本（写进账上，验签先对版本）。
AUTH_VERSION = "hmac-sha256@1"
#: 签名算法名。
AUTH_ALG = "hmac-sha256"
#: 密钥环路径环境变量（覆盖默认位置；测试与多仓并行用）。
KEYRING_ENV = "SIH_APPROVAL_KEYRING"
#: 密钥环文件名（默认落在仓根 `.sih/` 下——已 gitignore，不入 git）。
KEYRING_NAME = "approval-keys.toml"

#: 签名覆盖的字段闭集（`sig` 本身除外）。
COVERED_FIELDS = ("v", "alg", "kid", "owner", "approval_id", "action_hash",
                  "nonce", "receipt", "issued_at")


class AuthError(Exception):
    """认证不过（人读一句＋机器判的失败类）。"""


@dataclass(frozen=True)
class KeyEntry:
    """密钥环里的一把钥匙：号、主人、秘密。"""

    kid: str
    owner: str
    secret: bytes

    def public_row(self) -> dict:
        """不含秘密的公开行（写报告／自报用）。"""
        return {"kid": self.kid, "owner": self.owner,
                "secret_fp": hmac.new(b"sih-approval-fp", self.secret,
                                     hashlib.sha256).hexdigest()[:16]}


# ---------------------------------------------------------------------------
# 密钥环（授权根）
# ---------------------------------------------------------------------------
def repo_root() -> Path:
    """仓根＝本件上溯两级（runtime/sihruntime/ → 仓根）。"""
    return Path(__file__).resolve().parents[2]


def default_keyring_path() -> Path:
    """密钥环默认位置：环境变量 > 仓根 `.sih/` > 家目录 `.sih/`。"""
    env = str(os.environ.get(KEYRING_ENV, "") or "").strip()
    if env:
        return Path(env).expanduser()
    repo = repo_root() / ".sih" / KEYRING_NAME
    if repo.exists():
        return repo
    home = Path.home() / ".sih" / KEYRING_NAME
    if home.exists():
        return home
    return repo


def resolve_keyring_path(path: str | Path | None = None) -> Path:
    """显式路径优先，其余走默认位置。"""
    if path:
        return Path(path).expanduser()
    return default_keyring_path()


def load_keyring(path: str | Path | None = None) -> dict[str, KeyEntry]:
    """读密钥环；缺件／坏件＝空册（fail-closed：谁签都不算数）。

    格式（TOML）：
        [[key]]
        kid = "moc-2026"
        owner = "moc"
        secret = "<64 位十六进制>"
    """
    p = resolve_keyring_path(path)
    try:
        raw = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    out: dict[str, KeyEntry] = {}
    for row in raw.get("key", []) or []:
        if not isinstance(row, dict):
            continue
        kid = str(row.get("kid", "") or "").strip()
        owner = str(row.get("owner", "") or "").strip()
        secret = str(row.get("secret", "") or "").strip()
        if not kid or not owner or not secret:
            continue
        try:
            raw_bytes = bytes.fromhex(secret)
        except ValueError:
            continue
        if len(raw_bytes) < 16:
            continue
        out[kid] = KeyEntry(kid=kid, owner=owner, secret=raw_bytes)
    return out


def save_keyring(path: str | Path | None, entries: list[KeyEntry]) -> Path:
    """写密钥环（0600；父目录自动建）。秘密只落仓外文件。"""
    p = resolve_keyring_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# 审批认证密钥环（P0-1）——本地授权根。",
             "# 本件在仓外（.sih/ 已 gitignore）：**绝不进 git**。",
             "# 格式：[[key]] kid／owner／secret（hex）。",
             ""]
    for e in entries:
        lines += ["[[key]]", f'kid = "{e.kid}"', f'owner = "{e.owner}"',
                  f'secret = "{e.secret.hex()}"', ""]
    p.write_text("\n".join(lines), encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return p


def new_key(owner: str, kid: str | None = None,
            path: str | Path | None = None) -> tuple[KeyEntry, Path]:
    """新开一把钥匙（写进密钥环）。返回（钥匙, 密钥环路径）。"""
    owner = str(owner or "").strip()
    if not owner:
        raise AuthError("钥匙必须记名（owner 不得为空）")
    p = resolve_keyring_path(path)
    entries = list(load_keyring(p).values())
    kid = str(kid or "").strip() or (owner + "-" + secrets.token_hex(3))
    if any(e.kid == kid for e in entries):
        raise AuthError(f"钥匙号已存在：{kid}")
    entry = KeyEntry(kid=kid, owner=owner, secret=secrets.token_bytes(32))
    entries.append(entry)
    save_keyring(p, entries)
    return entry, p


# ---------------------------------------------------------------------------
# 签发与验签
# ---------------------------------------------------------------------------
def _covered_payload(auth: dict) -> dict:
    return {k: auth.get(k) for k in COVERED_FIELDS}


def signature(secret: bytes, auth: dict) -> str:
    """HMAC-SHA256(secret, canonical_json(覆盖字段)) → hex。"""
    mac = hmac.new(secret, canonical_json(_covered_payload(auth)).encode("utf-8"),
                   hashlib.sha256)
    return mac.hexdigest()


def make_auth(*, approval_id: str, action_hash: str, nonce: str, owner: str,
              kid: str, secret: bytes, receipt: str | None = None,
              issued_at: str | None = None) -> dict:
    """铸一枚认证回执（`by` 的来源）。`secret` 只在铸的时候用一次，不落回执。"""
    auth = {
        "v": AUTH_VERSION,
        "alg": AUTH_ALG,
        "kid": str(kid),
        "owner": str(owner),
        "approval_id": str(approval_id),
        "action_hash": str(action_hash),
        "nonce": str(nonce or ""),
        "receipt": str(receipt or secrets.token_hex(8)),
        "issued_at": str(issued_at or datetime.now(timezone.utc)
                         .replace(microsecond=0).isoformat().replace("+00:00", "Z")),
    }
    auth["sig"] = signature(secret, auth)
    return auth


def verify_auth(auth, *, approval_id: str, action_hash: str, nonce: str = "",
                by: str = "", keyring: dict[str, KeyEntry] | None = None) -> tuple[bool, str]:
    """验一枚认证回执。返回（过不过, 人读原因）。

    查六道：形状 → 钥匙在册 → 主人对得上 `by` → 签名对 →
    绑定（批哪一件／哪个动作／哪一节会话）→ 回执没被用过（防重放在调用面）。
    """
    if not isinstance(auth, dict) or not auth:
        return False, "缺认证（auth 为空）——自称人名不算批准"
    if str(auth.get("v", "")) != AUTH_VERSION:
        return False, f"认证方案版本不认识：{auth.get('v')!r}"
    if str(auth.get("alg", "")) != AUTH_ALG:
        return False, f"认证算法不认识：{auth.get('alg')!r}"
    for key in COVERED_FIELDS:
        if key not in auth:
            return False, f"认证字段缺：{key}"
    kid = str(auth.get("kid", ""))
    ring = keyring if keyring is not None else load_keyring()
    entry = ring.get(kid)
    if entry is None:
        return False, f"钥匙不在册：{kid}"
    owner = str(auth.get("owner", ""))
    if owner != entry.owner:
        return False, f"认证主人与钥匙登记不符：{owner} ≠ {entry.owner}"
    if by and owner != str(by):
        return False, f"认证主人与落款人不符：{owner} ≠ {by}"
    expect = signature(entry.secret, auth)
    if not hmac.compare_digest(str(auth.get("sig", "")), expect):
        return False, "签名对不上（认证件被改过或不是这把钥匙签的）"
    if str(auth.get("approval_id", "")) != str(approval_id):
        return False, (f"认证绑的是另一件（{auth.get('approval_id')} ≠ "
                       f"{approval_id}）——跨动作冒用")
    if str(auth.get("action_hash", "")) != str(action_hash):
        return False, (f"认证绑的是另一个动作（{auth.get('action_hash')} ≠ "
                       f"{action_hash}）——跨动作冒用")
    if str(auth.get("nonce", "")) != str(nonce or ""):
        return False, "认证绑的是另一节会话——跨会话冒用"
    return True, "认证通过"


# ---------------------------------------------------------------------------
# 账上取绑定（签发面用）
# ---------------------------------------------------------------------------
def session_nonce(ledger) -> str:
    """会话随机数（开档时落账；老会话没有＝空串）。"""
    for ev in getattr(ledger, "events", []) or []:
        if ev.get("type") == "session.opened":
            return str((ev.get("payload") or {}).get("approval_nonce", "") or "")
    return ""


def pending_binding(ledger, approval_id: str) -> dict:
    """从账上取这一件的绑定（approval_id／action_hash／nonce）。

    只认账上真有的 `approval.requested`（与网关判待批同源）——签发面不猜。
    """
    want = str(approval_id)
    hit = None
    for ev in getattr(ledger, "events", []) or []:
        if ev.get("type") != "approval.requested":
            continue
        p = ev.get("payload") or {}
        if str(p.get("approval_id", "")) == want:
            hit = p
    if hit is None:
        raise AuthError(f"账上没有这件待批：{approval_id}")
    return {"approval_id": want,
            "action_hash": str(hit.get("action_hash", "") or ""),
            "nonce": session_nonce(ledger)}


def sign_pending(ledger, approval_id: str, by: str,
                 keyring: dict[str, KeyEntry] | None = None,
                 kid: str | None = None) -> dict:
    """给一件待批事项铸认证回执（人签面的入口）。"""
    binding = pending_binding(ledger, approval_id)
    ring = keyring if keyring is not None else load_keyring()
    owner = str(by or "").strip()
    picks = [e for e in ring.values() if e.owner == owner]
    if kid:
        picks = [e for e in picks if e.kid == str(kid)]
    if not picks:
        raise AuthError(f"密钥环里没有主人「{owner}」的钥匙")
    entry = sorted(picks, key=lambda e: e.kid)[0]
    return make_auth(approval_id=binding["approval_id"],
                     action_hash=binding["action_hash"],
                     nonce=binding["nonce"], owner=entry.owner, kid=entry.kid,
                     secret=entry.secret)
