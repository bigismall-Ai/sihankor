"""填卡器桥（chat_fill_runner）——跑在带 onnxruntime-genai 的解释器里的 FT-9A 填卡子进程：stdin 逐行收 JSON 作业（{"prompt": str}）→ stdout 逐行回 JSON（{"content": str, "n_gen_tokens": int, "truncated": bool, "clamped": bool}——E2E-V4 FillFace 信封逐字兼容）；模型件三级解析（env SIH_CHAT_FILL_WIRING → 暗格 [chat-models] → 参数件缺省）。
stdin 逐行收 JSON 作业（{"prompt": str}）→ stdout 逐行回 JSON
（{"content": str, "n_gen_tokens": int, "truncated": bool, "clamped": bool, "elapsed": float}）。

协议与来历（聊天口·本地四件套拆解接线批）：deep 拆解席＝FT-9A 填卡器（E2E-V4 全链大考
全绿的填卡角色）接进聊天口——服务进程带不起 genai，用子进程桥隔离依赖（塔桥
py/chat_tower_runner.py 先例）。解释器由 SIH_CHAT_FILL_PYTHON 指定（缺省
experiments/ort-unify/.venv-ortfill/bin/python），模型件三级解析（承 c7tower 三级纪律）：
env SIH_CHAT_FILL_WIRING → 本机暗格 eye-onnx.local.toml [chat-models].fill_wiring →
参数件 core/law/chat-memory.toml [chat-models].fill_wiring（缺省空＝缺席）。
wiring 目录须含 fill_ort_server.py（包内件 import 不改一字——E2E 先例）；FillFace() 缺省
即包内 models/ft9a-ort＋config-serve-ort.json（贪心）。

生成上限（2026-11-25 用户裁定）：引擎侧**不设任何输出上限**——作业协议里没有输出上限键，
本桥也**不传**上限参数（face.generate(prompt)）：上限是模型提供方的事，模型包按自带部署缺省
跑，截断与否由包如实回报（truncated/clamped 照旧上报）。

接线逐字承 E2E-V4（e2e_fill_worker_v4.py）：resident 长活、fd 1 协议换（引擎层若直写
fd 1 不污 JSONL——E2E 同款防护）、PING 心跳、0-token／截断如实报（truncated/clamped）。
模型件不在场＝退出码 3＋首行 {"error"}（桥外翻译为闭集缺席「端点未配置」）。
prompt 形承真实流水线（E2E 事故账 #4：手造极简 prompt 出 0-token——调用方须给
[breakdown卡] 前缀的真实卡 prompt，本件不造 prompt）。

CLI 注册表收编为非门行（桥件非人面 CLI，经 FillBridge 程序调用；铭牌随 chat-entry 批注）。
"""
from __future__ import annotations
import json
import os
import sys
import time
from pathlib import Path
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

def _resolve_wiring() -> str | None:
    """模型件解析（模型资产入仓批 2026-11-14）：env SIH_CHAT_FILL_WIRING → 接入件
    .sih/keys.toml [chat-fill] → 本机暗格 [chat-models] → 参数件 [chat-models] →
    清单缺省 core/law/model-assets.toml。仓外绝对路径＝stderr 点名拒载（None→退出码 3）。"""
    ma = _import_model_assets()
    try:
        law = ma.load_law()
    except ma.ModelAssetError as exc:
        print(f'指纹清单不可用：{exc}', file=sys.stderr, flush=True)
        law = None
    raw = ma.chat_raw_values('fill').get('fill_wiring', '')
    if law is None:
        return raw
    root = ma.models_root(law)
    path, refusal = ma.resolve_asset(law, 'fill_wiring', raw=raw, root=root)
    if refusal or path is None:
        print(f"[model-assets] 拒载点名：{refusal or 'fill_wiring 解析不出'}", file=sys.stderr, flush=True)
        return None
    return str(path)

def main() -> int:
    wiring = _resolve_wiring()
    if wiring is None:
        return 3
    if not wiring or not Path(wiring, 'fill_ort_server.py').is_file():
        print(json.dumps({'error': '填卡器模型件不在场（env/接入件/暗格/参数件/清单五级皆空或 wiring 缺件）', 'wiring': wiring}, ensure_ascii=False), flush=True)
        return 3
    sys.path.insert(0, wiring)
    try:
        from fill_ort_server import FillFace
    except Exception as e:
        print(json.dumps({'error': f'填卡器接线件装载失败：{type(e).__name__}: {e}'}, ensure_ascii=False), flush=True)
        return 3
    t0 = time.perf_counter()
    try:
        face = FillFace()
    except Exception as e:
        print(json.dumps({'error': f'填卡器模型装载失败：{type(e).__name__}: {e}'}, ensure_ascii=False), flush=True)
        return 3
    load_sec = time.perf_counter() - t0
    proto_fd = os.dup(1)
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)

    def emit(obj):
        os.write(proto_fd, (json.dumps(obj, ensure_ascii=False) + '\n').encode('utf-8'))
    emit({'hello': True, 'load_sec': round(load_sec, 3), 'face': 'ft9a-ort-fill'})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        if line == 'PING':
            emit({'pong': True})
            continue
        t1 = time.perf_counter()
        try:
            job = json.loads(line)
            prompt = str(job.get('prompt', ''))
            if not prompt.strip():
                emit({'ok': False, 'error': 'prompt 为空'})
                continue
            out = face.generate(prompt)
            emit({'ok': True, 'content': out['content'], 'n_gen_tokens': out['n_gen_tokens'], 'truncated': out['truncated'], 'clamped': out['clamped_to_ceiling'], 'elapsed': round(time.perf_counter() - t1, 4)})
        except Exception as e:
            emit({'ok': False, 'error': f'{type(e).__name__}: {e}', 'elapsed': round(time.perf_counter() - t1, 4)})
    return 0
if __name__ == '__main__':
    sys.exit(main())
