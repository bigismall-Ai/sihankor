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
        - 尾行残缺（末字节不是换行——上次崩溃写到一半）→ LedgerError **拒写**
          （fail-closed；fv 一期组二取「拒写」案，2026-11-15：撕裂行留在盘上
          不动、加载面照旧报坏，append 不把坏账写更深——修前实录＝照写后重加载
          即炸，账面更难救）；
        - 完整尾行解析不出 `t`/`hash` → LedgerError（账已坏，fail-closed
          不续写）。
        读法＝**窗口读**（R-02 残留的 O(n²) 收口，fv 一期）：os.pread 尾 4KB，
        不够（窗内见不到上一行尾）再翻倍扩一档、读到文件头为止——单次 append
        不再整本重读（10 万条账单次 append 实测从线性涨收成常量档）。
        空文件／单行文件／行长超窗由 size==0 与扩窗循环全覆盖。
        """
        fd = fh.fileno()
        size = os.fstat(fd).st_size
        if not size:
            return GENESIS, 0
        window = 4096
        data = b""
        start = size
        while True:
            start = max(0, size - window)
            data = b""
            off = start
            while off < size:
                chunk = os.pread(fd, size - off, off)
                if not chunk:
                    break
                data += chunk
                off += len(chunk)
            if not data.endswith(b"\n"):
                raise LedgerError(
                    "尾行残缺（末行无换行收口——账被撕裂，fail-closed 拒写不续；"
                    "盘上字节一字未动，修复后人审）")
            # 末换行前再找上一个行尾：找得到＝末行内容完整在手；找不到且已读到
            # 文件头＝单行文件；找不到还没到头＝行长超窗，扩一档再读。
            last_nl = data.rfind(b"\n", 0, len(data) - 1)
            if last_nl >= 0 or start == 0:
                break
            window *= 2
        line = (data[last_nl + 1:len(data) - 1] if last_nl >= 0
                else data[:len(data) - 1]).decode("utf-8", errors="replace")
        try:
            last = json.loads(line)
            return str(last["hash"]), int(last["t"]) + 1
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise LedgerError(f"尾行读不出链头（账已坏，不续写）：{exc}") from exc

    def render(self) -> str:
        return "".join(canonical_json(ev) + "\n" for ev in self.events)
