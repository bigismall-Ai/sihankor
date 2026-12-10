"""pathreg —— 仓根发现与逻辑路径键解析的纯基础库（P3 试做）。

职责（照 P3-dehardcode-design.md §1.1）：只做「根＋逻辑键」——
读路径源件（keys 表）、按 ``SIH_<KEY>`` 覆盖、路径规范化与包含检查、
缺件／冲突失败关闭。**不判政策、不写账、不调模型、不建软链。**

根解析（marker 组合／显式 > 环境 > cwd/module／失败关闭）的**单一事实源**是
root 设备（入口锚只在引导件）（R77.1-1）；本库不另存
一套 marker，也不做第二套根判别——只解析登记表里的逻辑键。

失败关闭（一律抛 :class:`PathregError`，不回退猜）：
    * 键未在路径源件登记；
    * 键 ``status=blocked``；
    * ``on_missing=fail`` 的键目标不存在；
    * 环境覆盖含 ``..``／NUL／反斜杠，或相对仓外而 ``allow_external=false``。
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path, PurePosixPath

__all__ = [
    "PathregError",
    "Registry",
    "registry",
    "EXCEPTION_KINDS",
    "LEGACY_NAME_KEYS",
]

REGISTRY_REL = PurePosixPath("core") / "paths.toml"

#: 例外表类别闭集（与 core/paths.toml 的 [[declared_exception]] 一致）。
#: glob＝通配式；absolute＝绝对路径／家目录；external＝仓外 .sih／.sia；
#: non_path＝非路径值（环境变量名／裸文件名）；model_blob＝模型 blob 位（归属待裁）。
EXCEPTION_KINDS = frozenset({"glob", "absolute", "external", "non_path", "model_blob"})
EXCEPTION_KEYS = ("pattern", "kind", "reason", "owner")

#: 老名对照表（``[[legacy_name]]``）行字段闭集：d1d9a32f 起（R332）。
#: old＝搬家前那把键的旧 current（仓根相对串）；key＝现表里的键 id。
LEGACY_NAME_KEYS = ("old", "key")


class PathregError(Exception):
    """失败关闭解析错误（键缺失／缺件／冲突／越界）。"""

    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


class Registry:
    """路径源件（keys 表）的只读解析句柄（按逻辑键取路径）。"""

    def __init__(self, root: str | Path, registry_path: str | Path | None = None) -> None:
        self.root = Path(root).resolve()
        # registry_path 只给「沙箱根复用真注册表」用（R77.1-3：沙箱根也经 Registry 取）；
        # 缺省仍是 <root>/core/paths.toml，生产取路径不受影响。
        self.registry_path = (Path(registry_path).resolve() if registry_path is not None
                              else self.root / REGISTRY_REL)
        if not self.registry_path.is_file():
            raise PathregError(
                "registry_missing",
                f"逻辑路径源不存在：{self.registry_path}",
            )
        try:
            doc = tomllib.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise PathregError("registry_read", f"逻辑路径源读取失败：{exc}") from exc
        rows = doc.get("paths")
        if not isinstance(rows, list) or not rows:
            raise PathregError("registry_read", "逻辑路径源无 [[paths]] 行")
        self._rows = {str(row["id"]): row for row in rows if isinstance(row, dict) and "id" in row}
        self._exceptions = self._read_exceptions(doc)
        self._legacy_names = self._read_legacy_names(doc)

    @staticmethod
    def _read_exceptions(doc: dict) -> dict[str, dict]:
        """读例外表（``[[declared_exception]]``）：声明了但不作位置键的串。

        例外表是「声明面」不是「解析面」：串在表内即被声明为**不作位置键**
        （通配式／绝对路径／仓外段／非路径值／模型 blob），读它不查件、不解析。
        缺必需键、类别不在闭集内 → 失败关闭（表坏即红，不猜）。
        """
        raw = doc.get("declared_exception", [])
        if raw is None:
            raw = []
        if not isinstance(raw, list):
            raise PathregError("registry_read", "例外表 [[declared_exception]] 必须是数组")
        out: dict[str, dict] = {}
        for row in raw:
            if not isinstance(row, dict):
                raise PathregError("registry_read", "例外表行必须是表")
            missing = [key for key in EXCEPTION_KEYS if not str(row.get(key) or "").strip()]
            if missing:
                raise PathregError(
                    "registry_read",
                    f"例外表行缺必需键 {missing}：{row.get('pattern', '')!r}",
                )
            kind = str(row["kind"]).strip()
            if kind not in EXCEPTION_KINDS:
                raise PathregError(
                    "registry_read",
                    f"例外表类别不在闭集内：{kind!r}（闭集＝{sorted(EXCEPTION_KINDS)}）",
                )
            pattern = str(row["pattern"]).strip()
            if pattern in out:
                raise PathregError(
                    "registry_read",
                    f"例外表 pattern 重复：{pattern!r}（同串两条＝后一条悄悄盖掉前一条，"
                    f"失败关闭）",
                )
            out[pattern] = row
        return out

    def _read_legacy_names(self, doc: dict) -> dict[str, str]:
        """读老名对照表（``[[legacy_name]]``）：旧 current 串 → 现键 id（R332）。

        表只作**解析别名**：老位串今天在盘上可以没有残留，命中即按现键解析
        （老位 → 现位），不加存在性检查。表缺这一段时返回空字典，解析行为与
        未加本段之前逐字相同。

        装载期五闸（一律 ``registry_read`` 失败关闭）：
            ① ``old`` 重复（同串两条＝后一条悄悄盖掉前一条）；
            ② ``old`` 等于任何一把键的 ``current``（整仓根键 ``.`` 不算）；
            ③ ``key`` 指不到任何一把键；
            ④ ``old`` 不是规范的仓根相对串（空串／绝对路径／``..``／反斜杠）；
            ⑤ 块缺字段或多出未知字段。
        """
        raw = doc.get("legacy_name", [])
        if raw is None:
            raw = []
        if not isinstance(raw, list):
            raise PathregError("registry_read", "老名对照表 [[legacy_name]] 必须是数组")
        currents: set[PurePosixPath] = set()
        for row in self._rows.values():
            current = PurePosixPath(str(row.get("current") or "."))
            if current != PurePosixPath("."):
                currents.add(current)
        out: dict[str, str] = {}
        for row in raw:
            if not isinstance(row, dict):
                raise PathregError("registry_read", "老名对照表行必须是表")
            unknown = sorted(set(row) - set(LEGACY_NAME_KEYS))
            if unknown:
                raise PathregError(
                    "registry_read",
                    f"老名对照表行含未知字段 {unknown}：{row!r}（字段闭集＝{list(LEGACY_NAME_KEYS)}）",
                )
            missing = [key for key in LEGACY_NAME_KEYS if not str(row.get(key) or "").strip()]
            if missing:
                raise PathregError(
                    "registry_read",
                    f"老名对照表行缺必需字段 {missing}：{row!r}",
                )
            old = str(row["old"]).strip()
            key = str(row["key"]).strip()
            posix = PurePosixPath(old)
            if (
                not old
                or posix.is_absolute()
                or posix == PurePosixPath(".")
                or "\\" in old
                or "\x00" in old
                or ".." in posix.parts
                or posix.as_posix() != old
            ):
                raise PathregError(
                    "registry_read",
                    f"老名对照表 old 不是规范的仓根相对串：{old!r}",
                )
            if old in out:
                raise PathregError(
                    "registry_read",
                    f"老名对照表 old 重复：{old!r}（同串两条＝后一条悄悄盖掉前一条，失败关闭）",
                )
            if posix in currents:
                raise PathregError(
                    "registry_read",
                    f"老名对照表 old 撞现名：{old!r} 已是某把键的 current（别名会顶掉活键，失败关闭）",
                )
            if key not in self._rows:
                raise PathregError(
                    "registry_read",
                    f"老名对照表 key 指不到任何一把键：{key!r}（old＝{old!r}）",
                )
            out[old] = key
        return out

    # ---- 内部 ----
    def _row(self, key: str) -> dict:
        try:
            return self._rows[key]
        except KeyError as exc:
            raise PathregError("unknown_key", f"未登记逻辑键 {key!r}（路径源件无此 id）") from exc

    @staticmethod
    def _env_name(row: dict) -> str:
        """环境覆盖名：**只认登记的 ``env`` 栏**——没登记就没有环境变量名。

        不再由键名派生隐式缺省名 ``SIH_<键名>``（R96.1⑥）：环境变量是**登记面**，
        不是键名的机械投影；没登记 ``env`` 栏的键**不许读环境变量**（否则用户
        自己的 zshrc 就能把库位悄悄挪走——环境要走总台调度，不绑个人配置）。
        登记了 ``env`` 栏的键照旧认覆盖（211 键本批不动，等账本开关设计一并裁）。
        """
        return str(row.get("env") or "").strip()

    def _base_dir(self, row: dict) -> Path:
        # 进程内锚一律落回本 Registry 的仓根：repo/cwd/config 三基同根。
        return self.root

    @staticmethod
    def _validate_parts(parts: tuple) -> None:
        for part in parts:
            text = str(part)
            if not text or text in (".", "..") or "/" in text or "\\" in text or "\x00" in text:
                raise PathregError("invalid_input", f"非法路径片段 {text!r}")

    def _resolve(self, row: dict) -> Path:
        if row.get("status") == "blocked":
            raise PathregError(
                "blocked_key",
                f"逻辑键 {row.get('id')} 状态 blocked：{row.get('notes', '')}",
            )
        raw_env = os.environ.get(self._env_name(row)) if self._env_name(row) else None
        if raw_env is not None and str(raw_env).strip():
            value = str(raw_env).strip()
            if "\x00" in value or "\\" in value:
                raise PathregError("invalid_input", f"{self._env_name(row)} 含 NUL 或反斜杠")
            if ".." in PurePosixPath(value).parts:
                raise PathregError("invalid_input", f"{self._env_name(row)} 含 '..'")
            path = Path(value)
            if not path.is_absolute():
                path = self._base_dir(row) / path
            path = path.resolve()
            if not row.get("allow_external"):
                try:
                    path.relative_to(self.root)
                except ValueError as exc:
                    raise PathregError(
                        "outside_root",
                        f"{self._env_name(row)} 越出仓根：{path}",
                    ) from exc
            return path
        rel = str(row.get("current") or "")
        base = self._base_dir(row)
        return base.resolve() if rel in ("", ".") else (base / rel).resolve()

    # ---- 公开 API ----
    def get(self, key: str) -> Path:
        """取逻辑键的当前绝对路径；``on_missing=fail`` 的键缺件即红。"""
        row = self._row(key)
        path = self._resolve(row)
        if row.get("on_missing") == "fail" and not path.exists():
            raise PathregError(
                "missing_path",
                f"逻辑键 {key} 缺件：{path}（声明位 {row.get('evidence', '')}）",
            )
        return path

    def require(self, key: str) -> Path:
        """同 :meth:`get`（缺即红，错误消息带键与声明位）。"""
        return self.get(key)

    def optional(self, key: str) -> Path | None:
        """取逻辑键路径；缺件返回 ``None``（用于 ``on_missing=empty`` 的缓存类）。"""
        path = self._resolve(self._row(key))
        return path if path.exists() else None

    def path(self, key: str) -> Path:
        """只解析不查件（构建／诊断用；取件一律走 :meth:`get`／:meth:`require`）。

        **用法边界（R90.2②）**——``path()``／``resolve_declared()`` 只许两种用法：

        (a) **写入目标**：先取位、再在取到的位下建目录写件（目标此刻可以不存在）；
        (b) **调用方契约本身就是「缺件如实报缺」**：调用方自己拿存在性判断做
            分支（缺件即当「没有」处理，不崩栈、不当红）。

        **读必需件不许走这里**——读取必需件仍走 ``get()``／``join()``（键上的
        ``on_missing=fail`` 照旧生效）；用 ``path()`` 绕开它＝把「缺件即红」的
        判据偷换成「缺件也不管」。

        沙箱树的拼法（R77.1-3）：先 ``paths().path(key)`` 拿目标位，再建目录／写件。
        """
        return self._resolve(self._row(key))

    def join(self, key: str, *parts: str) -> Path:
        """目录键 + 相对名组合成绝对路径（文件级不单建键，见设计 §2.3）。"""
        self._validate_parts(parts)
        return self.get(key).joinpath(*parts)

    def rel(self, key: str, *parts: str) -> str:
        """目录键 + 相对名组合成**仓根相对 POSIX 串**（供 git 等需要相对名的面）。"""
        self._validate_parts(parts)
        current = PurePosixPath(str(self._row(key).get("current") or "."))
        joined = current.joinpath(*parts) if parts else current
        return joined.as_posix()

    def resolve_declared(self, rel: str) -> Path:
        """把**法源件／注册表里登记的仓根相对串**按键解析（更正二口径）。

        命中规则（R332 起）：①等于某文件键的 ``current``；②老名对照表里 ``old``
        全等，或 ``old`` 作目录前缀带余段（取最长）；③落在某目录键的 ``current``
        之下（取最长前缀）。老名与现名同池比「最长」：活键 ``current`` 更长时按活键
        （老名是兜底别名，不许顶掉还活着的现名）。命中后用该键解析（环境变量覆盖、
        布局切换、封存状态都跟着键走；封存键走 ``blocked_key``，不兜底成字面路径）。
        并列 → ``declared_ambiguous`` 失败关闭，消息列出并列键（先指明键再消费）。
        对不上任何键 → ``declared_unregistered`` 失败关闭。

        语义：**只解析不查件**（同 :meth:`path`）——目标可能尚未落盘；调用方自己
        做存在性判断。这样文件键 ``on_missing=fail`` 不会在这里抢先抛错，调用方
        能拿到「不存在」这个结果。
        """
        text = str(rel).strip()
        posix = PurePosixPath(text)
        if not text or posix.is_absolute() or "\\" in text or ".." in posix.parts:
            raise PathregError("invalid_input", f"非法仓根相对串 {rel!r}")
        # ② 老名（R332：全等优先，其次老名作目录前缀带余段，多个命中取最长）。
        # ③ 目录键最长前缀（现行规则）与老名同池比「最长」：活键现名（current）比
        #    老名更长时按活键——别名是兜底，不许顶掉还活着的现名（实锤：老名
        #    rust/sihankor-core 是 cache_cargo 现名 rust/sihankor-core/target 的前缀）。
        legacy = self._legacy_names
        best_size = -1
        best: list[tuple[str, str]] = []
        legacy_size = -1
        legacy_best: list[tuple[str, str]] = []
        if legacy:
            exact_key = legacy.get(text)
            if exact_key is not None:
                return self.path(exact_key)
            for old, key in legacy.items():
                old_posix = PurePosixPath(old)
                if old_posix in posix.parents:
                    remainder = "/".join(posix.parts[len(old_posix.parts):])
                    size = len(old_posix.parts)
                    if size > legacy_size:
                        legacy_size, legacy_best = size, [(key, remainder)]
                    elif size == legacy_size:
                        legacy_best.append((key, remainder))
        for key, row in self._rows.items():
            current = PurePosixPath(str(row.get("current") or "."))
            if current == PurePosixPath("."):
                continue  # 整仓根键不参与逐件对号
            kind = str(row.get("kind") or "directory")
            if kind == "file":
                if posix == current:
                    return self.path(key)
                continue
            if posix == current or current in posix.parents:
                remainder = "/".join(posix.parts[len(current.parts):])
                size = len(current.parts)
                if size > best_size:
                    best_size, best = size, [(key, remainder)]
                elif size == best_size:
                    best.append((key, remainder))
        if legacy_best and not best:
            return self._resolve_best(rel, legacy_best)
        if legacy_best and legacy_size > best_size:
            return self._resolve_best(rel, legacy_best)
        if not best:
            if legacy_best:
                return self._resolve_best(rel, legacy_best)
            raise PathregError(
                "declared_unregistered",
                f"登记的仓根相对串 {rel!r} 对不上任何逻辑键（先加键再消费）",
            )
        return self._resolve_best(rel, best)

    def _resolve_best(self, rel: str, best: list[tuple[str, str]]) -> Path:
        """多个命中同长度并列 → ``declared_ambiguous``；唯一命中按键解析。"""
        if len(best) > 1:
            raise PathregError(
                "declared_ambiguous",
                f"登记的仓根相对串 {rel!r} 命中并列键 {sorted(k for k, _ in best)}；先指明键",
                keys=sorted(k for k, _ in best),
            )
        key, remainder = best[0]
        base = self.path(key)
        return base.joinpath(*remainder.split("/")) if remainder else base

    # ---- 例外表（声明面） ----
    def exceptions(self) -> dict[str, dict]:
        """例外表全量（pattern → 行），只读副本。"""
        return dict(self._exceptions)

    def is_exception(self, rel: str) -> bool:
        """该串是否被声明为「不作位置键」（例外表命中即真）。

        归一：尾斜杠先去（`generated/` → `generated`），与键解析同口径。
        """
        return self._normalize(rel) in self._exceptions

    def exception_of(self, rel: str) -> dict | None:
        """取该串的例外行（未声明则 ``None``）；尾斜杠先归一。"""
        return self._exceptions.get(self._normalize(rel))

    @staticmethod
    def _normalize(rel: str) -> str:
        text = str(rel).strip()
        if len(text) > 1 and text.endswith("/"):
            text = text.rstrip("/")
        return text

    def resolve_rel(self, rel: str) -> Path:
        """把一条**仓根相对 POSIX 串**（如注册表 ``path`` 列）解析成绝对路径。

        不认绝对路径、``..``、反斜杠；解析后必须留在仓根内（失败关闭）。
        """
        text = str(rel)
        posix = PurePosixPath(text)
        if posix.is_absolute() or "\\" in text or ".." in posix.parts:
            raise PathregError("invalid_input", f"非法仓根相对串 {text!r}")
        target = (self.root / Path(*posix.parts)).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise PathregError("outside_root", f"仓根相对串越出仓根：{target}") from exc
        return target


def registry(root: str | Path) -> Registry:
    """便捷构造：``registry(root)`` 等价 ``Registry(root)``。"""
    return Registry(root)
