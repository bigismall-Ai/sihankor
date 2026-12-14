"""小队调度器（engine）——保姆级事件溯源。

一次「跑」＝从账本现算状态，往前推一步。账本是唯一事实源：
进程崩了、人签批到一半、第二天接着跑，都靠重放账本恢复。

fix_bug 计划（git 版）：
  investigate（写手提补丁）
  → apply（打进会话克隆的当前分支，沙箱内可回滚，自动）
  → verify（独立验收员跑测试）
  → commit（写历史，必须人签；审批绑树哈希）
"""
from __future__ import annotations
import desk_wake as _wake
import hashlib
import itertools
import json
import fcntl
import os
import re
import shutil
import subprocess
import time
import tomllib
from pathlib import Path
from . import context as ctxmod
from . import coldface
from . import convergence as convmod
from . import directive as directivemod
from . import mirror as mirrormod
from . import devices
from . import exec_audit as execaudit
from . import approval_auth as approvalauth
from . import gates as gatesmod
from . import liveness
from .artifacts import Artifacts
from .canon import canonical_json, sha16
from .devices import locator_entries, plate_table, plate_table_sha16
from .devices import read_file as device_read_file
from .devices import reap_background_jobs
from .devices import run_tests as device_run_tests
from .devices import shell as device_shell
from .tools import ApprovalRequired, Tools, PEN_RESTRICT_MARK, Reject, restricted_tools
from .ledger import Ledger
from .policy import CONVERGE_RATIO_KEY, PolicyError, STALL_ROUNDS_KEY, canonical_capability, load_agents, load_capability_set, load_plan, load_tasks, parse_ratio
from . import workorder as womod
from .workorder import WorkorderError
from .providers import ProviderError, make_provider, normalize_reasoning_effort, host_broker, host_key_map, resolve_api_key, render_request, renderer_version as provider_renderer_version, transport_error_excerpt, transport_error_kind, WIRE_OPENAI, WIRE_KINDS
from .keybroker import BrokerError, KeyBroker
RUNTIME = _wake.path('engine_runtime')
DEFAULT_AGENTS = _wake.path_join('runtime_config', 'agents.toml')
DEFAULT_CAPABILITIES = _wake.path_join('runtime_config', 'capabilities.toml')
DEFAULT_PLAN = _wake.path_join('runtime_config', 'plan.toml')
DEFAULT_CTX_PROFILES = _wake.path_join('runtime_config', 'ctx-profiles.toml')
DEFAULT_TASKS = _wake.path_join('runtime_config', 'tasks.toml')
DEFAULT_PROVIDERS = _wake.path_join('runtime_config', 'providers.toml')
DEFAULT_SIGNERS = _wake.path_join('runtime_config', 'signers.toml')
DEFAULT_CONTROL_ROSTER = _wake.path_join('runtime_config', 'control-sessions.txt')
DEFAULT_PLATES_LOCK = _wake.path_join('runtime_config', 'plates.lock.json')
DEFAULT_DEMO = RUNTIME / '.playground' / 'repo'
EVIDENCE_RETRIES = 3
EVIDENCE_GATE_RULES = frozenset({'CTX-18', 'CTX-19'})
DEFAULT_APPLY_RETRY_MAX = 1
APPLY_BOUNCE_RULE = 'AGT-03'
APPLY_REJECT_NOTICE_MARK = '【打回·补丁没能落盘】'
REPEAT_NOTICE_MAX_TOKENS = 120
INCREMENT_KEEP_RATIO = 0.6
MAX_CALLS_PER_TURN = 5
_wo_events_cache: dict[str, dict[str, str]] = {}

def wo_event_kinds() -> dict[str, str]:
    """工单事件名（角色→名，从 workorder-policy.toml 现读；按路径小缓存）。"""
    key = str(womod.policy_path())
    if key not in _wo_events_cache:
        try:
            _wo_events_cache[key] = womod.event_kinds(womod.load_policy())
        except WorkorderError:
            _wo_events_cache[key] = {}
    return _wo_events_cache[key]

def wo_targets_open_classes(tasks: dict) -> list[str]:
    """工单 targets 开集类别（施工类批，law/construction-class，2026-11-15）。

    判据住数据件：tasks 表（agents/tasks.toml）里声明 ``wo_targets_open = true``
    的类别——现册即 task.construction。开集＝该类工单 output_schema.targets 允许
    为空（目标不预钉）；本函数只从类别表现算清单，不写类别名面量。
    """
    return sorted((str(name) for name, defn in (tasks or {}).items() if isinstance(defn, dict) and defn.get('wo_targets_open')))

def max_calls_per_turn() -> int:
    """本轮生效的一轮多调用上限：默认 `MAX_CALLS_PER_TURN`（5）。

    批 79：只为实验留一个开关——`SIH_MAX_TOOLCALLS=1` 即退回「一轮一个」。
    不设／设坏／设小于 1 一律回默认 5（读环境，不缓存；单跑单进程无所谓）。
    """
    raw = os.environ.get('SIH_MAX_TOOLCALLS', '').strip()
    if not raw:
        return MAX_CALLS_PER_TURN
    try:
        value = int(raw)
    except ValueError:
        return MAX_CALLS_PER_TURN
    return value if value >= 1 else MAX_CALLS_PER_TURN
PREFLIGHT_PLAN_ID = 'fix_bug_pre'
PREFLIGHT_PLAN = {'description': '预检（零模型）→ 写手按定位卡调查 → 落盘 → 独立验收 → 人签提交', 'profile': 'long_horizon_bugfix', 'test_selector': '', 'constraints': [{'id': 'step-budget', 'text': '本步共 24 轮；第 6 轮前必须交出第一版补丁（propose_patch），先交再改。'}, {'id': 'no-reread', 'text': '同一个文件的同一段不要读第二遍：工具会回【已读过】或【增量】，看到就别再读；换一段，或直接动手改。'}, {'id': 'note-then-act', 'text': '每次读完文件，先用一句话写下结论（哪个函数、哪一行、为什么错），再决定下一步；不要重复叙述已知内容。'}, {'id': 'scope', 'text': '只改与被测行为直接相关的函数；不重构、不改格式、不动测试文件。'}, {'id': 'hand-in', 'text': '本步不能跑测试；补丁提交即 final，由验收员跑测试。'}, {'id': 'brevity', 'text': '输出从简：先给一句结论，再调工具；不要长篇推理，重复已知信息。'}], 'steps': [{'id': 'preflight', 'agent': 'preflight', 'tool': 'preflight', 'needs': []}, {'id': 'investigate', 'agent': 'writer', 'needs': ['preflight']}, {'id': 'apply', 'agent': 'applier', 'tool': 'apply_patch', 'needs': ['investigate'], 'uses_proposal': True}, {'id': 'verify', 'agent': 'verifier', 'needs': ['apply'], 'gate': 'tests_pass'}, {'id': 'commit', 'agent': 'applier', 'tool': 'git_commit', 'needs': ['verify'], 'args': {'message': 'fix: {task}（会话 {session}）'}}]}
RECREATE_PLAN_ID = 'recreate_loop'
RECREATE_PLAN = {'description': '交付型：构建工产出并 present／task_done →（可选）独立验收', 'profile': 'long_horizon_bugfix', 'test_selector': '', 'artifact_deadline_turn': None, 'accept_retry_max': None, 'no_proposal_nudge_ratio': None, 'delivery_nudge_ratio': None, 'constraints': [], 'steps': [{'id': 'build', 'agent': 'builder', 'needs': []}, {'id': 'verify', 'agent': 'verifier', 'needs': ['build'], 'gate': 'tests_pass', 'optional': True}]}
DEFAULT_ARTIFACT_DEADLINE_TURN = 5
ARTIFACT_TOOLS = ('write_file', 'edit_file', 'present')
DEFAULT_WRAPUP_NUDGE_TURN = 1
ACCEPT_CMD_TIMEOUT_S = 300
ACCEPT_CMD_TIMEOUT_SELFHOST_S = 900
WRAPUP_NUDGE_MARK = 'wrapup_nudge'
RETRY_KICK_MARK = 'retry_kick'
ACCEPT_RETRY_OUTPUT_MAX = 2000
RETRY_NOTICE_SUMMARY_TAIL = 160
RETRY_NOTICE_SUMMARY_CAP = 120

def load_retry_evidence(path: str | Path | None) -> dict:
    """读打回证据材料件（批⑳丙）——读不出／不合口径即返回**空表**（如实，不糊）。

    材料形（bench 层产的）：`{"nodes": [{"node", "status", "summary",
    "evidence_ref"}], "cumulative": true, "attempt": N}`——节点摘录**完整**
    （bench 层不预截；长度交给法册）。空表＝本单没有打回证据（首局零变化）。
    """
    text = str(path or '').strip()
    if not text:
        return {}
    try:
        raw = Path(text).read_text(encoding='utf-8')
    except (OSError, UnicodeError, TypeError):
        return {}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    nodes: list[dict] = []
    for item in data.get('nodes') or []:
        if not isinstance(item, dict):
            continue
        node = item.get('node')
        summary = item.get('summary')
        if not (node or summary):
            continue
        row = {'node': node, 'status': item.get('status'), 'summary': str(summary)}
        ref = str(item.get('evidence_ref') or '').strip()
        if ref:
            row['evidence_ref'] = ref
        nodes.append(row)
    if not nodes:
        return {}
    try:
        attempt = int(data.get('attempt') or 0)
    except (TypeError, ValueError):
        attempt = 0
    return {'nodes': nodes, 'cumulative': bool(data.get('cumulative', True)), 'attempt': attempt}

def retry_evidence_text(material: dict) -> str:
    """打回证据正文（批⑳丙·ctx 面的**段内容**）——完整摘录、**不预截**。

    长度交给法册：verify-result 的生效上限＝min(单元 12000, 份额 .12×本轮装配预算)
    （批⑳甲口径）——超单元照 CTX-16 转指针卡（原文落物件库、卡带 ref／preview、
    kind 不换装），本件不预判。
    """
    rows = list((material or {}).get('nodes') or [])
    if not rows:
        return ''
    attempt = int((material or {}).get('attempt') or 0)
    cum = '是' if (material or {}).get('cumulative') else '否'
    lines = [f'【上一轮验收打回证据】第 {attempt} 次打回（累积迭代：{cum}）']
    for row in rows:
        role = str(row.get('role') or '')
        mark = '（回归面：原先过的、这轮红了）' if role == 'pass_to_pass' else ''
        lines.append(f"· {row.get('node')} → {row.get('status')}{mark}")
        summary = str(row.get('summary') or '')
        if summary:
            lines.append(summary)
        ref = str(row.get('evidence_ref') or '')
        if ref:
            lines.append(f'（证据引用：{ref}）')
    return '\n'.join(lines)

def legacy_retry_notice(material: dict) -> str:
    """旧文本通知（批⑳丙·**非 ctx 面的回退**）——逐字节照旧 2026-11-17 bench 口径。

    节点摘要先取尾 160 再行内截 120（两截都是旧口径）；无红节点＝空串（不投空
    通知）。下游仍兼容：非 ctx 面的消费者拿到的还是那串老字节。
    """
    rows = [row for row in (material or {}).get('nodes') or [] if row.get('status') != 'passed']
    if not rows:
        return ''
    reds = [(row.get('node'), str(row.get('summary'))[-RETRY_NOTICE_SUMMARY_TAIL:][:RETRY_NOTICE_SUMMARY_CAP]) for row in rows]
    return '【上一轮验收失败（打回迭代）】以下节点仍红，请在上版补丁基础上继续修复（本仓改动已累积，勿重做已修部分）：\n' + '\n'.join((f'· {n}: {sm}' for n, sm in reds))
FIXTURE_ENV = 'SIH_FIXTURE'
_TRUE_WORDS = {'1', 'true', 'yes', 'on'}
INVESTIGATE_STEP = 'investigate'
CONVERGE_NUDGE_MARK = 'converge_nudge'
STALL_NUDGE_MARK = 'stall_nudge'
ROUND_TIME_NOTICE_MARK = 'round_time_notice'
LIV_STALL_RULE = 'LIV-01'
LIV_CANCEL_RULE = 'LIV-03'
NONCONV_RULE = 'LIV-02'
NONCONV_NUDGE_MARK = 'nonconv_nudge'
NONCONV_HASH_MARK = 'nonconv_hash'
GREEN_STALL_RULE = 'LIV-04'
GREEN_STALL_NUDGE_MARK = 'green_stall_nudge'
GREEN_STALL_ANCHOR_MARK = 'green_stall_anchor'
STARVE_NUDGE_MARK = 'write_starve_nudge'
STARVE_INVESTIGATE_WINDOW_MULT = 3
STARVE_INVESTIGATE_MARK = STARVE_NUDGE_MARK + ':investigate'
CONV_PROBATION_MARK = 'conv_probation'
CONV_ANCHOR_MARK = 'conv_anchor'
CONV_STATE_MARK = 'conv_state'

def suggest_write_target(read_counts: dict, written: set) -> tuple[str, int] | None:
    """建议落笔目标（停滞提醒 P1，2026-11-18）——**纯函数**：读面（路径→读取
    次数）＋写面（已落笔路径集）→「读而未写的最热文件」或 None。

    任务无关的账本事实现算：只回答「哪个文件读得最多却从未落笔」，不回答怎么改
    （怎么解是模型的事，验收是判卷的事）——零任务知识，防过拟合的结构保证。
    次数相同取路径名字典序最小者（确定性：同输入同输出，重放可验）。"""
    best, best_n = (None, 0)
    for path in sorted(read_counts):
        n = read_counts[path]
        if path in written:
            continue
        if n > best_n:
            best, best_n = (str(path), int(n))
    return (best, best_n) if best is not None else None
NO_PROPOSAL_NUDGE_MARK = 'no_proposal_nudge'
PEN_RESTRICT_NOTICE = '【选笔执法】你的提案已两次无法逐字命中文件，propose_patch 已收走；请改用 edit_file（短片段）或 write_file（整文件）落笔。'
DELIVERY_NUDGE_MARK = 'delivery_nudge'

def resolve_fixture(flag: bool | None=None) -> bool:
    """`session.opened.fixture` 的唯一解析口：显式参数 > 环境变量 > 缺省 False。"""
    if flag is not None:
        return bool(flag)
    return os.environ.get(FIXTURE_ENV, '').strip().lower() in _TRUE_WORDS

class EngineError(Exception):
    pass

def resolve_test_selector(plan_row: dict) -> str:
    """测试节点选择器（批 19）：环境变量 SIH_TEST_SELECTOR > 计划字段 > 空。

    返回值直接当 pytest 的节点参数串用（空格分隔）；空串＝旧行为（整项目）。
    """
    env = os.environ.get('SIH_TEST_SELECTOR', '').strip()
    if env:
        return env
    return str((plan_row or {}).get('test_selector', '') or '').strip()

def plan_gate(plan_row: dict) -> str:
    """计划自带的验收判据名（批 22）：第一个挂门的步骤。没有＝空串。"""
    for step in (plan_row or {}).get('steps') or []:
        gate = str(step.get('gate') or '').strip()
        if gate:
            return gate
    return ''

class Session:

    def __init__(self, sdir: Path, artifacts: Artifacts):
        self.dir = Path(sdir)
        self.ledger = Ledger(self.dir / 'ledger.ndjson')
        self.artifacts = artifacts
        self.work = self.dir / 'work'

def _last_event_at(session) -> float | None:
    """账上最后一个事件的时刻（墙钟秒）——**进展信号的现查口径**。

    口径（批㊷ 探活机制第一期；批次层与轮次层共用同一个助手）：
      ① 事件自带墙钟时间字段（`at`／`ts`／`timestamp`／`wall`／`time`，载荷里
         或事件体上皆认）→ 取它；
      ② 否则取**账本文件最后一次落笔时刻**（`ledger.ndjson` 的 mtime）——「一个
         新事件落账」＝一次落笔＝mtime 刷新；这是现查口径（不靠内存状态，进程
         重启后仍读得出，账上「最后一条」与「最后落笔」同义）；
      ③ 账本不在场（还没落过事件）→ None（**刚开局不算停滞**）。

    注：账本事件本身**无时间戳**（`ledger.py` 明写「无时间戳、无随机——同输入
    重放同字节」），故 ② 是现成的唯一口径；① 是给将来事件带时间戳时留的前置。
    """
    ledger = getattr(session, 'ledger', None)
    events = list(getattr(ledger, 'events', None) or [])
    if events:
        last = events[-1] if isinstance(events[-1], dict) else {}
        payload = last.get('payload')
        payload = payload if isinstance(payload, dict) else {}
        for key in ('at', 'ts', 'timestamp', 'wall', 'time'):
            for holder in (payload, last):
                value = holder.get(key)
                if isinstance(value, bool):
                    continue
                if isinstance(value, (int, float)):
                    return float(value)
    path = getattr(ledger, 'path', None)
    if path is None:
        return None
    try:
        return float(Path(path).stat().st_mtime)
    except OSError:
        return None

def stall_fact(layer: str, last_event_at: float | None, now: float | None=None) -> dict | None:
    """某层的**停滞事实**（连续无进展超阈）——纯函数，供单测直接调。

    口径（红线）：判据只有「距上一次可观测进展过去了多久」——**不是**总时长配额；
    本函数与它的调用方都**不含任何总时长上限**（长程任务只要持续有进展就永不
    触发——计时器一直被重置）。

    返回 `{"layer","idle_s","threshold_s"}`（超阈）／None（未超阈）。
    阈值 0 ＝ 该层不判停滞 → 永远 None；册子读不出来（fail-closed 拒载）→ 按
    「不判停滞」放行（宽口径：宁可放过一次真卡死，也不误杀长程任务——真卡死由
    取消标记／SIGTERM 通路兜底）。

    `liveness` 走**模块属性**访问（`liveness.stall_threshold(...)`）——测试可
    monkeypatch 换册子／换阈值。
    """
    try:
        threshold = float(liveness.stall_threshold(layer))
    except Exception:
        return None
    if threshold <= 0 or last_event_at is None:
        return None
    idle = liveness.idle_since(last_event_at, now if now is not None else time.time())
    if idle <= threshold:
        return None
    return {'layer': str(layer), 'idle_s': round(float(idle), 3), 'threshold_s': threshold}

def round_notice_fact(last_turn_at: float | None, now: float | None=None) -> dict | None:
    """轮次层「**时间维**停滞提醒」事实——提醒**不是判死**。

    口径（阈值住探活册 `round_notice_stall_s`）：连续多少秒没有「一轮完成」。
    参考时刻＝上一轮**完成**的时刻（轮内事件——模型请求／工具返回——**不**重置
    它：那是内容维的信号）。返回 `{"layer","idle_s","threshold_s"}`／None。
    """
    try:
        threshold = float(liveness.round_notice_threshold())
    except Exception:
        return None
    if threshold <= 0 or last_turn_at is None:
        return None
    idle = liveness.idle_since(last_turn_at, now if now is not None else time.time())
    if idle <= threshold:
        return None
    return {'layer': 'round', 'idle_s': round(float(idle), 3), 'threshold_s': threshold}

def _int_or_zero(value) -> int:
    """宽松取整：坏值／None 一律 0（读数面不因一个脏字段整单失败）。"""
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0

def _accept_row_repr(row) -> str:
    """验收命令行的如实剪辑（R-09，2026-11-15）：非 dict 行进证据的摘要——
    能规范序列化就 canonical 形，不能就 repr 兜底，一律截 120 字（证据全文在
    物件库，账面只留可读的短摘要）。"""
    try:
        text = canonical_json(row)
    except (TypeError, ValueError):
        text = repr(row)
    return text[:120]

def _intent_usage(readings: dict) -> tuple[int, int, int]:
    """意图管线读数 → `(tokens_in, tokens_out, calls)`（B6 记账口径）。

    上游（契约没有固定用量字段，`readings` 是自由表）常见的三种写法都认：
      - 交付包包装：`cloud_tokens_in`／`cloud_tokens_out`／`cloud_tokens`／`cloud_calls`；
      - 通用：`tokens_in`／`tokens_out`（或 `prompt_tokens`／`completion_tokens`）；
      - 只有总数 `tokens`／`cloud_tokens`：拆不出来就整笔记到 out（总数不丢）。
    `calls` 缺省 0＝「没报调用次数」，不等于「没调用」——只要 token 非 0 仍会记账。
    """

    def pick(*keys: str) -> int:
        for key in keys:
            if key in readings and readings.get(key) not in (None, ''):
                value = _int_or_zero(readings.get(key))
                if value:
                    return value
        return 0
    tokens_in = pick('cloud_tokens_in', 'tokens_in', 'prompt_tokens', 'input_tokens')
    tokens_out = pick('cloud_tokens_out', 'tokens_out', 'completion_tokens', 'output_tokens')
    total = pick('cloud_tokens', 'tokens', 'total_tokens')
    if total > tokens_in + tokens_out:
        tokens_out += total - tokens_in - tokens_out
    elif total and total < tokens_in + tokens_out:
        total = tokens_in + tokens_out
    return (tokens_in, tokens_out, pick('cloud_calls', 'calls'))

def spend_total(session: Session) -> int:
    """花费口径（AGT-14／CTX-10，**实付制**，R-05 2026-11-15）：输出（模型回）＋
    外部调用，逐条相加，与 verify 同一本账。B3：外部调用（`external.called`）与
    模型调用同账。`model.requested` 的 input_tokens 是装配面**估算**（含全部
    历史、逐轮相加＝滚雪球）——不入本数（2026-11-15 预算裁定「一本账：实付制，
    估算只预警不判死」；估算读数在 gateway._estimated_tokens，只预警不判死）。"""
    total = 0
    for ev in session.ledger.events:
        p = ev['payload']
        if ev['type'] == 'model.responded':
            total += int(p.get('output_tokens', p.get('tokens', 0)))
        elif ev['type'] == 'external.called':
            total += int(p.get('tokens', 0))
    return total

def fold(session: Session) -> dict:
    """把账本折叠成当前状态（不猜、不存倒表）。"""
    st = {'task': None, 'plan': None, 'base_commit': None, 'branch': None, 'arm': 'D', 'done_steps': [], 'pending': None, 'proposals': [], 'evidence': [], 'gate': None, 'done': None, 'history': {}, 'started_steps': set(), 'ctx_schema': None, 'exec_schema': '', 'control_ref': '', 'allow_self_verify': False, 'tool_specs_source': '', 'reasoning_effort': '', 'require_sign_for_effects': False, 'test_selector': '', 'task_class': '', 'gate_name': '', 'artifact_deadline_turn': DEFAULT_ARTIFACT_DEADLINE_TURN, 'max_turns_override': 0, 'wrapup_nudge_turn': DEFAULT_WRAPUP_NUDGE_TURN, 'required_artifacts': [], 'presented': [], 'task_done': None, 'questions': [], 'pending_input': None, 'evidence_req': [], 'evidence_required': [], 'read': [], 'declared_unknown': [], 'final_rejected': [], 'workorder_sealed': '', 'workorder': None, 'wo_ref': '', 'workorder_voided': False, 'batch_judged': [], 'retry_evidence': {}, 'verify_target_files': [], 'verify_targets': []}
    invoked: dict[tuple[str, str], dict] = {}
    requested: dict[str, dict] = {}
    granted: set[str] = set()
    wo_kinds = wo_event_kinds()
    for ev in session.ledger.events:
        t, p = (ev['type'], ev['payload'])
        if t == 'session.opened':
            st['task'], st['plan'] = (p['task'], p['plan'])
            st['base_commit'], st['branch'] = (p.get('base_commit'), p.get('branch'))
            st['arm'] = p.get('arm', 'D')
            st['ctx_schema'] = p.get('ctx_schema')
            st['exec_schema'] = str(p.get('exec_schema', '') or '')
            st['control_ref'] = str(p.get('control_ref', '') or '')
            st['allow_self_verify'] = bool(p.get('allow_self_verify', False))
            st['tool_specs_source'] = str(p.get('tool_specs_source', '') or '')
            st['test_selector'] = str(p.get('test_selector', '') or '')
            st['verify_target_files'] = [str(x) for x in p.get('verify_target_files') or [] if str(x)]
            st['verify_targets'] = [str(x) for x in p.get('verify_targets') or [] if str(x)]
            st['task_class'] = str(p.get('task_class', '') or '')
            st['gate_name'] = str(p.get('gate', '') or '')
            st['tool_specs_source'] = str(p.get('tool_specs_source', '') or '')
            st['reasoning_effort'] = str(p.get('reasoning_effort', '') or '')
            st['artifact_deadline_turn'] = int(p.get('artifact_deadline_turn', DEFAULT_ARTIFACT_DEADLINE_TURN))
            st['max_turns_override'] = int(p.get('max_turns_override', 0) or 0)
            st['wrapup_nudge_turn'] = int(p.get('wrapup_nudge_turn', DEFAULT_WRAPUP_NUDGE_TURN))
            st['required_artifacts'] = [{'path': str(r.get('path') or ''), 'min_bytes': int(r.get('min_bytes') or 0)} for r in p.get('required_artifacts') or [] if isinstance(r, dict) and str(r.get('path') or '').strip()]
            st['require_sign_for_effects'] = bool(p.get('require_sign_for_effects', False))
            st['workorder_sealed'] = str(p.get('workorder', '') or '')
            st['wo_ref'] = str(p.get('wo_ref', '') or '')
            _mat = p.get('retry_evidence')
            st['retry_evidence'] = _mat if isinstance(_mat, dict) else {}
            _pl = p.get('park_legacy')
            st['park_legacy'] = _pl if isinstance(_pl, dict) else None
        elif t == 'step.started':
            st['started_steps'].add(p['step'])
        elif t == 'tool.invoked':
            if 'args_ref' in p:
                try:
                    invoked[p['actor'], p['args_hash']] = session.artifacts.get(p['args_ref'])
                except Exception:
                    invoked[p['actor'], p['args_hash']] = {}
            else:
                invoked[p['actor'], p['args_hash']] = p.get('args', {})
        elif t == 'tool.returned':
            args = invoked.get((p['actor'], p['args_hash']), {})
            try:
                result = session.artifacts.get(p['out_hash'])
            except Exception:
                result = {}
            st['history'].setdefault(p['actor'], []).append({'tool': p['tool'], 'args': args, 'result': result, 'out_hash': p['out_hash']})
        elif t == 'tool.rejected':
            args = invoked.get((p['actor'], p['args_hash']), {})
            try:
                result = session.artifacts.get(p['out_hash']) if p.get('out_hash') else {'error': p.get('detail', '')}
            except Exception:
                result = {'error': p.get('detail', '')}
            st['history'].setdefault(p['actor'], []).append({'tool': p['tool'], 'args': args, 'result': result, 'out_hash': p['out_hash']})
        elif t == 'proposal.created':
            st['proposals'].append(p)
        elif t == 'approval.requested':
            requested[p['action_hash']] = p
        elif t == 'approval.granted':
            granted.add(p['action_hash'])
        elif t == 'step.finished':
            st['done_steps'].append(p['step'])
        elif t == 'evidence.produced':
            st['evidence'].append(p)
        elif t == 'evidence.required':
            st['evidence_required'].append(p)
            st['evidence_req'].extend((str(x) for x in p.get('files', [])))
        elif t == 'evidence.read':
            st['read'].append(p)
        elif t == 'unknown.declared':
            st['declared_unknown'].append(p)
        elif t == 'final.rejected':
            st['final_rejected'].append(p)
        elif t == 'gate.evaluated':
            st['gate'] = p
        elif t == 'evidence.presented':
            st['presented'].append(p)
        elif t == 'task.done':
            st['task_done'] = p
            st['done'] = 'completed'
        elif t == 'question.asked':
            st['questions'].append(p)
        elif wo_kinds and t == wo_kinds.get('sealed'):
            st['workorder'] = p
            st['wo_ref'] = str(p.get('wo_ref') or '')
        elif wo_kinds and t == wo_kinds.get('voided'):
            st['workorder_voided'] = True
        elif wo_kinds and t == wo_kinds.get('judged'):
            st['batch_judged'].append(p)
        elif t == 'task.completed':
            st['done'] = 'completed'
        elif t == 'task.failed':
            st['done'] = 'failed'
    for action_hash, req in requested.items():
        if action_hash not in granted:
            st['pending'] = req
            break
    answered = {str(ev['payload'].get('question_id') or '') for ev in session.ledger.events if ev['type'] == 'question.answered'}
    for row in st['questions']:
        if str(row.get('question_id') or '') not in answered:
            st['pending_input'] = row
            break
    rows = st.get('read', [])
    invalid = sum((1 for p in rows if p.get('invalid') or not p.get('span')))
    st['read_span'] = {'total': len(rows), 'invalid': invalid, 'invalid_rate': invalid / len(rows) if rows else 0.0}
    return st

def judged_batches(session: Session) -> list[list[dict]]:
    """账上判卷批次：`batch.judged` 事件按**相邻性**分组＝一次判卷＝一组。

    批次边界不另立事件型（EXEC2 闭集不许扩）：一批判卷＝连着落的一组
    `batch.judged`，批与批之间必有别的事件（模型请求／工具往返）——按相邻性
    分组即还原批次（重放同口径，判据只从账本现算，不设内存状态）。

    事件名从政策件现读（`workorder-policy.toml [events]`），读不出＝空表。
    """
    kinds = wo_event_kinds()
    judged_kind = str(kinds.get('judged') or '')
    batches: list[list[dict]] = []
    current: list[dict] = []
    for ev in session.ledger.events:
        if judged_kind and ev['type'] == judged_kind:
            current.append(ev['payload'])
        elif current:
            batches.append(current)
            current = []
    if current:
        batches.append(current)
    return batches
_ERR_POS_RE = re.compile('([A-Za-z0-9_./\\-]+\\.[A-Za-z0-9_]+):(\\d+)')

def _error_position(receipt: dict) -> str:
    """错误位置规范形（机械）：输出里第一处 `文件:行` → 规范化路径＋行号。

    找不到＝空串（不猜、不读自由文本里的别的说法——禁迁移映射）。
    """
    text = str((receipt or {}).get('stderr') or '') + '\n' + str((receipt or {}).get('stdout') or '')
    match = _ERR_POS_RE.search(text)
    if not match:
        return ''
    path = match.group(1)
    while path.startswith('./'):
        path = path[2:]
    return f'{path}:{match.group(2)}'

def _jf_streak(prior_batches, cur_rows) -> int:
    """jf_streak：批级判卷指纹的**连续计数**（指纹变化即重置）。

    批级判卷指纹＝该批「未过行指纹集合」；全过批不参与「无进展」计数（无失败
    谈不上无进展）。本批只落观察项——**不执法**（K 未校准，PLAN 遗留条）。
    """
    cur_failed = set(coldface.failed_set(cur_rows))
    if not cur_failed:
        return 0
    streak = 1
    for prev in reversed(list(prior_batches or [])):
        prev_failed = set(coldface.failed_set(prev))
        if not prev_failed:
            continue
        if prev_failed != cur_failed:
            break
        streak += 1
    return streak

def _judged_payload(policy: dict, *, verdict, exit_code, evidence_ref, sealed_hash, attempt_fp, delta_ref, jf_fp, jf_streak) -> dict:
    """判卷载荷八格（闭集住政策件 `[events.judged_payload]`）：**越闭集拒载**。

    字段名一律现读政策件（代码零私设字段名）；多一格即拒（fail-closed）。
    """
    payload = {'verdict': str(verdict), 'exit_code': exit_code, 'evidence_ref': str(evidence_ref), 'sealed_hash': str(sealed_hash), 'attempt_fp': str(attempt_fp), 'delta_ref': str(delta_ref), 'jf_fp': str(jf_fp), 'jf_streak': int(jf_streak)}
    womod.check_judged_payload(payload, policy)
    return payload

def _fail_batch_count(session: Session) -> int:
    """账上「判卷出过 fail」的批次数（累计含 fail 批数——重试耗尽判据）。

    不变量：pass 即收工 ⇒ 累计＝连续（全 pass 批即 task.completed 闭卷、账不再
    续写，fail 批只可能聚在尾段——两口径同值；R-03 文案改口如实：判据按**累计**
    数，unknown 批不含 fail、不入两数，退人续跑拉开差时也按累计算）。"""
    return sum((1 for batch in judged_batches(session) if any((str(row.get('verdict') or '') == 'fail' for row in batch))))

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=Path(cwd), capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise EngineError(f"git {' '.join(args)} 失败：{proc.stderr.strip()[:300]}")
    return proc.stdout.strip()

def _is_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all((ch in '0123456789abcdefABCDEF' for ch in value))
TRANSPORT_BODY_KEYS = frozenset({'stream'})

def _content_view(body: dict) -> dict:
    """HTTP body → 内容级视图（剔除传输键）；CTX-17 重渲染比对的对照形。"""
    return {k: v for k, v in body.items() if k not in TRANSPORT_BODY_KEYS}

def _sync_project_memory(src: Path, work: Path) -> None:
    """批 84：把源头工作区的 `.sih/` 带进会话工作区（开工前写的记忆能赶上注入）。

    git clone 只带跟踪文件，`.sih/`（默认忽略）不会过去；非 git 源头的 copytree
    已带过来，这里再合并一次也无害。只复制、不改源头文件；落到工作区的
    `.git/info/exclude`（不入 git、不动跟踪文件）避免 `.sih/` 把树弄脏。
    """
    source = Path(src) / '.sih'
    if not source.is_dir():
        return
    target = Path(work) / '.sih'
    if target.exists():
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target, symlinks=True)
    except OSError:
        return
    exclude = Path(work) / '.git' / 'info' / 'exclude'
    if not exclude.parent.is_dir():
        return
    try:
        text = exclude.read_text(encoding='utf-8') if exclude.is_file() else ''
        if not any((line.strip() in ('.sih/', '.sih') for line in text.splitlines())):
            sep = '' if not text or text.endswith('\n') else '\n'
            exclude.write_text(text + sep + '.sih/\n', encoding='utf-8')
    except OSError:
        return

def transport_death_fields(session) -> dict:
    """传输层死因的**结构化字段**（批㉑乙 E1）：从会话账现读。

    账上最后一条 `model.failed` 的 `error` 走的是 provider 的**契约前缀**
    （`[kind] 原文短摘`）——这里只取括号头（契约形，不是自由文本反推）：
      * 取得到 → `{"transport_kind": kind, "transport_error": 原文短摘}`；
      * 取不到 → **空 dict**（老账逐字节不变——不补键、不猜）。

    下游（跑批层）据此判「这局死于模型端口」并把死因原文落进成绩行 reason。
    """
    events = []
    ledger = getattr(session, 'ledger', None)
    if ledger is not None:
        events = list(getattr(ledger, 'events', []) or [])
    for event in reversed(events):
        if str(event.get('type') or '') != 'model.failed':
            continue
        payload = event.get('payload') or {}
        if not isinstance(payload, dict):
            continue
        error = str(payload.get('error') or '')
        kind = transport_error_kind(error)
        if not kind:
            return {}
        return {'transport_kind': kind, 'transport_error': transport_error_excerpt(error)}
    return {}
GATEWAY_TRANSPORT_MARK = '模型调用失败：'
ENGINE_FAILURE_CODE = 'real'

def _classify_model_reject(exc: 'Reject') -> dict:
    """AGT-05 拒死的**落账复核**（发射点在 gateway，复核点在引擎）。

    判据（机械，契约形，零自由文本反推）：provider 的传输死因一律带契约括号头
    （`providers.TransportError` 的 str 形 `[kind] …`，`transport_error_kind`
    只认闭集内的括号头）。网关的 detail 带「模型调用失败：」头，先摘头再看
    括号——**没有**括号头 ⇒ 不是传输死 ⇒ 确定性引擎失败：
      * reason_code 改判 `real`（真实失败，非传输）——跑批层据此与传输死分家，
        不再吃传输重开预算、成绩行不冠「传输重试N:」前缀；
      * reason 摘掉网关的传输头（trace／跑批层的传输判据不再误中），死因原文
        保留在前缀之后；
      * rule 原值保留（AGT-05 旁证不删——法册 rule 字段纪律）。
    有括号头（真传输死）＝逐字节照旧。
    """
    rule = str(getattr(exc, 'rule', '') or '')
    detail = str(getattr(exc, 'detail', '') or '')
    if rule == 'AGT-05':
        body = detail.removeprefix(GATEWAY_TRANSPORT_MARK).strip()
        if not transport_error_kind(body):
            return {'reason': f'确定性引擎失败（非传输）：{body or detail}', 'reason_code': ENGINE_FAILURE_CODE}
    return {'reason': detail, 'reason_code': ctxmod.reason_code_for(rule, exc.reason_code)}

class Engine:

    def __init__(self, root: Path, agents_path: Path | None=None, plans_path: Path | None=None, demo_src: Path | None=None, provider_options: dict | None=None, providers_path: Path | None=None, provider_override: str='', tasks_path: Path | None=None, task_class: str='', allow_self_verify: bool=False, control_roster: Path | None=None, signers_path: Path | None=None, plates_lock: Path | None=None, approval_keys: Path | None=None, round_guard=None, broker=None):
        self.root = Path(root)
        self.sessions_dir = self.root / '.sessions'
        self.round_guard = round_guard
        self._conv_best: dict[str, list] = {}
        self._conv_seen_rows: dict[str, int] = {}
        self.allow_self_verify = bool(allow_self_verify)
        self.control_roster = Path(control_roster or os.environ.get('SIH_CONTROL_ROSTER') or DEFAULT_CONTROL_ROSTER)
        self.signers_path = Path(signers_path or os.environ.get('SIH_SIGNERS') or DEFAULT_SIGNERS)
        self.plates_lock = Path(plates_lock or os.environ.get('SIH_PLATES_LOCK') or self._default_plates_lock())
        self.approval_keys = Path(approval_keys) if approval_keys else None
        if agents_path is None:
            self.agents, self.capability_notice = load_capability_set(DEFAULT_CAPABILITIES.parent)
        else:
            self.agents = load_agents(Path(agents_path))
            self.capability_notice = ''
        self.plans = load_plan(Path(plans_path or DEFAULT_PLAN), self.agents)
        try:
            with open(Path(plans_path or DEFAULT_PLAN), 'rb') as _pf:
                self._ctx_default = bool(tomllib.load(_pf).get('ctx_default', False))
        except (OSError, tomllib.TOMLDecodeError):
            self._ctx_default = False
        overlay = self.plans.get(PREFLIGHT_PLAN_ID) or {}
        if not overlay.get('steps'):
            merged = {'id': PREFLIGHT_PLAN_ID, **PREFLIGHT_PLAN}
            if overlay.get('constraints'):
                merged['constraints'] = [dict(c) for c in overlay['constraints']]
            merged['test_selector'] = str(overlay.get('test_selector', '') or '')
            self.plans[PREFLIGHT_PLAN_ID] = merged
        recreate = self.plans.get(RECREATE_PLAN_ID) or {}
        if not recreate.get('steps'):
            merged = {'id': RECREATE_PLAN_ID, **RECREATE_PLAN}
            if recreate.get('constraints'):
                merged['constraints'] = [dict(c) for c in recreate['constraints']]
            if recreate.get('description'):
                merged['description'] = str(recreate['description'])
            if recreate.get('profile'):
                merged['profile'] = str(recreate['profile'])
            merged['test_selector'] = str(recreate.get('test_selector', '') or '')
            merged['artifact_deadline_turn'] = recreate.get('artifact_deadline_turn')
            merged['wrapup_nudge_turn'] = recreate.get('wrapup_nudge_turn')
            merged['accept_retry_max'] = recreate.get('accept_retry_max')
            merged['no_proposal_nudge_ratio'] = recreate.get('no_proposal_nudge_ratio')
            merged['delivery_nudge_ratio'] = recreate.get('delivery_nudge_ratio')
            merged['ctx_first'] = recreate.get('ctx_first')
            self.plans[RECREATE_PLAN_ID] = merged
        self.ctx_profiles = self._load_ctx_profiles(DEFAULT_CTX_PROFILES)
        resolved_tasks = Path(tasks_path) if tasks_path else Path(plans_path).parent / 'tasks.toml' if plans_path else DEFAULT_TASKS
        self.tasks = load_tasks(resolved_tasks, self.plans, self.ctx_profiles, gatesmod.gate_names())
        self.task_class = str(task_class or '').strip()
        self.providers = self._load_providers(Path(providers_path or DEFAULT_PROVIDERS))
        self.provider_override = str(provider_override or '')
        if broker is False:
            self.broker = None
        elif broker is not None:
            self.broker = broker
        else:

            def _host_loader() -> dict[str, tuple[str, str]]:
                """宿主侧钥匙面（现读 env／接入件）——**懒装**：取钥时才读，
                与旧路同口径（跑批面按题注入 env 补丁也照旧生效）。"""
                table = host_key_map(cards=self.providers)
                legacy = str(os.environ.get('SIH_API_KEY', '') or '').strip()
                if legacy:
                    table.setdefault('openai-compatible', (legacy, 'env'))
                return table
            self.broker = KeyBroker(loader=_host_loader)
        self.source = Path(demo_src or DEFAULT_DEMO)
        self.provider_options = provider_options or {}
        self._providers: dict[str, object] = {}
        self._stall_since: dict[str, dict] = {}

    @staticmethod
    def _load_providers(path: Path) -> dict[str, dict]:
        """`providers.toml` → {名字: {kind, base_url, api_key_env}}（坏文件不崩，回落环境变量）。"""
        try:
            import tomllib
            doc = tomllib.loads(Path(path).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        out: dict[str, dict] = {}
        for name, row in (doc.get('provider') or {}).items():
            if not isinstance(row, dict) or not row.get('base_url'):
                continue
            out[str(name)] = {'kind': str(row.get('kind', 'openai-compatible')), 'base_url': str(row['base_url']), 'api_key_env': str(row.get('api_key_env', '') or ''), 'auth': str(row.get('auth', '') or ''), 'model': str(row.get('model', '') or ''), 'timeout_s': int(row.get('timeout_s') or 0) or None, 'max_tokens': int(row.get('max_tokens') or 0) or None, 'wire': str(row.get('wire') or WIRE_OPENAI), 'stream': bool(row.get('stream') or False)}
        return out

    @staticmethod
    def _load_ctx_profiles(path: Path) -> dict[str, dict]:
        """`ctx-profiles.toml` → {名字: {context_tokens, basis, shares}}（坏文件不崩，回落手牌）。"""
        try:
            import tomllib
            doc = tomllib.loads(Path(path).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        out: dict[str, dict] = {}
        for name, row in (doc.get('profile') or {}).items():
            if not isinstance(row, dict):
                continue
            try:
                tokens = int(row.get('context_tokens', 0))
            except (TypeError, ValueError):
                continue
            if tokens > 0:
                shares = {}
                raw_shares = row.get('shares')
                if isinstance(raw_shares, dict):
                    for kind, val in raw_shares.items():
                        if isinstance(val, (int, float)) and (not isinstance(val, bool)) and (0.0 < float(val) <= 1.0):
                            shares[str(kind)] = float(val)
                out[str(name)] = {'context_tokens': tokens, 'basis': str(row.get('basis', '')), 'shares': shares}
        return out

    def _ctx_budget(self, agent: dict, plan: dict) -> int:
        """有效上下文窗口（批 12）：计划上的 `profile` 优先，缺省／未知名回落手牌。

        为什么按计划取：32k 是「长程修 bug 类」的实测值，不是通用最优；把数字写在
        手牌上会让它冒充通用默认。计划是任务类别的载体，预算跟着计划走。
        """
        base = int(agent['budget']['context_tokens'])
        name = str((plan or {}).get('profile') or '')
        row = self.ctx_profiles.get(name) if name else None
        return int(row['context_tokens']) if row else base

    def _ctx_shares(self, plan: dict) -> dict[str, float]:
        """有效份额覆盖表（批 15）：计划 profile 上的 `shares` 子表，缺省为空表。

        只重排本档内的份额（合计仍 1.00），不动全局法册 `budget_share`；装配器对
        未知 kind／合计越界失败关闭——这里只做「取表」，不做第二套判据。
        """
        name = str((plan or {}).get('profile') or '')
        row = self.ctx_profiles.get(name) if name else None
        return dict(row.get('shares') or {}) if row else {}

    def _default_plates_lock(self) -> Path:
        """锁表缺省位（跟**引擎根**走，判树按引擎根自己、不借唤醒面那棵；零字面布局段——B019 审答必改2 续）。

        引擎根自身是一棵仓树的顶（标记上行落到它自己）⇒ 该仓自己的
        ``runtime_config`` 键位：真仓直跑＝真仓的锁，会话克隆＝克隆自己的锁。
        引擎根不在仓顶（测试临时根／演习仓内工作区）⇒ 从键表现算
        ``runtime_config`` 相对 ``engine_runtime`` 的相对位拼到引擎根上
        （现布局＝agents、目标布局＝config，随布局自动对）——旧缺省逐字节复现。
        """
        try:
            repo = _repo_tree_root(self.root)
        except SystemExit:
            repo = None
        if repo is not None and Path(repo).resolve() == self.root.resolve():
            return Path(repo).resolve() / _wake.rel('runtime_config', 'plates.lock.json')
        rel = os.path.relpath(_wake.path('runtime_config'), _wake.path('engine_runtime'))
        return self.root / Path(rel) / 'plates.lock.json'

    def _ensure_lock(self, epoch: str) -> None:
        """把本纪元铭牌表写进锁表（只追加、不覆盖、入 git）。

        自证式：`sha16(canon(lock[epoch])) == epoch`（exec@2 形）；对照纪元另用
        `sha16(canon({plate_sha,id,roster_sha}))`。已存在的纪元一字不改。

        R-06 三修（fv 一期，2026-11-15，红队 R-06 锁表三病）：
        ① 锁表文件本体 flock 包住**读-改-写**（tmp+replace 原子换名与 flock 各管
           一头：flock 防并发丢纪元，replace 防半写。锁的是打开时的 inode；若持锁
           期间路径已被换名（他进程 replace），fstat 对不上路径 stat 就重开重试
           ——锁位漂移自愈，最多 8 轮）；
        ② 坏 JSON 改 raise（fail-closed：锁表是执法对照面，坏账静默重开＝把对照
           名单洗掉，修前实录＝预置纪元被无声抹除）；
        ③ tmp 名加 pid（并发各写各的 tmp，不互踩半成品）。
        """
        table = plate_table()
        lock = self.plates_lock
        lock.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(8):
            with lock.open('a+', encoding='utf-8') as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                try:
                    if os.fstat(fh.fileno()).st_ino != os.stat(lock).st_ino:
                        continue
                    fh.seek(0)
                    raw = fh.read()
                    doc: dict = {}
                    if raw.strip():
                        try:
                            doc = json.loads(raw)
                        except json.JSONDecodeError as exc:
                            raise EngineError(f'铭牌锁表坏 JSON（fail-closed，不静默重开）：{lock}：{exc}') from exc
                        if not isinstance(doc, dict):
                            raise EngineError(f'铭牌锁表不是表（fail-closed）：{lock}')
                    if epoch in doc and isinstance(doc[epoch], dict):
                        return
                    doc[epoch] = table
                    tmp = lock.with_name(lock.name + f'.tmp.{os.getpid()}')
                    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=False) + '\n', encoding='utf-8')
                    tmp.replace(lock)
                    return
                finally:
                    fcntl.flock(fh, fcntl.LOCK_UN)
        raise EngineError(f'铭牌锁表锁位不稳（重开 8 轮仍漂移）：{lock}')

    def create(self, task: str, plan_id: str | None=None, source: Path | None=None, arm: str='D', ctx: bool | None=None, max_steps: int=40, task_class: str='', mode: str='prod', control_id: str='', allow_self_verify: bool | None=None, batch_manifest: Path | None=None, workorder=None, fixture: bool | None=None, retry_evidence: str | Path | None=None, retry_notice: str='', park_legacy: dict | None=None, verify_targets: list | None=None) -> str:
        if arm not in ('B', 'C', 'D'):
            raise EngineError(f'运行时只接受 B/C/D 臂值（历史字段）：{arm}')
        tc = (task_class or self.task_class or '').strip()
        defn: dict = {}
        if tc:
            defn = self.tasks.get(tc) or {}
            if not defn:
                raise PolicyError(f"没有这个任务类别：{tc}（在册：{'、'.join(sorted(self.tasks)) or '无'}）")
            if not plan_id:
                plan_id = str(defn['plan'])
        ctx = self._ctx_default if ctx is None else bool(ctx)
        if park_legacy is not None:
            if not ctx:
                raise EngineError('park 重开必须走 context assembler（ctx 关着＝遗产装不进去）——装配失败关闭，拒开')
            if not isinstance(park_legacy, dict) or not str(park_legacy.get('from_sid') or '').strip() or (not isinstance(park_legacy.get('f_traj'), list)) or (not isinstance(park_legacy.get('best_ref'), str)):
                raise EngineError('park 遗产载荷缺必备键（from_sid／f_traj／best_ref）——拒开（装配失败关闭：盲开的会话不受 CONV-01 良基性保护）')
        _retry_mat = load_retry_evidence(retry_evidence)
        _retry_notice_text = str(retry_notice or '')
        if _retry_notice_text and ctx:
            _stripped = task.replace('\n' + _retry_notice_text, '', 1)
            if _stripped != task:
                task = _stripped
        if tc == 'task.construction' and source is not None:
            agents = Path(source) / 'AGENTS.md'
            if agents.is_file():
                head = agents.read_text(encoding='utf-8', errors='replace')[:4000]
                task = task + '\n\n【仓库操作手册（AGENTS.md 精简面——施工前必读的工地常识）】\n' + head
        plan_id = plan_id or 'fix_bug'
        if plan_id not in self.plans:
            raise EngineError(f'没有这个计划：{plan_id}')
        if not task.strip():
            raise EngineError('任务不能为空')
        wo_envelope, wo_ref = self._admit_workorder(task, workorder, task_class=tc)
        src = Path(source or self.source).resolve()
        if not src.exists():
            raise EngineError(f'源头不存在：{src}（先跑 python3 bin/make-playground）')
        sid = 's' + sha16(f'{task}|{plan_id}|{time.time_ns()}')[:10]
        sdir = self.sessions_dir / sid
        sdir.mkdir(parents=True, exist_ok=False)
        is_git = (src / '.git').exists()
        if is_git:
            _git(sdir, 'clone', '-q', str(src), 'work')
            _git(sdir / 'work', 'config', 'user.name', 'sih-agent')
            _git(sdir / 'work', 'config', 'user.email', 'sih@localhost')
            base = _git(sdir / 'work', 'rev-parse', 'HEAD')
            branch = f'sih/{sid}'
            _git(sdir / 'work', 'checkout', '-q', '-b', branch)
        else:
            shutil.copytree(src, sdir / 'work', ignore=shutil.ignore_patterns('__pycache__', '.git'))
            base, branch = (None, None)
        _sync_project_memory(src, sdir / 'work')
        ledger = Ledger(sdir / 'ledger.ndjson')
        opened = {'task': task, 'plan': plan_id, 'source': str(src), 'base_commit': base, 'branch': branch, 'arm': arm, 'fixture': resolve_fixture(fixture)}
        opened['ctx_schema'] = 'ctx@2' if ctx else 'none'
        try:
            proc = subprocess.run(['git', '-C', str(RUNTIME), 'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=10)
            opened['runtime_commit'] = proc.stdout.strip() if proc.returncode == 0 else 'unknown'
        except (OSError, subprocess.SubprocessError):
            opened['runtime_commit'] = 'unknown'
        plan_row = dict(self.plans.get(plan_id) or {})
        gate_name = plan_gate(plan_row)
        if tc:
            plan_row['profile'] = str(defn['profile'])
            gate_name = str(defn['gate'])
        opened['ctx_profile'] = str(plan_row.get('profile') or '')
        if ctx:
            opened['ctx_budget'] = self._ctx_budget(self.agents['writer'], plan_row)
            opened['ctx_shares'] = self._ctx_shares(plan_row)
        opened['constraints'] = sorted((str(c.get('id', '')) for c in plan_row.get('constraints') or [] if str(c.get('id', '')).strip())) if ctx else []
        capabilities_used: list[str] = []
        for step in plan_row.get('steps') or []:
            name = str(step.get('capability') or step.get('agent') or '').strip()
            if not name:
                continue
            name = canonical_capability(name)
            if name not in capabilities_used:
                capabilities_used.append(name)
        opened['capabilities_used'] = capabilities_used
        opened['test_selector'] = resolve_test_selector(plan_row)
        opened['task_class'] = tc
        opened['gate'] = gate_name
        if _retry_mat or _retry_notice_text:
            opened['retry_evidence'] = {'material': _retry_mat, 'notice': _retry_notice_text}
        if park_legacy is not None:
            _legacy = dict(park_legacy)
            _carried = self._carry_park_artifacts(sdir, _legacy)
            if _carried:
                _legacy['carried_refs'] = _carried
            opened['park_legacy'] = _legacy
        _vt_files = convmod.target_files(verify_targets or [])
        if _vt_files:
            opened['verify_target_files'] = sorted(_vt_files)
        _vt_ids = [str(t.get('id') if isinstance(t, dict) else t).strip() for t in verify_targets or []]
        _vt_ids = [t for t in _vt_ids if t]
        if _vt_ids:
            opened['verify_targets'] = _vt_ids
        deadline = defn.get('artifact_deadline_turn')
        if deadline is None:
            deadline = plan_row.get('artifact_deadline_turn')
        if deadline is None:
            deadline = DEFAULT_ARTIFACT_DEADLINE_TURN
        opened['artifact_deadline_turn'] = int(deadline)
        nudge_turn = defn.get('wrapup_nudge_turn')
        if nudge_turn is None:
            nudge_turn = plan_row.get('wrapup_nudge_turn')
        if nudge_turn is None:
            nudge_turn = DEFAULT_WRAPUP_NUDGE_TURN
        opened['wrapup_nudge_turn'] = int(nudge_turn)
        opened['max_turns_override'] = int(defn.get('max_turns_override') or 0)
        required_artifacts = [{'path': str(row['path']), 'min_bytes': int(row['min_bytes'])} for row in defn.get('required_artifacts') or [] if isinstance(row, dict) and str(row.get('path') or '').strip()]
        if required_artifacts:
            opened['required_artifacts'] = required_artifacts
        effort = os.environ.get('SIH_REASONING_EFFORT', '').strip()
        if not effort and tc:
            effort = str((self.tasks.get(tc) or {}).get('reasoning_effort') or '')
        opened['reasoning_effort'] = normalize_reasoning_effort(effort)
        opened['tool_specs_source'] = str((self.tasks.get(tc) or {}).get('tool_specs_source') or 'builtin') if tc else 'builtin'
        opened['require_sign_for_effects'] = bool(defn.get('require_sign_for_effects', False))
        opened['allow_self_verify'] = self.allow_self_verify if allow_self_verify is None else bool(allow_self_verify)
        control_ref = ''
        if str(mode) == 'control' and str(control_id).strip():
            candidate = str(control_id).strip()
            if candidate in execaudit.load_roster(self.control_roster):
                control_ref = candidate
        if control_ref:
            ctl_hash = sha16(canonical_json({'plate_sha': plate_table_sha16(), 'id': control_ref, 'roster_sha': execaudit.roster_sha16(self.control_roster)}))
            opened['exec_schema'] = execaudit.CTL_PREFIX + ctl_hash
            opened['control_ref'] = control_ref
        else:
            opened['exec_schema'] = execaudit.EPOCH2_PREFIX + plate_table_sha16()
        opened['approval_auth'] = approvalauth.auth_version()
        opened['approval_nonce'] = approvalauth.derive_nonce({'sid': sid, 'task': str(opened.get('task', '') or '')})
        self._ensure_lock(str(opened['exec_schema']))
        if batch_manifest is not None:
            try:
                doc = json.loads(Path(batch_manifest).read_text(encoding='utf-8'))
                opened['batch_manifest_sha16'] = sha16(canonical_json(doc))
                opened['batch_manifest_entries'] = len(doc.get('sessions', doc) if isinstance(doc, dict) else doc)
            except (OSError, json.JSONDecodeError) as exc:
                raise EngineError(f'批名单读不了：{exc}') from exc
        writer = self.agents['writer']
        wanted = self.provider_override or str(writer.get('provider', ''))
        row = self.providers.get(wanted) or {}
        opened['provider'] = wanted
        opened['provider_base'] = row.get('base_url') or os.environ.get('SIH_BASE_URL', '')
        opened['model'] = os.environ.get('SIH_MODEL') or str(writer.get('model', ''))
        if wo_envelope is not None:
            opened['workorder'] = wo_envelope['sealed_hash']
            if wo_ref:
                opened['wo_ref'] = wo_ref
        ledger.append('session.opened', opened)
        if wo_envelope is not None:
            arts = Artifacts(sdir / 'artifacts')
            sealed_payload = dict(wo_envelope)
            sealed_payload['snapshot_ref'] = 'artifact:' + arts.put(dict(wo_envelope)) + '.json'
            if wo_ref:
                sealed_payload['wo_ref'] = wo_ref
            ledger.append(wo_event_kinds()['sealed'], sealed_payload)
        self.advance(sid, max_steps=max_steps)
        return sid

    def session(self, sid: str) -> Session:
        sdir = self.sessions_dir / sid
        if not sdir.is_dir():
            raise EngineError(f'没有这个会话：{sid}')
        return Session(sdir, Artifacts(sdir / 'artifacts'))

    def _carry_park_artifacts(self, sdir: Path, legacy: dict) -> list[str]:
        """park 重开时把上局的 best 快照工件**拷进新会话库**（跨会话可达）。

        上局的 best_ref 落在**上局**的工件库（每会话一个库 ＋ 每会话一个
        blobstore），新会话按 ref 取不到——跨库不可达。这里按**内容寻址**拷：
        同一份内容重算 sha16 仍得同一摘要 ⇒ best_ref 原样可取回（拷不改寻址）。

        bench 引擎修复批（P1.5，2026-12-04）：上轮**提案工件**（`proposal_ref`）
        同拷——sphinx 局实锤：正确提案留在上局工件库里，重开局没带 ⇒ 从零重探。

        上局库读不出（上局被清／跨根／ref 不合形）＝**不拷**——取回面如实报
        不可达，不塞占位、不猜。
        """
        from_sid = str(legacy.get('from_sid') or '')
        ref = str(legacy.get('best_ref') or '')
        proposal_ref = str(legacy.get('proposal_ref') or '')
        if not from_sid or not ref or from_sid in ('.', '..') or ('/' in from_sid) or ('\\' in from_sid):
            return []
        want = ref.strip()
        if want.startswith('artifact:'):
            want = want[len('artifact:'):]
        if want.endswith('.json'):
            want = want[:-5]
        want = want.lower()
        src_root = self.sessions_dir / from_sid / 'artifacts'
        if not src_root.is_dir():
            return []
        src = Artifacts(src_root)
        carried: list[str] = []
        try:
            dst = Artifacts(sdir / 'artifacts')
            try:
                for want_ref in (ref, proposal_ref):
                    want_name = want_ref.strip()
                    if not want_name:
                        continue
                    if want_name.startswith('artifact:'):
                        want_name = want_name[len('artifact:'):]
                    if want_name.endswith('.json'):
                        want_name = want_name[:-5]
                    want_name = want_name.lower()
                    try:
                        obj = src.get(want_ref)
                    except Exception:
                        continue
                    try:
                        digest = dst.put(obj)
                    except Exception:
                        continue
                    if digest == want_name:
                        carried.append(str(digest))
            finally:
                dst.close()
        finally:
            src.close()
        return carried

    def _admit_workorder(self, task: str, workorder, task_class: str='') -> tuple[dict | None, str]:
        """工单准入：给了工单（对象或引用）按政策件校验封口；旧 str 任务只认白名单。

        施工类批：包线校验带类别（targets 开集按类别放行——开集类清单从本引擎的
        类别表现算，判据住 tasks.toml）。返回 (envelope, wo_ref)——无工单（白名单
        豁免的旧任务）＝(None, "")。不合口径一律 EngineError（fail-closed，会话
        目录一个字节不落）。
        """
        if workorder is None:
            ok, note = womod.legacy_task_allowed(str(task))
            if not ok:
                raise EngineError(f'AGT-17：旧 str 任务不开工（{note}）——带 workorder（对象或 JSON 件路径）或将任务全文登记进白名单')
            return (None, '')
        try:
            envelope, wo_ref = womod.resolve_workorder(workorder)
            policy = womod.load_policy()
            problems = womod.validate_envelope(envelope, policy, task_class=str(task_class or ''), targets_open_classes=wo_targets_open_classes(self.tasks))
            problems += womod.seal_problems(envelope, policy)
            if problems:
                raise WorkorderError('包线不合口径：' + '；'.join(problems))
            confirmed, _kappa, why = womod.hypothesis_confirmed(envelope.get('source_hyp'))
            if not confirmed:
                raise WorkorderError(f'AGT-17：来源假设未认准——{why}')
        except WorkorderError as exc:
            raise EngineError(str(exc)) from exc
        return (envelope, wo_ref)

    def sessions(self) -> list[dict]:
        out = []
        if not self.sessions_dir.is_dir():
            return out
        for sdir in sorted(self.sessions_dir.iterdir()):
            if not (sdir / 'ledger.ndjson').is_file():
                continue
            s = Session(sdir, Artifacts(sdir / 'artifacts'))
            st = fold(s)
            question = st.get('pending_input') or {}
            out.append({'id': sdir.name, 'task': st['task'], 'done': st['done'], 'pending': (st['pending'] or {}).get('approval_id'), 'pending_input': question.get('question_id'), 'question': question.get('question'), 'branch': st['branch'], 'arm': st['arm'], 'task_class': st['task_class'], 'gate': st['gate_name']})
        return out

    def state(self, sid: str) -> dict:
        return fold(self.session(sid))

    def advance(self, sid: str, max_steps: int=40) -> dict:
        self._check_workorder_batch(sid)
        for _ in range(max_steps):
            self._check_workorder_batch(sid)
            s = self.session(sid)
            st = fold(s)
            if st['done'] or st['pending'] or st['pending_input']:
                self._audit_terminal(s, st)
                return st
            batch_stall = stall_fact('batch', self._progress_ref(s, sid))
            if batch_stall:
                self._abort_stalled(s, st, 'batch', batch_stall)
                continue
            if self._cancel_requested():
                self._abort_cancelled(s)
                continue
            if st['gate'] and st['gate']['verdict'] != 'pass':
                self._finish(s, st)
                continue
            step = self._next_step(st)
            if step is None:
                self._finish(s, st)
                continue
            try:
                if 'tool' in step:
                    self._run_tool_step(s, st, step)
                else:
                    self._run_agent(s, st, step)
            except ApprovalRequired:
                continue
            except Reject as exc:
                failure = _classify_model_reject(exc)
                s.ledger.append('task.failed', {'rule': exc.rule, 'reason': failure['reason'], 'reason_code': failure['reason_code'], **transport_death_fields(s)})
        s = self.session(sid)
        st = fold(s)
        self._audit_terminal(s, st)
        return st

    def _check_workorder_batch(self, sid: str) -> None:
        """AGT-18 批次对表（网关执法）：工单会话每批开始重算对表；对不上→
        网关已落 workorder.voided，这里落 task.failed 收口。"""
        s = self.session(sid)
        st = fold(s)
        if not st.get('workorder_sealed') or st.get('done') or st.get('workorder_voided'):
            return
        gw = self._gateway(s, st)
        try:
            gw.check_workorder(st.get('workorder') or {}, str(st.get('wo_ref') or ''), str(st.get('workorder_sealed') or ''))
        except Reject as exc:
            s.ledger.append('task.failed', {'rule': exc.rule, 'reason': exc.detail, 'reason_code': ctxmod.reason_code_for(exc.rule, exc.reason_code)})

    def _audit_terminal(self, s: Session, st: dict) -> None:
        """在终局（done 或挂起）写一条 `exec.audited`；幂等键 (sid, terminal_t)。

        - 只在终局写：跑一半（既没 done 也没 pending）不写；
        - 幂等：账上有同 terminal_t 的记录就不再写（terminal_t 取最后一条非审计事件）；
        - 先判 INCOMPLETE 后跑完变 PASS 时两条都留，验收读**最后一条**。
        """
        events = s.ledger.events
        if not events:
            return
        terminal = st.get('done') in ('completed', 'failed')
        pending = st.get('pending') is not None or st.get('pending_input') is not None
        if not terminal and (not pending):
            return
        terminal_t = max((ev['t'] for ev in events if ev['type'] != 'exec.audited'), default=-1)
        existing = [ev for ev in events if ev['type'] == 'exec.audited']
        if existing and existing[-1]['payload'].get('terminal_t') == terminal_t:
            return
        verdict = execaudit.session_verdict(events, execaudit.load_signers(self.signers_path), execaudit.load_roster(self.control_roster), approval_keys=self.approval_keys)
        s.ledger.append('exec.audited', {'verdict': verdict['verdict'], 'epoch': str(st.get('exec_schema') or ''), 'open_ask': verdict['open_ask'], 'unsigned_packet': verdict['unsigned_packet'], 'decided_missing': verdict['decided_missing'], 'terminal': verdict['terminal'], 'terminal_t': terminal_t, 'why': verdict['reasons']})

    def _next_step(self, st: dict) -> dict | None:
        done = set(st['done_steps'])
        steps = self.plans[st['plan']]['steps']
        for step in steps:
            if step['id'] in done:
                continue
            if all((need in done for need in step.get('needs', []))):
                return step
        return None

    def _gateway(self, s: Session, st: dict | None=None, step: dict | None=None) -> Tools:
        state = st or fold(s)
        selector = str(state.get('test_selector', '') or '').strip()
        defaults = {}
        if selector:
            defaults = {'preflight': {'selector': selector}, 'run_tests': {'selector': selector}}
        gw = Tools(s.ledger, s.artifacts, self.agents, s.work, allow_self_verify=bool(state.get('allow_self_verify', False)), require_approval=True, control_ref=str(state.get('control_ref') or ''), require_sign_for_effects=bool(state.get('require_sign_for_effects', False)), tool_defaults=defaults, session_ctx={'step_gate': self._step_gate(state, step) if step else '', 'session_dir': str(s.dir)}, approval_keys=self.approval_keys)
        gw.ctx_first = bool((self.plans.get(str(state.get('plan') or '')) or {}).get('ctx_first'))
        return gw

    def _provider_key(self, scope: str) -> str:
        """端口钥匙：只从**宿主 broker**取（缺 broker／缺钥匙＝KEY-01 拒）。

        宿主持钥面在引擎进程里；代理侧拿不到这个方法，也拿不到 broker 的钥匙表。
        """
        broker = self.broker
        if broker is None:
            raise ProviderError('KEY-01: 引擎无宿主 broker——provider 调用 fail-closed（不许直读 env／接入件）')
        try:
            return broker.host_key(scope)
        except BrokerError as exc:
            raise ProviderError(f'KEY-01: {exc}') from None

    def _provider(self, agent: dict):
        """工牌上的 provider 名字 → 端口实例。

        解析顺序（批 13）：
          1. `SIH_PROVIDER`／`provider_override` 指定的名录项（整局换供应商，不改工牌）；
          2. 工牌自带的 provider 名在名录里；
          3. 老路：`openai-compatible` ＋ 环境变量 `SIH_BASE_URL`／`SIH_API_KEY`。
        钥匙只从**环境变量**读（名录里写的是变量名），不落盘、不进账。
        """
        name = str(agent['provider'])
        wanted = self.provider_override or name
        row = self.providers.get(wanted)
        model = os.environ.get('SIH_MODEL') or str((row or {}).get('model') or '') or agent.get('model', '')
        if row is not None:
            api_key = ''
            if str(row.get('auth') or 'bearer') != 'none':
                api_key = self._provider_key(wanted)
            options = {'base_url': row['base_url'], 'api_key': api_key, 'model': model, 'timeout': int(row.get('timeout_s') or 120), 'max_tokens': int(row['max_tokens']) if row.get('max_tokens') else None, 'wire': str(row.get('wire') or WIRE_OPENAI), 'stream': bool(row.get('stream') or False)}
            cache_key = 'profile|' + canonical_json({'provider': wanted, **options})
            if cache_key not in self._providers:
                self._providers[cache_key] = make_provider(row.get('kind', 'openai-compatible'), **options)
            return self._providers[cache_key]
        options = dict(self.provider_options.get(wanted) or {})
        if not options and wanted != name:
            options = dict(self.provider_options.get(name, {}))
        options.setdefault('model', model)
        if wanted == 'openai-compatible':
            if not options.get('base_url'):
                options['base_url'] = os.environ.get('SIH_BASE_URL', '')
            if not options.get('api_key'):
                options['api_key'] = self._provider_key('openai-compatible')
            if not options.get('base_url'):
                raise ProviderError('SIH_PROVIDER=openai-compatible 但没给地址：设 SIH_BASE_URL 或在 provider_options 里给 base_url（不静默退回剧本演员）')
        key = wanted + '|' + canonical_json(options)
        if key not in self._providers:
            self._providers[key] = make_provider(wanted, **options)
        return self._providers[key]

    def _task_tool_specs(self, st: dict) -> list[dict] | None:
        """本单任务类别声明的外部工具表；None＝没声明（走内置白名单旧路径）。

        `tool_specs` 只影响**发给模型**的工具菜单与 render；工具**执行**仍归
        网关／引擎既有分派（批 29A 不造通用执行器）。
        """
        tc = str(st.get('task_class') or '').strip()
        if not tc:
            return None
        return (self.tasks.get(tc) or {}).get('tool_specs')

    def _artifact_notice(self, s: Session, deadline: int, turn: int, required: list[dict] | None=None) -> str | None:
        """产物截止提醒（批 48 从零到一；批 51 按清单列缺件）——每轮现算。

        清单由调用方给（`_run_agent` 传 `_anchored_artifacts(st)`——件三同锚：
        工单会话按工单 targets 现算，无 targets 回落批 51 任务类别清单）。

        条件：`deadline > 0` 且 `turn + 1 >= deadline`（从该轮起）。

        - 有产物清单（批 51）：按当前工作区现状列出**还缺哪几个**——已有件不列、
          件够大不列、全部齐了返回 None；每轮重算，不存记忆、不复读旧句。
        - 没清单（旧类别）：沿用批 48 语义——本会话还没有任何成功的
          `write_file`／`edit_file`／`present` 时提醒「先落一版」，写过即停。
        """
        if deadline <= 0 or turn + 1 < deadline:
            return None
        required = [r for r in required or [] if isinstance(r, dict) and str(r.get('path') or '').strip()]
        if required:
            short = devices.artifact_shortfalls(s.work, required)
            if not short:
                return None
            parts: list[str] = []
            for row in short:
                rel = row['path']
                if row['reason'] == 'too_small':
                    parts.append(f"{rel}（太小：{row['size']} B < {row['min_bytes']} B）")
                elif row['reason'] == 'missing':
                    parts.append(f'{rel}（缺失）')
                else:
                    parts.append(f'{rel}（不在工作区）')
            return f"已第 {turn + 1} 轮，产物清单还缺 {len(short)} 个：{'、'.join(parts)}。先落最小可运行版本，再迭代；用 write_file 补齐（已有的不必重写），补齐后再 task_done；清单里每件都要真的落在工作区（题面点名 /app/xxx 就写到工作区顶层的 xxx，不要放进 work/ 之类子目录）。"
        for ev in s.ledger.events:
            if ev['type'] == 'tool.returned' and str(ev['payload'].get('tool') or '') in ARTIFACT_TOOLS:
                return None
        return f'已第 {turn + 1} 轮，你还没写过任何产物文件。先落最小可运行版本，再迭代——用 write_file 写一版最小可用产物；分析不产出文件不算交付。'

    def _wo_target_rows(self, st: dict) -> list[dict]:
        """工单包线的目标路径清单（批 51 形：`[{path, min_bytes}]`，门槛 0——
        落位即合格，内容质量归验收命令判）。

        live3 包线执法批的三处共底：present／task_done 对账闸（devices 侧同源
        读账）、包线注入（`_envelope_notice`）、两个提醒的「产物齐」判据
        （`_anchored_artifacts`／`_wrapup_notice`）——同一份现算，与闸同锚。
        判据原料随封口冻结（st["workorder"]＝账上 sealed 事件折叠面），不从
        提示面 parse；targets 非表／空表／含空条目＝空清单（与 _wrapup_notice
        条件①同读法，旧工单不误伤）。
        """
        wo = st.get('workorder') or {}
        schema = wo.get('output_schema') if isinstance(wo, dict) else None
        targets = schema.get('targets') if isinstance(schema, dict) else None
        if not isinstance(targets, list) or not targets:
            return []
        rows = [{'path': str(t), 'min_bytes': 0} for t in targets if str(t or '').strip()]
        return rows if len(rows) == len(targets) else []

    def _anchored_artifacts(self, st: dict) -> list[dict]:
        """产物提醒的锚（件三同锚）：工单会话按工单 targets 现算（闸钉什么，
        提醒就催什么——本批件一让 targets 落位成为硬闸后，提醒与闸同锚）；
        无 targets（无工单／空表旧工单）回落批 51 任务类别清单（原行为不动）。
        """
        return self._wo_target_rows(st) or list(st.get('required_artifacts') or [])

    def _envelope_notice(self, st: dict, agent: dict) -> str | None:
        """工单包线注入（件二配套告知）：交卷口装了 targets⊆交付物硬闸，开工面
        就得让交付方看见同一份判据——目标路径逐行＋验收命令逐条原文＋一句
        「交付物必须落位以下路径，否则交卷会被拒」。

        判据同一份封口冻结（与闸同锚）；随每轮请求注入（批 7 notices 先例——
        请求无跨轮记忆，一次注入下轮就看不见）。无工单／targets 空／本步无
        交付能力面（工牌无 present＋task_done，判据照 _wrapup_notice 条件⑤）／
        工单已作废 → 不注入。
        """
        if not {"present", "task_done"}.issubset(set(agent.get("tools") or [])):
            return None
        if st.get('workorder_voided'):
            return None
        wo = st.get('workorder') or {}
        targets = self._wo_target_rows(st)
        if not targets:
            return None
        lines = ['【工单包线】交付物必须落位以下路径，否则交卷会被拒：']
        lines += [f"- {row['path']}" for row in targets]
        cmds = [str(r.get('cmd') or '').strip() for r in wo.get('accept_cmds') or [] if isinstance(r, dict) and str(r.get('cmd') or '').strip()]
        if cmds:
            lines.append('验收命令（工单封口冻结，交卷判定逐条原样执行）：')
            lines += [f'- {cmd}' for cmd in cmds]
        return '\n'.join(lines)

    def _wrapup_notice(self, s: Session, st: dict, agent: dict, turn: int) -> str | None:
        """催交提醒（live3 现场，2026-11-13）——测试绿＋产物齐就该交卷。

        先例：批 48「产物截止」每轮现算（不存记忆）；批 44「只投一次」按账本判
        已投。病根＝live3 会话 sdd48cbc08d：测试第 24 轮即绿、工单目标产物已齐，
        此后 13 轮只打磨不交卷，第 38 轮 AGT-06 预算熄火——零交付收场。

        条件（全满足才投；起始轮判据住 tasks.toml／plan.toml 的
        `wrapup_nudge_turn`，0＝关，随开档冻结——代码只求值）：
          ① 本会话带工单（workorder.sealed）且 `output_schema.targets` 非空；
          ② targets 各文件已在工作区存在（批 51 同款清单查件，每轮现算）；
          ③ 最近一次 run_tests（`tool.returned`）`passed=true`；
          ④ present／task_done 尚未发生（账本判）；
          ⑤ 本步能力面持有 present＋task_done（催没交卷手的没有意义）；
          ⑥ 第 turn+1 轮 ≥ `wrapup_nudge_turn`；
          ⑦ 本会话还没投过——账上存在带 `wrapup_nudge` 标记的
             `model.requested` 即已投（一次会话恰投一次，重放同答案）。
        """
        start = int(st.get('wrapup_nudge_turn') or 0)
        if start <= 0 or turn + 1 < start:
            return None
        if not {"present", "task_done"}.issubset(set(agent.get("tools") or [])):
            return None
        if st.get('workorder_voided'):
            return None
        required = self._wo_target_rows(st)
        if not required or devices.artifact_shortfalls(s.work, required):
            return None
        tests_passed: bool | None = None
        for ev in s.ledger.events:
            if ev['type'] == 'tool.returned' and ev['payload'].get('tool') == 'run_tests':
                summary = ev['payload'].get('summary') or {}
                tests_passed = bool(summary.get('passed'))
        if not tests_passed:
            return None
        if st.get('presented') or st.get('task_done'):
            return None
        for ev in s.ledger.events:
            if ev['type'] == 'model.requested' and ev['payload'].get(WRAPUP_NUDGE_MARK):
                return None
        return '【催交】测试已绿、工单目标产物已齐，该交卷了。交卷走 present→task_done：先 present(files, note) 声明交付物，再 task_done(summary, validation) 收尾；validation 逐项给真正跑过的验证的 out_hash（run_tests 的 output_sha），或 {label, out_hash}。工单目标之外的改动（如 README）要么撤销、要么在 present 里如实声明，否则对账会被拒。'

    @staticmethod
    def _converge_ratio(agent: dict) -> tuple[int, int] | None:
        """收敛比例（判据住能力面工牌）：缺键／非法即不投（失败关闭，不猜）。"""
        value = agent.get(CONVERGE_RATIO_KEY)
        if value is None:
            return None
        return parse_ratio(value)

    @staticmethod
    def _stall_rounds(agent: dict) -> int:
        """停滞轮数（判据住能力面工牌）：缺键／非法即 0＝不投（失败关闭）。"""
        value = agent.get(STALL_ROUNDS_KEY)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return 0
        return int(value)

    @staticmethod
    def _proposal_count(s: Session, actor: str, step: str) -> int:
        """本步已提的补丁版数（账本现算：tool.invoked 里的 propose_patch）。

        口径与批 12「交卷纪律」同款——同一份账、同一份判据，不另开第二套。
        """
        return sum((1 for ev in s.ledger.events if ev['type'] == 'tool.invoked' and ev['payload'].get('actor') == actor and (ev['payload'].get('step') == step) and (ev['payload'].get('tool') == 'propose_patch')))

    @staticmethod
    def _delivered(s: Session, mark: str) -> bool:
        """这道提醒本会话是否已投过（按账本判：model.requested 带这枚标记）。

        「投递」＝随某轮模型请求发出（提示在 model_call 之前装配，故请求即证据），
        照批 44 先例——不设内存状态，重放账本得同一答案。
        """
        for ev in s.ledger.events:
            if ev['type'] == 'model.requested' and ev['payload'].get(mark):
                return True
        return False

    def _converge_notice(self, s: Session, agent: dict, step: dict, turn: int, budget: int) -> str | None:
        """收敛提醒（轮次预算冗余收口批，2026-11-14）——预算过了三分之二还没
        方案，就该收口交方案了。

        条件（全满足才投；判据住能力面工牌，代码只求值）：
          ① 本步是调查步（step id = investigate）——别的步不催它交方案；
          ② 本步能力面声明了收敛比例（`investigation_converge_ratio`，缺＝不投）；
          ③ 步内预算已用比例达阈值：(turn+1) × 分母 ≥ 分子 × 预算（整数比，不走
             浮点；2/3 × 30 轮＝第 20 轮起）；
          ④ 本步尚无提案产物（账上 tool.invoked 里没有 propose_patch）；
          ⑤ 本会话还没投过——账上带 `converge_nudge` 标记的 model.requested 即已投
             （恰投一次；照 wrapup_nudge 先例，不新增事件型）。
        """
        if str(step.get('id') or '') != INVESTIGATE_STEP:
            return None
        ratio = self._converge_ratio(agent)
        if ratio is None:
            return None
        num, den = ratio
        if budget <= 0 or (turn + 1) * den < num * budget:
            return None
        if self._proposal_count(s, agent['id'], step['id']):
            return None
        if self._delivered(s, CONVERGE_NUDGE_MARK):
            return None
        used = turn + 1
        return f'【收敛】预算已过三分之二，开始收敛：给出你的最佳修复方案。（步内预算已用 {used}/{budget} 轮，本步还没有任何补丁方案；停止继续搜证，直接用 propose_patch 交出你目前最好的方案——不确定的细节留给验收反馈。）'

    def _stall_notice(self, s: Session, agent: dict, step: dict, turn: int) -> str | None:
        """停滞提醒（轮次预算冗余收口批，2026-11-14）——连续几轮没有新证据
        （新文件读取或新搜索模式），就是打转，该停下来落笔或总结。

        条件（全满足才投；判据住能力面工牌，代码只求值）：
          ① 本步能力面声明了停滞轮数（`investigation_stall_rounds`，缺＝不投）
             ——声明即盯，不限调查步（施工步 widening 2026-11-17：mr4 十连读／
             mr9 十三连读同一文件的冻笔都发生在施工步，原触发域只够调查步，
             施工步照样烧穿预算零产出）；
          ② 已经跑满该轮数（turn ≥ 轮数——样本够）；
          ③ 最近 N 轮**每轮都没有新证据**（按账本现算：新证据＝首次读到的文件
             路径／首次用过的搜索模式；重复读同一文件、重复同一模式都不算）；
          ④ 本步尚无提案产物（提了方案＝已出活，不再催）；
          ⑤ 本会话还没投过——账上带 `stall_nudge` 标记的 model.requested 即已投
             （恰投一次；与收敛提醒各自独立，谁先满足谁投，都满足各投一次）。
        """
        rounds = self._stall_rounds(agent)
        if rounds <= 0 or turn < rounds:
            return None
        per_turn = self._turn_evidence(s, agent['id'], step['id'])
        for done in range(turn - rounds, turn):
            if per_turn.get(done):
                return None
        if self._proposal_count(s, agent['id'], step['id']):
            return None
        if self._delivered(s, STALL_NUDGE_MARK):
            return None
        if str(step.get('id') or '') == INVESTIGATE_STEP:
            return f'【停滞】调查似在打转：总结已知发现，给出方案或说明障碍。（连续 {rounds} 轮没有新的文件读取，也没有新的搜索模式——重复的动作不再带新信息。请立刻总结已知发现并给出修复方案；确有障碍就说明卡在何处再收工，不要继续原地打转。）'
        text = f'【停滞】施工似在打转：先落一笔——把已确认的做法写成代码或补丁落盘，再按需查证。（连续 {rounds} 轮没有新的文件读取，也没有新的搜索模式——重复的查看不再带新信息。确有障碍就写明卡在何处；交付宁粗勿空，让验收管线去判。）'
        suggestion = suggest_write_target(*self._read_write_faces(s, agent['id']))
        if suggestion:
            path, count = suggestion
            text += f'\n【建议落笔目标】{path}（本会话已读它 {count} 次、至今未写——现在就对该文件落笔。）'
        return text

    def _progress_ref(self, s: Session, sid: str='') -> float | None:
        """进展参考时刻＝**上一次「新信息」**出现的时刻（批㊷ 第⑦件收紧口径）。

        口径（批㊷ 第⑦件第 2 点）：进展＝**新信息**，不是「有新行落账」——
        ① 新事件型／② 新输出哈希／③ 新文件路径，三型任一即算；**同输出重复
        调用不算进展**（否则「反复跑同一个测试、输出一个字都不变」的幻觉死
        循环会被停滞闸误判成「有进展」而**永不停表**——那正是 18:32 SR 二考
        的真洞：8 车道 35 分钟 0 题收卷、lane1 553 轮／1653 次跑测）。

        另：停滞计时只数「**引擎在跑的这段**里距上一次新信息过去了多久」——
        会话可能昨夜跑过、今晨才续跑，那段时间引擎没在跑，不算「无进展」
        （否则一续跑就误杀长程会话）。账上还没落过事件 → 取接手时刻（刚开局
        不算停滞）。
        """
        key = str(sid or getattr(getattr(s, 'dir', None), 'name', '') or '')
        state = self._stall_since.get(key)
        if not isinstance(state, dict):
            state = {'at': time.time(), 'tracker': liveness.ProgressTracker()}
            self._stall_since[key] = state
        events = list(getattr(getattr(s, 'ledger', None), 'events', None) or [])
        try:
            if state['tracker'].observe(events):
                state['at'] = time.time()
        except Exception:
            pass
        return float(state['at'])

    def _cancel_requested(self) -> bool:
        """取消标记在场？（各层循环头查——在场即优雅中止，**绝不硬杀**。）

        路径现读探活册 `[cancel].cancel_marker`（相对仓根）；SIGTERM handler
        落**同一路径语义**的取消请求（见 `liveness.install_cancel_signal_handler`）。
        """
        try:
            return bool(liveness.cancel_requested())
        except Exception:
            return False

    def _abort_cancelled(self, s: Session) -> None:
        """外部取消在引擎侧落终局（`task.failed`）——理由点名取消标记路径。"""
        try:
            marker = str(liveness.cancel_marker_path())
        except Exception:
            marker = ''
        s.ledger.append('task.failed', {'rule': LIV_CANCEL_RULE, 'reason': f"外部取消：取消标记在场（{marker or '路径读不出'}）——优雅中止（不硬杀）", 'reason_code': 'real'})

    def _round_guard_request(self) -> dict | None:
        """问一次跑批层装来的「交卷请求」钩子（**模型轮边界**问一次）。

        钩子不在场（＝没装）＝None——**旧路径逐字节不变**（引擎缺省不带任何
        墙钟数值、不私设判据）。钩子抛异常＝当作「没请求」（不猜、不炸：
        防故障机制不许自己把跑批带崩）。

        返回 None＝继续跑；返回 dict＝**交卷请求**（载荷由调用方给：`rule`／
        `reason`／…）。
        """
        guard = getattr(self, 'round_guard', None)
        if guard is None:
            return None
        try:
            out = guard()
        except Exception:
            return None
        return out if isinstance(out, dict) and out else None

    def _abort_submitted(self, s: Session, request: dict) -> None:
        """「交卷请求」在引擎侧落终局（`task.failed`）——载荷由调用方给。

        走**既有**中止语义（`task.failed` → fold 见 `done=failed` → 调用方照
        既有终局路径走 `exec.audited`）：不新造事件型、**不新造取消类别**。
        交卷口径（判卷、成绩行归类、wall 记账）全在跑批层——引擎只负责
        「到这里为止，收工」。
        """
        payload = dict(request)
        payload.setdefault('reason_code', 'real')
        s.ledger.append('task.failed', payload)

    def _nonconv_hash_now(self, st: dict, agent: dict) -> str:
        """当前那一段连续同结果的输出哈希（投递标记带它——换结果即重置）。"""
        history = st.get('history', {}).get(agent['id'], [])
        _, digest, _ = self._nonconv_repeat(history)
        return digest

    def _run_tests_hash_now(self, s: Session) -> str:
        """账上 run_tests 当前那段连续同结果的哈希（催交补一条的投递标记）。"""
        _, digest = self._run_tests_repeat(s)
        return digest

    def _wrapup_stuck_notice(self, s: Session, st: dict, agent: dict, turn: int) -> str | None:
        """催交**补一条**（批㊷ 第⑦件第 3 点）——测试卡住不绿时也要催交。

        判据：run_tests 连续 `wrapup_after` 次结果**不变**且**仍失败**
        （阈值现读探活册 `[nonconvergence].wrapup_after`）→ 投一条催交。
        与既有「测试已绿才催」那条**各投各的**（投递标记各带各的）。
        """
        try:
            wrap_after = int(liveness.nc_wrapup_after())
        except Exception:
            return None
        if wrap_after <= 0:
            return None
        repeat, digest = self._run_tests_repeat(s)
        if repeat < wrap_after or not digest:
            return None
        if self._wrapup_stuck_delivered(s, digest):
            return None
        return '【催交·卡在测试】同一个测试已经连续 ' + str(repeat) + ' 次返回一模一样的失败结果（输出哈希 ' + digest[:12] + '）——再跑一遍不会变好：要么换修法，要么如实交卷说清卡在哪一步（present→task_done 照走，validation 如实给）。'

    def _run_tests_repeat(self, s: Session) -> tuple[int, str]:
        """账上 run_tests 的**尾部连续同结果**次数与那枚哈希（批㊷ 第⑦件）。

        口径：`tool.returned` 里 tool=="run_tests" 的条目按序看**尾部连续段**
        （`out_hash` 相同才算同结果）——中途变过一次即归零。
        """
        try:
            tools = liveness.nc_tools()
            submits = liveness.nc_nonconv_submit_tools()
        except Exception:
            return (0, '')
        if not tools:
            return (0, '')
        names = {str(t) for t in tools}
        names |= {str(t) for t in submits}
        rows = [ev for ev in s.ledger.events if ev.get('type') == 'tool.returned' and str((ev.get('payload') or {}).get('tool') or '') in names]
        count, digest, _tool = liveness.repeat_run([{'tool': (ev.get('payload') or {}).get('tool'), 'out_hash': (ev.get('payload') or {}).get('out_hash')} for ev in rows], tools, submits)
        return (count, digest)

    def _wrapup_stuck_delivered(self, s: Session, digest: str) -> bool:
        """这条「卡在测试」的催交**投过**没有？（账本判——带哈希，换结果即重置）"""
        if not digest:
            return False
        for ev in s.ledger.events:
            if ev.get('type') != 'model.requested':
                continue
            payload = ev.get('payload') or {}
            if payload.get('nonconv_wrapup') and str(payload.get(NONCONV_HASH_MARK) or '') == digest:
                return True
        return False

    def _nonconv_repeat(self, history) -> tuple[int, str, str]:
        """本步工具历史里「同一工具连续同输出哈希」的次数／哈希／工具名。

        口径（批㊷ 第⑦件）：只看**尾部连续段**——中途输出变过一次，计数即归零
        （「输出一变即重置」）。工具名集合现读探活册 `[nonconvergence].tools`。

        **批87补五**：**非监测工具不参与计数、也不打断**目标序列（病根：
        smoke11 实测 1252 同一失败 out_hash 连续 **131 次**仍不收口——工人每轮
        夹一个 `report_verdict`／`read_file` 就把连续段打断）；**真实交付**
        （`task_done`／`present`，现读册子）仍断段（与绿色计数同源）。
        """
        try:
            tools = liveness.nc_tools()
            submits = liveness.nc_nonconv_submit_tools()
        except Exception:
            return (0, '', '')
        return liveness.repeat_run(history, tools, submits)

    def _nonconv_nudged(self, s: Session, digest: str) -> bool:
        """这枚哈希的强提醒**投过**没有？（账本判——照 stall_nudge 先例）

        「输出一变即重置」：投递标记带那枚哈希，换了哈希就当没投过（不占旧
        额度）；同一枚哈希只投一次。
        """
        if not digest:
            return False
        for ev in s.ledger.events:
            if ev.get('type') != 'model.requested':
                continue
            payload = ev.get('payload') or {}
            if payload.get(NONCONV_NUDGE_MARK) and str(payload.get(NONCONV_HASH_MARK) or '') == digest:
                return True
        return False

    def _nonconv_notice(self, s: Session, st: dict, agent: dict) -> str | None:
        """重复同结果的**强提醒**（批㊷ 第⑦件第 1 点前半段）。

        判据：同一工具连续 N 次输出哈希不变（N 现读探活册
        `[nonconvergence].nudge_after`）→ 投一条「必须换路或交卷」的强提醒。
        提醒**不是判死**——照旧跑；再不变 M 次才收口（见 `_check_nonconvergence`）。

        投递标记带**那枚哈希**——输出变一次即算换路（重置），不占旧额度。
        """
        try:
            threshold = int(liveness.nc_nudge_after())
        except Exception:
            return None
        if threshold <= 0:
            return None
        history = st.get('history', {}).get(agent['id'], [])
        count, digest, tool_name = self._nonconv_repeat(history)
        if count < threshold or not digest:
            self._probe_record({'gate': 'nonconv_nudge', 'count': count, 'digest': digest[:12], 'threshold': threshold, 'hit': False, 'miss': 'count_below_nudge'})
            return None
        if self._nonconv_nudged(s, digest):
            self._probe_record({'gate': 'nonconv_nudge', 'count': count, 'digest': digest[:12], 'threshold': threshold, 'hit': False, 'miss': 'already_delivered'})
            return None
        self._probe_record({'gate': 'nonconv_nudge', 'count': count, 'digest': digest[:12], 'threshold': threshold, 'hit': True, 'miss': ''})
        return f'【不收敛·强提醒】{tool_name} 已经连续 {count} 次返回**一模一样的结果**（输出哈希 {digest[:12]}）——再重复下去不会变好：必须换路（换假设／换修法／换验证口径）或者直接交卷说清卡在哪；不许再原地重复同一次调用。'
    NONCONV_PROBE_MARK = 'nonconv_probe'
    NONCONV_PROBE_ENV = 'SIH_NONCONV_PROBE'

    def _probe_record(self, row: dict) -> None:
        """闸判定仪表：每次判定落一行探针（**只读账纯函数**——不改任何闸行为）。

        探针行挂下一枚 model.requested 载荷（`nonconv_probe` 键——照 stall_nudge
        先例，不新增事件型）：输入状态（计数／哈希／锚）＋判据命中与否＋未命中
        原因。批68 §5.3 的谜（册面达标却未开火、107 会话只开火 1 次）已由离线
        回放答（_sup-b61/nonconv-replay/report.md）；**缺省关**（env 不设＝本函数
        零操作——账面字节零变化），开探的批设 SIH_NONCONV_PROBE=1。
        """
        if os.environ.get(self.NONCONV_PROBE_ENV, '') != '1':
            return
        rows = getattr(self, '_nonconv_probe_pending', None)
        if rows is None:
            rows = []
            self._nonconv_probe_pending = rows
        rows.append(row)

    def _probe_take(self) -> dict:
        """取走待挂的探针行（随下一枚 model.requested 落账；空＝不挂键）。"""
        rows = getattr(self, '_nonconv_probe_pending', None)
        if not rows:
            return {}
        self._nonconv_probe_pending = []
        return {self.NONCONV_PROBE_MARK: rows}

    def _green_streak(self, st: dict, agent: dict) -> tuple[int, str]:
        """尾部连续「全绿且没交卷」的跑测次数 ＋ 本段锚（首枚全绿的输出哈希）。

        口径（批㊻ 第①件）：**不依赖「同输出」**——全绿本身就是可辨识状态；
        全绿状态一变（不再全绿）或交卷即归零（判据住探活册
        `[nonconvergence].green_stall_*`；工具名集合照第⑦件那份）。

        **批87**：判「全绿」用**注册目标**口径（目标真实执行且全过 ⇒ 算全绿）——
        不许因一个与目标无关的 `acceptance_green`／`narrowed` 标志让会话永远
        跑测（smoke8 1252 真工件：目标节点已 PASSED，会话却 380 轮反复跑测
        不能自然收卷）。没注册目标的旧会话 ⇒ 照旧口径（逐字节不变）。
        """
        try:
            tools = liveness.nc_tools()
            submits = liveness.nc_green_submit_tools()
        except Exception:
            return (0, '')
        history = st.get('history', {}).get(agent['id'], [])
        targets = self._verify_target_ids(None, st)
        if not targets:
            return liveness.green_stall_streak(history, tools, submits)
        return liveness.green_stall_streak(history, tools, submits, green_judge=lambda res: self._green_by_target(res, targets))

    def _green_by_target(self, result, targets) -> bool:
        """这次跑测**算不算验收全绿**（批87；注册目标口径；零 LLM、零阈值）。

        口径：目标**真实执行且全过** ⇒ 算全绿（会话可按注册判据收口）；
        目标**缺证**（deselected／not_found／未执行）⇒ **不算全绿**
        （不得以可见套件绿放行——smoke8 905 真工件：镜面渲「失败 0 项」）。
        目标**真跑过且真败** ⇒ 不算全绿（照旧）。
        """
        obs = convmod.observe(result, targets=targets)
        if obs['face'] == 'green':
            return True
        if obs['face'] == 'gap':
            return False
        return False

    def _green_stall_delivered(self, s: Session, anchor: str) -> bool:
        """这条「验收全绿·强催交」在**本段**投过没有？（账本判——带段锚）

        段锚＝本段最早那枚全绿的输出哈希；换了段（＝全绿状态断过）＝换了局面，
        不占旧额度（照第⑦件的哈希锚先例）。
        """
        if not anchor:
            return False
        for ev in s.ledger.events:
            if ev.get('type') != 'model.requested':
                continue
            payload = ev.get('payload') or {}
            if payload.get(GREEN_STALL_NUDGE_MARK) and str(payload.get(GREEN_STALL_ANCHOR_MARK) or '') == anchor:
                return True
        return False

    def _green_stall_notice(self, s: Session, st: dict, agent: dict) -> str | None:
        """「验收全绿不交卷」的**强催交**（批㊻ 第①件第 1 点）。

        判据：连续 N 次「全绿且没交卷」（N 现读探活册
        `[nonconvergence].green_stall_nudge`）→ 投一条「验收已全绿，立即交卷」。
        提醒**不是判死**——照旧跑；再连续 M 次仍不交卷才收口（见
        `_check_green_stall`）。与第⑦件的强提醒**各投各的**（标记各带各的）。
        """
        try:
            threshold = int(liveness.nc_green_nudge_after())
        except Exception:
            return None
        if threshold <= 0:
            return None
        count, anchor = self._green_streak(st, agent)
        if count < threshold or not anchor:
            self._probe_record({'gate': 'green_stall_nudge', 'count': count, 'anchor': anchor[:12], 'threshold': threshold, 'hit': False, 'miss': 'count_below_nudge'})
            return None
        if self._green_stall_delivered(s, anchor):
            self._probe_record({'gate': 'green_stall_nudge', 'count': count, 'anchor': anchor[:12], 'threshold': threshold, 'hit': False, 'miss': 'already_delivered'})
            return None
        self._probe_record({'gate': 'green_stall_nudge', 'count': count, 'anchor': anchor[:12], 'threshold': threshold, 'hit': True, 'miss': ''})
        return f'【验收全绿·强催交】验收节点已经**全绿**了（连续 {count} 次跑测全过），而你还在继续跑测试／没有交卷——**立即交卷**：present／task_done（或 report_verdict）如实交出当前补丁与结论，不许再原地重复跑测。'

    def _check_green_stall(self, s: Session, st: dict, agent: dict) -> bool:
        """验收全绿却一直不交卷 → **强制收口判卷**（批㊻ 第①件第 2 点）。

        判据：强催交**已投过**之后，再连续 M 次「全绿且没交卷」
        （M 现读探活册 `[nonconvergence].green_stall_close`）→ 收口：
        按**机器故障同款终态**落 `task.failed`（确定性收口、理由写明
        「验收全绿不交卷，强制收口」），但**计 judged 计分**——终态 fail ＋
        跑批层把 `failure_class` 落成「真判」那一类（进验收失败分母）；
        口径住探活册 `[nonconvergence].green_stall_count_as_judged`。

        返回 True＝已收口（调用方照既有终局路径返回——不留 aborted 空账）。
        """
        try:
            nudge_after = int(liveness.nc_green_nudge_after())
            extra = int(liveness.nc_green_close_after())
            counted = bool(liveness.nc_green_count_as_judged())
        except Exception:
            return False
        if nudge_after <= 0 or extra <= 0:
            return False
        count, anchor = self._green_streak(st, agent)
        if not anchor or count < nudge_after + extra:
            self._probe_record({'gate': 'green_stall_close', 'count': count, 'anchor': anchor[:12], 'threshold': nudge_after + extra, 'hit': False, 'miss': 'count_below_close'})
            return False
        if not self._green_stall_delivered(s, anchor):
            self._probe_record({'gate': 'green_stall_close', 'count': count, 'anchor': anchor[:12], 'threshold': nudge_after + extra, 'hit': False, 'miss': 'notice_not_delivered'})
            return False
        self._probe_record({'gate': 'green_stall_close', 'count': count, 'anchor': anchor[:12], 'threshold': nudge_after + extra, 'hit': True, 'miss': ''})
        reason = f'rule={GREEN_STALL_RULE}：验收全绿不交卷，强制收口（验收节点已连续 {count} 次全绿、仍未交卷；强催交已投{nudge_after} 次）——强制收口判卷：收当前补丁走判卷'
        s.ledger.append('task.failed', {'rule': GREEN_STALL_RULE, 'reason': reason, 'reason_code': 'real', 'green_count': count, 'count_as_judged': counted})
        return True

    def _check_nonconvergence(self, s: Session, st: dict, agent: dict, history: list) -> bool:
        """重复同结果 → **收口**（批㊷ 第⑦件第 1 点后半段）。

        判据：同一工具连续 N 次输出哈希不变（**强提醒已投过**）后再连续 M 次
        仍不变 → 收口：按**机器故障同款终态**落 `task.failed`（确定性收口、
        理由写明「验收不收敛：同结果重复 X 次」），但**计 judged 计分**——
        终态 fail ＋ 跑批层把 `failure_class` 落成「真判」那一类（进验收失败
        分母）；口径住探活册 `[nonconvergence].count_as_judged`。

        返回 True＝已收口（调用方照既有终局路径返回——不留 aborted 空账）。
        """
        try:
            threshold = int(liveness.nc_nudge_after())
            extra = int(liveness.nc_close_after())
            counted = bool(liveness.nc_count_as_judged())
            tools = liveness.nc_tools()
        except Exception:
            return False
        if threshold <= 0 or extra <= 0:
            return False
        count, digest, tool_name = liveness.repeat_run(history, tools)
        if not digest or count < threshold + extra:
            self._probe_record({'gate': 'nonconv_close', 'count': count, 'digest': digest[:12], 'threshold': threshold + extra, 'hit': False, 'miss': 'count_below_close'})
            return False
        if not self._nonconv_nudged(s, digest):
            self._probe_record({'gate': 'nonconv_close', 'count': count, 'digest': digest[:12], 'threshold': threshold + extra, 'hit': False, 'miss': 'notice_not_delivered'})
            return False
        self._probe_record({'gate': 'nonconv_close', 'count': count, 'digest': digest[:12], 'threshold': threshold + extra, 'hit': True, 'miss': ''})
        reason = f'验收不收敛：同结果重复 {count} 次（{tool_name} 连续返回一模一样的输出，输出哈希 {digest[:12]}）——必须换路或交卷'
        s.ledger.append('task.failed', {'rule': NONCONV_RULE, 'reason': reason, 'reason_code': 'real', 'tool': tool_name, 'out_hash': digest, 'repeat_count': count, 'count_as_judged': counted})
        return True

    def _conv_traj(self, s: Session, st: dict, agent: dict) -> dict:
        """账本面 → F 轨迹（有效观测逐条＋gap/green 另账——convergence.trajectory）。"""
        history = st.get('history', {}).get(agent['id'], [])
        return convmod.trajectory(history)

    def _conv_archive_best(self, s: Session, st: dict, agent: dict) -> None:
        """|F| 新低 → 存档 best 候选（护栏：候选必带 run_tests 证据的 diff）。

        候选清单存进程内存（本会话键下）；每次新低同时把候选整包写进工件仓
        ——ref 在 `_conv_state_marks` 随下一枚 model.requested 落账（重启后
        runner 从账上 ref 现读，不靠内存）。抽 diff 失败＝跳过存档（不造空
        diff——如实，无半成品候选）。
        """
        if not liveness.conv_enabled():
            return
        history = st.get('history', {}).get(agent['id'], [])
        runs = [r for r in history or [] if isinstance(r, dict) and str(r.get('tool') or '') in set(liveness.nc_tools())]
        key = str(getattr(s, 'dir', ''))
        seen = int(self._conv_seen_rows.get(key, 0))
        if len(runs) <= seen:
            return
        self._conv_seen_rows[key] = len(runs)
        targets = self._verify_target_ids(s, st)
        obs = convmod.observe(runs[-1].get('result') if runs else None, targets=targets)
        if obs['face'] == 'gap':
            return
        cands = self._conv_best.get(key, [])
        min_fail = min((int(c.get('n_fail') or 0) for c in cands), default=None)
        n_fail = len(obs.get('f') or frozenset())
        if min_fail is not None and n_fail >= min_fail:
            return
        counts = self._run_test_counts(runs[-1].get('result'))
        diff_text, _err = convmod.workspace_diff(s.work, str(st.get('base_commit') or ''))
        if not diff_text.strip():
            return
        _, cand = convmod.archive_on_new_low(cands, {'face': obs['face'], 'f': obs.get('f') or frozenset()}, diff_text, counts.get('passed', 0), counts.get('failed', 0), guarded_files=self._guarded_test_files(s, st))
        if cand is not None:
            self._conv_best[key] = cands + [cand]
            cand['ref'] = s.artifacts.put({'kind': 'conv_best_snapshot', 'diff': cand.get('diff', ''), 'f': cand.get('f', []), 'n_pass': cand.get('n_pass', 0), 'n_fail': cand.get('n_fail', 0), 'base_kind': convmod.BASE_RELATIVE, 'base': str(st.get('base_commit') or '')})

    def _verify_target_ids(self, s: Session, st: dict) -> list[str]:
        """本单的**注册验证目标 id 清单**（批87；机械、零猜）。

        两源并集（都机械）：
          * 开档冻结的 `verify_targets`（卷面注册面给的验收目标 id）；
          * 本单**测试选择器**（`st["test_selector"]`——开档冻结的验收面选择器
            就是注册目标本身：smoke8 905 的 `test/api/simple_test.py::
            test__api__fix_string`、1252 的 `tests/test_utils.py::
            test_from_iso_datetime[timezone1-False]`）。

        旧会话没这两键 ⇒ **空表**（没有注册目标就没有「目标缺证」这回事，
        行为逐字节不变）。
        """
        out: list[str] = []
        raw = st.get('verify_targets')
        if isinstance(raw, (list, tuple)):
            for item in raw:
                tid = str(item.get('id') if isinstance(item, dict) else item).strip()
                if tid:
                    out.append(tid)
        selector = str(st.get('test_selector') or '').strip()
        if selector:
            out.append(selector)
        seen: set[str] = set()
        uniq: list[str] = []
        for tid in out:
            if tid not in seen:
                seen.add(tid)
                uniq.append(tid)
        return uniq

    def _guarded_test_files(self, s: Session, st: dict) -> set[str]:
        """本单的**验证目标测试文件集**（机械判定；假绿护栏的判据面）。

        两源并集（都机械、都不猜）：
          ① 卷面显式注入的验证目标（`st["verify_target_files"]`——由 create 面
             传入；考场机接线候同步批——本批考场机零动作）；
          ② 本会话**观测到的失败测试**所属文件（账本现算——会话要过的正是这些
             测试：F2P 族与卷面验证目标同族）。
        触碰其中任一文件 ⇒ 该候选的 run_tests 证据不作参选依据（假绿护栏）。
        """
        out = {str(x) for x in st.get('verify_target_files') or [] if str(x)}
        for row in self._mirror_timeline(s, st):
            if row.get('kind') == mirrormod.ROW_RUN:
                out |= convmod.target_files(row.get('f') or [])
        return out

    def _run_test_counts(self, result) -> dict:
        """失败面观测的通过数／失败数（counts 行交叉读数——选优判据的输入）。"""
        counts = {'passed': 0, 'failed': 0}
        mod = convmod._failure_set_mod()
        if not isinstance(result, dict) or mod is None:
            return counts
        text = '\n'.join((str(part) for part in (result.get('summary'), result.get('failure_excerpt')) if part))
        cc = mod.counts_console(text)
        if cc.get('passed') is not None:
            counts['passed'] = int(cc['passed'])
        if cc.get('failed') is not None:
            counts['failed'] = int(cc['failed'])
        return counts

    def _conv_delivered(self, s: Session, anchor: str) -> bool:
        """这枚锚的缓刑提醒**投过**没有？（账本判——照 stall_nudge 先例）"""
        if not anchor:
            return False
        for ev in s.ledger.events:
            if ev.get('type') != 'model.requested':
                continue
            payload = ev.get('payload') or {}
            if payload.get(CONV_PROBATION_MARK) and str(payload.get(CONV_ANCHOR_MARK) or '') == anchor:
                return True
        return False

    def _conv_notice(self, s: Session, st: dict, agent: dict) -> str | None:
        """缓刑级提醒（CONV-03；照 OpenHands 先提醒后停机两级的第一级）。

        判据：窗口（连续零 progress 的失败面观测数）≥ W_min（数值现读探活册
        [convergence]，0＝闸休眠）→ 投一条「失败集 X 轮未缩小，换路或交卷」。
        提醒**不是判死**——照旧跑；再涨 W_min 才收口（`_check_convergence`）。
        """
        try:
            w_min = int(liveness.conv_w_min())
        except Exception:
            return None
        if w_min <= 0 or not liveness.conv_enabled():
            return None
        traj = self._conv_traj(s, st, agent)
        window, anchor, _total = convmod.stall_window(traj)
        if window < w_min or not anchor:
            return None
        if self._conv_delivered(s, anchor):
            return None
        return f'【缠斗·缓刑】失败测试集已经 {window} 次跑测没有任何缩小（无一次红转绿）——再重复下去不会变好：必须换路（换假设／换修法／换验证口径）或者如实交卷说清卡在哪一步。'

    def _check_convergence(self, s: Session, st: dict, agent: dict) -> bool:
        """强制收卷级（CONV-03；缓刑投出后再涨 W_min 零 progress）→ 收 best 判卷。

        收口**归 LIV-05 既有路径**（`task.failed` 落账、计 judged、不留 aborted
        空账——不新增闭集值）；收卷对象＝**best 快照**（|F| 新低存档、分层选优，
        护栏：没跑过测试的 diff 无资格参选）——防「跑得久的答案被丢」（978 型）。
        返回 True＝已收口（调用方照既有终局路径返回）。
        """
        try:
            w_min = int(liveness.conv_w_min())
            counted = bool(liveness.conv_count_as_judged())
        except Exception:
            return False
        if w_min <= 0 or not liveness.conv_enabled():
            return False
        traj = self._conv_traj(s, st, agent)
        window, anchor, _total = convmod.stall_window(traj)
        if not anchor or window < w_min * liveness.conv_close_window_mult():
            return False
        if not self._conv_delivered(s, anchor):
            return False
        best = convmod.select_best(self._conv_best.get(str(getattr(s, 'dir', ''))))
        best_note = f"best 快照在案（|F|={(best.get('n_fail') if best else '∅')}，ref={str(best.get('ref') or '')[:12]})" if best else '无 best 快照在案（本会话无失败面新低存档——收当前态）'
        reason = f'rule={convmod.CONV_RULE}：会话缠斗——失败集 {window} 次跑测未缩小（缓刑已投、其后又涨 W_min 零 progress），强制收卷：收 best 快照走判卷（{best_note}）'
        s.ledger.append('task.failed', {'rule': convmod.CONV_RULE, 'reason': reason, 'reason_code': 'real', 'window': window, 'anchor': anchor, 'best_ref': str(best.get('ref') or '') if best else '', 'count_as_judged': counted})
        return True

    def _conv_state_marks(self, s: Session, st: dict, agent: dict) -> dict:
        """F 轨迹状态的**规范序列化**（挂 model.requested 载荷——不新增事件型）。

        {"window", "anchor", "best_ref", "best_n"}——park 重开（批61 件5）与
        诊断回放从这里读上轮遗产。w_min=0 只休眠强制收卷闸；一旦已有 best，
        仍须把 ref 落账，否则 park 重开只能空继承。没有 best 时保持空表，
        旧形状载荷零变化。
        """
        if not liveness.conv_enabled():
            return {}
        traj = self._conv_traj(s, st, agent)
        window, anchor, _total = convmod.stall_window(traj)
        best = convmod.select_best(self._conv_best.get(str(getattr(s, 'dir', ''))))
        try:
            w_min = int(liveness.conv_w_min())
        except Exception:
            return {}
        if w_min <= 0 and best is None:
            return {}
        return {CONV_STATE_MARK: {'window': window, 'anchor': anchor, 'best_ref': str(best.get('ref') or '') if best else '', 'best_n': int(best.get('n_fail') or 0) if best else None, 'greens': int(traj.get('greens') or 0), 'gaps': int(traj.get('gaps') or 0)}}

    @staticmethod
    def _mirror_policy() -> dict:
        """进步镜的相判定判据段（住法册 [progress_mirror] 段；读不出＝空表，不猜）。

        落地编辑的工具名闭集（`land_tools`）也在这一段里——代码零私设工具名
        （照跑测工具集从 liveness-policy 现读的同款口径）。法册读不出时**不猜**：
        本镜面按「无落地编辑」算（相判定退到步语义一面），而装配面另有 fail-closed
        闸（注册表拒载 ⇒ CTX-02 任务判红），不会静默放行。
        """
        try:
            return ctxmod.registry().get('progress_mirror') or {}
        except Exception:
            return {}

    def _mirror_timeline(self, s: Session, st: dict) -> list[dict]:
        """会话账 → 镜面时间线（行序即事实序；纯机械折算）。

        三种行（镜面认的三型，代码零私设事件型）：
          * run     —— 一次跑测观测（face／n／digest／F 集；**F 求值走 CONV 册
                       同一份求值器** convergence.observe——零第二事实面）；
          * edit    —— 一次**已落地**的编辑（path／新内容指纹）；
          * propose —— 一次提案（path／新内容指纹／diff 指纹——未必落地）。

        工具结果**从会话状态面取**（st["history"] 已由 fold 折好，含 result
        正文）——本件不重读物件库：每轮重读会把长会话的读盘放大成 O(n²)。
        """
        events = list(getattr(getattr(s, 'ledger', None), 'events', None) or [])
        targets = self._verify_target_ids(s, st)
        results: dict[str, dict] = {}
        for rows in (st.get('history') or {}).values():
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                out_hash = str(row.get('out_hash') or '')
                if not out_hash:
                    continue
                res = row.get('result')
                results[out_hash] = res if isinstance(res, dict) else {}
        conv_tools = set(liveness.convergence().get('tools') or []) or set(liveness.nc_tools())
        land_tools = {str(x) for x in self._mirror_policy().get('land_tools') or [] if str(x)}
        _, probe_run_tool = liveness.probe_tools()
        rows: list[dict] = []
        for ev in events:
            etype = str(ev.get('type') or '')
            payload = ev.get('payload') or {}
            if etype == 'tool.returned':
                tool = str(payload.get('tool') or '')
                result = results.get(str(payload.get('out_hash') or ''), {})
                if tool in conv_tools:
                    obs = convmod.observe(result, targets=targets)
                    rows.append({'kind': mirrormod.ROW_RUN, 'face': obs['face'], 'n': obs['n'], 'digest': obs['digest'], 'f': sorted(obs['f'] or [])})
                elif probe_run_tool and tool == probe_run_tool:
                    rows.append({'kind': mirrormod.ROW_PROBE, 'outcome': str(result.get('outcome') or ''), 'n_total': int(result.get('n_total') or 0), 'n_failed': int(result.get('n_failed') or 0), 'f': [str(x) for x in result.get('failure_targets') or []]})
                elif tool in land_tools:
                    path = str(result.get('path') or '')
                    if path and result.get('applied') is not False:
                        rows.append({'kind': mirrormod.ROW_EDIT, 'path': path, 'sha': str(result.get('new_sha') or '')})
            elif etype == 'proposal.created':
                rows.append({'kind': mirrormod.ROW_PROPOSE, 'path': str(payload.get('path') or ''), 'sha': str(payload.get('new_sha') or ''), 'diff_sha': str(payload.get('diff_sha') or '')})
        return rows

    def _mirror_budget(self, s: Session, agent: dict) -> dict:
        """预算镜像的机械事实：模型调用数／token 已耗／墙钟已耗。

        全部现读会话账（调用数与 token）或盘上事实（墙钟）；读不出的项**不端**
        （缺项就是不缺，不填 0 冒充读数——「已耗 0」与「没这项」不是一回事）。
        """
        events = list(getattr(getattr(s, 'ledger', None), 'events', None) or [])
        calls = 0
        tokens_in = 0
        tokens_out = 0
        for ev in events:
            etype = str(ev.get('type') or '')
            payload = ev.get('payload') or {}
            if etype == 'model.requested':
                calls += 1
                tokens_in += int(payload.get('input_tokens') or 0)
            elif etype == 'model.responded':
                tokens_out += int(payload.get('tokens') or 0)
        budget = agent.get('budget') or {}
        out: dict = {'calls': calls}
        if tokens_in or tokens_out:
            out['tokens_in'] = tokens_in
            out['tokens_out'] = tokens_out
        cap = int(budget.get('tokens') or 0)
        if cap > 0:
            out['tokens_cap'] = cap
        ccap = int(budget.get('calls') or 0)
        if ccap > 0:
            out['calls_cap'] = ccap
        wall = self._session_wall_s(s)
        if wall is not None:
            out['wall_s'] = wall
        last_at = _last_event_at(s)
        if last_at is not None:
            out['since_last_event_s'] = round(max(0.0, time.time() - last_at), 1)
        return out

    def _session_wall_s(self, s: Session, now: float | None=None) -> float | None:
        """会话墙钟已耗（秒）——自会话目录创建起（机械事实；读不出＝不端）。

        账本事件**无时间戳**（ledger.py 明写「无时间戳、无随机」——同输入重放同
        字节），故墙钟取盘上事实：会话目录的创建时刻（st_birthtime；无则退
        st_ctime）。读不出＝返回 None（**不端 0**——「已耗 0 秒」是谎话）。
        """
        try:
            st = Path(s.dir).stat()
        except OSError:
            return None
        born = getattr(st, 'st_birthtime', None)
        if born is None:
            born = st.st_ctime
        try:
            return round(max(0.0, float((now if now is not None else time.time()) - float(born))), 1)
        except (TypeError, ValueError):
            return None

    def _progress_mirror(self, s: Session, st: dict, agent: dict, step: dict, directives=None, starve: dict | None=None) -> dict | None:
        """账本事实 → 进步镜载荷（机械现算；判卷零 LLM；相判定零新阈值）。

        **判官路径撤除**（用户 2026-11-29）：引擎不预测「这会话会不会进步」——
        一切预测式判据对某模型×任务×时代分布过拟合。引擎的正途是把**事实**
        如实端上去，让模型自己判。故本函数只折账，不下判断。

        没有可端的事实（开局第一轮：零跑测、零编辑、零提案、零调用）＝**不出节**
        （空镜面不占预算，也不改现网装配字节）。**例外（批82）**：有在场的指令
        或**断粮在开**时**必须出节**——指令行住在镜面块内（镜面块不在＝指令丢）。
        """
        policy = ctxmod.registry().get('progress_mirror') or {}
        rows = self._mirror_timeline(s, st)
        budget = self._mirror_budget(s, agent)
        starving = bool((starve or {}).get('active'))
        if not rows and (not budget.get('calls')) and (not directives) and (not starving):
            return None
        try:
            probe_spec = liveness.probe_channel() or {}
        except Exception:
            probe_spec = {}
        if probe_spec.get('report_cap') is not None:
            policy = dict(policy)
            policy['probe_cap'] = int(probe_spec.get('report_cap') or 0)
        return mirrormod.fold_mirror(rows, str((step or {}).get('id') or ''), budget, policy, directives=directives, starve=starve)

    def progress_ref(self, s: Session) -> float | None:
        """本会话「上一次**新信息**」的时刻（跑批层共用同一口径——批㊷ 第⑦件）。

        跑批侧的工位层／整题层停滞闸要判「连续无进展」，口径必须与引擎侧
        **同一份**（否则两层各判各的，一边说没进展一边说有进展）。
        """
        return self._progress_ref(s, getattr(getattr(s, 'dir', None), 'name', '') or '')

    def _mirror_directive_policy(self) -> dict:
        """状态条件指令的判据与文案（住探活册 [mirror_directive] 段）。

        段缺＝三条指令一条也不投（照 [convergence] 先例：缺段＝闸休眠，不猜）；
        段在而键缺／越型＝读册器 fail-closed 抛错（错判据不许投指令）——
        本方法**不吞异常**（不跳过不默认）。
        """
        return liveness.mirror_directive()

    @staticmethod
    def _f_streak(rows) -> tuple[int, str]:
        """当前失败面连续不变的观测数与其指纹（收集崩不入序——照 CONV 口径）。

        连续不变＝相邻两次观测的失败面指纹相同（指纹即失败集摘要，故等价于
        |F| 不变）。返回 (streak, digest)：streak＝当前这一串相同指纹的长度
        （一次观测＝1）。
        """
        streak = 0
        last = None
        digest = ''
        for row in rows or []:
            if not isinstance(row, dict) or row.get('kind') != mirrormod.ROW_RUN:
                continue
            if str(row.get('face') or '') == 'gap':
                continue
            digest = str(row.get('digest') or '')
            streak = streak + 1 if last is not None and digest == last else 1
            last = digest
        return (streak, digest)

    def _mirror_directive_state(self, s: Session, st: dict, agent: dict, step: dict, turn: int) -> dict:
        """账本事实 → 指令判据用的机械状态（零 LLM、零预测）。

        * phase   —— 相判定（走镜面**同一份**相判定：步语义＋落地编辑事实）；
        * landed  —— 已落地的 distinct 编辑数（落地工具名闭集住法册）；
        * streak  —— 当前失败面连续不变的观测数（收集崩不入序）；
        * digest  —— 当前失败面指纹（窗口锚的一半）；
        * repeats —— 镜面「重复证据」块非空（同一份机械判定）。
        """
        rows = self._mirror_timeline(s, st)
        mpolicy = self._mirror_policy()
        landed = len({(str(r.get('path') or ''), str(r.get('sha') or '')) for r in rows if r.get('kind') == mirrormod.ROW_EDIT and str(r.get('path') or '')})
        phase = mirrormod.phase_of(str((step or {}).get('id') or ''), landed > 0, mpolicy)
        streak, digest = self._f_streak(rows)
        budget = self._mirror_budget(s, agent)
        tokens = int(budget.get('tokens_in') or 0) + int(budget.get('tokens_out') or 0)
        return {'phase': phase, 'turn': int(turn), 'landed_edits': landed, 'f_streak': streak, 'f_digest': digest, 'repeats': bool(mirrormod.repeat_evidence(rows)), 'calls': int(budget.get('calls') or 0), 'calls_cap': int(budget.get('calls_cap') or 0), 'tokens': tokens, 'tokens_cap': int(budget.get('tokens_cap') or 0), 'wall_s': budget.get('wall_s')}

    def _mirror_directive_delivered(self, s: Session, did: str, anchor: str) -> bool:
        """这枚指令在这枚锚上**投过**没有？（账本判——照批61 _conv_notice 先例）

        「投递」＝随某轮模型请求发出（提示在 model_call 之前装配，故请求即
        证据）；不设内存状态——重放账本得同一答案。
        """
        if not anchor:
            return False
        for ev in s.ledger.events:
            if ev.get('type') != 'model.requested':
                continue
            payload = ev.get('payload') or {}
            marks = payload.get(directivemod.DIRECTIVE_MARK)
            if isinstance(marks, dict) and str(marks.get(did) or '') == anchor:
                return True
        return False

    def _directive_persist_policy(self) -> dict:
        """持久化与断粮的判据（住探活册 [directive_persist] 段）。

        段缺＝**持久化与断粮整体休眠**（照 [probe_channel] 先例：缺段＝闸休眠，
        不猜）；段在而键缺／越型＝读册器 fail-closed 抛错——本方法**不吞异常**
        （不跳过不默认）。

        **总开关**：段在但 `enabled = false` ⇒ 本方法返回**空表**（＝整体休眠，
        照旧走批80 的「恰投一次」老路）——开关不许只写在册上不执法。
        """
        section = liveness.directive_persist()
        if not section or not section.get('enabled'):
            return {}
        return section

    def _directive_first_turn(self, s: Session, did: str) -> int | None:
        """这枚指令**首投**在哪一轮？（账本判——照批61 _conv_notice 先例）

        「首投」＝随某轮模型请求发出（提示在 model_call 之前装配，故请求即
        证据）；不设内存状态——重放账本得同一答案。没投过⇒None。
        """
        best: int | None = None
        for ev in s.ledger.events:
            if ev.get('type') != 'model.requested':
                continue
            payload = ev.get('payload') or {}
            marks = payload.get(directivemod.DIRECTIVE_MARK)
            if not isinstance(marks, dict) or did not in marks:
                continue
            turn = int(payload.get('turn') or 0)
            if best is None or turn < best:
                best = turn
        return best

    def _directive_release_turns(self, s: Session, st: dict, release_tools) -> list[int]:
        """**落地动作**发生的轮次（机械；工具名闭集现读法册）。

        落地与否由**账上回执**判（回执在且无失败标记——apply_patch 的 applied
        假、propose_patch 被拒、run_tests 崩了都**不算**落地），不由模型自述。
        轮次取「事件发生时的当轮」（model.requested／tool.invoked 带 turn；
        tool.returned 不带，按账序继承当轮）。
        """
        names = {str(x) for x in release_tools or () if str(x)}
        if not names:
            return []
        results: dict[str, dict] = {}
        for rows in (st.get('history') or {}).values():
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                out_hash = str(row.get('out_hash') or '')
                if not out_hash:
                    continue
                res = row.get('result')
                results[out_hash] = res if isinstance(res, dict) else {}
        turns: list[int] = []
        current = 0
        for ev in s.ledger.events:
            etype = str(ev.get('type') or '')
            payload = ev.get('payload') or {}
            if etype in ('model.requested', 'tool.invoked'):
                current = int(payload.get('turn') or current)
                continue
            if etype != 'tool.returned':
                continue
            if str(payload.get('tool') or '') not in names:
                continue
            res = results.get(str(payload.get('out_hash') or ''), {})
            if not res:
                continue
            if res.get('rejected') or res.get('error'):
                continue
            if res.get('applied') is False:
                continue
            turns.append(current)
        return turns

    def _directive_released(self, s: Session, st: dict, did: str, first_turn: int) -> bool:
        """这枚指令**已解除**没有？（首次落地动作——工单口径）

        判据：**首投之后**（turn ≥ first_turn）发生过一次落地动作即解除——
        解除即消失，不唠叨已遵循的行为。首投**之前**的落地动作不算（那不是
        这条指令的「已遵循」，是别的动作）。
        """
        policy = self._directive_persist_policy()
        if not policy:
            return False
        release = dict(policy.get('release') or {})
        names = release.get(did) or ()
        if not names:
            return False
        for turn in self._directive_release_turns(s, st, names):
            if int(turn) >= int(first_turn):
                return True
        return False

    def _mirror_directives(self, s: Session, st: dict, agent: dict, step: dict, turn: int) -> list[dict]:
        """该投的状态条件指令。

        候选由纯函数件求值（runtime/sihruntime/directive.py——零内容字符串）；
        本方法只做**投递账本**那一刀：

          * **批80 旧路**（持久化段缺／关）：同一窗口锚上已投过的不再投——
            各恰投一次。
          * **批82 新路**（持久化段开着）：条件为真期间**每轮都投**（指令行每轮
            在镜面块内），带未遵循计数（首投轮号＋未遵循轮数）；**解除条件**＝
            首次落地动作（工具名闭集现读法册）——解除即消失。

        两条路都在**装配面**（旧臂 ctx=False 压根不进本函数，请求逐字节不变）。
        """
        policy = self._mirror_directive_policy()
        if not policy:
            return []
        state = self._mirror_directive_state(s, st, agent, step, turn)
        persist = self._directive_persist_policy()
        out: list[dict] = []
        for cand in directivemod.evaluate(state, policy):
            if not persist:
                if self._mirror_directive_delivered(s, cand['id'], cand['anchor']):
                    continue
                out.append(cand)
                continue
            first_turn = self._directive_first_turn(s, cand['id'])
            if first_turn is None:
                first_turn = int(turn)
            if self._directive_released(s, st, cand['id'], first_turn):
                continue
            counter = directivemod.counter_line(str(persist.get('counter_template') or ''), int(first_turn), int(turn))
            out.append({**cand, 'first_turn': int(first_turn), 'counter': counter})
        return out

    @staticmethod
    def _starve_args_brief(args) -> str:
        """断粮摘要行里的**真入参**（人可读；规范 JSON 截短——与账面摘要
        `history:summary` 的入参摘要同式同宽，零新常数）。

        批86 取代批82 的入参指纹行：smoke7 机械实证（1252 局 turn600，
        siinfer-si 只读对表），指纹行让模型连「自己读过哪个文件」都看不见，
        才有了 691 轮盲转——「条目准入可见」的入参必须是真入参。
        """
        return ctxmod._short_args(args if isinstance(args, dict) else {})

    def _starve_pointer(self, item: dict, template: str, call: int=0) -> dict:
        """一条断粮结果 → **冷面指针条目**（批86：条目自带身份与出处）。

        正文留在会话物件库（模型可用 expand 取回），热面里只剩条目：一行摘要
        （工具名＋真入参＋可取回的 ref）＋条目自身的结构字段。

        条目形（``directive.py`` 的结构键，零内容字符串）：
          * ``cold_tool``  —— 工具名；
          * ``cold_args``  —— **真入参**（不是指纹）；
          * ``cold_ref``   —— 冷面指针（可取回的 artifact ref）；
          * ``cold_line``  —— 一行摘要（**文案住法册**，模板由
            directivemod.starve_line 渲；渲染器零内容字符串）；
          * ``cold_call``  —— **调用序号**（这条调用在本次会话 history 里的序位）。

        **为什么带调用序号**（批86 的准入修复）：批82 的指针**只按结果内容**定
        身份，于是同一结果多次读时，多条小节**塌成一条**（其余按
        ``duplicate-identical`` 逐出），被挤掉的又整条从模型所见里消失——模型
        看不见自己做过什么、结果在哪（smoke7 1252 局：691 轮盲转）。条目身份
        按**调用**定（不是按内容）⇒ 每次调用都留一条自己的条目。

        模板由调用方**读一次**传进来（读册是 fail-closed 的那段解析，不许在
        循环里反复跑）。
        """
        tool = str(item.get('tool') or '')
        args = item.get('args')
        args = dict(args) if isinstance(args, dict) else {}
        brief = self._starve_args_brief(args)
        out_hash = str(item.get('out_hash') or '')
        result = item.get('result')
        if isinstance(result, dict):
            origin = str(result.get(devices.ORIGIN_REF_KEY) or '')
            if origin:
                out_hash = origin[len('artifact:'):-len('.json')]
        ref = f'artifact:{out_hash}.json'
        return {directivemod.COLD_TOOL_KEY: tool, directivemod.COLD_ARGS_KEY: args, directivemod.COLD_REF_KEY: ref, directivemod.COLD_LINE_KEY: directivemod.starve_line(template, tool, brief, ref), directivemod.COLD_CALL_KEY: int(call)}

    def _never_starve_tools(self) -> set:
        """**永不饥饿**闭集（批86）——微分信号永不入冷面（P-209 微积配对）。

        法册 ``[directive_persist].never_starve`` 现读（码里零字面量）：测试与
        探针是微分信号——断粮期这几支笔的结果**照常进热面**（原文不换指针）。
        读册器已挡住「断粮闭集 ∩ 永不饥饿闭集 ≠ ∅」的配置内伤；这里再挡一道
        （引擎侧不认配置、只认闭集：两闭集相交时**永不饥饿优先**）。
        """
        persist = self._directive_persist_policy() or {}
        return {str(x) for x in persist.get('never_starve') or () if str(x)}

    def _starve_filter_history(self, s: Session, history, starve) -> list:
        """断粮期：这几支笔的**结果正文**不进热面（装配输入过滤）。

        **不断条、只断内容**（批82 修法）：history 条目**保留**（工具名＋入参
        仍在）——条目本身是端口的**可数信号**（剧本端口按 history 里的读次数
        决定何时收尾；整条剔出＝端口数不到自己读过的次数＝**死循环**，批51
        实测挂死）。被切走的是**结果正文**：换成一枚**冷面指针条目**。

        指针**落成物件库里的那件**（内容＝条目本身）：装配单上那张卡的正文
        就是这件条目（装配器的 CTX-05 闸要「卡片正文是原文子串」——条目件的
        原文就是条目本身，闸过得去），而**原结果**留在冷面（物件库原件不动，
        模型拿 ref 可 expand 取回）。正文因此**不进装配单、不占预算、不进模型
        所见**。

        **批86：永不饥饿闭集优先**——测试与探针（微分信号）的结果**照常进热面**
        （原文不换指针）：断粮断的是「无产出的探查」，不是微分信号。

        **工具调用本身不被拒**（照旧调、照旧回执落账）——这里只挡「进热面」
        这一条路（四针公理：无产出的探查即腐烂→冷面）。断粮未开 ⇒ 原样返回
        （装配输入逐字节不变）。
        """
        if not (starve or {}).get('active'):
            return list(history or [])
        tools = starve.get('tools') or set()
        never = self._never_starve_tools()
        template = str((self._directive_persist_policy() or {}).get('starve_template') or '')
        out: list = []
        for idx, h in enumerate(history or []):
            item = dict(h or {})
            tool = str(item.get('tool') or '')
            if tool not in tools or tool in never:
                out.append(item)
                continue
            ptr = self._starve_pointer(item, template, call=idx)
            item['result'] = ptr
            item['out_hash'] = s.artifacts.put(ptr)
            out.append(item)
        return out

    def _directive_starve(self, s: Session, st: dict, agent: dict, step: dict, turn: int, directives: list[dict]) -> dict:
        """装配面断粮（批82；批86 修准入）——探查期 search／read_file 的**结果
        正文不再进热面**。

        判据（机械，零 LLM）：**探查相指令在场**（explore_overdue 条件为真且未
        解除）＝断粮期。断粮期里，这两支笔的**结果正文**不再进热面（照四针公理
        「无产出的探查即腐烂→冷面」）；冷面留一行摘要（工具＋**真入参**＋可取回
        的 ref），模型要用时自己走取回通道（``retrieval_tools``——批86 断粮期
        条件授予）。**工具调用本身不被拒**——照旧调、照旧回执落账，只是不再
        供养打转。

        **批86 两处修正**（工单口径「条目准入可见」）：
          ① 断粮闭集**扣除永不饥饿闭集**（``never_starve``——P-209 微积配对：
             测试与探针是微分信号，微分永不入冷面）；交集在读册器已 fail-closed
             拒载，这里再扣除一道是**结构执法**（配置内伤进不了运行时）。
          ② 摘要行的入参槽带**真入参**（不再是指纹——smoke7 1252 局实证：指纹
             行让模型连自己读过哪个文件都看不见）。

        解除＝首次落地动作（与指令同一份释放判据）——落地后供粮即恢复。
        """
        persist = self._directive_persist_policy()
        if not persist:
            return {'active': False, 'lines': [], 'note': '', 'tools': set(), 'items': []}
        never = {str(x) for x in persist.get('never_starve') or () if str(x)}
        starve_tools = {str(x) for x in persist.get('starve_tools') or () if str(x)} - never
        active = any((str(d.get('id') or '') == directivemod.EXPLORE_OVERDUE for d in directives or []))
        if not active or not starve_tools:
            return {'active': False, 'lines': [], 'note': '', 'tools': set(), 'items': []}
        items: list[dict] = []
        template = str(persist.get('starve_template') or '')
        for row in (st.get('history') or {}).get(agent['id'], []) or []:
            if not isinstance(row, dict):
                continue
            tool = str(row.get('tool') or '')
            if tool not in starve_tools:
                continue
            out_hash = str(row.get('out_hash') or '')
            if not out_hash:
                continue
            args = row.get('args')
            ptr = self._starve_pointer(row, template)
            items.append({'tool': tool, 'args': self._starve_args_brief(args), 'ref': str(ptr.get(directivemod.COLD_REF_KEY) or ''), 'out_hash': out_hash})
        cap = int(self._mirror_policy().get('attempt_cap') or 8)
        if cap > 0:
            items = items[-cap:]
        lines = [directivemod.starve_line(template, it['tool'], it['args'], it['ref']) for it in items]
        return {'active': True, 'lines': lines, 'note': str(persist.get('starve_note') or ''), 'tools': starve_tools, 'items': items}

    def _starve_tool_view(self, s: Session, st: dict, agent: dict, step: dict, view: dict, starve: dict) -> dict:
        """断粮期**条件授予取回通道**（批86）——通道面授予，不改能力面册子。

        冷面指针写着「可取回：artifact:…」，模型就得**真的取得回**（smoke7
        1252 局实证：工牌上没有 expand，模型拿 ``read_file`` 去读 artifact 指针，
        读回来的还是指针——691 轮盲转的闭环）。断粮在开时，把法册
        ``retrieval_tools`` 里的笔**条件注入**工具视图（照批81 ``_probe_tool_view``
        同款：装配面授予，旧臂压根不进本函数 ⇒ 旧臂请求逐字节不变；断粮解除
        ＝通道消失，不唠叨已解除的通道）。
        """
        if not (starve or {}).get('active'):
            return view
        persist = self._directive_persist_policy()
        if not persist:
            return view
        tools = list(view.get('tools') or [])
        added = False
        for name in persist.get('retrieval_tools') or ():
            name = str(name)
            if name and name not in tools:
                tools.append(name)
                added = True
        if not added:
            return view
        out = dict(view)
        out['tools'] = tools
        return out

    @staticmethod
    def _channel_tools_completion(request_tools, channel_view, plate_view, named_tools=()) -> list:
        """**通道笔补齐**（批86）——通道授予的笔必须真到模型手里。

        病根（smoke7 生产真工件，主编排 2356 份 payload 全量统计）：探查相指令
        点名 write_probe，但 tool-def 说明书卡按份额装箱（long_horizon_bugfix 档
        tool-def .01＝320 token）被 over-share 逐出（turn39 装配 dropped 明细：
        ``tool-def:write_probe／over-share``）⇒ request.tools 里**没有**这支笔
        （2356 份里 write_probe 出现 0 次）——指令 691 轮点名一支模型看不见的
        笔，这不是模型不遵循，是**点名了未授予的工具**。

        两路补齐（并集）：
          ① 通道视图里有、工牌上没有的笔（``_probe_tool_view``＋
             ``_starve_tool_view`` 的通道授予）——说明书卡被份额逐出也不许丢；
          ② **指令点名的笔**（``_directive_named_tools``）——探查相指令在场
             期间，被点名的探针两支笔**始终在场**（探针视图可因「已有跑测
             观测」撤注入，指令还点名着它们——那 365 份 run_probe 也消失的
             payload 就是这一形）。

        授权面与网关 AGT-02 同源（``_probe_channel_tools`` unconditional-on-
        enabled＋``_starve_channel_tools`` 账本判据），补的只是**模型可见面**
        这一刀。指令不在场且通道没授＝零补齐（请求形态不变）。
        """
        tools = [str(t) for t in request_tools or []]
        plate = {str(t) for t in plate_view.get('tools') or []}
        channel = [str(t) for t in channel_view.get('tools') or [] if str(t) not in plate]
        for name in list(channel) + [str(t) for t in named_tools or []]:
            if name and name not in tools:
                tools.append(name)
        return tools

    def _directive_named_tools(self, directives, starve) -> list:
        """**指令点名的笔**（批86，机械现读法册，码里零字面量）。

        探查相指令在场 ⇒ 探针两支笔（文案点名一致性由读册器 fail-closed 钉死，
        这里现读同一对名字）；断粮在开 ⇒ 取回通道（法册 retrieval_tools）。
        """
        out: list[str] = []
        explore = any((str(d.get('id') or '') == directivemod.EXPLORE_OVERDUE for d in directives or []))
        if explore:
            try:
                write_tool, run_tool = liveness.probe_tools()
            except Exception:
                write_tool = run_tool = ''
            for name in (write_tool, run_tool):
                if name:
                    out.append(name)
        if (starve or {}).get('active'):
            persist = self._directive_persist_policy()
            for name in persist.get('retrieval_tools') or ():
                if str(name):
                    out.append(str(name))
        return out

    def _abort_stalled(self, s: Session, st: dict, layer: str, fact: dict) -> None:
        """停滞中止：按**既有**中止语义落行（`task.failed`＝终局 failed）。

        复用既有路：不新造事件型、不新造中止语义——`task.failed` 落账 → fold 见
        `done=failed` → 调用方（`advance` 的下一轮头／`_run_agent` 的收工）照既有
        终局路径走（`exec.audited` 终局记录照旧落）。

        判据口径（写进 reason，人可读）：连续无进展时长超阈——**不是**总时长
        超限（长程任务持续有进展就不会走到这里）。
        """
        s.ledger.append('task.failed', {'rule': LIV_STALL_RULE, 'reason': f"{layer} 层停滞：连续 {int(fact.get('idle_s') or 0)} 秒没有任何可观测进展（阈值 {int(fact.get('threshold_s') or 0)} 秒）——判的是连续无进展时长，不是总时长上限", 'reason_code': 'real'})

    def _round_time_notice(self, s: Session, last_turn_at: float | None, now: float | None=None) -> str | None:
        """轮次层「**时间维**停滞提醒」（批㊷ 探活机制第一期）——连续多久没有
        「一轮完成」就提醒一次。

        与内容维 `_stall_notice` **并列、各恰投一次、互不占用**：
          · 内容维判据＝连续 N 轮无新证据（新读取／新搜索模式），投递标记是既有
            的一枚 `stall_nudge`；
          · 时间维判据＝连续多少秒没有「一轮完成」（秒数住探活册），投递标记是
            **另立的一枚** `round_time_notice`——时间维投过**不销**内容维的额度，
            反之亦然；同一轮两类同时命中时**各投一次**（各带各的标记，不互斥）。

        提醒**不是判死**：投了照旧跑，不中止会话、不改任何上限。
        """
        fact = round_notice_fact(last_turn_at, now)
        if fact is None:
            return None
        if self._delivered(s, ROUND_TIME_NOTICE_MARK):
            return None
        idle = int(fact.get('idle_s') or 0)
        return f'【停滞·时间维】这一轮耗时很久才完成（连续 {idle} 秒没有一轮完成）——先确认自己没有卡住：卡住就把卡点说清再收工；没卡住就继续，但别让同一轮空转太久。'

    def _read_write_faces(self, s: Session, actor: str) -> tuple[dict, set]:
        """账本两面现算：读面（路径→读取次数，全步合计）＋写面（已落笔路径集）。
        建议器的全部输入——只看账，不看任务。"""
        read_counts: dict[str, int] = {}
        written: set = set()
        for ev in s.ledger.events:
            kind, p = (ev['type'], ev['payload'])
            if p.get('actor') != actor:
                continue
            if kind == 'evidence.read':
                path = str(p.get('path') or '')
                if path:
                    read_counts[path] = read_counts.get(path, 0) + 1
            elif kind == 'tool.invoked' and p.get('tool') in ('write_file', 'edit_file'):
                ref = str(p.get('args_ref') or '')
                try:
                    args = s.artifacts.get(ref) if ref else None
                except Exception:
                    args = None
                path = str((args or {}).get('path') or '') if isinstance(args, dict) else ''
                if path:
                    written.add(path)
        return (read_counts, written)

    @staticmethod
    def _starve_window(step: dict, rounds: int) -> int:
        """写饥饿提醒的窗口长度（调查步三倍耐心，别的步照旧一轮数）。

        调查步不再一刀切豁免（sphinx-8474 会话 sd8139614e4：调查步 17 轮纯读
        纯搜零落笔零提案，提醒全程未发声）——改按宽窗口触发：调查步本职是读，
        给三倍耐心。其余判据一项不减（只放宽窗口长度）。
        """
        if str(step.get('id') or '') == INVESTIGATE_STEP:
            return rounds * STARVE_INVESTIGATE_WINDOW_MULT
        return rounds

    @staticmethod
    def _starve_mark(step: dict) -> str:
        """写饥饿提醒的投递标记（调查步另立一枚，两枚互不占额）。

        标记挂在既有的 `model.requested` 载荷上（照 wrapup／stall 先例）——
        `write_starve_nudge:investigate` 与 `write_starve_nudge` 各自独立
        计数：调查步投过一次，不吃掉施工步那一次（反之亦然）。
        """
        if str(step.get('id') or '') == INVESTIGATE_STEP:
            return STARVE_INVESTIGATE_MARK
        return STARVE_NUDGE_MARK

    def _write_starve_notice(self, s: Session, agent: dict, step: dict, turn: int) -> str | None:
        """写饥饿提醒（触发域换装批，2026-11-18；调查步收窄批，2026-11-18 再修）
        ——冻结工人的真实形态是「不停读新文件＋零落笔」：每读一个新文件都算新
        证据，停滞检测（连续无新证据才响）永远够不着它（第六场实证：全 20 会话
        停滞零发声）。

        调查步不再绝对豁免（sphinx-8474 会话 sd8139614e4 实证：调查步 17 轮纯
        读纯搜零落笔零提案，豁免导致提醒全程未发声）：改按**三倍窗口**触发——
        调查步本职是读，给三倍耐心；窗口内「每轮都有新证据」「零写盘调用」两
        项检查都用这个宽窗口，其余条件全部保留（不豁免判据，只放宽窗口）。

        条件（全满足才投；判据住能力面工牌，代码只求值）：
          ① 工牌声明了轮数（照停滞同键同值——声明即盯）；
          ② 已跑满窗口（调查步＝轮数 × 3；别的步＝轮数）；
          ③ 窗口内每轮都有新证据（在读新东西——与停滞共用 _turn_evidence
             口径，但这里是「在读」的正面条件）；
          ④ 窗口内零写盘调用（write_file／edit_file——写饥饿的本体信号）；
          ⑤ 本步尚无提案产物；
          ⑥ 本会话还没投过（调查步＝`write_starve_nudge:investigate` 标记；别的
             步＝`write_starve_nudge` 标记；两枚互不占额，各恰一次）。
        建议落笔目标＝suggest_write_target 账本现算（读而未写最热文件——零
        任务知识）；建议器无目标（读的都写过）→ 不投。
        """
        rounds = self._stall_rounds(agent)
        if rounds <= 0:
            return None
        window = self._starve_window(step, rounds)
        if turn < window:
            return None
        per_turn = self._turn_evidence(s, agent['id'], step['id'])
        for done in range(turn - window, turn):
            if not per_turn.get(done):
                return None
        writes_in_window = 0
        for ev in s.ledger.events:
            kind, p = (ev['type'], ev['payload'])
            if kind == 'tool.invoked' and p.get('actor') == agent['id'] and (p.get('tool') in ('write_file', 'edit_file')) and (int(p.get('turn') or 0) in range(turn - window, turn)):
                writes_in_window += 1
        if writes_in_window:
            return None
        if self._proposal_count(s, agent['id'], step['id']):
            return None
        if self._delivered(s, self._starve_mark(step)):
            return None
        suggestion = suggest_write_target(*self._read_write_faces(s, agent['id']))
        if not suggestion:
            return None
        path, count = suggestion
        return f'【写饥饿】你已经连续 {window} 轮在读新文件、却一次都没落笔——这是最典型的冻结形态。建议落笔目标：{path}（本会话已读它 {count} 次至今未写）。现在就对该文件落笔——写出来让验收管线判，宁粗勿空。'

    @staticmethod
    def _pen_restricted(s: Session, actor: str) -> set:
        """该 actor 本会话被摘掉的笔（账本现算，零任务知识）。

        判据与网关同源（`gateway.restricted_tools`）——同一份账本事实算两遍：
        引擎这边用来缩小给模型的工具清单，网关那边用来执法。两册同源。
        """
        return restricted_tools(s.ledger.events, actor)

    @staticmethod
    def _pen_restricted_delivered(s: Session, actor: str) -> bool:
        """选笔执法提醒**该 actor**是否已投过（按账本判：model.requested 带
        `pen_restricted` 标记）。

        「恰投一次」：投过就不再投；不设内存状态——重放账本得同一答案
        （照 stall_nudge／no_proposal 先例）。
        """
        for ev in s.ledger.events:
            if ev['type'] == 'model.requested' and ev['payload'].get('actor') == actor and ev['payload'].get(PEN_RESTRICT_MARK):
                return True
        return False

    def _pen_restricted_notice(self, s: Session, agent: dict) -> str | None:
        """选笔执法提醒（摘笔批）：提案两次 0 命中 → 收走 propose_patch。

        条件（全满足才投）：
          ① 该 actor 已被摘笔（账本现算：`tool.rejected` 里 propose_patch 的 0 命中
             拒收 ≥2 次——其余工具的拒收、多命中拒收都不计）；
          ② 本 actor 还没投过（账上带 `pen_restricted` 标记的 model.requested 即已投
             ——恰投一次）。

        提醒走 notices 通道（唯一的真送达通道），投递标记挂 `model.requested`
        载荷（照 stall_nudge 先例，**不新增账本事件型**）。
        """
        if not self._pen_restricted(s, agent['id']):
            return None
        if self._pen_restricted_delivered(s, agent['id']):
            return None
        return PEN_RESTRICT_NOTICE

    def _no_proposal_ratio(self, st: dict) -> tuple[int, int] | None:
        """无提案收口比例（判据住数据件 plan.toml）。

        读法与接缝：先读**本单计划**；本单没声明就读 `recreate_loop` 段（生产值
        所在段——交付型计划是这一批的载体，别的计划未声明时沿用它，故 30 轮上限
        的写手调查步同样受管）。值 "0"／缺段／坏形＝关（失败关闭，不猜、不给
        默认值冒充判据）。
        """
        for plan_id in (str(st.get('plan') or ''), RECREATE_PLAN_ID):
            row = self.plans.get(plan_id) or {}
            value = row.get('no_proposal_nudge_ratio')
            if value is None:
                continue
            if isinstance(value, bool):
                return None
            if isinstance(value, int):
                return None
            text = str(value).strip()
            if text in ('', '0'):
                return None
            return parse_ratio(text)
        return None

    @staticmethod
    def _proposal_step(agent: dict) -> bool:
        """本步是不是**产提案步**（能力面持有 propose_patch——investigate／build 类）。

        判据住能力面工牌（数据件），代码零私设：不持有 propose_patch 的步（验收
        步、只读步）不催它交提案。
        """
        return 'propose_patch' in set(agent.get('tools') or [])

    @staticmethod
    def _successful_proposal(s: Session, actor: str, step: str) -> bool:
        """本步是否已有一次**成功**的补丁提案（判据＝工具回执带 path）。

        口径与批 12「交卷纪律」的修后口径同源（f52a136）：只认**成功**——被拒的
        那几枪（AGT-03 拒单，结果里没有 path 键）不算数；已落 `proposal.created`
        的那一版也算（账上已认账的那一次成功）。
        """
        for ev in s.ledger.events:
            kind = ev['type']
            p = ev['payload']
            if kind == 'proposal.created':
                if str(p.get('step') or '') == str(step):
                    return True
                continue
            if kind != 'tool.returned':
                continue
            if p.get('actor') != actor or p.get('tool') != 'propose_patch':
                continue
            if str(p.get('step') or '') != str(step):
                continue
            try:
                result = s.artifacts.get(p.get('out_hash'))
            except Exception:
                continue
            if isinstance(result, dict) and str(result.get('path') or '').strip():
                return True
        return False

    @staticmethod
    def _delivered_in_step(s: Session, actor: str, mark: str) -> bool:
        """这道提醒**本步**是否已投过（按账本判：本步的 step.started 之后有没有
        带这枚标记的 model.requested）。

        「恰投一次/步」：同一步第二次满足不重投；新步（step.started）重新计——
        照批 44 先例，不设内存状态，重放账本得同一答案。
        """
        events = s.ledger.events
        start = 0
        for i, ev in enumerate(events):
            if ev['type'] == 'step.started':
                start = i + 1
        for ev in events[start:]:
            if ev['type'] == 'model.requested' and ev['payload'].get('actor') == actor and ev['payload'].get(mark):
                return True
        return False

    def _no_proposal_notice(self, s: Session, st: dict, agent: dict, step: dict, turn: int, max_turns: int) -> str | None:
        """无提案收口提醒（2026-11-14）——治「只调查不交卷」。

        病根＝20 题首分：5 单空补丁（16-21 轮全程 read/search，一次成功补丁提案
        都没提）——模型一直在看新文件，催交／收敛／停滞三道提醒的触发域都不含
        这个失败模式，谁都不催它交卷，于是轮尽空卷收场。

        条件（全满足才投；判据住数据件，代码只求值）：
          ① 本步是**产提案步**（能力面持有 propose_patch——investigate／build 类）；
          ② 数据件声明了收口比例（`no_proposal_nudge_ratio`；缺／"0"＝关）；
          ③ 步内轮数已过半：第 turn+1 轮 × 分母 ≥ 分子 × 本步轮数上限
             （整数比，不走浮点；1/2 × 30 轮＝第 15 轮起）；
          ④ 本步尚无一次**成功**提案（工具回执带 path；被拒不算）；
          ⑤ 本步还没投过——本步 step.started 之后没有带 `no_proposal_nudge` 标记
             的 model.requested（恰投一次/步；新步重新计）。
        """
        ratio = self._no_proposal_ratio(st)
        if ratio is None:
            return None
        num, den = ratio
        if max_turns <= 0 or (turn + 1) * den < num * max_turns:
            return None
        if not self._proposal_step(agent):
            return None
        if self._successful_proposal(s, agent['id'], step['id']):
            return None
        if self._delivered_in_step(s, agent['id'], NO_PROPOSAL_NUDGE_MARK):
            return None
        used = turn + 1
        remaining = max_turns - used
        return f'【收口】本步已调查 {used}/{max_turns} 轮，尚无补丁提案。请把当前诊断落成补丁提案并交卷，让验收管线判定——红了会打回重试，按失败点迭代；空卷将按失败判。剩余 {remaining} 轮。'

    def _delivery_ratio(self, st: dict) -> tuple[int, int] | None:
        """交付收口比例（判据住数据件 plan.toml）。

        读法与接缝照 `_no_proposal_ratio` 同款：先读**本单计划**；本单没声明就读
        `recreate_loop` 段（生产值所在段——交付型计划是这一批的载体）。值 "0"／
        缺段／坏形＝关（失败关闭，不猜、不给默认值冒充判据）。
        """
        for plan_id in (str(st.get('plan') or ''), RECREATE_PLAN_ID):
            row = self.plans.get(plan_id) or {}
            value = row.get('delivery_nudge_ratio')
            if value is None:
                continue
            if isinstance(value, bool):
                return None
            if isinstance(value, int):
                return None
            text = str(value).strip()
            if text in ('', '0'):
                return None
            return parse_ratio(text)
        return None

    @staticmethod
    def _delivery_step(agent: dict) -> bool:
        """本步是不是**交付型步**（能力面持交付工具 present＋task_done——能力面
        判据，同 no_proposal 用工牌认 propose_patch 的形；与 `_wrapup_notice`
        条件⑤／`_envelope_notice` 的认法同源）。

        判据住能力面工牌（数据件），代码零私设：不持有交付工具的步（调查步、
        验收步）不催它交付。
        """
        return {"present", "task_done"}.issubset(set(agent.get("tools") or []))

    @staticmethod
    def _attempt_start(s: Session) -> int:
        """attempt 边界（账本现算）：本步扫描的起点＝两条边界取靠后的那条。

          ① 本步 step.started 之后（「恰投一次/步」——照 no_proposal 新步重置
             的形）；
          ② 最后一批 batch.judged 之后（attempt 边界——打回重试＝新 attempt，
             计数归零；与 retry_notice「最后一批判卷之后」同款读法，事件名从
             政策件现读，不另立事件型）。
        """
        judged_kind = str(wo_event_kinds().get('judged') or '')
        start = 0
        for i, ev in enumerate(s.ledger.events):
            if ev['type'] == 'step.started' or (judged_kind and ev['type'] == judged_kind):
                start = i + 1
        return start

    def _presented_in_attempt(self, s: Session, actor: str, step: str) -> bool:
        """本 attempt 内是否已有一次 **present 声明**（判据＝工具成功回执）。

        口径照施工图：tool.invoked 有 present 即算，**被拒不算交付声明——被拒
        ＝没声明成**。网关口径：成功回执落 `tool.returned`，被拒落
        `tool.rejected`（AGT-03）——故只认 tool.returned。
        """
        start = self._attempt_start(s)
        for ev in s.ledger.events[start:]:
            if ev['type'] == 'tool.returned' and ev['payload'].get('actor') == actor and (ev['payload'].get('tool') == 'present') and (str(ev['payload'].get('step') or '') == str(step)):
                return True
        return False

    def _delivery_delivered_in_attempt(self, s: Session, actor: str) -> bool:
        """这道提醒本 attempt 是否已投过（按账本判：attempt 边界之后有没有带
        `delivery_nudge` 标记的 model.requested）。

        「恰投一次/步＋attempt 边界重置」：同 attempt 第二次满足不重投；新步／
        新 attempt 重新计——照批 44 先例，不设内存状态，重放账本得同一答案。
        """
        start = self._attempt_start(s)
        for ev in s.ledger.events[start:]:
            if ev['type'] == 'model.requested' and ev['payload'].get('actor') == actor and ev['payload'].get(DELIVERY_NUDGE_MARK):
                return True
        return False

    def _delivery_notice(self, s: Session, st: dict, agent: dict, step: dict, turn: int, max_turns: int) -> str | None:
        """交付提醒（交付面收口批，law/delivery-nudge，2026-11-15）——治
        「交付面拖沓」。

        病根＝真活冒烟 s5da56876e1：MiniMax 建筑工 30 轮 24 次 shell 只写 1 文件
        零交付，AGT-07 轮尽空卷——催交（要测试绿＋产物齐）、收敛／停滞（要调查
        步）、无提案收口（要 propose_patch）四道提醒的触发域都不含这个失败模式。

        条件（全满足才投；判据住数据件，代码只求值）：
          ① 数据件声明了交付比例（`delivery_nudge_ratio`；缺／"0"＝关）；
          ② 步内轮数已过半：(turn+1) × 分母 ≥ 分子 × 本步轮数上限（整数比，
             不走浮点；1/2 × 30 轮＝第 15 轮起）；
          ③ 本步是**交付型步**（能力面持有 present＋task_done）；
          ④ 本 attempt 尚无一次 present 声明（被拒不算——被拒＝没声明成）；
          ⑤ 本 attempt 还没投过——attempt 边界之后没有带 `delivery_nudge`
             标记的 model.requested（恰投一次/步；新步／新 attempt 重新计）。
        """
        ratio = self._delivery_ratio(st)
        if ratio is None:
            return None
        num, den = ratio
        if max_turns <= 0 or (turn + 1) * den < num * max_turns:
            return None
        if not self._delivery_step(agent):
            return None
        if self._presented_in_attempt(s, agent['id'], step['id']):
            return None
        if self._delivery_delivered_in_attempt(s, agent['id']):
            return None
        used = turn + 1
        remaining = max_turns - used
        return f'【交付】本步已进行 {used}/{max_turns} 轮，尚无交付声明（present）。请把已落盘的工作用 present 声明、task_done 收尾，让验收管线判定——红了会打回重试，按失败点迭代；没做完的部分如实写进 summary。剩余 {remaining} 轮。'

    def _turn_evidence(self, s: Session, actor: str, step: str) -> dict[int, set[str]]:
        """每轮带来的**新证据**签名——按账本现算（读账＋网关调用账）。

        新证据只有两种：① 首次读到的文件（路径首次出现在读账里）；② 首次用过的
        搜索模式（search 的 pattern 首次出现在调用账里）。重复读同一文件、重复
        同一模式都不算新证据——「打转」正是这么判的。
        """
        seen: set[str] = set()
        per_turn: dict[int, set[str]] = {}
        for ev in s.ledger.events:
            kind = ev['type']
            p = ev['payload']
            if kind == 'evidence.read':
                if p.get('actor') != actor or p.get('step') != step:
                    continue
                path = str(p.get('path') or '')
                if not path:
                    continue
                sig = 'read:' + path
            elif kind == 'tool.invoked' and p.get('tool') == 'search':
                if p.get('actor') != actor or p.get('step') != step:
                    continue
                pattern = self._search_pattern(s, p)
                if not pattern:
                    continue
                sig = 'search:' + pattern
            else:
                continue
            if sig in seen:
                continue
            seen.add(sig)
            per_turn.setdefault(int(p.get('turn') or 0), set()).add(sig)
        return per_turn

    @staticmethod
    def _search_pattern(s: Session, invoked: dict) -> str:
        """search 调用的模式串（入参在物件库里，账上只留引用——现读现算）。"""
        ref = str(invoked.get('args_ref') or '')
        if not ref:
            args = invoked.get('args') or {}
            return str(args.get('pattern') or '') if isinstance(args, dict) else ''
        try:
            args = s.artifacts.get(ref)
        except Exception:
            return ''
        if not isinstance(args, dict):
            return ''
        return str(args.get('pattern') or '')

    @staticmethod
    def _agent_view(agent: dict, restricted: set) -> dict:
        """工牌副本：把被摘的笔从工具面里去掉（**不改册子本体**）。

        摘笔（选笔执法批）是**会话级、不可逆**的：被摘的笔从此不进模型可见的
        工具清单——装配面（`context.build_sections` 的 `agent.get("tools", [])`）
        与旧路径请求的 `tools` 都用这份缩小后的副本。册子本体（能力面数据件）
        一个字节不动——摘笔是运行时行为，不是改册子。
        """
        if not restricted:
            return agent
        view = dict(agent)
        view['tools'] = [name for name in agent.get('tools') or [] if name not in restricted]
        return view

    def _probe_tool_view(self, s: Session, st: dict, agent: dict, step: dict, view: dict) -> dict:
        """装配面**条件注入**探针两支笔（批81）——通道面授予，不改能力面册子。

        **注入条件（机械，零 LLM）＝模型「没有反馈信号」的那一刻**：
          * 探查相（走镜面**同一份**相判定）；
          * 本会话**零落地编辑**（还没开始改）；
          * 本会话**零跑测观测**（可见套件没给出任何失败面读数）。
        ——正是 1427/905 型会话的状态：模型看不见任何可跑的检验面，自然不敢动手。

        **为什么是条件注入而不是「能力面加两支笔」**：
          ① 改能力面册子 ⇒ **旧臂**（ctx=False）的请求 `tools` 变 ⇒ 冻结基线
             红（批80 教训：零新增红比新增能力贵）；
          ② 旧臂正在退役（批17–29 的 ctx 迁移），新机制不往退役面加负担；
          ③ 模型**已经有观测面**时（跑过测／改过东西）再塞探针＝噪音——那时的
             反馈信号是验收面自己的读数。

        **只住装配面**（与镜面 v2 同款）：旧臂（ctx=False）压根不进本函数
        ⇒ 旧臂请求逐字节不变。
        """
        try:
            write_tool, run_tool = liveness.probe_tools()
        except Exception:
            return view
        if not write_tool or not run_tool:
            return view
        rows = self._mirror_timeline(s, st)
        runs = [r for r in rows if r.get('kind') == mirrormod.ROW_RUN]
        edits = [r for r in rows if r.get('kind') == mirrormod.ROW_EDIT]
        if runs or edits:
            return view
        landed = bool(edits)
        policy = self._mirror_policy()
        phase = mirrormod.phase_of(str((step or {}).get('id') or ''), landed, policy)
        if phase != mirrormod.PHASE_EXPLORE:
            return view
        tools = list(view.get('tools') or [])
        for name in (write_tool, run_tool):
            if name not in tools:
                tools.append(name)
        out = dict(view)
        out['tools'] = tools
        return out

    def _run_agent(self, s: Session, st: dict, step: dict) -> None:
        agent = self.agents[step['agent']]
        gw = self._gateway(s, st, step)
        provider = self._provider(agent)
        history = st['history'].get(agent['id'], [])
        specs = self._task_tool_specs(st)
        if step['id'] not in st['started_steps']:
            s.ledger.append('step.started', {'step': step['id'], 'agent': agent['id']})
        max_turns = int(st.get('max_turns_override') or 0) or int(agent['max_turns'])
        turn_range = range(max_turns) if max_turns > 0 else itertools.count()
        last_turn_at = time.time()
        for turn in turn_range:
            now_turn = time.time()
            submit_request = self._round_guard_request()
            if submit_request is not None:
                self._abort_submitted(s, submit_request)
                return
            round_stall = stall_fact('round', self._progress_ref(s, s.dir.name))
            if round_stall:
                self._abort_stalled(s, st, 'round', round_stall)
                return
            if self._cancel_requested():
                self._abort_cancelled(s)
                return
            time_notice = self._round_time_notice(s, last_turn_at, now_turn)
            last_turn_at = now_turn
            pen_restricted = self._pen_restricted(s, agent['id'])
            agent_view = self._agent_view(agent, pen_restricted)
            notices = self._input_notices(s, agent['id'], step['id'])
            notices = notices + self._batch_notices(s, agent['id'], step['id'])
            notices = notices + self._missing_notices(s, agent['id'], step['id'])
            if step['id'] == 'investigate':
                made = sum((1 for ev in s.ledger.events if ev['type'] == 'tool.invoked' and ev['payload'].get('actor') == agent['id'] and (ev['payload'].get('step') == step['id']) and (ev['payload'].get('tool') == 'propose_patch')))
                if made and turn > 0:
                    notices = list(notices) + [f'【交卷纪律】你已经提过 {made} 版补丁。本步不能跑测试，再改也看不到反馈；请立刻 final 交卷，说清改了什么。']
                elif not made and turn >= 6:
                    notices = list(notices) + [f'【轮次纪律】现在是第 {turn + 1} 轮，你还没有交出任何补丁。停止继续读：立刻用 propose_patch 交一版（把不确定的细节留给验收反馈）。']
            envelope_notice = self._envelope_notice(st, agent)
            if envelope_notice:
                notices = list(notices) + [envelope_notice]
            artifact_notice = self._artifact_notice(s, int(st.get('artifact_deadline_turn') or 0), turn, self._anchored_artifacts(st))
            if artifact_notice:
                notices = list(notices) + [artifact_notice]
            wrapup_notice = self._wrapup_notice(s, st, agent, turn)
            if wrapup_notice:
                notices = list(notices) + [wrapup_notice]
            wrapup_stuck_notice = self._wrapup_stuck_notice(s, st, agent, turn)
            if wrapup_stuck_notice:
                notices = list(notices) + [wrapup_stuck_notice]
            retry_notice = self._retry_notice(s, st, agent)
            verify_result = None
            park_legacy = st.get('park_legacy')
            if retry_notice:
                if st.get('ctx_schema') in ('ctx@1', 'ctx@2'):
                    verify_result = self._retry_evidence(s, st, agent)
                else:
                    notices = list(notices) + [retry_notice]
            _bench = st.get('retry_evidence') or {}
            _bench_mat = _bench.get('material') if isinstance(_bench, dict) else {}
            _bench_mat = _bench_mat if isinstance(_bench_mat, dict) else {}
            _bench_notice = str(_bench.get('notice') or '') if isinstance(_bench, dict) else ''
            if _bench_mat or _bench_notice:
                if st.get('ctx_schema') in ('ctx@1', 'ctx@2'):
                    _bench_text = retry_evidence_text(_bench_mat)
                    if _bench_text:
                        verify_result = f'{verify_result}\n{_bench_text}' if verify_result else _bench_text
                else:
                    _task_text = str(st.get('task') or '')
                    if not (_bench_notice and _bench_notice in _task_text):
                        _legacy = _bench_notice or legacy_retry_notice(_bench_mat)
                        if _legacy:
                            notices = list(notices) + [_legacy]
            converge_notice = self._converge_notice(s, agent, step, turn, max_turns)
            if converge_notice:
                notices = list(notices) + [converge_notice]
            stall_notice = self._stall_notice(s, agent, step, turn)
            if stall_notice:
                notices = list(notices) + [stall_notice]
            if time_notice:
                notices = list(notices) + [time_notice]
            nonconv_notice = self._nonconv_notice(s, st, agent)
            if nonconv_notice:
                notices = list(notices) + [nonconv_notice]
            green_notice = self._green_stall_notice(s, st, agent)
            if green_notice:
                notices = list(notices) + [green_notice]
            conv_notice = self._conv_notice(s, st, agent)
            if conv_notice:
                notices = list(notices) + [conv_notice]
            directives: list[dict] = []
            starve: dict = {}
            if st.get('ctx_schema') in ('ctx@1', 'ctx@2'):
                directives = self._mirror_directives(s, st, agent, step, turn)
                starve = self._directive_starve(s, st, agent, step, turn, directives)
            starve_notice = self._write_starve_notice(s, agent, step, turn)
            if starve_notice:
                notices = list(notices) + [starve_notice]
            no_proposal_notice = self._no_proposal_notice(s, st, agent_view, step, turn, max_turns)
            if no_proposal_notice:
                notices = list(notices) + [no_proposal_notice]
            delivery_notice = self._delivery_notice(s, st, agent, step, turn, max_turns)
            if delivery_notice:
                notices = list(notices) + [delivery_notice]
            pen_notice = self._pen_restricted_notice(s, agent)
            if pen_notice:
                notices = list(notices) + [pen_notice]
            request_marks = {WRAPUP_NUDGE_MARK: True} if wrapup_notice else None
            if retry_notice:
                request_marks = {**(request_marks or {}), RETRY_KICK_MARK: True}
            if converge_notice:
                request_marks = {**(request_marks or {}), CONVERGE_NUDGE_MARK: True}
            if stall_notice:
                request_marks = {**(request_marks or {}), STALL_NUDGE_MARK: True}
            if time_notice:
                request_marks = {**(request_marks or {}), ROUND_TIME_NOTICE_MARK: True}
            if nonconv_notice:
                request_marks = {**(request_marks or {}), NONCONV_NUDGE_MARK: True}
                request_marks = {**(request_marks or {}), NONCONV_HASH_MARK: self._nonconv_hash_now(st, agent)}
            if green_notice:
                request_marks = {**(request_marks or {}), GREEN_STALL_NUDGE_MARK: True}
                request_marks = {**(request_marks or {}), GREEN_STALL_ANCHOR_MARK: self._green_streak(st, agent)[1]}
            if wrapup_stuck_notice:
                request_marks = {**(request_marks or {}), 'nonconv_wrapup': True}
                request_marks = {**(request_marks or {}), NONCONV_HASH_MARK: self._run_tests_hash_now(s)}
            if starve_notice:
                request_marks = {**(request_marks or {}), self._starve_mark(step): True}
            if no_proposal_notice:
                request_marks = {**(request_marks or {}), NO_PROPOSAL_NUDGE_MARK: True}
            if delivery_notice:
                request_marks = {**(request_marks or {}), DELIVERY_NUDGE_MARK: True}
            if pen_notice:
                request_marks = {**(request_marks or {}), PEN_RESTRICT_MARK: True}
            if conv_notice:
                request_marks = {**(request_marks or {}), CONV_PROBATION_MARK: True}
                request_marks = {**(request_marks or {}), CONV_ANCHOR_MARK: convmod.stall_window(self._conv_traj(s, st, agent))[1]}
            if directives:
                _dm = dict((request_marks or {}).get(directivemod.DIRECTIVE_MARK) or {})
                for _d in directives:
                    _dm[str(_d['id'])] = str(_d['anchor'])
                request_marks = {**(request_marks or {}), directivemod.DIRECTIVE_MARK: _dm}
            for _k, _v in self._conv_state_marks(s, st, agent).items():
                request_marks = {**(request_marks or {}), _k: _v}
            for _k, _v in self._probe_take().items():
                request_marks = {**(request_marks or {}), _k: _v}
            _actor_id = str(agent['id'])
            seed = self._locator_seed(s, st) if _actor_id.startswith('writer') or _actor_id.startswith('builder') else None
            locator = seed if seed and seed.get('entries') else None
            test_evidence = seed.get('test_evidence') if seed else None
            if os.environ.get('SIH_TEST_CTX', '1') == '0':
                test_evidence = None
            ctx_binding = None
            if locator or test_evidence:
                ctx_binding = self._ctx_binding(s, st, step, agent['id'], turn, seed)
            recent_user = ''
            for ev in reversed(s.ledger.events):
                if ev['type'] == 'question.answered':
                    recent_user = str(ev['payload'].get('answer') or '').strip()
                    if recent_user:
                        break
            memory_query = '\n'.join((part for part in (str(st.get('task') or ''), recent_user) if part))
            if st.get('ctx_schema') in ('ctx@1', 'ctx@2'):
                cold_plan = ctxmod.cold_checkpoint_plan(s.ledger.events, turn, agent['id'])
                try:
                    ctx_mode = 'ctx-first' if self.plans[st['plan']].get('ctx_first') else 'chat-first'
                    projection = ctxmod.projection_fold(s.ledger.events) if ctx_mode == 'ctx-first' else None
                    mirror_payload = self._progress_mirror(s, st, agent, step, directives=directives, starve=starve)
                    probe_view = self._probe_tool_view(s, st, agent, step, agent_view)
                    starve_view = self._starve_tool_view(s, st, agent, step, probe_view, starve)
                    assembly_history = self._starve_filter_history(s, history, starve)
                    built = ctxmod.assemble_for_turn(agent=starve_view, task=st['task'], history=assembly_history, session=s.dir.name, turn=turn, step=step['id'], artifacts_dir=s.dir / 'artifacts', budget=self._ctx_budget(agent, self.plans[st['plan']]), store=s.artifacts, notices=notices, locators=locator, test_evidence=test_evidence, ctx_binding=ctx_binding, constraints=self.plans[st['plan']].get('constraints'), share_overrides=self._ctx_shares(self.plans[st['plan']]), memory_root=s.work, memory_query=memory_query, cold=cold_plan, mode=ctx_mode, projection=projection, verify_result=verify_result, session_legacy=park_legacy, progress_mirror=mirror_payload)
                except ctxmod.ContextError as exc:
                    s.ledger.append('task.failed', {'rule': 'CTX-02', 'reason': str(exc), 'reason_code': 'env'})
                    return
                blob = built['blob']
                ctx_ref = s.artifacts.put(blob)
                request = dict(built['request'])
                request['tools'] = self._channel_tools_completion(request.get('tools'), starve_view, agent_view, self._directive_named_tools(directives, starve))
                request['ctx_version'] = blob['ctx_version']
                request['ctx_ref'] = ctx_ref
                if specs is not None:
                    request['tool_specs'] = specs
                effort = str(st.get('reasoning_effort') or '').strip()
                if effort:
                    request['reasoning_effort'] = effort
                seal = ctxmod.seal_payload(s.artifacts, request)
                ctx_ev = s.ledger.append('context.assembled', {'actor': agent['id'], 'turn': turn, 'step': step['id'], 'ctx_version': blob['ctx_version'], 'ctx_ref': ctx_ref, 'kinds_version': blob['kinds_version'], 'estimator': blob['estimator'], 'tokens': blob['tokens'], 'budget': blob['budget'], 'sections': blob['sections'], 'dropped': blob['dropped'], 'stale': [], 'plan_ref': built['plan_ref'], 'plan_hash': built['plan_hash'], **seal, **({'memory_ids': built['memory_ids']} if built.get('memory_ids') else {}), **({'cold_face': {'status': str(built.get('cold_face', {}).get('status') or ''), 'reason': str(built.get('cold_face', {}).get('reason') or ''), 'hash': str(built.get('cold_face', {}).get('hash') or ''), 'entries': int(built.get('cold_face', {}).get('entries') or 0), 'period': int(built.get('cold_face', {}).get('period') or 0)}} if built.get('cold_face') else {})})
                response = gw.model_call(agent['id'], turn, provider, request, ctx=ctx_ev['payload'], marks=request_marks)
            else:
                request = {'agent': agent['id'], 'charter': agent['charter'], 'task': st['task'], 'turn': turn, 'step': step['id'], 'session': s.dir.name, 'history': history, 'tools': agent_view['tools']}
                if specs is not None:
                    request['tool_specs'] = specs
                effort = str(st.get('reasoning_effort') or '').strip()
                if effort:
                    request['reasoning_effort'] = effort
                if notices:
                    request['notices'] = notices
                estimate = ctxmod.est_tokens(canonical_json(request))
                request['estimate_tokens'] = estimate
                response = gw.model_call(agent['id'], turn, provider, request, ctx={'tokens': estimate, 'token_source': 'estimate'}, marks=request_marks)
            self._record_answer(s, agent, step, turn, response)
            if st.get('ctx_schema') == 'ctx@2':
                self._record_rendered(s, agent, step, turn, provider, response, starved=bool((starve or {}).get('active')))
            if response.get('action') == 'tool':
                if not response.get('calls'):
                    args = response.get('args', {})
                    result = self._dedup_read(s, agent, step, turn, response['tool'], args)
                    if result is None:
                        result = gw.invoke(agent['id'], response['tool'], args, turn=turn, step=step['id'])
                    result = self._after_tool(s, agent, step, turn, response['tool'], args, result)
                    history.append({'tool': response['tool'], 'args': args, 'result': result, 'out_hash': s.artifacts.put(result)})
                    st['history'][agent['id']] = history
                    if self._check_nonconvergence(s, st, agent, history):
                        return
                    if self._check_green_stall(s, st, agent):
                        return
                    self._conv_archive_best(s, st, agent)
                    if self._check_convergence(s, st, agent):
                        return
                    if response['tool'] == 'ask_user':
                        return
                    if response['tool'] == 'task_done' and result.get('accepted'):
                        st['task_done'] = result
                        outcome = self._judge_and_finish(s, st, agent, step, accept_timeout_s=self._accept_window(st))
                        if outcome == 'retry':
                            continue
                        return
                    if response['tool'] == 'propose_patch':
                        made = sum((1 for ev in s.ledger.events if ev['type'] == 'tool.invoked' and ev['payload'].get('actor') == agent['id'] and (ev['payload'].get('step') == step['id']) and (ev['payload'].get('tool') == 'propose_patch')))
                        if made >= 2:
                            s.ledger.append('step.auto_finished', {'step': step['id'], 'agent': agent['id'], 'proposals': made, 'rule': 'AGT-07', 'reason': '本步补丁版数到顶（2），机械收口交验收'})
                            self._on_final(s, st, step, agent, {'text': f'（机械交卷：本步已提 {made} 版补丁，按最后一版交验收）'}, history, gw)
                            return
                    continue
                batch = self._run_tool_batch(s, st, agent, step, turn, response['calls'], history, gw)
                if self._check_nonconvergence(s, st, agent, history):
                    return
                if self._check_green_stall(s, st, agent):
                    return
                self._conv_archive_best(s, st, agent)
                if self._check_convergence(s, st, agent):
                    return
                if batch['stop'] == 'ask_user':
                    return
                if batch['stop'] == 'task_done':
                    st['task_done'] = batch['result']
                    outcome = self._judge_and_finish(s, st, agent, step, accept_timeout_s=self._accept_window(st))
                    if outcome == 'retry':
                        continue
                    return
                if batch['stop'] == 'auto_finish':
                    close = self._mechanical_close_at_final(s, st, agent, step, turn, gw)
                    if close == 'retry':
                        continue
                    if close is not None:
                        return
                    self._on_final(s, st, step, agent, batch['response'], history, gw)
                    return
                continue
            if self._reject_final(s, step, agent, turn, response):
                continue
            close = self._mechanical_close_at_final(s, st, agent, step, turn, gw)
            if close == 'retry':
                continue
            if close is not None:
                return
            self._on_final(s, st, step, agent, response, history, gw)
            return
        if self._has_final_rejection(s, agent['id'], step['id']):
            s.ledger.append('task.failed', {'rule': 'CTX-18', 'reason': '取数覆盖重试用尽（未覆盖也未声明不足）', 'reason_code': 'real'})
            return
        if self._step_gate(st, step):
            runs = [h for h in history if h['tool'] == 'run_tests']
            if runs:
                verdict = 'pass' if runs[-1]['result'].get('passed') else 'fail'
                self._on_final(s, st, step, agent, {'text': '达到轮数上限，按最后一次测试结果判定。', 'verdict': verdict}, history, gw)
                return
        if self._delivery_step(agent) and self._auto_deliver_at_exhaustion(s, st, agent, step, turn, gw):
            return
        s.ledger.append('task.failed', {'rule': 'AGT-07', 'reason': f"{agent['id']} 超过最大轮数", 'reason_code': 'exhausted'})

    def _mechanical_deliver_and_judge(self, s: Session, st: dict, agent: dict, step: dict, turn: int, gw, note: str) -> str | None:
        """机械交付核心（轮尽自动交卷与收口自动交卷共用）：查会话工作树实改→
        机械 present（targets＝实改集合，auto=true）→机械 task_done→照常进验收
        （render 盖章＋包线命令，验收窗按类别）。

        返回 outcome（"finish"／"retry"／"ask_user"——终局或打回已落账）；
        None＝不接手（无 git 起点／读不出实改／零改动空卷／机械调用被拒——
        空卷不冒充交付，调用方自行决定照旧语义）。"""
        base = devices._session_base(s.work, s.ledger)
        if not base:
            return None
        try:
            changes = devices._actual_changes(s.work, base)
        except Exception:
            return None
        if not changes:
            return None
        if not self._presented_in_attempt(s, agent['id'], step['id']):
            files = [{'path': rel, 'kind': kind} for rel, kind in sorted(changes.items())]
            result = self._mechanical_invoke(gw, agent, step, turn, 'present', {'files': files, 'note': note})
            if result is None or result.get('rejected'):
                return None
        lines = [f'{note}：改动清单如下']
        for rel, kind in sorted(changes.items()):
            lines.append(f'- {rel}（{kind}）')
        result = self._mechanical_invoke(gw, agent, step, turn, 'task_done', {'summary': '\n'.join(lines)})
        if result is None or not result.get('accepted'):
            return None
        st['task_done'] = result
        return self._judge_and_finish(s, st, agent, step, accept_timeout_s=self._accept_window(st))

    def _auto_deliver_at_exhaustion(self, s: Session, st: dict, agent: dict, step: dict, turn: int, gw) -> bool:
        """AGT-07 轮尽点的机械兜底（只对交付型步被调——调用方已判 `_delivery_step`）。

        判据与动作（施工图定死，实现体在 `_mechanical_deliver_and_judge` 共用核心）：
          ① 查会话工作树相对 base_commit 的实际改动（与 present 对账同一读法）；
          ② 有改动 → 机械 present（targets＝实改集合）＋task_done，两条
             tool.invoked 带 `auto=true`；
          ③ 照常进验收：pass→completed／fail→task.failed（AGT-07 已耗尽无重试）；
          ④ 零改动／无 git 起点／机械调用被拒 → 不接手（空卷不冒充交付）。

        返回 True＝终局已落账；False＝不接手（照旧 AGT-07 判死）。
        """
        outcome = self._mechanical_deliver_and_judge(s, st, agent, step, turn, gw, note='轮尽自动交卷（机械兜底）')
        if outcome is None:
            return False
        if outcome == 'retry':
            batches = judged_batches(s)
            fail_rows = [row for row in (batches[-1] if batches else []) if str(row.get('verdict') or '') == 'fail']
            s.ledger.append('task.failed', {'rule': 'AGT-07', 'reason': '轮尽自动交卷（机械兜底）后验收不过（AGT-07 轮数已耗尽，无重试）——' + self._exhausted_reason(s, _fail_batch_count(s), fail_rows), 'reason_code': 'exhausted'})
        return True

    def _mechanical_close_at_final(self, s: Session, st: dict, agent: dict, step: dict, turn: int, gw) -> str | None:
        """收口自动交卷（cageq3 实证姊妹批，2026-11-15）：交付型步模型用 final
        结束本步却始终不 task_done——build 步照常翻页进 verify，verify 跑完
        _finish 撞 MOD-06 交付等式判死整单（Q 席 27 轮「说完了」零声明；MiniMax
        三局是轮尽空转，Q 席是自愿收口漏声明——同病不同触发点）。

        接手条件（全满足）：工单会话∧交付工牌（present＋task_done 在工牌）∧
        本 attempt 尚无成功 task_done∧树有实改。接手＝共用核心机械 present＋
        task_done（auto=true）→照常验收（render 盖章＋包线命令）：
          - verdict pass → completed；
          - fail/retry → outcome 原样回调用方（retry＝builder 还有轮数，照打回
            语义继续本步迭代——与亲手 task_done 的打回完全同形）；
          - ask_user → unknown 退人既有面。
        不接手（返回 None）＝无实改（空卷不冒充交付，照旧 _on_final→verify→
        MOD-06 诚实判死）／writer 提案面／已收尾过。

        返回 None＝调用方照旧 _on_final；否则返回 outcome（调用方 retry→
        continue，其余→return）。"""
        if not st.get('workorder_sealed'):
            return None
        tools = set(agent.get('tools') or [])
        if not {'present', 'task_done'} <= tools:
            return None
        if st.get('task_done'):
            return None
        return self._mechanical_deliver_and_judge(s, st, agent, step, turn, gw, note='收口自动交卷（机械兜底）')

    def _mechanical_invoke(self, gw, agent: dict, step: dict, turn: int, tool: str, args: dict) -> dict | None:
        """引擎代执行一次工具调用：照模型调用走同一网关口（过闸、落账），仅多带
        `auto=true` 开放键标记；网关 Reject（预算 AGT-06 等）→ None（不接手，
        调用方照旧 AGT-07 判死——机械兜底不越权、不豁免任何闸）。"""
        try:
            return gw.invoke(agent['id'], tool, args, turn=turn, step=step['id'], marks={'auto': True})
        except Reject:
            return None

    def _run_tool_batch(self, s: Session, st: dict, agent: dict, step: dict, turn: int, calls: list[dict], history: list[dict], gw) -> dict:
        """按顺序执行一轮里的多个工具调用，返回停点信号。

        每一条都各自过 `_dedup_read` → `gateway.invoke`（风险分级／审批／次数
        预算）→ `_after_tool`；结果按调用顺序进 history。语义：

        - 上限 `MAX_CALLS_PER_TURN`：超出部分不执行，计入 skipped 并留 notice；
        - 单条被拒（AGT-01／02／06 等）：其余照跑，被拒条以结构化错误进 history；
        - 单条参数不完整（provider 已标 `skipped`）：跳过并进 history，不牵连别条；
        - 审批挂起（packet）：从该条起本轮剩余调用全部不执行，落 `tools.deferred`，
          由人签后**下一轮**由模型重新发出（不静默丢、也不擅自代跑）；
        - ask_user 是停点：其后调用同样落 `tools.deferred`，等回答后下一轮重发。
        """
        actor = agent['id']
        requested = len(calls)
        limit = max_calls_per_turn()
        kept = list(calls[:limit])
        dropped = list(calls[limit:])
        executed = rejected = skipped = 0
        deferred: list[dict] = []
        deferred_reason = ''
        deferred_at = -1
        approval_exc = None
        stop = ''
        stop_result = None
        stop_response = None
        skipped_names: list[str] = []

        def _record(name: str, args: dict, result: dict) -> None:
            history.append({'tool': name, 'args': args, 'result': result, 'out_hash': s.artifacts.put(result)})
            st['history'][actor] = history
        for idx, call in enumerate(kept):
            name = str(call.get('name') or '')
            args = call.get('args') if isinstance(call.get('args'), dict) else {}
            if call.get('skipped') or call.get('error'):
                skipped += 1
                skipped_names.append(name or '未命名调用')
                _record(name, args, {'rejected': True, 'skipped': True, 'rule': 'AGT-05', 'tool': name, 'error': str(call.get('error') or '工具参数不是完整 JSON')})
                continue
            try:
                result = self._dedup_read(s, agent, step, turn, name, args)
                if result is None:
                    result = gw.invoke(actor, name, args, turn=turn, step=step['id'])
            except ApprovalRequired as exc:
                deferred = kept[idx:]
                deferred_reason = 'approval'
                deferred_at = idx
                approval_exc = exc
                break
            except Reject as exc:
                rejected += 1
                _record(name, args, {'rejected': True, 'rule': exc.rule, 'error': exc.detail, 'tool': name})
                continue
            executed += 1
            result = self._after_tool(s, agent, step, turn, name, args, result)
            _record(name, args, result)
            if name == 'ask_user':
                deferred = kept[idx + 1:]
                deferred_reason = 'awaiting_input'
                deferred_at = idx + 1
                stop = 'ask_user'
                break
            if name == 'task_done' and result.get('accepted'):
                stop, stop_result = ('task_done', result)
                break
            if name == 'propose_patch':
                made = sum((1 for ev in s.ledger.events if ev['type'] == 'tool.invoked' and ev['payload'].get('actor') == actor and (ev['payload'].get('step') == step['id']) and (ev['payload'].get('tool') == 'propose_patch')))
                if made >= 2:
                    s.ledger.append('step.auto_finished', {'step': step['id'], 'agent': actor, 'proposals': made, 'rule': 'AGT-07', 'reason': '本步补丁版数到顶（2），机械收口交验收'})
                    stop = 'auto_finish'
                    stop_response = {'text': f'（机械交卷：本步已提 {made} 版补丁，按最后一版交验收）'}
                    break
        skipped += len(dropped)
        if deferred:
            s.ledger.append('tools.deferred', {'actor': actor, 'step': step['id'], 'turn': turn, 'reason': deferred_reason, 'from_index': deferred_at, **({'approval_id': approval_exc.approval_id} if approval_exc is not None else {}), 'deferred': [{'id': str(row.get('id') or ''), 'name': str(row.get('name') or ''), 'args': row.get('args') if isinstance(row.get('args'), dict) else {}} for row in deferred]})
        parts: list[str] = []
        if dropped:
            names = '、'.join((str(row.get('name') or '未命名调用') for row in dropped))
            parts.append(f'上一轮一次请求了 {requested} 个工具调用，只执行了前 {limit} 个；以下 {len(dropped)} 个被丢弃：{names}。请下一轮按需重新发出。')
        if skipped_names:
            parts.append(f"上一轮有 {len(skipped_names)} 个调用因参数不是完整 JSON 被跳过：{'、'.join(skipped_names)}；其它调用照常执行。")
        if deferred:
            names = '、'.join((str(row.get('name') or '未命名调用') for row in deferred))
            if deferred_reason == 'approval':
                parts.append(f'上一轮审批挂起（{approval_exc.approval_id}）：从第 {deferred_at + 1} 个起共 {len(deferred)} 个调用未执行：{names}。审批通过后请重新发出这些调用。')
            else:
                parts.append(f'上一轮问人暂停：其后 {len(deferred)} 个调用未执行：{names}。收到回答后请重新发出这些调用。')
        batch_payload = {'actor': actor, 'step': step['id'], 'turn': turn, 'requested': requested, 'executed': executed, 'rejected': rejected, 'skipped': skipped}
        if dropped:
            batch_payload['dropped'] = [str(row.get('name') or '未命名调用') for row in dropped]
        notice = '\n'.join(parts)
        if notice:
            batch_payload['notice'] = notice
        s.ledger.append('tools.batched', batch_payload)
        if approval_exc is not None:
            raise approval_exc
        return {'stop': stop, 'result': stop_result, 'response': stop_response}

    @staticmethod
    def _is_writer(agent: dict) -> bool:
        """交卷受取数覆盖约束的岗位：写手（含自验工）或显式挂了 evidence_gate。"""
        return agent.get('evidence_gate') is True or str(agent.get('id', '')).startswith('writer')

    @staticmethod
    def _read_paths(st: dict, actor: str | None=None) -> list[str]:
        out: list[str] = []
        for p in st.get('read', []):
            if actor is not None and p.get('actor') != actor:
                continue
            n = ctxmod.normalize_path(str(p.get('path', '')))
            if n and n not in out:
                out.append(n)
        return out

    @staticmethod
    def _required_paths(st: dict, actor: str | None=None) -> list[str]:
        """要求读的材料路径（CTX-18）；按 `audience` 过滤（批 8B／P0a′）。

        `evidence.required` 若带 `audience`，只喂给该观众：preflight 的失败堆栈是
        `audience="builder"` 的证据面（喂装配器出定位卡），**不是写手的取数差集**——
        否则差集经 notices 把堆栈路径泄给写手，定位卡就没有信息差可言。
        无 audience 的旧事件照旧对所有人生效。
        """
        out: list[str] = []
        for row in st.get('evidence_required', []):
            aud = row.get('audience')
            if actor is not None and aud and (aud not in ('all', actor)):
                continue
            for raw in row.get('files', []):
                n = ctxmod.normalize_path(str(raw))
                if n and n not in out:
                    out.append(n)
        return out

    @staticmethod
    def _notice_text(rule: str, missing: list[str]) -> str:
        return f"【{rule} 取数覆盖】上一轮交卷被拒：还差这些材料没读：{'、'.join(missing)}。请先 read_file／dump／expand 把材料补读，或调用 declare_unknown(reason, missing=[...]) 如实声明差集（missing 必须逐项等于『要求读的减已读的』）。"

    def _input_notices(self, s: Session, actor: str, step: str) -> list[str]:
        """已作答但还没喂给模型的问答 → 一条 notice（每轮最多喂一条）。

        「喂过了」不看内存，看账：`question.delivered` 落一次就不再喂。答案只对
        当前 actor／step 的那道题生效（同一会话里的旧题不串台）。
        """
        events = s.ledger.events
        delivered = {str(ev['payload'].get('question_id') or '') for ev in events if ev['type'] == 'question.delivered'}
        for ev in events:
            if ev['type'] != 'question.answered':
                continue
            payload = ev['payload']
            qid = str(payload.get('question_id') or '')
            if not qid or qid in delivered:
                continue
            asked = next((row['payload'] for row in events if row['type'] == 'question.asked' and str(row['payload'].get('question_id') or '') == qid), None)
            if asked is None:
                continue
            if str(asked.get('actor') or '') not in ('', actor) or str(asked.get('step') or '') not in ('', step):
                continue
            answer = str(payload.get('answer') or '').strip()
            if not answer:
                continue
            s.ledger.append('question.delivered', {'question_id': qid, 'actor': actor, 'step': step, 'turn': 0})
            return [f"【回答】你问的问题已有人回答。\n问题：{asked.get('question')}\n回答：{answer}\n请据此继续本步。"]
        return []

    def _batch_notices(self, s: Session, actor: str, step: str) -> list[str]:
        """批 78：还没投递给模型的 `tools.batched.notice`（每根提示只喂一次）。

        投递判据与 `_rejection_delivered` 同口径：该事件之后已出现同 actor 的
        `model.requested`，就说明那一轮请求带着这条提示发出去过了。提示本身不
        存内存，重放账本得同一答案。
        """
        events = s.ledger.events
        for i in range(len(events) - 1, -1, -1):
            ev = events[i]
            if ev['type'] != 'tools.batched':
                continue
            p = ev['payload']
            if str(p.get('actor') or '') not in ('', actor) or str(p.get('step') or '') not in ('', step):
                continue
            text = str(p.get('notice') or '').strip()
            if not text:
                continue
            if any((e['type'] == 'model.requested' and e['payload'].get('actor') == actor for e in events[i + 1:])):
                continue
            return [text]
        return []

    def _step_row(self, st: dict, step: str) -> dict:
        """按步骤 id 取计划行（旧会话取不到就空表；只用于算门名）。"""
        for row in (self.plans.get(st.get('plan')) or {}).get('steps') or []:
            if str(row.get('id') or '') == str(step):
                return row
        return {}

    @staticmethod
    def _rejection_delivered(events, idx: int, rejection: dict, actor: str) -> bool:
        """这条拒收的提示是否**已经投递过**（只读账本，重放也得出同一答案）。

        判据：该 `final.rejected` 之后已经出现过至少一次同 actor 的
        `model.requested`——那一轮请求就是带着这条提示发出去的（提示在
        `model_call` 之前装配，所以「之后有请求」≡「提示已随请求发出」）。
        `model.requested` 按网关既有口径不记 step，同 actor 即算本步下一轮；
        拒收事件带 turn 时再核一遍 turn 单调（防账上乱序）。
        """
        turn = rejection.get('turn')
        for ev in events[idx + 1:]:
            if ev['type'] != 'model.requested':
                continue
            p = ev['payload']
            if p.get('actor') != actor:
                continue
            if isinstance(turn, int) and isinstance(p.get('turn'), int) and (p['turn'] <= turn):
                continue
            return True
        return False

    def _rejection_notice(self, s: Session, actor: str, step: str, last: dict) -> str | None:
        """按**投递时**的账本现算提示文本；已经没什么可催的就返回 None。

        批 44：过期提示不许重放（TB cargo41 里模型被「本会话没有成功的 present
        声明」反复催，present 了 21 次仍出不来）。MOD-06 用设备同一套收尾三检
        重算（present／新鲜度／验证／门都按现在的账本），CTX-18／19 重算差集。
        """
        rule = str(last.get('rule') or 'CTX-18')
        st = fold(s)
        if rule == APPLY_BOUNCE_RULE:
            text = last.get('notice')
            return text if isinstance(text, str) and text.strip() else None
        if rule == 'MOD-06':
            call = last.get('call')
            if not isinstance(call, dict):
                text = last.get('notice')
                return text if isinstance(text, str) and text.strip() else None
            gate = self._step_gate(st, self._step_row(st, step)) if step else ''
            missing, reasons = devices.task_done_checks(s.work, s.ledger, summary=call.get('summary'), validation=call.get('validation'), step_gate=gate)
            return devices.task_done_notice(missing, reasons) if missing else None
        current = ctxmod.missing_required(self._required_paths(st, actor), self._read_paths(st, actor))
        if not current:
            return None
        return self._notice_text(rule, current)

    def _missing_notices(self, s: Session, actor: str, step: str) -> list[str]:
        events = s.ledger.events
        idx = -1
        last: dict | None = None
        for i, ev in enumerate(events):
            if ev['type'] != 'final.rejected':
                continue
            p = ev['payload']
            if p.get('actor') == actor and p.get('step') == step:
                idx, last = (i, p)
        if last is None or idx < 0:
            return []
        if self._rejection_delivered(events, idx, last, actor):
            return []
        text = self._rejection_notice(s, actor, step, last)
        return [text] if text else []

    def _locator_seed(self, s: Session, st: dict | None=None) -> dict | None:
        """最近一条 builder 面的预检证据 → 定位卡／测试证据种子（没有即 None）。

        批 9：preflight 已把「测试帧 → import 的仓内符号」一跳扩散写进
        `locator`，这里**优先用这些条目**；旧账（只有 frames）回放时按同一
        规则在会话工作树上现算，不让旧会话的卡继续空着。
        批 10：现算时把任务文本一并传入（任务词参与二跳排序）。
        批 12：同一条证据里的 `test_evidence`（只记引用＋元数据）在这里取回物件
        正文，随种子一起交给装配器；没有定位条目、但有测试证据时也照样出种子
        （纯断言失败的测试根本没有可选中帧）。
        """
        task = str((st or fold(s)).get('task') or '')
        for ev in reversed(s.ledger.events):
            if ev['type'] != 'evidence.required':
                continue
            p = ev['payload']
            if p.get('audience') != 'builder':
                continue
            entries = list(p.get('locator') or [])
            if not entries and p.get('frames'):
                entries = locator_entries(list(p['frames']), root=s.work, task=task)
            test_evidence = self._test_evidence_payload(s, p.get('test_evidence'))
            source_run = str(p.get('source_run') or '')
            if not source_run or (not entries and (not test_evidence)):
                continue
            return {'entries': entries, 'source_run': source_run, 'event': ev, 'test_evidence': test_evidence}
        return None

    @staticmethod
    def _test_evidence_payload(s: Session, row) -> dict | None:
        """账上 `test_evidence` 引用 → 正文（取不回即当没有；不许把整轮拖死）。

        账上只留 `{path, symbol, span, artifact}`（CTX-17 所见即所哈希：正文进
        物件库）；这里按 `artifact` 取回，并把渲染好的 `text` 一并带上，装配器
        用它出小节、按 `filtered_from` 核对原文子集。
        """
        if not isinstance(row, dict):
            return None
        ref = str(row.get('artifact') or '').strip()
        if not (ref.startswith('artifact:') and ref.endswith('.json')):
            return None
        digest = ref[len('artifact:'):-len('.json')]
        try:
            obj = s.artifacts.get(digest)
        except Exception:
            return None
        if not isinstance(obj, dict):
            return None
        text = str(obj.get('text') or '')
        if not text.strip():
            return None
        return {'path': str(row.get('path') or obj.get('path') or ''), 'symbol': str(row.get('symbol') or obj.get('symbol') or ''), 'span': row.get('span') or obj.get('span') or {}, 'artifact': ref, 'text': text}

    @staticmethod
    def _ctx_binding(s: Session, st: dict, step: dict, actor: str, turn: int, locator: dict) -> dict:
        """q 六元绑定＋event_sha256＋source_run（CTX-20／R3-FINAL B3）。"""
        ev = locator.get('event') or {}
        return {'instance': str(st.get('instance') or s.dir.name), 'session': s.dir.name, 'turn': int(turn), 'actor': str(actor), 'step': str(step.get('id', '')), 'arm': str(st.get('arm') or 'D'), 'event_sha256': hashlib.sha256(canonical_json(ev).encode('utf-8')).hexdigest(), 'source_run': str(locator.get('source_run', ''))}

    def _has_final_rejection(self, s: Session, actor: str, step: str) -> bool:
        """本步有没有**取数覆盖族**的未决拒收（CTX-18／CTX-19）。

        返工必修 2 同根次生（2026-12-04）：认 **rule**，不认 (actor, step) 键位
        ——apply 打回行（AGT-03）与 task_done 拒收（MOD-06）同占这个键位，
        但它们不是「取数覆盖」：轮数耗尽时把打回行误归属「取数覆盖重试用尽」
        ＝死因张冠李戴（复核席指认）。
        """
        st = fold(s)
        return any((p.get('actor') == actor and p.get('step') == step and (str(p.get('rule') or '') in EVIDENCE_GATE_RULES) for p in st.get('final_rejected', [])))

    def _expand_source(self, s: Session, ref) -> str | None:
        """expand 的 ref → 源文件路径（映射不到返回 None，调用方按 ref 记）。"""
        raw = str(ref or '').strip()
        if not (raw.startswith('artifact:') and raw.endswith('.json')):
            return None
        digest = raw[len('artifact:'):-len('.json')]
        st = fold(s)
        for items in st.get('history', {}).values():
            for item in items:
                if item.get('out_hash') != digest:
                    continue
                if item.get('tool') not in ('read_file', 'dump'):
                    continue
                path = (item.get('args') or {}).get('path') or (item.get('result') or {}).get('path')
                if path:
                    return str(path)
        return None

    @staticmethod
    def _span_pairs(raw) -> list[list[int]]:
        """把账上行段（`[[s,e],…]` 或 `{"start","end"}`）规整成 `[[s,e],…]`。"""
        out: list[list[int]] = []
        items = raw if isinstance(raw, (list, tuple)) else [raw]
        for item in items:
            start = end = None
            if isinstance(item, dict):
                start, end = (item.get('start'), item.get('end'))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                start, end = item
            try:
                first, last = (int(start), int(end))
            except (TypeError, ValueError):
                continue
            if last >= first >= 1:
                out.append([first, last])
        return out

    @staticmethod
    def _merge_spans(spans) -> list[list[int]]:
        """行段并集：重叠或首尾相接的并成一段（`[1,5]＋[6,9]` → `[1,9]`）。"""
        out: list[list[int]] = []
        for first, last in sorted((list(seg) for seg in spans)):
            if out and first <= out[-1][1] + 1:
                out[-1][1] = max(out[-1][1], last)
            else:
                out.append([first, last])
        return out

    @staticmethod
    def _subtract_span(start: int, end: int, covered) -> list[list[int]]:
        """`[start,end]` 减去已覆盖的行段，返回剩下的行段（可能为空）。"""
        out: list[list[int]] = []
        cur = start
        for first, last in covered:
            if last < cur:
                continue
            if first > end:
                break
            if first > cur:
                out.append([cur, min(first - 1, end)])
            cur = max(cur, last + 1)
            if cur > end:
                break
        if cur <= end:
            out.append([cur, end])
        return [seg for seg in out if seg[0] <= seg[1]]

    @classmethod
    def _delivered_reads(cls, s: Session, actor: str, path: str, file_sha: str) -> list[tuple[int, list[list[int]]]]:
        """本会话本 actor 在同一文件（同 sha）上**已交付过的行段**，按账上顺序。

        只认成功（非 invalid）、带行段、且 `file_sha` 对得上的 `evidence.read`
        （`read_file`／`dump`；`expand` 的行号是物件文档坐标，不是源文件行号，不收）。
        `delivered` 是那次**真正交付**的行段（批 14B 起落账），旧账没有就退回 `span`。
        文件一变 sha 就不匹配 → 历史交付自动作废，照常给全文。
        """
        if not file_sha:
            return []
        out: list[tuple[int, list[list[int]]]] = []
        for ev in s.ledger.events:
            if ev['type'] != 'evidence.read':
                continue
            p = ev['payload']
            if p.get('actor') != actor or p.get('invalid'):
                continue
            if p.get('tool') not in ('read_file', 'dump'):
                continue
            if ctxmod.normalize_path(str(p.get('path', '')), s.work) != path:
                continue
            span = p.get('span') if isinstance(p.get('span'), dict) else {}
            got_sha = str(p.get('file_sha') or span.get('file_sha') or '')
            if got_sha != file_sha:
                continue
            spans = cls._span_pairs(p['delivered'] if 'delivered' in p else span)
            if spans:
                out.append((int(p.get('turn', 0) or 0), cls._merge_spans(spans)))
        return out

    @classmethod
    def _covering_turn(cls, history, start: int, end: int) -> int:
        """报「第 N 轮读过」：优先取最早把整个请求盖住的那次读。"""
        for turn, spans in history:
            if not cls._subtract_span(start, end, spans):
                return turn
        return history[0][0] if history else 0

    @staticmethod
    def _slice_text(text: str, offset: int, spans) -> str:
        """从设备返回的请求正文里按行号切出指定行段（`offset`＝正文首行行号）。"""
        lines = text.split('\n')
        out: list[str] = []
        for first, last in spans:
            out.extend(lines[max(0, first - offset):max(0, last - offset + 1)])
        return '\n'.join(out)

    @staticmethod
    def _increment_notice(path: str, spans) -> str:
        """增量头一行：说清「这次只给新增的那几行」。"""
        disp = path if len(path) <= 80 else '…' + path[-79:]
        seg = '、'.join((f'{first}-{last}' for first, last in spans))
        return f'【增量】{disp} 本次新增 {seg}（其余行已读过）'

    @classmethod
    def _repeat_notice(cls, path: str, start: int, end: int, prior: dict, file_sha: str) -> str:
        """短提示原文（≤120 token）：只说「读过、没变」，并给下一步去处。"""
        disp = path if len(path) <= 80 else '…' + path[-79:]
        round_no = int(prior.get('turn', 0)) + 1
        return f'【已读过】{disp} {start}-{end}（第 {round_no} 轮读过，文件未改，sha={file_sha[:8]}）\n内容不再重复；需要重看请换一段，或直接用 propose_patch 动手。'

    def _dedup_read(self, s: Session, agent: dict, step: dict, turn: int, tool: str, args: dict) -> dict | None:
        """`read_file` 判重＋重叠增量：已读过的行段不再回，只回**新增**那几行。

        命中条件（三条全中）：
          1. 本会话同一 actor 在同一 path 上已有**成功读**，且整份文件 `file_sha`
             与那次相同（文件没变）——文件一变历史交付作废；
          2. 本次请求的行段与已交付行段有重叠（全新一段照常给全文）；
          3. 这次调用本身是合法的 read_file（有权、未超调用预算）。
        本次 `[start,end]` 减去已交付行段：
          - 还有剩余 → 只回剩余行段，头一行标 `【增量】…`；剩余正文若超过原请求
            正文的 `INCREMENT_KEEP_RATIO`（60%），就干脆给全文（返回 None 走网关，
            行为一字不变，省得拼得零碎反而看不懂）；
          - 全被覆盖 → 回批 14 的短提示（`【已读过】…`），`delivered` 记空。
        账照落：`tool.invoked`＋`tool.returned` 与网关同形各一条，`summary` 标
        `incremental`／`repeated`；`_after_tool` 再落 `evidence.read`，其中
        `delivered` 记本次**实际交付**的行段——下一次判重就靠这条账。
        """
        if tool != 'read_file' or 'read_file' not in agent.get('tools', []):
            return None
        raw = args.get('path')
        if not isinstance(raw, str) or not raw.strip():
            return None
        path = ctxmod.normalize_path(raw, s.work)
        if not path:
            return None
        calls = sum((1 for ev in s.ledger.events if ev['type'] == 'tool.invoked' and ev['payload'].get('actor') == agent['id']))
        bc = int(agent['budget']['calls'])
        if bc > 0 and calls >= bc:
            return None
        try:
            current = device_read_file(s.work, raw, args.get('start'), args.get('end'))
        except Exception:
            return None
        span = current.get('span') if isinstance(current.get('span'), dict) else {}
        file_sha = str(span.get('file_sha') or current.get('sha') or '')
        try:
            start, end = (int(span.get('start')), int(span.get('end')))
        except (TypeError, ValueError):
            return None
        history = self._delivered_reads(s, agent['id'], path, file_sha)
        if not history:
            return None
        covered = self._merge_spans([seg for _, spans in history for seg in spans])
        remaining = self._subtract_span(start, end, covered)
        if not remaining:
            prior_turn = self._covering_turn(history, start, end)
            notice = self._repeat_notice(path, start, end, {'turn': prior_turn}, file_sha)
            result = dict(current)
            result.update({'text': notice, 'bytes': len(notice.encode('utf-8')), 'repeated': True, 'repeated_turn': int(prior_turn), 'repeated_of': file_sha, 'delivered': [], devices.DERIVED_KEY: devices.DERIVED_NOTICE})
            origin = self._origin_read_ref(s, agent['id'], path, file_sha)
            if origin:
                result[devices.ORIGIN_REF_KEY] = origin
            self._record_read_call(s, agent, step, turn, tool, args, result, {'repeated': True, 'path': path, 'bytes': result['bytes'], 'sha': file_sha[:8], 'delivered': []})
            return result
        increment = self._slice_text(current['text'], start, remaining)
        whole = len(current['text'].encode('utf-8'))
        if whole and len(increment.encode('utf-8')) > INCREMENT_KEEP_RATIO * whole:
            return None
        text = f'{self._increment_notice(path, remaining)}\n{increment}'
        result = dict(current)
        result.update({'text': text, 'bytes': len(text.encode('utf-8')), 'incremental': True, 'incremental_of': file_sha, 'delivered': remaining, 'repeated': False, devices.DERIVED_KEY: devices.DERIVED_INCREMENT})
        origin = self._origin_read_ref(s, agent['id'], path, file_sha)
        if origin:
            result[devices.ORIGIN_REF_KEY] = origin
        self._record_read_call(s, agent, step, turn, tool, args, result, {'incremental': True, 'path': path, 'bytes': result['bytes'], 'sha': file_sha[:8], 'delivered': remaining})
        return result

    def _origin_read_ref(self, s: Session, actor: str, path: str, file_sha: str) -> str:
        """同一文件（同一 sha）**首读那件**的 artifact ref（批87 原文 provenance）。

        机械求值（零 LLM、零猜）：账上 `tool.returned` 里，本 actor 在同一 path
        上**成功读过**（非判重派生件）的那件——取**最早**一件的 out_hash。
        读不到（首读没落账／旧账缺件）⇒ 空串（调用方照旧：指针只能指派生件，
        expand 据派生标记如实报 gap——**不猜、不造**）。
        """
        if not path or not file_sha:
            return ''
        best = ''
        for ev in s.ledger.events:
            if ev.get('type') != 'tool.returned':
                continue
            payload = ev.get('payload') or {}
            if str(payload.get('actor') or '') != actor:
                continue
            if str(payload.get('tool') or '') not in ('read_file', 'dump'):
                continue
            out_hash = str(payload.get('out_hash') or '')
            if not out_hash:
                continue
            try:
                blob = s.artifacts.get(out_hash)
            except Exception:
                continue
            if not isinstance(blob, dict):
                continue
            if devices.is_derived_notice(blob):
                continue
            got_path = ctxmod.normalize_path(str(blob.get('path') or payload.get('path') or ''), s.work)
            if not got_path or got_path != path:
                continue
            span = blob.get('span') if isinstance(blob.get('span'), dict) else {}
            sha = str(span.get('file_sha') or blob.get('sha') or '')
            if sha and file_sha and (sha != file_sha):
                continue
            if not best:
                best = out_hash
        return f'artifact:{best}.json' if best else ''

    def _record_read_call(self, s: Session, agent: dict, step: dict, turn: int, tool: str, args: dict, result: dict, summary: dict) -> None:
        """按网关同形补两笔账：fold 能从 args_ref 还原入参、从 out_hash 取回结果。"""
        args_hash = sha16(canonical_json({'tool': tool, 'args': args}))
        s.ledger.append('tool.invoked', {'actor': agent['id'], 'tool': tool, 'args_ref': s.artifacts.put(args), 'args_hash': args_hash, 'turn': turn, 'step': step['id']})
        out_hash = s.artifacts.put(result)
        s.ledger.append('tool.returned', {'actor': agent['id'], 'tool': tool, 'args_hash': args_hash, 'out_hash': out_hash, 'unc': 0.0, 'step': step['id'], 'summary': summary})

    def _after_tool(self, s: Session, agent: dict, step: dict, turn: int, tool: str, args: dict, result: dict) -> dict:
        """工具返回后落取数账（读账／需求账／不足声明）；返回可能被改写的结果。"""
        actor = agent['id']
        if tool == 'declare_unknown':
            return self._handle_declaration(s, agent, step, turn, args, result)
        if result.get('rejected'):
            self._mirror_tool_rejection(s, agent, step, turn, tool, result)
            return result
        if tool in ('read_file', 'dump'):
            raw = result.get('path') or args.get('path')
            path = ctxmod.normalize_path(str(raw or ''), s.work)
            if path:
                span = result.get('span') if isinstance(result.get('span'), dict) else None
                row = {'actor': actor, 'step': step['id'], 'turn': turn, 'tool': tool, 'path': path, 'raw_path': str(raw or '')}
                if span:
                    row.update({'span': span, 'file_sha': str(span.get('file_sha') or result.get('sha') or ''), 'span_basis': str(result.get('span_basis') or ('whole-file' if not result.get('ranged') else 'ranged')), 'whole': tool == 'dump' or not bool(result.get('ranged'))})
                    if result.get('repeated'):
                        row['repeated'] = True
                    if 'delivered' in result:
                        row['delivered'] = self._span_pairs(result['delivered'])
                    else:
                        row['delivered'] = self._span_pairs(span)
                    if result.get('incremental'):
                        row['incremental'] = True
                else:
                    row.update({'invalid': True, 'file_sha': str(result.get('sha') or '')})
                s.ledger.append('evidence.read', row)
        elif tool == 'expand':
            ref = str(result.get('ref') or args.get('ref') or '')
            mapped = self._expand_source(s, ref)
            path = ctxmod.normalize_path(mapped, s.work) if mapped else ref
            if mapped and isinstance(result.get('span'), dict):
                result['span'].setdefault('source_path', path)
            if path:
                span = result.get('span') if isinstance(result.get('span'), dict) else None
                row = {'actor': actor, 'step': step['id'], 'turn': turn, 'tool': 'expand', 'path': path, 'ref': ref, 'mapped': bool(mapped)}
                if span:
                    row.update({'span': span, 'file_sha': str(span.get('file_sha') or result.get('sha') or ''), 'span_basis': str(result.get('span_basis') or 'artifact-doc'), 'whole': int(span.get('start', 0)) == 1 and int(span.get('end', -1)) == int(span.get('total_lines', -2)) and (not result.get('truncated'))})
                else:
                    row.update({'invalid': True, 'file_sha': str(result.get('sha') or '')})
                s.ledger.append('evidence.read', row)
        elif tool == 'run_tests' and (not result.get('passed')):
            files: list[str] = []
            for raw in result.get('stack_files', []) or []:
                n = ctxmod.normalize_path(str(raw), s.work)
                if n and n not in files:
                    files.append(n)
            if files:
                s.ledger.append('evidence.required', {'actor': actor, 'step': step['id'], 'turn': turn, 'tool': 'run_tests', 'files': files, 'source_run': s.artifacts.put(result)})
        return result

    @staticmethod
    def _mirror_tool_rejection(s: Session, agent: dict, step: dict, turn: int, tool: str, result: dict) -> None:
        """非致命工具拒收 → 拒文即时送达（bench 复核批，2026-12-04）。

        病根（四题复核 trace 审计实锤，marshmallow 局2 s4057e49ec1：propose_patch
        拒文全轮零命中、search 拒因迟到 3 轮）：拒文只随 `tool.rejected` 落账＋在
        history 里搭车——history 是内存面，两条蒸发路：① ctx 装配时该工具小节被
        份额挤掉（审计环⑤「缺节」），那一轮整条不可见；② 步内没有下一轮（被拒的
        propose_patch 也计入 AGT-07 版数、当场机械收口），整步再没人看见。

        修法照 apply 打回同款（P1.5 先例）：拒文镜像成
        `final.rejected{rule: AGT-03, notice}`——复用既有事件型（EXEC2 闭集不扩），
        下一轮由 `_missing_notices` 经 notices 通道投递（chat／ctx 两臂都进的
        真送达通道），已投不重投（`_rejection_delivered` 按账现算）。

        两条边界（`apply_step` 计数错位教训的位面纪律）：
          - `step` 带**模型正在跑的本步** id（`step["id"]`）——与 `_missing_notices`
            的对表键一致；不带 `apply_step` 键 ⇒ 不进 `_bounce_apply_rejection`
            的打回计数（那边按 `apply_step` 过滤）。
          - `task_done` 不镜像：MOD-06 设备已自落 `final.rejected`（带机械差集
            清单）；`_missing_notices` 只认最后一条，重复投递会顶掉那条精确清单。
        """
        if tool == 'task_done':
            return
        detail = str(result.get('error') or result.get('detail') or '').strip()
        if not detail:
            return
        s.ledger.append('final.rejected', {'rule': APPLY_BOUNCE_RULE, 'actor': agent['id'], 'step': step['id'], 'turn': int(turn), 'tool': tool, 'detail': detail[:300], 'notice': f'【工具拒收·{tool}】{detail}'})

    def _handle_declaration(self, s: Session, agent: dict, step: dict, turn: int, args: dict, result: dict) -> dict:
        """校验 declare_unknown 的差集（CTX-19）；不合即落 unknown.rejected。"""
        actor = agent['id']
        st = fold(s)
        expected = ctxmod.missing_required(self._required_paths(st, actor), self._read_paths(st, actor))
        reason = str(args.get('reason', '')).strip()
        missing = args.get('missing', None)
        detail = ''
        got: list[str] = []
        if result.get('rejected'):
            detail = str(result.get('error') or 'declare_unknown 被设备拒')
        elif not isinstance(missing, list):
            detail = 'declare_unknown 缺 missing（必须列出差集，空表也须显式给）'
        else:
            got = [ctxmod.normalize_path(str(x), s.work) for x in missing]
            got = [x for x in got if x]
            if sorted(set(got)) != sorted(set(expected)):
                detail = f'missing 与差集不符：声明 {got}，按账本应为 {expected}（CTX-19）'
        if detail:
            s.ledger.append('unknown.rejected', {'actor': actor, 'step': step['id'], 'turn': turn, 'rule': 'CTX-19', 'reason': reason, 'missing': got, 'missing_expected': expected, 'detail': detail})
            return {'rejected': True, 'rule': 'CTX-19', 'error': detail, 'missing_expected': expected}
        s.ledger.append('unknown.declared', {'actor': actor, 'step': step['id'], 'turn': turn, 'reason': reason, 'missing': expected, 'source': 'tool'})
        return result

    def _reject_final(self, s: Session, step: dict, agent: dict, turn: int, response: dict) -> bool:
        """交卷闸：返回 True＝拒收（下一轮回炉），False＝放行。

        放行条件（CTX-18）：要求集为空、或已覆盖、或已声明不足。声明不足必须带
        与账本差集一致的 `missing`（CTX-19）；final 自带 `unknown:true` 也走同一
        校验。写手岗位未覆盖又没声明 → 落 `final.rejected{rule:CTX-18}`；重试
        `EVIDENCE_RETRIES` 次仍不过 → 抛 Reject，由 advance 落 `task.failed`。
        """
        actor = agent['id']
        st = fold(s)
        required = self._required_paths(st, actor)
        read = self._read_paths(st, actor)
        missing = ctxmod.missing_required(required, read)
        if response.get('unknown') is True:
            raw = response.get('missing')
            got = [] if not isinstance(raw, list) else [n for n in (ctxmod.normalize_path(str(x), s.work) for x in raw) if n]
            if not isinstance(raw, list) or sorted(set(got)) != sorted(set(missing)):
                s.ledger.append('final.rejected', {'rule': 'CTX-19', 'actor': actor, 'step': step['id'], 'turn': turn, 'missing': got, 'missing_expected': missing, 'detail': 'final 声明 unknown 但 missing 与账本差集不符', 'notice': self._notice_text('CTX-19', missing or got)})
                return True
            s.ledger.append('unknown.declared', {'actor': actor, 'step': step['id'], 'turn': turn, 'reason': str(response.get('text', ''))[:500], 'missing': missing, 'source': 'final'})
            return False
        if not self._is_writer(agent):
            return False
        declared = False
        for p in st.get('declared_unknown', []):
            if p.get('actor') != actor:
                continue
            got = [n for n in (ctxmod.normalize_path(str(x), s.work) for x in p.get('missing') or []) if n]
            if sorted(set(got)) == sorted(set(missing)):
                declared = True
        if not required or not missing or declared:
            return False
        prior = sum((1 for p in st.get('final_rejected', []) if p.get('actor') == actor and p.get('step') == step['id'] and (str(p.get('rule') or '') in EVIDENCE_GATE_RULES)))
        s.ledger.append('final.rejected', {'rule': 'CTX-18', 'actor': actor, 'step': step['id'], 'turn': turn, 'missing': missing, 'required': required, 'read': read, 'notice': self._notice_text('CTX-18', missing)})
        if prior + 1 >= EVIDENCE_RETRIES:
            raise Reject('CTX-18', f"取数覆盖重试用尽：还差 {'、'.join(missing)}", 'real')
        return True

    def _record_answer(self, s: Session, agent: dict, step: dict, turn: int, response: dict) -> None:
        """把模型回答正文存入会话物件库，账上记 `response_ref` 与全宽 `response_sha256`。

        为什么不在 `gateway.model_call` 里顺手做：`gateway.py` 不在批 4A 允许改动面。
        故回答留底落成紧邻 `model.responded` 的配对事件 `model.answered`（同
        actor／turn／step）：旧 16 位 `response_hash` 原样留在 `model.responded`，
        新全宽指纹与原文指针在 `model.answered`——旧读者不受影响，新复核有原文可算。

        写入口即自检（fail-closed）：入库再取回，规范形必须与回答原文逐字相同；
        对不上就抛 EngineError，不许记一个「复核时必然对不上」的指针。
        """
        text = canonical_json(response)
        ref = s.artifacts.put(response)
        try:
            back = canonical_json(s.artifacts.get(ref))
        except Exception as exc:
            raise EngineError(f'回答原文入库后取不回：{exc}（批 4A：不记对不上的指纹）') from exc
        if back != text:
            raise EngineError('回答原文入库后规范形变了（批 4A：不留对不上的指纹）')
        digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
        s.ledger.append('model.answered', {'actor': agent['id'], 'turn': turn, 'step': step['id'], 'response_ref': ref, 'response_sha256': digest, 'response_hash': digest[:16]})

    def _record_rendered(self, s: Session, agent: dict, step: dict, turn: int, provider, response: dict, starved: bool=False) -> None:
        """body 入物件库＋落 `model.rendered`（CTX-17／CTX-03）。

        为什么是配对事件而不是塞进 `model.requested`：网关在**调用模型之前**就落
        `model.requested`（gateway.py：预算须事前拦），那时 body 还不存在；
        `gateway.py` 不在批 2a 允许改动面。故 body 面落成紧邻的配对事件
        （同 actor／turn／step），与 `model.requested` 合读即得完整请求面。
        剧本演员不发 HTTP body（无 `last_body`），不落此事件。
        """
        body = getattr(provider, 'last_body', '')
        body_hash = getattr(provider, 'last_body_hash', '')
        if not isinstance(body, str) or not body or (not body_hash):
            return
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            raise EngineError(f'HTTP body 不是 JSON：{exc}') from exc
        body_ref = s.artifacts.put(payload)
        if canonical_json(s.artifacts.get(body_ref)) != body:
            raise EngineError('HTTP body 入库后规范形变了（CTX-17：不记对不上的指纹）')
        if hashlib.sha256(body.encode('utf-8')).hexdigest() != body_hash:
            raise EngineError('端口自报的 body_hash 与 body 重算不符（CTX-17）')
        dropped = response.get('dropped_history') or {}
        s.ledger.append('model.rendered', {'actor': agent['id'], 'turn': turn, 'step': step['id'], 'body_hash': body_hash, 'body_ref': body_ref, 'renderer_version': str(getattr(provider, 'renderer_version', '')), 'dropped_history': int(dropped.get('count', 0)), 'dropped_out_hashes': [str(x) for x in dropped.get('out_hashes') or []], 'history_total': int(response.get('history_total', 0)), 'history_kept': int(response.get('history_kept', 0)), 'reshaped': bool(response.get('reshaped', False)) or bool(starved)})

    def _on_final(self, s: Session, st: dict, step: dict, agent: dict, response: dict, history: list, gw: Tools) -> None:
        proposals = [h for h in history if h['tool'] == 'propose_patch' and isinstance(h.get('result'), dict) and h['result'].get('path')]
        if proposals:
            prop = proposals[-1]['result']
            artifact = s.artifacts.put(prop)
            s.ledger.append('proposal.created', {'step': step['id'], 'path': prop['path'], 'artifact': artifact, 'old_sha': prop['old_sha'], 'new_sha': prop['new_sha'], 'diff_sha': sha16(prop.get('diff', ''))})
        gate = self._step_gate(st, step)
        if gate:
            eval_step = dict(step)
            eval_step['_gate_ctx'] = {'verdict': response.get('verdict'), 'history': history, 'selector': str(st.get('test_selector', '') or ''), 'command': self._gate_command(st)}
            outcome = gatesmod.evaluate(gate, s.work, agent, eval_step, self._run_tests_fn(s))
            verdict = outcome['verdict']
            refs = [h['out_hash'] for h in history if h['tool'] == 'run_tests']
            subject = self._subject_agent(st, step)
            evidence_id = gw.record_evidence(agent['id'], gate, verdict, subject, refs, detail=outcome.get('detail') or None)
            gw.evaluate_gate(gate, verdict, [evidence_id])
        s.ledger.append('step.finished', {'step': step['id'], 'agent': agent['id'], 'final': (response.get('text') or '')[:200]})

    def _subject_agent(self, st: dict, step: dict) -> str:
        if not st['proposals']:
            return ''
        produced_step = st['proposals'][-1]['step']
        for planned in self.plans[st['plan']]['steps']:
            if planned['id'] == produced_step:
                return planned['agent']
        return ''

    def _step_gate(self, st: dict, step: dict) -> str:
        """这一步该用哪个判据：只在步骤本来就挂门时才返回（不新增门）。

        给了任务类别＝类别的 gate 覆盖计划步骤上的 gate（同一个验收位换判据）；
        没给＝步骤自己的（旧行为）。
        """
        if not str(step.get('gate') or '').strip():
            return ''
        tc = str(st.get('task_class') or '').strip()
        if tc:
            defn = self.tasks.get(tc) or {}
            if defn.get('gate'):
                return str(defn['gate'])
        return str(step.get('gate') or '')

    def _gate_command(self, st: dict) -> str:
        tc = str(st.get('task_class') or '').strip()
        defn = self.tasks.get(tc) or {}
        return str(defn.get('command') or '')

    @staticmethod
    def _run_tests_fn(s: Session):
        return lambda selector=None: device_run_tests(s.work, selector=selector)

    def _intent_receipt(self, s: Session, gw: Tools, step: dict, result: dict | None, error: str='') -> None:
        """B6（2026-11-10）：意图拆解的外部用量 → B3 记账面（回执记账）。

        设备拿不到网关（`intent_decompose(root, text, options, ledger, actor, step)`
        没有 gateway 形参），所以由引擎在工具回执处补一层：树到手后把
        `readings` 里的云端用量转成 `external.requested`＋`external.called`
        （`gateway.external_call` 内已有单次／工牌／每会话三档预算与「先拒后账」），
        再按结局落 `intent.compiled`／`intent.reused`／`intent.degraded`——status
        报表的 `connected` 只认这两族事件（B3），没有它们就永远 false（B5-LIVE）。

        失败分支只落 `intent.degraded`（带 reason）：设备本身已 fail-closed 返回
        `rejected`，引擎照旧 `task.failed`；这条只是让「做了但没成」在报表里看得见。
        """
        actor = step['agent']
        step_id = step['id']
        if error:
            s.ledger.append('intent.degraded', {'actor': actor, 'step': step_id, 'name': 'intent_decompose', 'reason': str(error)[:300], 'phase': 'decompose'})
            return
        result = result or {}
        readings = result.get('readings')
        readings = dict(readings) if isinstance(readings, dict) else {}
        tokens_in, tokens_out, calls = _intent_usage(readings)
        tokens = tokens_in + tokens_out
        cache_hit = bool(readings.get('cache_hit'))
        pipeline_sha = str(result.get('pipeline_sha') or '')
        tree_sha16 = str(readings.get('tree_sha16') or '')
        echo = {'actor': actor, 'step': step_id, 'name': 'intent_decompose', 'contract': 'intent-contract@1', 'pipeline_sha': pipeline_sha, 'tree_sha16': tree_sha16, 'case_id': str(readings.get('case_id') or ''), 'case_seq': readings.get('case_seq'), 'nodes': _int_or_zero(readings.get('nodes')), 'depth': _int_or_zero(readings.get('depth')), 'edges': _int_or_zero(readings.get('edges'))}
        if cache_hit and (not (calls or tokens)):
            s.ledger.append('intent.reused', {**echo, 'cache_hit': True})
            return
        if calls or tokens:
            gw.external_call(actor, 'intent_decompose', tokens_in, tokens_out, {'step': step_id, 'source': 'intentpipe.readings', 'case_id': echo['case_id'], 'case_seq': echo['case_seq'], 'cache_hit': cache_hit, 'calls': calls, 'driver_sec': readings.get('driver_sec'), 'pipeline_sha': pipeline_sha, 'tree_sha16': tree_sha16, 'usage_reported': bool(tokens)})
        s.ledger.append('intent.compiled', {**echo, 'producer': 'external-intent-pipeline', 'calls': calls, 'tokens': tokens, 'tokens_in': tokens_in, 'tokens_out': tokens_out, 'cache_hit': cache_hit, 'input_match': readings.get('input_match'), 'input_substituted': bool(readings.get('input_substituted')), 'driver_sec': readings.get('driver_sec')})

    def _bounce_apply_rejection(self, s: Session, st: dict, step: dict, result: dict) -> None:
        """**apply 拒收打回**（bench 引擎修复批 P1.5，2026-12-04）。

        判据住本件常量＋计划件：`uses_proposal` 步的工具拒收（apply_patch 的
        「旧文件哈希对不上」等非致命拒——工具没落盘、工作区无半改）**不终局**：
          ① 拒因落 `final.rejected{rule: AGT-03}`（复用既有事件型，EXEC2 闭集
             不扩；照 CTX-18 打回同款——通知文本随事件落账，模型可见层由
             `_missing_notices` 在产提案步骤的下一轮投递，已投不重投）；
          ② 有界回炉：直接重入**产提案的那一步**（proposal.created 载荷的
             `step` 指回它——数据驱动，不硬编码步骤名），模型按现状重新提案；
          ③ 上限耗尽 ⇒ raise Reject（advance 落 task.failed——照旧终局），
             reason 写明「拒收打回用尽」。
        """
        detail = str(result.get('error') or '工具失败')
        plan_row = dict(self.plans.get(str(st.get('plan') or '')) or {})
        try:
            limit = int(plan_row.get('apply_retry_max', DEFAULT_APPLY_RETRY_MAX))
        except (TypeError, ValueError):
            limit = DEFAULT_APPLY_RETRY_MAX
        step_id = str(step.get('id') or '')
        prior = sum((1 for p in st.get('final_rejected', []) if p.get('rule') == APPLY_BOUNCE_RULE and p.get('apply_step') == step_id))
        if prior + 1 > max(0, limit):
            raise Reject(APPLY_BOUNCE_RULE, f'apply 拒收打回用尽（{prior} 次）：{detail}', 'real')
        prop = st['proposals'][-1] if st['proposals'] else None
        producing_step_id = str((prop or {}).get('step') or '') if isinstance(prop, dict) else ''
        producing_step = next((dict(r) for r in self.plans[str(st.get('plan') or '')]['steps'] if str(r.get('id') or '') == producing_step_id), None)
        writer_actor = str((producing_step or {}).get('agent') or 'writer')
        notice = f'{APPLY_REJECT_NOTICE_MARK}上一版补丁没能落盘——apply_patch 拒收：{detail}。请按目标文件的**当前现状**重新 propose_patch（先重读目标文件段再引用；大段修改可改用 write_file 整文件落笔），再交卷。'
        s.ledger.append('final.rejected', {'rule': APPLY_BOUNCE_RULE, 'actor': writer_actor, 'step': producing_step_id or step_id, 'detail': detail[:300], 'notice': notice, 'apply_step': step_id})
        if producing_step is None:
            raise Reject(APPLY_BOUNCE_RULE, f'apply 拒收且产提案步骤读不出：{detail}', 'real')
        self._run_agent(s, fold(s), producing_step)

    def _run_tool_step(self, s: Session, st: dict, step: dict) -> None:
        gw = self._gateway(s, st, step)
        agent_id = step['agent']
        tool = step['tool']
        args = dict(step.get('args', {}))
        if tool == 'preflight':
            args.setdefault('task', str(st.get('task') or ''))
        if step.get('uses_proposal'):
            if not st['proposals']:
                s.ledger.append('task.failed', {'rule': 'AGT-03', 'reason': '没有可落盘的补丁', 'reason_code': 'real'})
                return
            prop = s.artifacts.get(st['proposals'][-1]['artifact'])
            args.update({'path': prop['path'], 'expected_old_sha': prop['old_sha']})
            if prop.get('kind') == 'replace':
                args.update({'old': prop.get('old'), 'new': prop.get('new')})
            else:
                args['new_content'] = prop['new_content']
        if tool == 'git_commit':
            tree = gw.invoke(agent_id, 'git_tree', {}, step=step['id'])['tree']
            message = str(args.get('message', 'fix: {task}')).format(task=st['task'], session=s.dir.name)
            args = {'message': message, 'tree': tree}
        result = gw.invoke(agent_id, tool, args, step=step['id'])
        if tool == 'intent_decompose':
            self._intent_receipt(s, gw, step, result, str(result.get('error') or '') if result.get('rejected') else '')
        if result.get('rejected'):
            if step.get('uses_proposal'):
                self._bounce_apply_rejection(s, st, step, result)
                return
            s.ledger.append('task.failed', {'rule': 'PREFLIGHT' if tool == 'preflight' else 'AGT-03', 'reason': result.get('error', '工具失败'), 'reason_code': 'real' if tool == 'preflight' else 'env'})
            return
        if tool == 'preflight':
            stack = list(result.get('stack') or [])
            files: list[str] = []
            for row in stack:
                n = ctxmod.normalize_path(str(row.get('path', '')), s.work)
                if n and n not in files:
                    files.append(n)
            test_row: dict = {}
            te = result.get('test_evidence')
            if isinstance(te, dict) and te.get('symbol') and te.get('source_text'):
                evidence_text = ctxmod.test_evidence_text(te)
                if evidence_text:
                    payload = {'path': str(te.get('path') or ''), 'symbol': str(te.get('symbol') or ''), 'span': te.get('span') or {}, 'source_text': str(te.get('source_text') or ''), 'failure_excerpt': str(te.get('failure_excerpt') or ''), 'text': evidence_text}
                    digest = s.artifacts.put(payload)
                    test_row = {'path': payload['path'], 'symbol': payload['symbol'], 'span': payload['span'], 'artifact': f'artifact:{digest}.json'}
            s.ledger.append('evidence.required', {'actor': agent_id, 'step': step['id'], 'turn': 0, 'tool': 'preflight', 'files': files, 'stack': stack, 'frames': list(result.get('frames') or []), 'locator': list(result.get('locator') or []), 'test_evidence': test_row, 'source_run': s.artifacts.put(result), 'audience': 'builder'})
        s.ledger.append('step.finished', {'step': step['id'], 'agent': agent_id, 'final': self._result_text(tool, result)})

    @staticmethod
    def _result_text(tool: str, result: dict) -> str:
        if tool == 'preflight':
            te = result.get('test_evidence') if isinstance(result.get('test_evidence'), dict) else {}
            test_note = f"，测试证据 {te.get('symbol')}" if te.get('symbol') else ''
            return f"预检{('过' if result.get('passed') else '不过')}：stack {len(result.get('stack') or [])} 帧，locator {len(result.get('locator') or [])} 条{test_note}，树未动"
        if tool == 'apply_patch':
            return f"已落盘 {result.get('path')}（{result.get('new_sha')}）"
        if tool == 'git_commit':
            return f"已提交 {result.get('commit', '')[:12]}（{result.get('branch')}）"
        if tool == 'git_rollback':
            return f"已回滚到 {result.get('reset_to', '')[:12]}"
        return json.dumps(result, ensure_ascii=False)[:180]

    def _plan_requires_task_done(self, st: dict) -> bool:
        """计划里只要有工牌带 task_done，收尾就必须有 task.done（MOD-06 执法）。

        旧计划（fix_bug*）的写手／验收员工牌都没有这件，故行为逐字节不变；
        新计划（recreate_loop 的 builder）带它，就不能靠一句 final 蒙混收工。
        """
        plan = self.plans.get(str(st.get('plan') or '')) or {}
        for step in plan.get('steps') or []:
            agent = self.agents.get(str(step.get('agent') or '')) or {}
            if 'task_done' in (agent.get('tools') or []):
                return True
        return False

    def _judge_and_finish(self, s: Session, st: dict, agent: dict | None=None, step: dict | None=None, accept_timeout_s: float=ACCEPT_CMD_TIMEOUT_S) -> str:
        """task_done 全过后的收工口（工单批）：无工单会话＝旧行为直收；工单会话
        先逐条跑包线内验收命令（现有 shell 工具面）落 batch.judged（verdict 三值：
        退出码 0＝pass、非 0＝fail、命令跑不了＝unknown），pass 才许 completed；
        fail／unknown 落 AGT-20 失败证据（引用式：命令全文＋输出进物件库，账上
        只存引用）。

        打回重试机关批（2026-11-13）：**fail 不再当场判死**——
          ① verdict=unknown（命令跑不了）→ 退人：发 ask_user 问「验收命令无法
             执行：…，人工检查后继续或终止」；unknown 不计重试次数、不进重试循环；
          ② verdict=fail 且累计含 fail 批数 ≤ 上限 → **打回**：构造【验收打回】
             notice 注入下一轮（builder 继续 build 步循环，不重走 plan 步、
             工单不重封）；上限从计划档现读（0＝关＝现行行为逐字节不变）；
          ③ 累计含 fail 批数 ＞ 上限 → 终局 task.failed，reason「验收不过：第 N 批
             含 fail；本轮挂 M 条…」（R-04 双数标单位）；账上保留全部 N 组
             batch.judged（重放可见全程）。

        返回值＝出口信号：`"finish"`（终局）／`"retry"`（打回，继续本步）／
        `"ask_user"`（退人，等操作员）。"""
        if not st.get('workorder_sealed'):
            self._finish(s, st)
            return 'finish'
        try:
            policy = womod.load_policy()
            kinds = womod.event_kinds(policy)
        except WorkorderError as exc:
            s.ledger.append('task.failed', {'rule': 'AGT-19', 'reason': f'判卷判据读不了（fail-closed）：{exc}', 'reason_code': 'judge'})
            return 'finish'
        envelope = st.get('workorder')
        if envelope is None:
            wo_ref = str(st.get('wo_ref') or '')
            try:
                envelope = womod.read_workorder_file(wo_ref) if wo_ref else None
            except WorkorderError:
                envelope = None
        if not isinstance(envelope, dict):
            s.ledger.append('task.failed', {'rule': 'AGT-19', 'reason': '封口包线取不回（sealed 事件认不出且无工单件可读）', 'reason_code': 'judge'})
            return 'finish'
        for value in ('pass', 'fail', 'unknown'):
            if value not in policy['verdict_values']:
                s.ledger.append('task.failed', {'rule': 'AGT-19', 'reason': f"政策件 verdict_values 缺协议值 {value!r}：{policy['verdict_values']}", 'reason_code': 'judge'})
                return 'finish'
        for render_cmd in self._render_cmds(st):
            _v, receipt = self._run_accept_cmd(s, render_cmd)
            s.ledger.append('render.mechanical', {'cmd': render_cmd, 'exit_code': receipt.get('exit_code'), 'auto': True, 'actor': str((agent or {}).get('id') or 'engine'), 'step': str((step or {}).get('id') or '')})
        pending: list[dict] = []
        for row in envelope.get('accept_cmds') or []:
            if not isinstance(row, dict):
                cmd = ''
                provenance = ''
                verdict, receipt = ('unknown', {'error': '验收命令行不合形（非 dict 行）：' + _accept_row_repr(row), 'cmd': '', 'exit_code': None})
            else:
                cmd = str(row.get('cmd') or '')
                provenance = str(row.get('provenance') or '')
                verdict, receipt = self._run_accept_cmd(s, cmd, timeout_s=accept_timeout_s)
            pending.append({'cmd': cmd, 'provenance': provenance, 'verdict': verdict, 'receipt': receipt})
        prior = judged_batches(s)
        prev_rows = list(prior[-1]) if prior else []
        row_fps = [sha16(canonical_json({'cmd': item['cmd'], 'pos': _error_position(item['receipt'])})) for item in pending]
        cur_rows = [{'verdict': item['verdict'], 'exit_code': (item['receipt'] or {}).get('exit_code'), 'evidence_ref': '', 'jf_fp': fp} for item, fp in zip(pending, row_fps)]
        delta = coldface.batch_delta(prev_rows, cur_rows)
        attempt_fp = sha16(canonical_json(sorted([{'cmd': item['cmd'], 'out_sha': str((item['receipt'] or {}).get('out_sha') or '')} for item in pending], key=lambda row: row['cmd'])))
        streak = _jf_streak(prior, cur_rows)
        judged_rows: list[dict] = []
        for item, fp in zip(pending, row_fps):
            evidence = {'cmd': item['cmd'], 'provenance': item['provenance'], 'receipt': item['receipt'], 'rule': 'AGT-20'}
            try:
                payload = _judged_payload(policy, verdict=item['verdict'], exit_code=(item['receipt'] or {}).get('exit_code'), evidence_ref='artifact:' + s.artifacts.put(evidence) + '.json', sealed_hash=str(envelope.get('sealed_hash') or ''), attempt_fp=attempt_fp, delta_ref='jd:' + sha16(canonical_json(delta)), jf_fp=fp, jf_streak=streak)
            except WorkorderError as exc:
                s.ledger.append('task.failed', {'rule': 'AGT-19', 'reason': f'判卷载荷不合闭集（拒载，fail-closed）：{exc}', 'reason_code': 'judge'})
                return 'finish'
            judged_rows.append(s.ledger.append(kinds['judged'], payload)['payload'])
        st = dict(st)
        st['batch_judged'] = judged_rows
        unknown_rows = [row for row in judged_rows if str(row.get('verdict') or '') == 'unknown']
        fail_rows = [row for row in judged_rows if str(row.get('verdict') or '') == 'fail']
        if unknown_rows:
            self._ask_human_for_unknown(s, st, agent, step, unknown_rows)
            return 'ask_user'
        if fail_rows:
            limit = self._accept_retry_max(st)
            fail_n = _fail_batch_count(s)
            if limit > 0 and fail_n <= limit:
                return 'retry'
            if limit > 0:
                self._finish(s, st, fail_reason=self._exhausted_reason(s, fail_n, fail_rows))
                return 'finish'
        self._finish(s, st)
        return 'finish'

    def _accept_retry_max(self, st: dict) -> int:
        """验收打回重试上限（从**计划档现读**；0＝关）。

        判据住数据件（`runtime/agents/plan.toml` 的 `[plan.recreate_loop]`
        `accept_retry_max`），加载即验（`policy.load_plan` 拒非整数与负数，
        失败关闭）。计划没声明＝0＝关——现行「fail 即终局」行为逐字节不变。
        """
        plan = self.plans.get(str(st.get('plan') or '')) or {}
        return _int_or_zero(plan.get('accept_retry_max'))

    @staticmethod
    def _judged_evidence(s: Session, row: dict) -> dict:
        """判卷证据（AGT-20 引用式）：账上只存引用，正文在物件库；取不到即空表。"""
        ref = str(row.get('evidence_ref') or '')
        if not ref:
            return {}
        try:
            ev = s.artifacts.get(ref)
        except Exception:
            return {}
        return ev if isinstance(ev, dict) else {}

    def _red_items(self, s: Session, rows: list[dict]) -> list[str]:
        """红命令逐条点名（R-01 混合批与打回耗尽共用的 reason 素材）：
        `命令原文 → 退出码`——命令正文在物件库（AGT-20 引用式），从判卷行的
        evidence_ref 取；取不回即「命令缺失」，如实记。"""
        items: list[str] = []
        for row in rows:
            ev = self._judged_evidence(s, row)
            cmd = str(ev.get('cmd') or '')
            code = row.get('exit_code')
            items.append(f"{cmd or '（命令缺失）'} → 退出码 {code}")
        return items

    def _exhausted_reason(self, s: Session, fail_n: int, fail_rows: list[dict]) -> str:
        """重试耗尽的终局 reason（R-04 双数标单位）：「验收不过：第 {fail_n} 批
        含 fail；本轮挂 {len(items)} 条：…」——两个数各标单位（批＝账上含 fail
        的判卷批数、条＝本批挂掉的命令条数），都可从账面重算（考题见
        test_fv_phase1：_fail_batch_count 与末批 fail 行数）。"""
        items = self._red_items(s, fail_rows)
        head = f'验收不过：第 {fail_n} 批含 fail；本轮挂 {len(items)} 条'
        return head + '：' + '；'.join(items) if items else head

    def _ask_human_for_unknown(self, s: Session, st: dict, agent: dict | None, step: dict | None, unknown_rows: list[dict]) -> None:
        """④ unknown（命令跑不了）→ 退人：发 ask_user 问「验收命令无法执行：…，
        人工检查后继续或终止」（批 40 先例，操作员环已有）。

        设备只落 `question.asked`；停在哪一步由引擎折叠账本得出（awaiting_input）。
        unknown **不计重试次数**——人没裁之前不许把额度花在跑不了的命令上。
        """
        items: list[str] = []
        for row in unknown_rows:
            ev = self._judged_evidence(s, row)
            receipt = ev.get('receipt') or {}
            cmd = str(ev.get('cmd') or '')
            why = str(receipt.get('error') or '命令跑不了（设备拒／OS 错）')
            items.append(f"{cmd or '（命令缺失）'}（{why}）")
        question = '验收命令无法执行：' + '；'.join(items) + '。请人工检查后继续或终止（继续＝修好后重跑验收；终止＝本单判死）。'
        devices.ask_user(s.work, question, options=['继续', '终止'], ledger=s.ledger, actor=str((agent or {}).get('id') or ''), step=str((step or {}).get('id') or ''))

    def _retry_material(self, s: Session, st: dict, agent: dict) -> dict | None:
        """打回材料（打回重试机关批 2026-11-13 ＋批⑳乙）：**投递资格＋证据素材**。

        返回 None＝本轮不投（未打回／额度耗尽／工具面缺 present+task_done／
        这一批打回已投过——照 wrapup_nudge 先例，每批恰投一次）。
        返回 dict＝`limit`（重试上限）／`fail_n`（累计含 fail 批数）／`items`（本批失败
        行逐条：命令原文＋退出码＋输出）／`refs`（证据引用，AGT-20）／`targets`（包线
        交付物路径）。

        材料与正文分开：通知面（旧字符帽）与证据面（法册 verify-result 段，无字符帽）
        取同一份材料——两处口径同源，不会一处有证据另一处没有。
        """
        limit = self._accept_retry_max(st)
        if limit <= 0:
            return None
        if not {"present", "task_done"}.issubset(set(agent.get("tools") or [])):
            return None
        batches = judged_batches(s)
        if not batches:
            return None
        last = batches[-1]
        fail_rows = [row for row in last if str(row.get('verdict') or '') == 'fail']
        if not fail_rows:
            return None
        fail_n = _fail_batch_count(s)
        if fail_n > limit:
            return None
        judged_kind = str(wo_event_kinds().get('judged') or '')
        last_idx = -1
        for idx, ev in enumerate(s.ledger.events):
            if judged_kind and ev['type'] == judged_kind:
                last_idx = idx
        for ev in s.ledger.events[last_idx + 1:]:
            if ev['type'] == 'model.requested' and ev['payload'].get(RETRY_KICK_MARK):
                return None
        items: list[dict] = []
        refs: list[str] = []
        for row in fail_rows:
            ev = self._judged_evidence(s, row)
            receipt = ev.get('receipt') or {}
            cmd = str(ev.get('cmd') or '')
            out = str(receipt.get('stdout') or '')
            err = str(receipt.get('stderr') or '')
            if err:
                out = f'{out}\n{err}' if out else err
            items.append({'cmd': cmd, 'exit_code': row.get('exit_code'), 'out': out})
            ref = str(row.get('evidence_ref') or '')
            if ref:
                refs.append(ref)
        return {'limit': limit, 'fail_n': fail_n, 'items': items, 'refs': refs, 'targets': [row['path'] for row in self._wo_target_rows(st)]}

    def _retry_text(self, mat: dict, *, cap: int | None) -> str:
        """打回正文（四件：失败命令＋退出码／输出／证据引用／包线＋剩余次数）。

        `cap`＝输出尾部字符帽（非 ctx 面的旧口径，ACCEPT_RETRY_OUTPUT_MAX）——
        逐字节照旧；`cap=None`＝**不截**（批⑳乙证据面）：长度由法册 verify-result
        的单元预算管（超单元转指针卡，kind 不换装）。
        """
        limit = int(mat['limit'])
        fail_n = int(mat['fail_n'])
        lines = [f'【验收打回】第 {fail_n} 次验收不过（累计含 fail 批数 {fail_n}，上限 {limit}），打回重做——剩余可重试 {limit - fail_n} 次。']
        lines.append('失败命令与退出码：')
        bodies: list[str] = []
        for item in mat['items']:
            lines.append(f"- {item['cmd'] or '（命令缺失）'} → 退出码 {item['exit_code']}")
            if item['out']:
                bodies.append(str(item['out']))
        body = '\n'.join(bodies)
        refs = list(mat['refs'])
        pointer = '（完整输出见证据引用 ' + '、'.join(refs) + '——AGT-20 证据在物件库，不复制全文）' if refs else '（本批无输出可引）'
        if cap is None:
            header = '验收输出（全文）：'
            tail = body
        else:
            header = f'输出尾部（末 {cap} 字符内）：'
            room = cap - len(header) - len(pointer) - 2
            if room < 0:
                room = 0
            tail = body[-room:] if room else ''
        lines.append(header)
        if tail:
            lines.append(tail)
        lines.append(pointer)
        targets = list(mat['targets'])
        envelope_line = '工单包线仍有效：交付物必须落位工单钉死路径'
        if targets:
            envelope_line += f"（{'、'.join(targets)}）"
        lines.append(envelope_line)
        lines.append('改完重新 present＋task_done 交卷（包线内验收命令逐条原样重跑）。')
        return '\n'.join(lines)

    def _retry_notice(self, s: Session, st: dict, agent: dict) -> str | None:
        """验收打回通知（打回重试机关批，2026-11-13）——fail 不判死，打回 builder。

        四件（定死）：
          ① 失败命令原文＋退出码；
          ② 输出尾部（**截上限 2000 字符**，超出以 evidence_ref 指针引路——
             AGT-20 证据已在物件库，不复制全文）；
          ③ 「工单包线仍有效：交付物必须落位工单钉死路径」一句（与
             `_envelope_notice` **同锚**：同一份封口冻结的 targets）；
          ④ 剩余重试次数。

        触发条件（全满足才投）：
          ① 账上最后一批判卷含 fail（打回待处理）；
          ② 重试额度未耗尽（累计含 fail 批数 ≤ 上限；上限 0＝关，本件不投）；
          ③ 本步能力面持有 present＋task_done（能交卷的才谈得上重交）；
          ④ 这一批打回还没投过——最后一批判卷之后没有带 `retry_kick` 标记的
             `model.requested`（每批打回恰投一次，照 wrapup_nudge 先例）。

        批⑳乙：本件是**通知面**（无装配面的旧路径，字面逐字节照旧）。证据面走
        `verify-result` 段类装配投递——见 `_retry_evidence`。
        """
        mat = self._retry_material(s, st, agent)
        return self._retry_text(mat, cap=ACCEPT_RETRY_OUTPUT_MAX) if mat else None

    def _retry_evidence(self, s: Session, st: dict, agent: dict) -> str | None:
        """验收打回证据（批⑳乙）——回灌给工人的**段内容**。

        与通知面同源（同一份材料），但**不进字符帽**：长度由法册 verify-result 的
        单元预算（min(单元 12000, 份额 .12×本轮装配预算)）管，超单元照 CTX-16 转
        指针卡（原文落物件库、卡带 ref／preview、kind 不换装）——evidence_ref 指针
        机制（AGT-20）即其自然延伸。返回 None＝本轮不投（资格判据与通知面同口径）。
        """
        mat = self._retry_material(s, st, agent)
        return self._retry_text(mat, cap=None) if mat else None

    def _render_cmds(self, st: dict) -> list[str]:
        """验收前的机械重渲命令表（盖章批，判据住 tasks.toml render_cmds）。

        只对声明了本键的任务类别生效（现役＝task.construction）；键缺/空表＝
        旧行为逐字节不变（其他类别零渲染）。渲失败不拦验收——套件里投影
        新鲜度测试就是这一步的判官。"""
        tc = str(st.get('task_class') or '')
        defn = self.tasks.get(tc) or {}
        cmds = defn.get('render_cmds') or []
        if not isinstance(cmds, list):
            return []
        return [str(c) for c in cmds if str(c).strip()]

    def _accept_window(self, st: dict) -> float:
        """验收墙钟窗口（AGT-19 验收步三路共用：普通交付单调用／批次交付／轮尽
        自动交卷）。施工类 900s——selfhost-bridge law「墙钟钳放宽到 900s」的
        法定窗（会话面 20 道门跑不完 300s 钳；此前只接了自动交卷一路，普通
        交付两路漏接＝同族断链，自举工单①重跑 2026-11-15 补全），其余类别
        照旧 300s。类别名与 AGENTS 注入块同一读法。"""
        return ACCEPT_CMD_TIMEOUT_SELFHOST_S if str(st.get('task_class') or '') == 'task.construction' else ACCEPT_CMD_TIMEOUT_S

    @staticmethod
    def _run_accept_cmd(s: Session, cmd: str, timeout_s: float=ACCEPT_CMD_TIMEOUT_SELFHOST_S) -> tuple[str, dict]:
        """跑一条包线内验收命令（devices.shell，会话工作树内）：退出码 0＝pass、
        非 0＝fail、命令跑不了／超时＝unknown（诚实记，环境错≠题没做对——bench-law
        语义，施工类批 law/construction-class 2026-11-15 定死）。

        运行环境＝**白名单继承**（C-2 钥匙清洗，fv 一期 2026-11-15：
        ``inherit_env=True`` 走 devices._accept_env——PATH/HOME/TMPDIR/LANG/LC_*
        ＋语言工具链定位变量照实继承；SIH_*（含 SIH_MODELS_ROOT）／*_KEY／
        *_TOKEN 一律不入子进程。修前是整份环境照抄，注入的假 SIH_API_KEY 实测
        在验收子进程 env 里在场——命令输出全程入账入证据库，钥匙进了 env 就能
        被一条 `env` 命令抄进账。验收命令要吃模型根的，在命令里自带
        （``env SIH_MODELS_ROOT=… …``））。devices.shell 的模型面 SIH_* 清洗
        （防钥匙漏进输出）只对模型发起的 shell 调用生效；本面的命令来自**封口
        包线**（AGT-17 认准后冻结），不是模型在判卷时现编的。

        验收环境批（自举工单①重跑 2026-11-15 实证两断链的接线面）：``clamp_high=
        timeout_s``——验收钳顶＝请求值，900s 法定窗口落地（此前被批 44 [1,300]
        钳压回 300，requested=900／applied=300 实录）；登录档重置 PATH 的 `-l`
        已在设备面按验收面摘除（`-c`），继承环境才真正到子进程。
        """
        try:
            receipt = device_shell(s.work, cmd, timeout_s=timeout_s, inherit_env=True, clamp_high=timeout_s)
            if receipt.get('timed_out'):
                return ('unknown', receipt)
            verdict = 'pass' if int(receipt.get('exit_code', -1)) == 0 else 'fail'
            return (verdict, receipt)
        except Exception as exc:
            return ('unknown', {'error': str(exc)[:300], 'cmd': cmd, 'exit_code': None})

    def _finish(self, s: Session, st: dict, *, fail_reason: str='') -> None:
        """收口：task_done 等式＋工单心跳＋门＋预算，全过才 completed。

        `fail_reason`（打回重试机关批）：工单会话判卷不过时的 reason 覆盖——
        重试耗尽走「验收不过：第 N 批含 fail；本轮挂 M 条…」（R-04 双数标单位）；
        不覆盖＝照旧 AGT-19 原句（0＝关时逐字节不变）。
        """
        if st['done']:
            return
        reaped = reap_background_jobs(s.dir)
        if reaped:
            s.ledger.append('bg.reaped', {'job_ids': list(reaped), 'killed': len(reaped)})
        if not st.get('task_done') and self._plan_requires_task_done(st):
            s.ledger.append('task.failed', {'rule': 'MOD-06', 'reason': '本计划的工牌带 task_done，但收尾前没有一次成功的 task_done（交付等式未判，不许 completed）', 'reason_code': 'real'})
            return
        if st.get('workorder_sealed'):
            batches = judged_batches(s)
            rows = list(batches[-1]) if batches else []
            judged_pass = bool(rows) and all((str(p.get('verdict') or '') == 'pass' for p in rows))
            if not judged_pass:
                reason = fail_reason
                if not reason:
                    red = [p for p in rows if str(p.get('verdict') or '') != 'pass']
                    if red and any((str(p.get('verdict') or '') == 'pass' for p in rows)):
                        reason = '工单会话验收不过（一条挂即全挂，命令逐条）：' + '；'.join(self._red_items(s, red))
                    else:
                        reason = '工单会话无 batch.judged pass（包线内验收命令没判过，不许 completed）'
                s.ledger.append('task.failed', {'rule': 'AGT-19', 'reason': reason, 'reason_code': 'real'})
                return
        gate = st['gate']
        evidence_pass = any((e['verdict'] == 'pass' for e in st['evidence']))
        if gate and (gate['verdict'] != 'pass' or not evidence_pass):
            s.ledger.append('task.failed', {'rule': 'AGT-08', 'reason': '验收未过（门或证据不是 pass）', 'reason_code': 'real'})
            return
        tokens = spend_total(s)
        calls = sum((1 for ev in s.ledger.events if ev['type'] == 'tool.invoked'))
        s.ledger.append('task.completed', {'steps': list(st['done_steps']), 'tokens': tokens, 'tool_calls': calls})

    def approve(self, sid: str, approval_id: str, by: str, reason: str, resume: bool=True, auth: dict | None=None) -> dict:
        """人签一件待批事项（P0-1：**必须带可验证认证**）。

        认证不过即拒：**不落 `approval.granted`、不恢复会话**（`gw.grant` 在
        验签失败时抛 Reject，`advance` 压根不会被调到）。
        """
        s = self.session(sid)
        gw = self._gateway(s)
        gw.grant(approval_id, by, reason, auth=auth)
        if resume:
            self.advance(sid)
        return fold(self.session(sid))

    def answer(self, sid: str, text: str, by: str='', resume: bool=True) -> dict:
        """回答 ask_user 的问题：落 `question.answered`，再续跑。

        只认账上真有的待答题（与 approve 同构：判据来自账本，不来自入参）。
        """
        s = self.session(sid)
        st = fold(s)
        pending = st.get('pending_input')
        if not pending:
            raise EngineError('这个会话没有待回答的问题')
        answer = str(text or '').strip()
        if not answer:
            raise EngineError('回答不能为空')
        s.ledger.append('question.answered', {'question_id': str(pending.get('question_id') or ''), 'answer': answer, 'by': str(by or '')})
        if resume:
            self.advance(sid)
        return fold(self.session(sid))

    def rollback(self, sid: str) -> dict:
        s = self.session(sid)
        st = fold(s)
        base = st.get('base_commit')
        if not base:
            raise EngineError('这个会话没有 git 起点，回滚不了')
        gw = self._gateway(s)
        result = gw.invoke('applier', 'git_rollback', {'target': base}, step='rollback')
        s.ledger.append('session.rolled_back', {'target': base, 'head': result['head']})
        return fold(s)

    def _render_problems(self, session: Session) -> list[str]:
        """`model.rendered` 复核（CTX-17 所见即所哈希／CTX-03 丢弃留痕）。

        三道：
          1. body 物件可取、规范形重算 sha256 等于账上 64 位指纹（账只是引用，原文在物件库）；
          2. 截断记账可复算：`history_total - history_kept` 必须等于 `dropped_history`，
             真截了却记 0 即红（静默截断）；`dropped_out_hashes` 长度须与计数一致；
          3. 与 request 的绑定：同 renderer_version 时按存储的原 request 重渲染，
             body_hash 必须对得上——只改 body 再重算 body_hash 也会在这里被抓住。
             跨版本（提示词／模板已改）不重渲染，只做 1、2 两道（旧账不按新消息形判伪造）。
             重渲染不含传输态（席卡的 stream）——内容级比对剔除传输键后进行
             （bench 复核批 2026-12-04：仅 `stream` 不同＝绿，内容不同＝红）。
        """
        problems: list[str] = []
        events = session.ledger.events
        face: dict[int, dict] = {}
        requested_seen: set[int] = set()
        cur_asm: dict[str, dict] = {}
        cur_req: dict[str, tuple[int, dict, dict | None]] = {}
        for idx, ev in enumerate(events):
            p = ev['payload']
            etype = ev['type']
            actor = str(p.get('actor') or '')
            if etype == 'context.assembled':
                cur_asm[actor] = p
            elif etype == 'model.requested':
                cur_req[actor] = (idx, p, cur_asm.get(actor))
            elif etype == 'model.rendered':
                rq = cur_req.get(actor)
                if rq is not None:
                    requested_seen.add(idx)
                    face[idx] = rq[2] or {}
        current = provider_renderer_version()
        for i, ev in enumerate(events):
            if ev['type'] != 'model.rendered':
                continue
            p = ev['payload']
            key = (p.get('actor'), p.get('turn'))
            if i not in requested_seen:
                problems.append(f'#{i} model.rendered 无配对 model.requested（{key[0]} t{key[1]}）')
            body_hash = p.get('body_hash')
            ref = p.get('body_ref')
            if not _is_sha256(body_hash):
                problems.append(f'#{i} body_hash 不是 64 位十六进制（CTX-17 所见即所哈希）')
                continue
            if not isinstance(ref, str) or not ref.strip():
                problems.append(f'#{i} 缺 body_ref（CTX-17：HTTP body 原文须可重算）')
                continue
            ver = p.get('renderer_version')
            if not (isinstance(ver, str) and len(ver) == 16 and all((c in '0123456789abcdefABCDEF' for c in ver))):
                problems.append(f'#{i} renderer_version 不是 16 位十六进制（CTX-17：版本须可读）')
                continue
            try:
                obj = session.artifacts.get(ref)
            except Exception as exc:
                problems.append(f'#{i} body_ref 取不到原文：{exc}（CTX-17：重算不了即红）')
                continue
            actual = hashlib.sha256(canonical_json(obj).encode('utf-8')).hexdigest()
            if actual != str(body_hash).lower():
                problems.append(f'#{i} 账上 body_hash 与物件重算不符：记 {body_hash}，算 {actual}（CTX-17 所见即所哈希）')
                continue
            total, kept = (p.get('history_total'), p.get('history_kept'))
            dropped = p.get('dropped_history')
            hashes = p.get('dropped_out_hashes', [])
            if not all((isinstance(x, int) for x in (total, kept, dropped))):
                problems.append(f'#{i} 截断记账字段缺失或不是整数（CTX-03 丢弃留痕）')
            else:
                expected = max(0, total - kept)
                if expected and dropped != expected:
                    problems.append(f'#{i} 历史 {total} 条只留 {kept} 条，应记丢 {expected} 条，账上 {dropped}（CTX-03 丢弃留痕）')
                if expected and dropped == 0:
                    problems.append(f'#{i} 历史被截 {expected} 条却记 dropped_history=0（CTX-03：静默截断）')
                if isinstance(hashes, list) and len(hashes) != dropped:
                    problems.append(f'#{i} dropped_out_hashes 长度 {len(hashes)} 与 dropped_history {dropped} 不符（CTX-03：截断账不可数）')
            if ver != current:
                continue
            ctxp = face.get(i)
            if not ctxp or not ctxp.get('payload_ref'):
                continue
            try:
                stored_request = session.artifacts.get(ctxp['payload_ref'])
            except Exception:
                continue
            if not isinstance(stored_request, dict):
                continue
            try:
                rebuilt = render_request(stored_request, str(obj.get('model', '')))
            except Exception as exc:
                problems.append(f'#{i} 无法按账上 request 重渲染：{exc}（CTX-17）')
                continue
            if rebuilt['body_hash'] != str(body_hash).lower():
                if _content_view(obj) != _content_view(rebuilt['payload']):
                    problems.append(f'#{i} 按账上 request 重渲染的 body 与 body_hash 不符（CTX-17：所见非所记）')
        return problems

    def replay(self, sid: str) -> dict:
        s = self.session(sid)
        ok = s.ledger.verify()
        problems = [] if ok else ['哈希链对不上']
        opened = next((ev for ev in s.ledger.events if ev['type'] == 'session.opened'), None)
        schema = opened['payload'].get('ctx_schema') if opened else None
        for ev in s.ledger.events:
            if ev['type'] == 'tool.returned':
                try:
                    s.artifacts.get(ev['payload']['out_hash'])
                except Exception as exc:
                    ok = False
                    problems.append(f'物件缺失/不符：{exc}')
            if ev['type'] == 'proposal.created':
                try:
                    s.artifacts.get(ev['payload']['artifact'])
                except Exception as exc:
                    ok = False
                    problems.append(f'补丁物件缺失/不符：{exc}')
        budgets = {name: int(a['budget']['tokens']) for name, a in self.agents.items()}
        problems += ctxmod.verify_session(s, budgets)
        ctx_note = ''
        if schema == 'none':
            ctx_note = '不适用（本单未启用上下文）'
        else:
            problems += self._render_problems(s)
        _, answers_without_ref = ctxmod.answer_audit(s)
        if problems:
            ok = False
        text = (s.dir / 'ledger.ndjson').read_text(encoding='utf-8')
        if text != s.ledger.render():
            ok = False
            problems.append('账本字节与规范渲染不一致')
        try:
            fold(s)
        except Exception as exc:
            ok = False
            problems.append(f'折叠失败：{exc}')
        return {'ok': ok, 'events': len(s.ledger.events), 'head': s.ledger.head, 'ctx_schema': schema, 'ctx_applicable': schema != 'none', 'ctx_note': ctx_note, 'answers_without_ref': answers_without_ref, 'problems': problems}


def _repo_tree_root(start: Path) -> Path:
    """``start`` **自己所在那棵仓树**的根：按该路径由引导件现判（不数层级、不自拼根）。

    判树不许拿唤醒面那棵树顶替——唤醒面与入参不是同一棵树时，取位须落在入参那棵树
    自己的键位。非仓树由引导件失败关闭（``SystemExit``／``root_not_found``），调用方按
    「根不在仓顶」处理。
    """
    import boot  # noqa: PLC0415 唯一引导件：判树；本件导入期不建面
    return boot.repo_root(start=Path(start))
