"""desk_wake —— 唤醒上下文（草案；B-10p 机械做法的落地件，不属本仓现盘）。

设计（R177＋R178 合起来的收场）：
* 工具**不许自己问**仓根／路径（R178）。被唤醒时，总台把这一刻要的东西放进本上下文：
  项目目录（project_dir）、路径取值面（paths provider）、账本语境（ledger ctx）。
* 库件（被入口 import、自己不被唤醒的模块）在**导入期**算模块级常量时，调本件的取值函数；
  这些函数**只回值**（str／Path／dict／list），**不回句柄**（R177：一次性全改）。
* 没被唤醒就自己起来（未设上下文）⇒ 一律 **失败关闭**：抛 :class:`WakeError`
  （带机器码 + 人话），由入口／总台折成信封（``status=error``，``reason`` 定死文案）。
* 本件不读环境变量、不扫目录、不猜位置：一切值都由唤醒者给。

与预研件一致的三条：入口自定位（``bin/sia:9`` 先例）、命令行形「<设备> <项目目录>」、
总台自包位置推导仓根（不是设备找根）。
"""
from __future__ import annotations

from pathlib import Path

TOOL = "desk-wake"

#: 账本语境键闭集（总台唤醒时给；进程内取法只有一处：ledger_ctx()）。
LEDGER_CTX_KEYS = ("page_root", "db_path", "read_mode", "write_mode")
VERSION = "desk-wake@v3-draft-2026-12-09"

MSG_NOT_WOKEN = ("未被总台唤醒：缺唤醒上下文（项目目录／路径面）——工具不许自己找仓根，"
                 "请由总台经调用单唤醒（payload.project_dir）")
MSG_BAD_CONTEXT = "唤醒上下文不完整：%s"


class WakeError(Exception):
    """未被唤醒／上下文不完整（失败关闭）。``code`` 是机器码，``message`` 是人话。"""

    def __init__(self, code: str, message: str, **extra):
        self.code = code
        self.message = message
        self.extra = extra
        super().__init__(f"[{code}] {message}")


_STATE: dict = {"project_dir": None, "paths": None, "ledger": None, "ticket": None,
                "woken_by": None}


def wake(*, project_dir, paths=None, ledger=None, ticket=None, woken_by="desk") -> dict:
    """总台唤醒一只入口时调用：设上下文，返回一张「唤醒票」（可交给子进程重放）。"""
    _STATE.update(project_dir=str(project_dir), paths=paths, ledger=ledger,
                  ticket=ticket, woken_by=woken_by)
    return ticket_for()


def asleep() -> None:
    """清上下文（进程内多单时用；生产入口一进程一单，不必调）。"""
    _STATE.update(project_dir=None, paths=None, ledger=None, ticket=None, woken_by=None)


def is_awake() -> bool:
    return _STATE["project_dir"] is not None


def ticket_for() -> dict:
    """唤醒票：另起进程时经 ``cli.env`` 带过去的最小上下文（只放「怎么再唤醒」）。"""
    if not is_awake():
        raise WakeError("not_woken", MSG_NOT_WOKEN)
    return {"project_dir": _STATE["project_dir"],
            **({"ledger": _STATE["ledger"]} if _STATE["ledger"] else {}),
            **({"ticket": _STATE["ticket"]} if _STATE["ticket"] else {})}


def _need(field: str):
    value = _STATE.get(field)
    if value is None:
        raise WakeError("not_woken", MSG_NOT_WOKEN)
    return value


def project_dir(start=None) -> Path:
    """项目目录（**值**，不是句柄）。``start`` 只为兼容旧调用签名，一律忽略——
    工具不问「根在哪」，只拿总台给的那一个。回 ``Path`` 以便 `ROOT / "x"` 的旧写法照跑。"""
    return Path(_need("project_dir"))


def project_dir_str(start=None) -> str:
    return str(_need("project_dir"))


# ---- 路径取值面：每个方法回值（Path／str／dict），不回句柄（R177） ----

def _paths():
    provider = _STATE.get("paths")
    if provider is None:
        # 唤醒者必须给值面（provider）。本件**不**自己推导落位——那会变成第二处布局锚；
        # 构造 provider 是总台引导层的活（唯一字面锚＝root 设备入口，现尖 py/boot.py:23）。
        raise WakeError("no_paths_provider",
                        MSG_BAD_CONTEXT % "唤醒者未注入路径取值面（paths provider）")
    return provider


def provider():
    """唤醒者注入的路径取值面**对象**（设备内部 seam 用；对外接口仍只回值）。"""
    return _paths()


def path(key: str) -> Path:
    """＝旧 ``PATHS.get(key)``（缺件即红，on_missing=fail 照旧）。"""
    return _paths().get(key)


def path_unchecked(key: str) -> Path:
    """＝旧 ``PATHS.path(key)``（只解析不查件）。"""
    return _paths().path(key)


def path_join(key: str, *parts: str) -> Path:
    """＝旧 ``PATHS.join(key, *parts)``。"""
    return _paths().join(key, *parts)


def registry_path() -> Path:
    """＝旧 ``PATHS.registry_path``（逻辑路径源件的绝对位）。"""
    return Path(_paths().registry_path)


def rel(key: str, *parts: str) -> str:
    """＝旧 ``PATHS.rel(key, *parts)``（仓根相对 POSIX 串）。"""
    return _paths().rel(key, *parts)


def optional(key: str):
    """＝旧 ``PATHS.optional(key)``（缺件回 None）。"""
    return _paths().optional(key)


def resolve_declared(text: str) -> Path:
    """＝旧 ``PATHS.resolve_declared(text)``。"""
    return _paths().resolve_declared(text)


def resolve_rel(text: str) -> Path:
    """＝旧 ``PATHS.resolve_rel(text)``。"""
    return _paths().resolve_rel(text)


def exceptions() -> dict:
    return _paths().exceptions()


def is_exception(text: str) -> bool:
    return _paths().is_exception(text)


def ledger_ctx() -> dict:
    """账本语境（R175 的测试账本／沙盒页根随唤醒给）。

    键闭集＝:data:`LEDGER_CTX_KEYS`（page_root／db_path／read_mode／write_mode）；
    总台建沙盒后整份塞进来，测试进程只许从这里取，不读继承环境。
    """
    return {k: v for k, v in (_STATE.get("ledger") or {}).items() if k in LEDGER_CTX_KEYS}
