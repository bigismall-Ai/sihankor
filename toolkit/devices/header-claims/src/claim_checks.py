#!/usr/bin/env python3
"""声明检查登记处（claim-checks）——头注里每条承重声明对应一段可执行判据。

被防漂门 py/header_claims.py 消费：core/law/header-claims.toml 里每条 [[claim]] 的
`check` 必须在这里登记，门每次跑都真执行一遍（不跑＝假门）。

约定：
  - 每个检查返回 `(ok: bool, detail: str)`；detail 在失败时写清「哪条断言没兑现」；
  - 坏料全住 tempfile／内存夹具，不碰盘上法册（跑门不改法）；
  - 检查 id 连字符小写、全局唯一；登记即须被 claim 引用（门查「无人引用即红」）。
"""
from __future__ import annotations

import ast
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

import context_assembler as ca

import boot  # noqa: E402  唯一 bootstrap（子进程前言要喂引导件的家：R143.2②）
from boot import repo_root, paths as _paths  # noqa: E402

TOOL = "claim-checks"
ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 运行时源面（grep 的对象）：py 不 import runtime（零 import 家规），
#: 只用 subprocess 跑 grep 读源码——照 py/intent_events.py 的先例。
RUNTIME_SRC = PATHS.get("runtime_sihruntime")
#: reason_code 字面量形：`"reason_code": "real"` ／ `reason_code="real"`。
#: 值不限定 ASCII——非 ASCII 的写法同样要被抓出来（越闭集即红）。
REASON_CODE_LITERAL_RE = r"""reason_code["']?\s*[:=]\s*["']([^"']+)["']"""
#: 拒点的 rule 字面量形：`raise Reject("AGT-05", …)`。
REJECT_RULE_RE = r"""raise Reject\(["']([A-Z0-9-]+)["']"""

# id → (人读说明, 判据函数)。顺序即登记序，便于 --list 与报告抄排。
CHECKS: dict[str, tuple[str, Callable[[], tuple[bool, str]]]] = {}


def machine_check(check_id: str, desc: str):
    """登记一个机器检查（重复 id 直接炸——撞名会让两条 claim 悄悄共用一段判据）。"""
    def deco(fn):
        if check_id in CHECKS:
            raise RuntimeError(f"检查 id 重复：{check_id}")
        CHECKS[check_id] = (desc, fn)
        return fn
    return deco


# ———————————————— 夹具小工具（不落盘法册） ————————————————

def _load_fixture(mutate=None) -> dict:
    doc = ca._fixture_registry()
    if mutate is not None:
        mutate(doc)
    with tempfile.TemporaryDirectory() as tds:
        return ca.load_registry(ca._write_registry(doc, Path(tds)))


def _load_reject(mutate, needle: str) -> tuple[bool, str]:
    try:
        _load_fixture(mutate)
    except ca.AssembleError as e:
        return (needle in str(e), str(e))
    return (False, "没有拒载（声明无实现＝假门）")


def _assemble(extra=None, mutate_reg=None, share_overrides=None,
              budget: int = 100) -> dict:
    doc = ca._fixture_registry()
    if mutate_reg is not None:
        mutate_reg(doc)
    with tempfile.TemporaryDirectory() as tds:
        td = Path(tds)
        art = td / "artifacts"
        art.mkdir()
        (art / "big.txt").write_text("\n".join(f"line {i}" for i in range(1, 41)),
                                     encoding="utf-8")
        reg = ca.load_registry(ca._write_registry(doc, td))
        plan = ca._fixture_plan(budget=budget, extra=extra)
        ca.declare_slots(plan, reg)
        return ca.assemble(plan, reg, art, allow_foreign=True,
                           share_overrides=share_overrides)


def _assemble_reject(extra, needle: str, share_overrides=None) -> tuple[bool, str]:
    try:
        _assemble(extra=extra, share_overrides=share_overrides)
    except ca.AssembleError as e:
        return (needle in str(e), str(e))
    return (False, "没有拒装（声明无实现＝假门）")


# ———————————————— 六条声明的检查 ————————————————

@machine_check("locator_derived_at_load",
               "id==locator 而 loading≠derived 即整册拒载；保持 derived 则放行")
def locator_derived_at_load() -> tuple[bool, str]:
    def mut(doc):
        next(r for r in doc["kind"] if r["id"] == "locator")["loading"] = "resident"

    ok_neg, detail = _load_reject(mut, "derived")
    try:
        good = _load_fixture()
        ok_pos = good["kinds"]["locator"]["loading"] == "derived"
    except ca.AssembleError as e:                       # 正例被自家人误拒
        return (False, f"正例也被拒：{e}")
    return (ok_neg and ok_pos, f"负例＝{detail}；正例 locator=derived")


@machine_check("registry_full_file_hash",
               "指纹随整份文件字节变：只改注释也换指纹；同文件同文同指纹")
def registry_full_file_hash() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tds:
        path = ca._write_registry(ca._fixture_registry(), Path(tds))
        before = ca.load_registry(path)["version"]
        same = ca.load_registry(path)["version"]
        path.write_text(path.read_text(encoding="utf-8") + "# 只改注释一个字\n",
                        encoding="utf-8")
        after = ca.load_registry(path)["version"]
    ok = (before.startswith("ck:") and before == same and after != before)
    return (ok, f"{before} / 同文 {same} / 只改注释 {after}")


@machine_check("unknown_kind_at_entry",
               "未声明 kind 在装配入口第一条拒（先于份额覆盖等别的校验）")
def unknown_kind_at_entry() -> tuple[bool, str]:
    # 同一次调用里塞两处坏料：坏的份额覆盖（2.0）与未知 kind。若未知 kind 不是入口第一验，
    # 报出来的会是份额覆盖的错——这正是「时点错位」的机械指纹。
    ok_neg, detail = _assemble_reject(
        extra=[{"id": "mystery", "kind": "unknown-kind", "tokens": 5, "match": "hit"}],
        needle="未在注册表声明",
        share_overrides={"charter": 2.0})
    return (ok_neg, detail)


@machine_check("verify_structural_only",
               "verify 只验闭集与 untrusted≠none；按值执行的复核确实不存在")
def verify_structural_only() -> tuple[bool, str]:
    def bad_verify(doc):
        doc["kind"][0]["verify"] = "bogus"

    def none_untrusted(doc):
        next(r for r in doc["kind"] if r["id"] == "tool-result")["verify"] = "none"

    ok_a, d_a = _load_reject(bad_verify, "verify")
    ok_b, d_b = _load_reject(none_untrusted, "untrusted")
    try:
        # 正例面：charter(verify=guide)／snippet(verify=source) 原样装入——
        # 若将来真做了按值复核，这条正例与声明必须同批改，否则门红即是正确行为。
        res = _assemble()
        ok_c = any(c["kind"] == "charter" for c in res["sections"])
    except ca.AssembleError as e:
        return (False, f"正例被拒：{e}")
    return (ok_a and ok_b and ok_c,
            f"坏 verify＝{d_a}；untrusted+none＝{d_b}；正例装入＝{ok_c}")


@machine_check("drop_summarize_is_plain_drop",
               "drop=summarize 超份额时直接丢（留 policy=summarize），不生成摘要")
def drop_summarize_is_plain_drop() -> tuple[bool, str]:
    def mut(doc):
        next(r for r in doc["kind"] if r["id"] == "snippet")["drop"] = "summarize"

    # snippet 份额 .4 × 预算 100 ＝ cap 40；已有 20，再塞 35 → 55 > 40，必被丢。
    res = _assemble(mutate_reg=mut, extra=[{"id": "b.py#1-3", "kind": "snippet",
                                            "tokens": 35, "match": "hit",
                                            "source": "b.py", "content": "y",
                                            "version": "v1"}])
    drop = next((d for d in res["dropped"] if d["id"] == "b.py#1-3"), None)
    ok = (drop is not None and drop["policy"] == "summarize"
          and not any(c["id"] == "b.py#1-3" for c in res["sections"]))
    return (ok, str(drop))


@machine_check("derived_derivation_shape_only",
               "derived 只验 derivation 形；条目内容不校验是否命中 evidence_req")
def derived_derivation_shape_only() -> tuple[bool, str]:
    base = {"id": "loc-bad", "kind": "locator", "tokens": 10,
            "source": "stack", "content": "a.py:sym:1 [1-1] 堆栈命中"}

    ok_a, d_a = _assemble_reject(extra=[dict(base)], needle="CTX-20")
    ok_b, d_b = _assemble_reject(
        extra=[dict(base, derivation="artifact:xyz.json")], needle="形不合")
    try:
        # 正例：凭据形合即放行——条目是「凭空指路」（made/up.py 不在任何 evidence_req 里）
        # 也照样装得进去，这正是本声明的限度（候办 H-6），不是漏洞被藏起来。
        res = _assemble(budget=2000, extra=[dict(base, id="loc-bogus",
                                                 content="made/up.py:sym:1 [1-1] 胡说",
                                                 derivation="ev:round-25")])
        card = next((c for c in res["sections"] if c["id"] == "loc-bogus"), None)
        ok_c = card is not None and card.get("derivation") == "ev:round-25"
    except ca.AssembleError as e:
        return (False, f"形合凭据反被拒：{e}")
    return (ok_a and ok_b and ok_c,
            f"缺凭据＝{d_a}；形不合＝{d_b}；条目未校验仍装入＝{ok_c}")


# ———————————————— 第七条声明的检查（冷热面一批） ————————————————

def _grep(pattern: str) -> list[str]:
    """subprocess 跑 grep 读运行时源码（不 import runtime——零 import 家规）。"""
    proc = subprocess.run(["grep", "-rnoE", pattern, str(RUNTIME_SRC)],
                          capture_output=True, text=True, check=False)
    if proc.returncode not in (0, 1):        # 0＝有命中；1＝无命中；其它＝grep 自己坏了
        raise RuntimeError(f"grep 跑不了（rc={proc.returncode}）：{proc.stderr[:200]}")
    return [line for line in proc.stdout.splitlines() if line]


def _codes_outside(text: str, closed: set[str]) -> list[str]:
    """给定一段源码，抽出越出闭集的 reason_code 字面量（检测器本体，可单测）。"""
    out = []
    for m in re.finditer(REASON_CODE_LITERAL_RE, text):
        code = m.group(1)
        if code not in closed:
            out.append(code)
    return out


@machine_check("reason_code_literals_in_closed_set",
               "各发射点的 reason_code 字面量 ∈ 数据件七值闭集；越闭集即红")
def reason_code_literals_in_closed_set() -> tuple[bool, str]:
    """grep 全部发射点 → 逐条对表闭集；另核拒点的 rule 都在数据件对照表里。

    闭集住 core/law/context-kinds.toml [reason_codes]——本检查不自建闭集。
    负例自证：造一个越闭集的字面量，检测器必须抓得到（否则这条检是假门）。
    """
    reg = ca.load_registry(ca.REGISTRY)
    spec = reg["reason_codes"]
    closed = set(spec["closed"])
    if not closed:
        return (False, "数据件闭集为空——判据面没了，这条检无从对表")
    hits = _grep(REASON_CODE_LITERAL_RE)
    if not hits:
        return (False, "一个发射点都没扫到——grep 口径失效（防漂门自己瞎了）")
    codes = []
    for line in hits:
        m = re.search(REASON_CODE_LITERAL_RE, line)
        if m:
            codes.append((line, m.group(1)))
    bad = [(where, code) for where, code in codes if code not in closed]
    rules = set()
    for line in _grep(REJECT_RULE_RE):
        m = re.search(REJECT_RULE_RE, line)
        if m:
            rules.add(m.group(1))
    unmapped = sorted(r for r in rules if r not in spec["rule_map"])
    # 负例自证：越闭集的字面量必须被抓出来（ASCII 越界值与非 ASCII 越界值各一）。
    probe = 'x = {"reason_code": "bogus"}'
    probe_cn = 'x = {"reason_code": "胡说八道"}'
    caught = _codes_outside(probe, closed) + _codes_outside(probe_cn, closed)
    ok_probe = caught == ["bogus", "胡说八道"]
    ok = (not bad) and (not unmapped) and ok_probe
    detail = (f"发射点字面量 {len(codes)} 处（{len(hits)} 行命中）；越闭集＝{bad[:3]}；"
              f"拒点 rule {len(rules)} 个、未映射＝{unmapped}；负例自证＝{ok_probe}")
    return (ok, detail)


# ———————————————— 第八条声明的检查（执法登记批·AGT-14 语义钉） ————————————————

#: AGT-14 法源锚（行号级引用，随本检冻结；改法文须同批改本检——钉 ref 内容哈希对表）：
#:   core/mathematical-model/agent-runtime.toml AGT-14「spent(a,t)=tokens(ctx)+responded_tokens，
#:   逐条相加」；core/law/rulings/context-ledger.md §四（输入估算器口径——C1 两处口径并存，
#:   本钉钉「逐条相加、无自报、无重复计」三件事，口径归属候口径批裁定）。
_SPEND_CHILD = (
    "import json, sys\n"
    "from types import SimpleNamespace\n"
    "sys.path.insert(0, {boot_home!r})\n"
    "sys.path.insert(0, {runtime!r})\n"
    "from sihruntime.gateway import Gateway\n"
    "events = json.loads(sys.argv[1])\n"
    "gw = object.__new__(Gateway)\n"
    "gw.ledger = SimpleNamespace(events=events)\n"
    "print(gw._spent_tokens('a'))\n"
)


@machine_check("spent_tokens_sums_ledger",
               "AGT-14：花费＝账面实付逐条相加、无自报、无重复计——合成 mini 账本经 subprocess 调 "
               "runtime 网关同口径复算（py 不 import runtime——零 import 家规照第 7 检先例）")
def spent_tokens_sums_ledger() -> tuple[bool, str]:
    """合成账本正例绿＋自报篡改负例被钉（执法登记批考题⑥）。

    实付口径照 gateway._spent_tokens（实付制批 2026-11-15 升级）：只认
    model.responded(tokens)／external.called(tokens) 两实付型——model.requested 的
    input_tokens 是估算，出判死面只进预警；spend.total 自报面**不入账**——
    若网关哪天把自报总数当账，本检立即红（这就是「出生绿」的牙）。
    """
    import enforcement_registry as ereg

    events = [
        {"type": "model.requested", "payload": {"actor": "a", "input_tokens": 30}},
        {"type": "model.responded", "payload": {"actor": "a", "tokens": 12}},
        {"type": "model.requested", "payload": {"actor": "a", "input_tokens": 8}},
        {"type": "model.responded", "payload": {"actor": "a", "tokens": 5}},
        {"type": "external.called", "payload": {"actor": "a", "tokens": 7}},
        {"type": "model.requested", "payload": {"actor": "b", "input_tokens": 999}},
        # 自报篡改面：自报总数事件必须被无视（AGT-14 无自报）。
        {"type": "spend.total", "payload": {"actor": "a", "tokens": 99999}},
    ]
    expected = ereg.sum_events_like_gateway(events, actor="a")     # 实付 12+5+7＝24（requested 30／8 是估算，出判死面）
    counterfeit = sum(int(e["payload"].get("tokens",
                                          e["payload"].get("input_tokens", 0)))
                      for e in events if e["payload"].get("actor") == "a")
    if expected == counterfeit:
        return (False, "py 侧口径镜与自报面不可分辨（负例失效＝假门）")
    proc = subprocess.run(
        [sys.executable, "-I", "-c",
         _SPEND_CHILD.format(root=str(ereg.ROOT), runtime=str(ereg.ROOT / "runtime"),
                             boot_home=str(Path(boot.__file__).resolve().parent)),
         json.dumps(events)],
        capture_output=True, text=True, cwd=str(ereg.ROOT), check=False)
    if proc.returncode != 0:
        return (False, f"网关复算跑不了（rc={proc.returncode}）：{proc.stderr[-200:]}")
    try:
        got = int(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return (False, f"网关复算输出读不了：{proc.stdout[-120:]!r}")
    ok = (got == expected)
    detail = (f"合成账本逐条相加＝{expected}；网关 _spent_tokens＝{got}；"
              f"自报面（99999 当账）＝{counterfeit}——{'一致' if ok else '不一致'}")
    return (ok, detail)


# ———————————————— 第九条声明的检查（产品／预研边界批，RUL product-lab-boundary） ————————————————

#: 预研仓的 Python 包根：只对 import 语句判红（叙述性提及不是依赖）。
FOREIGN_PY_MODULES = frozenset({"briefing", "nomenclator", "voyage"})
#: 依赖／调用形：预研仓名与预研仓命令路径。正则源码自身不含整字（字符类与非捕获组
#: 写法使本文件不被自己扫红——检查件必须能站在自己的扫描面里）。
FOREIGN_REF_RE = re.compile(r"sia[-_]harness|bin/(?:sia|components)")
#: 依赖声明形：只有 `path = ...` 键承载「指向预研仓」的依赖（Cargo／pyproject 同形）；
#: 数据件里的分类标签（如路线视图的域前缀）不是依赖，不按裸词判红。
FOREIGN_DEP_RE = re.compile(r"\bpath\s*=")


def _py_foreign_hits(text: str) -> list[tuple[int, str]]:
    """一段 Python 源码的越界依赖（AST 判 import；字符串常量判仓名／命令路径）。"""
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return [(e.lineno or 0, f"解析失败（{e.msg}）——没法证明干净")]
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in FOREIGN_PY_MODULES:
                    hits.append((node.lineno, f"import {alias.name}"))
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            root = (node.module or "").split(".")[0]
            if root in FOREIGN_PY_MODULES:
                hits.append((node.lineno, f"from {node.module} import …"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            m = FOREIGN_REF_RE.search(node.value)
            if m:
                hits.append((node.lineno, f"引用 {m.group(0)}"))
    return hits


def _text_foreign_hits(text: str) -> list[tuple[int, str]]:
    """非 Python 源码（.rs／钩子脚本）按行判仓名与命令路径。"""
    hits: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        m = FOREIGN_REF_RE.search(line)
        if m:
            hits.append((lineno, f"引用 {m.group(0)}"))
    return hits


def _toml_foreign_hits(text: str) -> list[tuple[int, str]]:
    """数据件只判 `path = ...` 依赖声明；分类标签不是依赖，不连坐。"""
    hits: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if FOREIGN_DEP_RE.search(line):
            m = FOREIGN_REF_RE.search(line)
            if m:
                hits.append((lineno, f"path 依赖 {m.group(0)}"))
    return hits


def _scan_product_roots(root: Path) -> list[str]:
    """扫产品仓 py/、rust/：返回「文件:行:命中」，空＝干净（二进制件跳过）。

    Rust 的 target／Python 的 __pycache__ 是构建产物；遍历时整棵剪枝，
    既不读产物里的依赖字样，也不把成千上万个产物文件纳入排序面。
    """
    hits: list[str] = []
    for base in ("py", "rust"):
        paths: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root / base):
            dirnames[:] = sorted(
                name for name in dirnames
                if name != "__pycache__" and not (base == "rust" and name == "target")
            )
            here = Path(dirpath)
            paths.extend(here / name for name in filenames if (here / name).is_file())
        for path in sorted(paths):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if path.suffix == ".py":
                found = _py_foreign_hits(text)
            elif path.suffix == ".toml":
                found = _toml_foreign_hits(text)
            else:
                found = _text_foreign_hits(text)
            rel = path.relative_to(root)
            hits += [f"{rel}:{line}:{what}" for line, what in found]
    return hits


@machine_check("foreign_dependency_free",
               "产品边界：py/、rust/ 下代码件不许 import／调用预研件——三个预研模块名、"
               "预研仓命令路径、path 依赖声明，出现即红（负例三型自证）")
def foreign_dependency_free(product_hits: list[str] | None = None) -> tuple[bool, str]:
    """RUL product-lab-boundary：产品不 import／不调用／不把预研件当运行时依赖。

    判红口径＝依赖形与调用形（import 语句／仓名或命令路径常量／path 依赖声明）；
    叙述性提及与数据件分类标签不是依赖，不连坐。
    product_hits 由单次门禁调用预扫后注入，供 evaluate／selftest 复用；直接调用本检时
    仍重新扫描，不跨调用缓存。
    负例自证（临时目录三型坏料＋一型正常件，全内存，不碰盘上法源）：三型都必须被抓、
    正常件必须放行——漏抓一型即本检自红。
    """
    hits = _scan_product_roots(ROOT) if product_hits is None else product_hits
    # 坏料字符串用拼串写出：整字不出现在本文件常量里，检查件不扫红自己。
    bad_call = 'run(["bin/' + 's' + 'ia"])\n'
    bad_use = "use sia_" + "harness::terms;\n"
    with tempfile.TemporaryDirectory() as tds:
        td = Path(tds)
        (td / "py").mkdir()
        (td / "rust").mkdir()
        (td / "py" / "bad_import.py").write_text("import briefing\n", encoding="utf-8")
        (td / "py" / "bad_call.py").write_text(bad_call, encoding="utf-8")
        (td / "rust" / "bad_use.rs").write_text(bad_use, encoding="utf-8")
        (td / "py" / "good.py").write_text("import json\njson.dumps({})\n",
                                           encoding="utf-8")
        probes = _scan_product_roots(td)
    caught_import = any("import briefing" in p for p in probes)
    caught_call = any("bin/" in p for p in probes)
    caught_use = any("sia_" in p for p in probes)
    ok_neg = caught_import and caught_call and caught_use and len(probes) == 3
    ok_pos = _py_foreign_hits("import json\njson.dumps({})\n") == []
    ok = (not hits) and ok_neg and ok_pos
    detail = (f"产品仓 py/、rust/ 代码件命中 {len(hits)} 处{('：' + str(hits[:3])) if hits else ''}；"
              f"负例三型（import／命令路径／use）＝{ok_neg}（抓到 {len(probes)} 处）；"
              f"正常件放行＝{ok_pos}")
    return (ok, detail)
