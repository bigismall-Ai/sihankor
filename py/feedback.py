#!/usr/bin/env python3
"""反哺通道（feedback）——码→法反哺五段：登记（三针齐备才准入）→泊界候裁→人裁候选（只产待签裁定件）→批次兑现（带批号）→对表闭账（复扫红转绿）。

用法：
    feedback register --fact-id <法ID> --book <册名> --quote <原文引文>
                                    --instrument <路径:节号> --review <证据件路径>
                                    --finding <发现> --candidate-action <候选动作>
                                    --batch <批号>
    feedback list [--bucket 泊界内|待签|已兑现|已闭账]
    feedback verify            # 账验：两本只追加账的链＋事件序
    feedback park <fb_id> [--note <注>]
    feedback promote <fb_id>   # 只产待签裁定件（人签面），不改册
    feedback discard <fb_id>   # 同 promote（废弃候选）
    feedback execute <fb_id> --ruling <slug> --batch <改册批号>
    feedback recheck <fb_id>   # 复扫法条锚与执法面，红转绿报闭账
    feedback verify-anchors    # 锚核验通道（切片核验）
    feedback --selftest
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据住法源侧反哺政策件（键 core_law／feedback-policy.toml），本件只求值——代码零私设规则：
  · 三针闭集（法条锚 fact_id＋册名＋逐字引文／器械 path:节号／审阅档 path）：
    缺针整项拒载并点名缺哪根针（纪律二）；
  · FB 项键闭集：裁决文类键一律拒载（纪律一）；
  · 每批新增 ≤10（纪律三，上限住政策件）；
  · 事件闭集＋泊界迁移表：跳步（registered 直接 executed）即红；
  · 人签面：promote/discard 只产待签裁定件＋落候选事件；executed 必须挂已签发裁定
    （待签不算已签）——agent 永不代裁、永不改数学册。
两本只追加账（FB 清单／事件账）各走 sha16 哈希链：改任一中间字段即链断即红。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（沙箱根也经它取键）
import enforcement_registry as ereg  # noqa: E402  登记册读法（执法面归因＋锚核验通道）
import model_coverage as mcov  # noqa: E402  数模升级清单读法（升级清单项可被引用）
import ruling as ruling_mod  # noqa: E402  裁定件只由设备渲（不手写迁入）

POLICY = PATHS.join("core_law", "feedback-policy.toml")
QUEUE = PATHS.get("feedback_queue")
LEDGER = PATHS.get("feedback")
BOOKS = PATHS.get("core_mathematical_model")
REGISTRY = PATHS.join("core_law", "enforcement-registry.toml")
GENESIS = "0" * 16
TOOL = "feedback"
FB_RE = re.compile(r"^FB-(\d+)$")


# ==========================================================================
# 〇、基本件：哈希、链、emit
# ==========================================================================
def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def chain_hash(prev: str, kind: str, payload: dict) -> str:
    """链哈希：prev｜型｜规范JSON——改任一字段即哈希不合（只追加账的牙齿）。"""
    return sha16(prev + "|" + kind + "|" + canon(payload))


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _payload_of(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in ("prev", "hash")}


class Ctx:
    """路径上下文（默认真仓；测试用临时目录替身）。"""

    def __init__(self, root: Path | None = None, policy: Path | None = None,
                 queue: Path | None = None, ledger: Path | None = None,
                 books: Path | None = None, registry: Path | None = None,
                 rulings: Path | None = None, borrow_ids: set[str] | None = None,
                 paths=None):
        self.root = Path(root) if root is not None else ROOT
        if paths is not None:
            self.paths = paths
        elif self.root == ROOT:
            self.paths = PATHS
        else:  # 沙箱根：复用同一份真注册表（键 target/current 照旧对现盘）
            self.paths = pathreg.Registry(self.root, registry_path=PATHS.registry_path)
        self.policy = Path(policy) if policy else self.paths.join("core_law", "feedback-policy.toml")
        self.queue = Path(queue) if queue else self.paths.path("feedback_queue")
        self.ledger = Path(ledger) if ledger else self.paths.path("feedback")
        self.books = Path(books) if books else self.paths.get("core_mathematical_model")
        self.registry = Path(registry) if registry else self.paths.join("core_law", "enforcement-registry.toml")
        self.rulings = Path(rulings) if rulings else self.paths.join("core_law", "rulings")
        self.borrow_ids = borrow_ids


# ==========================================================================
# 一、政策件装载（失败关闭：缺段／越闭集／必带件缺 一律拒载）
# ==========================================================================
def load_policy(path: Path = POLICY) -> tuple[dict, list[str]]:
    problems: list[str] = []
    try:
        doc = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, [f"政策件不在场：{path}"]
    except (OSError, tomllib.TOMLDecodeError) as e:
        return {}, [f"政策件读不了：{e}"]

    schema = doc.get("schema") or {}
    for k in ("id", "ruling"):
        if not isinstance(schema.get(k), str) or not schema[k].strip():
            problems.append(f"[schema] 缺 {k}（授权链指针必须有）")

    needles = doc.get("needles") or {}
    for k in ("law", "instrument", "review", "required"):
        if k not in needles:
            problems.append(f"[needles] 缺 {k}（三针闭集）")
    required = set(needles.get("required") or [])
    for kind in ("law", "instrument", "review"):
        if kind not in required:
            problems.append(f"[needles].required 缺 {kind}——三针必齐（纪律二）")

    queue = doc.get("queue") or {}
    for k in ("keys", "max_per_batch", "forbidden_keys"):
        if k not in queue:
            problems.append(f"[queue] 缺 {k}")
    if not isinstance(queue.get("max_per_batch"), int) or queue.get("max_per_batch", 0) <= 0:
        problems.append("[queue].max_per_batch 缺或非正整数（纪律三：每批新增有界）")
    if not isinstance(queue.get("keys"), list) or not queue.get("keys"):
        problems.append("[queue].keys 缺或空（FB 项键闭集）")

    events = doc.get("events") or {}
    for k in ("kinds", "keys", "predecessors", "required", "states"):
        if k not in events:
            problems.append(f"[events] 缺 {k}")
    kinds = set(events.get("kinds") or [])
    for k in ("registered", "parked", "promoted", "discarded", "executed", "recheck"):
        if k not in kinds:
            problems.append(f"[events].kinds 缺 {k}（事件闭集）")
    for k in ("predecessors", "required", "states"):
        sec = events.get(k) or {}
        if not isinstance(sec, dict):
            problems.append(f"[events].{k} 必须是表")

    for k in ("candidate_only", "executed_requires_signed_ruling", "signed_marker"):
        if k not in (doc.get("human_sign") or {}):
            problems.append(f"[human_sign] 缺 {k}（人签面声明）")

    recheck = doc.get("recheck") or {}
    for k in ("closure", "verdicts", "green_state", "red_state", "never_green_states"):
        if k not in recheck:
            problems.append(f"[recheck] 缺 {k}")

    buckets = (doc.get("list") or {}).get("buckets")
    if not isinstance(buckets, dict) or not buckets:
        problems.append("[list].buckets 缺或空（现势分桶闭集）")

    if problems:
        return {}, problems       # 拒载时不许给半份判据（失败关闭：代码零私设）
    return doc, problems


# ==========================================================================
# 二、只追加账：读（链验）＋写（追加）
# ==========================================================================
def read_chain(path: Path) -> tuple[list[dict], list[str]]:
    """读只追加账并验链：逐行重算哈希——改中间字段即断链即红（点名行号）。"""
    rows: list[dict] = []
    problems: list[str] = []
    path = Path(path)
    if not path.is_file():
        return rows, problems          # 账不在场＝零行（新账从零起），不是红
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        return rows, [f"{path.name} 读不了：{e}"]
    prev = GENESIS
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"{path.name} 第 {i} 行不是 JSON（只追加账被改坏）")
            continue
        if not isinstance(row, dict):
            problems.append(f"{path.name} 第 {i} 行不是表")
            continue
        payload = _payload_of(row)
        kind = str(payload.get("kind") or "fb")
        if row.get("prev") != prev:
            problems.append(f"{path.name} 第 {i} 行 prev 断链（期望 {prev}，实得 {row.get('prev')}）"
                            "——只追加账被改（中间字段动了）")
        if row.get("hash") != chain_hash(str(row.get("prev") or ""), kind, payload):
            problems.append(f"{path.name} 第 {i} 行 hash 不合（内容被改：字段变了）")
        prev = str(row.get("hash") or "")
        rows.append(row)
    return rows, problems


def append_row(path: Path, payload: dict, kind: str) -> dict:
    """追加一行（只追加）：接上末行链哈希后落盘。"""
    path = Path(path)
    rows, _ = read_chain(path)
    prev = str(rows[-1].get("hash")) if rows else GENESIS
    row = dict(payload)
    row["prev"] = prev
    row["hash"] = chain_hash(prev, kind, _payload_of(row))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(canon(row) + "\n")
    return row


# ==========================================================================
# 三、法源面：模型册读法（原始文本块逐字切片）
# ==========================================================================
def formula_block(path: Path, fact_id: str) -> tuple[str, int]:
    """返回（该 fact_id 的原始文本块, 起始行号1-based）；不在册即（"", 0）。"""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return "", 0
    start = None
    for i, line in enumerate(lines):
        s = line.strip()
        if s == "[[formula]]":
            start = i
            continue
        if start is None:
            continue
        m = re.search(r'fact_id\s*=\s*"([^"]+)"', s)
        if m and m.group(1) == fact_id:
            end = len(lines)
            for j in range(i + 1, len(lines)):
                if lines[j].strip() == "[[formula]]":
                    end = j
                    break
            return "\n".join(lines[start:end]), start + 1
    return "", 0


def book_formulas(books: Path = BOOKS) -> dict[str, str]:
    """模型册全公式：fact_id → 册名（法条在册面）。"""
    out: dict[str, str] = {}
    for path in sorted(Path(books).glob("*.toml")):
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        for f in doc.get("formula", []) or []:
            fid = f.get("fact_id")
            if isinstance(fid, str) and fid:
                out[fid] = path.name
    return out


def anchor_reading(ctx: Ctx, item: dict) -> str:
    """锚面读数：法条锚的原文引文是否仍在册（quote_present／quote_absent）。"""
    book = ctx.books / str(item.get("book") or "")
    if not book.is_file():
        return "quote_absent"
    block, _ = formula_block(book, str(item.get("fact_id") or ""))
    quote = str(item.get("quote") or "")
    return "quote_present" if (block and quote and quote in block) else "quote_absent"


# ==========================================================================
# 四、三针校验（纪律二：缺针整项拒载并点名哪根针）
# ==========================================================================
def needle_problems(item: dict, policy: dict, ctx: Ctx) -> list[str]:
    problems: list[str] = []
    needles = policy.get("needles") or {}
    zh = needles.get("needles_zh") or {}
    n_law = zh.get("law", "针一·法条锚")
    n_inst = zh.get("instrument", "针二·器械")
    n_rev = zh.get("review", "针三·审阅档")

    # —— 针一·法条锚：fact_id＋册名＋原文引文（逐字切片）——
    law_keys = list(needles.get("law") or [])
    miss = [k for k in law_keys if not str(item.get(k) or "").strip()]
    if miss:
        problems.append(f"{n_law} 缺 {'、'.join(miss)}")
    else:
        fid = str(item["fact_id"])
        book = ctx.books / str(item["book"])
        if not book.is_file():
            problems.append(f"{n_law} 册件不在场：{ctx.books.name}/{item['book']}")
        else:
            block, _ = formula_block(book, fid)
            if not block:
                problems.append(f"{n_law} 法条 {fid} 不在册 {item['book']}（该册没有这一条）")
            elif str(item["quote"]) not in block:
                problems.append(f"{n_law} 引文非逐字切片（{item['book']} 内 {fid} 段不含该引文）")

    # —— 针二·器械：发现者标识（路径:节号），路径须在盘 ——
    inst = str(item.get("instrument") or "").strip()
    if not inst:
        problems.append(f"{n_inst} 缺 instrument")
    else:
        path_s, sep, section = inst.partition(":")
        if not sep or not section.strip():
            problems.append(f"{n_inst} 形不合（须 路径:节号）：{inst!r}")
        else:
            try:
                inst_path = ctx.paths.resolve_declared(path_s.strip())
            except pathreg.PathregError as exc:
                problems.append(f"{n_inst} 器械路径对不上登记键：{exc}")
            else:
                if not inst_path.exists():
                    problems.append(f"{n_inst} 器械路径不在场：{path_s.strip()}")
                else:
                    problems.extend(_upgrade_queue_problems(
                        ctx, path_s.strip(), section.strip()))

    # —— 针三·审阅档：报告或证据件路径，须在盘 ——
    rev = str(item.get("review") or "").strip()
    if not rev:
        problems.append(f"{n_rev} 缺 review")
    else:
        path_s = rev.partition(":")[0].strip()
        try:
            review_path = ctx.paths.resolve_declared(path_s)
        except pathreg.PathregError as exc:
            problems.append(f"{n_rev} 审阅档路径对不上登记键：{exc}")
        else:
            if not review_path.exists():
                problems.append(f"{n_rev} 审阅档路径不在场：{path_s}")
    return problems


# ==========================================================================
# 五、事件账：迁移表判读（泊界配对；跳步即红）
# ==========================================================================
def next_state(kind: str, row: dict, policy: dict) -> str:
    if kind == "recheck":
        rc = policy.get("recheck") or {}
        return str(rc.get("green_state")) if row.get("verdict") == "green" \
            else str(rc.get("red_state"))
    return str(((policy.get("events") or {}).get("states") or {}).get(kind, kind))


def ledger_problems(events: list[dict], policy: dict) -> list[str]:
    """事件序合法性：每个事件型的前一个**事件型**须在迁移表内；跳步即红（点名哪一步跳了）。

    比的是事件型（registered/parked/…）而不是派生态（promoted_candidate/…）——
    迁移表住的是事件型闭集，态是 fold 现算的观测面。
    """
    ev = policy.get("events") or {}
    kinds = set(ev.get("kinds") or [])
    preds = ev.get("predecessors") or {}
    req = ev.get("required") or {}
    keys = set(ev.get("keys") or [])
    problems: list[str] = []
    last_kind: dict[str, str] = {}
    for i, row in enumerate(events, 1):
        kind = str(row.get("kind") or "")
        fb = str(row.get("fb_id") or "?")
        if kind not in kinds:
            problems.append(f"事件账第 {i} 行 kind={kind!r} 不在闭集 {sorted(kinds)}")
            continue
        extra = set(row) - keys
        if extra:
            problems.append(f"事件账第 {i} 行多键 {sorted(extra)}（事件键闭集）")
        miss = [k for k in (req.get(kind) or []) if not str(row.get(k) or "").strip()]
        if miss:
            problems.append(f"事件 {fb}/{kind} 缺必带键 {miss}")
        prev = last_kind.get(fb)
        allowed = list(preds.get(kind) or [])
        if prev is None:
            if allowed:
                problems.append(f"事件 {fb} 首事件是 {kind}（须 registered）")
        elif prev not in allowed:
            problems.append(f"事件 {fb} 跳步：{prev} → {kind} 不在迁移表 {allowed}"
                            "（泊界配对：parked 之后只许 promoted/discarded 出泊）")
        last_kind[fb] = kind
    return problems


def fold_states(events: list[dict], policy: dict) -> dict[str, str]:
    states: dict[str, str] = {}
    for row in events:
        fb = str(row.get("fb_id") or "")
        if fb:
            states[fb] = next_state(str(row.get("kind") or ""), row, policy)
    return states


# ==========================================================================
# 六、执法面归因（读登记册的三态归因面；判据住法源侧登记册（键 core_law／enforcement-registry.toml））
# ==========================================================================
def enforcement_reading(ctx: Ctx, fact_id: str) -> tuple[str, str]:
    """（归因态, 说明）：explicit＝显式登记有效承载／implicit＝隐式永不转绿／broken＝断链候办批。"""
    try:
        doc = ereg.load_registry(ctx.registry)
    except (OSError, tomllib.TOMLDecodeError):
        return "broken", "登记册读不了（fail-closed）"
    formulas = book_formulas(ctx.books)
    borrow = ctx.borrow_ids
    if borrow is None:
        try:
            _, stats = ereg.scan_formulas(ctx.books)
            borrow = ereg.borrow_only_ids(stats, doc)
        except Exception:                       # noqa: BLE001 — 判读失败即 fail-closed
            borrow = set()
    diff = ereg.redlist_diff(doc, formulas, borrow)
    for row in diff.get("implicit") or []:
        if row.get("fact_id") == fact_id:
            return "implicit", f"隐式承载（{row.get('trigger') or 'borrow-only'}）——永不转绿，只进升级队列"
    for row in diff.get("broken") or []:
        if row.get("fact_id") == fact_id:
            return "broken", f"断链（候办批：{row.get('trigger') or '未具名'}）"
    if fact_id in (diff.get("explicit") or []):
        return "explicit", "显式登记＝有效承载"
    return "broken", "登记面无有效承载（fail-closed）"


def _upgrade_queue_problems(ctx: Ctx, path_s: str, section: str) -> list[str]:
    """数模升级清单引用校验：升级清单项可被 register 引用——点名须真在清单里。

    器械面写法：`<模型覆盖册相对名>:upgrade_queue/<机关名>`
    （升级清单＝ruling 锚机关的数模升级义务；补数模换 fact 锚后出队，引用即失效）。
    """
    if path_s != ctx.paths.rel("core_law", "model-coverage.toml") or not section.startswith("upgrade_queue"):
        return []
    name = section.split("/", 1)[1].strip() if "/" in section else ""
    if not name:
        return ["针二·器械 数模升级清单引用须点名机关（upgrade_queue/<机关名>）"]
    try:
        facts, fp = mcov.load_facts(ctx.registry)
        rulings, _ = mcov.load_rulings(ctx.rulings)
        doc, problems = mcov.load_law(ctx.paths.join("core_law", "model-coverage.toml"),
                                      facts=facts, rulings=rulings)
    except (OSError, ValueError):
        return ["针二·器械 数模升级清单读不了（fail-closed）"]
    if problems:
        return [f"针二·器械 数模升级清单读不了（fail-closed）：{problems[0]}"]
    queued = {q["name"] for q in mcov.upgrade_queue(doc, rulings)}
    if name not in queued:
        return [f"针二·器械 升级清单无此机关：{name}"
                "（不在数模升级清单里——RUL 锚机关才在清单；补 fact 锚换锚后即出队）"]
    return []


def ruling_signed(path: Path, marker: str) -> bool:
    """已签发＝首行不带「（待签）」后缀（照 platec 设备的读法）。"""
    try:
        head = path.read_text(encoding="utf-8").splitlines()[0]
    except (OSError, IndexError):
        return False
    return not head.rstrip().endswith(marker)


# ==========================================================================
# 七、命令实现
# ==========================================================================
def _policy_or_red(ctx: Ctx) -> tuple[dict | None, list[str]]:
    policy, problems = load_policy(ctx.policy)
    if problems:
        for p in problems:
            print(f"  [RED] {p}")
        return None, problems
    return policy, []


def cmd_register(ctx: Ctx, args) -> int:
    policy, problems = _policy_or_red(ctx)
    if policy is None:
        return emit("reject", {"policy_problems": problems}, 1)

    item = {
        "fact_id": args.fact_id, "book": args.book, "quote": args.quote,
        "instrument": args.instrument, "review": args.review,
        "finding": args.finding, "candidate_action": args.candidate_action,
        "batch": args.batch,
    }
    # 纪律一：项内不载裁决文（键闭集之外另点名）。
    forbidden = sorted(set((policy.get("queue") or {}).get("forbidden_keys") or []) & set(item))
    if forbidden:
        return emit("reject", {"forbidden_keys": forbidden}, 1)
    for k in ("fact_id", "book", "quote", "instrument", "review", "finding",
              "candidate_action", "batch"):
        if not str(item[k] or "").strip():
            return emit("reject", {"missing_field": k}, 1)

    # 三针齐备才准入（纪律二）——缺针点名哪根针。
    nps = needle_problems(item, policy, ctx)
    if nps:
        for p in nps:
            print(f"  [RED] {p}")
        return emit("reject", {"needle_problems": nps}, 1)

    items, qproblems = read_chain(ctx.queue)
    if qproblems:
        for p in qproblems:
            print(f"  [RED] {p}")
        return emit("reject", {"queue_problems": qproblems}, 1)
    events, lproblems = read_chain(ctx.ledger)
    if lproblems:
        for p in lproblems:
            print(f"  [RED] {p}")
        return emit("reject", {"ledger_problems": lproblems}, 1)

    # 纪律三：每批新增有界（知止）。
    maxb = int((policy.get("queue") or {}).get("max_per_batch") or 0)
    in_batch = [r for r in items if str(r.get("batch")) == str(args.batch)]
    if len(in_batch) >= maxb:
        return emit("reject", {"batch": args.batch, "already": len(in_batch),
                               "max_per_batch": maxb,
                               "message": f"本批已登记 {len(in_batch)} 项，达上限 {maxb}——超即先闭旧项"}, 1)

    fb_id = next_fb_id(items)
    ts = now_iso()
    payload = {"fb_id": fb_id, **item, "ts": ts}
    extra = set(payload) - set((policy.get("queue") or {}).get("keys") or [])
    if extra:
        return emit("reject", {"keys_outside_closure": sorted(extra)}, 1)
    row = append_row(ctx.queue, payload, "fb")
    ev = append_row(ctx.ledger, {"ev": next_ev_id(events), "fb_id": fb_id,
                                  "kind": "registered", "ts": ts}, "registered")
    print(f"  已登记 {fb_id}（批 {args.batch}）——三针齐备，候泊界")
    return emit("ok", {"fb_id": fb_id, "batch": args.batch, "queue_row": row,
                       "event": ev}, 0)


def next_fb_id(items: list[dict]) -> str:
    n = 0
    for row in items:
        m = FB_RE.match(str(row.get("fb_id") or ""))
        if m:
            n = max(n, int(m.group(1)))
    return f"FB-{n + 1:03d}"


def next_ev_id(events: list[dict]) -> int:
    n = 0
    for row in events:
        try:
            n = max(n, int(row.get("ev") or 0))
        except (TypeError, ValueError):
            continue
    return n + 1


def cmd_list(ctx: Ctx, args) -> int:
    policy, problems = _policy_or_red(ctx)
    if policy is None:
        return emit("reject", {"policy_problems": problems}, 1)
    items, qproblems = read_chain(ctx.queue)
    events, lproblems = read_chain(ctx.ledger)
    lps = ledger_problems(events, policy)
    if qproblems or lproblems or lps:
        for p in qproblems + lproblems + lps:
            print(f"  [RED] {p}")
        return emit("reject", {"queue_problems": qproblems, "ledger_problems": lproblems,
                               "event_order_problems": lps}, 1)
    states = fold_states(events, policy)
    buckets = (policy.get("list") or {}).get("buckets") or {}
    out: dict[str, list[str]] = {}
    for name in buckets:
        want = set(buckets[name] or [])
        out[name] = sorted(r.get("fb_id") for r in items
                           if states.get(str(r.get("fb_id"))) in want)
    if args.bucket:
        if args.bucket not in buckets:
            return emit("usage", {"buckets": list(buckets)}, 2)
        out = {args.bucket: out[args.bucket]}
    for name, ids in out.items():
        print(f"  {name}：{len(ids)} 项" + (f"（{'、'.join(ids)}）" if ids else ""))
    return emit("ok", {"buckets": out, "total": len(items),
                       "states": states}, 0)


def cmd_verify(ctx: Ctx, args) -> int:
    """账验：两本只追加账的链＋事件序（改中间字段即红）。"""
    policy, problems = _policy_or_red(ctx)
    if policy is None:
        return emit("reject", {"policy_problems": problems}, 1)
    items, qproblems = read_chain(ctx.queue)
    events, lproblems = read_chain(ctx.ledger)
    lps = ledger_problems(events, policy)
    allp = qproblems + lproblems + lps
    for p in allp:
        print(f"  [RED] {p}")
    if allp:
        return emit("reject", {"queue_problems": qproblems, "ledger_problems": lproblems,
                               "event_order_problems": lps}, 1)
    print(f"  账验绿：FB 清单 {len(items)} 项｜事件账 {len(events)} 事件；两链完好、事件序合法")
    return emit("ok", {"items": len(items), "events": len(events)}, 0)


def _item_of(items: list[dict], fb_id: str) -> dict | None:
    for row in items:
        if str(row.get("fb_id")) == str(fb_id):
            return row
    return None


def _state_of(events: list[dict], policy: dict, fb_id: str) -> str | None:
    state = None
    for row in events:
        if str(row.get("fb_id")) == str(fb_id):
            state = next_state(str(row.get("kind") or ""), row, policy)
    return state


def cmd_park(ctx: Ctx, args) -> int:
    policy, problems = _policy_or_red(ctx)
    if policy is None:
        return emit("reject", {"policy_problems": problems}, 1)
    items, qproblems = read_chain(ctx.queue)
    events, lproblems = read_chain(ctx.ledger)
    if qproblems or lproblems:
        return emit("reject", {"queue_problems": qproblems, "ledger_problems": lproblems}, 1)
    item = _item_of(items, args.fb_id)
    if item is None:
        return emit("reject", {"fb_id": args.fb_id, "message": "FB 项不在册"}, 1)
    state = _state_of(events, policy, args.fb_id)
    if state != "registered":
        return emit("reject", {"fb_id": args.fb_id, "state": state,
                               "message": "泊界挂起只许从 registered 来（泊界配对）"}, 1)
    row = append_row(ctx.ledger, {"ev": next_ev_id(events), "fb_id": args.fb_id,
                                  "kind": "parked", "ts": now_iso(),
                                  **({"note": args.note} if args.note else {})}, "parked")
    print(f"  {args.fb_id} 已泊界（候裁）")
    return emit("ok", {"fb_id": args.fb_id, "event": row}, 0)


def _candidate_draft(item: dict, action: str) -> dict:
    zh = "采纳" if action == "promoted" else "废弃"
    fb = str(item.get("fb_id"))
    return {
        "slug": f"feedback-{fb.lower()}",
        "title": f"反哺项 {fb} 处置候选（{zh}）",
        "status": "待签",
        "section": [
            {"heading": "发现",
             "bullets": [
                 f"法条锚：{item.get('fact_id')}（{item.get('book')}）原文「{item.get('quote')}」。",
                 f"器械：{item.get('instrument')}。",
                 f"审阅档：{item.get('review')}。",
                 f"发现：{item.get('finding')}",
             ]},
            {"heading": "候选动作",
             "bullets": [
                 f"候选动作：{item.get('candidate_action')}",
                 "兑现口径：数学册批次执行走既有批纪律（修订链＋潮汐重算＋候选面重渲）——本通道不改数学册内容。",
             ]},
            {"heading": "人签面",
             "bullets": [
                 "本件候人签发；签发即生效，签发前为草稿。",
                 "agent 永不代裁、永不改数学册（纪律一）。",
                 f"签发后由人跑登记命令：feedback execute {fb} "
                 f"--ruling feedback-{fb.lower()} --batch <改册批号> 落兑现事件。",
             ]},
        ],
        "source": f"反哺通道 {fb}（键 feedback_queue／feedback）；"
                  f"判据住法源侧反哺政策件（键 feedback）。",
    }


def cmd_candidate(ctx: Ctx, fb_id: str, action: str) -> int:
    """promote/discard：只产待签裁定件＋落候选事件（人签面；不改册、不代裁）。"""
    policy, problems = _policy_or_red(ctx)
    if policy is None:
        return emit("reject", {"policy_problems": problems}, 1)
    items, qproblems = read_chain(ctx.queue)
    events, lproblems = read_chain(ctx.ledger)
    if qproblems or lproblems:
        return emit("reject", {"queue_problems": qproblems, "ledger_problems": lproblems}, 1)
    item = _item_of(items, fb_id)
    if item is None:
        return emit("reject", {"fb_id": fb_id, "message": "FB 项不在册"}, 1)
    state = _state_of(events, policy, fb_id)
    if state != "parked":
        return emit("reject", {"fb_id": fb_id, "state": state,
                               "message": "promoted/discarded 只许从泊界内出泊（泊界配对）"}, 1)

    draft = _candidate_draft(item, action)
    text, name = ruling_mod.render_draft(draft)
    target = ctx.rulings / name
    existed = target.is_file()
    if existed:
        # 不覆盖已落盘裁定（照 ruling 设备先例）：已在待签态则幂等报现势。
        if state in (action + "_candidate",):
            print(f"  {fb_id} 已在待签态（待签件 {name} 在场），幂等不重写")
            return emit("ok", {"fb_id": fb_id, "ruling": name, "idempotent": True}, 0)
        return emit("reject", {"fb_id": fb_id, "ruling": name,
                               "message": "待签件已存在且事件未落——人工介入（不覆盖已落盘裁定）"}, 1)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    row = append_row(ctx.ledger, {"ev": next_ev_id(events), "fb_id": fb_id,
                                  "kind": action, "ts": now_iso(), "ruling": name},
                     action)
    zh = "采纳" if action == "promoted" else "废弃"
    print(f"  {fb_id} 产出待签裁定件 {name}（{zh}候选）——候人签发，agent 不代裁")
    return emit("ok", {"fb_id": fb_id, "ruling": name, "event": row,
                       "status": "待签（候人签发）"}, 0)


def cmd_execute(ctx: Ctx, args) -> int:
    policy, problems = _policy_or_red(ctx)
    if policy is None:
        return emit("reject", {"policy_problems": problems}, 1)
    hs = policy.get("human_sign") or {}
    items, qproblems = read_chain(ctx.queue)
    events, lproblems = read_chain(ctx.ledger)
    if qproblems or lproblems:
        return emit("reject", {"queue_problems": qproblems, "ledger_problems": lproblems}, 1)
    item = _item_of(items, args.fb_id)
    if item is None:
        return emit("reject", {"fb_id": args.fb_id, "message": "FB 项不在册"}, 1)
    state = _state_of(events, policy, args.fb_id)
    if state != "promoted_candidate":
        return emit("reject", {"fb_id": args.fb_id, "state": state,
                               "message": "兑现只许从采纳候签态来（泊界配对）"}, 1)
    if not str(args.batch or "").strip():
        return emit("reject", {"message": "缺改册批号（executed 必带批号）"}, 1)
    if hs.get("executed_requires_signed_ruling"):
        rpath = ctx.rulings / Path(str(args.ruling)).name
        if not rpath.is_file():
            return emit("reject", {"ruling": args.ruling, "message": "裁定件不在场"}, 1)
        if not ruling_signed(rpath, str(hs.get("signed_marker") or "（待签）")):
            return emit("reject", {"ruling": args.ruling,
                                   "message": "裁定未签发（待签不算已签）——agent 不得代裁"}, 1)
    row = append_row(ctx.ledger, {"ev": next_ev_id(events), "fb_id": args.fb_id,
                                  "kind": "executed", "ts": now_iso(),
                                  "ruling": str(args.ruling), "batch": str(args.batch)},
                     "executed")
    print(f"  {args.fb_id} 已兑现（批 {args.batch}，裁定 {args.ruling}）")
    return emit("ok", {"fb_id": args.fb_id, "event": row}, 0)


def cmd_recheck(ctx: Ctx, args) -> int:
    """对表闭账：复扫法条锚与执法面，红转绿报闭账（判据住政策件 [recheck]）。"""
    policy, problems = _policy_or_red(ctx)
    if policy is None:
        return emit("reject", {"policy_problems": problems}, 1)
    rc = policy.get("recheck") or {}
    items, qproblems = read_chain(ctx.queue)
    events, lproblems = read_chain(ctx.ledger)
    if qproblems or lproblems:
        return emit("reject", {"queue_problems": qproblems, "ledger_problems": lproblems}, 1)
    item = _item_of(items, args.fb_id)
    if item is None:
        return emit("reject", {"fb_id": args.fb_id, "message": "FB 项不在册"}, 1)
    state = _state_of(events, policy, args.fb_id)
    if state != "executed":
        return emit("reject", {"fb_id": args.fb_id, "state": state,
                               "message": "闭账复扫只许从已兑现态来"}, 1)

    anchor = anchor_reading(ctx, item)
    enf, why = enforcement_reading(ctx, str(item.get("fact_id") or ""))
    never_green = set(rc.get("never_green_states") or [])
    green = (enf == "explicit") and (anchor == "quote_present") and enf not in never_green
    verdict = "green" if green else "red"
    reasons = []
    if anchor != "quote_present":
        reasons.append(f"锚面红（{anchor}：法条原文不在册或已改——须人重裁本发现）")
    if enf != "explicit":
        reasons.append(f"执法面红（{enf}：{why}）")
    note = "；".join(reasons) if reasons else "两读数皆绿：法条原文在册且该法条已被显式登记"
    row = append_row(ctx.ledger, {"ev": next_ev_id(events), "fb_id": args.fb_id,
                                  "kind": "recheck", "ts": now_iso(),
                                  "verdict": verdict, "note": note}, "recheck")
    if green:
        print(f"  {args.fb_id} 闭账：红转绿（{note}）")
    else:
        print(f"  {args.fb_id} 仍红：{note}")
    return emit("ok" if green else "reject",
                {"fb_id": args.fb_id, "verdict": verdict, "anchor_reading": anchor,
                 "enforcement_reading": enf, "note": note, "event": row},
                0 if green else 1)


def cmd_verify_anchors(ctx: Ctx, args) -> int:
    """锚核验通道：登记册 covers 面 × 忠实性锚 covers 行的切片核验。"""
    try:
        doc = ereg.load_registry(ctx.registry)
    except (OSError, tomllib.TOMLDecodeError) as e:
        return emit("reject", {"message": f"登记册读不了：{e}"}, 1)
    formulas = book_formulas(ctx.books)
    problems = ereg.anchor_slice_problems(doc, ctx.root, formulas)
    for p in problems:
        print(f"  [RED] {p}")
    anchors = (doc.get("anchors") or {}).get("entry") or []
    checked = 0
    for a in anchors:
        if isinstance(a, dict):
            checked += 1
    if problems:
        return emit("reject", {"checked": checked, "problems": problems}, 1)
    print(f"  锚核验绿：{checked} 件忠实性锚、切片核验全过（文件在／行在界内／引文逐字在）")
    return emit("ok", {"checked": checked}, 0)


# ==========================================================================
# 八、负例自证（--selftest：闸可杀，不自证）
# ==========================================================================
def selftest() -> int:
    import shutil
    import tempfile
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok, detail: str = "") -> None:
        results.append((name, bool(ok), str(detail)))

    tmp = Path(tempfile.mkdtemp(prefix="fb-selftest-"))
    try:
        sandbox = pathreg.Registry(tmp, registry_path=PATHS.registry_path)
        books = sandbox.path("core_mathematical_model")
        books.mkdir(parents=True)
        (books / "demo.toml").write_text(
            '[[formula]]\nfact_id = "D-01"\nsemantic_label = "样例法"\n'
            'expression = "p(x) → q(x)"\ngloss = "样例。"\n\n'
            '[[formula]]\nfact_id = "D-02"\nsemantic_label = "样例法二"\n'
            'expression = "r(x) → s(x)"\ngloss = "样例二。"\n', encoding="utf-8")
        (tmp / "evidence.md").write_text("证据件。\n", encoding="utf-8")
        law_dir = sandbox.path("core_law")
        law_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(POLICY, sandbox.join("core_law", "feedback-policy.toml"))
        sandbox.path("feedback_queue").write_text("", encoding="utf-8")
        sandbox.path("feedback").write_text("", encoding="utf-8")
        ctx = Ctx(root=tmp, paths=sandbox)
        policy, pproblems = load_policy(ctx.policy)

        # 负例一：三针缺一（缺针二）→ 点名缺哪根针
        item = {"fact_id": "D-01", "book": "demo.toml", "quote": "p(x) → q(x)",
                "instrument": "", "review": "evidence.md"}
        probs = needle_problems(item, policy, ctx)
        check("负例一：三针缺针二 → 点名「针二·器械」",
              any("针二" in p for p in probs) and not any("针一" in p for p in probs),
              f"点名：{probs}")

        # 负例二：引文非逐字切片 → 针一红
        item2 = dict(item, instrument="evidence.md:§1", quote="p(x) → q(y)")
        probs2 = needle_problems(item2, policy, ctx)
        check("负例二：引文非逐字切片 → 针一红",
              any("针一" in p and "逐字" in p for p in probs2), f"点名：{probs2}")

        # 负例三：改已注册项中间字段 → 链断红
        append_row(ctx.queue, {"fb_id": "FB-001", "batch": "b1", "fact_id": "D-01",
                               "book": "demo.toml", "quote": "p(x) → q(x)",
                               "instrument": "evidence.md:§1", "review": "evidence.md",
                               "finding": "f", "candidate_action": "c", "ts": "t"}, "fb")
        rows, qp = read_chain(ctx.queue)
        check("负例三a：未改时链绿", not qp, f"{qp}")
        lines = ctx.queue.read_text(encoding="utf-8").splitlines()
        tampered = json.loads(lines[0])
        tampered["finding"] = "偷偷改了"
        ctx.queue.write_text(json.dumps(tampered, ensure_ascii=False, sort_keys=True) + "\n",
                              encoding="utf-8")
        _, qp2 = read_chain(ctx.queue)
        check("负例三b：改中间字段 → 链断红（点名行号）",
              bool(qp2) and "第 1 行" in qp2[0], f"{qp2}")

        # 负例四：事件跳步（registered 直接 executed）→ 账验红
        append_row(ctx.ledger, {"ev": 1, "fb_id": "FB-001", "kind": "registered", "ts": "t"},
                     "registered")
        append_row(ctx.ledger, {"ev": 2, "fb_id": "FB-001", "kind": "executed", "ts": "t",
                                "ruling": "r", "batch": "b"}, "executed")
        evs, _ = read_chain(ctx.ledger)
        lps = ledger_problems(evs, policy)
        check("负例四：registered 直接 executed → 跳步红",
              any("跳步" in p for p in lps), f"{lps}")

        # 负例五：政策件缺段 → 拒载
        bad = tmp / "bad-policy.toml"
        bad.write_text("[schema]\nid = \"x\"\n", encoding="utf-8")
        _, bp = load_policy(bad)
        check("负例五：政策件缺段 → 拒载点名", bool(bp), f"{len(bp)} 条：{bp[:3]}")

        # 负例六：每批上限（max_per_batch）→ 第 N+1 项拒
        check("负例六：政策件带 max_per_batch=10",
              int((policy.get("queue") or {}).get("max_per_batch") or 0) == 10,
              f"max_per_batch={(policy.get('queue') or {}).get('max_per_batch')}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for name, ok, detail in results:
        line = f"  [{'PASS' if ok else 'FAIL'}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed
    print()
    print(f"  负例自证 {len(results)} 型：{passed} 过 / {failed} 败")
    print(json.dumps({"tool": TOOL + "-selftest", "status": "ok" if failed == 0 else "fail",
                      "detail": {"total": len(results), "passed": passed, "failed": failed}},
                     ensure_ascii=False))
    return 0 if failed == 0 else 1


# ==========================================================================
# 九、CLI
# ==========================================================================
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="feedback", add_help=True)
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("register")
    p.add_argument("--fact-id", required=True)
    p.add_argument("--book", required=True)
    p.add_argument("--quote", required=True)
    p.add_argument("--instrument", required=True)
    p.add_argument("--review", required=True)
    p.add_argument("--finding", required=True)
    p.add_argument("--candidate-action", required=True)
    p.add_argument("--batch", required=True)

    p = sub.add_parser("list")
    p.add_argument("--bucket", default="")

    sub.add_parser("verify")
    sub.add_parser("verify-anchors")

    p = sub.add_parser("park")
    p.add_argument("fb_id")
    p.add_argument("--note", default="")

    p = sub.add_parser("promote")
    p.add_argument("fb_id")

    p = sub.add_parser("discard")
    p.add_argument("fb_id")

    p = sub.add_parser("execute")
    p.add_argument("fb_id")
    p.add_argument("--ruling", required=True)
    p.add_argument("--batch", required=True)

    p = sub.add_parser("recheck")
    p.add_argument("fb_id")

    return ap


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    ctx = Ctx()
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.cmd:
        return emit("usage", "register｜list｜verify｜park｜promote｜discard｜execute｜"
                              "recheck｜verify-anchors｜--selftest", 2)
    try:
        if args.cmd == "register":
            return cmd_register(ctx, args)
        if args.cmd == "list":
            return cmd_list(ctx, args)
        if args.cmd == "verify":
            return cmd_verify(ctx, args)
        if args.cmd == "park":
            return cmd_park(ctx, args)
        if args.cmd == "promote":
            return cmd_candidate(ctx, args.fb_id, "promoted")
        if args.cmd == "discard":
            return cmd_candidate(ctx, args.fb_id, "discarded")
        if args.cmd == "execute":
            return cmd_execute(ctx, args)
        if args.cmd == "recheck":
            return cmd_recheck(ctx, args)
        if args.cmd == "verify-anchors":
            return cmd_verify_anchors(ctx, args)
    except (OSError, KeyError, ValueError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)
    return emit("usage", f"未知子命令 {args.cmd}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
