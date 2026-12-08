"""py/boot.py —— 唯一 bootstrap：找仓根、取逻辑路径句柄、按名找命令。

设计口径（P3-dehardcode-design.md §1.3）：
    * :func:`repo_root` —— 迭代 ``.parents`` 不取下标，用完整 marker 组合判根；
    * :func:`paths` —— 返回 :class:`pathreg.Registry` 句柄（逻辑键取路径的唯一通道）；
    * :func:`sihtool` —— 读 ``core/law/cli-registry.toml``，按名字给出命令路径与解释器。

本件还集中登记了几个「文件名常量」（``FEEDBACK_QUEUE`` 等）：它们是仓内逻辑位置
的**相对名**，不是可分布在各工具里的字面量——各工具只经本件引用，避免把
``.ndjson`` 末段散落在多处而再生硬编码。本件不是 CLI（无 ``__main__``），不上册。
"""
from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

MARKERS = ("core/law/cli-registry.toml", "py/sih.py", "lean-toolchain")

# 逻辑相对名（唯一字面量落点；消费者只引用常量）
FEEDBACK_QUEUE = "feedback-queue.ndjson"
FEEDBACK_LEDGER = "feedback.ndjson"
GATE_LEDGER = "gate-ledger.ndjson"
SELFTEST_LEDGER = "ledger.ndjson"


def repo_root(start=None) -> Path:
    """从 ``start``（缺省本模块位置）向上找完整 marker 根的仓根。"""
    here = Path(start).resolve() if start is not None else Path(__file__).resolve()
    base = here if here.is_dir() else here.parent
    for cand in (base, *base.parents):
        if all((cand / marker).is_file() for marker in MARKERS):
            return cand
    raise SystemExit(f"root_not_found：从 {base} 向上无完整 marker 组合")


def _pathreg(root: Path):
    src = root / "toolkit" / "shared" / "pathreg" / "src"
    entry = str(src)
    if entry not in sys.path:
        sys.path.insert(0, entry)
    import pathreg  # noqa: PLC0415  延迟导入：先有根，才知共享库落位
    return pathreg


def paths(root=None):
    """逻辑路径句柄：``paths().get("core_law")``／``.join``／``.rel``。"""
    repo = Path(root).resolve() if root is not None else repo_root()
    return _pathreg(repo).Registry(repo)


@dataclass(frozen=True)
class ToolHandle:
    """注册表一行命令的句柄（名字→路径＋解释器，测试/脚本按名取）。"""

    name: str
    rel: str
    path: Path
    interpreter: str
    invocation: str = "script"


def sihtool(name: str, root=None) -> ToolHandle:
    """按名字从 CLI 注册表现取命令句柄；未登记即红，不回退猜测。"""
    repo = Path(root).resolve() if root is not None else repo_root()
    registry_path = repo / "core" / "law" / "cli-registry.toml"
    try:
        doc = tomllib.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SystemExit(f"sihtool：注册表读取失败 {registry_path}: {exc}")
    for row in doc.get("cli", []):
        if str(row.get("name")) == name:
            rel = str(row["path"])
            return ToolHandle(name=name, rel=rel, path=repo / rel,
                              interpreter=sys.executable)
    raise SystemExit(f"sihtool：未登记命令 {name!r}（core/law/cli-registry.toml 无此行）")
