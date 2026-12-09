"""审批认证（P0-1）——把「自称人名」变成「可验证身份」。

裁定原话：审批从「自称人名」变成「可验证身份」，执行前拒绝冒名签，
审计分子只认真实授权。

**判据住法源侧政策件**（core/law/approval-auth-policy.toml），本模块只求值：
版本／算法／覆盖字段／密钥环定位／nonce 派生／重放语义六样判据全部现读，
代码零闭集字面量。**缺件／坏件／缺段＝fail-closed**（装载即验不过时谁签都不算数）。

判据形状（`approval.granted` 载荷里的 `auth` 字段）：

    {
      "v": "hmac-sha256@1",      # 认证方案版本（policy [auth].version）
      "alg": "hmac-sha256",      # 签名算法（policy [auth].alg）
      "kid": "moc-2026",         # 密钥环里的钥匙号
      "owner": "moc",            # 钥匙登记的主人（`by` 的认证来源）
      "approval_id": "ap:…",     # 绑：批哪一件
      "action_hash": "…",        # 绑：批哪个动作（args 指纹）
      "nonce": "…",              # 绑：哪一节会话（开档确定性派生值）
      "receipt": "…",            # 回执号（同会话一次性，防重放）
      "issued_at": "…",          # 签发时刻（UTC ISO）
      "sig": "<hex>"             # HMAC-SHA256(secret, canonical_json(覆盖字段))
    }

信任边界（写在这里，别处不许私设）：
  * **授权根＝本地密钥环文件**（默认 `<仓根>/.sih/approval-keys.toml`，仓外、不入
    git、0600）。能读该文件者即视为授权人。防的是「冒名自报」「跨动作冒用」
    「跨会话冒用」「重放」，**不防**同用户下的恶意进程；要抗那个得走 OS 级密钥
    隔离（后续批）。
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

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
#: 政策件（法源侧判据面）——代码零闭集字面量，判据全从这里读。
ROOT = boot.repo_root(Path(__file__))
LAW = _PATHS.get("core_law")
POLICY_FILE = LAW / "approval-auth-policy.toml"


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
# 政策件装载即验（fail-closed：缺件／坏件／缺段一律拒载，不猜不降级）
# ---------------------------------------------------------------------------
def load_toml(path: Path) -> tuple[dict, str]:
    """读 TOML →（文档, 全文）。缺件／坏件＝拒载。"""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AuthError(f"件缺或读不了：{path}（{exc}）") from None
    try:
        return tomllib.loads(text), text
    except tomllib.TOMLDecodeError as exc:
        raise AuthError(f"件解析失败：{path}（{exc}）") from None


def _require(doc: dict, key: str, tag: str) -> str:
    value = str(doc.get(key) or "").strip()
    if not value:
        raise AuthError(f"{tag} 缺 {key}")
    return value


def validate_policy(doc: dict) -> list[str]:
    """政策件装载即验。返回问题清单（空＝合规）。"""
    problems: list[str] = []
    schema = doc.get("schema")
    if not isinstance(schema, dict):
        return ["[schema] 段缺"]
    _require(schema, "id", "[schema]")
    _require(schema, "ruling", "[schema]")
    _require(schema, "fingerprint_prefix", "[schema]")
    auth = doc.get("auth")
    if not isinstance(auth, dict):
        problems.append("[auth] 段缺（认证方案口径）")
    else:
        _require(auth, "version", "[auth]")
        _require(auth, "alg", "[auth]")
        fields = auth.get("covered_fields")
        if not isinstance(fields, list) or not fields:
            problems.append("[auth].covered_fields 缺（签名覆盖面闭集）")
        if not isinstance(auth.get("bindings"), list) or not auth.get("bindings"):
            problems.append("[auth].bindings 缺（绑定必查项闭集）")
    keyring = doc.get("keyring")
    if not isinstance(keyring, dict):
        problems.append("[keyring] 段缺（密钥环口径）")
    else:
        _require(keyring, "env", "[keyring]")
        _require(keyring, "file_name", "[keyring]")
        if not isinstance(keyring.get("search"), list) or not keyring.get("search"):
            problems.append("[keyring].search 缺（密钥环查找序）")
        try:
            if int(keyring.get("secret_min_bytes")) <= 0:
                problems.append("[keyring].secret_min_bytes 须为正整数")
        except (TypeError, ValueError):
            problems.append("[keyring].secret_min_bytes 缺或非数")
    nonce = doc.get("nonce")
    if not isinstance(nonce, dict):
        problems.append("[nonce] 段缺（会话绑派生口径）")
    else:
        if not isinstance(nonce.get("derive_fields"), list) \
                or not nonce.get("derive_fields"):
            problems.append("[nonce].derive_fields 缺（派生输入字段闭集）")
        _require(nonce, "algo", "[nonce]")
    replay = doc.get("replay")
    if not isinstance(replay, dict):
        problems.append("[replay] 段缺（重放语义）")
    else:
        _require(replay, "receipt_field", "[replay]")
    return problems


def load_policy(policy_path: Path | None = None) -> tuple[dict, str]:
    """装载政策件（装载即验）。不过即抛 AuthError（fail-closed）。"""
    p = Path(policy_path) if policy_path else POLICY_FILE
    doc, text = load_toml(p)
    problems = validate_policy(doc)
    if problems:
        raise AuthError("approval-auth-policy 装载即验失败：" + "；".join(problems))
    return doc, text


def policy(policy_path: Path | None = None) -> dict:
    """现读政策件（每次调用都读盘——判据不许缓存成代码里的常量）。"""
    doc, _ = load_policy(policy_path)
    return doc


def policy_version(policy_path: Path | None = None) -> str:
    """件指纹＝全文哈希＋件内声明的前缀（机器派生；代码不写字面量版本）。"""
    doc, text = load_policy(policy_path)
    prefix = str((doc.get("schema") or {}).get("fingerprint_prefix") or "")
    if not prefix:
        raise AuthError("件缺 [schema].fingerprint_prefix（指纹前缀由件自报）")
    return prefix + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# 政策件读数（便捷口——判据一律从政策件来，代码里不留字面量）
# ---------------------------------------------------------------------------
def auth_version(policy_path: Path | None = None) -> str:
    """认证方案版本（写进 auth 字段的 v）。"""
    return str(policy(policy_path)["auth"]["version"]).strip()


def auth_alg(policy_path: Path | None = None) -> str:
    """签名算法（写进 auth 字段的 alg）。"""
    return str(policy(policy_path)["auth"]["alg"]).strip()


def covered_fields(policy_path: Path | None = None) -> list[str]:
    """签名字段闭集（HMAC 覆盖哪些字段）。"""
    return [str(f) for f in policy(policy_path)["auth"]["covered_fields"]]


def keyring_env(policy_path: Path | None = None) -> str:
    """密钥环位置的环境变量名。"""
    return str(policy(policy_path)["keyring"]["env"]).strip()


def keyring_name(policy_path: Path | None = None) -> str:
    """密钥环文件名。"""
    return str(policy(policy_path)["keyring"]["file_name"]).strip()


def nonce_derive_fields(policy_path: Path | None = None) -> list[str]:
    """nonce 派生的输入字段（顺序固定）。"""
    return [str(f) for f in policy(policy_path)["nonce"]["derive_fields"]]


def replay_receipt_field(policy_path: Path | None = None) -> str:
    """回执字段名（auth 字段里的那一个）。"""
    return str(policy(policy_path)["replay"]["receipt_field"]).strip()


def derive_nonce(values: dict, policy_path: Path | None = None) -> str:
    """按政策件 [nonce] 派生会话绑（**确定性**，不是随机数）。

    派生输入字段与算法都从政策件读，代码零字面量。
    """
    pol = policy(policy_path)
    fields = [str(f) for f in pol["nonce"]["derive_fields"]]
    algo = str(pol["nonce"]["algo"]).strip()
    payload = {f: values.get(f, "") for f in fields}
    if algo == "sha16":
        return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()[:16]
    raise AuthError(f"[nonce].algo 不认识：{algo}")


# ---------------------------------------------------------------------------
# 密钥环（授权根）
# ---------------------------------------------------------------------------
def repo_root() -> Path:
    """仓根＝本件上溯两级（runtime/sihruntime/ → 仓根）。"""
    return ROOT


def default_keyring_path(policy_path: Path | None = None) -> Path:
    """密钥环默认位置：环境变量 > 政策件 [keyring].search 查找序。

    查找序每项形如 `<锚>:<子目录>`：`repo`＝仓根，`home`＝家目录。
    """
    pol = policy(policy_path)
    env_name = str(pol["keyring"]["env"]).strip()
    env = str(os.environ.get(env_name, "") or "").strip()
    if env:
        return Path(env).expanduser()
    name = str(pol["keyring"]["file_name"]).strip()
    search = [str(i) for i in pol["keyring"]["search"]]
    for item in search:
        anchor, _, sub = item.partition(":")
        base = repo_root() if anchor == "repo" else (
            Path.home() if anchor == "home" else None)
        if base is None:
            continue
        candidate = base / sub / name
        if candidate.exists():
            return candidate
    anchor, _, sub = search[0].partition(":")
    base = repo_root() if anchor == "repo" else Path.home()
    return base / sub / name


def resolve_keyring_path(keyring_path: str | Path | None = None,
                         policy_path: Path | None = None) -> Path:
    """显式钥匙环路径优先，其余走政策件的默认位置。"""
    if keyring_path:
        return Path(keyring_path).expanduser()
    return default_keyring_path(policy_path)


def load_keyring(keyring_path: str | Path | None = None,
                 policy_path: Path | None = None) -> dict[str, KeyEntry]:
    """读密钥环；缺件／坏件＝空册（fail-closed：谁签都不算）。"""
    pol = policy(policy_path)
    p = resolve_keyring_path(keyring_path, policy_path)
    try:
        raw = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    fields = [str(f) for f in pol["keyring"].get("entry_fields") or
              ("kid", "owner", "secret")]
    min_bytes = int(pol["keyring"]["secret_min_bytes"])
    out: dict[str, KeyEntry] = {}
    for row in raw.get("key", []) or []:
        if not isinstance(row, dict):
            continue
        kid = str(row.get(fields[0], "") or "").strip()
        owner = str(row.get(fields[1], "") or "").strip()
        secret = str(row.get(fields[2], "") or "").strip()
        if not kid or not owner or not secret:
            continue
        try:
            raw_bytes = bytes.fromhex(secret)
        except ValueError:
            continue
        if len(raw_bytes) < min_bytes:
            continue
        out[kid] = KeyEntry(kid=kid, owner=owner, secret=raw_bytes)
    return out


def save_keyring(keyring_path: str | Path | None, entries: list[KeyEntry],
                 policy_path: Path | None = None) -> Path:
    """写密钥环（权限照政策件 [keyring].file_mode；秘密只落仓外文件）。"""
    pol = policy(policy_path)
    p = resolve_keyring_path(keyring_path, policy_path)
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
        os.chmod(p, int(str(pol["keyring"]["file_mode"]), 8))
    except (OSError, ValueError):
        pass
    return p


def new_key(owner: str, kid: str | None = None,
            keyring_path: str | Path | None = None,
            policy_path: Path | None = None) -> tuple[KeyEntry, Path]:
    """新开一把钥匙（写进密钥环）。返回（钥匙, 密钥环路径）。"""
    policy(policy_path)
    owner = str(owner or "").strip()
    if not owner:
        raise AuthError("钥匙必须记名（owner 不得为空）")
    p = resolve_keyring_path(keyring_path, policy_path)
    entries = list(load_keyring(p, policy_path).values())
    kid = str(kid or "").strip() or (owner + "-" + secrets.token_hex(3))
    if any(e.kid == kid for e in entries):
        raise AuthError(f"钥匙号已存在：{kid}")
    entry = KeyEntry(kid=kid, owner=owner, secret=secrets.token_bytes(32))
    entries.append(entry)
    save_keyring(p, entries, policy_path)
    return entry, p


# ---------------------------------------------------------------------------
# 签发与验签
# ---------------------------------------------------------------------------
def _covered_payload(auth: dict, fields: list[str]) -> dict:
    return {k: auth.get(k) for k in fields}


def signature(secret: bytes, auth: dict, fields: list[str] | None = None) -> str:
    """HMAC-SHA256(secret, canonical_json(覆盖字段)) → hex。"""
    fields = fields if fields is not None else covered_fields()
    mac = hmac.new(secret, canonical_json(_covered_payload(auth, fields))
                   .encode("utf-8"), hashlib.sha256)
    return mac.hexdigest()


def make_auth(*, approval_id: str, action_hash: str, nonce: str, owner: str,
              kid: str, secret: bytes, receipt: str | None = None,
              issued_at: str | None = None,
              policy_path: Path | None = None) -> dict:
    """铸一枚认证回执（`by` 的来源）。`secret` 只在铸的时候用一次，不落回执。"""
    pol = policy(policy_path)
    fields = [str(f) for f in pol["auth"]["covered_fields"]]
    receipt_field = str(pol["replay"]["receipt_field"])
    auth = {
        "v": str(pol["auth"]["version"]),
        "alg": str(pol["auth"]["alg"]),
        "kid": str(kid),
        "owner": str(owner),
        "approval_id": str(approval_id),
        "action_hash": str(action_hash),
        "nonce": str(nonce or ""),
        receipt_field: str(receipt or secrets.token_hex(8)),
        "issued_at": str(issued_at or datetime.now(timezone.utc)
                         .replace(microsecond=0).isoformat().replace("+00:00", "Z")),
    }
    auth["sig"] = signature(secret, auth, fields)
    return auth


def verify_auth(auth, *, approval_id: str, action_hash: str, nonce: str = "",
                by: str = "", keyring: dict[str, KeyEntry] | None = None,
                policy_path: Path | None = None) -> tuple[bool, str]:
    """验一枚认证回执。返回（过不过, 人读原因）。

    查六道：政策件装载（缺件／坏件＝不过）→ 形状 → 钥匙在册 → 主人对得上 `by`
    → 签名对 → 绑定（批哪一件／哪个动作／哪一节会话）。
    """
    try:
        pol = policy(policy_path)
    except AuthError as exc:
        return False, f"政策件装载即验失败（fail-closed）：{exc}"
    fields = [str(f) for f in pol["auth"]["covered_fields"]]
    bindings = [str(b) for b in pol["auth"].get("bindings") or
                ("approval_id", "action_hash", "nonce")]
    owner_must_match = bool(pol["auth"].get("owner_must_match_by", True))
    if not isinstance(auth, dict) or not auth:
        return False, "缺认证（auth 为空）——自称人名不算批准"
    if str(auth.get("v", "")) != str(pol["auth"]["version"]):
        return False, f"认证方案版本不认识：{auth.get('v')!r}"
    if str(auth.get("alg", "")) != str(pol["auth"]["alg"]):
        return False, f"认证算法不认识：{auth.get('alg')!r}"
    for key in fields:
        if key not in auth:
            return False, f"认证字段缺：{key}"
    kid = str(auth.get("kid", ""))
    ring = keyring if keyring is not None else load_keyring(
        policy_path=policy_path)
    entry = ring.get(kid)
    if entry is None:
        return False, f"钥匙不在册：{kid}"
    owner = str(auth.get("owner", ""))
    if owner != entry.owner:
        return False, f"认证主人与钥匙登记不符：{owner} ≠ {entry.owner}"
    if owner_must_match and by and owner != str(by):
        return False, f"认证主人与落款人不符：{owner} ≠ {by}"
    expect = signature(entry.secret, auth, fields)
    if not hmac.compare_digest(str(auth.get("sig", "")), expect):
        return False, "签名对不上（认证件被改过或不是这把钥匙签的）"
    if "approval_id" in bindings \
            and str(auth.get("approval_id", "")) != str(approval_id):
        return False, (f"认证绑的是另一件（{auth.get('approval_id')} ≠ "
                       f"{approval_id}）——跨动作冒用")
    if "action_hash" in bindings \
            and str(auth.get("action_hash", "")) != str(action_hash):
        return False, (f"认证绑的是另一个动作（{auth.get('action_hash')} ≠ "
                       f"{action_hash}）——跨动作冒用")
    if "nonce" in bindings and str(auth.get("nonce", "")) != str(nonce or ""):
        return False, "认证绑的是另一节会话——跨会话冒用"
    return True, "认证通过"


def replay_guard(ledger, auth, policy_path: Path | None = None) -> tuple[bool, str]:
    """按政策件 [replay] 判重放。返回（过不过, 人读原因）。

    口径全从政策件读：回执字段名、作用域、一次性开关。**作用域未实现即拒**
    （fail-closed：口径读不懂不许按「不重放」放行）。
    """
    pol = policy(policy_path)
    rp = pol.get("replay") or {}
    scope = str(rp.get("scope", "") or "").strip()
    if scope != "session":
        return False, f"[replay].scope={scope!r} 本件未实现该口径（fail-closed）"
    if not bool(rp.get("one_time", True)):
        return True, "回执不设一次性（政策件如此）"
    field = str(rp.get("receipt_field", "") or "")
    receipt = str((auth or {}).get(field, "") or "")
    if not receipt:
        return False, f"认证件缺回执字段（{field}）"
    for ev in getattr(ledger, "events", []) or []:
        if ev.get("type") != "approval.granted":
            continue
        used = ((ev.get("payload") or {}).get("auth") or {}).get(field)
        if used and str(used) == receipt:
            return False, f"认证回执已用过（重放）：{receipt}"
    return True, "回执未用过"


# ---------------------------------------------------------------------------
# 账上取绑定（签发面用）
# ---------------------------------------------------------------------------
def session_nonce(ledger) -> str:
    """会话 nonce（开档时落账；老会话没有＝空串）。"""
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
                 kid: str | None = None,
                 policy_path: Path | None = None) -> dict:
    """给一件待批事项铸认证回执（人签面的入口）。"""
    binding = pending_binding(ledger, approval_id)
    ring = keyring if keyring is not None else load_keyring(
        policy_path=policy_path)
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
                     secret=entry.secret, policy_path=policy_path)
