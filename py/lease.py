#!/usr/bin/env python3
"""租约工具（lease）——工地（worktree）的签还执法面：现势／续约／正规取消／扫场三态。

用法：
    python3 py/lease.py status            # 全部租约现势（从账单遍推导，不设内存态）
    python3 py/lease.py renew <lease_id>  # 续约：校验分支已对齐主分支，落 renewed 行
    python3 py/lease.py cancel <lease_id> [--reason 理由]  # 正规取消零提交废弃工地
    python3 py/lease.py sweep [--fix]     # 扫场三态（只报；--fix 才动，且只走既有 git 通道）
    python3 py/lease.py --selftest        # 负例自证（闸可杀：坏料必被抓住）
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据住 core/law/lease-policy.toml（态闭集／事件闭集／参数／扫场三态／接线／账字段闭集）；
法条住 core/mathematical-model/lease.toml（LSE-01..06）——本件只求值，代码零私设规则
（闭集、阈值、处置、字段、账路全部现读政策件）。

账路（S3a：租约账切库）：默认账（本仓内 canonical 账路 core/law/lease.ndjson）的读写
走 SQLite 流「lease」（底座 py/ledgerdb.py，判据住 core/law/ledger-policy.toml）；
旧账文件退化为只读史（导入源＋历史），一字不改。显式临时路径（沙箱仓的账件）仍走文件
读法——既有考题零改。首次读（流空且旧账在盘）自动 import_legacy（幂等）。库路由环境
变量 SIH_LEDGER_DB 隔离（测试一律指临时库，不写生产库）。

纪律（照前人血泪修正）：
  · sweep 只报不执：报告模式一件东西都不动、不写账；--fix 才动，且只走既有 git 通道
    （git worktree prune／git worktree remove／git branch -d）；人判类（human_decide）永不动。
  · 真 git 操作在调用方 worktree：renew 只记账＋校验（分支有没有真对齐主分支），
    不替人 rebase、不动别人的工地。
  · 状态不设内存态：现势一律从租约账单遍推导（事件对＋单遍配对）。
  · 归还行（returned）只由 taskbook collect 落（LSE-05 的 close 五绿在 collect 手里）；
    扫场只判到期（expired，LSE-04）。
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "core" / "law" / "lease-policy.toml"
TOOL = "lease"

REQUIRED_SECTIONS = ("schema", "states", "events", "params", "sweep", "wiring", "cancel", "ledger")
# 账行的必备键（政策件的字段闭集须含这些；代码只往这组键里写）。
REQUIRED_BODY_KEYS = ("lease_id", "event", "ts", "branch", "base_commit",
                       "worktree", "holder", "sealed_at", "run_id", "note")
FIX_CHANNELS = ("git-worktree-prune", "git-worktree-remove", "git-branch-delete")


class LeaseError(Exception):
    """租约面的红（失败关闭，不猜、不默认）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 一、政策件装载（fail-closed：缺段／越闭集／坏值一律拒载）
# ==========================================================================
def load_policy(path: Path = POLICY) -> dict:
    """读政策件并即验（缺段、越闭集、坏类型＝拒载，不猜默认值）。"""
    if not Path(path).is_file():
        raise LeaseError(f"政策件缺件：{path}（fail-closed，不跳过）")
    try:
        doc = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise LeaseError(f"政策件解析失败：{exc}")
    missing = [s for s in REQUIRED_SECTIONS if s not in doc]
    if missing:
        raise LeaseError(f"政策件缺段：{'、'.join(missing)}（fail-closed，不跳过）")

    states, events = doc["states"], doc["events"]
    params, sweep = doc["params"], doc["sweep"]
    wiring, ledger = doc["wiring"], doc["ledger"]

    closed = states.get("closed_set")
    if (not isinstance(closed, list) or not closed
            or not all(isinstance(s, str) and s.strip() for s in closed)):
        raise LeaseError("政策件 [states].closed_set 不合法（须非空字符串数组）")
    ev_closed = events.get("closed_set")
    if not isinstance(ev_closed, list) or not ev_closed:
        raise LeaseError("政策件 [events].closed_set 不合法（须非空数组）")
    if len(set(ev_closed)) != len(ev_closed):
        raise LeaseError(f"政策件 [events].closed_set 有重复：{ev_closed}")
    ev_state = states.get("event_state")
    if not isinstance(ev_state, dict) or not ev_state:
        raise LeaseError("政策件 [states].event_state 不合法（须非空表）")
    if set(ev_state) != set(ev_closed):
        raise LeaseError(f"事件闭集与事件态映射对不上：闭集 {sorted(ev_closed)}／"
                         f"映射 {sorted(ev_state)}")
    for ev, st in sorted(ev_state.items()):
        if st not in closed:
            raise LeaseError(f"事件 {ev!r} 的态 {st!r} 越态闭集 {closed}")
    drift_state = states.get("drift_state")
    if drift_state not in closed:
        raise LeaseError(f"政策件 [states].drift_state={drift_state!r} 越态闭集 {closed}")
    for st in states.get("terminal_states", []):
        if st not in closed:
            raise LeaseError(f"政策件 [states].terminal_states 里的 {st!r} 越态闭集 {closed}")

    for key in ("drift_threshold_commits", "deposit_max_active"):
        val = params.get(key)
        if not isinstance(val, int) or isinstance(val, bool) or val < 0:
            raise LeaseError(f"政策件 [params].{key} 不合法（非负整数）：{val!r}")
    if int(params["deposit_max_active"]) < 1:
        raise LeaseError("政策件 [params].deposit_max_active 须 ≥ 1（押金上限为零＝永不许签）")
    ttl = params.get("wall_clock_ttl_hours")
    if not isinstance(ttl, str):
        raise LeaseError(f"政策件 [params].wall_clock_ttl_hours 不合法（须字符串，空串＝关）：{ttl!r}")
    if ttl and not ttl.strip().isdigit():
        raise LeaseError(f"政策件 [params].wall_clock_ttl_hours 非法值：{ttl!r}（须整数小时或空串）")
    master_ref = params.get("master_ref", "master")
    if not isinstance(master_ref, str) or not master_ref.strip():
        raise LeaseError(f"政策件 [params].master_ref 不合法：{master_ref!r}")
    for st in params.get("deposit_active_states", []):
        if st not in closed:
            raise LeaseError(f"政策件 [params].deposit_active_states 里的 {st!r} 越态闭集 {closed}")
    # 漂移覆盖的法面键（[params].drift_override_states）：非空、值全在态闭集里、
    #   且不得含终态——终态被漂移覆盖＝荒谬（死租约被打回在途，押金泄漏）。
    override_states = params.get("drift_override_states")
    if (not isinstance(override_states, list) or not override_states
            or not all(isinstance(s, str) and s.strip() for s in override_states)):
        raise LeaseError(f"政策件 [params].drift_override_states 不合法"
                         f"（须非空字符串数组）：{override_states!r}")
    for st in override_states:
        if st not in closed:
            raise LeaseError(f"政策件 [params].drift_override_states 里的 {st!r} "
                             f"越态闭集 {closed}")
    for st in override_states:
        if st in states.get("terminal_states", []):
            raise LeaseError(f"政策件 [params].drift_override_states 里的 {st!r} 是终态"
                             f"（终态被漂移覆盖＝荒谬，死租约打回在途、押金泄漏）")

    disps = sweep.get("dispositions")
    if not isinstance(disps, list) or not disps:
        raise LeaseError("政策件 [sweep].dispositions 不合法（须非空数组）")
    for st in sweep.get("target_states", []):
        if st not in closed:
            raise LeaseError(f"政策件 [sweep].target_states 里的 {st!r} 越态闭集 {closed}")
    if sweep.get("report_only") is not True:
        raise LeaseError("政策件 [sweep].report_only 必须为 true（只报不执是红线）")
    if sweep.get("human_decide_never_touched") is not True:
        raise LeaseError("政策件 [sweep].human_decide_never_touched 必须为 true（人判类永不动）")
    if sweep.get("expired_event") not in ev_closed:
        raise LeaseError(f"政策件 [sweep].expired_event={sweep.get('expired_event')!r} "
                         f"越事件闭集 {ev_closed}")
    for ch in sweep.get("fix_channels", []):
        if ch not in FIX_CHANNELS:
            raise LeaseError(f"政策件 [sweep].fix_channels 里的 {ch!r} 不在既有 git 通道闭集 "
                             f"{list(FIX_CHANNELS)}")

    for key in ("dispatch_event", "collect_merged_event"):
        if wiring.get(key) not in ev_closed:
            raise LeaseError(f"政策件 [wiring].{key}={wiring.get(key)!r} 越事件闭集 {ev_closed}")
    cf = wiring.get("collect_failed_event")
    if cf and cf not in ev_closed:
        raise LeaseError(f"政策件 [wiring].collect_failed_event={cf!r} 越事件闭集 {ev_closed}")
    runs_path = wiring.get("taskbook_runs_path")
    if not isinstance(runs_path, str) or not runs_path.strip():
        raise LeaseError("政策件 [wiring].taskbook_runs_path 不合法（须非空路径）")

    cancel = doc["cancel"]
    if cancel.get("event") not in ev_closed:
        raise LeaseError(f"政策件 [cancel].event={cancel.get('event')!r} 越事件闭集 {ev_closed}")
    for key in ("require_zero_commits", "require_clean", "require_stopped",
                "remove_worktree", "delete_branch"):
        if cancel.get(key) is not True:
            raise LeaseError(f"政策件 [cancel].{key} 必须为 true（取消安全条件不许关闭）")

    fields = ledger.get("fields")
    if not isinstance(fields, list) or not fields:
        raise LeaseError("政策件 [ledger].fields 不合法（须非空数组）")
    if len(set(fields)) != len(fields):
        raise LeaseError(f"政策件 [ledger].fields 有重复：{fields}")
    lack = [k for k in REQUIRED_BODY_KEYS if k not in fields]
    if lack:
        raise LeaseError(f"政策件 [ledger].fields 缺必备键：{'、'.join(lack)}")
    if not isinstance(ledger.get("genesis"), str) or not ledger["genesis"]:
        raise LeaseError("政策件 [ledger].genesis 不合法（须非空字符串）")
    if not isinstance(ledger.get("path"), str) or not ledger["path"]:
        raise LeaseError("政策件 [ledger].path 不合法（须非空字符串）")
    return doc


# ==========================================================================
# 二、账（append-only＋哈希链；字段闭集现读政策件）
# ==========================================================================
def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def row_hash(body: dict, prev: str) -> str:
    b = {k: v for k, v in body.items() if k not in ("prev", "hash")}
    return sha16(prev + "|" + canon(b))


def ledger_path(policy: dict, repo: Path) -> Path:
    return Path(repo) / str(policy["ledger"]["path"])


# ── SQLite 账面（S3a：租约账切库） ───────────────────────────────────────
# 默认账（本仓内 canonical 账路）读写走底座流「lease」；旧账文件退化为只读史。
# 库路判据住 core/law/ledger-policy.toml（path_env＝SIH_LEDGER_DB／default_path／
#   journal_mode／busy_timeout）；链参数、哈希算法、流声明全部现读政策件——代码零私设规则。
DB_STREAM = "lease"


def _db_module():
    """台账底座件（py/ledgerdb.py）——按需导入（缺件即红，不静默降级成文件账）。"""
    try:
        import ledgerdb  # noqa: PLC0415
    except ImportError as exc:  # pragma: no cover - 底座缺件属环境事故
        raise LeaseError(f"台账底座件缺件（py/ledgerdb.py 不可导入）：{exc}") from exc
    return ledgerdb


def _is_db_ledger(path: Path) -> bool:
    """默认账判定：账路在本仓（ROOT）内＝canonical 账走 SQLite；仓外显式路径走文件。

    沙箱仓（临时目录里的真仓）的账件不在 ROOT 内 ⇒ 走文件读法（既有考题零改）；
    本仓（含任一 worktree）内的默认账 ⇒ 走底座流 lease。
    """
    try:
        target = Path(path).resolve()
        root = ROOT.resolve()
    except OSError:
        return False
    return target == root or root in target.parents


def _db_path_label() -> str:
    """库路标签（显式路径 ＞ 环境变量 SIH_LEDGER_DB ＞ 政策缺省路径）——现读政策件。"""
    ldb = _db_module()
    return str(ldb.resolve_db_path(ldb.load_policy(), None))


def _import_legacy_once(conn, path: Path, ldb, pol) -> dict:
    """旧账一次性导入：流空且旧账在盘 ⇒ import_legacy（幂等：同 legacy 行号不重复落）。"""
    if ldb.count_events(conn, DB_STREAM) > 0:
        return {"imported": False, "reason": "流已有行（不重复导入）"}
    src = Path(path)
    if not src.is_file():
        return {"imported": False, "reason": "旧账文件不在盘"}
    out = ldb.import_legacy(conn, DB_STREAM, src, pol)
    return {"imported": True, "detail": out}


@contextlib.contextmanager
def _db_conn(path: Path):
    """开库＋建表＋首次自动导入旧账——DB 面的唯一入口（事务排队、只追加）。"""
    ldb = _db_module()
    pol = ldb.load_policy()
    conn = ldb.connect(None, pol)
    try:
        ldb.init_db(conn)
        _import_legacy_once(conn, path, ldb, pol)
        yield conn, pol
    finally:
        conn.close()


def _load_ledger_db(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """DB 面读账：行序＝seq 升序；字段闭集与事件闭集仍在本件原处校验（不放宽）。"""
    fields = list(policy["ledger"]["fields"])
    events = list(policy["events"]["closed_set"])
    rows: list[dict] = []
    problems: list[str] = []
    ldb = _db_module()
    with _db_conn(path) as (conn, _pol):
        for rec in ldb.iter_events(conn, DB_STREAM):
            i = len(rows) + 1
            payload = rec.get("payload")
            if not isinstance(payload, dict):
                problems.append(f"第 {i} 行 payload 不是对象")
                continue
            row = dict(payload)
            # 链字段（prev/hash）：旧账行自带（文件链口径），新行取底座链列（DB 链口径）——
            #   两个来源都补齐成同一形状，字段闭集校验一字不放宽。
            row.setdefault("prev", str(rec.get("prev_hash", "")))
            row.setdefault("hash", str(rec.get("hash", "")))
            extra = sorted(set(row) - set(fields))
            missing = sorted(set(fields) - set(row))
            if extra:
                problems.append(f"第 {i} 行多键 {extra}（字段闭集）")
            if missing:
                problems.append(f"第 {i} 行缺键 {missing}")
            if row.get("event") not in events:
                problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
            rows.append(row)
    return rows, problems


def _append_event_db(draft: dict, path: Path) -> dict:
    """默认账写面：底座追加（只追加＋事务排队；并发写靠写锁排队）。"""
    ldb = _db_module()
    with _db_conn(path) as (conn, pol):
        rec = ldb.append_event(conn, DB_STREAM, str(draft["event"]),
                               str(draft.get("lease_id", "")), dict(draft),
                               ts=str(draft.get("ts") or ""), origin="live", policy=pol)
        _page_ledger_emit_lease(draft)
    body = dict(rec.get("payload") or {})
    body.setdefault("prev", str(rec.get("prev_hash", "")))
    body.setdefault("hash", str(rec.get("hash", "")))
    return body


# ── 活页账双写（F 席，spec-page-ledger-v1 §11；缺省 off 零行为变化） ───────
# 页面投影（政策件 [page.kinds.lease_event]）：public 六键＋sensitive 两键恰闭集；
#   draft 的 ts/sealed_at 不进页（页上 ts 即页字段）。敏感非空 ⇒ 须有抽屉（env 给根
#   与钥，缺一即抛）；全空 ⇒ 不建抽屉不承诺。
_LEASE_PAGE_PUBLIC = ("lease_id", "event", "branch", "base_commit", "holder", "run_id")
_LEASE_PAGE_SENSITIVE = ("worktree", "note")


def _page_ledger_emit_lease(draft: dict) -> None:
    """SIH_PAGE_LEDGER 开着才把本次租约行双写成 lease_event 页；失败即抛，不吞。

    by="lease"、via="lease.py"；semantic＝{lease_id,event}；decision＝四键决定面；
    refs＝lease:<lease_id>。缺 SIH_LEDGER_HOME 即抛——fail-closed，不猜路径。
    """
    from page_ledger import writer  # noqa: PLC0415 晚加载：开关 off 时零导入成本
    if not writer.page_ledger_enabled():
        return
    policy = writer.load_policy()
    payload = {key: ("" if draft.get(key) is None else draft.get(key))
               for key in _LEASE_PAGE_PUBLIC + _LEASE_PAGE_SENSITIVE}
    lease_id = str(draft.get("lease_id", ""))
    event = str(draft.get("event", ""))
    drawer = None
    if writer.sensitive_nonempty(policy, "lease_event", payload):
        drawer = writer.shadow_drawer(policy)
    writer.emit(
        root=writer.shadow_root(),
        kind="lease_event",
        entity_key=lease_id,
        semantic_key={"lease_id": lease_id, "event": event},
        decision={"lease_id": lease_id, "event": event,
                  "branch": payload["branch"], "base_commit": payload["base_commit"]},
        payload=payload,
        refs=(f"lease:{lease_id}",),
        by="lease",
        via="lease.py",
        batch_id=writer.shadow_batch_id(),
        ts=draft.get("ts") or None,
        drawer=drawer,
        policy=policy,
    )


def read_pages_for_stream(stream: str) -> list[dict]:
    """只读投影：SIH_LEDGER_HOME 页集合里流 stream（lease）的行。

    默认读面不切换（仍读旧 DB 流 lease）——本函数只供测试与一致对表用（spec §11）。
    """
    from page_ledger import writer  # noqa: PLC0415
    return writer.read_pages_for_stream(writer.shadow_root(), stream)


def body_fields(policy: dict) -> list[str]:
    return [f for f in policy["ledger"]["fields"] if f not in ("prev", "hash")]


def load_ledger(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """装载租约账并即验（越型事件／多键／缺键＝红单）。

    默认账（本仓内 canonical 账路）走 SQLite 流 lease；仓外显式路径走文件读法。
    """
    if _is_db_ledger(path):
        return _load_ledger_db(path, policy)
    fields = list(policy["ledger"]["fields"])
    events = list(policy["events"]["closed_set"])
    rows: list[dict] = []
    problems: list[str] = []
    path = Path(path)
    if not path.exists():
        return rows, problems
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"第 {i} 行不是 JSON（{exc}）")
            continue
        if not isinstance(row, dict):
            problems.append(f"第 {i} 行不是对象")
            continue
        extra = sorted(set(row) - set(fields))
        missing = sorted(set(fields) - set(row))
        if extra:
            problems.append(f"第 {i} 行多键 {extra}（字段闭集）")
        if missing:
            problems.append(f"第 {i} 行缺键 {missing}")
        if row.get("event") not in events:
            problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
        rows.append(row)
    return rows, problems


def chain_problems(rows: list[dict], policy: dict) -> list[str]:
    """账链自洽（纯函数）：prev 链断／hash 对不上即红。"""
    problems: list[str] = []
    prev = str(policy["ledger"]["genesis"])
    for i, row in enumerate(rows, start=1):
        if row.get("prev") != prev:
            problems.append(f"第 {i} 行 prev 链断（对上条的 hash）")
        if "hash" in row:
            expect = row_hash(row, str(row.get("prev", "")))
            if row.get("hash") != expect:
                problems.append(f"第 {i} 行 hash 对不上（账本被改过）")
        prev = str(row.get("hash", prev))
    return problems


def check_chain(path: Path, policy: dict) -> list[str]:
    """账本装载＋链验——返回红单（空＝过）。DB 面走底座链口径，文件面走本件链口径。"""
    if _is_db_ledger(path):
        ldb = _db_module()
        with _db_conn(path) as (conn, pol):
            return ldb.verify_chain(conn, DB_STREAM, pol)
    rows, problems = load_ledger(path, policy)
    return problems + chain_problems(rows, policy)


def ledger_problems(path: Path, rows: list[dict], policy: dict) -> list[str]:
    """链问题：DB 面走底座链口径（ledgerdb 的 sha256 链），文件面走本件的 prev/hash 链。"""
    if _is_db_ledger(path):
        ldb = _db_module()
        with _db_conn(path) as (conn, pol):
            return ldb.verify_chain(conn, DB_STREAM, pol)
    return chain_problems(rows, policy)


def append_event(draft: dict, path: Path, policy: dict) -> dict:
    """追加一行租约账（字段闭集越型即拒；prev/hash 由本件补；只追加不改历史行）。"""
    fields = body_fields(policy)
    extra = sorted(set(draft) - set(fields))
    missing = sorted(set(fields) - set(draft))
    if extra or missing:
        raise LeaseError(f"租约账行字段越闭集：多键 {extra}／缺键 {missing}（须 {fields}）")
    if draft.get("event") not in policy["events"]["closed_set"]:
        raise LeaseError(f"租约账事件越闭集 {policy['events']['closed_set']}：{draft.get('event')!r}")
    if _is_db_ledger(path):
        return _append_event_db(draft, path)
    path = Path(path)
    rows, problems = load_ledger(path, policy)
    if problems:
        raise LeaseError("租约账本身坏了：" + "；".join(problems[:3]))
    chain = chain_problems(rows, policy)
    if chain:
        raise LeaseError("租约账链验红：" + "；".join(chain[:3]))
    body = dict(draft)
    body["prev"] = str(rows[-1]["hash"]) if rows else str(policy["ledger"]["genesis"])
    body["hash"] = row_hash(body, body["prev"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
    return body


# ==========================================================================
# 三、现势推导（单遍：事件对＋单遍配对，不设内存态）
# ==========================================================================
def ahead_fn(repo: Path, master_ref: str = "master"):
    """返回一个漂移函数：给一张租约，算主分支比它的基线前进了几个提交。"""

    def ahead(lease_row: dict) -> int:
        base = str(lease_row.get("base_commit", ""))
        if not base:
            return 0
        proc = subprocess.run(
            ["git", "-C", str(repo), "rev-list", "--count", f"{base}..{master_ref}"],
            capture_output=True, text=True)
        if proc.returncode != 0:
            return 0
        try:
            return int(proc.stdout.strip())
        except ValueError:
            return 0

    return ahead


def derive(rows: list[dict], policy: dict, ahead) -> list[dict]:
    """单遍推导现势：事件对＋单遍配对。返回每张租约的现势读数。"""
    states = policy["states"]
    terminal = list(states.get("terminal_states", []))
    theta = int(policy["params"]["drift_threshold_commits"])
    # 漂移覆盖只许打在途工作态（法面键现读；装载闸已验：非空、在闭集、无终态）——
    #   expired（到期行在场）是终局态，不许被打回 stale（打回＝死租约永远算在手、占押金）。
    override_states = list(policy["params"]["drift_override_states"])
    leases: dict[str, dict] = {}
    order: list[str] = []
    for row in rows:
        lid = str(row.get("lease_id", ""))
        if not lid:
            continue
        L = leases.get(lid)
        if L is None:
            L = {"lease_id": lid, "branch": "", "base_commit": "", "worktree": "",
                 "holder": "", "sealed_at": "", "run_id": "", "renewed": False,
                 "last_event": "", "events": [], "drift": 0, "state": "",
                 "terminal": False}
            leases[lid] = L
            order.append(lid)
        ev = str(row.get("event", ""))
        L["events"].append(ev)
        if ev == "sealed":
            L["branch"] = str(row.get("branch", ""))
            L["base_commit"] = str(row.get("base_commit", ""))
            L["worktree"] = str(row.get("worktree", ""))
            L["holder"] = str(row.get("holder", ""))
            L["sealed_at"] = str(row.get("sealed_at", ""))
            L["run_id"] = str(row.get("run_id", ""))
            L["renewed"] = False
        elif ev == "renewed":
            L["base_commit"] = str(row.get("base_commit", "")) or L["base_commit"]
            L["renewed"] = True
        L["last_event"] = ev
    out: list[dict] = []
    for lid in order:
        L = leases[lid]
        st = str(states["event_state"].get(L["last_event"], ""))
        drift = 0
        if st not in terminal:
            drift = int(ahead(L) or 0)
            if drift >= theta and st in override_states:
                st = str(states["drift_state"])
        L["drift"] = drift
        L["state"] = st
        L["terminal"] = st in terminal
        out.append(L)
    return out


def check_exclusive(leases: list[dict], branch: str, policy: dict | None = None) -> str:
    """LSE-01 排他：同 branch 至多一张非终态租约（终态集合现读政策件）。"""
    terminal = set((policy or {}).get("states", {}).get("terminal_states", []))
    for L in leases:
        if str(L.get("branch")) != branch:
            continue
        is_terminal = bool(L.get("terminal")) if "terminal" in L else (
            str(L.get("state")) in terminal if terminal else str(L.get("state")) == "returned")
        if not is_terminal:
            return (f"分支 {branch} 上已有未归还的租约 {L.get('lease_id')}"
                    f"（state={L.get('state')}）")
    return ""


def check_deposit(leases: list[dict], policy: dict) -> str:
    """LSE-06 押金：在手租约数不许超上限——违则点名（空＝过）。"""
    active_states = list(policy["params"]["deposit_active_states"])
    limit = int(policy["params"]["deposit_max_active"])
    held = [L for L in leases if str(L.get("state")) in active_states]
    if len(held) >= limit:
        return (f"在手租约 {len(held)} 张已达押金上限 {limit}"
                f"（{'、'.join(str(L.get('lease_id')) for L in held[:6])}）")
    return ""


# ==========================================================================
# 四、签约／续约
# ==========================================================================
def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_lease_id(branch: str, base_commit: str, ts: str) -> str:
    return "ls-" + sha16(f"{branch}|{base_commit}|{ts}")


def _git(repo: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def precheck(*, branch: str, policy: dict, repo: Path) -> list[dict]:
    """建场前预检：排他（LSE-01）＋押金（LSE-06）——只判不写（不许落半行账）。"""
    ledger = ledger_path(policy, repo)
    rows, problems = load_ledger(ledger, policy)
    if problems:
        raise LeaseError("租约账装载红：" + "；".join(problems[:3]))
    chain = ledger_problems(ledger, rows, policy)
    if chain:
        raise LeaseError("租约账链验红：" + "；".join(chain[:3]))
    master_ref = str(policy["params"].get("master_ref", "master"))
    leases = derive(rows, policy, ahead_fn(repo, master_ref))
    excl = check_exclusive(leases, branch, policy)
    if excl:
        raise LeaseError(f"排他（LSE-01）：{excl}——拒签")
    dep = check_deposit(leases, policy)
    if dep:
        raise LeaseError(f"押金（LSE-06）：{dep}——拒签")
    return leases


def seal(*, branch: str, base_commit: str, holder: str, worktree: str, run_id: str,
         policy: dict, repo: Path, note: str = "") -> dict:
    """签一张租约（建场即签约）：排他闸（LSE-01）＋押金闸（LSE-06）过才落行。"""
    if not branch or not base_commit:
        raise LeaseError("签约缺分支或缺基线 commit——拒签")
    leases = precheck(branch=branch, policy=policy, repo=repo)
    ledger = ledger_path(policy, repo)
    ts = _utc_now()
    lease_id = _new_lease_id(branch, base_commit, ts)
    draft = {"lease_id": lease_id, "event": str(policy["wiring"]["dispatch_event"]),
             "ts": ts, "branch": branch, "base_commit": base_commit,
             "worktree": worktree, "holder": holder, "sealed_at": ts,
             "run_id": run_id,
             "note": note or f"建场即签约（基线 {base_commit[:12]}）"}
    return append_event(draft, ledger, policy)


def renew(lease_id: str, *, policy: dict, repo: Path, note: str = "") -> dict:
    """续约：校验分支真对齐主分支（真 git 操作在调用方 worktree），落 renewed 行。"""
    ledger = ledger_path(policy, repo)
    rows, problems = load_ledger(ledger, policy)
    if problems:
        raise LeaseError("租约账装载红：" + "；".join(problems[:3]))
    chain = ledger_problems(ledger, rows, policy)
    if chain:
        raise LeaseError("租约账链验红：" + "；".join(chain[:3]))
    master_ref = str(policy["params"].get("master_ref", "master"))
    ahead = ahead_fn(repo, master_ref)
    leases = {str(L["lease_id"]): L for L in derive(rows, policy, ahead)}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f"租约 {lease_id} 不在场——无处可续")
    # 终态即拒续：returned 已归还、cancelled 已作废；作废不许复活回 active。
    terminal = set(policy["states"].get("terminal_states", []))
    if str(L["state"]) in terminal:
        raise LeaseError(f"租约 {lease_id} 已是终态（state={L['state']}）——不许续约")
    branch = str(L["branch"])
    code, out = _git(repo, "rev-parse", "--verify", f"refs/heads/{branch}")
    if code != 0:
        raise LeaseError(f"租约 {lease_id} 的分支 {branch} 不在场——续约拒")
    code, tip = _git(repo, "rev-parse", master_ref)
    if code != 0:
        raise LeaseError(f"主分支 {master_ref} 读不出来——续约拒")
    master_tip = tip.strip()
    code, _ = _git(repo, "merge-base", "--is-ancestor", master_tip, branch)
    if code != 0:
        raise LeaseError(f"租约 {lease_id}（分支 {branch}）还没对齐 {master_ref}——"
                         f"真 rebase/merge 在调用方 worktree，工具只记账＋校验，续约拒")
    ts = _utc_now()
    draft = {"lease_id": str(lease_id), "event": "renewed", "ts": ts,
             "branch": branch, "base_commit": master_tip,
             "worktree": str(L["worktree"]), "holder": str(L["holder"]),
             "sealed_at": str(L["sealed_at"]), "run_id": str(L["run_id"]),
             "note": note or f"续约：基线对齐 {master_ref}（{master_tip[:12]}）"}
    return append_event(draft, ledger, policy)


def returned(lease_id: str, *, policy: dict, repo: Path, note: str = "",
             run_id: str = "", branch: str = "", base_commit: str = "",
             worktree: str = "", holder: str = "") -> dict:
    """落一行归还行（收工即归还）——只由 taskbook collect 在合并成功后调。"""
    ledger = ledger_path(policy, repo)
    rows, problems = load_ledger(ledger, policy)
    if problems:
        raise LeaseError("租约账装载红：" + "；".join(problems[:3]))
    chain = ledger_problems(ledger, rows, policy)
    if chain:
        raise LeaseError("租约账链验红：" + "；".join(chain[:3]))
    master_ref = str(policy["params"].get("master_ref", "master"))
    ahead = ahead_fn(repo, master_ref)
    leases = {str(L["lease_id"]): L for L in derive(rows, policy, ahead)}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f"租约 {lease_id} 不在场——归还无对象")
    if str(L["state"]) in policy["states"].get("terminal_states", []):
        raise LeaseError(f"租约 {lease_id} 已是终态（{L['state']}）——不许再归还")
    ts = _utc_now()
    draft = {"lease_id": str(lease_id), "event": str(policy["wiring"]["collect_merged_event"]),
             "ts": ts, "branch": branch or str(L["branch"]),
             "base_commit": base_commit or str(L["base_commit"]),
             "worktree": worktree or str(L["worktree"]),
             "holder": holder or str(L["holder"]),
             "sealed_at": str(L["sealed_at"]), "run_id": run_id or str(L["run_id"]),
             "note": note or "收工即归还（close 五绿＋合并＋清场＋账行）"}
    return append_event(draft, ledger, policy)


# ==========================================================================
# 四之二、取消（P-228）——零提交废弃工地的正规出口
# ==========================================================================
def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


# —— 运行账切库（S3c）：取消前的「在跑会话」判定读 SQLite 流 taskbook-runs ——
# 判据住 core/law/ledger-policy.toml（流声明 taskbook-runs：kind_key=event／entity_key=run_id／
#   库路 SIH_LEDGER_DB）；底座住 py/ledgerdb.py（S1·只求值）。旧账文件降为只读史——只在
#   「流无行／流里没有该 run 的 dispatched 行」时回退（S3b 之前派的老行只在文件里）。
# 库坏（开库红／读红／政策件不合）⇒ 失败关闭：抛 LeaseError，不许当「已停」放行取消。
RUNS_STREAM = "taskbook-runs"


def _runs_db_dispatched(run_id: str) -> list[dict]:
    """读台账库流 taskbook-runs 里该 run 的 dispatched 行（seq 升序；末行＝最新）。

    返回空列表＝「库面没有可判的行」（流未声明／库不在盘／流无行／无该 run 的行）
    ⇒ 调用方回退旧文件读法（迁移期兼容）。
    库面出错 ⇒ 抛 LeaseError（失败关闭，不静默降级成「已停」）。
    """
    if not run_id:
        return []
    ldb = _db_module()
    try:
        pol = ldb.load_policy()
        if RUNS_STREAM not in pol.get("streams", {}):
            return []                       # 流未在政策件声明 ⇒ 库面无此流（回退文件面）
        db_path = Path(ldb.resolve_db_path(pol, None))
        if not db_path.is_file():
            return []                       # 库不在盘 ⇒ 不可用（回退文件面；读面不凭空建库）
        conn = ldb.connect(None, pol)
        try:
            ldb.init_db(conn)
            if ldb.count_events(conn, RUNS_STREAM) == 0:
                return []                   # 流空 ⇒ 回退文件面（迁移期兼容）
            rows: list[dict] = []
            for rec in ldb.iter_events(conn, RUNS_STREAM):
                payload = rec.get("payload")
                if not isinstance(payload, dict):
                    continue
                kind = str(rec.get("kind") or "")
                if str(payload.get("event") or kind) != "dispatched":
                    continue
                rid = str(payload.get("run_id") or rec.get("entity_key") or "")
                if rid != str(run_id):
                    continue
                rows.append(payload)
            return rows
        finally:
            conn.close()
    except ldb.LedgerError as exc:
        raise LeaseError(f"台账库读红（流 {RUNS_STREAM}）：{exc}——取消拒") from exc
    except sqlite3.Error as exc:
        raise LeaseError(f"台账库读红（流 {RUNS_STREAM}）：{exc}——取消拒") from exc


def _runs_file_dispatched(repo: Path, policy: dict, run_id: str) -> list[dict]:
    """旧运行账文件面：该 run 的 dispatched 行（坏行＝失败关闭，与旧读法同一纪律）。"""
    rel = str(policy["wiring"]["taskbook_runs_path"])
    path = repo / rel
    if not path.exists():
        return []
    dispatched: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LeaseError(f"任务书运行账坏行（{rel}）：{exc}——取消拒") from exc
        if isinstance(row, dict) and str(row.get("run_id")) == run_id \
                and row.get("event") == "dispatched":
            dispatched.append(row)
    return dispatched


def _session_pid(row: dict) -> int:
    """运行账行的会话 pid（不是整数＝账坏⇒失败关闭，不许猜 0 当「已停」）。"""
    raw = row.get("session_pid")
    try:
        return int(raw or 0)
    except (TypeError, ValueError) as exc:
        raise LeaseError(f"运行账行的 session_pid 不是整数（{raw!r}）——取消拒") from exc


def _session_stopped(repo: Path, policy: dict, run_id: str) -> bool:
    """运行账里该 run 的会话必须已停；账坏＝失败关闭。

    S3c：判据先读 SQLite 流 taskbook-runs（S3b 起新派单行只进库、旧文件不再接新行——
    只读文件会看不见新会话、把「在跑」误判成「已停」）。库面没有可判的行（流未声明／
    库不在盘／流无行／无该 run 行）⇒ 回退旧文件读法（S3b 之前的老行只在文件里）。
    库面出错 ⇒ 抛 LeaseError（失败关闭，不许当「已停」放行取消）。
    """
    if not run_id:
        return True
    dispatched = _runs_db_dispatched(run_id)
    if not dispatched:
        dispatched = _runs_file_dispatched(repo, policy, run_id)
    if not dispatched:
        return True
    return not _pid_alive(_session_pid(dispatched[-1]))


def _cancel_facts(repo: Path, L: dict) -> tuple[bool, bool, int, str]:
    """取消前事实：(工地干净, 分支身份一致, 基线后提交数, 诊断)。"""
    branch = str(L.get("branch", ""))
    base = str(L.get("base_commit", ""))
    wt = Path(str(L.get("worktree", ""))) if L.get("worktree") else None
    site = bool(wt and wt.is_dir())
    branch_code, _ = _git(repo, "rev-parse", "--verify", f"refs/heads/{branch}")
    branch_exists = branch_code == 0
    if site:
        code, top = _git(wt, "rev-parse", "--show-toplevel")
        if code != 0 or Path(top.strip()).resolve() != wt.resolve():
            return False, False, 0, "工地不是独立 git worktree 或路径身份不符"
        code, cur = _git(wt, "branch", "--show-current")
        if code != 0 or cur.strip() != branch:
            return False, False, 0, "工地当前分支与租约分支不一致"
        code, status = _git(wt, "status", "--porcelain")
        if code != 0:
            return False, False, 0, "工作树状态读不出"
        clean = not status.strip()
    else:
        clean = True
    if not branch_exists:
        if site:
            return clean, False, 0, "工地在盘但分支不在场"
        return clean, True, 0, "工地与分支均不在盘"
    if not base:
        return clean, True, 0, "租约缺基线 commit"
    code, count = _git(repo, "rev-list", "--count", f"{base}..{branch}")
    if code != 0:
        return clean, True, 0, "基线后提交数读不出"
    try:
        commits = int(count.strip())
    except ValueError:
        return clean, True, 0, "基线后提交数不是整数"
    return clean, True, commits, ""


def cancel(lease_id: str, *, policy: dict, repo: Path, reason: str = "") -> dict:
    """正规取消零提交废弃工地：四道安全闸全过才清场并落 cancelled 终态。"""
    ledger = ledger_path(policy, repo)
    rows, problems = load_ledger(ledger, policy)
    if problems:
        raise LeaseError("租约账装载红：" + "；".join(problems[:3]))
    chain = ledger_problems(ledger, rows, policy)
    if chain:
        raise LeaseError("租约账链验红：" + "；".join(chain[:3]))
    master_ref = str(policy["params"].get("master_ref", "master"))
    leases = {str(L["lease_id"]): L for L in derive(rows, policy, ahead_fn(repo, master_ref))}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f"租约 {lease_id} 不在场——取消无对象")
    terminal = set(policy["states"].get("terminal_states", []))
    if str(L["state"]) in terminal:
        if str(L["state"]) == str(policy["cancel"]["event"]):
            prior = [r for r in rows if str(r.get("lease_id")) == str(lease_id)
                     and r.get("event") == policy["cancel"]["event"]]
            if prior:
                return prior[-1]
        raise LeaseError(f"租约 {lease_id} 已是终态（{L['state']}）——不许取消")
    if not _session_stopped(repo, policy, str(L.get("run_id", ""))):
        raise LeaseError(f"租约 {lease_id} 的会话仍在跑——取消拒（先停会话）")
    clean, identity, commits, diag = _cancel_facts(repo, L)
    if diag:
        raise LeaseError(f"租约 {lease_id} 取消事实不清：{diag}——取消拒")
    if not identity:
        raise LeaseError(f"租约 {lease_id} 分支身份不一致——取消拒")
    if policy["cancel"]["require_clean"] and not clean:
        raise LeaseError(f"租约 {lease_id} 的工作树脏——取消拒（先处理未提交改动）")
    if policy["cancel"]["require_zero_commits"] and commits != 0:
        raise LeaseError(f"租约 {lease_id} 基线后有 {commits} 笔提交——取消拒（改走 collect 验收）")
    wt_text = str(L.get("worktree", ""))
    branch = str(L.get("branch", ""))
    if policy["cancel"]["remove_worktree"] and wt_text and Path(wt_text).is_dir():
        code, out = _git(repo, "worktree", "remove", wt_text)
        if code != 0:
            raise LeaseError(f"租约 {lease_id} 清场红（git worktree remove）：{out[-240:]}——未落取消账")
    if policy["cancel"]["delete_branch"]:
        code, _ = _git(repo, "rev-parse", "--verify", f"refs/heads/{branch}")
        if code == 0:
            code, out = _git(repo, "branch", "-d", branch)
            if code != 0:
                raise LeaseError(f"租约 {lease_id} 删分支红：{out[-240:]}——未落取消账")
    ts = _utc_now()
    draft = {"lease_id": str(lease_id), "event": str(policy["cancel"]["event"]),
             "ts": ts, "branch": branch, "base_commit": str(L.get("base_commit", "")),
             "worktree": wt_text, "holder": str(L.get("holder", "")),
             "sealed_at": str(L.get("sealed_at", "")), "run_id": str(L.get("run_id", "")),
             "note": reason or f"正规取消：零提交／干净／已停（基线后 {commits} 笔）"}
    return append_event(draft, ledger, policy)


# ==========================================================================
# 五、扫场三态（只报不执；--fix 才动，且只走既有 git 通道）
# ==========================================================================
def _site_on_disk(lease_row: dict) -> bool:
    path = str(lease_row.get("worktree", ""))
    return bool(path) and Path(path).is_dir()


def _branch_merged(repo: Path, branch: str, master_ref: str) -> bool:
    """分支已合入主分支＝真合（或分支已不在盘＝没什么可合的）。"""
    if not branch:
        return False
    code, _ = _git(repo, "rev-parse", "--verify", f"refs/heads/{branch}")
    if code != 0:
        return True                      # 分支已不在场：没有未合的东西
    code, _ = _git(repo, "merge-base", "--is-ancestor", branch, master_ref)
    return code == 0


def classify(site_on_disk: bool, merged: bool, policy: dict) -> str:
    """扫场三态判定（判据住政策件的处置闭集；序＝工地不在盘 → 盘在未合 → 已合未拆）。"""
    disps = list(policy["sweep"]["dispositions"])
    auto, human, clean = disps[0], disps[1], disps[2]
    if not site_on_disk:
        return auto
    if not merged:
        return human
    return clean


def sweep(*, policy: dict, repo: Path, fix: bool = False) -> dict:
    """扫场巡检：出三态报告；--fix 时 auto_clean／clean 类走既有 git 通道，人判类永不动。"""
    ledger = ledger_path(policy, repo)
    rows, problems = load_ledger(ledger, policy)
    if problems:
        raise LeaseError("租约账装载红：" + "；".join(problems[:3]))
    chain = ledger_problems(ledger, rows, policy)
    if chain:
        raise LeaseError("租约账链验红：" + "；".join(chain[:3]))
    master_ref = str(policy["params"].get("master_ref", "master"))
    ahead = ahead_fn(repo, master_ref)
    leases = derive(rows, policy, ahead)
    targets = list(policy["sweep"]["target_states"])
    disps = list(policy["sweep"]["dispositions"])
    auto, human, clean = disps[0], disps[1], disps[2]
    report: list[dict] = []
    actions: list[dict] = []
    for L in leases:
        if str(L["state"]) in policy["states"].get("terminal_states", []):
            continue
        site = _site_on_disk(L)
        merged = _branch_merged(repo, str(L["branch"]), master_ref)
        disp = classify(site, merged, policy)
        item = {"lease_id": L["lease_id"], "branch": L["branch"], "state": L["state"],
                "drift": L["drift"], "worktree": L["worktree"],
                "site_on_disk": site, "merged": merged, "disposition": disp,
                "actionable": str(L["state"]) in targets and disp in (auto, clean),
                "actions": []}
        report.append(item)
    if not fix:
        return {"leases": report, "actions": [], "fix": False,
                "note": "只报不执：报告模式一件东西都不动、不写账"}
    for item in report:
        lid = item["lease_id"]
        if not item["actionable"]:
            if item["disposition"] == human:
                item["actions"] = []          # 人判类：永不动
            continue
        did: list[str] = []
        if item["disposition"] == auto:
            code, out = _git(repo, "worktree", "prune")
            if code == 0:
                did.append("git-worktree-prune")
            else:
                item["actions"] = []
                item["error"] = f"git worktree prune 红：{out[-200:]}"
        elif item["disposition"] == clean:
            wt = str(item["worktree"])
            branch = str(item["branch"])
            code, out = _git(repo, "worktree", "remove", wt)
            if code != 0:
                item["error"] = f"git worktree remove 红：{out[-200:]}"
            else:
                did.append("git-worktree-remove")
                code, out = _git(repo, "branch", "-d", branch)
                if code != 0:
                    item["error"] = f"git branch -d 红：{out[-200:]}"
                else:
                    did.append("git-branch-delete")
        item["actions"] = did
        if not did:
            continue
        # 扫场只判到期（LSE-04）：归还行（returned）只由 taskbook collect 落——
        #   归还的四条件里有 close 五绿，扫场不知道（不许替人认验收）。
        ev = str(policy["sweep"]["expired_event"])
        L = next((x for x in leases if x["lease_id"] == lid), None)
        if L is None or L["state"] == ev:
            continue
        ts = _utc_now()
        draft = {"lease_id": lid, "event": ev, "ts": ts,
                 "branch": str(L["branch"]), "base_commit": str(L["base_commit"]),
                 "worktree": str(L["worktree"]), "holder": str(L["holder"]),
                 "sealed_at": str(L["sealed_at"]), "run_id": str(L["run_id"]),
                 "note": f"扫场处置 {item['disposition']}：{'、'.join(did)}"}
        append_event(draft, ledger, policy)
        actions.append({"lease_id": lid, "disposition": item["disposition"],
                        "actions": did, "event": ev})
    return {"leases": report, "actions": actions, "fix": True,
            "note": "只走既有 git 通道；人判类零动作"}


# ==========================================================================
# 六、命令面
# ==========================================================================
def cmd_status(policy: dict, repo: Path) -> int:
    ledger = ledger_path(policy, repo)
    rows, problems = load_ledger(ledger, policy)
    chain = ledger_problems(ledger, rows, policy)
    master_ref = str(policy["params"].get("master_ref", "master"))
    leases = derive(rows, policy, ahead_fn(repo, master_ref))
    print(f"  租约 {len(leases)} 张｜账 {len(rows)} 行｜账路 {ledger}")
    if _is_db_ledger(ledger):
        print(f"  台账流 {DB_STREAM}｜库 {_db_path_label()}｜旧账 {ledger}（只读史）")
    print(f"  {'租约':<16} {'态':<9} {'漂移':>4}  {'分支':<24} 持有者")
    for L in leases:
        print(f"  {L['lease_id']:<16} {L['state']:<9} {L['drift']:>4}  "
              f"{L['branch']:<24} {L['holder']}")
    red = problems + chain
    for p in red:
        print(f"  [RED] {p}")
    if red:
        return emit("reject", {"leases": leases, "rows": len(rows), "problems": red}, 1)
    return emit("ok", {"leases": leases, "rows": len(rows)}, 0)


def cmd_renew(policy: dict, repo: Path, argv: list[str]) -> int:
    if len(argv) != 1 or not argv[0].strip():
        return emit("usage", "lease renew <lease_id>", 2)
    try:
        row = renew(argv[0], policy=policy, repo=repo)
    except LeaseError as exc:
        print(f"  [RED] {exc}")
        return emit("reject", str(exc), 1)
    print(f"  已续约 {row['lease_id']}：基线对齐 {row['base_commit'][:12]}")
    return emit("ok", row, 0)


def cmd_sweep(policy: dict, repo: Path, argv: list[str]) -> int:
    fix = False
    for a in argv:
        if a == "--fix":
            fix = True
        else:
            return emit("usage", "lease sweep [--fix]", 2)
    try:
        res = sweep(policy=policy, repo=repo, fix=fix)
    except LeaseError as exc:
        print(f"  [RED] {exc}")
        return emit("reject", str(exc), 1)
    print(f"  扫场：{len(res['leases'])} 张在手租约（{'--fix：走既有 git 通道' if fix else '只报不执'}）")
    for L in res["leases"]:
        mark = "!" if L["actionable"] else " "
        print(f"  {mark} {L['lease_id']:<16} {L['state']:<9} 漂移{L['drift']:>4}  "
              f"处置={L['disposition']:<12} 工地={'在' if L['site_on_disk'] else '不在'}"
              f"  合={'是' if L['merged'] else '否'}")
        if L.get("error"):
            print(f"      [RED] {L['error']}")
    if res["actions"]:
        for a in res["actions"]:
            print(f"  [ACT] {a['lease_id']}：{'、'.join(a['actions'])}（落 {a['event']} 行）")
    else:
        print(f"  {res['note']}")
    return emit("ok", res, 0)


def cmd_cancel(policy: dict, repo: Path, argv: list[str]) -> int:
    if len(argv) not in (1, 3) or not argv[0].strip() or (len(argv) == 3 and argv[1] != "--reason"):
        return emit("usage", "lease cancel <lease_id> [--reason 理由]", 2)
    reason = argv[2] if len(argv) == 3 else ""
    try:
        row = cancel(argv[0], policy=policy, repo=repo, reason=reason)
    except LeaseError as exc:
        print(f"  [RED] {exc}")
        return emit("reject", str(exc), 1)
    print(f"  已正规取消 {row['lease_id']}：{row['note']}")
    return emit("ok", row, 0)


def selftest() -> int:
    """负例自证（闸可杀）：坏料必被抓住——不自己证明自己。"""
    out: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        out.append((name, bool(ok), str(detail)))

    policy = load_policy(POLICY)
    states = policy["states"]
    # 夹具一：两张同分支租约（一张已归还）→ 排他放行；都不归还 → 排他点名
    leases = [{"lease_id": "ls-a", "branch": "law/x", "state": "returned"},
              {"lease_id": "ls-b", "branch": "law/x", "state": "stale"}]
    rec("闸可杀·同分支已有未归还租约即点名（LSE-01）",
        "ls-b" in check_exclusive(leases, "law/x", policy), check_exclusive(leases, "law/x", policy))
    rec("对照·同分支只有已归还租约即放行（LSE-01 不误伤）",
        check_exclusive([{"lease_id": "ls-a", "branch": "law/x", "state": "returned"}],
                        "law/x", policy) == "", "已归还的租约不占分支")

    # 夹具二：在手租约数达上限 → 押金点名
    limit = int(policy["params"]["deposit_max_active"])
    held = [{"lease_id": f"ls-{i}", "branch": f"law/{i}", "state": "active"}
            for i in range(limit)]
    rec("闸可杀·在手租约达上限即点名（LSE-06）",
        str(limit) in check_deposit(held, policy), check_deposit(held, policy))
    rec("对照·在手租约未达上限即放行（LSE-06 不误伤）",
        check_deposit(held[:max(0, limit - 1)], policy) == "", "未超限不点��")

    # 夹具三：漂移达阈值 → 推导滞涨；续约后回到 active
    rows = [{"lease_id": "ls-c", "event": "sealed", "base_commit": "b0",
             "branch": "law/c", "worktree": "", "holder": "g", "sealed_at": "t",
             "run_id": "r", "note": "", "ts": "t"}]
    drift_state = str(states["drift_state"])
    st = derive(rows, policy, lambda L: int(policy["params"]["drift_threshold_commits"]))
    rec("闸可杀·漂移达阈值即判滞涨（LSE-03）",
        st and st[0]["state"] == drift_state, str(st))
    st = derive(rows, policy, lambda L: 0)
    rec("对照·未漂移不判滞涨（LSE-03 不误伤）",
        st and st[0]["state"] != drift_state, str(st))

    # 夹具四：篡改账行 → 链验红
    body = dict(rows[0])
    body["prev"] = str(policy["ledger"]["genesis"])
    body["hash"] = row_hash(body, body["prev"])
    rec("对照·新账链验即过",
        not chain_problems([body], policy), str(chain_problems([body], policy)))
    tampered = dict(body)
    tampered["base_commit"] = "0" * 40
    rec("闸可杀·篡改中间行即链验红（账本防改）",
        any("hash" in p for p in chain_problems([tampered], policy)),
        str(chain_problems([tampered], policy)))

    # 夹具五：政策件缺段／越闭集 → 拒载
    try:
        load_policy(Path("/nonexistent/lease-policy.toml"))
        rec("闸可杀·政策件缺件即拒载", False, "缺件竟装载过了")
    except LeaseError as exc:
        rec("闸可杀·政策件缺件即拒载", "缺件" in str(exc), str(exc))

    red = [n for n, ok, _ in out if not ok]
    for name, ok, detail in out:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"   ← {detail}" if not ok else ""))
    if red:
        return emit("reject", {"negative_fixtures": [{"name": n, "ok": ok, "detail": d}
                                                    for n, ok, d in out], "red": red}, 1)
    return emit("ok", {"negative_fixtures": [{"name": n, "ok": ok} for n, ok, _ in out]}, 0)


def main(argv: list[str]) -> int:
    args = list(argv)
    try:
        policy = load_policy(POLICY)
    except LeaseError as exc:
        print(f"  [RED] {exc}")
        return emit("reject", str(exc), 2)
    if not args:
        print(__doc__.splitlines()[0])
        print("用法：python3 py/lease.py <status|renew|cancel|sweep|--selftest> [参数…]")
        return emit("usage", "无参即用法", 2)
    if args[0] == "--selftest":
        return selftest()
    if args[0] == "status":
        if len(args) > 1:
            return emit("usage", "lease status", 2)
        return cmd_status(policy, ROOT)
    if args[0] == "renew":
        return cmd_renew(policy, ROOT, args[1:])
    if args[0] == "cancel":
        return cmd_cancel(policy, ROOT, args[1:])
    if args[0] == "sweep":
        return cmd_sweep(policy, ROOT, args[1:])
    return emit("usage", f"不认得子命令 {args[0]!r}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
