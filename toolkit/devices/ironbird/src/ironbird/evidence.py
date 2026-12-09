#!/usr/bin/env python3
"""独立复算件（independent_verifier）——证据族 EVI-01～03 的执法面消费者（RUL preflight-screws §二）。

铭牌：core/law/device-plates.toml（ruling=preflight-screws，NPL-01 三格）。
独立性边界（EVI-02 生产者不得自证的执行口径）：
  · 只读两样东西——装配声明（plans.toml 的计划与验收门）＋夹具期望面（expect:*）；
  · 零调用被验组件、零调用设备登记表（不 import 网关执行面、不跑任何设备 run）；
  · 期望面读法与预测侧（pcm.predict_step_value）共用 devices.expect_face_value 一处实现
    ——两侧都独立于实测面（都不跑设备代码），一处实现防两侧漂移。
产出（EVI-01 三值）：
  pass    期望面定值满足组件声明的验收门（判据与网关同一声明式小 DSL 求值）；
  fail    期望面定值不满足验收门（判据与期望面自相矛盾，夹具或门声明有错）；
  unknown 末台非期望面（效应件收尾）或期望面缺判据——无从独立复算。
入账口径（EVI-03 状态只存引用）：账面只存证据 id＋判定＋生产者，不存复算正文；
  证据 id＝ev:sha16(canonical{组件,门,夹具,生产者,判定})——无时间戳无随机，重放字节确定。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

IRONBIRD = Path(__file__).resolve().parent
# 引导（登记形·R129.1 第二步）：本包的家（设备面）进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(IRONBIRD.parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
import tide_poc as tp  # noqa: E402  同一套哈希机制（sha16）

sys.path.insert(0, str(IRONBIRD))
import devices as dev  # noqa: E402  期望面读法共用（expect_face_value）

PRODUCER = "independent_verifier"          # EVI-02：生产者身份常量（网关断言非担断言者/执行者）
EVIDENCE_RULING = "preflight-screws"       # 铭牌出处裁定（七件之外，独立成册）
PLATES_PATH = ROOT / "core" / "law" / "device-plates.toml"


def load_plate() -> dict | None:
    """读本件铭牌（NPL-01 三格）：铭牌册里 ruling=preflight-screws 的 independent_verifier 行。"""
    import tomllib
    doc = tomllib.loads(PLATES_PATH.read_text(encoding="utf-8"))
    for p in doc.get("plate", []):
        if p.get("id") == PRODUCER and p.get("ruling") == EVIDENCE_RULING:
            return p
    return None


def attest_plate() -> list[tuple[str, bool, str]]:
    """登记门自证：铭牌在场三格齐（NPL-01）；与本件行为对表（sig 口与产出三值）。"""
    import tomllib
    plate = load_plate()
    missing = [] if plate is None else [
        k for k in ("sig", "spec", "prov") if not str(plate.get(k, "")).strip()]
    all_plates = tomllib.loads(PLATES_PATH.read_text(encoding="utf-8")).get("plate", [])
    pairs = [(p.get("sig"), p.get("spec")) for p in all_plates]
    dup = len(pairs) != len(set(pairs))
    return [("独立复算件铭牌在场且三格齐（NPL-01，RUL preflight-screws）",
             plate is not None and not missing,
             "铭牌缺席" if plate is None else f"缺格 {missing}"),
            ("全册同口同规格零重复（NPL-02 判重口径，加登本件后仍零重复）", not dup, "")]


def _evidence_id(comp: dict, task: dict, verdict: str) -> str:
    body = json.dumps({"component": comp["id"], "gate": comp["accepts"]["gate"],
                       "fixture": task["fixture_name"], "producer": PRODUCER,
                       "verdict": verdict}, ensure_ascii=False, sort_keys=True)
    return "ev:" + tp.sha16(body)


def verify(comp: dict, task: dict) -> dict:
    """独立复算组件的验收判据：从夹具期望面重算，不调用被验组件（EVI-02 执法面）。

    返回 {"id": ev:…, "verdict": pass|fail|unknown, "producer": 本件身份}。
    """
    last = comp["plan"][-1]
    src = str(last.get("predict", ""))
    if not src.startswith("expect:"):
        verdict = "unknown"                  # 末台非期望面（效应件收尾）：无从独立复算
    else:
        try:
            expected = dev.expect_face_value(src, task["fixture"]["doc"],
                                             task["fixture_name"])
        except (KeyError, ValueError, dev.DeviceError):
            verdict = "unknown"              # 期望面缺判据：认不出，不猜
        else:
            import gateway as gw             # 延迟导入：网关在 gate 时调本件，顶层互 import 成环
            verdict = gw.evaluate_accepts(comp, expected)   # 同一门声明小 DSL，求值对象是期望面定值
    return {"id": _evidence_id(comp, task, verdict), "verdict": verdict,
            "producer": PRODUCER}
