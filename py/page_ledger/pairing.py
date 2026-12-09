#!/usr/bin/env python3
"""配对护栏（page_ledger.pairing）——「行写进的库」与「页落进的页根」必须同属一对。

事故由来（2026-12-07T10:22Z）：B 线演练经旧版包装跑真写者，包装 export 的
``SIH_LEDGER_HOME`` 静默覆盖了调用方的副本页根——行写进了副本库、双写页却落进
**生产页根**（290→316，26 页）。库本身看不出任何异常，事后对账也难还原：这是
污染，不是演练。护栏要挡的就是这种「半对」。

判据口径（判据住政策件 ``[page.production]``，本件只求值，零私设常量）：
- 生产对＝（``page.production.page_root``, ``page.production.db_path``）；
- 在判定用的是「是否生产」两个布尔：库是否＝生产库、页根是否＝生产页根；
- **同真同假才放行**（生产↔生产＝本就走生产；副本↔副本＝演练/测试，行为照旧）；
- 一真一假＝错配 ⇒ 拒绝，并把人话原因写清（两个路径都点名）。
- 双写关时**不做配对判定**（行为一字不变——这是本批的硬边界：off 就是旧样子）。

判定发生在**任何行写入之前、任何页落盘之前**（四流写者的落行前入口各调一次），
所以错配不会留下半行半页。

路径同一性：展开 ``~``＋解析符号链接（``Path.resolve``）后按字符串比对——符号链接
指到生产库/生产页根也算生产（这一条同时被包装的演练模式用）。

边界：纯函数、只读政策件文档与文件系统元数据；不建目录、不开库、不落写。
"""
from __future__ import annotations

import os
from pathlib import Path

from .errors import PageLedgerError
from .policy import _page_section


def _identity(path) -> Path:
    """**被检路径**的同一性口径：展开 ~、相对转绝对、解析符号链接（目标可不存在）。

    只用于「调用方给的这个库／页根是哪个物理路径」；生产对本身**不走这里**的下半段
    （``expanduser``）——见 ``_expand_under_declared_home``。
    """
    return Path(path).expanduser().resolve()


def _declared_home(production: dict) -> Path:
    """生产对所属的家（政策件声明；绝不用进程 HOME）。"""
    raw = production.get("home")
    if not isinstance(raw, str) or not raw.strip():
        raise PageLedgerError(
            "配对护栏判据缺口（fail-closed）：[page.production].home 缺键或为空"
            f"：{raw!r}")
    if not Path(raw).is_absolute():
        raise PageLedgerError(
            "配对护栏判据缺口（fail-closed）：[page.production].home 不是绝对路径"
            f"：{raw!r}")
    return Path(raw)


def _expand_under_declared_home(value: str, home: Path, where: str) -> Path:
    """按声明的 home 展开 ``~``；**不读** ``os.environ['HOME']``、不用 ``expanduser()``。"""
    if value == "~":
        expanded = home
    elif value.startswith("~/"):
        expanded = home / value[2:]
    elif value.startswith("~"):
        raise PageLedgerError(
            f"配对护栏判据缺口（fail-closed）：{where} 只认 ~ 与 ~/ 开头：{value!r}")
    else:
        expanded = Path(value)
    if not expanded.is_absolute():
        raise PageLedgerError(
            f"配对护栏判据缺口（fail-closed）：{where} 展开后不是绝对路径：{value!r}")
    return expanded


def production_pair(policy: dict) -> tuple[Path, Path]:
    """从政策件取生产对（页根, 库）；缺段／缺键／坏形即拒（不猜、不兜底）。

    ``policy`` 接受政策件全文（含 ``page`` 键）或 ``[page]`` 段本身（与 policy 件同口径）。
    ``[page.production]`` 由 ``load_policy`` 装载即验，但本函数仍逐键复核——调用方
    可能塞进未经装载的文档（测试与多库场景），护栏不许在这种时候静默放行。
    """
    page = _page_section(policy)
    production = page.get("production")
    if not isinstance(production, dict):
        raise PageLedgerError(
            "配对护栏判据缺口（fail-closed）：政策件缺 [page.production] 段"
            "——生产对没有出处，无从判配对")
    home = _declared_home(production)
    values: list[str] = []
    for key in ("page_root", "db_path"):
        value = production.get(key)
        if not isinstance(value, str) or not value.strip():
            raise PageLedgerError(
                f"配对护栏判据缺口（fail-closed）：[page.production].{key} 缺键或为空"
                f"：{value!r}")
        values.append(value)
    try:
        # 生产对＝按**声明的 home** 展开 → 再解析符号链接（真实文件系统才是对的）。
        root = _expand_under_declared_home(values[0], home,
                                           "[page.production].page_root").resolve()
        db = _expand_under_declared_home(values[1], home,
                                         "[page.production].db_path").resolve()
    except (OSError, RuntimeError) as exc:
        raise PageLedgerError(
            f"配对护栏判据不可解析（fail-closed）：{exc}") from exc
    if root == db:
        raise PageLedgerError(
            f"配对护栏判据坏形（fail-closed）：[page.production] 的页根与库是同一路径：{root}")
    return root, db


def is_production_db(policy: dict, db_path) -> bool:
    """该库是不是生产库（符号链接解析后比对）。"""
    _root, prod_db = production_pair(policy)
    return _identity(db_path) == prod_db


def is_production_root(policy: dict, page_root) -> bool:
    """该页根是不是生产页根（符号链接解析后比对）。"""
    prod_root, _db = production_pair(policy)
    return _identity(page_root) == prod_root


def check_pairing(policy: dict, db_path, page_root, *, double_write: bool) -> tuple[bool, str]:
    """配对判定：返回（放行?, 人话原因）。

    - ``double_write=False``：不做判定，恒放行（双写关＝没有页会落盘，配对无从谈起；
      这一条是本批「off 行为一字不变」的落点）。
    - 两个都生产／两个都不生产：放行（后者由写闸与授权旗照旧管）。
    - 一真一假：拒绝，原因点名两条路径各自是生产还是副本。
    """
    if not double_write:
        return True, "双写关：不做配对判定（行为照旧）"
    prod_root, prod_db = production_pair(policy)
    try:
        db_is_prod = _identity(db_path) == prod_db
        root_is_prod = _identity(page_root) == prod_root
    except (OSError, RuntimeError) as exc:
        return False, f"配对护栏不可判（fail-closed）：路径不可解析：{exc}"
    if db_is_prod and root_is_prod:
        return True, f"生产↔生产：库 {prod_db}，页根 {prod_root}"
    if not db_is_prod and not root_is_prod:
        return True, f"副本↔副本：库 {db_path}，页根 {page_root}"
    db_label = "生产库" if db_is_prod else "副本库（非生产）"
    root_label = "生产页根" if root_is_prod else "副本页根（非生产）"
    return False, (
        "配对拒绝（错配）：行要写进的库与页要落进的页根不是同一对——\n"
        f"  库＝{db_label}：{db_path}\n"
        f"  页根＝{root_label}：{page_root}\n"
        "  生产对（政策件 [page.production]）：库 "
        f"{prod_db}，页根 {prod_root}\n"
        "  这样跑的后果：行写进一个库、双写页落进另一个页根；账面看不出任何异常，"
        "事后对账也难还原（2026-12-07T10:22Z 就是这样把 26 页写进了生产页根）。\n"
        "  正确做法：演练时库与页根都用演练根里的副本；走生产时两者都用生产对。"
    )


def require_pairing(policy: dict, db_path, page_root, *,
                    double_write: bool) -> None:
    """写者落行前的执法面：错配即抛 PageLedgerError（在任何行／页落地之前）。"""
    ok, reason = check_pairing(policy, db_path, page_root, double_write=double_write)
    if not ok:
        raise PageLedgerError(reason)


def _policy_db_path(policy: dict) -> Path:
    """库路现读政策件：环境变量（[db].path_env）优先，缺省 [db].default_path。"""
    db = policy.get("db")
    if not isinstance(db, dict):
        raise PageLedgerError(
            "配对护栏判据缺口（fail-closed）：政策件缺 [db] 段，库路无从解析")
    env_name = db.get("path_env")
    raw = os.environ.get(str(env_name), "").strip() if isinstance(env_name, str) else ""
    if not raw:
        raw = db.get("default_path")
    if not isinstance(raw, str) or not raw.strip():
        raise PageLedgerError(
            "配对护栏判据缺口（fail-closed）：[db].default_path 缺键或为空")
    return Path(raw).expanduser()


def guard_ledger_write(policy: dict | None = None, db_path=None, *,
                       double_write: bool | None = None) -> None:
    """四流写者落行前的统一入口：双写关或页根未设＝不做判定（旧行为一字不变）。

    为什么「页根未设」也放行：既有口径是「DB 行先落、随后缺页根 fail-closed 抛」
    （test_page_ledger_adapters 的 test_26 钉着这条）。配对护栏不抢那次抛——它只挡
    「页根设了但跟库不是一对」这一种错配（10:22Z 事故形态）。

    ``double_write`` 缺省按「页写开着吗」（双写或只写页，R98.5）现判；签收流用
    自己的面，显式传进来。
    """
    from . import writer as _writer  # noqa: PLC0415  晚加载：开关 off 时零导入成本

    if double_write is None:
        double_write = _writer.page_write_enabled()
    if not double_write:
        return
    raw_root = os.environ.get(_writer.ROOT_ENV, "")
    if not isinstance(raw_root, str) or not raw_root.strip():
        return
    if policy is None:
        # 判据文档与模式求值同源（R108.1 邻批）：模式装载缝在场上就用它——
        # 防止「模式按注入文档、生产对按盘上件」的半对形态。
        policy = _writer._mode_policy_doc()
    if db_path is None:
        db_path = _policy_db_path(policy)
    require_pairing(policy, db_path, raw_root.strip(), double_write=True)
