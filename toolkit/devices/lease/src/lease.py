"""租约工具（lease）——工地（worktree）的签还执法面：现势／续约／正规取消／扫场三态。

用法：
    python3 lease.py status            # 全部租约现势（从账单遍推导，不设内存态）
    python3 lease.py renew <lease_id>  # 续约：校验分支已对齐主分支，落 renewed 行
    python3 lease.py cancel <lease_id> [--reason 理由]  # 正规取消零提交废弃工地
    python3 lease.py sweep [--fix]     # 扫场三态（只报；--fix 才动，且只走既有 git 通道）
    python3 lease.py read [--ledger 账路]        # 读面：装载指定账路的租约账（装载即验）
    python3 lease.py append --ledger 账路 --row <整行 json>  # 写面：追一行租约账
    python3 lease.py derive [--ledger 账路] [--repo 仓根]    # 读面：推导租约现势
    python3 lease.py policy             # 读面：现读政策件（状态／事件／账字段闭集）
    python3 lease.py shadow-status [--repo 仓根] [--ledger 影子账路]  # 影子租约账现势（H3a·mode=shadow）
    python3 lease.py shadow-seal --branch … --base-commit … [--repo 仓根] [--ledger 影子账路]
    python3 lease.py shadow-returned <lease_id> [--branch …] [--repo 仓根] [--ledger 影子账路]
    python3 lease.py shadow-expired <lease_id> [--repo 仓根] [--ledger 影子账路]
    python3 lease.py --selftest        # 负例自证（闸可杀：坏料必被抓住）
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据住 lease-policy.toml（core_law 键；态闭集／事件闭集／参数／扫场三态／接线／账字段闭集）；
法条住 lease.toml（core_mathematical_model 键；LSE-01..06）——本件只求值，代码零私设规则
（闭集、阈值、处置、字段、账路全部现读政策件）。

账路（S3a：租约账切库）：默认账（本仓内 canonical 账路 lease.ndjson，lease 键）的读写
走 SQLite 流「lease」（底座台账件 ledgerdb，判据住 ledger-policy.toml（core_law 键））；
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
import desk_wake as _wake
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
ROOT = _wake.project_dir(Path(__file__))
import pathreg
REPO_ANCHOR = _wake.project_dir()
POLICY = _wake.path_join('core_law', 'lease-policy.toml')
TOOL = 'lease'
REQUIRED_SECTIONS = ('schema', 'states', 'events', 'params', 'sweep', 'wiring', 'cancel', 'ledger')
REQUIRED_BODY_KEYS = ('lease_id', 'event', 'ts', 'branch', 'base_commit', 'worktree', 'holder', 'sealed_at', 'run_id', 'note')
FIX_CHANNELS = ('git-worktree-prune', 'git-worktree-remove', 'git-branch-delete')

def _paths_for(root: Path=ROOT):
    """按根取逻辑句柄：生产根用本件句柄；沙箱根复用真注册表（R77.1-3）。"""
    root = Path(root).resolve()
    if root == ROOT:
        return _wake.provider()
    return pathreg.Registry(root, registry_path=_wake.registry_path())

class LeaseError(Exception):
    """租约面的红（失败关闭，不猜、不默认）。"""

def emit(status: str, detail, code: int) -> int:
    from page_ledger.policy import receipt_with_mode
    payload = receipt_with_mode({'tool': TOOL, 'status': status, 'detail': detail, 'forms_pending': []})
    print(json.dumps(payload, ensure_ascii=False))
    return code

def load_policy(path: Path=POLICY) -> dict:
    """读政策件并即验（缺段、越闭集、坏类型＝拒载，不猜默认值）。"""
    if not Path(path).is_file():
        raise LeaseError(f'政策件缺件：{path}（fail-closed，不跳过）')
    try:
        doc = tomllib.loads(Path(path).read_text(encoding='utf-8'))
    except tomllib.TOMLDecodeError as exc:
        raise LeaseError(f'政策件解析失败：{exc}')
    missing = [s for s in REQUIRED_SECTIONS if s not in doc]
    if missing:
        raise LeaseError(f"政策件缺段：{'、'.join(missing)}（fail-closed，不跳过）")
    states, events = (doc['states'], doc['events'])
    params, sweep = (doc['params'], doc['sweep'])
    wiring, ledger = (doc['wiring'], doc['ledger'])
    closed = states.get('closed_set')
    if not isinstance(closed, list) or not closed or (not all((isinstance(s, str) and s.strip() for s in closed))):
        raise LeaseError('政策件 [states].closed_set 不合法（须非空字符串数组）')
    ev_closed = events.get('closed_set')
    if not isinstance(ev_closed, list) or not ev_closed:
        raise LeaseError('政策件 [events].closed_set 不合法（须非空数组）')
    if len(set(ev_closed)) != len(ev_closed):
        raise LeaseError(f'政策件 [events].closed_set 有重复：{ev_closed}')
    ev_state = states.get('event_state')
    if not isinstance(ev_state, dict) or not ev_state:
        raise LeaseError('政策件 [states].event_state 不合法（须非空表）')
    if set(ev_state) != set(ev_closed):
        raise LeaseError(f'事件闭集与事件态映射对不上：闭集 {sorted(ev_closed)}／映射 {sorted(ev_state)}')
    for ev, st in sorted(ev_state.items()):
        if st not in closed:
            raise LeaseError(f'事件 {ev!r} 的态 {st!r} 越态闭集 {closed}')
    drift_state = states.get('drift_state')
    if drift_state not in closed:
        raise LeaseError(f'政策件 [states].drift_state={drift_state!r} 越态闭集 {closed}')
    for st in states.get('terminal_states', []):
        if st not in closed:
            raise LeaseError(f'政策件 [states].terminal_states 里的 {st!r} 越态闭集 {closed}')
    for key in ('drift_threshold_commits', 'deposit_max_active'):
        val = params.get(key)
        if not isinstance(val, int) or isinstance(val, bool) or val < 0:
            raise LeaseError(f'政策件 [params].{key} 不合法（非负整数）：{val!r}')
    if int(params['deposit_max_active']) < 1:
        raise LeaseError('政策件 [params].deposit_max_active 须 ≥ 1（押金上限为零＝永不许签）')
    ttl = params.get('wall_clock_ttl_hours')
    if not isinstance(ttl, str):
        raise LeaseError(f'政策件 [params].wall_clock_ttl_hours 不合法（须字符串，空串＝关）：{ttl!r}')
    if ttl and (not ttl.strip().isdigit()):
        raise LeaseError(f'政策件 [params].wall_clock_ttl_hours 非法值：{ttl!r}（须整数小时或空串）')
    master_ref = params.get('master_ref', 'master')
    if not isinstance(master_ref, str) or not master_ref.strip():
        raise LeaseError(f'政策件 [params].master_ref 不合法：{master_ref!r}')
    for st in params.get('deposit_active_states', []):
        if st not in closed:
            raise LeaseError(f'政策件 [params].deposit_active_states 里的 {st!r} 越态闭集 {closed}')
    override_states = params.get('drift_override_states')
    if not isinstance(override_states, list) or not override_states or (not all((isinstance(s, str) and s.strip() for s in override_states))):
        raise LeaseError(f'政策件 [params].drift_override_states 不合法（须非空字符串数组）：{override_states!r}')
    for st in override_states:
        if st not in closed:
            raise LeaseError(f'政策件 [params].drift_override_states 里的 {st!r} 越态闭集 {closed}')
    for st in override_states:
        if st in states.get('terminal_states', []):
            raise LeaseError(f'政策件 [params].drift_override_states 里的 {st!r} 是终态（终态被漂移覆盖＝荒谬，死租约打回在途、押金泄漏）')
    disps = sweep.get('dispositions')
    if not isinstance(disps, list) or not disps:
        raise LeaseError('政策件 [sweep].dispositions 不合法（须非空数组）')
    for st in sweep.get('target_states', []):
        if st not in closed:
            raise LeaseError(f'政策件 [sweep].target_states 里的 {st!r} 越态闭集 {closed}')
    if sweep.get('report_only') is not True:
        raise LeaseError('政策件 [sweep].report_only 必须为 true（只报不执是红线）')
    if sweep.get('human_decide_never_touched') is not True:
        raise LeaseError('政策件 [sweep].human_decide_never_touched 必须为 true（人判类永不动）')
    if sweep.get('expired_event') not in ev_closed:
        raise LeaseError(f"政策件 [sweep].expired_event={sweep.get('expired_event')!r} 越事件闭集 {ev_closed}")
    for ch in sweep.get('fix_channels', []):
        if ch not in FIX_CHANNELS:
            raise LeaseError(f'政策件 [sweep].fix_channels 里的 {ch!r} 不在既有 git 通道闭集 {list(FIX_CHANNELS)}')
    for key in ('dispatch_event', 'collect_merged_event'):
        if wiring.get(key) not in ev_closed:
            raise LeaseError(f'政策件 [wiring].{key}={wiring.get(key)!r} 越事件闭集 {ev_closed}')
    cf = wiring.get('collect_failed_event')
    if cf and cf not in ev_closed:
        raise LeaseError(f'政策件 [wiring].collect_failed_event={cf!r} 越事件闭集 {ev_closed}')
    runs_path = wiring.get('taskbook_runs_path')
    if not isinstance(runs_path, str) or not runs_path.strip():
        raise LeaseError('政策件 [wiring].taskbook_runs_path 不合法（须非空路径）')
    cancel = doc['cancel']
    if cancel.get('event') not in ev_closed:
        raise LeaseError(f"政策件 [cancel].event={cancel.get('event')!r} 越事件闭集 {ev_closed}")
    for key in ('require_zero_commits', 'require_clean', 'require_stopped', 'remove_worktree', 'delete_branch'):
        if cancel.get(key) is not True:
            raise LeaseError(f'政策件 [cancel].{key} 必须为 true（取消安全条件不许关闭）')
    fields = ledger.get('fields')
    if not isinstance(fields, list) or not fields:
        raise LeaseError('政策件 [ledger].fields 不合法（须非空数组）')
    if len(set(fields)) != len(fields):
        raise LeaseError(f'政策件 [ledger].fields 有重复：{fields}')
    lack = [k for k in REQUIRED_BODY_KEYS if k not in fields]
    if lack:
        raise LeaseError(f"政策件 [ledger].fields 缺必备键：{'、'.join(lack)}")
    if not isinstance(ledger.get('genesis'), str) or not ledger['genesis']:
        raise LeaseError('政策件 [ledger].genesis 不合法（须非空字符串）')
    if not isinstance(ledger.get('path'), str) or not ledger['path']:
        raise LeaseError('政策件 [ledger].path 不合法（须非空字符串）')
    return doc

def sha16(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]

def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))

def row_hash(body: dict, prev: str) -> str:
    b = {k: v for k, v in body.items() if k not in ('prev', 'hash')}
    return sha16(prev + '|' + canon(b))

def ledger_path(policy: dict, repo: Path) -> Path:
    """租约账落点：政策件登记的仓根相对串经路径源解析（登记位置串一律 resolve_declared）。"""
    return _paths_for(repo).resolve_declared(str(policy['ledger']['path']))
DB_STREAM = 'lease'

def _db_module():
    """台账底座件（ledgerdb）——按需导入（缺件即红，不静默降级成文件账）。"""
    try:
        import ledgerdb
    except ImportError as exc:
        raise LeaseError(f'台账底座件缺件（ledgerdb 不可导入）：{exc}') from exc
    return ledgerdb

def _is_db_ledger(path: Path) -> bool:
    """默认账判定：账路在本仓（ROOT）内＝canonical 账走 SQLite；仓外显式路径走文件。

    沙箱仓（临时目录里的真仓）的账件不在 ROOT 内 ⇒ 走文件读法（既有考题零改）；
    本仓（含任一 worktree）内的默认账 ⇒ 走底座流 lease。
    """
    try:
        target = Path(path).resolve()
        root = REPO_ANCHOR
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
        return {'imported': False, 'reason': '流已有行（不重复导入）'}
    src = Path(path)
    if not src.is_file():
        return {'imported': False, 'reason': '旧账文件不在盘'}
    out = ldb.import_legacy(conn, DB_STREAM, src, pol)
    return {'imported': True, 'detail': out}

@contextlib.contextmanager
def _db_conn(path: Path):
    """开库＋建表＋首次自动导入旧账——DB 面的唯一入口（事务排队、只追加）。"""
    ldb = _db_module()
    pol = ldb.load_policy()
    conn = ldb.connect(None, pol)
    try:
        ldb.init_db(conn)
        _import_legacy_once(conn, path, ldb, pol)
        yield (conn, pol)
    finally:
        conn.close()

def _load_ledger_db(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """DB 面读账：行序＝seq 升序；字段闭集与事件闭集仍在本件原处校验（不放宽）。"""
    fields = list(policy['ledger']['fields'])
    events = list(policy['events']['closed_set'])
    rows: list[dict] = []
    problems: list[str] = []
    ldb = _db_module()
    with _db_conn(path) as (conn, _pol):
        for rec in ldb.iter_events(conn, DB_STREAM):
            i = len(rows) + 1
            payload = rec.get('payload')
            if not isinstance(payload, dict):
                problems.append(f'第 {i} 行 payload 不是对象')
                continue
            row = dict(payload)
            row.setdefault('prev', str(rec.get('prev_hash', '')))
            row.setdefault('hash', str(rec.get('hash', '')))
            extra = sorted(set(row) - set(fields))
            missing = sorted(set(fields) - set(row))
            if extra:
                problems.append(f'第 {i} 行多键 {extra}（字段闭集）')
            if missing:
                problems.append(f'第 {i} 行缺键 {missing}')
            if row.get('event') not in events:
                problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
            rows.append(row)
    return (rows, problems)

def _append_event_db(draft: dict, path: Path) -> dict:
    """默认账写面：底座追加（只追加＋事务排队；并发写靠写锁排队）。"""
    ldb = _db_module()
    with _db_conn(path) as (conn, pol):
        rec = ldb.append_event(conn, DB_STREAM, str(draft['event']), str(draft.get('lease_id', '')), dict(draft), ts=str(draft.get('ts') or ''), origin='live', policy=pol)
        _page_ledger_emit_lease(draft)
        _page_ledger_close_lease_if_terminal(draft, conn)
    body = dict(rec.get('payload') or {})
    body.setdefault('prev', str(rec.get('prev_hash', '')))
    body.setdefault('hash', str(rec.get('hash', '')))
    return body
_LEASE_PAGE_PUBLIC = ('lease_id', 'event', 'branch', 'base_commit', 'holder', 'run_id')
_LEASE_PAGE_OPS = ('worktree', 'sealed_at', 'note')

def _lease_page_draft(row: dict) -> dict:
    """租约账行 → lease_event 页草稿（emit 与 close_batch replay 共用一投影）。

    payload＝公开六键恰闭集；ops＝worktree/sealed_at（None 归空串）；批键＝
    batch:lease:<lease_id>；ts 取行 ts（重放同字节幂等的前提）。
    """
    from page_ledger import writer
    lease_id = str(row.get('lease_id', ''))
    event = str(row.get('event', ''))
    values = {key: '' if row.get(key) is None else row.get(key) for key in _LEASE_PAGE_PUBLIC}
    return {'kind': 'lease_event', 'entity_key': lease_id, 'semantic_key': {'lease_id': lease_id, 'event': event}, 'decision': {'lease_id': lease_id, 'event': event, 'branch': values['branch'], 'base_commit': values['base_commit']}, 'payload': values, 'refs': [f'lease:{lease_id}'], 'by': 'lease', 'via': 'lease.py', 'batch_id': writer.batch_key_lease(lease_id), 'ts': str(row.get('ts') or ''), 'ops': {key: '' if row.get(key) is None else row.get(key) for key in _LEASE_PAGE_OPS}}

def _lease_terminal_events(policy: dict) -> set[str]:
    """终局事件闭集现读页政策件（[page.kinds.lease_event].terminal_events）。"""
    rule = (policy.get('page') or policy).get('kinds', {}).get('lease_event') or {}
    return set(rule.get('terminal_events') or ())

def _batch_settlement_state(root, batch_id: str, policy: dict) -> str:
    """批结算态：empty（批内无页）／open（未收口）／settled（已收口未增长）／grown（收口后增长）。

    grown＝收口后再写同批（v2 设计红：清单根不符，verify 点名）——适配器不再二次
    收口（再收＝第二份清单，红上加红）；本读数只决定「要不要收口」，不定红绿。
    """
    from page_ledger.canon import tagged_hash
    from page_ledger.store import PageStore
    store = PageStore(root, policy=policy)
    manifest_kind = str((policy.get('page') or policy).get('manifest_kind', 'batch_manifest'))
    pages = [p for p in store.iter_pages() if p.get('batch_id') == batch_id]
    if not pages:
        return 'empty'
    ids = sorted((p['page_id'] for p in pages if p.get('kind') != manifest_kind))
    manifests = [p for p in pages if p.get('kind') == manifest_kind]
    if not manifests:
        return 'open'
    roots = {p.get('public', {}).get('page_ids_root') for p in manifests}
    if len(manifests) == 1 and roots == {tagged_hash('pr', ids)}:
        return 'settled'
    return 'grown'

def _page_ledger_emit_lease(draft: dict) -> None:
    """页写开着（双写或只写页，R98.5）才把本次租约行写成 lease_event 页；失败即抛，不吞。

    v2 脱敏：payload＝公开六键；ops＝worktree/sealed_at 进本机工作台；无抽屉无承诺。
    by="lease"、via="lease.py"；refs＝lease:<lease_id>；批键＝batch:lease:<lease_id>。
    缺 SIH_LEDGER_HOME 即抛——fail-closed，不猜路径。
    """
    from page_ledger import writer
    if not writer.page_write_enabled():
        return
    policy = writer.load_policy()
    page_draft = _lease_page_draft(draft)
    writer.emit(root=writer.shadow_root(), policy=policy, **page_draft)

def _page_ledger_close_lease_if_terminal(draft: dict, conn) -> None:
    """终局事件（returned/cancelled/expired，闭集现读页政策件）行后批收口；失败即抛。

    双写形态（conn 非 None）：replay＝该租约全部旧账行的页草稿（自带确定性 ts/ops）
    ——跨进程先落的事件页若缺（emit 曾失败/页根后建），收口按 sid 对差补页（同字节
    幂等）。只写页形态（conn 为 None，R98.5）：不开旧库——页已是唯一账面，收口只建
    清单（replay=None；发页失败即整事件失败，不存在「旧行有、页缺」的可补差）。
    批已收口未增长则跳过；收口后增长（不该发生：终局后工具拒绝再写）不二次收口
    ——verify 点名。
    """
    from page_ledger import writer
    if not writer.page_write_enabled():
        return
    policy = writer.load_policy()
    lease_id = str(draft.get('lease_id', ''))
    if not lease_id or str(draft.get('event', '')) not in _lease_terminal_events(policy):
        return
    drafts = None
    if conn is not None:
        rows = [rec.get('payload') for rec in _db_module().iter_events(conn, DB_STREAM) if isinstance(rec.get('payload'), dict) and str(rec['payload'].get('lease_id', '')) == lease_id]
        drafts = [_lease_page_draft(row) for row in rows if row is not None]
    batch_id = writer.batch_key_lease(lease_id)
    root = writer.shadow_root()
    state = _batch_settlement_state(root, batch_id, policy)
    if state in ('empty', 'settled', 'grown'):
        return
    writer.close_batch(root=root, batch_id=batch_id, replay=drafts, by='lease', via='lease.py', policy=policy)

def read_pages_for_stream(stream: str) -> list[dict]:
    """只读投影：SIH_LEDGER_HOME 页集合里流 stream（lease）的行。

    默认读面不切换（读分流见 _load_rows_default）——本函数只供测试与一致对表用。
    """
    from page_ledger import writer
    return writer.read_pages_for_stream(writer.shadow_root(), stream)

def _page_read_rows_or_red(stream: str) -> list[dict] | None:
    """旗开时的页账行：有页→行投影（ops 缺项红）；页根缺席/流空→None（影子回退）。"""
    from page_ledger import read as page_read
    from page_ledger.errors import PageLedgerError
    if not page_read.read_enabled():
        return None
    try:
        root = page_read.page_root()
        return page_read.rows_if_available(root, stream)
    except PageLedgerError as exc:
        raise LeaseError(f'页账读源红（fail-closed）：{exc}') from exc

def _load_rows_default(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """租约账默认读法：read_mode=legacy（缺省）＝旧路一字不变（含退役标记不问）。

    read_mode=page_ledger ⇒ 只读页投影（public＋本机工作台 ops；ops 缺项红退人），
    **一次都不打开旧库文件**——影子回退分支已删（R102.1）：页账该流缺席＝明报红，
    不回退旧库、不看退役标记。只在档案里才有的行走页账自己的档案面。
    """
    if _is_db_ledger(path):
        from page_ledger import read as page_read
        if page_read.read_enabled():
            rows = _page_read_rows_or_red('lease')
            if rows is not None:
                return (rows, [])
            raise LeaseError('页账该流缺席（lease）：页账读面不回退旧库（R102.1）——法源 read_mode=page_ledger 时只认页账；先切正（migrate/freeze）或改法源')
    return load_ledger(path, policy)

def _ledger_problems_default(path: Path, rows: list[dict], policy: dict) -> list[str]:
    """链红读法与 _load_rows_default 同分流（R112.2）：页账模式只认页账自验。

    行读页时链验归页账自验（store 读页即验；全账判定归 page-ledger
    verify/reconcile）⇒ 流有页即零链红；页根探不了／该流缺席 ⇒ **明报红**，
    不落旧链验（ledger_problems 会开旧库——页账模式下读面任何一段都不开旧库）。
    legacy 读法（read_mode=legacy）照旧走 ledger_problems，一字不改。
    """
    if _is_db_ledger(path):
        from page_ledger import read as page_read
        from page_ledger.errors import PageLedgerError
        if page_read.read_enabled():
            try:
                root = page_read.page_root()
            except PageLedgerError as exc:
                raise LeaseError(f'页账读源红（fail-closed）：{exc}') from exc
            if page_read.stream_has_pages(root, 'lease'):
                return []
            raise LeaseError('页账该流缺席（lease 链验）：页账读面不回退旧库（R112.2）——法源 read_mode=page_ledger 时只认页账；先切正（migrate/freeze）或改法源')
    return ledger_problems(path, rows, policy)

def body_fields(policy: dict) -> list[str]:
    return [f for f in policy['ledger']['fields'] if f not in ('prev', 'hash')]

def load_ledger(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """装载租约账并即验（越型事件／多键／缺键＝红单）。

    默认账（本仓内 canonical 账路）走 SQLite 流 lease；仓外显式路径走文件读法。
    """
    if _is_db_ledger(path):
        return _load_ledger_db(path, policy)
    fields = list(policy['ledger']['fields'])
    events = list(policy['events']['closed_set'])
    rows: list[dict] = []
    problems: list[str] = []
    path = Path(path)
    if not path.exists():
        return (rows, problems)
    for i, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f'第 {i} 行不是 JSON（{exc}）')
            continue
        if not isinstance(row, dict):
            problems.append(f'第 {i} 行不是对象')
            continue
        extra = sorted(set(row) - set(fields))
        missing = sorted(set(fields) - set(row))
        if extra:
            problems.append(f'第 {i} 行多键 {extra}（字段闭集）')
        if missing:
            problems.append(f'第 {i} 行缺键 {missing}')
        if row.get('event') not in events:
            problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
        rows.append(row)
    return (rows, problems)

def chain_problems(rows: list[dict], policy: dict) -> list[str]:
    """账链自洽（纯函数）：prev 链断／hash 对不上即红。"""
    problems: list[str] = []
    prev = str(policy['ledger']['genesis'])
    for i, row in enumerate(rows, start=1):
        if row.get('prev') != prev:
            problems.append(f'第 {i} 行 prev 链断（对上条的 hash）')
        if 'hash' in row:
            expect = row_hash(row, str(row.get('prev', '')))
            if row.get('hash') != expect:
                problems.append(f'第 {i} 行 hash 对不上（账本被改过）')
        prev = str(row.get('hash', prev))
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
    """追加一行租约账（字段闭集越型即拒；prev/hash 由本件补；只追加不改历史行）。

    配对护栏（2c）：页写开（双写或只写页）且页根已设时，先核「库↔页根同属一对」，
    错配在任何行写入之前就拒（2026-12-07T10:22Z 的根因；判据住政策件 [page.production]）。
    只写页形态（R98.5）：不发旧库——行只落页，返回行体（无旧库 prev/hash 可附）。
    """
    from page_ledger import pairing
    from page_ledger import writer as _writer
    _writer.precheck_page_write()
    pairing.guard_ledger_write()
    fields = body_fields(policy)
    extra = sorted(set(draft) - set(fields))
    missing = sorted(set(fields) - set(draft))
    if extra or missing:
        raise LeaseError(f'租约账行字段越闭集：多键 {extra}／缺键 {missing}（须 {fields}）')
    if draft.get('event') not in policy['events']['closed_set']:
        raise LeaseError(f"租约账事件越闭集 {policy['events']['closed_set']}：{draft.get('event')!r}")
    if _is_db_ledger(path):
        from page_ledger import writer as _writer
        if _writer.page_only_write_enabled():
            _page_ledger_emit_lease(draft)
            _page_ledger_close_lease_if_terminal(draft, conn=None)
            return dict(draft)
        return _append_event_db(draft, path)
    path = Path(path)
    rows, problems = load_ledger(path, policy)
    if problems:
        raise LeaseError('租约账本身坏了：' + '；'.join(problems[:3]))
    chain = chain_problems(rows, policy)
    if chain:
        raise LeaseError('租约账链验红：' + '；'.join(chain[:3]))
    body = dict(draft)
    body['prev'] = str(rows[-1]['hash']) if rows else str(policy['ledger']['genesis'])
    body['hash'] = row_hash(body, body['prev'])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + '\n')
    return body

# ==========================================================================
# 影子租约账（H3a）——独立账件、mode=shadow、只追加＋哈希链；不碰正式账／法源。
# 正式账（records/ledger/lease/lease.ndjson）的读写路径一字不改；影子期事件只落
# 自己的账件（缺省 records/ledger/lease/lease-shadow.ndjson，环境变量
# SIH_LEASE_SHADOW_PATH 可指位，显式 path 优先）；绝不写正式账、不落合成行。
# ==========================================================================
SHADOW_MODE = 'shadow'
SHADOW_PATH_ENV = 'SIH_LEASE_SHADOW_PATH'

def _shadow_fields(policy: dict) -> list[str]:
    """影子账行体字段闭集＝政策件账字段（去掉 prev/hash）＋ mode。"""
    return body_fields(policy) + ['mode']

def shadow_ledger_path(policy: dict, repo: Path, path: Path | None=None) -> Path:
    """影子账路：显式 path ＞ 环境变量 SIH_LEASE_SHADOW_PATH（非空）＞ 仓内缺省。

    缺省＝政策件登记账路（[ledger].path）同目录下的 ‹账名›-shadow.ndjson
    （现政策件＝repo/records/ledger/lease/lease-shadow.ndjson）。不碰正式账。
    """
    if path is not None and str(path).strip():
        return Path(path).expanduser()
    env = os.environ.get(SHADOW_PATH_ENV, '')
    if env.strip():
        return Path(env.strip()).expanduser()
    ledger_rel = Path(str(policy['ledger']['path']))
    return Path(repo) / ledger_rel.with_name(ledger_rel.stem + '-shadow.ndjson')

def load_shadow(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """装载影子账并即验（越型／缺键／非 shadow／事件越闭集／断链＝红单；不生成文件）。"""
    fields = set(policy['ledger']['fields']) | {'mode'}
    events = list(policy['events']['closed_set'])
    rows: list[dict] = []
    problems: list[str] = []
    p = Path(path)
    if not p.exists():
        return (rows, problems)
    for i, line in enumerate(p.read_text(encoding='utf-8').splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f'第 {i} 行不是 JSON（{exc}）')
            continue
        if not isinstance(row, dict):
            problems.append(f'第 {i} 行不是对象')
            continue
        extra = sorted(set(row) - fields)
        missing = sorted(fields - set(row))
        if extra:
            problems.append(f'第 {i} 行多键 {extra}（影子账字段闭集）')
        if missing:
            problems.append(f'第 {i} 行缺键 {missing}（影子账字段闭集）')
        if row.get('mode') != SHADOW_MODE:
            problems.append(f"第 {i} 行 mode 不是 {SHADOW_MODE!r}：{row.get('mode')!r}")
        if row.get('event') not in events:
            problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
        rows.append(row)
    if rows:
        problems.extend(chain_problems(rows, policy))
    return (rows, problems)

def _append_shadow(draft: dict, path: Path, policy: dict) -> dict:
    """追加一行影子账（字段闭集越型即拒；prev/hash 由本件补；只追加不改历史行）。"""
    body_ok = set(_shadow_fields(policy))
    body = dict(draft)
    body['mode'] = SHADOW_MODE
    extra = sorted(set(body) - body_ok)
    missing = sorted(body_ok - set(body))
    if extra or missing:
        raise LeaseError(f'影子租约账行字段越闭集：多键 {extra}／缺键 {missing}（须 {sorted(body_ok)}）')
    if body.get('event') not in policy['events']['closed_set']:
        raise LeaseError(f"影子租约账事件越闭集 {policy['events']['closed_set']}：{body.get('event')!r}")
    path = Path(path)
    rows, problems = load_shadow(path, policy)
    if problems:
        raise LeaseError('影子租约账装载红：' + '；'.join(problems[:3]))
    body['prev'] = str(rows[-1]['hash']) if rows else str(policy['ledger']['genesis'])
    body['hash'] = row_hash(body, body['prev'])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + '\n')
    return body

def shadow_derive(rows: list[dict], policy: dict, ahead) -> list[dict]:
    """影子租约现势：与正式 derive 同一口径（事件对＋单遍配对），另带 mode/last_ts。"""
    leases = derive(rows, policy, ahead)
    last_ts: dict[str, str] = {}
    for row in rows:
        lid = str(row.get('lease_id', ''))
        if lid:
            last_ts[lid] = str(row.get('ts', ''))
    for L in leases:
        L['mode'] = SHADOW_MODE
        L['last_ts'] = last_ts.get(str(L.get('lease_id', '')), '')
    return leases

def _shadow_exclusive(leases: list[dict], branch: str, policy: dict) -> str:
    """影子排他：同 branch 至多一张「未归还且未到期」的影子租约。"""
    released = set(policy['states'].get('terminal_states', []))
    ev = str(policy['sweep'].get('expired_event', 'expired'))
    expired_state = str(policy['states'].get('event_state', {}).get(ev, ev))
    released.add(expired_state)
    for L in leases:
        if str(L.get('branch')) != branch:
            continue
        if str(L.get('state')) not in released:
            return f"分支 {branch} 上已有未归还的影子租约 {L.get('lease_id')}（state={L.get('state')}）"
    return ''

def _unique_shadow_lease_id(rows: list[dict], branch: str, base_commit: str, ts: str) -> str:
    """影子租约号：沿用 _new_lease_id 形状；同秒撞号时加盐避免与既有号相重。"""
    seen = {str(r.get('lease_id', '')) for r in rows}
    lease_id = _new_lease_id(branch, base_commit, ts)
    salt = 0
    while lease_id in seen:
        salt += 1
        lease_id = 'ls-' + sha16(f'{branch}|{base_commit}|{ts}|{salt}')
    return lease_id

def shadow_seal(*, branch: str, base_commit: str, holder: str, worktree: str, run_id: str, policy: dict, repo: Path, note: str='', path: Path | None=None) -> dict:
    """影子签约：排他（同 branch 未归还/未到期即拒）＋押金（在手数达上限即拒）过才落影子行。

    只写影子账（mode=shadow），不碰正式租约账、不写页账、不改法源。
    """
    if not branch or not base_commit:
        raise LeaseError('签约缺分支或缺基线 commit——拒签（影子）')
    shadow = shadow_ledger_path(policy, repo, path)
    rows, problems = load_shadow(shadow, policy)
    if problems:
        raise LeaseError('影子租约账装载红：' + '；'.join(problems[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = shadow_derive(rows, policy, ahead_fn(repo, master_ref))
    excl = _shadow_exclusive(leases, branch, policy)
    if excl:
        raise LeaseError(f'排他（LSE-01·影子）：{excl}——拒签')
    dep = check_deposit(leases, policy)
    if dep:
        raise LeaseError(f'押金（LSE-06·影子）：{dep}——拒签')
    ts = _utc_now()
    lease_id = _unique_shadow_lease_id(rows, branch, base_commit, ts)
    draft = {'lease_id': lease_id, 'event': str(policy['wiring']['dispatch_event']), 'ts': ts, 'branch': branch, 'base_commit': base_commit, 'worktree': worktree, 'holder': holder, 'sealed_at': ts, 'run_id': run_id, 'note': note or f'影子建场即签约（基线 {base_commit[:12]}）'}
    return _append_shadow(draft, shadow, policy)

def shadow_returned(lease_id: str, *, policy: dict, repo: Path, note: str='', run_id: str='', branch: str='', path: Path | None=None) -> dict:
    """影子归还：追加 returned 行（找不到 lease_id／分支不符／已终态即抛 LeaseError）。"""
    shadow = shadow_ledger_path(policy, repo, path)
    rows, problems = load_shadow(shadow, policy)
    if problems:
        raise LeaseError('影子租约账装载红：' + '；'.join(problems[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = {str(L['lease_id']): L for L in shadow_derive(rows, policy, ahead_fn(repo, master_ref))}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f'影子租约 {lease_id} 不在场——归还无对象')
    if branch and branch != str(L['branch']):
        raise LeaseError(f"影子租约 {lease_id} 的分支是 {L['branch']}，与指定的 {branch} 不符——归还拒")
    if str(L['state']) in policy['states'].get('terminal_states', []):
        raise LeaseError(f"影子租约 {lease_id} 已是终态（{L['state']}）——不许再归还")
    ts = _utc_now()
    draft = {'lease_id': str(lease_id), 'event': str(policy['wiring']['collect_merged_event']), 'ts': ts, 'branch': branch or str(L['branch']), 'base_commit': str(L['base_commit']), 'worktree': str(L['worktree']), 'holder': str(L['holder']), 'sealed_at': str(L['sealed_at']), 'run_id': run_id or str(L['run_id']), 'note': note or '影子收工即归还'}
    return _append_shadow(draft, shadow, policy)

def shadow_expired(lease_id: str, *, policy: dict, repo: Path, note: str='', path: Path | None=None) -> dict:
    """影子到期对账：追加 expired 行留痕（终态／已到期即拒；不碰正式账）。"""
    shadow = shadow_ledger_path(policy, repo, path)
    rows, problems = load_shadow(shadow, policy)
    if problems:
        raise LeaseError('影子租约账装载红：' + '；'.join(problems[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = {str(L['lease_id']): L for L in shadow_derive(rows, policy, ahead_fn(repo, master_ref))}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f'影子租约 {lease_id} 不在场——到期对账无对象')
    ev = str(policy['sweep'].get('expired_event', 'expired'))
    if str(L['state']) in policy['states'].get('terminal_states', []):
        raise LeaseError(f"影子租约 {lease_id} 已是终态（{L['state']}）——不许再落到期")
    if str(L['state']) == ev:
        raise LeaseError(f'影子租约 {lease_id} 已是到期态（{ev}）——不重复落行')
    ts = _utc_now()
    draft = {'lease_id': str(lease_id), 'event': ev, 'ts': ts, 'branch': str(L['branch']), 'base_commit': str(L['base_commit']), 'worktree': str(L['worktree']), 'holder': str(L['holder']), 'sealed_at': str(L['sealed_at']), 'run_id': str(L['run_id']), 'note': note or '影子到期对账留痕'}
    return _append_shadow(draft, shadow, policy)

def shadow_cancelled(lease_id: str, *, policy: dict, repo: Path, reason: str='', path: Path | None=None) -> dict:
    """影子取消：追加 cancelled 行（终态／不在场即拒；不碰正式账、不拆场）。

    最小事面：清场与安全闸（会话已停／零提交／工作树干净）归调用方（taskbook
    dispatch 回滚与正规取消自己拆场）；本件只保证影子账里的生命周期可追溯。
    """
    shadow = shadow_ledger_path(policy, repo, path)
    rows, problems = load_shadow(shadow, policy)
    if problems:
        raise LeaseError('影子租约账装载红：' + '；'.join(problems[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = {str(L['lease_id']): L for L in shadow_derive(rows, policy, ahead_fn(repo, master_ref))}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f'影子租约 {lease_id} 不在场——取消无对象')
    ev = str(policy['cancel']['event'])
    if str(L['state']) in policy['states'].get('terminal_states', []):
        if str(L['state']) == ev:
            prior = [r for r in rows if str(r.get('lease_id')) == str(lease_id) and r.get('event') == ev]
            if prior:
                return prior[-1]
        raise LeaseError(f"影子租约 {lease_id} 已是终态（{L['state']}）——不许取消")
    ts = _utc_now()
    draft = {'lease_id': str(lease_id), 'event': ev, 'ts': ts, 'branch': str(L['branch']), 'base_commit': str(L['base_commit']), 'worktree': str(L['worktree']), 'holder': str(L['holder']), 'sealed_at': str(L['sealed_at']), 'run_id': str(L['run_id']), 'note': reason or '影子正规取消（零提交废弃工地）'}
    return _append_shadow(draft, shadow, policy)

def ahead_fn(repo: Path, master_ref: str='master'):
    """返回一个漂移函数：给一张租约，算主分支比它的基线前进了几个提交。"""

    def ahead(lease_row: dict) -> int:
        base = str(lease_row.get('base_commit', ''))
        if not base:
            return 0
        proc = subprocess.run(['git', '-C', str(repo), 'rev-list', '--count', f'{base}..{master_ref}'], capture_output=True, text=True)
        if proc.returncode != 0:
            return 0
        try:
            return int(proc.stdout.strip())
        except ValueError:
            return 0
    return ahead

def derive(rows: list[dict], policy: dict, ahead) -> list[dict]:
    """单遍推导现势：事件对＋单遍配对。返回每张租约的现势读数。"""
    states = policy['states']
    terminal = list(states.get('terminal_states', []))
    theta = int(policy['params']['drift_threshold_commits'])
    override_states = list(policy['params']['drift_override_states'])
    leases: dict[str, dict] = {}
    order: list[str] = []
    for row in rows:
        lid = str(row.get('lease_id', ''))
        if not lid:
            continue
        L = leases.get(lid)
        if L is None:
            L = {'lease_id': lid, 'branch': '', 'base_commit': '', 'worktree': '', 'holder': '', 'sealed_at': '', 'run_id': '', 'renewed': False, 'last_event': '', 'events': [], 'drift': 0, 'state': '', 'terminal': False}
            leases[lid] = L
            order.append(lid)
        ev = str(row.get('event', ''))
        L['events'].append(ev)
        if ev == 'sealed':
            L['branch'] = str(row.get('branch', ''))
            L['base_commit'] = str(row.get('base_commit', ''))
            L['worktree'] = str(row.get('worktree', ''))
            L['holder'] = str(row.get('holder', ''))
            L['sealed_at'] = str(row.get('sealed_at', ''))
            L['run_id'] = str(row.get('run_id', ''))
            L['renewed'] = False
        elif ev == 'renewed':
            L['base_commit'] = str(row.get('base_commit', '')) or L['base_commit']
            L['renewed'] = True
        L['last_event'] = ev
    out: list[dict] = []
    for lid in order:
        L = leases[lid]
        st = str(states['event_state'].get(L['last_event'], ''))
        drift = 0
        if st not in terminal:
            drift = int(ahead(L) or 0)
            if drift >= theta and st in override_states:
                st = str(states['drift_state'])
        L['drift'] = drift
        L['state'] = st
        L['terminal'] = st in terminal
        out.append(L)
    return out

def check_exclusive(leases: list[dict], branch: str, policy: dict | None=None) -> str:
    """LSE-01 排他：同 branch 至多一张非终态租约（终态集合现读政策件）。"""
    terminal = set((policy or {}).get('states', {}).get('terminal_states', []))
    for L in leases:
        if str(L.get('branch')) != branch:
            continue
        is_terminal = bool(L.get('terminal')) if 'terminal' in L else str(L.get('state')) in terminal if terminal else str(L.get('state')) == 'returned'
        if not is_terminal:
            return f"分支 {branch} 上已有未归还的租约 {L.get('lease_id')}（state={L.get('state')}）"
    return ''

def check_deposit(leases: list[dict], policy: dict) -> str:
    """LSE-06 押金：在手租约数不许超上限——违则点名（空＝过）。"""
    active_states = list(policy['params']['deposit_active_states'])
    limit = int(policy['params']['deposit_max_active'])
    held = [L for L in leases if str(L.get('state')) in active_states]
    if len(held) >= limit:
        return f"在手租约 {len(held)} 张已达押金上限 {limit}（{'、'.join((str(L.get('lease_id')) for L in held[:6]))}）"
    return ''

def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def _new_lease_id(branch: str, base_commit: str, ts: str) -> str:
    return 'ls-' + sha16(f'{branch}|{base_commit}|{ts}')

def _git(repo: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True)
    return (proc.returncode, (proc.stdout or '') + (proc.stderr or ''))

def precheck(*, branch: str, policy: dict, repo: Path) -> list[dict]:
    """建场前预检：排他（LSE-01）＋押金（LSE-06）——只判不写（不许落半行账）。"""
    ledger = ledger_path(policy, repo)
    rows, problems = _load_rows_default(ledger, policy)
    if problems:
        raise LeaseError('租约账装载红：' + '；'.join(problems[:3]))
    chain = _ledger_problems_default(ledger, rows, policy)
    if chain:
        raise LeaseError('租约账链验红：' + '；'.join(chain[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = derive(rows, policy, ahead_fn(repo, master_ref))
    excl = check_exclusive(leases, branch, policy)
    if excl:
        raise LeaseError(f'排他（LSE-01）：{excl}——拒签')
    dep = check_deposit(leases, policy)
    if dep:
        raise LeaseError(f'押金（LSE-06）：{dep}——拒签')
    return leases

def seal(*, branch: str, base_commit: str, holder: str, worktree: str, run_id: str, policy: dict, repo: Path, note: str='') -> dict:
    """签一张租约（建场即签约）：排他闸（LSE-01）＋押金闸（LSE-06）过才落行。"""
    if not branch or not base_commit:
        raise LeaseError('签约缺分支或缺基线 commit——拒签')
    leases = precheck(branch=branch, policy=policy, repo=repo)
    ledger = ledger_path(policy, repo)
    ts = _utc_now()
    lease_id = _new_lease_id(branch, base_commit, ts)
    draft = {'lease_id': lease_id, 'event': str(policy['wiring']['dispatch_event']), 'ts': ts, 'branch': branch, 'base_commit': base_commit, 'worktree': worktree, 'holder': holder, 'sealed_at': ts, 'run_id': run_id, 'note': note or f'建场即签约（基线 {base_commit[:12]}）'}
    return append_event(draft, ledger, policy)

def renew(lease_id: str, *, policy: dict, repo: Path, note: str='') -> dict:
    """续约：校验分支真对齐主分支（真 git 操作在调用方 worktree），落 renewed 行。"""
    ledger = ledger_path(policy, repo)
    rows, problems = _load_rows_default(ledger, policy)
    if problems:
        raise LeaseError('租约账装载红：' + '；'.join(problems[:3]))
    chain = _ledger_problems_default(ledger, rows, policy)
    if chain:
        raise LeaseError('租约账链验红：' + '；'.join(chain[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    ahead = ahead_fn(repo, master_ref)
    leases = {str(L['lease_id']): L for L in derive(rows, policy, ahead)}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f'租约 {lease_id} 不在场——无处可续')
    terminal = set(policy['states'].get('terminal_states', []))
    if str(L['state']) in terminal:
        raise LeaseError(f"租约 {lease_id} 已是终态（state={L['state']}）——不许续约")
    branch = str(L['branch'])
    code, out = _git(repo, 'rev-parse', '--verify', f'refs/heads/{branch}')
    if code != 0:
        raise LeaseError(f'租约 {lease_id} 的分支 {branch} 不在场——续约拒')
    code, tip = _git(repo, 'rev-parse', master_ref)
    if code != 0:
        raise LeaseError(f'主分支 {master_ref} 读不出来——续约拒')
    master_tip = tip.strip()
    code, _ = _git(repo, 'merge-base', '--is-ancestor', master_tip, branch)
    if code != 0:
        raise LeaseError(f'租约 {lease_id}（分支 {branch}）还没对齐 {master_ref}——真 rebase/merge 在调用方 worktree，工具只记账＋校验，续约拒')
    ts = _utc_now()
    draft = {'lease_id': str(lease_id), 'event': 'renewed', 'ts': ts, 'branch': branch, 'base_commit': master_tip, 'worktree': str(L['worktree']), 'holder': str(L['holder']), 'sealed_at': str(L['sealed_at']), 'run_id': str(L['run_id']), 'note': note or f'续约：基线对齐 {master_ref}（{master_tip[:12]}）'}
    return append_event(draft, ledger, policy)

def returned(lease_id: str, *, policy: dict, repo: Path, note: str='', run_id: str='', branch: str='', base_commit: str='', worktree: str='', holder: str='') -> dict:
    """落一行归还行（收工即归还）——只由 taskbook collect 在合并成功后调。"""
    ledger = ledger_path(policy, repo)
    rows, problems = _load_rows_default(ledger, policy)
    if problems:
        raise LeaseError('租约账装载红：' + '；'.join(problems[:3]))
    chain = _ledger_problems_default(ledger, rows, policy)
    if chain:
        raise LeaseError('租约账链验红：' + '；'.join(chain[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    ahead = ahead_fn(repo, master_ref)
    leases = {str(L['lease_id']): L for L in derive(rows, policy, ahead)}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f'租约 {lease_id} 不在场——归还无对象')
    if str(L['state']) in policy['states'].get('terminal_states', []):
        raise LeaseError(f"租约 {lease_id} 已是终态（{L['state']}）——不许再归还")
    ts = _utc_now()
    draft = {'lease_id': str(lease_id), 'event': str(policy['wiring']['collect_merged_event']), 'ts': ts, 'branch': branch or str(L['branch']), 'base_commit': base_commit or str(L['base_commit']), 'worktree': worktree or str(L['worktree']), 'holder': holder or str(L['holder']), 'sealed_at': str(L['sealed_at']), 'run_id': run_id or str(L['run_id']), 'note': note or '收工即归还（close 五绿＋合并＋清场＋账行）'}
    return append_event(draft, ledger, policy)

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
RUNS_STREAM = 'taskbook-runs'

def _runs_db_dispatched(run_id: str) -> list[dict]:
    """读该 run 的 dispatched 行——**legacy 读法专用**（read_mode=legacy；R112.1）。

    页账读面（必改①恢复）：页投影合并（archive＋live ops）——B18 考的就是这条路径。
    legacy 读法：旧库 seq 升序，返回空列表＝「读面没有可判的行」（流未声明／
    库不在盘／流无行／无该 run 的行）⇒ 调用方回退旧文件读法（迁移期兼容）。
    库面出错 ⇒ 抛 LeaseError（失败关闭，不静默降级成「已停」）。
    """
    if not run_id:
        return []
    from page_ledger import read as page_read
    if page_read.read_enabled():
        rows = _page_read_rows_or_red(RUNS_STREAM)
        if rows is None:
            raise LeaseError('页账该流缺席（taskbook-runs 取消判定）：页账读面不回退旧库（R112.1）——法源 read_mode=page_ledger 时只认页账；先切正（migrate/freeze）或改法源')
        return [row for row in rows if isinstance(row, dict) and str(row.get('event') or '') == 'dispatched' and (str(row.get('run_id') or '') == str(run_id))]
    ldb = _db_module()
    try:
        pol = ldb.load_policy()
        if RUNS_STREAM not in pol.get('streams', {}):
            return []
        db_path = Path(ldb.resolve_db_path(pol, None))
        if not db_path.is_file():
            return []
        conn = ldb.connect(None, pol)
        try:
            ldb.init_db(conn, for_write=False)
            if ldb.count_events(conn, RUNS_STREAM) == 0:
                return []
            rows: list[dict] = []
            for rec in ldb.iter_events(conn, RUNS_STREAM):
                payload = rec.get('payload')
                if not isinstance(payload, dict):
                    continue
                kind = str(rec.get('kind') or '')
                if str(payload.get('event') or kind) != 'dispatched':
                    continue
                rid = str(payload.get('run_id') or rec.get('entity_key') or '')
                if rid != str(run_id):
                    continue
                rows.append(payload)
            return rows
        finally:
            conn.close()
    except ldb.LedgerError as exc:
        raise LeaseError(f'台账库读红（流 {RUNS_STREAM}）：{exc}——取消拒') from exc
    except sqlite3.Error as exc:
        raise LeaseError(f'台账库读红（流 {RUNS_STREAM}）：{exc}——取消拒') from exc

def _runs_file_dispatched(repo: Path, policy: dict, run_id: str) -> list[dict]:
    """旧运行账文件面：该 run 的 dispatched 行（坏行＝失败关闭，与旧读法同一纪律）。"""
    rel = str(policy['wiring']['taskbook_runs_path'])
    path = _paths_for(repo).resolve_declared(rel)
    if not path.exists():
        return []
    dispatched: list[dict] = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LeaseError(f'任务书运行账坏行（{rel}）：{exc}——取消拒') from exc
        if isinstance(row, dict) and str(row.get('run_id')) == run_id and (row.get('event') == 'dispatched'):
            dispatched.append(row)
    return dispatched

def _session_pid(row: dict) -> int:
    """运行账行的会话 pid（不是整数＝账坏⇒失败关闭，不许猜 0 当「已停」）。"""
    raw = row.get('session_pid')
    try:
        return int(raw or 0)
    except (TypeError, ValueError) as exc:
        raise LeaseError(f'运行账行的 session_pid 不是整数（{raw!r}）——取消拒') from exc

def _session_stopped(repo: Path, policy: dict, run_id: str) -> bool:
    """运行账里该 run 的会话必须已停；账坏＝失败关闭。

    S3c（legacy 读法）：判据先读 SQLite 流 taskbook-runs（S3b 起新派单行只进库、
    旧文件不再接新行）；库面没有可判的行 ⇒ 回退旧文件读法；库面出错 ⇒ 抛
    LeaseError（失败关闭，不许当「已停」放行取消）。
    页账读面（R112.1＋必改①）：只读页——缺席由 _runs_db_dispatched 明报红；查无该
    run 行＝无在跑会话。legacy 读法走 S3c（库→文件回退）。ops 缺项红不许当「已停」。
    """
    if not run_id:
        return True
    from page_ledger import read as page_read
    _page = page_read.read_enabled()
    dispatched = _runs_db_dispatched(run_id)
    if not dispatched and (not _page):
        dispatched = _runs_file_dispatched(repo, policy, run_id)
    if not dispatched:
        return True
    return not _pid_alive(_session_pid(dispatched[-1]))

def _cancel_facts(repo: Path, L: dict) -> tuple[bool, bool, int, str]:
    """取消前事实：(工地干净, 分支身份一致, 基线后提交数, 诊断)。"""
    branch = str(L.get('branch', ''))
    base = str(L.get('base_commit', ''))
    wt = Path(str(L.get('worktree', ''))) if L.get('worktree') else None
    site = bool(wt and wt.is_dir())
    branch_code, _ = _git(repo, 'rev-parse', '--verify', f'refs/heads/{branch}')
    branch_exists = branch_code == 0
    if site:
        code, top = _git(wt, 'rev-parse', '--show-toplevel')
        if code != 0 or Path(top.strip()).resolve() != wt.resolve():
            return (False, False, 0, '工地不是独立 git worktree 或路径身份不符')
        code, cur = _git(wt, 'branch', '--show-current')
        if code != 0 or cur.strip() != branch:
            return (False, False, 0, '工地当前分支与租约分支不一致')
        code, status = _git(wt, 'status', '--porcelain')
        if code != 0:
            return (False, False, 0, '工作树状态读不出')
        clean = not status.strip()
    else:
        clean = True
    if not branch_exists:
        if site:
            return (clean, False, 0, '工地在盘但分支不在场')
        return (clean, True, 0, '工地与分支均不在盘')
    if not base:
        return (clean, True, 0, '租约缺基线 commit')
    code, count = _git(repo, 'rev-list', '--count', f'{base}..{branch}')
    if code != 0:
        return (clean, True, 0, '基线后提交数读不出')
    try:
        commits = int(count.strip())
    except ValueError:
        return (clean, True, 0, '基线后提交数不是整数')
    return (clean, True, commits, '')

def cancel(lease_id: str, *, policy: dict, repo: Path, reason: str='') -> dict:
    """正规取消零提交废弃工地：四道安全闸全过才清场并落 cancelled 终态。"""
    ledger = ledger_path(policy, repo)
    rows, problems = _load_rows_default(ledger, policy)
    if problems:
        raise LeaseError('租约账装载红：' + '；'.join(problems[:3]))
    chain = _ledger_problems_default(ledger, rows, policy)
    if chain:
        raise LeaseError('租约账链验红：' + '；'.join(chain[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = {str(L['lease_id']): L for L in derive(rows, policy, ahead_fn(repo, master_ref))}
    L = leases.get(str(lease_id))
    if L is None:
        raise LeaseError(f'租约 {lease_id} 不在场——取消无对象')
    terminal = set(policy['states'].get('terminal_states', []))
    if str(L['state']) in terminal:
        if str(L['state']) == str(policy['cancel']['event']):
            prior = [r for r in rows if str(r.get('lease_id')) == str(lease_id) and r.get('event') == policy['cancel']['event']]
            if prior:
                return prior[-1]
        raise LeaseError(f"租约 {lease_id} 已是终态（{L['state']}）——不许取消")
    if not _session_stopped(repo, policy, str(L.get('run_id', ''))):
        raise LeaseError(f'租约 {lease_id} 的会话仍在跑——取消拒（先停会话）')
    clean, identity, commits, diag = _cancel_facts(repo, L)
    if diag:
        raise LeaseError(f'租约 {lease_id} 取消事实不清：{diag}——取消拒')
    if not identity:
        raise LeaseError(f'租约 {lease_id} 分支身份不一致——取消拒')
    if policy['cancel']['require_clean'] and (not clean):
        raise LeaseError(f'租约 {lease_id} 的工作树脏——取消拒（先处理未提交改动）')
    if policy['cancel']['require_zero_commits'] and commits != 0:
        raise LeaseError(f'租约 {lease_id} 基线后有 {commits} 笔提交——取消拒（改走 collect 验收）')
    wt_text = str(L.get('worktree', ''))
    branch = str(L.get('branch', ''))
    if policy['cancel']['remove_worktree'] and wt_text and Path(wt_text).is_dir():
        code, out = _git(repo, 'worktree', 'remove', wt_text)
        if code != 0:
            raise LeaseError(f'租约 {lease_id} 清场红（git worktree remove）：{out[-240:]}——未落取消账')
    if policy['cancel']['delete_branch']:
        code, _ = _git(repo, 'rev-parse', '--verify', f'refs/heads/{branch}')
        if code == 0:
            code, out = _git(repo, 'branch', '-d', branch)
            if code != 0:
                raise LeaseError(f'租约 {lease_id} 删分支红：{out[-240:]}——未落取消账')
    ts = _utc_now()
    draft = {'lease_id': str(lease_id), 'event': str(policy['cancel']['event']), 'ts': ts, 'branch': branch, 'base_commit': str(L.get('base_commit', '')), 'worktree': wt_text, 'holder': str(L.get('holder', '')), 'sealed_at': str(L.get('sealed_at', '')), 'run_id': str(L.get('run_id', '')), 'note': reason or f'正规取消：零提交／干净／已停（基线后 {commits} 笔）'}
    return append_event(draft, ledger, policy)

def _site_on_disk(lease_row: dict) -> bool:
    path = str(lease_row.get('worktree', ''))
    return bool(path) and Path(path).is_dir()

def _branch_merged(repo: Path, branch: str, master_ref: str) -> bool:
    """分支已合入主分支＝真合（或分支已不在盘＝没什么可合的）。"""
    if not branch:
        return False
    code, _ = _git(repo, 'rev-parse', '--verify', f'refs/heads/{branch}')
    if code != 0:
        return True
    code, _ = _git(repo, 'merge-base', '--is-ancestor', branch, master_ref)
    return code == 0

def classify(site_on_disk: bool, merged: bool, policy: dict) -> str:
    """扫场三态判定（判据住政策件的处置闭集；序＝工地不在盘 → 盘在未合 → 已合未拆）。"""
    disps = list(policy['sweep']['dispositions'])
    auto, human, clean = (disps[0], disps[1], disps[2])
    if not site_on_disk:
        return auto
    if not merged:
        return human
    return clean

def sweep(*, policy: dict, repo: Path, fix: bool=False) -> dict:
    """扫场巡检：出三态报告；--fix 时 auto_clean／clean 类走既有 git 通道，人判类永不动。"""
    ledger = ledger_path(policy, repo)
    rows, problems = _load_rows_default(ledger, policy)
    if problems:
        raise LeaseError('租约账装载红：' + '；'.join(problems[:3]))
    chain = _ledger_problems_default(ledger, rows, policy)
    if chain:
        raise LeaseError('租约账链验红：' + '；'.join(chain[:3]))
    master_ref = str(policy['params'].get('master_ref', 'master'))
    ahead = ahead_fn(repo, master_ref)
    leases = derive(rows, policy, ahead)
    targets = list(policy['sweep']['target_states'])
    disps = list(policy['sweep']['dispositions'])
    auto, human, clean = (disps[0], disps[1], disps[2])
    report: list[dict] = []
    actions: list[dict] = []
    for L in leases:
        if str(L['state']) in policy['states'].get('terminal_states', []):
            continue
        site = _site_on_disk(L)
        merged = _branch_merged(repo, str(L['branch']), master_ref)
        disp = classify(site, merged, policy)
        item = {'lease_id': L['lease_id'], 'branch': L['branch'], 'state': L['state'], 'drift': L['drift'], 'worktree': L['worktree'], 'site_on_disk': site, 'merged': merged, 'disposition': disp, 'actionable': str(L['state']) in targets and disp in (auto, clean), 'actions': []}
        report.append(item)
    if not fix:
        return {'leases': report, 'actions': [], 'fix': False, 'note': '只报不执：报告模式一件东西都不动、不写账'}
    for item in report:
        lid = item['lease_id']
        if not item['actionable']:
            if item['disposition'] == human:
                item['actions'] = []
            continue
        did: list[str] = []
        if item['disposition'] == auto:
            code, out = _git(repo, 'worktree', 'prune')
            if code == 0:
                did.append('git-worktree-prune')
            else:
                item['actions'] = []
                item['error'] = f'git worktree prune 红：{out[-200:]}'
        elif item['disposition'] == clean:
            wt = str(item['worktree'])
            branch = str(item['branch'])
            code, out = _git(repo, 'worktree', 'remove', wt)
            if code != 0:
                item['error'] = f'git worktree remove 红：{out[-200:]}'
            else:
                did.append('git-worktree-remove')
                code, out = _git(repo, 'branch', '-d', branch)
                if code != 0:
                    item['error'] = f'git branch -d 红：{out[-200:]}'
                else:
                    did.append('git-branch-delete')
        item['actions'] = did
        if not did:
            continue
        ev = str(policy['sweep']['expired_event'])
        L = next((x for x in leases if x['lease_id'] == lid), None)
        if L is None or L['state'] == ev:
            continue
        ts = _utc_now()
        draft = {'lease_id': lid, 'event': ev, 'ts': ts, 'branch': str(L['branch']), 'base_commit': str(L['base_commit']), 'worktree': str(L['worktree']), 'holder': str(L['holder']), 'sealed_at': str(L['sealed_at']), 'run_id': str(L['run_id']), 'note': f"扫场处置 {item['disposition']}：{'、'.join(did)}"}
        append_event(draft, ledger, policy)
        actions.append({'lease_id': lid, 'disposition': item['disposition'], 'actions': did, 'event': ev})
    return {'leases': report, 'actions': actions, 'fix': True, 'note': '只走既有 git 通道；人判类零动作'}

def _arg_value(argv: list[str], name: str) -> str:
    """取一个具名参数的值（缺参数即红，不吃下一个位置参数当值）。"""
    key = name if name.startswith('-') else '--' + name
    if key not in argv:
        return ''
    i = argv.index(key)
    if i + 1 >= len(argv):
        raise LeaseError(f'{key} 缺值')
    return argv[i + 1]

def _ledger_arg(policy: dict, argv: list[str]) -> tuple[Path, Path]:
    """解析账路与仓根两个参数：`--ledger <账路>`（可指定账路）／`--repo <仓根>`。

    缺省：账路＝本仓默认租约账（政策件登记串经路径源解析）；仓根＝本仓。
    """
    ledger_arg = _arg_value(argv, '--ledger')
    repo_arg = _arg_value(argv, '--repo')
    repo = Path(repo_arg).resolve() if repo_arg else ROOT
    if ledger_arg:
        return (Path(ledger_arg).expanduser(), repo)
    return (ledger_path(policy, repo), repo)

def cmd_read(policy: dict, argv: list[str]) -> int:
    """读面：装载指定账路的租约账（装载即验；链验红单随回执带出）。

    `--ledger <账路>`：可指定账路（缺省＝本仓默认租约账）。
    """
    ledger, repo = _ledger_arg(policy, argv)
    rows, problems = load_ledger(ledger, policy)
    chain = ledger_problems(ledger, rows, policy)
    allp = list(problems) + list(chain)
    detail = {'ledger': str(ledger), 'rows': len(rows), 'events': [dict(r) for r in rows], 'problems': allp}
    if allp:
        return emit('reject', detail, 1)
    return emit('ok', detail, 0)

def cmd_append(policy: dict, argv: list[str]) -> int:
    """写面：追一行租约账（只追加；字段闭集越型即拒；prev/hash 由本件补）。"""
    ledger, repo = _ledger_arg(policy, argv)
    row_raw = _arg_value(argv, '--row')
    if not row_raw:
        return emit('usage', '用法：lease append --ledger <账路> --row <整行 json>', 2)
    try:
        draft = json.loads(row_raw)
    except json.JSONDecodeError as exc:
        return emit('reject', {'reason': f'--row 不是合法 JSON：{exc}'}, 2)
    if not isinstance(draft, dict):
        return emit('reject', {'reason': '--row 必须是 JSON 对象'}, 2)
    try:
        row = append_event(draft, ledger, policy)
    except LeaseError as exc:
        return emit('reject', {'reason': str(exc), 'ledger': str(ledger)}, 1)
    return emit('ok', {'ledger': str(ledger), 'lease_id': row.get('lease_id'), 'event': row.get('event')}, 0)

def cmd_derive(policy: dict, argv: list[str]) -> int:
    """读面：按账路推导租约现势（状态＋漂移；纯函数，不写账）。"""
    ledger, repo = _ledger_arg(policy, argv)
    rows, problems = load_ledger(ledger, policy)
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = derive(rows, policy, ahead_fn(repo, master_ref))
    detail = {'ledger': str(ledger), 'leases': [{'lease_id': L['lease_id'], 'state': L['state'], 'drift': L['drift'], 'branch': L.get('branch', '')} for L in leases], 'problems': list(problems)}
    if problems:
        return emit('reject', detail, 1)
    return emit('ok', detail, 0)

def cmd_policy(policy: dict) -> int:
    """读面：现读政策件（状态闭集／事件闭集／账字段闭集）——调用方据此知道能写什么。"""
    return emit('ok', {'states': policy['states'], 'events': policy['events'], 'ledger': policy['ledger']}, 0)

def cmd_status(policy: dict, repo: Path) -> int:
    ledger = ledger_path(policy, repo)
    rows, problems = _load_rows_default(ledger, policy)
    chain = _ledger_problems_default(ledger, rows, policy)
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = derive(rows, policy, ahead_fn(repo, master_ref))
    print(f'  租约 {len(leases)} 张｜账 {len(rows)} 行｜账路 {ledger}')
    if _is_db_ledger(ledger):
        print(f'  台账流 {DB_STREAM}｜库 {_db_path_label()}｜旧账 {ledger}（只读史）')
    print(f"  {'租约':<16} {'态':<9} {'漂移':>4}  {'分支':<24} 持有者")
    for L in leases:
        print(f"  {L['lease_id']:<16} {L['state']:<9} {L['drift']:>4}  {L['branch']:<24} {L['holder']}")
    red = problems + chain
    for p in red:
        print(f'  [RED] {p}')
    if red:
        return emit('reject', {'leases': leases, 'rows': len(rows), 'problems': red}, 1)
    return emit('ok', {'leases': leases, 'rows': len(rows)}, 0)

def _repo_arg(argv: list[str]) -> Path:
    """仓根参数：`--repo <仓根>`（缺省＝本仓）——命令面统一从这里取仓根。"""
    repo_arg = _arg_value(argv, '--repo')
    return Path(repo_arg).resolve() if repo_arg else ROOT

def cmd_renew(policy: dict, repo: Path, argv: list[str]) -> int:
    lease_id = _arg_value(argv, '--lease-id')
    if not lease_id:
        if len(argv) != 1 or not argv[0].strip() or argv[0].startswith('--'):
            return emit('usage', 'lease renew <lease_id> [--repo <仓根>]', 2)
        lease_id = argv[0]
    try:
        row = renew(lease_id, policy=policy, repo=repo)
    except LeaseError as exc:
        print(f'  [RED] {exc}')
        return emit('reject', str(exc), 1)
    print(f"  已续约 {row['lease_id']}：基线对齐 {row['base_commit'][:12]}")
    return emit('ok', row, 0)

def cmd_sweep(policy: dict, repo: Path, argv: list[str]) -> int:
    fix = False
    for a in argv:
        if a == '--fix':
            fix = True
        else:
            return emit('usage', 'lease sweep [--fix]', 2)
    try:
        res = sweep(policy=policy, repo=repo, fix=fix)
    except LeaseError as exc:
        print(f'  [RED] {exc}')
        return emit('reject', str(exc), 1)
    print(f"  扫场：{len(res['leases'])} 张在手租约（{('--fix：走既有 git 通道' if fix else '只报不执')}）")
    for L in res['leases']:
        mark = '!' if L['actionable'] else ' '
        print(f"  {mark} {L['lease_id']:<16} {L['state']:<9} 漂移{L['drift']:>4}  处置={L['disposition']:<12} 工地={('在' if L['site_on_disk'] else '不在')}  合={('是' if L['merged'] else '否')}")
        if L.get('error'):
            print(f"      [RED] {L['error']}")
    if res['actions']:
        for a in res['actions']:
            print(f"  [ACT] {a['lease_id']}：{'、'.join(a['actions'])}（落 {a['event']} 行）")
    else:
        print(f"  {res['note']}")
    return emit('ok', res, 0)

def cmd_cancel(policy: dict, repo: Path, argv: list[str]) -> int:
    lease_id = _arg_value(argv, '--lease-id')
    reason = _arg_value(argv, '--reason')
    if not lease_id:
        positional = [a for a in argv if not a.startswith('--')]
        if len(positional) != 1 or not positional[0].strip():
            return emit('usage', 'lease cancel <lease_id> [--reason 理由] [--repo <仓根>]', 2)
        lease_id = positional[0]
    try:
        row = cancel(lease_id, policy=policy, repo=repo, reason=reason)
    except LeaseError as exc:
        print(f'  [RED] {exc}')
        return emit('reject', str(exc), 1)
    print(f"  已正规取消 {row['lease_id']}：{row['note']}")
    return emit('ok', row, 0)

def _shadow_cli_target(policy: dict, argv: list[str]) -> tuple[Path, Path]:
    """影子子命令的两个路径参数：`--ledger <影子账路>`（显式优先）／`--repo <仓根>`。"""
    ledger_arg = _arg_value(argv, '--ledger')
    repo = _repo_arg(argv)
    path = Path(ledger_arg).expanduser() if ledger_arg else None
    return (shadow_ledger_path(policy, repo, path), repo)

def _positional_args(argv: list[str], valued: tuple[str, ...]=()) -> list[str]:
    """取位置参数（跳过具名旗与其值；只认空白分隔、不吃下一个参数当值）。"""
    out: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in valued:
            i += 2
            continue
        if a.startswith('--'):
            i += 1
            continue
        out.append(a)
        i += 1
    return out

def cmd_shadow_status(policy: dict, argv: list[str]) -> int:
    """影子读面：装载影子账（装载即验：字段/事件闭集＋哈希链）并推导现势。"""
    shadow, repo = _shadow_cli_target(policy, argv)
    rows, problems = load_shadow(shadow, policy)
    master_ref = str(policy['params'].get('master_ref', 'master'))
    leases = shadow_derive(rows, policy, ahead_fn(repo, master_ref))
    print(f"  影子租约 {len(leases)} 张｜影子账 {len(rows)} 行｜账路 {shadow}")
    for L in leases:
        print(f"  {L['lease_id']:<16} {L['state']:<9} 漂移{L['drift']:>4}  {L['branch']:<24} {L['holder']}")
    for p in problems:
        print(f'  [RED] {p}')
    detail = {'mode': SHADOW_MODE, 'ledger': str(shadow), 'rows': len(rows), 'leases': leases, 'problems': list(problems)}
    if problems:
        return emit('reject', detail, 1)
    return emit('ok', detail, 0)

def cmd_shadow_seal(policy: dict, argv: list[str]) -> int:
    """影子写面：签一张影子租约（排他＋押金过才落影子行）。"""
    shadow, repo = _shadow_cli_target(policy, argv)
    branch = _arg_value(argv, '--branch')
    base_commit = _arg_value(argv, '--base-commit')
    holder = _arg_value(argv, '--holder')
    worktree = _arg_value(argv, '--worktree')
    run_id = _arg_value(argv, '--run-id')
    note = _arg_value(argv, '--note')
    if not branch or not base_commit:
        return emit('usage', 'lease shadow-seal --branch <分支> --base-commit <基线> [--holder <持有者>] [--worktree <工地>] [--run-id <run>] [--note <注>] [--repo <仓根>] [--ledger <影子账路>]', 2)
    try:
        row = shadow_seal(branch=branch, base_commit=base_commit, holder=holder, worktree=worktree, run_id=run_id, policy=policy, repo=repo, note=note, path=shadow)
    except LeaseError as exc:
        print(f'  [RED] {exc}')
        return emit('reject', {'reason': str(exc), 'ledger': str(shadow), 'mode': SHADOW_MODE}, 1)
    print(f"  影子已签 {row['lease_id']}（{row['branch']}）→ {shadow}")
    return emit('ok', row, 0)

def cmd_shadow_returned(policy: dict, argv: list[str]) -> int:
    """影子写面：落一行影子归还（returned）。"""
    shadow, repo = _shadow_cli_target(policy, argv)
    lease_id = _arg_value(argv, '--lease-id')
    if not lease_id:
        positional = _positional_args(argv, ('--branch', '--run-id', '--note', '--repo', '--ledger'))
        if len(positional) != 1 or not positional[0].strip():
            return emit('usage', 'lease shadow-returned <lease_id> [--branch <分支>] [--run-id <run>] [--note <注>] [--repo <仓根>] [--ledger <影子账路>]', 2)
        lease_id = positional[0]
    try:
        row = shadow_returned(lease_id, policy=policy, repo=repo, note=_arg_value(argv, '--note'), run_id=_arg_value(argv, '--run-id'), branch=_arg_value(argv, '--branch'), path=shadow)
    except LeaseError as exc:
        print(f'  [RED] {exc}')
        return emit('reject', {'reason': str(exc), 'ledger': str(shadow), 'mode': SHADOW_MODE}, 1)
    print(f"  影子已归还 {row['lease_id']}（{row['branch']}）→ {shadow}")
    return emit('ok', row, 0)

def cmd_shadow_expired(policy: dict, argv: list[str]) -> int:
    """影子写面：到期对账留痕（expired）。"""
    shadow, repo = _shadow_cli_target(policy, argv)
    lease_id = _arg_value(argv, '--lease-id')
    if not lease_id:
        positional = _positional_args(argv, ('--note', '--repo', '--ledger'))
        if len(positional) != 1 or not positional[0].strip():
            return emit('usage', 'lease shadow-expired <lease_id> [--note <注>] [--repo <仓根>] [--ledger <影子账路>]', 2)
        lease_id = positional[0]
    try:
        row = shadow_expired(lease_id, policy=policy, repo=repo, note=_arg_value(argv, '--note'), path=shadow)
    except LeaseError as exc:
        print(f'  [RED] {exc}')
        return emit('reject', {'reason': str(exc), 'ledger': str(shadow), 'mode': SHADOW_MODE}, 1)
    print(f"  影子已到期对账 {row['lease_id']}（{row['branch']}）→ {shadow}")
    return emit('ok', row, 0)

def selftest() -> int:
    """负例自证（闸可杀）：坏料必被抓住——不自己证明自己。"""
    out: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str='') -> None:
        out.append((name, bool(ok), str(detail)))
    policy = load_policy(POLICY)
    states = policy['states']
    leases = [{'lease_id': 'ls-a', 'branch': 'law/x', 'state': 'returned'}, {'lease_id': 'ls-b', 'branch': 'law/x', 'state': 'stale'}]
    rec('闸可杀·同分支已有未归还租约即点名（LSE-01）', 'ls-b' in check_exclusive(leases, 'law/x', policy), check_exclusive(leases, 'law/x', policy))
    rec('对照·同分支只有已归还租约即放行（LSE-01 不误伤）', check_exclusive([{'lease_id': 'ls-a', 'branch': 'law/x', 'state': 'returned'}], 'law/x', policy) == '', '已归还的租约不占分支')
    limit = int(policy['params']['deposit_max_active'])
    held = [{'lease_id': f'ls-{i}', 'branch': f'law/{i}', 'state': 'active'} for i in range(limit)]
    rec('闸可杀·在手租约达上限即点名（LSE-06）', str(limit) in check_deposit(held, policy), check_deposit(held, policy))
    rec('对照·在手租约未达上限即放行（LSE-06 不误伤）', check_deposit(held[:max(0, limit - 1)], policy) == '', '未超限不点收')
    rows = [{'lease_id': 'ls-c', 'event': 'sealed', 'base_commit': 'b0', 'branch': 'law/c', 'worktree': '', 'holder': 'g', 'sealed_at': 't', 'run_id': 'r', 'note': '', 'ts': 't'}]
    drift_state = str(states['drift_state'])
    st = derive(rows, policy, lambda L: int(policy['params']['drift_threshold_commits']))
    rec('闸可杀·漂移达阈值即判滞涨（LSE-03）', st and st[0]['state'] == drift_state, str(st))
    st = derive(rows, policy, lambda L: 0)
    rec('对照·未漂移不判滞涨（LSE-03 不误伤）', st and st[0]['state'] != drift_state, str(st))
    body = dict(rows[0])
    body['prev'] = str(policy['ledger']['genesis'])
    body['hash'] = row_hash(body, body['prev'])
    rec('对照·新账链验即过', not chain_problems([body], policy), str(chain_problems([body], policy)))
    tampered = dict(body)
    tampered['base_commit'] = '0' * 40
    rec('闸可杀·篡改中间行即链验红（账本防改）', any(('hash' in p for p in chain_problems([tampered], policy))), str(chain_problems([tampered], policy)))
    try:
        load_policy(Path('/nonexistent/lease-policy.toml'))
        rec('闸可杀·政策件缺件即拒载', False, '缺件竟装载过了')
    except LeaseError as exc:
        rec('闸可杀·政策件缺件即拒载', '缺件' in str(exc), str(exc))
    red = [n for n, ok, _ in out if not ok]
    for name, ok, detail in out:
        print(f"  [{('PASS' if ok else 'FAIL')}] {name}" + (f'   ← {detail}' if not ok else ''))
    if red:
        return emit('reject', {'negative_fixtures': [{'name': n, 'ok': ok, 'detail': d} for n, ok, d in out], 'red': red}, 1)
    return emit('ok', {'negative_fixtures': [{'name': n, 'ok': ok} for n, ok, _ in out]}, 0)

def main(argv: list[str]) -> int:
    args = list(argv)
    try:
        policy = load_policy(POLICY)
    except LeaseError as exc:
        print(f'  [RED] {exc}')
        return emit('reject', str(exc), 2)
    if not args:
        print(__doc__.splitlines()[0])
        print('用法：python3 lease.py <status|renew|cancel|sweep|--selftest> [参数…]')
        return emit('usage', '无参即用法', 2)
    if args[0] == '--selftest':
        return selftest()
    if args[0] == 'status':
        if len(args) > 1:
            return emit('usage', 'lease status', 2)
        return cmd_status(policy, ROOT)
    if args[0] == 'renew':
        return cmd_renew(policy, _repo_arg(args[1:]), args[1:])
    if args[0] == 'cancel':
        return cmd_cancel(policy, _repo_arg(args[1:]), args[1:])
    if args[0] == 'sweep':
        return cmd_sweep(policy, _repo_arg(args[1:]), args[1:])
    if args[0] == 'read':
        return cmd_read(policy, args[1:])
    if args[0] == 'append':
        return cmd_append(policy, args[1:])
    if args[0] == 'derive':
        return cmd_derive(policy, args[1:])
    if args[0] == 'policy':
        return cmd_policy(policy)
    if args[0] == 'shadow-status':
        return cmd_shadow_status(policy, args[1:])
    if args[0] == 'shadow-seal':
        return cmd_shadow_seal(policy, args[1:])
    if args[0] == 'shadow-returned':
        return cmd_shadow_returned(policy, args[1:])
    if args[0] == 'shadow-expired':
        return cmd_shadow_expired(policy, args[1:])
    return emit('usage', f'不认得子命令 {args[0]!r}', 2)
if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
