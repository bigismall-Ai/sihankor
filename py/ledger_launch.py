#!/usr/bin/env python3
"""账本模式正门（ledger-launch）——起子程序前算模式、查继承环境、留痕。

用法：
    python3 sih ledger-launch [--ledger-mode 键=值]… [--ledger-page-root <路径>]
                                [--ledger-db <路径>] --ticket <授权单号>
                                -- <命令名> [参数…]

它做四件（R97.3）：
  1. **查继承环境**：带旧**四枚**模式旗、或带位置旗（SIH_LEDGER_DB／SIH_LEDGER_HOME）而没走
     正门 → 退 2，报出旗名与改法，**不起子程序**（是「拒」不是「悄悄洗掉后按缺省跑」——
     洗掉再按缺省跑等于把副本/沙箱的账悄悄换成本机缺省账）。
  2. **算模式**：从政策件算；正门给了覆盖就用覆盖。每个正门选项都要求 `--ticket` 非空
     （给了选项没给票＝用法错退 2）。值越闭集＝退 2。
  3. **传给子程序并留痕**：把覆盖写进**一个**登记过的变量 `SIH_LEDGER_MODE_SESSION`
     （内容带 read_mode／write_mode／ticket／by／at）；子进程 stderr 首行印一行
     `[账本模式·会话级覆盖] ticket=… 键=值 by=… at=…`，子进程回执 JSON 带
     `ledger_mode_override` 字段。**子程序不用改回执。**
  4. **起子程序交给薄壳**（R102.3）：正门只做「算模式、查旗、留痕」，按命令名起
     `py/sih.py <命令名> [参数…]` 子进程——注册表怎么读、作用域怎么判、路径怎么取
     只剩薄壳一处；退出码透传、stdout 不包（末行 JSON 归子程序）、stderr 留痕。

位置旗口径：直接起程序（测试、工具）照既有登记读，语义不变；经本正门一律走正门选项
（`--ledger-page-root`／`--ledger-db`），继承来的拒（R97.4：位置类旗不改语义）。

边界：本件只算模式、查旗、传参、留痕；**不判账**、不落行、不改生产开关、不读注册表。
模式值域闭集与「未接线即红」口径住 `py/page_ledger/policy.py` 的唯一求值点。
"""
from __future__ import annotations
import desk_gateway as _desk
import desk_wake as _wake

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "py"))

import ledger_page_root
from page_ledger import policy as page_policy  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402

TOOL = "ledger-launch"
# 旧**四枚**模式旗：已作废（模式不再由环境变量决定）——继承环境里有任一枚 ⇒ 退 2。
# 位置旗（SIH_LEDGER_DB／SIH_LEDGER_HOME）：位置类旗照既有登记读（R97.4），不决定模式；
#   经正门时由正门选项给（--ledger-page-root／--ledger-db），继承来的由正门拒。
OLD_MODE_FLAGS = page_policy.OLD_MODE_ENV_FLAGS
# 位置旗：直接起程序照既有登记读；经正门必须走正门选项，继承来的拒。
POSITION_FLAGS = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME")
# 薄壳（R102.3）：起子程序只经它——注册表读法、作用域判定、目标路径全在薄壳一处；
# 本件对薄壳的全部认知就是这一条：按键取（`sih_src` 登记键）——不在模块级求值
# （不经总台直接起本件时不该炸；经总台起时已唤醒）。


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def _parse_args(argv: list[str]) -> tuple[dict, str, list[str]]:
    """拆正门选项与子命令：--ledger-mode 键=值（可多次）／--ledger-page-root／--ledger-db／
    --ticket 必填；`--` 之后是「命令名＋参数」。"""
    overrides: dict[str, str] = {}
    page_root = ""
    db_path = ""
    ticket = ""
    by = ""
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--":
            break
        if arg == "--ledger-mode":
            if not rest:
                raise ValueError("--ledger-mode 缺值")
            item = rest.pop(0)
            if "=" not in item:
                raise ValueError(f"--ledger-mode 要 键=值 形：{item!r}")
            key, value = item.split("=", 1)
            overrides[key.strip()] = value.strip()
            continue
        if arg.startswith("--ledger-mode="):
            item = arg.split("=", 1)[1]
            if "=" not in item:
                raise ValueError(f"--ledger-mode 要 键=值 形：{item!r}")
            key, value = item.split("=", 1)
            overrides[key.strip()] = value.strip()
            continue
        if arg == "--ledger-page-root":
            if not rest:
                raise ValueError("--ledger-page-root 缺值")
            page_root = rest.pop(0)
            continue
        if arg == "--ledger-db":
            if not rest:
                raise ValueError("--ledger-db 缺值")
            db_path = rest.pop(0)
            continue
        if arg == "--ticket":
            if not rest:
                raise ValueError("--ticket 缺值")
            ticket = rest.pop(0)
            continue
        if arg == "--by":
            if not rest:
                raise ValueError("--by 缺值")
            by = rest.pop(0)
            continue
        raise ValueError(f"不认得正门选项：{arg!r}")
    return ({"mode": overrides, "page_root": page_root, "db_path": db_path,
             "by": by.strip() or "未署actor"},
            ticket, rest)




def _plan_page_root(effective: dict, options: dict) -> tuple[str | None, dict | None]:
    """有效形态下的页根计划（R126.4）：返回 (页根, 拒单)。

    - 有效形态碰页（read=page_ledger 或 write=page_ledger_only）⇒ 取**法源**页根
      （注入件同一读法），并做一致性检查：环境里另有一个不一致的 `SIH_LEDGER_HOME` ⇒ 拒；
      `--ledger-page-root` 与法源不一致 ⇒ 拒；一致 ⇒ 无差别。
    - 有效形态是旧路 ⇒ **不取不注入**（页根＝None）：位置旗照旧路分支处理
      （继承来的位置旗照旧拒）。
    """
    inherited_old = [name for name in OLD_MODE_FLAGS if name in os.environ]
    if inherited_old:
        return None, {
            "reason": "继承环境里有已作废／须走正门的环境旗——正门不洗、不按缺省跑（起子程序前拒）",
            "flags": inherited_old,
            "fix": ("模式旗已作废：改走法源 core/law/ledger-policy.toml 的 [page.mode] 段"
                    "（或用 --ledger-mode 覆盖）；位置旗改用 --ledger-page-root／--ledger-db 选项"),
        }
    if not ledger_page_root.mode_touches_pages(effective):
        inherited_pos = [name for name in POSITION_FLAGS if name in os.environ]
        if inherited_pos:
            return None, {
                "reason": "继承环境里有已作废／须走正门的环境旗——正门不洗、不按缺省跑（起子程序前拒）",
                "flags": inherited_pos,
                "fix": ("模式旗已作废：改走法源 core/law/ledger-policy.toml 的 [page.mode] 段"
                        "（或用 --ledger-mode 覆盖）；位置旗改用 --ledger-page-root／--ledger-db 选项"),
            }
        return None, None
    try:
        law_root = ledger_page_root.resolve_page_root()
    except PageLedgerError as exc:
        return None, {
            "reason": f"页账形态下页根取不到（不退旧面）：{exc}",
            "fix": "核 core/law/ledger-policy.toml 的 [page.production]（三键在位）",
        }
    env_home = str(os.environ.get("SIH_LEDGER_HOME", "") or "").strip()
    if env_home and not _same_path(env_home, law_root):
        return None, {
            "reason": "环境里的 SIH_LEDGER_HOME 与法源页根不一致（不许静默二选一）",
            "env_page_root": env_home, "law_page_root": str(law_root),
            "fix": "撤掉环境里的旧导出（页根只由法源给），或改法源使两者一致",
        }
    if "SIH_LEDGER_DB" in os.environ:
        return None, {
            "reason": "继承环境里有须走正门的环境旗——正门不洗、不按缺省跑（起子程序前拒）",
            "flags": ["SIH_LEDGER_DB"],
            "fix": "库位置旗改用 --ledger-db 选项（页根由法源给，不走环境）",
        }
    if options.get("page_root") and not _same_path(options["page_root"], law_root):
        return None, {
            "reason": "--ledger-page-root 与法源页根不一致（不许静默二选一）",
            "option_page_root": options["page_root"], "law_page_root": str(law_root),
            "fix": "演练／测试要换页根就改克隆里的法源（core/law/ledger-policy.toml）",
        }
    return str(law_root), None


def _same_path(a, b) -> bool:
    """物理同一性（展开 ~ 按进程 HOME——只用于**比对**；注入值来自法源）。"""
    from pathlib import Path
    try:
        return Path(a).expanduser().resolve() == Path(b).expanduser().resolve()
    except OSError:
        return False


def _check_inherited_env() -> list[str]:
    """查继承环境：旧**四枚**模式旗／位置旗在场 ⇒ 报出旗名与改法（由上层退 2）。"""
    found = []
    for name in OLD_MODE_FLAGS:
        if name in os.environ:
            found.append(name)
    for name in POSITION_FLAGS:
        if name in os.environ:
            found.append(name)
    return found


def main(argv: list[str]) -> int:
    try:
        options, ticket, rest = _parse_args(argv)
    except ValueError as exc:
        return emit("usage", f"正门用法错：{exc}", 2)
    if not rest:
        return emit("usage", "正门缺目标命令（-- <命令名> [参数…]）", 2)

    inherited_old = [name for name in OLD_MODE_FLAGS if name in os.environ]
    if inherited_old:
        return emit("reject", {
            "reason": "继承环境里有已作废／须走正门的环境旗——正门不洗、不按缺省跑（起子程序前拒）",
            "flags": inherited_old,
            "fix": ("模式旗已作废：改走法源 core/law/ledger-policy.toml 的 [page.mode] 段"
                    "（或用 --ledger-mode 覆盖）；位置旗改用 --ledger-page-root／--ledger-db 选项"),
        }, 2)

    overrides = options["mode"]
    if overrides and not ticket.strip():
        return emit("usage", "给了 --ledger-mode 覆盖就必须给 --ticket <授权单号>（票必填）", 2)
    if (options["page_root"] or options["db_path"]) and not ticket.strip():
        return emit("usage", "给了位置旗选项就必须给 --ticket <授权单号>（票必填）", 2)

    # 算模式（法源 → 覆盖）。值越闭集／未接线 ⇒ 红（退 2）。
    try:
        mode = page_policy.resolve_mode()
    except PageLedgerError as exc:
        return emit("reject", {"reason": f"法源模式求值红：{exc}"}, 2)
    read_mode = mode["read_mode"]
    write_mode = mode["write_mode"]
    for key, value in overrides.items():
        if key == "read_mode":
            if value not in page_policy.READ_MODES:
                return emit("usage", f"read_mode 越闭集 {list(page_policy.READ_MODES)}：{value!r}", 2)
            read_mode = value
        elif key == "write_mode":
            if value not in page_policy.WRITE_MODES:
                return emit("usage", f"write_mode 越闭集 {list(page_policy.WRITE_MODES)}：{value!r}", 2)
            if value in page_policy.UNWIRED_WRITE_MODES:
                return emit("reject", {
                    "reason": f"write_mode={value!r} 未接线（本批只立值域）——红停，不静默回落",
                }, 2)
            write_mode = value
        else:
            return emit("usage", f"--ledger-mode 不认得键：{key!r}"
                                  "（只认 read_mode／write_mode）", 2)

    # R126.4：页根注入按**有效形态**（法源 → 覆盖）判——有效形态碰页才取法源页根、
    # 做一致性检查、注入；有效形态是旧路 ⇒ **不注入**（位置旗照旧路分支处理：
    # 继承来的位置旗照旧拒）。否则「旧路会话」会把法源（生产）页根带进子进程。
    effective = {"read_mode": read_mode, "write_mode": write_mode}
    law_root, page_error = _plan_page_root(effective, options)
    if page_error is not None:
        return emit("reject", page_error, 2)

    child_env = dict(os.environ)
    # 位置旗：经正门一律走正门选项（继承来的已拒）——把选项写进子进程 env。
    if options["page_root"]:
        child_env["SIH_LEDGER_HOME"] = options["page_root"]
    elif law_root is not None:
        # R126.1：页账形态下页根由法源给（注入件同一读法），不靠环境里碰巧有的值。
        child_env["SIH_LEDGER_HOME"] = str(law_root)
    if options["db_path"]:
        child_env["SIH_LEDGER_DB"] = options["db_path"]
    # 会话覆盖：写进**一个**登记过的变量（唯一求值点只认它）。
    # 留痕由**正门自己**出（子程序印不印都不影响）：stderr 首行一行，在起子程序之前印。
    if overrides:
        at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        by = options["by"]
        child_env[page_policy.SESSION_MODE_ENV] = json.dumps({
            "read_mode": read_mode, "write_mode": write_mode,
            "ticket": ticket.strip(), "by": by, "at": at,
        }, ensure_ascii=False, sort_keys=True)
        print(f"[账本模式·会话级覆盖] ticket={ticket.strip()} "
              f"read_mode={read_mode} write_mode={write_mode} by={by} at={at}",
              file=sys.stderr, flush=True)

    name, args = rest[0], rest[1:]
    # 起子程序经总台（一切经总台）：本件不自己拼起法、不自己找仓根——
    # 总台在子进程里现建唤醒上下文再跑薄壳（sih_src 登记键）；退出码透传、
    # stdout 不包（末行 JSON 归子程序）、stderr 原样转发。
    patch = {key: child_env.get(key)
             for key in ("SIH_LEDGER_HOME", "SIH_LEDGER_DB",
                         page_policy.SESSION_MODE_ENV)}
    result = _desk.spawn({"file": str(_wake.path("sih_src")),
                          "argv": [name, *args], "cwd": str(ROOT), "env": patch})
    streams = result.get("streams") or {}
    sys.stdout.write(streams.get("stdout") or "")
    sys.stdout.flush()
    sys.stderr.write(streams.get("stderr") or "")
    sys.stderr.flush()
    if result.get("status") != "ok":
        return emit("error", {"reason": result.get("reason") or "总台起子程序失败"}, 2)
    code = result.get("device_exit_code")
    return code if isinstance(code, int) else 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
