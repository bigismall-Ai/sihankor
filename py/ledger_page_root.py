#!/usr/bin/env python3
"""页根注入件（R126.1）——**页根的唯一出处＝法源**。

为什么有本件：页账形态下各入口（提交钩子／正门／包装器）都要页根；页根若来自
「环境里碰巧有的 `SIH_LEDGER_HOME`」，就等于把生产页根的生死挂在个人 shell 配置上
（用户 R95.3 不许）。本件把页根解析钉在法源 `core/law/ledger-policy.toml` 的
`[page.production].page_root`（按**声明的 home** 展开，绝不读进程 HOME），各入口经
**同一个件**取它——一份实现、一处出处、零私设常量。

口径（R126.1 四条，逐条可测）：
  (a) 出处＝法源 `[page.production]`，按声明 home 展开；**绝不读进程 HOME**。
  (b) 形态判断＝**现行同一个解析器** `page_ledger.policy.resolve_mode()`（含会话覆盖）——
      本件不另写一套「是不是页账形态」的判断。
  (c) 环境里另有一个与法源值**不一致**的 `SIH_LEDGER_HOME` ⇒ 明报红（退 3），不许静默二选一；
      一致 ⇒ 无差别（照常给）。
  (d) 取不到（页账形态下法源缺段／件坏／路径不合形）⇒ 明报红（退 2），**不退旧面**。
      **旧路形态（read=legacy 且 write=legacy_only）下本件静默**（不打印、不注入、不报错）。

用法：`python3 py/ledger_page_root.py [--policy <法源件路径>]`——
`--policy` 给定时读那件（**测试与演练用**：不必改仓内法源件就能验各种形态）；
不给时读仓内 `core/law/ledger-policy.toml`（生产常态）。

退出码（给调用方机械判）：
  0 ＝ 有页根（stdout 一行页根；旧路形态＝静默，stdout 空）
  2  ＝ 取不到页根（页账形态下法源缺段／件坏）
  3 ＝ 环境里的 `SIH_LEDGER_HOME` 与法源值不一致（明报红）

零写面：本件只读政策件与文件系统元数据，不建目录、不开库、不落写。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "py") not in sys.path:
    sys.path.insert(0, str(ROOT / "py"))

EXIT_OK = 0
EXIT_NO_ROOT = 2
EXIT_MISMATCH = 3

PAGE_ROOT_ENV = "SIH_LEDGER_HOME"


def _physical(path: str | Path) -> Path:
    """物理同一性（展开 ~ 按进程 HOME——只用于**比对**环境里那个值；注入值来自法源）。"""
    return Path(path).expanduser().resolve()


def load_law_doc(policy_path: str | None = None) -> dict:
    """读法源件（政策＋生产对）：给路径读那件，否则读仓内件（经装载缝优先）。

    装载缝在场上（测试/演练注入）就用注入的那份——与模式求值同源（R126.1(b)）。
    """
    if policy_path:
        from page_ledger import policy as page_policy
        return page_policy.load_policy(policy_path)
    from page_ledger import writer as _writer
    return _writer._mode_policy_doc()


def resolve_page_root(*, doc=None):
    """法源解析出的生产页根（Path）；取不到 ⇒ 抛 PageLedgerError。

    读法复用 `page_ledger.pairing.production_pair`（按声明 home 展开 `~`、绝不读进程 HOME）。
    """
    from page_ledger.errors import PageLedgerError
    from page_ledger.pairing import production_pair
    if doc is None:
        doc = load_law_doc()
    try:
        root, _db = production_pair(doc)
    except PageLedgerError as exc:
        raise PageLedgerError(f"法源页根读不出：{exc}") from exc
    return Path(root)


def mode_touches_pages(mode: dict) -> bool:
    """该形态是否要碰页账（页账形态＝读页或只写页）；纯旧路形态＝False（注入件静默）。"""
    return not (mode.get("read_mode") == "legacy"
                and mode.get("write_mode") == "legacy_only")


def main(argv: list[str] | None = None) -> int:
    from page_ledger import policy as page_policy
    from page_ledger.errors import PageLedgerError

    args = list(argv if argv is not None else sys.argv[1:])
    policy_path = None
    while args:
        arg = args.pop(0)
        if arg == "--policy":
            if not args:
                sys.stderr.write("[页根注入] --policy 缺值\n")
                return EXIT_NO_ROOT
            policy_path = args.pop(0)
        else:
            sys.stderr.write(f"[页根注入] 不认得参数：{arg!r}\n")
            return EXIT_NO_ROOT

    # (b) 形态＝现行同一个解析器（含会话覆盖）——本件不另写判断。
    try:
        doc = load_law_doc(policy_path)
        mode = page_policy.resolve_mode(policy=doc)
    except PageLedgerError as exc:
        sys.stderr.write(f"[页根注入] 账本模式求值红（形态判不出）：{exc}\n")
        return EXIT_NO_ROOT
    if not mode_touches_pages(mode):
        return EXIT_OK          # (d) 旧路形态：静默（不打印、不注入、不报错）

    # (a) 页根＝法源 [page.production]（按声明 home 展开）。
    try:
        root = resolve_page_root(doc=doc)
    except PageLedgerError as exc:
        sys.stderr.write(
            f"[页根注入] 页账形态下页根取不到（明报红，不退旧面）：{exc}\n"
            "  修法：核 core/law/ledger-policy.toml 的 [page.production]"
            "（home／page_root／db_path 三键在位、page_root 按声明 home 展开）。\n")
        return EXIT_NO_ROOT

    # (c) 环境里另有一个不一致的 SIH_LEDGER_HOME ⇒ 红（不许静默二选一）。
    env_value = str(os.environ.get(PAGE_ROOT_ENV, "") or "").strip()
    if env_value:
        try:
            same = _physical(env_value) == _physical(root)
        except OSError:
            same = False
        if not same:
            sys.stderr.write(
                f"[页根注入] 环境里的 {PAGE_ROOT_ENV} 与法源页根不一致（明报红，不许静默二选一）：\n"
                f"  环境＝{env_value}\n  法源＝{root}\n"
                "  修法：撤掉环境里的旧导出（页根只由法源给），或改法源使两者一致。\n")
            return EXIT_MISMATCH

    print(str(root))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
