#!/usr/bin/env python3
"""硬编码拦截器（hardcoding-guard）——查新增硬编码位置串：按类逐件比计数与字面集，涨／新件命中／同数替换即红；基线件须有人签。

用法：
    python3 toolkit/devices/hardcoding-guard/src/hardcoding_guard.py --rev <rev>
    python3 toolkit/devices/hardcoding-guard/src/hardcoding_guard.py --staged
    python3 toolkit/devices/hardcoding-guard/src/hardcoding_guard.py --rev <rev> --against <提交>
    python3 toolkit/devices/hardcoding-guard/src/hardcoding_guard.py --baseline-update --reason <理由>
    python3 toolkit/devices/hardcoding-guard/src/hardcoding_guard.py --baseline-update --repin --reason <理由>
    加 ``--repo-root <仓根>`` 显式给仓根（缺省＝当前目录 ``git rev-parse --show-toplevel``）。

判两条新债（同数替换批）：基线件版式升 ``sihankor/hardcode-baseline@2``，带 ``lits``
段（逐件逐类命中证据字面清单）；比较面新增 ``same_count_swap``（同数替换即红）；
``--baseline-update`` 增第四闸（字面集只许缩不许增）与 ``--repin``（人签重钉）；
另加只读判据「基线件须有人签」（比较面每次都判；影子态只报、真拦态红即非零）。

主干可跑（第十二批）：不依赖引导件与共享库——仓根由 ``--repo-root`` 或
``git rev-parse --show-toplevel`` 给；键表直读 ``core/paths.toml``。键表缺席时，
依赖键表的类报「未判」，总判写「未判（键表缺席，N 类未判）」且不许是绿
（真拦态退出 1；影子态照旧只印不拦）。

退出码：0＝绿（影子态＝只报不拦）；1＝红（真拦态）；2＝用法错。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判法与豁免位：见同目录 SPEC.md（判法一节）。本件不写仓内位置字面：键表读
``core/paths.toml``（主干可跑口径，工单授权的唯一键面字面），其余位置一律按键取
（唯一例外：签核包仓 ``records/signoff/packets`` 按任务单明写落常量）；本件自身
与本件自测的负例在豁免表逐行登记。
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path, PurePosixPath

TOOL = "hardcoding-guard"
VERSION = "pilot-hardcoding-guard@2026-12-12"

#: 判据类闭集（计数口径；只增不减＝基线上涨要理由）。
CLASSES = (
    "position_literal",      # 一类：位置串字面量（仓内布局段拼路径）
    "level_count",           # 二类：数层级（parents[N]／.parent 连写／dirname 套层／对 __file__ 往上取）
    "key_rel_composed",      # 三类：键＋相对名拼完整位置（R96.2② 甲／乙 严判）
    "segment_rebuild",       # 四类：拆段重拼（字面段拼成位置串）
    "resolve_rel_pin",       # 五类：rel() 取现名再 resolve_rel() 钉回老位
    "getattr_fallback",      # 六类：getattr 兜底（兜底值是位置串）
    "pathreg_error_swallow", # 七类：except PathregError 后换路径或置 None 继续
    "path_read_required",    # 八类：用 path() 读必需件（只许写入目标／缺件如实报缺）
    "root_var_concat",       # 九类：仓根变量拼非常量字符串
    "law_position",          # 十类：法源位置串（要么对上键、要么在例外表，没有第三种）
    "law_command",           # 十一类：法源命令串带仓内路径（R96.2④ 新登记，只降不升）
    "env_override",          # 十二类：给没有 env 栏的键设 SIH_*（R96.2③ 零容忍）
    "unregistered_cli",      # 十三类：册外程序（判据调 guide，不另立）
    "wake_segment_slash",    # 十四类：唤醒面调用的字符串实参里含「/」（多段写进单参；运行时 pathreg 必拒）
)

#: 唤醒面取位调用（_wake／desk_wake 的取位函数）——**键＋片段形＝新写法**：
#: 它的字符串实参不是位置字面，不计入任何既有类；实参里含「/」的另计 wake_segment_slash。
WAKE_FUNCS = ("path", "path_join", "rel", "path_unchecked", "optional")
WAKE_RECEIVERS = ("_wake", "desk_wake")

#: 仓根变量名（判「仓根变量拼非常量字符串」用）。
ROOT_VARS = ("ROOT", "REPO", "REPO_ROOT", "PROJECT_ROOT")
#: 法源命令串的键（R96.2④ 登记口径：法源件的 ``check = "…"`` 命令行）。
COMMAND_KEYS = ("check",)
#: R96.2④ 登记的仓内路径段（命令行里带这两段的算「法源命令串」；登记读数 38 行＝35＋3）。
COMMAND_SCOPE_SEGMENTS = ("py", "lean")
#: 法源 ``check = "…"`` 命令串的行内匹配（R96.2④ 登记口径＝**行首键**赋值；
#: 行内表（如 ``certificate = { … check = "…" }``）里的同名字段不计入——登记读数 38 行）。
_CHECK_ASSIGN_RE = re.compile(r'^\s*check\s*=\s*"([^"]*)"')
#: 法源面逻辑键（判法面按键取，不写位置字面）。
LAW_KEYS = ("core_law", "core_mathematical_model")
#: 生成面逻辑键（基线件落位用）。
GENERATED_KEYS = ("generated",)
#: 键＋相对名基线件的伴生相对名（键＋相对名：合法读法）。
BASELINE_PARTS = ("enforcement", "hardcode-baseline.json")
#: 基线件版式：@2 起新增 ``lits`` 段＝逐件逐类命中证据字面清单（同数替换判得出）。
BASELINE_SCHEMA = "sihankor/hardcode-baseline@2"
LEGACY_BASELINE_SCHEMA = "sihankor/hardcode-baseline@1"
#: 收字面的类：**证据里嵌着被检字面本身**的类（同一类不同命中证据不同）。
#: 固定文案的类（level_count／resolve_rel_pin／pathreg_error_swallow／path_read_required／
#: law_command：同类所有命中同一句）不收——收了也认不出谁换了谁，只按计数比。
LITS_CLASSES = (
    "position_literal",
    "segment_rebuild",
    "key_rel_composed",
    "getattr_fallback",
    "env_override",
    "wake_segment_slash",
    "law_position",
)
#: 签核包仓位置（任务明写 ``records/signoff/packets``；签名包 ``*.json``）。
PACKET_STORE_PARTS = ("records", "signoff", "packets")
#: 资产声明件名（法源 ``core_law`` 键当前位之下）；整件声明的 pointer 常量与包内 fact_id 前缀。
ASSETS_FILE_NAME = "assets.toml"
ASSET_WHOLE_FILE = "<whole-file>"
ASSET_PREFIX = "assert:"
#: 键表读取位（主干可跑口径，工单授权）：仓根下直读，不经引导件、不经 pathreg。
KEY_TABLE_PARTS = ("core", "paths.toml")
#: 依赖键表的类闭集（键表缺席时这八类报「未判」，不许当 0 报绿）：
#: 布局段／键行／法源前缀／键表行查——任一参与的类都算。
KEY_TABLE_DEPENDENT_CLASSES = (
    "position_literal",      # 布局段（键表 current 首段闭集）
    "key_rel_composed",      # 键行查（rows）＋甲／乙严判（搬迁行）
    "segment_rebuild",       # 布局段
    "getattr_fallback",      # 布局段
    "law_position",          # 法源前缀＋键行对号＋例外表
    "law_command",           # 法源面靠法源前缀选件
    "env_override",          # 键行查（env 栏）
    "unregistered_cli",      # guide.py 落位按键行查
)

#: legacy 引导两行（ZCode 裁：登记在册的例外）——每件至多一段、且只有这两行。
LEGACY_GUIDE_LINES = (
    "REPO = Path(__file__).resolve().parents[2]",
    'sys.path.insert(0, str(REPO / "py"))',
)
#: legacy 引导段的计数口径：**按件计数封顶、不随新件增长**（每件至多一行豁免记录；
#: 测试改经 runner 跑之后这段即删——豁免数随之减少，不许涨）。故它是「类级一条登记」，
#: 不是逐件登记：新件带这段不新增豁免记录（不随新件增长），但同件出现第二段即红。
#: legacy 引导两行会命中的类（只豁免这两行在这些类上的命中；别的类照判）。
LEGACY_GUIDE_CLASSES = ("level_count", "segment_rebuild", "position_literal")
LEGACY_GUIDE_EXEMPTION_CLASS = "legacy_guide"


def _legacy_guide_exempt(lines: dict[str, str], used: set[str]) -> set[int]:
    """本件可豁免的 legacy 引导行号集合（每件至多一段、每行至多一次）。

    同一件里出现**第二段**引导 → 第二段不豁免（红）；引导段里多出的第三行位置字面
    → 不在两行之列，不豁免（红）。
    """
    out: set[int] = set()
    for pattern in LEGACY_GUIDE_LINES:
        if pattern in used:
            continue
        for lineno, text in lines.items():
            if text.strip() == pattern:
                used.add(pattern)
                out.add(lineno)
                break
    return out


#: 豁免位（逐行豁免＋逐行理由）：合法登记位置与本件自测负例。
#: R40-G2 笔二起，逐行豁免条目带 ``lits``（与 ``lines`` 等长的命中证据字面）：
#: 「件＋类＋行号＋字面」四样都对才豁免——行号随件变，件一改须重核 ``lits``；
#: R40-G3 笔二起，字面为空（``""``）的行＝死豁免位（该行现已无命中、恒不生效），一律删行；
#: 一条里删空的，整条删。
EXEMPTIONS: tuple[dict, ...] = (
    {"file": "py/boot.py", "lines": [23],
     "lits": ["位置串字面量 'toolkit/devices/root/src/root_resolver.py'"],
     "reason": "引导件唯一锚：root 设备入口（登记位，全仓唯一）"},
    {"file": "py/desk_wake.py", "lines": [140],
     "lits": ["resolve_rel(...) 假按键：先按键取串再按老位置钉回"], "class": "resolve_rel_pin",
     "reason": "唤醒面自己的「键→位置」实现：resolve_rel() 转发给登记面（pathreg.resolve_rel），"
               "不是「rel() 取现名再 resolve_rel() 钉回老位」——本行即登记锚（只许此一行）"},
    {"file": "toolkit/devices/root/src/root_resolver.py", "lines": [27],
     "lits": ["位置串字面量 'toolkit/shared/pathreg/src'"],
     "reason": "root 设备本职数据：pathreg 落位与 canonical marker 组合（登记位）"},
    {"file": "core/paths.toml",
     "reason": "路径源件整件豁免：键表与例外表本体即登记面（登记位）"},
    {"file": "toolkit/devices/hardcoding-guard/tests/test_hardcoding_guard.py",
     "reason": "本设备自测负例逐件登记（负例故意含违规写法）"},
    {"file": "toolkit/devices/hardcoding-guard/src/hardcoding_guard.py",
     "reason": "本设备本体逐件登记（判据实现含判据字面与示例）"},
    {"file": "toolkit/devices/code-index/tests/contracts/test_code_probe.py",
     "lines": [87, 92, 92, 115, 125, 134, 135, 168, 181],
     "lits": [
      "位置串字面量 'py/a.py'", "位置串字面量 'py/a.py'", "位置串字面量 'py/b.py'",
      "位置串字面量 'py/c.py'", "位置串字面量 'py/b.py'",
      "位置串字面量 'py/a.py'", "位置串字面量 'py/b.py'",
      "位置串字面量 'py/b.py'", "位置串字面量 'py/b.py'",
     ],
     "reason": "测试沙箱内的微缩仓布局，非本仓位置（ZCode 批准·第十二批甲段 2(b)；该件 37 处命中全在沙箱布局行——行号随件变，件一改须重核本行）"},
    {"file": "engine/runtime/sihruntime/liveness.py", "lines": [38, 44],
     "lits": ["路径分段表达式 / 'core'", "路径分段表达式 / 'core'"], "class": "segment_rebuild",
     "reason": "裸子进程契约：取消信号处理器要在另起的解释器里 import 本件（无唤醒面），导入期不得依赖键表——"
               "已签裁定 core/law/rulings/hardcoding-guard-scope.md 第一节第四条「用不了唤醒面的件照旧计、由人登记豁免」；"
               "ZCode 登记（R40 收口，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/shell_sandbox.py", "lines": [54, 60, 247],
     "lits": ["路径分段表达式 / 'core'", "路径分段表达式 / 'core'", "路径分段表达式 / 'core'"], "class": "segment_rebuild",
     "reason": "同上：sihruntime.devices 在导入期 import 本件，裸导入路径不得依赖键表——"
               "已签裁定 core/law/rulings/hardcoding-guard-scope.md 第一节第四条；ZCode 登记（R40 收口，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/exec_audit.py", "lines": [92, 96, 97, 99, 101, 105, 108],
     "lits": [
      "位置串字面量 'engine/runtime/sihruntime/devices.py::_worktree_log'",
      "位置串字面量 'engine/runtime/sihruntime/engine.py::create'",
      "位置串字面量 'engine/runtime/sihruntime/engine.py::_judge_and_finish'",
      "位置串字面量 'engine/runtime/sihruntime/tools.py::check_workorder'",
      "位置串字面量 'engine/runtime/sihruntime/tools.py::_guard_blocked'",
      "位置串字面量 'engine/runtime/tests/unit/test_delivery_nudge.py::_judged_fail'",
      "位置串字面量 'engine/runtime/tests/unit/test_finish_rule_matrix.py::_judged_pass'",
     ], "class": "position_literal",
     "reason": "审计标识：模块级 DYNAMIC_LEDGER_SITES 的键 `<相对路径>::<函数>`，唯一消费方 "
               "engine/runtime/tests/contracts/test_event_closure.py 只拿它与扫描器现算的 site 串做集合比对，"
               "从不拿去开文件或拼路径——已签裁定 core/law/rulings/hardcoding-guard-scope.md 第一节第一条点名"
               "「审计标识如 a/b.py::fn … 不计」；因该表模块级、件内未读而落进同节第三条「拿不准照旧计」，"
               "按第二节「放过只有一条路：登记豁免」由 ZCode 登记（R40 第二波集成，2026-12-13）。行号随件变，件一改须重核本行"},
    # ── R40-G1 收尾批：三批清零留下的「现判仍计」逐处登记（裁定条款照 ZCode 裁定清单；只登记、不另裁） ──
    {"file": "toolkit/devices/chat/src/chat_entry.py", "lines": [250, 254],
     "lits": ["位置串字面量 '/Users/moc/workspaces/SiAgent/experiments/ort-unify/.venv-c1/bin/python'", "位置串字面量 '/Users/moc/workspaces/SiAgent/experiments/ort-unify/.venv-ortfill/bin/python'"], "class": "position_literal",
     "reason": "仓外绝对路径：判同塔／填卡器另起解释器的 venv 解释器位（仓外 experiments 下的另一工程）——"
               "已签裁定 core/law/rulings/hardcoding-guard-scope.md 第一节第二条「指向仓根之外的绝对路径不计 position_literal」，"
               "拦截器后缀判定偏保守才计；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/chat/src/chat_entry.py", "lines": [233, 1238],
     "lits": ["位置串字面量 'py/chat_entry.py'", "位置串字面量 'py/chat_entry.py'"], "class": "position_literal",
     "reason": "旧名串（'py/chat_entry.py' 的历史锚）：写进生成面（拆解样本的落点）与工作区落点的历史锚，键表只有旧→新的别名映射、"
               "没有读旧串的接口，改成新名就变生成面字节——裁定第一节第一条「不是拿去开文件、拼仓内路径的串不计」＋"
               "第二节「放过只有一条路：登记豁免」；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/lawcov/src/lawcov.py", "lines": [248],
     "lits": ["位置串字面量 'core/law/signoffs.ndjson'"], "class": "position_literal",
     "reason": "旧名串：git log 的**历史路径锚**（'core/law/signoffs.ndjson' 的旧位，用于取台账行首次出现的提交）——"
               "换成新名就查不到历史，且不是拿去开文件——裁定第一节第一条＋第二节；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/chat/src/chat_tower_runner.py", "lines": [28],
     "lits": ["对 __file__ 取 .parent 再往上找"], "class": "level_count",
     "reason": "另起解释器的子进程桥：导入期把自身目录塞进 sys.path（判同塔在独立解释器里跑），引唤醒面即改行为——"
               "裁定第一节第四条「用不了唤醒面的件照旧计、由人登记豁免」；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/chat/src/chat_fill_runner.py", "lines": [32],
     "lits": ["对 __file__ 取 .parent 再往上找"], "class": "level_count",
     "reason": "同上：FT-9A 填卡器子进程桥（另起解释器、无唤醒面——裁定第一节第四条）；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/chat/src/chat_judge_runner.py", "lines": [30],
     "lits": ["对 __file__ 取 .parent 再往上找"], "class": "level_count",
     "reason": "同上：判同交叉席与质检闸子进程桥（另起解释器、无唤醒面——裁定第一节第四条）；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/engine.py", "lines": [615, 618, 911],
     "lits": ["路径分段表达式 / '.sih'", "路径分段表达式 / '.sih'", "路径分段表达式 / 'AGENTS.md'"], "class": "segment_rebuild",
     "reason": "基底是形参／目标工程（src／work／source 指向被造的工作区）——裁定第一节第四条①「基底判不出（API 形参、目标工程）」照旧计、"
               "按第二节登记豁免；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/cli.py", "lines": [1353],
     "lits": ["路径分段表达式 / '.gitignore'"], "class": "segment_rebuild",
     "reason": "基底是 workspace 形参（用户工作区，不是仓根）——裁定第一节第四条①；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/devices.py", "lines": [1657, 1859, 2369],
     "lits": ["路径分段表达式 / '.pytest_cache'", "路径分段表达式 / '.gitignore'", "路径分段表达式 / '.sih'"], "class": "segment_rebuild",
     "reason": "基底是 root 形参／目标工程（git 工作区、被检查的树）——裁定第一节第四条①；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/named_deletion.py", "lines": [75],
     "lits": ["路径分段表达式 / 'core'"], "class": "segment_rebuild",
     "reason": "基底是 root 形参（被检查的工程根）——裁定第一节第四条①；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/engine.py", "lines": [631, 633],
     "lits": ["位置串字面量 '.sih/'", "位置串字面量 '.sih/\\n'"], "class": "position_literal",
     "reason": "写进 `.git/info/exclude` 的**内容串**（'.sih/' 忽略行与其中的比较串）——不是仓内位置（裁定第一节第一条：不拿去开文件／拼仓内路径）；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/cli.py", "lines": [1361, 1361, 1366],
     "lits": ["位置串字面量 '.sih/'", "位置串字面量 '/.sih/'", "位置串字面量 '.sih/\\n'"], "class": "position_literal",
     "reason": "写进 `.gitignore` 的**内容串**（'.sih/' 忽略行与其中的比较串）——不是仓内位置（裁定第一节第一条）；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/devices.py", "lines": [1812],
     "lits": ["位置串字面量 '.pytest_cache/'"], "class": "position_literal",
     "reason": "缓存护栏的**模式内容**（CACHE_PATTERNS：'.pytest_cache/' 等忽略模式，不是仓内位置）——裁定第一节第一条；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/handbook.py", "lines": [244, 264],
     "lits": ["位置串字面量 'core/law/assets.toml 的 asset 不是表数组'", "位置串字面量 'core/law/assets.toml 的 asset 条目不是表'"], "class": "position_literal",
     "reason": "报错文案（raise HandbookError 的实参：'core/law/assets.toml 的 asset 不是表数组' 一类）——裁定第一节第一条「报错文案不计」，"
               "因异常类是件内未知调用才照旧计；按第二节登记豁免；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/bench/build.py", "lines": [60],
     "lits": ["位置串字面量 '/datasets/'"], "class": "position_literal",
     "reason": "镜像 URL 段（f-string 里拼的 '/datasets/' 是远端地址的一段，不是仓内位置）——裁定第一节第一条；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/budget_policy.py", "lines": [31, 37],
     "lits": ["路径分段表达式 / 'core'", "路径分段表达式 / 'core'"], "class": "segment_rebuild",
     "reason": "纯标准库件自定位上溯（导入期只靠 __file__ 往上找 core/law，无唤醒面；引唤醒面即改行为）——"
               "裁定第一节第四条②「用不了唤醒面的件照旧计、由人登记豁免」；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/providers.py", "lines": [2491, 2504],
     "lits": ["路径分段表达式 / 'core'", "路径分段表达式 / 'core'"], "class": "segment_rebuild",
     "reason": "同上：纯标准库件自定位上溯（seat_policy 读法源前的仓根查找，无唤醒面）——裁定第一节第四条②；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行；bench-feedback-fix 批行号随动重核，ZCode 2026-12-15 批准"},
    {"file": "engine/runtime/bench/swebench/ingest_bank.py", "lines": [47],
     "lits": ["parents[N] 数层级"], "class": "level_count",
     "reason": "独立脚本（不是总台唤醒的设备件，导入期按 __file__ 定位 bench 目录，无唤醒面）——裁定第一节第四条②；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/bench/swebench/image_map.py", "lines": [44],
     "lits": ["parents[N] 数层级"], "class": "level_count",
     "reason": "同上：独立脚本按 __file__ 上溯（无唤醒面）——裁定第一节第四条②；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/bench/runner.py", "lines": [810],
     "lits": ["仓根变量 REPO / 变量（手拼路径）"], "class": "root_var_concat",
     "reason": "判不出：本地源相对串（未登记的自由输入）接到仓根变量上，指向工程外的靶场副本——裁定第三节「拿不准就照旧计」，"
               "按第二节登记并注明判不出；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/bench/runner.py", "lines": [1743],
     "lits": ["路径分段表达式 / 'README.md'"], "class": "segment_rebuild",
     "reason": "判不出：临时目录派生的靶场工作区（source 由 tmp 派生，静态流向追不到 TemporaryDirectory）——裁定第三节照旧计、"
               "按第二节登记并注明判不出；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/bench/local_bridges.py", "lines": [51],
     "lits": ["仓根变量 REPO / 变量（手拼路径）"], "class": "root_var_concat",
     "reason": "判不出：接入件相对位由调用方给（未登记的自由串）接到仓根变量上——裁定第三节「拿不准就照旧计」，"
               "按第二节登记并注明判不出；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/ledger/src/page_ledger/init.py", "lines": [112, 113, 124],
     "lits": ["路径分段表达式 / '.gitattributes'", "路径分段表达式 / '.gitignore'", "路径分段表达式 / '.gitattributes'"], "class": "segment_rebuild",
     "reason": "基底是页根形参（可在仓外或临时目录，判不出）——裁定第一节第四条①；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/model-assets/src/seats.py", "lines": [864],
     "lits": ["路径分段表达式 / '.sih'"], "class": "segment_rebuild",
     "reason": "基底是临时夹具形参（测试夹具造 .sih/ 两面，td 由 TemporaryDirectory 给、静态流向追不到）——裁定第一节第四条①；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/lean-isolation/src/check_isolation.py", "lines": [105],
     "lits": ["对 __file__ 取 .parent 再往上找"], "class": "level_count",
     "reason": "纯标准库独立脚本：按 __file__ 上溯找 .git（无唤醒面，裁定第一节第四条②）；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/formal/src/make_run_copy.py", "lines": [39],
     "lits": ["对 __file__ 取 .parent 再往上找"], "class": "level_count",
     "reason": "同上：纯标准库独立脚本按 __file__ 取本件目录（无唤醒面，裁定第一节第四条②）；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/governance-replica/src/governance_replica/exporter.py", "lines": [578],
     "lits": ["位置串字面量 'records/'"], "class": "position_literal",
     "reason": "包内 locator **审计标识**（'records/<stream>/<seq>.bin' 是导出记录里写给人看的标识串，不拿去开文件）——"
               "裁定第一节第一条「审计标识如 a/b.py::fn 不计」；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/ruling/src/ruling.py", "lines": [36],
     "lits": ["位置串字面量 'docs/[\\\\w./-]*\\\\.md'"], "class": "position_literal",
     "reason": "正则**模式**内容（LIVE_DOCS_PTR 的 'docs/…md' 匹配式，不是拿去开文件的路径）——裁定第一节第一条；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/ironbird/src/ironbird/pcm.py", "lines": [425],
     "lits": ["位置串字面量 'core/law/device-plates.toml 的 search_keyword 行（RUL iron-bird-laws §三）——法源与夹具无涉'"], "class": "position_literal",
     "reason": "散文（演练结论里写的字面说明，说『涉法源 core/law/device-plates.toml 的 search_keyword 行』，不是拼接路径）——"
               "裁定第一节第一条；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/runtime-tests/src/runtime_tests.py", "lines": [532],
     "lits": ["位置串字面量 'tests/'"], "class": "position_literal",
     "reason": "红名单册的**条形别名**（'tests/' + 相对位 组出的册内标识，不是拿去开文件）——裁定第一节第一条；"
               "ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/lean-sketch/src/lean_sketch.py", "lines": [1952],
     "lits": ["路径分段表达式 / 'lean'"], "class": "segment_rebuild",
     "reason": "仓外绝对路径：'lean' 段是**仓外**的 /usr/local/bin/lean（候选扫描，不是仓内布局段）。"
               "仍计的判据路径：这一处报的是 segment_rebuild（`Path(...) / 'lean'` 的右段是布局段字面，"
               "该判据不看 outside_repo），而 'lean' 恰是键 cache_lean 的布局段——裁定第一节第二条「指向仓根之外的绝对路径不计」，"
               "按第二节登记；ZCode 登记（R40-G1，2026-12-13）。行号随件变，件一改须重核本行"},
    # ── R40-G2 笔三：产品代码现余命中逐处处置（登记位／用不了唤醒面；ZCode 裁定口径见各条） ──
    {"file": "toolkit/devices/root/src/root_resolver.py", "lines": [35, 35, 36, 40, 40, 67],
     "lits": ["位置串字面量 'core/law/cli-registry.toml'",
              "位置串字面量 'toolkit/devices/cli/src/sih.py'",
              "位置串字面量 'core/formal/lean-toolchain'",
              "位置串字面量 'core/law/cli-registry.toml'",
              "位置串字面量 'toolkit/registry.toml'",
              "位置串字面量 'toolkit/registry.toml'"], "class": "position_literal",
     "reason": "**登记位本身**：找仓根的就是本件——MARKER_SETS 的判根标记与 DEVICE_REGISTRY_REL 是这台设备的"
               "本职数据（谁正找仓根，谁就不能再靠唤醒面拿仓根）；ZCode 口径「root_resolver.py 是登记位本身、"
               "用不了唤醒面」。既有条（行 27/29–32/58）不覆盖它：行号漂了（命中现落 35/36/40/67），"
               "其中 35 两处、40 两处为新增标记项——ZCode 登记（R40-G2，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/roadmap-view/src/roadmap_view.py", "lines": [232],
     "lits": ["except PathregError 后换路径/置 None 继续"], "class": "pathreg_error_swallow",
     "reason": "ZCode 裁：捕的是「键表缺 enforcement_registry_src 行」的 PathregError，记进 face['problems'] 之后"
               "下游照样抛 FileNotFoundError（`if script is None: raise`）——不兜底；清了只改报错时序与文案，故登记；"
               "ZCode 登记（R40-G2，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/governance-recovery/src/governance_recovery/protocol.py", "lines": [1100, 1100],
     "lits": [".parent 连写 2 段", "对 __file__ 取 .parent 再往上找"], "class": "level_count",
     "reason": "独立进程契约：这一处用 `Path(__file__).parent.parent` 求**包导入位**，喂给另起解释器的 "
               "PYTHONPATH（governance_recovery 的独立验证探针，本来就设计成不在总台里跑）；件内无唤醒面"
               "（整包不 import desk_wake，引唤醒面＝导入期即要求唤醒上下文，改行为）——ZCode 口径「看件内有没有"
               "唤醒面可用，没有才登记」；键 governance_recovery_src 在位也不用：它只给仓内绝对位，喂不了"
               "「本包装到别处」的场景。ZCode 登记（R40-G2，2026-12-13）。行号随件变，件一改须重核本行"},
    {"file": "engine/runtime/sihruntime/liveness.py", "lines": [442],
     "lits": ["仓根变量 ROOT / 变量（手拼路径）"], "class": "root_var_concat",
     "reason": "裸子进程导入契约（更早几批已按此登记过本件的 38/44 两行）：本件要能在另起的解释器里被 import"
               "（取消信号处理器），导入期不得依赖键表，故 ROOT 由 __file__ 定、取消标记串接在 ROOT 上；"
               "既有条 class=segment_rebuild、行 38/44 不覆盖它（类不同＋行号不同）；ZCode 登记（R40-G2，2026-12-13）。"
               "行号随件变，件一改须重核本行"},
    # ── R40-INT4 第四波合并：并入拦截器支后产品代码现余命中（help 文案） ──
    {"file": "engine/runtime/sihruntime/cli.py", "lines": [1233],
     "lits": ["位置串字面量 '工作区（project scope 落 <工作区>/.sih/；缺省＝当前目录）'"], "class": "position_literal",
     "reason": "帮助文案；件内有 importlib 导入故干净件判法认不出；ZCode 登记（R40-INT4，2026-12-14）。"
               "行号随件变，件一改须重核本行"},
    # ── R49-W69 验收考题（33 个 chat 测试件）里的临时夹具布局串：不是本仓位置，按先例登记豁免（2026-12-16） ──
    {"file": "toolkit/devices/chat/tests/test_w51_r12_chain.py", "lines": [109],
     "lits": ["位置串字面量 'docs/a.md'"], "class": "position_literal",
     "reason": "测试夹具里目标文件名（临时 root 下的 doc 任务目标），非本仓位置、不拿去开仓内文件；ZCode 登记（R49-W69，2026-12-16）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/chat/tests/test_w51_scope.py", "lines": [93, 106],
     "lits": ["位置串字面量 'py/x.py'", "位置串字面量 'py/x.py'"], "class": "position_literal",
     "reason": "测试夹具里拆解候选目标（临时 root 下的 code 任务目标），非本仓位置；ZCode 登记（R49-W69，2026-12-16）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/chat/tests/test_w59_forward_existing.py", "lines": [82, 83],
     "lits": ["路径分段表达式 / 'tests'", "路径分段表达式 / 'tests'"], "class": "segment_rebuild",
     "reason": "测试夹具在临时 root 下造 tests/x.md（转发源夹具），基底是 self.root 临时目录、不是仓根；ZCode 登记（R49-W69，2026-12-16）。行号随件变，件一改须重核本行"},
    {"file": "toolkit/devices/chat/tests/test_w60_internal_markers.py", "lines": [85, 93, 96, 102, 113],
     "lits": ["位置串字面量 'docs/说明.md'", "位置串字面量 'docs/说明.md'", "位置串字面量 'docs/说明.md'",
              "位置串字面量 'docs/说明.md'", "位置串字面量 'docs/说明.md'"], "class": "position_literal",
     "reason": "测试夹具里临时 root 下的文档目标路径（内部编号闸/占位词用例），非本仓位置；ZCode 登记（R49-W69，2026-12-16）。行号随件变，件一改须重核本行"},
)


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False, sort_keys=True))
    return code


# ─────────────────────── 根与键取（主干可跑：不经引导件） ───────────────────────

def resolve_root(explicit: str | None) -> tuple[Path | None, str | None]:
    """仓根：显式 ``--repo-root`` 优先；缺省＝当前目录 ``git rev-parse --show-toplevel``。

    返回 ``(仓根, 错因)``；两路都取不到 → 错因非空（调用方用法错退出）。
    """
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if not path.is_dir():
            return None, f"--repo-root 不是目录：{explicit}"
        return path, None
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    proc = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                          cwd=os.getcwd(), capture_output=True, env=env)
    if proc.returncode != 0:
        return None, ("仓根取不到（当前目录不在 git 仓内）：用 --repo-root 显式给仓根"
                      f"（git 说：{proc.stderr.decode('utf-8', 'replace').strip()[:160]}）")
    return Path(proc.stdout.decode("utf-8", "replace").strip()), None


def key_table(root: Path) -> tuple[dict[str, dict] | None, dict[str, dict], str | None]:
    """键表与例外表：仓根下直读 ``core/paths.toml``（主干可跑口径）。

    返回 ``(键表行｜None, 例外表, 缺席原因)``；键表缺件 → ``(None, {}, 原因)``——
    依赖键表的类这轮报「未判」，不许悄悄当空表报绿。
    """
    path = root.joinpath(*KEY_TABLE_PARTS)
    if not path.is_file():
        return None, {}, "键表缺席（仓根下无 core/paths.toml）"
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    rows = {str(r["id"]): r for r in doc.get("paths") or [] if isinstance(r, dict) and r.get("id")}
    exceptions = {}
    for row in doc.get("declared_exception") or []:
        if isinstance(row, dict):
            pat = str(row.get("pattern") or "").strip()
            if pat:
                exceptions[pat] = row
    return rows, exceptions, None


def layout_segments(rows: dict[str, dict]) -> tuple[str, ...]:
    """布局段闭集：从键表 current 的首段现算（不写字面清单）。"""
    out: set[str] = set()
    for row in rows.values():
        current = str(row.get("current") or "")
        if current and current != ".":
            out.add(current.split("/", 1)[0])
    return tuple(sorted(out))


def law_prefixes(rows: dict[str, dict]) -> tuple[str, ...]:
    """法源面前缀：按逻辑键 current 现算。"""
    out: list[str] = []
    for key in LAW_KEYS:
        row = rows.get(key)
        if row:
            current = str(row.get("current") or "")
            if current:
                out.append(current.rstrip("/") + "/")
    return tuple(out)


def baseline_path(root: Path, rows: dict[str, dict] | None) -> Path | None:
    """基线件落位：键＋相对名（生成面键＋伴生相对名），不写字面位置。

    相对**给定仓根**（不是谁的引导件）——夹具仓（临时树）也能落自己的基线件。
    键表缺席或生成面键缺行 → ``None``（基线面未定，不猜）。
    """
    for key in GENERATED_KEYS:
        row = (rows or {}).get(key)
        if not row:
            continue
        current = str(row.get("current") or "").strip()
        if not current or current == ".":
            continue
        rel = str(PurePosixPath(current).joinpath(*BASELINE_PARTS))
        return Path(root) / rel
    return None


# ─────────────────────── 树与文件内容（git 只读） ───────────────────────

def git(root: Path, args: list[str], stdin: bytes | None = None) -> bytes:
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    proc = subprocess.run(["git", "-C", str(root), *args], input=stdin,
                          capture_output=True, env=env)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失败：{proc.stderr.decode('utf-8', 'replace')[:300]}")
    return proc.stdout


def tree_files(root: Path, rev: str) -> dict[str, str]:
    """某 rev 的文件表：``{仓根相对路径: blob sha}``。"""
    raw = git(root, ["ls-tree", "-r", "-z", rev])
    out: dict[str, str] = {}
    for rec in raw.split(b"\x00"):
        if not rec:
            continue
        meta, _, path_b = rec.partition(b"\t")
        parts = meta.split()
        if len(parts) < 3 or parts[1] != b"blob":
            continue
        out[path_b.decode("utf-8", "replace")] = parts[2].decode("ascii")
    return out


def index_files(root: Path) -> dict[str, str]:
    """暂存区文件表：``{路径: blob sha}``。"""
    raw = git(root, ["ls-files", "-s", "-z"])
    out: dict[str, str] = {}
    for rec in raw.split(b"\x00"):
        if not rec:
            continue
        meta, _, path_b = rec.partition(b"\t")
        parts = meta.split()
        if len(parts) < 3:
            continue
        out[path_b.decode("utf-8", "replace")] = parts[1].decode("ascii")
    return out


def worktree_files(root: Path) -> dict[str, str]:
    """工作树文件表：``{仓根相对路径: 内容 sha}``（受追踪件＋未忽略的未追踪件）。

    内容按盘上字节现算（不是 git 对象库里的那份）——工作树里的未提交改动是
    「盘上实况」，基线重生成要照它算（提交前就能重生成基线）。
    """
    raw = git(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"])
    out: dict[str, str] = {}
    for rec in raw.split(b"\x00"):
        if not rec:
            continue
        rel = rec.decode("utf-8", "replace")
        path = root / rel
        if not path.is_file():
            continue
        data = path.read_bytes()
        out[rel] = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
    return out


def read_worktree_blobs(root: Path, files: dict[str, str]) -> dict[str, bytes]:
    """工作树内容：按盘上字节读（不给 git 对象库）。"""
    out: dict[str, bytes] = {}
    for rel in files:
        path = root / rel
        if path.is_file():
            try:
                out[rel] = path.read_bytes()
            except OSError:
                continue
    return out


def read_blobs(root: Path, shas: dict[str, str]) -> dict[str, bytes]:
    """按 sha 批量取内容（一次 ``cat-file --batch``）。"""
    if not shas:
        return {}
    query = "".join(f"{sha}\n" for sha in dict.fromkeys(shas.values())).encode()
    raw = git(root, ["cat-file", "--batch"], stdin=query)
    out: dict[str, bytes] = {}
    pos = 0
    while pos < len(raw):
        nl = raw.find(b"\n", pos)
        if nl < 0:
            break
        header = raw[pos:nl].decode("utf-8", "replace").split()
        if len(header) < 3:
            pos = nl + 1
            continue
        size = int(header[2])
        sha = header[0]
        out[sha] = raw[nl + 1: nl + 1 + size]
        pos = nl + 1 + size + 1
    return {rel: out[sha] for rel, sha in shas.items() if sha in out}


# ─────────────────────── 判据一：各类命中（AST 级） ───────────────────────

class Ctx:
    """判据上下文：键表、例外表、布局段、法源前缀、搬迁行。

    键表缺席（主干形态无 ``core/paths.toml``）→ :attr:`key_table_absent` 置真、
    :attr:`key_table_reason` 记原因；依赖键表的类由入口报「未判」，键面数据一律空表
    （不许悄悄当空表报绿，也不许崩）。
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.rows, self.exceptions, self.key_table_reason = key_table(root)
        self.key_table_absent = self.rows is None
        self.rows = self.rows or {}  # 键表缺席＝空表（消费面统一空表语义；缺席信号只走旗）
        rows = self.rows
        #: 被扫树上的件路径集（乙判据的「留行」证据：树上有、键表里没登记 ⇒ 表没搬它＝留）
        self.tree_files: frozenset[str] = frozenset()
        #: 目录粒度的搬迁行（由文件级键行机械派生：同一目录下各件搬到同一新目录 ⇒ 该目录也搬）
        self.dir_relocations: list[tuple[str, str]] = _derive_dir_relocations(rows)
        self.segments = layout_segments(rows)
        self.law_prefixes = law_prefixes(rows)
        self.relocations: list[tuple[str, str]] = []
        for row in rows.values():
            cur = str(row.get("current") or "")
            tgt = str(row.get("target") or "")
            if cur and tgt and cur != tgt:
                self.relocations.append((cur, tgt))

    def is_law(self, rel: str) -> bool:
        return any(rel.startswith(prefix) for prefix in self.law_prefixes)

    def has_layout_prefix(self, value: str) -> bool:
        """字符串是否含仓内布局段（``段/…``）。"""
        if not value or len(value) > 400:
            return False
        for seg in self.segments:
            if f"/{seg}/" in value or value.startswith(f"{seg}/"):
                return True
        return False

    def is_segment_token(self, value: str) -> bool:
        return value in self.segments


def _const_str(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_file_name(node) -> bool:
    return isinstance(node, ast.Name) and node.id == "__file__"


def _rooted_at_file(node) -> bool:
    if _is_file_name(node):
        return True
    if isinstance(node, ast.Attribute):
        return _rooted_at_file(node.value)
    if isinstance(node, ast.Call):
        return _rooted_at_file(node.func) or any(_rooted_at_file(a) for a in node.args)
    return False


def _parent_chain(node) -> int:
    count = 0
    cur = node
    while isinstance(cur, ast.Attribute) and cur.attr == "parent":
        count += 1
        cur = cur.value
    return count


def _has_nested_dirname(call: ast.Call) -> bool:
    for arg in list(call.args) + [k.value for k in call.keywords]:
        for sub in ast.walk(arg):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) \
                    and sub.func.attr == "dirname":
                return True
    return False


def _exception_names(node) -> list[str]:
    out: list[str] = []
    if node is None:
        return out
    if isinstance(node, ast.Name):
        out.append(node.id)
    elif isinstance(node, ast.Attribute):
        out.append(node.attr)
    elif isinstance(node, ast.Tuple):
        for elt in node.elts:
            out.extend(_exception_names(elt))
    return out


class Aliases:
    """模块级别名追踪（补 R96.2② 缺口）：``NAME = PATHS.join(...)`` 后的 ``NAME / "x"`` 也算。"""

    def __init__(self) -> None:
        self.aliases: dict[str, tuple[str, tuple[str, ...]]] = {}
        self.tuples: dict[str, tuple[str, ...]] = {}

    def collect(self, tree: ast.Module) -> None:
        for stmt in tree.body:
            tgt = val = None
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 \
                    and isinstance(stmt.targets[0], ast.Name):
                tgt, val = stmt.targets[0].id, stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) \
                    and stmt.value is not None:
                tgt, val = stmt.target.id, stmt.value
            if not tgt or val is None:
                continue
            tup = self.literal_tuple(val)
            if tup is not None:
                self.tuples[tgt] = tup
                continue
            composed = self.composed_call(val)
            if composed is not None:
                self.aliases[tgt] = composed

    def literal_tuple(self, node) -> tuple[str, ...] | None:
        if not isinstance(node, (ast.Tuple, ast.List)):
            return None
        out: list[str] = []
        for elt in node.elts:
            value = self.value(elt)
            if value is None:
                return None
            out.extend(value)
        return tuple(out)

    def value(self, node) -> tuple[str, ...] | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return (node.value,)
        if isinstance(node, ast.Name):
            return self.tuples.get(node.id)
        if isinstance(node, ast.Starred):
            return self.value(node.value)
        if isinstance(node, (ast.Tuple, ast.List)):
            return self.literal_tuple(node)
        return None

    def composed_call(self, node) -> tuple[str, tuple[str, ...]] | None:
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            return None
        if node.func.attr not in ("join", "rel") or not node.args:
            return None
        key = _const_str(node.args[0])
        if key is None:
            return None
        parts: list[str] = []
        for arg in node.args[1:]:
            value = self.value(arg)
            if value is None:
                return None
            parts.extend(value)
        return key, tuple(parts)

    def from_alias(self, node) -> tuple[str, tuple[str, ...]] | None:
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if isinstance(node.left, ast.Name):
                base = self.aliases.get(node.left.id)
                part = _const_str(node.right)
                if base and part is not None:
                    return base[0], base[1] + (part,)
            return None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "joinpath" and isinstance(node.func.value, ast.Name):
            base = self.aliases.get(node.func.value.id)
            if base and node.args:
                part = _const_str(node.args[0])
                if part is not None:
                    return base[0], base[1] + (part,)
        return None


def composed_sites(tree: ast.Module, aliases: Aliases) -> list[tuple[int, str, tuple[str, ...]]]:
    """键＋相对名拼完整位置的调用点（认的调用形同 R96.2② 参考实现）。"""
    out: list[tuple[int, str, tuple[str, ...]]] = []
    seen: set[tuple[int, str, tuple[str, ...]]] = set()

    def add(line: int, key: str, parts: tuple[str, ...]) -> None:
        item = (line, key, parts)
        if item not in seen:
            seen.add(item)
            out.append(item)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            recv, name, args = node.func.value, node.func.attr, node.args
            if isinstance(recv, ast.Name) and recv.id in WAKE_RECEIVERS \
                    and name in WAKE_FUNCS:
                continue                       # 唤醒面取位＝新写法，不按「键＋相对名」判
            if name in ("join", "rel") and args:
                key = _const_str(args[0])
                if key is not None:
                    parts: list[str] = []
                    for arg in args[1:]:
                        value = aliases.value(arg)
                        if value is None:
                            parts = []
                            break
                        parts.extend(value)
                    if parts or len(args) == 1:
                        add(node.lineno, key, tuple(parts))
                elif len(args) == 1 and isinstance(args[0], ast.Starred):
                    value = aliases.value(args[0].value)
                    if value:
                        add(node.lineno, value[0], value[1:])
            elif name == "joinpath" and isinstance(recv, ast.Call) \
                    and isinstance(recv.func, ast.Attribute) and recv.func.attr in ("path", "get") \
                    and recv.args:
                key = _const_str(recv.args[0])
                if key is not None:
                    parts = []
                    for arg in args:
                        value = aliases.value(arg)
                        if value is None:
                            parts = []
                            break
                        parts.extend(value)
                    add(node.lineno, key, tuple(parts))
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            left = node.left
            if isinstance(left, ast.Call) and isinstance(left.func, ast.Attribute) \
                    and left.func.attr == "get" and left.args:
                key = _const_str(left.args[0])
                part = _const_str(node.right)
                if key is not None and part is not None:
                    add(node.lineno, key, (part,))
            composed = aliases.from_alias(node)
            if composed is not None:
                add(node.lineno, composed[0], composed[1])
    return out


def _wake_calls(tree) -> list:
    """树里的**唤醒面取位调用**（_wake／desk_wake 的 path／path_join／rel／path_unchecked／optional）。

    新写法的明文口径（B-28a）：这类调用的字符串实参**不是位置字面**，不计入任何既有类；
    实参里含「/」的（多段写进单参）另计 ``wake_segment_slash``——运行时 pathreg 必拒这种写法
    （「非法路径片段」），静态面原先无人报。
    """
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if isinstance(fn, ast.Attribute) and fn.attr in WAKE_FUNCS \
                and isinstance(fn.value, ast.Name) and fn.value.id in WAKE_RECEIVERS:
            out.append(node)
    return out


# ─────────────────── 用途判据（裁定 hardcoding-guard-scope §一 第一、二、三条） ───────────────────
#
# 只有「拿去定位仓内件」的串才算位置（`:class:`_UseFlow``）：
#   一、一个「看着像位置」的字面，要**流到**文件访问／仓内路径构造的汇点才计
#       （`:data:`_SINK_METHODS`` 等）；流不到的不计；判不出就照旧计（保守）。
#   二、``X / '段'`` 的基底由 ``tempfile.TemporaryDirectory()``／``mkdtemp()`` 派生的不计
#       ``segment_rebuild``；基底是形参／属性／动态根——判不出，照旧计。
#   三、字面是绝对路径、且不在仓根之下（也不落在任何键 ``current`` 之下）的不计
#       ``position_literal``。
# 三条都只放宽「不计」，不放宽任何「计」。流向只做**件内**（函数内＋模块级常量）。

#: 汇点：调用名（``Path(...)``／``open(...)``）。
_SINK_CALL_NAMES = ("Path", "open")
#: 汇点：方法名（接收者是什么都算——``read_text`` 之类本身就是文件访问）。
_SINK_METHODS = ("read_text", "read_bytes", "write_text", "write_bytes",
                 "glob", "rglob", "iterdir", "exists", "is_file", "is_dir",
                 "mkdir", "unlink", "rmdir", "rename")
#: 汇点：整模块调用（``shutil.*``／``os.path.*``／``sqlite3.connect``）。
_SINK_MODULES = ("shutil",)
#: 只转发 ``cwd=`` 的模块（``subprocess.*``）。
_CWD_MODULES = ("subprocess",)
#: 确定流不到文件访问的文本汇（报错文案、日志、断言消息——裁定 §一 第一条点名的几类）。
_TEXT_CALL_NAMES = ("print", "str", "repr", "format", "len", "ValueError", "RuntimeError",
                    "KeyError", "TypeError", "OSError", "SystemExit", "Exception",
                    "AssertionError", "NotImplementedError")
_TEXT_METHODS = ("debug", "info", "warning", "error", "critical", "exception",
                 "warn", "format", "add_note")
#: 临时目录基底（裁定 §一 第二条）。
_TEMPDIR_FUNCS = ("TemporaryDirectory", "mkdtemp")
#: 文本汇点闭集（R40-G1 笔一；裁定 §一 第一条「帮助文本不计」＋第一节第四条的文字面）：
#: ①argparse 文案位——``add_argument(...)`` 的 ``help=``、``ArgumentParser(...)`` 的
#: ``description=``／``epilog=``／``usage=``；②打印位——内建 ``print(...)`` 的实参、
#: ``sys.stdout.write(...)``／``sys.stderr.write(...)`` 的实参。
#: **R40-G2 笔一把「算不算汇点」收紧到拿得准**（见 :class:`_SinkEnv`）：件内任一绑定位绑过
#: ``print``／``sys`` 就不认打印位；``sys`` 只认模块级 ``import sys`` 且只此一个绑定；
#: 文案位要有 argparse 的导入、且 ``add_argument``／``ArgumentParser`` 没有别处绑定。
#: 落在这两类实参里的位置串不计；其余一律照旧判。
_PRINT_KWARGS: dict[str, tuple[str, ...]] = {
    "add_argument": ("help",),
    "ArgumentParser": ("description", "epilog", "usage"),
}
#: 打印位的两个可重绑定名字（有赋值／``def``／``import … as`` 就不是汇点）。
_PRINT_REBINDABLE = ("print", "sys")
#: 文案位的两个名字（R40-G2 笔一：件内别处绑定过就不是 argparse 的文案位）。
_TEXT_KW_NAMES = ("add_argument", "ArgumentParser")
#: 合法绑定的来源标记：模块级 ``import sys``（``sys`` 的唯一合法绑定）／argparse 的导入。
_BIND_SYS_IMPORT = "sys-import"
_BIND_ARGPARSE = "argparse"
_BIND_OTHER = "other"
#: 「干净件」判法（R40-G3 笔一）：件内出现任一动态写法，整件不算有打印位／文案位。
#: 逐条堵旁路是堵不完的（别名、字典形、``exec`` 全认不出），故反过来判——只认写法。
_DYNAMIC_CALL_NAMES = frozenset({
    "exec", "eval", "compile", "globals", "locals", "vars",
    "setattr", "delattr", "__import__",
})
_DYNAMIC_NAMES = frozenset({"builtins", "__builtins__", "importlib"})
_DYNAMIC_STMT_NODES = (ast.Delete, ast.Global, ast.Nonlocal) + (
    (ast.Match,) if hasattr(ast, "Match") else ())


class _Scope:
    """一个件内作用域（模块／函数／类）：名字→赋值右值（可多条，机械并集）。"""

    __slots__ = ("parent", "kind", "assigns", "params")

    def __init__(self, parent: "_Scope | None", kind: str) -> None:
        self.parent = parent
        self.kind = kind
        self.assigns: dict[str, list] = {}
        self.params: set[str] = set()

    def lookup(self, name: str) -> "_Scope | None":
        scope: _Scope | None = self
        while scope is not None:
            if name in scope.assigns:
                return scope
            scope = scope.parent
        return None


def _literals_inside(node) -> set[int]:
    """表达式里所有字符串常量的 ``id``（容器／拼接式一并收）。"""
    return {id(sub) for sub in ast.walk(node)
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str)}


def _target_names(node, out: list[str]) -> None:
    """赋值目标里的名字（含元组／列表解包、星号解包）。"""
    if isinstance(node, ast.Name):
        out.append(node.id)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for elt in node.elts:
            _target_names(elt, out)
    elif isinstance(node, ast.Starred):
        _target_names(node.value, out)


def _arg_names(args: ast.arguments) -> list[str]:
    """形参名（位置／仅位置／关键字／``*args``／``**kwargs``）。"""
    out = [a.arg for a in (args.posonlyargs + args.args + args.kwonlyargs)]
    if args.vararg:
        out.append(args.vararg.arg)
    if args.kwarg:
        out.append(args.kwarg.arg)
    return out


def _bindings(tree) -> list[tuple[str, str]]:
    """件内绑定清单：``[(名字, 来源)]``（R40-G2 笔一：绑定的覆盖面要全）。

    覆盖：赋值（含元组解包、海象、链式）、``for`` 目标、``with … as``、``except … as``、
    推导式目标、函数与 lambda 的形参名、``def``／``class`` 名、``import … as``、
    ``from … import``、``global``／``nonlocal`` 声明。

    来源只有三种：``sys-import``（模块级 ``import sys``——``sys`` 的唯一合法绑定）、
    ``argparse``（argparse 的导入带来的名字）、``other``（其余一切绑定）。
    """
    out: list[tuple[str, str]] = []
    module_body = {id(stmt) for stmt in tree.body}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names: list[str] = []
            for target in targets:
                _target_names(target, names)
            for name in names:
                out.append((name, _BIND_OTHER))
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            names = []
            _target_names(node.target, names)
            for name in names:
                out.append((name, _BIND_OTHER))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    names = []
                    _target_names(item.optional_vars, names)
                    for name in names:
                        out.append((name, _BIND_OTHER))
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                out.append((node.name, _BIND_OTHER))
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for gen in node.generators:
                names = []
                _target_names(gen.target, names)
                for name in names:
                    out.append((name, _BIND_OTHER))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.name, _BIND_OTHER))
            for name in _arg_names(node.args):
                out.append((name, _BIND_OTHER))
        elif isinstance(node, ast.Lambda):
            for name in _arg_names(node.args):
                out.append((name, _BIND_OTHER))
        elif isinstance(node, ast.ClassDef):
            out.append((node.name, _BIND_OTHER))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                if alias.name == "sys" and alias.asname in (None, "sys") \
                        and id(node) in module_body:
                    out.append((bound, _BIND_SYS_IMPORT))
                elif alias.name == "argparse":
                    out.append((bound, _BIND_ARGPARSE))
                else:
                    out.append((bound, _BIND_OTHER))
        elif isinstance(node, ast.ImportFrom):
            origin = _BIND_ARGPARSE if node.module == "argparse" else _BIND_OTHER
            for alias in node.names:
                out.append((alias.asname or alias.name, origin))
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                out.append((name, _BIND_OTHER))
    return out


def _assign_targets(node) -> list:
    if isinstance(node, ast.Assign):
        return list(node.targets)
    return [node.target]


def _unclean_file(tree) -> bool:
    """「干净件」判法（R40-G3 笔一）：件内出现下列**任一**写法，整件不算有打印位、也不算有文案位。

    逐个堵旁路堵不完（别名、字典形、``exec`` 一律认不出），故反过来判：只认写法、不看内容。
    上一单的 ``_dynamic_rebind``／``_stdout_stderr_assigned`` 并入本判断（只收紧）：

    ① 裸名字调用 ``exec``／``eval``／``compile``／``globals``／``locals``／``vars``／
       ``setattr``／``delattr``／``__import__``（带对象前缀的属性调用本来就不算汇点，不管）；
    ② 件内任何地方出现名字或属性 ``builtins``／``__builtins__``／``importlib``
       （含 ``import builtins``／``from builtins import …`` 这类导入面）；
    ③ 属性链里出现 ``sys.modules``；
    ④ ``del`` 语句、``match`` 语句、``global`` 语句、``nonlocal`` 语句（出现即算，不看内容）；
    ⑤ 对 ``sys.stdout``／``sys.stderr`` 的赋值（含 ``del`` 目标上的写入面）。
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in _DYNAMIC_CALL_NAMES:
            return True
        if isinstance(node, ast.Name) and node.id in _DYNAMIC_NAMES:
            return True
        if isinstance(node, ast.Attribute):
            if node.attr in _DYNAMIC_NAMES:
                return True
            if node.attr == "modules" and isinstance(node.value, ast.Name) \
                    and node.value.id == "sys":
                return True
            if node.attr in ("stdout", "stderr") \
                    and isinstance(node.value, ast.Name) and node.value.id == "sys" \
                    and not isinstance(node.ctx, ast.Load):
                return True
        if isinstance(node, _DYNAMIC_STMT_NODES):
            return True
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in _DYNAMIC_NAMES \
                        or (alias.asname or "") in _DYNAMIC_NAMES:
                    return True
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in _DYNAMIC_NAMES:
                return True
            for alias in node.names:
                if alias.name in _DYNAMIC_NAMES or (alias.asname or "") in _DYNAMIC_NAMES:
                    return True
    return False


def _rebound_print_names(tree) -> frozenset[str]:
    """件内把 ``print``／``sys`` 重新绑定的名字集（**绑定覆盖面要全**，见 :func:`_bindings`）。

    绑定了就不是内建打印位，``print(...)``／``sys.stdout.write(...)`` 照旧按未知调用判。
    例外：模块级 ``import sys`` 是 ``sys`` 的唯一合法绑定（它本身就是内建模块），不算重绑定。
    """
    return frozenset(name for name, origin in _bindings(tree)
                     if name in _PRINT_REBINDABLE and origin != _BIND_SYS_IMPORT)


class _SinkEnv:
    """件内绑定面：打印位／文案位**算不算汇点**（R40-G2 笔一＋R40-G3 笔一，只收紧）。

    三条（每条都要求「拿得准」才认汇点），且三条都先过 :func:`_unclean_file`：

    * ``print_ok``：件是干净件，且 ``print`` 是裸名字、件内**没有任何别处绑定它**
      （:func:`_bindings` 覆盖的全部绑定位）；
    * ``sys_ok``：件是干净件，且 ``sys`` 是裸名字、由**模块级** ``import sys`` 绑定、
      没有别的绑定；
    * ``text_kw_ok``：件是干净件，且有 argparse 的导入，且 ``add_argument``／
      ``ArgumentParser`` 这两个名字在件内没有 argparse 之外的绑定。
    """

    def __init__(self, tree) -> None:
        binds = _bindings(tree)
        unclean = _unclean_file(tree)
        self.print_ok = not any(name == "print" for name, _ in binds) and not unclean
        sys_origins = [origin for name, origin in binds if name == "sys"]
        self.sys_ok = (not unclean
                       and _BIND_SYS_IMPORT in sys_origins
                       and all(origin == _BIND_SYS_IMPORT for origin in sys_origins))
        has_argparse_import = any(origin == _BIND_ARGPARSE for _, origin in binds)
        stray = any(name in _TEXT_KW_NAMES and origin != _BIND_ARGPARSE
                    for name, origin in binds)
        self.text_kw_ok = has_argparse_import and not stray and not unclean

    def print_sink(self, call: ast.Call) -> bool:
        """``print(...)``／``sys.stdout.write(...)``／``sys.stderr.write(...)`` 算不算打印位。"""
        func = call.func
        if isinstance(func, ast.Name):
            return func.id == "print" and self.print_ok
        if isinstance(func, ast.Attribute) and func.attr == "write":
            recv = func.value
            if isinstance(recv, ast.Attribute) and recv.attr in ("stdout", "stderr") \
                    and isinstance(recv.value, ast.Name) and recv.value.id == "sys":
                return self.sys_ok
        return False



def _literal_sink_kwargs(call: ast.Call) -> tuple[str, ...]:
    """这个调用的哪些关键字实参是**文本汇点**（argparse 文案位；闭集）。

    名字层面取 ``add_argument``／``ArgumentParser``（``p.add_argument(...)`` 与
    ``argparse.ArgumentParser(...)`` 都算「真 argparse 文案位」）；**认不认**这条
    汇点由 :attr:`_SinkEnv.text_kw_ok` 定（件内要有 argparse 的导入、且这两个名字
    没有 argparse 之外的绑定）。
    """
    func = call.func
    name = func.attr if isinstance(func, ast.Attribute) else (
        func.id if isinstance(func, ast.Name) else "")
    return _PRINT_KWARGS.get(name, ())


class _UseFlow:
    """件内流向判定：字面→汇点／文本／判不出 三态（裁定 §一 第一条）。"""

    def __init__(self, tree: ast.Module) -> None:
        self.tree = tree
        self._scopes: dict[int, _Scope] = {}
        self._node_scope: dict[int, _Scope] = {}
        self._uses: list[tuple[str, _Scope, str]] = []
        self._forced: set[int] = set()
        self._sink: set[int] = set()
        self._rebound = _rebound_print_names(tree)   # print／sys 重绑定（笔一：绑了就不是汇点）
        self._sinkenv = _SinkEnv(tree)               # 打印位／文案位算不算汇点（R40-G2 笔一）
        self.module = _Scope(None, "module")
        self._collect_body(tree.body, self.module)
        self._walk_body(tree.body, self.module)
        self._counted = self._decide()

    # ── 第一遍：作用域与赋值 ──────────────────────────────────────────
    def _collect_body(self, body, scope: _Scope) -> None:
        for stmt in body:
            self._collect_stmt(stmt, scope)

    def _collect_stmt(self, stmt, scope: _Scope) -> None:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in stmt.decorator_list:
                self._collect_expr(dec, scope)
            self._collect_defaults(stmt.args, scope)
            inner = _Scope(scope, "function")
            for arg in (stmt.args.posonlyargs + stmt.args.args + stmt.args.kwonlyargs):
                inner.params.add(arg.arg)
            if stmt.args.vararg:
                inner.params.add(stmt.args.vararg.arg)
            if stmt.args.kwarg:
                inner.params.add(stmt.args.kwarg.arg)
            self._scopes[id(stmt)] = inner
            self._collect_body(stmt.body, inner)
            return
        if isinstance(stmt, ast.ClassDef):
            for base in stmt.bases:
                self._collect_expr(base, scope)
            for dec in stmt.decorator_list:
                self._collect_expr(dec, scope)
            inner = _Scope(scope, "class")
            self._scopes[id(stmt)] = inner
            self._collect_body(stmt.body, inner)
            return
        if isinstance(stmt, ast.Assign):
            self._record(stmt.targets, stmt.value, scope)
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            self._record([stmt.target], stmt.value, scope)
        elif isinstance(stmt, ast.AugAssign):
            self._record([stmt.target], stmt.value, scope)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                if item.optional_vars is not None:
                    self._record([item.optional_vars], item.context_expr, scope)
        for child in ast.iter_child_nodes(stmt):
            if isinstance(child, ast.stmt):
                self._collect_stmt(child, scope)
            elif isinstance(child, ast.expr):
                self._collect_expr(child, scope)

    def _collect_defaults(self, args: ast.arguments, scope: _Scope) -> None:
        for default in list(args.defaults) + [d for d in args.kw_defaults if d is not None]:
            self._collect_expr(default, scope)

    def _collect_expr(self, expr, scope: _Scope) -> None:
        if isinstance(expr, ast.Lambda):
            for default in self._lambda_defaults(expr.args):
                self._collect_expr(default, scope)
            inner = _Scope(scope, "function")
            for arg in (expr.args.posonlyargs + expr.args.args + expr.args.kwonlyargs):
                inner.params.add(arg.arg)
            self._scopes[id(expr)] = inner
            self._collect_expr(expr.body, inner)
            return
        self._node_scope[id(expr)] = scope
        for child in ast.iter_child_nodes(expr):
            if isinstance(child, ast.expr):
                self._collect_expr(child, scope)

    @staticmethod
    def _lambda_defaults(args: ast.arguments) -> list:
        return list(args.defaults) + [d for d in args.kw_defaults if d is not None]

    def _record(self, targets, value, scope: _Scope) -> None:
        if scope.kind == "class":                   # 类属性＝存进类 → 照旧计
            self._forced |= _literals_inside(value)
        for target in targets:
            if isinstance(target, ast.Name):
                scope.assigns.setdefault(target.id, []).append(value)
            elif isinstance(target, (ast.Tuple, ast.List)):
                self._record(list(target.elts), value, scope)
            else:                                   # 存进对象／类属性 → 照旧计
                self._forced |= _literals_inside(value)

    # ── 第二遍：用途（把实参按汇点／文本／判不出分三态） ────────────────
    def _walk_body(self, body, scope: _Scope) -> None:
        for stmt in body:
            self._walk_stmt(stmt, scope)

    def _walk_stmt(self, stmt, scope: _Scope) -> None:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in stmt.decorator_list:
                self._walk_expr(dec, scope, "text")
            for default in self._defaults(stmt.args):
                self._walk_expr(default, scope, "sink")      # 形参默认值＝跨函数，照旧计
            self._walk_body(stmt.body, self._scopes.get(id(stmt), scope))
            return
        if isinstance(stmt, ast.ClassDef):
            for base in stmt.bases:
                self._walk_expr(base, scope, "text")
            for dec in stmt.decorator_list:
                self._walk_expr(dec, scope, "text")
            self._walk_body(stmt.body, self._scopes.get(id(stmt), scope))
            return
        if isinstance(stmt, ast.Assign):
            if any(not isinstance(t, ast.Name) for t in stmt.targets):
                self._walk_expr(stmt.value, scope, "sink")   # 存进对象／类属性
            else:
                self._walk_expr(stmt.value, scope, "defer")
            for target in stmt.targets:                      # 容器键／属性名里的字面＝判不出
                if not isinstance(target, ast.Name):
                    self._walk_expr(target, scope, "unknown")
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            if isinstance(stmt.target, ast.Name):
                self._walk_expr(stmt.value, scope, "defer")
            else:
                self._walk_expr(stmt.value, scope, "sink")
        elif isinstance(stmt, ast.AugAssign):
            self._walk_expr(stmt.value, scope, "sink")
        elif isinstance(stmt, ast.Return) and stmt.value is not None:
            self._walk_expr(stmt.value, scope, "sink")       # 被 return＝判不出，照旧计
        elif isinstance(stmt, ast.Raise):
            if stmt.exc is not None:
                self._walk_expr(stmt.exc, scope, "text")     # 报错文案
            if stmt.cause is not None:
                self._walk_expr(stmt.cause, scope, "text")
        elif isinstance(stmt, ast.Assert):
            self._walk_expr(stmt.test, scope, "text")
            if stmt.msg is not None:
                self._walk_expr(stmt.msg, scope, "text")
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            self._walk_expr(stmt.iter, scope, "unknown")     # 元素逃到循环变量＝判不出
            self._walk_body(stmt.body, scope)
            self._walk_body(stmt.orelse, scope)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                self._walk_expr(item.context_expr, scope, "defer")
            self._walk_body(stmt.body, scope)
        elif isinstance(stmt, (ast.If, ast.While)):
            self._walk_expr(stmt.test, scope, "text")
            self._walk_body(stmt.body, scope)
            self._walk_body(stmt.orelse, scope)
        elif isinstance(stmt, ast.Try) or type(stmt).__name__ in ("TryStar",):
            self._walk_body(stmt.body, scope)
            for handler in stmt.handlers:
                if handler.type is not None:
                    self._walk_expr(handler.type, scope, "text")
                self._walk_body(handler.body, scope)
            self._walk_body(stmt.orelse, scope)
            self._walk_body(stmt.finalbody, scope)
        elif isinstance(stmt, ast.Match):
            self._walk_expr(stmt.subject, scope, "text")
            for case in stmt.cases:
                self._walk_body(case.body, scope)
        else:
            for child in ast.iter_child_nodes(stmt):
                if isinstance(child, ast.expr):
                    self._walk_expr(child, scope, "defer")
                elif isinstance(child, ast.stmt):
                    self._walk_stmt(child, scope)

    def _defaults(self, args: ast.arguments) -> list:
        return list(args.defaults) + [d for d in args.kw_defaults if d is not None]

    def _walk_expr(self, expr, scope: _Scope, mode: str) -> None:
        # 模式五态：``sink``（汇点实参，计）／``unknown``（判不出，计）／
        # ``text``（文本汇，不计）／``textprint``（打印位实参：整段表达式按文本走，不计）／
        # ``defer``（赋值右值——此刻不计，等名字被用到再追）。
        if isinstance(expr, ast.Constant):
            if mode in ("sink", "unknown") and isinstance(expr.value, str):
                self._sink.add(id(expr))
            return
        if isinstance(expr, ast.Name):
            if mode in ("sink", "unknown"):
                self._uses.append((expr.id, scope, mode))
            return
        if isinstance(expr, ast.JoinedStr):
            for value in expr.values:
                self._walk_expr(value, scope, mode)
            return
        if isinstance(expr, ast.FormattedValue):
            self._walk_expr(expr.value, scope, mode)
            if expr.format_spec is not None:
                self._walk_expr(expr.format_spec, scope, "text")
            return
        if isinstance(expr, ast.Call):
            kind, _cwd = _classify_call(expr, self._rebound, self._sinkenv)
            text_kwargs = _literal_sink_kwargs(expr)
            if kind == "sink":
                inner = "sink"
            elif kind == "cwd":
                inner = "text"            # subprocess 只认 cwd=：命令实参不是位置
            elif kind == "text":
                if self._sinkenv.print_sink(expr) and mode != "sink":
                    inner = "textprint"   # 打印位：实参整段按文本走（内层未知调用不翻回计）
                else:
                    # 文本汇在汇点里（如 ``X / str(名)``）仍是路径构造的一环。
                    inner = "sink" if mode == "sink" else "text"
            elif mode == "textprint":
                inner = "textprint"       # 打印位里再套的未知调用：仍是打印文案
            else:
                inner = "unknown"
            for arg in expr.args:
                self._walk_expr(arg, scope, inner)
            for kw in expr.keywords:
                if kw.arg is not None and kw.arg in text_kwargs and self._sinkenv.text_kw_ok:
                    self._walk_expr(kw.value, scope, "textprint")   # argparse 文案位
                elif kind == "cwd" and kw.arg == "cwd":
                    self._walk_expr(kw.value, scope, "sink")
                else:
                    self._walk_expr(kw.value, scope, inner)
            self._walk_expr(expr.func, scope, inner)
            return
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div):
            self._walk_expr(expr.left, scope, "sink")
            self._walk_expr(expr.right, scope, "sink")
            return
        if isinstance(expr, ast.BinOp):
            self._walk_expr(expr.left, scope, mode)
            self._walk_expr(expr.right, scope, mode)
            return
        if isinstance(expr, ast.Compare):
            self._walk_expr(expr.left, scope, "text")
            for comp in expr.comparators:
                self._walk_expr(comp, scope, "text")
            return
        if isinstance(expr, ast.BoolOp):
            inner = "sink" if mode == "sink" else "text"     # ``或``的另一支可能就是路径
            for value in expr.values:
                self._walk_expr(value, scope, inner)
            return
        if isinstance(expr, ast.UnaryOp):
            self._walk_expr(expr.operand, scope, "text")
            return
        if isinstance(expr, (ast.Tuple, ast.List, ast.Set)):
            inner = mode if mode in ("sink", "defer", "textprint") else "unknown"
            for elt in expr.elts:
                self._walk_expr(elt, scope, inner)
            return
        if isinstance(expr, ast.Dict):
            inner = mode if mode in ("sink", "defer", "textprint") else "unknown"
            for key in expr.keys:
                if key is not None:
                    self._walk_expr(key, scope, inner)
            for value in expr.values:
                self._walk_expr(value, scope, inner)
            return
        if isinstance(expr, ast.Subscript):
            self._walk_expr(expr.value, scope, mode)
            # 容器键：写进容器（判不出）的键照旧计；读用／文本用不计。
            self._walk_expr(expr.slice, scope, "unknown" if mode == "unknown" else "text")
            return
        if isinstance(expr, ast.Starred):
            self._walk_expr(expr.value, scope, mode)
            return
        if isinstance(expr, ast.IfExp):
            self._walk_expr(expr.test, scope, "text")
            self._walk_expr(expr.body, scope, mode)
            self._walk_expr(expr.orelse, scope, mode)
            return
        if isinstance(expr, ast.NamedExpr):
            self._walk_expr(expr.value, scope, mode)
            return
        if isinstance(expr, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            for gen in expr.generators:
                self._walk_expr(gen.iter, scope, "unknown")
                for cond in gen.ifs:
                    self._walk_expr(cond, scope, "text")
            self._walk_expr(expr.elt, scope, "unknown")
            return
        if isinstance(expr, ast.DictComp):
            self._walk_expr(expr.key, scope, "unknown")
            self._walk_expr(expr.value, scope, "unknown")
            for gen in expr.generators:
                self._walk_expr(gen.iter, scope, "unknown")
            return
        if isinstance(expr, ast.Attribute):
            # 读属性本身不构成流向：汇点里把接收者带成汇点，判不出的带成判不出，
            # 其余（文本／待定）不下传成「计」。
            inner = mode if mode in ("sink", "unknown", "defer") else "text"
            self._walk_expr(expr.value, scope, inner)
            return
        if isinstance(expr, (ast.Yield, ast.YieldFrom, ast.Await)):
            for child in ast.iter_child_nodes(expr):
                if isinstance(child, ast.expr):
                    self._walk_expr(child, scope, "sink")    # 逃出去＝判不出，照旧计
            return
        for child in ast.iter_child_nodes(expr):
            if isinstance(child, ast.expr):
                self._walk_expr(child, scope, mode)

    # ── 判定 ─────────────────────────────────────────────────────────
    def _reachable(self, node, scope: _Scope, seen: set) -> set[int]:
        """表达式（含其变量／容器／拼接式）能带到的字符串常量。"""
        out = _literals_inside(node)
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name):
                owner = scope.lookup(sub.id)
                if owner is None:
                    continue
                key = (id(owner), sub.id)
                if key in seen:
                    continue
                seen.add(key)
                for value in owner.assigns[sub.id]:
                    out |= self._reachable(value, owner, seen)
        return out

    def _read_names(self) -> set[str]:
        """件内所有以取值方式出现的名字（`ast.Load`）＝「被读过」。"""
        return {node.id for node in ast.walk(self.tree)
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}

    def _decide(self) -> set[int]:
        counted = set(self._forced) | set(self._sink)
        # 模块级名字件内从未被读＝判不出（模块级名字可被别的件 import 拿去拼路径，
        # 件内流向做不出结论）→ 照旧计（裁定 hardcoding-guard-scope §一 第三条）。
        # 函数内局部名字出不了函数，赋了从不读＝确定流不到汇点，维持不计。
        read = self._read_names()
        for name in self.module.assigns:
            if name not in read:
                counted |= self._reachable_name(self.module, name)
        for name, scope, _mode in self._uses:
            owner = scope.lookup(name)
            if owner is None:
                continue
            if owner is not scope:
                # 跨函数／跨作用域取用（含模块级常量在函数里用）＝判不出，照旧计。
                counted |= self._reachable_name(owner, name)
                continue
            for value in owner.assigns[name]:
                counted |= self._reachable(value, owner, set())
        return counted

    def _reachable_name(self, owner: _Scope, name: str) -> set[int]:
        out: set[int] = set()
        for value in owner.assigns.get(name, []):
            out |= self._reachable(value, owner, {(id(owner), name)})
        return out

    # ── 对外：字面是否计 ─────────────────────────────────────────────
    def counts(self, node) -> bool:
        """这个字符串字面是否「流到汇点」或「判不出」（→ 计）。"""
        return id(node) in self._counted

    def tempdir_derived(self, node) -> bool:
        """表达式是否由 ``tempfile.TemporaryDirectory()``／``mkdtemp()`` 派生（→ 不计拼段）。"""
        scope = self._node_scope.get(id(node)) or self.module
        return _derives_from_tempdir(node, scope, set())


def _classify_call(call: ast.Call,
                   rebound: frozenset[str] = frozenset(),
                   sinkenv: "_SinkEnv | None" = None) -> tuple[str, bool]:
    """调用分四态：``sink``（汇点）／``cwd``（只认 ``cwd=``）／``text``（文本汇）／``unknown``。

    ``rebound`` ＝件内被重新绑定的 ``print``／``sys`` 名字集；``sinkenv`` 给出来时，
    ``print``／``sys.stdout|stderr.write`` 还要过 :class:`_SinkEnv` 的「拿得准」判：
    认不出是内建打印位（形参遮住、``globals()`` 改绑、``sys.stdout`` 被赋值……）
    就按未知调用判——位置串照旧计（R40-G2 笔一，只收紧）。
    """
    func = call.func
    if isinstance(func, ast.Name):
        if func.id in _SINK_CALL_NAMES:
            return "sink", False
        if func.id in _TEXT_CALL_NAMES:
            if func.id == "print" and (func.id in rebound
                                       or (sinkenv is not None and not sinkenv.print_ok)):
                return "unknown", False
            return "text", False
        return "unknown", False
    if isinstance(func, ast.Attribute):
        attr = func.attr
        recv = func.value
        if attr in _SINK_METHODS:
            return "sink", False
        if isinstance(recv, ast.Name):
            if recv.id in _SINK_MODULES:
                return "sink", False
            if recv.id in _CWD_MODULES:
                return "cwd", True
            if recv.id == "sqlite3" and attr == "connect":
                return "sink", False
            if recv.id == "pathlib" and attr == "Path":
                return "sink", False
            if recv.id == "sys" and attr == "exit":
                if "sys" in rebound:
                    return "unknown", False
                return "text", False
        if isinstance(recv, ast.Attribute) and recv.attr == "path" \
                and isinstance(recv.value, ast.Name) and recv.value.id == "os":
            return "sink", False
        if attr in _TEXT_METHODS:
            return "text", False
        if attr == "write" and isinstance(recv, ast.Attribute) \
                and recv.attr in ("stderr", "stdout"):
            if "sys" in rebound or (sinkenv is not None and not sinkenv.sys_ok):
                return "unknown", False
            return "text", False
    return "unknown", False


def _derives_from_tempdir(node, scope: _Scope, seen: set) -> bool:
    """``Path(tds)``／``Path(tmp)`` 这类一步包装、以及由它再赋值的名字。"""
    if isinstance(node, ast.Call):
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else (
            func.id if isinstance(func, ast.Name) else "")
        if name in _TEMPDIR_FUNCS:
            return True
        if name in ("Path", "str") and node.args and not node.keywords:
            return _derives_from_tempdir(node.args[0], scope, seen)
        return False
    if isinstance(node, ast.Name):
        key = (id(scope), node.id)
        if key in seen:
            return False
        seen.add(key)
        owner = scope.lookup(node.id)
        if owner is None or owner is not scope:
            return False                          # 形参／属性／跨作用域＝判不出
        return any(_derives_from_tempdir(value, owner, seen)
                   for value in owner.assigns.get(node.id, []))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _derives_from_tempdir(node.left, scope, seen)
    if isinstance(node, ast.Attribute):
        return False
    return False


def outside_repo(value: str, ctx: "Ctx") -> bool:
    """绝对路径且不在仓根之下（也不落在任何键 ``current`` 之下）→ 不是仓内位置（§一 第三条）。"""
    text = value.strip()
    if not text:
        return False
    posix = text.replace("\\", "/")
    if not (posix.startswith("/") or re.match(r"^[A-Za-z]:/", posix)):
        return False
    root_text = str(ctx.root).rstrip("/")
    if root_text and (posix == root_text or posix.startswith(root_text + "/")):
        return False                              # 本检出的仓根之下
    parts = [part for part in posix.split("/") if part]
    for start in range(len(parts)):
        rel = "/".join(parts[start:])
        if ctx.has_layout_prefix(rel) or ctx.has_layout_prefix(rel + "/"):
            return False                          # 后缀对上仓内布局段（别的检出／生产路径指回仓内）
        for row in ctx.rows.values():
            current = str(row.get("current") or "")
            if current and current != "." and (
                    rel == current or rel.startswith(current.rstrip("/") + "/")):
                return False
    return True


def scan_python(rel: str, text: str, ctx: Ctx) -> dict[str, list[tuple[int, str]]]:
    """扫一个 Python 件：``{类: [(行号, 证据)]}``。

    legacy 引导两行（ZCode 裁的登记在册例外）：命中行若**逐字**是那两行之一，且该件
    还没用过该行 → 豁免（每件至多一段、每行至多一次；第二段即红）。
    """
    hits: dict[str, list[tuple[int, str]]] = {}

    def add(cls: str, line: int, evidence: str) -> None:
        hits.setdefault(cls, []).append((line, evidence))

    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        add("level_count", 0, f"unparseable: {exc}")
        return hits

    raw_lines = {i + 1: raw for i, raw in enumerate(text.splitlines())}
    legacy_used: set[str] = set()
    legacy_lines = _legacy_guide_exempt(raw_lines, legacy_used)

    aliases = Aliases()
    aliases.collect(tree)

    # 用途判据（裁定 §一 第一、二、三条）：只算「拿去定位仓内件」的串——按需现判一次。
    flow_box: dict[str, _UseFlow] = {}

    def flow() -> _UseFlow:
        if "f" not in flow_box:
            flow_box["f"] = _UseFlow(tree)
        return flow_box["f"]

    # 唤醒面调用的字符串实参（新写法）＝不是位置字面；含「/」的另计 wake_segment_slash。
    wake_calls = _wake_calls(tree)
    wake_arg_nodes = set()
    for call in wake_calls:
        for arg in call.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                wake_arg_nodes.add(id(arg))
        for arg in call.args:
            value = _const_str(arg)
            if value is not None and "/" in value:
                add("wake_segment_slash", call.lineno,
                    f"唤醒面调用实参含斜杠（多段写进单参）{value!r}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value
            if id(node) in wake_arg_nodes:
                continue                       # 新写法的键／片段不是位置字面
            if ctx.has_layout_prefix(value):
                if outside_repo(value, ctx):
                    continue                   # 仓外绝对路径不是仓内位置（§一 第三条）
                if not flow().counts(node):
                    continue                   # 流不到文件访问／仓内路径构造（§一 第一条）
                add("position_literal", node.lineno, f"位置串字面量 {value!r}")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            right = _const_str(node.right)
            if right is not None and ctx.is_segment_token(right) \
                    and not flow().tempdir_derived(node.left):
                add("segment_rebuild", node.lineno, f"路径分段表达式 / {right!r}")
        elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) \
                and node.value.attr == "parents":
            add("level_count", node.lineno, "parents[N] 数层级")
        elif isinstance(node, ast.Attribute) and node.attr == "parent":
            chain = _parent_chain(node)
            if chain >= 2:
                add("level_count", node.lineno, f".parent 连写 {chain} 段")
            elif _rooted_at_file(node.value):
                add("level_count", node.lineno, "对 __file__ 取 .parent 再往上找")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = _const_str(node.left)
            right = _const_str(node.right)
            if left is not None and right is not None:
                joined = left + right
                if ctx.has_layout_prefix(joined):
                    add("segment_rebuild", node.lineno, f"拆段重拼 {joined!r}")
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute) and fn.attr == "dirname":
                if _has_nested_dirname(node):
                    add("level_count", node.lineno, "dirname 套两层及以上")
                if any(_is_file_name(a) for a in node.args):
                    add("level_count", node.lineno, "对 __file__ 取 dirname")
            if isinstance(fn, ast.Attribute) and fn.attr == "resolve_rel":
                add("resolve_rel_pin", node.lineno,
                    "resolve_rel(...) 假按键：先按键取串再按老位置钉回")
            if isinstance(fn, ast.Name) and fn.id == "getattr" and len(node.args) >= 3:
                fallback = _const_str(node.args[2])
                if fallback is not None and ctx.has_layout_prefix(fallback):
                    add("getattr_fallback", node.lineno, f"getattr 兜底值 {fallback!r}")
            if isinstance(fn, ast.Attribute) and fn.attr in ("setdefault", "__setitem__"):
                target = node.func.value
                if isinstance(target, ast.Attribute) and target.attr == "environ" \
                        and isinstance(target.value, ast.Name) and target.value.id == "os" \
                        and node.args:
                    name = _const_str(node.args[0])
                    if name and name.startswith("SIH_"):
                        _check_env_override(ctx, name, node.lineno, add)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Subscript) and isinstance(tgt.value, ast.Attribute) \
                        and tgt.value.attr == "environ" and isinstance(tgt.value.value, ast.Name) \
                        and tgt.value.value.id == "os":
                    name = _const_str(tgt.slice)
                    if name and name.startswith("SIH_"):
                        _check_env_override(ctx, name, node.lineno, add)

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            names = _exception_names(node.type)
            if not any("PathregError" in n for n in names):
                continue
            reassigned = False
            reraised = False
            for stmt in ast.walk(node):
                if isinstance(stmt, ast.Assign):
                    for tgt in stmt.targets:
                        if isinstance(tgt, ast.Name):
                            reassigned = True
                if isinstance(stmt, ast.Raise):
                    reraised = True
            if reassigned and not reraised:
                add("pathreg_error_swallow", node.lineno, "except PathregError 后换路径/置 None 继续")

    # 「读件前须查件」这一类（R202）：按**类的本意**判，不整体排除唤醒面。
    #   查件形＝缺件即抛（pathreg.get → PathregError "missing_path"）：path／path_join；
    #   不查件形＝只解析或回 None：path_unchecked／optional；
    #   rel 只回仓根相对串、不碰盘 ⇒ 不在这一类的话下。
    # 接收者是唤醒面（按名认：_wake／desk_wake）时：查件形接读件＝已走查件取法，不计入；
    # 不查件形接读件＝计入。接收者是登记面（PATHS 之类）时一律照旧。
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args:
            fn = node.func
            wake_recv = isinstance(fn.value, ast.Name) and fn.value.id in WAKE_RECEIVERS
            if fn.attr in ("path", "path_join"):
                if wake_recv:
                    continue        # 唤醒面的查件形：已走查件取法，不计入（R202）
            elif fn.attr in ("path_unchecked", "optional"):
                if not wake_recv:
                    continue        # 不查件形只对唤醒面判（R202）
            elif fn.attr != "path":
                continue
            if _path_result_is_read(tree, node):
                add("path_read_required", node.lineno,
                    "path() 结果被拿来读件（只许写入目标／缺件如实报缺）")

    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            left = node.left
            if isinstance(left, ast.Name) and left.id in ROOT_VARS \
                    and not isinstance(node.right, ast.Constant):
                add("root_var_concat", node.lineno, f"仓根变量 {left.id} / 变量（手拼路径）")

    for line, key, parts in composed_sites(tree, aliases):
        add("key_rel_composed", line, f"{key}+{'/'.join(parts)}")

    # legacy 引导两行：命中落在那两行上 → 豁免（每件至多一段、每行至多一次）。
    if legacy_lines:
        for cls, items in list(hits.items()):
            keep = [(ln, ev) for ln, ev in items if not (ln in legacy_lines and cls in LEGACY_GUIDE_CLASSES)]
            if keep:
                hits[cls] = keep
            else:
                del hits[cls]
    return hits


def _check_env_override(ctx: "Ctx", name: str, line: int, add) -> None:
    """位置覆盖只认登记了的（R96.2③）：给**没有 env 栏**的键设 ``SIH_*``＝违规。

    键的默认环境变量名＝``SIH_<键 id 大写>``；若该键的 ``env`` 栏为空，
    则该环境变量**未在路径源件登记**——代码去设它＝绕过登记（零容忍）。
    """
    key_id = name[len("SIH_"):].lower()
    row = ctx.rows.get(key_id)
    if row is None:
        return
    if str(row.get("env") or "").strip():
        return
    add("env_override", line, f"给没有 env 栏的键 {key_id!r} 设 {name!r}（位置覆盖只认登记了的）")


def _path_result_is_read(tree: ast.Module, call: ast.Call) -> bool:
    """``path()`` 的结果是否被拿来读件（``.read_text()``／``open(...)``）。"""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("read_text", "read_bytes") and node.func.value is call:
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "open" and node.args and node.args[0] is call:
            return True
    return False


# ─────────────────────── 判据二：甲／乙 严判（R96.2②） ───────────────────────

def _seg_prefix(prefix: str, full: str) -> bool:
    return full == prefix or full.startswith(prefix + "/")




def _derive_dir_relocations(rows: dict[str, dict]) -> list[tuple[str, str]]:
    """由文件级键行机械派生**父目录粒度**的搬迁行（甲判据需要「前缀被搬走」那一层）。

    派生条件（机械、可复算）：
      1. 该键行 ``current != target``（真搬）；
      2. 源与目标的**末段同名**（``a/b/x`` → ``c/d/x`` ⇒ 父目录 ``a/b`` → ``c/d``）；
      3. 同一父目录**至少两行**且**一致**搬到同一目标父目录（不一致或只有一行 ⇒ 不派生
         ——无唯一去处，不猜）；
      4. 该父目录**本身没有**键行（若已登记 ⇒ 表已对它另有说法，不派生）。
    """
    cands: dict[str, dict[str, int]] = {}
    for row in rows.values():
        cur = str(row.get("current") or "")
        tgt = str(row.get("target") or "")
        if not cur or not tgt or cur == tgt:
            continue
        cur_parts = cur.split("/")
        tgt_parts = tgt.split("/")
        if len(cur_parts) < 2 or len(tgt_parts) < 2:
            continue
        if cur_parts[-1] != tgt_parts[-1]:
            continue
        src_dir = "/".join(cur_parts[:-1])
        dst_dir = "/".join(tgt_parts[:-1])
        if src_dir == dst_dir:
            continue
        cands.setdefault(src_dir, {}).setdefault(dst_dir, 0)
        cands[src_dir][dst_dir] += 1
    registered = {str(r.get("current") or "") for r in rows.values()}
    out: list[tuple[str, str]] = []
    for src_dir, targets in sorted(cands.items()):
        if src_dir in registered:
            continue
        best = sorted(targets.items(), key=lambda kv: (-kv[1], kv[0]))
        if len(best) == 1 and best[0][1] >= 2:
            out.append((src_dir, best[0][0]))
    return out


def _has_stay_under(ctx: "Ctx", L: str) -> bool:
    """L 底下有没有「留」的行（乙判据：底下有留行即合法）。

    留行证据两条：
      1. 键表里登记在 L 底下、且 ``current == target`` 的行（表上明确说它不搬）；
      2. 被扫树上有件落在 L 底下、而键表**没登记**它 ⇒ 表上没搬它＝留。
    """
    for row in ctx.rows.values():
        cur = str(row.get("current") or "")
        tgt = str(row.get("target") or cur)
        if cur and cur != L and _seg_prefix(L, cur) and cur == tgt:
            return True
    registered_paths = {str(r.get("current") or "") for r in ctx.rows.values()}
    prefix = L.rstrip("/") + "/"
    for rel in ctx.tree_files:
        if rel.startswith(prefix) and rel not in registered_paths:
            return True
    return False


def judge_composed(key: str, parts: tuple[str, ...], ctx: Ctx) -> str | None:
    """键＋相对名位置的甲／乙严判：违规返回证据，否则 ``None``。

    甲（被搬走的前缀）：搬迁表里有一行要搬走这个凑出来位置的一段前缀，而代码的实去处没跟着变。
    乙（搬完分家）：凑出来的是目录、表上登记在它底下的行全被搬走（底下有「留」的行即合法）。
    """
    row = ctx.rows.get(key)
    if row is None:
        return None
    cur = str(row.get("current") or ".")
    tgt = str(row.get("target") or cur)
    L = str(PurePosixPath(cur).joinpath(*parts)) if parts else str(PurePosixPath(cur))
    T = str(PurePosixPath(tgt).joinpath(*parts)) if parts else str(PurePosixPath(tgt))

    best: tuple[str, str] | None = None
    for old, new in list(ctx.relocations) + list(ctx.dir_relocations):
        if old != new and _seg_prefix(old, L):
            if best is None or len(old) > len(best[0]):
                best = (old, new)
    if best is not None:
        old, new = best
        expect = new + L[len(old):]
        if T != expect:
            return f"甲 被搬走的前缀：现 {L}／应去 {expect}（搬迁行 {old}→{new}）／实去 {T}"

    under = [(str(r.get("current") or ""), str(r.get("target") or r.get("current") or ""))
             for r in ctx.rows.values()
             if str(r.get("current") or "") != L and _seg_prefix(L, str(r.get("current") or ""))]
    if under and all(not _seg_prefix(T, new) for _, new in under) \
            and not _has_stay_under(ctx, L):
        old, new = under[0]
        return (f"乙 搬完分家：代码目录 {L}／表把其下 {len(under)} 行搬走"
                f"（如 {old}→{new}）／实去 {T}")
    return None


# ─────────────────────── 判据三：法源位置串与命令串 ───────────────────────

def scan_law(rel: str, text: str, ctx: Ctx) -> dict[str, list[tuple[int, str]]]:
    """法源件扫描：位置串（十类，按 TOML 值）与命令串（十一类，按行）。

    命令串口径（R96.2④）：法源件里 ``check = …`` 命令行**带仓内路径段**的**行**；
    计数单位＝**行**（不是 TOML 值），法源面含 ``core/law/**`` 与
    ``core/mathematical-model/**`` 全部件型（登记读数 38 行＝35 处 ``py/`` ＋ 3 处 ``lean/``）。
    """
    hits: dict[str, list[tuple[int, str]]] = {}

    def add(cls: str, line: int, evidence: str) -> None:
        hits.setdefault(cls, []).append((line, evidence))

    for lineno, raw in enumerate(text.splitlines(), 1):
        for m in _CHECK_ASSIGN_RE.finditer(raw):
            if _cmd_has_inrepo_path(m.group(1), ctx):
                add("law_command", lineno, "法源 check= 命令行带仓内路径")
                break

    if not rel.endswith(".toml"):
        return hits

    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return hits

    def walk(node, key: str | None) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, str(k))
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, str) and key and key not in COMMAND_KEYS:
            if ctx.has_layout_prefix(node) and not _is_declared_position(node, ctx):
                add("law_position", 0, f"位置串 {node!r} 既不对上键也不在例外表")

    walk(doc, None)
    return hits


def _cmd_has_inrepo_path(value: str, ctx: Ctx) -> bool:
    """法源命令行是否带仓内路径段（R96.2④ 登记口径）。"""
    for seg in COMMAND_SCOPE_SEGMENTS:
        if f"{seg}/" in value:
            return True
    return False


def _is_declared_position(value: str, ctx: Ctx) -> bool:
    """法源位置串：对上键即合法（等于某键 current 或落在某目录键 current 之下）。

    例外表只做**精确匹配**（去尾斜杠后整串相等，R96.2①）：glob 条目只豁免它自己那个字面。
    """
    text = value.strip()
    if not text or text.startswith("/") or "\\" in text or ".." in PurePosixPath(text).parts:
        return False
    posix = PurePosixPath(text)
    best = -1
    hit = False
    for row in ctx.rows.values():
        current = PurePosixPath(str(row.get("current") or "."))
        if current == PurePosixPath("."):
            continue
        if str(row.get("kind") or "directory") == "file":
            if posix == current:
                return True
            continue
        if posix == current or current in posix.parents:
            if len(current.parts) > best:
                best = len(current.parts)
                hit = True
    if hit:
        return True
    normalized = text.rstrip("/") if len(text) > 1 else text
    return normalized in ctx.exceptions


# ─────────────────────── 判据四：册外程序（判据调 guide，不另立） ───────────────────────
#
# R40-W6-exempt：本段原有的 ``unregistered_cli_paths`` 已删——全仓 AST 零调用方
# （只此一处 def，无 Name／Attribute 引用），且它自带 ``subprocess.run(sys.executable)``
# 直起引导件（绕开仓务总台）。保留本段头注只为说明该类（``unregistered_cli``）
# 现无生产者，类闭集不动（只增不减）。


# ─────────────────────── 豁免位 ───────────────────────

def is_exempt(rel: str, line: int, cls: str, evidence: str | None = None,
              hit_count: int | None = None) -> bool:
    """命中是否在豁免表内（整件豁免或逐行豁免）。"""
    return exemption_reason(rel, line, cls, evidence, hit_count) is not None


def exemption_reason(rel: str, line: int, cls: str,
                     evidence: str | None = None,
                     hit_count: int | None = None) -> str | None:
    """命中若在豁免表内 → 返豁免理由；不在 → ``None``（不豁免）。

    逐行豁免**钉字面**（R40-G2 笔二）：「件＋类＋行号＋字面」四样都对才豁免——
    ``lines`` 与 ``lits`` 等长逐对，命中的行号与该行的证据串必须落在同一对上；
    行号对上、字面对不上（件改过、同行换了别的字面）→ 不豁免（照计）。
    整件豁免（无 ``lines``）照旧按件认。

    行号随动（R40-W6-exempt）：调用方给了 ``hit_count``（该（件，类，字面）在全件
    的命中数）且恰为 1 时，行号不对也认——**字面仍须逐字相同**；命中数不为 1（含
    未给数，保守）时仍须四样全对。只放宽行号，不放宽字面；同件再加一次同字面即
    退回精确行号（残余弱点：字面挪到同件另一处用法、件内仍唯一时仍享豁免）。
    """
    for row in EXEMPTIONS:
        if str(row.get("file")) != rel:
            continue
        want = str(row.get("class") or "")
        if want and want != cls:
            continue
        lines = row.get("lines")
        if lines is None:
            return str(row.get("reason") or "（豁免表登记）")
        if not isinstance(lines, list):
            continue
        lits = row.get("lits") or []
        for idx, value in enumerate(lines):
            want_lit = str(lits[idx]) if idx < len(lits) else ""
            if evidence is None or not want_lit or want_lit != evidence:
                continue
            if int(value) == line or hit_count == 1:
                return str(row.get("reason") or "（豁免表登记）")
    return None


# ─────────────────────── 基线件（生成物；带内容摘要防手改） ───────────────────────

def baseline_digest(payload: dict) -> str:
    body = {k: v for k, v in payload.items() if k != "digest"}
    blob = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def read_baseline(ctx: Ctx) -> tuple[dict | None, str | None]:
    """读基线件：``(内容, 错因)``；摘要不符＝手改即红。"""
    path = baseline_path(ctx.root, ctx.rows)
    if path is None:
        return None, "基线件位置未定（生成面键下无基线件）"
    if not path.is_file():
        return None, "基线件缺件"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return None, f"基线件读不了：{exc}"
    if not isinstance(payload, dict):
        return None, "基线件不是对象"
    if str(payload.get("digest") or "") != baseline_digest(payload):
        return None, "基线件被手改（内容摘要不符）"
    return payload, None


def read_baseline_at_head(ctx: Ctx) -> tuple[dict | None, str | None, bool]:
    """读 **HEAD 里已提交的**基线件（棘轮的旧值）——不读工作树里的件。

    返回 ``(内容, 错因, HEAD 确无基线件)``。第三位只在「HEAD 里确无这份件」时为真
    （``cat-file -e`` 证实，不是别的原因取不出）——首建口子的判定依据。
    工作树里的基线件是可手改的（改了再跑 ``--baseline-update``＝自己给自己放行）。
    棘轮必须取**已提交**的那一份，堵住这条绕过口子。
    """
    path = baseline_path(ctx.root, ctx.rows)
    if path is None:
        return None, "基线件位置未定（键表缺席或生成面键缺行）", False
    try:
        rel = path.relative_to(ctx.root).as_posix()
    except ValueError:
        return None, "基线件不在仓内", False
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    probe = subprocess.run(["git", "-C", str(ctx.root), "cat-file", "-e", f"HEAD:{rel}"],
                           capture_output=True, env=env)
    if probe.returncode != 0:
        return None, "HEAD 里没有已提交的基线件（首建口子可用）", True
    try:
        raw = git(ctx.root, ["show", f"HEAD:{rel}"])
    except RuntimeError as exc:
        return None, f"HEAD 里的基线件取不出：{exc}", False
    try:
        payload = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        return None, f"HEAD 里的基线件读不了：{exc}", False
    if not isinstance(payload, dict):
        return None, "HEAD 里的基线件不是对象", False
    if str(payload.get("digest") or "") != baseline_digest(payload):
        return None, "HEAD 里的基线件被手改（内容摘要不符）", False
    return payload, None, False


def baseline_bytes(payload: dict) -> bytes:
    """基线件的序列化字节（写盘与整件 sha256 共用同一口径）。"""
    return (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def write_baseline(ctx: Ctx, payload: dict, reason: str, *, repin: bool = False) -> tuple[bool, str]:
    """写基线件：**只许不把债写大时写**（旧基线＝HEAD 里已提交的那一份）。

    四道硬闸（更正十二＋第十二批＋同数替换批）：
      1. **棘轮**：每类合计只许不涨（涨＝不许写基线）；
      2. **新债不进基线**：树里有命中、而旧基线（已提交那份）里没有这个件
         → 拒写（「先删旧件再建」这种平移绕过＝新债进不了基线）；
      3. **逐件逐类只降不涨**：同一个件、同一个类，新计数不得高于旧基线——
         一类里此消彼长（甲件 +1、乙件 −1、类合计不变）洗不进新债；
      4. **字面集只许缩不许增**：新基线里任何「旧基线没有的字面」都不许进，
         逐件逐类（把「同数替换」也钉在写口）。旧基线是 ``@1``（无 ``lits``）时
         无 ``--repin`` 一律拒写（须先人签重钉）。
    首建口子：仅当 HEAD 里**确无**已提交的基线件（``cat-file -e`` 证实）才允许建；
    理由由入口强制必填、落进基线件 ``reason`` 栏留痕。

    ``repin``（``--repin``，人签重钉专用）：跳过四道闸，把现盘整件钉成新基线，
    写出的基线记 ``"repin": true``。
    """
    path = baseline_path(ctx.root, ctx.rows)
    if path is None:
        return False, "基线件位置未定（键表缺席或生成面键缺行）"
    old: dict | None = None
    head_absent = False
    if not repin:
        old, err, head_absent = read_baseline_at_head(ctx)
        if old is None and not head_absent:
            return False, err or "HEAD 里的基线件取不出（棘轮无旧值可比）"
    if old is not None and not repin:
        # 棘轮：旧基线在册时，每类合计只许不涨（涨＝不许写基线）。
        new_counts = payload.get("counts") or {}
        old_counts = (old or {}).get("counts") or {}
        for cls, count in sorted(new_counts.items()):
            limit = int(old_counts.get(cls, 0))
            if int(count) > limit:
                return False, f"类 {cls} 计数上涨（{count} > 旧基线 {limit}）——不许写基线"
        # 新债不许进基线：树里有命中、而旧基线里没有的件 → 拒写。
        old_files = (old or {}).get("files") or {}
        new_files = payload.get("files") or {}
        for rel, counts in sorted(new_files.items()):
            if rel not in old_files:
                detail = "、".join(f"{cls}×{n}" for cls, n in sorted((counts or {}).items()))
                return False, (f"树里有命中、而旧基线里没有这个件：{rel}（{detail}）"
                               "——新债永远进不了基线")
            # 逐件逐类只降不涨：同件同类，新计数不得高于 HEAD 基线。
            for cls, n in sorted((counts or {}).items()):
                limit = int((old_files.get(rel) or {}).get(cls, 0))
                if int(n) > limit:
                    return False, (f"件 {rel} 类 {cls} 计数上涨（{n} > 旧基线 {limit}）"
                                   "——逐件只降不涨，此消彼长洗不掉新债")
        # 第四闸：字面集只许缩不许增（旧基线须是 @2 版式才逐字比）。
        old_lits = old.get("lits")
        if not isinstance(old_lits, dict):
            return False, ("旧基线是旧版式（无字面集），判不了同数替换——"
                           "须先人签重钉（--repin）")
        new_lits = payload.get("lits") or {}
        for rel, classes in sorted(new_lits.items()):
            for cls, lits in sorted((classes or {}).items()):
                old_set = set((old_lits.get(rel) or {}).get(cls, []) or [])
                added = sorted(set(lits) - old_set)
                if added:
                    shown = "、".join(repr(x)[:120] for x in added[:3])
                    return False, (f"件 {rel} 类 {cls} 字面集新增 {len(added)} 条（{shown}）"
                                   "——字面集只许缩不许增（新增须人签重钉 --repin）")
    payload = dict(payload)
    payload["reason"] = reason
    if repin:
        payload["repin"] = True
    payload["digest"] = baseline_digest(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(baseline_bytes(payload))
    return True, str(path.relative_to(ctx.root))


# ─────────────────────── 基线件须有人签（只读判据） ───────────────────────

def _law_assets_path(ctx: Ctx) -> Path | None:
    """资产声明件落位：法源键（``core_law`` 等）当前位下 ``assets.toml``（按键取）。"""
    row = None
    for key in LAW_KEYS:
        row = ctx.rows.get(key)
        if row:
            break
    if not row:
        return None
    cur = str(row.get("current") or "").strip()
    if not cur or cur == ".":
        return None
    return Path(ctx.root) / cur / ASSETS_FILE_NAME


def _packets_dir(ctx: Ctx) -> Path:
    """签核包仓落位（任务明写 ``records/signoff/packets``）。"""
    return Path(ctx.root).joinpath(*PACKET_STORE_PARTS)


def _resolve_page_root() -> Path:
    """页根取法（照 hookgate）：环境里已给 ``SIH_LEDGER_HOME`` 就直接用；否则经页根注入件。"""
    env = str(os.environ.get("SIH_LEDGER_HOME", "") or "").strip()
    if env:
        return Path(env)
    import ledger_page_root as lpr                       # 延迟导入（导入不到＝判红，调用方写因）
    doc = lpr.load_law_doc()
    return Path(lpr.resolve_page_root(doc=doc))


def check_baseline_signoff(ctx: Ctx, *, assets_path=None, packets_dir=None,
                           page_root=None, pages=None) -> tuple[bool, str]:
    """基线件须有人签（只读判据）：整件 sha256 对上整件声明，且该声明有**生效人签**。

    判定链（任一读不到／形态不对即红，失败关闭，绝不当绿）：
      一、基线件整件 sha256（按 :func:`baseline_bytes` 序列化）＝ ``assets.toml`` 里
          ``path`` 正是基线件路径、``pointer = "<whole-file>"`` 的声明的 ``value``；
      二、该声明 id 的签核包（``changes[].fact_id == "assert:<id>"``）在包仓里，
          且其 ``change_detail`` 记的 ``file_sha256`` 与基线件整件 sha256 一致
          （把「签的时候就是这份内容」钉死）；
      三、``effective_decisions`` 给出的该 ``packet_hash`` 生效裁决页里至少一张
          ``kind == "signoff_human"`` 且 ``public.decision == "sign"``（被撤的不算；
          ``signoff_delegated`` 不算）；``effective_decisions`` 报失效撤单红单 → 红。
    只读：不写页根、不写包仓、不调 ``signoff``。``pages`` 给了就不碰页根（自测注入）。
    """
    path = baseline_path(ctx.root, ctx.rows)
    if path is None:
        return False, "基线件位置未定（生成面键下无基线件）"
    if not path.is_file():
        return False, "基线件缺件"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"基线件读不了：{exc}"
    if not isinstance(payload, dict):
        return False, "基线件不是对象"
    data = baseline_bytes(payload)
    file_sha = hashlib.sha256(data).hexdigest()
    whole = "sha256:" + file_sha
    try:
        rel = path.relative_to(ctx.root).as_posix()
    except ValueError:
        return False, "基线件不在仓内"
    # 一：资产声明件与整件声明值。
    apath = Path(assets_path) if assets_path is not None else _law_assets_path(ctx)
    if apath is None:
        return False, "资产声明件位置未定（键表无法源键）"
    try:
        doc = tomllib.loads(Path(apath).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return False, f"资产声明件读不到：{exc}"
    decl = None
    for entry in doc.get("asset") or []:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("path")) == rel and str(entry.get("pointer")) == ASSET_WHOLE_FILE:
            decl = entry
            break
    if decl is None:
        return False, f"资产声明里没有该基线件的整件声明（path={rel!r}, pointer={ASSET_WHOLE_FILE!r}）"
    aid = str(decl.get("id") or "").strip()
    if not aid:
        return False, "资产声明缺 id"
    if str(decl.get("value")) != whole:
        return False, f"声明值与基线件内容不符（声明 {decl.get('value')!r}，现 {whole!r}）"
    # 二：签核包与 change_detail.file_sha256。
    pdir = Path(packets_dir) if packets_dir is not None else _packets_dir(ctx)
    if not pdir.is_dir():
        return False, f"签核包仓读不到：{pdir}"
    want_fid = ASSET_PREFIX + aid
    packet_hash: str | None = None
    detail_ok = False
    found = False
    for item in sorted(pdir.glob("*.json")):
        try:
            pdoc = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(pdoc, dict):
            continue
        fids = [str(ch.get("fact_id")) for ch in (pdoc.get("changes") or [])
                if isinstance(ch, dict)]
        if want_fid not in fids:
            continue
        found = True
        ph = pdoc.get("packet_hash")
        if not isinstance(ph, str):
            continue
        for row in pdoc.get("change_detail") or []:
            if isinstance(row, dict) and row.get("fact_id") == want_fid:
                det = row.get("detail")
                if isinstance(det, dict) and det.get("file_sha256") == file_sha:
                    detail_ok = True
        packet_hash = ph
    if not found:
        return False, f"包仓里没有该声明的签核包（{want_fid}）"
    if not detail_ok or packet_hash is None:
        return False, "签核包记的 file_sha256 与基线件内容不符（签的时候不是这份）"
    # 三：页账里该包的生效人签。
    if pages is None:
        try:
            from page_ledger.store import PageStore          # 延迟导入（页账模块）
        except Exception as exc:                             # 导入不到＝判红
            return False, f"页账模块导入不到：{exc}"
        try:
            root = Path(page_root) if page_root is not None else _resolve_page_root()
        except Exception as exc:
            return False, f"页根取不到：{exc}"
        try:
            pages = list(PageStore(root).iter_pages())
        except Exception as exc:
            return False, f"页根读不出：{exc}"
    try:
        from page_ledger.signoff_pages import effective_decisions   # 延迟导入
    except Exception as exc:
        return False, f"页账签收模块导入不到：{exc}"
    try:
        decisions, failed = effective_decisions(pages)
    except Exception as exc:
        return False, f"生效裁决求值红：{exc}"
    if failed:
        return False, "页账撤单失效红单：" + "；".join(list(failed.values())[:3])
    group = decisions.get(packet_hash, [])
    humans = [p for p in group
              if p.get("kind") == "signoff_human"
              and isinstance(p.get("public"), dict)
              and p["public"].get("decision") == "sign"]
    if not humans:
        return False, f"基线件未签（包 {packet_hash} 无生效人签页；生效裁决 {len(group)} 张）"
    return True, f"已签（包 {packet_hash}，人签页 {str(humans[0].get('page_id', '?'))[:14]}…）"


# ─────────────────────── 计数与比较 ───────────────────────

def file_hits(ctx: Ctx, rel: str, data: bytes) -> dict[str, int]:
    """单件各类命中数（豁免位不计；键＋相对名按甲／乙严判后才计）。"""
    counts, _lines, _exempt, _lits = file_hits_detail(ctx, rel, data)
    return counts


def file_hits_detail(ctx: Ctx, rel: str, data: bytes) -> tuple[dict[str, int],
                                                              dict[str, list[int]],
                                                              list[dict],
                                                              dict[str, list[str]]]:
    """单件各类命中数＋**逐类命中行号**＋被豁免的命中清单＋**逐类命中证据字面清单**。

    豁免清单是「已登记豁免」那栏的读数源（影子回放分三类用）；行号是「真拦」
    那栏的读数源（逐条列件、类、行）。字面清单（``lits``）只收 :data:`LITS_CLASSES`
    里的类（证据里嵌着被检字面本身）——排序去重，同数替换判得出。

    R40-W6-exempt：先按（类，字面）统计**全件**命中数再判豁免——恰为 1 时行号
    随动仍豁免（字面逐字相同不变）；不为 1 时仍须「件＋类＋行号＋字面」四样全对。
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return {}, {}, [], {}
    if rel.endswith(".py"):
        hits = scan_python(rel, text, ctx)
    elif ctx.is_law(rel):
        hits = scan_law(rel, text, ctx)
    else:
        return {}, {}, [], {}
    #: 全件逐（类，字面）命中数（判行号能否随动用；取扫描原样，先于键＋相对名严判）。
    pair_counts: dict[tuple[str, str], int] = {}
    for cls, items in hits.items():
        for _line, evidence in items:
            key = (cls, evidence)
            pair_counts[key] = pair_counts.get(key, 0) + 1
    counts: dict[str, int] = {}
    lines: dict[str, list[int]] = {}
    exempt: list[dict] = []
    lits: dict[str, list[str]] = {}
    for cls, items in hits.items():
        for line, evidence in items:
            reason = exemption_reason(rel, line, cls, evidence,
                                      pair_counts.get((cls, evidence), 0))
            if reason is not None:
                exempt.append({"file": rel, "class": cls, "line": line,
                               "evidence": evidence, "reason": reason})
                continue
            if cls == "key_rel_composed":
                key, _, parts = evidence.partition("+")
                if judge_composed(key, tuple(p for p in parts.split("/") if p), ctx) is None:
                    continue
            counts[cls] = counts.get(cls, 0) + 1
            lines.setdefault(cls, []).append(line)
            if cls in LITS_CLASSES:
                lits.setdefault(cls, []).append(evidence)
    for cls in list(lits):
        lits[cls] = sorted(set(lits[cls]))
    return counts, lines, exempt, lits


def tree_counts(ctx: Ctx, files: dict[str, str],
                blobs: dict[str, bytes] | None = None) -> tuple[dict[str, int], dict[str, dict[str, int]]]:
    """逐件扫：``(类合计, 逐件逐类计数)``。

    ``blobs`` 缺省按 git 对象库取；给了就按它取（工作树面：按盘上字节）。
    """
    totals, per_file, _lines, _exempt, _lits = scan_tree(ctx, files, blobs)
    return totals, per_file


def scan_tree(ctx: Ctx, files: dict[str, str],
              blobs: dict[str, bytes] | None = None) -> tuple[
                  dict[str, int], dict[str, dict[str, int]],
                  dict[str, dict[str, list[int]]], list[dict],
                  dict[str, dict[str, list[str]]]]:
    """逐件扫全量：``(类合计, 逐件逐类计数, 逐件逐类行号, 被豁免的命中清单, 逐件逐类字面)``。"""
    ctx.tree_files = frozenset(files)
    if blobs is None:
        blobs = read_blobs(ctx.root, files)
    totals: dict[str, int] = {cls: 0 for cls in CLASSES}
    per_file: dict[str, dict[str, int]] = {}
    per_lines: dict[str, dict[str, list[int]]] = {}
    per_lits: dict[str, dict[str, list[str]]] = {}
    exempt_all: list[dict] = []
    for rel in sorted(files):
        counts, lines, exempt, lits = file_hits_detail(ctx, rel, blobs.get(rel, b""))
        exempt_all.extend(exempt)
        if not counts:
            continue
        per_file[rel] = counts
        per_lines[rel] = lines
        if lits:
            per_lits[rel] = lits
        for cls, count in counts.items():
            totals[cls] = totals.get(cls, 0) + count
    return totals, per_file, per_lines, exempt_all, per_lits


# ─────────────────────── 比较面（一个比较函数、两个输入） ───────────────────────
#
# 形状定式（更正十二）：**一个比较函数、两个输入**——新侧树与旧侧树。
# 「树」＝（成员集：树里有哪些件；逐件逐类计数）。
# 三种旧侧都是它的特例：
#   * ``--rev X`` 的旧侧＝**基线版提交的树**（基线件登记的 rev）；
#   * ``--staged`` 的旧侧＝**HEAD 树**；
#   * ``--against <提交>`` 的旧侧＝该提交的树（逐笔看：X 的树对指定提交的树）。
# 旧侧取不到（基线版提交不在盘／rev 记错）→ **明报「判不出」并非零退出**，
# 不许悄悄当空集（旧侧当空集＝凡有命中的件都被当新件＝假拦一片）。


class Tree:
    """一棵树：成员集（有哪些件）＋逐件逐类计数＋逐件逐类行号＋类合计＋豁免清单＋字面。"""

    def __init__(self, members: set[str], counts: dict[str, dict[str, int]],
                 totals: dict[str, int],
                 lines: dict[str, dict[str, list[int]]] | None = None,
                 exempt: list[dict] | None = None,
                 lits: dict[str, dict[str, list[str]]] | None = None) -> None:
        self.members = members
        self.counts = counts
        self.totals = totals
        self.lines = lines or {}
        self.exempt = exempt or []
        self.lits = lits or {}


def compare_trees(new: Tree, old: Tree) -> dict[str, list[dict]]:
    """逐件比：件级各类计数涨即红；同数替换（字面换新）即红；新件有命中即红；删行不罚。

    两个输入＝新侧树／旧侧树。旧侧树里没有的件＝新件（新件有任何命中即红）；
    旧侧树里有、但旧侧计数是 0 的件（基线时 0 命中）→ 按「涨」比（0→n），
    不按「新件」比。真拦条目带**行号**（逐条列件、类、行）。

    **同数替换**（``same_count_swap``）：同件同类，计数没涨（``n <= o``）但新侧字面集里
    出现了旧侧字面集里没有的成员 → 记红（带件、类、行号、新增字面，显示截断到 120 字符）。
    计数已涨的仍走 ``file_growth``（不重复记）；删字面不罚；旧侧无字面可比的类不记这一类红。
    """
    out: dict[str, list[dict]] = {}
    for rel in sorted(new.counts):
        new_counts = new.counts[rel]
        if rel not in old.members:
            for cls, count in sorted(new_counts.items()):
                if count:
                    out.setdefault("new_file_hits", []).append(
                        {"file": rel, "class": cls, "hits": count,
                         "lines": list(new.lines.get(rel, {}).get(cls, []))})
            continue
        old_counts = old.counts.get(rel, {})
        for cls in sorted(set(new_counts) | set(old_counts)):
            n = int(new_counts.get(cls, 0))
            o = int(old_counts.get(cls, 0))
            if n > o:
                out.setdefault("file_growth", []).append(
                    {"file": rel, "class": cls, "old": o, "new": n, "delta": n - o,
                     "lines": list(new.lines.get(rel, {}).get(cls, []))})
                continue
            # 同数替换：计数没涨（含降）但旧侧字面集之外冒出新字面 → 红。
            old_lits = set(old.lits.get(rel, {}).get(cls, []) or [])
            if not old_lits:
                continue                       # 旧侧无字面可比（固定文案类／旧版式）→ 只按计数
            new_lits = list(new.lits.get(rel, {}).get(cls, []) or [])
            added = [lit for lit in new_lits if lit not in old_lits]
            if added:
                out.setdefault("same_count_swap", []).append(
                    {"file": rel, "class": cls, "old": o, "new": n,
                     "lines": list(new.lines.get(rel, {}).get(cls, [])),
                     "added": [lit[:120] for lit in added]})
    return out


def tree_of(ctx: Ctx, root: Path, rev: str) -> Tree:
    """某提交／某树的树：成员＝该树；计数＝现算（逐件逐类）。"""
    files = tree_files(root, rev)
    totals, counts, lines, exempt, lits = scan_tree(ctx, files)
    return Tree(set(files), counts, totals, lines, exempt, lits)


def baseline_tree(ctx: Ctx, root: Path, baseline: dict) -> Tree:
    """基线版提交的树（``--rev`` 的旧侧）：成员＝基线树；计数／字面＝基线件登记值。

    基线版提交取不到 → 抛 :class:`LookupError`（调用方明报「判不出」并非零退出）。
    旧版式（``@1``，无 ``lits`` 段）→ 旧侧字面为空（同数替换判不了）。
    """
    rev = str(baseline.get("rev") or "").strip()
    if not rev:
        raise LookupError("基线件没记 rev（旧侧树取不到）")
    try:
        files = tree_files(root, rev)
    except RuntimeError as exc:
        raise LookupError(f"基线版提交的树取不到（rev={rev}）：{exc}") from exc
    counts = {str(k): {str(c): int(n) for c, n in (v or {}).items()}
              for k, v in (baseline.get("files") or {}).items()}
    totals = {str(k): int(v) for k, v in (baseline.get("counts") or {}).items()}
    lits = _normalize_lits(baseline.get("lits"))
    return Tree(set(files), counts, totals, lits=lits)


def _normalize_lits(raw) -> dict[str, dict[str, list[str]]]:
    """基线件 ``lits`` 段规整成 ``{件: {类: [字面...]}}``（坏形当空，不猜）。"""
    out: dict[str, dict[str, list[str]]] = {}
    if not isinstance(raw, dict):
        return out
    for rel, classes in raw.items():
        if not isinstance(classes, dict):
            continue
        row: dict[str, list[str]] = {}
        for cls, lits in classes.items():
            if isinstance(lits, list):
                row[str(cls)] = [str(x) for x in lits]
        if row:
            out[str(rel)] = row
    return out


def head_tree(ctx: Ctx, root: Path, staged: dict[str, str],
              staged_counts: dict[str, dict[str, int]],
              staged_lits: dict[str, dict[str, list[str]]] | None = None) -> Tree:
    """HEAD 树（``--staged`` 的旧侧）：成员＝HEAD 树；计数／字面＝**HEAD 版**。

    口径：只对**暂存区内容与 HEAD 不同**的件现算 HEAD 版计数；内容相同的件两版
    计数相同（直接沿用暂存区那一份，机械等价）；HEAD 里没有的件＝新件（不在旧侧
    成员集里）；暂存区里没有的件＝删件（不罚）。
    """
    head_files = tree_files(root, "HEAD")
    diff = {rel: sha for rel, sha in head_files.items()
            if staged.get(rel) != sha}
    _, diff_counts, _diff_lines, _exempt, diff_lits = scan_tree(ctx, diff)
    counts: dict[str, dict[str, int]] = {}
    lines: dict[str, dict[str, list[int]]] = {}
    lits: dict[str, dict[str, list[str]]] = {}
    staged_lits = staged_lits or {}
    for rel, cnt in staged_counts.items():
        if rel in head_files and head_files[rel] == staged.get(rel):
            counts[rel] = cnt
            if rel in staged_lits:
                lits[rel] = staged_lits[rel]
    counts.update(diff_counts)
    lits.update(diff_lits)
    totals: dict[str, int] = {cls: 0 for cls in CLASSES}
    for cnt in counts.values():
        for cls, n in cnt.items():
            totals[cls] = totals.get(cls, 0) + int(n)
    return Tree(set(head_files), counts, totals, lines, lits=lits)


def class_growth(new: dict[str, int], old: dict[str, int]) -> dict[str, dict[str, int]]:
    """逐类比：只列涨的。"""
    out: dict[str, dict[str, int]] = {}
    for cls in sorted(set(new) | set(old)):
        n = int(new.get(cls, 0))
        o = int(old.get(cls, 0))
        if n > o:
            out[cls] = {"new": n, "old": o, "delta": n - o}
    return out


# ─────────────────────── 影子态与真拦态 ───────────────────────

def mode() -> str:
    """影子态（默认，只报不拦）／真拦态（``SIH_HARDCODING_GUARD_MODE=block``）。"""
    return "block" if os.environ.get("SIH_HARDCODING_GUARD_MODE") == "block" else "shadow"


# ─────────────────────── 入口 ───────────────────────

def usage() -> int:
    print(__doc__.strip())
    return emit("usage", "用法见本件头注释", 2)


def aggregate_exempt(items: list[dict]) -> list[dict]:
    """被豁免的命中清单：按（件，类）聚成一条（行号列全）。"""
    grouped: dict[tuple[str, str], dict] = {}
    for item in items:
        key = (str(item.get("file")), str(item.get("class")))
        row = grouped.setdefault(key, {"file": key[0], "class": key[1],
                                        "lines": [], "reason": item.get("reason")})
        row["lines"].append(int(item.get("line") or 0))
    out = []
    for row in grouped.values():
        row["lines"] = sorted(row["lines"])
        out.append(row)
    return sorted(out, key=lambda r: (r["file"], r["class"]))


def _resolve_signoff(signoff, ctx: Ctx) -> tuple[bool | None, str]:
    """签核判据入口：None＝生产取法；False＝自测注入跳过；dict＝注入上下文。"""
    if signoff is False:
        return None, "未判（自测注入跳过）"
    if isinstance(signoff, dict):
        return check_baseline_signoff(ctx, **signoff)
    return check_baseline_signoff(ctx)


def main(argv: list[str], root: Path | None = None, *, signoff=None) -> int:
    args = argv[1:]
    rev: str | None = None
    staged = False
    update = False
    against: str | None = None
    worktree = False
    repin = False
    reason = ""
    repo_root_arg: str | None = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--rev" and i + 1 < len(args):
            rev = args[i + 1]
            i += 2
        elif arg == "--staged":
            staged = True
            i += 1
        elif arg == "--against" and i + 1 < len(args):
            against = args[i + 1]
            i += 2
        elif arg == "--worktree":
            worktree = True
            i += 1
        elif arg == "--baseline-update":
            update = True
            i += 1
        elif arg == "--repin":
            repin = True
            i += 1
        elif arg == "--reason" and i + 1 < len(args):
            reason = args[i + 1]
            i += 2
        elif arg == "--repo-root" and i + 1 < len(args):
            repo_root_arg = args[i + 1]
            i += 2
        else:
            return usage()
    if sum(bool(x) for x in (rev, staged, update)) != 1:
        return usage()
    if against and not rev:
        return emit("reject", "--against 只配 --rev 用（X 的树对指定提交的树）", 2)
    if worktree and not update:
        return emit("reject", "--worktree 只配 --baseline-update 用（按盘上实况重生成基线）", 2)
    if repin and not update:
        return emit("reject", "--repin 只配 --baseline-update 用（人签重钉）", 2)

    if root is None:
        root, root_err = resolve_root(repo_root_arg)
        if root is None:
            return emit("reject", {"root": root_err}, 2)
    root = Path(root)
    ctx = Ctx(root)

    if update:
        if not reason.strip():
            return emit("reject", "--baseline-update 必须带 --reason <理由>", 2)
        head = git(root, ["rev-parse", "HEAD"]).decode().strip()
        if worktree:
            files = worktree_files(root)
            totals, per_file, _lines, _exempt, per_lits = scan_tree(
                ctx, files, read_worktree_blobs(root, files))
        else:
            totals, per_file, _lines, _exempt, per_lits = scan_tree(
                ctx, tree_files(root, head))
        payload = {"schema": BASELINE_SCHEMA, "rev": head,
                   "counts": totals, "files": per_file, "classes": list(CLASSES),
                   "lits": per_lits}
        ok, detail = write_baseline(ctx, payload, reason, repin=repin)
        if not ok:
            return emit("reject", {"baseline_update": detail}, 1)
        return emit("ok", {"baseline_update": detail, "counts": totals,
                           "repin": repin}, 0)

    if ctx.key_table_absent:
        # 主干可跑口径：键表缺席 → 依赖键表的类报「未判」，总判不许是绿。
        # 真拦态非零退出；影子态照旧只印不拦（退出 0）。键面无关的类照常计数。
        if staged:
            new_files = index_files(root)
        else:
            new_files = tree_files(root, str(rev))
        totals, _counts, _lines, _exempt, _lits = scan_tree(ctx, new_files)
        undetermined = [cls for cls in KEY_TABLE_DEPENDENT_CLASSES]
        detail = {"mode": mode(), "rev": rev or ("staged" if staged else None),
                  "against": against, "verdict": f"未判（键表缺席，{len(undetermined)} 类未判）",
                  "undetermined_classes": undetermined,
                  "key_table": ctx.key_table_reason, "counts": totals}
        if mode() == "block":
            return emit("reject", detail, 1)
        print(f"[硬编码·影子] {detail['verdict']}：{ctx.key_table_reason}")
        return emit("ok", detail, 0)

    baseline, err = read_baseline(ctx)
    if baseline is None and not against:
        return emit("reject", {"baseline": err}, 1)

    if staged:
        new_files = index_files(root)
        totals, new_counts, new_lines, new_exempt, new_lits = scan_tree(ctx, new_files)
        old = head_tree(ctx, root, new_files, new_counts, new_lits)
    else:
        new_files = tree_files(root, str(rev))
        totals, new_counts, new_lines, new_exempt, new_lits = scan_tree(ctx, new_files)
        try:
            if against:
                old = tree_of(ctx, root, str(against))
            else:
                old = baseline_tree(ctx, root, baseline or {})
        except LookupError as exc:
            return emit("reject", {"verdict": "判不出", "why": str(exc),
                                   "rev": rev, "against": against}, 1)

    # 基线旧版式（@1 无 lits）且旧侧＝基线树：判不了同数替换。
    baseline_v1_old = (not staged and not against and baseline is not None
                       and "lits" not in baseline)
    signoff_signed, signoff_reason = _resolve_signoff(signoff, ctx)

    new = Tree(set(new_files), new_counts, totals, new_lines, new_exempt, new_lits)
    growth = compare_trees(new, old)
    class_up = class_growth(totals, old.totals)

    red = bool(growth or class_up)
    if signoff_signed is False:
        red = True
    if baseline_v1_old and mode() == "block":
        red = True
    detail = {"mode": mode(), "rev": rev or ("staged" if staged else None),
              "against": against, "counts": totals, "baseline": old.totals,
              "class_growth": class_up, "growth": growth,
              "exempted": aggregate_exempt(new_exempt),
              "baseline_signoff": {"signed": signoff_signed, "reason": signoff_reason},
              "baseline_version": ("旧版式（判不了同数替换）" if baseline_v1_old else "当前版式")}
    if mode() == "shadow":
        for item in growth.get("file_growth", []):
            print(f"[硬编码·影子] 本笔会被拦：{item['file']} {item['class']} "
                  f"{item['old']}→{item['new']}")
        for item in growth.get("new_file_hits", []):
            print(f"[硬编码·影子] 本笔会被拦：新件 {item['file']} {item['class']} {item['hits']}")
        for item in growth.get("same_count_swap", []):
            print(f"[硬编码·影子] 本笔会被拦：同数替换 {item['file']} {item['class']} "
                  f"{item['old']}→{item['new']} 新增字面 {'、'.join(item['added'])}")
        for cls, row in class_up.items():
            print(f"[硬编码·影子] 本笔会被拦：类 {cls} {row['old']}→{row['new']}")
        if baseline_v1_old:
            print("[硬编码·影子] 基线旧版式：判不了同数替换")
        if signoff_signed is False:
            print(f"[硬编码·影子] 基线件未签：{signoff_reason}")
        return emit("ok", detail, 0)
    if not red:
        return emit("ok", detail, 0)
    return emit("reject", detail, 1)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
