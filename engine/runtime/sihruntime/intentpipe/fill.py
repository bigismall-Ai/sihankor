"""填卡：调模型端口（provider）把一张卡答成严格 JSON；截断重试一次。

调用面只有一件：`fill_card(card, provider=..., transport=...)` →
`{"text", "tokens", "truncated", "attempts", "stop_reason"}`。

口径（M0 重编排 §二／本仓纪律）：
  - **本组件不带输出上限**（2026-11-25 用户裁定）：「我们引擎不设关于模型本身输出
    的 max tokens 的限制，那个是模型提供方的事情」——请求体**不含** `max_tokens`
    键（一个字节也不加）。全仓唯一的 max tokens 配置项是跑批 token 账
    `runtime/bench/bank.toml [run].max_tokens`（默认 0＝不限制）；用户要设上限走
    通用端口通道（providers.py：请求里显式带了 max_tokens 才进请求体）。
  - `stop_reason` 为 `max_tokens`（或 OpenAI 惯用的 `length`）＝**端口侧**截断：
    **同一张卡再问一次**（`RETRY_ON_TRUNCATION`＝1），第二次仍截断如实回
    `truncated=true`，由收表闸判拒（不假装成功）——此逻辑照旧，**不再靠本组件设
    上限触发**（端口自己截断、或模型提供方的天花板触顶，同样走这条）。
  - 端口可换：`provider` 是任何带 `complete(request) -> response` 的对象
    （`providers.OpenAICompatible` 或测试里的脚本演员）；`transport` 更底层，
    `transport(request) -> response`，测试用它做到**零网络**；
  - 两种返回形状都认：本仓端口形（`text`／`usage.tokens`）与 OpenAI 原始形
    （`choices[0].message.content`／`finish_reason`）。
  - 端口回的不是「终稿文本」（比如工具调用）→ `FillError`：填卡只收文本。

纪律：本件不读钥匙、不写盘、不记账（记账与预算由网关那层做）。
"""
from __future__ import annotations

import os

from . import cards

RETRY_ON_TRUNCATION = 1
TRUNCATED_STOPS = ("max_tokens", "length")

FILL_CHARTER = cards.SYSTEM_PROMPT

RETRY_NOTICE = ("上次输出超长未合法合口：请精简为**合法 JSON**——"
                "键不多不少、每个子卡一行，不要解释、不要围栏。")


class FillError(Exception):
    """填卡端口不可用或回的不是文本；`reason` 取契约闭集值。"""

    def __init__(self, detail: str, reason: str = "upstream_unavailable"):
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


def build_request(prompt: str, *, session: str = "intent-fill",
                  reasoning_effort: str = "") -> dict:
    """造填卡请求体——**不含 `max_tokens`**（2026-11-25 裁定：引擎不替模型定输出额度）。

    用户要显式给上限时，走通用端口通道（providers.py 的 payload 只在请求里带了
    正值 `max_tokens` 时才加键），不走本组件。
    """
    request = {
        "agent": "intent-fill",
        "charter": FILL_CHARTER,
        "task": prompt,
        "turn": 1,
        "history": [],
        "tools": [],
        "session": session,
    }
    # 批 32 口径：只在显式给出档位时才进请求体（空串＝一个字节也不加）；
    # 取值合法性与 `providers.normalize_reasoning_effort` 同口径（失败关闭）。
    effort = str(reasoning_effort or "").strip()
    if effort:
        request["reasoning_effort"] = effort
    return request


def _response_text(response) -> str:
    if not isinstance(response, dict):
        raise FillError(f"端口回复须为对象，实得 {type(response).__name__}")
    action = response.get("action")
    if action is not None and action != "final":
        raise FillError(f"填卡只收文本，端口给了 action={action!r}")
    text = response.get("text")
    if not isinstance(text, str):
        try:
            text = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
    if not isinstance(text, str):
        raise FillError("端口回复里没有文本（text／choices[0].message.content）")
    return text


def _response_tokens(response: dict) -> int:
    usage = response.get("usage") or {}
    for key in ("tokens", "completion_tokens", "output_tokens", "total_tokens"):
        try:
            value = int(usage.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return 0


def _stop_reason(response: dict) -> str:
    for key in ("stop_reason", "finish_reason"):
        value = response.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    try:
        value = response["choices"][0].get("finish_reason")
    except (KeyError, IndexError, TypeError):
        value = None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return "max_tokens" if response.get("truncated") is True else ""


def _call(provider, transport, request: dict) -> dict:
    if transport is not None:
        return transport(request)
    if provider is None:
        raise FillError("没有填卡端口（provider／transport 都未给）")
    complete = getattr(provider, "complete", None)
    if not callable(complete):
        raise FillError("填卡端口须带 complete(request)")
    return complete(request)


def fill_card(card, *, provider=None, transport=None,
              retries: int = RETRY_ON_TRUNCATION,
              session: str = "intent-fill",
              reasoning_effort: str = "") -> dict:
    """填一张卡；`card` 可以是 `cards.Card` 或现成题面字符串。

    请求体不带 `max_tokens`（2026-11-25 裁定）；截断重试仍认端口回报的
    `finish_reason=length`／`stop_reason=max_tokens`。
    """
    base_prompt = card.prompt() if isinstance(card, cards.Card) else str(card)
    if not base_prompt.strip():
        raise FillError("题面为空", "bad_input")
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
        raise FillError("retries 须为非负整数", "bad_input")

    tokens = 0
    attempts = 0
    prompt = base_prompt
    while True:
        attempts += 1
        response = _call(provider, transport,
                         build_request(prompt, session=session,
                                       reasoning_effort=reasoning_effort))
        text = _response_text(response)
        tokens += _response_tokens(response)
        stop = _stop_reason(response)
        truncated = stop in TRUNCATED_STOPS
        if truncated and attempts <= retries:
            prompt = base_prompt + "\n\n" + RETRY_NOTICE
            continue
        return {
            "text": text,
            "tokens": tokens,
            "truncated": truncated,
            "attempts": attempts,
            "stop_reason": stop,
        }


# ── 三种接法（编排层按需要选一条；都不改 `fill_card` 的语义） ──────────────
def from_provider(provider, **options):
    """→ 可注入 `pipeline.decompose(fill=...)` 的取答函数。"""
    def _fill(card):
        return fill_card(card, provider=provider, **options)
    return _fill


def from_transport(transport, **options):
    def _fill(card):
        return fill_card(card, transport=transport, **options)
    return _fill


def provider_from_env():
    """按老路口径从环境变量建端口；没配地址就回 None（不静默造端口）。

    批 84：意图管线有**自己的**端口变量（`SIH_INTENTPIPE_BASE_URL`／
    `SIH_INTENTPIPE_API_KEY`／`SIH_INTENTPIPE_MODEL`）——跑批面把席卡
    （`agents/providers.toml`）里的地址／模型／钥匙名**现读**后交给它，
    于是「意图拆解用的端口」＝「本局跑的那个模型端口」（同一把钥匙、同一模型），
    **不把席卡别名当 provider 名**（别名不是 `make_provider` 的键）。
    专属变量没配＝回落老路口径（`SIH_BASE_URL`…）——老夹具逐字节不变；
    老路的语义一个字也不动（引擎主模型仍按席卡／老路解析）。
    """
    base_url = (os.environ.get("SIH_INTENTPIPE_BASE_URL") or "").strip()
    api_key = (os.environ.get("SIH_INTENTPIPE_API_KEY") or "").strip()
    model = (os.environ.get("SIH_INTENTPIPE_MODEL") or "").strip()
    if not base_url:
        base_url = (os.environ.get("SIH_BASE_URL") or "").strip()
        if not api_key:
            api_key = (os.environ.get("SIH_API_KEY") or "").strip()
        if not model:
            model = (os.environ.get("SIH_MODEL") or "").strip()
    if not base_url:
        return None
    from ..providers import OpenAICompatible  # 本仓模块；按需导入不拖启动
    return OpenAICompatible(
        base_url=base_url,
        api_key=api_key,
        model=model,
    )


def from_env(**options):
    """环境变量里有端口就返回取答函数，否则 None（编排层负责失败关闭）。"""
    provider = provider_from_env()
    if provider is None:
        return None
    # 思考档位与引擎同源（`SIH_REASONING_EFFORT`）；不设＝请求体不出现该键。
    options.setdefault("reasoning_effort",
                       os.environ.get("SIH_REASONING_EFFORT", "").strip())
    return from_provider(provider, **options)
