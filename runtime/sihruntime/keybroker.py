"""钥匙托管（key broker）——P0-3 秘密边界：**代理进程只拿短期调用资格，不拿钥匙原文**。

设计（信任边界）：
  · 钥匙原文只住在**宿主持有面**（网关／broker 进程内存）；代理侧（工区、代理进程
    环境、工具入参）永远看不到钥匙原文——只拿到一枚**短期调用资格**（capability）。
  · 资格＝不透明随机令牌＋过期时刻＋范围（scope＝provider 名）＋签发者；令牌本身
    **不含任何钥匙材料**，也不可反解（单向随机的凭据，不是钥匙的编码）。
  · 宿主侧调用 provider 时才用资格换钥匙（`resolve`）：换出的钥匙只在请求头里
    活一瞬间，不落账、不落物件库、不回代理侧。

生命周期：签发（issue）→ 使用（resolve，校验过期/撤销/范围）→ 过期或撤销。
  · TTL 现读（默认 300 秒；taskbook 政策件可配）。
  · 过期＝自动失效；撤销＝显式作废（`revoke`），两者都让 `resolve` 抛错。

审计：只记动作（签发/取用/撤销）、actor、scope、令牌指纹（sha16）、过期时刻——
  **绝不记钥匙原文、绝不记完整令牌**（铁律五）。

fail-closed：broker 不在场（未装／未配钥匙）、资格过期、资格撤销、范围不符——
  一律抛 `BrokerError`，由调用方（网关）转成拒绝；**不回退裸读、不回退 env 直取**。
"""
from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass, field

__all__ = ["BrokerError", "Capability", "KeyBroker"]


class BrokerError(Exception):
    """broker 不在场／资格无效／资格过期／资格撤销／范围不符——一律拒（fail-closed）。"""


@dataclass(frozen=True)
class Capability:
    """短期调用资格：令牌＋范围＋签发/过期时刻。**不含钥匙材料**。"""

    token: str
    actor: str
    scope: str
    issued_at: float
    expires_at: float
    ttl_seconds: int = 0

    def expired(self, now: float | None = None) -> bool:
        now = time.time() if now is None else float(now)
        return now >= float(self.expires_at)

    def public(self) -> dict:
        """给代理侧看的自述：只有令牌与时刻，**没有钥匙**。"""
        return {"token": self.token, "actor": self.actor, "scope": self.scope,
                "issued_at": self.issued_at, "expires_at": self.expires_at,
                "ttl_seconds": self.ttl_seconds}


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass
class KeyBroker:
    """宿主侧钥匙托管：持钥匙原文，签发短期资格，换钥匙只在宿主侧发生。

    两种取用面（信任边界）：
      · `host_key(scope)`——**宿主进程**（引擎／网关／跑批器）直取。宿主是持钥面，
        它的内存里本来就该有钥匙；模型侧拿不到这个方法。
      · `resolve(token, scope)`——**代理侧**凭短期资格换。令牌不透明、带 TTL、
        过期/撤销即拒；换出的钥匙只在宿主请求头里活一瞬间。
    """

    keys: dict[str, str] = field(default_factory=dict)
    ttl_seconds: int = 300
    clock: object = None
    sources: dict[str, str] = field(default_factory=dict)
    loader: object = None

    def __post_init__(self) -> None:
        self._keys = {str(k): str(v) for k, v in (self.keys or {}).items() if str(v or "")}
        self._sources = {str(k): str(v) for k, v in (self.sources or {}).items()}
        self._ttl = int(self.ttl_seconds or 0)
        self._clock = self.clock or time.time
        self._caps: dict[str, dict] = {}
        self._audit: list[dict] = []
        self._loaded = False
        self._loader = self.loader

    # —— 宿主侧装载（懒装一次）——
    def _ensure_loaded(self) -> None:
        """装载器在**首次取钥**时跑一次（宿主侧读 env／接入件 → 钥匙进内存）。

        懒装的意义：环境变量在进程启动后仍可能被改（跑批面按题注入 env 补丁），
        取钥时现读＝与旧路逐字同口径；钥匙仍只在 broker 内存里。
        """
        if self._loaded:
            return
        self._loaded = True
        loader = self._loader
        if loader is None:
            return
        try:
            table = loader() or {}
        except Exception:      # noqa: BLE001——装载失败＝钥匙面缺席（fail-closed），不崩
            return
        for scope, value in table.items():
            if isinstance(value, (tuple, list)) and len(value) >= 2:
                key, source = str(value[0] or ""), str(value[1] or "env")
            else:
                key, source = str(value or ""), "env"
            self.import_key(scope, key, source=source)

    # —— 面：钥匙只在宿主侧 ——
    def has(self, scope: str) -> bool:
        self._ensure_loaded()
        return bool(self._keys.get(str(scope or "")))

    def scopes(self) -> list[str]:
        self._ensure_loaded()
        return sorted(self._keys)

    def key_names(self) -> list[str]:
        self._ensure_loaded()
        return sorted(self._keys)

    def import_key(self, scope: str, key: str, source: str = "env") -> None:
        """宿主侧装载一把钥匙（进 broker 内存）。来源名照 key_sources 闭集。"""
        if not str(key or ""):
            return
        self._keys[str(scope)] = str(key)
        self._sources[str(scope)] = str(source or "env")

    def key_source(self, scope: str) -> str:
        """钥匙来源名（env／access-file／absent）——法源闭集，不自造第四值。"""
        self._ensure_loaded()
        if not self.has(scope):
            return "absent"
        return str(self._sources.get(str(scope)) or "env")

    def host_key(self, scope: str) -> str:
        """宿主侧直取钥匙（模型侧无此门）。不在场＝抛错（fail-closed，不回退裸读）。"""
        self._ensure_loaded()
        key = self._keys.get(str(scope or ""))
        if not key:
            raise BrokerError(f"钥匙面不在场：{scope}（不回退 env 直取）")
        return key

    def host_key_with_source(self, scope: str) -> tuple[str, str]:
        """宿主侧直取（钥匙, 来源名）。"""
        return self.host_key(scope), self.key_source(scope)

    # —— 签发 ——
    def issue(self, actor: str, scope: str, ttl_seconds: int | None = None) -> Capability:
        """签发短期资格。令牌不透明、不含钥匙；TTL 到点自动失效。"""
        if not self._keys:
            raise BrokerError("broker 不在场（无钥匙面）——不发资格（fail-closed）")
        scope = str(scope or "")
        if not scope:
            raise BrokerError("签发资格缺范围（scope）")
        if not self.has(scope):
            raise BrokerError(f"签发资格的范围不在场：{scope}")
        ttl = int(ttl_seconds if ttl_seconds is not None else self._ttl)
        if ttl <= 0:
            raise BrokerError("资格 TTL 非法（须 > 0）")
        now = float(self._clock())
        token = secrets.token_urlsafe(24)
        cap = Capability(token=token, actor=str(actor), scope=scope,
                         issued_at=now, expires_at=now + ttl, ttl_seconds=ttl)
        self._caps[token] = {"cap": cap, "revoked": False, "reason": ""}
        self._log("issue", cap)
        return cap

    # —— 取用（只在宿主侧发生）——
    def resolve(self, token: str, scope: str | None = None) -> str:
        """资格 → 钥匙原文。**只给宿主侧调用方**；过期/撤销/未知/范围不符＝抛错。"""
        rec = self._caps.get(str(token or ""))
        if rec is None:
            raise BrokerError("资格不在场（未知令牌）——拒绝")
        cap: Capability = rec["cap"]
        if rec.get("revoked"):
            raise BrokerError(f"资格已撤销（{rec.get('reason') or '未注明'}）——拒绝")
        if cap.expired(float(self._clock())):
            raise BrokerError("资格已过期——拒绝")
        if scope is not None and str(scope) != cap.scope:
            raise BrokerError("资格范围不符——拒绝")
        key = self._keys.get(cap.scope)
        if not key:
            raise BrokerError("broker 钥匙面不在场——拒绝（不回退裸读）")
        self._log("resolve", cap)
        return key

    def peek(self, token: str) -> Capability | None:
        rec = self._caps.get(str(token or ""))
        return rec["cap"] if rec else None

    def revoke(self, token: str, reason: str = "") -> bool:
        """显式撤销资格（人签停用、泄漏止损）。返回是否命中。"""
        rec = self._caps.get(str(token or ""))
        if rec is None:
            return False
        rec["revoked"] = True
        rec["reason"] = str(reason or "")
        self._log("revoke", rec["cap"], reason=rec["reason"])
        return True

    # —— 审计（无钥匙材料、无完整令牌）——
    def _log(self, action: str, cap: Capability, reason: str = "") -> None:
        self._audit.append({
            "action": str(action), "actor": str(cap.actor), "scope": str(cap.scope),
            "token_sha16": _sha16(str(cap.token)),
            "expires_at": float(cap.expires_at),
            "reason": str(reason or ""),
        })

    def audit(self) -> list[dict]:
        return [dict(row) for row in self._audit]

    def expiry(self, token: str) -> float | None:
        rec = self._caps.get(str(token or ""))
        return float(rec["cap"].expires_at) if rec else None
