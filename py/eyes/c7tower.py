"""eye-c7tower——提名者·判同塔（nominator）：c7 静态 int8 ONNX 语义判分。

role=nominator／determinism=deterministic／cost=free；落点 py/eyes/c7tower.py。
装席位说明（裁定 intent-dock-1 §四「ranker eye v2」的施工落位）：本眼装**提名席**
而非顶替定排者——裁定同条「onnxruntime 不可导入＝闭集缺席、亮旗不报错」与
「定排者恰一只在役」不可兼得（定排者缺席＝选眼不成军），提名席两全：本机有模型
即出语义提名，没有即如实缺席、eye-ngram 照常定排。
缺席口径承插座立制：**构造不抛**（EyesSession 组军不 catch），重活懒加载到
第一次 nominate，端点不齐＝提名时 EyeAbsent（状态闭集缺席粘滞）。
模型件与词表不入仓（D19 同精神）：解析序 env（SIH_EYE_C7_ONNX／SIH_EYE_C7_VOCAB）
→ 本机暗格 eye-onnx.local.toml [c7] → 政策缺省空＝缺席「端点未配置」。
依赖 onnxruntime＋tokenizers＋numpy 由运行方 python 自备：不可导入＝缺席。
打分接线逐字承 E2E-V4（e2e_ort_worker_v3.C7：BertWordPiece 词表、maxlen=128、
截断补 102、embedding 点积、批 16、intra 2 线程——与 wiring 红线口径同源）。
提名＝语义分过政策地板线（[c7].floor）的前 top_m 名（[c7].top_m，同分 fid
升序）——代码零私设阈值。
"""
from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

from . import Eye, EyeAbsent

# 引导（登记形·R129.1 第二步）：本包的家（设备面）进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）

MAXLEN = 128
BATCH = 16
SPEC = ("v2:c7-negABC-static-int8:s20261019:emb-dot:maxlen=128:"
        "corpus=claims+label+gloss:join=·")

LOCAL = boot.repo_root(Path(__file__)) / "eye-onnx.local.toml"


def _resolve(policy_c7: dict) -> tuple[str, str]:
    """模型件解析（三级，同 eye-llm-judge 端点口径）：env → 本机暗格 → 政策缺省。"""
    env_onnx = os.environ.get("SIH_EYE_C7_ONNX", "").strip()
    env_vocab = os.environ.get("SIH_EYE_C7_VOCAB", "").strip()
    loc_onnx = loc_vocab = ""
    if LOCAL.is_file():
        try:
            d = tomllib.loads(LOCAL.read_text(encoding="utf-8")).get("c7", {})
            loc_onnx = str(d.get("onnx", "")).strip()
            loc_vocab = str(d.get("vocab", "")).strip()
        except Exception:
            loc_onnx = loc_vocab = ""
    onnx = env_onnx or loc_onnx or str(policy_c7.get("onnx", "")).strip()
    vocab = env_vocab or loc_vocab or str(policy_c7.get("vocab", "")).strip()
    return onnx, vocab


class C7TowerEye(Eye):
    id = "eye-c7tower"
    role = "nominator"
    determinism = "deterministic"
    cost = "free"
    spec = SPEC

    def __init__(self, policy: dict | None = None):
        if policy is None:
            from . import load_policy
            policy = load_policy()
        c7 = policy.get("c7", {})
        self._onnx, self._vocab = _resolve(c7)
        self._np = self._sess = self._tok = None
        self.top_m = max(1, int(c7.get("top_m", 3)))
        self.floor = float(c7.get("floor", 0.50))

    def _ensure(self) -> None:
        """懒加载（首提现装）：端点不齐／依赖不在＝EyeAbsent，缺席粘滞由会话记。"""
        if self._sess is not None:
            return
        if (not self._onnx or not self._vocab
                or not Path(self._onnx).is_file() or not Path(self._vocab).is_file()):
            raise EyeAbsent("端点未配置")
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import BertWordPieceTokenizer
        except ImportError as e:
            raise EyeAbsent("端点未配置") from e
        ort.set_default_logger_severity(3)
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        so.inter_op_num_threads = 1
        so.enable_cpu_mem_arena = False
        self._np = np
        self._sess = ort.InferenceSession(self._onnx, so,
                                          providers=["CPUExecutionProvider"])
        self._tok = BertWordPieceTokenizer(self._vocab, lowercase=False,
                                           clean_text=True, strip_accents=None,
                                           handle_chinese_chars=True)

    def _embed(self, texts: list[str]):
        np = self._np
        ids = np.zeros((len(texts), MAXLEN), dtype=np.int64)
        am = np.zeros((len(texts), MAXLEN), dtype=np.int64)
        for i, t in enumerate(texts):
            seq = self._tok.encode(t).ids[:MAXLEN]
            if len(seq) == MAXLEN:
                seq = seq[: MAXLEN - 1] + [102]
            ids[i, : len(seq)] = seq
            am[i, : len(seq)] = 1
        out = []
        for i in range(0, len(texts), BATCH):
            block = slice(i, i + BATCH)
            feed = {"input_ids": ids[block], "attention_mask": am[block],
                    "token_type_ids": np.zeros_like(ids[block])}
            out.append(np.asarray(self._sess.run(None, feed)[0], dtype=np.float64))
        return np.concatenate(out, axis=0)

    def nominate(self, query: dict, corpus: list[dict]) -> list[dict]:
        """语义提名：查询对全册点积，过地板线的前 top_m 名（同分 fid 升序）——本机逐字节可重算。"""
        if not corpus:
            return []
        self._ensure()
        q = self._embed([query["text"]])[0]
        sims = self._embed([str(c.get("text", "")) for c in corpus]) @ q
        ranked = sorted(((str(c.get("fid")), float(s)) for c, s in zip(corpus, sims)),
                        key=lambda t: (-t[1], t[0]))
        out = []
        for fid, s in ranked[: self.top_m]:
            if s < self.floor:
                break
            out.append({"fid": fid, "score": round(max(0.0, min(1.0, s)), 6),
                        "why": f"c7 语义分 {s:.3f}（emb-dot）"})
        return out
