"""渲染去向政策（批 68）：把「哪个 kind 渲染到哪个槽」写成数据件，加载即验。

为什么要这张表：装配（assemble）与渲染（render）之间此前**没有契约**——装配单上
有什么小节，全靠 `build_messages` 里的 if/else 逐个认识。批 17 的 `locator` 与
批 67 的 `memory` 是同一个洞的两次发作：小节的正文一直在装配单与账本里，渲染器
没读它，模型从头到尾没看见。

本件只做一件事：读 `runtime/agents/render_policy.toml`，返回
`{kind: {to, order, header, note}}`。`to` ∈ `system`／`user`／`user_prefix`／
`history`（消息槽）或 `channel`（该 kind 有专门通道，正文不进消息面）。
表里没声明的 kind → 渲染时失败关闭（`providers.RenderError`），不许静默丢。

失败关闭的口径与 `policy.load_agents` 一致：坏件即拒，不猜默认值。
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402

DEFAULT_PATH = boot.paths().join("runtime_config", "render_policy.toml")
ENV_PATH = "SIH_RENDER_POLICY"

#: 槽闭集。前四个是消息槽（正文必须逐字出现在最终 payload 里）；`channel` 是
#: 「这条 kind 已有专门送达通道」的显式登记（tool-def→tools 表、tool-result→逐条
#: history 消息、history→账上摘要），不进消息面——登记本身是数据，不是代码分支。
MESSAGE_SLOTS = ("system", "user", "user_prefix", "history")
SLOTS = MESSAGE_SLOTS + ("channel",)


class RenderPolicyError(Exception):
    """政策件读不了或不合口径（失败关闭）。"""


_CACHE: dict[str, tuple[int, dict[str, dict]]] = {}


def policy_path() -> Path:
    return Path(os.environ.get(ENV_PATH) or DEFAULT_PATH)


def load(path=None) -> dict[str, dict]:
    """读政策件 → `{kind: {kind, to, order, header, note}}`（按文件 mtime 缓存）。"""
    p = Path(path) if path is not None else policy_path()
    try:
        mtime = p.stat().st_mtime_ns
    except OSError as exc:
        raise RenderPolicyError(f"读不了渲染政策件 {p}：{exc}") from exc
    hit = _CACHE.get(str(p))
    if hit is not None and hit[0] == mtime:
        return hit[1]
    try:
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise RenderPolicyError(f"渲染政策件 {p} 解析失败：{exc}") from exc
    rows = doc.get("slot")
    if not isinstance(rows, list) or not rows:
        raise RenderPolicyError(f"渲染政策件 {p} 没有任何 [[slot]] 行")
    out: dict[str, dict] = {}
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise RenderPolicyError(f"{p} 第 {i + 1} 条 slot 不是表")
        kind = str(row.get("kind") or "").strip()
        if not kind:
            raise RenderPolicyError(f"{p} 第 {i + 1} 条 slot 缺 kind")
        to = str(row.get("to") or "").strip()
        if to not in SLOTS:
            raise RenderPolicyError(
                f"{p} 的 kind={kind!r} 指向未知槽 {to!r}（只认 {list(SLOTS)}）")
        if kind in out:
            raise RenderPolicyError(f"{p} 里 kind={kind!r} 声明了两次")
        order = row.get("order")
        if to in MESSAGE_SLOTS and not isinstance(order, int):
            raise RenderPolicyError(
                f"{p} 的 kind={kind!r} 渲染到 {to}，必须给整数 order")
        header = str(row.get("header") or "").strip()
        note = str(row.get("note") or "").strip()
        out[kind] = {"kind": kind, "to": to,
                     "order": int(order) if isinstance(order, int) else 0,
                     "header": header, "note": note}
    _CACHE[str(p)] = (mtime, out)
    return out
