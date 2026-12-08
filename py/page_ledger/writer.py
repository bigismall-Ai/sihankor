#!/usr/bin/env python3
"""活页账统一写入面（page_ledger.writer）——一事件一页的唯一起笔处。

v1 面（spec-page-ledger-v1.md §11）原样保留：
    emit(*, root, kind, entity_key, semantic_key, decision, payload,
         parents=None, refs=(), by, via, batch_id, drawer=None,
         on_behalf_of=None, ts=None, policy=None, ops=None) -> dict
写序（每步 fail-closed，任何一步不合即抛、不落半张页）：
  1. policy 缺省 load_policy（盘上政策件是唯一判据源）；
  2. public.split_public 拆公开/敏感（payload 键面必须恰为 public∪sensitive 闭集）；
  3. 敏感值非空 ⇒ 必须给 drawer，drawer.put 得 commitment/content_ref；
     全空 ⇒ 不承诺（页上无 commitment/content_ref 两字段）；
  4. parents=None ⇒ 定头接父：快路径取 PageIndex.heads()＋store.has()（索引缺席/
     未验回退全扫，慢而正确）；恰一头则接在其后；多头即拒；空账只允许 genesis；
  5. build_page（政策件全量校验）→ store.write（原子、幂等、绝不覆盖）
     → index.upsert（索引库 <root>/index.sqlite）；ops 给了则同事务落本机工作台。

v2 新面（spec-page-ledger-v2.md §3，用户裁定 2026-12-03「只脱敏，不锁」）：
    ops(dict|None)              操作字段只进本机工作台 ops 表（不共享、不导出）；
                                None＝不动（重放同页不误清），{}＝显式清空。
    read_ops(root, page_id)     读操作字段（无索引/无记录＝{}，查询语义）。
    batch_key_run/lease/gate    批键：batch:run:<run_id>／batch:lease:<lease_id>／
                                batch:gate:<ts>-<gates_sha8>。
    batch_key_signoff(ev_digest)  签收页批键：batch:signoff:<ev 指纹去 ev: 前缀>
                                （一次签收事件一批＝单页批，事件即收口键）。
    batch_settlement_state(*, root, batch_id, policy)
                                批结算态 empty／open／settled／grown（与 lease／
                                taskbook 适配器同口径；本读数只决定「要不要收口」）。
    emit_many(*, root, drafts)  一次扫头、批内链式接父、索引单事务。
    close_batch(*, root, batch_id, replay, by, via, ts, ...)  批收口：按 batch 过滤
                                页；缺页按草稿重 emit（sid 对差，同字节幂等）；
                                build_manifest＋聚焦预验（清单验红整批拒）；
                                checkpoint_every_batches 每 N 批自动检查点。
    全部写径（emit/emit_many/close_batch）全程持 <root>/.emit-lock flock
    （本机盘；同进程同线程可重入，跨进程/跨线程互斥由内核 flock 保证）。

W6 写前索引自愈（用户裁定 2026-12-04「索引缺席不许把新页塞空库」）：
    index.sqlite 是页根的派生面且不入 git——fresh clone／换设备／手工清缓存后
    「页都在、索引不在」。所有写径在动笔之前过同一守卫 _ensure_index_complete：
    索引新建或 index.count() 与页目录页文件数不等 ⇒ 先 index.rebuild(store) 再写；
    完整 ⇒ 零动作。坏页即抛 PageLedgerError（fail-closed 拒写，旧索引不被半写）。
    守卫不进 PageIndex.__init__（读径不为全扫付账）；_fast_head 的可信判据
    （count 与文件数相等＋头页在场）不放宽——修的是「让它之后能重新可信」。

边界：页根由调用方给；本件不写 ~/.sih、不碰生产库；加密经 D 席 Drawer（openssl CLI）。
v2 口径提示：页照旧（本波不动 sensitive_fields/drawer——A2 波改 public-only 后
敏感面自然为空，此处 v1 行为原样保留）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11 → 本件
→ 用户裁定 2026-12-03「只脱敏，不锁」（v2 §2／§3）→ 本件 v2 面
→ runtime/tests/test_page_ledger_e2e.py（v1 面）＋ test_page_ledger_v2_write.py（v2 面）。
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import re
import sqlite3
import threading
from pathlib import Path

from .canon import tagged_hash
from .dag import heads as dag_heads
from .drawer import Drawer, load_key_from_env, load_root_from_env
from .errors import PageLedgerError
from .index import PageIndex
from .manifest import build_manifest, verify_manifest
from .page import PAGE_ID_FIELD, TS_RE, build_page
from .policy import load_policy
from .public import split_public
from .store import PAGE_FILE_RE, PageStore
from .checkpoint import build_checkpoint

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

# 批键闭集（v2 §3.2）：taskbook run／lease 生命周期／gate 单次门跑。
_RUN_KEY_RE = re.compile(r"batch:run:\S+$")
_LEASE_KEY_RE = re.compile(r"batch:lease:\S+$")
_GATE_KEY_RE = re.compile(r"batch:gate:\S+-\S+$")
# 每行一批形（F5 修，2026-12-07）：batch:gate:<ts>-<gates_sha8>-<行指纹8>。
# 时间只到秒，同秒内不同的行必须各自一批，否则多行共用一个批号（见 batch_key_gate）。
_GATE_ROW_KEY_RE = re.compile(r"batch:gate:\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
                              r"-[0-9a-zA-Z_-]{8}-[0-9a-f]{8}$")
_ROW8_RE = re.compile(r"[0-9a-f]{8}")
_SHA8_RE = re.compile(r"(?:gs:|sha256:)?([0-9a-zA-Z_-]{8,})")
# 签收页批键闭集（W5 批）：一次签收事件一批（单页批）；批名＝事件行指纹去 ev: 前缀
# （旧面 event_digest＝"ev:"+sha16；批键不许无界（batch:shadow:<会话/pid> 永不收口）。
_SIGNOFF_EV_RE = re.compile(r"(?:ev:)?([0-9a-f]{16})")
_SIGNOFF_KEY_RE = re.compile(r"batch:signoff:[0-9a-f]{16}$")

# 草稿键闭集（emit_many／close_batch replay 的页草稿）：必填 8＋可选 6。
_DRAFT_REQUIRED: tuple[str, ...] = (
    "kind", "entity_key", "semantic_key", "decision", "payload", "by", "via", "batch_id",
)
_DRAFT_OPTIONAL: tuple[str, ...] = (
    "refs", "on_behalf_of", "ts", "drawer", "ops", "parents",
)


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


def _pointer(policy: dict, key: str, default: str) -> str:
    return str(_page_cfg(policy).get(key, default))


def _sensitive_filled(value) -> bool:
    """敏感值是否「非空」：None／空白字符串＝空；其余（含容器、布尔）＝非空。"""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


# ── emit 锁（v2 §3.1：<root>/.emit-lock flock，全程持锁） ──────────────────
# 同进程同线程可重入（深度计数）；跨线程由不同 fd 的 flock 互斥；跨进程由内核保证。
_TLS = threading.local()


@contextlib.contextmanager
def _emit_lock(root):
    root = Path(root)
    try:
        root.mkdir(parents=True, exist_ok=True)  # 锁文件须有落点（新根首写即建）
        lock_path = str((root / ".emit-lock").resolve())
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as exc:
        raise PageLedgerError(f".emit-lock 不可开（页根须本机可写盘）：{root}（{exc}）") from exc
    stack = getattr(_TLS, "locks", None)
    if stack is None:
        stack = _TLS.locks = {}
    entry = stack.get(lock_path)
    if entry is None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError as exc:
            os.close(fd)
            raise PageLedgerError(
                f".emit-lock 不可锁（flock 须本机盘，NFS 不支持）：{lock_path}（{exc}）") from exc
        stack[lock_path] = [fd, 1]
    else:
        entry[1] += 1
    try:
        yield
    finally:
        entry = stack.get(lock_path)
        if entry is not None:
            entry[1] -= 1
            if entry[1] <= 0:
                try:
                    fcntl.flock(entry[0], fcntl.LOCK_UN)
                finally:
                    os.close(entry[0])
                stack.pop(lock_path, None)


# ── 定头快路径（v2 §3.3：父取 PageIndex.heads()＋store.has()；未验回退全扫） ──
# 目录页文件计数缓存（W4 性能批 2026-12-04）：计数是「索引 vs 页目录」新鲜度对表
# 的唯一 O(n) 段（10k 页 4.7ms／发），而目录 st_mtime_ns＋st_size＋st_ino 是目录
# 条目增删的可靠签名（任一条目增删必然改这三者之一）。命中签名即复用上次数；
# 签名不符（盘外增删页）即真数一遍并写回。本进程自己落页后按「旧数＋1」更新
# 签名，故常态写径零全扫，且盘外补页/删页仍在**下一发**即被识破（回退全扫）。
_COUNT_CACHE: dict[str, tuple[tuple[int, int, int], int]] = {}
# 周期性真核（W4 性能批 2026-12-04）：写径持 .emit-lock flock，故全账写者互斥；
# 但盘外手写（不经 emit、不持锁）仍可能在本进程缓存窗口内混入。每 N 次命中强
# 制真数一遍（10k 页 4.7ms／次 ÷ 32 ≈ 0.15ms／发），把「缓存假信」窗口压到 ≤32 发，
# 且一旦对上真数不符即回退全扫。代价可忽略，换掉一类未知风险。
_COUNT_RESCAN_EVERY = 32
_COUNT_HITS: dict[str, int] = {}

# 索引连接与头提示缓存（W4 性能批 2026-12-04）：单发 emit 原先每发开库一次、关库
# 一次（10k 页实测关库 2.4ms／发；开库 0.4ms／发），头查一次（1.1ms／发）。缓存
# 按库文件 inode 验真：同 inode 即复用连接；文件被删/重建（ino 变）即关旧开新。
# 连接是**线程本地**的：sqlite3 连接默认不许跨线程共用（旧路径每发新开即天然隔离），
# 缓存后每个线程自己一条，语义与旧路径等价、且不同线程永不共用同一连接。
# 头提示另带「目录签名＋页数」双验：签名不符（他进程/盘外增删页）即真查 heads()。
_TLS_CACHE = threading.local()
_INDEX_CACHE_MAX = 16
_CACHE_LOCK = threading.Lock()


def _index_cache() -> dict[str, tuple[tuple[int, int], PageIndex]]:
    cache = getattr(_TLS_CACHE, "index", None)
    if cache is None:
        cache = _TLS_CACHE.index = {}
    return cache


def _head_hints() -> dict[str, tuple[tuple[int, int, int], int, str | None]]:
    hints = getattr(_TLS_CACHE, "hints", None)
    if hints is None:
        hints = _TLS_CACHE.hints = {}
    return hints


def _db_identity(db_path: Path) -> tuple[int, int] | None:
    """索引库文件身份（dev, ino）：删后重建必换 ino；文件不在＝None。"""
    try:
        st = os.stat(db_path)
    except FileNotFoundError:
        return None
    return (st.st_dev, st.st_ino)


def _acquire_index(store: PageStore) -> PageIndex | None:
    """取本线程复用的索引连接（同 inode 复用；换文件/删文件即关旧）。缺席＝None。"""
    db_path = store.root / "index.sqlite"
    key = str(db_path)
    cache = _index_cache()
    identity = _db_identity(db_path)
    cached = cache.get(key)
    if identity is None:
        if cached is not None:          # 索引被删：关掉缓存连接（不留悬空 fd）
            cache.pop(key, None)
            cached[1].close()
        return None                     # 索引不在盘（首写由调用方建，v1 行为保持）
    if cached is not None and cached[0] == identity and cached[1]._conn is not None:
        return cached[1]
    if cached is not None:              # 旧连接指向已换掉的文件（重建）：关掉重开
        cache.pop(key, None)
        cached[1].close()
    try:
        index = PageIndex(db_path)
    except PageLedgerError:
        return None
    cache[key] = (identity, index)
    while len(cache) > _INDEX_CACHE_MAX:   # 本线程跨页根复用有界（清最老一条）
        old_key = next(iter(cache))
        old = cache.pop(old_key)
        if old_key != key:
            old[1].close()
    return index


def _register_index(store: PageStore, index: PageIndex) -> None:
    """把新建的索引连接登记进本线程复用缓存（首写建库路径用）。"""
    identity = _db_identity(index.db_path)
    if identity is not None:
        _index_cache()[str(index.db_path)] = (identity, index)


def _dir_signature(pages_dir: Path) -> tuple[int, int, int] | None:
    """页目录条目签名（mtime_ns／size／ino）；目录不在＝None。"""
    try:
        st = os.stat(pages_dir)
    except FileNotFoundError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def _count_page_files(store: PageStore) -> int:
    """页目录里页形文件的个数（只报名不读内容——快路径的新鲜度对表）。

    带签名缓存：目录条目签名未变即复用上次数（零全扫）；变了才真数一遍。
    """
    pages_dir = store.pages_dir
    if not pages_dir.is_dir():
        return 0
    key = str(pages_dir)
    signature = _dir_signature(pages_dir)
    if signature is not None:
        with _CACHE_LOCK:
            cached = _COUNT_CACHE.get(key)
            hits = _COUNT_HITS.get(key, 0)
            if cached is not None and cached[0] == signature \
                    and hits < _COUNT_RESCAN_EVERY:
                _COUNT_HITS[key] = hits + 1
                return cached[1]
    count = 0
    for name in os.listdir(pages_dir):
        if PAGE_FILE_RE.fullmatch(name) is not None:
            count += 1
    if signature is not None:
        with _CACHE_LOCK:
            _COUNT_CACHE[key] = (signature, count)
            _COUNT_HITS[key] = 0
    return count


def _invalidate_page_caches(store: PageStore) -> None:
    """页目录或索引重建后作废 W4 计数/头提示缓存（下一发按真签名重算）。"""
    key = str(store.pages_dir)
    with _CACHE_LOCK:
        _COUNT_CACHE.pop(key, None)
        _COUNT_HITS.pop(key, None)
    _head_hints().pop(key, None)


def _ensure_index_complete(store: PageStore, index: PageIndex,
                           *, file_count: int | None = None) -> None:
    """写前索引自愈（W6）：索引新建或有缺口 ⇒ 全量重建；完整 ⇒ 零动作。

    缺口判据＝index.count() 与页目录页文件数不等。索引整库缺席、少行、多行都会
    破等式；若直接把新页 upsert 进残索引，老页集会与页文件分家。file_count 可由
    调用方预传，与定父共用一次目录计数。重建先全量读验再单事务清库重插，坏页即抛，
    故旧索引与页目录均不被半写。重建后强制作废 W4 缓存并真数一遍，防止陈旧目录
    计数把「盘外改页」漏判；完整索引零重建，10k 快路径不退化成每发全扫。
    """
    if file_count is None:
        file_count = _count_page_files(store)
    if index.count() == file_count:
        return
    index.rebuild(store)
    _invalidate_page_caches(store)
    actual_count = _count_page_files(store)
    indexed_count = index.count()
    if indexed_count != actual_count:
        raise PageLedgerError(
            f"索引重建后与页目录仍不符（索引 {indexed_count} 行 vs 页 {actual_count} 件）"
            "——fail-closed 拒写：先跑 page-ledger verify-pages 排坏页/异物")


def _open_write_index(store: PageStore, *, file_count: int | None = None
                      ) -> tuple[PageIndex, bool]:
    """开写索引并过自愈守卫；返回（索引, 缓存持有）。

    在场索引走 W4 的 _acquire_index 复用；缺席则新建、守卫通过后登记缓存。
    重建失败时新建连接立即关闭且不登记，已在缓存的连接保持原样（rebuild 前半段
    零写）。调用方只可关闭 pooled=False 的连接，绝不能 finally 关掉缓存持有件。
    """
    index = _acquire_index(store)
    pooled = index is not None
    if index is None:
        index = PageIndex(store.root / "index.sqlite")
    ok = False
    try:
        _ensure_index_complete(store, index, file_count=file_count)
        ok = True
    finally:
        if not ok and not pooled:
            index.close()
    if not pooled:
        _register_index(store, index)
        pooled = True
    return index, pooled


def _note_page_added(store: PageStore, page_id: str, *, existed: bool,
                     sole_head: bool) -> None:
    """本进程落页后同步计数缓存与头提示：签名刷新、计数加一、头即本页。

    sole_head 只许在「落笔前恰一头、且本页接在该头之后」时传 True（定头走
    parents=None 的自动路径才满足）——显式 parents 可能造分叉，此时一律清提示，
    下一发真查 heads()（宁可慢一次，不许把多头账误判成单头）。
    未新增（同字节幂等重放）则计数不动、提示清空（保守）。
    """
    pages_dir = store.pages_dir
    signature = _dir_signature(pages_dir)
    if signature is None:
        return
    key = str(pages_dir)
    hints = _head_hints()
    with _CACHE_LOCK:
        cached = _COUNT_CACHE.get(key)
        if cached is None:
            _COUNT_CACHE.pop(key, None)     # 上次数不可信：留空等下一发真数
            hints.pop(key, None)
            return
        if existed:
            _COUNT_CACHE[key] = (signature, cached[1])
            hints.pop(key, None)
            return
        _COUNT_CACHE[key] = (signature, cached[1] + 1)
        _COUNT_HITS[key] = 0            # 本进程落页即重置周期性真核计数
        if sole_head:
            hints[key] = (signature, cached[1] + 1, page_id)
        else:
            hints.pop(key, None)


def _head_hint(store: PageStore, file_count: int,
               index: PageIndex | None = None) -> str | None:
    """头提示命中（目录签名＋页数＋索引头核）才给；否则 None（调用方真查 heads()）。"""
    pages_dir = store.pages_dir
    hint = _head_hints().get(str(pages_dir))
    if hint is None or hint[1] != file_count:
        return None
    if _dir_signature(pages_dir) != hint[0]:
        return None
    # 热路径只做“在册且无子页”的精确 SQL 复核；可达子图校验仍由公开
    # is_head／get／children 承担。索引异常沿 _fast_head 捕获并回退全扫。
    if index is not None and hint[2] is not None and not index._is_head_exact(hint[2]):
        return None                     # 提示页已被他笔接上子页：提示作废
    return hint[2]


def _fast_head(store: PageStore, index: PageIndex | None = None, *,
               file_count: int | None = None):
    """快路径探当前头；可信才答，不可信返回 None（调用方回退全扫）。

    index 给了就用调用方的连接（emit 复用同一连接探＋写，省一次开库）；
    没给则从 W4 缓存取连接（缓存持有，不归本函数关）。可信口径（防手滑足够，
    不防恶意——恶意改页归 verify 判）：索引库在场可开、索引页数与页目录页文件数
    相等（手滑删索引/盘外补页都会破等式）、头页文件在场（store.has）。答三形：
    "empty"（空账）／("one", head_id)／("multi", heads)。file_count 可预传，
    判据一字不放宽。
    """
    owned = index is None
    pooled = False
    if owned:
        index = _acquire_index(store)
        if index is None:
            return None
        pooled = True              # 复用连接不归本函数关（缓存持有，跨发复用）
    try:
        if file_count is None:
            file_count = _count_page_files(store)
        if index.count() != file_count:
            return None
        hint = _head_hint(store, file_count, index)
        if hint is not None:
            return ("one", hint) if store.has(hint) else None
        heads = index.heads()
        if not heads:
            return "empty" if file_count == 0 else None
        if len(heads) > 1:
            return ("multi", heads)
        head = heads[0]
        if not store.has(head):
            return None
        return ("one", head)
    except (PageLedgerError, OSError, sqlite3.Error):
        return None
    finally:
        if owned and not pooled:
            index.close()


def _auto_parents(store: PageStore, policy: dict, kind: str,
                  index: PageIndex | None = None, *,
                  file_count: int | None = None) -> tuple[str, ...]:
    """parents=None 的定头：快路径优先，索引缺席/未验回退全扫（v1 行为）。"""
    genesis_kind = str(_page_cfg(policy).get("genesis_kind", "genesis"))
    fast = _fast_head(store, index, file_count=file_count)
    if fast == "empty":
        if kind != genesis_kind:
            raise PageLedgerError(
                f"空账只允许 genesis（实得 kind={kind!r}）——先迁移建锚或显式给 parents")
        return ()
    if isinstance(fast, tuple) and fast[0] == "one":
        return (fast[1],)
    if isinstance(fast, tuple) and fast[0] == "multi":
        raise PageLedgerError(
            f"当前多头 {fast[1]}——先建合并检查点，或显式给 parents 指定合并点")
    # 回退全扫（慢而正确；v1 原路径）。
    pages = list(store.iter_pages())
    current = dag_heads(pages)
    if not current:
        if kind != genesis_kind:
            raise PageLedgerError(
                f"空账只允许 genesis（实得 kind={kind!r}）——先迁移建锚或显式给 parents")
        return ()
    if len(current) == 1:
        return (current[0],)
    raise PageLedgerError(
        f"当前多头 {current}——先建合并检查点，或显式给 parents 指定合并点")


def _check_explicit_parents(store: PageStore, parents) -> None:
    """显式 parents 逐个验在场＋验形（缺父即 v1 同文拒；坏形原样抛）。"""
    for parent in (parents or ()):
        if not isinstance(parent, str) or not parent:
            raise PageLedgerError(f"parents 含非字符串或空串元素：{parent!r}")
        if not store.has(parent):
            raise PageLedgerError(f"父页不在账内（缺父拒写）：{parent}")
        store.read(parent)  # 在场顺带验 canonical／page_id 重算（坏形 fail-closed）


def _split_with_drawer(policy, kind: str, payload: dict, drawer):
    """拆公开/敏感面＋承诺（v1 第 2/3 步；敏感非空无抽屉即拒）。"""
    public, sensitive = split_public(policy, kind, payload)
    commitment = None
    content_ref = None
    filled = {name: value for name, value in sensitive.items() if _sensitive_filled(value)}
    if filled:
        if drawer is None:
            raise PageLedgerError(
                f"kind {kind!r} 敏感值非空（{sorted(filled)}）但未给 drawer——"
                "fail-closed 拒写（不静默明文降级）")
        commitment, content_ref = drawer.put(filled)
    return public, commitment, content_ref


# ── 统一写入面 ────────────────────────────────────────────────────────────
def emit(*, root, kind, entity_key, semantic_key, decision, payload,
         parents=None, refs=(), by, via, batch_id, drawer=None,
         on_behalf_of=None, ts=None, policy=None, ops=None) -> dict:
    """一事件一页：拆面→承诺→定父→建页→落盘→进索引；返回页（含 page_id）。

    - policy 缺省读盘上政策件；root 由调用方给（本件不写 ~/.sih）；
    - payload 键面必须恰为该 kind 的 public_fields ∪ sensitive_fields（split_public 把关）；
    - 敏感值非空而未给 drawer ⇒ PageLedgerError（fail-closed，绝不静默明文降级）；
    - parents=None 时自动接当前唯一头（v2 快路径：索引头＋has，未验回退全扫）；
      多头即拒（先建合并检查点）；空账只允许 genesis；
    - ops（v2）：操作字段只进本机工作台 ops 表；None＝不动，{}＝清空；
    - 全程持 <root>/.emit-lock flock（同线程可重入，跨进程互斥）。
    """
    policy = policy if policy is not None else load_policy()
    if not isinstance(root, (str, os.PathLike)):
        raise PageLedgerError(f"页根必须是路径（实得 {type(root).__name__}）")

    # 生产页根授权关（R115.3 下沉）：写页之前判——任何发射面（含 work 页等
    # 绕四流前置校验的面）都过这道闸；先于建页根目录（root.mkdir 在锁内后段）。
    ensure_root_write_authorized(policy, root)

    with _emit_lock(root):
        store = PageStore(root, policy=policy)
        db_path = store.root / "index.sqlite"
        # 写前对表用的页目录计数（与 _fast_head 同一次 listdir，热路径不多扫）。
        file_count = _count_page_files(store)
        # 索引在场：复用 W4 缓存连接先探头后落库；缺席则先回扫定头，再建库自愈。
        index: PageIndex | None = _acquire_index(store) if db_path.is_file() else None
        pooled = index is not None      # 缓存持有的连接不归本发关
        try:
            # 1) 拆公开/敏感面＋承诺（键面闭集由 split_public 把关，多一少一即拒）。
            public, commitment, content_ref = _split_with_drawer(
                policy, kind, payload, drawer)

            # 2) 定父：None ⇒ 快路径/回扫定头；显式给 ⇒ 逐个验在场。
            auto_parent = parents is None
            if auto_parent:
                parents = _auto_parents(store, policy, kind, index=index,
                                        file_count=file_count)
            else:
                _check_explicit_parents(store, parents)

            # 2.5) 写前索引自愈（W6）：缺席/有缺口先全量重建；失败时尚未落页。
            if index is None:
                index, pooled = _open_write_index(store, file_count=file_count)
            else:
                _ensure_index_complete(store, index, file_count=file_count)

            # 3) 建页（政策件全量校验）→ 落盘 → 进索引（ops 同事务）。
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
            existed = store.has(page[PAGE_ID_FIELD])
            path = store.write(page)
            _note_page_added(store, page[PAGE_ID_FIELD], existed=existed,
                             sole_head=auto_parent)
            index.upsert(page, str(path), ops)
            return page
        finally:
            if index is not None and not pooled:
                index.close()


def read_ops(root, page_id: str) -> dict:
    """读某页的本机工作台操作字段（v2）；无索引/无记录＝{}（查询语义）。

    「缺项报红/退人」的读面政策归消费方（A2 的 read_rows_for_stream）——
    本件只给机械读数，不替读者定红绿。
    """
    db_path = Path(root).expanduser() / "index.sqlite"
    if not db_path.is_file():
        return {}
    index = PageIndex(db_path)
    try:
        return index.read_ops(page_id)
    finally:
        index.close()


# ── 草稿小件（emit_many／close_batch 共用；v2 §3.2／§3.3） ─────────────────
def _draft_check(draft, where: str, *, allow_parents: bool) -> dict:
    """草稿键面校验：必填 8 齐、可选 6 内、无陌生键；返回草稿本体。"""
    if not isinstance(draft, dict):
        raise PageLedgerError(f"{where} 草稿必须是对象，实得 {type(draft).__name__}")
    missing = [key for key in _DRAFT_REQUIRED if key not in draft]
    if missing:
        raise PageLedgerError(f"{where} 草稿缺必填键：{missing}")
    allowed = set(_DRAFT_REQUIRED) | set(_DRAFT_OPTIONAL)
    extra = sorted(key for key in draft if key not in allowed)
    if extra:
        raise PageLedgerError(f"{where} 草稿含陌生键：{extra}")
    if not allow_parents and draft.get("parents") is not None:
        raise PageLedgerError(
            f"{where} 草稿不得自带 parents（收口链由 close_batch 定，保重放确定性）")
    return draft


def _draft_emit_kwargs(draft: dict) -> dict:
    """草稿 → emit 建页入参（drawer/ops/parents 由调用面另行处置）。"""
    kwargs = {key: draft[key] for key in _DRAFT_REQUIRED}
    for key in ("refs", "on_behalf_of", "ts"):
        if draft.get(key) is not None:
            kwargs[key] = draft[key]
    return kwargs


def _draft_sid(draft: dict) -> str:
    """草稿的 semantic_id（与页模型同公式；判「该页是否已在账」的对差键）。"""
    return tagged_hash(
        "sid",
        {"kind": draft["kind"], "entity_key": draft["entity_key"],
         **draft["semantic_key"]},
    )


def emit_many(*, root, drafts, policy=None) -> list[dict]:
    """批量发射（v2 §3.3）：一次扫头、批内链式接父、索引单事务。

    - drafts＝页草稿列表（键面见 _DRAFT_REQUIRED/_DRAFT_OPTIONAL）；
    - 链式接父：首张无 parents 草稿自动定头，其后逐张接前一张（显式 parents 的
      草稿按给定的接，逐个验在场）；
    - 页文件逐张落盘（原子、幂等），索引全部攒齐后单事务 upsert（含 ops）；
      任一草稿坏形即整体拒（已落盘的页是内容寻址合法页，重跑幂等）；
    - 全程持 <root>/.emit-lock flock。
    """
    policy = policy if policy is not None else load_policy()
    if isinstance(drafts, (dict, str, bytes)) or not hasattr(drafts, "__iter__"):
        raise PageLedgerError("drafts 必须是草稿列表")
    items = list(drafts)
    if not items:
        return []

    # 生产页根授权关（R115.3 下沉）：与 emit 同闸、写页之前判。
    ensure_root_write_authorized(policy, root)

    with _emit_lock(root):
        store = PageStore(root, policy=policy)
        # 写前自愈（W6）：缺席/有缺口先全量重建；失败时零页落盘。同一缓存连接
        # 既供定父快路径、又收官批 upsert（保留 W4 连接复用，不再每批开关库）。
        file_count = _count_page_files(store)
        index, pooled = _open_write_index(store, file_count=file_count)
        try:
            pages: list[dict] = []
            pairs: list[tuple[dict, str, dict | None]] = []
            prev_id: str | None = None
            for i, draft in enumerate(items):
                where = f"emit_many[{i}]"
                _draft_check(draft, where, allow_parents=True)
                explicit = draft.get("parents")
                if explicit is not None:
                    _check_explicit_parents(store, explicit)
                elif prev_id is not None:
                    explicit = (prev_id,)
                else:
                    explicit = _auto_parents(store, policy, draft["kind"],
                                             index=index, file_count=file_count)
                public, commitment, content_ref = _split_with_drawer(
                    policy, draft["kind"], draft["payload"], draft.get("drawer"))
                page = build_page(
                    kind=draft["kind"],
                    entity_key=draft["entity_key"],
                    semantic_key=draft["semantic_key"],
                    decision=draft["decision"],
                    public=public,
                    commitment=commitment,
                    content_ref=content_ref,
                    parents=explicit,
                    by=draft["by"],
                    via=draft["via"],
                    on_behalf_of=draft.get("on_behalf_of"),
                    ts=draft.get("ts"),
                    batch_id=draft["batch_id"],
                    policy=policy,
                )
                path = store.write(page)
                prev_id = page[PAGE_ID_FIELD]
                pages.append(page)
                pairs.append((page, str(path), draft.get("ops")))
            index.upsert_many(pairs)  # 单事务：页行＋边＋refs＋ops 一把落
            return pages
        finally:
            if not pooled:
                index.close()


# ── 批键（v2 §3.2：taskbook run／lease 生命周期／gate 单次门跑） ────────────
def batch_key_signoff(ev_digest: str) -> str:
    """签收页批键：batch:signoff:<ev 指纹16hex>（一次签收事件一批＝单页批）。

    ev_digest＝旧签收台账行指纹（"ev:"+sha16(canon(行))；容忍不带前缀）。批名取
    **有界**指纹而非会话/pid——事件即收口键，批不随会话无界累积（缺省
    batch:shadow:<会话/pid> 永不收口＝W5 批要收的口子）。形制校验与 batch_key_run/
    lease/gate 同款：非空、无非 hex 字符、无首尾空白、越形即抛。
    """
    if not isinstance(ev_digest, str) or not ev_digest.strip() \
            or ev_digest != ev_digest.strip():
        raise PageLedgerError(f"ev_digest 必须是非空且首尾无空白的字符串，实得 {ev_digest!r}")
    matched = _SIGNOFF_EV_RE.fullmatch(ev_digest)
    if matched is None:
        raise PageLedgerError(
            f"ev_digest 须为旧账行指纹（ev:<16hex>；可不带 ev: 前缀），实得 {ev_digest!r}")
    key = f"batch:signoff:{matched.group(1)}"
    if _SIGNOFF_KEY_RE.fullmatch(key) is None:
        raise PageLedgerError(
            f"批键形不合（batch:signoff:<ev 指纹16hex>）：{key!r}")
    return key


def batch_key_run(run_id: str) -> str:
    """taskbook 批键：batch:run:<run_id>（一个 run 一批）。"""
    if not isinstance(run_id, str) or not run_id.strip() or run_id != run_id.strip():
        raise PageLedgerError(f"run_id 必须是非空且首尾无空白的字符串，实得 {run_id!r}")
    key = f"batch:run:{run_id}"
    if _RUN_KEY_RE.fullmatch(key) is None:
        raise PageLedgerError(f"批键形不合（batch:run:<run_id>）：{key!r}")
    return key


def batch_key_lease(lease_id: str) -> str:
    """lease 批键：batch:lease:<lease_id>（一个租约生命周期一批）。"""
    if not isinstance(lease_id, str) or not lease_id.strip() or lease_id != lease_id.strip():
        raise PageLedgerError(f"lease_id 必须是非空且首尾无空白的字符串，实得 {lease_id!r}")
    key = f"batch:lease:{lease_id}"
    if _LEASE_KEY_RE.fullmatch(key) is None:
        raise PageLedgerError(f"批键形不合（batch:lease:<lease_id>）：{key!r}")
    return key


def batch_key_gate(ts: str, gates_sha: str, row_digest: str | None = None) -> str:
    """gate 批键：batch:gate:<ts>-<gates_sha8>[-<行指纹8>]（F5 修，2026-12-07）。

    gates_sha8＝gates_sha 前 8 字符（容忍 gs:/sha256: 前缀）；ts 须合页模型
    UTC 形（与页 ts 同口径）。

    row_digest（可选，推荐）＝本门禁行的行指纹（sha256(canon(行)) 前 8 hex）。
    为什么要有它：ts 精度只到**秒**、gates_sha 又是门表指纹（同一次提交／同一进程内
    恒定），故「同秒多行」必然撞成同一批号——实测 3 个写者同秒各写 5 行 ⇒ 15 张页
    全落进一个批 `batch:gate:<ts>-<sha8>`，批内 15 页而收口人只看到 3 页，
    清单根/条数/后代汇合三红（experiments/rigs/…/BATCH2C/line-b/ROOT-CAUSE.md）。
    加行指纹即「每行一批」：批号与行一一对应，同秒并发各行互不干扰。
    不给 row_digest 时退回旧形（兼容既有调用面与历史页号；新写径一律给）。
    """
    if not isinstance(ts, str) or TS_RE.fullmatch(ts) is None:
        raise PageLedgerError(
            f"gate 批键 ts 须形如 YYYY-MM-DDTHH:MM:SSZ（UTC），实得 {ts!r}")
    if not isinstance(gates_sha, str):
        raise PageLedgerError(f"gates_sha 必须是字符串，实得 {type(gates_sha).__name__}")
    matched = _SHA8_RE.fullmatch(gates_sha.strip())
    if matched is None:
        raise PageLedgerError(f"gates_sha 须至少 8 位字符（可带 gs:/sha256: 前缀），实得 {gates_sha!r}")
    sha8 = matched.group(1)[:8]
    if row_digest is None:
        key = f"batch:gate:{ts}-{sha8}"
        if _GATE_KEY_RE.fullmatch(key) is None:
            raise PageLedgerError(f"批键形不合（batch:gate:<ts>-<gates_sha8>）：{key!r}")
        return key
    if not isinstance(row_digest, str) or _ROW8_RE.fullmatch(row_digest) is None:
        raise PageLedgerError(f"row_digest 须为 8 位小写 hex（行指纹首 8 位），实得 {row_digest!r}")
    key = f"batch:gate:{ts}-{sha8}-{row_digest}"
    if _GATE_ROW_KEY_RE.fullmatch(key) is None:
        raise PageLedgerError(
            f"批键形不合（batch:gate:<ts>-<gates_sha8>-<行指纹8>）：{key!r}")
    return key


# ── 批收口（v2 §3.2：close_batch） ────────────────────────────────────────
def _replay_drafts(replay) -> list[dict]:
    """replay＝期望页草稿列表或可调用（返回列表）；形不合即拒。"""
    drafts = replay() if callable(replay) else replay
    if drafts is None:
        return []
    if isinstance(drafts, (dict, str, bytes)) or not hasattr(drafts, "__iter__"):
        raise PageLedgerError("replay 必须是草稿列表或返回草稿列表的可调用")
    return list(drafts)


def close_batch(*, root, batch_id, replay=None, policy=None, by, via, ts=None,
                drawer=None, checkpoint_every_batches=None) -> dict:
    """批收口（v2 §3.2）：缺页补 emit→清单→预验→落账；返回收口读数。

    步序（全程持 <root>/.emit-lock flock）：
      1. 按 batch 过滤页；空集且 replay 补后仍无页 ⇒ 不建清单（显式守卫）；
      2. replay（期望页草稿列表或可调用）按 semantic_id 对差，缺页重 emit——
         草稿须自带确定性 ts（同字节幂等）；草稿 sid 已在他批在账即拒（批口径
         分歧 fail-closed）；补页链在当前唯一头后（批内页与他批页在时间上交错，
         不假设批内自成一条链——清单以 parents=批内全部页 ID 汇合兜后代性）；
      3. build_manifest(pages_in_batch=批内全部页, parents=批内全部页 ID, by/via/ts)；
         ts 缺省取批内最大页 ts（收口重跑同字节幂等）；
      4. 聚焦预验：verify_manifest 只对本批页集跑（清单验红整批拒，账不落半张）；
         全账清单普查仍归 cli verify（并发批各自在途不互卡收口）；
      5. 落清单；checkpoint_every_batches（函数参数或 [page] 政策键，缺省不起）
         每 N 份清单自动建一次合并检查点（ts＝清单 ts，重跑幂等）。
    """
    policy = policy if policy is not None else load_policy()
    if not isinstance(batch_id, str) or not batch_id.startswith("batch:") \
            or not batch_id[len("batch:"):].strip():
        raise PageLedgerError(f"batch_id 必须形如 batch:<非空>：{batch_id!r}")
    control_batch = _pointer(policy, "batch_control", "batch:control")
    if batch_id == control_batch:
        raise PageLedgerError(f"控制批 {control_batch!r} 不收口（不建清单）")

    with _emit_lock(root):
        store = PageStore(root, policy=policy)
        # 写前自愈（W6）：缺席/有缺口先全量重建；失败时本批尚未落任何新页。
        # 全程一条 W4 缓存连接：补页、清单、检查点都由它 upsert 收齐，中途不再
        # 复判缺口（否则「页已落盘、索引未 upsert」会被当成缺口而白扫全账）。
        file_count = _count_page_files(store)
        index, pooled = _open_write_index(store, file_count=file_count)
        try:
            pages_all = list(store.iter_pages())
            manifest_kind = _pointer(policy, "manifest_kind", "batch_manifest")

            batch_pages = [p for p in pages_all
                           if p.get("batch_id") == batch_id
                           and p.get("kind") != manifest_kind]
            batch_sids = {p.get("semantic_id") for p in batch_pages}

            # ── replay 对差：sid 判「已在账」，缺页补 emit ──────────────────
            drafts = _replay_drafts(replay)
            emitted: list[dict] = []
            if drafts:
                existing_sids: dict[str, dict] = {}
                for page in pages_all:
                    sid = page.get("semantic_id")
                    if isinstance(sid, str):
                        existing_sids.setdefault(sid, page)
                seen_draft_sids: set[str] = set()
                pending: list[dict] = []
                for i, draft in enumerate(drafts):
                    _draft_check(draft, f"replay[{i}]", allow_parents=False)
                    if draft.get("ts") is None:
                        raise PageLedgerError(
                            f"replay[{i}] 草稿缺 ts（收口重放须确定性时间戳，同字节幂等）")
                    split_public(policy, draft["kind"], draft["payload"])  # 键面闭集先过
                    sid = _draft_sid(draft)
                    if sid in seen_draft_sids:
                        raise PageLedgerError(f"replay[{i}] 草稿 sid 重复：{sid}")
                    seen_draft_sids.add(sid)
                    if sid in batch_sids:
                        continue  # 已在账（同点同位；决定不同归冲突面，不在收口改写）
                    elsewhere = existing_sids.get(sid)
                    if elsewhere is not None:
                        raise PageLedgerError(
                            f"replay[{i}] 草稿 sid 已以他批在账"
                            f"（batch={elsewhere.get('batch_id')!r}）——批口径分歧，拒收口")
                    pending.append(draft)
                prev_id: str | None = None
                for draft in pending:
                    if prev_id is not None:
                        parents = (prev_id,)
                    else:
                        # 补页接当前唯一头（多头即拒——先合并检查点再收口）。
                        parents = _auto_parents(store, policy, draft["kind"])
                    public, commitment, content_ref = _split_with_drawer(
                        policy, draft["kind"], draft["payload"],
                        draft.get("drawer", drawer))
                    page = build_page(
                        kind=draft["kind"],
                        entity_key=draft["entity_key"],
                        semantic_key=draft["semantic_key"],
                        decision=draft["decision"],
                        public=public,
                        commitment=commitment,
                        content_ref=content_ref,
                        parents=parents,
                        by=draft["by"],
                        via=draft["via"],
                        on_behalf_of=draft.get("on_behalf_of"),
                        ts=draft["ts"],
                        batch_id=batch_id,
                        policy=policy,
                    )
                    path = store.write(page)
                    prev_id = page[PAGE_ID_FIELD]
                    emitted.append(page)
                if emitted:
                    index.upsert_many([(p, str(store.path_for(p[PAGE_ID_FIELD])),
                                        d.get("ops"))
                                       for p, d in zip(emitted, pending)])

            # ── 空集守卫：批内无页 ⇒ 不建清单 ────────────────────────────────
            if not batch_pages and not emitted:
                return {
                    "batch_id": batch_id,
                    "manifest": None,
                    "pages_in_batch": 0,
                    "emitted": [],
                    "checkpoint": None,
                    "verify_problems": [],
                }

            # ── 清单：批内全部页覆盖、全部页 ID 汇父；ts 缺省取批内最大 ts ────
            batch_all = [p for p in pages_all + emitted
                         if p.get("batch_id") == batch_id]
            parent_ids = sorted(p[PAGE_ID_FIELD] for p in batch_all
                                if p.get("kind") != manifest_kind)
            manifest_ts = ts if ts is not None else max(
                str(p.get("ts")) for p in batch_all if p.get("kind") != manifest_kind)
            candidate = build_manifest(
                batch_id=batch_id,
                pages_in_batch=batch_all,
                parents=parent_ids,
                by=by,
                via=via,
                ts=manifest_ts,
                policy=policy,
            )

            # ── 聚焦预验：清单验红整批拒（不落半张账） ──────────────────────
            scope = [p for p in pages_all if p.get("batch_id") == batch_id]
            problems = verify_manifest(candidate, scope + emitted + [candidate], policy)
            if problems:
                raise PageLedgerError(
                    "批收口拒（清单预验红，整批不落）：" + "；".join(problems))

            path = store.write(candidate)
            index.upsert(candidate, str(path))

            # ── 每 N 批自动检查点（缺省不起；政策键 A2 后补） ────────────────
            checkpoint_id = None
            every = checkpoint_every_batches
            if every is None:
                every = _page_cfg(policy).get("checkpoint_every_batches")
            if every is not None:
                try:
                    n = int(every)
                except (TypeError, ValueError) as exc:
                    raise PageLedgerError(
                        f"checkpoint_every_batches 必须是整数，实得 {every!r}") from exc
                if n < 1:
                    raise PageLedgerError(
                        f"checkpoint_every_batches 须 ≥1，实得 {n}")
                # 重跑幂等：候选清单可能与账内同页（同 page_id），去重再计数。
                unique_now = {p[PAGE_ID_FIELD]: p
                              for p in pages_all + emitted + [candidate]}
                all_now = list(unique_now.values())
                manifest_total = sum(
                    1 for p in all_now if p.get("kind") == manifest_kind)
                if manifest_total % n == 0:
                    checkpoint = build_checkpoint(
                        pages=all_now,
                        heads=dag_heads(all_now),
                        by=by,
                        via=via,
                        ts=candidate["ts"],
                        policy=policy,
                    )
                    cp_path = store.write(checkpoint)
                    index.upsert(checkpoint, str(cp_path))
                    checkpoint_id = checkpoint[PAGE_ID_FIELD]

            return {
                "batch_id": batch_id,
                "manifest": candidate[PAGE_ID_FIELD],
                "pages_in_batch": len(parent_ids),
                "emitted": [p[PAGE_ID_FIELD] for p in emitted],
                "checkpoint": checkpoint_id,
                "ts": manifest_ts,
            }
        finally:
            if not pooled:
                index.close()


# ── 批结算态（与 lease／taskbook 适配器同口径；W5 批） ─────────────────────────
def batch_settlement_state(*, root, batch_id, policy) -> str:
    """批结算态：empty（批内无页）／open（未收口）／settled（已收口未增长）／grown（收口后增长）。

    grown＝收口后再写同批（v2 设计红：清单根不符，verify 点名）——调用方据此
    **不二次收口**（再收＝第二份清单，红上加红）；本读数只决定「要不要收口」，
    不定红绿。与 py/lease.py 与 py/taskbook.py 的 _batch_settlement_state 逐行同口径
    （三处一形；本件是适配器共用的加法助手，既有 emit／close_batch 行为一字未动）。
    """
    if not isinstance(batch_id, str) or not batch_id:
        raise PageLedgerError(f"batch_id 必须是非空字符串，实得 {batch_id!r}")
    store = PageStore(root, policy=policy)
    manifest_kind = str(_page_cfg(policy).get("manifest_kind", "batch_manifest"))
    pages = [p for p in store.iter_pages() if p.get("batch_id") == batch_id]
    if not pages:
        return "empty"
    ids = sorted(p["page_id"] for p in pages if p.get("kind") != manifest_kind)
    manifests = [p for p in pages if p.get("kind") == manifest_kind]
    if not manifests:
        return "open"
    roots = {p.get("public", {}).get("page_ids_root") for p in manifests}
    if len(manifests) == 1 and roots == {tagged_hash("pr", ids)}:
        return "settled"
    return "grown"


# ── 适配器开关小件（缺省 off 零行为变化；spec §11；R98.5 起三态） ─────────
def page_ledger_enabled(environ=None) -> bool:
    """双写开否——判据走**唯一求值点** `policy.resolve_mode()`（R97.2）。

    旧口径（读 SIH_PAGE_LEDGER 环境变量）已作废：模式由法源 `[page.mode]` 段决定，
    会话级覆盖只认 `SIH_LEDGER_MODE_SESSION` 一个登记过的变量（总台正门写入）。
    旧旗仍在环境里 ⇒ 求值点红停（有人 export 了旧旗以为双写开着，其实没开——拒比忽略老实）。

    法源 `[page.mode]` 段**不许缺席**（R98.4 缺席即红）；段在而未写 write_mode＝按字段
    缺省（只写旧库，不双写）。
    """
    from .policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    return resolve_mode(environ=environ)["write_mode"] == "dual_write"


def page_write_enabled(environ=None) -> bool:
    """页写开否（双写**或**只写页，R98.5）——页根前置校验与配对护栏的判据。

    dual_write＝旧库＋页两本都写；page_ledger_only＝只发页、不开旧库（R98.5 只写页
    账接线）。两者都要求页根在位可写、都受配对护栏管；legacy_only＝都不要求。
    """
    from .policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    return resolve_mode(environ=environ)["write_mode"] in ("dual_write", "page_ledger_only")


def page_only_write_enabled(environ=None) -> bool:
    """只写页（不开旧库）开否——R98.5；四条流写入口据此跳过旧库写面。"""
    from .policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    return resolve_mode(environ=environ)["write_mode"] == "page_ledger_only"


# 生产页根写授权（R108.1）：与旧路写「缺省生产库」**同一枚旗、同一语义**——
# 旗名与判旗都从 ledgerdb 的现役单源取（`SIH_LEDGER_WRITE_AUTHORIZED`＝"1"，见
# _write_authorized），不在本件再造一份常量。沙箱页根、测试、演练（非生产页根）
# 不触旗。没旗＝红停（不是悄悄跳过、也不是写到别处）。


def _write_authorized(environ=None) -> bool:
    """页写授权现查——**直用 ledgerdb 的同一判旗函数**（同一枚旗、同一语义、零复制）。

    environ 参数供测试传替身环境（判旗函数本身只读真环境时走 os.environ）。
    """
    import ledgerdb  # noqa: PLC0415 晚加载：与 page_ledger.fence 同法（无循环）
    if environ is None:
        return ledgerdb._write_authorized()
    env_name = ledgerdb._WRITE_AUTHORIZATION_ENV
    return env_name in environ and environ[env_name] == "1"


def _mode_policy_doc():
    """写面判据用的政策件文档：模式装载缝在场上就用它，否则读盘上政策件。

    与 `policy.resolve_mode()` 的判据源**同源**（policy._MODE_POLICY_LOADER 是
    「模式从哪本政策件来」的唯一接缝）——生产对判读（配对护栏／授权执法）若另读
    一份文档，演练注入的文档就会出现「模式按这份、生产按那份」的半对形态
    （2026-12-07T10:22Z 事故的邻类）。测试与演练经 `set_mode_policy_loader`
    注入文档时，写面的一切判据都跟这份文档走。
    """
    from . import policy as _policy  # noqa: PLC0415
    if _policy._MODE_POLICY_LOADER is not None:
        return _policy._MODE_POLICY_LOADER()
    return load_policy()


def ensure_root_write_authorized(policy: dict, root) -> None:
    """生产页根授权关（R108.1／R115.3 下沉版）：**任何**页发射面写生产页根都须带旗。

    页根＝政策件 `[page.production]` 声明的生产页根而 `SIH_LEDGER_WRITE_AUTHORIZED≠1`
    ⇒ 在落任何字节（含建页根目录）之前红停「生产页根红停未授权写」。判旗直用
    ledgerdb 现役函数（同一枚旗同一语义，零复制）；非生产页根不触旗。
    调用点＝页发射唯一入口（emit／emit_many）与签收单页直写径（emit_signoff_page）
    ——四流写入口的 precheck_page_write 另含页根在位/可写校验，两道闸互补。
    """
    from .pairing import is_production_root  # noqa: PLC0415 晚加载：防循环
    if is_production_root(policy, root) and not _write_authorized():
        import ledgerdb  # noqa: PLC0415 旗名单源：ledgerdb 现役声明
        raise PageLedgerError(
            f"生产页根红停未授权写（{ledgerdb._WRITE_AUTHORIZATION_ENV} 未设＝1）：{root}"
            "——与旧路写缺省生产库同一枚旗同一语义（R108.1／R115.3）；"
            "沙箱／演练请用非生产页根")


def precheck_page_write(environ=None) -> Path | None:
    """写页前置校验（R97.5①：**在动库之前**）——页写开着（双写或只写页）时页根必须在位可写。

    半截写的老形态：行先落库、随后发页时因缺页根抛 ⇒ 库已多一行、页没有。
    本函数把「页根在位可写」这道闸**提到动库之前**：页写开着而页根缺失／不可写 ⇒
    此刻就红停（库零行；只写页形态则根本不动库）。页写没开 ⇒ 返回 None（走旧路，
    行为一字不变）。

    生产页根写授权（R108.1）：页根＝政策件 [page.production] 声明的生产页根 ⇒ 必须带
    `SIH_LEDGER_WRITE_AUTHORIZED=1`（与旧路写缺省生产库同一枚旗、同一语义，判旗直用
    ledgerdb 的现役函数）——没旗即红停「生产页根红停未授权写」；非生产页根
    （沙箱／测试／演练）不触旗。

    返回校验通过的页根（调用方据此发页，不必再问一次）。
    """
    if not page_write_enabled(environ=environ):
        return None
    root = shadow_root(environ)
    from .pairing import is_production_root  # noqa: PLC0415 晚加载：防循环
    if is_production_root(_mode_policy_doc(), root) \
            and not _write_authorized(environ=environ):
        import ledgerdb  # noqa: PLC0415 旗名单源：ledgerdb 现役声明
        raise PageLedgerError(
            f"生产页根红停未授权写（{ledgerdb._WRITE_AUTHORIZATION_ENV} 未设＝1）：{root}"
            "——与旧路写缺省生产库同一枚旗同一语义（R108.1）；"
            "沙箱／演练请用非生产页根")
    if not root.exists():
        raise PageLedgerError(
            f"活页账页写缺页根（{ROOT_ENV} 未设或路径不在盘）：{root}"
            "——写页前置校验红停（动库之前）：不许留下「库已多一行、页没有」的半截写")
    if not os.access(root, os.W_OK):
        raise PageLedgerError(
            f"活页账页写页根不可写：{root}——写页前置校验红停（动库之前）")
    return root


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
