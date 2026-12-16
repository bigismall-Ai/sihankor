"""判同交叉席与质检闸桥（chat_judge_runner）——跑在带 onnxruntime 的解释器里的双角色打分子进程：stdin 逐行收 JSON 请求（{"role": "cross"|"gate", "pairs": [[a, b], ...]}）→ stdout 逐行回 JSON（cross → {"argmaxes": [int, ...]}＝c7x5 三类头；gate → {"logits": [float, ...]}＝ft10dv2 拼对高分同义）；打分接线逐字承 E2E-V4（e2e_ort_worker_v3）；模型件三级解析（env SIH_CHAT_C7X_*/SIH_CHAT_GATE_* → 暗格 [chat-models] → 参数件缺省）。
双角色打分子进程：stdin 逐行收 JSON 请求（{"role": "cross"|"gate", "pairs": [[a, b], ...]}）
→ stdout 逐行回 JSON 响应（cross → {"argmaxes": [int, ...]}；gate → {"logits": [float, ...]}）。

协议与来历（聊天口·本地四件套拆解接线批）：判同塔补双席位（c7 塔照旧走
py/chat_tower_runner.py 塔桥零改线；交叉席＝c7x5-cross——CRITERIA-C7X5 冻结式：交叉席
只司矛盾 argmax==2 消费面、二元面一概不设线归塔）＋质检闸（ft10dv2＝INT-08 树良构
复述检测）。服务进程带不起 onnxruntime，用子进程桥隔离依赖（塔桥先例）——交叉与闸
同为拼对输入模型，合居一进程省一份运行时。解释器由 SIH_TOWER_PYTHON 指定（缺省
experiments/ort-unify/.venv-c1/bin/python，与塔桥同 venv）；模型件解析（模型资产
入仓批 2026-11-14 五级）：env SIH_CHAT_C7X_ONNX/SIH_CHAT_C7X_TOK/SIH_CHAT_GATE_ONNX/
SIH_CHAT_GATE_TOK → 接入件 .sih/keys.toml [chat-judge] → 本机暗格
eye-onnx.local.toml [chat-models] → 参数件 core/law/chat-memory.toml [chat-models]
→ 清单缺省 core/law/model-assets.toml；仓外绝对路径＝stderr 点名拒载（退出码 3）。

打分接线逐字承 E2E-V4（e2e_ort_worker_v3.py，sha 29ba2e67 副本谱系）：
  cross＝C7X 交叉席（fp32 件、c7x5-tokenizer.json 直用与训练分词逐位一致、maxlen 128
  longest_first+padding、批 16、intra 2、arena 关、argmax==2 即矛盾）；
  gate＝X3 部署形（fp16×批1×arena关×intra4×串行、base-macbert tokenizer、logit 高分=同义）。
角色缺席＝该角色请求照答 {"error": "...不在场"}（桥不死）；两角色皆不在场＝退出码 3＋
stderr 一行（桥外翻译为缺席）。坏请求照答错误（塔桥同款自愈面）。

CLI 注册表收编为非门行（桥件非人面 CLI，经 JudgeBridge 程序调用；铭牌随 chat-entry 批注）。
"""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
MAXLEN = 128
CROSS_BATCH = 16
GATE_BATCH = 1

def _import_model_assets():
    """导入仓内 canonical `model_assets`（带 chat_raw_values 的那份）——自搭导入面，不靠机器垫片。

    病根（warmup20 审计 §八建议 1）：裸 `import model_assets` 在某些导入路径下会被
    runtime 侧同名同文持有件（缺 chat_raw_values）遮住，线上一直靠 /srv 的
    sitecustomize 垫片续命。本件按本件 `__file__` 所在树取位：先找到本树的引导面
    （仓根下同时有 boot.py 与 desk_wake.py 的目录），再经总台键表取 `seats_src`
    所在目录（＝canonical 设备 src），插到 sys.path 最前再导入；sys.modules 里
    名字已被别的件占住的，摘掉重导。引导面不在场／取位失败 → 退裸导入（行为与
    改前一致）。不写死绝对路径、不复制第二份 model_assets、不放宽资产守卫。
    """
    import importlib
    here = Path(__file__).resolve()
    root = here
    while not (root / '.git').exists():
        if root.parent == root:
            root = None
            break
        root = root.parent
    surface = None
    if root is not None:
        for cand in root.iterdir():
            if cand.is_dir() and (cand / 'boot.py').is_file() and (cand / 'desk_wake.py').is_file():
                surface = cand
                break
    try:
        if surface is not None and str(surface) not in sys.path:
            sys.path.insert(0, str(surface))
        import boot
        entry = Path(boot.paths(boot.repo_root(here)).get('seats_src'))
    except (ImportError, SystemExit, OSError, ValueError, KeyError, AttributeError):
        return importlib.import_module('model_assets')
    canonical = entry.parent if entry.is_file() else entry
    if str(canonical) in sys.path:
        sys.path.remove(str(canonical))
    sys.path.insert(0, str(canonical))
    occupied = sys.modules.get('model_assets')
    want = (canonical / 'model_assets.py').resolve()
    if occupied is not None and Path(getattr(occupied, '__file__', '') or '').resolve() != want:
        sys.modules.pop('model_assets', None)
    return importlib.import_module('model_assets')

def _resolve() -> dict | None:
    """模型件解析（模型资产入仓批 2026-11-14 五级）：env SIH_CHAT_C7X_*/SIH_CHAT_GATE_*
    → 接入件 .sih/keys.toml [chat-judge] → 本机暗格 [chat-models] → 参数件 [chat-models]
    → 清单缺省 core/law/model-assets.toml。仓外绝对路径＝stderr 点名拒载（None→退出码 3）。"""
    ma = _import_model_assets()
    try:
        law = ma.load_law()
    except ma.ModelAssetError as exc:
        print(f'指纹清单不可用：{exc}', file=sys.stderr, flush=True)
        law = None
    raw = ma.chat_raw_values('judge')
    if law is None:
        return dict(raw)
    root = ma.models_root(law)
    out: dict[str, str] = {}
    for role, value in raw.items():
        path, refusal = ma.resolve_asset(law, role, raw=value, root=root)
        if refusal or path is None:
            print(f"[model-assets] 拒载点名：{refusal or role + ' 解析不出'}", file=sys.stderr, flush=True)
            return None
        out[role] = str(path)
    return out

class Cross:
    """交叉席（C7X5-CROSS fp32）——逐字承 e2e_ort_worker_v3.C7X 交叉段（argmax 消费面）。"""
    role = 'cross'

    def __init__(self, onnx: str, tokjson: str):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        so.inter_op_num_threads = 1
        so.enable_cpu_mem_arena = False
        self.s = ort.InferenceSession(onnx, so, providers=['CPUExecutionProvider'])
        self.tok = Tokenizer.from_file(tokjson)
        self.tok.enable_truncation(max_length=MAXLEN, strategy='longest_first')
        self.tok.enable_padding(length=MAXLEN)
        self.names = [i.name for i in self.s.get_inputs()]

    def score(self, pairs):
        import numpy as np
        argmaxes = []
        for k in range(0, len(pairs), CROSS_BATCH):
            chunk = pairs[k:k + CROSS_BATCH]
            ids = np.zeros((len(chunk), MAXLEN), dtype=np.int64)
            am = np.zeros((len(chunk), MAXLEN), dtype=np.int64)
            tt = np.zeros((len(chunk), MAXLEN), dtype=np.int64)
            for j, (a, b) in enumerate(chunk):
                e = self.tok.encode(a, b)
                L = min(len(e.ids), MAXLEN)
                ids[j, :L] = e.ids[:L]
                am[j, :L] = e.attention_mask[:L]
                tt[j, :L] = e.type_ids[:L]
            feed = {n: arr for n, arr in zip(self.names, (ids, am, tt))}
            out = self.s.run(None, feed)[0]
            argmaxes.extend((int(np.asarray(out[j]).argmax()) for j in range(len(chunk))))
        return argmaxes

class Gate:
    """质检闸（ft10dv2 fp16）——逐字承 e2e_ort_worker_v3.Gate（X3 部署形：批1×arena关×intra4×串行）。"""
    role = 'gate'

    def __init__(self, onnx: str, tokjson: str):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        so.inter_op_num_threads = 1
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        providers = [('CPUExecutionProvider', {'enable_cpu_mem_arena': '0'})]
        self.s = ort.InferenceSession(onnx, so, providers=providers)
        self.tok = Tokenizer.from_file(tokjson)
        self.tok.enable_truncation(max_length=MAXLEN, strategy='longest_first')
        self.tok.enable_padding(length=MAXLEN)
        self.names = [i.name for i in self.s.get_inputs()]

    def score(self, pairs):
        import numpy as np
        logits = []
        for k in range(0, len(pairs), GATE_BATCH):
            chunk = pairs[k:k + GATE_BATCH]
            ids = np.zeros((len(chunk), MAXLEN), dtype=np.int64)
            am = np.zeros((len(chunk), MAXLEN), dtype=np.int64)
            tt = np.zeros((len(chunk), MAXLEN), dtype=np.int64)
            for j, (a, b) in enumerate(chunk):
                e = self.tok.encode(a, b)
                L = min(len(e.ids), MAXLEN)
                ids[j, :L] = e.ids[:L]
                am[j, :L] = e.attention_mask[:L]
                tt[j, :L] = e.type_ids[:L]
            feed = {n: arr for n, arr in zip(self.names, (ids, am, tt))}
            out = self.s.run(None, feed)[0]
            logits.extend((float(x) for x in np.asarray(out, dtype=np.float64).ravel()))
        return logits

def main() -> int:
    try:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
    except ImportError as e:
        print(f'判同/闸桥依赖不在（onnxruntime/tokenizers/numpy）：{e}', file=sys.stderr, flush=True)
        return 3
    ort.set_default_logger_severity(3)
    cfg = _resolve()
    if cfg is None:
        return 3
    engines = {}
    absent = {}
    for cls, onnx_key, tok_key, label in ((Cross, 'cross_onnx', 'cross_tok', '交叉席'), (Gate, 'gate_onnx', 'gate_tok', '质检闸')):
        onnx, tokjson = (cfg[onnx_key], cfg[tok_key])
        if not onnx or not tokjson or (not Path(onnx).is_file()) or (not Path(tokjson).is_file()):
            absent[cls.role] = f'{label}模型件不在场（env/接入件/暗格/参数件/清单五级皆空或不齐）'
            continue
        try:
            engines[cls.role] = cls(onnx, tokjson)
        except Exception as e:
            absent[cls.role] = f'{label}装载失败：{type(e).__name__}: {e}'
    if not engines:
        print('；'.join(absent.values()) or '判同/闸桥无角色可起', file=sys.stderr, flush=True)
        return 3
    print(json.dumps({'hello': True, 'roles': sorted(engines), 'absent': {k: v for k, v in absent.items()}}), flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        if line == 'PING':
            print(json.dumps({'pong': True}), flush=True)
            continue
        try:
            req = json.loads(line)
            role = req.get('role') if isinstance(req, dict) else None
            pairs = req.get('pairs', []) if isinstance(req, dict) else None
            if role not in ('cross', 'gate'):
                raise ValueError(f'role 不在闭集 cross|gate：{role!r}')
            if not isinstance(pairs, list):
                raise ValueError('pairs 不是列表')
            flat = []
            for pair in pairs:
                if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    raise ValueError(f'对子形不合：{pair!r}')
                flat.append((str(pair[0]), str(pair[1])))
            if role in absent:
                print(json.dumps({'error': absent[role]}, ensure_ascii=False), flush=True)
                continue
            out = engines[role].score(flat)
            key = 'argmaxes' if role == 'cross' else 'logits'
            print(json.dumps({key: out}, ensure_ascii=False), flush=True)
        except Exception as e:
            print(json.dumps({'error': str(e)}, ensure_ascii=False), flush=True)
    return 0
if __name__ == '__main__':
    sys.exit(main())
