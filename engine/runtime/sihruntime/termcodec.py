"""词册无损替换（termcodec）——高频词／中文两字词／代码标识符换成短 id。

为什么不用普通分词：FTS5 的 `unicode61` 把整段中文当一个词、`trigram` 又要求
查询至少 3 个字符，中文两字词（`合同`／`刑法`）在两种分词器下都是零召回。
本件把词表里的词换成稳定 id（通常 2 字节：`00` 标记＋1 字节 varint）：

  · 编码：按最长匹配把词面换成 `0x00 + varint(id)`；普通字节原样保留，
    字面 NUL 写成 `0x00 0x00`。输出**自足帧**＝版本＋表指纹＋表＋编码串
    ——「表随块存」，解压（解码）不依赖外部词表。
  · 解码：逐字节还原原文；表缺失、表摘要不符、版本不符 → **失败关闭**。
  · 反向能力：`expand_terms()` 把 id 换回原词面（检索展示用）。
  · 顺序：本件只做替换；压缩在 blobstore 里做（先替换后压缩，替换后的字节
    更短也更规整，zstd 字典收益更大）。这个顺序写死，不允许两头混。

两个 id 口径：

  · **帧内 id**（`encode(text)` 默认）：只给本文用到的词面编号 1..k，
    1 字节 varint 为主，帧最小；表随帧存。
  · **全局 id**（`encode(text, stable=True)`）：从**规范词汇表**派生——
    正词按 utf-8 字节序排序后取 1 基序位（`id_rule="sorted-v1"`），
    检索标记写作 `t{base36(序位)}`。索引侧与查询侧各自重建必得同一 id；
    旧卷可用 `id_rule="legacy"` 按登记序读。包里多块共享一张表时用
    `encode_shared()`＋`decode_shared()`，表只存一份。

词表输入：`[(canonical, [alias, ...]), ...]`；可从 `load_vocab(path)`
读 JSON／TOML（`[[term]]` 的 `cn`/`aliases`），或 `learn_vocab(texts)` 从语料
自动抽高频中文 2/3/4 字词与代码标识符。
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import tomllib
from collections import Counter
from pathlib import Path

MAGIC = b"TCD1"
VERSION = 1
MARKER = 0x00
CJK_RE = re.compile(r"[\u3400-\u9fff]+")
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
#: id 规则（批 74）：全局 id 只从**规范词汇表**派生，索引侧与查询侧各自重建
#: 也必得同一 id。`sorted-v1`＝正词按 utf-8 字节序排序后从 1 编号。
ID_RULE = "sorted-v1"
_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


class TermCodecError(Exception):
    """编码／解码失败：表缺失、摘要不符、版本不符、id 不在表里。"""


# ---------------------------------------------------------------- 基础
def _sha16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _base36(n: int) -> str:
    """非负整数 → base36（0-9a-z）。id 标记用，宽度由 `marker` 零填充。"""
    n = int(n)
    if n < 0:
        raise TermCodecError(f"id 不能为负：{n}")
    if n == 0:
        return "0"
    out: list[str] = []
    while n:
        n, rem = divmod(n, 36)
        out.append(_B36[rem])
    return "".join(reversed(out))


def _fold_byte(byte: int) -> int:
    """ASCII 大写折叠成小写；其余字节原样（中文 UTF-8 不受影响）。"""
    return byte + 32 if 65 <= byte <= 90 else byte


def _fold_bytes(data: bytes) -> bytes:
    return bytes(_fold_byte(byte) for byte in data)


def canonical_words(vocab) -> list[str]:
    """规范词汇表：正词按大小写折叠去重，再按 utf-8 字节序排序。

    id 只从这份表派生（`t{base36(序位)}`），所以输入词表如何排列都不影响 id；
    大小写变体（`Patch`／`patch`／`PATCH`）折叠到同一个键。代表词取同键下
    utf-8 字节序最小的写法，保证可复现。
    """
    chosen: dict[str, str] = {}
    for canonical, _aliases in normalize_vocab(vocab):
        word = str(canonical)
        if not word:
            continue
        key = word.casefold()
        current = chosen.get(key)
        if current is None or word.encode("utf-8") < current.encode("utf-8"):
            chosen[key] = word
    return sorted(chosen.values(), key=lambda word: word.encode("utf-8"))


def _as_bytes(text) -> bytes:
    if isinstance(text, bytes):
        return text
    if isinstance(text, bytearray):
        return bytes(text)
    if isinstance(text, str):
        return text.encode("utf-8")
    raise TypeError(f"只收 str／bytes，收到 {type(text).__name__}")


def _varint(n: int) -> bytes:
    if n < 0:
        raise TermCodecError(f"id 不能为负：{n}")
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if i >= len(buf):
            raise TermCodecError("编码串截断：varint 未结束")
        byte = buf[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, i
        shift += 7
        if shift > 35:
            raise TermCodecError("编码串损坏：varint 过长")


def _is_ident_byte(chunk: bytes) -> bool:
    """ASCII 标识符字节（字母／数字／下划线）；中文 UTF-8 字节返回 False。"""
    if not chunk:
        return False
    byte = chunk[0]
    return (48 <= byte <= 57 or 65 <= byte <= 90 or 97 <= byte <= 122
            or byte == 95)


# ---------------------------------------------------------------- 词表
def normalize_vocab(vocab) -> list[tuple[str, list[str]]]:
    """把各种写法归一成 `[(canonical, [alias, ...]), ...]`。"""
    if isinstance(vocab, dict):
        return [(str(k), [str(a) for a in (v or [])]) for k, v in vocab.items()]
    out: list[tuple[str, list[str]]] = []
    for item in vocab:
        if isinstance(item, str):
            out.append((item, []))
        elif isinstance(item, (tuple, list)) and item:
            canonical = str(item[0])
            aliases = list(item[1]) if len(item) > 1 and item[1] else []
            out.append((canonical, [str(a) for a in aliases]))
        else:
            raise TermCodecError(f"词表条目不认识：{item!r}")
    return out


def load_vocab(source) -> list[tuple[str, list[str]]]:
    """从对象／JSON／TOML／目录读词表。

    TOML 支持两类写法：`[[term]]`（取 `cn` 或 `id` 作正词，`aliases` 作别名）
    与 `[terms]`／`term = [...]` 映射。目录会递归扫 `*.toml`。
    """
    if isinstance(source, (list, tuple, dict)):
        return normalize_vocab(source)
    path = Path(source)
    if path.is_dir():
        pairs: list[tuple[str, list[str]]] = []
        seen: set[str] = set()
        for file in sorted(path.rglob("*.toml")):
            for canonical, aliases in _load_toml_vocab(file):
                if canonical in seen:
                    continue
                seen.add(canonical)
                pairs.append((canonical, aliases))
        return pairs
    suffix = path.suffix.lower()
    if suffix == ".json":
        return normalize_vocab(json.loads(path.read_text(encoding="utf-8")))
    if suffix == ".toml":
        return _load_toml_vocab(path)
    raise TermCodecError(f"不认识的词表文件：{path}")


def _load_toml_vocab(path: Path) -> list[tuple[str, list[str]]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    pairs: list[tuple[str, list[str]]] = []
    for row in data.get("term", []) or []:
        if not isinstance(row, dict):
            continue
        canonical = row.get("cn") or row.get("term") or row.get("name") or row.get("id")
        if not canonical:
            continue
        aliases = [str(a) for a in (row.get("aliases") or [])]
        ident = row.get("id")
        if ident and ident != canonical:
            aliases.append(str(ident))
        pairs.append((str(canonical), aliases))
    for key, value in (data.get("terms") or {}).items():
        pairs.append((str(key), [str(a) for a in (value or [])]))
    return pairs


def learn_vocab(texts, limit: int = 2000, seeds=(), min_freq: int = 2,
                max_cjk: int = 4) -> list[tuple[str, list[str]]]:
    """从语料抽高频词：中文 2..max_cjk 字词＋代码标识符（≥3 字符）。

    打分＝出现次数 × 替换后省下的字节（原文 utf-8 长度 − 2）；分数相同按
    词面排序，保证可复现。`seeds` 里的词强制排在最前（同分时靠前、id 更小）。
    """
    counts: Counter[str] = Counter()
    for text in texts:
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        for match in CJK_RE.finditer(text):
            run = match.group(0)
            for n in range(2, max_cjk + 1):
                if len(run) < n:
                    break
                for i in range(len(run) - n + 1):
                    counts[run[i:i + n]] += 1
        for match in IDENT_RE.finditer(text):
            counts[match.group(0)] += 1

    seed_list = [str(s) for s in seeds if s]
    seed_set = set(seed_list)
    scored: list[tuple[int, str]] = []
    for surface, freq in counts.items():
        if surface in seed_set or freq < min_freq:
            continue
        raw_len = len(surface.encode("utf-8"))
        if raw_len <= 2:
            continue
        scored.append((freq * (raw_len - 2), surface))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))

    chosen: list[str] = []
    seen = set()
    for surface in seed_list + [s for _, s in scored]:
        if surface in seen:
            continue
        seen.add(surface)
        chosen.append(surface)
        if len(chosen) >= limit:
            break
    return [(surface, []) for surface in chosen]


# ---------------------------------------------------------------- 主件
class TermCodec:
    """一份词表＋一套编码器。编码与查询共用同一实例（全局 id 才一致）。"""

    def __init__(self, vocab, version: int = VERSION, name: str = "terms",
                 id_rule: str = ID_RULE):
        self.version = int(version)
        self.name = str(name)
        self.id_rule = str(id_rule)
        self.entries = normalize_vocab(vocab)
        if self.id_rule == "legacy":
            self._init_legacy()
        elif self.id_rule == ID_RULE:
            self._init_sorted()
        else:
            raise TermCodecError(f"id 规则不认识：{id_rule}")
        # 两套 trie：`_trie` 精确匹配（二进制编码必须无损）；`_trie_fold` 做
        # ASCII 大小写折叠（检索面 mask／tokenize，索引与查询同口径）。
        self._trie = self._build_trie(self._surface_pairs, fold=False)
        self._trie_fold = self._build_trie(self._mask_pairs, fold=True)

    def _init_sorted(self) -> None:
        """规范序编号：id＝规范词汇表里的 1 基序位，别名折叠到正词 id。"""
        self.words = canonical_words(self.entries)
        self._surfaces = list(self.words)
        key_id = {word.casefold(): index + 1
                  for index, word in enumerate(self.words)}
        self._surface_canonical = {index + 1: word
                                   for index, word in enumerate(self.words)}
        # 正词／别名全部登记到同一个规范 id（大小写折叠后作键）。
        self._surface_id: dict[bytes, int] = {}
        ordered = sorted(self.entries,
                         key=lambda item: (item[0].casefold(),
                                           item[0].encode("utf-8")))
        mask_pairs: list[tuple[bytes, int]] = []
        for canonical, aliases in ordered:
            ident = key_id.get(canonical.casefold())
            if ident is None:
                continue
            surfaces = [canonical] + [str(alias) for alias in aliases]
            for surface in surfaces:
                if not surface:
                    continue
                encoded = surface.encode("utf-8")
                self._surface_id.setdefault(_fold_bytes(encoded), ident)
                mask_pairs.append((encoded, ident))
        self._surface_pairs = [(word.encode("utf-8"), index + 1)
                               for index, word in enumerate(self.words)]
        self._mask_pairs = sorted(set(mask_pairs),
                                  key=lambda pair: (pair[0], pair[1]))

    def _init_legacy(self) -> None:
        """旧卷口径（id_rule 缺失）：按登记顺序编号，保持旧索引可读。"""
        self.words = []
        self._surfaces = []
        self._surface_id = {}
        self._surface_canonical = {}
        pairs: list[tuple[bytes, int]] = []
        for canonical, aliases in self.entries:
            for surface in [canonical] + list(aliases):
                if not surface:
                    continue
                encoded = surface.encode("utf-8")
                if encoded in self._surface_id:
                    continue
                ident = len(self._surfaces) + 1
                self._surfaces.append(surface)
                self._surface_id[encoded] = ident
                self._surface_canonical[ident] = canonical
                pairs.append((encoded, ident))
        self._surface_pairs = pairs
        self._mask_pairs = pairs

    # ---- 字节 trie（最长匹配；ASCII 边缘做词边界）----
    @staticmethod
    def _build_trie(pairs, *, fold: bool):
        if not pairs:
            return None
        # 键是字节值（0..255）；0 作终止符（词面本身不可能含 NUL）。
        trie: dict = {}
        for surface, ident in pairs:
            key = _fold_bytes(surface) if fold else surface
            node = trie
            for byte in key:
                node = node.setdefault(byte, {})
            if 0 in node:
                node[0] = min(int(node[0]), int(ident))
            else:
                node[0] = int(ident)
        return trie

    def _match_at(self, raw: bytes, start: int,
                  fold: bool = False) -> tuple[int, int] | None:
        """从 start 找最长词面；返回 (id, end)，没有就 None。"""
        trie = self._trie_fold if fold else self._trie
        if trie is None:
            return None
        node = trie
        i = start
        n = len(raw)
        best: tuple[int, int] | None = None
        while i < n:
            byte = _fold_byte(raw[i]) if fold else raw[i]
            node = node.get(byte)
            if not isinstance(node, dict):   # 撞上终止符（含字面 NUL 的 0）
                break
            i += 1
            ident = node.get(0)
            if ident is not None:
                encoded = self._surfaces[ident - 1].encode("utf-8")
                head_ascii = _is_ident_byte(encoded[:1])
                tail_ascii = _is_ident_byte(encoded[-1:])
                if head_ascii and start > 0 and _is_ident_byte(raw[start - 1:start]):
                    continue
                if tail_ascii and i < n and _is_ident_byte(raw[i:i + 1]):
                    continue
                best = (ident, i)
        return best

    def _matches_at(self, raw: bytes, start: int, fold: bool = False):
        """从 start 起沿 trie 走，产出**所有**词面（含前缀），不跳过长词里的短词。"""
        trie = self._trie_fold if fold else self._trie
        if trie is None:
            return
        node = trie
        i = start
        n = len(raw)
        while i < n:
            byte = _fold_byte(raw[i]) if fold else raw[i]
            node = node.get(byte)
            if not isinstance(node, dict):
                break
            i += 1
            ident = node.get(0)
            if ident is None:
                continue
            encoded = self._surfaces[ident - 1].encode("utf-8")
            head_ascii = _is_ident_byte(encoded[:1])
            tail_ascii = _is_ident_byte(encoded[-1:])
            if head_ascii and start > 0 and _is_ident_byte(raw[start - 1:start]):
                continue
            if tail_ascii and i < n and _is_ident_byte(raw[i:i + 1]):
                continue
            yield ident, i

    # ---- 词表面 ----
    @property
    def surfaces(self) -> list[str]:
        return list(self._surfaces)

    def global_table(self) -> dict[int, str]:
        return dict(enumerate(self._surfaces, start=1))

    def table_map(self) -> dict[int, str]:
        return self.global_table()

    def table_sha16(self, table: dict[int, str] | None = None) -> str:
        return _sha16(self.table_json(table))

    def stable_id(self, surface: str) -> int | None:
        encoded = _as_bytes(surface)
        if self.id_rule != "legacy":
            encoded = _fold_bytes(encoded)
        return self._surface_id.get(encoded)

    def table_json(self, used: dict[int, str] | None = None) -> bytes:
        """表随块存的那张表（canonical JSON utf-8）。`used` 为空＝全表。"""
        if used is None:
            used = self.global_table()
        terms = [
            {"id": int(ident), "surface": used[ident],
             "canonical": self._surface_canonical.get(int(ident), used[ident])}
            for ident in sorted(used)
        ]
        payload = {"v": self.version, "name": self.name, "terms": terms}
        return json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")

    # ---- 编码 ----
    def _encode_with_ids(self, text, remap: dict[int, int] | None = None,
                         used_order: list[int] | None = None) -> bytes:
        """核心编码：trie 最长匹配，词面换 `0x00 + varint(id)`。

        `remap` 为空＝用全局 id；给出时按帧内紧凑 id 输出。
        `used_order` 收集首次出现的全局 id（供建表）。
        """
        raw = _as_bytes(text)
        out = bytearray()
        n = len(raw)
        i = 0
        while i < n:
            match = self._match_at(raw, i)
            if match is None:
                byte = raw[i]
                if byte == MARKER:
                    out += b"\x00\x00"      # 字面 NUL 逃逸
                else:
                    out.append(byte)
                i += 1
                continue
            ident, end = match
            if used_order is not None and ident not in used_order:
                used_order.append(ident)
            out += b"\x00" + _varint(remap[ident] if remap else ident)
            i = end
        return bytes(out)

    def encode_body(self, text, stable: bool = True) -> bytes:
        """只出编码串（不带表）。`stable=True` 用全局 id，跨文档可检索。"""
        if stable:
            return self._encode_with_ids(text)
        used: list[int] = []
        body = self._encode_with_ids(text, used_order=used)
        remap = {gid: i + 1 for i, gid in enumerate(used)}
        return self._encode_with_ids(text, remap=remap)

    def encode(self, text, stable: bool = False) -> bytes:
        """出**自足帧**：版本＋表指纹＋表＋编码串。默认帧内紧凑 id。"""
        used: list[int] = []
        if stable:
            body = self._encode_with_ids(text, used_order=used)
            table = self.table_json({gid: self._surfaces[gid - 1]
                                     for gid in used})
        else:
            # 先按出现顺序收集全局 id，再按紧凑 id 重编一遍（两趟，换最小帧）。
            self._encode_with_ids(text, used_order=used)
            remap = {gid: i + 1 for i, gid in enumerate(used)}
            body = self._encode_with_ids(text, remap=remap)
            table = self.table_json({remap[gid]: self._surfaces[gid - 1]
                                     for gid in used})
        return self._frame(table, body)

    def encode_shared(self, text) -> bytes:
        """包内共享一张表时的编码串（全局 id，无内嵌表）。"""
        return self._encode_with_ids(text)

    def _frame(self, table: bytes, body: bytes) -> bytes:
        return b"".join([
            MAGIC,
            bytes([self.version & 0xFF]),
            _sha16(table).encode("ascii"),
            struct.pack(">I", len(table)),
            table,
            struct.pack(">I", len(body)),
            body,
        ])

    # ---- 解码 ----
    def decode(self, frame) -> str:
        return self.decode_bytes(frame).decode("utf-8")

    def decode_shared(self, body, table) -> str:
        """用外带表解码共享表编码串（包级：表只存一份）。"""
        return self.decode_shared_bytes(body, table).decode("utf-8")

    def decode_shared_bytes(self, body, table) -> bytes:
        if isinstance(table, str):
            table = table.encode("utf-8")
        return self._decode_body(_as_bytes(body), self._parse_table(table))

    def decode_bytes(self, frame) -> bytes:
        data = _as_bytes(frame)
        head = len(MAGIC) + 1 + 16 + 4
        if len(data) < head:
            raise TermCodecError("帧太短：不是 termcodec 帧")
        if data[:len(MAGIC)] != MAGIC:
            raise TermCodecError("魔数不符：不是 termcodec 帧")
        version = data[len(MAGIC)]
        if version != self.version:
            raise TermCodecError(
                f"版本不符：帧 v{version}，编码器 v{self.version}（拒绝解码）")
        table_sha = data[len(MAGIC) + 1:len(MAGIC) + 17].decode("ascii", "replace")
        offset = len(MAGIC) + 17
        table_len = struct.unpack(">I", data[offset:offset + 4])[0]
        offset += 4
        table = data[offset:offset + table_len]
        if len(table) != table_len:
            raise TermCodecError("表截断：拒绝解码")
        if _sha16(table) != table_sha:
            raise TermCodecError("表指纹不符：拒绝解码")
        offset += table_len
        if len(data) < offset + 4:
            raise TermCodecError("帧截断：缺编码串长度")
        body_len = struct.unpack(">I", data[offset:offset + 4])[0]
        offset += 4
        body = data[offset:offset + body_len]
        if len(body) != body_len:
            raise TermCodecError("编码串截断：拒绝解码")
        table_map = self._parse_table(table)
        return self._decode_body(body, table_map)

    def _parse_table(self, table: bytes) -> dict[int, bytes]:
        try:
            payload = json.loads(table.decode("utf-8"))
            if int(payload.get("v", -1)) != self.version:
                raise TermCodecError("表版本不符：拒绝解码")
            terms = payload.get("terms")
            if not isinstance(terms, list):
                raise TermCodecError("表结构损坏：terms 不是列表")
            out: dict[int, bytes] = {}
            for row in terms:
                out[int(row["id"])] = str(row["surface"]).encode("utf-8")
            return out
        except TermCodecError:
            raise
        except Exception as exc:
            raise TermCodecError(f"表结构损坏：{exc}") from exc

    @staticmethod
    def _decode_body(body: bytes, table: dict[int, bytes]) -> bytes:
        out = bytearray()
        i = 0
        while i < len(body):
            byte = body[i]
            if byte != MARKER:
                out.append(byte)
                i += 1
                continue
            if i + 1 >= len(body):
                raise TermCodecError("编码串截断：0x00 后无内容")
            nxt = body[i + 1]
            if nxt == 0:
                out.append(0)
                i += 2
                continue
            ident, after = _read_varint(body, i + 1)
            surface = table.get(ident)
            if surface is None:
                raise TermCodecError(f"id 不在表里：{ident}（表缺失或版本不符）")
            out += surface
            i = after
        return bytes(out)

    # ---- 检索面 ----
    def canonical_id(self, surface: str) -> int | None:
        """词面 → 正词 id（别名／大小写变体折叠到正词；不登记返回 None）。"""
        ident = self.stable_id(surface)
        if ident is None:
            return None
        if self.id_rule != "legacy":
            return ident                      # 规范序 id 本身就是正词 id
        canonical = self._surface_canonical.get(ident)
        if canonical is None:
            return ident
        return self._surface_id.get(canonical.encode("utf-8"), ident)

    def marker(self, ident: int, width: int = 3) -> str:
        """检索标记：`t`＋规范序 id。

        批 74：id 用 base36（`t{base36(index)}`），左侧补 0 到 `width`，保证
        标记 ≥4 字符（trigram 能索引）。旧卷（legacy）沿用十进制零填充，
        让旧索引继续可读。
        """
        if self.id_rule == "legacy":
            return f"t{int(ident):0{width}d}"
        text = _base36(int(ident))
        if len(text) < width:
            text = text.rjust(width, "0")
        return "t" + text

    def mask(self, text, width: int = 3, stats: dict | None = None,
             prefixes: bool = False) -> str:
        """检索面就地替换：命中的词面换成 `t<id>` 标记，**其余字节原样保留**。

        与 `encode()` 的替换范围完全一致（同一 trie、同一最长匹配、同一
        ASCII 词边界），只是把二进制 `0x00+varint` 换成可直接进 FTS 的
        ASCII 标记——建索引与查询必须用同一份词表，两边 mask 结果才能对上。

        `prefixes=True`（建索引侧）：正文换成最长匹配标记串后，**另在半角
        空格后附上该位置所有更短前缀词面的标记**——这样「刑法」这种两字词
        嵌在「刑法修正」里也能被单个两字查询命中。前缀标记放在末尾而不是
        插在原位，保证查询侧按最长匹配 mask 出来的串仍是正文的连续子串。
        `stats` 给了就累计替换次数与节省字节（utf-8 口径）。
        """
        raw = _as_bytes(text)
        out = bytearray()
        extra: list[bytes] = []
        n = len(raw)
        i = 0
        replaced = 0
        saved = 0
        while i < n:
            match = self._match_at(raw, i, fold=True)
            if match is None:
                out.append(raw[i])
                i += 1
                continue
            ident, end = match
            if prefixes:
                longest = end - i
                for sub_ident, sub_end in self._matches_at(raw, i, fold=True):
                    if sub_end - i >= longest:
                        continue
                    folded = (self.canonical_id(self._surfaces[sub_ident - 1])
                              or sub_ident)
                    extra.append(self.marker(folded, width).encode("ascii"))
                    replaced += 1
                    saved -= len(self.marker(folded, width))
            surface = self._surfaces[ident - 1]
            folded = self.canonical_id(surface) or ident
            token = self.marker(folded, width).encode("ascii")
            out += token
            replaced += 1
            saved += (end - i) - len(token)
            i = end
        if extra:
            out += b" " + b" ".join(extra)
        if stats is not None:
            stats["replaced"] = int(stats.get("replaced", 0)) + replaced
            stats["saved_bytes"] = int(stats.get("saved_bytes", 0)) + saved
        return out.decode("utf-8")

    def tokenize(self, text) -> list[str]:
        """把文本里命中的词换成稳定 token（`t<id>`），供 FTS 索引／查询。

        中文两字词在这里变成一个普通 ASCII token，绕开 `trigram` 最少 3 字
        与 `unicode61` 整段中文的限制。
        """
        raw = _as_bytes(text)
        tokens: list[str] = []
        for start in range(len(raw)):
            for ident, _end in self._matches_at(raw, start, fold=True):
                tokens.append(self.marker(ident))
        return tokens

    def search_text(self, text) -> str:
        return " ".join(self.tokenize(text))

    def expand(self, body, table=None) -> bytes:
        """id → 原词面（检索展示用）。表缺失且有 id 标记时失败关闭。"""
        if table is None:
            table = self.global_table()
        table_map = {int(k): _as_bytes(v) for k, v in dict(table).items()}
        return self._decode_body(_as_bytes(body), table_map)

    def expand_text(self, body, table=None) -> str:
        return self.expand(body, table).decode("utf-8")


def expand_terms(text, table) -> str:
    """模块级便捷函数：把编码串里的 id 换回原词面；没好表就抛。"""
    if not isinstance(table, dict):
        raise TermCodecError("expand_terms 需要 id→词面 的表（dict）")
    table_map = {int(k): _as_bytes(v) for k, v in table.items()}
    return TermCodec._decode_body(_as_bytes(text), table_map).decode("utf-8")


def decode_frame(frame, vocab, version: int = VERSION) -> str:
    """用一份词表解自足帧（帧里已带表，词表只用来对齐版本/名字）。"""
    return TermCodec(vocab, version=version).decode(frame)
