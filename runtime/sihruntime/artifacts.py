"""内容寻址物件库（artifact store）。

账本只记引用（EVI-03 口径：状态只存引用），大块内容（文件原文、补丁、测试输出）
按 sha16(规范 JSON) 命名落在本会话的 artifacts/ 下。取件时重算哈希，对不上即红。

批 2B：inode 登记面（CTX-16 口径落到运行时物件库）
------------------------------------------------
批 1b／2a 的复核只验「内容寻址」（`sha16(canonical_json(obj)) == 文件名`），
首次读仍是 TOFU：物件库里出现的任何自洽文件都被当成「我们写的那个」。批 2B 把
法源侧装配器已经在用的 inode 登记账（`py/context_assembler.py` 的
`_load_inode_ledger` / `_check_inode`）搬到运行时物件库，口径逐字段照抄：

  - 库根 `.inode.ndjson`，append-only，一行一record（`sort_keys=True` 落盘）；
  - 行形：`{"relative_path", "dev", "ino", "sha256", "event"}`，`sha256` 是
    **文件字节**的摘要（与装配器 `_file_sha256` 同口径，不是 JSON 重算摘要）；
  - 同一路径以**最新一行**为准。

两条动作：

  一 **写入即登记**（`put`）：物件落盘后立刻追加 `event:"register"` 一行。
    改动前 `put` 是裸写——写进的字节没有外部见证，首次读只能 TOFU。
  二 **读取即核对**（`get`）：读文件后核对 `(dev, ino)` 与登记一致、内容
    `sha256` 与登记一致，任一不符即抛（**不许静默返回**）。未登记的老物件
    （批 2B 之前落的盘）按 `event:"legacy"` **补登记一次**，并在 `get(meta=…)`
    的返回标记／`self.last_legacy` 上报 `legacy: true`；补登记之后它就跟新物件
    一样受 (dev, ino, sha256) 三钉约束——**同一个路径不再有第二次豁免**。

留待项（本批不解决）：登记账与物件库同盘同权限，能改物件的人也能改登记账
（与账本无密钥同源）。真正的外部锚只能是白名单整本账 sha256／仓的签名面
（见 BATCH2B-IMPL §留待项）。
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path

from .canon import canonical_json, sha16

# 库根下的 inode 登记账（append-only）。名字与法源侧 `context_assembler.INODE_LEDGER`
# 逐字相同：同一个库根，两侧读写同一本账（字段名也照它）。
INODE_LEDGER = ".inode.ndjson"


class ArtifactError(Exception):
    pass


class Artifacts:
    def __init__(self, root: Path):
        self.root = Path(root)
        # 最近一次 get 走了「未登记老物件补登记」这条路的留痕（批 2B）。
        self.last_legacy = False
        # 本实例上所有 legacy 补登记的 relative_path（append-only，内存面）。
        self.legacy_hits: list[str] = []

    # ---- inode 登记账（读／写）----
    @property
    def ledger_path(self) -> Path:
        return self.root / INODE_LEDGER

    def _load_ledger(self) -> dict[str, dict]:
        """读登记账；同一路径以最新一行为准（只追加，后行覆盖前行）。

        坏行不猜：解析不了即抛（与装配器 `_load_inode_ledger` 同口径）。
        """
        path = self.ledger_path
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except OSError as exc:
            raise ArtifactError(f"inode 登记账读不了：{path}（{exc}；无登记即拒）") from exc
        by_path: dict[str, dict] = {}
        for lineno, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                rel = rec["relative_path"]
                ident = (int(rec["dev"]), int(rec["ino"]))
            except (ValueError, KeyError, TypeError) as exc:
                raise ArtifactError(
                    f"inode 登记账第 {lineno} 行坏：{path}（{exc}；坏账不猜）") from exc
            if not (isinstance(rel, str) and rel):
                raise ArtifactError(f"inode 登记账第 {lineno} 行缺 relative_path：{path}")
            digest = rec.get("sha256")
            by_path[rel] = {"ident": ident,
                            "sha256": digest if isinstance(digest, str) and digest else None,
                            "event": str(rec.get("event", ""))}
        return by_path

    def _append_row(self, rel: str, st: os.stat_result, digest: str, event: str) -> None:
        """追加一行登记（append-only，flock 串行；写不进即抛＝无登记不许读）。"""
        row = {"relative_path": rel, "dev": int(st.st_dev), "ino": int(st.st_ino),
               "sha256": digest, "event": event}
        line = json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
        path = self.ledger_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                try:
                    fh.write(line)
                    fh.flush()
                finally:
                    fcntl.flock(fh, fcntl.LOCK_UN)
        except OSError as exc:
            raise ArtifactError(
                f"inode 登记写不进账本 {path}（{exc}；CTX-16：无登记即拒）") from exc

    # ---- 写 ----
    def put(self, obj) -> str:
        """规范形入物件库，返回 sha16 摘要；落盘即登记（批 2B 契约一）。"""
        body = canonical_json(obj)
        digest = sha16(body)
        path = self.root / f"{digest}.json"
        data = body.encode("utf-8")
        if path.exists():
            current = path.read_bytes()
            if current != data:
                # 内容寻址：文件名就是内容摘要。同名不同内容＝库里已经是别的东西。
                raise ArtifactError(f"同名物件内容不符：{digest}（CTX-16：库已损坏或物件被换过，拒写）")
            self._ensure_registered(path.name, path, data)
            return digest
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, path)          # 原子落盘：读者永不见半个物件
        finally:
            tmp.unlink(missing_ok=True)
        self._append_row(path.name, path.stat(), hashlib.sha256(data).hexdigest(), "register")
        return digest

    def _ensure_registered(self, rel: str, path: Path, data: bytes) -> None:
        """`put` 撞上已存在的同内容物件：登记面缺／旧则补，登记面打架即拒。

        合法再生（temp+os.replace 同内容）走 `event:"reinode"`（与装配器同口径）；
        登记摘要与现况不符＝这条路径下已经被换过别的东西，拒写不洗白。
        """
        st = path.stat()
        ident = (int(st.st_dev), int(st.st_ino))
        digest = hashlib.sha256(data).hexdigest()
        row = self._load_ledger().get(rel)
        if row is None:
            self._append_row(rel, st, digest, "register")
            return
        if row["ident"] == ident and row["sha256"] == digest:
            return
        if row["sha256"] is None and row["ident"] == ident:
            self._append_row(rel, st, digest, "register")     # 旧行缺摘要：补记现况
            return
        if row["sha256"] == digest:
            self._append_row(rel, st, digest, "reinode")      # 换 inode 内容未变：合法再生
            return
        raise ArtifactError(
            f"物件登记摘要与现况不符：{rel}（登记 {row['sha256'] or '未记'}／"
            f"现为 {digest}；CTX-16：换过文件，拒写）")

    # ---- 读 ----
    def get(self, digest: str, meta: dict | None = None):
        """取件：内容寻址重算＋(dev, ino, sha256) 对登记（批 2B 契约二）。

        `meta` 可传一个 dict：返回时写上 `{"legacy": True/False}`——未登记老物件
        补登记那一次为真（契约要求的「返回体标记」；不改动返回的 obj 本身，
        否则内容寻址会被污染）。
        """
        path = self.root / f"{digest}.json"
        if not path.exists():
            raise ArtifactError(f"物件不存在：{digest}")
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise ArtifactError(f"物件读不了：{digest}（{exc}）") from exc
        try:
            obj = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ArtifactError(f"物件不是 JSON：{digest}（{exc}）") from exc
        if sha16(canonical_json(obj)) != digest:
            raise ArtifactError(f"物件哈希不符：{digest}")
        self._check_registration(path.name, path, data, meta)
        return obj

    def _check_registration(self, rel: str, path: Path, data: bytes,
                            meta: dict | None = None) -> None:
        """(dev, ino) 与内容摘要三项须与登记一致；未登记的老物件补登记一次。"""
        st = path.stat()
        ident = (int(st.st_dev), int(st.st_ino))
        digest = hashlib.sha256(data).hexdigest()
        row = self._load_ledger().get(rel)
        self.last_legacy = False
        if row is None:
            # 未登记老物件（批 2B 之前落的盘）：补登记一次；此后同路径不再有豁免。
            self._append_row(rel, st, digest, "legacy")
            self.last_legacy = True
            self.legacy_hits.append(rel)
            if meta is not None:
                meta["legacy"] = True
            return
        if meta is not None:
            meta["legacy"] = False
        if row["sha256"] is None:
            raise ArtifactError(
                f"物件登记行缺 sha256，不可确认：{rel}（CTX-16：无摘要即拒）")
        if row["ident"] != ident:
            raise ArtifactError(
                f"物件 inode 与登记不符：{rel}（登记 (dev,ino)={row['ident']}，现为 {ident}；"
                f"CTX-16：换过文件即拒）")
        if row["sha256"] != digest:
            raise ArtifactError(
                f"物件内容摘要与登记不符：{rel}（登记 {row['sha256']}，现为 {digest}；CTX-16）")
