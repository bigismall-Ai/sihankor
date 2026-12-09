#!/usr/bin/env python3
"""跨进程并发槽位（concurrency）——4+4 的 OS 级硬闸。

槽位＝非阻塞 flock；acquire 失败即拒，不排队、不静默超限。
taskbook 子进程与网关工具执行继承/持有槽位直到真正结束。
"""
from __future__ import annotations

import fcntl
import os
import tomllib
from pathlib import Path

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
ROOT = boot.repo_root(Path(__file__))
POLICY = _PATHS.join("core_law", "concurrency-policy.toml")


class ConcurrencyError(Exception):
    """并发政策或槽位错误（失败关闭）。"""


class ConcurrencyLimit(ConcurrencyError):
    """对应泳道已满。"""


def load_policy(path: Path = POLICY) -> dict:
    path = Path(path)
    if not path.is_file():
        raise ConcurrencyError(f"并发政策件缺件：{path}")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConcurrencyError(f"并发政策件解析失败：{exc}") from exc
    lanes = doc.get("lanes")
    if not isinstance(lanes, dict) or set(lanes) != {"construction", "research"}:
        raise ConcurrencyError("[lanes] 须恰含 construction／research")
    for name, value in lanes.items():
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ConcurrencyError(f"[lanes].{name} 须为正整数：{value!r}")
    aliases = doc.get("aliases", {})
    if not isinstance(aliases, dict):
        raise ConcurrencyError("[aliases] 须是表")
    for alias, lane in aliases.items():
        if lane not in lanes:
            raise ConcurrencyError(f"[aliases].{alias} 指向越界泳道 {lane!r}")
    slots = doc.get("slots")
    if not isinstance(slots, dict):
        raise ConcurrencyError("缺 [slots] 段")
    if not isinstance(slots.get("root_template"), str) \
            or "{lane}" not in slots["root_template"]:
        raise ConcurrencyError("[slots].root_template 须含 {lane}")
    if not isinstance(slots.get("file_template"), str) \
            or "{index" not in slots["file_template"]:
        raise ConcurrencyError("[slots].file_template 须含 {index")
    return doc


def resolve_lane(lane: str, policy: dict) -> str:
    lane = str(lane)
    seen: set[str] = set()
    while lane in policy.get("aliases", {}):
        if lane in seen:
            raise ConcurrencyError(f"并发泳道别名环：{lane}")
        seen.add(lane)
        lane = str(policy["aliases"][lane])
    if lane not in policy["lanes"]:
        raise ConcurrencyError(f"未知并发泳道：{lane}")
    return lane


def effective_workers(lane: str, requested: int, policy: dict) -> int:
    resolved = resolve_lane(lane, policy)
    try:
        want = int(requested)
    except (TypeError, ValueError) as exc:
        raise ConcurrencyError(f"并发数不是整数：{requested!r}") from exc
    if want < 1:
        raise ConcurrencyError(f"并发数须为正整数：{requested!r}")
    return min(want, int(policy["lanes"][resolved]))


class Slot:
    def __init__(self, lane: str, index: int, fd: int, path: Path):
        self.lane = lane
        self.index = index
        self.fd = fd
        self.path = path
        self.closed = False

    def release(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)

    def detach_to_child(self) -> None:
        """Popen(pass_fds) 已复制锁 fd；关闭父进程副本，子进程继续持槽。"""
        if self.closed:
            return
        self.closed = True
        os.close(self.fd)

    def __enter__(self) -> "Slot":
        return self

    def __exit__(self, *_exc) -> None:
        self.release()


def acquire(lane: str, repo: Path, policy: dict) -> Slot:
    resolved = resolve_lane(lane, policy)
    limit = int(policy["lanes"][resolved])
    root = Path(repo) / str(policy["slots"]["root_template"]).format(lane=resolved)
    root.mkdir(parents=True, exist_ok=True)
    template = str(policy["slots"]["file_template"])
    for index in range(limit):
        path = root / template.format(index=index)
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            continue
        return Slot(resolved, index, fd, path)
    raise ConcurrencyLimit(f"并发泳道 {resolved} 已满（上限 {limit}）——拒派/拒执行")


def slot(lane: str, repo: Path = ROOT):
    policy = load_policy()
    return acquire(lane, repo, policy)
