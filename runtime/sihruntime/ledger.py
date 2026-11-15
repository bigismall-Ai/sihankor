"""只追加哈希链账本（每会话一本）。

一条事件一行 NDJSON，形状与 py/tide_poc.py 相同：
    {"type","payload","t","prev","hash"}
t 是会话内序号；prev 是上一条的 hash；hash 见 canon.chain_hash。
无时间戳、无随机——同输入重放同字节。
"""
from __future__ import annotations

import fcntl
import json
import os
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
        # t 重复/断链检查（R-02 修后锁内 t 恒＝盘上行数，本检查应永不触发；
        # 留作绊线——盘上被动过或实现回退，加载即红）。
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
        """追加一条事件（读-算-写三段全在锁内，R-02 修，2026-11-15）。

        病根（红队 R-02）：旧版在 flock **外**从内存 `self.events` 算
        prev/t/hash、锁内只写——两进程各算各的链，先后写下同 prev 同 t 的两行，
        加载即 LedgerError（整本账打不开）。修法＝链计算全部移进锁内，且
        prev/t 的真源改为**锁内从盘上尾行现读**（内存 events 只在单进程语义
        下可信；文件是唯一共享真源）。写完才把 ev 补进内存 events——单进程
        序列的字节输出与旧版逐字节相同（canonical 形＋同哈希公式）。
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                prev, t = self._tail_state(fh)
                ev = {
                    "type": type_,
                    "payload": payload,
                    "t": t,
                    "prev": prev,
                    "hash": chain_hash(prev, type_, payload),
                }
                fh.seek(0, os.SEEK_END)
                fh.write(canonical_json(ev) + "\n")
                fh.flush()
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
        self.events.append(ev)
        return ev

    @staticmethod
    def _tail_state(fh) -> tuple[str, int]:
        """锁内读盘上尾行 → `(prev, t)`（文件是共享真源，内存不算数）。

        - 空文件 → `(GENESIS, 0)`；
        - 只剩半行（上次崩溃写了一半、行尾无换行）→ 跳过半行按前一完整行
          续链——半行留在盘上不动，加载时照旧报坏（与旧版行为一致：append
          不修账）；
        - 完整尾行解析不出 `t`/`hash` → LedgerError（账已坏，fail-closed
          不续写）。
        读法用 os.pread（不动文本流的偏移 cookie；a+ 文本模式 tell/seek 的
        cookie 不可靠）。
        """
        fd = fh.fileno()
        size = os.fstat(fd).st_size
        if not size:
            return GENESIS, 0
        data = b""
        while len(data) < size:
            chunk = os.pread(fd, size - len(data), len(data))
            if not chunk:
                break
            data += chunk
        last_nl = data.rfind(b"\n")
        if last_nl < 0:
            return GENESIS, 0
        prev_nl = data.rfind(b"\n", 0, last_nl)
        line = data[prev_nl + 1:last_nl].decode("utf-8", errors="replace")
        try:
            last = json.loads(line)
            return str(last["hash"]), int(last["t"]) + 1
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise LedgerError(f"尾行读不出链头（账已坏，不续写）：{exc}") from exc

    def render(self) -> str:
        return "".join(canonical_json(ev) + "\n" for ev in self.events)
