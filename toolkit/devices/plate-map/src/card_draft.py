"""设备卡起草器（card_draft）——只读代码与登记册，机械起草设备卡；不判、不落册。

用法（经总台）：
    python3 sih plate-map --cards --draft <设备名>        # 草稿打到 stdout，不落盘
    python3 sih plate-map --cards --draft-all <输出目录>  # 给 [cardless] 单里每台各出一份
                                                          # <设备名>.card.toml（输出目录必须在仓外）
退出码：0＝ok；2＝用法错／设备名不在盘／输出目录在仓内。

来源（只从代码与登记册取，不从说明文字猜）：
  · 入口文件＝core/law/cli-registry.toml 里 path 落在该设备目录下的条目的 path；
    没有命令行册条目的，取该设备 src/ 下顶层 .py 里含 `if __name__ == '__main__'` 的件；
    都没有＝库件（entrypoints 为空数组，照实）。
  · inputs＝对每个入口文件跑 device_cards.code_flags（与门的必读检查同一把尺），
    每个旗标 required = false；契约按下面三条机械规则定，规则改则全体重生成，不逐台手改。
  · outputs＝入口文件里出现 forms_pending 字样（走统一信封）才带
    { name = "result", kind = "stdout", contract = "tool-result-json@1" }，否则只留
    { name = "exit-code", kind = "exit-code" }。
  · acceptance_cmd＝固定一句（-s 指向本设备 tests）；tests 目录缺／空时照样写这一句
    （门判它进不了册），并在头部注释写明「无验收面：tests 目录缺／空」。
  · 其余必填键照既有 12 张卡的写法取（draft／baseline／exit_codes／lifecycle／
    compat_until／spec_id 等），头部注释逐项写明哪些是照抄的；键集直接引用
    device_cards.KEYS（＝architecture-prep/device-card@2 闭集），不另立私名。

契约三规则（表在下面两个集合，改就改这里，全体重生成）：
  规则一（输出位）旗标名去前导 -- 后按 - 切开取首词，落在 OUT_FIRST → cli-path-out@1；
  规则二（输入位）同上首词落在 IN_FIRST → cli-path-in@1；
  规则三（其余）→ cli-switch@1。
"""
from __future__ import annotations

import json
import sys

import device_cards as dc

#: 规则一：输出位首词（--out／--out-dir／--report／--dump 一类）。
OUT_FIRST = frozenset({
    "out", "outs", "output", "outputs", "report", "dump", "dest", "destination",
    "save", "export", "write-to", "emit",
})

#: 规则二：输入位首词（--root／--repo-root／--path／--model／--input／--in 一类）。
IN_FIRST = frozenset({
    "root", "repo", "path", "paths", "model", "models", "input", "inputs", "in",
    "src", "source", "file", "files", "dir", "config", "ledger", "page", "tree",
    "card", "spec", "policy", "home", "data", "dataset", "manifest", "baseline",
})

SEP = "/"


def devices_rel() -> str:
    """设备面位置——经引导件键表取，不写字面。"""
    return dc._wake.rel("toolkit_devices")


def registry_rel() -> str:
    """命令行册位置——经引导件键表取，不写字面。"""
    return dc._wake.rel("core_law", "cli-registry.toml")

DRAFT_ID = "draft@78005f88"
BASELINE_ID = "d5483f0b536c81cec8b2204f1d1898d275b8487c"


def _j(*parts: str) -> str:
    return SEP.join(p.strip(SEP) for p in parts if p and p.strip(SEP))


def contract_for(flag: str) -> str:
    """旗标名（带 --）→ 契约名，三条机械规则。"""
    bare = flag[2:] if flag.startswith("--") else flag
    first = bare.split("-", 1)[0]
    if first in OUT_FIRST:
        return "cli-path-out@1"
    if first in IN_FIRST:
        return "cli-path-in@1"
    return "cli-switch@1"


def entry_files(tree, dev: str, registry_rel: str | None = None,
                devices: str | None = None) -> tuple[list[dict], str]:
    """该设备的入口文件：命令行册条目优先，否则 src/ 顶层带 __main__ 的件。

    回（[{"path", "name", "module"}]，来源说明）。
    """
    base = _j(devices or devices_rel(), dev)
    rows = []
    for row in dc._cli_entries(tree, registry_rel or globals()["registry_rel"]()):
        path = str(row.get("path") or "")
        if not path.startswith(base + SEP):
            continue
        if not path.endswith(".py"):
            continue
        stem = path.rsplit(SEP, 1)[-1][:-3]
        rows.append({"path": path, "name": str(row.get("name") or stem), "module": stem})
    if rows:
        return rows, "cli-registry"
    srcdir = _j(base, "src")
    found = []
    for path in tree.paths_under(srcdir):
        rest = path[len(srcdir) + 1:]
        if "/" in rest or not rest.endswith(".py"):
            continue
        try:
            text = tree.read(path)
        except Exception:
            continue
        if "if __name__ == '__main__'" in text or 'if __name__ == "__main__"' in text:
            stem = rest[:-3]
            found.append({"path": path, "name": stem, "module": stem})
    return found, ("src-main" if found else "library")


def _tests_files(tree, dev: str, devices: str | None = None) -> list[str]:
    return tree.paths_under(_j(devices or devices_rel(), dev, "tests"))


def draft_card(tree, dev: str, registry_rel: str | None = None,
               devices: str | None = None) -> tuple[dict, list[str]]:
    """起草一张卡（dict）＋头部注释放行。"""
    devices = devices or devices_rel()
    registry_rel = registry_rel or globals()["registry_rel"]()
    base = _j(devices, dev)
    heads: list[str] = [
        f"设备卡草稿：{dev}（card_draft 机械起草，R39-DUP3b；只读代码＋登记册，不手改）",
        "键集＝architecture-prep/device-card@2 闭集（直接引用 device_cards.KEYS）；"
        "draft／baseline／exit_codes／lifecycle／compat_until／spec_id 照抄既有 12 张卡。",
        "契约按三条机械规则定（card_draft 头注）：输出位→cli-path-out@1；"
        "输入位→cli-path-in@1；其余→cli-switch@1。旗标一律 required=false。",
        "sources 只收入口文件（role=implementation）；tests 目录记在卡的 tests 键，"
        "不进 sources（门的必读检查逐件核文件在树，照既有 11 张卡的写法）。",
    ]
    entries, origin = entry_files(tree, dev, registry_rel, devices)
    flags: set[str] = set()
    envelope = False
    for ep in entries:
        text = tree.read(ep["path"])
        flags |= dc.code_flags(text)
        if "forms_pending" in text:
            envelope = True
    if origin == "library":
        heads.append("库件：无命令行入口（entrypoints 为空，照实）")

    inputs = [{"name": f[2:], "kind": "cli-flag", "required": False, "contract": contract_for(f)}
              for f in sorted(flags)]
    outputs = []
    if envelope:
        outputs.append({"name": "result", "kind": "stdout", "contract": "tool-result-json@1"})
    outputs.append({"name": "exit-code", "kind": "exit-code"})

    usage = ""
    for row in dc._cli_entries(tree, registry_rel):
        if str(row.get("path") or "").startswith(base + SEP):
            usage = str(row.get("usage") or "")
            break
    responsibility = usage.strip() or "库件：无命令行入口"

    tests_dir = _j(base, "tests")
    tests_files = _tests_files(tree, dev, devices)
    if not tests_files:
        heads.append("无验收面：tests 目录缺／空")
    acceptance = ("env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=" + _j(base, "src")
                  + " python3 -m unittest discover -s " + tests_dir)

    # sources 只收文件：门的必读检查按「件在树里」逐条核（目录不在其判据），tests 目录记在卡的 tests 键。
    sources = [{"path": ep["path"], "kind": "file", "role": "implementation"} for ep in entries]
    entrypoints = [{"name": ep["name"], "kind": "cli", "path": ep["path"], "invocation": "script",
                    "module": ep["module"], "pythonpath_root": _j(base, "src")} for ep in entries]

    card = {
        "schema": dc.CARD_SCHEMA,
        "draft": DRAFT_ID,
        "baseline": BASELINE_ID,
        "production_consumer": False,
        "closed_keys": True,
        "device_id": dev,
        "owner_context": "toolkit",
        "stage": "legacy",
        "responsibility": responsibility,
        "inputs": inputs,
        "outputs": outputs,
        "exit_codes": [
            {"code": 0, "meaning": "ok/skip"},
            {"code": 1, "meaning": "violation（判据有红）"},
            {"code": 2, "meaning": "usage/tool error（含异常——异常一律红）"},
        ],
        "acceptance_cmd": acceptance,
        "sources": sources,
        "entrypoints": entrypoints,
        "card": _j(base, "card.toml"),
        "spec": _j(base, "SPEC.md"),
        "src": _j(base, "src"),
        "tests": tests_dir,
        "depends_on": [],
        "spec_id": f"SIH-SPEC-toolkit-{dev}@draft",
        "lifecycle": "source",
        "compat_until": "P6",
        "notes": [f"起草来源：{origin}；责任句取自 core/law/cli-registry.toml 的 usage 全句。"
                  if usage.strip() else f"起草来源：{origin}；库件无命令行入口，责任句照实写。"],
    }
    return card, heads


def render_card(card: dict, heads: list[str]) -> str:
    """头注＋正文（正文用 device_cards._dump_card，键序与既有卡一致）。"""
    out = "".join(f"# {line}\n" for line in heads)
    return out + dc._dump_card(card)


def main(argv: list[str]) -> int:
    if "--draft-all" in argv:
        i = argv.index("--draft-all")
        target = argv[i + 1] if i + 1 < len(argv) else ""
        if not target:
            print("用法：--cards --draft-all <输出目录>")
            return dc.emit("usage", "缺 --draft-all 的输出目录", 2)
        from pathlib import Path
        out = Path(target).resolve()
        root = dc._wake.project_dir(Path(dc.__file__)).resolve()
        if out == root or root in out.parents:
            print(f"  [RED] 输出目录在仓内（{out}）——草稿一律落仓外")
            return dc.emit("reject", {"out_dir": str(out), "why": "inside repo"}, 2)
        dev_rel = devices_rel()
        tree = dc.FsTree(root)
        cardless, _defects, _problems = dc.load_baseline(tree, dev_rel)
        if not cardless:
            print("  [RED] 基线 [cardless] 单是空的或读不到")
            return dc.emit("reject", {"cardless": 0}, 2)
        out.mkdir(parents=True, exist_ok=True)
        written = []
        for dev in sorted(cardless):
            card, heads = draft_card(tree, dev)
            path = out / f"{dev}.card.toml"
            path.write_text(render_card(card, heads), encoding="utf-8")
            written.append(dev)
        print(f"  已起草 {len(written)} 份到 {out}")
        return dc.emit("ok", {"drafted": len(written), "out_dir": str(out)}, 0)

    if "--draft" in argv:
        i = argv.index("--draft")
        dev = argv[i + 1] if i + 1 < len(argv) else ""
        if not dev:
            print("用法：--cards --draft <设备名>")
            return dc.emit("usage", "缺 --draft 的设备名", 2)
        from pathlib import Path
        root = dc._wake.project_dir(Path(dc.__file__))
        tree = dc.FsTree(root)
        if dev not in dc.device_dirs(tree, dc._wake.rel("toolkit_devices")):
            print(f"  [RED] 设备不在盘：{dev}")
            return dc.emit("reject", {"device": dev, "why": "not a device dir"}, 2)
        card, heads = draft_card(tree, dev)
        print(render_card(card, heads), end="")
        return dc.emit("ok", {"device": dev, "inputs": len(card["inputs"]),
                              "entrypoints": len(card["entrypoints"])}, 0)

    print("用法：--cards --draft <设备名> | --cards --draft-all <输出目录>")
    return dc.emit("usage", "card_draft 用法", 2)


# ---------------------------------------------------------------- 自检

def selftest(verbose: bool = True) -> bool:
    ok = True

    def rec(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        if verbose:
            print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f"   ← {detail}" if not cond else ""))

    devices = _j("fx", "devices")
    alpha_src = _j(devices, "alpha", "src", "alpha.py")
    lib_src = _j(devices, "libdev", "src", "util.py")
    alpha_body = "\n".join([
        "import sys",
        "",
        "def main(argv):",
        "    out = None",
        "    for arg in argv:",
        "        if arg == '--x':",
        "            pass",
        "        if arg.startswith('--root'):",
        "            pass",
        "    out = _arg_value(argv, '--report')",
        "    print({\"forms_pending\": []})",
        "    return 0",
        "",
        "if __name__ == '__main__':",
        "    sys.exit(main(sys.argv[1:]))",
        "",
    ])
    lib_body = "def helper(x):\n    return x\n"
    registry = "\n".join([
        "[[cli]]", 'name = "alpha"', f'path = "{alpha_src}"',
        'usage = "甲设备：一句话职责。"', "in_gates = false", "",
    ])
    files = {
        alpha_src: alpha_body,
        lib_src: lib_body,
        _j(devices, "alpha", "tests", "test_alpha.py"): "import unittest\n",
        _j(devices, "libdev", "tests", "test_lib.py"): "import unittest\n",
    }
    reg_rel = _j("fx", "cli-registry.toml")
    files[reg_rel] = registry
    tree = dc.DictTree(files)
    card, heads = draft_card(tree, "alpha", reg_rel, devices)
    flags = {f[2:] for f in dc.code_flags(alpha_body)}
    rec("型一·有命令行册条目：草稿旗标面＝code_flags",
        {i["name"] for i in card["inputs"]} == flags, card["inputs"])
    rec("型一·入口点名与信封：stdout result＋exit-code",
        [e["path"] for e in card["entrypoints"]] == [alpha_src]
        and [o["name"] for o in card["outputs"]] == ["result", "exit-code"], card["outputs"])
    rec("型一·契约三规则：--report→cli-path-out／--root→cli-path-in／--x→cli-switch",
        card["inputs"] == [
            {"name": "report", "kind": "cli-flag", "required": False,
             "contract": "cli-path-out@1"},
            {"name": "root", "kind": "cli-flag", "required": False,
             "contract": "cli-path-in@1"},
            {"name": "x", "kind": "cli-flag", "required": False,
             "contract": "cli-switch@1"},
        ], card["inputs"])
    rec("型一·责任句取 usage 全句", card["responsibility"] == "甲设备：一句话职责。",
        card["responsibility"])

    lib, lib_heads = draft_card(tree, "libdev", reg_rel, devices)
    rec("型二·库件草稿 entrypoints 为空", lib["entrypoints"] == [], lib["entrypoints"])
    rec("型二·库件责任句照实", lib["responsibility"] == "库件：无命令行入口",
        lib["responsibility"])
    rec("型二·库件 entrypoints 空数组可打到卡面", "entrypoints = [" in render_card(lib, lib_heads))

    bare_src = _j(devices, "testsless", "src", "testsless.py")
    naked = dict(files)
    naked[bare_src] = "import sys\n\nif __name__ == '__main__':\n    sys.exit(0)\n"
    naked_registry = registry + "\n".join([
        "[[cli]]", 'name = "testsless"', f'path = "{bare_src}"',
        'usage = "乙设备：无验收面。"', "in_gates = false", "",
    ])
    naked[reg_rel] = naked_registry
    _card4, heads4 = draft_card(dc.DictTree(naked), "testsless", reg_rel, devices)
    rec("型三·无验收面（tests 目录缺）带注",
        "无验收面：tests 目录缺／空" in "\n".join(heads4), heads4)
    naked.pop(_j(devices, "alpha", "tests", "test_alpha.py"))
    card3, heads3 = draft_card(dc.DictTree(naked), "alpha", reg_rel, devices)
    rec("型三·tests 目录空也带注", "无验收面：tests 目录缺／空" in "\n".join(heads3), heads3)

    for dev, cardx in (("alpha", card), ("libdev", lib), ("alpha", card3)):
        rec(f"型四·{dev} 草稿键集合规（＝KEYS、key_set_problems 空）",
            set(cardx) == dc.KEYS and dc.key_set_problems(cardx) == [],
            sorted(set(cardx) ^ dc.KEYS))

    if verbose:
        print(f"  {'全绿' if ok else '有红'}｜card_draft 自检")
    return ok
