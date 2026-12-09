"""眼睛插座（eyes）——probe 的可插拔感知面：定排者恰一只＋提名者 0..N（RUL eye-socket）。

统一接口：nominate(query, corpus) -> [{fid, score, why}]
  query  = {"expr": 表达式或 None, "text": label＋gloss＋claims 拼串, "label": 标签}
  corpus = [{"fid", "text", "vec"(可选：n-gram 计数向量)}]——probe 的面（face）现成给出
  返回    = [{"fid", "score": 0..1 浮点, "why": 一句话}]——插座只验形与在册，不判好坏

角色二分（判据住 core/law/eye-policy.toml，代码只求值）：
  定排者（ranker）恰一只在役——必须 deterministic（结果可逐字节重算），
    非确定设备注册为定排者＝加载即拒（EyeError）；
  提名者（nominator）0..N 只——允许 anchored（锚定非确定：录音可回放即可），
    端点不可达／预算越限＝自动缺席并如实报「缺席」，probe 永不因借眼而瘫。

每只眼一张铭牌（core/law/device-plates.toml，spec 里写明 role／determinism／cost／落点）；
无铭牌的眼不得在役（加载即拒）。缺席理由闭集：端点不可达／端点报错／预算上限；
拒用理由闭集：响应不合形／提名越册——提名指向不在册 fid 即该眼全数弃用（拒），其余眼照跑。

政策件 core/law/eye-policy.toml（承重配方，修订链同 signoff-policy：指纹＝全文哈希，
改默认＝修订必须再走裁定）：默认 ranker、默认 nominators 名单、热集 k、地板线、
LLM 端点与预算上限、冻结考题组路径全住政策件。热集＝定排者前 k 名（首名须过地板线，
否则空）∪ 各提名者的追加提名（去重）——与 signoff-policy [neighbors].hot_topk/floor_sim
同数双对表（两本账不许各说各话，对不上即拒载）。
"""
from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from pathlib import Path

# 引导（登记形·R129.1 第二步）：本包的家（设备面）进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
LAW = ROOT / "core" / "law"
POLICY_PATH = LAW / "eye-policy.toml"
PLATES_PATH = LAW / "device-plates.toml"
SIGNOFF_POLICY_PATH = LAW / "signoff-policy.toml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
RECORDINGS_DIR = ROOT / "generated" / "model" / "eye-recordings"

ROLES = ("ranker", "nominator")
DETERMINISMS = ("deterministic", "anchored")
COSTS = ("free", "cheap", "premium")
ABSENT_REASONS = ("端点不可达", "端点报错", "预算上限", "端点未配置")
REJECTED_REASONS = ("响应不合形",)          # 提名越册理由动态点名 fid，前缀固定

EYE_KEYS = ("id", "role", "determinism", "cost")


def sha16(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


class EyeError(Exception):
    """插座不合立制口径（政策坏／眼没铭牌／非确定者当定排者／选眼不成军）——加载即拒。"""


class EyeAbsent(Exception):
    """眼缺席（闭集理由：端点不可达／端点报错／预算上限）——如实记，probe 不瘫。"""

    def __init__(self, reason: str):
        if reason not in ABSENT_REASONS:
            raise EyeError(f"缺席理由越闭集：{reason!r}（{list(ABSENT_REASONS)}）")
        self.reason = reason
        super().__init__(reason)


class EyeRejected(Exception):
    """眼拒用（看了但产出不可用：响应不合形）——全数弃用该眼提名，其余眼照跑。"""

    def __init__(self, reason: str):
        if not any(reason.startswith(p) for p in REJECTED_REASONS):
            raise EyeError(f"拒用理由越闭集：{reason!r}（前缀 {list(REJECTED_REASONS)}）")
        self.reason = reason
        super().__init__(reason)


# ==========================================================================
# 一、眼基类与在册三眼（代码内宣 role/determinism/cost，与铭牌 spec 对表）
# ==========================================================================
class Eye:
    """眼基类：子类宣 id／role／determinism／cost／spec（算法规格串），实现 nominate。"""

    id = "?"
    role = "?"
    determinism = "?"
    cost = "?"
    spec = "?"

    def nominate(self, query: dict, corpus: list[dict]) -> list[dict]:
        raise NotImplementedError


# （三眼子类与注册表在本件末尾装载——录音面等辅助函数先定义，防环。）


# ==========================================================================
# 二、政策件：读入、验证（含与 signoff-policy 同数双对表）、指纹派生
# ==========================================================================
def policy_version(text: str) -> str:
    """眼政策指纹＝全文哈希（机器派生；政策件不写字面量 version，照公理册规矩）。"""
    return "ep:" + sha16(text)


def _no_literal_version(obj, where: str = "policy") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "version":
                raise EyeError(f"{where} 写了字面量 version（政策版本＝全文哈希，机器派生）")
            _no_literal_version(v, f"{where}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _no_literal_version(v, f"{where}[{i}]")


def validate_policy(doc: dict, path: Path = POLICY_PATH) -> None:
    _no_literal_version(doc)
    head = doc.get("policy")
    if not isinstance(head, dict):
        raise EyeError("缺 [policy] 头（id／ruling／ranker／nominators／hot_k／floor_sim／frozen_set）")
    for f in ("id", "ruling", "ranker", "nominators", "hot_k", "floor_sim", "frozen_set"):
        if f not in head:
            raise EyeError(f"[policy] 缺 {f}")
    ranker_id = head["ranker"]
    if ranker_id not in REGISTRY:
        raise EyeError(f"默认定排者 {ranker_id!r} 不在插座在册眼清单 {sorted(REGISTRY)}")
    if REGISTRY[ranker_id].role != "ranker":
        raise EyeError(f"默认定排者 {ranker_id!r} 的 role 是 "
                       f"{REGISTRY[ranker_id].role!r}（定排者必须 role=ranker）")
    if REGISTRY[ranker_id].determinism != "deterministic":
        raise EyeError(f"非确定设备不得注册为定排者：{ranker_id}"
                       f"（determinism={REGISTRY[ranker_id].determinism}——加载即拒）")
    noms = head["nominators"]
    if not (isinstance(noms, list) and all(isinstance(x, str) for x in noms)):
        raise EyeError("[policy] nominators 须为字符串表（0..N 只）")
    if len(set(noms)) != len(noms):
        raise EyeError(f"[policy] nominators 有重复：{noms}")
    for nid in noms:
        if nid not in REGISTRY:
            raise EyeError(f"提名者 {nid!r} 不在插座在册眼清单 {sorted(REGISTRY)}")
        if REGISTRY[nid].role != "nominator":
            raise EyeError(f"提名者 {nid!r} 的 role 是 {REGISTRY[nid].role!r}"
                           f"（定排者恰一只＝政策 ranker，不得入 nominators 名单）")
    k = head["hot_k"]
    if not (isinstance(k, int) and not isinstance(k, bool) and k >= 1):
        raise EyeError(f"[policy] hot_k 须 ≥1 整数，收到 {k!r}")
    floor = head["floor_sim"]
    if not (isinstance(floor, (int, float)) and not isinstance(floor, bool)
            and 0.0 <= float(floor) < 1.0):
        raise EyeError(f"[policy] floor_sim 须 [0,1) 内数，收到 {floor!r}")
    fs = head["frozen_set"]
    if not (isinstance(fs, str) and fs and not fs.startswith("/") and ".." not in fs):
        raise EyeError(f"[policy] frozen_set 须仓内相对路径，收到 {fs!r}")
    if not (ROOT / fs).is_file():
        raise EyeError(f"冻结考题组不在场：{fs}（fail-closed，不跳过）")

    llm = doc.get("llm")
    if not isinstance(llm, dict):
        raise EyeError("缺 [llm] 段（端点与预算上限，eye-llm-judge 的承重配方）")
    for f in ("endpoint", "model", "timeout_seconds", "budget_calls", "budget_tokens"):
        if f not in llm:
            raise EyeError(f"[llm] 缺 {f}")
    ep = str(llm["endpoint"]).strip()
    if ep and not (ep.startswith("http://") or ep.startswith("https://")):
        raise EyeError(f"[llm] endpoint 非空时须 http(s) 端点，收到 {llm['endpoint']!r}")
    if bool(ep) != bool(str(llm["model"]).strip()):
        raise EyeError("[llm] endpoint 与 model 须同空同填（默认双空＝无兜底端点）")
    for f in ("timeout_seconds", "budget_calls"):
        v = llm[f]
        if not (isinstance(v, int) and not isinstance(v, bool) and v >= 1):
            raise EyeError(f"[llm] {f} 须 ≥1 整数，收到 {v!r}")
    # token 档（budget_tokens）：**0＝该档不设**（2026-11-25 用户裁定「必须是默认是 0，
    # 就是不限制」；与 core/law/budget-policy.toml「0＝该档不设」同义）——形状闸只管形状，
    # 不管钱口径；缺省 0 即不限制，不代用户定钱数。负数／非整数／布尔照旧拒载。
    # 同段另两档（timeout_seconds 秒数／budget_calls 次数）仍须 ≥1，0 无工程义。
    v = llm["budget_tokens"]
    if not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
        raise EyeError(f"[llm] budget_tokens 须 ≥0 整数（0＝该档不设），收到 {v!r}")

    for i, s in enumerate(doc.get("superseded", []), start=1):
        fp = s.get("fingerprint")
        if not (isinstance(fp, str) and fp.startswith("ep:") and len(fp) == 19):
            raise EyeError(f"[[superseded]] 第 {i} 条 fingerprint 须形如 ep:<16hex>，收到 {fp!r}")

    # 同数双对表：热集 k 与地板线必须与 signoff-policy [neighbors] 同数——两本账各说各话即拒载
    if SIGNOFF_POLICY_PATH.is_file():
        so = tomllib.loads(SIGNOFF_POLICY_PATH.read_text(encoding="utf-8"))
        nb = so.get("neighbors", {})
        if "hot_topk" in nb and int(nb["hot_topk"]) != int(k):
            raise EyeError(f"热集 k 两本账不同数：eye-policy hot_k={k}，"
                           f"signoff-policy [neighbors].hot_topk={nb['hot_topk']}")
        if "floor_sim" in nb and float(nb["floor_sim"]) != float(floor):
            raise EyeError(f"地板线两本账不同数：eye-policy floor_sim={floor}，"
                           f"signoff-policy [neighbors].floor_sim={nb['floor_sim']}")


def load_policy(path: Path = POLICY_PATH) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise EyeError(f"眼睛政策件不在场：{path}") from e
    doc = tomllib.loads(text)
    validate_policy(doc, path)
    doc["_version"] = policy_version(text)
    doc["_path"] = path
    return doc


# ==========================================================================
# 三、铭牌对表：每只在役眼必须有铭牌；铭牌哈希入眼睛清单
# ==========================================================================
def load_plates() -> dict[str, dict]:
    if not PLATES_PATH.is_file():
        raise EyeError(f"铭牌册不在场：{PLATES_PATH}")
    doc = tomllib.loads(PLATES_PATH.read_text(encoding="utf-8"))
    return {str(p.get("id")): p for p in doc.get("plate", [])}


def plate_hash(plate: dict) -> str:
    """单眼铭牌哈希（np:＋sha16）——改该眼铭牌任一格即换哈希，眼睛清单自动对表。"""
    return "np:" + sha16(canon(plate))


# ==========================================================================
# 四、会话：一场看视（rank ／ nominate ／ hot ／ report）
# ==========================================================================
def vet_nominations(out: list[dict], known: set[str]) -> tuple[list[dict], list[str]]:
    """提名越册检查：返回（在册提名, 越册 fid 列表）——越册即该眼提名全数弃用（拒）。"""
    bad = sorted({n.get("fid") for n in out if n.get("fid") not in known})
    return ([n for n in out if n.get("fid") in known], bad)


class EyesSession:
    """一场眼睛会话：按政策（或 --eye 临时换眼选单）组军，逐查询看视，状态如实记。

    状态闭集：present（在场看了）／absent（缺席：端点不可达／端点报错／预算上限）
    ／rejected（拒用：响应不合形／提名越册——提名全数弃用，其余眼照跑）。
    """

    def __init__(self, policy: dict, roster_ids: list[str], recordings_dir: Path = RECORDINGS_DIR):
        self.policy = policy
        self.hot_k = int(policy["policy"]["hot_k"])
        self.floor_sim = float(policy["policy"]["floor_sim"])
        plates = load_plates()
        self.ranker: Eye | None = None
        self.nominators: list[Eye] = []
        self.state: dict[str, dict] = {}
        for eid in roster_ids:
            if eid not in REGISTRY:
                raise EyeError(f"选眼 {eid!r} 不在插座在册眼清单 {sorted(REGISTRY)}")
            if eid not in plates:
                raise EyeError(f"眼 {eid} 没有铭牌（device-plates.toml）——无铭牌的眼不得在役")
            eye = (REGISTRY[eid](policy) if eid == LlmJudge.id else REGISTRY[eid]())
            if REGISTRY[eid].role == "ranker":
                if self.ranker is not None:
                    raise EyeError(f"定排者恰一只在役，收到第二只：{self.ranker.id} 与 {eid}")
                if REGISTRY[eid].determinism != "deterministic":
                    raise EyeError(f"非确定设备不得注册为定排者：{eid}（加载即拒）")
                self.ranker = eye
            else:
                self.nominators.append(eye)
            self.state[eid] = {"status": "present", "reason": "",
                               "role": eye.role, "determinism": eye.determinism,
                               "cost": eye.cost, "plate": plate_hash(plates[eid])}
        if self.ranker is None:
            raise EyeError("选眼里没有定排者（恰一只 ranker 必须在军）")
        self.recordings_dir = recordings_dir

    @property
    def version(self) -> str:
        return self.policy["_version"]

    def _corpus(self, face: dict) -> list[dict]:
        by_fid = face["by_fid"]
        return [{"fid": fid, "text": by_fid[fid]["corpus"], "vec": by_fid[fid]["vec"]}
                for fid in sorted(by_fid)]

    def rank(self, expr: str | None, text: str, face: dict,
             parts: dict | None = None) -> list[tuple[str, float]]:
        """定排者全册排序（deterministic，可逐字节重算）。parts＝label/gloss/claim 分件。"""
        query = {"expr": expr, "text": text, **(parts or {})}
        return [(n["fid"], float(n["score"])) for n in
                self.ranker.nominate(query, self._corpus(face))]

    def _look_nominator(self, eye: Eye, expr, text, face, parts) -> list[dict]:
        st = self.state[eye.id]
        try:
            query = {"expr": expr, "text": text, **(parts or {})}
            if eye.id == LlmJudge.id:
                query["recordings_dir"] = self.recordings_dir
            out = eye.nominate(query, self._corpus(face))
        except EyeAbsent as e:
            if st["status"] == "present":          # 首败定档（缺席粘滞，本会话不再试）
                st.update(status="absent", reason=e.reason)
            return []
        except EyeRejected as e:
            if st["status"] == "present":
                st.update(status="rejected", reason=e.reason)
            return []
        known = {c["fid"] for c in self._corpus(face)}
        clean, bad = vet_nominations(out, known)
        if bad:
            st.update(status="rejected", reason=f"提名越册：{'、'.join(bad)}"
                       f"（提名只许指向在册 fid——该眼提名全数弃用）")
            return []
        return [{"fid": n["fid"], "by": eye.id, "why": str(n.get("why", "")),
                 **({"response_hash": n["response_hash"]} if n.get("response_hash") else {})}
                for n in clean]

    def nominate(self, expr: str | None, text: str, face: dict,
                 parts: dict | None = None) -> list[dict]:
        """各提名者追加提名（眼序、提名序稳定）；缺席／拒用如实记、全数弃用该眼。"""
        out: list[dict] = []
        for eye in self.nominators:
            out.extend(self._look_nominator(eye, expr, text, face, parts))
        return out

    def hot(self, ranking: list[tuple[str, float]],
            nominations: list[dict]) -> list[dict]:
        """热集＝定排者前 hot_k 名（首名须过地板线，否则定排者面空）∪ 追加提名（去重）。"""
        top = ranking[:self.hot_k]
        scores = dict(ranking)
        out: list[dict] = []
        if top and float(top[0][1]) >= self.floor_sim:
            for fid, s in top:
                out.append({"fid": fid, "sim": float(s), "via": [self.ranker.id]})
        seen = {e["fid"] for e in out}
        for n in nominations:
            if n["fid"] in seen:
                e = next(x for x in out if x["fid"] == n["fid"])
                if n["by"] not in e["via"]:
                    e["via"].append(n["by"])
                continue
            out.append({"fid": n["fid"], "sim": float(scores.get(n["fid"], 0.0)),
                        "via": [n["by"]], "why": n.get("why", "")})
            seen.add(n["fid"])
        return out

    def report(self) -> list[dict]:
        """眼睛清单（eye id＋铭牌哈希＋缺席如实记）——probe 输出与签核包近邻节都记这份。"""
        rows = []
        for eid in [self.ranker.id] + [e.id for e in self.nominators]:
            st = self.state[eid]
            row = {"id": eid, "role": st["role"], "determinism": st["determinism"],
                   "cost": st["cost"], "plate": st["plate"], "status": st["status"]}
            if st["reason"]:
                row["reason"] = st["reason"]
            rows.append(row)
        return rows


def open_eyes(select: list[str] | None = None,
              policy_path: Path = POLICY_PATH,
              recordings_dir: Path = RECORDINGS_DIR) -> EyesSession:
    """按政策开一场眼睛会话；select 非空＝--eye 临时换眼（只许选在册眼，须含恰一只定排者）。"""
    pol = load_policy(policy_path)
    if select:
        ids = list(select)
        if not ids:
            raise EyeError("--eye 选单为空")
        for eid in ids:
            if eid not in REGISTRY:
                raise EyeError(f"换眼只许选在册眼睛 {sorted(REGISTRY)}，收到 {eid!r}")
        n_rankers = sum(1 for eid in ids if REGISTRY[eid].role == "ranker")
        if n_rankers != 1:
            raise EyeError(f"--eye 选眼须含恰一只定排者（role=ranker），收到 {n_rankers} 只")
    else:
        ids = [pol["policy"]["ranker"]] + list(pol["policy"]["nominators"])
    return EyesSession(pol, ids, recordings_dir=recordings_dir)


# ==========================================================================
# 五、录音面：anchored 眼的原始响应留档（哈希可回放）与审计对表
# ==========================================================================
def response_hash(query_hash: str, raw: str) -> str:
    """录音指纹＝（查询哈希＋原始响应）双料哈希——同响应异查询不撞档、同查询异响应必分档。"""
    return "rh:" + sha16(canon({"query_hash": query_hash, "raw": raw}))


def query_hash(query: dict) -> str:
    """查询指纹：吃查询本身（label＋gloss＋claim＋expr；分件缺省时退整段 text），不吃语料
    （语料增长不换档——同查询的录音可跨批对表）。"""
    key = {"expr": query.get("expr"), "label": query.get("label", ""),
           "gloss": query.get("gloss", ""), "claim": query.get("claim", "")}
    if not any(key[k] for k in ("label", "gloss", "claim")):
        key["text"] = query.get("text", "")
    return "qh:" + sha16(canon(key))


def write_recording(rec: dict, recordings_dir: Path = RECORDINGS_DIR) -> Path:
    """录音落档（文件名＝响应哈希；内容确定，同哈希重写逐字节同——git 面稳定）。"""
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
    """审计对表一道：录音在场＋指纹自洽（哈希重算）＋提名可从录音回放。返回红单（空＝过）。"""
    problems: list[str] = []
    rec = read_recording(rh, recordings_dir)
    if rec is None:
        return [f"anchored 眼录音不在场：{rh}（响应哈希入了包，录音却找不到——审计无从回放）"]
    if response_hash(rec.get("query_hash", ""), rec.get("raw", "")) != rh:
        problems.append(f"录音 {rh} 指纹不自洽（query_hash＋raw 重算≠文件名哈希——录音被改或伪造）")
    return problems


# ==========================================================================
# 六、冻结考题组：固定输入 → 各眼必须给的期望提名（每批全跑，RUL eye-socket）
# ==========================================================================
_RANKER_KEYS = ("ranker_top1", "ranker_top3", "ranker_hot_excludes", "ranker_hot_empty")


def _scripted_transport(url: str, headers: dict, payload: dict, timeout: int) -> dict:
    """剧本演员 transport（代跑通路）：照考题草稿行拼模型 JSON 回复——证「解析→提名→录音」
    整条通路，不装聪明（端点不可达时的夹具证，fixture=true 录音）。只看草稿行，不看在册清单。"""
    draft_line = payload["messages"][-1]["content"].split("\n")[0]
    if "只记引用" in draft_line:
        raw = ('{"nominations": [{"fid": "EVI-03", '
               '"why": "同构跨域：上下文只记引用与状态只存引用同构（引用换域不换构）"}]}')
    elif "复算" in draft_line:
        raw = ('{"nominations": [{"fid": "CTX-10", '
               '"why": "同构跨域：代理花费按上下文复算与 CTX-10 花费可复算同构"}]}')
    else:
        raw = '{"nominations": []}'
    return {"choices": [{"message": {"content": raw}}],
            "usage": {"total_tokens": 96}}


def _corpus_items(face: dict) -> list[dict]:
    by_fid = face["by_fid"]
    return [{"fid": f, "text": by_fid[f]["corpus"]} for f in sorted(by_fid)]


def _find_recording(qh: str, eye_id: str, fixture: bool | None,
                    recordings_dir: Path) -> dict | None:
    """按查询哈希找录音（fixture=None＝不限真伪）。"""
    for r in _iter_recordings(recordings_dir):
        if r.get("query_hash") == qh and r.get("eye") == eye_id:
            if fixture is None or r.get("fixture") is fixture:
                return r
    return None


def run_frozen_set(face: dict | None = None,
                   recordings_dir: Path = RECORDINGS_DIR) -> list[tuple[str, bool, str]]:
    """跑冻结考题组（数据件住 eye-policy frozen_set 指针）。返回 [(case_id, ok, detail)]。

    定排者：每题双跑 diff 零（确定性）＋期望榜对表（ranker_top1／热集排他／热集空）。
    确定提名者：期望提名恰等对表。
    anchored 眼：端点可达＝真跑，现响应与既有 live 录音（fixture=false）diff——漂移即红；
      端点不可达＝缺席如实记，读夹具证（fixture=true 录音；不在则剧本演员代跑生成一份）
      对表期望——通路有证，考卷不空转。
    """
    import probe  # 延迟导入防环（probe 本件顶部 import eyes）

    pol = load_policy()
    cases = tomllib.loads((ROOT / pol["policy"]["frozen_set"]).read_text(encoding="utf-8")
                          ).get("case", [])
    if face is None:
        face = probe.build_face()
    out: list[tuple[str, bool, str]] = []

    def rec(case_id: str, ok, detail: str = "") -> None:
        out.append((case_id, bool(ok), str(detail)))

    if not cases:
        rec("frozen-set", False, "冻结考题组零题（fail-closed）")
        return out

    llm_status = "unreported"
    for case in cases:
        cid = case.get("id", "?")
        inp = case.get("input", {})
        expect = case.get("expect", {})
        parts = {"label": inp.get("semantic_label", ""), "gloss": inp.get("gloss", ""),
                 "claim": inp.get("claim", "")}
        text = probe.corpus_text(parts["label"], parts["gloss"],
                                 [parts["claim"]] if parts["claim"] else [])
        qh = query_hash({"expr": inp.get("expression"), **parts})
        prior_live = _find_recording(qh, LlmJudge.id, False, recordings_dir)
        sess = open_eyes(recordings_dir=recordings_dir)
        problems: list[str] = []
        notes: list[str] = []
        # —— 定排者：双跑 diff 零 ＋ 期望榜 ——
        r1 = sess.rank(inp.get("expression"), text, face, parts)
        r2 = sess.rank(inp.get("expression"), text, face, parts)
        if [[f, round(s, 12)] for f, s in r1] != [[f, round(s, 12)] for f, s in r2]:
            problems.append("定排者双跑 diff 非零（非确定——加载即拒的底线被破）")
        if "ranker_top1" in expect and (not r1 or r1[0][0] != expect["ranker_top1"]):
            problems.append(f"定排者榜首 {r1[0][0] if r1 else '∅'} ≠ 期望 {expect['ranker_top1']}")
        # —— 提名者：确定眼恰等对表；anchored 眼按录音 ——
        noms = sess.nominate(inp.get("expression"), text, face, parts)
        by_eye: dict[str, list[str]] = {}
        for n in noms:
            by_eye.setdefault(n["by"], []).append(n["fid"])
        ranker_hot = sess.hot(r1, [])          # 定排者独奏面（排他／空集考题看这里）
        if expect.get("ranker_hot_empty") and ranker_hot:
            problems.append(f"纯负例定排者热集非空：{[h['fid'] for h in ranker_hot][:4]}"
                            f"（首名须不过地板线）")
        for fid in expect.get("ranker_hot_excludes", []):
            if any(h["fid"] == fid for h in ranker_hot):
                problems.append(f"定排者热集含排他条目 {fid}（追加提名承重被拆——考题过期须重冻）")
        for eye_id, want in expect.items():
            if eye_id in _RANKER_KEYS:
                continue
            if eye_id == LlmJudge.id:
                llm_status = sess.state[eye_id]["status"]
                got = by_eye.get(eye_id, [])
                if sess.state[eye_id]["status"] == "present":
                    if sorted(got) != sorted(want):
                        problems.append(f"{eye_id} 真跑提名 {sorted(got)} ≠ 期望 {sorted(want)}")
                    rh = next((n["response_hash"] for n in noms if n["by"] == eye_id
                               and n.get("response_hash")), None)
                    if rh and prior_live is not None and prior_live.get("response_hash") != rh:
                        problems.append(f"{eye_id} 漂移：现响应 {rh[:11]}… ≠ 既有 live 录音 "
                                        f"{str(prior_live.get('response_hash'))[:11]}…"
                                        f"（anchored 眼按录音 diff——重录走裁定）")
                elif sess.state[eye_id]["status"] == "absent":
                    prior = _find_recording(qh, eye_id, True, recordings_dir)
                    if prior is None:
                        fx = LlmJudge(pol, transport=_scripted_transport)
                        fx.nominate({"expr": inp.get("expression"), **parts,
                                     "recordings_dir": recordings_dir},
                                    _corpus_items(face))
                        prior = _find_recording(qh, eye_id, True, recordings_dir)
                    if prior is None:
                        problems.append(f"{eye_id} 缺席且剧本代跑未落夹具证（通路断）")
                    else:
                        got_fx = [n["fid"] for n in LlmJudge._parse(prior.get("raw", ""))]
                        if sorted(got_fx) != sorted(want):
                            problems.append(f"{eye_id} 夹具证提名 {sorted(got_fx)} ≠ 期望 {sorted(want)}")
                else:
                    problems.append(f"{eye_id} 拒用：{sess.state[eye_id].get('reason', '')}")
                continue
            got = by_eye.get(eye_id)
            st = sess.state.get(eye_id, {}).get("status", "不在册")
            if st == "absent":
                # 提名者缺席＝一等状态（RUL eye-socket：缺席如实记、probe 不瘫）——
                # eye-c7tower 批起出现「有机型缺席」的确定性提名者（本机模型暗格），
                # 缺席机器只记注不对表、armed 机器照常逐题对表（期望值随政策修订链冻结）。
                notes.append(f"{eye_id} 缺席未对表（缺席如实记）")
            elif st != "present" and want:
                problems.append(f"{eye_id} 状态 {st}（期望提名 {sorted(want)}）")
            elif sorted(got or []) != sorted(want):
                problems.append(f"{eye_id} 提名 {sorted(got or [])} ≠ 期望 {sorted(want)}")
        rec(cid, not problems, "；".join(problems[:3] or notes[:2]))
    rec("frozen-llm-absent", llm_status in ("present", "absent", "rejected"),
        f"eye-llm-judge 状态={llm_status}（缺席／在场都如实报）")
    return out


def _iter_recordings(recordings_dir: Path):
    """扫录音面（yield 已读的录音 dict）；坏件跳过（哈希自洽另查）。"""
    if not recordings_dir.is_dir():
        return
    for path in sorted(recordings_dir.glob("*.json")):
        try:
            yield json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue


# ==========================================================================
# 七、注册表装载（件末防环）：三眼入册＋闭集校验（非确定者当定排者＝加载即拒）
# ==========================================================================
from .ngram import NgramEye          # noqa: E402  定排者（L5 v1 原班迁入，行为不变）
from .scripted import ScriptedJudge  # noqa: E402  提名者·剧本演员（规则住数据件 fixtures）
from .llm import LlmJudge            # noqa: E402  提名者·锚定（openai-compatible 端点，录音入账）
from .c7tower import C7TowerEye      # noqa: E402  提名者·判同塔（本地 ONNX，有机型缺席——裁定 intent-dock-1 乙项）

REGISTRY: dict[str, type[Eye]] = {
    NgramEye.id: NgramEye,
    ScriptedJudge.id: ScriptedJudge,
    LlmJudge.id: LlmJudge,
    C7TowerEye.id: C7TowerEye,
}


def _validate_registry() -> None:
    for eid, cls in REGISTRY.items():
        if (cls.role, cls.determinism, cls.cost) not in [
            (r, d, c) for r in ROLES for d in DETERMINISMS for c in COSTS]:
            raise EyeError(f"眼 {eid} 的 role/determinism/cost 越闭集："
                           f"{cls.role}/{cls.determinism}/{cls.cost}")
        if cls.role == "ranker" and cls.determinism != "deterministic":
            raise EyeError(f"非确定设备不得注册为定排者：{eid}（determinism="
                           f"{cls.determinism}——加载即拒，RUL eye-socket）")


_validate_registry()
