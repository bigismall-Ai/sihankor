#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FT-9A · 填卡面接线件（**ONNX Runtime GenAI 引擎**，llama-server 信封兼容，零远端依赖）

这是 FT-9A 原 llama-server 接线的 ORT 重嵌版（前身＝`fill_mnn_server.py`，信封逐字
兼容照抄——上游调用方零改动）：

    GET  /health                     → {"status": "ok", ...}      （就绪判据）
    POST /completion                 → {"content": "...", ...}    （llama-server 原形）
    POST /v1/completions             → 同上（另给一条别名，免得上游换路径时改代码）
    GET  /props                      → 部署参数自报

## 为什么是 ONNX Runtime（承用户裁定 2026-10-27）

全厂引擎统一为 ONNX Runtime（废 2026-10-18 MNN 统一栈裁定）：质检员/塔/交叉已 ORT，
填卡器本批换装（FT-9A-ORT 形）。引擎层＝onnxruntime-genai 0.18（int4 MatMulNBits
blocksize 32 对称、accuracy_level=4）。

## 限长怎么来的：请求期直截，不再需要「跑满再截」

MNN 版走「装载期天花板＋跑满再按 token 截」是因为 pymnn 只暴露两参版 response。
ORT GenAI 的 `GeneratorParams.set_search_options(max_length=…)` 是**请求期属性**，
可逐请求给 `prompt_len + min(max_tokens, ceiling)`。贪心解码逐 token 确定、前缀无关
（等价性实测见 fill_mnn_server.py 头注），故「直截到 N」与「跑满 320 再取前 N」
逐字相等，本件按请求直截并如实报 `truncated`（撞长上限且末 token 非 EOS 即截）。

## 红线

零远端 API（只读本包内文件 ＋ 127.0.0.1 回环）／判读零 LLM／禁读 experiments/cases/
／不杀任何非本进程起的进程。贪心是口径承重（五微件/型格卷读数皆贪心下判出），
启动即断言，不等到出文才发现采样器变了。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)

DEFAULT_MODEL_DIR = os.path.join(PKG, "models", "ft9a-ort")
DEFAULT_CONFIG = os.path.join(DEFAULT_MODEL_DIR, "config-serve-ort.json")
DEFAULT_CEILING = 320          # 承 MNN 包 config-serve.json max_new_tokens 天花板


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


class FillFace:
    """填卡面：GenAI Model 常驻单实例。构造即装载，之后 generate() 无网络。"""

    def __init__(self, model_dir: str = DEFAULT_MODEL_DIR, config: str = DEFAULT_CONFIG):
        import onnxruntime_genai as og          # 延后 import：--help 不该拖起引擎
        self.model_dir = model_dir
        self.config_path = config
        cfg_path = os.path.join(model_dir, "genai_config.json")
        gcfg = json.load(open(cfg_path, encoding="utf-8"))
        # 贪心是读数承重口径，启动即断言
        sr = gcfg.get("search", {})
        if sr.get("do_sample", False):
            raise SystemExit("[fail] 红线：采样器须为贪心（do_sample=false；top_k 逐请求强制 1——"
                             "builder 缺省 search 块 top_k=50 仅在采样开启时生效，贪心下无效果）")
        serve = {}
        if os.path.isfile(config):
            serve = json.load(open(config, encoding="utf-8"))
        self.ceiling = int(serve.get("max_new_tokens", DEFAULT_CEILING))
        self.eos = int(gcfg["model"]["eos_token_id"])
        t0 = time.perf_counter()
        self.model = og.Model(model_dir)
        self.tok = og.Tokenizer(self.model)
        self.load_sec = time.perf_counter() - t0
        self._og = og
        self._lock = threading.Lock()           # 逐请求串行（与 MNN 版同口径）

    def generate(self, prompt: str, max_tokens: int | None = None) -> dict:
        n = self.ceiling if max_tokens is None else int(max_tokens)
        if n <= 0:
            raise ValueError("max_tokens 须为正整数")
        over = n > self.ceiling
        n_eff = min(n, self.ceiling)            # 超过天花板的按天花板跑，并如实报出
        t0 = time.perf_counter()
        with self._lock:
            ids = list(self.tok.encode(prompt))
            params = self._og.GeneratorParams(self.model)
            params.set_search_options(do_sample=False, top_k=1,
                                      max_length=len(ids) + n_eff)
            gen = self._og.Generator(self.model, params)
            gen.append_tokens(ids)
            while not gen.is_done():
                gen.generate_next_token()
            seq = list(gen.get_sequence(0))
            new_ids = seq[len(ids):]
            hit_len = len(new_ids) >= n_eff and (not new_ids or new_ids[-1] != self.eos)
            if new_ids and new_ids[-1] == self.eos:
                new_ids = new_ids[:-1]
            text = self.tok.decode(new_ids)
        return {"content": text, "n_gen_tokens": min(len(new_ids), n_eff),
                "max_tokens": n, "ceiling": self.ceiling,
                "truncated": bool(hit_len), "clamped_to_ceiling": over,
                "elapsed": round(time.perf_counter() - t0, 4)}

    def provenance(self) -> dict:
        files = {}
        for name in ("model.onnx", "model.onnx.data", "genai_config.json",
                     "tokenizer.json", "tokenizer_config.json", "chat_template.jinja"):
            p = os.path.join(self.model_dir, name)
            if os.path.isfile(p):
                files[name] = {"bytes": os.path.getsize(p), "sha256": sha256(p)}
        return {"face": "ft9a-ort-fill", "backend": "onnxruntime-genai 0.18 (MatMulNBits int4 blocksize32 sym, CPU)",
                "config": {"path": self.config_path,
                           "sha256": sha256(self.config_path) if os.path.isfile(self.config_path) else None},
                "model_dir": self.model_dir, "files": files,
                "ceiling_max_new_tokens": self.ceiling,
                "sampler": "greedy（do_sample=false, top_k=1）——五微件/型格卷读数承重口径",
                "remote_api": "none", "load_sec": round(self.load_sec, 3),
                "thread_num": json.load(open(os.path.join(self.model_dir, "genai_config.json"),
                                             encoding="utf-8")).get("decoder", {}).get(
                    "session_options", {}).get("intra_op_num_threads")}


def serve(a) -> int:
    f = FillFace(a.model_dir, a.config)
    prov = f.provenance()
    access_log, alock = a.access_log, threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/health", "/healthz"):
                self._send(200, {"status": "ok", "face": prov["face"],
                                 "backend": prov["backend"],
                                 "slots_idle": 1, "slots_processing": 0,
                                 "model_sha256": prov["files"]["model.onnx.data"]["sha256"],
                                 "model_bytes": prov["files"]["model.onnx.data"]["bytes"],
                                 "ceiling_max_new_tokens": f.ceiling,
                                 "remote_api": "none"})
                return
            if self.path == "/props":
                self._send(200, prov); return
            self._send(200, {"usage": 'POST /completion {"prompt": "...", "max_tokens": 180}',
                             "returns": {"content": "生成文本", "n_gen_tokens": "int"},
                             "health": "GET /health → {\"status\":\"ok\"}（就绪判据）"})

        def do_POST(self):
            if self.path not in ("/completion", "/v1/completions"):
                self._send(404, {"error": "not found"}); return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(n).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send(400, {"error": "请求体非合法 JSON"}); return
            prompt = req.get("prompt")
            if not isinstance(prompt, str) or not prompt.strip():
                self._send(400, {"error": "prompt 须为非空字符串"}); return
            mt = req.get("max_tokens", req.get("n_predict", None))
            try:
                out = f.generate(prompt, mt)
            except ValueError as e:
                self._send(400, {"error": str(e)}); return
            except Exception as e:                        # noqa: BLE001
                self._send(502, {"error": "fill: %s" % e}); return
            if access_log:
                rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                       "max_tokens": out["max_tokens"], "n_gen_tokens": out["n_gen_tokens"],
                       "truncated": out["truncated"], "elapsed": out["elapsed"],
                       "prompt_head": prompt[:120]}
                with alock:
                    with open(access_log, "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            self._send(200, out)

        def log_message(self, fmt, *args):
            pass

    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print("ft9a fill-face on http://%s:%d ｜ backend=onnxruntime-genai ｜ weight_sha=%s ｜ "
          "ceiling=%d tok ｜ greedy ｜ zero-remote"
          % (a.host, a.port, prov["files"]["model.onnx.data"]["sha256"][:16],
             f.ceiling), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def main() -> int:
    P = argparse.ArgumentParser(description="FT-9A 填卡面接线件（ORT GenAI 引擎，llama-server 信封兼容）")
    P.add_argument("--model-dir", default=DEFAULT_MODEL_DIR)
    P.add_argument("--config", default=DEFAULT_CONFIG, help="部署配置（max_new_tokens 天花板等）")
    P.add_argument("--host", default="127.0.0.1")
    P.add_argument("--port", type=int, default=8290)
    P.add_argument("--access-log", default=None, help="append-only 票面台账")
    a = P.parse_args()
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ.setdefault(k, "4")
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")   # 本面 CPU 恒定，禁碰 GPU
    return serve(a)


if __name__ == "__main__":
    sys.exit(main())
