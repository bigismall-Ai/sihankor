"""提案员·LLM（chat_proposer，库件无 CLI 面）——提案源库件（MVP-2 落地；3a 起聊天口换锚点工作台
形态、每卡必拍板流废弃——本件保留为 3b llm 拆解席的换装底座：缺席闭集/端点解析/录音面/出口降档
照旧，缺席闭集与出口形仍入 chat_entry --selftest 库件面三断言）。

ANCHOR-DESIGN 阶段 1「提案通道」落地：LLM 只作不可信提案生成器（法条 ANC-10 通道收口，
core/mathematical-model/anchor-algebra.toml）——出口必为「候选对象＋证据草案」：每张卡＝
一句话改动提案＋落点（候选对象）＋自报证据类型与内容（证据草案，标注为草案＝软证）。
硬证 check 只能来自机械跑门/测试，LLM 自报的 check/proof 不认（构造时即降档 trace
草案）。机械收表、内环照判（人判拍板——LLM 碰不到执行面，ANC-10 的 ¬anchor.exec.touch(c)）。

接口（RUL chat-entry-mvp1 换装点，同 propose/done_note 接口换装、账与渲染零改动）：
    propose() -> 卡 dict｜None      下一张候选卡（形同 SCRIPT_CARDS 元素，另带 llm=True 标记）
    done_note(decided_count) -> str｜None   交卷尾注（列表派完且全判后）

端点解析（席位配置批 2026-11-11 起经席位册统一，RUL model-seats-law；2026-11-11 搬家批
后席位册住 .sih/seats.toml（机器本地·不进 git），法源只留薄政策
core/law/seat-policy.toml；同日接入件批后接入件升格为完整接入 .sih/keys.toml（一条＝
一家：厂家/协议/端点/模型/钥匙五键齐）；同日接入件格式终版批后终版：接入件一段＝一条通道
（模型嵌在段的 model 子表下），.sih/seats.toml 退为派席表（只有 [seats] 一张 KV 映射：
角色→接入名/接入名/模型名）——
解析序与闭集住政策，接入身份（端点/模型/钥匙）住接入件那一段，派席住角色→引用表；
旧径 env→暗格→册内联收拢为 seats.resolve——chat-decomposer 角色缺省席由派席表指派：
env 旧名 SIH_BASE_URL/SIH_MODEL/SIH_API_KEY 经接入段 legacy_env 继续认、env 压过接入件）：
    解析序皆空＝闭集缺席「端点未配置」；席位册不在场（克隆态零席位）或角色未派席＝同样
    如实缺席「端点未配置」（不瘫工具——剧本兜底）；SIH_EYE_OFFLINE=1 时 env 与接入件的
    端点/模型/钥匙两级一律空（隔离开关＝整席拔线，测试不烧钱且不拿真地址敲真端点）。预算同 eye-policy [llm] budget_calls/
    budget_tokens（会话内自守一份计数）。录音记 endpoint_source（老词表映射兼容）。

传输层＝curl 子进程（runtimes 侧教训：urllib 的客户端签名被端点边缘封禁 CF 1010，
experiments/exp-runtime-ab/runs/_c3pin 的修法——同请求／同头／同超时，语义零改动；
py/eyes/llm.py 现仍是 urllib 面，不抄）。

原始响应入录音（照眼窝 anchored 先例）：响应全文＋哈希落 generated/model/proposal-recordings/
（文件名＝响应哈希；query_hash＋raw 双料哈希——同响应异查询不撞档、同查询异响应必分档），
可回放可审计（verify_recording 查录音在场＋指纹自洽）。

缺席闭集 ProposerAbsent：端点未配置／端点不可达／端点报错／预算上限／响应不合形／
守卫拒载（守卫批一出网闸：词典漂了＝不出网；真跑修复批三补进闭集——此前 _guard_payload
带细节串越闭集抛 ProposerError，缺席面走不到回退）——解析失败/越形＝该次缺席如实记
（不重试到好看）；缺席后由 chat_entry 的提案席回退剧本演员并如实记一行「提案员缺席原因」
进流（probe 不瘫精神）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import subprocess
import tomllib
from pathlib import Path

# 引导（登记形·R129.1 第二步）：本件自己的目录进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根与逻辑键一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
POLICY_PATH = ROOT / "core" / "law" / "eye-policy.toml"
RECORDINGS_DIR = ROOT / "generated" / "model" / "proposal-recordings"
SESSION_HEADER = "chat-proposer"

ABSENT_REASONS = ("端点未配置", "端点不可达", "端点报错", "预算上限", "响应不合形", "守卫拒载")
SELF_REPORT_KINDS = ("proof", "check", "trace", "stat")   # ANC-08 四值；proof/check 自报不认→降档


class ProposerError(Exception):
    """提案员不合口径（缺席理由越闭集）——构造/调用即拒，fail-closed。"""


class ProposerAbsent(Exception):
    """提案员缺席（闭集理由，照眼窝 EyeAbsent 先例）——如实记，chat_entry 回退剧本演员。"""

    def __init__(self, reason: str):
        if reason not in ABSENT_REASONS:
            raise ProposerError(f"缺席理由越闭集：{reason!r}（{list(ABSENT_REASONS)}）")
        self.reason = reason
        super().__init__(reason)


# ─────────────────────────────────────────────────────────────────────────
# 哈希与录音面（本地实现，不 import 眼窝——工具件各自独立，法同 eyes 录音公式）
# ─────────────────────────────────────────────────────────────────────────
def sha16(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def query_hash(prompt: str) -> str:
    """查询指纹＝prompt 面哈希（任务意图＋已否清单＋约束清单拼串）。"""
    return "qh:" + sha16(canon({"prompt": prompt}))


def response_hash(qh: str, raw: str) -> str:
    """录音指纹＝（查询哈希＋原始响应）双料哈希——同响应异查询不撞档、同查询异响应必分档。"""
    return "rh:" + sha16(canon({"query_hash": qh, "raw": raw}))


def write_recording(rec: dict, recordings_dir: Path = RECORDINGS_DIR) -> Path:
    """录音落档（文件名＝响应哈希；内容确定，同哈希重写逐字节同——照眼窝 write_recording）。"""
    recordings_dir.mkdir(parents=True, exist_ok=True)
    path = recordings_dir / f"{rec['response_hash'][3:]}.json"
    path.write_text(json.dumps(rec, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")
    return path


def read_recording(rh: str, recordings_dir: Path = RECORDINGS_DIR) -> dict | None:
    path = recordings_dir / f"{rh[3:]}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def verify_recording(rh: str, recordings_dir: Path = RECORDINGS_DIR) -> list[str]:
    """审计对表一道：录音在场＋指纹自洽（哈希重算）。返回红单（空＝过）。"""
    rec = read_recording(rh, recordings_dir)
    if rec is None:
        return [f"提案员录音不在场：{rh}（响应哈希已算，录音却找不到——审计无从回放）"]
    if response_hash(rec.get("query_hash", ""), rec.get("raw", "")) != rh:
        return [f"录音 {rh} 指纹不自洽（query_hash＋raw 重算≠文件名哈希——录音被改或伪造）"]
    return []


# ─────────────────────────────────────────────────────────────────────────
# 端点三级解析（env → 本机暗格 → 政策缺省）与政策面
# ─────────────────────────────────────────────────────────────────────────
def _policy_llm() -> dict:
    """读眼政策 [llm] 段（端点/模型/超时/预算缺省面；坏件＝空段→闭集缺席）。"""
    try:
        doc = tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    llm = doc.get("llm")
    return llm if isinstance(llm, dict) else {}


def resolve_endpoint(policy_llm: dict | None = None) -> tuple[str, str, str, str]:
    """端点两级解析：返回 (base, model, api_key, source)。

    席位配置批（2026-11-11，RUL model-seats-law）起经席位册统一解析（py/seats.py）；同日
    接入件批与格式终版批：接入身份（端点/模型/钥匙）住接入件 .sih/keys.toml 的那一段，
    派席表 .sih/seats.toml 只有 [seats] 一张角色→接入引用映射表。
    席位＝派席表里 chat-decomposer 角色所指的那条接入（chat 四席底座共用一个
    端点解析；旧 env 名 SIH_BASE_URL/SIH_MODEL/SIH_API_KEY 经接入段 legacy_env 继续认，
    行为等价）。SIH_EYE_OFFLINE=1＝隔离开关照旧：env 与接入件的端点/模型/钥匙两级一律空
    （离线＝整席拔线：端点也清，不拿真地址敲真端点；测试不烧钱）。
    解析序皆空＝("", "", "", "unconfigured")——propose 时按闭集理由缺席「端点未配置」；
    派席表不在场（克隆态零席位）或角色未派＝同样如实缺席（不瘫工具，剧本兜底）；
    source 经薄政策 [schema].legacy_sources 映射回老录音面词表（runtime-env/sih-file/
    unconfigured，录音兼容）。policy_llm 参数保留（预算/超时另读，端点不再读它）。
    """
    import seats
    try:
        doc = seats.load_registry()
        r = seats.resolve(seats.default_seat("chat-decomposer", doc=doc), doc=doc)
    except seats.SeatsError:
        # 克隆态零席位／角色未派席＝如实缺席（端点未配置），不瘫工具（提案席回退剧本演员）
        return "", "", "", "unconfigured"
    if not r.base_url:
        return "", "", "", "unconfigured"
    return r.base_url, r.model, r.api_key, seats.legacy_source(r.source, doc=doc)


# ─────────────────────────────────────────────────────────────────────────
# 传输层：curl 子进程（_c3pin 修法——urllib 客户端签名被 CF 封禁，同请求/同头/同超时）
# ─────────────────────────────────────────────────────────────────────────
def _curl_transport(url: str, headers: dict, payload: dict, timeout: int) -> dict:
    """curl 子进程 POST JSON：rc=22（--fail-with-body）＝端点报错；其余非零/起不来＝端点
    不可达；HTTP 200 但正文非 JSON＝响应不合形（调用方归档为缺席）。"""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    cmd = ["curl", "-sS", "--fail-with-body", "--max-time", str(int(timeout)),
           "-X", "POST", url, "--data-binary", "@-"]
    for k, v in headers.items():
        cmd += ["-H", f"{k}: {v}"]
    try:
        proc = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout + 10)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as e:
        raise ProposerAbsent("端点不可达") from e
    if proc.returncode == 22:
        raise ProposerAbsent("端点报错")
    if proc.returncode != 0:
        raise ProposerAbsent("端点不可达")
    try:
        return json.loads(proc.stdout.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ProposerAbsent("响应不合形") from e


# ─────────────────────────────────────────────────────────────────────────
# prompt 面：任务意图＋已否方案清单＋约束清单 → 只要候选列表 JSON
# ─────────────────────────────────────────────────────────────────────────
PROMPT_HEAD = (
    "你是提案员（不可信通道）：给定当前任务意图、已否方案清单（已被否决的提案，不得复述"
    "复用）、约束清单，产改动候选列表。每个候选＝一句话人话（改什么、为什么）＋落点（仓内"
    "文件路径）＋自报证据类型（proof/check/trace/stat 四选一）与一句话证据内容（你自报的"
    "证据只是草案，机器不认自报 check/proof 为硬证）。只回答 JSON，形如 "
    '{"candidates": [{"proposal": "一句话", "target": "落点路径", '
    '"evidence_kind": "trace", "evidence_note": "一句话"}]}；没有合适候选就 '
    '{"candidates": []}。'
)


def prompt_face(events: list[dict]) -> str:
    """prompt 面（机械拼装，零 LLM）：任务意图（最近 8 条）＋已否方案清单＋约束清单。

    已否方案＝verdict.decided(rejected) 卡的提案与退因；约束清单＝已收下卡（accepted）
    随行的契约条目——一切从会话账现算。
    """
    intents = [str(e["payload"].get("text", "")) for e in events
               if e["type"] == "intent.received" and e["payload"].get("text")]
    rejected, constraints = [], []
    by_card = {e["payload"]["card"]: e["payload"] for e in events
               if e["type"] == "candidate.received"}
    for e in events:
        if e["type"] != "verdict.decided":
            continue
        p = e["payload"]
        card = by_card.get(p.get("card"))
        if card is None:
            continue
        if p.get("verdict") == "rejected":
            rejected.append(f"·「{card.get('proposal', '')}」——退因：{p.get('reason', '')}")
        elif p.get("verdict") == "accepted":
            constraints.extend(f"· {c}" for c in card.get("contract", []))
    lines = ["任务意图："] + [f"· {t}" for t in intents[-8:]]
    lines.append("已否方案（不得复用）：")
    lines += rejected or ["· 无"]
    lines.append("约束清单（已收下卡的契约）：")
    lines += constraints or ["· 无"]
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────
# LlmProposer：一次会话一次取件，整批进队列逐卡派发
# ─────────────────────────────────────────────────────────────────────────
class LlmProposer:
    """LLM 提案员（不可信通道，ANC-10 出口形；RUL chat-entry-mvp1 换装点同接口）。

    取件纪律：首个 intent.received 入流前不发调用（prompt 面要任务意图，空意图的取件
    是白烧钱）；之后一次会话恰一次取件（预算自守），响应整批进队列逐卡派发；队列派完
    ＝done。缺席＝ProposerAbsent（闭集理由）——构造不抛，缺席发生在 propose 时，
    chat_entry 的提案席接住并回退剧本演员。
    """

    def __init__(self, events: list[dict], *, policy_llm: dict | None = None,
                 transport=None, recordings_dir: Path = RECORDINGS_DIR):
        """events＝会话事件活引用（propose 时现读意图/已否/约束面）；transport 可注入
        （剧本演员代跑通路，离线自测用——注入即 fixture 端点，录音标 fixture）。"""
        self._events = events
        self.transport = transport or _curl_transport
        if transport is not None:
            self.base, self.model = "fixture://scripted", "fixture-actor"
            self.api_key, self.source = "", "fixture"
        else:
            self.base, self.model, self.api_key, self.source = resolve_endpoint(policy_llm)
        pol = policy_llm if policy_llm is not None else _policy_llm()
        self.timeout = int(pol.get("timeout_seconds", 90))
        self.budget_calls = int(pol.get("budget_calls", 4))
        self.budget_tokens = int(pol.get("budget_tokens", 8000))
        self.calls = 0
        self.tokens = 0
        self.recordings_dir = Path(recordings_dir)
        self._queue: list[dict] = []
        self._served = 0
        self._fetched = False

    def _messages(self, face: str) -> list[dict]:
        return [{"role": "system", "content": PROMPT_HEAD},
                {"role": "user", "content": face}]

    def propose(self) -> dict | None:
        if self._fetched and not self._queue:
            return None                       # 取件已毕且队列派完＝done
        if self._queue:
            card = self._queue.pop(0)
            self._served += 1
            return card
        if not any(e["type"] == "intent.received" and e["payload"].get("text")
                   for e in self._events):
            return None                       # 首个意图入流前不取件
        self._fetch()                         # 缺席即抛 ProposerAbsent（闭集理由）
        if not self._queue:
            return None
        card = self._queue.pop(0)
        self._served += 1
        return card

    def done_note(self, decided_count: int) -> str | None:
        if not self._fetched:
            return None
        if decided_count >= self._served:
            return (f"提案员交卷（{self._served} 张候选，判 {decided_count}）——ANC-10 出口："
                    "候选对象＋证据草案；硬证 check 只能来自机械跑门/测试，采纳前须机械复算。")
        return None

    def _fetch(self) -> None:
        """一次取件：预算查→守卫出网闸→curl→解析→录音→整批入队。任何一步缺席即抛，不重试到好看。"""
        self._fetched = True
        if not self.base:
            raise ProposerAbsent("端点未配置")
        # **任一档 0＝该档不设**（2026-11-25 裁定：token 档缺省 0＝不限制）——
        # 写 0 的那一档不参与越线判定（不是「上限为零」）。
        if ((self.budget_calls and self.calls >= self.budget_calls)
                or (self.budget_tokens and self.tokens >= self.budget_tokens)):
            raise ProposerAbsent("预算上限")
        face = prompt_face(self._events)     # prompt 面（取件时点冻结，录音与请求同面）
        payload = self._guard_payload(
            {"model": self.model, "messages": self._messages(face), "temperature": 0})
        resp = self.transport(
            f"{self.base}/chat/completions",
            {"Content-Type": "application/json",
             "Authorization": f"Bearer {self.api_key}".rstrip(),
             "x-opencode-session": SESSION_HEADER},
            payload,
            self.timeout)
        try:
            raw = resp["choices"][0]["message"].get("content") or ""
            tokens = int(resp.get("usage", {}).get("total_tokens", 0))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise ProposerAbsent("响应不合形") from e
        self.calls += 1
        self.tokens += tokens
        # 原始响应入录音（照眼窝 anchored 先例）：全文＋哈希，可回放可审计
        qh = query_hash(face)
        rh = response_hash(qh, raw)
        write_recording({"proposer": SESSION_HEADER, "response_hash": rh, "query_hash": qh,
                         "endpoint": self.base, "model": self.model,
                         "endpoint_source": self.source, "raw": raw,
                         "usage_tokens": tokens,
                         "fixture": self.transport is not _curl_transport},
                        self.recordings_dir)
        self._queue = [self._card(c) for c in self._parse(raw)]

    def _guard_payload(self, payload: dict) -> dict:
        """出网内容闸（py 面同式守卫）：出站体里的秘密**就地改写**后再出网。

        改写语义与 runtime 网关同式（同一本词典、同一张锁表）；原件留本地，
        出网的只有占位符。守卫拒载（词典漂了）＝不出网（fail-closed）；缺席理由
        「守卫拒载」进闭集（真跑修复批三补），细节串在 cause 链上不进闭集。
        """
        import guard as guardmod
        try:
            g = guardmod.load(live_keys=guardmod.live_keys_from_seats())
        except guardmod.GuardError as exc:
            raise ProposerAbsent("守卫拒载") from exc
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        hits = g.scan("chat_proposer.payload", text)
        if not hits:
            return payload
        redacted = g.redact(text, hits)
        try:
            out = json.loads(redacted)
        except json.JSONDecodeError:
            return payload
        return out if isinstance(out, dict) else payload

    @staticmethod
    def _parse(raw: str) -> list[dict]:
        """从模型回复抠候选 JSON（容许前后杂文）；抠不出/越形＝该次缺席（不重试到好看）。

        越形口径：非 JSON／顶层无 candidates 列表／任一候选缺「一句话＋落点＋自报证据类型
        ＋证据内容」四必填或类型不在 ANC-08 四值闭集——整次响应作废（缺席），不降级收残。"""
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            raise ProposerAbsent("响应不合形")
        try:
            doc = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise ProposerAbsent("响应不合形") from e
        cands = doc.get("candidates") if isinstance(doc, dict) else None
        if not isinstance(cands, list):
            raise ProposerAbsent("响应不合形")
        out = []
        for c in cands:
            if not isinstance(c, dict):
                raise ProposerAbsent("响应不合形")
            proposal = str(c.get("proposal", "")).strip()
            target = str(c.get("target", "")).strip()
            kind = str(c.get("evidence_kind", "")).strip()
            note = str(c.get("evidence_note", "")).strip()
            if not proposal or not target or kind not in SELF_REPORT_KINDS or not note:
                raise ProposerAbsent("响应不合形")
            out.append({"proposal": proposal, "target": target,
                        "evidence_kind": kind, "evidence_note": note})
        return out

    @staticmethod
    def _card(c: dict) -> dict:
        """出口形（ANC-10）：候选对象（一句话＋落点）＋证据草案（自报类型与内容，标注
        草案＝软证）。自报 check/proof 不认——降档 trace 草案（硬证只能来自机械跑门/测试）。"""
        kind, note = c["evidence_kind"], c["evidence_note"]
        if kind in ("check", "proof"):
            evd = {"kind": "trace", "verdict": "unknown",
                   "note": f"草案（自报 {kind} 不认——硬证只能来自机械跑门/测试）：{note}"}
        else:
            evd = {"kind": kind, "verdict": "unknown", "note": f"草案：{note}"}
        return {"proposal": f"{c['proposal']}（落点：{c['target']}）",
                "contract": ["证据为草案（软证）——采纳前须机械复算挂 check 证"],
                "evidence": evd,
                "llm": True}
