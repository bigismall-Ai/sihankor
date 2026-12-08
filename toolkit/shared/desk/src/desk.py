"""desk —— 总台门面（测试经它拿根、逻辑路径句柄与按名命令句柄）。

定位（P3-TESTKIT，ZCode R77.1-4 c）：进 git 的测试不直连设备、不拼路径；
它按名字 import 本门面，从门面拿：

    root()            -> 仓根（一律转发 boot.repo_root()，不自己从 __file__ 往上找）
    paths             -> pathreg.Registry 句柄（转发 boot.paths()）
    tool(name)        -> 按名取命令句柄 {name, rel, path, interpreter}（转发 boot.tool()）
    call(name, argv)  -> 经命令句柄起子进程跑该设备，回 {exit, stdout, stderr, last_json}
    markers()         -> root 设备自己的 canonical 标志件组合（转发 boot.markers()）

``call`` 只按名取句柄、不经路径字面起子进程；末行 JSON 由调用方按契约读。实现只
一份（住 ``boot.call``，本门面转发）。本模块是共享标准库（不是设备），照常 import
``boot``（唯一 bootstrap）。
"""
from __future__ import annotations

import boot

# 逻辑路径句柄：一律转发 boot.paths()（导入环境由 runner／命令给，根由 boot 定）。
paths = boot.paths()


def root(start=None):
    """仓根：一律转发 boot.repo_root(start)（本模块不存 marker、不数层级）。"""
    return boot.repo_root(start)


def tool(name):
    """按名取命令句柄（转发 boot.tool → cli_registry.locate）。"""
    return boot.tool(name)


def call(device_name, argv):
    """按名牌跑设备（转发 boot.call，只此一份实现）。"""
    return boot.call(device_name, argv)


def markers():
    """root 设备自己的 canonical 标志件组合（转发 boot.markers，不存第二套）。"""
    return boot.markers()
