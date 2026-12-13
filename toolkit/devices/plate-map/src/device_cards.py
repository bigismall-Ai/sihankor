"""设备判重门（device_cards）——设备卡必在、必读、必不重；存量无卡设备只许减不许增。

用法：
    python3 sih plate-map --cards                  # 全量：逐台出结论，末行单行 JSON
    python3 sih plate-map --cards --staged         # 提交闸：只判本笔要提交的索引树
    python3 sih plate-map --cards --family <设备名>  # 列该设备的同口家族（只列不判）
    python3 sih plate-map --selftest               # 经 platec.py 一并跑本件的负例自检
退出码：0＝ok；1＝有红；2＝用法错或异常（异常一律红，不吞成绿）。

判据（RUL device-tide-and-identity §三登记权／§四判重键＝身份／§七 dup → ¬register(i) ∨ ¬register(j)；
ZCode 裁 R541；卡 schema 升 architecture-prep/device-card@2）：

  · 卡（card.toml）键集＝@1 的 24 键原样，一字不多不少（closed_keys 真执行）。
  · 契约：卡上每个 contract 名必须在 core/law/contract-types.toml 有一行；表装载即验
    （id 重名／check 不在闭集／enum 无 values／negative 空或竟通过——整表拒载）。
  · 必读（卡对不对得上代码）：卡上 kind=cli-flag 的输入名集合，必须等于该设备各 entrypoint
    文件里认得的全部命令行旗标（下称「代码旗标」）；卡上多了、少了都红。entrypoints 与
    sources 的 path 必须在树里；acceptance_cmd 的 -s 必须指向该设备自己的 tests 目录（或其子目录）且非空。
  · 身份（名字、说明、出处、实现路径一律不进）：
        In(d)  = 卡上 required=true 的输入的 contract 名，排序
        Out(d) = 卡上 kind≠exit-code 的输出的 (kind, contract)，排序
        Acc(d) = 该设备 tests 目录全部文件的（文件名, 内容哈希）多重集，α-归一后取
        身份 = (In, Out, Acc)；同口 = In 相同 ∧ Out 相同；同身份 = 三格全同。
  · 进册（admit）⟺ 有卡 ∧ 键集合规 ∧ 契约名全解得开 ∧ 对得上代码 ∧ 验收内容算得出。
    进不了的不参与判重，原因如实报（没挂载就不进册，不是「疑似」）。
  · 棘轮：基线件 toolkit/devices/plate-map/data/card-baseline.toml（sih/device-card-baseline@1）
    两张单 cardless／defects 只许减不许增；出现既无卡又不在 cardless 的目录、有卡却进不了册
    又不在 defects、或单里已经好了没划掉——都红。
  · 判重范围与时机：凡进得了册的卡两两比；同身份即红（same_identity）。同口不同验收不红，只进 families。
  · 同口家族（R39-DUP3c 甲）：族键＝(In, Out, touches)——touches 是该设备**源码里碰到的仓内
    位置集合**（见 touches 函数：AST 字符串常量里的位置串 ∪ 等于键表键名的常量，记作 key:<键名>）。
    只读源码，不读卡、不读散文。族只是读数面（不判红），但族界因此从「只在 Out」细化到
    「进出口同且碰到的位置面一致」。身份判据（In／Out／Acc 与 duplicates 判法）一字未改。

α-归一：每台设备的「自身标识集」＝卡上 device_id、entrypoints 的 name、sources 里实现件的文件名
去扩展名，各取连字符／下划线两种写法。比较 i、j 两台设备的验收内容时，把 i 的标识集与 j 的标识集
的并集里的记号在双方的文件名与文件内容里按整词（前后不是字母数字；下划线／连字符／点算分隔）替换成同一个占位记号后
再比——「整件照抄连名字一起改」与「照抄没改名」都判相同。记号短于 4 个字符或是纯常见词
（cli／root／chat／bench／guard／judge／eyes／formal）的，不拿去替换对方，只拿去替换自己。

口径偏差（如实登记，2026-12-13，ZCode 裁 R541 的「用 ast 取 add_argument」一条）：本仓设备
**大多**手写 argv 解析（`arg == '--x'`、`_arg_value(argv,'--x')`、
`opts = {'--x': …}`、`'--x' in args`、`arg.startswith('--x')`），但个别设备（活页账命令行
`page_ledger`）确实用 argparse。故「代码旗标」按下述五条机械
规则取（同一套规则对所有设备，不按设备私设）：① add_argument 首参；② 名字含 flag／arg_value／
option／take_option／opt／arg 的取位函数的 '--x' 实参；③ 字典字面量的 '--x' 键；④ 与 '--x' 的
== 比较；⑤ 容器名含 arg／opt 的 `'--x' in 容器`；另 `startswith('--x')` 计入。帮助旗（-h／--help）
不计契约输入。取的是「代码认得的旗标面」，与卡上 cli-flag 输入逐名对表。

盲区（照实写）：同口但 tests 内容确实不同的「另写一套」判不出——按法是合法共存，不是重复；
类型名在两张卡上标得不一致（一个标 str 一个标 path-new）会判成不同口——这是类型表的纪律问题，
靠补卡时统一标法。同口家族靠 touches 细化后仍认不出「位置面相同、语义不同」的两件
（touches 只认位置串与键名，不认语义）。
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

import desk_wake as _wake

TOOL = "plate-map"
CARD_SCHEMA = "architecture-prep/device-card@2"
BASE_SCHEMA = "sih/device-card-baseline@1"
BASELINE_REF = "2e505467"

#: 卡键闭集＝@1 的 24 键原样（读 11 张 @1 卡取并集），一字不多不少。
KEYS = frozenset({
    "acceptance_cmd", "baseline", "card", "closed_keys", "compat_until", "depends_on",
    "device_id", "draft", "entrypoints", "exit_codes", "inputs", "lifecycle", "notes",
    "outputs", "owner_context", "production_consumer", "responsibility", "schema",
    "sources", "spec", "spec_id", "src", "stage", "tests",
})

#: 契约类型表 check 闭集。
CHECKS = frozenset({
    "flag", "str", "str-nonempty", "int", "float", "enum",
    "path-existing", "path-new", "path-key", "git-rev", "json-envelope",
})

#: α-归一：不拿去替换对方的纯常见词（短于 4 字符的另按长度判）。
COMMON_TOKENS = frozenset({"cli", "root", "chat", "bench", "guard", "judge", "eyes", "formal"})
PLACEHOLDER = "\u27eaID\u27eb"
FLAG_RE = re.compile(r"^--[a-z0-9][a-z0-9-]*$")
KEY_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
GIT_REV_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/~^@{}-]*$")
HELP_FLAGS = {"-h", "--help"}


SEP = chr(47)


def _j(*parts: str) -> str:
    return SEP.join(parts)


def _p(*parts: str) -> str:
    return SEP.join(p.strip(SEP) for p in parts if p and p.strip(SEP))


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- 树面

class FsTree:
    """工作树面：只读，按前缀列举。"""

    kind = "worktree"

    def __init__(self, root: Path):
        self.root = Path(root)

    def paths_under(self, rel: str) -> list[str]:
        base = self.root / rel
        if not base.is_dir():
            return []
        out = []
        for p in base.rglob("*"):
            if p.is_file() and ".git" not in p.parts:
                out.append(p.relative_to(self.root).as_posix())
        return sorted(out)

    def exists(self, rel: str) -> bool:
        return (self.root / rel).is_file()

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")


class DictTree:
    """内存树面（自检用）：{相对路径: 文本}。"""

    kind = "memory"

    def __init__(self, files: dict[str, str]):
        self.files = dict(files)

    def paths_under(self, rel: str) -> list[str]:
        prefix = rel.rstrip("/") + "/"
        return sorted(p for p in self.files if p.startswith(prefix))

    def exists(self, rel: str) -> bool:
        return rel in self.files

    def read(self, rel: str) -> str:
        return self.files[rel]


class GitTree:
    """索引树面（--staged 用）：成员＝git 索引（或某个提交的树）；内容按 blob 取，不读工作树。"""

    kind = "index"

    def __init__(self, root: Path, rev: str | None = None, fallback: "GitTree | None" = None):
        self.root = Path(root)
        self.rev = rev
        self.fallback = fallback
        self._files: set[str] = set()
        self._cache: dict[str, str] = {}
        self._load()

    def _git(self, *args: str) -> bytes:
        proc = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:300])
        return proc.stdout

    def _load(self) -> None:
        if self.rev is None:
            raw = self._git("ls-files", "-z")
        else:
            raw = self._git("ls-tree", "-r", "-z", "--name-only", self.rev)
        self._files = {p.decode("utf-8") for p in raw.split(b"\0") if p}

    def paths_under(self, rel: str) -> list[str]:
        prefix = rel.rstrip("/") + "/"
        return sorted(p for p in self._files if p.startswith(prefix))

    def exists(self, rel: str) -> bool:
        return rel in self._files

    def read(self, rel: str) -> str:
        if rel in self._cache:
            return self._cache[rel]
        if rel not in self._files:
            if self.fallback is not None:
                return self.fallback.read(rel)
            raise KeyError(rel)
        spec = ":" + rel if self.rev is None else f"{self.rev}:{rel}"
        text = self._git("show", spec).decode("utf-8", "replace")
        self._cache[rel] = text
        return text


# ---------------------------------------------------------------- 契约类型表

def check_value(kind: str, value, values=None) -> bool:
    """机器判据：给定 check 名与一个样例值，回它是否合格。"""
    if kind == "flag":
        return isinstance(value, str) and bool(FLAG_RE.match(value)) and "=" not in value
    if kind == "str":
        return isinstance(value, str)
    if kind == "str-nonempty":
        return isinstance(value, str) and bool(value.strip())
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "enum":
        return isinstance(value, str) and isinstance(values, list) and value in values
    if kind in ("path-existing", "path-new"):
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            return False
        return not (value.strip() in (".", "..") or "//" in value or value.endswith("/"))
    if kind == "path-key":
        return isinstance(value, str) and bool(KEY_NAME_RE.match(value))
    if kind == "git-rev":
        return isinstance(value, str) and bool(GIT_REV_RE.match(value))
    if kind == "json-envelope":
        if not isinstance(value, str) or not value.strip():
            return False
        try:
            doc = json.loads(value)
        except (json.JSONDecodeError, ValueError):
            return False
        return isinstance(doc, dict)
    return False


def load_types(tree, types_rel: str) -> tuple[dict, list[str]]:
    """装载契约类型表；任一行不合格即整表拒载（回空表＋红单）。"""
    if not tree.exists(types_rel):
        return {}, [f"契约类型表不在树里：{types_rel}"]
    try:
        doc = tomllib.loads(tree.read(types_rel))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        return {}, [f"契约类型表读不懂：{exc}"]
    rows = doc.get("type") or []
    problems: list[str] = []
    table: dict[str, dict] = {}
    if not isinstance(rows, list) or not rows:
        return {}, ["契约类型表没有 [[type]] 行"]
    for row in rows:
        if not isinstance(row, dict):
            problems.append(f"契约类型表有一行不是表：{row!r}")
            continue
        tid = str(row.get("id") or "")
        if not tid:
            problems.append("契约类型表有一行缺 id")
            continue
        if tid in table:
            problems.append(f"契约类型 id 重名：{tid}")
            continue
        kind = str(row.get("check") or "")
        if kind not in CHECKS:
            problems.append(f"契约类型 {tid} 的 check 不在闭集：{kind!r}")
            continue
        if kind == "enum" and not (isinstance(row.get("values"), list) and row["values"]):
            problems.append(f"契约类型 {tid} 是 enum 却没有 values")
            continue
        if "negative" not in row or str(row.get("negative", "")).strip() == "" and kind not in (
                "str-nonempty", "path-existing", "path-new", "path-key", "git-rev"):
            problems.append(f"契约类型 {tid} 的 negative 空")
            continue
        if check_value(kind, row.get("negative"), row.get("values")):
            problems.append(f"契约类型 {tid} 的 negative 竟然通过了它自己的 check（判据没牙）")
            continue
        table[tid] = row
    if problems:
        return {}, problems
    return table, []


# ---------------------------------------------------------------- 设备枚举与卡

def device_dirs(tree, devices_rel: str) -> list[str]:
    """设备面下每个子目录＝一台设备（下划线或点开头的目录不算）。"""
    prefix = devices_rel.rstrip("/") + "/"
    names: set[str] = set()
    for path in tree.paths_under(devices_rel):
        if not path.startswith(prefix):
            continue
        rest = path[len(prefix):]
        if "/" not in rest:
            continue
        top = rest.split("/", 1)[0]
        if not top or top.startswith("_") or top.startswith("."):
            continue
        names.add(top)
    return sorted(names)


def card_rel(devices_rel: str, dev: str) -> str:
    return _p(devices_rel, dev, "card.toml")


def tests_rel(devices_rel: str, dev: str) -> str:
    return _p(devices_rel, dev, "tests")


def load_card(tree, devices_rel: str, dev: str) -> tuple[dict | None, str]:
    rel = card_rel(devices_rel, dev)
    if not tree.exists(rel):
        return None, ""
    try:
        doc = tomllib.loads(tree.read(rel))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        return None, f"card.toml 读不懂：{exc}"
    if not isinstance(doc, dict):
        return None, "card.toml 不是表"
    return doc, ""


def key_set_problems(card: dict) -> list[str]:
    keys = set(card)
    missing = sorted(KEYS - keys)
    extra = sorted(keys - KEYS)
    out = []
    if missing:
        out.append(f"卡键集缺 {missing}")
    if extra:
        out.append(f"卡键集多 {extra}")
    return out


def card_contract_names(card: dict) -> set[str]:
    names: set[str] = set()
    for item in card.get("inputs") or []:
        if isinstance(item, dict) and item.get("contract"):
            names.add(str(item["contract"]))
    for item in card.get("outputs") or []:
        if isinstance(item, dict) and item.get("contract"):
            names.add(str(item["contract"]))
    return names


# ---------------------------------------------------------------- 代码旗标（必读面）

_ACCESSOR_RE = re.compile(r"(flag|arg_value|option|take_option|^opt$|^arg$)", re.I)
_CONTAINER_RE = re.compile(r"(arg|opt)", re.I)


def _callee_name(func) -> str:
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def code_flags(source: str) -> set[str]:
    """从一份入口源码里取「代码认得的命令行旗标」——五条机械规则，见模块头注。"""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    found: set[str] = set()

    def take(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and FLAG_RE.match(node.value):
            found.add(node.value)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _callee_name(node.func)
            if name == "add_argument":
                for arg in node.args[:1]:
                    take(arg)
            elif _ACCESSOR_RE.search(name or ""):
                for arg in node.args:
                    take(arg)
            elif name == "startswith":
                for arg in node.args:
                    take(arg)
        elif isinstance(node, ast.Dict):
            for key in node.keys:
                take(key)
        elif isinstance(node, ast.Compare) and len(node.ops) == 1:
            op = node.ops[0]
            sides = [node.left] + list(node.comparators)
            if isinstance(op, ast.Eq):
                for side in sides:
                    if isinstance(side, (ast.List, ast.Tuple)):
                        for element in side.elts:
                            take(element)
                    else:
                        take(side)
            elif isinstance(op, ast.In):
                container, element = sides[-1], sides[0]
                target = container.value if isinstance(container, ast.Subscript) else container
                if isinstance(target, (ast.Name, ast.Attribute)) and _CONTAINER_RE.search(
                        _callee_name(target) or ""):
                    take(element)
    return found - HELP_FLAGS


def acceptance_dir(acceptance_cmd: str) -> str | None:
    try:
        tokens = shlex.split(acceptance_cmd)
    except ValueError:
        return None
    if "-s" not in tokens:
        return None
    i = tokens.index("-s")
    return tokens[i + 1] if i + 1 < len(tokens) else None


def code_match_problems(tree, devices_rel: str, dev: str, card: dict) -> list[str]:
    problems: list[str] = []
    entrypoints = card.get("entrypoints") or []
    sources = card.get("sources") or []
    if not entrypoints:
        problems.append("卡上没有 entrypoints（无从核代码）")
    flags: set[str] = set()
    for ep in entrypoints:
        path = str((ep or {}).get("path") or "")
        if not path:
            problems.append("entrypoint 缺 path")
            continue
        if not tree.exists(path):
            problems.append(f"entrypoint 不在树里：{path}")
            continue
        if path.endswith(".py"):
            flags |= code_flags(tree.read(path))
    for src in sources:
        path = str((src or {}).get("path") or "")
        if path and not tree.exists(path):
            problems.append(f"sources 的件不在树里：{path}")
    declared = {str(i.get("name")) for i in card.get("inputs") or []
                if isinstance(i, dict) and i.get("kind") == "cli-flag"}
    bare = {f[2:] for f in flags}
    extra = sorted(declared - bare)
    missing = sorted(bare - declared)
    if extra:
        problems.append(f"卡上登记了代码里没有的旗标 {extra}")
    if missing:
        problems.append(f"代码认得的旗标卡上漏登 {missing}")
    accept = str(card.get("acceptance_cmd") or "")
    got = acceptance_dir(accept)
    want = tests_rel(devices_rel, dev)
    if got is None:
        problems.append("acceptance_cmd 没有 -s <tests 目录>")
    elif got.rstrip("/") != want and not got.rstrip("/").startswith(want + "/"):
        problems.append(f"acceptance_cmd 的 -s 指向 {got}，不是本设备自己的 {want}（或其子目录）")
    elif not tree.paths_under(want):
        problems.append(f"本设备 tests 目录为空或不在树里：{want}")
    return problems


# ---------------------------------------------------------------- 碰到的位置（同口家族的第三格）

#: 位置串样式：仓根第一段是 8 个规划根之一，后面是路径字符。
TOUCH_POS_RE = re.compile(
    r"^(core|toolkit|records|generated|tests|engine|py|docs|rust)/[A-Za-z0-9_./\-]+")
#: 键表里算「键名」的字段（core/paths.toml 的 id／legacy_name 的 key／其它 name）。
KEY_FIELDS = ("key", "name", "id")


def registry_rel() -> str:
    """键表（core/paths.toml）的仓根相对位：由 core_law 键的父目录加文件名取，不写位置字面。"""
    law = _wake.rel("core_law")
    parent = law.rsplit(SEP, 1)[0] if SEP in law else ""
    return _p(parent, "paths.toml")


def key_names(tree, registry: str) -> frozenset[str]:
    """键表键名集：core/paths.toml 里 key／name／id 三种字段的字符串值（递归扫整件）。"""
    if not tree.exists(registry):
        return frozenset()
    try:
        doc = tomllib.loads(tree.read(registry))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return frozenset()
    out: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k in KEY_FIELDS and isinstance(v, str) and v:
                    out.add(v)
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(doc)
    return frozenset(out)


def _keys_for(tree) -> frozenset[str]:
    """按键表现算键名集；键表位置只有在被唤醒时才拿得到（自检用内存树时回空集）。"""
    try:
        registry = registry_rel()
    except Exception:  # 未唤醒：自检树里本来也没有键表，回空集即可（位置串面照算）
        return frozenset()
    return key_names(tree, registry)


def touches(tree, devices_rel: str, dev: str, keys: frozenset[str] | None = None) -> frozenset[str]:
    """一台设备「源码里碰到的仓内位置」集合（只读 src/**/*.py，不读卡、不读散文）。

    两个来源：① AST 字符串常量里形如 <规划根>/… 的位置串；② 等于键表键名的常量（记 key:<键名>，
    键表路径经 registry_rel 取）。AST 解析失败的文件跳过（不猜它的意图）。
    """
    if keys is None:
        keys = key_names(tree, registry_rel())
    got: set[str] = set()
    for path in tree.paths_under(_p(devices_rel, dev, "src")):
        if not path.endswith(".py"):
            continue
        try:
            module = ast.parse(tree.read(path))
        except (SyntaxError, ValueError, UnicodeDecodeError):
            continue
        for node in ast.walk(module):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
                if TOUCH_POS_RE.match(text):
                    got.add(text)
                elif text in keys:
                    got.add("key:" + text)
    return frozenset(got)


# ---------------------------------------------------------------- 身份

def identity_grid(card: dict) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    inn = sorted({str(i.get("contract")) for i in card.get("inputs") or []
                  if isinstance(i, dict) and i.get("required") is True and i.get("contract")})
    out = sorted({(str(o.get("kind")), str(o.get("contract"))) for o in card.get("outputs") or []
                  if isinstance(o, dict) and o.get("kind") != "exit-code" and o.get("contract")})
    return tuple(inn), tuple(out)


def ident_tokens(dev: str, card: dict) -> set[str]:
    raw = {dev, str(card.get("device_id") or "")}
    for ep in card.get("entrypoints") or []:
        raw.add(str((ep or {}).get("name") or ""))
    for src in card.get("sources") or []:
        path = str((src or {}).get("path") or "")
        if path:
            raw.add(Path(path).stem)
    forms: set[str] = set()
    for tok in raw:
        if not tok:
            continue
        forms.add(tok)
        forms.add(tok.replace("-", "_"))
        forms.add(tok.replace("_", "-"))
    return forms


def _usable(tok: str) -> bool:
    return len(tok) >= 4 and tok.lower() not in COMMON_TOKENS


def _normalize(text: str, own: set[str], other: set[str]) -> str:
    basis = set(own) | {t for t in other if _usable(t)}
    for tok in sorted(basis, key=len, reverse=True):
        if not tok:
            continue
        text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(tok) + r"(?![A-Za-z0-9])", PLACEHOLDER, text)
    return text


def acc_multiset(tree, devices_rel: str, dev: str, own_tokens: set[str],
                 other_tokens: set[str]) -> tuple[tuple[str, str], ...]:
    base = tests_rel(devices_rel, dev)
    rows = []
    for path in tree.paths_under(base):
        name = path.rsplit("/", 1)[-1]
        text = tree.read(path)
        rows.append((_normalize(name, own_tokens, other_tokens),
                     sha16(_normalize(text, own_tokens, other_tokens))))
    return tuple(sorted(rows))


# ---------------------------------------------------------------- 基线（棘轮）

def baseline_rel(devices_rel: str) -> str:
    return _p(devices_rel, "plate-map", "data", "card-baseline.toml")


def load_baseline(tree, devices_rel: str, rel: str | None = None) -> tuple[set[str], dict[str, str], list[str]]:
    rel = rel or baseline_rel(devices_rel)
    if not tree.exists(rel):
        return set(), {}, [f"基线件不在树里：{rel}"]
    try:
        doc = tomllib.loads(tree.read(rel))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        return set(), {}, [f"基线件读不懂：{exc}"]
    problems: list[str] = []
    if doc.get("schema") != BASE_SCHEMA:
        problems.append(f"基线件 schema 不是 {BASE_SCHEMA}：{doc.get('schema')!r}")
    if str(doc.get("baseline_ref") or "") != BASELINE_REF:
        problems.append(f"基线件 baseline_ref 不是 {BASELINE_REF}：{doc.get('baseline_ref')!r}")
    cardless = doc.get("cardless")
    if not isinstance(cardless, list):
        problems.append("基线件缺 [cardless] 单")
        cardless = []
    defects = doc.get("defects")
    if not isinstance(defects, dict):
        problems.append("基线件缺 [defects] 单")
        defects = {}
    return {str(x) for x in cardless}, {str(k): str(v) for k, v in defects.items()}, problems


# ---------------------------------------------------------------- 主分析

def analyse(tree, devices_rel: str, types_rel: str, registry_rel: str,
            card_docs: dict[str, dict | None] | None = None,
            head_tree=None, staged: bool = False, baseline_path: str | None = None,
            keys_rel: str | None = None) -> dict:
    problems: list[str] = []
    types, type_problems = load_types(tree, types_rel)
    problems += [f"契约类型表：{p}" for p in type_problems]

    devs = device_dirs(tree, devices_rel)
    cards: dict[str, dict | None] = {}
    for dev in devs:
        if card_docs is not None:
            cards[dev] = card_docs.get(dev)
        else:
            card, err = load_card(tree, devices_rel, dev)
            cards[dev] = card
            if err:
                problems.append(f"{dev}：{err}")

    with_card = [d for d in devs if cards.get(d)]
    admitted: list[str] = []
    rejected: dict[str, list[str]] = {}
    for dev in with_card:
        card = cards[dev] or {}
        why = key_set_problems(card)
        unknown = sorted(n for n in card_contract_names(card) if n not in types)
        if unknown and types:
            why.append(f"契约名在类型表里查不到 {unknown}")
        elif not types:
            why.append("契约类型表未装载（整表拒载）")
        why += code_match_problems(tree, devices_rel, dev, card)
        if why:
            rejected[dev] = why
        else:
            admitted.append(dev)

    duplicates: list[dict] = []
    families: list[dict] = []
    grid = {d: identity_grid(cards[d] or {}) for d in admitted}
    tokens = {d: ident_tokens(d, cards[d] or {}) for d in admitted}
    keys = key_names(tree, keys_rel) if keys_rel is not None else _keys_for(tree)
    touch = {d: touches(tree, devices_rel, d, keys) for d in admitted}
    for i, left in enumerate(admitted):
        for right in admitted[i + 1:]:
            if grid[left][0] != grid[right][0] or grid[left][1] != grid[right][1]:
                continue
            acc_left = acc_multiset(tree, devices_rel, left, tokens[left], tokens[right])
            acc_right = acc_multiset(tree, devices_rel, right, tokens[right], tokens[left])
            if acc_left == acc_right:
                duplicates.append({
                    "a": left, "b": right,
                    "in": list(grid[left][0]), "out": [list(x) for x in grid[left][1]],
                    "acc": len(acc_left),
                })
    by_port: dict[tuple, list[str]] = {}
    for dev in admitted:
        by_port.setdefault((grid[dev], touch[dev]), []).append(dev)
    for _port, members in sorted(by_port.items(), key=lambda kv: kv[1][0]):
        if len(members) > 1:
            common = None
            for dev in members:
                common = touch[dev] if common is None else (common & touch[dev])
            families.append({
                "members": list(members),
                "size": len(members),
                "common_touches": sorted(common or ())[:6],
            })

    cardless_set, defects_map, base_problems = load_baseline(tree, devices_rel, baseline_path)
    problems += base_problems
    for dev in devs:
        if cards.get(dev):
            if dev not in admitted and dev not in defects_map:
                problems.append(
                    f"card_not_admissible: {dev}（有卡却进不了册：{'；'.join(rejected.get(dev, []))}——"
                    f"修卡或修代码；确属暂时修不好的写进基线 [defects] 并写明原因）")
        elif dev not in cardless_set:
            problems.append(
                f"new_device_without_card: {dev}（新开的设备目录没有 card.toml——"
                f"补 card.toml（schema {CARD_SCHEMA}，类型名取自 core/law/contract-types.toml））")
    for dev in sorted(cardless_set):
        if dev not in devs:
            problems.append(f"baseline_stale: cardless 单里的 {dev} 已不在 toolkit/devices 下（同笔划掉）")
        elif cards.get(dev):
            problems.append(f"baseline_stale: cardless 单里的 {dev} 已有卡（同笔从 [cardless] 划掉）")
    for dev in sorted(defects_map):
        if dev not in devs:
            problems.append(f"baseline_stale: defects 单里的 {dev} 已不在 toolkit/devices 下（同笔划掉）")
        elif dev in admitted:
            problems.append(f"baseline_stale: defects 单里的 {dev} 已进册（同笔从 [defects] 划掉）")

    if staged and head_tree is not None:
        head_devs = set(device_dirs(head_tree, devices_rel))
        for dev in devs:
            if dev not in head_devs and dev not in admitted:
                problems.append(
                    f"new_device_without_card: 本笔新增目录 {dev} 没有能进册的卡（"
                    f"{'；'.join(rejected.get(dev, ['没有 card.toml']))}）")
        problems += _new_cli_problems(tree, head_tree, registry_rel, devices_rel, admitted)

    return {
        "devices": len(devs),
        "with_card": len(with_card),
        "admitted": len(admitted),
        "cardless_baseline": len(cardless_set),
        "defects_baseline": len(defects_map),
        "duplicates": duplicates,
        "families": families,
        "problems": problems,
        "rejected": rejected,
        "admitted_names": admitted,
        "grid": {d: grid[d] for d in admitted},
        "touches": {d: sorted(touch[d]) for d in admitted},
    }


def _cli_entries(tree, registry_rel: str) -> list[dict]:
    if not tree.exists(registry_rel):
        return []
    try:
        doc = tomllib.loads(tree.read(registry_rel))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return []
    rows = doc.get("cli") or []
    return [r for r in rows if isinstance(r, dict)]


def _new_cli_problems(tree, head_tree, registry_rel: str, devices_rel: str,
                      admitted: list[str]) -> list[str]:
    """本笔新登记的 CLI 行里，落在设备面下的那些必须有能进册的卡。

    口径（R40-G3b 裁，2026-12-13）：**本门管的是设备面（``toolkit/devices/``）下的设备**
    ——「新设备必须有能进册的卡」。设备面外的登记行不是设备，不归本门要卡：
    它们该不该在盘、带不带 ``__main__``，由自报门 ``guide --check`` 的册盘对表管。
    这不是放行设备，是「不是设备」。理由：已签裁定 ``core/law/rulings/cli-registry.md`` §一
    要求「py/ 下带 ``__main__`` 的新脚本必须上命令行册」（如 py/desk_gateway.py、
    py/ledger_page_root.py），设备面外要求建卡与之直接冲突；命令行册上本就有四行
    path 在设备面（ledger-launch／runtime／bench／bench-report／handbook），
    只因「老行不查」才没红——新行同样不查，口径一致。
    设备面内但该设备进不了册的，照旧判红（新设备必须有能进册的卡）。
    """
    now = _cli_entries(tree, registry_rel)
    before = {(str(r.get("name")), str(r.get("path"))) for r in _cli_entries(head_tree, registry_rel)}
    problems: list[str] = []
    prefix = devices_rel.rstrip("/") + "/"
    for row in now:
        if (str(row.get("name")), str(row.get("path"))) in before:
            continue
        path = str(row.get("path") or "")
        if not path.startswith(prefix):
            # 设备面外的登记行不是设备：不归本门要卡（册盘对表归 guide --check）。
            continue
        dev = path[len(prefix):].split("/", 1)[0]
        if dev not in admitted:
            problems.append(
                f"new_device_without_card: 本笔新登记 CLI「{row.get('name')}」所在设备 {dev} 进不了册"
                f"（新设备必须有能进册的卡）")
    return problems


# ---------------------------------------------------------------- 输出

def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def report(result: dict) -> int:
    ok = not result["problems"] and not result["duplicates"]
    print(f"  设备判重门：{result['devices']} 台｜有卡 {result['with_card']}｜进册 "
          f"{result['admitted']}｜基线：无卡 {result['cardless_baseline']}／缺陷 "
          f"{result['defects_baseline']}｜重复 {len(result['duplicates'])}｜同口族 "
          f"{len(result['families'])}")
    for dev, why in sorted(result["rejected"].items()):
        print(f"  [不进册] {dev}：" + "；".join(why))
    for dup in result["duplicates"]:
        print(f"  [RED] same_identity: {dup['a']} 与 {dup['b']} 三格全同"
              f"（进 {dup['in']}／出 {dup['out']}／验收 {dup['acc']} 件）——"
              f"重复发明：改为复用其一，或先下架旧的")
    for fam in result["families"]:
        common = "、".join(fam["common_touches"]) or "（无共同位置）"
        print(f"  [同口族] {'、'.join(fam['members'])}（{fam['size']} 台；进出口同、验收不同；"
              f"共同碰到：{common}；不红，只报）")
    for problem in result["problems"]:
        print(f"  [RED] {problem}")
    detail = {k: result[k] for k in ("devices", "with_card", "admitted",
                                     "cardless_baseline", "defects_baseline",
                                     "duplicates", "families", "problems")}
    if ok:
        return emit("ok", detail, 0)
    return emit("reject", detail, 1)


# ---------------------------------------------------------------- 入口

def main(argv: list[str]) -> int:
    args = list(argv)
    try:
        devices_rel = _wake.rel("toolkit_devices")
        types_rel = _wake.rel("core_law", "contract-types.toml")
        registry_rel = _wake.rel("core_law", "cli-registry.toml")
        root = _wake.project_dir(Path(__file__))
        if "--family" in args:
            i = args.index("--family")
            name = args[i + 1] if i + 1 < len(args) else ""
            if not name:
                print("用法：--family <设备名>")
                return emit("usage", "缺 --family 的设备名", 2)
            tree = FsTree(root)
            result = analyse(tree, devices_rel, types_rel, registry_rel)
            own = result["grid"].get(name)
            if own is None:
                print(f"  {name} 不在册（没有可算的同口面）")
                return emit("ok", {"family": name, "members": [], "admitted": False}, 0)
            own_key = (own, tuple(result["touches"].get(name) or ()))
            members = [d for d in result["admitted_names"]
                       if (result["grid"][d], tuple(result["touches"].get(d) or ())) == own_key]
            common = None
            for dev in members:
                got = set(result["touches"].get(dev) or ())
                common = got if common is None else (common & got)
            common_list = sorted(common or ())[:6]
            print(f"  {name} 的同口家族：{'、'.join(members)}（{len(members)} 台；"
                  f"共同碰到：{'、'.join(common_list) or '（无共同位置）'}；只列不判）")
            return emit("ok", {"family": name, "members": members, "admitted": True,
                               "size": len(members), "common_touches": common_list}, 0)
        if "--staged" in args:
            head = GitTree(root, "HEAD")
            tree = GitTree(root, None, fallback=head)
            result = analyse(tree, devices_rel, types_rel, registry_rel,
                             head_tree=head, staged=True)
        else:
            tree = FsTree(root)
            result = analyse(tree, devices_rel, types_rel, registry_rel)
        return report(result)
    except SystemExit:
        raise
    except Exception as exc:  # 异常必须红：不吞成绿，也不吞成用法错
        import traceback
        traceback.print_exc()
        print(f"  [RED] 设备判重门异常（按红处置）：{exc.__class__.__name__}: {exc}")
        return emit("reject", {"error": f"{exc.__class__.__name__}: {exc}"}, 2)


# ---------------------------------------------------------------- 自检

OWNER = "alpha"
COPY = "beta"


def _mk_card(dev, flags, *, required=(), outs=None, responsibility="同一职责", tests=None,
             device_id=None, sources=None):
    devices_rel = "devs"
    src = _p(devices_rel, dev, "src", dev + ".py")
    test_dir = tests if tests is not None else tests_rel(devices_rel, dev)
    inputs = [{"name": n, "kind": "cli-flag", "required": n in required, "contract": c}
              for n, c in flags]
    outputs = outs if outs is not None else [
        {"name": "result", "kind": "stdout", "contract": "tool-result-json@1"},
        {"name": "exit-code", "kind": "exit-code"},
    ]
    return {
        "schema": CARD_SCHEMA,
        "draft": "draft@78005f88",
        "baseline": "d5483f0b536c81cec8b2204f1d1898d275b8487c",
        "production_consumer": False,
        "closed_keys": True,
        "device_id": device_id or dev,
        "owner_context": "toolkit",
        "stage": "candidate",
        "responsibility": responsibility,
        "inputs": inputs,
        "outputs": outputs,
        "exit_codes": [{"code": 0, "meaning": "ok"}, {"code": 1, "meaning": "violation"},
                       {"code": 2, "meaning": "usage"}],
        "acceptance_cmd": (f"env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover "
                           f"-s {test_dir} -p test_{dev}.py -v"),
        "sources": sources if sources is not None else [
            {"path": src, "kind": "file", "role": "implementation"}],
        "entrypoints": [{"name": dev, "kind": "cli", "path": src, "invocation": "script"}],
        "card": card_rel(devices_rel, dev),
        "spec": _p(devices_rel, dev, "SPEC.md"),
        "src": _p(devices_rel, dev, "src"),
        "tests": test_dir,
        "depends_on": [],
        "spec_id": f"SIH-SPEC-toolkit-{dev}@draft",
        "lifecycle": "source",
        "compat_until": "P6",
        "notes": [],
    }


def _impl(flags):
    lines = ["#!/usr/bin/env python3", "import sys", "", "def main(argv):", "    for arg in argv:"]
    for flag in flags:
        lines += [f"        if arg == '--{flag}':", "            pass"]
    lines += ["    return 0", ""]
    return "\n".join(lines)


def _dev_files(dev, flags, test_body="import unittest\n\n# 同一套验收\n"):
    rel_src = _p("devs", dev, "src", dev + ".py")
    rel_test = _p("devs", dev, "tests", "test_" + dev + ".py")
    return {rel_src: _impl(flags), rel_test: test_body}


def _types_text():
    return "\n".join([
        'schema = "sih/contract-types@1"',
        "[[type]]", 'id = "cli-text@1"', 'cn = "串"', 'side = "input"',
        'payload = "非空串"', 'check = "str-nonempty"', 'negative = ""',
        "[[type]]", 'id = "cli-switch@1"', 'cn = "开关"', 'side = "input"',
        'payload = "无值开关"', 'check = "flag"', 'negative = "--x=1"',
        "[[type]]", 'id = "cli-int@1"', 'cn = "整数"', 'side = "input"',
        'payload = "整数"', 'check = "int"', 'negative = "abc"',
        "[[type]]", 'id = "tool-result-json@1"', 'cn = "信封"', 'side = "output"',
        'payload = "末行 JSON"', 'check = "json-envelope"', 'negative = "not json"',
        "",
    ])


def _baseline_text(cardless=(), defects=None):
    lines = [f'schema = "{BASE_SCHEMA}"', f'baseline_ref = "{BASELINE_REF}"']
    lines.append("cardless = [" + ", ".join(json.dumps(x) for x in cardless) + "]")
    lines.append("[defects]")
    for name, why in (defects or {}).items():
        lines.append(f"{json.dumps(name)} = {json.dumps(why)}")
    return "\n".join(lines) + "\n"


def _registry_text(entries):
    out = []
    for name, path in entries:
        out += ["[[cli]]", f'name = {json.dumps(name)}', f'path = {json.dumps(path)}',
                'usage = "x"', "in_gates = false"]
    return "\n".join(out) + "\n"


def _toml_val(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_val(x) for x in value) + "]"
    return json.dumps(str(value), ensure_ascii=False)


def _dump_card(card: dict) -> str:
    lines: list[str] = []
    scalars = ("schema", "draft", "baseline", "production_consumer", "closed_keys",
               "device_id", "owner_context", "stage", "responsibility")
    for key in scalars:
        lines.append(f"{key} = {_toml_val(card[key])}")
    lines.append("")
    for key in ("inputs", "outputs", "exit_codes", "sources", "entrypoints", "depends_on"):
        lines.append(f"{key} = [")
        for row in card.get(key) or []:
            body = ", ".join(f"{k} = {_toml_val(v)}" for k, v in row.items())
            lines.append("  { " + body + " },")
        lines.append("]")
        lines.append("")
    for key in ("acceptance_cmd", "card", "spec", "src", "tests", "spec_id",
                "lifecycle", "compat_until"):
        lines.append(f"{key} = {_toml_val(card[key])}")
    lines.append("notes = [" + ", ".join(_toml_val(x) for x in card.get("notes") or []) + "]")
    return "\n".join(lines) + "\n"


FIX_DEVICES = _j("devs")
FIX_TYPES = _j("core", "law", "contract-types.toml")
FIX_REGISTRY = _j("core", "law", "cli-registry.toml")
BASELINE_FIXTURE = _j("baseline", "card-baseline.toml")
FIX_KEYS = _j("core", "paths.toml")


def _keys_text():
    """自检用的键表：三行（id／key／name 三种字段各一），供 touches 的 key:<键名> 面。

    这里不写位置串（键表夹具只用到键名面），免得把仓内位置字面搬进本件。
    """
    return "\n".join([
        'schema = "architecture-prep/paths@2"',
        "[[paths]]", 'id = "core_law"', 'current = "law"',
        "[[legacy_name]]", 'old = "legacy"', 'key = "legacy_law"',
        "[[paths]]", 'id = "fixture_src"', 'name = "fixture"', 'current = "alpha"',
        "",
    ])


def _scenario(cards, extra_files=None, cardless=(), defects=None, entries=(),
              without_tests=()):
    files = {BASELINE_FIXTURE: _baseline_text(cardless, defects),
             FIX_TYPES: _types_text(),
             FIX_KEYS: _keys_text(),
             FIX_REGISTRY: _registry_text(entries)}
    for dev, card in cards.items():
        flags = [str(i["name"]) for i in card["inputs"] if i.get("kind") == "cli-flag"]
        files.update(_dev_files(dev, flags))
        files[card_rel("devs", dev)] = _dump_card(card)
        if dev in without_tests:
            for key in [k for k in files if k.startswith(_j("devs", dev, "tests", ""))]:
                files.pop(key)
    files.update(extra_files or {})
    return files


def selftest(verbose: bool = True) -> bool:
    devices_rel = "devs"
    types_rel = FIX_TYPES
    registry_rel = FIX_REGISTRY
    ok = True

    def rec(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        if verbose:
            print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f"   ← {detail}" if not cond else ""))

    def run(files, staged=False, head_files=None):
        tree = DictTree(files)
        head = DictTree(head_files) if head_files is not None else None
        return analyse(tree, devices_rel, types_rel, registry_rel, head_tree=head,
                       staged=staged, baseline_path=BASELINE_FIXTURE, keys_rel=FIX_KEYS)

    def codes(res):
        return [p.split(":", 1)[0] for p in res["problems"]]

    base_flags = [("x", "cli-text@1")]
    owner = _mk_card(OWNER, base_flags)

    res = run(_scenario({OWNER: owner}))
    rec("正例·单台有卡进册、无红", res["admitted"] == 1 and not res["problems"], res["problems"])

    # ① 换名重造：整件复制、只改 device_id
    res = run(_scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)}))
    rec("负例①·换名重造 → same_identity", bool(res["duplicates"]), res["duplicates"])

    # ② 换出处：sources 的说明与 spec 变
    copy2 = _mk_card(COPY, base_flags, device_id=COPY,
                     sources=[{"path": _j("devs", "beta", "src", "beta.py"), "kind": "file",
                               "role": "implementation（换了出处说明）"}])
    copy2["spec"] = _j("devs", "beta", "ELSEWHERE.md")
    res = run(_scenario({OWNER: owner, COPY: copy2}))
    rec("负例②·换出处 → same_identity", bool(res["duplicates"]), res["duplicates"])

    # ③ 换说明文字
    res = run(_scenario({OWNER: owner,
                         COPY: _mk_card(COPY, base_flags, device_id=COPY,
                                        responsibility="换一段说明文字")}))
    rec("负例③·换说明文字 → same_identity", bool(res["duplicates"]), res["duplicates"])

    # ④ 进出改标签不改形：旗标名在卡与代码上一起改
    res = run(_scenario({OWNER: owner,
                         COPY: _mk_card(COPY, [("yy", "cli-text@1")], device_id=COPY)}))
    rec("负例④·旗标改名（卡与码同改）→ same_identity", bool(res["duplicates"]), res["duplicates"])

    # ⑤ 进侧加一个可选旗标
    res = run(_scenario({OWNER: owner,
                         COPY: _mk_card(COPY, base_flags + [("y", "cli-switch@1")],
                                        device_id=COPY)}))
    rec("负例⑤·加一个可选旗标 → same_identity", bool(res["duplicates"]), res["duplicates"])

    # ⑥ 进侧去掉一个可选旗标
    res = run(_scenario({OWNER: _mk_card(OWNER, base_flags + [("z", "cli-switch@1")]),
                         COPY: _mk_card(COPY, base_flags, device_id=COPY)}))
    rec("负例⑥·去掉一个可选旗标 → same_identity", bool(res["duplicates"]), res["duplicates"])

    # ⑦ 验收命令换个写法（同一条测试的另一种调用形）
    variant = _mk_card(COPY, base_flags, device_id=COPY)
    variant["acceptance_cmd"] = variant["acceptance_cmd"].replace("env PYTHONDONTWRITEBYTECODE=1 ", "")
    res = run(_scenario({OWNER: owner, COPY: variant}))
    rec("负例⑦·验收命令换写法 → same_identity", bool(res["duplicates"]), res["duplicates"])

    # ⑧ 验收命令指向同一 tests 目录的另一入口（-p 换写法）
    variant = _mk_card(COPY, base_flags, device_id=COPY)
    variant["acceptance_cmd"] = variant["acceptance_cmd"].replace("-p test_beta.py", "-p test_*.py")
    res = run(_scenario({OWNER: owner, COPY: variant}))
    rec("负例⑧·-p 换写法 → same_identity", bool(res["duplicates"]), res["duplicates"])

    # ⑨ 删验收：卡在、tests 目录没了
    res = run(_scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)},
                        without_tests=(COPY,)))
    rec("负例⑨·删验收 → card_not_admissible", "card_not_admissible" in codes(res), res["problems"])

    # ⑩ 换实现路径
    moved = _mk_card(COPY, base_flags, device_id=COPY,
                     sources=[{"path": _j("devs", "beta", "src", "other_name.py"), "kind": "file",
                               "role": "implementation"}])
    moved["entrypoints"][0]["path"] = _j("devs", "beta", "src", "other_name.py")
    files10 = _scenario({OWNER: owner, COPY: moved})
    files10.pop(_j("devs", "beta", "src", "beta.py"), None)
    files10[_j("devs", "beta", "src", "other_name.py")] = _impl(["x"])
    res = run(files10)
    rec("负例⑩·换实现路径 → same_identity", bool(res["duplicates"]), res["duplicates"])

    # ⑪ 新开一个目录没有卡
    files11 = _scenario({OWNER: owner})
    files11[_j("devs", "zz-nocard", "src", "zz.py")] = "import sys\n"
    res = run(files11)
    rec("负例⑪·新目录无卡 → new_device_without_card",
        "new_device_without_card" in codes(res), res["problems"])

    # ⑫ 卡上登记了代码里没有的旗标（代码侧只认 --x）
    files12 = _scenario({OWNER: _mk_card(OWNER, base_flags + [("ghost", "cli-switch@1")])})
    files12[_j("devs", "alpha", "src", "alpha.py")] = _impl(["x"])
    res = run(files12)
    rec("负例⑫·卡上多登旗标 → card_not_admissible",
        "card_not_admissible" in codes(res), res["problems"])

    # 正例 A：同口不同验收（tests 内容确实不同）→ 不红、进 families
    filesA = _scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)})
    filesA[_j("devs", "beta", "tests", "test_beta.py")] = "import unittest\n\n# 另写一套完全不同的验收面\n"
    res = run(filesA)
    rec("正例 A·同口不同验收 → 不红、进 families",
        not res["duplicates"] and not res["problems"] and bool(res["families"]), res["families"])

    # 正例 B：两张无关设备
    other = _mk_card("gamma", [("m", "cli-int@1")], required=("m",))
    res = run(_scenario({OWNER: owner, "gamma": other}))
    rec("正例 B·两张无关设备 → 不红", not res["duplicates"] and not res["problems"], res["problems"])

    # 甲·同口家族第三格（touches）
    # 甲-a：In／Out 相同、验收不同，但源码碰的位置不同 → 不同族（位置串用 _p 现拼，不搬位置字面进本件）
    pos_a = _p("core", "law", "plans.toml")
    pos_b = _p("toolkit", "devices", "root", "src", "x.py")
    files_a = _scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)})
    files_a[_j("devs", "alpha", "src", "alpha.py")] = _impl(["x"]) + "\nA = " + repr(pos_a) + "\n"
    files_a[_j("devs", "beta", "src", "beta.py")] = _impl(["x"]) + "\nB = " + repr(pos_b) + "\n"
    files_a[_j("devs", "beta", "tests", "test_beta.py")] = "import unittest\n\n# 另写一套\n"
    res = run(files_a)
    rec("甲-a·同口但 touches 不同 → 不同族（各成单家，无同口族）",
        not res["duplicates"] and not res["problems"] and res["families"] == [], res["families"])

    # 甲-b：In／Out 相同、验收不同、touches 也相同 → 同族且不红
    files_b = _scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)})
    files_b[_j("devs", "alpha", "src", "alpha.py")] = _impl(["x"]) + "\nA = " + repr(pos_a) + "\n"
    files_b[_j("devs", "beta", "src", "beta.py")] = _impl(["x"]) + "\nB = " + repr(pos_a) + "\n"
    files_b[_j("devs", "beta", "tests", "test_beta.py")] = "import unittest\n\n# 另写一套\n"
    res = run(files_b)
    rec("甲-b·touches 也相同 → 同族（2 台）且不红",
        not res["duplicates"] and not res["problems"]
        and len(res["families"]) == 1 and res["families"][0]["size"] == 2
        and res["families"][0]["common_touches"] == [pos_a], res["families"])

    # 甲-c：键表键名常量算作 key:<键名>（不是位置字面也认得出）
    files_c = _scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)})
    files_c[_j("devs", "alpha", "src", "alpha.py")] = _impl(["x"]) + "\nA = 'core_law'\n"
    files_c[_j("devs", "beta", "src", "beta.py")] = _impl(["x"]) + "\nB = 'core_law'\n"
    files_c[_j("devs", "beta", "tests", "test_beta.py")] = "import unittest\n\n# 另写一套\n"
    res = run(files_c)
    rec("甲-c·键表键名常量 → key:<键名>（同族）",
        len(res["families"]) == 1
        and res["families"][0]["common_touches"] == ["key:core_law"], res["families"])

    # 正例 C：修好一张基线缺陷卡并同笔划掉条目
    res = run(_scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)},
                        defects={COPY: "无验收面"}, without_tests=(COPY,)))
    rec("正例 C·基线缺陷（无验收）在位 → 绿", not res["problems"], res["problems"])
    res = run(_scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)}))
    rec("正例 C·修好并划掉基线条目 → 绿", not res["problems"], res["problems"])
    res = run(_scenario({OWNER: owner, COPY: _mk_card(COPY, base_flags, device_id=COPY)},
                        defects={COPY: "无验收面"}))
    rec("负例·修好了却没划掉基线条目 → baseline_stale",
        "baseline_stale" in codes(res), res["problems"])

    # 正例 D：契约类型表里查不到的名字
    res = run(_scenario({OWNER: _mk_card(OWNER, [("x", "no-such-type@9")])}))
    rec("正例 D·类型表查不到的名字 → 卡进不了册",
        "card_not_admissible" in codes(res) and "no-such-type@9" in " ".join(res["problems"]),
        res["problems"])

    # 棘轮：cardless 单里多一个不存在的目录
    res = run(_scenario({OWNER: owner}, cardless=["gone-device"]))
    rec("负例·基线 cardless 里多写不存在的目录 → baseline_stale",
        "baseline_stale" in codes(res), res["problems"])

    # staged：本笔新增目录无卡
    head_files = _scenario({OWNER: owner})
    index_files = dict(head_files)
    index_files[_j("devs", "zz-late", "src", "zz.py")] = "import sys\n"
    res = run(index_files, staged=True, head_files=head_files)
    rec("负例·staged 新增目录无卡 → new_device_without_card",
        "new_device_without_card" in codes(res), res["problems"])

    # staged：本笔新登记 CLI 指向进不了册的设备
    index_files = _scenario({OWNER: owner},
                            entries=[("alpha", _j("devs", "alpha", "src", "alpha.py")),
                                     ("ghost", _j("devs", "zz-ghost", "src", "zz.py"))])
    index_files[_j("devs", "zz-ghost", "src", "zz.py")] = "import sys\n"
    head_files = _scenario({OWNER: owner}, entries=[("alpha", _j("devs", "alpha", "src", "alpha.py"))])
    res = run(index_files, staged=True, head_files=head_files)
    rec("负例·staged 新登记 CLI 指向无卡设备 → 拦",
        "new_device_without_card" in codes(res), res["problems"])

    if verbose:
        print(f"  {'全绿' if ok else '有红'}｜device_cards 自检")
    return ok
