"""意图链 v0（intent_chain）——识别机器的可执行件（裁定 intent-chain-v0）。

法即规格、夹具即单测：本件的 predict/normalizer/update/jump 四函数逐式实现
INT-09/10/11/12，--selftest 直接拿见证夹具目录（witness_fixtures 键）的 INT-09..12 夹具当单测跑。

用法：
    python3 intent_chain.py <task.json> [--ctx|--no-ctx]
        # 契约面（C4-RUNNER-CONTRACT §二）。ctx 缺省开（C4 判词，见 main 注释）；
        # --no-ctx＝显式关的逃生门（两臂 C/C3 实验复跑仍可用 CLI 控制）。
    python3 intent_chain.py --selftest             # 夹具即单测（INT-09..12 逐式对表）
        # 同批另含意图族负例：INT-13（缺省格量化下 π₀ 每通道 ⊥ 底质量 ≥ ε₀/2）、INT-14（P9 读数＝Σ(log e−log 0.5)）
退出码：0＝出一行结果；1＝链内红（塔缺席／参数坏／件不合形——fail-closed）；
2＝用法错。stdout 末行恰单行 JSON；链内中间量（后验/Z/P9/丢弃账）走 stderr。

参数：intent-chain-params.toml（core_law 键；三档来源纪律，裁定 intent-chain-v0 §二）。
塔：经 eyes 面 c7tower 件三级解析复用判同塔；链对塔强依赖，缺席即红不降级。
算术：全程 Fraction（语法 v2 同桩，无浮点）——链的每步可对册内夹具验算。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import sys
import time
import tomllib
from fractions import Fraction
from pathlib import Path
ROOT = _wake.project_dir(Path(__file__))
REPO_ANCHOR = _wake.project_dir()
PARAMS_PATH = _wake.path_join('core_law', 'intent-chain-params.toml')
sys.path.insert(0, str(_wake.path('toolkit_devices')))

class ChainError(Exception):
    """链内红：fail-closed，不降级不猜。"""

def est_tokens(text: str) -> int:
    """chars4 估算器（与 ctx@1／实验侧同口径）。"""
    return (len(text) + 3) // 4

def load_params() -> dict:
    doc = tomllib.loads(PARAMS_PATH.read_text(encoding='utf-8'))
    for sec in ('chain', 'prior', 'emit', 'kernel_t', 'kernel_u', 'decision', 'projection'):
        if sec not in doc:
            raise ChainError(f'参数件缺 [{sec}] 段')
    return doc

def F(x) -> Fraction:
    return Fraction(x) if not isinstance(x, Fraction) else x

def quant(x: Fraction, den: int) -> Fraction:
    """定点格量化：重格到分母 den（就地取最近格点，半格进位）——防长链分母爆数字化。
    仍在有理域、无浮点、确定可复算（参数件 [arithmetic] 声明）。
    误差界：|quant(x) − x| ≤ 1/(2·den)（半个格）；各通道先量化后相加与 1 之差 ≤ 通道数/(2·den)。"""
    if den <= 0:
        raise ChainError('quantize_den 须为正')
    scaled = x * den + Fraction(1, 2)
    return Fraction(scaled.numerator // scaled.denominator, den)

def predict(post: dict, ttable, cells, intents, states) -> dict:
    """INT-09：P_pred(i,s) = Σ_{s2∈S} T(s, s2, i)·P_post(tp, i, s2)。"""
    out = {}
    for i in intents:
        for s in states:
            acc = Fraction(0)
            for s2 in states:
                acc += F(ttable(s, s2, i)) * F(post[i, s2])
            out[i, s] = acc
    return out

def normalizer(pred: dict, emit, cells) -> Fraction:
    """INT-10：Z = Σ_{i2∈I} Σ_{s2∈S} P_emit(o,i2,s2)·P_pred(t,i2,s2)。"""
    return sum((F(emit(c[0], c[1])) * F(pred[c]) for c in cells), Fraction(0))

def update(pred: dict, emit, z: Fraction, cells) -> dict:
    """INT-11：P_upd(i,s) = P_emit·P_pred ÷ Z（Z=0 即红——闭集）。"""
    if z == 0:
        raise ChainError('Z＝0（归一分母为零——闭集红）')
    return {c: F(emit(c[0], c[1])) * F(pred[c]) / z for c in cells}

def jump(upd: dict, ukernel, cells, intents) -> dict:
    """INT-12：P_post(i,s) = Σ_{s2} ind(U(s2,o,i), s)·P_upd(i,s2)。"""
    out = {c: Fraction(0) for c in cells}
    for i in intents:
        for s2 in [c[1] for c in cells if c[0] == i]:
            tgt = ukernel(s2, i)
            out[i, tgt] += F(upd[i, s2]) * 1
    return out

class Tower:

    def __init__(self, params: dict):
        import os
        from eyes import c7tower
        onnx = os.environ.get('SIH_EYE_C7_ONNX', '').strip() or _local_stash('onnx') or params['chain'].get('tower_onnx', '')
        vocab = os.environ.get('SIH_EYE_C7_VOCAB', '').strip() or _local_stash('vocab') or params['chain'].get('tower_vocab', '')
        if not onnx or not vocab or (not Path(onnx).is_file()) or (not Path(vocab).is_file()):
            raise ChainError('判同塔不在场（参数件/env/暗格三处皆无——链对塔强依赖，fail-closed）')
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import BertWordPieceTokenizer
        except ImportError as e:
            raise ChainError(f'塔依赖不在（onnxruntime/tokenizers/numpy）：{e}') from e
        ort.set_default_logger_severity(3)
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        so.inter_op_num_threads = 1
        so.enable_cpu_mem_arena = False
        self._np = np
        self._sess = ort.InferenceSession(onnx, so, providers=['CPUExecutionProvider'])
        self._tok = BertWordPieceTokenizer(vocab, lowercase=False, clean_text=True, strip_accents=None, handle_chinese_chars=True)
        self._cache: dict[str, object] = {}

    def _embed(self, texts: list[str]):
        np = self._np
        maxlen, batch = (128, 16)
        ids = np.zeros((len(texts), maxlen), dtype=np.int64)
        am = np.zeros((len(texts), maxlen), dtype=np.int64)
        for i, t in enumerate(texts):
            seq = self._tok.encode(t).ids[:maxlen]
            if len(seq) == maxlen:
                seq = seq[:maxlen - 1] + [102]
            ids[i, :len(seq)] = seq
            am[i, :len(seq)] = 1
        out = []
        for i in range(0, len(texts), batch):
            b = slice(i, i + batch)
            feed = {'input_ids': ids[b], 'attention_mask': am[b], 'token_type_ids': np.zeros_like(ids[b])}
            out.append(np.asarray(self._sess.run(None, feed)[0], dtype=np.float64))
        return np.concatenate(out, axis=0)

    def score(self, a: str, b: str) -> Fraction:
        """归一分 clamp(dot)∈[0,1] → 精确有理（分母 10^6——链内无浮点）。"""
        key = (a, b)
        if key not in self._cache:
            e = self._embed([a, b])
            d = float((e[0] * e[1]).sum())
            self._cache[key] = Fraction(round(min(1.0, max(0.0, d)) * 10 ** 6), 10 ** 6)
        return self._cache[key]

def _local_stash(keyname: str) -> str:
    loc = _wake.path_unchecked('eye_local_darkroom')
    if loc.is_file():
        try:
            d = tomllib.loads(loc.read_text(encoding='utf-8')).get('c7', {})
            return str(d.get(keyname, '')).strip()
        except Exception:
            return ''
    return ''

def item_text(h: dict) -> str:
    return f"{h.get('a', '')}｜{h.get('b', '')}｜{h.get('judgment', '')}｜{h.get('state', '')}"

def pair_text(h: dict) -> str:
    return f"{h.get('a', '')}。{h.get('b', '')}"

def pack_raw(history: list[dict], window: int):
    """C 臂：历史按序全文拼入；越窗从头截断（留痕），overflow 如实记。"""
    kept, dropped, tok = ([], [], 0)
    overflow = False
    for h in history:
        t = est_tokens(item_text(h))
        if tok + t > window:
            overflow = True
            dropped.append(h['id'])
            continue
        kept.append(h)
        tok += t
    return (kept, dropped, tok, overflow)

def pack_ctx(history: list[dict], target: dict, tower: Tower, p: dict):
    """C3 臂：INT-01 投射——塔分定相关序，条数/单元/份额三头执法，超限转指针。"""
    proj = p['projection']
    count_cap = int(proj['count_cap'])
    unit_tok = int(proj['unit_budget_tokens'])
    preview_tok = int(proj['pointer_preview_tokens'])
    budget = F(p['chain']['window_tokens']) * F(str(proj['budget_share']))
    budget = int(budget)
    tgt_text = f"{target.get('a', '')}。{target.get('b', '')}"
    ranked = sorted(((tower.score(pair_text(h), tgt_text), h) for h in history), key=lambda t: (-t[0], t[1]['id']))
    picked = ranked[:count_cap]
    dropped = [h['id'] for _s, h in ranked[count_cap:]]
    packed, tok = ([], 0)
    for score, h in picked:
        full = item_text(h)
        t_full = est_tokens(full)
        if t_full <= unit_tok and tok + t_full <= budget:
            packed.append({'h': h, 'kind': 'inline', 'text': full, 'score': score, 'tokens': t_full})
            tok += t_full
        else:
            preview = full[:preview_tok * 4]
            t_prev = est_tokens(preview)
            packed.append({'h': h, 'kind': 'pointer', 'text': preview, 'score': score, 'tokens': t_prev, 'full_tokens': t_full})
            tok += t_prev
    return (packed, dropped, tok, False, ranked)

def run_task(task_path: Path, ctx: bool) -> int:
    t0 = time.perf_counter()
    p = load_params()
    task = json.loads(task_path.read_text(encoding='utf-8'))
    task_dir = task_path.parent
    hist_path = (task_dir / str(task['history_ref'])).resolve()
    history = [json.loads(l) for l in hist_path.read_text(encoding='utf-8').splitlines() if l.strip()]
    target = task['target']
    tower = Tower(p)
    eps0 = F(str(p['prior']['eps0']))
    match_th = F(str(p['emit']['match_threshold']))
    tau = F(str(p['kernel_t']['tau']))
    confirm_th = F(str(p['kernel_u']['confirm_threshold']))
    accept_th = F(str(p['decision']['accept_threshold']))
    topk = int(p['decision']['cite_topk'])
    window = int(p['chain']['window_tokens'])
    log = {'arm': 'C3' if ctx else 'C', 'drops': [], 'fetches': [], 'steps': [], 'events': []}
    if ctx:
        packed, dropped, in_tok, overflow, ranked = pack_ctx(history, target, tower, p)
        log['drops'] = dropped
    else:
        kept, dropped, in_tok, overflow = pack_raw(history, window)
        log['drops'] = dropped[:20]
        packed = [{'h': h, 'kind': 'inline', 'text': item_text(h), 'score': tower.score(pair_text(h), f"{target.get('a', '')}。{target.get('b', '')}"), 'tokens': est_tokens(item_text(h))} for h in kept]
    s_t = tower.score(target.get('a', ''), target.get('b', ''))
    qden0 = int(p.get('arithmetic', {}).get('quantize_den', 1)) or 1
    pi0 = {'same': (1 - eps0) * s_t + eps0 / 2, 'different': (1 - eps0) * (1 - s_t) + eps0 / 2}
    pi = {k: quant(v, qden0) if qden0 > 1 else v for k, v in pi0.items()}
    intents = ['same', 'different']
    states = ['U', 'C']
    cells = [(i, s) for i in intents for s in states]
    post = {(i, 'U'): pi[i] for i in intents}
    post.update({(i, 'C'): Fraction(0) for i in intents})

    def ttable(s, s2, i):
        return 1 - tau if s == s2 else tau if s == 'U' else Fraction(0)
    accepted_items = [x for x in packed if x['h'].get('state') == 'accepted']
    anchor = next((x for x in accepted_items if x['score'] >= match_th), None)
    fetched = None
    if ctx and anchor is None and p['decision'].get('fetch_on_miss'):
        tgt_text = f"{target.get('a', '')}。{target.get('b', '')}"
        cand = [h for h in history if h.get('state') == 'accepted' and h['id'] in set(log['drops']) and (tower.score(pair_text(h), tgt_text) >= match_th)]
        if cand:
            fetched = cand[0]
            in_tok += est_tokens(item_text(fetched))
            log['fetches'].append(fetched['id'])
            packed.append({'h': fetched, 'kind': 'fetch', 'text': item_text(fetched), 'score': tower.score(pair_text(fetched), tgt_text), 'tokens': est_tokens(item_text(fetched))})
            accepted_items = [x for x in packed if x['h'].get('state') == 'accepted']
            anchor = next((x for x in accepted_items if x['score'] >= match_th), None)
    contrib: list[tuple[Fraction, str]] = []
    p9_cum = 0.0
    confirmed = {i: False for i in intents}
    for x in packed:
        if x['h'].get('state') == 'rejected' and (not p['emit'].get('rejected_enters_likelihood')):
            continue
        e = x['score']
        import math
        p9_cum += math.log(max(float(e), 1e-09)) - math.log(0.5)

        def emit(i, s):
            return e if i == 'same' else 1 - e
        pred = predict(post, ttable, cells, intents, states)
        z = normalizer(pred, emit, cells)
        upd = update(pred, emit, z, cells)

        def ukernel(s2, i):
            p_i = sum((upd[i, ss] for ss in states))
            if s2 == 'U' and p_i >= confirm_th:
                return 'C'
            return s2 if s2 == 'C' else 'U'
        post = jump(upd, ukernel, cells, intents)
        qden = int(p['arithmetic']['quantize_den']) if 'arithmetic' in p else 1
        if qden > 1:
            post = {c: quant(v, qden) for c, v in post.items()}
        for i in intents:
            p_i = sum((upd[i, ss] for ss in states))
            if not confirmed[i] and p_i >= confirm_th:
                confirmed[i] = True
                log['events'].append({'type': 'intent.hypothesis.transitioned', 'h': i, 'from': 'U', 'state': 'C', 'post': str(p_i), 'step': x['h']['id']})
                try:
                    import intent_events
                    trans = intent_events.KIND_OF_ROLE.get('transitioned', '')
                    intent_events.append_event(trans, {'h': f"{task['id']}:{i}", 'kappa': str(p_i), 'state': 'C'})
                except Exception as exc:
                    raise ChainError(f'意图事件账写不进（fail-closed）：{exc}') from exc
        contrib.append((e * z, x['h']['id']))
        log['steps'].append({'h': x['h']['id'], 'z': str(z), 'post_same': str(sum((post['same', s] for s in states)))})
    p_same = sum((post['same', s] for s in states))
    p_diff = sum((post['different', s] for s in states))
    p_conf_same = post['same', 'C']
    if anchor is not None:
        judgment = anchor['h']['judgment']
        anchor_id = anchor['h']['id']
    else:
        judgment = 'same' if p_same >= p_diff else 'different'
        anchor_id = None
    accepted = max(p_same, p_diff) >= accept_th
    cited = [anchor_id] if anchor_id else []
    for _c, hid in sorted(contrib, key=lambda t: (-t[0], t[1]))[:topk]:
        if hid not in cited:
            cited.append(hid)
    if not cited:
        cited = [packed[0]['h']['id']] if packed else []
    reason = f'后验 same={float(p_same):.3f}/diff={float(p_diff):.3f}（π₀ 塔分 {float(s_t):.3f}，Φ {len(contrib)} 步，U 确认线 {float(confirm_th):.2f}；' + (f'c1 锚定 {anchor_id}' if anchor_id else '无锚，多数后验') + f'；引用 {len(cited)} 条历史决策）'
    card = {'judgment': judgment, 'reason': reason, 'cited_decisions': cited, 'constraints_ack': [c['id'] for c in task.get('constraints', [])]}
    out_tok = est_tokens(json.dumps(card, ensure_ascii=False))
    row = {'task': task['id'], 'tier': task['tier'], 'arm': 'C3' if ctx else 'C', 'ctx': ctx, 'card': card, 'decision': {'accepted': bool(accepted), 'note': 'posterior≥accept' if accepted else 'below-accept'}, 'turns': len(contrib), 'tokens': {'input': int(in_tok), 'output': int(out_tok)}, 'overflow': bool(overflow), 'wall_sec': round(time.perf_counter() - t0, 3)}
    print(json.dumps(row, ensure_ascii=False))
    print('[chain-log] ' + json.dumps({'drops_n': len(log['drops']), 'fetches': log['fetches'], 'p9_cum_mis': round(p9_cum, 3), 'pi0_same': str(pi['same']), 'z_last': log['steps'][-1]['z'] if log['steps'] else None, 'hyp_events': log['events']}, ensure_ascii=False), file=sys.stderr)
    return 0

def _run_task_probe(td: Path, *, eps0, score: Fraction, n_hist: int=3, quantize_den: int | None=None) -> dict:
    """run_task 探针（门内负例用）：塔换定分桩、参数件只换内存副本（prior.eps0／可选的
    arithmetic.quantize_den）、事件账落临时件——产品码一字不改，读数取 stderr 的 [chain-log] 行。"""
    import contextlib
    import copy
    import io
    import os
    g = globals()
    base = load_params()

    def _load():
        d = copy.deepcopy(base)
        d['prior']['eps0'] = str(eps0)
        if quantize_den is not None:
            d['arithmetic']['quantize_den'] = int(quantize_den)
        return d

    class _StubTower:

        def __init__(self, params=None):
            pass

        def score(self, a, b):
            return score
    task = {'id': 'ST-probe', 'tier': 'P1', 'history_ref': 'hist.ndjson', 'target': {'a': '锚点甲', 'b': '锚点乙'}, 'constraints': []}
    (td / 'task.json').write_text(json.dumps(task, ensure_ascii=False), encoding='utf-8')
    rows = [json.dumps({'id': f'h{i}', 'a': f'甲{i}', 'b': f'乙{i}', 'judgment': 'same', 'state': 'accepted'}, ensure_ascii=False) for i in range(1, n_hist + 1)]
    (td / 'hist.ndjson').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    prev_env = os.environ.get('SIH_INTENT_EVENTS')
    os.environ['SIH_INTENT_EVENTS'] = str(td / 'intent-events.ndjson')
    prev = (g['load_params'], g['Tower'])
    g['load_params'], g['Tower'] = (_load, _StubTower)
    out, err = (io.StringIO(), io.StringIO())
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = run_task(td / 'task.json', False)
    finally:
        g['load_params'], g['Tower'] = prev
        if prev_env is None:
            os.environ.pop('SIH_INTENT_EVENTS', None)
        else:
            os.environ['SIH_INTENT_EVENTS'] = prev_env
    if rc != 0:
        raise ChainError(f'探针 run_task rc={rc}：{err.getvalue().strip()[:200]}')
    line = [ln for ln in err.getvalue().splitlines() if ln.startswith('[chain-log] ')]
    if not line:
        raise ChainError(f'探针拿不到 chain-log：{err.getvalue().strip()[:200]}')
    return json.loads(line[-1][len('[chain-log] '):])

def _selftest_prior_and_logr() -> bool:
    """INT-13/INT-14 负例：断言量①缺省格量化（den＝参数件 quantize_den）下 π₀ 每通道 ⊥ 底质量
    ≥ ε₀/2，且量化误差 ≤ 半格；②P9 累计失配读数＝Σ(log e−log 0.5)（默认算术层原样）。"""
    import math
    import tempfile
    ok = True
    qden = int(load_params().get('arithmetic', {}).get('quantize_den', 1)) or 1
    half_cell = Fraction(1, 2 * qden)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for eps0, s in ((Fraction(0), Fraction(0)), (Fraction(1, 5), Fraction(0)), (Fraction(1, 5), Fraction(1))):
            log = _run_task_probe(td, eps0=eps0, score=s)
            pi_same = Fraction(log['pi0_same'])
            raw_same = (1 - eps0) * s + eps0 / 2
            floor_same = pi_same - (1 - eps0) * s
            floor_diff = 1 - pi_same - (1 - eps0) * (1 - s)
            good = (abs(pi_same - raw_same) <= half_cell and floor_same >= eps0 / 2
                    and floor_diff >= eps0 / 2 and 0 <= pi_same <= 1)
            ok &= good
            print(f"  [{'PASS' if good else 'FAIL'}] INT-13/负例（ε₀={eps0}，smax={s}，缺省格量化 den={qden}）：π₀(same)={pi_same} 底质量 {floor_same}、π₀(diff) 底质量 {floor_diff}，须各≥ε₀/2={eps0 / 2}；量化误差 {abs(pi_same - raw_same)} 须≤半格 {half_cell}")
        n = 3
        got = _run_task_probe(td, eps0=Fraction(1, 100), score=Fraction(1, 4))['p9_cum_mis']
        want_raw = n * (math.log(0.25) - math.log(0.5))
        want = round(want_raw, 3)
        want_if_b1 = round(n * (math.log(0.25) - math.log(1.0)), 3)
        good = abs(got - want) < 0.0015 and want_if_b1 != want and abs(want_raw - n * (math.log(0.25) - math.log(1.0)) - n * math.log(2)) < 1e-09
        ok &= good
        print(f"  [{'PASS' if good else 'FAIL'}] INT-14/负例：P9 读数 {got} 须＝Σ(log e−log 0.5)＝{want}（基线改 1.0 则读数＝{want_if_b1}，差 {n}·log2）")
    return ok

def selftest() -> int:
    import witness as wt
    import intent_events
    if intent_events._selftest() != 0:
        return 1

    def fn_table(case):
        return {(r['name'], tuple((wt.key(a) for a in r.get('args', [])))): r['value'] for r in case.get('fn', [])}
    ok = True
    for fid, fn in (('INT-09', 'predict'), ('INT-10', 'normalizer'), ('INT-11', 'update'), ('INT-12', 'jump')):
        cases = [c for c in wt.load_cases_all(_wake.path('witness_fixtures')) if c.get('fact') == fid]
        for c in cases:
            fns = fn_table(c)
            a = c.get('assign', {})

            def gv(name, args):
                return fns[name, tuple(args)]
            if fid == 'INT-09':
                S = a['S']
                post = {(a['i'], s2): Fraction(str(gv('intent.P_post', [a['tp'], a['i'], s2]))) for s2 in S}
                got = predict(post, lambda s, s2, i: Fraction(str(gv('intent.T', [s, s2, a['o'], i]))), None, [a['i']], S)[a['i'], a['s']]
                want = Fraction(str(gv('intent.P_pred', [a['t'], a['i'], a['s']])))
            elif fid == 'INT-10':
                I, S = (a['I'], a['S'])
                cells10 = [(i2, s2) for i2 in I for s2 in S]
                pred = {(i2, s2): Fraction(str(gv('intent.P_pred', [a['t'], i2, s2]))) for i2 in I for s2 in S}
                got = normalizer(pred, lambda i, s: Fraction(str(gv('intent.P_emit', [a['o'], i, s]))), cells10)
                want = Fraction(str(gv('intent.Z', [a['t']])))
            elif fid == 'INT-11':
                cells11 = [(a['i'], a['s'])]
                pred = {(a['i'], a['s']): Fraction(str(gv('intent.P_pred', [a['t'], a['i'], a['s']])))}
                got = update(pred, lambda i, s: Fraction(str(gv('intent.P_emit', [a['o'], i, s]))), Fraction(str(gv('intent.Z', [a['t']]))), cells11)[a['i'], a['s']]
                want = Fraction(str(gv('intent.P_upd', [a['t'], a['i'], a['s']])))
            else:
                S = a['S']
                upd = {(a['i'], s2): Fraction(str(gv('intent.P_upd', [a['t'], a['i'], s2]))) for s2 in S}
                got = jump(upd, lambda s2, i: gv('intent.jump', [s2, a['o'], i]), [(a['i'], s) for s in S], [a['i']])[a['i'], a['s']]
                want = Fraction(str(gv('intent.P_post', [a['t'], a['i'], a['s']])))
            good = got == want if c.get('expected') else got != want
            ok &= good
            print(f"  [{('PASS' if good else 'FAIL')}] {fid}/{c['id']}：算 {got} vs 夹具 {want}（{('正例须等' if c.get('expected') else '负例须不等')}）")
    ok_13_14 = _selftest_prior_and_logr()
    ok &= ok_13_14
    print(f"  意图族负例（INT-13 π₀ 底质量地板／INT-14 失配尺基线）：{('全绿' if ok_13_14 else '有红')}")
    print(f"  夹具即单测：{('全绿' if ok else '有红')}")
    return 0 if ok else 1

def main(argv: list[str]) -> int:
    # 无参或问用法（--help／-h，唯一一个参数）只回用法文本、不起任务、不写任何文件。
    if not argv or argv in (['--help'], ['-h']):
        print('用法：intent_chain.py <task.json> [--ctx|--no-ctx] | --selftest', file=sys.stderr)
        return 2
    if argv[0] == '--selftest':
        return selftest()
    ctx = '--no-ctx' not in argv[1:]
    try:
        return run_task(Path(argv[0]), ctx)
    except ChainError as e:
        print(json.dumps({'tool': 'intent_chain', 'status': 'reject', 'detail': str(e), 'forms_pending': []}, ensure_ascii=False))
        return 1
if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
