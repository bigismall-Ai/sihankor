"""日报投影（sih bench report）——两本账并排计数，说清「当天真正跑了什么」。

**纯投影**：只读两本账（成绩账 scorecard.ndjson ＋ 闸账 gate.ndjson），零外部源、
零写盘、零远端——账目录旁的干扰件一概不看（考题钉着：输出零变化）。

**计数闭集单一事实源**：成绩账的终态与死因闭集现读题库册（bank.py 的装载面），
闸账的字段闭集与出路闭集现读语义闸法源件——本件源码里**没有任何终态／出路／
死因的字面量**（考题钉着：grep 零字面量）；改判据＝改数据件，不改本件。

三桶拆分（时戳面）：行里没有时戳键→no_date 桶；键在但形不合（非字符串／不匹配
时戳形／strptime 抛错）→ts_malformed 桶并逐件点名；形合→按日期进桶。no_date
是否亮旗跟政策件走：对应账的字段闭集含时戳键且 no_date 非空→亮旗（存量行如实
进 no_date＋亮旗＝存债可见，不另造特例）。

v1 只并排计数：两账各出「总行数／日期桶／no_date／ts_malformed」，成绩账另加
终态计数与死因计数（死因列可空，null 单列一桶）。**不做两账 join、不做跨账聚合**
（多行对一题的对表是二期另批）。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import re
import sys
import sys as _sys
from pathlib import Path as _Path
from datetime import datetime
from pathlib import Path
RUNTIME = _wake.path('engine_runtime')
REPO = _wake.project_dir(Path(__file__))
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))
from bench import bank as bankmod
from bench import runner as runnermod
from bench import semantic_gate as semgate
TS_COLUMN = 'ts'
TS_RE = re.compile('^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}[+-]\\d{4}$')
TS_FORMAT = '%Y-%m-%dT%H:%M:%S%z'
NO_DATE_BUCKET = 'no_date'
MALFORMED_BUCKET = 'ts_malformed'
NULL_BUCKET = bankmod.NULL_BUCKET
SCORECARD_FILE = 'scorecard.ndjson'
GATE_FILE = 'gate.ndjson'

class ReportError(Exception):
    """账不合法（行级值越闭集／账读不了）：投影拒渲，失败关闭。"""

def _read_rows(path: Path) -> list[tuple[int, dict]]:
    """读一本账（只追加账）：返回 [(行号, 行)]；账不在盘＝空账（不冒充有账）。"""
    target = Path(path)
    if not target.is_file():
        return []
    out: list[tuple[int, dict]] = []
    for lineno, line in enumerate(target.read_text(encoding='utf-8').splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ReportError(f'{target.name} 第 {lineno} 行不是 JSON：{exc}') from exc
        if not isinstance(row, dict):
            raise ReportError(f'{target.name} 第 {lineno} 行不是表（一行一件）')
        out.append((lineno, row))
    return out

def _day_of(value) -> str | None:
    """时戳值 → 日期（形不合＝None：非字符串／不匹配形／strptime 抛错）。"""
    if not isinstance(value, str) or not TS_RE.match(value):
        return None
    try:
        datetime.strptime(value, TS_FORMAT)
    except ValueError:
        return None
    return value[:10]

def _ts_buckets(rows: list[tuple[int, dict]]) -> dict:
    """时戳三桶：日期桶／缺键桶／形不合桶（形不合逐件点名）。"""
    by_date: dict[str, int] = {}
    no_date = 0
    malformed: list[dict] = []
    for lineno, row in rows:
        if TS_COLUMN not in row:
            no_date += 1
            continue
        day = _day_of(row.get(TS_COLUMN))
        if day is None:
            malformed.append({'line': lineno, 'row': row})
            continue
        by_date[day] = by_date.get(day, 0) + 1
    return {'by_date': dict(sorted(by_date.items())), NO_DATE_BUCKET: no_date, MALFORMED_BUCKET: len(malformed), 'malformed_rows': malformed}

def _flags(buckets: dict, fields: list[str]) -> list[str]:
    """亮旗：缺键桶非空且该账字段闭集含时戳键→亮旗（存债可见，不另造特例）。"""
    out: list[str] = []
    if buckets[NO_DATE_BUCKET] and TS_COLUMN in fields:
        out.append(f'{NO_DATE_BUCKET} {buckets[NO_DATE_BUCKET]} 行：字段闭集含 {TS_COLUMN} 但这些行没有该键（存债可见，不另造特例）')
    if buckets[MALFORMED_BUCKET]:
        out.append(f'{MALFORMED_BUCKET} {buckets[MALFORMED_BUCKET]} 行：时戳形不合，逐件点名见 malformed_rows')
    return out

def _axis_counts(rows: list[tuple[int, dict]], axes: list[dict]) -> dict:
    """闭集计数（轴与闭集现读册子；可空列的 null 单列一桶）。"""
    out: dict = {}
    for spec in axes:
        axis = str(spec['axis'])
        column = str(spec['column'])
        bucket = {str(value): 0 for value in spec['values']}
        if spec['nullable']:
            bucket[NULL_BUCKET] = 0
        for _lineno, row in rows:
            value = row.get(column)
            key = NULL_BUCKET if value is None else str(value)
            bucket[key] = bucket.get(key, 0) + 1
        out[axis] = bucket
    return out

def build_report(root: Path | None=None, *, bank_path: Path | None=None, policy_path: Path | None=None) -> dict:
    """两账并排计数（纯函数：只读两本账，不写盘、不联网、同账同输出）。"""
    base = Path(root) if root is not None else runnermod.bench_root()
    bank = bankmod.load_bank(bank_path) if bank_path else bankmod.load_bank()
    policy = semgate.load_policy(policy_path) if policy_path else semgate.load_policy()
    profile = semgate.ledger_profile(policy)
    score_rows = _read_rows(base / SCORECARD_FILE)
    gate_rows = _read_rows(base / GATE_FILE)
    out_column = str(profile['out_column'])
    outs = set(profile['outs'])
    for lineno, row in gate_rows:
        if out_column not in row:
            continue
        value = str(row.get(out_column) or '')
        if value not in outs:
            raise ReportError(f'{GATE_FILE} 第 {lineno} 行出路={value!r} 越闭集（闭集须现读：{sorted(outs)}）')
    score_buckets = _ts_buckets(score_rows)
    gate_buckets = _ts_buckets(gate_rows)
    score_fields = [str(name) for name in bank.run.get('scorecard_fields') or []]
    gate_fields = [str(name) for name in profile['fields']]
    return {'root': str(base), 'ledgers': {'scorecard': {'file': SCORECARD_FILE, 'total': len(score_rows), 'by_date': score_buckets['by_date'], NO_DATE_BUCKET: score_buckets[NO_DATE_BUCKET], MALFORMED_BUCKET: score_buckets[MALFORMED_BUCKET], 'malformed_rows': score_buckets['malformed_rows'], 'flags': _flags(score_buckets, score_fields), 'counts': _axis_counts(score_rows, bankmod.count_axes(bank)), runnermod.MISSING_MODEL_RUNTIME_KEY: runnermod.count_missing_model_runtime((row for _lineno, row in score_rows))}, 'gate': {'file': GATE_FILE, 'total': len(gate_rows), 'by_date': gate_buckets['by_date'], NO_DATE_BUCKET: gate_buckets[NO_DATE_BUCKET], MALFORMED_BUCKET: gate_buckets[MALFORMED_BUCKET], 'malformed_rows': gate_buckets['malformed_rows'], 'flags': _flags(gate_buckets, gate_fields)}}}

def render_text(report: dict) -> list[str]:
    """人读面（两账并排；闭集键名与值现读，不手抄）。"""
    out = ['日报投影（两账并排计数——当天真正跑了什么）']
    for name, section in report['ledgers'].items():
        out.append(f"  {name}（{section['file']}）：{section['total']} 行｜日期桶 {len(section['by_date'])}｜{NO_DATE_BUCKET} {section[NO_DATE_BUCKET]}｜{MALFORMED_BUCKET} {section[MALFORMED_BUCKET]}")
        for day, count in section['by_date'].items():
            out.append(f'    {day}：{count}')
        for axis, bucket in (section.get('counts') or {}).items():
            body = '｜'.join((f'{key}={value}' for key, value in bucket.items()))
            out.append(f'    {axis}：{body}')
        missing_runtime = section.get(runnermod.MISSING_MODEL_RUNTIME_KEY)
        if missing_runtime is not None:
            out.append(f'    {runnermod.MISSING_MODEL_RUNTIME_KEY}：{missing_runtime}（运行时指纹列 null 桶——>0 即本批有行没带上运行时指纹）')
        for flag in section['flags']:
            out.append(f'    ⚑ {flag}')
    return out

def main(argv: list[str] | None=None) -> int:
    """命令面：`sih bench report`（末行单行 JSON）。"""
    args = list(sys.argv[1:] if argv is None else argv)
    root = None
    if args:
        if args[0] != '--root' or len(args) != 2:
            print('用法：report [--root <账目录>]')
            print(json.dumps({'tool': 'bench-report', 'status': 'usage', 'detail': {'error': '用法错'}, 'forms_pending': []}, ensure_ascii=False))
            return 2
        root = Path(args[1])
    try:
        report = build_report(root)
    except Exception as exc:
        print(f'出错：{type(exc).__name__}: {exc}')
        print(json.dumps({'tool': 'bench-report', 'status': 'reject', 'detail': {'error': f'{type(exc).__name__}: {exc}'}, 'forms_pending': []}, ensure_ascii=False))
        return 2
    for line in render_text(report):
        print(line)
    print(json.dumps({'tool': 'bench-report', 'status': 'ok', 'detail': report, 'forms_pending': []}, ensure_ascii=False))
    return 0
if __name__ == '__main__':
    sys.exit(main())
