"""本地桥（local_bridges）——语义闸的本地模型子进程薄封装。

照抄 py 面三 runner 的 stdin/stdout 协议（判同塔 chat_tower_runner／填卡
chat_fill_runner；判桥 chat_judge_runner 在法源 [bridge] 占位在册、v1 读数不
消费），runtime 侧**不 import py/ 任何件**（两根纪律——协作只经子进程契约）。

协议（以 py 面三 runner 的实际实现为准）：
  * 判同塔 runner：stdin 逐行 {"pairs": [[a, b], ...]} → stdout 逐行
    {"scores": [s, ...]}（每对一分，clamp(dot)∈[0,1]；请求行 EOF＝桥退）。
  * 填卡 runner：stdin 逐行 {"prompt": str, "max_tokens": int} → stdout 逐行
    {"ok", "content", "n_gen_tokens", "truncated", "clamped"}（E2E-V4 FillFace
    信封）；**首行 hello 握手**（装载秒数自报；模型件不在场＝退出码 3＋error 行）。

桥纪律（照 py/chat_entry.py TowerBridge/FillBridge 先例）：懒启动（首问现起）、
缺席粘滞（首败即定，本实例不回）、逐问互斥（共享桥）、select 读超时（模型装载
余量）。桥缺席＝BridgeAbsent，缺席原因闭集照 chat 先例：塔＝单值「判同塔不在场」；
填卡＝「端点未配置／端点报错／端点不可达／响应不合形」四值映射（本地件的「端点」
＝子进程桥，语义如实对位）。

模型件路径解析序（照 chat_entry 三级解析先例的 env 面＋接入件级）：env（法源
[bridge.*_files] 声明的覆盖名）＞ 接入件（keys_rel 指的 .sih/keys.toml 接入段
files.<key>）＞ 缺席。解析出的路径经子进程 env 递给 runner（runner 侧 env 优先
级最高——子进程契约零改动）。解释器解析序＝env 名＞缺省路径＞缺席（缺省路径住
法源件，换机器缺席即桥缺席，如实记）。

零远端：本件只起本地子进程（无任何远端 transport 路径——runtime/tests/
test_semantic_gate.py 有静态绊线＋动态零调用断言钉着）。
"""
from __future__ import annotations

import json
import os
import threading
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]      # runtime/bench/ → runtime → 仓根

#: 塔缺席闭集（单值——照 py/chat_entry.py TOWER_ABSENT）。
TOWER_ABSENT = ("判同塔不在场",)

#: 填卡缺席闭集（四值——照 py/chat_entry.py FillBridge 的缺席映射）。
FILL_ABSENT = ("端点未配置", "端点报错", "端点不可达", "响应不合形")


class BridgeAbsent(Exception):
    """桥缺席（原因取缺席闭集——塔单值／填卡四值；粘滞面由各桥自管）。"""


def load_keys_doc(keys_rel: str) -> dict:
    """接入件现读（一段＝一条通道；缺件/坏件＝空册——缺席路径，不猜）。"""
    path = REPO / str(keys_rel or "")
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, ValueError):
        return {}


def _section_files(keys_doc: dict, section: str) -> dict:
    seg = keys_doc.get(section) if isinstance(keys_doc.get(section), dict) else {}
    files = seg.get("files") if isinstance(seg.get("files"), dict) else {}
    return files


def resolve_tower_files(bridge_cfg: dict, env: dict, keys_doc: dict) -> dict:
    """判同塔模型件路径（env＞接入件＞缺席）：{"onnx": …, "vocab": …}（缺席＝空串）。"""
    tf = bridge_cfg.get("tower_files") or {}
    files = _section_files(keys_doc, str(tf.get("section") or ""))
    out = {}
    for store, env_name, key in (("onnx", tf.get("env_onnx"), tf.get("onnx")),
                                 ("vocab", tf.get("env_vocab"), tf.get("vocab"))):
        value = str(env.get(str(env_name), "") or "").strip()
        if not value:
            value = str(files.get(str(key), "") or "").strip()
        out[store] = value
    return out


def resolve_fill_wiring(bridge_cfg: dict, env: dict, keys_doc: dict) -> str:
    """填卡器 wiring 路径（env＞接入件＞缺席；缺席＝空串）。"""
    ff = bridge_cfg.get("fill_files") or {}
    files = _section_files(keys_doc, str(ff.get("section") or ""))
    value = str(env.get(str(ff.get("env_wiring")), "") or "").strip()
    if not value:
        value = str(files.get(str(ff.get("wiring")), "") or "").strip()
    return value


class TowerLinkBridge:
    """判同塔桥客户端：长活子进程（解释器跑法源 [bridge].tower_runner 指的 runner
    脚本），stdin 逐行对子列表 → stdout 逐行分数数组（clamp(dot)∈[0,1]，与聊天口
    塔分同口径）。懒启动＋缺席粘滞＋逐问互斥＋select 读超时（照 py/chat_entry.py
    TowerBridge 纪律）；起不来／EOF／答非所问／读超时＝BridgeAbsent（闭集单值）。"""

    def __init__(self, bridge_cfg: dict, *, env: dict | None = None):
        self.cfg = dict(bridge_cfg or {})
        self.env = dict(os.environ if env is None else env)
        self.runner = REPO / str(self.cfg.get("tower_runner") or "")
        self.timeout = float(self.cfg.get("tower_read_timeout") or 120)
        self.proc = None
        self.absent = False                          # 缺席粘滞（首败即定，本实例不回）
        self._lock = threading.Lock()                # 逐问互斥（共享桥）

    def _python(self) -> str:
        name = str(self.cfg.get("tower_python_env") or "")
        return (self.env.get(name, "").strip()
                or str(self.cfg.get("tower_python_default") or "").strip())

    def _ensure(self) -> None:
        """懒启动：解释器不在／模型件不齐＝缺席（不冒充、不硬起）。"""
        import subprocess as _sp
        if self.proc is not None:
            return
        python = self._python()
        if not python or not Path(python).is_file():
            self.absent = True
            raise BridgeAbsent(TOWER_ABSENT[0])
        files = resolve_tower_files(self.cfg, self.env,
                                    load_keys_doc(self.cfg.get("keys_rel")))
        absent_keys = [k for k, v in files.items() if not v or not Path(v).is_file()]
        if absent_keys:
            self.absent = True
            raise BridgeAbsent(TOWER_ABSENT[0])
        child_env = dict(self.env)
        tf = self.cfg.get("tower_files") or {}
        child_env[str(tf.get("env_onnx") or "")] = files["onnx"]
        child_env[str(tf.get("env_vocab") or "")] = files["vocab"]
        try:
            self.proc = _sp.Popen([python, str(self.runner)],
                                  stdin=_sp.PIPE, stdout=_sp.PIPE, stderr=_sp.PIPE,
                                  env=child_env)
        except OSError:
            self.absent = True
            raise BridgeAbsent(TOWER_ABSENT[0]) from None

    def _fail(self) -> BridgeAbsent:
        self.absent = True
        return BridgeAbsent(TOWER_ABSENT[0])

    def scores(self, pairs: list[tuple[str, str]]) -> list[float]:
        """一对子列表一分（缺席即抛 BridgeAbsent——闭集单值，不冒充）。"""
        import select
        import subprocess as _sp
        with self._lock:
            if self.absent:
                raise BridgeAbsent(TOWER_ABSENT[0])
            self._ensure()
            try:
                req = json.dumps({"pairs": [[str(a), str(b)] for a, b in pairs]},
                                 ensure_ascii=False) + "\n"
                self.proc.stdin.write(req.encode("utf-8"))
                self.proc.stdin.flush()
                ready, _, _ = select.select([self.proc.stdout], [], [], self.timeout)
                if not ready:
                    raise self._fail()               # 读超时
                line = self.proc.stdout.readline()
                if not line:
                    raise self._fail()               # 桥死（EOF）
                doc = json.loads(line.decode("utf-8"))
                out = doc.get("scores") if isinstance(doc, dict) else None
                if not isinstance(out, list) or len(out) != len(pairs) or "error" in doc:
                    raise self._fail()               # 答非所问／单请求报错
                return [float(x) for x in out]
            except BridgeAbsent:
                raise
            except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
                raise self._fail() from None


class FillCardBridge:
    """填卡桥客户端（FT-9A 本地拆解）：长活子进程（解释器跑法源 [bridge].fill_runner
    指的 runner 脚本——模型件三级解析进桥件、路径经子进程 env 递入），stdin 逐行
    作业 → stdout 逐行回包（E2E-V4 FillFace 信封）；**首行 hello 握手**（装载秒数
    自报）。懒启动＋缺席粘滞＋逐问互斥（塔桥同款纪律）。缺席映射照 chat FillBridge：
    解释器不在／模型件不在＝「端点未配置」；桥死＝「端点报错」；读超时＝「端点不可达」；
    越形＝「响应不合形」。"""

    def __init__(self, bridge_cfg: dict, *, env: dict | None = None):
        self.cfg = dict(bridge_cfg or {})
        self.env = dict(os.environ if env is None else env)
        self.runner = REPO / str(self.cfg.get("fill_runner") or "")
        self.timeout = float(self.cfg.get("fill_read_timeout") or 180)
        self.proc = None
        self.absent = False                          # 缺席粘滞
        self._absent_reason = ""
        self.hello: dict | None = None               # 握手面（load_sec/face 自报）
        self._lock = threading.Lock()

    def _python(self) -> str:
        name = str(self.cfg.get("fill_python_env") or "")
        return (self.env.get(name, "").strip()
                or str(self.cfg.get("fill_python_default") or "").strip())

    def _fail(self, reason: str) -> BridgeAbsent:
        self.absent = True
        if not self._absent_reason:
            self._absent_reason = reason
        return BridgeAbsent(reason)

    def _ensure(self) -> None:
        """懒启动＋hello 握手（起不来/模型件不在＝缺席，如实翻译闭集四值）。"""
        import select
        import subprocess as _sp
        if self.proc is not None:
            return
        python = self._python()
        if not python or not Path(python).is_file():
            raise self._fail("端点未配置")           # 解释器不在（env 未设且缺省不在本机）
        wiring = resolve_fill_wiring(self.cfg, self.env,
                                     load_keys_doc(self.cfg.get("keys_rel")))
        if not wiring or not (Path(wiring) / "fill_ort_server.py").is_file():
            raise self._fail("端点未配置")           # 模型件不在（三级解析皆空或缺件）
        child_env = dict(self.env)
        ff = self.cfg.get("fill_files") or {}
        child_env[str(ff.get("env_wiring") or "")] = wiring
        try:
            self.proc = _sp.Popen([python, str(self.runner)],
                                  stdin=_sp.PIPE, stdout=_sp.PIPE, stderr=_sp.PIPE,
                                  env=child_env)
        except OSError:
            raise self._fail("端点未配置") from None
        ready, _, _ = select.select([self.proc.stdout], [], [], self.timeout)
        if not ready:
            raise self._fail("端点不可达")           # 握手超时（装载久卡）
        line = self.proc.stdout.readline()
        if not line:
            raise self._fail("端点报错")             # 桥死（EOF——起即崩）
        try:
            doc = json.loads(line.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise self._fail("端点报错") from None
        if not isinstance(doc, dict) or doc.get("hello") is not True:
            # error 行＝模型件不在（三级解析皆空）——照 chat FillBridge 对位
            raise self._fail("端点未配置")
        self.hello = doc

    def generate(self, prompt: str, max_tokens: int = 320) -> dict:
        """一问一答（回包 dict＝FillFace 信封；缺席即抛 BridgeAbsent——闭集四值映射）。"""
        import select
        with self._lock:
            if self.absent:
                raise BridgeAbsent(self._absent_reason or "端点报错")
            self._ensure()
            try:
                req = json.dumps({"prompt": str(prompt), "max_tokens": int(max_tokens)},
                                 ensure_ascii=False) + "\n"
                self.proc.stdin.write(req.encode("utf-8"))
                self.proc.stdin.flush()
                ready, _, _ = select.select([self.proc.stdout], [], [], self.timeout)
                if not ready:
                    raise self._fail("端点不可达")
                line = self.proc.stdout.readline()
                if not line:
                    raise self._fail("端点报错")     # 桥死（EOF——中途崩）
                doc = json.loads(line.decode("utf-8"))
                if not isinstance(doc, dict) or doc.get("ok") is not True or \
                        not isinstance(doc.get("content"), str):
                    raise self._fail("响应不合形" if isinstance(doc, dict)
                                     and doc.get("ok") is False
                                     and "error" not in doc else "端点报错")
                return doc
            except BridgeAbsent:
                raise
            except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
                raise self._fail("端点报错") from None


class BridgeSet:
    """闸消费的桥对：.tower（判同塔打分）＋.fill（FT-9A 生成）。判桥三桥之一在册
    占位（法源 [bridge].judge_runner），v1 读数项不消费——留位待读数立卡线批。"""

    def __init__(self, tower: TowerLinkBridge, fill: FillCardBridge):
        self.tower = tower
        self.fill = fill
