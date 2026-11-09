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

批 66：所有留档过 blobstore（基础设施）
--------------------------------------
`put(obj)` 的规范 JSON 字节先落 `BlobStore`（库在 `<root>/.blobs/`），块键＝
sha16(规范 JSON)，再把同一份字节镜像到老的 `<root>/<sha16>.json` 并登记 inode。
镜像只为兼容批 2B 的老读法／旧目录工具（原文件永不由本层删除）；真实来源是
blobstore。`get(ref)` 先读 blobstore，带 `.json` 的旧文件仍在时再核对镜像与
inode 登记——字节不符或 inode 被换即拒（老负例照旧红）。blobstore 无此块时
**只回退读老路径**，两处都没有即 `ArtifactError`（失败关闭，不返回空物件）。
`migrate()` 把老 `*.json` 灌进 blobstore、原文件保留，返回条目增长账。
对外引用形仍是 `artifact:<sha16>.json`／裸 sha16，账本旧引用一律可解析。
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path

from . import blobstore
from .canon import canonical_json, sha16

BLOB_DIR = ".blobs"
ARTIFACT_PREFIX = "artifact:"
ARTIFACT_SUFFIX = ".json"

# 库根下的 inode 登记账（append-only）。名字与法源侧 `context_assembler.INODE_LEDGER`
# 逐字相同：同一个库根，两侧读写同一本账（字段名也照它）。
INODE_LEDGER = ".inode.ndjson"


class ArtifactError(Exception):
    pass


class Artifacts:
    def __init__(self, root: Path, blob_root: Path | None = None):
        self.root = Path(root)
        # 批 66：基础设施库（每会话一个，落在物件库根下的 .blobs/）。
        self._blob_root = Path(blob_root) if blob_root is not None else self.root / BLOB_DIR
        self._blobs: blobstore.BlobStore | None = None
        # 最近一次 get 走了「未登记老物件补登记」这条路的留痕（批 2B）。
        self.last_legacy = False
        # 本实例上所有 legacy 补登记的 relative_path（append-only，内存面）。
        self.legacy_hits: list[str] = []

    # ---- blobstore 接入（批 66）----
    @property
    def blobs(self) -> blobstore.BlobStore:
        """本物件库的 blobstore；首次访问才开 SQLite（旧只读库不白付建库钱）。"""
        if self._blobs is None:
            self._blobs = blobstore.BlobStore(self._blob_root)
        return self._blobs

    @property
    def store(self) -> blobstore.BlobStore:
        """`blobs` 的别名，给人／测试一眼看出「留档过它」。"""
        return self.blobs

    def close(self) -> None:
        if self._blobs is not None:
            self._blobs.close()
            self._blobs = None

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 — 解释器收尾／临时目录已删时不吵
            pass

    @staticmethod
    def _digest_of(ref) -> str:
        """`artifact:<sha16>.json`／`<sha16>.json`／裸 sha16 → sha16；形状不合即拒。"""
        raw = str(ref or "").strip()
        if raw.startswith(ARTIFACT_PREFIX):
            raw = raw[len(ARTIFACT_PREFIX):]
        if raw.endswith(ARTIFACT_SUFFIX):
            raw = raw[:-len(ARTIFACT_SUFFIX)]
        if len(raw) != 16 or any(ch not in "0123456789abcdef" for ch in raw.lower()):
            raise ArtifactError(f"物件引用形状不合：{ref!r}（要 artifact:<16 位十六进制>.json）")
        return raw.lower()

    @staticmethod
    def ref(digest: str) -> str:
        """规范外引形；账本与指针卡一律用这个形。"""
        return f"{ARTIFACT_PREFIX}{digest}{ARTIFACT_SUFFIX}"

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
        """规范形先入 blobstore，再镜像老路径；返回 sha16 摘要（批 66／批 2B）。

        单一写径：任何 artifact 写入都必须先过 `blobstore.put`。镜像文件只为兼容
        老目录读法，真实来源是 blobstore；原文件不会被本层删除。
        """
        body = canonical_json(obj)
        digest = sha16(body)
        path = self.root / f"{digest}.json"
        data = body.encode("utf-8")
        # 老镜像若已被换成别的内容，先拒（不要在拒写前把新块塞进 blobstore）。
        if path.exists():
            current = path.read_bytes()
            if current != data:
                raise ArtifactError(f"同名物件内容不符：{digest}（CTX-16：库已损坏或物件被换过，拒写）")
        # BLOB-05：artifact 写入 ⇒ 必过 blobstore。同内容重复 put 是幂等命中。
        rec = self.blobs.put(data, kind="artifact")
        if rec["sha16"] != digest:  # 理论不可达：同一规范字节同一 sha16
            raise ArtifactError(f"blobstore 返回的键不符：{digest} ≠ {rec['sha16']}")
        if path.exists():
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
        """取件：先读 blobstore，老路径仍可回退；内容寻址重算＋inode 对登记。

        批 66：新物件真实来源是 blobstore。老 `*.json` 目录文件还在时照批 2B
        核对镜像字节与 `(dev, ino, sha256)` 登记（篡改／换 inode 仍红）；只有
        老文件、blobstore 无此块时走回退读老路径（未登记则补登记一次）。
        `meta` 返回时写 `{"legacy": True/False}`，不改动返回的 obj 本身。
        """
        digest = self._digest_of(digest)
        path = self.root / f"{digest}{ARTIFACT_SUFFIX}"
        from_blob = self.blobs.has(digest)
        data: bytes | None = None
        if from_blob:
            try:
                data = self.blobs.get(digest)
            except blobstore.BlobStoreError as exc:
                raise ArtifactError(f"blobstore 取块失败：{digest}（{exc}；失败关闭）") from exc
        if path.exists():
            try:
                mirror = path.read_bytes()
            except OSError as exc:
                raise ArtifactError(f"物件读不了：{digest}（{exc}）") from exc
            if data is not None and mirror != data:
                raise ArtifactError(
                    f"老镜像与 blobstore 块不符：{digest}（镜像被换过，拒读）")
            data = mirror if data is None else data
        elif data is not None:
            # 已登记的 artifact 镜像被删＝留档面被拆了一块，失败关闭（老负例照旧红）。
            # 未经本层登记、只直接灌进 blobstore 的块仍可按块读（无镜像承诺）。
            if self._load_ledger().get(f"{digest}{ARTIFACT_SUFFIX}") is not None:
                raise ArtifactError(
                    f"物件镜像缺失：{digest}{ARTIFACT_SUFFIX}（blobstore 有块但登记面已承诺镜像，拒读）")
        if data is None:
            raise ArtifactError(f"物件不存在：{digest}（blobstore 无块，老路径也无文件）")
        try:
            obj = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ArtifactError(f"物件不是 JSON：{digest}（{exc}）") from exc
        if sha16(canonical_json(obj)) != digest:
            raise ArtifactError(f"物件哈希不符：{digest}")
        if path.exists():
            self._check_registration(path.name, path, data, meta)
        elif meta is not None:
            meta["legacy"] = False
        return obj

    # ---- 迁移（批 66）----
    def migrate(self) -> dict:
        """把老 `<root>/*.json` 灌进 blobstore；原文件保留不删（可重复跑）。

        只收规范形且文件名与内容摘要对得上的文件；坏件记进 `bad`，不静默算迁移。
        返回 `{scanned, migrated, already, bad, entries_before, entries_after}`。
        """
        before = self.blobs.stats()["entries"]
        scanned = migrated = already = 0
        bad: list[dict] = []
        if not self.root.is_dir():
            return {"scanned": 0, "migrated": 0, "already": 0, "bad": [],
                    "entries_before": before, "entries_after": before}
        for path in sorted(self.root.glob(f"*{ARTIFACT_SUFFIX}")):
            if not path.is_file():
                continue
            scanned += 1
            digest = path.stem
            try:
                data = path.read_bytes()
                obj = json.loads(data.decode("utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                bad.append({"path": path.name, "reason": f"读不了或不是 JSON：{exc}"})
                continue
            body = canonical_json(obj)
            if sha16(body) != digest:
                bad.append({"path": path.name, "reason": "文件名与内容摘要不符"})
                continue
            blob = body.encode("utf-8")
            if data != blob:
                bad.append({"path": path.name, "reason": "老文件不是规范形"})
                continue
            existed = self.blobs.has(digest)
            self.blobs.put(blob, kind="artifact")
            # 迁移即登记：老文件保留，登记账与新写同口径（不再补 legacy）。
            try:
                self._ensure_registered(path.name, path, data)
            except ArtifactError as exc:
                bad.append({"path": path.name, "reason": f"inode 登记失败：{exc}"})
                continue
            if existed:
                already += 1
            else:
                migrated += 1
        return {"scanned": scanned, "migrated": migrated, "already": already,
                "bad": bad, "entries_before": before,
                "entries_after": self.blobs.stats()["entries"]}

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
