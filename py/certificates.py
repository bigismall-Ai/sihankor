#!/usr/bin/env python3
"""证书门禁（certificates）——核「有证必绿」，只进 CI，不进运行时。

用法：
    python3 certificates.py                     # 核全部在册证书
    python3 certificates.py --selftest          # 只跑负例夹具自证（闸可杀）
    python3 certificates.py --print-hash <file> # 取证明文件的 sha256
    python3 certificates.py --list              # 只列证书，不跑命令
    python3 certificates.py --add --axiom AX-XXXX --proof <相对路径>
                               [--prover lean4|prop-tests] [--selector <测试族>]
                               [--check "<命令>"] [--force]   # 挂证书＋算 hash＋试跑
退出码：0＝全绿；1＝有红；2＝用法错。

证据欠账面（P0.6 公理证据欠账批，P0.7 三态扩员）：正常跑门时，stdout **最后一行**固定打印
一句三态提醒（红在前、黄在后）。档位现算自 axioms 目录（core_law 键下）的 *.toml 与各门红结果：
proof／property／counterexample＝绿（有证据）；none＝黄（未验，可递延、不阻塞）；
falsified＝红（被任何闸打回，阻塞、退出码 1）。**黄不是红**：黄不改变退出码；
**红必须阻塞**（用户 2026-12-02：「人签的黄，如果被闸打回来，照样要红，而且这个红必须是
阻塞，比代签更严重」）。

四查（任一红即整门红）：
  1. proof 文件存在；
  2. 文件 sha256 与 certificate.hash 逐字相同；
  3. 第二查按档分叉（T6 纠正批，用户 2026-12-03 裁定）——
     Lean 档：证明文件名＝公理文件名换后缀（AX-APPEND.toml ↔ AX-APPEND.lean）；
     证据档（性质测试，prover != lean4）：免文件名查，改查必有 selector（测试族名）
     且 selector 真出现在共享脚本里——证据档本就是共享脚本里的一个测试族，没有
     「每公理一份文件」的形态；用同名软链凑检查字面属假结构，不许。
  4. check 命令原样执行，退出码 0。

另加两查（P1-A 证明账本批）：
  5. #print axioms 落盘：check 绿后解析 lean stdout 的 `#print axioms` 段
     （`'名字' depends on axioms: [...]`／`'名字' does not depend on any axioms`），
     产出 axioms-used.tsv（generated 键下的 lean 目录；公理、定理、依赖公理、证明 sha256、渲染时间戳）。
     证明文件里列了而输出里没有的定理 → 记 unparsed 并红（不猜、不默认空集）。
     工具链缺件时不重渲该公理行（保留上次好行，红走 env_missing 口径）。
  6. sorry 禁令：axioms 目录（core_law 键下）的 *.lean 与 generated 键下 lean 目录的
     *.lean 里 sorry／admit
     以关键字出现即红——按 Lean 词法近似判：-- 行注释、/- -/ 块注释（可嵌套）、
     字符串字面量与 «引号标识符» 内不算；紧邻字母数字、下划线、撇号、感叹号、
     问号或点号的不算（`intent.judge.admit`、`admitFoo` 一类合法符号名放过）。

红因分离（P1-A）：工具链缺件（env_missing）与证明真跑而不过（check_failed）都红，
  但 detail 逐条可区分（env_missing 明标「环境缺件，非证明失败」），报告里分别计数；
  文件／hash 不过而没跑（not_run）另计一态，不与前两者混。

环境探针（T2 证书环境与挂门）：check 是 `lake --dir <目录> …` 时，跑之前先读该目录
  lakefile.toml 的 [[require]] 包名、逐个探 `<目录>/.lake/packages/<包>`——
  缺包记 env_missing 并写明「mathlib 包未装配」（没验就是没验，不转绿、不当证明失败）；
  包在才真编译。分析档公式证书另按证书面归档：包在而证明文件 hash 与证书不符记
  check_failed（同是红，但与环境缺件分开）；核心档仍记 not_run，规矩不动。
  **新工作树报 env_missing 先别当「mathlib 没装」**：每个工作树要各自装配一次共享
  缓存（主检出的 .lake/packages 是软链，新树默认没有），跑
  `bash experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$PWD"` 约 19 秒
  即可恢复 13/13 绿；步骤与判据见 `docs/worktree-lean-cache.md`。门判据本身不改。

公式级证书的语句级链接（C1 批，2026-12-04）：`[[formula_certificate]]` 可带
  可选字段 `link`（指向 links 目录（core_law 键下）的 <fact_id>.link.toml 链接件）。
  证书门只核「定理名在证明文件里有声明」，分不出「公式本身被证」与「公式在某
  模型里的实例被证」；链接件把公式原文、定理语句原文与符号映射放在一起，门逐字
  对表。**缺 link＝模型级**（有证据、不进公式级数）；**有 link 而验不过＝红**
  （fail-closed，不因写了 link 就放行）。只有链接件验过的证书才算公式级。
  格式与负例见 `CERTIFICATE-SCHEMA.md`（axioms 目录，core_law 键下）。

挂证（--add）：算 hash、写 provenance（保留 ruling/source/scope）、当场跑一次
check；check 红则原样回滚文件。已有证书须 --force 才覆盖。
纪律：默认模式不改 hash、不修证明、不摘证书；hash 落笔只走 --add 或 --print-hash。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
AXIOMS = PATHS.join("core_law", "axioms")
MODEL_DIR = PATHS.get("core_mathematical_model")
GENERATED_LEAN = PATHS.join("generated", "lean")
AXIOMS_USED = GENERATED_LEAN / "axioms-used.tsv"
TIMEOUT = 600

# 公式级证书（同为 2026-12-03 P4-B 分档；T2b 扩核心档）：住模型书的
# [[formula_certificate]]，把 fact_id 绑到证明文件里的定理。档位由 proof 路径
# 前缀机械判定（承 RUL lean-semantic-tier §二③「证书件 proof 路径即档位」）：
# axioms/analysis/＝分析档（可引 mathlib）；axioms/ 其余＝核心档
# （零依赖，机械扫 import）。与公理证书共用 certificate_tier，不许两套判法。
ANALYSIS_PREFIX = PATHS.rel("core_law", "axioms", "analysis") + "/"
CORE_PREFIX = PATHS.rel("core_law", "axioms") + "/"
FORMULA_CERT_KEYS = ("fact_id", "theorem", "prover", "proof", "check", "hash")

# 红因闭集（P1-A 红因分离）：ok／env_missing（工具链缺件，非证明失败）／
# check_failed（判卷器真跑而证不过）／not_run（文件或 hash 不过，没跑）。
CHECK_OK = "ok"
ENV_MISSING = "env_missing"
CHECK_FAILED = "check_failed"
NOT_RUN = "not_run"

# sorry 禁令的二字闭集；判定按 Lean 词法近似，不做子串匹配。
SORRY_WORDS = ("sorry", "admit")

# --------------------------------------------------------------------------
# 证据档位闭集（P0.6 公理证据欠账批）：只升不降——proof ＞ property ＞
# counterexample ＞ none。档位现算自公理件 provenance，不另维护档位表。
# 欠账＝档位低于 proof；欠账只进黄提醒，**绝不改红/退出码/status**（见本件头注）。
# --------------------------------------------------------------------------
TIER_PROOF = "proof"
TIER_PROPERTY = "property"
TIER_COUNTEREXAMPLE = "counterexample"
TIER_NONE = "none"
TIER_FALSIFIED = "falsified"
TIER_LABELS = {
    TIER_PROOF: "证明",
    TIER_PROPERTY: "性质测试",
    TIER_COUNTEREXAMPLE: "反例搜索",
    TIER_NONE: "无证据",
    TIER_FALSIFIED: "已证伪",
}
# 三态（用户 2026-12-02 再修）：proof／property／counterexample＝绿（有证据）；
# none＝黄（未验，可递延、不阻塞）；falsified＝红（被任何闸打回，阻塞、退出码 1）。
# 黄永不自动转红——只有闸真把条目打回来才转红（RUL sign-mandate §五）。
# 性质测试类验书记名的识别词（prover 字段归一后含其一即算证据档，不算证明）。
PROPERTY_PROVER_HINTS = ("property", "prop-test", "prop_test", "prop-tests", "prop_tests",
                         "hypothesis", "quickcheck")
DEBT_MARK = "⚠ 欠账未验"
DEBT_TAIL = "——人签条目证据不足，鲁棒性未验证"
FALSIFIED_MARK = "⛔ 人签被证伪"
IDENT_CHARS = frozenset("_'!.?")
TSV_HEADER = ("axiom_id", "theorem", "depends_on", "proof_sha256", "rendered_at")


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": "certificates", "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_text_soft(path: Path) -> str:
    """读证据脚本现文本（selector 在不在里面）；读不了就空串——查不成就红，不猜。"""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def load_certificates() -> list[tuple[Path, dict, dict]]:
    out: list[tuple[Path, dict, dict]] = []
    for path in sorted(AXIOMS.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for axiom in doc.get("axiom", []):
            cert = (axiom.get("provenance") or {}).get("certificate")
            if cert:
                out.append((path, axiom, cert))
    return out


def load_formula_certificates() -> list[tuple[Path, dict]]:
    """公式级证书：读各模型书的 [[formula_certificate]]（缺段＝没有，不算错）。"""
    out: list[tuple[Path, dict]] = []
    for path in sorted(MODEL_DIR.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for cert in doc.get("formula_certificate", []):
            out.append((path, cert))
    return out


def load_formulas() -> dict[str, dict]:
    """在册公式（fact_id → 记录），供公式级证书核「绑的 fact 真在册」。"""
    out: dict[str, dict] = {}
    for path in sorted(MODEL_DIR.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for formula in doc.get("formula", []):
            out[formula.get("fact_id", "")] = formula
    return out


def certificate_tier(cert: dict) -> str:
    """档位现算（RUL lean-semantic-tier §二③）：proof 路径前缀即档位。

    analysis/ 前缀＝分析档（可引 mathlib）；axioms 目录其余＝核心档（零依赖）。
    公理证书与公式级证书共用本函数——档位不许有两套判法。
    """
    proof = str(cert.get("proof", ""))
    if proof.startswith(ANALYSIS_PREFIX):
        return "analysis"
    if proof.startswith(CORE_PREFIX):
        return "core"
    return "invalid"


def theorem_declared(proof: Path, theorem: str) -> bool:
    """定理名在证明文件里真有 `theorem`／`lemma` 声明（带不带命名空间前缀都认）。"""
    names = {theorem, theorem.rsplit(".", 1)[-1]}
    pattern = re.compile(r"^\s*(?:theorem|lemma)\s+("
                         + "|".join(re.escape(n) for n in names) + r")\b", re.M)
    return bool(pattern.search(proof.read_text(encoding="utf-8")))


# --------------------------------------------------------------------------
# 语句级链接件（C1 批，2026-12-04）：只核「定理名在证明文件里有声明」，分不出
# 「公式本身被证」与「公式在某模型里的实例被证」。链接件是两者之间的桥：
# 它逐字重录公式、逐字重录定理语句、并把公式符号映射到定理里的 Lean 名。
# 缺 link＝模型级（有证据，不进公式级数）；有 link 而验不过＝红（fail-closed）。
# 链接件住 core/law/axioms/links/（法源面），格式见 core/law/axioms/
# CERTIFICATE-SCHEMA.md「语句级链接件」节。
# --------------------------------------------------------------------------
LINK_STATUS_NONE = "none"
LINK_STATUS_OK = "linked"
LINK_STATUS_BROKEN = "broken"
LINK_TABLE = "statement_link"
LINK_DIR = PATHS.rel("core_law", "axioms", "links")
LINK_KEYS = ("fact_id", "theorem", "proof", "formula", "statement", "symbol_map")
LINK_SCOPES = {LINK_STATUS_OK: "formula", LINK_STATUS_NONE: "model",
               LINK_STATUS_BROKEN: "broken"}


def normalize_statement(text: str) -> str:
    """空白归一：换行／连续空格压成单空格，比较语句时不看排版。"""
    return " ".join(str(text).split())


def theorem_type_text(proof: Path, theorem: str) -> str | None:
    """取证明文件里该定理的语句原文（名字后到第一个 `:=` 之前，空白归一）。

    只认行首的 `theorem`／`lemma` 声明，避免把正文注释里的名字当成声明；
    取不到就返回 None（调用方据此判红，不猜）。
    """
    short = str(theorem).rsplit(".", 1)[-1]
    pattern = re.compile(r"^\s*(?:theorem|lemma)\s+" + re.escape(short) + r"\b", re.M)
    text = proof.read_text(encoding="utf-8")
    for match in pattern.finditer(text):
        tail = text[match.end():]
        cut = tail.find(":=")
        if cut < 0:
            continue
        statement = normalize_statement(tail[:cut]).lstrip(":").strip()
        if statement:
            return statement
    return None


def statement_link_status(cert: dict, root: Path = ROOT) -> tuple[str, str]:
    """核一张证书的链接件（只核结构一致性，不跑 Lean）；返回（状态, 说明）。

    状态闭集：none＝无链接件（模型级）／linked＝链接件齐全且语句与公式对上／
    broken＝有链接件但验不过（红）。三道机械对表：
      ① 链接件的 fact_id／theorem／proof 与证书逐字相同；
      ② 链接件重录的公式与模型书 expression 逐字相同（空白归一）；
      ③ 链接件声明的定理语句与证明文件里该定理的语句逐字相同（空白归一），
         且每条符号桥的公式符号真在公式里、Lean 名真在定理语句里。
    语义层的「这个映射对不对」仍由链接件的签署与评审承担——机器只保证
    「说的是同一条公式、同一个定理、同一句语句」。
    """
    link_rel = str(cert.get("link") or "").strip()
    if not link_rel:
        return LINK_STATUS_NONE, "无链接件：只证某模型实例，算模型级、不进公式级"
    link_path = root / link_rel
    if not link_path.is_file():
        return LINK_STATUS_BROKEN, f"链接件不存在：{link_rel}"
    try:
        table = tomllib.loads(link_path.read_text(encoding="utf-8")).get(LINK_TABLE)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return LINK_STATUS_BROKEN, f"链接件读不了：{link_rel}（{exc}）"
    if not isinstance(table, dict):
        return LINK_STATUS_BROKEN, f"链接件缺 [{LINK_TABLE}] 段：{link_rel}"
    missing = [key for key in LINK_KEYS if not table.get(key)]
    if missing:
        return LINK_STATUS_BROKEN, f"链接件缺字段：{'、'.join(missing)}"
    fact_id = str(cert.get("fact_id", ""))
    if str(table["fact_id"]) != fact_id:
        return LINK_STATUS_BROKEN, f"链接件 fact_id 不符：{table['fact_id']} ≠ {fact_id}"
    if str(table["theorem"]) != str(cert.get("theorem", "")):
        return LINK_STATUS_BROKEN, f"链接件 theorem 不符：{table['theorem']}"
    if str(table["proof"]) != str(cert.get("proof", "")):
        return LINK_STATUS_BROKEN, f"链接件 proof 不符：{table['proof']}"
    formula = load_formulas().get(fact_id)
    if not formula:
        return LINK_STATUS_BROKEN, f"链接件绑的公式不在册：{fact_id}"
    expression = normalize_statement(formula.get("expression", ""))
    if normalize_statement(table["formula"]) != expression:
        return LINK_STATUS_BROKEN, "链接件的公式与模型书 formula.expression 不一致"
    proof = root / str(cert.get("proof", ""))
    if not proof.is_file():
        return LINK_STATUS_BROKEN, f"链接件的证明文件不存在：{cert.get('proof')}"
    actual = theorem_type_text(proof, str(cert.get("theorem", "")))
    if actual is None:
        return LINK_STATUS_BROKEN, f"链接件的证明文件里找不到定理语句：{cert.get('theorem')}"
    if normalize_statement(table["statement"]) != actual:
        return LINK_STATUS_BROKEN, "链接件声明的定理语句与证明文件里的定理语句不一致"
    symbols = table.get("symbol_map") or []
    if not isinstance(symbols, list) or not symbols:
        return LINK_STATUS_BROKEN, "链接件缺符号桥（symbol_map 为空）"
    for entry in symbols:
        symbol = str((entry or {}).get("symbol", "")).strip()
        lean = str((entry or {}).get("lean", "")).strip()
        if not symbol or not lean:
            return LINK_STATUS_BROKEN, "符号桥有空项"
        if not re.search(r"(?<![A-Za-z0-9_])" + re.escape(symbol) + r"(?![A-Za-z0-9_])",
                         expression):
            return LINK_STATUS_BROKEN, f"符号桥的公式符号不在公式里：{symbol}"
        short = lean.rsplit(".", 1)[-1]
        if short not in actual:
            return LINK_STATUS_BROKEN, f"符号桥的 Lean 名不在定理语句里：{lean}"
    return LINK_STATUS_OK, f"链接件齐全：{link_rel}（{len(symbols)} 条符号桥）"


IMPORT_LINE = re.compile(r"^\s*import\s+([A-Za-z0-9_.]+)")


def proof_imports(proof: Path) -> list[str]:
    """证明文件里显式 import 的模块名（按文件顺序，去重保序）。"""
    names: list[str] = []
    for line in proof.read_text(encoding="utf-8").splitlines():
        m = IMPORT_LINE.match(line)
        if m and m.group(1) not in names:
            names.append(m.group(1))
    return names


def core_import_violations(proof: Path) -> list[str]:
    """核心档硬约束①：零依赖（只许 Init），import Mathlib／分析档模块即违。

    分析档模块在这里按「不是 Init」一律算违——核心档零依赖不是口号，扫得出来。
    """
    return [name for name in proof_imports(proof)
            if not (name == "Init" or name.startswith("Init."))]


# ==========================================================================
# 零、证据档位现算与欠账黄提醒（P0.6 公理证据欠账批）
# ==========================================================================
def load_axioms(axiom_dir: Path = AXIOMS) -> list[tuple[Path, dict]]:
    """读全部公理件（一件一文件，文件可含多条 axiom——与 load_certificates 同读法）。"""
    out: list[tuple[Path, dict]] = []
    for path in sorted(axiom_dir.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for axiom in doc.get("axiom", []):
            out.append((path, axiom))
    return out


def is_property_prover(prover: str) -> bool:
    """验书记名是否性质测试类（证据档，不是形式证明）。"""
    low = (prover or "").strip().lower()
    return bool(low) and any(hint in low for hint in PROPERTY_PROVER_HINTS)


def evidence_tier(axiom: dict, scans: dict[str, str] | None = None,
                  falsified: dict[str, str] | None = None) -> str:
    """现算一条公理的证据档位（falsified 优先；其余 proof＞property＞counterexample＞none）。

    - falsified：任何闸（证书／见证／推导边／性质测试／变异／严酷）把条目打回来；
    - proof：有 certificate 且 prover == "lean4"；
    - property：有 certificate 且 prover 是性质测试类；
    - counterexample：无证书，但反例搜索台账记它「扫过且未找到反例」
      （scans[axiom_id] == "no_counterexample"；有限模型，不等于证明）；
    - none：无任何证据（含证书在但验书记名认不出——不猜档，按未定档记 none）。

    反例搜索台账缺省空：推导边设备（derive-check）现扫公式推导边、不扫公理语句，
    故今日公理面无此档来源（缺件即未扫，fail-closed，不默认绿）。将来 derive-check
    出公理级台账后经 scans 参数接入即可，档位逻辑不用改。
    """
    aid = axiom.get("axiom_id", "")
    if falsified and aid in falsified:
        return TIER_FALSIFIED
    cert = (axiom.get("provenance") or {}).get("certificate") or {}
    prover = str(cert.get("prover", ""))
    if cert:
        if prover.strip().lower() == "lean4":
            return TIER_PROOF
        if is_property_prover(prover):
            return TIER_PROPERTY
    if (scans or {}).get(axiom.get("axiom_id")) == "no_counterexample":
        return TIER_COUNTEREXAMPLE
    return TIER_NONE


def axiom_issue(axiom_id: str) -> tuple[str | None, str, int | None]:
    """取公理的「欠账起点」：签发日→仓内 git 首见提交日；退而求其次用 toml mtime。

    裁定档已去日期（slug 文件名即引用名），拿不到签发日——取 git 首见提交日为基。
    返回（日期, 来源说明, 经手提交笔数）：来源 ∈ 首见提交／mtime／缺件；
    经手笔数＝git 全史触碰该公理件的提交数（取不到就不写——不瞎编批次号）。
    """
    path = AXIOMS / f"{axiom_id}.toml"
    try:
        proc = subprocess.run(
            ["git", "-C", str(ROOT), "log", "--all", "--format=%cI", "--",
             f"*{axiom_id}.toml"],
            capture_output=True, text=True, timeout=30)
        stamps = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        if proc.returncode == 0 and stamps:
            # 文件名 glob 跨历史路径（公理件搬过家），首见＝最老一条。
            return stamps[-1][:10], "首见提交", len(stamps)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        return (datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d"),
                "mtime", None)
    except OSError:
        return None, "缺件", None


def evidence_rows(axiom_dir: Path = AXIOMS, scans: dict[str, str] | None = None,
                  today=None, falsified: dict[str, str] | None = None) -> list[dict]:
    """逐条公理现算档位与欠账年龄（今天是函数入参，便于自测钉死读数）。"""
    today = today or datetime.now(timezone.utc).date()
    rows: list[dict] = []
    for _path, axiom in load_axioms(axiom_dir):
        axiom_id = axiom.get("axiom_id", "")
        tier = evidence_tier(axiom, scans, falsified)
        issued, source, crossings = axiom_issue(axiom_id)
        age = None
        if issued:
            try:
                age = (today - datetime.strptime(issued, "%Y-%m-%d").date()).days
            except ValueError:
                age = None
        rows.append({"axiom_id": axiom_id, "tier": tier, "label": TIER_LABELS[tier],
                     "prover": str(((axiom.get("provenance") or {}).get("certificate") or {})
                                   .get("prover", "")),
                     "falsified_reason": (falsified or {}).get(axiom_id, ""),
                     "issued": issued, "age_source": source, "age_days": age,
                     "crossings": crossings})
    return rows


def debt_rows(rows: list[dict]) -> list[dict]:
    """黄：没有任何证据（none）。property／counterexample 也算有证据＝绿。"""
    return [r for r in rows if r["tier"] == TIER_NONE]


def falsified_rows(rows: list[dict]) -> list[dict]:
    """红：被闸打回（falsified），阻塞、退出码 1。"""
    return [r for r in rows if r["tier"] == TIER_FALSIFIED]


def evidenced_rows(rows: list[dict]) -> list[dict]:
    """绿：有证据（proof／property／counterexample）。"""
    return [r for r in rows if r["tier"] in (TIER_PROOF, TIER_PROPERTY, TIER_COUNTEREXAMPLE)]


def evidence_exit(rows: list[dict]) -> int:
    """红即 1（阻塞）；黄不进失败清单、退出码 0。"""
    return 1 if falsified_rows(rows) else 0


def _row_bits(row: dict) -> str:
    bits = [f"{row['axiom_id']} {TIER_LABELS.get(row['tier'], row['tier'])}"]
    if row.get("falsified_reason"):
        bits.append(f"因 {row['falsified_reason']}")
    if row.get("age_days") is not None:
        bits.append(f"欠 {row['age_days']} 天")
    if row.get("issued"):
        bits.append(f"{row['age_source']} {row['issued']}")
    if row.get("crossings") is not None:
        bits.append(f"经手 {row['crossings']} 笔提交")
    return "·".join(bits)


def format_evidence_line(rows: list[dict]) -> str:
    """一句提醒同时报两类：先红（人签被证伪）后黄（欠账未验）。"""
    reds, debt = falsified_rows(rows), debt_rows(rows)
    parts: list[str] = []
    if reds:
        parts.append(f"{FALSIFIED_MARK} {len(reds)} 条（红·阻塞，先于代签问题报）："
                     + "；".join(_row_bits(r) for r in reds))
    if debt:
        parts.append(f"{DEBT_MARK} {len(debt)} 条（黄）："
                     + "；".join(_row_bits(r) for r in debt) + DEBT_TAIL)
    if not parts:
        return "✅ 人签条目证据齐备（0 条欠账、0 条被证伪）"
    return " ｜ ".join(parts)


def format_debt_line(rows: list[dict]) -> str:
    """兼容旧名：同一句三态提醒（红在前、黄在后）。"""
    return format_evidence_line(rows)


def print_debt_reminder(rows: list[dict] | None = None) -> str:
    """打印三态提醒并返回该行（供 guide 自报面复用同一句）。"""
    line = format_evidence_line(rows if rows is not None else evidence_rows())
    print(line)
    return line


def attribute_falsifications(cert_failures: list[tuple[str, dict]] | None,
                             witness_failures: list[tuple[str, str]] | None,
                             derive_failures: list[tuple[str, str]] | None,
                             contexts: dict[str, list[str]]) -> tuple[dict[str, str], list[str]]:
    """把各门红结果按条目归因；归因不出来记「无法归因」，不默认黄。"""
    out: dict[str, str] = {}
    unattributed: list[str] = []
    for aid, row in cert_failures or []:
        status = row.get("check_status")
        hard = (status == CHECK_FAILED
                or row.get("proof_exists") is False
                or row.get("hash_matches") is False
                or row.get("name_matches") is False
                or row.get("axiom_matches") is False)
        if hard:
            out[aid] = f"证书门红（{status or '文件/hash 不符'}）"
    for fid, detail in witness_failures or []:
        axs = contexts.get(fid) or []
        if not axs:
            unattributed.append(f"{fid} 见证判假，无 axiom_context 可归因")
        for aid in axs:
            out.setdefault(aid, f"支撑公式 {fid} 见证判假（{detail}）")
    for cid, detail in derive_failures or []:
        axs = contexts.get(cid) or []
        if not axs:
            unattributed.append(f"{cid} 推导边判红，无 axiom_context 可归因")
        for aid in axs:
            out.setdefault(aid, f"支撑公式 {cid} 推导边判红（{detail}）")
    return out, unattributed


def collect_falsifications(cert_failures: list[tuple[str, dict]] | None = None,
                           run_gates: bool = True) -> tuple[dict[str, str], list[str]]:
    """现扫见证与推导边，把红结果归因到公理；扫描起不来如实记无法归因。"""
    contexts: dict[str, list[str]] = {}
    witness_failures: list[tuple[str, str]] = []
    derive_failures: list[tuple[str, str]] = []
    unattributed: list[str] = []
    if run_gates:
        try:
            import witness as wit  # noqa: PLC0415
            formulas = wit.load_formulas(wit.MODEL_DIR)
            contexts = {fid: list(rec.get("axiom_context") or [])
                        for fid, rec in formulas.items()}
            for case in wit.load_cases_all(wit.WITNESS_DIR):
                ok, detail = wit.run_case(case, formulas)
                if not ok:
                    witness_failures.append((case["fact"], detail))
        except Exception as e:  # noqa: BLE001  扫描起不来＝如实记，不默认黄
            unattributed.append(f"见证扫描起不来：{type(e).__name__}: {e}")
        try:
            import derive_check as dc  # noqa: PLC0415
            books, _source = dc.load_books(dc.MODEL_DIR)
            cases = dc.load_cases(dc.WITNESS_DIR)
            by_fact: dict[str, list[dict]] = {}
            for case in cases:
                by_fact.setdefault(case["fact"], []).append(case)
            per_child: dict[str, dict] = {}
            for cid, rec in books.items():
                for _parent in rec.get("derived_from", []):
                    if cid not in per_child:
                        per_child[cid] = dc.check_edge(cid, rec, books, by_fact)
                    base = per_child[cid]
                    if base.get("verdict") == "red":
                        cex = base.get("counterexample") or {}
                        derive_failures.append(
                            (cid, f"反例种子 {cex.get('seed', '?')}"))
        except Exception as e:  # noqa: BLE001
            unattributed.append(f"推导边扫描起不来：{type(e).__name__}: {e}")
    out, more = attribute_falsifications(cert_failures, witness_failures,
                                         derive_failures, contexts)
    return out, unattributed + more


def check_one(path: Path, axiom: dict, cert: dict) -> tuple[bool, dict, list[dict]]:
    """核一张证书；返回（全绿?, 行明细, #print axioms 行）。

    行明细里有 check_status（ok／env_missing／check_failed／not_run）——
    env_missing 与 check_failed 都红，但 detail 可区分（报告分别计数）。

    两档形态不同，第二查分叉（T6 纠正批，用户 2026-12-03 裁定）：
      · Lean 档（prover == "lean4"）：文件名＝公理名换后缀**原样不变**——证明件是
        该公理自己的一份文件；
      · 证据档（prover != "lean4"，性质测试）：共享脚本里的一个测试族，本就**没有**
        「每公理一份文件」的形态。免文件名查，改查必有 `selector`（测试族名）且该名字
        真在脚本里出现——证据指向哪个族，机械可验。不再用同名软链凑检查字面。
    """
    proof = PATHS.resolve_declared(str(cert["proof"]))
    prover = str(cert.get("prover", "")).strip().lower()
    checks = {
        "proof_exists": proof.is_file(),
        "axiom_matches": axiom["axiom_id"] == path.stem,
    }
    if prover == "lean4":
        checks["name_matches"] = proof.stem == path.stem
    else:
        selector = str(cert.get("selector", "")).strip()
        checks["selector_present"] = bool(selector)
        checks["selector_in_proof"] = bool(
            selector and checks["proof_exists"]
            and selector in _read_text_soft(proof))
    checks["hash_matches"] = (
        checks["proof_exists"] and "sha256:" + sha256(proof) == cert["hash"]
    )
    detail = ""
    output = ""
    status = NOT_RUN
    if checks["proof_exists"] and checks["hash_matches"]:
        probe = probe_lake_env(str(cert.get("check", "")))
        if probe is not None and probe[0] == ENV_MISSING:
            status, detail = ENV_MISSING, probe[1]
        else:
            status, detail, output = run_check(cert["check"])
    else:
        detail = "未跑（文件或 hash 不过）"
    checks["check_ok"] = status == CHECK_OK

    # 核心档硬约束①（RUL lean-semantic-tier §二①）：零依赖，机械扫 import。
    if cert["proof"].endswith(".lean") and certificate_tier(cert) == "core":
        violations = core_import_violations(proof) if checks["proof_exists"] else []
        checks["imports_core"] = not violations
        if violations:
            detail = "；".join(p for p in (
                detail, "核心档证明不得 import Mathlib／分析档：" + "、".join(violations)) if p)

    used: list[dict] = []
    if cert["proof"].endswith(".lean") and status in (CHECK_OK, CHECK_FAILED):
        used, problems = collect_axioms_used(axiom["axiom_id"], proof, output)
        if problems:
            checks["axioms_parsed"] = False
            detail = "；".join([p for p in (detail, *problems) if p])
    return all(checks.values()), {**checks, "check_status": status, "detail": detail}, used


def check_formula_one(cert: dict, root: Path = ROOT) -> tuple[bool, dict, list[dict]]:
    """核一张公式级证书；返回（全绿?, 行明细, #print axioms 行）。

    与公理证书同一套四格（prover／proof／check／hash），但绑定对象是 fact_id＋theorem：
      · fact 在册；
      · proof 存在、hash 与现内容一致；
      · theorem 在 proof 文件里有声明；
      · check 退出 0（CI 原样执行）；
      · #print axioms 输出里解析到该定理的依赖表（拿不到即红，不默认空集）。
    档位与公理证书同一判法（certificate_tier）：analysis/ 前缀＝分析档（可引 mathlib，
    check 前先探 lake 包目录，缺包记 env_missing）；axioms 目录其余＝核心档
    （零依赖，机械扫 import，import Mathlib／分析档即红）。
    root 仅供负例夹具把证明放进临时目录（缺省即仓根，生产证书不传）。
    """
    missing = [k for k in FORMULA_CERT_KEYS if not cert.get(k)]
    row = {
        "fact_id": cert.get("fact_id", ""),
        "theorem": cert.get("theorem", ""),
        "tier": certificate_tier(cert),
        "missing_fields": missing,
    }
    checks = {f"field_{k}": k not in missing for k in FORMULA_CERT_KEYS}
    checks["fact_exists"] = cert.get("fact_id") in load_formulas()
    checks["tier_known"] = row["tier"] in ("analysis", "core")
    row["tier_analysis"] = row["tier"] == "analysis"
    row["tier_core"] = row["tier"] == "core"
    checks["prover_lean4"] = str(cert.get("prover", "")).strip().lower() == "lean4"
    proof = root / str(cert.get("proof", "")) if cert.get("proof") else None
    checks["proof_exists"] = bool(proof and proof.is_file())
    checks["hash_matches"] = bool(checks["proof_exists"]
                                  and "sha256:" + sha256(proof) == cert.get("hash"))
    checks["theorem_exists"] = bool(checks["proof_exists"] and cert.get("theorem")
                                    and theorem_declared(proof, str(cert["theorem"])))

    # 语句级链接（C1 批）：缺 link 不算错（模型级），有 link 验不过即红。
    link_status, link_detail = statement_link_status(cert, root)
    row["link_status"] = link_status
    row["link_detail"] = link_detail
    row["scope"] = LINK_SCOPES[link_status]
    checks["link_valid"] = link_status != LINK_STATUS_BROKEN

    # 核心档硬约束①：零依赖，机械扫 import（与公理证书同一口径）。
    if row["tier"] == "core" and checks["proof_exists"]:
        violations = core_import_violations(proof)
        checks["imports_core"] = not violations
    else:
        violations = []

    detail = ""
    output = ""
    status = NOT_RUN
    check_cmd = str(cert.get("check") or "")
    probe = probe_lake_env(check_cmd) if check_cmd else None
    if probe is not None and probe[0] == ENV_MISSING:
        # 包没装配：不跑、不当证明失败、更不当绿——红因单列环境缺件。
        status, detail = ENV_MISSING, probe[1]
    elif checks["proof_exists"] and checks["hash_matches"] and check_cmd:
        status, detail, output = run_check(check_cmd)
    elif row["tier"] == "analysis" and check_cmd and checks["proof_exists"] \
            and not checks["hash_matches"]:
        # 分析档：包在，但证明文件与证书 hash 对不上——记证明不过（与缺件分开）。
        status = CHECK_FAILED
        detail = "分析档证书与证明文件不符（sha256 对不上），未跑命令"
    else:
        detail = "未跑（文件或 hash 不过）"
    checks["check_ok"] = status == CHECK_OK
    if violations:
        detail = "；".join(p for p in (
            detail, "核心档证明不得 import Mathlib／分析档：" + "、".join(violations)) if p)
    if link_status == LINK_STATUS_BROKEN:
        detail = "；".join(p for p in (detail, "链接件验不过：" + link_detail) if p)

    used: list[dict] = []
    deps = None
    if output:
        parsed, _bad = parse_print_axioms(output)
        deps = parsed.get(str(cert.get("theorem", "")))
        if deps is None:
            checks["axioms_parsed"] = False
            problems = [f"#print axioms 输出里解析不到 {cert.get('theorem')}"]
            detail = "；".join([p for p in (detail, *problems) if p])
        else:
            checks["axioms_parsed"] = True
            used.append({"axiom_id": str(cert.get("fact_id", "")),
                         "theorem": str(cert.get("theorem", "")),
                         "deps": deps,
                         "sha": sha256(proof)})
    row.update({**checks, "check_status": status, "detail": detail, "deps": deps})
    return all(checks.values()), row, used


def find_axiom(axiom_id: str) -> tuple[Path, dict] | None:
    """在 axioms 目录（core_law 键下）的 *.toml 里按 axiom_id 找公理件（找不到返回 None）。"""
    for path in sorted(AXIOMS.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for axiom in doc.get("axiom", []):
            if axiom.get("axiom_id") == axiom_id:
                return path, axiom
    return None


def _toml_value(value) -> str:
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return _toml_table(value)
    raise TypeError(f"不支持写回的 TOML 值类型：{type(value).__name__}")


def _toml_table(mapping: dict) -> str:
    return "{ " + ", ".join(f"{k} = {_toml_value(v)}" for k, v in mapping.items()) + " }"


def _brace_delta(text: str) -> int:
    """数一行里内联表的括号增减（跳过字符串里的括号）。"""
    depth, in_str, esc = 0, False, False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
    return depth


def _locate_provenance(lines: list[str], axiom_id: str) -> tuple[int, int] | None:
    """返回 provenance 内联表的首末行号（含）；只认单行起头的 `provenance = {`。"""
    starts = [i for i, line in enumerate(lines) if line.startswith("[")]
    starts.append(len(lines))
    for begin, end in zip(starts, starts[1:]):
        block = lines[begin:end]
        if not any(re.match(rf'\s*axiom_id\s*=\s*"{re.escape(axiom_id)}"', l) for l in block):
            continue
        for offset, line in enumerate(block):
            if not re.match(r"\s*provenance\s*=", line):
                continue
            depth, last = 0, None
            for k in range(begin + offset, end):
                depth += _brace_delta(lines[k])
                if depth == 0:
                    last = k
                    break
            return (begin + offset, last) if last is not None else None
    return None


def write_certificate(path: Path, axiom_id: str, cert: dict) -> str:
    """把 certificate 写进该公理的 provenance（保留其余字段），返回新文件全文。"""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    span = _locate_provenance(lines, axiom_id)
    if span is None:
        raise ValueError("找不到可写的 provenance 内联表（仅支持单行内联表形）")
    first, last = span
    provenance = tomllib.loads(text)  # 只为取原表内容
    for axiom in provenance.get("axiom", []):
        if axiom.get("axiom_id") == axiom_id:
            old = dict(axiom.get("provenance") or {})
            break
    else:
        raise ValueError("公理件里没有该 axiom_id")
    new = {k: (cert if k == "certificate" else v) for k, v in old.items()}
    new.setdefault("certificate", cert)
    indent = lines[first][: len(lines[first]) - len(lines[first].lstrip())]
    tail = lines[last][lines[last].rfind("}") + 1:]
    lines[first:last + 1] = [f"{indent}provenance = {_toml_table(new)}{tail}"]
    return "".join(lines)


def run_check(command: str) -> tuple[str, str, str]:
    """跑一条 check 命令；PATH 里没有 lean 时把 ~/.elan/bin 前置。

    返回（status, detail, output）：status ∈ ok／env_missing／check_failed。
    env_missing＝工具链缺件或不可用（判卷器没给出结果——不是证明失败）；
    check_failed＝判卷器真跑而退出码非 0（证明真的错）。output＝判卷器全输出。
    """
    parts = shlex.split(command)
    env = dict(os.environ)
    elan = Path.home() / ".elan" / "bin"
    if not any((Path(d) / parts[0]).is_file() for d in env.get("PATH", "").split(os.pathsep) if d):
        if (elan / parts[0]).is_file():
            env["PATH"] = f"{elan}{os.pathsep}{env.get('PATH', '')}"
    try:
        proc = subprocess.run(parts, cwd=ROOT, capture_output=True, text=True,
                              timeout=TIMEOUT, env=env)
    except FileNotFoundError:
        return ENV_MISSING, f"环境缺件，非证明失败：{parts[0]} 不在 PATH", ""
    except subprocess.TimeoutExpired:
        return ENV_MISSING, f"环境缺件，非证明失败：工具链超时（>{TIMEOUT}s）", ""
    output = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode == 0:
        return CHECK_OK, "", output
    tail = (proc.stderr or proc.stdout).strip().splitlines()
    return CHECK_FAILED, tail[-1] if tail else f"exit {proc.returncode}", output


# ==========================================================================
# 环境探针（T2）：check 是 `lake --dir <目录> …` 时，跑之前先探包目录装配面。
# ==========================================================================
def lake_requires(lake_dir: Path) -> list[str]:
    """读 lakefile.toml 的 [[require]] 包名（没有 TOML lakefile 即空表＝不探）。"""
    lakefile = lake_dir / "lakefile.toml"
    if not lakefile.is_file():
        return []
    try:
        doc = tomllib.loads(lakefile.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    names: list[str] = []
    for req in doc.get("require", []):
        name = str(req.get("name") or "").strip()
        if name:
            names.append(name)
    return names


def probe_lake_env(command: str) -> tuple[str, str] | None:
    """探一条 check 命令的包装配面。

    只在命令是 `lake … --dir <目录> …` 时探；返回 None＝不涉 lake 目录（不探）；
    否则（ENV_MISSING, detail）或（CHECK_OK, ""）。缺包只记环境缺件：不跑、不当绿。
    """
    try:
        parts = shlex.split(command)
    except ValueError:
        return None
    if not parts or Path(parts[0]).name != "lake":
        return None
    try:
        idx = parts.index("--dir")
    except ValueError:
        return None
    if idx + 1 >= len(parts):
        return None
    lake_dir = Path(parts[idx + 1])
    if not lake_dir.is_absolute():
        lake_dir = REPO_ANCHOR / lake_dir
    requires = lake_requires(lake_dir)
    if not requires:
        return None
    missing = [name for name in requires
               if not (lake_dir / ".lake" / "packages" / name).is_dir()]
    if not missing:
        return CHECK_OK, ""
    try:
        shown = lake_dir.relative_to(ROOT)
    except ValueError:
        shown = lake_dir
    where = "、".join(f"{shown}/.lake/packages/{name}" for name in missing)
    return ENV_MISSING, (f"环境缺件：{'／'.join(missing)} 包未装配（{where} 不在；"
                         "未验，非证明失败）")


# ==========================================================================
# 一、#print axioms 解析与落盘（generated/lean/axioms-used.tsv）
# ==========================================================================
PRINT_LINE = re.compile(r"^#\s*print\s+axioms\s+([^\s]+)\s*$")
DEPS_LINE = re.compile(
    r"^'([^']+)' (?:depends on axioms: \[(.*)\]|does not depend on any axioms)$")


def expected_print_names(proof: Path) -> list[str]:
    """证明文件里 `#print axioms <名>` 的定理名（按文件顺序）。"""
    names: list[str] = []
    for line in proof.read_text(encoding="utf-8").splitlines():
        m = PRINT_LINE.match(line.strip())
        if m:
            names.append(m.group(1))
    return names


def parse_print_axioms(output: str) -> tuple[dict[str, list[str]], list[str]]:
    """解析 lean 输出里的 #print axioms 结果。

    返回（{定理名: 依赖公理表}, 认不出的有关行）。认不出的行不猜——交给调用方记 unparsed。
    """
    deps: dict[str, list[str]] = {}
    bad: list[str] = []
    for raw in output.splitlines():
        line = raw.strip()
        m = DEPS_LINE.match(line)
        if m:
            name, blob = m.group(1), m.group(2)
            deps[name] = [] if blob is None else [d.strip() for d in blob.split(",") if d.strip()]
        elif line.startswith("'") and "depend" in line:
            bad.append(line)
    return deps, bad


def collect_axioms_used(axiom_id: str, proof: Path, output: str) -> tuple[list[dict], list[str]]:
    """把一份证明的 #print axioms 结果整理成 TSV 行（deps=None 记 unparsed）。"""
    names = expected_print_names(proof)
    parsed, bad = parse_print_axioms(output)
    digest = sha256(proof)
    rows: list[dict] = []
    problems: list[str] = []
    if not names:
        problems.append("证明文件里没有 #print axioms 行")
    for name in names:
        hit = parsed.get(name)
        rows.append({"axiom_id": axiom_id, "theorem": name, "deps": hit, "sha": digest})
        if hit is None:
            why = f"；无法解析行：{bad[0]}" if bad else ""
            problems.append(f"#print axioms 输出里解析不到 {name}{why}")
    return rows, problems


def render_axioms_used(rows: list[dict]) -> list[str]:
    """渲染 TSV 行；deps=None 写 unparsed，零依赖写 '-'。"""
    lines: list[str] = []
    for row in rows:
        deps = row["deps"]
        if deps is None:
            blob = "unparsed"
        else:
            blob = ",".join(deps) if deps else "-"
        lines.append("\t".join((row["axiom_id"], row["theorem"], blob, row["sha"])))
    return lines


def previous_axioms_used() -> dict[str, list[dict]]:
    """读上一次的 TSV，按 axiom_id 分组（环境缺件时保留上次好行）。"""
    out: dict[str, list[dict]] = {}
    if not AXIOMS_USED.is_file():
        return out
    for line in AXIOMS_USED.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith(TSV_HEADER[0] + "\t"):
            continue
        cols = line.split("\t")
        if len(cols) != len(TSV_HEADER):
            continue
        blob = cols[2]
        deps = None if blob == "unparsed" else ([] if blob == "-" else blob.split(","))
        out.setdefault(cols[0], []).append(
            {"axiom_id": cols[0], "theorem": cols[1], "deps": deps, "sha": cols[3]})
    return out


def write_axioms_used(rows: list[dict]) -> tuple[bool, str]:
    """重渲 TSV：行内容不变则不动文件（时间戳不制造空 diff）。返回（是否重写, 说明）。"""
    body = render_axioms_used(rows)
    existing: list[str] = []
    if AXIOMS_USED.is_file():
        existing = ["\t".join(l.split("\t")[:4])
                    for l in AXIOMS_USED.read_text(encoding="utf-8").splitlines()
                    if l and not l.startswith(TSV_HEADER[0] + "\t")]
    if existing == body:
        return False, "未变（不重写）"
    GENERATED_LEAN.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = ["\t".join(TSV_HEADER)]
    out.extend([f"{line}\t{stamp}" for line in body])
    AXIOMS_USED.write_text("\n".join(out) + "\n", encoding="utf-8")
    return True, f"重渲 {len(body)} 行"


# ==========================================================================
# 二、sorry 禁令（Lean 词法近似：注释／字符串／标识符片段放过）
# ==========================================================================
def _ident_char(ch: str) -> bool:
    return bool(ch) and (ch.isalnum() or ch in IDENT_CHARS)


def lean_keyword_hits(text: str) -> list[tuple[int, int, str]]:
    """扫 sorry／admit 关键字：返回 [(行, 列, 词)]（1 基）。

    近似 Lean 词法：-- 行注释、/- -/ 块注释（可嵌套）、字符串、«引号标识符» 的内容不算；
    关键字两侧紧邻标识符字符（字母数字、_ ' ! ? .）不算——`intent.judge.admit` 是符号名。
    """
    hits: list[tuple[int, int, str]] = []
    i, line, col, depth, n = 0, 1, 1, 0, len(text)
    while i < n:
        if depth:
            if text.startswith("/-", i):
                depth += 1
                i += 2
                col += 2
                continue
            if text.startswith("-/", i):
                depth -= 1
                i += 2
                col += 2
                continue
            if text[i] == "\n":
                line, col = line + 1, 1
            else:
                col += 1
            i += 1
            continue
        if text.startswith("--", i):
            nl = text.find("\n", i)
            if nl < 0:
                break
            i = nl
            continue
        if text.startswith("/-", i):
            depth = 1
            i += 2
            col += 2
            continue
        if text[i] == '"':
            i += 1
            col += 1
            while i < n:
                ch = text[i]
                if ch == "\\":
                    i, col = i + 2, col + 2
                    continue
                if ch == '"':
                    i, col = i + 1, col + 1
                    break
                if ch == "\n":
                    line, col = line + 1, 1
                else:
                    col += 1
                i += 1
            continue
        if text[i] == "«":
            i += 1
            col += 1
            while i < n:
                if text[i] == "»":
                    i += 1
                    col += 1
                    break
                if text[i] == "\n":
                    line, col = line + 1, 1
                else:
                    col += 1
                i += 1
            continue
        for word in SORRY_WORDS:
            if text.startswith(word, i):
                before = text[i - 1] if i else ""
                after = text[i + len(word)] if i + len(word) < n else ""
                if not _ident_char(before) and not _ident_char(after):
                    hits.append((line, col, word))
                break
        if text[i] == "\n":
            line, col = line + 1, 1
        else:
            col += 1
        i += 1
    return hits


def lean_files() -> list[Path]:
    """全部证明与骨架 Lean 文件（核心档＋分析档＋生成骨架；分析档在子目录，须递归）。"""
    return sorted(AXIOMS.rglob("*.lean")) + sorted(GENERATED_LEAN.glob("*.lean"))


def scan_sorry(files: list[Path] | None = None) -> list[dict]:
    """扫全部证明与骨架 Lean 文件；命中即红。"""
    hits: list[dict] = []
    for path in files if files is not None else lean_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            hits.append({"file": str(path.relative_to(ROOT)), "line": 0, "word": "unreadable",
                         "detail": str(exc)})
            continue
        for line, col, word in lean_keyword_hits(text):
            hits.append({"file": str(path.relative_to(ROOT)), "line": line, "col": col,
                         "word": word})
    return hits


# ==========================================================================
# 三、负例自证（闸可杀：坏料必红、合法名必绿）
# ==========================================================================
def _check_scan(tmp: Path, name: str, body: str, expect: bool) -> list[str]:
    probe = tmp / f"{name}.lean"
    probe.write_text(body, encoding="utf-8")
    text = probe.read_text(encoding="utf-8")
    got = bool(lean_keyword_hits(text))
    if got != expect:
        want = "红（抓到关键字）" if expect else "绿（不抓）"
        return [f"负例「{name}」失守：期望{want}，实测 {'抓到' if got else '没抓到'}"]
    return []


def selftest() -> list[str]:
    """负例自证四组：临时 Lean 文件造 sorry／合法 admit 符号名／注释字符串／解析器与红因。"""
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        problems += _check_scan(tmp, "sorry-keyword",
                                "theorem t : 1 = 1 := by\n  sorry\n", True)
        problems += _check_scan(tmp, "admit-keyword",
                                "theorem t : 1 = 1 := by\n  admit\n", True)
        problems += _check_scan(tmp, "admit-as-symbol",
                                "axiom intent.judge.admit : Nat → Nat → Prop\n"
                                "def admitFoo : Nat := 1\n"
                                "def admit' : Nat := 2\n"
                                "def mySorry : Nat := 3\n"
                                "def x := intent.judge.admit\n", False)
        problems += _check_scan(tmp, "sorry-in-line-comment",
                                "-- sorry admit\n/- sorry admit -/\n"
                                "def x : Nat := 1\n", False)
        problems += _check_scan(tmp, "sorry-in-nested-block-comment",
                                "/- outer /- inner sorry -/ admit -/\n"
                                "def x : Nat := 1\n", False)
        problems += _check_scan(tmp, "sorry-in-string",
                                'def s : String := "sorry admit"\n', False)

    deps, bad = parse_print_axioms(
        "'a' does not depend on any axioms\n"
        "'b' depends on axioms: [propext, Quot.sound]\n"
        "'c' depends on axioms: ???\n")
    if deps.get("a") != [] or deps.get("b") != ["propext", "Quot.sound"]:
        problems.append(f"#print axioms 解析失守：{deps}")
    if not bad:
        problems.append("#print axioms 解析失守：认不出的行没有记 unparsed")

    status, detail, _ = run_check("no-such-toolchain-binary-xyz")
    if status != ENV_MISSING or "环境缺件" not in detail:
        problems.append(f"红因分离失守：缺件应记 env_missing，实测 {status}")
    status, detail, _ = run_check("false")
    if status != CHECK_FAILED:
        problems.append(f"红因分离失守：false 应记 check_failed，实测 {status}")

    problems += evidence_selftest()
    problems += formula_certificate_selftest()
    problems += axiom_certificate_selftest()
    return problems


def evidence_selftest() -> list[str]:
    """三态证据面负例自证（内存坏料，闸可杀）：

    有证据（proof／property／counterexample）→绿；无证据→黄且退出码 0；
    被闸打回→红且退出码 1；证伪后补齐证据→转绿；红与代签问题同时出现→先报红。
    """
    problems: list[str] = []
    scans = {"AX-T-SCAN": "no_counterexample"}
    cases = (
        ("AX-T-PROOF", {"prover": "lean4"}, TIER_PROOF),
        ("AX-T-PROP", {"prover": "prop-tests"}, TIER_PROPERTY),
        ("AX-T-SCAN", None, TIER_COUNTEREXAMPLE),
        ("AX-T-NONE", None, TIER_NONE),
        ("AX-T-FALSE", None, TIER_FALSIFIED),
    )
    for axiom_id, cert, want in cases:
        axiom: dict = {"axiom_id": axiom_id}
        if cert:
            axiom["provenance"] = {"certificate": cert}
        falsified = {"AX-T-FALSE": "夹具：见证判假"} if want == TIER_FALSIFIED else None
        got = evidence_tier(axiom, scans, falsified)
        if got != want:
            problems.append(f"证据档位失守：{axiom_id} 期望 {want}，实测 {got}")

    base = {"issued": "2026-10-21", "age_source": "首见提交", "age_days": 42,
            "crossings": 3, "falsified_reason": ""}
    rows = [
        {**base, "axiom_id": "AX-T-PROOF", "tier": TIER_PROOF},
        {**base, "axiom_id": "AX-T-PROP", "tier": TIER_PROPERTY},
        {**base, "axiom_id": "AX-T-SCAN", "tier": TIER_COUNTEREXAMPLE},
        {**base, "axiom_id": "AX-T-NONE", "tier": TIER_NONE},
    ]
    ids = [r["axiom_id"] for r in debt_rows(rows)]
    if "AX-T-PROOF" in ids or "AX-T-PROP" in ids or "AX-T-SCAN" in ids:
        problems.append("三态失守：有证据的条目进了欠账（绿应为 green）")
    if "AX-T-NONE" not in ids:
        problems.append("三态失守：无证据的公理没进欠账（黄）")
    if evidence_exit(rows) != 0:
        problems.append("三态失守：只有黄时退出码应为 0")
    line = format_evidence_line(rows)
    if DEBT_MARK not in line or "AX-T-NONE" not in line:
        problems.append(f"欠账提醒失守：没点名黄条：{line}")
    if "AX-T-PROOF" in line:
        problems.append(f"欠账提醒失守：把有证明的公理也点了名：{line}")

    # 夹具①：无证据→黄且退出码 0
    only_yellow = [{**base, "axiom_id": "AX-T-NONE", "tier": TIER_NONE}]
    if evidence_exit(only_yellow) != 0 or format_evidence_line(only_yellow).startswith(FALSIFIED_MARK):
        problems.append("三态夹具①失守：无证据应为黄、退出码 0")

    # 夹具②：被见证判假→红且退出码 1
    red = [{**base, "axiom_id": "AX-T-FALSE", "tier": TIER_FALSIFIED,
            "falsified_reason": "支撑公式 FIXTURE 见证判假"}]
    if evidence_exit(red) != 1 or FALSIFIED_MARK not in format_evidence_line(red):
        problems.append("三态夹具②失守：被证伪应为红、退出码 1")
    attr, unatt = attribute_falsifications(
        [], [("FIXTURE-FACT", "得假，期望真")], [], {"FIXTURE-FACT": ["AX-T-FALSE"]})
    if attr.get("AX-T-FALSE", "").find("见证判假") < 0:
        problems.append(f"三态夹具②失守：见证红没归因到支撑公理：{attr}")
    _attr2, unatt2 = attribute_falsifications([], [("FIXTURE-NOCTX", "得假")], [], {})
    if not unatt2:
        problems.append("三态夹具②失守：归因不出来没记「无法归因」")
    real_attr, _u = attribute_falsifications(
        [], [("FIXTURE-FACT", "得假")], [], {"FIXTURE-FACT": ["AX-ALPHA"]})
    real_rows = evidence_rows(falsified=real_attr)
    if evidence_exit(real_rows) != 1 or not any(
            r["axiom_id"] == "AX-ALPHA" and r["tier"] == TIER_FALSIFIED
            for r in real_rows):
        problems.append("三态夹具②失守：真实归因后门面没红（退出码应 1）")

    # 夹具③：证伪后又补齐证据→转绿
    healed = [{**base, "axiom_id": "AX-T-FALSE", "tier": TIER_PROOF,
               "falsified_reason": ""}]
    if evidence_exit(healed) != 0 or falsified_rows(healed) or not evidenced_rows(healed):
        problems.append("三态夹具③失守：补齐证据后应转绿、退出码 0")

    # 夹具④：人签被证伪 + 代签越界同时存在→报告先报前者
    both = format_evidence_line(red)
    mandate_line = "⚠ 代签授权 1 张有效（夹具：越界拒签）"
    combined = both + " ｜ " + mandate_line
    if combined.find(FALSIFIED_MARK) > combined.find("代签授权"):
        problems.append("三态夹具④失守：报告没先报人签被证伪")
    return problems


def axiom_certificate_selftest() -> list[str]:
    """公理证书第二查分叉负正测（T6 纠正批）：证据档看 selector，Lean 档看文件名。

    ①证据档缺 selector → 红（证据指向哪个测试族必须写明）；
    ②Lean 档文件名与公理名不一致 → 仍红（第二查对证明档没整体放水）；
    ③证据档 selector 在位且真出现在脚本里 → 绿（放宽的是检查，不是证据）。
    """
    problems: list[str] = []
    script = PATHS.get("prop_tests_src")
    if not script.is_file():
        return ["公理证书自测缺件：性质测试件（prop_tests）不在"]
    path = AXIOMS / "AX-GLOSS.toml"
    axiom = {"axiom_id": "AX-GLOSS"}
    base = {"prover": "prop-tests", "proof": PATHS.rel("prop_tests_src"),
            "check": "true", "hash": "sha256:" + sha256(script)}

    ok, row, _used = check_one(path, axiom, dict(base))
    if ok or row.get("selector_present") is not False:
        problems.append(f"公理证书夹具①失守：证据档缺 selector 应红，实测 {row}")

    lean = AXIOMS / "AX-APPEND.lean"
    if not lean.is_file():
        return problems + ["公理证书自测缺件：AX-APPEND.lean（axioms 目录）不在"]
    ok, row, _used = check_one(path, axiom, {
        "prover": "lean4", "proof": PATHS.rel("core_law", "axioms", "AX-APPEND.lean"),
        "check": "true", "hash": "sha256:" + sha256(lean)})
    if ok or row.get("name_matches") is not False:
        problems.append(f"公理证书夹具②失守：Lean 档文件名不符应仍红，实测 {row}")

    ok, row, _used = check_one(path, axiom, {**base, "selector": "AX-GLOSS"})
    if not ok:
        problems.append(f"公理证书夹具③失守：证据档 selector 在位应绿，实测 {row}")
    return problems


def formula_certificate_selftest() -> list[str]:
    """公式级证书负正测（P4-B／T2／T2b）：两档都收，坏料必红。

    坏料不落盘：绿夹具用真文件＋真定理名，check 换成 `true`（只验四格、档位、
    import 扫与解析逻辑，不真跑 Lean——证书门的主跑会原样执行真 check 命令）。
    """
    problems: list[str] = []
    proof = AXIOMS / "analysis" / "Convergence.lean"
    if not proof.is_file():
        return ["公式级证书自测缺件：analysis/Convergence.lean（axioms 目录）不在"]
    digest = "sha256:" + sha256(proof)
    base = {"fact_id": "CONV-01",
            "theorem": "Analysis.dist_iterate_fixedPoint_le",
            "prover": "lean4",
            "proof": str(proof.relative_to(ROOT)),
            "check": "true",
            "hash": digest}
    ok, row, _used = check_formula_one(base)
    if not ok:
        problems.append(f"公式级证书夹具①失守：指向真定理应绿，实测红 {row}")

    bad_theorem = {**base, "theorem": "Analysis.no_such_theorem_xyz"}
    ok, row, _used = check_formula_one(bad_theorem)
    if ok or row.get("theorem_exists") is not False:
        problems.append(f"公式级证书夹具②失守：指向不存在定理应红，实测 {row}")

    bad_hash = {**base, "hash": "sha256:" + "0" * 64}
    ok, row, _used = check_formula_one(bad_hash)
    if ok or row.get("hash_matches") is not False:
        problems.append(f"公式级证书夹具③失守：hash 不符应红，实测 {row}")

    # 夹具④：proof 不在两档目录内 → 档位判不出 → 红（档位是法源事实，不猜）。
    # 读一个已登记的件（键 gate_ledger）——不写「仓根＋字符串」的位置拼法；
    # 该件不在两档证明目录内 → 档位判不出 → 仍应红（夹具语义不变）。
    stray_proof = PATHS.get("gate_ledger")
    stray = {**base, "proof": PATHS.rel("gate_ledger"), "hash": "sha256:" + sha256(stray_proof)}
    ok, row, _used = check_formula_one(stray)
    if ok or row.get("tier") != "invalid":
        problems.append(f"公式级证书夹具④失守：档位判不出应红，实测 {row}")

    # 夹具⑤（T2b）：核心档公式证书指向零依赖证明 → 绿。
    core_proof = AXIOMS / "AX-APPEND.lean"
    if not core_proof.is_file():
        return problems + ["公式级证书自测缺件：AX-APPEND.lean（axioms 目录）不在"]
    core = {"fact_id": "CONV-01",
            "theorem": "del_snoc",
            "prover": "lean4",
            "proof": PATHS.rel("core_law", "axioms", "AX-APPEND.lean"),
            "check": "true",
            "hash": "sha256:" + sha256(core_proof)}
    ok, row, _used = check_formula_one(core)
    if not ok or row.get("tier") != "core":
        problems.append(f"公式级证书夹具⑤失守：核心档零依赖证明应绿，实测红 {row}")

    # 夹具⑥（T2b）：核心档证书的证明里 import Mathlib → 红（核心档命门）。
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        tmp_core = tmp_root / PATHS.rel("core_law", "axioms")
        tmp_core.mkdir(parents=True)
        leaky = tmp_core / "FIX-CORE-IMPORT.lean"
        leaky.write_text("import Mathlib\n\ntheorem fixture_zero_dep : 1 = 1 := rfl\n",
                         encoding="utf-8")
        leaky_cert = {"fact_id": "CONV-01",
                      "theorem": "fixture_zero_dep",
                      "prover": "lean4",
                      "proof": PATHS.rel("core_law", "axioms", "FIX-CORE-IMPORT.lean"),
                      "check": "true",
                      "hash": "sha256:" + sha256(leaky)}
        ok, row, _used = check_formula_one(leaky_cert, root=tmp_root)
        if ok or row.get("imports_core") is not False:
            problems.append(f"公式级证书夹具⑥失守：核心档 import Mathlib 应红，实测 {row}")

    # 夹具⑦⑧（T2）：临时 lake 目录造缺包／有包，不碰生产包。
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_lake = Path(tmpdir) / "lake"
        tmp_lake.mkdir()
        (tmp_lake / "lakefile.toml").write_text(
            'name = "fixture"\n\n[[require]]\nname = "mathlib"\n'
            'git = "https://example.invalid/mathlib4.git"\nrev = "deadbeef"\n',
            encoding="utf-8")
        lake_cmd = f"lake --dir {tmp_lake} env lean {proof.relative_to(ROOT)}"
        missing_cert = {**base, "check": lake_cmd}
        ok, row, _used = check_formula_one(missing_cert)
        if (ok or row.get("check_status") != ENV_MISSING
                or "mathlib 包未装配" not in str(row.get("detail", ""))):
            problems.append(f"公式级证书夹具⑦失守：缺包应记 env_missing，实测 {row}")

        (tmp_lake / ".lake" / "packages" / "mathlib").mkdir(parents=True)
        bad_hash2 = {**missing_cert, "hash": "sha256:" + "0" * 64}
        ok, row, _used = check_formula_one(bad_hash2)
        if (ok or row.get("check_status") != CHECK_FAILED
                or row.get("hash_matches") is not False):
            problems.append(f"公式级证书夹具⑧失守：包在而 hash 不符应记 check_failed，实测 {row}")

    # 夹具⑨⑩⑪⑫（C1 语句级链接）：缺件必红／语句对不上必红／全对上才绿／
    # 符号桥指空必红。真链接件落临时根，生产 links/ 目录不碰。
    rate = AXIOMS / "analysis" / "ConvergenceRate.lean"
    if not rate.is_file():
        return problems + ["公式级证书自测缺件：analysis/ConvergenceRate.lean（axioms 目录）不在"]
    rel_rate = Path(PATHS.rel("core_law", "axioms", "analysis", "ConvergenceRate.lean"))
    link_cert = {"fact_id": "CONV-01",
                 "theorem": "Analysis.conv01",
                 "prover": "lean4",
                 "proof": str(rel_rate),
                 "check": "true",
                 "hash": "sha256:" + sha256(rate)}
    link_formula = "((finite(Tests) ∧ (∀ s . F(s) ⊆ Tests)) → wf_subset(pow(Tests)))"
    link_statement = ("{α State : Type*} {Tests : Set α} (hfin : Tests.Finite) "
                      "(F : State → Set α) (_hsub : ∀ s, F s ⊆ Tests) : "
                      "wf_subset (Set.powerset Tests)")
    link_symbols = [{"symbol": "finite", "lean": "Set.Finite"},
                    {"symbol": "pow", "lean": "Set.powerset"},
                    {"symbol": "wf_subset", "lean": "wf_subset"}]

    def write_link(path: Path, **over) -> None:
        row = {"fact_id": "CONV-01", "theorem": "Analysis.conv01",
               "proof": str(rel_rate), "formula": link_formula,
               "statement": link_statement, "symbol_map": link_symbols, **over}
        lines = ["[statement_link]"]
        for key, value in row.items():
            if key == "symbol_map":
                items = ", ".join("{ symbol = %s, lean = %s }"
                                  % (json.dumps(e["symbol"], ensure_ascii=False),
                                     json.dumps(e["lean"], ensure_ascii=False))
                                  for e in value)
                lines.append(f"symbol_map = [ {items} ]")
            else:
                lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        (tmp_root / rel_rate).parent.mkdir(parents=True)
        (tmp_root / rel_rate).write_text(rate.read_text(encoding="utf-8"), encoding="utf-8")
        links = tmp_root / LINK_DIR
        links.mkdir(parents=True)

        absent = {**link_cert, "link": f"{LINK_DIR}/NO-SUCH.link.toml"}
        status, _detail = statement_link_status(absent, root=tmp_root)
        ok, row, _used = check_formula_one(absent, root=tmp_root)
        if status != LINK_STATUS_BROKEN or ok or row.get("link_status") != LINK_STATUS_BROKEN:
            problems.append(f"公式级证书夹具⑨失守：link 指空应红，实测 status={status} {row}")

        wrong = links / "CONV-01-wrong.link.toml"
        write_link(wrong, formula="∀ x . x = x")
        wrong_cert = {**link_cert, "link": f"{LINK_DIR}/CONV-01-wrong.link.toml"}
        ok, row, _used = check_formula_one(wrong_cert, root=tmp_root)
        if ok or row.get("link_status") != LINK_STATUS_BROKEN \
                or "公式与模型书" not in str(row.get("detail", "")):
            problems.append(f"公式级证书夹具⑩失守：链接公式对不上应红，实测 {row}")

        good = links / "CONV-01-good.link.toml"
        write_link(good)
        good_cert = {**link_cert, "link": f"{LINK_DIR}/CONV-01-good.link.toml"}
        ok, row, _used = check_formula_one(good_cert, root=tmp_root)
        if not ok or row.get("link_status") != LINK_STATUS_OK or row.get("scope") != "formula":
            problems.append(f"公式级证书夹具⑪失守：链接件全对上应判公式级，实测 {row}")

        bridged = links / "CONV-01-badbridge.link.toml"
        write_link(bridged, symbol_map=[{"symbol": "finite", "lean": "Nope.nothing"}])
        bridge_cert = {**link_cert, "link": f"{LINK_DIR}/CONV-01-badbridge.link.toml"}
        ok, row, _used = check_formula_one(bridge_cert, root=tmp_root)
        if ok or row.get("link_status") != LINK_STATUS_BROKEN:
            problems.append(f"公式级证书夹具⑫失守：符号桥指空应红，实测 {row}")

        # 夹具⑬：同一张证书只是没写 link → 仍绿，但 scope 必须是模型级。
        ok, row, _used = check_formula_one(link_cert, root=tmp_root)
        if not ok or row.get("link_status") != LINK_STATUS_NONE or row.get("scope") != "model":
            problems.append(f"公式级证书夹具⑬失守：无 link 应算模型级且不红，实测 {row}")
    return problems


def add_certificate(argv: list[str]) -> int:
    opts = {"axiom": None, "proof": None, "check": None, "prover": "lean4",
            "selector": None, "force": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--force":
            opts["force"] = True
            i += 1
        elif arg in ("--axiom", "--proof", "--check", "--prover", "--selector"):
            if i + 1 >= len(argv):
                return emit("usage", f"{arg} 缺值", 2)
            opts[arg[2:]] = argv[i + 1]
            i += 2
        else:
            return emit("usage", f"不认的参数：{arg}", 2)
    if not opts["axiom"] or not opts["proof"]:
        return emit("usage", "--add 须给 --axiom 与 --proof", 2)

    axiom_id, proof_arg = opts["axiom"], opts["proof"]
    found = find_axiom(axiom_id)
    if found is None:
        print(f"  在册无此公理：{axiom_id}")
        return emit("usage", {"axiom": axiom_id, "found": False}, 2)
    toml_path, axiom = found

    proof_rel_path = Path(proof_arg)
    if proof_rel_path.is_absolute():
        return emit("usage", "--proof 须给相对仓根路径", 2)
    proof_rel = str(Path(os.path.normpath(proof_arg)))
    proof = REPO_ANCHOR / proof_rel
    if not proof.is_file():
        print(f"  证明文件不存在：{proof_rel}")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel, "why": "proof_missing"}, 1)
    prover = str(opts["prover"]).strip()
    if prover == "lean4" and proof.stem != toml_path.stem:
        print(f"  文件名对不上：{proof.name} 须与 {toml_path.name} 同名换后缀")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel, "why": "name_mismatch"}, 1)
    selector = str(opts["selector"] or "").strip()
    if prover != "lean4" and (not selector or selector not in _read_text_soft(proof)):
        print(f"  证据档须给 --selector（测试族名，且须真出现在 {proof_rel} 里）")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel,
                               "why": "selector_missing"}, 1)

    old_cert = (axiom.get("provenance") or {}).get("certificate")
    if old_cert and not opts["force"]:
        print(f"  {axiom_id} 已有证书（{old_cert.get('hash')}）；要覆盖加 --force")
        return emit("reject", {"axiom": axiom_id, "why": "certificate_exists"}, 1)

    cert = {
        "prover": prover,
        "proof": proof_rel,
        "check": opts["check"] or (f"lean {proof_rel}" if prover == "lean4" else ""),
        "hash": "sha256:" + sha256(proof),
    }
    if prover != "lean4":
        cert["selector"] = selector
    if not cert["check"]:
        print("  证据档须给 --check（性质测试全跑命令）")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel,
                               "why": "check_missing"}, 1)
    original = toml_path.read_text(encoding="utf-8")
    try:
        new_text = write_certificate(toml_path, axiom_id, cert)
        tomllib.loads(new_text)
    except (ValueError, tomllib.TOMLDecodeError) as exc:
        print(f"  写证书失败：{exc}")
        return emit("reject", {"axiom": axiom_id, "why": "write_failed", "detail": str(exc)}, 1)

    toml_path.write_text(new_text, encoding="utf-8")
    status, detail, _ = run_check(cert["check"])
    if status != CHECK_OK:
        toml_path.write_text(original, encoding="utf-8")
        print(f"  check 未过（{status}：{detail}），已回滚 {toml_path.name}")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel, "hash": cert["hash"],
                               "check": status, "detail": detail, "rolled_back": True}, 1)

    print(f"  已挂证书 {axiom_id}：{proof_rel}  {cert['hash']}  check 退出 0")
    return emit("ok", {"axiom": axiom_id, "proof": proof_rel, "hash": cert["hash"],
                       "check": status}, 0)


def main(argv: list[str]) -> int:
    if argv[:1] == ["--selftest"]:
        problems = selftest()
        if problems:
            for p in problems:
                print(f"  [FAIL] 负例自证：{p}")
            return emit("reject", {"selftest": problems}, 1)
        print("  负例自证绿：sorry／admit 坏料必红、合法符号名与注释必绿、解析器与红因可区分；证据三态（绿／黄／红）与提醒可杀；"
              "第二查分叉（证据档缺 selector 必红、Lean 档文件名不符必红、证据档 selector 在位必绿）")
        return emit("ok", {"selftest": "green"}, 0)

    if argv[:1] == ["--print-hash"]:
        if len(argv) != 2:
            return emit("usage", "--print-hash <file>", 2)
        print("sha256:" + sha256(REPO_ANCHOR / argv[1]))
        return 0

    if argv[:1] == ["--add"]:
        return add_certificate(argv[1:])

    certs = load_certificates()
    f_certs = load_formula_certificates()
    if "--list" in argv:
        for path, axiom, cert in certs:
            print(f"  {axiom['axiom_id']}  {cert['prover']}  {cert['proof']}")
        for _path, cert in f_certs:
            link_status, _link_detail = statement_link_status(cert)
            print(f"  {cert.get('fact_id')}  {cert.get('prover')}  {cert.get('proof')}"
                  f"  （公式级／{certificate_tier(cert)}·{LINK_SCOPES[link_status]}；"
                  f"定理 {cert.get('theorem')}）")
        return emit("ok", {"certificates": len(certs), "formula_certificates": len(f_certs),
                           "ran": False}, 0)

    # 负例自证每次真跑（快、零外部依赖）：闸可杀不是自证。
    selftest_problems = selftest()

    # sorry 禁令：全量证明＋骨架 Lean 文件。
    sorry_hits = scan_sorry()
    for hit in sorry_hits:
        print(f"  [FAIL] sorry 禁令：{hit['file']}:{hit['line']} 出现关键字 {hit['word']}")

    if not certs and not f_certs:
        print("  在册证书：零")
        falsified0, unattributed0 = collect_falsifications([])
        evidence0 = evidence_rows(falsified=falsified0)
        red0 = bool(selftest_problems or sorry_hits or falsified0)
        rc = emit("ok" if not red0 else "reject",
                  {"certificates": 0, "formula_certificates": 0,
                   "failed": [], "sorry": sorry_hits,
                   "selftest": selftest_problems,
                   "falsified": falsified0, "unattributed": unattributed0,
                   "evidence_tiers": evidence0, "evidence_debt": len(debt_rows(evidence0)),
                   "evidence_falsified": len(falsified_rows(evidence0))},
                  0 if not red0 else 1)
        print_debt_reminder(evidence0)  # 三态提醒恒在末行：红阻塞、黄不阻塞。
        return rc

    failed = []
    reasons = {CHECK_FAILED: [], ENV_MISSING: [], NOT_RUN: [], "unparsed": []}
    cert_failures: list[tuple[str, dict]] = []
    previous = previous_axioms_used()
    used_rows: list[dict] = []
    for path, axiom, cert in certs:
        ok, row, used = check_one(path, axiom, cert)
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {axiom['axiom_id']}  {row}")
        if not ok:
            failed.append(axiom["axiom_id"])
            cert_failures.append((axiom["axiom_id"], row))
            status = row["check_status"]
            if status in (CHECK_FAILED, ENV_MISSING, NOT_RUN):
                reasons[status].append(axiom["axiom_id"])
            elif row.get("axioms_parsed") is False:
                reasons["unparsed"].append(axiom["axiom_id"])
        if cert["proof"].endswith(".lean"):
            if row["check_status"] in (ENV_MISSING, NOT_RUN):
                # 判卷器没跑（缺件／没跑）：保留上次好行，不拿环境缺件当证伪。
                used_rows.extend(previous.get(axiom["axiom_id"], []))
            else:
                used_rows.extend(used)

    for _path, fcert in f_certs:
        ok, row, used = check_formula_one(fcert)
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {row['fact_id']}（公式级／{row['tier']}·{row['scope']}"
              f"·定理 {row['theorem']}）  {row}")
        if not ok:
            failed.append(row["fact_id"])
            cert_failures.append((row["fact_id"], row))
            status = row["check_status"]
            if status in (CHECK_FAILED, ENV_MISSING, NOT_RUN):
                reasons[status].append(row["fact_id"])
            elif row.get("axioms_parsed") is False:
                reasons["unparsed"].append(row["fact_id"])
        if row["check_status"] in (ENV_MISSING, NOT_RUN):
            used_rows.extend(previous.get(row["fact_id"], []))
        else:
            used_rows.extend(used)

    rewritten, note = write_axioms_used(used_rows)
    print(f"  #print axioms 账：{len(used_rows)} 行 → "
          f"{AXIOMS_USED.relative_to(ROOT)}（{note}）")

    total_certs = len(certs) + len(f_certs)
    print(f"  证书 {total_certs} 张（公理 {len(certs)}＋公式级 {len(f_certs)}），"
          f"{total_certs - len(failed)} 绿"
          f"；红因：证明失败 {len(reasons[CHECK_FAILED])}／环境缺件 {len(reasons[ENV_MISSING])}"
          f"／未跑 {len(reasons[NOT_RUN])}／axioms 未解析 {len(reasons['unparsed'])}"
          f"；sorry 命中 {len(sorry_hits)}")

    red = bool(failed or sorry_hits or selftest_problems)
    falsified, unattributed = collect_falsifications(cert_failures)
    evidence = evidence_rows(falsified=falsified)
    debt = debt_rows(evidence)
    red = red or bool(falsified)
    rc = emit("ok" if not red else "reject",
              {"certificates": total_certs, "axiom_certificates": len(certs),
               "formula_certificates": len(f_certs), "failed": failed, "reasons": reasons,
               "sorry": sorry_hits, "selftest": selftest_problems,
               "falsified": falsified, "unattributed": unattributed,
               "axioms_used": str(AXIOMS_USED.relative_to(ROOT)),
               "axioms_used_rows": len(used_rows), "rewritten": rewritten,
               "evidence_tiers": evidence, "evidence_debt": len(debt),
               "evidence_falsified": len(falsified_rows(evidence))},
              0 if not red else 1)
    print_debt_reminder(evidence)  # 三态提醒恒在末行：红阻塞、黄不阻塞。
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
