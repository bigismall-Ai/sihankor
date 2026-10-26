"""只追加哈希链账本（每会话一本）。

一条事件一行 NDJSON，形状与 py/tide_poc.py 相同：
    {"type","payload","t","prev","hash"}
t 是会话内序号；prev 是上一条的 hash；hash 见 canon.chain_hash。
无时间戳、无随机——同输入重放同字节。
"""
from __future__ import annotations

import fcntl
import json
from pathlib import Path

from .canon import GENESIS, canonical_json, chain_hash


class LedgerError(Exception):
    """账本坏了：解析不了或哈希链对不上。"""


class Ledger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.events: list[dict] = []
        if self.path.exists():
            for lineno, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    self.events.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise LedgerError(f"第 {lineno} 行解析失败：{exc}") from exc
            if not self.verify():
                raise LedgerError(f"哈希链校验失败：{self.path}")

    def verify(self) -> bool:
        prev = GENESIS
        for i, ev in enumerate(self.events):
            if ev.get("t") != i or ev.get("prev") != prev:
                return False
            if ev.get("hash") != chain_hash(prev, ev.get("type", ""), ev.get("payload", {})):
                return False
            prev = ev["hash"]
        return True

    @property
    def head(self) -> str:
        return self.events[-1]["hash"] if self.events else GENESIS

    def append(self, type_: str, payload: dict) -> dict:
        prev = self.head
        ev = {
            "type": type_,
            "payload": payload,
            "t": len(self.events),
            "prev": prev,
            "hash": chain_hash(prev, type_, payload),
        }
        line = canonical_json(ev) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                fh.write(line)
                fh.flush()
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
        self.events.append(ev)
        return ev

    def render(self) -> str:
        return "".join(canonical_json(ev) + "\n" for ev in self.events)
