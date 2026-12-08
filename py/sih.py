#!/usr/bin/env python3
"""统一入口（sih）——薄壳：读 CLI 注册表把 <名> 转发给对应工具，壳里零私设规则。

用法：
    python3 <本件> <名> [参数…]    # 名→注册表 path，参数原样转发（cwd＝仓根，PYTHONPATH 补 py 面）
    python3 <本件>                 # 用法＋命令清单（全部从注册表现读）
    python3 <本件> 未知名          # 列可用命令，退出码 2
退出码：转发件退出码原样透传；无参 0；未知名／注册表红 2。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）；转发时末行 JSON 归转发件。

README 级说明：本仓全部 CLI 见注册表（承重配方数据件，RUL cli-registry）；shell 里经本件
与直接跑对应设备件等价——壳只提供「一个名字找得到全部命令」的入口，不提供任何额外行为。

纪律（RUL cli-registry 薄壳）：壳不认识任何命令——加命令＝注册表加一行＋裁定口径，
壳零改动；壳里每多一行逻辑都是私设规则（不解析参数、不拦不译、不包 stdout）。
sih 作用域＝本仓根（py 面与铁鸟面）；runtime 侧另有一条独立入口（未收编，注册表只登记
指针行 scope=runtime），远期收编走裁定并子命令化。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from boot import import_surface_dirs, repo_root, paths as _paths  # noqa: E402 唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import cli_registry as cr  # noqa: E402  三方共用同一读法（sih／gates／guide），防漂成两本账

TOOL = "sih"


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def list_commands(rows: list[dict]) -> None:
    print(f"命令（注册表 {PATHS.rel('core_law', cr.REGISTRY_NAME)} 现况）：")
    for row in rows:
        mark = "门·" if row["in_gates"] else ""
        scope = "" if row["scope"] == "repo" else "［runtime 未收编·指针行］"
        print(f"  {row['name']:<14} {mark}{row['usage']}{scope}")


def main(argv: list[str]) -> int:
    rows, problems = cr.load()
    if problems:
        print("注册表红（失败关闭，不猜）：")
        for p in problems:
            print(f"  - {p}")
        return emit("reject", problems, 2)

    if not argv:
        print(__doc__.splitlines()[0])
        print(f"用法：python3 {PATHS.rel('sih_src')} <名> [参数…]（无参即本清单）")
        list_commands(rows)
        return emit("usage", "无参显用法与命令清单", 0)

    name, rest = argv[0], argv[1:]
    row = cr.find(rows, name)
    if row is None:
        print(f"未知名：{name}")
        list_commands(rows)
        return emit("usage", f"未知名 {name}", 2)
    if row["scope"] == "runtime":
        print(f"{name} 是 runtime 作用域指针行（未收编，他窗在制）——不经本壳调用，收编走裁定（RUL cli-registry）。")
        return emit("usage", "runtime 未收编", 2)
    # 按名取命令句柄：路径经引导件按登记串解析（locate），本壳不自己拼路径。
    try:
        handle = cr.locate(name)
    except SystemExit as exc:
        print(f"注册表 path 指空：{row['path']}（盘上无此件——册与盘对表归自报门红）")
        return emit("reject", f"path 指空 {row['path']}", 2)
    target = handle["path"]

    env = dict(os.environ)
    # 子进程 PYTHONPATH ＝ **导入面目录集**（装配面按登记面取；不逐键拼、不写死键名）
    dirs = import_surface_dirs(ROOT)
    env["PYTHONPATH"] = os.pathsep.join(dirs) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run([sys.executable, str(target), *rest], cwd=str(ROOT), env=env)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
