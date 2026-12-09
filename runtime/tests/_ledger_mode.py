"""测试用模式开关（账本线 R97.1／R97.2 迁移面）。

**为什么有本件**：旧四枚模式旗（`SIH_PAGE_LEDGER`／`SIH_PAGE_LEDGER_READ`／
`SIH_SIGNOFF_PAGE_LEDGER`／`SIH_SIGNOFF_PAGE_READ`）已作废——模式判据改住法源政策件的
`[page.mode]` 段（`core/law/ledger-policy.toml`），会话级覆盖只认唯一登记变量
`SIH_LEDGER_MODE_SESSION`（须带票）。因此**存量测试件翻模式的写法必须迁**：
旧写法在新口径下会红（「旧模式旗已作废」），不是被静默忽略。

**两个合法口子**（本件给出第一个）：
  1. **沙箱政策件**：把仓内政策件复制一份、在 `[page.mode]` 段写上要的模式，经
     `page_ledger.policy.set_mode_policy_loader()` 注入**唯一求值点**的装载面
     ——判据仍从政策件文档取，生产接线**不被替身**（不替 `resolve_mode()`／
     `page_ledger_enabled()` 那几个函数）。用法：
         with mode_policy(read_mode="legacy", write_mode="dual_write"):
             ...（用例体内双写开着／读切页账）
  2. **会话覆盖**：`SIH_LEDGER_MODE_SESSION`（带 ticket 的 JSON）——正门
     `ledger-launch` 用的就是这条通道；测试可直接构造同一形状的载荷。

**不许**直接替身 `resolve_mode()`／`page_ledger_enabled()`／`read_enabled()`：
那等于把生产接线从测试里摘掉，测的就不是真接线。

边界：本件只在测试进程内改**装载面**（进程内、随进程亡），不写任何仓内件、不碰生产。
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LEDGER_POLICY = REPO / "core" / "law" / "ledger-policy.toml"

# 会话覆盖载荷（与正门同形状）：票据必填非空（没有＝红）。
# 变量名引**唯一求值点**的现成常量（page_ledger.policy.SESSION_MODE_ENV），不写死第二份
# （R130.3：登记名若在政策件里改，这里跟着走）。个别用例先于 sys.path 注入导入本件时
# 回退字面量（同值，唯一出处仍在政策模块）。
try:
    from page_ledger.policy import SESSION_MODE_ENV as _POLICY_SESSION_ENV
    SESSION_ENV = _POLICY_SESSION_ENV
except ImportError:  # pragma: no cover - 装载序兜底（同值；出处仍是政策模块常量）
    SESSION_ENV = "SIH_LEDGER_MODE_SESSION"


def _policy_with_mode(mode: dict) -> dict:
    """仓内政策件的一份深拷贝，`[page.mode]` 段写成 mode（不动盘上件）。"""
    import tomllib

    with open(LEDGER_POLICY, "rb") as handle:
        doc = tomllib.load(handle)
    doc = copy.deepcopy(doc)
    page = dict(doc.get("page") or {})
    page["mode"] = dict(mode)
    doc["page"] = page
    return doc


@contextlib.contextmanager
def mode_policy(*, read_mode: str = "legacy", write_mode: str = "legacy_only",
                base: dict | None = None):
    """沙箱政策件口子：注入带 `[page.mode]` 的政策件，退出时复位装载面。

    参数：`read_mode`（legacy｜page_ledger）、`write_mode`（legacy_only｜dual_write）；
    `base`＝自定义政策件文档（默认仓内政策件的深拷贝）。
    """
    doc = base if base is not None else _policy_with_mode(
        {"read_mode": read_mode, "write_mode": write_mode})
    with mode_policy_doc(doc):
        yield doc


@contextlib.contextmanager
def mode_policy_doc(doc: dict):
    """把给定政策件文档注入唯一求值点的装载面，退出时复位。"""
    from page_ledger import policy as page_policy

    previous = page_policy.set_mode_policy_loader(lambda: doc)
    try:
        yield doc
    finally:
        page_policy.set_mode_policy_loader(previous)



def session_pin(read_mode: str = "legacy", write_mode: str = "legacy_only",
                ticket: str = "test-pin"):
    """把形态**钉住**（会话级覆盖＝登记过的唯一通道）——旧路面测试件用它写明「我测哪条路」。

    为什么走 env（而不是装载缝）：env 会**被子进程继承** ⇒ 进程内与子进程同形态；
    装载缝只对当进程有效。R128.1：旧路测试件不许靠「法源缺省碰巧是 legacy」
    （值支一并，缺省就翻成页账形态 ⇒ 写账被「缺页根」fail-closed 拒掉）。

    用法（类里）：
        def setUp(self):
            self._pin = session_pin(read_mode="legacy", write_mode="legacy_only")
            self._pin.__enter__()
            self.addCleanup(self._pin.__exit__, None, None, None)
    """
    payload = json.dumps({"read_mode": read_mode, "write_mode": write_mode,
                          "ticket": ticket, "by": "test",
                          "at": "2026-01-01T00:00:00Z"},
                         ensure_ascii=False, sort_keys=True)

    @contextlib.contextmanager
    def _pin():
        previous = os.environ.get(SESSION_ENV)
        os.environ[SESSION_ENV] = payload
        try:
            yield payload
        finally:
            if previous is None:
                os.environ.pop(SESSION_ENV, None)
            else:
                os.environ[SESSION_ENV] = previous

    return _pin()


class ModeSwitch:
    """**可开关**的模式面（存量测试件的 `flag_on()`／`flag_off()` 同款用法）。

    用法：
        switch = ModeSwitch(self)
        switch.on()      # 双写开着（经沙箱政策件的 [page.mode]）
        switch.off()     # 回到缺省（读旧库、只写库）
        switch.close()   # 复位装载面（用例 tearDown 调）

    判据仍从政策件文档取（唯一求值点的装载面被换成本件造的那份），生产接线不被替身。
    """

    def __init__(self, *, read_mode: str = "legacy",
                 write_mode: str = "legacy_only", base: dict | None = None):
        from page_ledger import policy as page_policy

        self._policy_module = page_policy
        self._read_mode = read_mode
        self._write_mode = write_mode
        self._base = base
        self._previous = None
        self._active = False
        self._mode: dict | None = None

    def on(self) -> None:
        """模式开到「双写」（旧口径＝SIH_PAGE_LEDGER=1）；读面沿用当前值，不动。"""
        mode = self._current()
        mode["write_mode"] = "dual_write"
        self._install(mode)

    def read_pages(self) -> None:
        """读面切页账（旧口径＝SIH_PAGE_LEDGER_READ=1）——写面沿用当前值，不动。"""
        mode = self._current()
        mode["read_mode"] = "page_ledger"
        self._install(mode)

    def write_only_off(self) -> None:
        """只关**写面**（旧口径＝把双写旗 unset，读面旗不动）。

        旧口径两旗独立：关双写旗不影响读分流旗。故此法只收写面。
        """
        mode = self._current()
        mode["write_mode"] = "legacy_only"
        self._install(mode)

    def read_pages_only(self) -> None:
        """读面切页账、**写面保持缺省**（旧口径＝只置读旗、双写旗不设）。

        旧口径两旗独立（读切页与双写互不牵动）；本方法保这条独立性——否则
        「读切页」会顺带把双写打开（旧路写面多出旧库行，断言形状就变了）。
        """
        self._install({"read_mode": "page_ledger", "write_mode": "legacy_only"})

    def off(self) -> None:
        """模式回缺省（读旧库、只写库；旧口径＝旗全不设）。"""
        self._install({"read_mode": "legacy", "write_mode": "legacy_only"})

    def _current(self) -> dict:
        """当前生效的模式（默认＝缺省：读旧库、只写库；已装过则以装上的为准）。"""
        if self._mode is not None:
            return dict(self._mode)
        return {"read_mode": self._read_mode, "write_mode": self._write_mode}

    def _install(self, mode: dict) -> None:
        if not self._active:
            self._previous = self._policy_module.set_mode_policy_loader(None)
            self._active = True
        doc = self._base if self._base is not None else _policy_with_mode(mode)
        if self._base is not None:
            doc = copy.deepcopy(self._base)
            page = dict(doc.get("page") or {})
            page["mode"] = dict(mode)
            doc["page"] = page
        self._mode = dict(mode)
        self._policy_module.set_mode_policy_loader(lambda: doc)

    def close(self) -> None:
        if self._active:
            self._policy_module.set_mode_policy_loader(self._previous)
            self._active = False
            self._previous = None
            self._mode = None


@contextlib.contextmanager
def mode_session(*, read_mode: str | None = None, write_mode: str | None = None,
                  ticket: str = "test-session", by: str = "test",
                  at: str = "2026-12-08T00:00:00Z"):
    """会话覆盖口子：写唯一登记变量 `SIH_LEDGER_MODE_SESSION`（带票），退出时复原。

    载荷形状与正门 `ledger-launch` 写的完全一致（read_mode／write_mode／ticket／by／at）。
    """
    payload = {"ticket": ticket, "by": by, "at": at}
    if read_mode is not None:
        payload["read_mode"] = read_mode
    if write_mode is not None:
        payload["write_mode"] = write_mode
    previous = os.environ.get(SESSION_ENV)
    os.environ[SESSION_ENV] = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    try:
        yield payload
    finally:
        if previous is None:
            os.environ.pop(SESSION_ENV, None)
        else:
            os.environ[SESSION_ENV] = previous
