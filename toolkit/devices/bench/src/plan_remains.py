#!/usr/bin/env python3
"""M Plan 用量余额查询（plan_remains）——查订阅额度余额，落 append-only 账。

授权链：工单批75（用户令 2026-11-29「AB 同时开始」之 A 线）——
  本件 → 执法面 bench 面 cli.py（真模型档接线：开跑前查一次、收卷后查一次）。

接口（主编排 2026-11-29 实测 200，勿再调研、勿再打探针）：
    GET https://www.minimaxi.com/v1/api/openplatform/coding_plan/remains
    头：Authorization: Bearer <接入件 [minimax].api_key> ＋ Accept: application/json
    回包：{"model_remains":[{"model_name":"general",
           "current_interval_remaining_percent":99,
           "current_weekly_remaining_percent":19,
           "end_time":<ms>,"weekly_end_time":<ms>,...}],
           "base_resp":{"status_code":0}}

官方语义（platform.minimaxi.com/docs/m-plan/usage-rules.md）：订阅 Key 与 MiniMax Code
同份额度；5h＋周双窗口独立刷新；percent 为整数（1% 分辨率）。**percent 当粗仪表用**
——看消耗量级，好让「跑批消耗」与「订阅额度」不再靠人工对面板，不拿它当精确计费账。

三条纪律（缺件即红，不跳过不默认）：
  1. **缺 remains_url 行＝不查**（返回 None）——不猜端点、不造数；
  2. **网络失败／非 200／回包形态不符＝None**（best-effort）——查余额不炸跑批；
  3. **只在拿到真读数时落账**——拿不到就一行不落（append-only JSONL，不改写旧行）。

落点：跑批 bench 根的 remains.ndjson。一行＝ts／phase（闭集 {pre,post} 两值）／
interval_pct／weekly_pct／interval_end／weekly_end／provider。

端点从哪来：接入件（机器本地 .sih/keys.toml，不进 git）的 minimax 段——
段级 remains_url 行优先，其次段内模型子表的同名行。段级是首选形态；接入件的**段键
是闭集**（判据住 seat-policy.toml（core_law 键） [segment].allowed_fields），册外键＝整件
拒载（实测：段级多一个键 → 接入件整件被席装载器拒 → 聊天口门崩），所以本机那行落在
段内模型子表（模型子表是开放键集）。两处都读：哪处有就用哪处，都没有＝不查。

本件**无 CLI**（册外无入口；自报门纪律——命令面只在册注册）。
"""
from __future__ import annotations

import json
import os
import tomllib
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

#: 仓根（本件在仓内 py 件面，根由 bootstrap 判）。
ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)

#: 接入件落点（机器本地·不进 git）——明文常量一眼可见（lifecycle.csv:55 登记；
#: 与席位政策件（core_law 键）的 keys_rel 声明一致：同一个件）。第十一批 pathreg
#: 补齐政策字段后改读 state_config_secrets 键；在此之前不新增该键消费者。
SIH_KEYS_REL = ".sih/keys.toml"
#: 余额账件名（bench 根下的裸文件名；后缀从在册账本键派生，目录由调用方给）。
ACCT_SUFFIX = os.path.splitext(PATHS.rel("gate_ledger"))[1]
REMAINS_NAME = "remains" + ACCT_SUFFIX
#: 接入段名＝provider 名（本批只接 minimax 一家；其余 provider 零行为变化）。
PROVIDER = "minimax"
#: 余额回包里订阅额度所在的模型名（找不到就取第一条带全额度的）。
MODEL_KEY = "general"
#: 阶段闭集：跑批前／跑批后——两值，不扩。
PHASES = ("pre", "post")
#: 读数字段闭集（落账行用，键序固定）。
READING_FIELDS = ("provider", "interval_pct", "weekly_pct",
                  "interval_end", "weekly_end")
#: 查询超时（秒）——best-effort：不许把跑批吊死。
TIMEOUT_S = 10.0
#: 环境变量覆盖接入件落点（测试与多仓场景用；只换根，不换落点）。
KEYS_ENV = "SIH_PLAN_REMAINS_KEYS"


# ══════════════════════════════════════════════════════════════════════
# 一、接入件读面（容错读：坏件／缺件＝空表——不炸跑批）
# ══════════════════════════════════════════════════════════════════════
def keys_path(path: Path | str | None = None) -> Path:
    """接入件落点：显式路径 > 环境变量 SIH_PLAN_REMAINS_KEYS > 仓根下明文常量件。"""
    if path is not None:
        return Path(path)
    env = str(os.environ.get(KEYS_ENV, "") or "").strip()
    return Path(env) if env else Path(ROOT, SIH_KEYS_REL)


def load_access(path: Path | str | None = None) -> dict:
    """装载接入件（容错）：坏件／缺件＝空表（返回 {}）——不造数、不炸跑批。"""
    try:
        return tomllib.loads(keys_path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, ValueError):
        return {}


def segment(doc: dict, provider: str = PROVIDER) -> dict:
    """接入段（provider 名＝段名）；段不在场＝空表。"""
    row = doc.get(provider)
    return row if isinstance(row, dict) else {}


def remains_url(doc: dict, provider: str = PROVIDER) -> str:
    """余额端点：段级 remains_url 优先，其次段内模型子表的同名行；都没有＝空串。

    缺行＝不查（调用方据此返回 None）——不猜端点。
    """
    seg = segment(doc, provider)
    url = seg.get("remains_url")
    if isinstance(url, str) and url.strip():
        return url.strip()
    models = seg.get("model")
    if isinstance(models, dict):
        for model in models.values():
            if not isinstance(model, dict):
                continue
            inner = model.get("remains_url")
            if isinstance(inner, str) and inner.strip():
                return inner.strip()
    return ""


# ══════════════════════════════════════════════════════════════════════
# 二、查面（best-effort：拿不到真读数就返回 None）
# ══════════════════════════════════════════════════════════════════════
def _pct(value) -> int | None:
    """百分比读数：整数（1% 分辨率）；非整数／越界＝形态不合（None）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        pct = value
    elif isinstance(value, float) and value.is_integer():
        pct = int(value)
    else:
        return None
    return pct if 0 <= pct <= 100 else None


def _ms(value) -> int | None:
    """窗口终点（毫秒时间戳）：整数才收；不在场＝None（不造数）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def parse_reading(payload, provider: str = PROVIDER) -> dict | None:
    """回包 → 读数；形态不合＝None（不造数、不半份读数）。

    形态口径：base_resp.status_code 须为 0；model_remains 须是非空表；取
    model_name=="general" 那条（无此名则取第一条），其两个 percent 字段须是
    0..100 的整数。窗口终点不在场＝留空（None），不猜。
    """
    if not isinstance(payload, dict):
        return None
    base = payload.get("base_resp")
    if not isinstance(base, dict) or base.get("status_code") != 0:
        return None
    rows = payload.get("model_remains")
    if not isinstance(rows, list) or not rows:
        return None
    entry = None
    for row in rows:
        if isinstance(row, dict) and row.get("model_name") == MODEL_KEY:
            entry = row
            break
    if entry is None:
        for row in rows:
            if isinstance(row, dict):
                entry = row
                break
    if entry is None:
        return None
    interval = _pct(entry.get("current_interval_remaining_percent"))
    weekly = _pct(entry.get("current_weekly_remaining_percent"))
    if interval is None or weekly is None:
        return None
    return {
        "provider": provider,
        "interval_pct": interval,
        "weekly_pct": weekly,
        "interval_end": _ms(entry.get("end_time")),
        "weekly_end": _ms(entry.get("weekly_end_time")),
    }


def query_remains(*, provider: str = PROVIDER, path: Path | str | None = None,
                  url: str = "", timeout: float = TIMEOUT_S, opener=None) -> dict | None:
    """查余额（best-effort）：拿不到真读数就返回 None——不造数、不炸跑批。

    缺 remains_url 行＝不查（None）；网络失败／非 200／回包形态不符＝None。
    `opener` 可注入（测试用替身；缺省走 urllib）。
    """
    doc = load_access(path)
    seg = segment(doc, provider)
    key = seg.get("api_key")
    endpoint = url.strip() if isinstance(url, str) else ""
    if not endpoint:
        endpoint = remains_url(doc, provider)
    if not endpoint:
        return None                                  # 缺行＝不查
    if not isinstance(key, str) or not key.strip():
        return None                                  # 没钥匙＝不查
    req = urllib.request.Request(endpoint, headers={
        "Authorization": f"Bearer {key.strip()}",
        "Accept": "application/json",
        "User-Agent": "sih-plan-remains/1",
    }, method="GET")
    try:
        opener = opener or urllib.request.urlopen
        with opener(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200) or 200)
            body = resp.read()
    except urllib.error.HTTPError:
        return None                                  # 非 200 ＝不落账
    except (urllib.error.URLError, OSError, TimeoutError, ValueError):
        return None                                  # 网络失败 ＝不落账
    if status != 200:
        return None
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None                                  # 形态不合 ＝不落账
    return parse_reading(payload, provider=provider)


# ══════════════════════════════════════════════════════════════════════
# 三、落账面（append-only JSONL）
# ══════════════════════════════════════════════════════════════════════
def _now_ts() -> str:
    """行时戳（本地时区，秒级——与成绩账同一形）。"""
    return datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def append_remains(bench_root: Path | str, phase: str, reading: dict | None) -> Path | None:
    """把一条读数落进 bench 根的 remains.ndjson（append-only，只追加不改写）。

    phase 闭集 {pre,post}——越值即拒（fail-closed，不落野值）。
    reading 为 None＝没查到＝一行不落（不造数）。
    """
    if phase not in PHASES:
        raise ValueError(f"阶段越闭集：{phase!r}（只许 {list(PHASES)}）")
    if reading is None:
        return None
    if not isinstance(reading, dict):
        raise ValueError("读数形态不合：须为表")
    row = {"ts": _now_ts(), "phase": phase}
    for key in READING_FIELDS:
        if key not in reading:
            raise ValueError(f"读数缺字段 {key!r}（不造数）")
        row[key] = reading[key]
    for key in ("interval_pct", "weekly_pct"):
        value = row[key]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            raise ValueError(f"读数字段 {key!r} 形态不合：{value!r}（须 0..100 整数）")
    for key in ("interval_end", "weekly_end"):
        value = row[key]
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise ValueError(f"读数字段 {key!r} 形态不合：{value!r}（须整数或空）")
    if not isinstance(row["provider"], str) or not row["provider"].strip():
        raise ValueError("读数字段 'provider' 形态不合（须非空字符串）")
    path = Path(bench_root) / REMAINS_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path
