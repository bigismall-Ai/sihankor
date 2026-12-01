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
    """宿主侧钥匙托管：持钥匙原文，签发短期资格，换钥匙只在宿主侧发生。"""

    keys: dict[str, str] = field(default_factory=dict)
    ttl_seconds: int = 300
    clock: object = None

    def __post_init__(self) -> None:
        self._keys = {str(k): str(v) for k, v in (self.keys or {}).items() if str(v or "")}
        self._ttl = int(self.ttl_seconds or 0)
        self._clock = self.clock or time.time
        self._caps: dict[str, dict] = {}
        self._audit: list[dict] = []

    # —— 面：钥匙只在宿主侧 ——
    def has(self, scope: str) -> bool:
        return bool(self._keys.get(str(scope or "")))

    def scopes(self) -> list[str]:
        return sorted(self._keys)

    def key_names(self) -> list[str]:
        return sorted(self._keys)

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
