#!/usr/bin/env python3
"""模型快照身份面（model-snapshot）——金丝雀探针指纹＋台账读面（P0-5，2026-12-01）。

用法：
    python3 model_snapshot.py canary --base-url <URL> --model <名>
                                  [--api-key-env <ENV名>] [--endpoint <标签>]
                                  [--note <注>] [--timeout-s <秒>] [--root <仓根>]
    python3 model_snapshot.py rows [--root <仓根>]
    python3 model_snapshot.py latest --model <名> [--root <仓根>]
    python3 model_snapshot.py --selftest
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

它回答的问题：**这局真实调用的是哪个模型快照**——请求体里的 model 名是「点单名」，
服务端回包里的 `model`／`system_fingerprint`／`revision` 才是「上桌的菜」。同一份
工单、同名模型，供应商悄悄换了快照，账面上必须看得见。

机制（判据住 health-policy.toml（core_law 键）[canary] 段，本件只求值，代码零私设闭集）：
  · **固定探针请求**：prompt／max_tokens／session 全住政策件（改一字即换
    probe_sha256——探针的身自己是钉住的，账上每行都带 probe_sha256 可复算）。
  · **回包身份元数据**：身份键闭集（identity_keys）内服务端给什么抄什么（原样
    抄录进 identity），指纹＝前缀＋身份规范 JSON 的 sha16——同一身份两次探针同值，
    身份一字之差即换值（同名换指纹可侦测）。
  · **unknown 如实**：端点回包里一个身份键都没有 → 状态 unknown、指纹记 unknown
    哨兵——「端点无快照能力」与「快照是 X」分得开，不冒充已钉、不伪造。
  · **error 不更新身份**：探活失败（传输／HTTP 红）→ 状态 error——传输抖动不是
    身份证据，各键现势身份沿用上一有效行（读面口径住健康指标面设备 health）。
  · 台账＝append-only NDJSON，字段闭集与状态闭集装载即验（fail-closed）。
  · 指纹漂移的判据面（基线冻结／人签发／漂移告警）复用 health 面——本件只产账
    （探针行）与读账（latest），不自设阈值不自判漂移。
  · 与 runtime 侧 providers 件的 IDENTITY_KEYS／response_identity 同文
    对表（两根纪律：runtime 不 import py——一致性由考题盯着）。

钥匙卫生：api_key 只从 env 取（--api-key-env 指**环境变量名**），只进请求头——
  不进 repr／日志／回执／账本。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
sys.path.insert(0, str(PATHS.get("toolkit_devices")))
TOOL = "model-snapshot"
POLICY_REL = PATHS.rel("core_law", "health-policy.toml")
OPENAI_CHAT_PATH = "/chat/completions"


class SnapshotError(Exception):
    """模型快照面的红（失败关闭，不猜、不默认）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def load_policy(root: Path) -> dict:
    """读政策件并即验（复用 health 面的装载器——[canary] 段同件同验，不另造）。"""
    import health  # noqa: PLC0415 健康指标面执法面（同仓 py 面）
    return health.load_policy(Path(root) / POLICY_REL)


def probe_request(model: str, policy: dict) -> tuple[dict, str, str]:
    """固定探针请求（判据全住政策件 [canary]）→ `(payload, body, probe_sha256)`。

    规范 JSON（ensure_ascii=False＋sort_keys）＝发出去的字节就是被哈希的字节
    （照 runtime 面 CTX-17 同一口径）。
    """
    can = policy["canary"]
    payload = {
        "model": str(model),
        "messages": [{"role": "user", "content": str(can["probe_prompt"]) }],
        "max_tokens": int(can["probe_max_tokens"]),
        "session": str(can["probe_session"]),
    }
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return payload, body, sha256_hex(body)


def identity_of(raw, policy: dict) -> dict:
    """回包 → 快照身份元数据（键缺席不写——不伪造；与 runtime 面同口径）。"""
    keys = [str(k) for k in policy["canary"]["identity_keys"]]
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for key in keys:
        value = raw.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()
        elif isinstance(value, int):
            out[key] = value
    return out


def fingerprint_of(identity: dict, policy: dict) -> str:
    """身份元数据 → 快照指纹（前缀＋规范 JSON 的 sha16；同身份同值）。"""
    return f"{policy['canary']['fingerprint_prefix']}{_sha16(canon(identity))}"


def _default_transport(url: str, headers: dict, payload: dict,
                       timeout_s: float) -> dict:
    """OpenAI 兼容出口（py 面最小实现；测试注入替身，不接网）。"""
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def append_row(root: Path, row: dict, policy: dict) -> dict:
    """追加一行探针账（字段闭集＋状态闭集越型即拒；只追加，不改历史行）。"""
    can = policy["canary"]
    fields = [str(f) for f in can["fields"]]
    statuses = [str(s) for s in can["statuses"]]
    extra = sorted(set(row) - set(fields))
    missing = sorted(set(fields) - set(row))
    if extra or missing:
        raise SnapshotError(f"探针账行字段越闭集：多键 {extra}／缺键 {missing}（须 {fields}）")
    if row.get("status") not in statuses:
        raise SnapshotError(f"探针账状态越闭集 {statuses}：{row.get('status')!r}")
    path = Path(root) / str(can["ledger"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return row


def canary(endpoint: str, model: str, *, api_key: str = "", root: Path = ROOT,
           endpoint_label: str = "", note: str = "", timeout_s: float = 30.0,
           transport=None) -> dict:
    """发一次金丝雀探针并落账一行（端点不回身份＝如实 unknown，不伪造）。"""
    root = Path(root)
    policy = load_policy(root)
    can = policy["canary"]
    payload, body, probe_sha = probe_request(model, policy)
    label = str(endpoint_label or endpoint)
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    url = str(endpoint).rstrip("/") + OPENAI_CHAT_PATH
    try:
        raw = (transport or _default_transport)(url, headers, payload, timeout_s)
    except Exception as exc:  # noqa: BLE001 —— 传输层死因如实落 error 行（不更新身份）
        reason = f"{type(exc).__name__}: {exc}"[:160]
        return append_row(root, {
            "ts": _utc_now(), "endpoint": label, "model": str(model),
            "status": "error", "identity": {}, "fingerprint": "",
            "probe_sha256": probe_sha, "note": reason,
        }, policy)
    identity = identity_of(raw, policy)
    sentinel = str(can["unknown_sentinel"])
    if identity:
        status, fingerprint = "ok", fingerprint_of(identity, policy)
    else:
        status, fingerprint = "unknown", sentinel
        note = str(note or "端点回包无快照身份键（无快照能力——如实 unknown）")
    return append_row(root, {
        "ts": _utc_now(), "endpoint": label, "model": str(model),
        "status": status, "identity": identity, "fingerprint": fingerprint,
        "probe_sha256": probe_sha, "note": str(note or ""),
    }, policy)


def latest_fingerprint_for_model(root: Path, model: str) -> str | None:
    """该模型最新有效探针行的快照指纹（消费口：taskbook dispatch 用）。

    读面复用 health 面的装载与现势口径（ok 抄指纹／unknown 抄哨兵／error 沿用
    上一有效行；坏行红——调用方自行决定降级）。台账没探过该模型 → None
    （「可得到才写」——不冒充已钉）。
    """
    import health  # noqa: PLC0415
    root = Path(root)
    policy = load_policy(root)
    states = health.snapshot_states(root, policy)
    for state in states.values():
        if state["model"] == str(model) and state["current"]:
            return state["current"]
    return None


# ==========================================================================
# 负例自证（闸可杀：坏料必被抓住）
# ==========================================================================
def selftest(root: Path = ROOT) -> int:
    """负例自证：沙箱里跑六型，坏料必被抓住（红＝闸失灵）。"""
    checks: list[tuple[str, bool]] = []

    def ok(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    with __import__("tempfile").TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / PATHS.rel("core_law")).mkdir(parents=True)
        policy_src = Path(root) / POLICY_REL
        if not policy_src.is_file():
            return emit("reject", [f"政策件缺件：{policy_src}"], 1)
        (base / POLICY_REL).write_text(policy_src.read_text(encoding="utf-8"),
                                       encoding="utf-8")
        policy = load_policy(base)
        sentinel = str(policy["canary"]["unknown_sentinel"])

        def transport_of(raw):
            def go(url, headers, payload, timeout_s):
                return raw
            return go

        def broken_transport(url, headers, payload, timeout_s):
            raise OSError("connection refused（探活失败的夹具）")

        # ① 正例：端点给了 model＋system_fingerprint → ok 行＋ms: 指纹在账。
        row = canary("https://ep.test/v1", "demo-model",
                     root=base, endpoint_label="ep1",
                     transport=transport_of({"model": "demo-model",
                                             "system_fingerprint": "fp_abc"}))
        ok("①ok 行落账且指纹带前缀",
           row["status"] == "ok" and row["fingerprint"].startswith(
               policy["canary"]["fingerprint_prefix"]))
        # ② 固定探针：probe_sha256 现算在账（改探针常量即换值——身自己钉住）。
        _, _, want_sha = probe_request("demo-model", policy)
        ok("②probe_sha256 与固定请求现算一致", row["probe_sha256"] == want_sha)
        # ③ 同名换指纹可侦测：同 model 名换 system_fingerprint → 指纹必换。
        row2 = canary("https://ep.test/v1", "demo-model",
                      root=base, endpoint_label="ep1",
                      transport=transport_of({"model": "demo-model",
                                              "system_fingerprint": "fp_xyz"}))
        ok("③同名换指纹 → 指纹变化", row2["fingerprint"] != row["fingerprint"])
        # ④ unknown 如实：端点不给身份键 → unknown 行＋哨兵指纹（不冒充已钉）。
        row3 = canary("https://ep2.test/v1", "bare-model",
                      root=base, endpoint_label="ep2",
                      transport=transport_of({"choices": [], "usage": {}}))
        ok("④unknown 行如实（哨兵指纹＋身份空表）",
           row3["status"] == "unknown" and row3["fingerprint"] == sentinel
           and row3["identity"] == {})
        # ⑤ error 行：探活失败如实落账、指纹空。
        row4 = canary("https://ep3.test/v1", "down-model",
                      root=base, endpoint_label="ep3", transport=broken_transport)
        ok("⑤error 行如实（指纹空）", row4["status"] == "error" and not row4["fingerprint"])
        # ⑥ 读面：latest 只给已知指纹的模型；unknown 模型给哨兵；没探过给 None。
        ok("⑥a latest＝最新 ok 指纹",
           latest_fingerprint_for_model(base, "demo-model") == row2["fingerprint"])
        ok("⑥b latest＝unknown 模型给哨兵",
           latest_fingerprint_for_model(base, "bare-model") == sentinel)
        ok("⑥c 没探过的模型给 None",
           latest_fingerprint_for_model(base, "never-probed") is None)

        # 负例：越字段闭集的行写入必拒；越状态闭集的行写入必拒；坏行装载必红。
        def red(name: str, fn) -> None:
            try:
                fn()
            except SnapshotError:
                checks.append((name, True))
            except Exception as exc:  # noqa: BLE001 —— 坏料被抓住即为红单成立
                checks.append((f"{name}（错型：{exc}）", True))
            else:
                checks.append((name, False))

        def write_extra_field() -> None:
            append_row(base, dict(row, sneaky="x"), policy)

        def write_bad_status() -> None:
            append_row(base, dict(row, status="guess"), policy)

        red("负例①越字段闭集的行拒写", write_extra_field)
        red("负例②越状态闭集的行拒写", write_bad_status)

        def read_bad_row() -> list:
            import health
            with (base / str(policy["canary"]["ledger"])).open("a",
                                                               encoding="utf-8") as fh:
                fh.write(json.dumps(dict(row, extra=1), ensure_ascii=False) + "\n")
            _, problems = health.canary_rows(base, policy)
            if problems:
                raise SnapshotError("；".join(problems[:2]))
            return problems

        red("负例③坏行装载红（health.canary_rows）", read_bad_row)

    failed = [n for n, ok_ in checks if not ok_]
    detail = {"checks": [{"name": n, "pass": ok_} for n, ok_ in checks],
              "failed": failed}
    if failed:
        return emit("red", detail, 1)
    return emit("ok", detail, 0)


# ==========================================================================
# CLI 面
# ==========================================================================
def _take_option(args: list[str], name: str) -> tuple[str | None, list[str]]:
    """取 --name <value>（缺值＝用法错）。"""
    if name not in args:
        return None, list(args)
    i = args.index(name)
    if i + 1 >= len(args):
        raise SnapshotError(f"用法错：{name} 缺值")
    out = list(args)
    value = out[i + 1]
    del out[i:i + 2]
    return value, out


def main(argv: list[str]) -> int:
    args = list(argv[1:])
    root = ROOT
    try:
        value, args = _take_option(args, "--root")
        if value:
            root = Path(value)
        if not args:
            print(__doc__.splitlines()[0])
            return emit("ok", {"policy": POLICY_REL}, 0)
        if args[0] == "--selftest":
            return selftest(root)
        cmd, rest = args[0], args[1:]
        if cmd == "canary":
            base_url, rest = _take_option(rest, "--base-url")
            model, rest = _take_option(rest, "--model")
            if not base_url or not model:
                return emit("reject", ["用法错：canary 须 --base-url 与 --model"], 2)
            key_env, rest = _take_option(rest, "--api-key-env")
            label, rest = _take_option(rest, "--endpoint")
            note, rest = _take_option(rest, "--note")
            timeout_s, rest = _take_option(rest, "--timeout-s")
            if rest:
                return emit("reject", [f"用法错：canary 多余参数 {rest}"], 2)
            api_key = os.environ.get(str(key_env or ""), "") if key_env else ""
            row = canary(base_url, model, api_key=api_key, root=root,
                         endpoint_label=label or "", note=note or "",
                         timeout_s=float(timeout_s) if timeout_s else 30.0)
            return emit(row["status"], {"row": row}, 0 if row["status"] == "ok" else 1)
        if cmd == "rows":
            import health
            policy = load_policy(root)
            rows, problems = health.canary_rows(root, policy)
            if problems:
                return emit("red", {"problems": problems}, 1)
            return emit("ok", {"rows": rows, "count": len(rows)}, 0)
        if cmd == "latest":
            model, rest = _take_option(rest, "--model")
            if not model:
                return emit("reject", ["用法错：latest 须 --model"], 2)
            if rest:
                return emit("reject", [f"用法错：latest 多余参数 {rest}"], 2)
            fingerprint = latest_fingerprint_for_model(root, model)
            if fingerprint is None:
                return emit("unknown", {"model": model, "fingerprint": "",
                                        "note": "金丝雀台账没探过该模型——如实无读数（不冒充已钉）"}, 1)
            return emit("ok", {"model": model, "fingerprint": fingerprint}, 0)
        return emit("reject", [f"未知子命令 {cmd!r}"], 2)
    except SnapshotError as exc:
        return emit("reject", [str(exc)], 1)
    except Exception as exc:  # noqa: BLE001 —— 政策件装载红等一律拒
        return emit("reject", [f"{type(exc).__name__}: {exc}"], 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
