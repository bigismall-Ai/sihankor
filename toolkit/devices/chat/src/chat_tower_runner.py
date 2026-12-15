"""判同塔桥（chat_tower_runner）——跑在带 onnxruntime 的解释器里的打分子进程：stdin 逐行收 JSON 请求（{"pairs": [[a, b], ...]}）→ stdout 逐行回 JSON 响应（{"scores": [s, ...]}——每对一分，clamp(dot)∈[0,1]，与 toolkit/devices/eyes/src/eyes/c7tower.py / toolkit/devices/intent-chain/src/intent_chain.py 的塔分数同口径）。
协议与来历（chat-entry 拆解检出接线批）：聊天口的判同塔跑在服务进程带不起 onnxruntime 的
python 里——用子进程桥隔离依赖：服务进程（chat_entry/chat_web）经 TowerBridge 启动
本件（解释器由 SIH_TOWER_PYTHON 指定，缺省
/Users/moc/workspaces/SiAgent/experiments/ort-unify/.venv-c1/bin/python），
桥起不来／模型不齐＝闭集缺席「判同塔不在场」，调用方退 canon-only 并在流里如实记
一行（probe 不瘫——缺席不报错不杀流）。

打分接线逐字承 E2E-V4（同 eye-c7tower）：BertWordPiece 词表、maxlen=128、截断补 102、
embedding 点积、批 16、intra 2 线程。模型件解析四级（判同塔换装批 2026-10-28：聊天口塔席
自 [c7] 共席位独立——[c7] 留立法墙提名眼与意图链照旧指旧塔，聊天口塔独走 chat 键）：
env SIH_CHAT_TOWER_ONNX/SIH_CHAT_TOWER_VOCAB → 接入件 .sih/keys.toml [chat-tower]
→ 本机暗格 eye-onnx.local.toml [chat-models] tower_onnx/tower_tok → 本机暗格 [c7]
onnx/vocab（换装前共席位兜底）→ 清单缺省 core/law/model-assets.toml（模型资产入仓批
2026-11-14）。仓外绝对路径＝stderr 点名拒载；起不来时退出码 3＋stderr 一行
（桥外翻译为闭集缺席）。

协议（一问一答、逐行、长活）：请求行 EOF＝桥退（退出码 0）；响应行坏请求也照答
（{"error": "..."}——桥不死，单请求自愈）。CLI 注册表收编为非门行（桥件非人面 CLI，
经 TowerBridge 程序调用；铭牌随 chat-entry 批注）。
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
MAXLEN = 128
BATCH = 16
sys.path.insert(0, str(Path(__file__).resolve().parent))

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

def _resolve() -> tuple[str, str]:
    """模型件解析（五级·模型资产入仓批 2026-11-14）：env SIH_CHAT_TOWER_* → 接入件
    .sih/keys.toml [chat-tower] → 暗格 [chat-models] tower_* → 暗格 [c7]（换装前
    共席位兜底）→ 清单缺省 core/law/model-assets.toml。解析后过守卫：仓外绝对路径
    ＝stderr 点名拒载（返回 None——main 译退出码 3）。"""
    ma = _import_model_assets()
    try:
        law = ma.load_law()
    except ma.ModelAssetError as exc:
        print(f'指纹清单不可用：{exc}', file=sys.stderr, flush=True)
        law = None
    raw = ma.chat_raw_values('tower')
    root = ma.models_root(law) if law is not None else ma.REPO
    out: list[str] = []
    for role in ('tower_onnx', 'tower_tok'):
        value = raw.get(role, '')
        if law is not None:
            path, refusal = ma.resolve_asset(law, role, raw=value, root=root)
            if refusal or path is None:
                print(f"[model-assets] 拒载点名：{refusal or role + ' 解析不出'}", file=sys.stderr, flush=True)
                return None
            value = str(path)
        out.append(value)
    return (out[0], out[1])

def main() -> int:
    resolved = _resolve()
    if resolved is None:
        return 3
    onnx, vocab = resolved
    if not onnx or not vocab or (not Path(onnx).is_file()) or (not Path(vocab).is_file()):
        print('判同塔模型件不在场（env/接入件/暗格/清单五级皆无或不齐）', file=sys.stderr, flush=True)
        return 3
    try:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import BertWordPieceTokenizer
    except ImportError as e:
        print(f'判同塔依赖不在（onnxruntime/tokenizers/numpy）：{e}', file=sys.stderr, flush=True)
        return 3
    ort.set_default_logger_severity(3)
    so = ort.SessionOptions()
    so.intra_op_num_threads = 2
    so.inter_op_num_threads = 1
    so.enable_cpu_mem_arena = False
    sess = ort.InferenceSession(onnx, so, providers=['CPUExecutionProvider'])
    tok = BertWordPieceTokenizer(vocab, lowercase=False, clean_text=True, strip_accents=None, handle_chinese_chars=True)

    def embed(texts: list[str]):
        ids = np.zeros((len(texts), MAXLEN), dtype=np.int64)
        am = np.zeros((len(texts), MAXLEN), dtype=np.int64)
        for i, t in enumerate(texts):
            seq = tok.encode(t).ids[:MAXLEN]
            if len(seq) == MAXLEN:
                seq = seq[:MAXLEN - 1] + [102]
            ids[i, :len(seq)] = seq
            am[i, :len(seq)] = 1
        out = []
        for i in range(0, len(texts), BATCH):
            b = slice(i, i + BATCH)
            feed = {'input_ids': ids[b], 'attention_mask': am[b], 'token_type_ids': np.zeros_like(ids[b])}
            out.append(np.asarray(sess.run(None, feed)[0], dtype=np.float64))
        return np.concatenate(out, axis=0)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            pairs = req.get('pairs', []) if isinstance(req, dict) else None
            if not isinstance(pairs, list):
                raise ValueError('pairs 不是列表')
            flat, keep = ([], [])
            for pair in pairs:
                if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    raise ValueError(f'对子形不合：{pair!r}')
                flat.extend((str(pair[0]), str(pair[1])))
                keep.append(True)
            if not flat:
                print(json.dumps({'scores': []}), flush=True)
                continue
            vecs = embed(flat)
            scores = []
            for i in range(0, len(flat), 2):
                d = float((vecs[i] * vecs[i + 1]).sum())
                scores.append(round(min(1.0, max(0.0, d)), 6))
            print(json.dumps({'scores': scores}), flush=True)
        except Exception as e:
            print(json.dumps({'error': str(e)}), flush=True)
    return 0
if __name__ == '__main__':
    sys.exit(main())
