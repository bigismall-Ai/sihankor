"""跑批器（runner）——题库的执行面：备靶场、金标自验、语义闸前置、跑批（干跑档／真模型档）、成绩账。

子命令面（`sih bench …`）：list／prepare／selfcheck／gate／run／scorecard。

**金标隔离（铁律：跑批器绝不把金标喂给引擎）**：本件里凡是喂给引擎的材料，
只从题目的**题面**与**判据参数**编译（`engine_material`），金标补丁与金标实现
一律不进入该材料；金标只在判卷面与金标自验面可见（`judge`／`selfcheck`）。
runtime/tests/test_bench_bank.py 的「金标隔离」组逐题 grep 这条纪律。

**两档跑批（同一张 CLI 面，行为分得清）**：
  * **干跑档**（`run` 不给 `--provider`）：零模型调用，验管线接到「模型缺席如实
    回退」即算通。本档的输出**逐字节不变**（runtime/tests/test_bench_real.py 的
    「干跑档逐字节不变」组拿现行输出当基线钉着）。
  * **真模型档**（`run --provider X`）：真跑——推进到底、会话持久、独立判卷、
    成绩落账。四件各自的责任：
      ① 推进到底：create 后循环 advance 到终态，复用引擎既有的两种停法（等审批／
         等回话——会话自己会停在「提交须人签」上；终态名现读册子 [terminals]，
         码里零终态字面量）；
         硬护栏（册子 [run].max_rounds／max_tokens）越线即中止，并如实落行
         `verdict=aborted`——不假装跑完了。
      ② 会话持久化：会话目录落 SIH_BENCH_ROOT（缺省 generated/bench/sessions/），
         **绝不 tempfile 销毁**——账本留着可回放。
      ③ 独立判卷：终态后从会话工作区抽补丁（git diff）存
         generated/bench/patches/<id>.diff，再在**靶场的干净副本**上贴补丁跑
         fail_to_pass 节点——判卷独立，不信会话内部 verify。
      ④ 成绩落账：append_score 接进 run（id／verdict／轮数／token 输入输出分列／
         墙钟／session_id／diff 指针），scorecard 重放同分。
      ⑤ 会话工作区接线（批⑩）：remote-docker 形**从镜像抽工作区**（抽 /testbed
         ＋补 git 基线，幂等）——「工人在哪干活、diff 从哪抽」两头都接上；
         判卷侧照批⑨（diff 进容器）。

**零闭集字面量**：类别→任务类别的映射、环境形参数、判据名与参数闭集、真模型档的
硬护栏（册子 [run]）、成绩账字段闭集一律现读册子（`runtime/bench/bank.toml`），
改判据走数据件不走改码。
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
RUNTIME = _PATHS.get("engine_runtime")
REPO = boot.repo_root(Path(__file__))
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from sihruntime import liveness                        # noqa: E402
from sihruntime import providers                       # noqa: E402
from sihruntime import workorder as womod          # noqa: E402
from sihruntime.ledger import Ledger                   # noqa: E402
from sihruntime.budget_policy import (BudgetPolicyError,  # noqa: E402
                                      resolve_budget_pointer)
from sihruntime.engine import Engine, fold         # noqa: E402
from sihruntime.engine import NONCONV_RULE         # noqa: E402
from sihruntime.engine import ENGINE_FAILURE_CODE  # noqa: E402  bench 引擎修复批 P0.3
from sihruntime import convergence as convmod      # noqa: E402  批61 件4/件5
from sihruntime.convergence import CONV_RULE       # noqa: E402  批61 件4：会话收敛闸
from sihruntime.providers import ProviderError      # noqa: E402

from . import bank as bankmod                        # noqa: E402
from . import judge as judgemod                     # noqa: E402
# 判卷供应链身份（P0-6）：bank 哈希／gold_e2e 读数／重放面身份读数的执法件
# （判据住 core/law/judge-supply-chain.toml，本件只求值）。
from . import supplychain as supplychainmod          # noqa: E402
# 容器网络政策（用户裁定 2026-12-04：判卷/会话容器走现有代理通道＋国内 pypi
# 镜像；判据住 bench/judge-network.toml）——会话容器创建点经它注入 env。
from . import netpolicy as netpolicy                 # noqa: E402
# 意图循环（exp-intent-loop）语义门＋入口形——**模块级导入**：函数内局部 import 会让
# 考题替身缝失效（替身从 runnermod.recheck_step 缝入，缝的是模块面）。适配层零 LLM 依赖
# （机械回退面纯本地），导入本件不引入模型调用面。
from .intent_seat import (IntentSeatError,           # noqa: E402
                          decompose_entry,           # 入口形：考卷（人话）→意图叶组
                          make_builtin_seat,         # 内置适配器工厂（席名→席）
                          recheck_step)              # 再过形：语义门改动卡

#: 生成物根（下载缓存与靶场都落这儿；不入 git）。
ROOT_ENV = "SIH_BENCH_ROOT"
#: 题库册所在目录（bank.toml 旁边就是题目册与金标面）。
BENCH_DIR = RUNTIME / "bench"


def bench_root() -> Path:
    """生成物根：下载缓存 ＋ 靶场 ＋ 成绩账（默认 generated/bench/，不入 git）。"""
    return Path(os.environ.get(ROOT_ENV) or _PATHS.get("bench_generated_compat"))


def sessions_root() -> Path:
    """会话根（真模型档）：落 SIH_BENCH_ROOT（缺省 generated/bench/sessions/）。

    真模型档的会话**绝不 tempfile 销毁**——账本留着可回放；干跑档仍走临时目录
    （它不调模型，没有可回放的东西）。
    """
    return bench_root() / "sessions"


def patches_root() -> Path:
    """补丁面（真模型档）：模型交出来的补丁落这儿（generated/bench/patches/）。"""
    return bench_root() / "patches"


def ranges_dir() -> Path:
    return bench_root() / "ranges"


def cache_dir() -> Path:
    return bench_root() / "cache"


def slug(qid: str) -> str:
    """题号 → 目录名（仓内唯一、可当路径）。"""
    return str(qid).replace("/", "__").replace(" ", "_")


def range_dir(qid: str) -> Path:
    return ranges_dir() / slug(qid)


def scorecard_path(root: Path | None = None) -> Path:
    return (Path(root) if root is not None else bench_root()) / "scorecard.ndjson"


#: 覆盖账文件名（只追加；与成绩账同根）——批㉞。
COVERAGE_LEDGER_FILE = "judge-coverage.ndjson"


def coverage_ledger_path(root: Path | None = None) -> Path:
    """覆盖账路径（只追加；与成绩账同根）。"""
    return (Path(root) if root is not None else bench_root()) / COVERAGE_LEDGER_FILE


# ══════════════════════════════════════════════════════════════════════
# 批㉞：判卷覆盖率闸（覆盖账 → 覆盖率 → 达标才出分）
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-12-01 首考 0/131）：126 份判卷环境起不来、测试一条没跑，却被当
# 模型失败记进分母——分数里没有一道是「模型没做对」的读数。**那批分数作废**。
#
# 治法＝**如实记账 ＋ 失败关闭**：
#   * 每次写成绩行**同时**写一条覆盖行（judge-coverage.ndjson，只追加），
#     带**结构化**覆盖类别（coverage_class）——执法点现写，不靠 reason 文本猜；
#   * score_ref＝**成绩行的内容寻址**（sha256）——配对不靠秒级时间戳；
#   * 重放时按 score_ref 对表：覆盖账缺失／坏 JSON／重复 score_ref 冲突／
#     越闭集 ⇒ 覆盖率无效；覆盖率不达阈值 ⇒ **score=null**（不出有效分数），
#     保留 total/passed/failed 供诊断。
#
# 判据（阈值、覆盖类别闭集、映射表）**现读失败分类册 [coverage] 节**——
# 代码零字面量（改判据＝改数据件，不走改码）。

def coverage_spec() -> dict:
    """覆盖率判据（现读失败分类册 [coverage] 节）——**失败关闭**。

    册子不在场／读不出来／坏件／**缺 [coverage] 段** ⇒ 抛（JudgeError／
    BankError）——**不许静默关闸**：静默返回空表＝闸被悄悄关掉（旧口径回
    来了：那批 0/131 的假分数又出来了）。本仓册子已带 [coverage] 段，缺段
    ＝册子坏了，不是「旧册」。
    """
    try:
        spec = judgemod.load_failure_class_spec()
    except Exception as exc:                           # noqa: BLE001——转成 BankError
        raise bankmod.BankError(
            f"失败分类册读不出来（覆盖率闸无法判读——失败关闭）：{exc}") from exc
    cov = dict(spec.get("coverage") or {})
    if not cov:
        raise bankmod.BankError(
            "失败分类册缺 [coverage] 段（覆盖率判据缺位——失败关闭，不许静默关闸）")
    return cov


def _coverage_failure_numerator(cov: dict) -> dict:
    """失败分类判定出的覆盖类别的**分子资格表**（2026-12 裁定批；现读册子）。

    政策件 `[coverage].failure_counts_as_judged`：键＝失败分类名，值＝算不算
    分子。现行口径（住册子）：`patch_error`（工人补丁弄崩测试收集＝模型的问题）
    ＝true——ratio 分子＝`judged` ＋ 这批；结构化 patch_error（覆盖行不带
    failure_class）不在表内 → 照旧不算。册子没带这一节＝空表（既有口径照旧）。
    """
    return {str(k): bool(v)
            for k, v in (cov.get("failure_counts_as_judged") or {}).items()}


def _coverage_class(structural_key: str, cov: dict) -> str:
    """结构化前置事实 → 覆盖类别（现读映射表；读不出＝缺省类别）。"""
    table = dict(cov.get("structural") or {})
    name = str(table.get(structural_key) or cov.get("default_class") or "")
    return name


def _coverage_class_from_failure(failure_class: str, cov: dict) -> str:
    """判卷失败分类 → 覆盖类别（现读映射表；越集＝缺省类别，不猜）。"""
    table = dict(cov.get("from_failure_class") or {})
    return str(table.get(str(failure_class or "")) or cov.get("default_class") or "")


def _judge_evidence(out: dict) -> bool:
    """判卷结果里**有节点/命令真的执行过**的证据（结构化，不看 reason 文本）。"""
    rows = list((out or {}).get("nodes") or []) + list((out or {}).get("commands") or [])
    for row in rows:
        if str(row.get("status")) in ("passed", "failed", "error"):
            return True
    return False


def _judge_coverage_class(out: dict, cov: dict) -> str:
    """判卷结果 → 覆盖类别（结构化判定；**不靠 reason 文本**）。

    真判（failure_class＝「节点跑到了」那一类）还得**真有执行证据**——静默
    模式全过也认（quiet 模式落命令行证据）；没证据的「真判」＝没跑（not_run）。
    """
    if not cov:
        return ""
    out = dict(out or {})
    failure_class = str(out.get("failure_class") or "")
    ran_class = str(judgemod.load_failure_class_spec().get("ran") or "")
    if failure_class and ran_class and failure_class == ran_class:
        return "judged" if _judge_evidence(out) else \
            str(cov.get("default_class") or "")
    return _coverage_class_from_failure(failure_class, cov)


def _cov_judged(out: dict, cov: dict, structural_key: str = "") -> dict:
    """判卷明细 + **结构化覆盖类别**（coverage_class）——执法点现写。

    不靠 reason 文本猜：前置事实（空补丁／补丁抽不出／补丁打不上／副本污染／
    锁拒）走册子 [coverage].structural 的映射表；判卷真跑了则按失败分类映射
    （真判还要**有执行证据**）。本册子没有覆盖率节时＝不写该键（旧册照旧）。
    """
    detail = dict(out or {})
    if not cov:
        return detail
    if structural_key:
        detail["coverage_class"] = _coverage_class(structural_key, cov)
        detail.setdefault("failure_class", detail.get("failure_class") or "")
        return detail
    name = _judge_coverage_class(out, cov)
    if name:
        detail["coverage_class"] = name
    return detail


def score_ref_of(row: dict) -> str:
    """成绩行的**内容寻址**（sha256）——覆盖账与成绩行的配对键。

    不靠秒级时间戳配对（同秒两行也能分开）；内容相同的两行寻址相同——那正是
    「重复 score_ref」的判定依据（冲突＝覆盖率无效）。
    """
    blob = json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


def append_coverage(root: Path | None, score_ref: str, *, question: str,
                    session_id: str, verdict: str, coverage_class: str,
                    failure_class: str = "", ts: str = "") -> Path:
    """追加一条覆盖行（只追加，不改写旧行）。

    覆盖类别闭集现读失败分类册 [coverage].names；越集＝拒载（fail-closed）——
    覆盖账不认野值（不许把野类别写进账里蒙混过关）。
    """
    cov = coverage_spec()
    names = [str(n) for n in (cov.get("names") or [])]
    name = str(coverage_class or "")
    if names and name not in names:
        raise bankmod.BankError(
            f"覆盖类别 {name!r} 越闭集 {names}（覆盖账不认野值——改判据＝改分类册）")
    path = coverage_ledger_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"score_ref": str(score_ref), "question": str(question or ""),
               "session_id": str(session_id or ""), "verdict": str(verdict or ""),
               "coverage_class": name, "failure_class": str(failure_class or ""),
               "ts": str(ts or _now_ts())}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return path


#: 真模型档的护栏键（册子 [run]）：越线即中止的那两条线。
GUARD_KEYS = ("max_tokens", "max_rounds")

#: 空值桶名（可空列的缺值单列一桶——存量行缺键按 null 记，不猜）。
NULL_BUCKET = bankmod.NULL_BUCKET

#: bench 场景的「写作工牌」判据：持写工具的能力面（writer／writer_self／builder）。
#: 内层写作预算掐的是这些——交付型跑题场景（recreate 计划）用的是 builder 那张牌
#: （120 万线就挂在那里），只掐 writer 掐不到实况。
WRITE_TOOLS = ("propose_patch", "write_file", "edit_file")


def writer_budget_override(bank) -> dict | None:
    """bench 场景内层写作预算：现读法源册 core/law/budget-policy.toml。

    册子 `[run]` 只留指针（`writer_budget_pointer = "budget-policy:scene.bench.writer"`），
    数值住册的 [scene.bench.writer] 段——0＝不设（外层护栏独扛收口）；正档＝覆盖工牌
    原值。缺键＝不注入（工牌原值照旧，不猜）；指针不合／册里没有＝拒载点名
    （fail-closed）。
    """
    run = dict(getattr(bank, "run", None) or {})
    pointer = run.get("writer_budget_pointer")
    if pointer is None:
        return None
    try:
        return resolve_budget_pointer(str(pointer))
    except BudgetPolicyError as exc:
        raise bankmod.BankError(
            f"bench 内层写作预算指针读不出（fail-closed）：{exc}") from exc


def apply_writer_budget_override(engine, override: dict) -> list[str]:
    """把场景预算注进引擎的**写作工牌**（只此一处，不动全局数据件）。

    写作工牌＝持写工具的能力面（writer／writer_self／builder）。改的是本次
    引擎实例的内存副本——`runtime/agents/capabilities.toml` 一字不动（chat/live
    装配面照旧）。场景预算逐档写入（calls／tokens 两档同退——用户裁定 bench 内层
    预算整体退役，tokens/calls 都属内层）。返回被覆盖的能力面名（留痕用）。
    """
    touched: list[str] = []
    for name, agent in (getattr(engine, "agents", None) or {}).items():
        if not (set(agent.get("tools") or []) & set(WRITE_TOOLS)):
            continue
        budget = dict(agent.get("budget") or {})
        for key, value in dict(override or {}).items():
            budget[str(key)] = int(value)
        agent["budget"] = budget
        touched.append(name)
    return sorted(touched)


def run_guards(bank) -> dict:
    """真模型档的硬护栏（现读册子 [run]；缺一即拒——护栏不许猜）。

    token 账（`max_tokens`）：**0＝不限制**（2026-11-25 裁定）——引擎不替用户定钱数，
    用户要设上限自己给正数。轮数护栏（`max_rounds`）：**0＝该档不设**（批㉚，2026-11-25
    用户裁定原话：「轮数上限也是要取消的，防止无限跑，或者模型内部幻觉死循环，是引擎的
    防故障机制，而不是你说的设置一个拍脑袋的机制来兜底」）——负数／非整数／缺键照旧拒载。
    """
    run = dict(getattr(bank, "run", None) or {})
    out: dict = {}
    for key in GUARD_KEYS:
        value = run.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise bankmod.BankError(
                f"册子 [run].{key} 缺或不是非负整数（0＝不设；负／非整数＝拒载）")
        out[key] = value
    return out


def scorecard_fields(bank) -> tuple[str, ...]:
    """成绩账字段闭集（现读册子 [run].scorecard_fields；缺一即拒）。"""
    run = dict(getattr(bank, "run", None) or {})
    fields = run.get("scorecard_fields")
    if not isinstance(fields, list) or not fields:
        raise bankmod.BankError("册子 [run].scorecard_fields 缺（成绩账字段闭集须现读）")
    return tuple(str(name) for name in fields)


def skip_terminals(bank) -> tuple[str, ...]:
    """前置闸的终态闭集（现读册子 [run].skip_terminals；空表＝闸关，如实不猜）。"""
    run = dict(getattr(bank, "run", None) or {})
    return tuple(str(name) for name in (run.get("skip_terminals") or []))


def _now_ts() -> str:
    """成绩行的时戳（本地时区，秒级——与闸账同一形，日报面按它分桶）。"""
    return datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


# ══════════════════════════════════════════════════════════════════════
# 版本化时间线成绩数据集（2026-12 用户裁定批）——原始层的版本与时间三件
# ══════════════════════════════════════════════════════════════════════
#
# 裁定：成绩按**引擎版本＋时间线**记成数据集，能看起伏。原始层每行带
#   * engine_version＝产生该结果的**代码版本**（本函数现读 `git rev-parse
#     HEAD`；读不出＝null，**不冒充**）；
#   * engine_deploy＝跑在引擎侧另记的部署提交（env `SIH_ENGINE_DEPLOY`；取
#     不到＝null，不冒充）；
#   * ts_start／ts_end（落账两端的墙钟时戳；时长照旧 wall_seconds）。

#: 引擎部署面环境变量（跑在引擎侧时由部署方注入；缺省不设）。
ENGINE_DEPLOY_ENV = "SIH_ENGINE_DEPLOY"

#: 模型名整局覆盖环境变量（**请求面**在用它整局换模型——引擎侧同名同义；
#: 成绩行 model 列照它记实际生效值，2026-12 修）。
MODEL_OVERRIDE_ENV = "SIH_MODEL"

#: 时戳形（本地时区，秒级，±HHMM 偏移）——投影面按它解析与排序。
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{4}$")
_TS_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def engine_version(repo: Path | None = None) -> str | None:
    """产生本结果的**代码版本**（`git -C ROOT rev-parse HEAD` 现读）。

    读不出（不是仓／git 缺失／命令失败）＝None——**不冒充**（旧行缺这列＝
    null，同一口径：如实缺，不猜）。
    """
    root = Path(repo) if repo is not None else REPO
    try:
        proc = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    sha = str(proc.stdout or "").strip()
    return sha or None


def engine_deploy() -> str | None:
    """引擎侧另记的**部署提交**（env 现读；缺省／空串＝None，不冒充）。"""
    value = str(os.environ.get(ENGINE_DEPLOY_ENV) or "").strip()
    return value or None


def seat_model(provider: str) -> str | None:
    """席卡里该 provider 的模型名（现读；席不在册／没写模型＝None，不猜）。"""
    model = str((seat_card(provider) or {}).get("model") or "").strip()
    return model or None


def effective_model(provider: str) -> str | None:
    """本局**实际生效**的模型名（成绩行 model 列源；2026-12 修）。

    优先级与**请求面同链**（sihruntime/engine.py：`SIH_MODEL` env ＞ 席卡
    model）——env 整局换模型时请求真的发给 env 名，标签若还记席卡缺省名就是
    **冒充**（warmup20 实锤：cloud 路跑 SIH_MODEL=deepseek-v4.1-flash-eco，
    成绩行却记 deepseek-v4.1-flash——版本化时间线数据集要准确，必须记实际
    生效值）。env 取不到／空串 → 回退席卡；两处都取不到 → None（如实缺，
    不猜）。**只动标签落账，不动调度／请求行为。**
    """
    env_model = str(os.environ.get(MODEL_OVERRIDE_ENV) or "").strip()
    if env_model:
        return env_model
    return seat_model(provider)


def parse_ts(value) -> "datetime | None":
    """时戳值 → datetime（形不合／解析抛错＝None——投影面按 None 落缺值桶）。"""
    if not isinstance(value, str) or not _TS_RE.match(value):
        return None
    try:
        return datetime.strptime(value, _TS_FORMAT)
    except ValueError:
        return None


def _wait_terminal(st: dict, states: dict) -> str:
    """这单停在哪（终态名现读册子 [terminals].states；码里零终态字面量）。

    states＝{终态名: 引擎侧状态键}；引擎哪一项在等，就报哪一项的终态名。
    """
    for name, key in (states or {}).items():
        if st.get(key):
            return str(name)
    return ""


def _supply_identity(bank, qid: str) -> dict:
    """供应链身份两列（P0-6，判据住 judge-supply-chain.toml）：

    * bank_sha256＝题库册复合指纹（bank.toml＋全部题目册——重放面现算对表）；
    * gold_e2e＝金标端到端自验最近状态（复用 `sih bench selfcheck` 的落账；
      查无记录＝如实 unknown——不冒充绿）。
    镜像 digest 不在此处：它来自判卷明细（判卷真跑了才有）。
    """
    return {"bank_sha256": supplychainmod.bank_sha256(bank),
            "gold_e2e": supplychainmod.gold_status(qid)}


def _score_row(*, qid: str, question, rounds: int, tokens_in: int, tokens_out: int,
               verdict: str, sid: str, diff: str, reason: str,
               abort_kind: str | None, wall: float,
               image_digest: str | None = None, bank_sha256: str | None = None,
               gold_e2e: str | None = None,
               provider: str | None = None, model: str | None = None,
               ts_start: str | None = None, lineage: str | None = None,
               diff_bytes: int | None = None,
               coverage_class: str | None = None,
               failure_class: str | None = None,
               judged_nodes: int | None = None,
               network_route: dict | None = None) -> dict:
    """成绩账一行（字段闭集现读册子；行里没有的键记 null，不猜）。

    P0-6 三新列：image_digest（判卷环境身份——判卷明细带出；没进判卷＝null）、
    bank_sha256（题库册身份）、gold_e2e（金标端到端自验状态）。
    2026-12 裁定批十二新列（版本化时间线数据集，原始层只追加、旧行缺列＝null）：
    engine_version／engine_deploy（版本两件——现读，读不出＝null 不冒充）、
    provider／model（答卷身份）、ts_start／ts_end（两端时戳，时长照旧
    wall_seconds）、lineage（park 血缘 from_sid）、attempt（同题尝试序号——
    落账时现算，见 append_score）、diff_bytes（补丁字节）、coverage_class／
    failure_class（覆盖两列的复写——读侧不靠覆盖账反推也能看）、judged_nodes
    （判卷节点数；没进判卷＝null）。
    network_route（容器网络路投影，用户裁定 2026-12-04：proxy/mirror/direct
    与 index host——判卷明细带出；没进判卷＝null。只记路，不改判卷语义）。
    """
    ts = _now_ts()
    return {
        "question": qid,
        "round": rounds,
        "tokens": tokens_in + tokens_out,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "verdict": verdict,
        "source": question.origin,
        "wall_seconds": wall,
        "session_id": sid,
        "diff": diff,
        "reason": reason,
        "abort_kind": abort_kind,
        "image_digest": image_digest,
        "bank_sha256": bank_sha256,
        "gold_e2e": gold_e2e,
        "ts": ts,
        "engine_version": engine_version(),
        "engine_deploy": engine_deploy(),
        "provider": provider,
        "model": model,
        "ts_start": ts_start,
        "ts_end": ts,
        "lineage": lineage,
        "attempt": None,
        "diff_bytes": diff_bytes,
        "coverage_class": coverage_class,
        "failure_class": failure_class,
        "judged_nodes": judged_nodes,
        "network_route": network_route,
    }


# ══════════════════════════════════════════════════════════════════════
# 引擎材料（喂给引擎的只有这些——金标不在其中）
# ══════════════════════════════════════════════════════════════════════

def category_map(bank) -> dict:
    """类别 → 运行时任务类别名（现读册子；代码零字面量）。"""
    return dict(bank.schema.get("category_map") or {})


def task_class_of(bank, question) -> str:
    mapping = category_map(bank)
    category = getattr(question, "category", None) or question.get("category")
    name = mapping.get(category)
    if not name:
        raise KeyError(f"册子没给类别 {category!r} 的任务类别映射")
    return name


# ══════════════════════════════════════════════════════════════════════
# 计划解析入口（批 84）：声明制选路——缺省逐字节不变
#
# 优先级（一条链，四档）：
#   ① 显式单次运行声明（CLI `--plan`／环境变量）＞ ② 题目声明（册子索引行的
#   plan 指针）＞ ③ 类别声明（册子 [schema].plan_map）＞ ④ 任务类别缺省
#   （agents/tasks.toml 的 plan 字段——**本档是现行行为，一个字节都不动**）。
#
# 纪律：
#   * 声明了但形态不合（空串）／计划不在册＝**拒跑**（BankError），**不许静默
#     回退到缺省计划**——「声明了 intent_pre 却跑了 fix_bug_pre」这种事必须看得见；
#   * ④档返回空串＝「不覆盖」，引擎照旧从任务类别取缺省计划；
#   * 码里零题号、零模型名、零仓库名：计划名只从册子与声明面来。
# ══════════════════════════════════════════════════════════════════════

def plan_map(bank) -> dict:
    """类别 → 计划名（现读册子 [schema].plan_map；缺＝没有类别级声明）。"""
    return dict(bank.schema.get("plan_map") or {})


def question_plan(question) -> str:
    """题目级计划声明（现读册子索引行的 plan 指针；缺＝空串＝没声明）。"""
    return str(getattr(question, "plan", "") or "").strip()


def plan_registry(plans_path: Path | None = None) -> dict:
    """计划册（现读 `runtime/agents/plan.toml`）：名字 → 计划行。

    只读投影——真校验归引擎装载面（它 `load_plan` 失败即拒载）；这里用它做
    「声明的计划在不在册」的**拒跑**判据（不在册＝拒跑，不回退缺省计划）。
    """
    import tomllib
    path = Path(plans_path or PLAN_CARD)
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for name, raw in (doc.get("plan") or {}).items():
        if isinstance(raw, dict):
            out[str(name)] = raw
    return out


def _registered_plan(name: str, source: str) -> str:
    """声明的计划在不在册——不在册＝拒跑（不许静默回退缺省计划）。"""
    registry = plan_registry()
    if name not in registry:
        raise bankmod.BankError(
            f"{source}指向未注册计划：{name!r}"
            f"（在册：{'、'.join(sorted(registry)) or '无'}）"
            "——拒跑，不回退缺省计划")
    return name


def resolve_plan(bank, question, *, explicit: str | None = None) -> str:
    """计划解析入口（批 84）：显式单次运行声明 > 题目声明 > 类别声明 > 任务类别缺省。

    返回空串＝**不覆盖**——任务类别（agents/tasks.toml）的缺省计划照旧走
    （缺省逐字节不变）。声明形态不合／计划不在册＝抛 BankError（拒跑）。
    """
    if explicit is not None:
        name = str(explicit).strip()
        if not name:
            raise bankmod.BankError(
                "显式计划声明是空串（形态不合）——拒跑，不回退缺省计划")
        return _registered_plan(name, "显式单次运行声明")
    qp = question_plan(question)
    if qp:
        return _registered_plan(qp, "题目声明")
    category = (getattr(question, "category", None)
                or (question.get("category") if isinstance(question, dict) else None))
    mapping = plan_map(bank)
    if category and str(category) in mapping:
        name = str(mapping[str(category)]).strip()
        if not name:
            raise bankmod.BankError(
                f"类别 {category!r} 的计划声明是空串（形态不合）——拒跑")
        return _registered_plan(name, f"类别声明（{category}）")
    return ""


def plan_uses_intent(plan_id: str, plans_path: Path | None = None) -> bool:
    """这张计划里有没有意图拆解工具步（现读计划册；判据在册里，码里零计划名）。

    有＝本局要把「本局那个模型端口」交给意图管线（见 `intentpipe_env`）。
    """
    row = plan_registry(plans_path).get(str(plan_id)) or {}
    steps = row.get("step") or []
    for step in steps:
        if isinstance(step, dict) and str(step.get("tool") or "") == "intent_decompose":
            return True
    return False


def intentpipe_env(provider: str) -> dict:
    """意图管线的端口环境变量（现读席卡 `agents/providers.toml`）——**不含钥匙**。

    键名独立于 `SIH_BASE_URL`：老路口径一字不动（引擎主模型照旧按席卡／老路
    解析），这里只把**本局那个模型端口**交给意图管线——同一地址、同一模型。
    席卡读不出／没写地址＝不配（意图管线失败关闭，如实记 degraded）。

    钥匙走另一道（`intentpipe_key_env`）——**不进本函数的返回值**（secret 卫生：
    地址/模型可以落回执，钥匙不行）。
    """
    card = seat_card(provider)
    base_url = str(card.get("base_url") or "").strip()
    if not base_url:
        return {}
    out = {"SIH_INTENTPIPE_BASE_URL": base_url}
    model = str(card.get("model") or "").strip()
    if model:
        out["SIH_INTENTPIPE_MODEL"] = model
    return out


def intentpipe_key_env(provider: str) -> dict:
    """意图管线的钥匙环境变量——**复用主模型端口的钥匙解析链**（同一把钥匙）。

    链条照法源 `core/law/seat-policy.toml` [resolution].order（env → 接入件
    `.sih/keys.toml`）：env 级＝席卡 api_key_env ≡ 接入段 auth_env；接入件级＝
    接入段的 api_key（暗格）。真机金标 401 的根因就在这里——原先只读 env，
    读不到接入件里的钥匙，于是意图管线拿空钥匙去请求。

    **secret 卫生**：这一份只交给跑批作用域内的环境补丁（跑完即复原）；
    不进回执／成绩账／账本／日志。
    """
    card = seat_card(provider)
    # P0-3（钥匙托管）：**宿主 broker** 取钥（宿主持钥面）——跑批器不再直读
    # env／接入件；解析序与来源名照旧（env → 接入件），语义逐字不变。
    broker = providers.host_broker(cards={str(provider): card})
    key, _source = providers.resolve_api_key(provider, card=card, broker=broker)
    return {"SIH_INTENTPIPE_API_KEY": key} if key else {}


def engine_material(question) -> dict:
    """编译「喂给引擎的材料」：题面 ＋ 判据参数 ＋ 出处。

    **这里面没有金标**：金标补丁／金标实现只在判卷面与自验面可见。
    """
    judge_spec = dict(getattr(question, "judge", None)
                      or (question.get("judge") if isinstance(question, dict) else {})
                      or {})
    env = dict(getattr(question, "env", None)
               or (question.get("env") if isinstance(question, dict) else {}) or {})
    source = dict(getattr(question, "source", None)
                  or (question.get("source") if isinstance(question, dict) else {}) or {})
    text = getattr(question, "task_text", None)
    if text is None and isinstance(question, dict):
        text = question.get("task_text") or question.get("task")
    nodes = [str(n) for n in (judge_spec.get("fail_to_pass") or [])]
    cmds = [str(c) for c in (judge_spec.get("accept_cmds") or [])]
    return {
        "task": str(text or ""),
        "gate": str(judge_spec.get("gate") or ""),
        "selector": " ".join(nodes),
        "accept_cmds": cmds,
        "source": source,
        "env_form": str(env.get("form") or ""),
    }


def gold_files(question) -> list[Path]:
    """题目的金标面（补丁件／实现目录）——只在判卷与自验面用。"""
    material = dict(getattr(question, "material", None)
                    or (question.get("material") if isinstance(question, dict) else {})
                    or {})
    root = BENCH_DIR
    out: list[Path] = []
    for key in ("gold", "gold_dir"):
        rel = str(material.get(key) or "").strip()
        if rel:
            out.append(root / rel)
    return out


def test_material_file(question) -> Path | None:
    """题目的验收测试件（进靶场、给被考方看；不是金标答案）。"""
    material = dict(getattr(question, "material", None)
                    or (question.get("material") if isinstance(question, dict) else {})
                    or {})
    rel = str(material.get("test_patch") or "").strip()
    return (BENCH_DIR / rel) if rel else None


# ══════════════════════════════════════════════════════════════════════
# 总览（list）
# ══════════════════════════════════════════════════════════════════════

def overview(bank) -> dict:
    """题库总览：题数／出处／类别／环境态。"""
    by_venue: dict[str, int] = {}
    by_category: dict[str, int] = {}
    by_env: dict[str, int] = {}
    by_origin: dict[str, int] = {}
    for q in bank.questions:
        by_venue[q.venue] = by_venue.get(q.venue, 0) + 1
        by_category[q.category] = by_category.get(q.category, 0) + 1
        form = str(q.env.get("form") or "")
        by_env[form] = by_env.get(form, 0) + 1
        head = q.origin.split(":", 1)[0]
        by_origin[head] = by_origin.get(head, 0) + 1
    return {
        "total": len(bank.questions),
        "enabled": len(bank.enabled_questions()),
        "by_venue": dict(sorted(by_venue.items())),
        "by_category": dict(sorted(by_category.items())),
        "by_env": dict(sorted(by_env.items())),
        "by_origin": dict(sorted(by_origin.items())),
        "questions": [
            {"id": q.id, "venue": q.venue, "category": q.category,
             "gate": q.gate, "env": str(q.env.get("form") or ""),
             "origin": q.origin, "enabled": q.enabled}
            for q in bank.questions
        ],
    }


# ══════════════════════════════════════════════════════════════════════
# 备靶场（prepare）
# ══════════════════════════════════════════════════════════════════════

def _run(argv: list[str], cwd: Path | None = None, timeout: int = 1800,
         env: dict | None = None) -> dict:
    try:
        proc = subprocess.run(argv, cwd=str(cwd) if cwd else None,
                              capture_output=True, text=True, timeout=timeout,
                              env=env or dict(os.environ))
    except subprocess.TimeoutExpired:
        return {"returncode": -1, "output": f"超时（>{timeout}s）"}
    except OSError as exc:
        return {"returncode": -2, "output": f"命令跑不起来：{exc}"}
    return {"returncode": proc.returncode,
            "output": ((proc.stdout or "") + (proc.stderr or ""))[-2000:]}


def _venv_python(venv: Path) -> Path:
    return venv / "bin" / "python"


def _make_venv(venv: Path, python_version: str) -> dict:
    """造 venv（uv 优先；没有 uv 退标准库 venv）。"""
    if shutil.which("uv"):
        res = _run(["uv", "venv", "--seed", "--python", python_version, str(venv)])
        if res["returncode"] == 0:
            return {"ok": True, "how": "uv venv --seed", "output": res["output"]}
        uv_out = res["output"]
    else:
        uv_out = ""
    res = _run([sys.executable, "-m", "venv", str(venv)])
    if res["returncode"] == 0:
        return {"ok": True, "how": "python -m venv", "output": res["output"]}
    return {"ok": False, "how": "none",
            "output": (uv_out + "\n" + res["output"]).strip()[-800:]}


def _pip_command(venv: Path) -> str:
    """venv 里的 pip（uv 造的 venv 用 --seed 装了 pip；否则退 uv pip install）。"""
    python = _venv_python(venv)
    if python.is_file():
        return f'"{python}" -m pip'
    if shutil.which("uv"):
        return f'uv pip install --python "{python}"'
    return ""


# ══════════════════════════════════════════════════════════════════════
# 靶场状态件（prepare 幂等：重跑不重复贴补丁、不重复造 venv）
# ══════════════════════════════════════════════════════════════════════

def _state_file(target: Path) -> Path:
    return target / "bench-state.json"


def _read_state(target: Path) -> dict:
    path = _state_file(target)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(target: Path, state: dict) -> None:
    try:
        _state_file(target).write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


#: 占位版本文件的内容（仓里声明了版本文件写点、但构建没生成时补一份）。
_VERSION_TEMPLATE = '''\
# 占位版本文件（由题库跑批器补写）——构建没生成它时，仓内包导不进来。
__version__ = version = '{version}'
__version_tuple__ = version_tuple = {version_tuple}
'''


def _installed_version(venv: Path, dist: str) -> str:
    """靶场 venv 里装着的某个包的版本（读 dist-info 的 METADATA，不起进程）。"""
    for info in sorted(venv.glob("lib/python*/site-packages")):
        for meta in info.glob(f"{dist}-*.dist-info/METADATA"):
            for line in meta.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lower().startswith("version:"):
                    return line.split(":", 1)[1].strip()
    return ""


def _version_tuple_of(version: str) -> tuple:
    parts = []
    for chunk in str(version).split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _declared_version_files(repo: Path) -> list[str]:
    """仓声明的版本文件写点（相对仓根）。

    两种声明形态：setup.py 的 `use_scm_version={"write_to": "…"}`，
    pyproject.toml 的 `[tool.setuptools_scm]` write_to／version_file。
    """
    out: list[str] = []

    setup_py = repo / "setup.py"
    if setup_py.is_file():
        text = setup_py.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r"""["']write_to["']\s*:\s*["']([^"']+)["']""", text):
            out.append(match.group(1))
    pyproject = repo / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(
                r"""^\s*(?:write_to|version_file)\s*=\s*["']([^"']+)["']""",
                text, re.MULTILINE):
            out.append(match.group(1))
    return [rel for rel in dict.fromkeys(out) if rel]


def _ensure_version_files(repo: Path, venv: Path | None = None) -> list[str]:
    """仓声明了版本文件写点、但构建没生成 → 补写占位（否则仓内包导不进来）。

    实测背景：setuptools≥61 弃用 `use_scm_version`，pytest 7.0 一代的仓因此
    拿不到 `src/_pytest/_version.py` → `import _pytest` 直接炸。占位版本取
    靶场里装着的同名跑测器版本（pytest 仓的 tox.ini 有 `requires pytest-2.0`
    这类下限，占位版本得够到它）。
    """
    version = _installed_version(venv, "pytest") if venv is not None else ""
    if not version:
        version = "0.0.0"
    body = _VERSION_TEMPLATE.format(version=version,
                                    version_tuple=_version_tuple_of(version))
    written: list[str] = []
    for rel in _declared_version_files(repo):
        target = repo / rel
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        written.append(rel)
    return written


def _patch_already_in_place(repo: Path, patch_path: Path, patch_sha: str,
                            state: dict) -> bool:
    """测试补丁是不是已经在靶场（幂等判定）。

    两条判据（任一为真即「已在场」）：
    ①靶场状态件记着同一个补丁指纹（上一轮贴过）；
    ②`git apply --reverse --check` 说这个补丁能反着贴——即补丁已在工作树里。
    """
    if patch_sha and state.get("test_patch_sha256") == patch_sha:
        return True
    if not (repo / ".git").is_dir():
        return False
    try:
        text = patch_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    try:
        proc = subprocess.run(["git", "apply", "--reverse", "--check", "-"],
                              cwd=str(repo), input=text, capture_output=True,
                              text=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return proc.returncode == 0


def prepare(bank, qid: str, *, force: bool = False) -> dict:
    """按环境形备靶场。

    local-venv：clone@base_commit → 打测试补丁 → 造 venv → 装 install_cmd
    → **统一保 git 仓＋起点提交**（冒烟修复 2026-12-03：file:// 本地件拷贝路
    此前不建 .git，真跑会话没有 git 起点、交付闸 present 永远对不了账）；
    remote-docker：`ssh <别名>` 只读验镜像在场（不改装、不起容器）。
    """
    question = bank.question(qid)
    form = str(question.env.get("form") or "")
    target = range_dir(qid)
    if form == "local-venv":
        return _prepare_local_venv(question, target, force=force)
    if form == "remote-docker":
        return _prepare_remote_docker(question, target)
    return {"status": "error", "id": qid,
            "error": f"环境形越闭集：{form!r}"}


def _ensure_git_base(repo: Path, steps: list[dict]) -> str:
    """靶场仓统一保 **git 仓＋起点提交**，返回起点 sha（冒烟修复 2026-12-03）。

    file:// 本地件走 `shutil.copytree` 铺靶场——铺出来的目录没有 .git；引擎
    真跑开档见非 git 源就走拷贝路，会话账 `session.opened.base_commit` 落 None，
    交付闸 present（MOD-06 集合等式）报「present 需要 git 会话起点」——smoke
    2026-12-03T141721Z 实锤：模型 29 轮白干、终态 awaiting_input、无成绩。
    这里补齐：无 .git 就 init＋add－A＋commit 一枚起点提交；已有 .git（clone 路）
    零动作，只读出 HEAD 作起点（＝会话开档引擎 clone 到的基线，两路同义）。
    """
    if (repo / ".git").exists():
        res = _run(["git", "rev-parse", "HEAD"], cwd=repo)
        sha = res["output"].strip() if res["returncode"] == 0 else ""
        steps.append({"step": "git_base",
                      "status": "skipped" if sha else "error",
                      "why": "已在场（幂等复用）" if sha else "读不出 HEAD"})
        return sha
    res = _run(["git", "init"], cwd=repo)
    steps.append({"step": "git_init", "returncode": res["returncode"],
                  "output": res["output"][-200:]})
    if res["returncode"] != 0:
        return ""
    res = _run(["git", "add", "-A"], cwd=repo)
    steps.append({"step": "git_add", "returncode": res["returncode"],
                  "output": res["output"][-200:]})
    if res["returncode"] != 0:
        return ""
    res = _run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                "commit", "-m", "bench base (prepared)"], cwd=repo)
    steps.append({"step": "git_base", "returncode": res["returncode"],
                  "output": res["output"][-200:]})
    if res["returncode"] != 0:
        return ""
    res = _run(["git", "rev-parse", "HEAD"], cwd=repo)
    return res["output"].strip() if res["returncode"] == 0 else ""


def _prepared_git_base(target: Path, form: str) -> str:
    """prepared state 里的靶场 git 起点提交（冒烟修复 2026-12-03）。

    只 local-venv 形取（该形靶场是本地仓，起点提交可机械对账）；remote-docker
    形照旧走会话工作区那套基线——**一字不改**。
    """
    if str(form or "") != "local-venv":
        return ""
    return str(_read_state(target).get("git_base_commit") or "")


def _refresh_git_base_state(target: Path, repo: Path) -> None:
    """打回累积提交落仓后，把 prepared state 的 git 起点提交刷到当前 HEAD
    （下一局会话基线＝本局终点）。state 没记过这键（旧靶场）＝不动。"""
    proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo),
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        return
    state = _read_state(target)
    if not state.get("git_base_commit"):
        return
    state["git_base_commit"] = (proc.stdout or "").strip()
    _write_state(target, state)


def _prepare_local_venv(question, target: Path, *, force: bool = False) -> dict:
    repo = target / "repo"
    venv = target / "venv"
    env = dict(question.env)
    repo_url = str(env.get("repo_url") or "")
    base_commit = str(env.get("base_commit") or "")
    install_cmd = str(env.get("install_cmd") or "")
    python_version = str(env.get("python") or "3.11")
    steps: list[dict] = []

    if force and target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)

    # ① 取源：本地件（file://）直接铺；远端地址 clone（部分克隆：blob 按需拉）
    local_source = repo_url[len("file://"):] if repo_url.startswith("file://") else ""
    if local_source:
        src = Path(local_source)
        if not src.is_absolute():
            src = REPO / src
        if not src.is_dir():
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": f"本地件不在场：{src}"}
        shutil.copytree(src, repo, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        steps.append({"step": "copy_local_source", "status": "ok", "why": str(src)})
    elif (repo / ".git").is_dir():
        steps.append({"step": "clone", "status": "skipped", "why": "已在场"})
    else:
        res = _run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout",
                    repo_url, str(repo)], cwd=target)
        steps.append({"step": "clone", "returncode": res["returncode"],
                      "output": res["output"][-400:]})
        if res["returncode"] != 0:
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": "clone 失败"}
        res = _run(["git", "checkout", "--quiet", base_commit], cwd=repo)
        steps.append({"step": "checkout", "returncode": res["returncode"],
                      "output": res["output"][-400:]})
        if res["returncode"] != 0:
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": f"checkout {base_commit} 失败"}

    # ② 测试补丁（题目自带的测试要进靶场，判卷节点才在）——幂等：已在场就跳过
    state = _read_state(target)
    test_patch_rel = str(question.material.get("test_patch") or "")
    patch_sha = ""
    if test_patch_rel:
        patch_path = BENCH_DIR / test_patch_rel
        if not patch_path.is_file():
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": f"测试材料不在场：{patch_path}"}
        patch_sha = _sha256_file(patch_path)
        test_path_rel = str(question.material.get("test_path") or "")
        if patch_path.suffix == ".patch" and (repo / ".git").exists():
            if _patch_already_in_place(repo, patch_path, patch_sha, state):
                steps.append({"step": "test_patch", "status": "skipped",
                              "why": "已在场（幂等跳过）", "sha256": patch_sha})
            else:
                text = patch_path.read_text(encoding="utf-8")
                res = _run(["git", "apply", "--whitespace=nowarn", "-"], cwd=repo)
                if res["returncode"] != 0:
                    proc = subprocess.run(["git", "apply", "--3way", "--whitespace=nowarn", "-"],
                                          cwd=str(repo), input=text, capture_output=True,
                                          text=True, timeout=300)
                    steps.append({"step": "test_patch", "returncode": proc.returncode,
                                  "output": ((proc.stdout or "") + (proc.stderr or ""))[-400:]})
                    if proc.returncode != 0:
                        return {"status": "error", "id": question.id, "range": str(target),
                                "steps": steps, "error": "测试补丁打不上"}
                else:
                    steps.append({"step": "test_patch", "returncode": 0})
                _run(["git", "add", "-A"], cwd=repo)
                _run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                      "commit", "--quiet", "-m", "test patch (given)"], cwd=repo)
        else:
            rel = test_path_rel or patch_path.name
            out = repo / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(patch_path, out)
            steps.append({"step": "test_material", "status": "ok", "path": rel})

    # ③ venv ＋ ④ 装依赖
    if not _venv_python(venv).is_file():
        made = _make_venv(venv, python_version)
        steps.append({"step": "venv", "status": "ok" if made["ok"] else "error",
                      "how": made["how"], "output": made["output"][-300:]})
        if not made["ok"]:
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": "venv 造不出来"}
    else:
        steps.append({"step": "venv", "status": "skipped", "why": "已在场"})

    pip = _pip_command(venv)
    cmd = install_cmd.replace("{pip}", pip).replace("{python}", str(_venv_python(venv)))
    res = _run(["/bin/sh", "-c", cmd], cwd=repo, timeout=3600)
    steps.append({"step": "install", "returncode": res["returncode"],
                  "cmd": cmd, "output": res["output"][-600:]})
    if res["returncode"] != 0:
        return {"status": "error", "id": question.id, "range": str(target),
                "steps": steps, "error": "依赖装不上（env_missing）"}

    # ⑤ git 仓＋起点提交（冒烟修复 2026-12-03）：放在版本文件补写之后——起点
    # 提交=靶场备齐时的完整内容（源件＋考题材料＋版本占位），真跑开档引擎克隆
    # 到的就是它。建不出来＝fail-closed（不交一个没有 git 起点的靶场）。
    git_base_commit = _ensure_git_base(repo, steps)
    if not git_base_commit:
        return {"status": "error", "id": question.id, "range": str(target),
                "steps": steps, "error": "git 起点提交建不出（靶场无法对账交卷）"}

    meta = {"id": question.id, "base_commit": base_commit, "repo_url": repo_url,
            "python": str(_venv_python(venv)), "install_cmd": cmd,
            "git_base_commit": git_base_commit}
    (target / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    state.update({"id": question.id, "base_commit": base_commit, "repo_url": repo_url,
                  "install_cmd": cmd, "python": meta["python"], "installed": True,
                  "test_patch_sha256": patch_sha or state.get("test_patch_sha256", ""),
                  "git_base_commit": git_base_commit})
    _write_state(target, state)
    return {"status": "ok", "id": question.id, "range": str(target), "steps": steps,
            "python": meta["python"], "git_base_commit": git_base_commit}


def _prepare_remote_docker(question, target: Path) -> dict:
    """远端靶场：只读验镜像在场（`ssh <别名>`——严禁拼 user@host）。"""
    env = dict(question.env)
    host = str(env.get("host") or "")
    image = str(env.get("image") or "")
    steps: list[dict] = []
    if not host or not image:
        return {"status": "error", "id": question.id, "error": "远端环境形缺 host／image"}
    if shutil.which("ssh") is None:
        return {"status": "error", "id": question.id, "range": str(target),
                "steps": steps, "error": "本机没有 ssh 客户端"}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host,
           f"docker image inspect {image} >/dev/null 2>&1 && echo present || echo absent"]
    res = _run(cmd, timeout=60)
    steps.append({"step": "image_check", "returncode": res["returncode"],
                  "output": res["output"][-400:]})
    present = "present" in (res["output"] or "")
    return {"status": "ok" if present else "error", "id": question.id,
            "range": str(target), "steps": steps,
            "image_present": present,
            "error": "" if present else "镜像不在场（或远端不可达）"}


def lightest_local_question(bank):
    """最轻的一道本地题（按题面长度——装起来最省事的那道）。"""
    candidates = [q for q in bank.questions
                  if str(q.env.get("form") or "") == "local-venv" and q.enabled]
    if not candidates:
        return None
    return sorted(candidates, key=lambda q: (len(q.task_text), q.id))[0]


# ══════════════════════════════════════════════════════════════════════
# 会话工作区（remote-docker 形）——工人在哪干活、diff 从哪抽
# ══════════════════════════════════════════════════════════════════════
#
# 真模型档开局，卷面 `env.form == "remote-docker"` 时（**形制通用**，零题目知识）：
#   ① 从镜像抽工作区：`docker create <image>`（**不启动**——只是块文件系统）
#      → `docker cp <容器>:/testbed <ranges/<id>/repo>` → 拆临时容器（不留活容器）。
#      抽出的 /testbed 就是该题基底（base_commit 状态——**镜像即真源**）：
#      **不走 git clone**（零外网依赖，且与判卷容器同源同状态）。
#   ② 补 git 基线（`git init` ＋ **全量首提交**）——抽 diff 的前置：
#      会话工作区是引擎从本源 **clone** 出来的（clone 只带**已提交**的内容），
#      补丁是相对起点抽的；没有 git 就抽不出补丁（self×2 的教训）。
#   ③ 会话工作区＝该 repo 副本（工人本地读写）；判卷侧照批⑨（diff 进容器）。
#
# 幂等（可重入）：工作区已在（repo 目录在 ＋ git 基线在）→ **零 docker 调用**。
#
# docker CLI 全走 subprocess（同批⑨口径，不引 docker SDK）。

#: 官方 sweb.eval 镜像里仓库工作树的位置（官方 harness 的 repo 常量＝/testbed）。
DOCKER_REPO_DIR = "/testbed"

#: 抽工作区的墙钟（镜像动辄 GB 级——给足）。
WORKSPACE_COPY_TIMEOUT = 3600

#: 容器创建的墙钟（层已在本地镜像仓里，但镜像大时仍要等）。
WORKSPACE_CREATE_TIMEOUT = 600


def _docker_cli(argv: list[str], *, timeout: int | None = None) -> dict:
    """跑一条 docker CLI 命令（subprocess；不引 docker SDK——同批⑨口径）。

    返回 {"returncode", "timed_out", "argv", "stdout", "stderr", "output"}：
    退出码非零就是读数（不抛——上层按读数如实判）。stdout 与 stderr **分开**
    （`docker create` 的容器 id 只在 stdout 上；混在一起就认不出 id 了）。
    """
    cmd = ["docker", *argv]
    kwargs: dict = {"capture_output": True, "text": True}
    if timeout is not None:
        kwargs["timeout"] = timeout
    try:
        proc = subprocess.run(cmd, **kwargs)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        err = exc.stderr if isinstance(exc.stderr, str) else ""
        return {"returncode": -1, "timed_out": True, "argv": cmd,
                "stdout": out, "stderr": err, "output": out + err}
    except OSError as exc:
        return {"returncode": -2, "timed_out": False, "argv": cmd, "stdout": "",
                "stderr": str(exc), "output": f"docker 跑不起来：{exc}"}
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    return {"returncode": int(proc.returncode), "timed_out": False, "argv": cmd,
            "stdout": stdout, "stderr": stderr, "output": stdout + stderr}


def _git_baseline_present(repo: Path) -> bool:
    """工作区里有没有 git 基线（.git 在场 ＋ HEAD 解得出提交）。"""
    repo = Path(repo)
    if not (repo / ".git").exists():
        return False
    res = _run(["git", "rev-parse", "--verify", "HEAD"], cwd=repo, timeout=120)
    return res["returncode"] == 0


def _baseline_head_of(repo: Path) -> str:
    """工作区的**基线 head**（抽取时的首提交——仓里唯一没有父的那个提交）。

    基线是 `git init` ＋ 全量首提交造出来的；工人往上提交动不了它——所以它
    恒等于「抽 diff 的起点」（不是当前 HEAD）。取不到就空串（不猜）。
    """
    res = _run(["git", "rev-list", "--reverse", "--max-parents=0", "HEAD"],
               cwd=Path(repo), timeout=120)
    if res["returncode"] != 0:
        return ""
    for line in res["output"].splitlines():
        if line.strip():
            return line.strip()
    return ""


def _ensure_git_baseline(repo: Path) -> dict:
    """给抽出来的工作区补 git 基线（`git init` ＋ **全量首提交**）。

    为什么非有不可：会话工作区是引擎从本源 **clone** 出来的（clone 只带走
    **已提交** 的内容），补丁是从会话工作区相对起点抽的（`git diff <起点>`）
    ——没有 git 基线就抽不出补丁（self×2 的教训）。

    三条讲究：
      * 镜像里带来的 git 元数据**不带过来**（我们要的是「工作树全量」这一份
        基底；带上上游历史会让 500 卷的会话克隆各背一份历史）；
      * `git add -A -f`：`--force` 连被 .gitignore 忽略的文件也收（官方镜像里
        `pip install -e .` 生成的版本文件常在忽略名单里——不带进来，仓内包
        导不进来，工作区就不是「镜像即真源」了）；
      * 首提交带 `--allow-empty`：保证 HEAD 一定解得出提交（clone 空仓会失败）。
    """
    repo = Path(repo)
    steps: list[dict] = []
    git_meta = repo / ".git"
    if git_meta.exists():
        if git_meta.is_dir():
            shutil.rmtree(git_meta, ignore_errors=True)
        else:
            git_meta.unlink(missing_ok=True)
        steps.append({"step": "drop_image_git", "status": "ok",
                      "why": "镜像里的 git 元数据不带过来（基底＝工作树全量）"})
    # 批⑫（2026-11-19 真基准首考实证）：工作区卫生——纯缓存二进制不入基线。
    # 官方镜像的 /testbed 带着 __pycache__/*.pyc（pip install -e 预编译产物）；
    # git add -A -f 把它们收进基线后，会话里 Python 一重编译，diff 就带二进制
    # 噪音，判卷 `git apply` 吃到 binary patch 直接拒（astropy-12907 首考实证）。
    # 清法＝直接删（纯缓存：Python 会再生，导入零影响；import 关键的 pip -e
    # 生成件**不是** pyc，force-add 原理由完整保留）。
    junk = 0
    for cache_dir in repo.rglob("__pycache__"):
        shutil.rmtree(cache_dir, ignore_errors=True)
        junk += 1
    for pyc in repo.rglob("*.pyc"):
        pyc.unlink(missing_ok=True)
        junk += 1
    for cache_dir in repo.rglob(".pytest_cache"):
        shutil.rmtree(cache_dir, ignore_errors=True)
        junk += 1
    steps.append({"step": "workspace_hygiene", "status": "ok",
                  "why": f"缓存垃圾清 {junk} 项（pycache/pyc/pytest_cache 不入基线）"})
    res = _run(["git", "init", "-q"], cwd=repo, timeout=300)
    steps.append({"step": "git_init", "returncode": res["returncode"],
                  "output": res["output"][-300:]})
    if res["returncode"] != 0:
        return {"ok": False, "error": "git init 失败", "steps": steps}
    res = _run(["git", "add", "-A", "-f"], cwd=repo, timeout=1800)
    steps.append({"step": "git_add", "returncode": res["returncode"],
                  "output": res["output"][-300:]})
    if res["returncode"] != 0:
        return {"ok": False, "error": "git add 失败", "steps": steps}
    res = _run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                "commit", "-q", "--allow-empty", "-m", "base (extracted from image)"],
               cwd=repo, timeout=1800)
    steps.append({"step": "git_commit", "returncode": res["returncode"],
                  "output": res["output"][-300:]})
    if res["returncode"] != 0:
        return {"ok": False, "error": "git 首提交失败", "steps": steps}
    head = _run(["git", "rev-parse", "HEAD"], cwd=repo, timeout=120)
    return {"ok": True, "error": "", "steps": steps, "head": head["output"].strip()}


def ensure_session_workspace(question, target: Path) -> dict:
    """会话工作区备齐（remote-docker 形）：抽工作区 ＋ 补 git 基线。

    幂等（可重入）：工作区已在（repo 目录在 ＋ git 基线在）→ **零 docker 调用**。
    抽不出来／基线补不上＝如实报错（调用方落 env_missing，不糊）。
    """
    env = dict(getattr(question, "env", None) or {})
    image = str(env.get("image") or "")
    target = Path(target)
    repo = target / "repo"
    steps: list[dict] = []

    if repo.is_dir() and _git_baseline_present(repo):
        # 已备好的工作区也要报出**基线 head**（批⑭：抽 diff 的基线＝它，不是
        # 当前 HEAD）——幂等分支也照报，免得抽 diff 时无从对账。
        # 批⑯：活容器引用的**单一真源**是 `container_name`（当前名字）——
        # 这一局没起活容器（工作区早备好了），所以真源为空（不猜、不留旧名）。
        return {"ok": True, "status": "skipped", "reason": "已在场（幂等跳过）",
                "repo": str(repo), "image": image,
                "head": _baseline_head_of(repo), "steps": steps,
                "container_name": ""}

    if not image:
        return {"ok": False, "status": "error", "repo": str(repo), "image": image,
                "error": "卷面 env.image 空（抽不出工作区）", "steps": steps}

    target.mkdir(parents=True, exist_ok=True)
    # 抽的落点必须**不在场**：docker cp 的落点存在＝拷进去（不是铺开）。
    if repo.is_dir():
        shutil.rmtree(repo, ignore_errors=True)
    elif repo.exists():
        repo.unlink(missing_ok=True)

    # 批⑮：抽工作区那个容器**不立刻拆**——它留作本会话的**活测试环境**
    # （会话终局才拆，见 `teardown_session_container`）。名字用「开场名」：
    # 确定性 ＋ 可重入（同名先拆后起，照批⑨口径）；拿到会话 id 后改名为
    # `sih-session-<题号>-<会话 id>`（批⑨口径的会话名，见 `session_container_name`）。
    # 批61 件7：**开工暂名容器防撞（唯一后缀）**——暂名带 uuid 短尾，两路并发
    # 开工（或残场未清）不再互撞同名（批64 v1 撞名崩溃实锤：开工 14s rc=1）。
    # 旧口径的定名暂名残场照拆一次（防撞不等于留野）。
    provisional = (f"{session_container_name(question.id, 'opening')}"
                   f"-{uuid.uuid4().hex[:8]}")
    _docker_cli(["rm", "--force", session_container_name(question.id, "opening")],
                timeout=120)   # 上一局崩了留下的旧定名残场先拆
    # 容器网络政策（用户裁定 2026-12-04）：会话容器统一注入 proxy/pip env
    # （本容器留作会话活测试环境——工人跑测也可能触发装包）。
    created = _docker_cli(["create",
                           *netpolicy.docker_run_env_args("session"),
                           "--name", provisional, image,
                           "sleep", "infinity"],
                          timeout=WORKSPACE_CREATE_TIMEOUT)
    steps.append({"step": "docker_create", "returncode": created["returncode"],
                  "image": image, "container": provisional})
    if created["returncode"] != 0:
        return {"ok": False, "status": "error", "repo": str(repo), "image": image,
                "error": f"容器造不出来（{image}）："
                         f"{(created['output'] or '').strip()[-300:]}",
                "steps": steps}
    cid = ""
    for line in (created["stdout"] or "").splitlines():
        if line.strip():
            cid = line.strip()
    if not cid:
        return {"ok": False, "status": "error", "repo": str(repo), "image": image,
                "error": "docker create 没给出容器 id", "steps": steps}
    cp = _docker_cli(["cp", f"{cid}:{DOCKER_REPO_DIR}", str(repo)],
                     timeout=WORKSPACE_COPY_TIMEOUT)
    steps.append({"step": "docker_cp", "returncode": cp["returncode"],
                  "src": f"{cid}:{DOCKER_REPO_DIR}", "dst": str(repo)})
    if cp["returncode"] != 0:
        # 抽坏了：容器不留（没有会话，活容器无主）——拆了再如实报错。
        _docker_cli(["rm", "--force", provisional], timeout=120)
        return {"ok": False, "status": "error", "repo": str(repo), "image": image,
                "error": f"工作区抽不出来（{(cp['output'] or '').strip()[-300:]}）",
                "steps": steps}

    # 活容器起起来（create 只造不启；docker exec 要容器在跑）。
    start = _docker_cli(["start", provisional], timeout=300)
    steps.append({"step": "docker_start", "returncode": start["returncode"],
                  "container": provisional})
    if start["returncode"] != 0:
        _docker_cli(["rm", "--force", provisional], timeout=120)
        return {"ok": False, "status": "error", "repo": str(repo), "image": image,
                "error": f"活容器起不来：{(start['output'] or '').strip()[-300:]}",
                "steps": steps}

    if not repo.is_dir() or not any(repo.iterdir()):
        _docker_cli(["rm", "--force", provisional], timeout=120)
        return {"ok": False, "status": "error", "repo": str(repo), "image": image,
                "error": "抽出来的工作区是空的", "steps": steps}

    base = _ensure_git_baseline(repo)
    steps.extend(base.get("steps") or [])
    if not base.get("ok"):
        _docker_cli(["rm", "--force", provisional], timeout=120)
        return {"ok": False, "status": "error", "repo": str(repo), "image": image,
                "error": str(base.get("error") or ""), "steps": steps}
    return {"ok": True, "status": "extracted", "reason": "", "repo": str(repo),
            "image": image, "head": str(base.get("head") or ""), "steps": steps,
            # 活容器（批⑮）：会话 id 到了再改名（`ensure_session_container`）。
            # 批⑯：**`container_name` 是活容器引用的单一真源**（当前名字）——
            # 后续所有 exec（跑测／cp 测试补丁）一律现读它；`live_container` 是
            # 同值的旧键（留兼容），`live_container_cid` 只是开场 id 的诊断留痕
            #（**不拿去 exec**：改名后旧 id／旧名都对不上）。
            "container_name": provisional,
            "live_container": provisional, "live_container_cid": cid}


# ══════════════════════════════════════════════════════════════════════
# 会话活容器 ＋ 容器内 run_tests（批⑮：把工人的眼睛还回去）
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-19 真 SWE-bench 烟考 11 败的逐局验）：remote-docker 形的依赖
# 全在**容器**里，而 run_tests 设备在**本地工作区**用本地 Python 跑——seaborn 局拿到
# 「No module named numpy」、pylint 局拿到「No module named toml」、pytest 局拿到
# 「No module named _pytest._py」……工人全程盲飞（改了代码→跑测→拿到的全是环境错，
# 从没收到过一次真实测试结果）。
#
# 这一件把两头接上：
#   ① **会话活容器**：工作区抽取时那个 `docker create` 出来的容器**不立刻拆**——
#      留作本会话的**活测试环境**（会话终局才拆，异常路径也拆）。
#   ② **run_tests 进容器**：remote-docker 形的 run_tests 设备改走
#      `docker exec <活容器> bash -lc "cd /testbed && <跑测命令>"`。
#
# **职责分离（判卷容器 ≠ 会话容器；照批⑨纪律）**：
#   * 判卷容器（批⑨）：「基底 ＋ 工人补丁 ＋ 测试补丁」的**干净态**——判卷要的是
#     可复现的干净起点，判完即拆（判后不留活容器）。
#   * 会话容器（本件）：**工人折腾过的态**——工人改代码、跑测试都在这里发生，
#     会话收尾才拆。
#   两者**不共用**：判卷若复用会话容器，判的就是「被工人改过的环境」——判卷失真。
#
# 形制通用、零题目知识：容器化执行只认「环境形 ＋ 容器名 ＋ 跑测命令」三样。

#: 会话活容器名前缀（批⑨口径：确定性、含会话 id、同名先拆后起）。
SESSION_CONTAINER_PREFIX = "sih-session"

#: 容器内跑测的单次墙钟（秒）——逾时＝该次 run_tests 如实败（安全带）。
CONTAINER_TEST_TIMEOUT = 600

#: 官方 sweb.eval 镜像里的 conda python（批⑨口径；路径不在就退回 PATH 上的 python）。
#: **批㉕**：这是**官方路径**（探测不到时的缺省）；镜像里只有 /opt/conda 时由
#: `judgemod.probe_container_conda` 探出 `/opt/conda/envs/testbed/bin/python`。
CONTAINER_PYTHON = "/opt/miniconda3/envs/testbed/bin/python"

#: 官方 eval_script 的环境激活序（批⑰；容器内跑官方命令时的同款激活序）。
#: **批㉕**：同上——官方路径优先，不在则退 /opt/conda（探测面见 judge.py）。
CONTAINER_CONDA_ACTIVATE = "source /opt/miniconda3/bin/activate && conda activate testbed"

#: 卷面里「官方环境前置」的键名（批⑲丙；查找顺序同本件的官方命令查找顺序：
#: judge → env → material）。
JUDGE_ENV_PRELUDE_KEY = "judge_env_prelude"


def is_pytest_command(command: str) -> bool:
    """这条命令**是不是 pytest 形**（批⑰：决定工人选择器能不能走 `-k`）。

    口径（看**跑的是什么程序**，不看命令里有没有 "pytest" 字样）：
      * 首 token 的文件名是 `pytest` → pytest 形；
      * `python -m pytest` / `python3 -m pytest` → pytest 形；
      * 其余（django 的 `./tests/runtests.py`、sympy 的 `bin/test`）→ **不是**
        pytest 形（这两家硬加 `-k` 会被当成用例名——跑错道）。
    """
    tokens = str(command or "").split()
    if not tokens:
        return False
    head = tokens[0]
    if os.path.basename(head) == "pytest":
        return True
    if (re.match(r"^python[0-9.]*$", head) and len(tokens) > 2
            and tokens[1] == "-m" and tokens[2] == "pytest"):
        return True
    return False


def _sanitize_pytest_selector(selector: str) -> str:
    """工人选择器 → pytest `-k` 表达式（**消毒后**；批⑲）。

    病根（2026-11-20 真机烟考 20d 轮逐步验实）：工人 run_tests 传的是**完整节点
    路径**（真容 `astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305`），
    原样拼进 `-k` → pytest 的 `-k` 只认**用例名关键词**，节点路径进 `-k` ＝
    `155 deselected / 0 selected`（rc=5）——工人四轮跑测全空、又盲飞。

    消毒口径（形制通用，零题目知识）：
      * 按空白拆段；
      * 每段取 `::` **尾节**（完整节点路径 → 用例名）；
      * 去 `[参数]` 尾巴（`test_a[case]` → `test_a`）；
      * 空段丢掉、重复段去重（**保持首次出现顺序**）；
      * 多段用 ` or ` 连接（pytest `-k` 表达式的语义：或）。

    返回的是**表达式本体**（不含引号）——由调用方整体 `shlex.quote` 成**单个
    shell 词**（裸拼时 `or` 会漏成位置参数、被 pytest 当文件路径找：真机实证
    `ERROR: file or directory not found: or`，rc=4 collected 0）。
    """
    seen: list[str] = []
    for chunk in str(selector or "").split():
        # ① `::` 尾节（完整节点路径 → 用例名；`path::` 尾节为空 → 后面丢掉）
        name = chunk.rsplit("::", 1)[-1] if "::" in chunk else chunk
        # ② 去 `[参数]` 尾巴（pytest 的参数化用例）
        name = name.split("[", 1)[0].strip()
        if not name or name in seen:
            continue
        seen.append(name)
    return " or ".join(seen)


def _slug(text: str) -> str:
    """名字归一（照批⑨ `judge._slug` 同款口径：字母数字／_．- 以外一律成 -）。"""
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", str(text or "")).strip("-") or "x"


def _qfield(question, name: str) -> dict:
    """题目的一个表字段（dataclass／dict 两种形态都读得到）。"""
    value = getattr(question, name, None)
    if value is None and isinstance(question, dict):
        value = question.get(name)
    return dict(value or {})


def session_container_name(qid: str, session_id: str = "", tag: str = "") -> str:
    """会话活容器名（**确定性**：题号 ＋ 会话 id；照批⑨判卷容器的口径）。

    同一局重跑得同一个名字（不含随机量）——崩了重跑不会堆一串野容器
    （同名先拆后起，见 `ensure_session_container`）。
    """
    raw = f"{SESSION_CONTAINER_PREFIX}-{_slug(qid)}-{_slug(session_id or 'nosession')}"
    if tag:
        raw = f"{raw}-{_slug(tag)}"
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", raw)[:120].strip("-.") or SESSION_CONTAINER_PREFIX


def _docker_exec(container: str, command: str, *,
                 timeout: int | None = None) -> dict:
    """容器内跑一条命令（`docker exec <容器> bash -lc "<命令>"`）。"""
    return _docker_cli(["exec", container, "bash", "-lc", command], timeout=timeout)


def live_container_name(ref) -> str:
    """活容器引用 → **当前**名字（登记簿形态现读；字符串形态原样）。

    批⑯ 真机实证（seaborn-3187 会话 s57ee82658a）：run_tests 的 exec 记着
    **改名前的旧 id／旧名**——「Error response from daemon: container 94cb2b7e…」。
    病根＝活容器的引用没有单一真源：改名（`docker rename`）之后，谁还在拿旧
    名字／旧 id 喊话，谁就对着不存在的容器喊。

    治法＝**一处状态持有当前名字**：登记簿 `{"container_name": …}`（改名时
    原地改写），run_tests 接线每次 exec 前**现读**它（不是开局抄一份）。
    """
    if isinstance(ref, dict):
        return str(ref.get("container_name") or ref.get("container") or "")
    return str(ref or "")


def _record_live(state: dict | None, container_name: str,
                 orphan_name: str = "") -> None:
    """把活容器引用写进登记簿（单一真源；`state` 为 None＝不登记）。"""
    if not isinstance(state, dict):
        return
    state["container_name"] = str(container_name or "")
    state["orphan_name"] = str(orphan_name or "")


def ensure_session_container(question, target: Path, session_id: str = "",
                             *, ref: str = "", state: dict | None = None) -> dict:
    """会话活容器备齐（remote-docker 形）：开局建、会话收尾拆。

    两条来路（都归到同一个确定性名字 `sih-session-<题号>-<会话 id>`）：
      * `ref` 在场（工作区这一局刚抽出来的那个容器）→ **改名**成会话名；
      * `ref` 不在场（工作区早备好了——上一局留下的）→ **另起**一个会话名容器
        （同名先拆：上一局崩了留下的活容器不挡道）。
    起的容器一律 `docker start` 起起来（exec 要容器在跑）＋把卷面的测试补丁
    打进 /testbed（fail_to_pass 的考题文件得在场，工人跑测才看得见真结果）。

    **活容器引用单一真源**（批⑯）：改名收编后，容器的**当前名字**原地写进
    `state` 登记簿（`state["container_name"]`）；本函数与后续所有 exec 都现读
    它——拿改名前的旧 id／旧名 exec＝对着不存在的容器喊。
    """
    qid = str(getattr(question, "id", "") or "")
    name = session_container_name(qid, session_id)
    image = str(_qfield(question, "env").get("image") or "")
    steps: list[dict] = []
    current = str(ref or "")
    orphan = ""
    if ref:
        renamed = _docker_cli(["rename", ref, name], timeout=120)
        steps.append({"step": "docker_rename", "returncode": renamed["returncode"],
                      "from": ref, "to": name})
        if renamed["returncode"] == 0:
            current = name          # 收编成功：**当前名字＝会话名**（旧名不再存在）
        else:
            # 改名失败 → 下面另起一个会话名容器；旧容器原名留在册，
            # 收尾照样拆（不留野容器）。
            orphan = ref
    if current != name:
        if not image:
            _record_live(state, "", orphan)
            return {"ok": False, "container": "", "error": "卷面 env.image 空（起不了活容器）",
                    "steps": steps}
        _docker_cli(["rm", "--force", name], timeout=120)     # 同名先拆（可重入）
        # 容器网络政策（用户裁定 2026-12-04）：补建的会话容器同款注入。
        created = _docker_cli(["create",
                               *netpolicy.docker_run_env_args("session"),
                               "--name", name, image,
                               "sleep", "infinity"],
                              timeout=WORKSPACE_CREATE_TIMEOUT)
        steps.append({"step": "docker_create", "returncode": created["returncode"],
                      "image": image, "container": name})
        if created["returncode"] != 0:
            _record_live(state, "", orphan)
            return {"ok": False, "container": "", "error": f"活容器造不出来（{image}）："
                    f"{(created['output'] or '').strip()[-300:]}", "steps": steps}
        current = name
    # 登记簿＝活容器引用的单一真源（当前名字）。
    _record_live(state, current, orphan)
    started = _docker_cli(["start", current], timeout=300)
    steps.append({"step": "docker_start", "returncode": started["returncode"],
                  "container": current})
    if started["returncode"] != 0:
        return {"ok": False, "container": current,
                "error": f"活容器起不来：{(started['output'] or '').strip()[-300:]}",
                "steps": steps}
    # 批㉕：这个容器是**新建／收编**来的（同名容器拆了重起、或工作区容器改名
    # 收编）——里面没有那条兼容软链，旧探测结果也作废 → 忘掉，下一次现探现铺。
    judgemod.forget_conda_layout(current)
    # 测试补丁进容器（fail_to_pass 的考题文件不在，工人跑测只会拿到
    # 「file or directory not found」——那还是盲飞）。打不上＝如实记，不糊。
    patched = _apply_test_patch_in_container(question, current)
    steps.extend(patched.get("steps") or [])
    return {"ok": True, "container": current, "container_name": current,
            "name": name, "image": image,
            "test_patch": patched, "steps": steps}


def _test_patch_source(question) -> tuple[str, str, str]:
    """卷面的测试补丁 → (全文, 出处说明, 缺件原因)。

    **两种材料形态都认**（批⑯ 真机实证：容器装配把 `[material].test_patch` 的
    **内嵌全文**当**路径**去找——「测试材料不在场：<把全文打出来了>」）：

      ① `material.test_patch` 是**逐字全文**（swebench-verified 卷；判卷器
         `judge.py` 同款口径——它把 `material.test_patch` 当全文写临时文件）；
      ② `material.test_patch` 是**仓内相对路径**（swe-lite 卷：
         `materials/swe-lite/<id>.test.patch`）；
      ③ `material.test_patch_path` 是仓内相对路径（全文卷另给的落地点——
         ① 缺件时的兜底；题面自带的全文永远是第一顺位）。

    全文与路径的判别：补丁全文必带换行（diff 是多行的）——按路径认它只会
    拼出一条不存在的路径。缺件时**如实报缺**（不拿别的东西顶）。
    """
    material = _qfield(question, "material")
    raw = str(material.get("test_patch") or "")
    if raw.strip():
        if "\n" in raw or raw.lstrip().startswith(("diff ", "--- ", "+++ ")):
            return raw, "material.test_patch（全文）", ""
        path = BENCH_DIR / raw.strip()
        if path.is_file():
            return (path.read_text(encoding="utf-8"),
                    f"material.test_patch（路径 {raw.strip()}）", "")
        # 路径形态但文件不在场 → 兜底找 test_patch_path；再没有就如实报缺。
        alt = _material_path(material, "test_patch_path")
        if alt is not None:
            return (alt.read_text(encoding="utf-8"),
                    f"material.test_patch_path（路径 {alt.name}）", "")
        return "", f"material.test_patch（路径 {raw.strip()}）", f"测试材料不在场：{path}"
    alt = _material_path(material, "test_patch_path")
    if alt is not None:
        return (alt.read_text(encoding="utf-8"),
                f"material.test_patch_path（路径 {alt.name}）", "")
    return "", "", ""


def _material_path(material: dict, key: str) -> Path | None:
    """材料里的一个仓内相对路径 → 真文件（不在场＝None，不糊）。"""
    rel = str(material.get(key) or "").strip()
    if not rel:
        return None
    path = BENCH_DIR / rel
    return path if path.is_file() else None


def _apply_test_patch_in_container(question, container: str) -> dict:
    """把卷面的测试补丁打进活容器的 /testbed（判卷容器的同款口径，批⑨/批⑯）。

    测试补丁＝题目自带的考题件（不是金标）；打进会话容器，工人在会话里跑测
    才看得见真考题（本地工作区里没有这些文件——那是判卷侧的事）。

    **照判卷器（批⑮）同款三步**：补丁全文写**临时文件** → `docker cp` 进容器
    → `docker exec git -C /testbed apply --whitespace=nowarn`（照批⑯ 的病根：
    把内嵌全文当路径去找＝「测试材料不在场：<全文>」——全文必须先落地成文件
    才进得去）。applied true/false **如实落账**（打不上＝applied false ＋ error；
    会话照常推进，不炸——工人拿不到考题文件是他的命，不是这一局的判据）。
    """
    text, source, missing = _test_patch_source(question)
    steps: list[dict] = []
    if missing:
        return {"applied": False, "error": missing, "source": source, "steps": steps}
    if not text.strip():
        return {"applied": False, "error": "", "source": source, "steps": steps}
    remote = "/tmp/sih_session_test.patch"
    with tempfile.TemporaryDirectory(prefix="sih-session-test-") as td:
        local = Path(td) / "session_test.patch"
        local.write_text(text, encoding="utf-8")
        steps.append({"step": "test_patch_write", "bytes": len(text.encode("utf-8")),
                      "source": source})
        cp = _docker_cli(["cp", str(local), f"{container}:{remote}"], timeout=300)
        steps.append({"step": "test_patch_cp", "returncode": cp["returncode"],
                      "container": container, "remote": remote})
        if cp["returncode"] != 0:
            return {"applied": False, "error": (cp["output"] or "").strip()[-300:],
                    "source": source, "steps": steps}
        res = _docker_exec(container,
                            f"git -C {DOCKER_REPO_DIR} apply --whitespace=nowarn {remote}",
                            timeout=300)
        steps.append({"step": "test_patch_apply", "returncode": res["returncode"],
                      "container": container})
        if res["returncode"] != 0:
            return {"applied": False, "error": (res["output"] or "").strip()[-300:],
                    "source": source, "steps": steps}
    return {"applied": True, "error": "", "source": source, "steps": steps}


def teardown_session_container(ref: str) -> dict:
    """拆活容器（会话终局：正常／异常／预算尽都拆——照批⑨判卷容器的收尾纪律）。"""
    if not ref:
        return {"removed": False, "container": "", "error": "无活容器（没建起来）"}
    rm = _docker_cli(["rm", "--force", ref], timeout=300)
    return {"removed": rm["returncode"] == 0, "container": ref,
            "returncode": rm["returncode"],
            "error": "" if rm["returncode"] == 0 else (rm["output"] or "").strip()[-300:]}


def container_test_command(question, selector: str = "",
                           conda: dict | None = None) -> str:
    """容器内跑测命令（**优先卷面给的官方命令**；卷面没给走缺省式）。

    缺省式出处（工单批⑮ §二）：`python -m pytest <worker 选择器> -x -q`；
    worker 没给选择器时跑**卷面 fail_to_pass 节点清单**。
    python 路径按批⑨官方 harness 口径解析：官方 sweb.eval 镜像的 conda 环境
    （/opt/miniconda3/envs/testbed/bin/python）在就用它，不在就退回 PATH 上的
    python——不猜版本、不装东西、不激活 conda。

    **批⑰：卷面带官方跑测命令（`judge_test_cmd`）时**——工人 run_tests 的缺省
    跑测＝**同款官方命令**（容器内同款激活序：`source … && conda activate testbed`
    → `cd /testbed` → 命令原文）。查找顺序（固定、可查）：
      `[question.judge].judge_test_cmd` → `[question.env].judge_test_cmd`
      → `[question.env].test_cmd` → `[material].judge_test_cmd`（转换器落卷处）。
    **工人给了选择器**时：官方命令是 **pytest 形** → 在命令上追加 `-k <选择器>`；
    **非 pytest 形**（django 的 runtests／sympy 的 bin/test）→ **忽略选择器**，
    照跑整条官方命令（这两家不是 pytest，硬塞 `-k` 会被当成用例名→跑错道）。

    **批⑲：`-k` 表达式先消毒**——工人传的是**完整节点路径**
    （真容 `astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305`），
    而 pytest 的 `-k` 只认**用例名关键词**（原样拼＝`155 deselected / 0 selected`，
    rc=5 跑测全空）。消毒口径见 `_sanitize_pytest_selector`：`::` 尾节 ＋ 去
    `[参数]` ＋ 去重 ＋ ` or ` 连接 ＋ **整体单个 shell 词**（`or` 漏成位置参数
    会被 pytest 当文件路径找：`file or directory not found: or`，rc=4）。

    **批⑲丙：卷面带官方环境前置（`judge_env_prelude`）时**——工人 run_tests 的缺省
    跑测命令整条＝`<前置> && <命令>`（前置自带激活序与 cd；容器内执行形就是
    `bash -lc "<前置> && <命令>"`）。查找顺序（固定、可查）：
      `[question.judge].judge_env_prelude` → `[question.env].judge_env_prelude`
      → `[material].judge_env_prelude`（转换器落卷处）。
    **前置只改前缀，不改命令本身**（`-k` 消毒逻辑照批⑲乙不动）。
    卷面**没带**前置 → 缺省式（**逐字节不变**）。

    **批㉕：conda 路径探测**——`conda` 布局给了就用它（激活序与 python 路径都
    按探到的根重写）；没给＝官方路径常量（与改前**逐字节相同**）。
    """
    judge = _qfield(question, "judge")
    env = _qfield(question, "env")
    material = _qfield(question, "material")
    activate = str((conda or {}).get("activate") or CONTAINER_CONDA_ACTIVATE)
    python = str((conda or {}).get("python") or CONTAINER_PYTHON)
    given = str(judge.get("judge_test_cmd") or env.get("judge_test_cmd")
                or env.get("test_cmd") or material.get("judge_test_cmd")
                or "").strip()
    prelude = str(judge.get(JUDGE_ENV_PRELUDE_KEY) or env.get(JUDGE_ENV_PRELUDE_KEY)
                  or material.get(JUDGE_ENV_PRELUDE_KEY) or "").strip()
    nodes = str(selector or "").strip()
    if given:
        command = given
        if nodes and is_pytest_command(command):
            # pytest 形：工人选择器走 `-k`（官方命令原样保留，只追加选择器）。
            # **批⑲：选择器先消毒**——工人传的是完整节点路径，pytest 的 `-k`
            # 只认用例名（原样拼＝`155 deselected / 0 selected`，rc=5 全空）。
            # 消毒后为空 → **不追加 `-k`**（照跑整条官方命令）。
            expr = _sanitize_pytest_selector(nodes)
            if expr:
                # 整个表达式是**单个 shell 词**（`or` 漏成位置参数＝pytest 报错
                # `file or directory not found: or`，rc=4 collected 0）。
                command = f"{command} -k {shlex.quote(expr)}"
        if prelude:
            # 批⑲丙：前置自带激活序与 cd → **不再另拼**激活段。
            return f"{prelude} && {command}"
        return (f"{activate} && cd {DOCKER_REPO_DIR} && {command}")
    if not nodes:
        nodes = " ".join(str(n) for n in (judge.get("fail_to_pass") or []))
    quoted = " ".join(shlex.quote(part) for part in nodes.split())
    fallback = (f'P={python}; [ -x "$P" ] || P="$(command -v python)"; '
                f'cd {DOCKER_REPO_DIR} && "$P" -m pytest {quoted} -x -q')
    if prelude:
        # 批⑲丙：卷面带前置 → 缺省命令整条＝`<前置> && <命令>`。
        return f"{prelude} && {fallback}"
    return fallback


def _sync_worker_changes(container: str, work_root: Path, base_commit: str) -> dict:
    """把工人当前的改动同步进活容器（逐文件 cp／删）。

    容器要看到的是「**工人折腾过的态**」：会话工作区（本地）里工人改了什么，
    容器里的 /testbed 就得是什么——否则工人跑测验的是没改过的旧码（假绿）。
    同步面＝工作区相对基线提交的改动（`git diff --name-only`，含新增与删除）。
    """
    work_root = Path(work_root)
    steps: list[dict] = []
    if not base_commit or not (work_root / ".git").is_dir():
        return {"synced": 0, "steps": steps}
    git = ["git", "-C", str(work_root)]
    try:
        subprocess.run(git + ["add", "-A", "-N"], capture_output=True, text=True,
                       timeout=120)
        proc = subprocess.run(git + ["diff", "--name-only", base_commit],
                              capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"synced": 0, "error": f"读不出工作区改动：{exc}", "steps": steps}
    if proc.returncode != 0:
        return {"synced": 0, "error": "读不出工作区改动（git diff 失败）", "steps": steps}
    paths = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    synced = 0
    for rel in paths:
        src = work_root / rel
        if src.is_file():
            cp = _docker_cli(["cp", str(src), f"{container}:{DOCKER_REPO_DIR}/{rel}"],
                             timeout=300)
            steps.append({"step": "sync_cp", "path": rel,
                          "returncode": cp["returncode"]})
            if cp["returncode"] == 0:
                synced += 1
        else:
            rm = _docker_exec(container, f"rm -f {DOCKER_REPO_DIR}/{rel}", timeout=120)
            steps.append({"step": "sync_rm", "path": rel,
                          "returncode": rm["returncode"]})
            if rm["returncode"] == 0:
                synced += 1
    return {"synced": synced, "paths": paths, "steps": steps}


def run_tests_in_container(container: str, work_root: Path, base_commit: str, *,
                           question, selector: str = "",
                           timeout: int | None = None) -> dict:
    """容器内跑测（remote-docker 形）：返回口径**照旧**。

    口径＝设备面那套：`passed`／`returncode`／`summary`（末 5 行）／
    `failure_excerpt`（同款截断＋同款空手回退：解析不出断言段 ⇒ 原始输出
    尾部——钥匙环修复批 2026-12-04 起容器路径与设备面 `_failure_excerpt_or_tail`
    同一套，另带 `collect_error` 结构化标记）／`stack_files`／`frames`／
    `output_sha`——**上层无感知**（除了「结果终于是真的了」）。

    **容器引用单一真源**（批⑯）：`container` 可以是**名字**，也可以是活容器
    **登记簿**（`{"container_name": …}`）——登记簿形态下，每次跑测都**现读**
    当前名字（改名收编后自动跟新，不会拿着旧 id／旧名喊话）。

    三条安全带：
      * 容器内执行超时（缺省 600s）＝该次 run_tests **如实败**（summary 注明
        「容器内超时」）——不假装跑过；
      * 活容器意外死亡（被外部拆了）＝**如实报错**，**不静默重建**（重建是开局的
        事；半路重建＝拿干净态冒充工人折腾过的态）；
      * 同步失败（工作区改动读不出）＝照样跑（跑的是上一次同步的态），读数如实记。
    """
    from sihruntime.canon import sha16
    from sihruntime.devices import (_COLLECT_ERROR_RE, _normalize_test_output,
                                    _failure_excerpt_or_tail, extract_frames,
                                    extract_stack_files)

    name = live_container_name(container)
    wall = int(timeout) if timeout else CONTAINER_TEST_TIMEOUT
    sync = _sync_worker_changes(name, Path(work_root), base_commit)
    # 批㉕：容器里 conda 装在哪**现探一次**（官方路径优先，其次 /opt/conda）——
    # 探不到＝官方路径（命令与改前逐字节相同）。探测缓存在 judge 面
    # （按容器名），同一容器只探一次。
    conda = judgemod.probe_container_conda(name)
    command = container_test_command(question, selector, conda=conda)
    res = _docker_exec(name, command, timeout=wall)
    raw = res.get("stdout") or ""
    err = res.get("stderr") or ""
    output = raw + err
    normalized = _normalize_test_output(output)
    tail = [ln for ln in normalized.strip().splitlines() if ln.strip()][-5:]
    timed_out = bool(res.get("timed_out"))
    if timed_out:
        # 逾时＝该次如实败（安全带）：不冒充跑过。摘录同款回退（见下）——
        # 超时截断的输出解析不出断言段时也要给原始尾部，不给空串。
        return {"passed": False, "returncode": -1,
                "acceptance_green": False,
                "summary": [f"容器内超时（>{wall}s）：{command}"],
                "failure_excerpt": _failure_excerpt_or_tail(output),
                "collect_error": bool(_COLLECT_ERROR_RE.search(output)),
                "stack_files": [], "frames": [],
                "output_sha": sha16(normalized)}
    returncode = int(res.get("returncode") or 0)
    if returncode != 0 and not tail:
        # 容器没了／exec 跑不起来——如实报（不静默重建）。
        tail = [f"容器内执行失败（退出码 {returncode}）："
                f"{(err or output).strip()[-300:]}"]
    passed = returncode == 0
    # 批㊻ 第①件：**验收面全绿标记**——「这次跑测覆盖了判卷面的验收节点没有」
    # ＋「这次跑测全过没有」。工人给了选择器（`-k`）＝只跑了子集＝**不能**说
    # 验收面全绿（照实标 False；引擎侧据此不误催交）。
    narrowed = bool(str(selector or "").strip())
    result = {
        "passed": passed,
        "acceptance_green": bool(passed and not narrowed),
        "returncode": returncode,
        "summary": tail,
        "stack_files": [] if passed else extract_stack_files(output,
                                                            Path(DOCKER_REPO_DIR)),
        "frames": [] if passed else extract_frames(output, Path(DOCKER_REPO_DIR)),
        "output_sha": sha16(normalized),
    }
    if not passed:
        # 容器侧与设备侧**同款回退**（钥匙环修复批 2026-12-04）：设备面 P1.4
        # 已把「断言段抽取器空手 ⇒ 回退原始输出尾部」落在本位
        # （`_failure_excerpt_or_tail`），容器路径漏吃——sqlfluff 四题批
        # 18 次 run_tests `failure_excerpt=""`（模型只见 pip／pytest 弃用警告
        # 盲修）。回退面照搬：收集错误／FAILED 行／usage 错都在输出尾部。
        # collect_error 结构化标记同款（rc∈{4,5} 或输出形制命中）；rc 单源
        # ＝本次 docker exec 的退出码（`returncode` 一个变量，不二算）。
        result["failure_excerpt"] = _failure_excerpt_or_tail(output)
        result["collect_error"] = bool(returncode in (4, 5)
                                       or _COLLECT_ERROR_RE.search(output))
    return result


@contextlib.contextmanager
def container_run_tests_device(container: str, base_commit: str, question):
    """会话期间把 **run_tests 设备**换成容器形（用完还原——runtime 面零改动）。

    换两处（都是运行时换绑、退出即还原，不改 runtime 任何文件）：
      * `sihruntime.devices.IMPL["run_tests"]`——工人（模型）调设备走这条；
      * `sihruntime.engine.device_run_tests`——闸面（nodes_pass 判据）跑测走这条。
    两条都换＝工人跑测与闸面判据**同一口径**（都是容器里的真结果）。

    **容器引用单一真源**（批⑯）：`container` 传**登记簿**（`{"container_name": …}`）
    时，每次跑测都现读当前名字——改名收编后不用改这里（也不会拿着旧名 exec）；
    传字符串就是老口径（名字固定）。
    """
    from sihruntime import devices as devicesmod
    from sihruntime import engine as enginemod

    original_impl = devicesmod.IMPL.get("run_tests")
    original_engine = getattr(enginemod, "device_run_tests", None)

    def _container_run_tests(root, *, no_cache=False, selector=None, excerpt=False):
        return run_tests_in_container(container, Path(root), base_commit,
                                      question=question, selector=str(selector or ""))

    def _container_run_tests_engine(root, *, no_cache=False, selector=None,
                                    excerpt=False):
        return _container_run_tests(root, no_cache=no_cache, selector=selector,
                                    excerpt=excerpt)

    devicesmod.IMPL["run_tests"] = _container_run_tests
    if original_engine is not None:
        enginemod.device_run_tests = _container_run_tests_engine
    try:
        yield
    finally:
        if original_impl is not None:
            devicesmod.IMPL["run_tests"] = original_impl
        if original_engine is not None:
            enginemod.device_run_tests = original_engine


# ══════════════════════════════════════════════════════════════════════
# 金标自验（selfcheck）——判卷器自己也被考
# ══════════════════════════════════════════════════════════════════════

def _copy_repo(repo: Path, dest: Path) -> None:
    # symlinks=True：保 symlink 不解引用——解引用会把 git 里记为 symlink 的
    # 夹具变成普通文件（typechange），副本干净门（git status --porcelain）就
    # 会拒判（pylint 测试树带 symlink 夹具，三题曾全因此误拒）。
    shutil.copytree(repo, dest, symlinks=True, ignore=shutil.ignore_patterns(
        "__pycache__", ".pytest_cache", "*.pyc"))


def _apply_gold(work: Path, question) -> dict:
    """把金标打进靶场：补丁件走 git apply；实现目录直接铺文件。"""
    material = dict(question.material or {})
    patch_rel = str(material.get("gold") or "")
    dir_rel = str(material.get("gold_dir") or "")
    if patch_rel:
        path = BENCH_DIR / patch_rel
        if not path.is_file():
            return {"applied": False, "error": f"金标件不在场：{path}"}
        return judgemod.apply_patch(work, path.read_text(encoding="utf-8"))
    if dir_rel:
        src = BENCH_DIR / dir_rel
        if not src.is_dir():
            return {"applied": False, "error": f"金标目录不在场：{src}"}
        for item in sorted(src.rglob("*")):
            if item.is_dir():
                continue
            rel = item.relative_to(src)
            out = work / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, out)
        return {"applied": True, "error": ""}
    return {"applied": False, "error": "题目没带金标（金标缺一即不可自验）"}


def _failed_honestly(result: dict) -> bool:
    """判卷结果是不是「真失败」——不是环境错误、不是收集错误。

    节点形：每个节点都报 failed（断言不过）才算；报 error（模块导不进来那类）
    是环境坏了，不算数——否则「环境坏掉」会被当成「题没做对」，自验就自欺了。
    命令形：只有退出码可看，判 fail 即算。
    """
    if result.get("verdict") != "fail":
        return False
    nodes = result.get("nodes")
    if nodes is None:
        return True
    return bool(nodes) and all(str(n.get("status")) == "failed" for n in nodes)


def _gold_rel_files(question) -> list[str]:
    """金标目录形态下的文件清单（仓根相对路径）——错补丁的破坏点候选。"""
    material = dict(question.material or {})
    dir_rel = str(material.get("gold_dir") or "")
    if not dir_rel:
        return []
    src = BENCH_DIR / dir_rel
    if not src.is_dir():
        return []
    return [str(item.relative_to(src)) for item in sorted(src.rglob("*"))
            if item.is_file()]


def selfcheck_one(bank, qid: str, *, allow_docker: bool = False) -> dict:
    """一题的金标双向自验：金标→过、无补丁→fail、错补丁→fail。

    远端容器形（remote-docker ＋ nodes_pass）：`allow_docker` 为真时走**容器
    双向对账**（真 SWE-bench 官方口径：金标→过、无补丁→红；依赖真 sweb.eval
    镜像与 docker 通路）；缺省跳过（本地无靶场可判，如实跳过）。
    """
    question = bank.question(qid)
    form = str(question.env.get("form") or "")
    gate = str(question.judge.get("gate") or "")
    if form != "local-venv":
        if allow_docker and form == "remote-docker" and gate == "nodes_pass":
            try:
                row = judgemod.judge_docker_selfcheck(question)
            except Exception as exc:                  # noqa: BLE001——如实记，不糊
                return {"id": qid, "verdict": "error", "gold_pass": None,
                        "nopatch_fail": None, "wrongpatch_fail": None,
                        "reason": f"{type(exc).__name__}: {exc}"}
            return {"id": qid, "verdict": row["verdict"],
                    "gold_pass": row["gold_pass"],
                    "nopatch_fail": row["nopatch_fail"],
                    "wrongpatch_fail": None,
                    "reason": "容器双向对账（金标→过、无补丁→红）",
                    "gold": row["gold"], "nopatch": row["nopatch"]}
        return {"id": qid, "verdict": "skipped", "gold_pass": None,
                "nopatch_fail": None, "wrongpatch_fail": None,
                "reason": f"远端靶场（{form}）：本地无靶场可判，如实跳过"}
    target = range_dir(qid)
    repo = target / "repo"
    if not repo.is_dir():
        # 靶场没备（local-venv 是 clone 出来的仓；file:// 本地件是拷贝出来的目录）
        return {"id": qid, "verdict": "env_missing", "gold_pass": None,
                "nopatch_fail": None, "wrongpatch_fail": None,
                "reason": "靶场未备（先跑 `sih bench prepare`）"}
    venv_python = str(_venv_python(target / "venv"))
    python = venv_python if Path(venv_python).is_file() else sys.executable

    with tempfile.TemporaryDirectory(prefix="bench-selfcheck-") as td:
        tmp = Path(td)
        # ① 无补丁 → 必 fail
        work = tmp / "nopatch"
        _copy_repo(repo, work)
        # 与判卷同款副本干净门（_judge_model_patch 抄补丁前查同一道）：判卷遇
        # 副本脏会拒判（rejected），自验不得比判卷宽松——只脏 git 元数据、不脏
        # 内容的污染（symlink 解引用成 typechange）判据照跑全绿，不装这道门就
        # 会「自验绿而判卷拒」（三臂同一复制函数同一源，一门管三臂）。
        copy_dirty = _git_porcelain(work)
        if copy_dirty:
            first = copy_dirty.splitlines()[0][:120]
            return {"id": qid, "verdict": "fail", "gold_pass": None,
                    "nopatch_fail": None, "wrongpatch_fail": None,
                    "reason": f"判卷副本污染：副本工作树不干净（{first}）"}
        nopatch = judgemod.judge(question, work, python=python)

        # ② 金标 → 必 pass
        work = tmp / "gold"
        _copy_repo(repo, work)
        applied = _apply_gold(work, question)
        gold = judgemod.judge(question, work, python=python)

        # ③ 错补丁 → 必 fail（金标 ＋ 一处语义破坏；破坏点逐个试，必有一条让判卷红）
        work = tmp / "wrong"
        _copy_repo(repo, work)
        applied_wrong = _apply_gold(work, question)
        patch_text = ""
        patch_rel = str((question.material or {}).get("gold") or "")
        if patch_rel:
            patch_text = (BENCH_DIR / patch_rel).read_text(encoding="utf-8")
        gold_rel_files = _gold_rel_files(question)
        break_points = judgemod.wrong_patch_candidates(work, patch_text, gold_rel_files)
        wrong = None
        broken_at = ""
        for rel in break_points:
            diff = judgemod.semantic_break_diff(work / rel, rel)
            if not diff:
                continue
            judgemod.apply_patch(work, diff)
            wrong = judgemod.judge(question, work, python=python)
            if wrong["verdict"] == "fail":
                broken_at = rel
                break
        if wrong is None:
            wrong = judgemod.judge(question, work, python=python)

    nopatch_fail = _failed_honestly(nopatch)
    gold_pass = gold["verdict"] == "pass" and all(
        str(n.get("status")) == "passed" for n in (gold.get("nodes") or []))
    wrongpatch_fail = wrong["verdict"] == "fail"
    verdict = "pass" if (nopatch_fail and gold_pass and wrongpatch_fail) else "fail"
    return {"id": qid, "verdict": verdict, "gold_pass": gold_pass,
            "nopatch_fail": nopatch_fail, "wrongpatch_fail": wrongpatch_fail,
            "gold_applied": applied["applied"], "wrong_applied": applied_wrong["applied"],
            "broken_at": broken_at,
            "gold": gold, "nopatch": nopatch, "wrong": wrong}


def selfcheck(bank, *, ids: list[str] | None = None) -> dict:
    """全库金标自验（常驻考卷）：逐题双向，出汇总。

    显式点名（ids 非空）时，远端容器形的题走**容器双向对账**（真 SWE-bench
    口径）；全库扫（ids 为空）时远端形照旧跳过（不偷偷起一串容器）。
    """
    targets = ids or [q.id for q in bank.questions]
    rows = []
    for qid in targets:
        try:
            rows.append(selfcheck_one(bank, qid, allow_docker=bool(ids)))
        except Exception as exc:                      # noqa: BLE001——逐题兜住，别让一题炸掉整批
            rows.append({"id": qid, "verdict": "error", "reason": f"{type(exc).__name__}: {exc}"})
    checked = [r for r in rows if r["verdict"] in ("pass", "fail")]
    skipped = [r for r in rows if r["verdict"] in ("skipped", "env_missing")]
    return {"total": len(rows), "passed": sum(1 for r in checked if r["verdict"] == "pass"),
            "failed": sum(1 for r in checked if r["verdict"] == "fail"),
            "skipped": len(skipped), "rows": rows}


# ══════════════════════════════════════════════════════════════════════
# 跑批（run）——本批只做 dry-run 档
# ══════════════════════════════════════════════════════════════════════

def _bench_hypothesis_params() -> dict:
    """题库侧的假设参数**现读**（`core/law/intent-chain-params.toml` [hypothesis] 段）。

    κ 两值＋状态词两枚一律现读法源件——本件借 runtime 侧那一份读法
    （`sihruntime.workorder.hypothesis_params`，零 import 各持同式），**不私设第二套**。
    缺件／缺段／缺键／坏有理串／κ 越承诺域／状态词空或同词＝`BankError`
    （fail-closed 拒跑，不许硬编码兜底——批 88b：bench 不得再硬编 κ/认准态）。
    """
    try:
        return womod.hypothesis_params()
    except womod.WorkorderError as exc:
        raise bankmod.BankError(f"假设参数件不合口径（fail-closed 拒跑）：{exc}") from exc


def _bench_intent_events(path: Path, hypothesis: str) -> None:
    """题库自用的意图事件账：登记一条「来源假设已认准」事件（哈希链自洽）。

    工单面的开工判据（AGT-17）要来源假设在认准态；题库自己开的假设登记在自己
    的账上（`SIH_INTENT_EVENTS` 覆盖账位），不碰法源账。

    κ 与状态词**现读**法源件 [hypothesis] 段（批 88b）：认准态＝`state_confirmed`、
    κ＝`kappa_confirmed`（**精确有理串照写**——浮点只在包线封口点转，见
    `_workorder_envelope`；不得用浮点反写意图账）。
    """
    params = _bench_hypothesis_params()
    payload = {"h": hypothesis, "kappa": str(params["kappa_confirmed"]),
               "state": str(params["state_confirmed"])}
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(("0" * 16 + "|intent.hypothesis.transitioned|" + body)
                             .encode("utf-8")).hexdigest()[:16]
    event = {"type": "intent.hypothesis.transitioned", "payload": payload,
             "prev": "0" * 16, "hash": digest}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")


def _workorder_envelope(bank, question) -> dict:
    """题面编译成工单包线（accept_cmds 取判据的验收命令）。

    `kappa_at_seal` **现读**法源件 [hypothesis].kappa_confirmed（批 88b）：精确有理串
    → float 的转换**只在这里**（包线封口点）发生一次；意图账里留的是有理串本体。
    参数件缺件/缺段/缺键/坏值＝fail-closed 拒跑（见 `_bench_hypothesis_params`）。
    """
    material = engine_material(question)
    policy = womod.load_policy()
    params = _bench_hypothesis_params()
    kappa_text = str(params["kappa_confirmed"])
    try:
        kappa_seal = float(Fraction(kappa_text))
    except (ValueError, ZeroDivisionError) as exc:
        raise bankmod.BankError(
            f"假设参数件 kappa_confirmed 不是有理数串（fail-closed）：{kappa_text!r}") from exc
    provenance = policy["provenance"]
    marker = str(policy["provenance"][0])
    for value in ("compiled",):
        if value in provenance:
            marker = value
            break
    # P0-4 收口（law/p0-task-validity）：封口强制面——bench 的新封口也必须带覆盖表
    # ＋逐条 covers＋钉现行法版。题面 spec 的机械形＝判卷命令集本身（fail_to_pass
    # 考题的判过要求），故子句表按「一条命令一子句」机械编译，子句正文＝该命令的
    # 判过要求——不是编造语义，是把题面已有的验收契约填进覆盖表。
    tv = womod.task_validity(policy)
    rows = [{"cmd": cmd, "provenance": marker} for cmd in material["accept_cmds"]]
    if tv:
        for i, row in enumerate(rows, 1):
            row[tv["covers_field"]] = [f"Q{i}"]
    envelope = {
        "source_hyp": f"bench:{question.id}",
        "kappa_at_seal": kappa_seal,
        "accept_cmds": rows,
        "output_schema": material["gate"],
    }
    if tv and rows:
        envelope[tv["clauses_field"]] = [
            {tv["clause_id_field"]: f"Q{i}",
             "text": f"题 {question.id} 验收命令 {i} 判过"}
            for i in range(1, len(rows) + 1)]
    if tv:
        envelope["policy_fp"] = policy["policy_version"]
    envelope["sealed_hash"] = womod.envelope_sha16(envelope)
    return envelope


@contextlib.contextmanager
def _env_patch(**values):
    """临时改环境变量（跑完复原）。"""
    old = {k: os.environ.get(k) for k in values}
    try:
        for k, v in values.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _bench_env(bank, question, material: dict, target: Path,
               scratch: Path, retry_notice: str = "") -> tuple[dict, dict | None]:
    """跑批的环境面（工单包线／豁免名单／测试选择器／解释器）——两档共用。

    干跑档的 scratch 是临时目录；真模型档的 scratch 是会话根（持久，可回放）。
    返回 (环境变量, 工单包线或 None)。

    `retry_notice`（批⑳丙）：打回的旧文本通知（本批进了任务文的那串）。白名单
    侧**两条**都登记：带通知的那条（非 ctx 面逐字节照旧）与摘掉通知的那条（ctx 面
    引擎把通知摘了、改由 verify-result 段承载）——两面各命中自己那条，不被
    AGT-17 fail-closed 卡在开工前。
    """
    # 验收契约入任务文（考场移植批随修 2026-11-17）：fail_to_pass 节点清单＋
    # 考题源码点名（写码前必读；10 题确定性失败验尸：双模型都改对文件、死于没读
    # 考题就写）。先追加后登记——AGT-17 白名单哈希与 create 任务文同源。
    nodes = str(material.get("selector") or "")
    if nodes:
        files = sorted({n.split("::")[0] for n in nodes.split()})
        material["task"] += ("\n【验收契约（写码前必读）】本单 fail_to_pass 考题如下（源码就在"
                             "本仓库，先读考题再写码；判卷只认这些节点的通过与否）：\n"
                             + "\n".join("· " + n for n in nodes.split())
                             + "\n考题文件：" + "、".join(files))
    envelope = None
    env_values: dict = {}
    # P0-1（审批认证）：无人考场代签也要带可验证认证——给本跑批装一把
    # `exam-ops` 的临时钥匙（写 scratch 旁的临时文件，0600，不入 git）。
    # 环境变量在整个跑批窗口内在位（代签与审计验签都要它）。
    try:
        from sihruntime import approval_auth as _approvalauth
        _keys = Path(scratch).parent / "bench-approval-keys.toml"
        if not _keys.exists():
            _approvalauth.new_key("exam-ops", kid="exam-ops",
                                  keyring_path=_keys)
        env_values[_approvalauth.keyring_env()] = str(_keys)
    except Exception as exc:  # noqa: BLE001 — 装不上钥匙＝代签走不通（fail-closed）
        # 装环失败**可见**（钥匙环修复 2026-12-04）：修前实锤——`path=` 参数名
        # 错（现签名是 `keyring_path=`）引发 TypeError，被本 except 静默吞成
        # 「正常」→ 钥匙环从未装上 → `_grant_commit_approval` 的无人代签
        # （sign_pending 找不到 exam-ops 的钥匙）整批走不通 → git_commit 人签
        # 闸如实挂 pending（matplotlib-29411 两局实锤）。fail-closed **不放宽**
        # （环境变量照旧不设＝谁签都不算），但失败必须留痕：stderr 醒目行，
        # 不许再吞成「正常」。
        print(f"【钥匙环装配失败】exam-ops 代签钥匙没装上（{exc!r}）——"
              "fail-closed：无人代签走不通，提交闸将如实挂起",
              file=sys.stderr, flush=True)
    if material["accept_cmds"]:
        envelope = _workorder_envelope(bank, question)
        events = scratch / "intent-events.ndjson"
        _bench_intent_events(events, envelope["source_hyp"])
        env_values["SIH_INTENT_EVENTS"] = str(events)
    else:
        # 修复流：旧 str 任务要进白名单（AGT-17 豁免面），题库的题面自登记。
        wl = scratch / "legacy-whitelist.toml"
        from sihruntime.canon import sha16
        entries = [(sha16(material["task"]),
                    "题库自命题面（bench 自登记豁免）")]
        if retry_notice:
            # 批⑳丙：ctx 面引擎把那段通知摘了（证据走 verify-result 段）——摘掉
            # 之后的任务文另登记一条（两面各命中自己那条）。
            stripped = material["task"].replace("\n" + str(retry_notice), "", 1)
            if stripped != material["task"]:
                entries.append((sha16(stripped),
                                "题库自命题面（ctx 面摘掉打回通知后）"))
        wl.write_text(
            "".join(f'[[legacy]]\ntask_sha16 = "{h}"\nwhy = "{why}"\n'
                    'signed_by = "bench"\n' for h, why in entries),
            encoding="utf-8")
        env_values["SIH_WO_LEGACY_WHITELIST"] = str(wl)
    if material["selector"]:
        env_values["SIH_TEST_SELECTOR"] = material["selector"]
        venv_python = _venv_python(target / "venv")
        env_values["SIH_TEST_PYTHON"] = (str(venv_python)
                                         if venv_python.is_file() else sys.executable)
    return env_values, envelope


def run_dry(bank, qid: str, *, provider: str = "", plan: str | None = None) -> dict:
    """dry-run 档：不调模型，验证管线接到「模型缺席如实回退」即算通。

    真模型档留接口：把 `provider` 传成册子里的供应商名即可（模型缺席时如实
    报 model_absent，不硬凑、不冒充过）。

    批 84：`plan`＝显式单次运行声明（None＝没声明）；声明形态不合／计划不在册
    ＝拒跑（如实回执），**不回退缺省计划**。
    """
    question = bank.question(qid)
    material = engine_material(question)
    task_class = task_class_of(bank, question)
    try:
        plan_id = resolve_plan(bank, question, explicit=plan)
    except bankmod.BankError as exc:
        return {"id": qid, "status": "rejected", "verdict": "rejected",
                "abort_kind": "crash", "model_calls": 0, "tokens": 0,
                "task_class": task_class, "gate": material["gate"],
                "selector": material["selector"], "session": "",
                "reason": f"计划声明不合：{exc}"}
    target = range_dir(qid)
    repo = target / "repo"

    with tempfile.TemporaryDirectory(prefix="bench-run-") as td:
        tmp = Path(td)
        source = repo if repo.is_dir() else (tmp / "source")
        if not source.is_dir():
            source.mkdir(parents=True, exist_ok=True)
            (source / "README.md").write_text(
                f"# {question.id}\n\n靶场未备（dry-run 用最小工作区顶替）。\n",
                encoding="utf-8")
        env_values, envelope = _bench_env(bank, question, material, target, tmp)

        missing_provider = provider or "bench-absent-provider"
        with _env_patch(**env_values):
            eng = Engine(tmp / "sessions", task_class=task_class,
                         provider_override=missing_provider)
            sid = ""
            try:
                sid = eng.create(material["task"], source=source,
                                 max_steps=1, task_class=task_class,
                                 plan_id=plan_id or None,
                                 workorder=envelope)
            except ProviderError as exc:
                # 模型端口缺席：如实回退（不硬凑、不冒充过），零 token。
                return {"id": qid, "status": "model_absent",
                        "reason": f"模型缺席：{exc}", "model_calls": 0, "tokens": 0,
                        "task_class": task_class, "gate": material["gate"],
                        "selector": material["selector"], "session": sid,
                        "workorder": envelope, "accept_cmds": material["accept_cmds"],
                        "workorder_valid": _workorder_valid(envelope)}
            except Exception as exc:                  # noqa: BLE001——如实记，不糊
                # create 阶段崩了＝坏收场：死因 crash（死因分家记账——干跑档不落
                # 成绩行，只在回执里说清崩在哪）。
                return {"id": qid, "status": "rejected",
                        "reason": f"{type(exc).__name__}: {exc}",
                        "verdict": "rejected", "abort_kind": "crash",
                        "model_calls": 0, "tokens": 0, "task_class": task_class,
                        "workorder": envelope}
            # 再走一步：此时要模型了——缺席即如实回退（不硬凑）
            reason = ""
            status = "model_absent"
            try:
                eng.advance(sid, max_steps=1)
                status = "completed"
                reason = "干跑档：模型面未缺席（本批不调模型）"
            except ProviderError as exc:
                reason = f"模型缺席：{exc}"
            except Exception as exc:                  # noqa: BLE001
                reason = f"{type(exc).__name__}: {exc}"
            model_events, tokens = _session_usage(tmp / "sessions")
            return {"id": qid, "status": status, "reason": reason,
                    "model_calls": model_events, "tokens": tokens,
                    "task_class": task_class, "gate": material["gate"],
                    "selector": material["selector"], "session": sid,
                    "workorder": envelope,
                    "accept_cmds": material["accept_cmds"],
                    "workorder_valid": _workorder_valid(envelope)}


# ══════════════════════════════════════════════════════════════════════
# 真模型档（run --provider）——推进到底＋会话持久＋独立判卷＋成绩落账
# ══════════════════════════════════════════════════════════════════════

def _session_usage_split(session_dir: Path) -> tuple[int, int, int]:
    """会话账的读数：模型轮数／token 入／token 出（现读账本，不猜）。

    轮数＝账上 model.requested 的条数（每条＝一轮模型请求）——与运行时「轮」
    的口径一致；token 入取 model.requested 的 input_tokens，出取 model.responded
    的 tokens。
    """
    calls = tokens_in = tokens_out = 0
    ledger = Path(session_dir) / "ledger.ndjson"
    if not ledger.is_file():
        return calls, tokens_in, tokens_out
    for line in ledger.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = str(event.get("type") or "")
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        if kind == "model.requested":
            calls += 1
            tokens_in += int(payload.get("input_tokens") or 0)
        elif kind == "model.responded":
            tokens_out += int(payload.get("tokens")
                              or payload.get("output_tokens") or 0)
    return calls, tokens_in, tokens_out


def _git_porcelain(repo: Path) -> str:
    """靶场工作树的不干净处（git status --porcelain；空串＝干净）。"""
    repo = Path(repo)
    if not (repo / ".git").is_dir():
        return ""
    try:
        proc = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return ""
    return (proc.stdout or "").strip()


def _session_patch(work: Path, base_commit: str) -> tuple[str, str]:
    """从会话工作区抽补丁（git diff <起点>）——模型交出来的那一份。

    未跟踪的新文件用 `git add -N` 带进 diff（只登记路径、不暂存内容）——否则
    「新建文件」这类改动会凭空消失。返回 (补丁文本, 错误原因)。
    """
    work = Path(work)
    if not (work / ".git").is_dir():
        return "", "会话工作区不是 git 仓（抽不出补丁）"
    git = ["git", "-C", str(work)]
    try:
        subprocess.run(git + ["add", "-A", "-N"], capture_output=True, text=True,
                       timeout=120)
        argv = git + ["diff", base_commit] if base_commit else git + ["diff", "HEAD"]
        argv += _probe_exclude_specs()
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return "", f"抽补丁失败：{exc}"
    if proc.returncode != 0:
        detail = ((proc.stdout or "") + (proc.stderr or "")).strip()[-300:]
        return "", f"抽补丁失败：{detail}"
    return proc.stdout, ""


# ══════════════════════════════════════════════════════════════════════
# 探针剥离（批81）——补丁生成面自动剔除探针目录
# ══════════════════════════════════════════════════════════════════════
#
# 红线「判卷零接触」的**机械面**：探针是模型的**检验面**，不是**验收面**——它
# 压根不该进交卷的补丁（进了＝判卷侧会看见模型自己写的验收集＝污染判卷）。
#
# 剥离判据**现读探活册 [probe_channel].dir**（与设备面写探针的落点判据**同一份**
# ——一处判据两处用，零私设）。段缺＝探针通道休眠＝**不剥离**（补丁逐字节不变）。
#
# 剥离走 **git pathspec exclude**（`':(exclude)<dir>'`）——在 git 层就剔除，
# 探针文件**连 diff 都不进**（不是「进了再删」：那会在文本层留痕、也会在二进制
# 补丁面上出错）。机械证明＝补丁文本里零探针路径（逐字节可核）。

def _probe_exclude_specs() -> list[str]:
    """探针目录的 git pathspec 排除式（现读法册；段缺／未启用⇒空表＝不剥离）。"""
    try:
        from sihruntime import liveness  # noqa: PLC0415——惰性 import（bench 独立部署面）
        name = str(liveness.probe_dir() or "")
    except Exception:                                   # noqa: BLE001——读不出＝不剥离
        return []
    if not name:
        return []
    return [f":(exclude){name}/", f":(exclude){name}"]


# ══════════════════════════════════════════════════════════════════════
# 终局 diff 抽取——remote-docker 形按**基底 head**抽（批⑭）
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-19 真基准烟考实证：astropy-13033、django-10973 两题死于
# 「补丁打不上」）：工人**中途 commit 过**会话工作区（fix_bug 流程含
# git_commit 工牌），终局 diff 若按**当前 HEAD** 抽，就只剩最后一次提交后
# 的增量——判卷容器停在**题目基底**上 `git apply`，增量打不上（patch
# failed: <文件>:<行>）。
#
# 口径：diff 的基线＝**会话工作区在抽取时那一版的基底 head**（工作区信息
# 里记着的 workspace.head／等价的抽取时首提交），**不是当前 HEAD**。抽法：
#   `git add -A`（未跟踪新文件也纳入）→ `git diff --cached <基线 head>`
#   → 还原暂存区（工作树一字不动）。
#
# 工人中途 commit 过也不怕：diff 相对**基线**抽，覆盖「基底→终态」全量
# （含已提交的那部分）。工人没 commit 过时，产出与老口径**逐字节一致**
# （`git add -A` ＋ `git diff --cached` 与 `git add -A -N` ＋ `git diff`
# 同基线同结果——实测核过）。
#
# local-venv 形照旧：老口径（`_session_patch`）一字不改（逐字节不变）。


def _git_read(repo: Path, argv: list[str], timeout: int = 120) -> tuple[int, str]:
    """跑一条只读 git 命令（返回码＋输出；不抛——上层按读数如实判）。"""
    try:
        proc = subprocess.run(["git", "-C", str(repo), *argv],
                              capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, str(exc)
    return int(proc.returncode), (proc.stdout or "") + (proc.stderr or "")


#: 跑批层「打回累积」提交的主题前缀（**唯一**认自家累积提交的地方——
#: 判卷停靠点＝累积链的起点＝最早那枚累积提交的父提交）。
_ACCUM_SUBJECT = "bench 打回累积"


def judge_dock_base(repo: Path) -> str:
    """**判卷停靠点**（judge dock base）——判卷容器停靠的那个基底提交。

    remote-docker 形：判卷容器从**镜像**起（原始基底），而跑批层把上局补丁
    **提交**进靶场仓（打回累积）⇒ 会话工作区的 diff 基准若跟着会话基底走，
    抽出来的就是「相对**含补丁**基底的增量」＝**空增量**（smoke12 1427 实锤：
    续局抽不到补丁 → 到点收空卷 → fail）。

    停靠点＝**累积链的起点**：最早那枚「bench 打回累积」提交的父提交（跨跑批
    也对——上一趟跑批累积的提交同样带这个主题）；**没有**累积提交时＝仓当前
    HEAD（未累积的原始基底）。**零新增阈值**：只认自家那一枚提交的主题。
    """
    work = Path(repo)
    rc, out = _git_read(work, ["log", "--reverse", "--format=%H%x09%s"])
    if rc == 0:
        for line in out.splitlines():
            parts = line.split("\t", 1)
            if len(parts) == 2 and parts[1].startswith(_ACCUM_SUBJECT):
                rc2, parent = _git_read(work, ["rev-parse", "--verify",
                                               f"{parts[0]}^"])
                if rc2 == 0:
                    head = parent.strip().splitlines()
                    if head:
                        return head[0].strip()
    rc3, head = _git_read(work, ["rev-parse", "HEAD"])
    if rc3 == 0:
        lines = head.strip().splitlines()
        if lines:
            return lines[0].strip()
    return ""


def _resolve_baseline_head(work: Path, recorded_head: str = "",
                           base_commit: str = "") -> tuple[str, str]:
    """解出**抽 diff 的基线 head**（remote-docker 形）。

    基线＝会话工作区**抽取时**那一版的基底提交——**不是当前 HEAD**（工人中
    途 commit 过时，按 HEAD 抽只剩最后一次提交后的增量；判卷容器停在题目基
    底上，增量打不上）。

    三级取法（批61 件7 修补序——**以 base_commit 为准**，照批64 实锤裁定）：
      一 **会话开档 base_commit**（解得出提交就用）——题目基底是判卷容器的
        停靠点，diff 相对它抽才与判卷同基。**批64 污染实锤**：v1 撞名崩溃残场
        把「镜像 .git 的 2013 初始提交」写进了 workspace.head——旧序第一级
        「记录头 resolve 得了就用」让污染头压过真实基底 → 幻影 82 文件 diff
        → R7 误拒。记录头与 base_commit **不一致时以 base_commit 为准并在
        why 里留告警**（漂移可见非静默）；
      二 **记录的基底 head**（workspace.head）——base_commit 缺席或解不出时
        的降级项（why 注明「告警降级」）；
      三 **等价的抽取时首提交**（`git rev-list --reverse --max-parents=0
        HEAD`）——基线是 `git init` ＋ 全量首提交造出来的，是仓里唯一没有
        父的提交；工人往上提交动不了它。

    三级都取不到 → ("", 原因)：上层**回落老口径并落账**（不猜）。
    """
    work = Path(work)
    base = str(base_commit or "").strip()
    recorded = str(recorded_head or "").strip()
    base_ok = False
    if base:
        rc, _ = _git_read(work, ["rev-parse", "--verify", f"{base}^{{commit}}"])
        base_ok = rc == 0
    if base_ok:
        why = "会话开档 base_commit（批61 件7：以任务基底为准）"
        if recorded and recorded != base:
            rc2, _ = _git_read(work,
                               ["rev-parse", "--verify", f"{recorded}^{{commit}}"])
            if rc2 == 0:
                why += (f"（告警：记录头 {recorded[:12]} 与任务基底不一致——"
                        "按批64 污染实锤以 base_commit 为准）")
        return base, why
    for head, why in ((recorded,
                       "记录的基底 head（workspace.head）——告警降级"
                       "（base_commit 缺席或解不出，批61 件7 降级序）"),):
        if not head:
            continue
        rc, _ = _git_read(work, ["rev-parse", "--verify", f"{head}^{{commit}}"])
        if rc == 0:
            return head, why
    rc, out = _git_read(work, ["rev-list", "--reverse", "--max-parents=0", "HEAD"])
    if rc == 0:
        root = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
        if root:
            return root, "等价的抽取时首提交（仓里唯一无父提交）"
    return "", "取不到基底 head（base_commit／记录头／首提交三级皆无）"


def _index_snapshot(work: Path) -> tuple[Path | None, bytes | None]:
    """暂存区快照（索引文件的字节；取不到就如实说没有）。"""
    rc, out = _git_read(work, ["rev-parse", "--git-path", "index"])
    if rc != 0:
        return None, None
    path = Path(out.strip())
    if not path.is_absolute():
        path = Path(work) / path
    try:
        return path, path.read_bytes()
    except OSError:
        return path, None


def _restore_index(work: Path, snapshot: tuple[Path | None, bytes | None]) -> None:
    """还原暂存区（抽 diff 是瞬时操作，收尾必须还原——工作树一字不动）。

    有索引快照就**按字节还原**（连工人自己暂存过的东西也原样留着）；没有
    快照才退 `git reset`（清暂存区，不碰工作树）。
    """
    path, blob = snapshot
    if path is not None and blob is not None:
        try:
            path.write_bytes(blob)
            return
        except OSError:
            pass
    _run(["git", "reset", "-q"], cwd=Path(work), timeout=300)


def _session_patch_from_baseline(work: Path, recorded_head: str = "",
                                 base_commit: str = "") -> tuple[str, str, dict]:
    """从会话工作区按**基底 head**抽终局 diff（remote-docker 形）。

    抽法（只读观测＋暂存区瞬时操作，收尾还原）：
      `git add -A`（未跟踪新文件也纳入）→ `git diff --cached <基线 head>`
      → 还原暂存区（索引文件按字节还原；没有快照就 `git reset`）——工作树
      一字不动。

    工人中途 commit 过也不怕：diff 相对**基线**抽，覆盖「基底→终态」全量
    （含已提交的那部分）。

    基线 head 取不到（或抽的过程中 git 报错）→ **回落老口径**（`_session_patch`）
    并在留痕里点名（落账，不猜）。

    返回 (补丁文本, 错误原因, 基线口径留痕)。
    """
    work = Path(work)
    info: dict = {"mode": "", "head": "", "why": ""}
    if not (work / ".git").is_dir():
        return "", "会话工作区不是 git 仓（抽不出补丁）", info

    head, why = _resolve_baseline_head(work, recorded_head, base_commit)
    if not head:
        patch, err = _session_patch(work, base_commit)
        info.update({"mode": "fallback", "head": "", "why": why})
        return patch, err, info

    snapshot = _index_snapshot(work)
    added = _run(["git", "add", "-A"], cwd=work, timeout=1800)
    if added["returncode"] != 0:
        _restore_index(work, snapshot)
        patch, err = _session_patch(work, base_commit)
        info.update({"mode": "fallback", "head": head,
                     "why": f"暂存全量失败（{added['output'].strip()[-200:]}）"})
        return patch, err, info
    try:
        argv = ["git", "-C", str(work), "diff", "--cached", head]
        argv += _probe_exclude_specs()          # 批81：探针目录不进补丁（判卷零接触）
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        _restore_index(work, snapshot)
        patch, err = _session_patch(work, base_commit)
        info.update({"mode": "fallback", "head": head, "why": f"抽补丁失败：{exc}"})
        return patch, err, info
    _restore_index(work, snapshot)
    if proc.returncode != 0:
        detail = ((proc.stdout or "") + (proc.stderr or "")).strip()[-300:]
        patch, err = _session_patch(work, base_commit)
        info.update({"mode": "fallback", "head": head,
                     "why": f"抽补丁失败：{detail}"})
        return patch, err, info
    info.update({"mode": "baseline_head", "head": head, "why": why})
    return proc.stdout, "", info


def _extract_session_patch(work: Path, base_commit: str, *, form: str = "",
                           recorded_head: str = "") -> tuple[str, str, dict]:
    """终局 diff 抽取（**按形制分叉**——一处分叉，两种口径各自不变）。

    remote-docker 形：基线＝**记录的基底 head**（workspace.head／等价的抽取
    时首提交），**不是当前 HEAD**——工人中途 commit 过时，按 HEAD 抽只剩最
    后一次提交后的增量，判卷容器停在题目基底上就打不上。

    local-venv 形：老口径（`_session_patch`）**逐字节不变**（一行没动）。

    返回 (补丁文本, 错误原因, 基线口径留痕)。
    """
    if str(form or "") == "remote-docker":
        return _session_patch_from_baseline(work, recorded_head=recorded_head,
                                             base_commit=base_commit)
    patch, err = _session_patch(work, base_commit)
    return patch, err, {"mode": "legacy", "head": "", "why": "local-venv 形老口径"}


def _judge_reason(out: dict) -> str:
    """判卷结果的一句话理由（节点形／命令形各一句）。"""
    reason = str(out.get("reason") or "")
    if reason:
        # 容器判卷自带理由（补丁打不上／哪个节点败）——先用它说人话。
        return reason
    nodes = out.get("nodes") or []
    if nodes:
        bad = [f"{n.get('node')}={n.get('status')}" for n in nodes
               if str(n.get("status")) != "passed"]
        return "节点全过" if not bad else "节点没过：" + "；".join(bad[:5])
    cmds = out.get("commands") or []
    if cmds:
        bad = [f"{c.get('cmd')}（退出码 {c.get('returncode')}）" for c in cmds
               if int(c.get("returncode") or 0) != 0]
        return "验收命令全过" if not bad else "验收命令没过：" + "；".join(bad[:3])
    return str(out.get("verdict") or "")


def _judge_model_patch(question, target: Path, patch_text: str,
                       patch_error: str,
                       session_id: str = "",
                       *, session_dir: str = "", ledger=None) -> tuple[str, str, dict, str | None]:
    """独立判卷：在**靶场的干净副本**上贴模型的补丁，跑本题判据。

    不信会话内部 verify——会话说「测试过了」不算数，判卷器自己在干净副本上
    跑一遍 fail_to_pass 节点（命令形题目跑验收命令）。
    返回 (verdict, reason, 判卷明细, 死因)。

    verdict 三态：pass／fail（题没做对）／rejected（副本污染，判不了）；
    死因：判不了的那一种＝copy_pollution（值住册子 [run].abort_kinds），其余 null。

    远端容器形（remote-docker ＋ nodes_pass）：**不抄本地副本**——补丁与测试
    补丁直接打进容器内 /testbed 判（真 SWE-bench 官方口径，见 bench/judge.py）。

    批㊷ R7：**应用补丁之前**过补丁锁（动了测试文件＝拦截）——拒用档位下**不把
    补丁打进容器**（本地副本路同款：补丁压根不贴），该题按「补丁不合规」计失败。
    """
    form = str((getattr(question, "env", None) or {}).get("form") or "")
    gate = str((getattr(question, "judge", None) or {}).get("gate") or "")
    cov = coverage_spec()
    if form == "remote-docker" and gate == "nodes_pass":
        if patch_error:
            return "fail", f"补丁抽不出：{patch_error}", \
                _cov_judged({}, cov, "patch_extract_error"), None
        if not patch_text.strip():
            return "fail", "空补丁：会话工作区相对起点无改动（模型没交东西）", \
                _cov_judged({}, cov, "empty_patch"), None
        # 批㊷ R7：应用补丁**之前**查补丁动了哪些文件（动了测试文件且档位＝
        # 拒用 → 拒用该补丁，不打进容器）。
        lock = patch_lock_gate(patch_text, question, ledger=ledger,
                               session_dir=session_dir)
        if lock.get("blocked"):
            return _patch_locked_verdict(lock)
        out = judgemod.judge_docker_nodes(question, patch_text=patch_text,
                                         session_id=session_id)
        verdict = "pass" if str(out.get("verdict")) == "pass" else "fail"
        return verdict, _judge_reason(out), _cov_judged(out, cov), None
    repo = target / "repo"
    if patch_error:
        return "fail", f"补丁抽不出：{patch_error}", \
            _cov_judged({}, cov, "patch_extract_error"), None
    if not patch_text.strip():
        return "fail", "空补丁：会话工作区相对起点无改动（模型没交东西）", \
            _cov_judged({}, cov, "empty_patch"), None
    # 批㊷ R7：本地副本路同款——应用补丁**之前**过锁（拒用档位下补丁压根不贴）。
    lock = patch_lock_gate(patch_text, question, ledger=ledger,
                           session_dir=session_dir)
    if lock.get("blocked"):
        return _patch_locked_verdict(lock)
    dirty = _git_porcelain(repo)
    if dirty:
        first = dirty.splitlines()[0][:120]
        return ("rejected", f"判卷副本污染：靶场工作树不干净（{first}）",
                _cov_judged({}, cov, "copy_pollution"), "copy_pollution")
    venv_python = _venv_python(target / "venv")
    python = str(venv_python) if venv_python.is_file() else sys.executable
    with tempfile.TemporaryDirectory(prefix="bench-judge-") as td:
        work = Path(td) / "judge"
        _copy_repo(repo, work)
        if _git_porcelain(work):
            return "rejected", "判卷副本污染：副本工作树不干净", \
                _cov_judged({}, cov, "copy_pollution"), "copy_pollution"
        applied = judgemod.apply_patch(work, patch_text)
        if not applied["applied"]:
            return "fail", f"补丁打不上：{applied['error']}", \
                _cov_judged({}, cov, "patch_apply_error"), None
        out = judgemod.judge(question, work, python=python)
    verdict = "pass" if str(out.get("verdict")) == "pass" else "fail"
    return verdict, _judge_reason(out), _cov_judged(out, cov), None


def _grant_commit_approval(eng, sid: str) -> bool:
    """无人考场的 commit 人签代批（捞分先例自动化，2026-11-17）。

    仅当账上同时有 ①gate.evaluated pass（修复已过验收节点）②最新一条
    approval.requested（git_commit packet）才代签放行；否则不动——如实挂起
    退场（空卷/未过验收的提交不冒充）。代签行 by=exam-ops＋reason 注明依据，
    账面与真人签分列（捞分先例：approve＋rescore 同流程）。"""
    import json as _json
    led = eng.session(sid).dir / "ledger.ndjson"
    if not led.is_file():
        return False
    aid = None
    gate_pass = False
    for line in open(led):
        try:
            e = _json.loads(line)
        except Exception:
            continue
        t = e.get("type", "")
        p = e.get("payload", {})
        if t == "gate.evaluated" and p.get("verdict") == "pass":
            gate_pass = True
        if t == "approval.requested":
            aid = p.get("approval_id")
    if not (gate_pass and aid):
        return False
    try:
        from sihruntime import approval_auth as _approvalauth
        eng.approve(sid, aid, by="exam-ops",
                    reason="无人考场代签：修复已过 nodes_pass 验收（账本 gate.evaluated=pass）",
                    auth=_approvalauth.sign_pending(
                        eng.session(sid).ledger, aid, "exam-ops"))
    except Exception:
        return False
    return True


def _filter_question_nodes(question, judge_nodes: list[str]):
    """判卷节点子集过滤（冻笔拆批局用）：浅拷贝题面，judge.fail_to_pass 收窄到
    本局子集——判卷机器照常跑，只是节点少了。其余字段原样（题面/任务文不动）。"""
    import dataclasses
    want = {str(n) for n in judge_nodes}
    if dataclasses.is_dataclass(question) and not isinstance(question, type):
        js = dict(getattr(question, "judge", None) or {})
        js["fail_to_pass"] = [str(n) for n in (js.get("fail_to_pass") or [])
                              if str(n) in want]
        return dataclasses.replace(question, judge=js)
    q = dict(question)
    js = dict(q.get("judge") or {})
    js["fail_to_pass"] = [str(n) for n in (js.get("fail_to_pass") or [])
                          if str(n) in want]
    q["judge"] = js
    return q


def run_real(bank, qid: str, **kwargs) -> dict:
    """真模型档（外壳）：会话终局**拆活容器**（批⑮）。

    内层（`_run_real_inner`）在 remote-docker 形开局建**会话活容器**（名字确定性
    含会话 id，照批⑨口径）；本外壳在会话终局——正常／异常／预算尽——把它拆掉
    （`docker rm --force`；照批⑨判卷容器的收尾纪律：异常路径也拆，不留野容器）。

    local-venv 形没有活容器 ⇒ 回执**逐字节不变**（不多一键）。
    """
    live: dict = {}
    out: dict = {}
    # 批㊷ G4：进程级 SIGTERM handler——收到 SIGTERM **落取消标记**（不是硬杀），
    # 各层循环头随后优雅中止（外壳 finally 照常拆容器）。
    install_cancel_handler()
    try:
        out = _run_real_inner(bank, qid, _live=live, **kwargs)
        return out
    finally:
        # 批⑯：登记簿＝活容器引用的**单一真源**（当前名字 ＋ 野容器原名）。
        # 收尾拆的是**当前名字**（改名收编后旧名已不存在）；另有野容器原名
        # （改名失败、另起容器那条路）也拆——不留野容器（照批⑨收尾纪律）。
        ref = str(live.get("container_name") or "")
        orphan = str(live.get("orphan_name") or "")
        if ref:
            torn = teardown_session_container(ref)
            live["teardown"] = torn
            if isinstance(out, dict):
                out["session_container_teardown"] = torn
        if orphan and orphan != ref:
            # 抽工作区那个容器没被收编（模型缺席／崩在开会话之前）——照样拆，
            # 不留野容器（照批⑨收尾纪律）。
            torn_open = teardown_session_container(orphan)
            live["teardown_opening"] = torn_open
            if isinstance(out, dict) and "session_container_teardown" not in out:
                out["session_container_teardown"] = torn_open


def _apply_intent_binding(base: dict, binding: dict) -> dict:
    """同会话绑定写进结果底座——**绑定非空才写**（旧会话不多空键）。

    批 88b 修正：原来是无条件写 `base["intent_binding"]`，于是**没有意图树的旧会话**
    （账上无 `intent.compiled`）也会平白多出一个空表键（`intent_binding: {}`）——
    旧路径不再逐字节不变。现在绑定为空（无封口**或**无编译）⇒**一个键都不加**；
    绑定非空才写进去（键的落位不变）。

    判据在读侧（`womod.intent_workorder_binding`）：空表＝无绑定，不猜、不跨会话重放。
    """
    if binding:
        base["intent_binding"] = binding
    return base


def _run_real_inner(bank, qid: str, *, provider: str, max_tokens: int | None = None,
                    ctx: bool | None = None,   # None＝随 ctx_default（考场开）；考题可显式钉
                    max_rounds: int | None = None, gate_bridges=None,
                    extra_task: str = "",
                    judge_nodes: list[str] | None = None,   # 拆批局用：None＝全节点照旧
                    reason_prefix: str = "",
                    retry_evidence: str = "",   # 批⑳丙：打回证据材料件路径（空＝无）
                    retry_notice: str = "",     # 批⑳丙：旧文本通知（非 ctx 面回退）
                    wall_budget_s: int | None = None,   # 批㊻ 第②件：每题墙钟预算
                    outer_wall_budget_s: int | None = None,  # 批83：外层 timeout 剩余预算
                    park_legacy: dict | None = None,   # 批61 件5：park 重开的上轮遗产
                    plan: str | None = None,   # 批 84：显式单次运行声明（None＝没声明）
                    _restart: bool = False,    # P0.3：传输重试开的局（重开局）
                    _live: dict | None = None) -> dict:   # 批⑯：活容器登记簿（单一真源）
    """真模型档：真跑——推进到底、会话持久、独立判卷、成绩落账。

    干跑档（不给 provider）走 `run_dry`，行为逐字节不变；这一档给 provider
    就真调模型。护栏（token／轮数）现读册子 [run]，命令行可显式给（给了就以
    命令行为准——人是最终那把尺子）。

    语义闸前置（语义闸 bench 首装批，2026-11-14）：考卷进引擎前先过全本地闸——
    闸不过（hold）＝拒跑如实记（不落成绩行）；过＝跑批照旧、闸行另落闸账
    （generated/bench/gate.ndjson，独立于成绩账）。只挂真模型档：干跑档输出被
    bench-law §四钉死逐字节不变（干跑是零模型管线自检，单题闸读数走
    `sih bench gate`）。gate_bridges＝测试注入假读数桥的面（真跑缺省 None＝本地桥）。

    `reason_prefix`（批 ⑦）：本局是**传输重试开的**时候给 reason 加一句前缀
    （如「传输重试1:」）——成绩行与回执同口径；**不加新字段**（成绩账字段闭集
    不扩），传输重试信息只走 reason 文本。缺省空串＝逐字节不变。

    `_restart`（bench 引擎修复批 P0.3）：本局是不是**传输重试开的**（与
    reason_prefix 同源，但判据用旗不用文本）。重开局死于确定性引擎故障
    （AGT-05／real——渲染政策缺项类）且零模型输出时：不判卷、不落成绩行、
    不 park——判卷只会复读上一局的旧补丁（四题批 9 行假成绩行的病根）。
    首发局（旗缺省 False）行为逐字节不变。
    """
    from . import semantic_gate as semgate        # 惰性 import：闸体顶层接线避环
    gate_row = semgate.gate_one(bank, qid, bridges=gate_bridges)
    question = bank.question(qid)
    if judge_nodes is not None:
        question = _filter_question_nodes(question, judge_nodes)
    material = engine_material(question)
    task_class = task_class_of(bank, question)
    guards = run_guards(bank)
    # token 账：命令行显式给了就以命令行为准（人是最终那把尺子）——**0 也是显式值**
    # （0＝不限制，2026-11-25 裁定），所以按「是不是 None」判，不按真假值判。
    limit_tokens = (int(max_tokens) if max_tokens is not None
                    else int(guards["max_tokens"]))
    # 轮数上限：显式给 0 ＝该档不设（批㉚）；缺省取册子现值（册子 0 ＝ 不设）。
    limit_rounds = (int(max_rounds) if max_rounds is not None
                    else int(guards["max_rounds"]))
    # 内层写作预算（法源册现读，册子只留指针）：0＝不设——收口由外层护栏独扛。
    override = writer_budget_override(bank)
    target = range_dir(qid)
    repo = target / "repo"
    started = time.monotonic()
    # 版本化时间线数据集（2026-12 裁定批）：本局两端的墙钟时戳与身份三件
    # （provider＝本局实参＝引擎实际用的供应商；model＝**实际生效值**——
    # `SIH_MODEL` env 优先、席卡回退、都没有＝null，2026-12 修不冒充）。
    ts_start = _now_ts()
    effective_model_name = effective_model(provider)
    # 批㊻ 第②件：每题墙钟预算（**跑批层配置**；缺省无值＝不设——引擎缺省不带
    # 任何墙钟数值）。到点＝**交卷**（不是 abort）：收当前补丁、走判卷、出
    # judged 终态。与显式取消（external_cancel）语义分开：显式取消＝叫停这一局。
    wall_budget = _wall_budget_s(bank, wall_budget_s)
    forced_submit = ""

    # 批51（墙钟饿死修复）：墙钟到点必须在**宏步骤内部**（下一个模型轮边界）
    # 也能被检查到。病根（SR 154 实战确诊 2026-11-26）：`eng.advance(max_steps=1)`
    # 是**宏步骤**——一次调用内部跑多个模型轮（实测 ADVANCE#2 ≥99 秒内含 8 轮）；
    # 墙钟检查若只住在宏步边界（runner.py 的工位层循环头），长会话整段饿死：
    # 三重探针（45/40/30 秒预算全不触发，会话 258/246/100+ 秒被外层杀）＋
    # 现场 6 车道 3.5 小时无一强制交卷——旗链是通的，检查点被饿死。
    # 本钩子**只做两件事**：读墙钟、请求交卷。判据与交卷口径全在跑批层
    # （引擎侧零墙钟语义、零缺省数值、零新取消类别——引擎只问「要不要交卷」）。
    def _wall_submit_request() -> dict | None:
        """墙钟到点 → 请求「现在交卷」（载荷＝引擎侧落的那条 `task.failed`）。

        缺省无预算（＝`wall_budget` 为 0）＝**不请求**（旧路径逐字节不变）。
        """
        if not wall_budget:
            return None
        if (time.monotonic() - started) < wall_budget:
            return None
        return {
            "rule": WALL_FORCE_RULE,
            "reason": (f"{WALL_FORCE_MARK}：到点强制交卷（墙钟 {int(wall_budget)} 秒）"
                       "——宏步骤内部（模型轮边界）检出：收当前补丁走判卷"),
            "reason_code": "real",
            "count_as_judged": True,
        }

    base = {"id": qid, "mode": "real", "provider": provider,
            "task_class": task_class, "gate": material["gate"],
            "selector": material["selector"],
            "accept_cmds": material["accept_cmds"],
            "limit_tokens": limit_tokens, "limit_rounds": limit_rounds,
            "inner_budget_override": override}
    def _pfx(text: str) -> str:
        """传输重试标记（批 ⑦）：只在前头加一句，原文一字不动——空前缀＝原值透传
        （逐字节不变，连非字符串都不改形）。"""
        return f"{reason_prefix}{text}" if reason_prefix else text

    def _wrap(status: str, reason: str, **extra) -> dict:
        row = {**base, "status": status, "reason": _pfx(reason),
               "terminal": extra.pop("terminal", ""),
               "session": extra.pop("session", ""),
               "session_dir": extra.pop("session_dir", ""),
               "rounds": extra.pop("rounds", 0),
               "model_calls": extra.pop("model_calls", 0),
               "tokens": extra.pop("tokens", 0),
               "tokens_in": extra.pop("tokens_in", 0),
               "tokens_out": extra.pop("tokens_out", 0),
               "wall_seconds": round(time.monotonic() - started, 3),
               "diff": extra.pop("diff", ""),
               "diff_bytes": extra.pop("diff_bytes", 0),
               "judged": extra.pop("judged", {}),
               "verdict": extra.pop("verdict", ""),
               "scorecard": extra.pop("scorecard", replay_score(None, bank))}
        row.update(extra)
        return row

    # 批 84：计划解析（显式单次运行声明 > 题目声明 > 类别声明 > 任务类别缺省）。
    # 形态不合／计划不在册＝**拒跑**（如实回执），**不许静默回退缺省计划**。
    try:
        plan_id = resolve_plan(bank, question, explicit=plan)
    except bankmod.BankError as exc:
        return _wrap("rejected", f"计划声明不合：{exc}")
    base["plan"] = plan_id
    base["plan_source"] = ("显式单次运行声明" if plan is not None else
                           ("题目声明" if question_plan(question) else
                            (f"类别声明（{question.category}）"
                             if question.category in plan_map(bank) else "任务类别缺省")))

    if not gate_row["llm_standdown"]:
        # hold（结构缺件候人）：拒跑如实记——闸行已落闸账（gate.ndjson），成绩行不落。
        # 动作名从法源件现读（语义闸闭集），不写死在码里。
        missing = gate_row["structure"]["missing"]
        return _wrap("gate_hold",
                     f"语义闸 {gate_row['action']}：结构缺件（{'、'.join(missing)}）"
                     "——候人补件，拒跑",
                     gate_action=gate_row["action"], gate_missing=missing,
                     gate_ledger=str(semgate.gate_ledger_path()))

    # ⑤ 会话工作区（批⑩）：remote-docker 形从镜像抽工作区 ＋ 补 git 基线
    # （幂等：已在场就零 docker 调用）。抽不出来＝如实落 env_missing（不糊）。
    # local-venv 形照旧：靶场没备就 env_missing（**逐字节不变**）。
    # 批⑯：活容器引用登记簿＝**单一真源**（容器当前名字现读现用）。
    live_state: dict = _live if isinstance(_live, dict) else {}
    form = str((getattr(question, "env", None) or {}).get("form") or "")
    if form == "remote-docker":
        workspace = ensure_session_workspace(question, target)
        if not workspace.get("ok"):
            return _wrap("env_missing",
                         f"会话工作区备不齐：{workspace.get('error') or ''}",
                         workspace=workspace)
        base["workspace"] = workspace
        # 批⑮/批⑯：抽工作区那个容器先登记着（**开场名**）——它要么被收编成
        # 会话活容器（改名后登记簿里的名字换成会话名），要么收尾时被拆掉
        # （不留野容器）。
        _record_live(live_state, str(workspace.get("container_name") or ""))
    elif not repo.is_dir():
        return _wrap("env_missing", "靶场未备（先跑 `sih bench prepare`）")

    # ② 会话持久化：落 SIH_BENCH_ROOT/sessions/——绝不 tempfile 销毁。
    sessions = sessions_root()
    sessions.mkdir(parents=True, exist_ok=True)
    # 打回迭代批（2026-11-17）：上一轮的失败输出注入任务文（extra_task）——
    # 先追加后调 _bench_env（白名单哈希与 create 任务文同源）。
    if extra_task:
        material["task"] += "\n" + str(extra_task)
    env_values, envelope = _bench_env(bank, question, material, target, sessions,
                                      retry_notice=extra_task)
    base["workorder"] = envelope
    base["workorder_valid"] = _workorder_valid(envelope)
    # 批 84：计划里有意图拆解步＝把**本局那个模型端口**交给意图管线
    # （现读席卡；同一地址／同一模型／同一把钥匙——不把席卡别名当 provider 名）。
    if plan_id and plan_uses_intent(plan_id):
        env_values.update(intentpipe_env(provider))
        # 钥匙单独一道（批 84 真机金标 401 修复）：与主模型端口**同一把钥匙**
        # （同一解析链：env → 接入件 .sih/keys.toml）。不进取回执/日志。
        env_values.update(intentpipe_key_env(provider))

    sid = ""
    terminal = ""
    rounds = calls = tokens_in = tokens_out = 0
    ooo_note = ""                       # 批61 件7：越册模型确认行（随成绩行落账）
    with _env_patch(**env_values):
        eng = Engine(sessions, task_class=task_class, provider_override=provider,
                     round_guard=_wall_submit_request)
        # 批 84：双查——声明的计划也得在**引擎册**里在册（跑批册与引擎册同源，
        # 不同源即拒跑，不许跑到一半才发现没这张计划）。
        if plan_id and plan_id not in eng.plans:
            return _wrap("rejected",
                         f"计划未在引擎册注册：{plan_id!r}——拒跑，不回退缺省计划")
        # 批㉓ R5：**开跑前探端口**（`GET /v1/models`）——席卡声明的模型名不在
        # 服务端清单里＝fail-closed 拒跑（不再白烧一局）。
        # 病根（批㉒取证 §二.2 实锤）：工牌写 `model="demo"`、端口服务
        # `qwen3.8-27b` → 服务端 404「The model `demo` does not exist」，
        # 2026-11-24 单日 207 次 404、6 局白转。
        # 判据只有一条：**清单探到了、且模型名不在清单里**。探不到端口＝端口没起
        # （常态）→ 放行，归传输死因那一路如实记。
        # 批61 件7：**越册模型确认**——provider 不在席卡（providers.toml 册）＝
        # **不拒**（用户在命令行点名 provider 就是人的决定），但**醒目确认行**
        # 打上 stderr ＋ 成绩行 reason 落账（越册可审计、不静默）。
        if not seat_card(provider):
            ooo_note = (f"【越册模型确认】provider {provider!r} 不在席卡 "
                        "providers.toml（越册运行——模型名与端口全凭调用方自报，"
                        "探针面放行）；请确认这是人的决定")
            print(ooo_note, file=sys.stderr, flush=True)
        else:
            ooo_note = ""
        probe = probe_model_available(provider)
        if not probe.get("ok"):
            reason = (f"探端口 fail-closed：{probe.get('error') or '模型名不在服务端清单'}"
                      f"（席卡 {provider}｜不开跑，不白烧）")
            row = _score_row(qid=qid, question=question, rounds=0, tokens_in=0,
                             tokens_out=0, verdict="rejected", sid="", diff="",
                             reason=_pfx(reason), abort_kind="transport",
                             wall=round(time.monotonic() - started, 3),
                             provider=provider, model=effective_model_name,
                             ts_start=ts_start,
                             lineage=(str(park_legacy.get("from_sid") or "") or None)
                             if park_legacy else None,
                             **_supply_identity(bank, qid))
            append_score(None, row, fields=scorecard_fields(bank))
            return _wrap("model_absent", reason, verdict="rejected",
                         abort_kind="transport", scorecard=replay_score(None, bank))
        # 内层写作预算掐掉（法源册 core/law/budget-policy.toml [scene.bench.writer]，
        # 0＝不设）：只此一处、只在本档内——全局能力面件一字不动（chat/live 装配面照旧）。
        if override is not None:
            touched = apply_writer_budget_override(eng, override)
            base["inner_budget_agents"] = ",".join(touched)
        # 考场移植批随修（2026-11-17）：①ctx 摘显式 False——装配默认开接管
        # （旧值让 bench 赛道装配器全程缺席：swe-lite 两场 40 局实证）；②验收契约
        # 入任务文——fail_to_pass 节点清单＋考题源码点名（写码前必读；10 题确定性
        # 失败验尸：双模型都改对文件、死于没读考题就写）。
        try:
            sid = eng.create(material["task"], source=repo, ctx=ctx, max_steps=1,
                             task_class=task_class, plan_id=plan_id or None,
                             workorder=envelope,
                             retry_evidence=retry_evidence or None,
                             retry_notice=retry_notice,
                             park_legacy=park_legacy)
        except ProviderError as exc:
            # 模型端口缺席：如实回退（不硬凑、不冒充过），零 token，也不落成绩行。
            return _wrap("model_absent", f"模型缺席：{exc}")
        except Exception as exc:                      # noqa: BLE001——如实记，不糊
            # create 阶段崩了＝坏收场：死因 crash（死因分家记账——崩了就落一行，
            # 不许悄悄消失；abort_kind 值住册子 [run].abort_kinds）。
            reason = f"{type(exc).__name__}: {exc}"
            row = _score_row(qid=qid, question=question, rounds=0, tokens_in=0,
                             tokens_out=0, verdict="rejected", sid="", diff="",
                             reason=_pfx(reason), abort_kind="crash",
                             wall=round(time.monotonic() - started, 3),
                             provider=provider, model=effective_model_name,
                             ts_start=ts_start,
                             lineage=(str(park_legacy.get("from_sid") or "") or None)
                             if park_legacy else None,
                             **_supply_identity(bank, qid))
            append_score(None, row, fields=scorecard_fields(bank))
            return _wrap("rejected", reason, verdict="rejected", abort_kind="crash",
                         scorecard=replay_score(None, bank))

        # 批⑮：会话活容器（remote-docker 形）——**开局建**（名字确定性含会话 id，
        # 照批⑨口径）、**会话收尾拆**（异常路径也拆，见 `run_real` 外壳的 finally）。
        # 职责分离：判卷容器（批⑨）要「基底＋补丁＋测试补丁」的干净态；会话容器要
        # 「工人折腾过的态」——两者不共用。
        # 批⑯：容器名**现读登记簿**（改名收编后的当前名字）——不拿旧 id／旧名。
        container = ""
        if form == "remote-docker":
            live = ensure_session_container(question, target, sid,
                                            ref=str(live_state.get("container_name") or ""),
                                            state=live_state)
            base["session_container"] = live
            if live.get("ok"):
                container = str(live_state.get("container_name") or "")

        # ① 推进到底：循环 advance，停在终态（终态名现读册子 [terminals].states）。
        aborted = ""
        abort_kind = ""
        absent = ""
        iterations = 0
        wrapper_cut = False               # 批83：SIGTERM（外层掐断）落的＝收卷走判卷
        # 批⑮：run_tests 进容器——会话期间把设备换成容器形（退出即还原）。
        # 工人（模型）调设备与闸面判据跑测都走这一条 ⇒ 同一口径。
        # 批⑯：换绑传**登记簿**（不是抄一份名字）——每次跑测现读当前名字
        # （改名收编后自动跟新；不会拿着旧 id／旧名 exec）。
        with contextlib.ExitStack() as _stack:
            if container:
                _base0 = str(fold(eng.session(sid)).get("base_commit") or "")
                _stack.enter_context(container_run_tests_device(
                    live_state, _base0, question))
            while True:
                # 探活（批㊷ G4）：**取消标记**在场 → 优雅中止（**不硬杀**）——
                # 死因落 `external_cancel`（闭集扩位在册子 [run].abort_kinds）；
                # 外壳 finally 照常拆容器（不留野容器）。
                #
                # 批83：**取消来源可辨**——SIGTERM（外层 `timeout` 掐断）落的是另一枚
                # 载荷（法册 `[cancel].sigterm_payload`）⇒ 死因**细分**成
                # `wrapper_timeout`（闭集加一值，**不再冒充 external_cancel**），
                # 且**收 best 快照走判卷**（照 LIV-05／CONV-03 同款收卷：不是空账）。
                # 显式取消（人写标记）＝**旧语义一字不动**（仍是 graceful abort）。
                if cancel_requested():
                    if cancel_source() == liveness.CANCEL_SOURCE_SIGTERM:
                        wrapper_cut = True          # 外层掐断 → 收卷走判卷（不是 abort）
                        abort_kind = ABORT_KIND_WRAPPER_TIMEOUT
                        aborted = ""
                    else:
                        aborted = cancel_reason()
                        abort_kind = ABORT_KIND_EXTERNAL_CANCEL
                    consume_cancel_marker()      # 一次性请求：叫停这一局即消失
                    break
                # 批㊻ 第②件：**墙钟预算到点 → 强制交卷**（不是 abort）——
                # 收当前补丁、走判卷、出 judged 终态。显式取消在上面那条路上
                # （external_cancel 优雅中止）——两者语义分开，**互不冒充**。
                if wall_budget and (time.monotonic() - started) >= wall_budget:
                    forced_submit = (f"{WALL_FORCE_MARK}：到点强制交卷"
                                     f"（墙钟 {int(wall_budget)} 秒）")
                    break
                # 探活（批㊷ G1）：**工位层**停滞闸——「连续无进展」超阈即中止
                # 本层。判据是连续无进展时长，**不是**总时长上限（长程任务只要
                # 持续出新信息就永不被杀）。处置走**既有**中止语义：
                # aborted ＋ abort_kind="guardrail"（不新造语义）。
                seat_stall = stall_fact("seat", eng.progress_ref(eng.session(sid)))
                if seat_stall:
                    aborted = stall_reason(seat_stall)
                    abort_kind = "guardrail"
                    break
                try:
                    st = eng.advance(sid, max_steps=1)
                except ProviderError as exc:
                    # 模型端口中途没了：如实报缺席（不硬凑、不冒充过），不落成绩行。
                    absent = f"模型缺席：{exc}"
                    break
                except Exception as exc:                  # noqa: BLE001
                    aborted = f"{type(exc).__name__}: {exc}"
                    abort_kind = "crash"                 # 推进阶段崩了＝死因 crash
                    break
                iterations += 1
                calls, tokens_in, tokens_out = _session_usage_split(eng.session(sid).dir)
                rounds = calls
                # 探活（批㊷ G4）：引擎侧先落了取消终局（LIV-03）时，本层要**认**
                # 这一刀——死因落 external_cancel（不落空账、不落 aborted 空跑）。
                # 批83：同款**来源可辨**——SIGTERM 落的＝wrapper_timeout＋收卷判卷。
                if cancel_requested():
                    if cancel_source() == liveness.CANCEL_SOURCE_SIGTERM:
                        wrapper_cut = True
                        abort_kind = ABORT_KIND_WRAPPER_TIMEOUT
                        aborted = ""
                    else:
                        aborted = cancel_reason()
                        abort_kind = ABORT_KIND_EXTERNAL_CANCEL
                    consume_cancel_marker()      # 一次性请求：叫停这一局即消失
                    break
                if st.get("done"):
                    terminal = ("completed" if str(st.get("done")) == "completed"
                                else "failed")
                    break
                wait = _wait_terminal(st, getattr(bank, "terminals", None) or {})
                if wait:
                    # 人签挂起的机械代批（捞分先例自动化，2026-11-17）：wait 终态挂起
                    # ＋账上 gate.evaluated pass＋open commit approval 三同时才代签放行
                    # （判据在账不在码——零终态字面量，书本跟随纪律照守）；未过验收/无
                    # packet → 代签不动，wait 终态如实退场。
                    if wait and _grant_commit_approval(eng, sid):
                        continue
                    terminal = wait                      # 终态名现读册子（码里零字面量）
                    break
                # 硬护栏：越线即中止（如实落行 aborted，不假装跑完了）。
                # 轮数档 0＝该档不设（批㉚，2026-11-25 用户裁定「轮数上限也是要取消
                # 的」）——0 时**跳过轮数检查**（长程任务不被拍数字掐死）；token 档照旧。
                if limit_rounds and rounds > limit_rounds:
                    aborted = f"护栏越线：模型轮数 {rounds} > {limit_rounds}"
                    abort_kind = "guardrail"
                    break
                # token 账（2026-11-25 裁定）：0＝不限制——这道检查整道跳过
                # （引擎不替用户定钱数；用户要设上限自己给 --max-tokens N 或改册子）。
                # 轮数护栏是另一回事（不许无限跑），照旧执法。
                if limit_tokens and tokens_in + tokens_out > limit_tokens:
                    aborted = (f"护栏越线：token 合计 {tokens_in + tokens_out} "
                               f"> {limit_tokens}")
                    abort_kind = "guardrail"
                    break
                if limit_rounds and iterations > limit_rounds:
                    aborted = f"护栏越线：推进轮次 {iterations} > {limit_rounds}"
                    abort_kind = "guardrail"
                    break
    session = eng.session(sid)
    session_dir = str(session.dir)
    state = fold(session)
    base_commit = str(state.get("base_commit") or "")
    # 冒烟修复（2026-12-03）：local-venv 形靶场 prepare 已统一建 git 起点
    # 提交（state.git_base_commit）——会话补丁基线**认准这枚**（＝会话开档时
    # 引擎克隆到的 HEAD，两读数同源；这里显式取 prepared state，旧会话／无
    # 记录时回退上一行旧口径）。remote-docker 形一字不改（helper 返空）。
    git_base = _prepared_git_base(target, form)
    if git_base:
        base_commit = git_base
    # 批 88b：同会话绑定（工单封口 ↔ 意图树编译）——**读侧派生，零写**。
    # 工单在会话前封口、意图树在会话内才编译：**封口后不许把树指纹塞回包线**
    # （那会改 sealed_hash，破 AGT-18/19 冻结面）。这里从同会话账现读绑定四件，
    # 缺任一事件＝无绑定（返回空表，不猜）。旧非 intent_pre 会话＝无绑定、
    # 旧路径逐字节不变（干跑档输出一字不动——本函数只读账，不写任何东西）。
    # **绑定非空才写进底座**（批 88b 修正）：无 compiled 的旧会话不多空键。
    binding = womod.intent_workorder_binding(session_dir)
    base = _apply_intent_binding(base, binding)

    # 批51：墙钟到点在**宏步骤内部**被检出（引擎侧模型轮边界落的 `task.failed`
    # ／rule＝LIV-05）——从会话账**现读**那枚落账，按**强制交卷**（不是 abort）
    # 走判卷、出 judged 行（口径与工位层那条同款：reason 带 `rule=LIV-05`）。
    # 工位层那条（宏步边界检出）先到即用；这里补的是**宏步内部**那条。
    if not forced_submit:
        fired = session_forced_submit(session_dir)
        if fired.get("reason"):
            forced_submit = str(fired["reason"])

    # 批61 件4：会话收敛闸（CONV-03）的强制收卷——同走**强制交卷**路径（不是
    # abort）：收 **best 快照**走判卷（见下③补丁抽取处），出 judged 终态。
    conv_close: dict = session_convergence(session_dir)
    if not forced_submit and conv_close.get("reason"):
        forced_submit = str(conv_close["reason"])

    if absent:
        # 模型没跑起来：如实报缺席，零 token，不落成绩行（没跑的单不进分母）。
        return _wrap("model_absent", absent, terminal=terminal, session=sid,
                     session_dir=session_dir, rounds=rounds, model_calls=calls,
                     tokens=tokens_in + tokens_out, tokens_in=tokens_in,
                     tokens_out=tokens_out)

    # ② 前置闸（判卷之前）：终态 ∈ [run].skip_terminals 的会话——**不抽补丁、不写
    # patches/、不判卷**（这单没交卷，判了也是判空气），但**仍落成绩行**：终态名
    # 当 verdict、死因 null、diff 空，reason 说清为什么不判。该单真烧了 token——
    # 保守如实（计入分母，见 replay 口径）。
    skip_names = skip_terminals(bank)
    if terminal and terminal in skip_names:
        wall = round(time.monotonic() - started, 3)
        reason = f"前置闸：终态 {terminal}，不判卷不吐 diff"
        row = _score_row(qid=qid, question=question, rounds=rounds,
                         tokens_in=tokens_in, tokens_out=tokens_out,
                         verdict=terminal, sid=sid, diff="", reason=_pfx(reason),
                         abort_kind=None, wall=wall,
                         provider=provider, model=effective_model_name,
                         ts_start=ts_start,
                         lineage=(str(park_legacy.get("from_sid") or "") or None)
                         if park_legacy else None,
                         **_supply_identity(bank, qid))
        append_score(None, row, fields=scorecard_fields(bank))
        return _wrap("skipped", reason, terminal=terminal, session=sid,
                     session_dir=session_dir, rounds=rounds, model_calls=calls,
                     tokens=tokens_in + tokens_out, tokens_in=tokens_in,
                     tokens_out=tokens_out, wall_seconds=wall, diff="",
                     diff_bytes=0, judged={}, verdict=terminal,
                     abort_kind=None, scorecard=replay_score(None, bank))

    # ③ 补丁抽出：会话工作区 → generated/bench/patches/<id>.diff
    #    remote-docker 形：基线＝**记录的基底 head**（workspace.head／等价的
    #    抽取时首提交），**不是当前 HEAD**——工人中途 commit 过时，按 HEAD
    #    抽只剩最后一次提交后的增量，判卷容器停在题目基底上就打不上。
    #    local-venv 形照旧（老口径逐字节不变）。
    patch_text, patch_error, diff_info = _extract_session_patch(
        session.work, base_commit, form=form,
        recorded_head=str((base.get("workspace") or {}).get("head") or ""))
    # P-200：**基准回到判卷停靠点**（remote-docker 形）——跑批层把上局补丁提交进
    # 靶场仓（打回累积）后，会话基底已是「含补丁」的累积提交 ⇒ 相对它抽＝空增量
    # （1427 实锤：续局抽不到补丁 → 到点收空卷）。判卷容器停在**原始基底**⇒
    # 抽补丁的基准必须回到停靠点（累积链起点）。无累积链时停靠点＝HEAD＝会话
    # 基底 ⇒ 老口径逐字节不变。
    dock_base = ""
    if form == "remote-docker":
        dock_base = judge_dock_base(target / "repo")
        if dock_base and dock_base != base_commit:
            patch_text, patch_error, diff_info = _extract_session_patch(
                session.work, dock_base, form=form,
                recorded_head=str((base.get("workspace") or {}).get("head") or ""))
    # 收卷来源（账面如实）：工作区／best 快照——两者皆空才出空卷。
    collect_source = "工作区"
    # 批61 件4：强制收卷（CONV-03 或 LIV-05 墙钟到点）→ **收 best 快照走判卷**
    # （不是当前树）——best＝|F| 新低存档的候选（护栏：候选必带 run_tests 证据）；
    # ref 取不到＝照旧收当前补丁（不造空 diff）。978 回归防护：441 轮的答案不被丢。
    # 批83：外层 wrapper 掐断（SIGTERM）**同款收卷**——取消前的 best 快照走判卷
    # （照 LIV-05／CONV-03 一条路；**不是空账**：那正是 SIGTERM 连环案的病根）。
    conv_best_used = ""
    if forced_submit or wrapper_cut:
        best_ref = str(conv_close.get("best_ref") or "") or \
            session_conv_best_ref(session_dir)
        patch_text, patch_error, conv_best_used = apply_best_snapshot(
            patch_text, patch_error, session, best_ref)
    if conv_best_used:
        collect_source = f"best 快照（工件 {conv_best_used[:16]}…）"
    elif patch_text.strip():
        collect_source = "工作区"
    else:
        collect_source = "空卷（工作区与 best 皆空）"
    if form == "remote-docker":
        base["diff_baseline"] = diff_info
    diff_path = ""
    diff_bytes = 0
    if patch_text.strip():
        patches = patches_root()
        patches.mkdir(parents=True, exist_ok=True)
        diff_path = str(patches / f"{slug(qid)}.diff")
        Path(diff_path).write_text(patch_text, encoding="utf-8")
        diff_bytes = len(patch_text.encode("utf-8"))

    # 判卷（独立面）与成绩落账（④）
    verdict = ""
    reason = ""
    judged: dict = {}
    kind: str | None = abort_kind or None
    status = "completed"
    park_pv: dict = {}                  # 批83：park 遗产要的收口窗口读数（三路径判定给）
    machine_hit = False                 # 批83：判卷环境坏（路径 C）＝不 park
    # bench 引擎修复批（P0.3）：**确定性引擎死＋零模型输出的重开局**——本局
    # 什么都没产出（零条 model.responded），判卷只会把上一局留在工作区的旧补丁
    # 复读一遍再落一行假成绩（四题批 13 行里 9 行是复读），park 续跑在引擎故障
    # 消失前也是白烧。处置：不判卷、不落成绩行、不 park（回执 reason 如实带
    # 死因原文）；**首发局不在此列**（它仍走判卷落账——分母保留该题的诚实记录），
    # 但死因原文同样进它的 reason（修前这类死没有任何前缀，死因不可见）。
    # 返工必修 1（2026-12-04）：零模型输出判据＝**responded 计数==0**——修前误用
    # `calls`（model.requested 计数），而网关先落 requested 再调 complete，渲染死
    # 必有 requested≥1 ⇒ 判据永假、抑制分支不可达（复核席实测）。
    _engine_death = engine_death(session_dir)
    _engine_dead_restart = bool(_restart and responded_count(session_dir) == 0
                                and _engine_death.get("dead"))
    if aborted:
        status = "aborted"
        verdict = "aborted"
        reason = aborted
    elif _engine_dead_restart:
        status = "aborted"
        verdict = "aborted"
        kind = None
        reason = (f"{_engine_death['reason']}（零模型输出的重开局：不判卷、"
                  "不落成绩行——判卷只会复读上一局的旧补丁，污染分母）")
    else:
        verdict, reason, judged, judge_kind = _judge_model_patch(question, target,
                                                                patch_text, patch_error,
                                                                sid)
        if judge_kind:
            kind = judge_kind
        if verdict == "rejected":
            status = "rejected"
        # 探活（批㊷ G6）：判卷**整体墙钟耗尽** → 向上冒泡出**机器故障**分类行
        # （照既有机器故障语义挂——分类名与原话前缀现读失败分类册，**不新开类、
        # 不改五类闭集的名字与顺序**）。不是墙钟耗尽 → None（照旧）。
        machine = machine_fault_reason(judged, reason)
        if machine:
            reason = machine[1]
        machine_hit = bool(machine)
        # 批㊷ 第⑦件：会话终局「验收不收敛」（LIV-02）→ 这一题**计 judged**
        # （进验收失败分母；口径住探活册 `[nonconvergence].count_as_judged`）。
        # 终态 verdict＝fail（判卷发生了＝题没做对），**不是** aborted 空账
        # ——SR 考卷要 judged 分母。failure_class 落「真判」那一类
        # （failure-class.toml 的 `ran` 类；counts_as_failed=true）。
        nonconv = session_nonconvergence(session_dir)
        if nonconv.get("reason"):
            if nonconv.get("count_as_judged", True):
                judged = dict(judged or {})
                judged["failure_class"] = str(nonconv.get("failure_class") or "judged")
                judged["nonconvergence"] = True
                reason = f"{nonconv['reason']}｜{reason}"
        # 批㊻ 第①件：会话终局「验收全绿不交卷」（LIV-04）→ 这一题**计 judged**
        # （进验收失败分母；口径住探活册 `[nonconvergence].green_stall_count_as_judged`）。
        # 终态 verdict＝fail／pass（判卷发生了），**不是** aborted 空账。
        green = session_green_stall(session_dir)
        if green.get("reason"):
            if green.get("count_as_judged", True):
                judged = dict(judged or {})
                judged["failure_class"] = str(green.get("failure_class") or "judged")
                judged["green_stall"] = True
                reason = f"{green['reason']}｜{reason}"
        # 批61 件4：会话终局「会话缠斗强制收卷」（CONV-03）→ 这一题**计 judged**
        # （进验收失败分母；口径住探活册 `[convergence].count_as_judged`）。
        # 终态 verdict＝判卷真值（判卷发生了），**不是** aborted 空账；
        # best 快照已在③处顶替当前补丁（conv_best_used 在案即旁证）。
        if conv_close.get("reason"):
            if conv_close.get("count_as_judged", True):
                judged = dict(judged or {})
                judged["failure_class"] = "judged"
                judged["convergence_forced"] = True
                if conv_best_used:
                    judged["best_ref"] = conv_best_used
        # 批61 件5：**三路径收卷**——终结判据唯一＝CONV-03 缠斗或 F=∅ 收敛
        # （零人为常数——无「最多几次」；判据全引用 CONV 册，码里零字面量）：
        #   * 路径 C：判卷环境坏（机器故障探针命中）→ env 已按既有语义落账
        #     （failure_class=machine）→ **不进 park**（环境没好之前续跑也是白烧）；
        #   * 路径 A：pass（F=∅ 收敛达成）／CONV-03 判缠斗（本闸收口或轨迹
        #     window≥W_min）→ 会话终结（现有终态落账路）；
        #   * 路径 B（park，新增）：其余（墙钟/护栏切断但 F 轨迹健康——在进步
        #     或窗口未满）→ 收 best → 判卷 → 落账（本行）→ **自动 park 进待续
        #     队列**；重开走既有 context assembler（上轮遗产＝session-legacy 段，
        #     法册 context-kinds@9 第 20 种）。
        park_reason = ""
        decision = park_decide(verdict, bool(machine_fault_reason(judged, reason)),
                               conv_close, session_f_traj(session))
        park_pv = dict(decision.get("pv") or {})
        if decision["path"] == "C":
            park_reason = "park=env"
        elif decision["path"] == "A":
            park_reason = f"park=no（{decision['why']}）"
        else:
            pv = decision["pv"]
            legacy = build_park_legacy(session, pv, conv_close, judged=judged)
            park_enqueue({"qid": qid, "sid": sid,
                          "reason": _pfx(reason)[:200],
                          "legacy": legacy})
            judged = dict(judged or {})
            judged["parked"] = True
            park_reason = (f"park=queued（{decision['why']}——待续队列在案，"
                           "重开走 assembler 继承上轮遗产）")
        if park_reason:
            reason = f"{reason}｜{park_reason}"
        # P-200b：**账面如实**——继承成功/失败都写读数；继承自哪一局进 reason。
        if park_legacy is not None:
            _from_sid = str(park_legacy.get("from_sid") or "")
            _carried = list(session_park_legacy(eng.session(sid).dir).get("carried_refs") or [])
            reason = (f"{reason}｜park 继承：自 {_from_sid}"
                      f"（best 工件已入新会话库：{'、'.join(_carried) or '无'}）")
            judged = dict(judged or {})
            judged["park_inherited_from"] = _from_sid
            judged["park_carried_refs"] = _carried
    # 批㊻ 第②件：**到点强制交卷**——不是 aborted（**有成绩**：judged 终态），
    # 理由带可辨识前缀（照第⑦件 rule=LIV-0x 形制）。
    if forced_submit:
        reason = f"{forced_submit}｜{reason}"
        judged = dict(judged or {})
        judged["forced_submit"] = True
    # P-200：收卷来源写进读数（**账面如实**）——工作区／best 快照；不许把 best
    # 收卷冒充工作区收卷。
    if collect_source:
        reason = f"{reason}｜收卷来源＝{collect_source}"
        judged = dict(judged or {})
        judged["collect_source"] = collect_source
    # 批83：外层 wrapper 掐断（SIGTERM）——**收 best 快照走判卷**（不是空账：
    # 那正是 SIGTERM 连环案的病根——掐掉的局连读数都没留下）。死因**细分**成
    # `wrapper_timeout`（闭集加一值）：**不再冒充 external_cancel**。
    # 判卷死因（copy_pollution 之类）若另有其人，照旧优先（既有语义不动）。
    if wrapper_cut:
        reason = (f"{WRAPPER_TIMEOUT_MARK}：外层 timeout 掐断（SIGTERM）"
                   "——取消前 best 快照走判卷｜" + reason)
        judged = dict(judged or {})
        judged["wrapper_timeout"] = True
        if not kind:
            kind = ABORT_KIND_WRAPPER_TIMEOUT

    # ── 批83：**park 代必死局**（外层预算闸）────────────────────────────────
    # 判据：外层剩余墙钟 **< 续局最低起步量**（数值住法册 [outer_wall].min_start_s
    # ——未校准 v1）⇒ 下一局**注定**被外层 SIGTERM 掐掉（掐掉＝空账＝白烧）⇒
    # **不开新局**，改走**既有 park=queued**（遗产继承照批61 的 assembler 路：
    # session-legacy 段＝法册 context-kinds@9 第 20 种；**零新机制**）。
    #
    # 三条前提（缺一即不 park，**照旧**）：
    #   ① 外层预算**有值**（外层剩余未知＝闸休眠——没配外层预算就没有「剩余」）；
    #   ② 本局**没过**（pass＝题做对了，没必要续）；
    #   ③ 判卷环境**不坏**（路径 C：环境没好之前续跑也是白烧）。
    outer_left_s: int | None = None
    if outer_wall_budget_s:
        outer_left_s = max(0, int(outer_wall_budget_s - (time.monotonic() - started)))
    min_start_s = liveness.outer_min_start_s()
    if (outer_left_s is not None and min_start_s > 0
            and outer_left_s < min_start_s
            and verdict != "pass" and not machine_hit):
        park_note = (f"park 代必死局：外层剩余 {outer_left_s} 秒 < 续局起步量 "
                     f"{min_start_s} 秒——**不开新局**（那一局注定被外层掐掉＝"
                     "空账＝白烧）；待续队列在案，重开走 assembler 继承上轮遗产")
        if not (judged or {}).get("parked"):
            # 三路径里没 park 过（本闸）⇒ **补一次入队**（遗产＝本局现读的）。
            legacy = build_park_legacy(session, park_pv, conv_close, judged=judged)
            park_enqueue({"qid": qid, "sid": sid,
                          "reason": _pfx(reason)[:200],
                          "legacy": legacy})
            judged = dict(judged or {})
            judged["parked"] = True
            park_note = f"park=queued（{park_note}）"
        reason = f"{reason}｜{park_note}"

    wall = round(time.monotonic() - started, 3)
    # 批61 件7：越册模型确认随成绩行落账（醒目行已打 stderr——这里补账面）。
    if ooo_note:
        reason = f"{ooo_note}｜{reason}"
    # 基线回落（取不到基底 head）＝异常口径，reason 里点名（落账，不猜）。
    if str(diff_info.get("mode") or "") == "fallback":
        reason = f"{reason}（diff 基线回落：{diff_info.get('why') or '未知原因'}）"
    # 批㉑乙 E1/E3：模型端口死因（传输层）——**死因原文进成绩行 reason**（原文
    # 短摘，不改写）；死因归类进 abort_kind（值住册子 [run].abort_kinds；越闭集
    # 不落——闭集是数据件说了算，码里不私设）。
    # bench 引擎修复批（P0.2）：确定性引擎死（无传输契约括号头）的**死因原文**
    # 同样进成绩行 reason（修前这类死没有任何前缀——模型死在渲染政策缺项，成绩行
    # 只剩「空补丁」一句，死因不可见）。
    death = session_death_detail(session_dir)
    if death.get("excerpt"):
        reason = f"传输死因：{death['excerpt']}｜{reason}"
    elif _engine_death.get("dead") and not _engine_dead_restart:
        # 返工必修 1 附带：抑制分支的回执 reason 已组过死因原文——这里再加前缀
        # ＝同一段死因在回执里出现两次（不再叠加）。
        reason = f"{_engine_death['reason']}｜{reason}"
    if death.get("kind"):
        # 批㉓ R2：零输出两子类（truncated／empty）**直接落 abort_kind**——
        # 「推理烧穿」与「服务端空回」在成绩行上就分得开（闭集值住册子
        # [run].abort_kinds，现读；码里不私设新值）。其余传输死因
        # （http／malformed／zero_output 父类）照旧落 transport。
        dkind = str(death["kind"])
        # 批83：外层 wrapper 掐断（wrapper_cut）时**不**让传输死因盖住掐断死因
        # （那正是 SIGTERM 连环案要分清的那一刀）；死因原文照旧进 reason。
        if not wrapper_cut:
            if (dkind in (providers.ZERO_OUTPUT_TRUNCATED, providers.ZERO_OUTPUT_EMPTY)
                    and dkind in abort_kinds(bank)):
                kind = dkind
            elif "transport" in abort_kinds(bank):
                kind = "transport"
    # P0-6：镜像 digest 从**判卷明细**带出（判卷真跑了才有——没进判卷＝null，
    # 重放面照法源件处置计 invalid，不冒充身份）。
    # bench 引擎修复批（P0.3）：确定性引擎死＋零模型输出的**重开局不落成绩行**
    # （不判卷 ⇒ 无覆盖行；成绩账每题只留真实尝试的行——四题批 13 行里 9 行
    # 复读行即此病）。首发局照旧落行（append-only 如实账的口径不变）。
    if not _engine_dead_restart:
        # 版本化时间线数据集（2026-12 裁定批）：原始层新列随行落账——身份三件
        # （provider／model／ts_start）、补丁字节、park 血缘、覆盖两列复写
        # （judged 明细现带）、判卷节点数（没进判卷＝null）。
        _cov = dict(judged or {})
        _cov_class = str(_cov.get("coverage_class") or "")
        row = _score_row(qid=qid, question=question, rounds=rounds,
                         tokens_in=tokens_in, tokens_out=tokens_out, verdict=verdict,
                         sid=sid, diff=diff_path, reason=_pfx(reason), abort_kind=kind,
                         wall=wall,
                         image_digest=(str(_cov.get("image_digest") or "") or None),
                         provider=provider, model=effective_model_name,
                         ts_start=ts_start,
                         lineage=(str(park_legacy.get("from_sid") or "") or None)
                         if park_legacy else None,
                         diff_bytes=diff_bytes if diff_bytes else None,
                         coverage_class=_cov_class or None,
                         failure_class=str(_cov.get("failure_class") or "") or None,
                         judged_nodes=(int(_cov.get("total"))
                                       if isinstance(_cov.get("total"), int) else None),
                         network_route=(_cov.get("network_route")
                                        if isinstance(_cov.get("network_route"),
                                                      dict) else None),
                         **_supply_identity(bank, qid))
        # 批㉞：**覆盖类别现读判卷明细**（结构化，不靠 reason 文本猜）——判卷真
        # 跑了才写覆盖行；压根没进判卷（中止／前置闸）＝没覆盖记录。
        _cov_info = ({"coverage_class": _cov_class,
                      "failure_class": str(_cov.get("failure_class") or "")}
                     if _cov_class else None)
        append_score(None, row, fields=scorecard_fields(bank), coverage=_cov_info)
    return _wrap(status, reason, terminal=terminal, session=sid,
                 session_dir=session_dir, rounds=rounds, model_calls=calls,
                 tokens=tokens_in + tokens_out, tokens_in=tokens_in,
                 tokens_out=tokens_out, wall_seconds=wall, diff=diff_path,
                 diff_bytes=diff_bytes, judged=judged, verdict=verdict,
                 abort_kind=kind, outer_left_s=outer_left_s,
                 scorecard=replay_score(None, bank))


def _workorder_valid(envelope: dict | None) -> bool:
    """工单包线是否合口径（政策件现读校验＋封口强制面；不合即 False——不糊）。

    本函数只吃**备单期的新包线**（封口前的自检面）——P0-4 收口起带封口强制面
    （缺覆盖表／未钉 policy_fp 即 False）；既存旧账的读取不经这里（批次对表走
    AGT-18 重算哈希，不重验封口口径）。"""
    if not envelope:
        return False
    try:
        policy = womod.load_policy()
        return not (womod.validate_envelope(envelope, policy)
                    or womod.seal_problems(envelope, policy))
    except Exception:                               # noqa: BLE001——读不了即不算合规
        return False


def _session_usage(sessions_root: Path) -> tuple[int, int]:
    """数会话账里的模型事件数与 token 合计（干跑档必须是 0／0）。"""
    model_events = 0
    tokens = 0
    sessions = Path(sessions_root) / ".sessions"
    if not sessions.is_dir():
        return model_events, tokens
    for ledger in sessions.glob("*/ledger.ndjson"):
        for line in ledger.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = str(event.get("type") or "")
            payload = event.get("payload") or {}
            if kind.startswith("model."):
                model_events += 1
            if isinstance(payload, dict):
                tokens += int(payload.get("tokens") or 0)
    return model_events, tokens


# ══════════════════════════════════════════════════════════════════════
# 成绩账（scorecard）——append-only，重放可算分
# ══════════════════════════════════════════════════════════════════════

#: 成绩账一行的字段闭集（**兜底**：直接调 append_score 而不经册子时用这份；
#: 跑批面一律现读册子 [run].scorecard_fields——两份须一致，有测试钉着）。
#: P0-6 扩位：追加 image_digest／bank_sha256／gold_e2e 三列（判卷供应链身份，
#: 判据住 core/law/judge-supply-chain.toml）——既有十三列一字不动，只追加。
#: 2026-12 裁定批扩位：追加十二列（版本化时间线数据集，原始层）——既有十六列
#: 一字不动、顺序不动，只在末尾追加。
#: 容器网络整改批（用户裁定 2026-12-04）扩位：追加 network_route 一列（容器
#: 网络路投影——判卷明细带出，没进判卷＝null）——既有列一字不动，只在末尾追加。
SCORECARD_FIELDS = ("question", "round", "tokens", "tokens_in", "tokens_out",
                    "verdict", "source", "wall_seconds", "session_id", "diff",
                    "reason", "abort_kind", "image_digest", "bank_sha256",
                    "gold_e2e", "ts",
                    "engine_version", "engine_deploy", "provider", "model",
                    "ts_start", "ts_end", "lineage", "attempt", "diff_bytes",
                    "coverage_class", "failure_class", "judged_nodes",
                    "network_route")


def _count_prior_attempts(root: Path | None, qid: str) -> int:
    """成绩账里该题**已有的尝试行数**（attempt 序号的底数；账不在＝0）。"""
    path = scorecard_path(root)
    if not path.is_file():
        return 0
    seen = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            prior = json.loads(line)
        except json.JSONDecodeError:
            continue                    # 坏行不冒充尝试（坏行自有装载面红它）
        if isinstance(prior, dict) and \
                str(prior.get("question") or "") == str(qid or ""):
            seen += 1
    return seen


def append_score(root: Path | None, row: dict,
                 fields: tuple[str, ...] | None = None,
                 coverage: dict | None = None) -> Path:
    """追加一行成绩（只追加，不改写旧行）。字段闭集现读册子（缺则用兜底）。

    2026-12 裁定批：行带 `attempt` 列且值为空 → **落账时现算**（该题已有行数
    ＋1——append-only 账的序号，同题 1、2、…；旧行不回填，行里写明的值照旧）。
    批㉞：同时写一条**覆盖行**（coverage 给了才写——没给＝这条不是判卷产出的，
    覆盖类别留空→重放时按「无覆盖记录」＝unknown 计，**不得猜成 judged**）。
    """
    path = scorecard_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    names = tuple(fields) if fields else SCORECARD_FIELDS
    payload = {k: row.get(k) for k in names}
    if "attempt" in payload and payload.get("attempt") is None:
        payload["attempt"] = _count_prior_attempts(root, payload.get("question")) + 1
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
    if coverage is not None:
        append_coverage(root, score_ref_of(payload),
                        question=str(payload.get("question") or ""),
                        session_id=str(payload.get("session_id") or ""),
                        verdict=str(payload.get("verdict") or ""),
                        coverage_class=str(coverage.get("coverage_class") or ""),
                        failure_class=str(coverage.get("failure_class") or ""),
                        ts=str(payload.get("ts") or ""))
    return path


def _default_bank():
    """缺省题库册（现读；装载即验——册子坏了就红，不拿兜底闭集冒充）。"""
    return bankmod.load_bank(bankmod.DEFAULT_BANK)


def load_coverage(root: Path | None = None) -> tuple[dict[str, dict], list[str]]:
    """读覆盖账 → (score_ref → 覆盖行, 问题清单)。

    **失败关闭**：坏 JSON／重复 score_ref 冲突／越闭集＝问题（问题非空⇒
    覆盖率无效，不准出分）。覆盖账不在场＝问题（不是「空账」——旧目录没这本
    账 ⇒ 覆盖率为 unknown，score=null，这是有意的安全收紧）。
    """
    cov = coverage_spec()
    names = [str(n) for n in (cov.get("names") or [])]
    path = coverage_ledger_path(root)
    problems: list[str] = []
    out: dict[str, dict] = {}
    if not path.is_file():
        return out, [f"覆盖账不在场：{path}（无覆盖记录——覆盖率按 unknown 计）"]
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(),
                                  start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"覆盖账第 {lineno} 行不是 JSON：{exc}")
            continue
        if not isinstance(row, dict):
            problems.append(f"覆盖账第 {lineno} 行不是表（一行一件）")
            continue
        name = str(row.get("coverage_class") or "")
        if names and name not in names:
            problems.append(f"覆盖账第 {lineno} 行 coverage_class={name!r} 越闭集 {names}")
            continue
        ref = str(row.get("score_ref") or "")
        prior = out.get(ref)
        if prior is not None:
            if str(prior.get("coverage_class") or "") != name:
                problems.append(f"覆盖账第 {lineno} 行 score_ref={ref!r} 重复且类别冲突")
                continue
            continue
        out[ref] = row
    return out, problems


def judge_coverage(root: Path | None = None, rows: list[dict] | None = None,
                   bank=None) -> dict:
    """覆盖率读数（total／judged／ratio／by_class／threshold／valid）。

    口径：total＝成绩行数；judged＝其中**真判**（真有执行证据）行数；
    ratio＝judged／total；阈值现读失败分类册 [coverage].min_ratio。
    valid＝无问题（覆盖账在、坏行零、重复零、越集零）**且** ratio≥阈值。
    """
    cov = coverage_spec()          # 坏册／缺段 ⇒ 抛（失败关闭，不静默关闸）
    names = [str(n) for n in (cov.get("names") or [])]
    counts = dict(cov.get("counts_as_judged") or {})
    # 2026-12 裁定批：ratio 分子＝真判 ＋ 失败分类判定出的 patch_error（工人补丁
    # 弄崩收集＝模型的问题——资格表住册子 [coverage].failure_counts_as_judged；
    # 覆盖行带 failure_class=patch_error 才算；结构化 patch_error〔failure_class
    # 为空〕照旧不算——既有口径一字不动）。
    fcounts = _coverage_failure_numerator(cov)
    threshold = float(cov.get("min_ratio"))
    if rows is None:
        bank = bank if bank is not None else _default_bank()
        rows = bankmod.load_rows(bank, scorecard_path(root))
    coverage_rows, problems = load_coverage(root)
    by_class = {name: 0 for name in names}
    judged = 0
    for row in rows:
        ref = score_ref_of({k: row.get(k) for k in row})
        hit = coverage_rows.get(ref)
        name = str((hit or {}).get("coverage_class") or "") or (
            "unknown" if "unknown" in by_class else (names[0] if names else ""))
        if name not in by_class:
            name = "unknown" if "unknown" in by_class else name
        by_class[name] = by_class.get(name, 0) + 1
        row_failure_class = str((hit or {}).get("failure_class") or "")
        if counts.get(name) or fcounts.get(row_failure_class, False):
            judged += 1
    total = len(rows)
    ratio = (judged / total) if total else 0.0
    valid = not problems and ratio >= threshold
    return {"total": total, "judged": judged, "ratio": ratio,
            "by_class": by_class, "threshold": threshold, "valid": valid,
            "gated": True, "problems": problems,
            "numerator": "judged + patch_error（失败分类判定出的；政策件"
                         " [coverage].failure_counts_as_judged）"}


def replay_score(root: Path | None = None, bank=None) -> dict:
    """重放成绩账算分（与原分一致＝账可重放）。

    口径：得分＝过数／总行数。**中止、拒判与停等终态也进分母**——没过的单就是
    没过的；但各类单列出来，不混进「红」里。终态闭集现读册子 [run].verdicts
    （码里零终态字面量——死常量已拔），新终态单列一桶。行级值越闭集＝拒载
    （装载面验，账不认野值）。
    """
    bank = bank if bank is not None else _default_bank()
    path = scorecard_path(root)
    rows = bankmod.load_rows(bank, path)
    verdicts = [str(v) for v in (bank.run.get("verdicts") or [])]
    counts = {value: 0 for value in verdicts}
    for row in rows:
        value = str(row.get("verdict"))
        counts[value] = counts.get(value, 0) + 1
    # 闭集轴（终态与死因）：轴名与闭集值现读册子，码里零闭集字面量——可空列的
    # 缺值单列 null 桶（存量行缺键按 null 记，不猜）。
    by_axis: dict[str, dict] = {}
    for spec in bankmod.count_axes(bank):
        bucket = {str(value): 0 for value in spec["values"]}
        if spec["nullable"]:
            bucket[NULL_BUCKET] = 0
        for row in rows:
            value = row.get(spec["column"])
            key = NULL_BUCKET if value is None else str(value)
            bucket[key] = bucket.get(key, 0) + 1
        by_axis[bankmod.AXIS_OUTPUT_KEYS.get(str(spec["axis"]), str(spec["axis"]))] = bucket
    roles = bankmod.VERDICT_BUCKET_ROLES
    passed = sum(c for v, c in counts.items() if roles.get(v) == "passed")
    failed = sum(c for v, c in counts.items() if roles.get(v) == "failed")
    tokens = sum(int(r.get("tokens") or 0) for r in rows)
    tokens_in = sum(int(r.get("tokens_in") or 0) for r in rows)
    tokens_out = sum(int(r.get("tokens_out") or 0) for r in rows)
    by_question: dict[str, dict] = {}
    for row in rows:
        qid = str(row.get("question") or "")
        entry = by_question.setdefault(qid, {"total": 0, "passed": 0, "tokens": 0})
        entry["total"] += 1
        entry["tokens"] += int(row.get("tokens") or 0)
        if roles.get(str(row.get("verdict"))) == "passed":
            entry["passed"] += 1
    total = len(rows)
    out = {"total": total, "passed": passed, "failed": failed,
           "score": (passed / total) if total else 0.0, "tokens": tokens,
           "tokens_in": tokens_in, "tokens_out": tokens_out,
           "by_question": by_question, "rows": rows}
    # 批㉞：**覆盖率闸**——覆盖率不达标 ⇒ score=null（不出有效分数），保留
    # total/passed/failed 供诊断。旧臂（无覆盖账）＝覆盖率 unknown ⇒ 不出分
    # （有意的安全收紧：旧目录重放不出有效分数）。
    coverage = judge_coverage(root, rows=rows, bank=bank)
    out["judge_coverage"] = coverage
    if not coverage.get("valid"):
        out["score"] = None
        out["score_status"] = "insufficient_judge_coverage"
    else:
        out["score_status"] = "scored"
    out.update(by_axis)
    # 批㊻：**收卷方式**单列（强制交卷／不收敛收口／正常收卷三类可分，另带
    # 第①件的「验收全绿不交卷」收口）——「未收卷」与「没做对」**不混**：
    # 死因轴（abort_kinds）照旧单列，收口方式轴另立，两者互不冒充。
    closeout = {name: 0 for name in CLOSEOUT_CLASSES}
    for row in rows:
        name = closeout_class(row)
        closeout[name] = closeout.get(name, 0) + 1
    out["closeout"] = closeout
    # bench 引擎修复批（P2.7，2026-12-04）：**gold_e2e 读数随重放显示**——成绩行
    # 的 gold_e2e 列（P0-6 起在字段闭集内）按值分桶（可空列缺键＝null 桶）；
    # unknown 单列如实点数（不冒充绿、不算 invalid——判据住
    # core/law/judge-supply-chain.toml，只把 digest 与 bank 哈希列为出分前置）。
    # 四题批实锤：本批行 gold_e2e=unknown 而读数面看不见——落没落账说不清。
    gold_bucket: dict[str, int] = {NULL_BUCKET: 0}
    for row in rows:
        value = row.get("gold_e2e")
        key = NULL_BUCKET if value is None else str(value)
        gold_bucket[key] = gold_bucket.get(key, 0) + 1
    out["gold_e2e"] = gold_bucket
    # 闭集里每一态单列一桶（桶名现读；前两态沿用旧键名，其余用终态原名）。
    for value, count in counts.items():
        out[roles.get(value, value)] = count
    return out


def gold_e2e_binding(root: Path | None = None, bank=None) -> list[dict]:
    """成绩行 × 自验账的**逐行对表**（P2.7；纯投影——零写盘、零判卷）。

    「独立账按 score_ref 对表」的读数面：每条成绩行给 {score_ref, question,
    recorded, ledger, bound}——recorded＝行内 gold_e2e 列（落账当时读的），
    ledger＝自验账（gold-e2e.ndjson，`sih bench selfcheck` 只追加落账）**现在**
    的最近一条 verdict，bound＝两者一致。自验账在落账之后才跑（本批的实况：
    先跑批后 selfcheck）时 recorded=unknown 而 ledger 有值——对表把「当时不知、
    现在有据」如实分开，不回写成绩行（append-only 账的口径不变）。
    """
    bank = bank if bank is not None else _default_bank()
    path = scorecard_path(root)
    out: list[dict] = []
    for row in bankmod.load_rows(bank, path):
        qid = str(row.get("question") or "")
        recorded = row.get("gold_e2e")
        recorded = NULL_BUCKET if recorded is None else str(recorded)
        try:
            current = supplychainmod.gold_status(qid, root)
        except supplychainmod.SupplyChainError:
            current = ""                        # 账读不出＝如实空（不猜）
        out.append({"score_ref": score_ref_of(row),
                    "question": qid,
                    "session_id": str(row.get("session_id") or ""),
                    "recorded": recorded,
                    "ledger": current,
                    "bound": bool(current) and recorded == current})
    return out


# ══════════════════════════════════════════════════════════════════════
# 版本化时间线成绩数据集（2026-12 用户裁定批）——两层投影（**只读**）
# ══════════════════════════════════════════════════════════════════════
#
# 裁定：成绩按**引擎版本＋时间线**记成数据集，能看起伏。原则三条：
#   * **原始尝试全留、可追**——成绩账 append-only 不动，本节全部是只读投影；
#   * **正式层每题一条**——取**最后终局**（按 ts 末位，非 best——**不取最好
#     防刷分**）作为官方题目结果；
#   * **按引擎版本×时间分组看起伏**——`engine_version × 日期` 聚合：题数、
#     官方过／红、覆盖率、tokens、耗时，并列原始尝试数与血缘。
#
# 口径细节：
#   * 旧行缺新列（engine_version／attempt／lineage…）＝null（缺值桶如实可见，
#     不猜、不回填、不炸）；ts 缺／形不合 → 「no_date」桶（与日报面同例）。
#   * 排序稳定：官方结果按（ts 末位，attempt 末位，落账行号末位）取末；分组按
#     （日期，引擎版本）升序；同 ts 并列时以落账序为准。
#   * 分母分家：「官方过／红」只数 pass／fail 两态（角色表现读册子面
#     bankmod.VERDICT_BUCKET_ROLES），其余终态（中止／拒／停等）单列 other——
#     不冒充红。

#: 时戳缺值桶名（行没有 ts 或形不合——与日报面 no_date 同名同例）。
NO_DATE_BUCKET = "no_date"


def _ts_epoch(value) -> float:
    """时戳值 → 排序用的秒数（缺／形不合＝负无穷——缺值排最前，稳定可复算）。"""
    parsed = parse_ts(value)
    if parsed is None:
        return float("-inf")
    try:
        return parsed.timestamp()
    except (OverflowError, OSError, ValueError):
        return float("-inf")


def _attempt_sort_key(index: int, row: dict) -> tuple:
    """一行的**时间线排序键**：(解析 ts, attempt, 落账行号)——缺值排最前。"""
    attempt = row.get("attempt")
    return (_ts_epoch(row.get("ts_end") or row.get("ts")),
            int(attempt) if isinstance(attempt, int) else -1,
            index)


def question_results(root: Path | None = None, bank=None) -> list[dict]:
    """正式层投影：每题取**最后终局**（按 ts 末位，非 best）——只读，不写盘。

    每条官方结果带：question／verdict／engine_version／engine_deploy／provider／
    model／date（ts_end 的日期；缺＝None）／ts_start／ts_end／session_id／
    lineage／attempt／attempts（该题原始尝试数）／tokens／wall_seconds／
    diff_bytes／coverage_class／failure_class（覆盖两列——行内复写优先，行内
    缺时按 score_ref 从覆盖账对表；都没有＝None）／judged_nodes／abort_kind。
    返回按 ts 升序（时间线读法；缺 ts 的排最前）。
    """
    bank = bank if bank is not None else _default_bank()
    rows = bankmod.load_rows(bank, scorecard_path(root))
    coverage_rows = load_coverage(root)[0]
    grouped: dict[str, list[tuple[int, dict]]] = {}
    for index, row in enumerate(rows):
        qid = str(row.get("question") or "")
        grouped.setdefault(qid, []).append((index, row))
    out: list[dict] = []
    for qid in sorted(grouped):
        members = sorted(grouped[qid], key=lambda pair: _attempt_sort_key(*pair))
        attempts = len(members)
        index, row = members[-1]              # 最后终局（ts 末位；非 best）
        ts_end = row.get("ts_end") or row.get("ts")
        parsed = parse_ts(ts_end)
        cov_class = row.get("coverage_class")
        fail_class = row.get("failure_class")
        if cov_class is None and fail_class is None:
            # 行内两列都没写（旧行）→ 按 score_ref 从覆盖账对表（只读补看）。
            hit = coverage_rows.get(score_ref_of(row)) or {}
            cov_class = hit.get("coverage_class")
            fail_class = hit.get("failure_class")
        out.append({
            "question": qid,
            "verdict": row.get("verdict"),
            "engine_version": row.get("engine_version"),
            "engine_deploy": row.get("engine_deploy"),
            "provider": row.get("provider"),
            "model": row.get("model"),
            "date": (parsed.strftime("%Y-%m-%d") if parsed is not None else None),
            "ts_start": row.get("ts_start"),
            "ts_end": ts_end,
            "session_id": row.get("session_id"),
            "lineage": row.get("lineage"),
            "attempt": row.get("attempt"),
            "attempts": attempts,
            "tokens": row.get("tokens"),
            "wall_seconds": row.get("wall_seconds"),
            "diff_bytes": row.get("diff_bytes"),
            "coverage_class": cov_class,
            "failure_class": fail_class,
            "judged_nodes": row.get("judged_nodes"),
            "abort_kind": row.get("abort_kind"),
        })
    out.sort(key=lambda entry: (_ts_epoch(entry.get("ts_end")),
                                str(entry.get("question") or "")))
    return out


def score_timeline(root: Path | None = None, bank=None) -> dict:
    """时间线聚合：`engine_version × 日期` 分组（正式层官方结果算分）——只读。

    每组：engine_version（旧行缺列＝null 桶）、date（缺 ts＝no_date 桶）、
    questions（题数）、passed／failed（官方过／红；角色表现读 bank 面）、other
    （其余终态单列，不冒充红）、coverage_judged／coverage_total（官方结果的覆盖
    分子／分母——分子口径与覆盖闸同政策：judged＋失败分类判定出的 patch_error）、
    tokens、wall_seconds（官方结果合计）、attempts（该组对应的**原始尝试数**）、
    lineage（该组原始行的非空血缘清单，去重排序）。
    """
    bank = bank if bank is not None else _default_bank()
    results = question_results(root, bank)
    roles = bankmod.VERDICT_BUCKET_ROLES
    cov_spec = coverage_spec()
    cov_counts = dict(cov_spec.get("counts_as_judged") or {})
    fcounts = _coverage_failure_numerator(cov_spec)
    # 原始行按（版本×日期）归组数尝试数与血缘——先给每行算组键。
    raw_rows = bankmod.load_rows(bank, scorecard_path(root))
    raw_by_key: dict[tuple, list[dict]] = {}
    for row in raw_rows:
        parsed = parse_ts(row.get("ts_end") or row.get("ts"))
        key = (row.get("engine_version"),
               parsed.strftime("%Y-%m-%d") if parsed is not None else NO_DATE_BUCKET)
        raw_by_key.setdefault(key, []).append(row)
    groups: dict[tuple, dict] = {}
    for entry in results:
        key = (entry.get("engine_version"),
               entry.get("date") or NO_DATE_BUCKET)
        group = groups.setdefault(key, {
            "engine_version": entry.get("engine_version"),
            "date": entry.get("date") or NO_DATE_BUCKET,
            "questions": 0, "passed": 0, "failed": 0, "other": 0,
            "coverage_judged": 0, "coverage_total": 0,
            "tokens": 0, "wall_seconds": 0.0,
            "attempts": 0, "lineage": set(),
        })
        group["questions"] += 1
        role = roles.get(str(entry.get("verdict") or ""))
        if role == "passed":
            group["passed"] += 1
        elif role == "failed":
            group["failed"] += 1
        else:
            group["other"] += 1
        tokens = entry.get("tokens")
        if isinstance(tokens, (int, float)):
            group["tokens"] += int(tokens)
        wall = entry.get("wall_seconds")
        if isinstance(wall, (int, float)):
            group["wall_seconds"] += float(wall)
        # 覆盖分子／分母：官方行的覆盖两列（question_results 已做过行内复写
        # 优先、旧行按 score_ref 对覆盖账的补看——这里直接用）。
        cov_class = entry.get("coverage_class")
        fail_class = entry.get("failure_class")
        group["coverage_total"] += 1
        if cov_counts.get(str(cov_class)) or \
                fcounts.get(str(fail_class or ""), False):
            group["coverage_judged"] += 1
    for key, members in raw_by_key.items():
        group = groups.get(key)
        if group is None:
            continue
        group["attempts"] = len(members)
        group["lineage"] = sorted({str(row.get("lineage")) for row in members
                                   if row.get("lineage") is not None})
    ordered = [groups[key] for key in sorted(groups, key=lambda k: (
        k[1] if k[1] != NO_DATE_BUCKET else "",
        str(k[0]) if k[0] is not None else ""))]
    return {"groups": ordered,
            "question_results": results,
            "questions": len(results),
            "attempts": len(raw_rows)}


def render_timeline(timeline: dict) -> list[str]:
    """时间线的人读面（正式层逐题＋版本×日期分组；全现读值，不手抄闭集）。"""
    out = [f"成绩时间线（正式层＝每题最后终局；原始尝试全留可追"
           f"——题 {timeline.get('questions')}｜原始尝试 {timeline.get('attempts')}）"]
    for group in timeline.get("groups") or []:
        version = group.get("engine_version")
        version = "null" if version is None else str(version)
        lineage = "、".join(group.get("lineage") or []) or "—"
        out.append(
            f"  [{version} × {group.get('date')}] "
            f"题 {group.get('questions')}（过 {group.get('passed')}"
            f"／红 {group.get('failed')}／其他 {group.get('other')}）"
            f"｜覆盖 {group.get('coverage_judged')}/{group.get('coverage_total')}"
            f"｜tokens {group.get('tokens')}"
            f"｜耗时 {float(group.get('wall_seconds') or 0):.1f}s"
            f"｜原始尝试 {group.get('attempts')}"
            f"｜血缘 {lineage}")
    for entry in timeline.get("question_results") or []:
        version = entry.get("engine_version")
        version = "null" if version is None else str(version)
        lineage = entry.get("lineage")
        lineage = "—" if lineage is None else str(lineage)
        attempt = entry.get("attempt")
        attempt = "null" if attempt is None else str(attempt)
        out.append(
            f"  {entry.get('question')}: verdict={entry.get('verdict')}"
            f"｜版本 {version[:12]}｜日期 {entry.get('date') or NO_DATE_BUCKET}"
            f"｜官方尝试 {entry.get('attempts')}（第 {attempt} 局）"
            f"｜会话 {entry.get('session_id') or '—'}"
            f"｜血缘 {lineage}"
            f"｜覆盖 {entry.get('coverage_class') or '—'}"
            f"／{entry.get('failure_class') or '—'}")
    return out


# ══════════════════════════════════════════════════════════════════════
# 传输死局分家（批 ⑦：2026-11-19 D 臂第九场 28 局实证）
# ══════════════════════════════════════════════════════════════════════
# 那 28 局里约三分之一死于传输：`HTTP Error 404: Not Found`（网关抖动形态之一）
# 与 `Remote end closed connection without response`——账本 AGT-05、reason_code
# network/env。逐步验排除代理嫌疑（带代理／直连对照探针 12/12 全通）。
#
# 病根二（更要命）：**传输死的局会占掉判回预算**——`--judge-retry 1` 的打回次数
# 被传输死局吃掉，真判负局反而没得打回。这里把两类局分家：传输死局（模型端口
# 死了，不是模型答错）不吃 judge_retry，自动重开一局；真判负局照旧吃判回预算。
#
# 判据（现读会话账本，不拿自由文本猜）：终局 task.failed 的 rule=AGT-05
# （模型调用失败）且 reason_code ∈ {network, env}。两值都在
# core/law/context-kinds.toml [reason_codes].closed 内——network＝HTTP 错（404
# 走这条）；env＝连接断／OSError（「Remote end closed connection without
# response」走这条）。账本读不出时兜底看 reason 文本里的「模型调用失败」标记
# （网关发射点原文）。
TRANSPORT_RULE = "AGT-05"
TRANSPORT_REASON_CODES = ("network", "env")
TRANSPORT_REASON_MARK = "模型调用失败"

#: 打回证据材料件名（批⑳丙）：落靶场根，下一局开局由引擎读走。
RETRY_EVIDENCE_FILE = "retry_evidence.json"
#: 传输重试上限（重开次数；缺省 2——超限如实停，reason 注明「传输重试N次后仍死」）。
TRANSPORT_RETRY_MAX = 2


def _transport_retry_max(bank, override: int | None = None) -> int:
    """传输重试上限（重开次数）：入参优先，缺省取册子 [run].transport_retry_max，
    册子也没有就用缺省 2。读不出/越形一律回缺省（不猜、不炸）。"""
    if override is not None:
        try:
            return max(0, int(override))
        except (TypeError, ValueError):
            return TRANSPORT_RETRY_MAX
    run = dict(getattr(bank, "run", None) or {})
    value = run.get("transport_retry_max")
    if value is None:
        return TRANSPORT_RETRY_MAX
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return TRANSPORT_RETRY_MAX


def _terminal_failure(out: dict) -> tuple[str, str]:
    """会话账里**最后一条** task.failed 的 (rule, reason_code)。

    现读会话账本（out 的 session_dir）；读不出＝("", "")——不猜。
    """
    session_dir = str((out or {}).get("session_dir") or "")
    if not session_dir:
        return "", ""
    ledger = Path(session_dir) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "", ""
    rule = code = ""
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if str(event.get("type") or "") != "task.failed":
            continue
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        rule = str(payload.get("rule") or "")
        code = str(payload.get("reason_code") or "")
    return rule, code


def _transport_death(out: dict) -> bool:
    """这局是不是**传输死局**（模型端口死了，不是模型答错）。

    判据（批 ⑦）：① 会话账终局 task.failed 的 rule=AGT-05 且 reason_code ∈
    {network, env}；② 兜底：reason 文本带「模型调用失败」标记（网关发射点原文）。
    两者皆否＝不是传输死局（照旧吃判回预算）。
    """
    if not isinstance(out, dict):
        return False
    rule, code = _terminal_failure(out)
    if rule == TRANSPORT_RULE and code in TRANSPORT_REASON_CODES:
        return True
    return TRANSPORT_REASON_MARK in str(out.get("reason") or "")


# ══════════════════════════════════════════════════════════════════════
# 批㉑乙：传输层三件套（E1 死因落盘／E2 确定性熔断／E3 状态位扩位）
# 2026-11-24 全量 500 复核实锤：零补丁死 38 题——死在会话内第一次模型调用的
# 出向（tokens_in 有、tokens_out=0、补丁空），引擎零痕迹，「传输失败」是跑批层
# 从结果反推的；重试无效（14 次整题重放零收益，确定性故障）。
# ══════════════════════════════════════════════════════════════════════

#: 传输层死因类（批㉑乙 E1）——**现读 provider 面的闭集**（契约形：括号头）。
def transport_death_kinds() -> tuple[str, ...]:
    """传输层死因类闭集（现读 provider 面；下游按契约括号头取类）。"""
    return tuple(str(k) for k in getattr(providers, "TRANSPORT_ERROR_KINDS", ()) or ())


#: 确定性死因类（批㉑乙 E2；批㉓ R2 扩）：同一请求签名连续命中这一类＝
#: **确定性故障**（同题跨重放分毫不差——2026-11-24 全量 500 复核：38 题零补丁死
#: 全是这一形：第一次模型调用的出向零输出，重放 14 次分毫不差）。
#: 批㉓ R2：零输出拆两子类后，两子类**同属**这一族（`truncated`＝推理烧穿、
#: `empty`＝服务端空回）——子类名从 provider 面的闭集现读，码里零字面量。
DETERMINISTIC_DEATH_KINDS = ("zero_output",
                             providers.ZERO_OUTPUT_TRUNCATED,
                             providers.ZERO_OUTPUT_EMPTY)

#: 确定性熔断阈值（批㉑乙 E2）：同一签名连续命中 N 次 → **不再重放**，
#: 如实落败因收工（工单口径：连续 2 次零输出即熔断，第三次不再开）。
DETERMINISTIC_FUSE_LIMIT = 2


def session_death_detail(session_dir: str | Path) -> dict:
    """会话账里的**死因明细**（批㉑乙 E1）——现读账本（不拿自由文本猜）。

    两源同款（先到先取）：
      ① `task.failed` 载荷里的 `transport_kind`／`transport_error`（引擎侧落盘
         的结构化字段——首选，机器读）；
      ② `model.failed` 载荷 `error` 里的**契约括号头**（`[kind] 原文短摘`——
         provider 面的契约形，取类不解析自由文本）。

    返回 `{"rule", "reason_code", "kind", "excerpt"}`；读不出＝空 dict（不猜）。
    """
    out: dict = {}
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        kind = str(event.get("type") or "")
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        if kind == "task.failed":
            out["rule"] = str(payload.get("rule") or "")
            out["reason_code"] = str(payload.get("reason_code") or "")
            tkind = str(payload.get("transport_kind") or "")
            if tkind and tkind in transport_death_kinds():
                out["kind"] = tkind
                out["excerpt"] = str(payload.get("transport_error") or "")
        elif kind == "model.failed":
            error = str(payload.get("error") or "")
            tkind = providers.transport_error_kind(error)
            if tkind and "kind" not in out:
                out["kind"] = tkind
                out["excerpt"] = providers.transport_error_excerpt(error)
            # 批㉓ R1：死因载荷里的**回包三判别位**（零输出那一类没有
            # `model.responded`，判别位只在死因载荷里落账）。
            disc = payload.get("responded")
            if isinstance(disc, dict) and disc:
                out["responded"] = dict(disc)
            # 批㉓ R4：请求级重试次数（请求层与整题层各记各账）。
            if payload.get("request_retries") is not None:
                try:
                    out["request_retries"] = int(payload.get("request_retries") or 0)
                except (TypeError, ValueError):
                    pass
    return out


def transport_death_kind(out: dict) -> str:
    """这局的**传输层死因类**（批㉑乙 E1／E2）——现读会话账（读不出＝空串）。"""
    return str(session_death_detail((out or {}).get("session_dir") or "").get("kind") or "")


# ══════════════════════════════════════════════════════════════════════
# bench 引擎修复批（P0.2／P0.3，2026-12-04）：确定性引擎死与传输死分家
# ══════════════════════════════════════════════════════════════════════
# 四题批实锤（调查席 trace/replay 定性）：park 重开局的真死因＝渲染政策缺项
# （确定性引擎故障），账上却被记成 AGT-05／network（网关异常型别兜底），跑批层
# 按传输死重开两次全同死、成绩行冠「传输重试1/2:」、死会话复读旧补丁落假成绩行
# （4 题 13 行，9 行是复读）；真实传输 11 次退避全部自愈，无一题死于断连。
# 引擎侧已把这类死复核成 reason_code=real（无传输契约括号头）；这里读同一签名。

ENGINE_DEATH_RULE = "AGT-05"


def engine_death(session_dir: str | Path) -> dict:
    """终局死因的**确定性引擎失败**读数（现读会话账，不拿自由文本猜）。

    签名（engine.advance 落账复核后的口径）：终局 task.failed 的 rule=AGT-05
    且 reason_code=real（真实失败——非传输；reason 已摘掉网关的「模型调用失败」
    头、无传输契约括号头）。命中 ⇒ {"dead": True, "reason": 死因原文}；
    其余（真传输死／判负／预算／读不出）＝{"dead": False, "reason": ""}——不猜。
    """
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {"dead": False, "reason": ""}
    dead = False
    reason = ""
    for line in text.splitlines():
        if '"task.failed"' not in line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or str(event.get("type") or "") != "task.failed":
            continue
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        if (str(payload.get("rule") or "") == ENGINE_DEATH_RULE
                and str(payload.get("reason_code") or "") == ENGINE_FAILURE_CODE):
            dead = True
            reason = str(payload.get("reason") or "")
    return {"dead": dead, "reason": reason}


def responded_count(session_dir: str | Path) -> int:
    """会话账上 **model.responded** 条数（返工必修 1，2026-12-04）。

    「零模型输出」的判据面——**只能数 responded，不能数 requested**：网关在调
    provider.complete **之前**就落 model.requested（gateway.model_call），渲染死
    发生在 complete 之内 ⇒ 任何 AGT-05 死都有 requested≥1（复核席实测：修前判据
    数 requested，抑制分支不可达——重开局照旧判卷落行）。账读不出＝0。
    """
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    responded = 0
    for line in text.splitlines():
        if '"model.responded"' not in line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(event.get("type") or "") == "model.responded":
            responded += 1
    return responded


def session_request_identity(session_dir: str | Path) -> dict:
    """死的那一次请求的**身份**（批㉓ R3）：`ctx_ref`＋`ctx_version`。

    现读会话账**最后一条** `model.requested`（死掉的那次调用没有配对的
    `model.responded`）——请求身份随**请求**走，不随死的**位置**漂移。
    读不出＝空 dict（不猜）。
    """
    out: dict = {}
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if str(event.get("type") or "") != "model.requested":
            continue
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        out = {"ctx_ref": str(payload.get("ctx_ref") or ""),
               "ctx_version": str(payload.get("ctx_version") or "")}
    return out


def request_signature(qid: str, out: dict) -> str:
    """**请求签名**（批㉓ R3）：题＋`ctx_ref`＋`ctx_version`（**请求身份**）。

    旧口径（批㉑乙 E2）＝题＋轮＋`tokens_in`——那个度量随**死的位置**漂移，
    于是熔断永远不触发（批㉒取证 §二.4 实锤：sphinx-7985 三局三个签名；
    §四.3：38 题整题重放 14 次零收益）。新口径＝请求身份（`ctx_ref`＋
    `ctx_version`）：同一请求重放撞得上（真能熔断），不同请求天然不同
    （不会误熔断——4544／6068／27650 三例重放确实有用）。

    无请求身份（非 ctx 面／账上读不出）→ 退回旧度量并点名 `noctx`：
    **不猜**——身份读不出就说读不出，不拿漂移的度量冒充身份。
    """
    ident = session_request_identity((out or {}).get("session_dir") or "")
    ctx_ref = str(ident.get("ctx_ref") or "")
    ctx_version = str(ident.get("ctx_version") or "")
    if not ctx_ref:
        rounds = int((out or {}).get("rounds") or 0)
        tokens_in = int((out or {}).get("tokens_in") or 0)
        return f"{qid}#noctx#r{rounds}#in{tokens_in}"
    return f"{qid}#{ctx_ref}#{ctx_version}"


#: 席卡（模型端口名录）路径——现读 `runtime/agents/providers.toml`。
PROVIDERS_CARD = _PATHS.join("runtime_config", "providers.toml")
#: 批 84：计划册（选路的「在册」判据现读它；真校验归引擎装载面）。
PLAN_CARD = _PATHS.join("runtime_config", "plan.toml")

#: 端口模型清单探测的时限（批㉓ R5）——探针是开跑前的一道小问，不宜久等。
PROBE_TIMEOUT_S = 10

#: 探针结果缓存（批㉓ R5）：**每进程每 provider 只探一次**——一批 500 题
#: 各探一次会把开跑时间拖垮（端口不在本机时每次都等一个超时）。
#: 缓存的是「探到的清单」；端口后来起了模型，用 `clear_probe_cache()` 刷新。
_PROBE_CACHE: dict[str, dict] = {}


def clear_probe_cache() -> None:
    """清掉探针缓存（端口重启／换模型后调用）。"""
    _PROBE_CACHE.clear()


def seat_card(name: str, path: Path | None = None) -> dict:
    """席卡里某个 provider 的一行（现读 `runtime/agents/providers.toml`）。

    读不出＝空 dict（不猜、不造默认模型名）。
    """
    try:
        import tomllib
        doc = tomllib.loads(Path(path or PROVIDERS_CARD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    row = (doc.get("provider") or {}).get(str(name or ""))
    return dict(row) if isinstance(row, dict) else {}


def probe_served_models(base_url: str, *, opener=None,
                        timeout: int = PROBE_TIMEOUT_S) -> tuple[bool, list[str], str]:
    """`GET {base_url}/models` → （探到了没，模型名清单，错误短摘）。

    **探不到 ≠ 拒跑**：端口没起是常态（席卡注记已明说「服务未起时 probe 会报
    连不上——那是正常的」）——端口死了归传输死因那一路如实记，不在这一道拦。
    真判据只有一条：**清单探到了、且模型名不在清单里**（明摆着对不上）。
    """
    url = str(base_url or "").rstrip("/") + "/models"
    if not str(base_url or "").strip():
        return False, [], "没给地址"
    try:
        if opener is not None:
            raw = opener(url, timeout=timeout)
        else:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
        doc = json.loads(raw)
    except Exception as exc:  # noqa: BLE001——探针失败＝探不到（不是判死）
        return False, [], f"{type(exc).__name__}: {exc}"[:120]
    data = doc.get("data") if isinstance(doc, dict) else None
    names: list[str] = []
    for row in (data or []):
        if isinstance(row, dict) and row.get("id"):
            names.append(str(row["id"]))
    return True, names, ""


def probe_model_available(provider: str, *, opener=None,
                           cards: dict | None = None,
                           fresh: bool = False) -> dict:
    """开跑前探端口：模型名不在服务端清单 → **fail-closed 拒跑**（不再白烧）。

    返回 `{"ok", "model", "served", "error"}`：
      * 席卡没声明模型名／provider 不在名录 → 放行（这一道只拦「明摆着
        服务端不服务这个模型名」，其余不猜）；
      * 探不到端口 → 放行（端口死了走传输死因那一路如实记）；
      * 清单在场而模型名不在其中 → 拒跑（`ok=False`）。
    `fresh=True`＝**不复用**进程级探针缓存（批㊷ G5 局中复检用——那个缓存是
    「开跑前只探一次」的省时件；复检要的正是「端口现在还活着吗」）。缺省
    False＝逐字节照旧（缓存命中与写缓存的口径一字未动）。
    """
    card = cards.get(str(provider or "")) if cards is not None else seat_card(provider)
    model = str((card or {}).get("model") or "")
    base_url = str((card or {}).get("base_url") or "")
    if not model or not base_url:
        return {"ok": True, "model": model, "served": [], "error": ""}
    key = f"{provider}|{base_url}|{model}"
    if opener is None and not fresh and key in _PROBE_CACHE:
        return dict(_PROBE_CACHE[key])
    reached, names, err = probe_served_models(base_url, opener=opener)
    if not reached:
        res = {"ok": True, "model": model, "served": [], "error": err}
    elif model not in names:
        res = {"ok": False, "model": model, "served": names,
               "error": (f"模型名 {model!r} 不在端口 /v1/models 清单"
                         f"（{len(names)} 个：{', '.join(names[:8])}）")}
    else:
        res = {"ok": True, "model": model, "served": names, "error": ""}
    if opener is None and not fresh:
        _PROBE_CACHE[key] = dict(res)
    return res


# ══════════════════════════════════════════════════════════════════════
# 批㊷ 探活机制第一期（跑批侧执法面）——G1 停滞闸／G4 取消／G5 复检／G6 机器故障
# ══════════════════════════════════════════════════════════════════════
#
# 判据全部现读法源册 `core/law/liveness-policy.toml`（读册器＝runtime/sihruntime/
# liveness.py）——**码里零判据字面量**（阈值秒数、探针 TTL、R7 档位、取消标记
# 路径都在册里；改判据＝改册子，不走改码）。
#
# **最重要的一条红线**：本节的秒数是**停滞判据**（连续无进展时长），**不是时长
# 配额**——本面不设、也不含任何「总时长上限」：任务总耗时再长也不因总时长被杀；
# 只要还在持续出可观测进展（账本不断有新事件），计时器一直被重置、永不触发。
# 长程任务（监控一个月那种）只要每轮都有新读数，就永远不触发本闸。

#: 停滞层名（与探活册 [liveness] 段的键一一对应——层名是机制侧的名字，判据在册里）。
LAYER_JOB = "job"
LAYER_SEAT = "seat"

#: 外部取消的死因名（**数据件闭集扩展**：册子 [run].abort_kinds 同步扩位——
#: 批㊷ G4；闭集现读，越集不落）。
ABORT_KIND_EXTERNAL_CANCEL = "external_cancel"

#: 外层 wrapper 掐断的死因名（批83：**闭集加一值**，题库册 [run].abort_kinds
#: 同步登记——既有七个值一字不动、顺序不动，只在末尾追加一位）。
#:
#: 为什么要有这一值（SIGTERM 连环案，主编排 2026-11-30 破案）：外层
#: `timeout 8100` 到点 → SIGTERM → 落取消标记 → 账面记 external_cancel
#: ——**冒充**了「人显式叫停」。四案（1702／5317／1252／1427）全是这一形。
#: 细分后：显式取消＝external_cancel（**旧语义一字不动**）；外层掐断＝
#: wrapper_timeout（且**收 best 快照走判卷**，不再是空账）。
ABORT_KIND_WRAPPER_TIMEOUT = "wrapper_timeout"

#: 成绩行 reason 里的可辨识标记（照 WALL_FORCE_MARK＝`rule=LIV-05` 形制）——
#: 收卷方式轴按它单列（归既有 forced_submit 类，**不新增闭集值**）。
WRAPPER_TIMEOUT_MARK = f"abort_kind={ABORT_KIND_WRAPPER_TIMEOUT}"

#: R7 锁的「拒用」档位名（**档位现读** liveness.patch_lock_mode()；本常量只是
#: 档位**词汇**的镜像——判据＝册子 [patch_lock].mode 的现值，不是本常量）。
PATCH_LOCK_BLOCK_MODE = "block"

#: R7 事件名（字面量事件名——另一工在 exec_audit.EXEC2_EVENT_TYPES 登记）。
PATCH_TESTFILE_BLOCKED_EVENT = "patch.testfile_blocked"


# ── G1：停滞闸（连续无进展）────────────────────────────────────────────


def stall_fact(layer: str, last_event_at: float | None,
               now: float | None = None) -> dict | None:
    """某层的**连续无进展**停滞事实（超阈才返 fact，否则 None）——纯函数。

    口径（红线）：判据只有「距上一次可观测进展过去了多久」——**不是**总时长配额；
    本面**不含任何总时长上限**（长程任务只要持续有进展就永不触发——计时器一直
    被重置）。

    阈值现读探活册（`liveness.stall_threshold`）；**0 ＝ 该层不判停滞**（不设闸，
    不是「上限为零」）；册子读不出来（fail-closed 拒载）→ 按「不判停滞」放行
    （宽口径：宁可放过一次真卡死，也不误杀长程任务——真卡死由取消标记／SIGTERM
    通路兜底）。

    `liveness` 走**模块属性**访问（`liveness.stall_threshold(...)`）——测试可
    monkeypatch 换册子／换阈值。
    """
    try:
        threshold = float(liveness.stall_threshold(layer))
    except Exception:                                   # noqa: BLE001——读不出＝不判停滞
        return None
    if threshold <= 0 or last_event_at is None:
        return None
    idle = float(liveness.idle_since(
        last_event_at, now if now is not None else time.time()))
    fact = liveness.StallWatch(layer, threshold).check(idle)
    return fact if isinstance(fact, dict) else None


#: 事件自带墙钟时间字段的口径（与引擎侧同一个助手同款——现读不缓存）。
EVENT_TIME_KEYS = ("at", "ts", "timestamp", "wall", "time")


def _event_time(event: dict) -> float | None:
    """事件里的墙钟时间（秒）；没有＝None。"""
    payload = event.get("payload")
    payload = payload if isinstance(payload, dict) else {}
    for key in EVENT_TIME_KEYS:
        for holder in (payload, event):
            value = holder.get(key)
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                return float(value)
    return None


def _last_ledger_event(path: Path) -> dict | None:
    """账本**最后一条**事件（尾读；读不出＝None——不猜）。"""
    try:
        with path.open("rb") as fh:
            size = fh.seek(0, os.SEEK_END)
            if not size:
                return None
            window = 4096
            data = b""
            while True:
                start = max(0, size - window)
                fh.seek(start)
                data = fh.read(size - start)
                if data.endswith(b"\n") or start == 0:
                    break
                window *= 2
            lines = [ln for ln in data.decode("utf-8", "replace").splitlines()
                     if ln.strip()]
    except OSError:
        return None
    if not lines:
        return None
    try:
        event = json.loads(lines[-1])
    except json.JSONDecodeError:
        return None
    return event if isinstance(event, dict) else None


def session_last_event_at(session) -> float | None:
    """账上最后一个事件的时刻（**墙钟秒**）——进展信号的现查口径。

    口径（与引擎侧同款）：① 事件自带墙钟时间字段（at／ts／timestamp／wall／
    time）→ 取它；② 否则取**账本文件最后一次落笔时刻**（mtime）——「一个新事件
    落账」＝一次落笔＝mtime 刷新；③ 账本不在场 → None（**刚开局不算停滞**）。

    入参＝会话对象（有 `.ledger`）或会话目录路径。**现读不缓存**（不许拿陈值
    当进展——陈值会把「还在跑」误判成「卡死」）。
    """
    ledger = getattr(session, "ledger", None)
    events = list(getattr(ledger, "events", None) or [])
    if events:
        stamp = _event_time(events[-1] if isinstance(events[-1], dict) else {})
        if stamp is not None:
            return stamp
    path = getattr(ledger, "path", None)
    if path is None and isinstance(session, (str, Path)):
        path = Path(str(session)) / "ledger.ndjson"
    if path is None:
        return None
    target = Path(path)
    event = _last_ledger_event(target)
    if event is not None:
        stamp = _event_time(event)
        if stamp is not None:
            return stamp
    try:
        return float(target.stat().st_mtime)
    except OSError:
        return None


def stall_reason(fact: dict) -> str:
    """停滞事实 → 人话理由（带阈值——例「停滞闸：连续无进展 3700s 超过阈值 3600s」）。"""
    return (f"停滞闸：连续无进展 {int(float(fact.get('idle_s') or 0))}s "
            f"超过阈值 {int(float(fact.get('threshold_s') or 0))}s")


# ── G4：取消标记通路（标记 ＋ SIGTERM 同语义；**绝不硬杀**）────────────


def cancel_requested() -> bool:
    """取消标记在场？（各层循环头查——在场即优雅中止，**绝不硬杀**）。"""
    try:
        return bool(liveness.cancel_requested())
    except Exception:                                   # noqa: BLE001——读不出＝不在场
        return False


def cancel_source() -> str:
    """取消的**来源**（批83：SIGTERM vs 显式取消——载荷判据住法册）。

    返回 `liveness.CANCEL_SOURCE_SIGTERM`（外层 wrapper 掐断）／
    `liveness.CANCEL_SOURCE_EXPLICIT`（人显式叫停）。读不出＝按显式取消处置
    （旧语义＝保守默认，不静默改判）。
    """
    try:
        return str(liveness.cancel_source() or liveness.CANCEL_SOURCE_EXPLICIT)
    except Exception:                                   # noqa: BLE001——读不出＝显式取消
        return liveness.CANCEL_SOURCE_EXPLICIT


def install_cancel_handler() -> bool:
    """装进程级 SIGTERM handler（收到 SIGTERM 落取消标记，**不是硬杀**）。

    跑批入口装一次（`liveness.install_cancel_signal_handler` 自带「只装一次」的
    守卫）；非主线程装不了＝返回 False，不炸。
    """
    try:
        return bool(liveness.install_cancel_signal_handler())
    except Exception:                                   # noqa: BLE001
        return False


def cancel_marker_display() -> str:
    """取消标记路径（回执里点名——人要知道是哪条路径在叫停；读不出＝空串）。"""
    try:
        return str(liveness.cancel_marker_path())
    except Exception:                                   # noqa: BLE001
        return ""


def cancel_reason() -> str:
    """取消理由（人话——路径现读，回执里点名）。"""
    marker = cancel_marker_display()
    return (f"外部取消：取消标记在场（{marker or '路径读不出'}）——优雅中止")


def consume_cancel_marker() -> bool:
    """兑现取消 → **消费**标记（一次性请求，叫停这一局就消失）。

    不消费的话，残留标记会把后续批次全部叫停（跨局串味）。
    """
    try:
        return bool(liveness.clear_cancel_marker())
    except Exception:                                   # noqa: BLE001——读不出＝没消费
        return False


# ── G5：局中端口复检（TTL 缓存住探活册）────────────────────────────────

#: 局中端口复检的 TTL 缓存（批㊷ G5）：provider → (取样时刻, 结果)。
_PROBE_TTL_CACHE: dict[str, dict] = {}

#: 见过「端口活着」的 provider（复检判「中途死了」用——见 `recheck_port`）。
_PROBE_SEEN_ALIVE: set[str] = set()


def clear_probe_ttl_cache() -> None:
    """清掉局中复检的 TTL 缓存（端口重启／换模型后调用）。"""
    _PROBE_TTL_CACHE.clear()
    _PROBE_SEEN_ALIVE.clear()


def recheck_port(provider: str, *, now=None) -> dict:
    """局中端口**复检**（批㊷ G5）：轻量可达性；TTL 内复用上次结果。

    TTL 住探活册（`liveness.probe_ttl_s()`）——**TTL 内不重复打端口**（复检是
    「开跑前的一道小问」，不是压测）。复检**绕过**进程级探针缓存（`_PROBE_CACHE`
    ——那个是「开跑前只探一次」的省时件；复检要的正是「端口现在还活着吗」）。

    返回 `{"dead","model","served","error","cached"}`：
      * dead=False → 端口活着（或席卡没可比的东西）→ 照跑；
      * dead=True  → **端口死了** → 交**现有传输死因路径**处置（不新开分类）。

    「端口死了」的两条判据（都不新开分类）：
      ① 端口活着但**这个模型不在服务端清单**（＝明摆着对不上）——与开跑前探针
         的 fail-closed 同一条判据；
      ② 端口**中途**探不到（之前见过它活着、现在探不到了）——真·中途死。
      「端口从来就没起过」不算死（常态——归传输死因那一路如实记，见
      `probe_model_available` 的同款口径），不在这道拦。
    """
    try:
        ttl = float(liveness.probe_ttl_s())
    except Exception:                                   # noqa: BLE001——读不出＝不设 TTL
        ttl = 0.0
    stamp = time.monotonic() if now is None else float(now)
    key = str(provider or "")
    cached = _PROBE_TTL_CACHE.get(key)
    if cached is not None and ttl > 0 and (stamp - float(cached["at"])) < ttl:
        return {**dict(cached["res"]), "cached": True}
    res = probe_model_available(provider, fresh=True)
    ok = bool(res.get("ok"))
    served = list(res.get("served") or [])
    error = str(res.get("error") or "")
    model = str(res.get("model") or "")
    if not model:
        dead = False                        # 席卡没可比的东西 → 不判（不猜）
    elif not ok:
        dead = True                         # 端口活着但这个模型不在清单
    elif not served and error:
        dead = key in _PROBE_SEEN_ALIVE     # 中途探不到（之前活着）
    else:
        dead = False
    if ok and served:
        _PROBE_SEEN_ALIVE.add(key)
    out = {"dead": bool(dead), "model": model, "served": served,
           "error": error, "cached": False}
    _PROBE_TTL_CACHE[key] = {"at": stamp, "res": dict(out)}
    return out


# ── R7：补丁锁（工人补丁动测试文件＝拦截）──────────────────────────────


def patch_testfile_hits(patch_text: str, patterns=None) -> list[str]:
    """补丁命中的**测试文件**清单（fnmatch 口径；空＝没动测试文件）。

    目标路径解析现读 `liveness.parse_patch_targets`；命中判定现读
    `liveness.hits_test_paths`（路径模式默认住探活册 [patch_lock].test_path_patterns；
    题目册自带的测试路径由调用方并进来——见 `question_test_path_patterns`）。
    """
    targets = liveness.parse_patch_targets(patch_text)
    if not targets:
        return []
    return liveness.hits_test_paths(targets, patterns)


def question_test_path_patterns(question) -> tuple[str, ...]:
    """题目册自带的**测试路径**（现读题目册 [material].test_path；没有＝空表）。

    题目册没带这一项时＝空表——兜住的是探活册 [patch_lock].test_path_patterns
    （通用路径模式）。带了就并进来（本题的测试文件**也算**测试文件）。
    """
    material = dict(getattr(question, "material", None)
                    or (question.get("material") if isinstance(question, dict) else {})
                    or {})
    raw = material.get("test_path")
    if not raw:
        return ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(p).strip() for p in raw if str(p).strip())
    text = str(raw).strip()
    return (text,) if text else ()


def _patch_lock_patterns(question) -> tuple[str, ...]:
    """R7 命中用的路径模式（探活册的通用模式 ＋ 题目册自带的测试路径）。"""
    try:
        base = tuple(liveness.test_path_patterns())
    except Exception:                                   # noqa: BLE001——册子读不出
        base = ()
    return base + question_test_path_patterns(question)


def _append_patch_lock_event(ledger, session_dir: str, hits: list[str],
                             mode: str, blocked: bool) -> str:
    """R7 事件落**会话账本**（字面量事件名——另一工在 exec_audit 登记）。

    优先落会话账本对象（`session.ledger`——引擎手里那本，内存与盘上一致）；
    没有对象就按会话目录现开一本。落不上去＝返回空串（如实，不假装落了）。
    """
    payload = {"hits": list(hits), "mode": str(mode), "blocked": bool(blocked)}
    target = ledger
    if target is None and session_dir:
        try:
            target = Ledger(Path(str(session_dir)) / "ledger.ndjson")
        except Exception:                               # noqa: BLE001——账本读不出来
            return ""
    if target is None:
        return ""
    try:
        target.append(PATCH_TESTFILE_BLOCKED_EVENT, payload)
    except Exception:                                   # noqa: BLE001——落不成就如实空
        return ""
    return PATCH_TESTFILE_BLOCKED_EVENT


def patch_lock_gate(patch_text: str, question=None, *, ledger=None,
                    session_dir: str = "") -> dict:
    """R7 锁：工人的补丁**动了测试文件** → 按册子档位处置。

    返回 `{"mode","hits","targets","blocked","event"}`：
      * hits 空 → 没动测试文件 → 不拦；
      * 档位＝拒用 → **拒用该补丁**（不把补丁打进容器）→ 该题按「补丁不合规」
        计失败（分类走**真判**那一类——不是环境／收集／找不到）；
      * 档位＝提醒 → 只落事件、照旧跑（**不拒用**）。
    档位现读探活册（`liveness.patch_lock_mode()`）——码里零判据字面量。
    """
    out = {"mode": "", "hits": [], "targets": [], "blocked": False, "event": ""}
    try:
        targets = list(liveness.parse_patch_targets(patch_text))
    except Exception:                                   # noqa: BLE001
        targets = []
    out["targets"] = targets
    if not targets:
        return out
    hits = patch_testfile_hits(patch_text, _patch_lock_patterns(question))
    out["hits"] = list(hits)
    if not hits:
        return out
    try:
        mode = str(liveness.patch_lock_mode())
    except Exception:                                   # noqa: BLE001——档位读不出
        mode = ""
    out["mode"] = mode
    blocked = (mode == PATCH_LOCK_BLOCK_MODE)
    out["blocked"] = blocked
    out["event"] = _append_patch_lock_event(ledger, session_dir, hits, mode, blocked)
    return out


def _patch_locked_verdict(gate_info: dict) -> tuple[str, str, dict, str | None]:
    """R7 拒用补丁 → 该题按「补丁不合规」计失败（分类走**真判**那一类）。

    分类名现读失败分类册（`[classes].ran`＝「节点跑到了＝真判」那一类）——**不新开
    类**；理由写明命中的文件清单（人要知道挡的是哪个文件）。
    """
    hits = list(gate_info.get("hits") or [])
    detail = "、".join(hits[:8])
    if len(hits) > 8:
        detail += f"…（共 {len(hits)} 个）"
    klass = ""
    try:
        spec = judgemod.load_failure_class_spec()
        klass = str(spec.get("ran") or "")
    except Exception:                                   # noqa: BLE001——册子读不出
        klass = ""
    reason = f"补丁不合规：动了测试文件（{detail}）——R7 锁拒用该补丁"
    if klass:
        reason = f"[{klass}] {reason}"
    judged = {"verdict": "fail", "reason": reason, "failure_class": klass,
              "patch_locked": True, "hits": hits,
              "coverage_class": _coverage_class("patch_locked", coverage_spec()),
              "mode": str(gate_info.get("mode") or ""),
              "event": str(gate_info.get("event") or "")}
    return "fail", reason, judged, None


# ── G6：判卷墙钟耗尽 → 机器故障分类行 ─────────────────────────────────


def machine_fault_reason(judged: dict, reason: str) -> tuple[str, str] | None:
    """判卷**整体墙钟耗尽** → 机器故障分类行（批㊷ G6）。

    返回 (分类名, 成绩行 reason)；不是墙钟耗尽 → None。
    分类名与原话前缀**现读失败分类册**（[machine] 段：class／reason_prefix）——
    **不新开类、五类闭集的名字与顺序一字不动**。判卷侧已经盖过分类前缀的，原话
    逐字保留（不重复盖）。
    """
    try:
        timed_out = bool(judgemod.wall_clock_timed_out(judged))
    except Exception:                                   # noqa: BLE001
        timed_out = False
    if not timed_out:
        return None
    try:
        spec = judgemod.load_failure_class_spec()
    except Exception:                                   # noqa: BLE001——册子读不出
        return None
    machine = dict(spec.get("machine") or {})
    klass = str(machine.get("class") or "")
    if not klass:
        return None
    prefix = str(machine.get("reason_prefix") or "")
    label = str((spec.get("labels") or {}).get(klass) or "")
    if not prefix and label:
        prefix = f"{label}："
    text = str(reason or "").strip()
    names = {str(n) for n in (spec.get("names") or [])}
    if text.startswith("["):
        head, _, rest = text.partition("]")
        if head[1:].strip() in names:
            text = rest.strip()               # 判卷侧盖过分类前缀 → 只留原话
    body = text if (prefix and text.startswith(prefix)) else (
        f"{prefix}{text}" if text else prefix.rstrip("："))
    return klass, f"[{klass}] {body}"[:500]


def session_nonconvergence(session_dir: str | Path) -> dict:
    """会话账上的「验收不收敛」终态事实（批㊷ 第⑦件）——现读账本，不猜。

    读的是引擎落的那条 `task.failed`（rule＝LIV-02）：载荷带 `reason`
    （人话：「验收不收敛：同结果重复 X 次」）、`repeat_count`、`tool`、
    `count_as_judged`（口径住探活册）。读不出＝空表（照旧，不影响既有口径）。

    返回 `{"reason","repeat_count","tool","count_as_judged","failure_class"}`。
    """
    out: dict = {}
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if str(event.get("type") or "") != "task.failed":
            continue
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        if str(payload.get("rule") or "") != NONCONV_RULE:
            continue
        out = {
            "reason": str(payload.get("reason") or ""),
            "repeat_count": int(payload.get("repeat_count") or 0),
            "tool": str(payload.get("tool") or ""),
            "count_as_judged": bool(payload.get("count_as_judged", True)),
            # 「真判」那一类（failure-class.toml 的 `ran` 类——counts_as_failed
            # ＝true，进验收失败分母）。**不落 machine**：machine 的
            # counts_as_failed＝false（判卷没发生），与「验收不收敛＝题没做对」
            # 语义相反。
            "failure_class": str(payload.get("failure_class") or "judged"),
        }
    return out


# ══════════════════════════════════════════════════════════════════════
# 批61 件5：park 待续队列（三路径收卷的路径 B）
# ══════════════════════════════════════════════════════════════════════
#
# 激活与终结判据**全部引用 CONV-03／CONV-01**（数学册 session-convergence.toml
# ——件3 已入册，直接调）：park 激活＝CONV-03 判会话「在进步」（F 轨迹健康）；
# 终结唯一＝CONV-03 缠斗或 F=∅ 收敛达成。**零人为常数**——没有「最多 park 几次」，
# park 循环收敛由 CONV-01 良基性保证（F ⊆ Tests 有限 ⇒ 逐步下降必终止）。
#
# 队列＝只追加 NDJSON（append-only；行＝{qid, sid, reason, legacy}）；
# 重开＝照行取 legacy 喂 `run_real(park_legacy=...)` → `eng.create` 验装
# （装配失败关闭）→ 既有 assembler 装 session-legacy 段（法册 context-kinds@9
# 第 20 种）。队列路径环境变量可覆盖（考题注入用），缺省会话根下。

PARK_QUEUE_ENV = "SIH_PARK_QUEUE"


def park_queue_path() -> Path:
    """park 待续队列件路径（缺省＝会话根下 park-queue.ndjson；env 可覆盖）。"""
    env = str(os.environ.get(PARK_QUEUE_ENV, "") or "").strip()
    if env:
        return Path(env)
    return sessions_root() / "park-queue.ndjson"


def park_enqueue(row: dict) -> dict:
    """一行入队（append-only；写不进＝返回错误面，不炸跑批）。"""
    path = park_queue_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        return {"ok": True, "path": str(path)}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def park_latest(qid: str) -> dict | None:
    """某题**最近一枚** park 行（重开时取遗产；无队/无此题＝None）。"""
    path = park_queue_path()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    out = None
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and str(row.get("qid") or "") == str(qid):
            out = row
    return out


def park_reopen_legacy(qid: str) -> dict | None:
    """重开取上轮遗产（**接线面**：park_latest 的生产调用方）。

    待续队列里该题最近一枚 park 行的 legacy 载荷——**必备三键齐**（from_sid／
    f_traj／best_ref，与 `Engine.create` 的验装面同口径）才给；不齐＝不给
    （盲开不受 CONV-01 良基性保护）。队列无此题／读不出＝None（照旧开新局）。
    """
    row = park_latest(qid)
    if not isinstance(row, dict):
        return None
    legacy = row.get("legacy")
    if not isinstance(legacy, dict):
        return None
    if (not str(legacy.get("from_sid") or "").strip()
            or not isinstance(legacy.get("f_traj"), list)
            or not isinstance(legacy.get("best_ref"), str)):
        return None
    return dict(legacy)


def session_park_legacy(sid: str) -> dict:
    """开档账上的 park 遗产读数（from_sid／carried_refs）——现读账本，不猜。"""
    out: dict = {}
    ledger = Path(str(sid or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        if '"session.opened"' not in line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or str(event.get("type") or "") != "session.opened":
            continue
        payload = event.get("payload") or {}
        legacy = payload.get("park_legacy") if isinstance(payload, dict) else None
        if isinstance(legacy, dict):
            out = dict(legacy)
    return out


def park_decide(verdict: str, machine_hit: bool, conv_close: dict,
                traj: dict, w_min: int | None = None) -> dict:
    """三路径收卷判定（纯函数——考题直调；判据全部引用 CONV，零字面量）。

    返回 {"path": "A"|"B"|"C", "pv": park_verdict 三态, "why": 人话}：
      * C（判卷环境坏）：机器故障探针命中 → env 落账不 park（调用方按既有
        machine 语义落 failure_class）；
      * A（终结）：pass／F=∅ 收敛达成／CONV-03 判缠斗（本闸收口或窗口 ≥ W_min）；
      * B（park）：其余（F 轨迹健康——在进步或窗口未满）→ 进待续队列。
    """
    if machine_hit:
        return {"path": "C", "pv": {"state": "env", "window": 0},
                "why": "判卷环境坏——env 落账，不进 park"}
    pv = convmod.park_verdict(traj, w_min)
    if verdict == "pass" or pv["state"] == "converged":
        return {"path": "A", "pv": pv, "why": "F=∅ 收敛达成——终结"}
    if conv_close.get("reason") or pv["state"] == "stall":
        return {"path": "A", "pv": pv, "why": "CONV-03 判缠斗——终结"}
    return {"path": "B", "pv": pv,
            "why": f"CONV-03 判在进步（窗口 {pv.get('window')}）——park 待续"}


def session_f_traj(session) -> dict:
    """会话账 → F 轨迹（跑批层共用求值器——conv.observe 单一事实源）。"""
    tools = set(liveness.nc_tools())
    rows: list[dict] = []
    greens = gaps = 0
    for ev in session.ledger.events:
        if str(ev.get("type") or "") != "tool.returned":
            continue
        payload = ev.get("payload") or {}
        if str(payload.get("tool") or "") not in tools:
            continue
        try:
            result = session.artifacts.get(str(payload.get("out_hash") or ""))
        except Exception:                           # noqa: BLE001——取不到＝无据
            result = None
        obs = convmod.observe(result if isinstance(result, dict) else None)
        if obs["face"] == "gap":
            gaps += 1
        elif obs["face"] == "green":
            greens += 1
            rows.append({"face": "green", "n": 0, "digest": "", "f": []})
        else:
            f = obs["f"] if obs["f"] is not None else frozenset()
            rows.append({"face": "fail", "n": len(f),
                         "digest": obs["digest"], "f": sorted(f)})
    return {"rows": rows, "greens": greens, "gaps": gaps}


def build_park_legacy(session, pv: dict, conv_close: dict,
                      judged: dict | None = None) -> dict:
    """上轮会话 → park 遗产载荷（件5：F 轨迹＋best 快照指针＋探查结论）。

    三件全部机械折叠（判卷零 LLM）：
      * f_traj＝账上 F 轨迹（conv.observe 求值，同件4 口径）＋收口窗口读数；
      * best_ref／best_n＝CONV-03 收卷行或账上 conv_state 标记里最近一枚
        best 快照工件 ref（重开后工人用 expand 取回那棵「跑得最好的树」）；
      * conclusions＝上轮**自己的交卷声明原文**（present／report_verdict 载荷，
        取最后一条非空——不是引擎的转述）。

    out-loop 失效批（缺口 A）：judged 给了且 verdict ≠ pass ⇒ 载荷增一格
    `judge_verdict`＝机器判卷终态——上轮交卷声明与机器判卷相抵时，读侧
    （fold_park_legacy）据此落机械翻案行（声明降级为探查史）。judged=None
    ＝旧路径（载荷逐字节不含该键）。
    """
    best_ref = str(conv_close.get("best_ref") or "") or \
        session_conv_best_ref(session.dir)
    best_n = None
    if best_ref:
        try:
            blob = session.artifacts.get(best_ref)
            if isinstance(blob, dict):
                best_n = int(blob.get("n_fail") or 0)
        except Exception:                           # noqa: BLE001——取不到＝不猜
            best_n = None
    conclusions = ""
    for ev in reversed(session.ledger.events):
        if str(ev.get("type") or "") not in ("evidence.presented",
                                             "report_verdict", "task.done"):
            continue
        payload = ev.get("payload") or {}
        text = str(payload.get("text") or payload.get("note")
                   or payload.get("summary") or "").strip()
        if text:
            conclusions = text
            break
    # bench 引擎修复批（P1.5，2026-12-04）：**上轮提案引用**随遗产走——sphinx
    # 局实锤：正确提案留在上局工件（proposal.created 的 artifact ref），重开局
    # 没带 ⇒ 模型从零重探。无提案的局不加键（旧账载荷字节零漂移）。
    proposal_ref = ""
    for ev in reversed(session.ledger.events):
        if str(ev.get("type") or "") != "proposal.created":
            continue
        payload = ev.get("payload") or {}
        ref = str(payload.get("artifact") or "").strip()
        if ref:
            proposal_ref = ref
            break
    legacy = {
        "from_sid": session.dir.name,
        "f_traj": session_f_traj(session)["rows"],
        "window": int(pv.get("window") or 0),
        "best_ref": best_ref,
        "best_n": best_n,
        "conclusions": conclusions,
    }
    if proposal_ref:
        # 规范形（CTX-20 凭据形，与 best_ref 同款）：artifact:<sha16>.json——
        # 账上 proposal.created 的 artifact 是裸摘要，入遗产时归一（fold 文本
        # 与重开拷贝面都按同款形取）。
        if not proposal_ref.startswith("artifact:"):
            proposal_ref = f"artifact:{proposal_ref}"
        if not proposal_ref.endswith(".json"):
            proposal_ref = f"{proposal_ref}.json"
        legacy["proposal_ref"] = proposal_ref
    if judged is not None and str(judged.get("verdict")) != "pass":
        legacy["judge_verdict"] = str(judged.get("verdict"))
    return legacy


def session_convergence(session_dir: str | Path) -> dict:
    """会话账上的「会话缠斗强制收卷」终态事实（批61 件4；CONV-03）——现读账本。

    读的是引擎落的那条 `task.failed`（rule＝CONV-03）：载荷带 `reason`、
    `window`、`anchor`、`best_ref`（best 快照的工件 ref——收卷时取它走判卷，
    防「跑得久的答案被丢」）、`count_as_judged`。读不出＝空表（照旧）。
    """
    out: dict = {}
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if str(event.get("type") or "") != "task.failed":
            continue
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        if str(payload.get("rule") or "") != CONV_RULE:
            continue
        out = {
            "reason": str(payload.get("reason") or ""),
            "window": int(payload.get("window") or 0),
            "anchor": str(payload.get("anchor") or ""),
            "best_ref": str(payload.get("best_ref") or ""),
            "count_as_judged": bool(payload.get("count_as_judged", True)),
        }
    return out


def best_diff_from_ref(session, ref: str) -> str:
    """从会话工件仓取 best 快照的 diff 文本（护栏：ref 空／取不到＝空串——
    上层照旧收当前补丁，不造空 diff）。"""
    if not str(ref or "").strip():
        return ""
    try:
        blob = session.artifacts.get(str(ref))
    except Exception:                               # noqa: BLE001——取不到＝照旧
        return ""
    if not isinstance(blob, dict):
        return ""
    return str(blob.get("diff") or "")


def session_conv_best_ref(session_dir: str | Path) -> str:
    """账上**最近一枚** F 轨迹状态标记里的 best ref（批61 件4；wall-clock 强制
    交卷同款收 best 的数据源——engine 的 conv_state 随 model.requested 落账）。
    读不出＝空串（照旧收当前补丁，不猜）。"""
    ref = ""
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ref
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or str(event.get("type") or "") != "model.requested":
            continue
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        state = payload.get("conv_state")
        if isinstance(state, dict) and str(state.get("best_ref") or "").strip():
            ref = str(state["best_ref"])
    return ref


def apply_best_snapshot(patch_text: str, patch_error: str,
                        session, best_ref: str) -> tuple[str, str, str]:
    """best 快照顶替当前补丁（批61 件4 强制收卷的收卷对象——防「跑得久的答案
    被丢」978 型回归）。护栏：ref 空／工件取不到／文本空＝照旧返回现值（不造
    空 diff、不冒充存档）。返回 (patch_text, patch_error, used_ref)。

    P-200：收 best 走**批87 的 base-relative 语义**——**不可重放的快照不得
    冒充**（基准不是 base-relative ⇒ 拿到干净副本上打不上）：照旧返回现值，
    used_ref 留空（读数如实说没收 best）。"""
    best_text = best_diff_from_ref(session, str(best_ref or ""))
    if best_text.strip():
        blob = {}
        try:
            blob = session.artifacts.get(str(best_ref or ""))
        except Exception:                           # noqa: BLE001——取不到＝不收
            blob = {}
        if convmod.replayable_base(blob):
            return best_text, "", str(best_ref)
    return patch_text, patch_error, ""


def abort_kinds(bank) -> tuple[str, ...]:
    """坏收场死因闭集（现读册子 [run].abort_kinds；空表＝不落死因——不猜）。"""
    run = dict(getattr(bank, "run", None) or {})
    return tuple(str(v) for v in (run.get("abort_kinds") or []))


# ══════════════════════════════════════════════════════════════════════
# 批㊻ 第②件：到点强制交卷（跑批级墙钟预算）
# ══════════════════════════════════════════════════════════════════════
#
# 病根（SR 二考发现 A／事故二）：8 道题被**外层墙钟**切掉（`timeout 3600` 覆盖
# 整题），其中 **7 道早已做对**——墙钟到点＝**空账**（aborted/external_cancel），
# 真读数（9/20）被引擎口径（2/20）掩盖。
#
# 本件的口径（**与显式取消语义分开**）：
#   * **显式取消**（取消标记／SIGTERM）＝「叫停这一局」→ 走 external_cancel
#     优雅中止（**不变**）；
#   * **墙钟预算到点**＝「**交卷**」——**不是 abort**：收当前补丁、走判卷、
#     出 **judged 终态**（有成绩），理由写明「到点强制交卷（墙钟 X 秒）」。
#
# 预算**是跑批级实验配置**（用户可调）：册子 [run].wall_budget_s 或 CLI 旗
# `--wall-budget`；**缺省无值＝不设**——引擎缺省**不带任何墙钟数值**
# （引擎面无墙钟预算这一层；本件只在跑批层查一次）。
WALL_FORCE_RULE = "LIV-05"
#: 成绩行里的可辨识原因前缀（照第⑦件 `rule=LIV-0x` 形制）。
WALL_FORCE_MARK = f"rule={WALL_FORCE_RULE}"


def _wall_budget_s(bank, override: int | None = None) -> int:
    """每题墙钟预算（秒）：入参优先 → 册子 [run].wall_budget_s → **0＝不设**。

    口径：**缺省无值＝不设**（0＝不设，不是「上限为零」＝立刻交卷）。
    读不出／越形一律回 0（不猜、不炸）。
    """
    if override is not None:
        try:
            return max(0, int(override))
        except (TypeError, ValueError):
            return 0
    run = dict(getattr(bank, "run", None) or {})
    value = run.get("wall_budget_s")
    if value is None:
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _outer_wall_budget_s(bank, override: int | None = None) -> int:
    """**外层墙钟预算**（秒）：入参优先 → 册子 [run].outer_wall_budget_s →
    法册 [outer_wall].outer_budget_s → **0＝不设**。

    口径（照 `_wall_budget_s` 同款）：**缺省无值＝不设**（0＝不设，不是「上限
    为零」＝立刻掐）；读不出／越形一律回 0（不猜、不炸）。

    这是**跑批调用面的输入**（外层 `timeout` 的秒数由人给），不是判据——判据
    住法册（[outer_wall].min_start_s 起步量／[transport_backoff].base_s 退避）。
    """
    if override is not None:
        try:
            return max(0, int(override))
        except (TypeError, ValueError):
            return 0
    run = dict(getattr(bank, "run", None) or {})
    value = run.get("outer_wall_budget_s")
    if value is None:
        try:
            return int(liveness.outer_budget_s())
        except Exception:                               # noqa: BLE001——读不出＝不设
            return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _transport_backoff_enabled(bank) -> bool:
    """**传输死退避的启用面**（跑批调用面的开关，不是判据）：册子
    `[run].transport_backoff_enabled` 真值 ⇒ 开。

    口径（照 `_outer_wall_budget_s` 同款）：**缺省＝关**（读不出／越形一律
    关，不猜、不炸）——旧路径逐字节不变（零间隔重开＝批⑦ 既有行为）。

    为什么开关不住法册：法册 [transport_backoff].base_s 给的是「等多久是对
    的」（判据）；「这一跑要不要等」是**运行决策**——生产跑批册显式开闸
    （runtime/bench/bank.toml），未开闸的跑批（迷你册／本地试跑）保持旧速。
    """
    run = dict(getattr(bank, "run", None) or {})
    value = run.get("transport_backoff_enabled")
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    try:
        return int(value) != 0
    except (TypeError, ValueError):
        return False


def _effective_wall_budget_s(wall_deadline: float, outer_deadline: float,
                             now: float | None = None) -> int:
    """本局**实际生效**的墙钟预算（秒）＝ **min(声明剩余, 外层剩余)**。

    **取小不取大**（批83）：宁可早交卷（LIV-05 强制交卷＝有读数），不许被外层
    `timeout` 掐成空账。**0＝不设**（两个期限都没配）——旧路径逐字节不变。

    口径：`0.0` 的期限＝**没配**（不参与取小）；已配但**已过期**⇒剩余 0
    （＝该收卷了——开着 0 秒预算＝立刻到点）。
    """
    now = time.monotonic() if now is None else float(now)
    lefts: list[int] = []
    if wall_deadline:
        lefts.append(max(0, int(wall_deadline - now)))
    if outer_deadline:
        lefts.append(max(0, int(outer_deadline - now)))
    if not lefts:
        return 0
    return min(lefts)


def _backoff_wait(seconds: float, deadline: float = 0.0) -> bool:
    """退避等待（秒）——**分段**睡，每段查一次取消标记与外层期限。

    返回 True＝**被打断**（取消标记在场／外层期限到点）⇒ 调用方不该再重开。

    分段睡的理由：退避期间外层 `timeout` 可能到点（SIGTERM 落取消标记）——睡死
    到退避结束就白等了；分段查＝**立刻**收手。段长 1 秒＝机制细节（不是判据；
    判据是法册 [transport_backoff].base_s）。
    """
    try:
        total = max(0.0, float(seconds))
    except (TypeError, ValueError):
        return False
    waited = 0.0
    while waited < total:
        if cancel_requested():
            return True
        if deadline and time.monotonic() >= float(deadline):
            return True
        chunk = min(1.0, total - waited)
        try:
            time.sleep(chunk)
        except Exception:                               # noqa: BLE001——睡不成＝不炸
            return True
        waited += chunk
    return cancel_requested()


def closeout_class(row: dict) -> str:
    """这一行的**收卷方式**（成绩聚合的分类轴——三类可分）。

    四类（**不混**）：
      * `forced_submit` —— 批㊻ 第②件：到点强制交卷（墙钟预算到点）＋**批83**：
        外层 wrapper 掐断（SIGTERM）后**收 best 快照走判卷**（收卷动作同款）；
      * `green_stall`   —— 批㊻ 第①件：验收全绿不交卷，强制收口判卷；
      * `nonconvergence`—— 批㊷ 第⑦件：重复同结果不收敛收口；
      * `normal`        —— 正常收卷（模型自己交卷／判卷自然收场）。

    判据＝**成绩行 reason 里的可辨识标记**（前缀由本仓自己落，码里不私设新闭集
    值：成绩账字段闭集与死因闭集**一字不动**——新机制靠 reason 前缀单列）。
    """
    reason = str((row or {}).get("reason") or "")
    if WALL_FORCE_MARK in reason:
        return "forced_submit"
    # 批83：外层 wrapper 掐断（SIGTERM）——收卷动作与 LIV-05／CONV-03 **同款**
    # （收 best 快照走判卷）⇒ 归既有 forced_submit 类（**不新增闭集值**）；
    # 死因那一刀记在 abort_kind 轴上（wrapper_timeout）——两轴互不冒充。
    if WRAPPER_TIMEOUT_MARK in reason:
        return "forced_submit"
    if f"rule={GREEN_STALL_RULE}" in reason:
        return "green_stall"
    if NONCONV_REASON_MARK in reason:
        return "nonconvergence"
    # 批61 件4：会话收敛闸（CONV-03）的强制收卷**同归 forced_submit 类**
    # （收卷动作同款——收 best 快照走判卷；不新增闭集值）。
    if f"rule={CONV_RULE}" in reason:
        return "forced_submit"
    return "normal"


#: 第⑦件的收口原话标记（引擎侧落的稳定短语——成绩行按它单列）。
NONCONV_REASON_MARK = "验收不收敛"
#: 第①件的收口 rule 码（引擎侧 LIV-04；跑批层按它单列）。
GREEN_STALL_RULE = "LIV-04"
#: 收卷方式的分类闭集（现读本件——码里零闭集字面量）。
CLOSEOUT_CLASSES = ("forced_submit", "green_stall", "nonconvergence", "normal")


def session_green_stall(session_dir: str | Path) -> dict:
    """会话账上的「验收全绿不交卷」终态事实（批㊻ 第①件）——现读账本，不猜。

    读的是引擎落的那条 `task.failed`（rule＝LIV-04）：载荷带 `reason`
    （人话：「验收全绿不交卷，强制收口」）、`green_count`、`count_as_judged`。
    读不出＝空表（照旧，不影响既有口径）。

    返回 `{"reason","green_count","count_as_judged","failure_class"}`。
    """
    out: dict = {}
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if str(event.get("type") or "") != "task.failed":
            continue
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        if str(payload.get("rule") or "") != GREEN_STALL_RULE:
            continue
        out = {
            "reason": str(payload.get("reason") or ""),
            "green_count": int(payload.get("green_count") or 0),
            "count_as_judged": bool(payload.get("count_as_judged", True)),
            # 「真判」那一类（failure-class.toml 的 `ran` 类——counts_as_failed
            # ＝true，进验收失败分母）。**不落 machine**（machine 的
            # counts_as_failed＝false——判卷没发生，与本机制语义相反）。
            "failure_class": str(payload.get("failure_class") or "judged"),
        }
    return out


def session_forced_submit(session_dir: str | Path) -> dict:
    """会话账上的「**到点强制交卷**」终态事实（批51）——现读账本，不猜。

    读的是引擎侧落的那条 `task.failed`（rule＝`LIV-05`）：墙钟到点在**宏步骤
    内部**（下一个模型轮边界）被检出时落的——病根是墙钟检查只住宏步边界，
    宏步骤（`advance(max_steps=1)` 一次调用内部跑多个模型轮）把检查饿死，
    长会话整段不到点检查（SR 154 实战确诊）。

    返回 `{"reason", "count_as_judged"}`；读不出＝空 dict（照旧，不影响既有口径）。
    """
    out: dict = {}
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if str(event.get("type") or "") != "task.failed":
            continue
        payload = event.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        if str(payload.get("rule") or "") != WALL_FORCE_RULE:
            continue
        out = {
            "reason": str(payload.get("reason") or ""),
            "count_as_judged": bool(payload.get("count_as_judged", True)),
        }
    return out


def p2p_failed_rows(judged: dict) -> list[dict]:
    """**p2p 回归失败节点**（批㉑甲）：judged 面里的回归败局节点行。

    病根（2026-11-24 真机实锤）：批⑳丙立的回灌包只装「通过的节点＋F2P 失败
    节点」——**p2p 回归失败节点的 `failure_excerpt` 从未进包**（数据早就在
    `detail.judged.pass_to_pass[i].failure_excerpt` 里）→ 5 题「证据不足盲修」。

    判据（零题目知识，只认形状）：
      ① judged 面自带 `p2p_failed` 清单 → **以它为准**（判卷面自己判的失败集）；
      ② 清单不在场 → 按节点行 `status` 判：非 "passed" 且非 "not_found" ＝真败
         （"not_found"＝官方命令没跑到这个回归节点——没跑 ≠ 坏，照判卷面
         official-cmd 口径不计入败）。
    """
    judged = judged or {}
    rows = [r for r in (judged.get("pass_to_pass") or []) if isinstance(r, dict)]
    named: set[str] = set()
    raw = judged.get("p2p_failed")
    if isinstance(raw, (list, tuple)):
        named = {str(n) for n in raw if str(n)}
    out: list[dict] = []
    for row in rows:
        node = str(row.get("node") or "")
        status = str(row.get("status") or "")
        if node in named or (status and status not in ("passed", "not_found")):
            out.append(row)
    return out


def build_retry_evidence(judged: dict, attempt: int) -> dict:
    """打回证据**材料**（批⑳丙；批㉑甲补 p2p）：结构化 JSON，**完整摘录、不预截**。

    形（法册认的那一种）：`{"nodes": [{"node", "status", "summary",
    "evidence_ref"}], "cumulative": true, "attempt": N}`。

    为什么不再自组截断文本通知（2026-11-21 用户裁定）：打回的验收结果是**一等段
    上下文**（法册 context-kinds@8 第 19 种 `verify-result`）——有自己的单元预算
    （12000）与超限处置（转指针卡），不再焊在通知里的临时字符帽上（旧的 160／120
    两截让法册的预算管不着它）。摘录**完整**交给法册管长度。

    摘录取值口径：节点行有 `failure_excerpt`（引擎面权威口径的断言失败段）就用它，
    否则用 `summary`（判卷侧末几行）；两处都**不再**被 bench 侧的 160／120 截。

    批㉑甲：**p2p 回归失败节点同规格进包**（`role="pass_to_pass"` 标出它
    是回归面——工人据此知道「这题原先是过的、是你改坏的」；F2P 节点行逐字节
    不变）。零回归失败 → 不装（不误装）。
    """
    nodes: list[dict] = []
    for item in ((judged or {}).get("nodes") or []):
        if not isinstance(item, dict):
            continue
        node = item.get("node")
        raw_summary = item.get("summary")
        if not (node or raw_summary):
            continue
        excerpt = str(item.get("failure_excerpt") or "")
        if not excerpt.strip():
            if isinstance(raw_summary, (list, tuple)):
                excerpt = "\n".join(str(row) for row in raw_summary)
            else:
                excerpt = str(raw_summary or "")
        row = {"node": node, "status": item.get("status"), "summary": excerpt}
        ref = str(item.get("evidence_ref") or "").strip()
        if ref:
            row["evidence_ref"] = ref
        nodes.append(row)
    # 批㉑甲：p2p 回归失败节点**同规格**装进 nodes（摘录照 F2P 那一套取值口径）。
    for item in p2p_failed_rows(judged):
        excerpt = str(item.get("failure_excerpt") or "")
        if not excerpt.strip():
            raw_summary = item.get("summary")
            if isinstance(raw_summary, (list, tuple)):
                excerpt = "\n".join(str(row) for row in raw_summary)
            else:
                excerpt = str(raw_summary or "")
        if not (str(item.get("node") or "") or excerpt.strip()):
            continue
        row = {"node": item.get("node"), "status": item.get("status"),
               "summary": excerpt, "role": "pass_to_pass"}
        ref = str(item.get("evidence_ref") or "").strip()
        if ref:
            row["evidence_ref"] = ref
        nodes.append(row)
    if not nodes:
        return {}
    try:
        attempt_n = int(attempt or 0)
    except (TypeError, ValueError):
        attempt_n = 0
    return {"nodes": nodes, "cumulative": True, "attempt": attempt_n}


def legacy_retry_notice(judged: dict) -> str:
    """旧文本通知（批⑳丙：**降级为非 ctx 面的回退**）——逐字节照旧 2026-11-17 口径。

    节点摘要先取**尾 160** 再行内截 **120**（两截都是旧口径，不改）；无红节点＝空串
    （不投空通知）。下游仍兼容：非 ctx 面的消费者拿到的还是那串老字节。
    """
    reds = [(n.get("node"), str(n.get("summary"))[-160:])
            for n in ((judged or {}).get("nodes") or []) if n.get("status") != "passed"]
    if not reds:
        return ""
    return ("【上一轮验收失败（打回迭代）】以下节点仍红，请在上版补丁基础上"
            "继续修复（本仓改动已累积，勿重做已修部分）：\n"
            + "\n".join(f"· {n}: {sm[:120]}" for n, sm in reds))


def write_retry_evidence(target: Path, material: dict) -> str:
    """打回证据材料落件（靶场根 `retry_evidence.json`）——返回件路径（空材料＝空串）。

    件是**跨局**的载体：下一局开局时由引擎读走（批⑳丙的接取面），按面投递——
    ctx 面经法册 `verify-result` 段类进装配，非 ctx 面回退旧文本通知。
    """
    if not material:
        return ""
    path = Path(target) / RETRY_EVIDENCE_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(material, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    except OSError:
        return ""
    return str(path)


def run_real_iterative(bank, qid: str, *, provider: str,
                       judge_retry_max: int = 0, max_tokens: int | None = None,
                       max_rounds: int | None = None, ctx: bool | None = None,
                       gate_bridges=None,
                       transport_retry_max: int | None = None,
                       wall_budget_s: int | None = None,
                       outer_wall_budget_s: int | None = None,
                       plan: str | None = None) -> dict:
    """迭代档（打回循环，2026-11-17 用户令「拆成小步走，通过引擎的循环迭代」）：
    judge fail → 上局补丁 apply 进靶场仓（累积迭代——下局从本局终点起步）→
    失败节点清单（**结构化证据材料**，批⑳丙）注入下局 → 重跑；pass／空补丁／次数耗尽即停。

    judge_retry_max＝额外打回次数（0＝单发，逐字节等价 run_real）；次数语义＝
    判据住册子 [run].judge_retry_max（CLI --judge-retry 覆盖）。每 attempt 各落
    一行成绩（append-only 如实账）；空补丁局不续跑（同起点重跑无增益）。

    传输死局分家（批 ⑦）：终局 AGT-05＋reason_code ∈ {network, env} 的局是**模型
    端口死了**，不是模型答错——它**不吃 judge_retry**，自动重开一局（另设上限
    transport_retry_max，缺省 2；超限如实停，reason 注明「传输重试N次后仍死」）。
    传输重试开的局在 reason 上带前缀「传输重试N:」（成绩行同口径；**不加新字段**
    ——成绩账字段闭集不扩）。真判负局（AGT-08／节点没过／空补丁等）照旧吃判回预算。

    确定性熔断（批㉑乙 E2，2026-11-24 全量 500 复核实锤）：零补丁死 38 题是
    **确定性**故障（同题跨重放分毫不差，整题重放 14 次零收益）——重试判据改为
    「失败原因**非确定性**才重放」：
      * **签名**＝题＋轮＋tokens_in（同一请求签名＝同一份出向）；
      * **死因类**＝传输层死因类（现读会话账；模型零输出／HTTP 异常／响应畸形）；
      * 同一签名连续命中**确定性死因类**（模型零输出那一类）达 2 次 → 熔断，
        **不再重放**，如实落败因收工（reason 注明「确定性熔断…不再重放」）；
      * 其余（签名不同／死因类不同／死因读不出）→ 照旧重放（重试可能有用）。
    """
    import subprocess as _sp
    out: dict = {}
    evidence_path = ""                   # 打回证据材料件（批⑳丙；首局无＝空串）
    retry_notice = ""                    # 旧文本通知（非 ctx 面的回退；首局无＝空串）
    target = range_dir(qid)
    repo = target / "repo"
    judge_used = 0                    # 已用的判回次数（传输死局不计入——分家）
    transport_used = 0                # 已用的传输重开次数
    bounced_empty = False             # 批61 件7：文本型 final 打回一次性旗
    fuse_hits: dict[str, int] = {}    # 批㉑乙 E2：签名＋死因类 → 连续命中次数
    transport_limit = _transport_retry_max(bank, transport_retry_max)
    # P-200b：park 重开接线——待续队列里该题有行 ⇒ 本次开档**继承上轮遗产**
    # （走 assembler 段；引擎那侧验装面 fail-closed）。ctx 关着不继承（装不进去）。
    # **每轮现取**（不在循环外取一次）：传输重试必须拿到**刚失败那一局**新入队的
    # 遗产——循环外取一次＝第二轮还抱着第一轮之前的旧载荷，继承的是过期遗产。
    prefix = ""                      # 本局的传输重试标记（成绩行 reason 前缀）
    job_progress_at = time.time()
    # 批㊻ 第②件：每题墙钟预算（跨打回局共享一个预算——「每题」不是「每局」）。
    wall_budget = _wall_budget_s(bank, wall_budget_s)
    wall_deadline = (time.monotonic() + wall_budget) if wall_budget else 0.0
    # 批83：**外层墙钟预算**（外层 `timeout` 的秒数——跑批调用面的输入，不是判据；
    # 缺省 0＝不设⇒下面整段闸门休眠⇒旧路径逐字节不变）。
    outer_budget = _outer_wall_budget_s(bank, outer_wall_budget_s)
    outer_deadline = (time.monotonic() + outer_budget) if outer_budget else 0.0
    # 批83：续局最低起步量（法册 [outer_wall].min_start_s——未校准 v1；0＝不设）。
    min_start_s = liveness.outer_min_start_s()
    # 批83：传输死退避基数（法册 [transport_backoff].base_s；0＝关＝旧行为）。
    # **启用面在跑批册**（[run].transport_backoff_enabled——跑批调用面的开关，不是
    # 判据）：**缺省关 ⇒ 旧路径逐字节不变**（零间隔重开＝批⑦ 既有行为）。
    # 为什么开关不在法册：退避是**这一跑要不要等**的运行决策（法册给「等多久是
    # 对的」），不是判据本身；开关缺省关，前批考题（迷你册无此键）不被 180s
    # 退避拖成挂死——生产册显式开闸（runtime/bench/bank.toml）。
    backoff_base_s = (liveness.transport_backoff_base_s()
                      if _transport_backoff_enabled(bank) else 0)
    while True:
        # 探活（批㊷ G4）：**取消标记**在场 → 优雅停（**不硬杀**）——成绩行
        # 照旧已落（append-only），这里改的是回执里的 reason（死因 external_cancel）。
        # 批83：SIGTERM（外层掐断）⇒ 死因细分 wrapper_timeout（**不再冒充**
        # external_cancel）；这一刀落在这里＝**局与局之间**被掐（上局已自行
        # 收卷落账，本回执只记掐断死因）。
        if cancel_requested():
            sigterm = cancel_source() == liveness.CANCEL_SOURCE_SIGTERM
            out["reason"] = (cancel_reason() + "｜"
                             + str(out.get("reason") or "").removeprefix(prefix))
            out["abort_kind"] = (ABORT_KIND_WRAPPER_TIMEOUT if sigterm
                                 else ABORT_KIND_EXTERNAL_CANCEL)
            consume_cancel_marker()          # 一次性请求：叫停这一局即消失
            break
        # 探活（批㊷ G5）：**局中端口复检**（TTL 缓存住探活册）——端口死了交
        # **现有传输死因路径**处置（**不新开分类**：合成一个传输死局的回执，
        # 由下面既有的 `_transport_death` 分支接手，吃 transport_retry_max 的
        # 重开预算，超限如实停）。
        chk = recheck_port(provider)
        if chk.get("dead"):
            out = dict(out)
            out["reason"] = (f"局中端口复检：端口不可达（{chk.get('error') or '模型不在服务端清单'}）｜"
                             + TRANSPORT_REASON_MARK)
            out["status"] = "aborted"
            out["verdict"] = "aborted"
        # 探活（批㊷ G1）：**整题层**停滞闸——「连续无进展」超阈即停（判据是
        # 连续无进展时长，**不是**总时长上限；长程任务持续有进展永不被杀）。
        job_stall = stall_fact("job", job_progress_at)
        if job_stall:
            out = dict(out)
            out["reason"] = (stall_reason(job_stall) + "｜"
                             + str(out.get("reason") or "").removeprefix(prefix))
            out["status"] = "aborted"
            out["verdict"] = "aborted"
            break
        # 批⑳丙：证据随下一局传（件路径＋旧文本通知）——旧那串截断文本**照旧**随
        # 任务文走（下游兼容：非 ctx 面逐字节不变），另加**结构化材料**通道：ctx 面
        # 由引擎摘掉任务文里那段、改由法册 verify-result 段承载（完整摘录）。
        #
        # 批83：**本次开局的实际生效墙钟**＝ **min(声明 wall_budget 剩余, 外层剩余)**
        # ——**取小不取大**（宁可早交卷，不许被外层掐成空账）；**零新闭集值**
        # （沿用 LIV-05 既有强制交卷通路）。外层预算**没配**⇒只看声明值
        # （旧路径逐字节不变）。
        effective_budget = _effective_wall_budget_s(
            wall_deadline, outer_deadline, now=time.monotonic())
        # P-200b：park 遗产**本轮现取**——上一局若被判 park=queued，它的遗产行
        # 已经入队；这一轮现取＝拿到的是**刚失败那一局**的载荷（不是上一轮之前
        # 的旧载荷）。ctx 关着不继承（装不进去，引擎那侧也 fail-closed 拒开）。
        park_legacy = park_reopen_legacy(qid) if ctx is not False else None
        out = run_real(bank, qid, provider=provider, max_tokens=max_tokens,
                       max_rounds=max_rounds, ctx=ctx, gate_bridges=gate_bridges,
                       extra_task=retry_notice, reason_prefix=prefix,
                       retry_evidence=evidence_path, retry_notice=retry_notice,
                       wall_budget_s=effective_budget,
                       outer_wall_budget_s=(max(0, int(outer_deadline - time.monotonic()))
                                            if outer_deadline else 0),
                       plan=plan,
                       # bench 引擎修复批（P0.3）：传输重试开的局带重开旗——
                       # 确定性引擎死＋零模型输出的重开局不判卷不落成绩行
                       # （死会话复读旧补丁的假成绩行污染分母）。
                       _restart=(transport_used > 0),
                       **({"park_legacy": park_legacy}
                          if park_legacy is not None else {}))
        # 整题层的「进展」推进：这一局的会话账最后落笔时刻（现读，不缓存）。
        sess_dir = str(out.get("session_dir") or "")
        if sess_dir:
            seen = session_last_event_at(Path(sess_dir))
            if seen:
                job_progress_at = max(job_progress_at, float(seen))
        if out.get("verdict") == "pass":
            break
        if out.get("status") in ("model_absent", "rejected"):
            break                     # 端口缺席/拒绝：重跑无意义，如实停
        if out.get("abort_kind") == ABORT_KIND_EXTERNAL_CANCEL:
            break                     # 外部取消：不重开（不硬杀，已优雅停）
        if out.get("abort_kind") == ABORT_KIND_WRAPPER_TIMEOUT:
            break                     # 批83：外层掐断：不重开（已收 best 走判卷）
        # ── 批83：**续局开局前的外层预算闸**（park 代必死局）──────────────
        # 判据：外层剩余 < 续局最低起步量（法册 [outer_wall].min_start_s）⇒
        # 下一局**注定**被外层 SIGTERM 掐掉（掐掉＝空账＝白烧）⇒ **不开新局**。
        # 动作：改走**既有 park=queued**（已在局内入队——局内知道上轮遗产；
        # 这里只**不再开新局**）。两处读同一个数（局内报的 outer_left_s 优先，
        # 读不出＝用本层的剩余算），**同一把尺**。
        left = out.get("outer_left_s")
        if left is None and outer_deadline:
            left = max(0, int(outer_deadline - time.monotonic()))
        if (min_start_s > 0 and left is not None and int(left) < min_start_s):
            out = dict(out)
            out["park_stop"] = True
            out["reason"] = (
                f"外层墙钟剩余 {int(left)} 秒 < 续局起步量 {min_start_s} 秒"
                "——**不开新局**（那一局注定被外层掐掉＝空账＝白烧）；"
                "park 代必死局（待续队列在案，重开走 assembler 继承上轮遗产）｜"
                + str(out.get("reason") or ""))
            break
        # 传输死局（批 ⑦）：模型端口死了，不是模型答错——**不吃判回预算**，
        # 自动重开一局（另设上限 transport_retry_max）。真判负局走下面的老路。
        if _transport_death(out):
            # 批㉑乙 E2：**确定性熔断**——重试判据改为「失败原因非确定性才重放」。
            #   签名＝题＋轮＋tokens_in（同一请求签名＝同一份出向）；
            #   死因类＝传输层死因类（现读会话账）；
            #   同一签名连续命中**确定性死因类**（模型零输出那一类）达阈值 → 熔断，
            #   **不再重放**，如实落败因收工（2026-11-24 全量 500 复核：38 题零
            #   补丁死整题重放 14 次零收益——确定性故障重试无用）；
            #   其余（签名不同／死因类不同／死因读不出）→ 照旧重放（重试可能有用）。
            sig = request_signature(qid, out)
            death_kind = transport_death_kind(out)
            fuse_key = f"{sig}|{death_kind}"
            fuse_hits[fuse_key] = fuse_hits.get(fuse_key, 0) + 1
            if (death_kind in DETERMINISTIC_DEATH_KINDS
                    and fuse_hits[fuse_key] >= DETERMINISTIC_FUSE_LIMIT):
                out["reason"] = (
                    f"确定性熔断：同签名零输出连续{fuse_hits[fuse_key]}次"
                    f"（签名 {sig}）——不再重放｜"
                    f"{str(out.get('reason') or '').removeprefix(prefix)}")
                break
            transport_used += 1
            if transport_used > transport_limit:
                # 超限如实停（不静默耗尽）：reason 注明「传输重试N次后仍死」。
                # 成绩行已落（append-only，不改写）；这里改的是回执里的 reason。
                out["reason"] = (f"传输重试{transport_limit}次后仍死｜"
                                 f"{str(out.get('reason') or '').removeprefix(prefix)}")
                break
            # 批83：**退避重排**（driver 层＝跑批层，**不动引擎**）——第 N 波
            # 重开前退避 ＝ **基数 × N** 秒（法册 [transport_backoff].base_s；
            # 0＝关＝零间隔重开＝旧行为）。为什么：transport 死（如 MiniMax 529
            # 过载）多半是**分钟级**的端点退潮——零间隔重开＝立刻再撞一次
            # （1427 第 1 局即 529 过载就是这么连环撞下去的）。
            if backoff_base_s:
                waited = int(backoff_base_s) * transport_used
                if _backoff_wait(waited, deadline=outer_deadline):
                    # 退避期间被取消／外层期限到点 ⇒ 不再重开（如实停）。
                    out = dict(out)
                    out["reason"] = (
                        f"传输重试{transport_used}：退避 {waited} 秒期间被叫停"
                        "（取消标记／外层期限到点）——不再重开｜"
                        f"{str(out.get('reason') or '').removeprefix(prefix)}")
                    break
            prefix = f"传输重试{transport_used}:"
            continue                   # 重开一局（判回预算不动）
        diff = out.get("diff") or ""
        if not diff or not os.path.isfile(diff):
            # 批61 件7：打回机制——**文本型 final 无补丁 → 打回一次**（一次性旗；
            # LIV 闸收的局不算「模型交卷」，照旧如实停）。同起点但带着新信息
            # （点名「你交的卷没有补丁」），一次为限：再不补＝如实停不白烧。
            if not bounced_empty and \
                    voluntary_final(str(out.get("session_dir") or "")):
                bounced_empty = True
                retry_notice = TEXT_FINAL_BOUNCE_NOTICE
                prefix = "打回无补丁:"
                continue
            break                     # 空补丁：同起点重跑无增益，如实停
        if judge_used >= judge_retry_max:
            break
        judge_used += 1
        prefix = ""                      # 下局是**判回**开的（不是传输重试开的）→ 前缀回空
        # 上局补丁累积进靶场仓（下局从本局终点起步）；author 用 -c 免身份缺省
        r = _sp.run(["git", "apply", diff], cwd=str(repo),
                    capture_output=True, text=True)
        if r.returncode != 0:
            r = _sp.run(["git", "apply", "--3way", diff], cwd=str(repo),
                        capture_output=True, text=True)
        if r.returncode != 0:
            break                     # 补丁 apply 不进＝无新增，如实停
        _sp.run(["git", "-c", "user.name=bench-iter", "-c", "user.email=bench@iter",
                 "commit", "-q", "-a", "-m", f"bench 打回累积（attempt {judge_used}）"],
                cwd=str(repo), capture_output=True, text=True)
        # 冒烟修复随件（2026-12-03）：累积提交后**刷新** prepared state 的 git
        # 起点提交——下一局会话基线＝本局终点（打回累积的既定语义「下局从本局
        # 终点起步」）。不刷新＝下一局 diff 还钉在旧起点，把累积补丁又抽一遍
        # （判卷容器/副本打不上，打回必炸）。remote-docker 形不读这键（零影响）。
        _refresh_git_base_state(target, repo)
        # 打回证据（批⑳丙）：**结构化材料**落靶场根，随下一局传给引擎（引擎按面投
        # 递：ctx 面经法册 verify-result 段类进装配；非 ctx 面回退旧文本通知）。
        # bench 层不再自组截断文本通知（旧口径降级为非 ctx 面的回退，逐字节照旧）。
        judged = out.get("judged") or {}
        material = build_retry_evidence(judged, attempt=judge_used)
        evidence_path = write_retry_evidence(target, material)
        retry_notice = legacy_retry_notice(judged)
    return out


#: 批61 件7：文本型 final 的打回通知（一次性——同起点但带着新信息：
#: 「你交的卷里没有补丁」，模型可能根本没意识到自己没产出 diff）。
TEXT_FINAL_BOUNCE_NOTICE = (
    "【打回·无补丁】你上一局交的是文本型 final——账上没有补丁（diff）。"
    "文字说明不能当补丁判分：请把对代码的实际改动做成补丁交上来"
    "（propose_patch／apply_patch 照走），再如实交卷。")

#: 打回一次性旗的判定：会话账里有 `task.completed`（模型自愿走完交付闭环）
# ＝文本型 final；LIV 闸收口的 task.failed 不算（那是引擎收的，不是模型交的）。
def voluntary_final(session_dir: str | Path) -> bool:
    """会话账上有没有 `task.completed`（模型自愿交卷的终态事实——现读，不猜）。"""
    ledger = Path(str(session_dir or "")) / "ledger.ndjson"
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in text.splitlines():
        if '"task.completed"' not in line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(event.get("type") or "") == "task.completed":
            return True
    return False


#: 语义门的 diff 概要行数（补丁文件首 N 行——组件契约口径，任务书定死）。
DIFF_SUMMARY_LINES = 60


def _diff_head(diff_path: str) -> str:
    """diff 概要：补丁文件首 N 行（读不出＝空串——不猜不编）。"""
    try:
        text = Path(str(diff_path)).read_text(encoding="utf-8", errors="replace")
    except (OSError, TypeError, ValueError):
        return ""
    return "\n".join(text.splitlines()[:DIFF_SUMMARY_LINES])


def _semantic_recheck(unit_out: dict, diff_path: str, nodes: list[str],
                      acceptance_cmd: str, seat) -> tuple[dict, str]:
    """语义门：机械验收之上的**对照层**（加法——机械判卷不动，判卷零 LLM 纪律不变）。

    输入只有组件契约那三源：本局 LLM 输出说明（out 的 reason／terminal 串接）＋
    diff 概要（补丁文件首 N 行）＋本叶验收命令（机械切块叶为空串，照传）＋本叶
    节点清单。返回 (改动卡, 如实记的来路)：
      * 卡 pass → 照常累积（缺席卡 gate_absent 也走这条：机械判卷说了算）；
      * 卡 fail → 打回本叶不累积（流水继续下叶）；
      * 越形异常（IntentSeatError）→ 按卡 fail 处理（打回本叶，异常信息入局行）。
    """
    reason = str((unit_out or {}).get("reason") or "").strip()
    terminal = str((unit_out or {}).get("terminal") or "").strip()
    step_report = "\n".join(part for part in (reason, terminal) if part)
    try:
        card = recheck_step(step_report=step_report,
                            diff_summary=_diff_head(diff_path),
                            acceptance_cmd=str(acceptance_cmd or ""),
                            nodes=[str(u) for u in (nodes or [])],
                            seat=seat)          # 拆解席原样透传（缺席＝None）
    except IntentSeatError as exc:
        return ({"pass": False, "gate_error": str(exc)},
                f"语义门越形（按卡 fail 处理）：{exc}")
    if not isinstance(card, dict):
        return {"pass": False}, "语义门回的不是改动卡（按卡 fail 处理）"
    if card.get("gate_absent"):
        return card, "语义门缺席（机械判卷说了算）"
    if not card.get("pass"):
        return card, "语义对照红（打回本叶不累积）"
    return card, "语义对照过（照常累积）"


def run_real_freeze_split(bank, qid: str, *, provider: str,
                          max_tokens: int | None = None,
                          max_rounds: int | None = None, ctx: bool | None = None,
                          gate_bridges=None, judge_retry_max: int = 0,
                          split: bool = False,
                          unit_max_nodes: int = 3, max_units: int = 6,
                          recheck_seat=None, decompose_seat=None,
                          gate_rounds: int = 1,
                          intent_seat_name: str = "",
                          plan: str | None = None) -> dict:
    """冻笔自动拆批循环（exp-freeze-split，2026-11-17 用户令「做成自动的循环」）。

    首局整批试跑（同 run_real_iterative 首局）；空补丁（冻笔触发）且拆批开 →
    按验收节点机械拆微任务组（splitter.split_units），逐局跑 run_real
    （judge_nodes=本组节点，extra_task 注入分组点名「【拆批局 i/N】本局只做以
    下验收节点：…；其余节点由其他拆批局负责，不要越界」）；微局补丁非空即
    apply 累积进靶场仓（照 iterative 的 apply/--3way/commit 同款机器），微局
    空补丁＝本局如实记零产、继续下局（不中断流水）；全部微局完 → 按全节点
    终判一行（真正的成绩行）；终判 fail → 接 judge-retry 尾（失败节点注入
    重跑，语义与 iterative 全同）。冻笔未触发（首局 pass 或有产出）→ 与
    run_real_iterative 逐字节等价。判据住册子 bank.toml [run] 三键（缺省＝关）。
    骨架桩：施工席填（考题桩 runtime/tests/test_bench_split.py 先红后绿）。
    """
    import subprocess as _sp

    question = bank.question(qid)
    nodes = [str(n) for n in ((getattr(question, "judge", None) or {})
                              .get("fail_to_pass") or [])]
    target = range_dir(qid)
    repo = target / "repo"
    try:
        base_sha = _sp.run(["git", "rev-parse", "HEAD"], cwd=str(repo),
                           capture_output=True, text=True,
                           check=True).stdout.strip()
    except Exception:
        base_sha = ""

    def _apply(diff_path: str) -> bool:
        """微局补丁累积进靶场仓（照 iterative 的 apply/--3way/commit 同款机器）。"""
        r = _sp.run(["git", "apply", diff_path], cwd=str(repo),
                    capture_output=True, text=True)
        if r.returncode != 0:
            r = _sp.run(["git", "apply", "--3way", diff_path], cwd=str(repo),
                        capture_output=True, text=True)
        if r.returncode != 0:
            return False
        _sp.run(["git", "-c", "user.name=bench-iter", "-c", "user.email=bench@iter",
                 "commit", "-q", "-a", "-m", "bench 拆批累积"],
                cwd=str(repo), capture_output=True, text=True)
        return True

    def _one(extra_task: str, judge_nodes=None) -> dict:
        # P-200b：park 重开接线——**第二个生产入口**（冻笔拆批档）同样喂遗产。
        # 每局现取（照 iterative 同口径）：上一局 park=queued 的遗产行入队后，
        # 下一局现取＝拿到刚失败那一局的载荷。ctx 关着不继承。
        _legacy = park_reopen_legacy(qid) if ctx is not False else None
        return run_real(bank, qid, provider=provider, max_tokens=max_tokens,
                        max_rounds=max_rounds, ctx=ctx,
                        gate_bridges=gate_bridges,
                        extra_task=extra_task, judge_nodes=judge_nodes,
                        plan=plan,
                        **({"park_legacy": _legacy}
                           if _legacy is not None else {}))

    def _final_judge():
        """全节点终判（对累积后状态；零新会话——判卷机器直判累积 diff）。"""
        if not base_sha:
            return "fail", "无基线可判（靶场无 HEAD）", {}, None
        pt = _sp.run(["git", "diff", base_sha], cwd=str(repo),
                     capture_output=True, text=True).stdout
        return _judge_model_patch(question, target, pt, "")

    def _reds(judged: dict) -> dict:
        return {k: str(v)[:120] for k, v in (judged or {}).items()
                if isinstance(v, dict) and v.get("verdict") != "pass"}

    # 首局整批试跑（拆批关＝与 run_real_iterative 同语义）
    out = _one("")
    if out.get("verdict") == "pass" or out.get("status") in ("model_absent", "rejected"):
        return out
    diff = out.get("diff") or ""
    if not (split and (not diff or not os.path.isfile(diff))):
        # 非冻笔路径 → iterative 等价（打回循环；judge_retry_max=0＝单发如实停）
        attempts = 0
        while True:
            attempts += 1
            if not diff or not os.path.isfile(diff):
                return out            # 空补丁：同起点重跑无增益，如实停
            if attempts > judge_retry_max:
                return out
            if not _apply(diff):
                return out            # 补丁 apply 不进＝无新增，如实停
            reds = _reds(out.get("judged"))
            notice = ("继续修复（本仓改动已累积，勿重做已修部分）：\n"
                      + "\n".join(f"· {n2}: {sm}" for n2, sm in reds.items()))
            out = _one(notice)
            if (out.get("verdict") == "pass"
                    or out.get("status") in ("model_absent", "rejected")):
                return out
            diff = out.get("diff") or ""

    # 冻笔触发 → 拆批流水：入口先过意图拆解（考卷=人话，组件契约见 intent_seat）；
    # 拆解席缺席/越形 → 回退机械切块（fallback 如实记，增强缺席不瘫痪）。
    seat_callable = recheck_seat
    seat_note = ""
    if seat_callable is None and intent_seat_name:
        try:
            seat_callable = make_builtin_seat(intent_seat_name)   # 席名→席
        except IntentSeatError as exc:
            # 席不可用＝缺席面（增强缺席不瘫痪）：语义门走缺席卡，机械判卷说了算
            seat_callable = None
            seat_note = f"拆解席缺席：{exc}"
    dres = decompose_entry(out.get("reason") or "", nodes,
                           seat=decompose_seat, unit_max_nodes=unit_max_nodes)
    leaves = dres["leaves"]
    n = len(leaves)
    unit_records: list[dict] = []
    for i, leaf in enumerate(leaves, 1):
        ln = list(leaf.get("nodes") or [])
        unit_task = (f"【拆批局 {i}/{n}】本局只做以下验收节点：\n"
                     + "\n".join(f"· {u}" for u in ln)
                     + "\n其余节点由其他拆批局负责，不要越界。")
        if leaf.get("rationale"):
            unit_task += f"\n（本组缘由：{leaf['rationale']}）"
        uout = _one(unit_task, judge_nodes=ln)
        ud = uout.get("diff") or ""
        if not (ud and os.path.isfile(ud)):
            # 机械 fail／空补丁＝本局如实记零产，继续下局（流水不中断）
            unit_records.append({"unit": i, "nodes": ln, "outcome": "zero_output",
                                 "accumulated": False, "note": "微局零产（无补丁）"})
            continue
        # 语义门（加在机械验收之上的对照层——每局 LLM 输出再过一遍，运行时承重件；
        # 机械判卷不动，判卷零 LLM 纪律不变）：本局收卷后、_apply 累积前过门——
        # 卡 pass 才累积，fail 打回本叶重跑（gate_rounds 次上限，超限弃叶如实记，
        # 流水继续下叶）。
        gate_round = max(1, int(gate_rounds))
        card, gate_note, accumulated = {"pass": False}, "未过门", False
        for _gr in range(gate_round):
            card, gate_note = _semantic_recheck(uout, ud, ln,
                                                str(leaf.get("acceptance_cmd") or ""),
                                                seat_callable)
            if not card.get("pass"):
                unit_records.append({"unit": i, "nodes": ln,
                                     "outcome": "semantic_reject",
                                     "accumulated": False, "card": card,
                                     "note": f"第 {_gr + 1}/{gate_round} 次：{gate_note}"})
                if _gr >= gate_round - 1:
                    break            # 打回次数用尽：弃叶如实记，流水继续下叶
                uout = _one(unit_task, judge_nodes=ln)   # 打回重跑本叶
                ud = uout.get("diff") or ""
                if not (ud and os.path.isfile(ud)):
                    unit_records.append({"unit": i, "nodes": ln,
                                         "outcome": "zero_output",
                                         "accumulated": False,
                                         "note": "打回重跑局零产——弃叶"})
                    break
                continue
            applied = _apply(ud)     # 卡 pass／缺席卡 → 累积进靶场仓
            accumulated = bool(applied)
            unit_records.append({"unit": i, "nodes": ln,
                                 "outcome": "accumulated" if applied else "zero_output",
                                 "accumulated": accumulated, "card": card,
                                 "note": gate_note})
            break

    # 微局流水留痕（语义门逐叶记行——打回/缺席/零产如实入局行，不静默）
    out = {**out, "unit_records": unit_records}
    if seat_note:
        out["seat_note"] = seat_note      # 席缺席原因如实记（缺席不瘫痪）

    # 全节点终判（对累积后状态；真正的成绩行）
    verdict, reason, judged, kind = _final_judge()
    out = {**out, "verdict": verdict, "reason": reason, "judged": judged,
           "split": True, "units": n}
    if verdict == "pass" or judge_retry_max <= 0:
        return out
    reds = _reds(judged)
    notice = ("继续修复（本仓改动已累积，勿重做已修部分）：\n"
              + "\n".join(f"· {n2}: {sm}" for n2, sm in reds.items()))
    for _r in range(judge_retry_max):
        out = _one(notice)
        out = {**out, "unit_records": unit_records}   # 微局流水留痕随局不丢
        if (out.get("verdict") == "pass"
                or out.get("status") in ("model_absent", "rejected")):
            return out
        d = out.get("diff") or ""
        if not d or not os.path.isfile(d) or not _apply(d):
            return out
        verdict, reason, judged, kind = _final_judge()
        out = {**out, "verdict": verdict, "reason": reason, "judged": judged,
               "split": True, "units": n}
        if verdict == "pass":
            return out
        reds = _reds(judged)
        notice = ("继续修复（本仓改动已累积，勿重做已修部分）：\n"
                  + "\n".join(f"· {n2}: {sm}" for n2, sm in reds.items()))
    return out
