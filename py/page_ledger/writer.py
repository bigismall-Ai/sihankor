#!/usr/bin/env python3
"""活页账统一写入面（page_ledger.writer）——一事件一页的唯一起笔处（F 席）。

按施工契约 §11（experiments/rigs/spec-page-ledger-v1.md）实现：

    emit(*, root, kind, entity_key, semantic_key, decision, payload,
         parents=None, refs=(), by, via, batch_id, drawer=None,
         on_behalf_of=None, ts=None, policy=None) -> dict

写序（每步 fail-closed，任何一步不合即抛、不落半张页）：
  1. policy 缺省 load_policy（盘上政策件是唯一判据源）；
  2. public.split_public 拆公开/敏感（payload 键面必须恰为 public∪sensitive 闭集）；
  3. 敏感值非空 ⇒ 必须给 drawer，drawer.put 得 commitment/content_ref；
     全空 ⇒ 不承诺（页上无 commitment/content_ref 两字段）；
  4. parents=None ⇒ 扫页取 dag.heads：恰一头则接在其后；多头即拒（先合并检查点
     或显式给 parents）；空账只允许 genesis；
  5. build_page（政策件全量校验）→ store.write（原子、幂等、绝不覆盖）
     → index.upsert（索引库 <root>/index.sqlite）；返回页。

本件另出适配器开关三小件与只读投影（spec §11 双写面；缺省 off 零行为变化）：
    page_ledger_enabled(environ)   SIH_PAGE_LEDGER ∈ {"1","on","true"} 才开
    shadow_root(environ)           页根＝SIH_LEDGER_HOME（缺即 fail-closed）
    shadow_batch_id(environ)       SIH_BATCH_ID，否则 batch:shadow:<session|pid>
    shadow_drawer(policy, environ) 从 env 装抽屉（缺根/缺钥即抛；不落 ~/.sih 缺省）
    sensitive_nonempty(policy, kind, payload)  敏感面是否有非空值
    read_pages_for_stream(root, stream)        从页集合投影 gate/lease/taskbook 行
                                                （默认读面不切换；仅供测试/对表）

边界：页根由调用方给；本件不写 ~/.sih、不碰生产库。加密经 D 席 Drawer（openssl CLI）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11 → 本件
→ runtime/tests/test_page_ledger_e2e.py（考题面）。
"""
from __future__ import annotations

import os
from pathlib import Path

from .dag import heads as dag_heads
from .drawer import Drawer, load_key_from_env, load_root_from_env
from .errors import PageLedgerError
from .page import build_page
from .policy import load_policy
from .public import split_public
from .store import PageStore

# 适配器双写的三条流 → 页 kind（spec §11；映射与政策件流声明同源，仅此三流）。
STREAM_KINDS: dict[str, str] = {
    "gate": "gate_run",
    "lease": "lease_event",
    "taskbook-runs": "taskbook_run",
}

# 双写开关闭集（spec §11：仅当 SIH_PAGE_LEDGER in {"1","on","true"} 时双写）。
ENABLE_VALUES = ("1", "on", "true")
FLAG_ENV = "SIH_PAGE_LEDGER"
ROOT_ENV = "SIH_LEDGER_HOME"
BATCH_ENV = "SIH_BATCH_ID"
SESSION_ENV = "SIH_SESSION_ID"


# ── 政策件读取（接受全文或 [page] 段，与其他件同口径） ─────────────────────
def _page_cfg(policy: dict) -> dict:
    if not isinstance(policy, dict):
        raise PageLedgerError("政策件不是对象")
    cfg = policy.get("page")
    if isinstance(cfg, dict):
        return cfg
    if "kinds" in policy and "version" in policy:
        return policy
    raise PageLedgerError("政策件缺 [page] 段")


def _sensitive_filled(value) -> bool:
    """敏感值是否「非空」：None／空白字符串＝空；其余（含容器、布尔）＝非空。"""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


# ── 统一写入面 ────────────────────────────────────────────────────────────
def emit(*, root, kind, entity_key, semantic_key, decision, payload,
         parents=None, refs=(), by, via, batch_id, drawer=None,
         on_behalf_of=None, ts=None, policy=None) -> dict:
    """一事件一页：拆面→承诺→定父→建页→落盘→进索引；返回页（含 page_id）。

    - policy 缺省读盘上政策件；root 由调用方给（本件不写 ~/.sih）；
    - payload 键面必须恰为该 kind 的 public_fields ∪ sensitive_fields（split_public 把关）；
    - 敏感值非空而未给 drawer ⇒ PageLedgerError（fail-closed，绝不静默明文降级）；
    - parents=None 时自动接当前唯一头；多头即拒（先合并检查点）；空账只允许 genesis。
    """
    policy = policy if policy is not None else load_policy()
    if not isinstance(root, (str, os.PathLike)):
        raise PageLedgerError(f"页根必须是路径（实得 {type(root).__name__}）")

    # 1) 拆公开/敏感面（键面闭集由 split_public 把关，多一少一即拒）。
    public, sensitive = split_public(policy, kind, payload)

    # 2) 敏感非空 ⇒ 必须给 drawer；全空 ⇒ 不承诺。
    commitment = None
    content_ref = None
    filled = {name: value for name, value in sensitive.items() if _sensitive_filled(value)}
    if filled:
        if drawer is None:
            raise PageLedgerError(
                f"kind {kind!r} 敏感值非空（{sorted(filled)}）但未给 drawer——"
                "fail-closed 拒写（不静默明文降级）")
        commitment, content_ref = drawer.put(filled)

    # 3) 定父：None ⇒ 扫页取头；显式给 ⇒ 查父存在。
    store = PageStore(root, policy=policy)
    pages = list(store.iter_pages())
    page_ids = {page.get("page_id") for page in pages}
    genesis_kind = str(_page_cfg(policy).get("genesis_kind", "genesis"))
    if parents is None:
        current = dag_heads(pages)
        if not current:
            if kind != genesis_kind:
                raise PageLedgerError(
                    f"空账只允许 genesis（实得 kind={kind!r}）——先迁移建锚或显式给 parents")
            parents = ()
        elif len(current) == 1:
            parents = (current[0],)
        else:
            raise PageLedgerError(
                f"当前多头 {current}——先建合并检查点，或显式给 parents 指定合并点")
    else:
        for parent in (parents or ()):
            if not isinstance(parent, str) or not parent:
                raise PageLedgerError(f"parents 含非字符串或空串元素：{parent!r}")
            if parent not in page_ids:
                raise PageLedgerError(f"父页不在账内（缺父拒写）：{parent}")

    # 4) 建页（政策件全量校验，任何不合即抛）→ 落盘 → 进索引。
    page = build_page(
        kind=kind,
        entity_key=entity_key,
        semantic_key=semantic_key,
        decision=decision,
        public=public,
        commitment=commitment,
        content_ref=content_ref,
        refs=refs,
        parents=parents,
        by=by,
        via=via,
        on_behalf_of=on_behalf_of,
        ts=ts,
        batch_id=batch_id,
        policy=policy,
    )
    path = store.write(page)
    from .index import PageIndex  # 晚加载：与 store 同待遇，读路径不提前碰盘

    index = PageIndex(store.root / "index.sqlite")
    try:
        index.upsert(page, str(path))
    finally:
        index.close()
    return page


# ── 适配器开关三小件（缺省 off 零行为变化；spec §11） ──────────────────────
def page_ledger_enabled(environ=None) -> bool:
    """SIH_PAGE_LEDGER ∈ {"1","on","true"} 才开双写；缺省（含其他任何值）＝off。"""
    env = os.environ if environ is None else environ
    value = env.get(FLAG_ENV)
    return isinstance(value, str) and value.strip() in ENABLE_VALUES


def shadow_root(environ=None):
    """双写页根＝SIH_LEDGER_HOME；缺／空白即 PageLedgerError（fail-closed，不猜路径）。"""
    env = os.environ if environ is None else environ
    value = env.get(ROOT_ENV)
    if not isinstance(value, str) or not value.strip():
        raise PageLedgerError(
            f"活页账双写缺页根（{ROOT_ENV} 未设）——fail-closed 拒写，不猜缺省路径")
    return Path(value.strip()).expanduser()


def shadow_batch_id(environ=None) -> str:
    """批号＝SIH_BATCH_ID；否则 batch:shadow:<SIH_SESSION_ID 或 pid>（spec §11）。"""
    env = os.environ if environ is None else environ
    given = env.get(BATCH_ENV)
    if isinstance(given, str) and given.strip():
        batch = given.strip()
        if not batch.startswith("batch:"):
            raise PageLedgerError(f"{BATCH_ENV} 必须以 batch: 开头：{batch!r}")
        return batch
    session = env.get(SESSION_ENV)
    tail = str(session).strip() if isinstance(session, str) and session.strip() \
        else f"pid-{os.getpid()}"
    return f"batch:shadow:{tail}"


def shadow_drawer(policy, environ=None) -> Drawer:
    """从环境装加密抽屉（SIH_DRAWER_ROOT ＋ SIH_DRAWER_KEY／SIH_DRAWER_KEY_FILE）。

    缺根／缺钥／坏钥即 PageLedgerError（fail-closed）；本面不用政策件 ~/.sih 缺省根
    ——适配器双写要落抽屉必须显式给 SIH_DRAWER_ROOT（测试与多库场景不碰家目录）。
    """
    return Drawer(load_root_from_env(environ, default_root=None),
                  load_key_from_env(environ))


def sensitive_nonempty(policy, kind: str, payload: dict) -> bool:
    """该 payload 的敏感面是否有非空值（适配器据以决定要不要装抽屉）。"""
    _, sensitive = split_public(policy, kind, payload)
    return any(_sensitive_filled(value) for value in sensitive.values())


# ── 只读投影（默认读面不切换；仅供测试与一致对表，spec §11） ────────────────
def read_pages_for_stream(root, stream: str, *, policy=None) -> list[dict]:
    """从页集合把某条流的行投影出来（gate/lease/taskbook-runs 三流闭集）。

    行形＝该 kind 的 public 面 ＋ ts ＋ page_id（敏感面只留承诺，不在投影里）；
    按 page_id 字典序，确定性可复算。流越闭集即拒。
    """
    if not isinstance(stream, str) or stream not in STREAM_KINDS:
        raise PageLedgerError(
            f"流越闭集 {sorted(STREAM_KINDS)}：{stream!r}")
    policy = policy if policy is not None else load_policy()
    kind = STREAM_KINDS[stream]
    store = PageStore(root, policy=policy)
    rows: list[dict] = []
    for page in store.iter_pages():
        if page.get("kind") != kind:
            continue
        public = page.get("public")
        if not isinstance(public, dict):  # 页已过 store 全量验；守一眼不入假行
            raise PageLedgerError(f"页 public 不是对象（page_id={page.get('page_id')!r}）")
        row = dict(public)
        row["ts"] = page.get("ts")
        row["page_id"] = page.get("page_id")
        rows.append(row)
    rows.sort(key=lambda row: str(row.get("page_id")))
    return rows
