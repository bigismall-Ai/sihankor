"""干活循环·库件（chat_worker，无 CLI 面）——人机交互入口 3b 落地（用户规格④⑤）：
④系统自动抽上下文喂 LLM 干活（真改文件真跑检查）、⑤治理默认对人不可见、只有闭集
触发面才退人审阅。3a 的 task.staged T 位由本件消费（锚点工作台确认计划即起循环）。

两件设备：
  Worker（干活人）——上下文自动抽取（R45-W35 起走法源 context-first 真装配：候选小节
    交 runtime/sihruntime/context 与 context_assembler，按 core/law/context-kinds.toml
    的种类／双闸预算／逐出 why 闭集求值；超生效上限转指针卡（ref＋preview），超大材料
    切候选段由装配器真实保留/逐出并留痕——不再有本地行/字符硬截断）。接入种类：
    charter／project-rule／tool-def／task／tool-result（落点、探针、**前序已成功
    task.done=accept 落点全文**跨 τ 按任务号升序）／history（前序摘要、note、run_stdout、
    已否案）／verify-result／memory／session-legacy；只读 root 内相对路径＝R42-W21 D1。
    E2：note 与 code 族 run_stdout 进下游上下文（预算内逐字可见，不够才指针/逐出）；
    E3：超时/无返回如实进缺席播报 .detail。干活调用（LlmWorker：LlmProposer 同款底座
    ——端点三级解析 env→本机暗格→政策缺省、缺席闭集五值、curl 子进程传输、录音面
    generated/model/proposal-recordings/续用、预算自守 budget_calls/budget_tokens 先例）
    ＋剧本演员保底（ScriptedWorker，缺席回退先例：顶位＋一行进流＋粘滞；E4 批：其
    via=scripted 占位产出只降级不交付——软证落地退人，不进自动 verdict）。
  Executor（执行器，安全优先）——工作区隔离缺省（文件写 .chat-work/<sid>/、检查在
    工作区跑，真仓路径只读）；--live 旗才允许写真仓（写前逐文件记 before 哈希）；
    写前撞源拦（R42-W21 D2）：提案落点与**本任务上下文读入的源文件**同路径即拒
    （任务句探针读入的输入件——拒绝覆写；落点自己原文原样回写——零改动覆写亦拒；
    落点原文有真改动＝正常编辑照放；不自动改名、不静默写同名；走既有机械红／退人通道）；
    收表执法（路径白名单外→退人①受保护面；.py 内容 lint＝py_compile→红自动拒；
    非 .py 不跑 py_compile——check 与 vet 同规）；
    检查执法按落点扩展名族选型（问句分流批修正＝τ 与落点文件类型不校对：.py→
    py_compile〔名带 test 或内容含测试框架字样再加真跑；E2 批：τ=code 的非测试脚本
    也真跑一次，run_command/run_exit/run_stdout 进证据〕；.toml→toml 机械解析；
    .md/.txt/.rst/无扩展名及其余扩展名→E1 内容检查〔非空＋无占位字样＋任务句声明
    字段齐〕）——τ 只作规划排序用，不进执法面；τ 与扩展名族不符时按扩展名执法并在
    evidence.checked 里记 tau_corrected（原 τ→实际执法型），不判红不重试——命令、
    退出码、输出尾部进事件＝check 型硬证（ANC-08/09：证据分型闭集、证据件必带种类）。

治理静默＋退人触发面闭集（规格⑤执法面，五值；与 chat_entry 事件词表注释同批冻结）：
    受保护面（①真仓写入非 --live〔绝对路径／越级路径即真仓写入面〕／路径在保护清单
      tests/ core/law/ generated/〔含 .chat-work/ 自护〕）·软证落地（②无硬证而动作要
      收口落地）·预算越线（③每会话 token/调用上限，先例 budget_calls/budget_tokens）
      ·重试尽（④机械红重试上限 2 次毕）·隔离到期（⑤隔离期限过，ANC-05 过期即退）
  自动收＝硬证绿∧白名单内∧预算内→verdict.auto(accept)，流里仅一行；自动退＝机械红
  →verdict.auto(reject)＋LLM 重试（retry.counted）；退人卡＝y/n/q 三键，答完回自动
  循环；全部判定进账（无声≠无痕）。

事件族（ui-session@3 新增十一型，词表冻结面在 py/chat_entry.py 头注释）：
    task.started / ctx.assembled / edit.proposed / edit.vetted / edit.executed /
    evidence.checked / verdict.auto / retry.counted / escalate.surfaced /
    escalate.answered / task.done

计划窗（档位批修正）：任务号在计划内编号、跨轮复用（每轮都从 T1 起）——Runner 一切
按 (task, attempt) 记账的投影（done_of/attempts_of/ctx/vetted/verdict 查）只在当前
计划窗内看（自最后 plan.built 起的后缀）；此前单轮假设在多轮确认后会被别轮同号撞账
（第二轮被第一轮的 task.done 误判已毕——auto 档多轮连跑必踩）。

断线重入纪律：提案正文只在引擎内存（账面只存指纹 sha——正文可从录音回放但不重放进
执行面）；进程重启后续跑遇「有提案无判定」一律机械红退一试试重起（如实记，不猜正文）。
"""
from __future__ import annotations

import desk_wake as _wake
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import chat_proposer as cp          # 同款底座：缺席闭集/三级解析/curl 传输/录音面/哈希件
import budget_policy                 # 预算册读册器（py 面副本，core/law/budget-policy.toml）

ROOT = cp.ROOT
RECORDINGS_DIR = cp.RECORDINGS_DIR
ProposerAbsent = cp.ProposerAbsent  # 干活人缺席闭集＝提案员同款五值（照抄不复立）

WORKER_HEADER = "chat-worker"
CTX_AGENT_ID = "chat-worker"
CTX_WORKER_TOOLS = ("read_file", "write_file", "expand")   # PLATES 里真实存在的能力
CTX_SEGMENT_CHARS = 6000            # 超大材料切候选段的段长（非预算判据；留/逐由装配器按法源判）
RETRY_MAX = 2                       # 机械红重试上限（首试之外再试 2 次）


def error_key_of(reason: str) -> tuple[str, str]:
    """R25 稳定错误键（key, class）：同因重试第二次即停靠它机械判。"""
    r = str(reason or "")
    table = (
        ("empty", "content", ("文件为空", "零字节", "空内容", "没有可交付正文", "文件为空")),
        ("placeholder", "content", ("占位", "草稿占位", "待填")),
        ("zero-change", "content", ("同文重试", "零改动", "append_only")),
        ("path", "contract", ("路径不符", "路径契约", "点名输出")),
        ("internal-terms", "content", ("内部编排术语",)),
        ("unsourced-facts", "content", ("无据事实", "无源条目", "无源事实")),
        ("minimal-edit", "content", ("最小改动",)),
        ("rewrite-retained", "content", ("整篇重写残留", "旧稿段落")),
        ("source-coverage", "coverage", ("汇总缺", "覆盖核", "缺源")),
        ("missing-input", "input", ("缺输入", "不可用", "不存在")),
        ("draft", "content", ("草稿",)),
        ("timeout", "runtime", ("超时",)),
        ("shape", "runtime", ("形状检查", "不作硬证")),
    )
    for key, cls, marks in table:
        if any(m in r for m in marks):
            return key, cls
    return "other", "other"
QUARANTINE_HOURS = 72               # 隔离期限（ANC-05 带复核与期限；照 @1 卡先例 72h）
CHECK_TIMEOUT = 60                  # 可跑测试文件超时（秒）
TAIL_LEN = 200                      # 硬证输出尾部截长
RUN_STDOUT_LEN = 4000               # code 族真跑 stdout 进证据/上下文的截长（E2）

# ── 20 愿望整改（R49 W68，v1–v23）共享参数与判据常量（单点、可查）──
TASK_IDLE_TIMEOUT_S = 120           # 任务级 watchdog：无事件超过即超时退人（v7 R28'）
SEAT_RETRY_COOLDOWN_S = 60          # 席位瞬时缺席冷却后重探主席（v5 R19'/v7 R29'）
PROGRESS_NOTE_AFTER_S = 30          # 干活进度提示阈值（v17 R28'/v22）
BACKUP_DIRNAME = "backups"          # 覆盖获准后的写前备份目录（v14 R46）

# 文档族内容验收（E1）：非空不够——占位字样即判红（文本文档族）。
DOC_PLACEHOLDER_WORDS = ('待填', '占位', '请自行运行', '请运行', '未提供')

# 文档族拒绝语义（v1 A1/R1）：产物自述“没做/做不了”一律不得自动收（逐条闭集）。
DOC_REFUSAL_PATTERNS = (
    '未执行', '待确认后执行', '请人工', '我无法', '不具备', '无法执行', '无法读取',
    '无法访问', '无法打开', '未能完成', '未包含', '暂仅', '仅汇总', '不能删除',
    '没有权限', '需要人工确认', '未写入', '未生成', '未完成', '未能生成',
)
# 拒绝措辞豁免行首（只豁免显式来源摘录，不豁免围栏/引用块）。
DOC_SOURCE_EXCERPT_PREFIXES = ('原文：', '引用：', '摘录：', '来源：', '日志原文：', '文件原文：')

# 计划/任务依赖边的内部编排术语（v23 R64'）：不得进 worker 上下文或交付文件。
# 词表只认闭集字面量与 pair 形（不做宽词“前置/后置”单列，避免误杀正常文本）。
DOC_INTERNAL_TERMS = (
    '上游文档已落', '文档间引用一致', '上游任务完成', '下游开工条件成立',
    '上游改动已落', '本项改动对应测试绿', '代码面已定', '配置与代码口径一致',
    '被测改动已落', '对应测试绿', '行为已定', '文档与行为一致',
    '上游配置已落', '配置合并无冲突', '配置已生效', '配置对应测试绿',
    '配置已定', '文档与配置一致', '上游测试已绿', '本测试绿',
    '测试口径已绿', '文档与测试口径一致',
)
_PAIR_TERM_RE = re.compile(r"(?:code|config|test|doc)\s*(?:→|->|=>)\s*(?:code|config|test|doc)")
_TAU_TERM_RE = re.compile(r"τ\s*(?:→|->|=>)\s*τ")

# 非 .py 代码扩展名（v7 R12'/推荐包 11 项）：只作形状检查（hard:false），不自动收。
NONPY_CODE_EXT = frozenset(
    "js ts jsx tsx mjs cjs go rs java kt kts c cc cpp hxx hpp rb php sh bash zsh "
    "swift scala cs lua pl ex exs".split())

# 事实体裁（v19 R57'/v22 R63' grounded_factual）：用户给素材时不得扩编具体细节。
FACT_GENRES = ('周报', '日报', '月报', '周计划', '工作计划', '工作安排', '总结', '汇报',
               '报告', '复盘', '述职', '排期', '项目计划', '日程', '纪要')
# 素材判据：用户给了带单位数字／日期／完成态动作／专名，或点名了输入件。
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|个|次|项|条|人|天|小时|分钟|元|万|亿|k|K|M|B)?")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}月\d{1,2}日|周[一二三四五六日]|星期[一二三四五六日]")
_INDICATOR_RE = re.compile(r"(?:监控|指标|状态|正常|稳定|顺畅|顺利|无异常).{0,12}(?:显示|表明|确认|反馈|监测|统计)"
                           r"|(?:显示|表明|确认|反馈|监测|统计).{0,8}(?:监控|指标|状态|正常|稳定|顺畅|顺利|无异常)")
_PLAN_DETAIL_RE = re.compile(r"(?:下周|明天|下月|下一步|计划|安排|预计|目标)[^\n]{0,4}[：:].{4,}")
_SOURCE_CUES = ('根据', '依据', '基于', '参考', '读取', '读一下', '比较', '对照', '结合',
                '合并', '汇总', '合成', '融合', '整合', '把', '将')
_OUTPUT_CUES = ('合并成', '合成', '汇总成', '整理成', '总结成', '生成', '写到', '写进',
                '写入', '存到', '存为', '保存到', '保存为', '另存为', '命名为', '输出到',
                '落在', '新建', '创建', '建一份', '建一个', '写一份', '从零写', '新文件')
_EDIT_CUES = ('改一下', '改成', '修改', '更新', '替换', '编辑', '修订', '调整',
              '追加', '补充', '重写', '改这句', '删掉这句', '去掉这句',
              '改名', '改为', '重命名', '换成')
_CREATE_CUES = ('新建', '创建', '建一份', '建一个', '写一份新文件', '写一份新的', '从零写',
                '新文件', '另存为', '导出为', '如果不存在就新建', '不存在则新建')
_DELETE_CUES = ('删除', '删掉', '删了', '清空', '移除', '抹去', '覆盖掉', '批量删除', ' rm ')
_SCOPE_WORDS = ('这个项目', '咱们这个项目', '这个工程', '咱们的工程', '这套代码',
                '整个仓库', '全仓', '整个项目')
_VAGUE_WORDS = ('整理', '优化', '完善', '提升', '规范', '美化', '更专业', '变得更好',
                '搞得更', '更好一点')
_PROJECT_MARKERS = ('pyproject.toml', 'package.json', 'go.mod', 'Cargo.toml', 'pom.xml',
                    'build.gradle', '.git', 'src', 'py')
_PATH_TOKEN_RE = re.compile(
    r"[^\s，。；：、,;:!?！？\"'“”‘’（）()\[\]【】《》<>｜|]+?\.[A-Za-z0-9]{1,8}")
_PATHISH_RE = re.compile(r"[^\s，。；：、,;:!?！？\"'“”‘’（）()\[\]【】《》<>｜|]+/[^\s，。；：、,;:!?！？\"'“”‘’（）()\[\]【】《》<>｜|]+")
_CONTENT_Q_CUES = ('里面', '里', '写的是什么', '写了什么', '内容是什么', '说了什么',
                   '是什么内容', '主要内容', '一句话说说', '读一下', '写的啥', '内容是啥',
                   '在不在', '在吗', '存在吗', '有没有', '多少字节', '字节', '多大',
                   '文件大小', '大小', '几行')
_RAW_FILE_PATH_RE = re.compile(
    r"(?:https?://|[A-Za-z]:[\\/]|~|/)[^\s，。；：、,;:!?！？\"'“”‘’（）()\[\]【】《》<>｜|]+")

# 文档族内容验收脚本（E1，自含 -c）：①非空（os.path.getsize）；②无占位字样（命中写
# stderr 点名）；③argv[2:] 声明的字段须在文本中出现（ASCII 大小写不敏感）。失败退 1、
# 成功退 0。脚本内零双引号（chat_entry 拼 shell 串安全）；命令显示串保留 getsize 字样
# （既有 selftest 'getsize' in command 依赖）。
DOC_CHECK_CODE = (
    "import sys,os\n"
    "path = sys.argv[1]\n"
    "fields = sys.argv[2:]\n"
    "try:\n"
    "    text = open(path, encoding='utf-8', errors='replace').read()\n"
    "except OSError as e:\n"
    "    print('读不了文件：' + str(e), file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "if not os.path.getsize(path) > 0 or not text.strip():\n"
    "    print('文件为空', file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "words = " + repr(DOC_PLACEHOLDER_WORDS) + "\n"
    "hits = [w for w in words if w in text]\n"
    "if hits:\n"
    "    print('命中占位字样：' + '、'.join(hits), file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "# 拒绝语义（v1 A1/R1）：来源摘录行豁免，其余命中即红并点名行号\n"
    "refuse = " + repr(DOC_REFUSAL_PATTERNS) + "\n"
    "pref = " + repr(DOC_SOURCE_EXCERPT_PREFIXES) + "\n"
    "bad = []\n"
    "for i, line in enumerate(text.splitlines(), 1):\n"
    "    if any(line.strip().startswith(p) for p in pref):\n"
    "        continue\n"
    "    for w in refuse:\n"
    "        if w in line:\n"
    "            bad.append('第%d行:%s' % (i, w))\n"
    "            break\n"
    "if bad:\n"
    "    print('命中拒绝措辞：' + '、'.join(bad[:6]) + ('等' if len(bad) > 6 else ''), file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "low = text.lower()\n"
    "missing = [f for f in fields if f.lower() not in low]\n"
    "if missing:\n"
    "    print('缺声明字段：' + '、'.join(missing), file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "sys.exit(0)\n"
)

# 代码空壳验收（v1 A2/R3）：非零＋可解析＋至少一条有效语句（剥文档串；全 pass 也算空壳）。
CODE_SHELL_CODE = (
    "import sys,ast,os\n"
    "path = sys.argv[1]\n"
    "if not os.path.getsize(path) > 0:\n"
    "    print('代码空壳：文件为空', file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "try:\n"
    "    tree = ast.parse(open(path, encoding='utf-8', errors='replace').read())\n"
    "except SyntaxError as e:\n"
    "    print('代码不可解析：' + str(e), file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "body = list(tree.body)\n"
    "if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):\n"
    "    body = body[1:]\n"
    "if not body:\n"
    "    print('代码空壳：无有效语句', file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "if all(isinstance(x, ast.Pass) for x in body):\n"
    "    print('代码空壳：只有 pass', file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "sys.exit(0)\n"
)

# 文档/注释内部编排术语扫描（v23 R64'）：闭集字面量＋pair 形；命中点名行号。
DOC_TERMS_CODE = (
    "import sys,re\n"
    "path = sys.argv[1]\n"
    "exempt = (len(sys.argv) > 2 and sys.argv[2] == 'exempt')\n"
    "terms = " + repr(DOC_INTERNAL_TERMS) + "\n"
    "pair = re.compile(r'(?:code|config|test|doc)\\s*(?:→|->|=>)\\s*(?:code|config|test|doc)')\n"
    "tau = re.compile(r'τ\\s*(?:→|->|=>)\\s*τ')\n"
    "if exempt:\n"
    "    sys.exit(0)\n"
    "try:\n"
    "    text = open(path, encoding='utf-8', errors='replace').read()\n"
    "except OSError as e:\n"
    "    print('读不了文件：' + str(e), file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "bad = []\n"
    "for i, line in enumerate(text.splitlines(), 1):\n"
    "    for w in terms:\n"
    "        if w in line:\n"
    "            bad.append((i, w))\n"
    "            break\n"
    "    else:\n"
    "        m = pair.search(line) or tau.search(line)\n"
    "        if m:\n"
    "            bad.append((i, m.group(0)))\n"
    "if bad:\n"
    "    print('命中内部编排术语：' + '、'.join('第%d行:%s' % (i, w) for i, w in bad[:6]), file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "sys.exit(0)\n"
)

# 任务句声明字段提取（E1）：触发词「字段|列名|列」后 ≥2 个 ASCII 标识符以
# /／、,，和与| 分隔（覆盖「表格两列 name/value」「字段 name、value」
# 「列名：name,value」「两列（name／value）」四类写法）；不猜、未命中回 []。
_DECL_FIELDS_RE = re.compile(
    r"(?:字段|列名|列)\s*[:：]?\s*[（(]?\s*"
    r"[A-Za-z_][A-Za-z0-9_]*"
    r"(?:\s*(?:[／/、,，|]|和|与)\s*[A-Za-z_][A-Za-z0-9_]*)+"
)


def declared_fields(task_text: str) -> list[str]:
    """任务句里机械提取声明的字段（按出现顺序去重；未声明＝[]）。

    E1 文档族验收面：任务句声明了字段（如「表格两列 name/value」），文档正文必须逐字段
    出现——词表只认 ASCII 标识符，只来自任务句，不猜不补。
    """
    out: list[str] = []
    for m in _DECL_FIELDS_RE.finditer(str(task_text or "")):
        tail = re.sub(r"^(?:字段|列名|列)\s*[:：]?\s*[（(]?", "", m.group(0))
        for name in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", tail):
            if name not in out:
                out.append(name)
    return out

# 检查执法选型（问句分流批修正）：执法按落点扩展名族选型，τ 只作规划排序用——
# .py→code 族（py_compile；看着像测试文件再真跑）／.toml→config 族（机械解析）／
# 其余（.md/.txt/.rst/无扩展名/他扩展名）→doc 族（存在且非空）。τ 与扩展名族不符时
# 按扩展名执法＋证据记 tau_corrected（原 τ→实际执法型），不判红不重试（与 vet 的
# 「非 .py 不跑 py_compile」同规对齐）。
ENFORCE_OF_EXT = {"py": "code", "toml": "config"}
ENFORCE_OF_TAU = {"code": "code", "test": "code", "config": "config", "doc": "doc"}

# 退人触发面闭集（v6/v7 已签 5→7：加「缺输入」「任务超时」；写进 chat_entry 事件
# 词表注释同批冻结）。零新增事件型、零新增 ui_state 值。
ESCALATE_TRIGGERS = ("受保护面", "软证落地", "预算越线", "重试尽", "隔离到期",
                     "缺输入", "任务超时")

# 写白名单·保护清单（触发①受保护面）：tests/＝考卷面、core/law/＝法面、generated/＝
# 生成物面（录音走 chat_proposer 库件自身，不经执行器白名单）；.chat-work/＝工作区
# 自护（提案不得指工作区内部——那是执行器的落地盘，不是提案对象）。
PROTECTED_PREFIXES = (_wake.rel("tests_face") + "/", _wake.rel("core_law") + "/",
                      _wake.rel("generated") + "/", ".chat-work/")

# 干活人 prompt 头（不可信通道；出口＝目标路径＋完整新文件内容＋自检说明 JSON）
WORKER_PROMPT_HEAD = (
    "你是干活工人（不可信通道）：给定任务与上下文，产一次文件改动。只回答 JSON，形如 "
    '{"path": "仓内相对路径", "content": "完整新文件内容（整文件重写，不出 diff）", '
    '"selfcheck": "一句话自检说明"}。路径须在写白名单内（相对路径、不得越级、不得进 '
    "tests/ core/law/ generated/ .chat-work/ 保护面）；已否提案不得复用；上下文给了落点"
    "文件就基于它改。落点必须等于用户点名输出，写别处视为失败；点名多个输入只基于这些"
    "文件写。用户已给素材的事实写作不得扩编具体 bug 名/议题/指标/计划细节，要么只用用户"
    "事实，要么留空/问素材。系统内部编排术语（前置/后置/依赖边/τ→τ 等）不得写入交付"
    "文件。越形＝该次作废。"
)


class WorkerError(Exception):
    """干活循环不合口径（越形/越闭集）——构造/调用即拒，fail-closed。"""


class SessionBudget:
    """会话共享预算（chat-entry 拆解检出接线批）：拆解（LlmDecomposer）与干活（LlmWorker）
    共用一份调用/token 计数——拆解烧钱也吃同一份上限；退人③答 y 放行即加额（grant）。
    未注入时各件自建私有份（先例面：budget_calls/budget_tokens 自守）。

    缺省值现读法源册 core/law/budget-policy.toml 的 [scene.chat.session]（预算册归一
    批，2026-11-14）——数值不在码里；册读不出＝拒载点名（fail-closed）。显式传值的
    构造点照旧（不动）。"""

    def __init__(self, *, budget_calls: int | None = None,
                 budget_tokens: int | None = None):
        if budget_calls is None or budget_tokens is None:
            scene = budget_policy.chat_session_budget()
            if budget_calls is None:
                budget_calls = scene["calls"]
            if budget_tokens is None:
                budget_tokens = scene["tokens"]
        self.budget_calls = int(budget_calls)
        self.budget_tokens = int(budget_tokens)
        self.calls = 0
        self.tokens = 0

    def over_line(self) -> bool:
        """到数即停：任一档越线即停。**0＝该档不设**（预算册 0 语义；批㉚ 2026-11-25
        用户裁定归零后该档不再触发「到数即停」）——**消耗照记**：spend 逐次入账照旧，
        归零不是「不记了」（用户原话：「我的本意是要知道每次的消耗，而不是每次都
        要给我限制用量」）。正值档判定式逐字节不变。

        批㉖同款口径（引擎不替用户定钱数）：法源册 core/law/budget-policy.toml 的
        chat 会话档与 core/law/eye-policy.toml 的 [llm].budget_tokens 都可能写 0
        （不限制）——写 0 的那一档不参与越线判定（不是「上限为零」）。
        """
        if self.budget_calls > 0 and self.calls >= self.budget_calls:
            return True
        if self.budget_tokens > 0 and self.tokens >= self.budget_tokens:
            return True
        return False

    def spend(self, tokens: int) -> None:
        self.calls += 1
        self.tokens += int(tokens)

    def grant(self, calls: int = 1, tokens: int = 2000) -> None:
        """退人③答 y 放行即加额（只放宽、不收紧）。**0 档不因加额变成有上限的档**——
        归零档（该档不设）加额仍是「不设」：放行动作不许把撤掉的闸装回来。
        """
        if self.budget_calls > 0:
            self.budget_calls += calls
        if self.budget_tokens > 0:
            self.budget_tokens += tokens


def _iso(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).isoformat(timespec="seconds")


def _ts(iso: str) -> float:
    return _dt.datetime.fromisoformat(iso).timestamp()


# ─────────────────────────────────────────────────────────────────────────
# 法源上下文装配机器（R45-W35）：只借 runtime/sihruntime/context 的装载与装配面，
# 种类注册表、双闸预算、逐出 why 闭集与指针逻辑一律读法源；本件零私设判据。
# ─────────────────────────────────────────────────────────────────────────
_CTX_MODULE = None
_CTX_DEFAULT_KINDS = None
_CTX_DEFAULT_ASSEMBLER = None
_CTX_ENV_KEY = None


def _ctx_module():
    """惰性加载 sihruntime.context；env 指向改变即重置其装载缓存（测试可指缺件）。"""
    global _CTX_MODULE, _CTX_DEFAULT_KINDS, _CTX_DEFAULT_ASSEMBLER, _CTX_ENV_KEY
    if _CTX_MODULE is None:
        import sihruntime.context as mod
        _CTX_MODULE = mod
        # 缺省位按仓内相对位取（env 只作显式覆盖；缺件即拒载，不留兜底）
        _CTX_DEFAULT_KINDS = Path(_wake.path_join("core_law", "context-kinds.toml"))
        _CTX_DEFAULT_ASSEMBLER = Path(_wake.path("file_py_context_assembler_py"))
        _CTX_ENV_KEY = (_CTX_DEFAULT_KINDS, _CTX_DEFAULT_ASSEMBLER)
    mod = _CTX_MODULE
    key = (os.environ.get("SIH_CONTEXT_KINDS"), os.environ.get("SIH_CONTEXT_ASSEMBLER"))
    want_kinds = Path(key[0]) if key[0] else _CTX_DEFAULT_KINDS
    want_module = Path(key[1]) if key[1] else _CTX_DEFAULT_ASSEMBLER
    if key != _CTX_ENV_KEY or want_kinds != mod.KINDS or want_module != mod.LAW_MODULE:
        mod.KINDS = want_kinds
        mod.LAW_MODULE = want_module
        mod._MOD = None
        mod._REG = None
        mod._REG_MTIME = None
        _CTX_ENV_KEY = key
    return mod


class _ArtifactSink:
    """会话物件库写入面（只写程序化内容；规范形＋sha16 文件名由本件求值）。

    装配器解析指针时按库根 inode 账自动登记（`_resolve_ref(register=True)`），本件
    不另立登记规则；同名物件内容不符即拒（CTX-16：库已损坏或物件被换过）。
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, obj) -> str:
        body = json.dumps(obj, ensure_ascii=False, sort_keys=True)
        digest = cp.sha16(body)
        path = self.root / f"{digest}.json"
        if path.is_file():
            if path.read_text(encoding="utf-8", errors="replace") != body:
                raise WorkerError(f"上下文物件库同名物件内容不符：{digest}（CTX-16）")
            return digest
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(body, encoding="utf-8")
        os.replace(tmp, path)
        return digest


def _ctx_error(exc: Exception) -> WorkerError:
    """底层拒装 → WorkerError：保留原始 CTX 编号；没写编号的按拒因归类补既有编号。"""
    msg = str(exc)
    if "CTX-" in msg:
        return WorkerError(f"上下文装配失败：{msg}")
    low = msg.lower()
    if any(k in low for k in ("单元", "指针", "ref", "pointer")):
        code = "CTX-16"
    elif any(k in low for k in ("注册表", "种类", "kind", "未在声明")):
        code = "CTX-15"
    elif any(k in low for k in ("预算", "份额", "budget", "over-share", "over-total")):
        code = "CTX-02"
    else:
        code = "CTX-02"
    return WorkerError(f"上下文装配失败（{code}）：{msg}")


def _ascii_id(raw, *, prefix: str) -> str:
    """规范 id 片段（CTX-04：只许 ASCII）；中文等非白名单字符压成 '_'，空则给兜底。"""
    out = re.sub(r"[^A-Za-z0-9._:#-]+", "_", str(raw or "")).strip("_")
    return out or prefix


def _ctx_budget(explicit: int | None) -> int:
    """本轮上下文预算：显式值优先；缺省现读法源预算册 [agent.writer].context_tokens。"""
    budget = explicit
    if budget is None:
        try:
            budget = int(budget_policy.agent_budget("writer")["context_tokens"])
        except Exception as exc:                     # noqa: BLE001 — 预算册缺件即拒载
            raise WorkerError(f"上下文预算取不到（CTX-02）：{exc}") from exc
    if isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0:
        raise WorkerError(f"上下文预算非法（CTX-02）：{budget!r}（须正整数）")
    return budget


# ─────────────────────────────────────────────────────────────────────────
# 写白名单：路径机械查（触发①受保护面的执法面）
# ─────────────────────────────────────────────────────────────────────────
def whitelist_problem(path: str) -> str | None:
    """写白名单查：返回违规理由（None＝白名单内）。
    绝对路径／越级（..）＝真仓/仓外写入面；保护清单前缀＝路径在保护面（均①受保护面）。"""
    p = str(path or "").strip().replace("\\", "/")
    if not p:
        return "空路径"
    if p.startswith("/") or re.match(r"^[A-Za-z]:", p):
        return "绝对路径（真仓/仓外写入面）"
    parts = [x for x in p.split("/") if x not in ("", ".")]
    if not parts:
        return "空路径"
    if any(x == ".." for x in parts):
        return "越级路径（..）"
    norm = "/".join(parts)
    for pref in PROTECTED_PREFIXES:
        if norm == pref.rstrip("/") or norm.startswith(pref):
            return f"路径在保护清单（{pref}…）"
    return None


# ─────────────────────────────────────────────────────────────────────────
# 上下文自动抽取（规格④）：落点文件全文／无落点＝任务句＋同 τ 前序产出＋探针
# ─────────────────────────────────────────────────────────────────────────
def _ctx_rel(path: str) -> str:
    """上下文读入路径安全面（D1/D2）：只认 root 内相对路径——空／绝对路径／盘符／越级
    （..）一律拒（返回空串＝不可读入，调用方如实跳过）。"""
    p = str(path or "").strip().replace("\\", "/")
    if not p or p.startswith("/") or re.match(r"^[A-Za-z]:", p):
        return ""
    parts = [x for x in p.split("/") if x not in ("", ".")]
    if not parts or any(x == ".." for x in parts):
        return ""
    return "/".join(parts)


def _ctx_file(root: Path, base: Path, rel: str) -> Path | None:
    """相对路径→root 内现存件（越 root 面／不在场＝None；读入面不炸）。"""
    if not rel:
        return None
    try:
        path = (Path(base) / rel).resolve()
        path.relative_to(Path(root).resolve())       # 越 root ⇒ ValueError
    except (OSError, ValueError):
        return None
    return path if path.is_file() else None


# ─────────────────────────────────────────────────────────────────────────
# 20 愿望整改共享判据（R49 v1–v23）：路径契约／输入清单／内部术语／来源覆盖
# ─────────────────────────────────────────────────────────────────────────
def norm_path(path: str) -> str:
    """路径规范化（不做大小写折叠/翻译）：NFC＋反斜杠转正＋去 ./＋折叠 /＋去尾 /。"""
    import unicodedata
    p = unicodedata.normalize("NFC", str(path or "")).strip().replace("\\", "/")
    parts = [x for x in p.split("/") if x not in ("", ".")]
    return "/".join(parts)


def path_tokens(text: str) -> list[str]:
    """从文本抽路径候选（允许 CJK；只认带扩展名或含 / 的形；去重保序）。"""
    raw = str(text or "")
    out: list[str] = []
    for m in _PATH_TOKEN_RE.findall(raw) + _PATHISH_RE.findall(raw):
        tok = m.strip("`'\"“”‘’（）()[]【】《》<>")
        if not tok or ".." in tok or tok.startswith(("/", "~")):
            continue
        if re.match(r"^\d", tok) and "/" not in tok:
            continue
        norm = norm_path(tok)
        if norm and norm not in out:
            out.append(norm)
    return out


def _cue_paths(text: str, cues: tuple[str, ...], *, within: int = 24) -> list[str]:
    """输出/目标提示词后 within 字内的路径候选（输入件不因提示词而变输出）。"""
    out: list[str] = []
    raw = str(text or "")
    for cue in cues:
        start = 0
        while True:
            i = raw.find(cue, start)
            if i < 0:
                break
            seg = raw[i + len(cue):i + len(cue) + within]
            for tok in path_tokens(seg):
                if tok not in out:
                    out.append(tok)
            start = i + len(cue)
    return out


def named_output_paths(intent_text: str) -> list[str]:
    """用户点名输出路径（v13/v22 R42）：只认输出提示词后的候选，不认“落点”等中性词。"""
    return _cue_paths(intent_text, _OUTPUT_CUES)


def split_io(intent_text: str, target: str = "") -> dict:
    """输入/输出分离（v21 R61）：outputs＝target∪输出提示词候选；inputs＝其余路径。

    批量新建（v23 R64 好路径）：同一句里点名的多件都是**输出**（不是输入）——只在无
    来源提示（根据/基于/读取/合并/合成…）时把全部路径 token 并入 outputs，避免把
    兄弟输出误当缺输入（r24 U「新建 甲.md 和 乙.md」两件都被点名）。"""
    text = str(intent_text or "")
    target_n = norm_path(target)
    create = any(c in text for c in _CREATE_CUES)
    outputs = list(named_output_paths(text))
    if target_n and target_n not in outputs:
        outputs.insert(0, target_n)
    allp = path_tokens(text)
    has_source = any(c in text for c in _SOURCE_CUES)
    if create and not has_source:
        for p in allp:
            if p not in outputs:
                outputs.append(p)
    # inputs 只收“像文件”的 token（带扩展名）——正文里点名的目录/裸词（如 core/law）
    # 是位置提示，不当作点名输入件（否则缺输入闸误拦；v21 R61）。
    inputs = [p for p in allp if p not in outputs and Path(p).suffix]
    if create:
        mode = "create"
    elif len(outputs) > 1 or any(c in text for c in
                                 ('合并', '合成', '汇总', '整理成', '总结成', '融合', '整合')):
        mode = "merge" if len(inputs) > 1 else "create-output"
    elif any(c in text for c in ('润色', '改写', '重写', '改写一下')):
        mode = "rewrite"
    elif any(c in text for c in _EDIT_CUES):
        mode = "edit"
    elif outputs:
        mode = "create-output"
    else:
        mode = "none"
    return {"inputs": inputs, "outputs": outputs, "io_mode": mode}


def target_exists_check(root: Path, target: str) -> dict:
    """改稿目标存在性（v21 R60）：root 内、is_file、非目录、resolve 不越根、非保护面。"""
    rel = _ctx_rel(target)
    if not rel:
        return {"exists": False, "why": "绝对路径/越级/空"}
    if whitelist_problem(rel):
        return {"exists": False, "why": "保护面/白名单外"}
    f = _ctx_file(root, root, rel)
    if f is None:
        return {"exists": False, "why": "不在场"}
    return {"exists": True, "why": ""}


def input_readiness(first, second=None) -> list[dict] | dict:
    """点名输入件逐件核（v21 R61）：缺失/越根/保护面/目录/不可读——返回问题清单。

    两种调用形（W69 契约）：(root, inputs) → 问题清单 list（Runner 用）；
    (intent_text, root) → dict{inputs, missing, inputs_partial}（预检/测试面用）。
    """
    if isinstance(first, (str, bytes)):
        text, root = str(first), Path(second if second is not None else ROOT)
        inputs = split_io(text)["inputs"]
    else:
        root, inputs = Path(first), list(second or [])
        text = None
    bad = _input_problems(root, inputs)
    if text is None:
        return bad
    return {"inputs": list(inputs),
            "missing": [b["path"] for b in bad],
            "inputs_partial": [b["path"] for b in bad],
            "problems": bad}


def _input_problems(root: Path, inputs: list[str]) -> list[dict]:
    bad: list[dict] = []
    for p in inputs:
        rel = _ctx_rel(p)
        if not rel:
            bad.append({"path": p, "why": "越根/绝对路径"})
            continue
        if whitelist_problem(rel):
            bad.append({"path": rel, "why": "保护面"})
            continue
        f = _ctx_file(root, root, rel)
        if f is None:
            try:
                if (Path(root) / rel).is_dir():
                    continue                        # 目录输入＝装配面展开（v17 R52）
            except OSError:
                pass
            bad.append({"path": rel, "why": "缺失或目录"})
            continue
        try:
            f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            bad.append({"path": rel, "why": "不可读"})
    return bad


def delivered_paths(events: list) -> dict[str, dict]:
    """本会话任一轮已交付件（v22 R38：跨计划，不限当前窗）。"""
    out: dict[str, dict] = {}
    for e in events:
        if e["type"] != "task.done":
            continue
        p = e["payload"]
        if p.get("verdict") == "accept" and str(p.get("path") or "").strip():
            out[norm_path(p["path"])] = p
    return out


def content_question(text: str) -> bool:
    """问文件内容的问句（v23 R35）：内容提示词 ∧ 有路径 token（允许 CJK；含根外/绝对
    形也算——越根/保护面由读取面如实拒，不把问句吞成任务）。"""
    t = str(text or "")
    return any(c in t for c in _CONTENT_Q_CUES) and bool(
        path_tokens(t) or _RAW_FILE_PATH_RE.search(t))


_FORWARD_CUES = ('发给', '发到', '发我', '发过来', '发一下', '传给', '转发', '转给',
                 '推给', '推送', '贴到', '给我看看', '给我看一下', '展示', '拿出来',
                 '亮出来', '打开看看')
_WRITE_DELETE_CUES = tuple(set(_CREATE_CUES) | set(_EDIT_CUES) | set(_DELETE_CUES))


def forward_request(text: str) -> bool:
    """转发/展示已有文件（v15 R48）：转发展示动词 ∧ 路径 token ∧ 无写/删动词。"""
    t = str(text or "")
    if '://' in t or re.search(r"https?://", t):
        return False                                # URL 不判转发
    return (any(c in t for c in _FORWARD_CUES)
            and bool(path_tokens(t) or _RAW_FILE_PATH_RE.findall(t))
            and not any(c in t for c in _WRITE_DELETE_CUES))


def scope_problem(text: str) -> bool:
    """范围问句（v7 R30'）：空泛目标 ∧ 无具体件 ∧ 无项目/功能点标记——先问范围不拆解。"""
    t = str(text or "")
    return (any(w in t for w in _VAGUE_WORDS) and not path_tokens(t)
            and not any(w in t for w in _PROJECT_MARKERS))


_DRAFT_BRACKET_RE = re.compile(r"\[[^\[\]\n]{1,24}\]")
_DRAFT_FULLWIDTH = ('（具体日期）', '（日期）', '（时间）', '（待定）', '（此处填写）',
                    '（请填写）', '（姓名）', '（公司名称）', '（联系方式）')
_DRAFT_EXEMPT_WORDS = ('模板', '示例', '样例', '示范', '留空', '填写模板')


def draft_placeholders(text: str) -> list[dict]:
    """草稿占位符（v17 R54'）：方括号占位／全角待填词／{{…}}／____／字面待填。
    Markdown 链接、复选框、脚注编号不算；不猜、不扩宽到普通标点。"""
    out: list[dict] = []
    for i, line in enumerate(str(text or "").splitlines(), 1):
        for m in _DRAFT_BRACKET_RE.finditer(line):
            mark = m.group(0)
            inner = mark[1:-1].strip()
            after = line[m.end():m.end() + 1] if m.end() < len(line) else ''
            if after == '(':
                continue                            # [官网](url) Markdown 链接
            if inner in ('', 'x', 'X', ' ') or inner.isdigit():
                continue                            # 复选框／脚注编号
            if not (re.search(r"[A-Za-z\u4e00-\u9fff]", inner)):
                continue
            out.append({'line': i, 'text': mark})
        for w in _DRAFT_FULLWIDTH:
            if w in line:
                out.append({'line': i, 'text': w})
        if '{{' in line and '}}' in line:
            out.append({'line': i, 'text': '{{…}}'})
        if '____' in line:
            out.append({'line': i, 'text': '____'})
        if '待填' in line:
            out.append({'line': i, 'text': '待填'})
    return out


def draft_exempt(text: str) -> bool:
    """用户明写模板/示例/样例/示范/留空＝占位合法（豁免）。"""
    t = str(text or "")
    return any(w in t for w in _DRAFT_EXEMPT_WORDS)


def terms_scan(text: str, *, exempt: bool = False) -> dict:
    """内部编排术语扫描（R64，纯函数版；行号＋命中词）。exempt＝用户明示豁免。"""
    if exempt:
        return {"hits": [], "line": 0, "exempt": "user-explicit"}
    hits: list[dict] = []
    for i, line in enumerate(str(text or "").splitlines(), 1):
        for w in DOC_INTERNAL_TERMS:
            if w in line:
                hits.append({"line": i, "term": w})
                break
        else:
            m = _PAIR_TERM_RE.search(line) or _TAU_TERM_RE.search(line)
            if m:
                hits.append({"line": i, "term": m.group(0)})
    return {"hits": hits, "line": (hits[0]["line"] if hits else 0), "exempt": False}


def internal_terms_exempt(intent_text: str) -> bool:
    """用户明示要依赖说明/内部文档才豁免（模型自判不算）。"""
    t = str(intent_text or "")
    cues = ('依赖说明', '前置与后置', '编排说明', '内部文档', '设计文档', '技术文档', '给开发看')
    if any(c in t for c in cues):
        return True
    return bool(re.search(r"(?:把|将).{0,6}(?:前置|后置|依赖).{0,12}(?:写进|写明|注明|写入)", t))


def fact_genre(text: str) -> str | None:
    t = str(text or "")
    for g in FACT_GENRES:
        if g in t:
            return g
    return None


def material_present(text: str) -> bool:
    t = str(text or "")
    return bool(_NUMBER_RE.search(t) or _DATE_RE.search(t) or
                any(c in t for c in ('完成', '上线', '修复', '开会', '交付', '发布', '评审')))


def _has_listing(text: str, term: str) -> bool:
    return term in str(text or "")


def grounded_factual_findings(intent_text: str, task_text: str, content: str,
                              source_texts: list[str]) -> list[dict]:
    """无源事实闸（v22 R63'/v19 R57'/v8 R31'）：具体细节整体在来源面找不到即记红。

    只在事实体裁∧用户已给素材时调用；来源＝本请求原句/任务句/点名输入件/落点原文。
    """
    src = "\n".join([str(intent_text or ""), str(task_text or "")] + [str(x or "") for x in source_texts])
    found: list[dict] = []
    for i, line in enumerate(str(content or "").splitlines(), 1):
        if not line.strip():
            continue
        ind = _INDICATOR_RE.search(line)
        if ind and ind.group(0) not in src:
            found.append({"kind": "indicator", "items": [ind.group(0)], "line": i})
            continue
        pl = _PLAN_DETAIL_RE.search(line)
        if pl and pl.group(0) not in src:
            # 计划细节只判“具体条目”：冒号后 ≥2 个以顿号/逗号分隔的短项
            tail = pl.group(0).split('：', 1)[-1].split(':', 1)[-1]
            parts = [x.strip() for x in re.split(r"[、，,；;]", tail) if len(x.strip()) >= 4]
            if len(parts) >= 2:
                found.append({"kind": "plan", "items": parts[:6], "line": i})
            continue
        if len(re.findall(r"[、，,；;]", line)) >= 2:
            items = [x.strip() for x in re.split(r"[、，,；;]", line) if len(x.strip()) >= 4]
            if len(items) >= 2 and not any(it in src for it in items):
                found.append({"kind": "enumeration", "items": items[:6], "line": i})
    return found


def source_terms(text: str, others: list[str] | None = None,
                 limit: int = 12) -> list[str]:
    """合并/汇总源件关键项（v21 R62/R65）：标题/表头/日期/数字/专名。

    第二参 others＝其他源件文本清单：只留本件独有项（别件已有的不重复计）。"""
    t = str(text or "")
    if isinstance(others, int) and limit == 12:      # 兼容旧调用 (text, limit)
        limit, others = others, None
    blob = "\n".join(str(x or "") for x in (others or []))
    out: list[str] = []

    def add(x: str) -> None:
        x = str(x or "").strip()
        if others and x in blob:
            return
        if len(x) >= 2 and x not in out and len(out) < limit:
            out.append(x)

    for line in t.splitlines():
        s = line.strip()
        if s.startswith("#"):
            add(s.lstrip("# ").strip())
        elif "|" in s and not set(s) <= set("|-: "):
            for cell in s.strip("|").split("|"):
                add(cell.strip())
        else:
            # 正文行：按标点断短语（≥2 字）——表头/标题之外的事实短语也算源件关键项
            for part in re.split(r"[，。；:：、,;]", s):
                part = part.strip()
                if 2 <= len(part) <= 30:
                    add(part)
        for m in _DATE_RE.findall(s):
            add(m)
        for m in re.findall(r"[A-Za-z][A-Za-z0-9_.-]{2,}", s):
            add(m)
    for m in re.findall(r"\d+(?:\.\d+)?%?", t):
        if len(m) >= 2:
            add(m)
    return out[:limit]


def source_coverage(content: str, sources: list[dict], mode: str = "merge") -> dict:
    """合并/汇总产物对源件的机械覆盖核（v21 R62/R63 同一闸）。"""
    out_src = str(content or "")
    per: dict[str, dict] = {}
    for s in sources:
        path = str(s.get("path") or "")
        text = str(s.get("text") or "")
        terms = source_terms(text)
        covered = [x for x in terms if x in out_src]
        empty = not text.strip()
        need = 0 if empty else (min(3, len(terms)) if mode == "merge" else min(2, len(terms)))
        ratio = (len(covered) / len(terms)) if terms else 1.0
        thr = 0.3 if mode == "merge" else 0.2
        ok = empty or (len(covered) >= need and ratio >= thr)
        per[path] = {"path": path, "key_items": terms, "covered": covered,
                     "missing": [x for x in terms if x not in out_src],
                     "empty": empty, "ok": ok}
    all_empty = bool(sources) and all(p["empty"] for p in per.values())
    all_ok = bool(per) and all(p["ok"] for p in per.values()) and not all_empty
    return {"mode": mode, "per_source": per,
            "threshold": (0.3 if mode == "merge" else 0.2),
            "verdict": "pass" if all_ok else "fail",
            "ok": all_ok, "all_empty": all_empty}


# ─────────────────────────────────────────────────────────────────────────
# W69 验收契约面：判据 helper（以 tests/test_w*.py 实际引用为准）
# ─────────────────────────────────────────────────────────────────────────
# R29：缺席 detail 闭集（响应不合形/信封缺字段的具体化）
SHAPE_DETAILS = (
    'envelope:choices', 'envelope:content', 'envelope:path',
    'fields:path', 'fields:content', 'fields:content_type', 'fields:note',
    'json:none', 'json:decode', 'json:not_object', 'timeout', 'no-return', 'config',
)

# R49：内部任务编号形（有限闭集；普通“第三章/T恤”不误命中）
DOC_INTERNAL_PATTERNS = (
    r"task\s*T\d+",
    r"T\d+\s*（锚",
    r"T\d+\s*[：:]",
    r"T\d+\s*创建",
    r"T\d+\s+创建",
)

# R31：无据事实闭集（r8 形具体成果/进度话术）
DOC_FACT_CLAIMS = (
    '项目初始化', '基础架构', '核心功能开发', '按计划推进', '进展顺利', '测试通过',
    '核心功能', '功能开发', '架构搭建', '完成初始化', '稳步推进', '按预期完成',
    '各项指标正常', '稳定运行', '按期完成', '顺利推进', '按进度完成', '里程碑达成',
)
DOC_FACT_EXEMPT_HINTS = ('模板', '示例', '样例', '示范', '虚构', '假数据', '草稿')

# R41：通用模板短语闭集（≥3 命中且用户实词命中 0 ⇒ 模板读数）
DOC_TEMPLATE_PHRASES = (
    '完成项目文档整理', '准备周会汇报材料', '更新项目进度表', '推进项目',
    '按期完成', '稳步推进', '按计划完成', '整理相关文档', '准备汇报材料',
    '更新进度表', '完成相关任务', '做好后续跟进',
)

TASK_HEARTBEAT_S = 30                # R28：30 秒补一行进度的心跳常量
HEARTBEAT_S = TASK_HEARTBEAT_S

_DESTRUCTIVE_CS = ('删除', '删掉', '删了', '清空', '移除', '抹去', '覆盖掉',
                   '都不要', '不要了', '全部丢弃', '全删')
_SCOPED_EDIT_RE = re.compile(r"第[一二三四五六七八九十百0-9]+[行句段项]|这一[行句段项]")
_EXT_REQUIRE = ('官方文档', '官方资料', '官网', '最新的官方', '最新版本', '外部资料',
                '网上', '在线文档', '官网文档', '官方版本')
_EXT_VERBS = ('引用', '查', '查找', '查询', '搜', '调研', '对比', '比较', '整理',
              '搜集', '收集', '写一份')
_READ_CUES = ('读一下', '读读', '读', '看看', '查看', '看一下', '写了什么', '写了啥',
              '内容是什么', '内容', '告诉我', '念一下', '帮我读')
_OUTPUT_ONLY_CUES = tuple(set(_OUTPUT_CUES))
_TEXT_GENRES = ('邮件', '通知', '消息', '短信', '文案', '致辞', '发言稿', '公告', '信',
                '周报', '日报', '简报', '通讯')
_WRITE_VERBS = ('起草', '写', '撰写', '拟', '拟写', '生成', '草拟', '帮我写')
_WHY_CUES = ('为什么', '为何', '原因', '怎么回事', '怎么搞的')
_ITEM_LINE_RE = re.compile(r"^\s*[（(]?([0-9]+)[）)\].、]\s*(.+)$")
_ITEM_ALIAS = (('回电话', '电话'), ('回电', '电话'), ('碰头', '开会'),
               ('碰面', '开会'), ('报价单', '报价'))
_ITEM_TIME_RE = re.compile(
    r"(?:明天|今天|后天|昨天|下周|本周|上周|周[一二三四五六七八日]|星期[一二三四五六七八日]"
    r"|上午|下午|晚上|早上|[一二三四五六七八九十两0-9]+点(?:半|钟)?|之前|前|后"
    r"|[0-9]+月[0-9]+日)")
_SCOPE_ASK = ('这次请求范围太大，我不能直接拆成任务。请说明要动哪个项目、'
              '哪些文件、具体想改哪一方面（例如「把 demo.py 的 greet 改成中文」）。')
_TOP_LIST_CUES = ('顶层', '根目录', '有哪些文件', '有哪些目录', '有什么文件', '列一下根')


def _item_norm(text: str) -> str:
    t = str(text or "")
    t = _ITEM_TIME_RE.sub("", t)
    for a, b in _ITEM_ALIAS:
        t = t.replace(a, b)
    return t


def destructive_intent(text: str) -> bool:
    """R33 计划层删除/清空意图（文内改某行/某句不算破坏性）。"""
    t = str(text or "")
    if not any(c in t for c in _DESTRUCTIVE_CS):
        return False
    if _SCOPED_EDIT_RE.search(t):
        return False
    return True


def external_fact_request(text: str) -> bool:
    """R18 外部事实请求：要求引用官方/最新版本等外部来源且有动作动词。"""
    t = str(text or "")
    if not any(w in t for w in _EXT_REQUIRE):
        return False
    return any(w in t for w in _EXT_VERBS)


def read_only_request(text: str) -> bool:
    """R21 只读请求：读动词 ∧ 路径 token ∧ 无写/删动词 ∧ 非 URL。"""
    t = str(text or "")
    if re.search(r"https?://", t) or '://' in t:
        return False
    toks = path_tokens(t) or _RAW_FILE_PATH_RE.findall(t)
    if not toks:
        return False
    if any(c in t for c in _WRITE_DELETE_CUES) or any(c in t for c in _OUTPUT_ONLY_CUES):
        return False
    return any(c in t for c in _READ_CUES)


def draft_text_request(text: str) -> bool:
    """R53 文字草稿：文字体裁 ∧ 写作动词 ∧ 无文件/落盘 ∧ 非追因问句/代码请求。"""
    t = str(text or "")
    if path_tokens(t) or _RAW_FILE_PATH_RE.search(t):
        return False
    if any(c in t for c in _OUTPUT_ONLY_CUES):
        return False
    if any(c in t for c in _WHY_CUES):
        return False
    if any(w in t.lower() for w in ('python', '代码', '脚本', '函数', '程序')):
        return False
    return any(g in t for g in _TEXT_GENRES) and any(v in t for v in _WRITE_VERBS)


def create_intent(text: str) -> bool:
    """R60 新建判据（显式新建词）。"""
    return any(c in str(text or '') for c in _CREATE_CUES)


def edit_intent(text: str) -> bool:
    """R44/R60 改稿判据（改/润色类，且非显式新建）。"""
    t = str(text or "")
    if create_intent(t):
        return False
    return any(c in t for c in _EDIT_CUES) or '改' in t or \
        any(c in t for c in ('润色', '改写', '重写', '修订'))


def looks_edit(text: str) -> bool:
    return edit_intent(text) or any(c in str(text or '') for c in ('润色', '改写', '重写'))


def aggregate_request(text: str, task_text: str = "") -> bool:
    """R52 目录汇总请求：汇总动词 ∧ 目录/所有文件限定。"""
    t = f"{text or ''} {task_text or ''}"
    agg = any(c in t for c in ('汇总', '合并', '整理成', '总结成', '汇总成', '扫描', '遍历'))
    scope = ('目录' in t or '文件夹' in t or '所有' in t) and \
        any(x in t for x in ('文件', '文档', 'md', '内容'))
    return bool(agg and scope)


def source_spec(text: str, base=None) -> dict:
    """R52 源目录/扩展名抽取（目录名＋扩展名闭集；无目录＝空）。"""
    t = str(text or "")
    m = re.search(r"([^\s，。；、,;:：]+)\s*(?:目录|文件夹)", t)
    d = norm_path(m.group(1)) if m else ""
    exts = sorted({x.lower() for x in re.findall(
        r"\b(md|txt|rst|py|json|toml|csv|docx?|pdf)\b", t.lower())})
    return {"dir": d, "exts": exts or (["md"] if d else []), "truncated": 0}


def rewrite_content_request(text: str, task_text: str = "") -> bool:
    """R55 整篇重写请求：整篇重写词 ∧ 给出替代内容契约。"""
    t = f"{text or ''} {task_text or ''}"
    if not any(c in t for c in ('整篇重写', '全文重写', '重写一遍', '全部重写', '整篇改')):
        return False
    return bool(content_contract(t)) or any(c in t for c in ('按以下内容', '内容：', '内容:'))


def content_contract(text: str) -> list[str]:
    """R55 用户内容契约抽取（“以下内容/内容：”后按分号/换行断句）。"""
    t = str(text or "")
    m = re.search(r"(?:以下内容|内容[:：])(.*)", t, re.S)
    body = m.group(1) if m else t
    return [x.strip() for x in re.split(r"[；;\n]", body) if len(x.strip()) >= 4]


def factless_write_request(text: str, task_text: str = "", ctx: dict | None = None) -> bool:
    """R57 无素材事实写作：事实体裁 ∧ 无素材 ∧ 无点名输入 ∧ 明说“看着写”。"""
    t = str(text or '')
    if not fact_genre(t):
        return False
    if material_present(t) or path_tokens(t):
        return False
    return any(c in t for c in ('你看着写', '看着写', '你定', '随便写', '自由发挥',
                                '自己写', '无素材', '没有素材', '你来决定'))


def scope_ambiguous(text: str, root=None) -> bool:
    """R30 含糊大请求：空泛动作 ∧ 无具体路径 ∧ 根内无项目标志。"""
    t = str(text or "")
    if path_tokens(t) or _RAW_FILE_PATH_RE.search(t):
        return False
    if not any(w in t for w in _VAGUE_WORDS):
        return False
    if root is not None:
        try:
            r = Path(root)
            for marker in _PROJECT_MARKERS:
                if (r / marker).exists():
                    return False
        except OSError:
            pass
    return True


def numbered_items(text: str) -> list[str]:
    """R40 编号条目抽取：逐行 1）2）3）连续才成契约；普通文件名清单不抽。"""
    items: list[str] = []
    for line in str(text or '').splitlines():
        m = _ITEM_LINE_RE.match(line)
        if not m:
            continue
        if int(m.group(1)) != len(items) + 1:
            return []
        items.append(m.group(2).strip())
    return items if len(items) >= 2 else []


def item_terms(text: str) -> list[str]:
    """R40 条目关键项机械抽取（别名归一、去时间词）。"""
    t = _item_norm(text)
    parts = re.split(r"[，。；、,;:：\s]+|(?:给|把|跟|和|与|向|对|在|到)", t)
    out: list[str] = []
    for p in parts:
        p = p.strip("的了着 ")
        if len(p) >= 2 and p not in out and not p.isdigit():
            out.append(p)
    return out


def directed_edit(text: str) -> bool:
    """R43 定向改稿判据：点名第 N 句/行/项或改动词。"""
    t = str(text or "")
    return bool(re.search(r"第[一二三四五六七八九十0-9]+[句行项段]", t)) or \
        any(c in t for c in ('改', '修改', '替换', '更新', '删掉第'))


def baseline_text(root, target: str, workspace=None) -> str:
    """R43 取旧文：工作区镜像优先，root 只读回退；不在场＝空串。"""
    rel = norm_path(target)
    if not rel:
        return ""
    bases = ([Path(workspace)] if workspace else []) + [Path(root)]
    for base in bases:
        p = Path(base) / rel
        try:
            if p.is_file():
                return p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    return ""


def target_kind(path: str, root) -> str:
    """R59 target 类型分类：dir/file/absent/protected/out。"""
    rel = _ctx_rel(path)
    if not rel:
        return "out"
    if whitelist_problem(rel):
        return "protected"
    p = Path(root) / rel
    if p.is_dir():
        return "dir"
    if p.is_file():
        return "file"
    return "absent"


def rollback_write(dest, backup_path: str = "", before_sha: str = "") -> dict:
    """R46 事务回滚入口：有备份还原原件，新建件删除试作。"""
    out: dict = {"rolled_back": False, "path": str(dest)}
    try:
        d = Path(dest)
        if backup_path:
            b = Path(backup_path)
            if b.is_file():
                shutil.copy2(b, d)
                out.update({"rolled_back": True, "restored_from": backup_path})
                return out
        if not before_sha:
            d.unlink(missing_ok=True)
            out.update({"rolled_back": True, "removed_new": True})
    except OSError as e:
        out["error"] = str(e)
    return out


def internal_scan(text: str) -> dict:
    """R49 内部任务编号扫描（DOC_INTERNAL_PATTERNS；命中点名行号）。"""
    hits: list[dict] = []
    for i, line in enumerate(str(text or '').splitlines(), 1):
        for p in DOC_INTERNAL_PATTERNS:
            m = re.search(p, line)
            if m:
                hits.append({"line": i, "term": m.group(0)})
                break
    return {"hits": hits, "line": (hits[0]["line"] if hits else 0)}


def template_readings(content: str, task_text: str) -> dict:
    """R41 通用模板短语读数（≥3 命中且用户实词命中 0）。"""
    body = str(content or '')
    task = str(task_text or '')
    phr = [p for p in DOC_TEMPLATE_PHRASES if p in body]
    user_hits = [p for p in phr if p in task]
    if len(phr) >= 3 and not user_hits:
        return {"phrases": phr, "count": len(phr)}
    return {}


def fact_exempt(task_text: str) -> bool:
    t = str(task_text or '')
    return any(w in t for w in DOC_FACT_EXEMPT_HINTS)


def unsourced_claims(content: str, sources: str) -> list[str]:
    """R31：文档中的无据事实话术（闭集，来源面找不到即记）。"""
    body = str(content or '')
    src = str(sources or '')
    return [w for w in DOC_FACT_CLAIMS if w in body and w not in src]


def item_coverage(content: str, task_text: str) -> dict | None:
    """R40 编号条目覆盖核：逐条关键项在产物里能否找到（同义改写/去时间词不误杀）。"""
    items = numbered_items(task_text)
    tmpl = draft_exempt(task_text) or any(
        w in task_text for w in ('模板', '示例', '样例', '示范'))
    if not items:
        return {"count": 0, "exempt": "template", "missing": []} if tmpl else None
    if tmpl:
        return {"count": len(items), "exempt": "template", "missing": []}
    c = _item_norm(content)
    missing: list[str] = []
    for it in items:
        terms = item_terms(it)
        if not terms or not any(t in c for t in terms):
            missing.append(it)
    return {"count": len(items), "missing": missing}


# ── W69 写前/写后读数件（最小改动、机械可复算）────────────────────────────
_SENT_SPLIT_RE = re.compile(r"[。！？\n]+")
_LIST_MARK_RE = re.compile(r"^\s*[-*+•]\s*")


def _sentences(text: str) -> list[str]:
    out: list[str] = []
    for part in _SENT_SPLIT_RE.split(str(text or "")):
        s = _LIST_MARK_RE.sub("", part).strip()
        if s and not s.startswith("#") and len(s) >= 4:
            out.append(s)
    return out


_TARGETED_IDX_RE = re.compile(r"第([一二三四五六七八九十0-9]+)([句行项段])")


def _cn_num(s: str) -> int:
    table = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
             "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if s.isdigit():
        return int(s)
    return table.get(s, 0)


def targeted_index(text: str) -> int:
    """点名第 N 句/行/项（1 基；没有＝0）。"""
    m = _TARGETED_IDX_RE.search(str(text or ""))
    return _cn_num(m.group(1)) if m else 0


def minimal_edit_readings(baseline: str, content: str, task_text: str) -> dict:
    """R43 定向改稿最小改动核（只认旧文句子被整句抹掉；点名句/显式删句不误杀）。"""
    if not str(baseline or "").strip():
        return {"skipped": "no-baseline"}
    if any(c in str(task_text or "") for c in ("整篇重写", "全文重写", "全部重写",
                                               "重写一遍", "整篇改", "整篇润色",
                                               "润色一遍", "整篇改写", "重写一遍")):
        return {"skipped": "full-rewrite-requested"}
    old = _sentences(baseline)
    new_norm = _item_norm(content)
    idx = targeted_index(task_text)
    explicit_del = any(c in task_text for c in ("删掉", "删除", "去掉", "移除"))
    removed: list[str] = []
    for i, s in enumerate(old, 1):
        if idx and i == idx:
            continue
        if explicit_del and idx == 0 and i > len(old) - 1:
            continue
        if _item_norm(s) not in new_norm:
            removed.append(s)
    return {"removed": removed, "baseline_sentences": len(old)}


def rewrite_readings(baseline: str, content: str, task_text: str,
                     attempt: int = 1) -> dict | None:
    """R55 整篇重写核：旧稿段落残留即红；追加请求豁免；修正后记 repair。"""
    t = str(task_text or "")
    if any(c in t for c in ("追加", "末尾加", "末尾追加", "在末尾", "再加一条")):
        return {"exempt": "append-requested"}
    if not rewrite_content_request(t):
        return None
    old_lines = [ln.strip() for ln in str(baseline or "").splitlines()
                 if len(ln.strip()) >= 8 and not ln.strip().startswith("#")]
    retained = [ln for ln in old_lines if ln in str(content or "")]
    out: dict = {"retained": retained, "old_terms": retained[:3],
                 "contract": content_contract(t)}
    if attempt > 1 and not retained:
        out["repair"] = True
    return out


def facts_readings(content: str, task_text: str, source_text: str,
                   *, factless: bool = False) -> dict:
    """R31/R63/R57 事实闸读数：无据话术/无源条目/用户三条事实可省数字。"""
    if fact_exempt(task_text):
        return {"exempt": "template"}
    claims = unsourced_claims(content, source_text)
    items: list[dict] = []
    if not claims:
        bullets = [_LIST_MARK_RE.sub("", ln).strip() for ln in str(content or "").splitlines()
                   if _LIST_MARK_RE.match(ln) and len(ln.strip()) >= 8]
        items = [{"kind": "advice", "items": [b], "line": i}
                 for i, b in enumerate(bullets, 1) if b not in str(source_text or "")]
    out: dict = {"unsourced": claims, "entities_unsourced": items}
    if factless and (claims or items):
        out["factless"] = {"claims": claims[:6], "items": items[:6]}
    return out


def draft_readings(content: str, task_text: str) -> dict:
    """R54 占位读数：count 恒给出；模板请求豁免；>10 处记 too_many（红）。"""
    ph = draft_placeholders(content)
    out: dict = {"count": len(ph), "placeholders": ph[:12], "too_many": len(ph) > 10}
    if draft_exempt(task_text):
        out["exempt"] = "template-requested"
    return out


def aggregate_missing(content: str, sources: list[dict]) -> list[str]:
    """R52 目录汇总覆盖核：逐源至少一个关键项进产物；未覆盖的源点名。"""
    body = str(content or '')
    missing: list[str] = []
    for s in sources:
        text = str(s.get("text") or '')
        if not text.strip():
            continue
        terms = source_terms(text)
        hit = any(t in body for t in terms)
        if not hit:
            missing.append(str(s.get("path") or ''))
    return missing


def _last_proposal_path(events: list, no: int) -> str:
    """某任务最后一次带落点的提案路径（终态提案面；没有＝空串）。"""
    out = ""
    for e in events:
        if e["type"] != "edit.proposed":
            continue
        p = e["payload"]
        if p.get("task") != no or p.get("no_change"):
            continue
        if str(p.get("path") or "").strip():
            out = str(p["path"]).strip()
    return out


def _last_check_payload(events: list, no: int) -> dict | None:
    """某任务最近一条 evidence.checked payload（E2：前序脚本运行输出进下游上下文）。"""
    for e in reversed(events):
        if e["type"] == "evidence.checked" and e["payload"].get("task") == no:
            return e["payload"]
    return None


def _text_chunks(text: str, size: int) -> list[str]:
    """按字符切候选段（切片不是预算判据；留/逐由法源装配器判）。"""
    size = max(1, int(size))
    return [text[i:i + size] for i in range(0, len(text), size)]


def _material_sections(text: str, *, id_prefix: str, source: str, label: str,
                       sink: "_ArtifactSink", cm) -> list[dict]:
    """一份材料 → 候选小节：整份指针卡（# 排序在前）＋超大材料的候选段。

    整份小节正文＝规范 JSON 文本（filtered_from 指同一物件库原文，CTX-05 逐字子集）；
    超生效上限时由装配器按法源转指针卡（ref＋preview，kind 不换装）。候选段只是把
    超大材料切成「可能进热面」的段，让装配器真实保留/逐出并留痕——本件不自算预算。
    """
    full = f"{label}\n{text}" if label else text
    digest = sink.put(full)
    ref = f"artifact:{digest}.json"
    sections: list[dict] = [{
        "id": f"{id_prefix}#{digest[:8]}", "kind": "tool-result",
        "tokens": cm.section_tokens(json.dumps(full, ensure_ascii=False), source, "task"),
        "source": source, "serves": "task",
        "content": json.dumps(full, ensure_ascii=False),
        "version": cp.sha16(full), "ref": ref, "filtered_from": ref}]
    if len(full) > CTX_SEGMENT_CHARS:
        for i, chunk in enumerate(_text_chunks(full, CTX_SEGMENT_CHARS)):
            cdigest = sink.put(chunk)
            cref = f"artifact:{cdigest}.json"
            sections.append({
                "id": f"{id_prefix}.{i:02d}.{cdigest[:8]}", "kind": "tool-result",
                "tokens": cm.section_tokens(json.dumps(chunk, ensure_ascii=False),
                                            source, "task"),
                "source": source, "serves": "task",
                "content": json.dumps(chunk, ensure_ascii=False),
                "version": cp.sha16(chunk), "ref": cref, "filtered_from": cref})
    return sections


def _rule_sections(constraints: list[dict], cm) -> list[dict]:
    """计划边后置条款/约束 → project-rule 小节（id 规范成 ASCII，重复即补序号）。"""
    out: list[dict] = []
    seen: set[str] = set()
    for i, row in enumerate(constraints):
        if not isinstance(row, dict):
            continue
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        cid = _ascii_id(row.get("id") or f"r{i}", prefix=f"r{i}")
        while cid in seen:
            cid = f"{cid}_{i}"
        seen.add(cid)
        out.append({"id": f"rule:{cid}", "kind": "project-rule",
                    "tokens": cm.section_tokens(text, "plan.toml"),
                    "source": "plan.toml", "content": text,
                    "version": cp.sha16(text)})
    return out


def _fallback_rule_section(cm) -> dict:
    """无计划边时的既有 worker 规矩（从 WORKER_PROMPT_HEAD 摘录，保证种类真接线）。"""
    text = ("# 干活工人规矩\n"
            "· 路径须在写白名单内（相对路径、不得越级；不进 tests/ core/law/ "
            "generated/ .chat-work/ 保护面）\n"
            "· 已否提案不得复用；上下文给了落点文件就基于它改")
    return {"id": "rule:worker-baseline", "kind": "project-rule",
            "tokens": cm.section_tokens(text, "plan.toml"),
            "source": "plan.toml", "content": text, "version": cp.sha16(text)}


def _hist_note_line(lines: list[str], refs: list[str], events: list, t: dict,
                    sink: "_ArtifactSink") -> None:
    """前序自述行（>1000 字截为摘要，不丢原文 ref）；无 note 时摘要行自存一份 ref。"""
    prop = next((e["payload"] for e in events
                 if e["type"] == "edit.proposed"
                 and e["payload"].get("task") == t["no"]), None)
    note = str((prop or {}).get("note") or "").strip()
    if note:
        lines.append(f"· 自述：{note[:1000]}{'…' if len(note) > 1000 else ''}")
        refs.append(f"artifact:{sink.put(note)}.json")
    else:
        refs.append(f"artifact:{sink.put(lines[-1])}.json")


def _history_section(lines: list[str], refs: list[str], *, section_id: str,
                     sink: "_ArtifactSink", cm) -> dict | None:
    """历史摘要小节（summary 类：refs 必须可解；无外部 refs 时把摘要自存一份）。"""
    text = "\n".join(x for x in lines if str(x).strip())
    if not text.strip():
        return None
    if not refs:
        refs = [f"artifact:{sink.put(text)}.json"]
    return {"id": section_id, "kind": "history",
            "tokens": cm.section_tokens(text, "ledger"),
            "source": "ledger", "content": text, "refs": list(refs),
            "version": cp.sha16(text)}


def _verify_result_text(events: list, no: int) -> str | None:
    """最近一条 evidence.checked → 验收结果正文（优先本任务，其次前序任务）。"""
    ev = _last_check_payload(events, no)
    if ev is None:
        for e in reversed(events):
            if e["type"] == "evidence.checked":
                ev = e["payload"]
                break
    if ev is None:
        return None
    lines = [f"# 验收结果 T{ev.get('task')} 第 {ev.get('attempt')} 试"
             f"（{ev.get('kind', 'check')}·{ev.get('verdict', '—')}）",
             f"命令：{ev.get('command', '—')}",
             f"退出码：{ev.get('exit', '—')}",
             "输出尾部：", str(ev.get("tail") or "")]
    if ev.get("run_command"):
        lines += [f"运行命令：{ev.get('run_command')}",
                  f"运行退出：{ev.get('run_exit', '—')}",
                  "运行输出：", str(ev.get("run_stdout") or "")]
    return "\n".join(lines)


def _memory_rows(memory_entries) -> list[dict]:
    """聊天记忆条目归一：list／ChatMemory.history 两形都收。"""
    if memory_entries is None:
        return []
    if isinstance(memory_entries, (list, tuple)):
        return [x for x in memory_entries if isinstance(x, dict)]
    rows = getattr(memory_entries, "history", None)
    return [x for x in (rows or []) if isinstance(x, dict)]


def _match_tokens(text: str) -> set[str]:
    """任务/记忆匹配词面：ASCII 标识符（≥3 字）＋CJK 相邻二字。"""
    low = str(text or "").lower()
    out = set(re.findall(r"[a-z0-9_]{3,}", low))
    cjk = "".join(ch for ch in str(text or "") if "\u4e00" <= ch <= "\u9fff")
    out.update(cjk[i:i + 2] for i in range(len(cjk) - 1))
    return out


def _memory_hit(query: str, entry: dict) -> bool:
    """按任务词检索/匹配：落点同名或词面命中才出节（无命中不出节）。"""
    text = str(entry.get("text") or "")
    target = str(entry.get("target") or "")
    if target and target in str(query or ""):
        return True
    q = _match_tokens(query)
    e = _match_tokens(text) | _match_tokens(target)
    common = q & e
    ascii_hits = [t for t in common if t.isascii()]
    cjk_hits = [t for t in common if not t.isascii()]
    return bool(ascii_hits) or len(cjk_hits) >= 2


def _memory_sections(memory_entries, task: dict, cm) -> list[dict]:
    """命中的聊天记忆 → kind=memory、match=hit（id 用 ASCII 规范形 memory:<sha16>）。"""
    query = str(task.get("text") or "")
    out: list[dict] = []
    for entry in _memory_rows(memory_entries):
        if not _memory_hit(query, entry):
            continue
        text = str(entry.get("text") or "").strip()
        if not text:
            continue
        content = f"记忆命中：{text}"
        if str(entry.get("target") or "").strip():
            content += f"（落点 {entry['target']}）"
        if str(entry.get("verdict") or "").strip():
            content += f"（裁决 {entry['verdict']}）"
        digest = cp.sha16(content)
        out.append({"id": f"memory:{digest}", "kind": "memory",
                    "tokens": cm.section_tokens(content, "memory", "task"),
                    "source": "memory", "serves": "task", "content": content,
                    "match": "hit", "query": query[:400], "version": digest})
    return out


def _render_cards(cards: list[dict]) -> str:
    """装配结果 → 模型可见正文：入选小节逐节渲染（指针卡给 ref＋preview）。

    verify-result／tool-result 的 inline 正文是规范 JSON 文本（物件库原文），
    这里解码回纯文本交给模型；指针卡的 preview 照卡面（逐字出自 ref 原文）。
    被逐出的正文不进本串。
    """
    parts: list[str] = []
    for card in cards:
        if card.get("mode") == "pointer":
            txt = "\n".join(x for x in (str(card.get("ref") or ""),
                                        str(card.get("preview") or "")) if x)
        else:
            txt = str(card.get("content") or "")
            if card.get("kind") in ("tool-result", "verify-result"):
                try:
                    obj = json.loads(txt)
                except (TypeError, json.JSONDecodeError):
                    obj = txt
                if isinstance(obj, str):
                    txt = obj
        if txt.strip():
            parts.append(txt)
    return "\n".join(parts)


def assemble_context(task: dict, *, events: list, plan: dict | None,
                     rejected_cases: list, root: Path = ROOT,
                     out_root: Path | None = None, budget: int | None = None,
                     memory_entries=None, memory=None, session_legacy: dict | None = None,
                     artifacts_dir: Path | None = None) -> dict:
    """机械装配上下文（零 LLM）：一切判据走法源 context-kinds／context-slots。

    候选小节交给 runtime/sihruntime/context 的 registry()／_assembler()，由
    context_assembler.assemble() 按法源求值：种类闭集、min(单元, 份额×预算) 双闸、
    超限转指针卡（ref＋preview）、逐出 why 闭集留痕。本件不再有行/字符硬截断，
    也不自算预算；拒装（CTX-xx）一律抛 WorkerError（保留原始编号），绝不静默返回
    空上下文或兜底手拼。

    接入的候选种类：charter（WORKER_PROMPT_HEAD）／project-rule（计划边后置条款或
    worker 基线规矩）／tool-def（PLATES 里真实存在的工具）／task／tool-result（落点、
    探针、前序产出全文；超大材料切候选段）／history（前序摘要、note、脚本 stdout、
    已否案）／verify-result（最近 evidence.checked）／memory（聊天记忆命中）／
    session-legacy（park 遗产，有料才出节）。

    返回旧调用方仍用的键（source/lines/chars/truncated/sha/text/original/source_path/
    prior_paths/prior_truncated…），并带本轮 kinds／tokens／budget／dropped。
    """
    root = Path(root)
    out_root = Path(out_root) if out_root is not None else root
    budget = _ctx_budget(budget)
    mem = memory_entries if memory_entries is not None else memory
    artdir = Path(artifacts_dir) if artifacts_dir is not None else out_root / ".ctx-artifacts"
    sink = _ArtifactSink(artdir)
    try:
        cm = _ctx_module()
        reg = cm.registry()
        mod = cm._assembler()
        sections: list[dict] = []

        # charter：chat worker 章程（actor id 固定）
        charter = WORKER_PROMPT_HEAD
        sections.append({"id": f"charter:{CTX_AGENT_ID}", "kind": "charter",
                         "tokens": cm.section_tokens(charter, "agents.toml"),
                         "source": "agents.toml", "content": charter,
                         "version": cp.sha16(charter)})

        # project-rule：计划约束（v23 R64：计划/任务依赖边的 pre/post 原文**不进**
        # worker 上下文——那是系统内部编排术语，只保留计划卡展示与 plan.built 数据；
        # 无料时装 worker 基线规矩，种类照旧存在）。
        constraints: list[dict] = []
        if plan:
            for j, row in enumerate(plan.get("constraints") or []):
                if isinstance(row, dict) and str(row.get("text") or "").strip():
                    constraints.append({"id": str(row.get("id") or f"constraint-{j}"),
                                        "text": str(row["text"]).strip()})
        rules = _rule_sections(constraints, cm)
        sections.extend(rules or [_fallback_rule_section(cm)])

        # task：任务正文（超限由 task_section 转指针卡，不走旧行截断）
        task_text = (f"# 任务 T{task['no']}（τ={task['tau']}，锚 {task['anchor']}）\n"
                     f"{task['text']}")
        sections.append(cm.task_section(task_text, store=sink, reg=reg, budget=budget))

        # tool-def：PLATES 里真实存在且相关的能力
        for name in CTX_WORKER_TOOLS:
            plate = cm.PLATES.get(name)
            if plate is None:
                continue
            text = f"{name}｜{plate['sig']}｜{plate['spec']}"
            sections.append({"id": f"tool-def:{name}", "kind": "tool-def",
                             "tokens": cm.section_tokens(text, "devices.PLATES"),
                             "source": "devices.PLATES", "content": text,
                             "match": "hit", "query": f"charter:{CTX_AGENT_ID}",
                             "version": cp.sha16(text)})

        # 落点／探针材料（full 不截断；超限由装配器转指针/逐出候选段）
        target = str(task.get("target", "") or "").strip()
        original: str | None = None
        source, source_path = "no-target", ""
        if target and (root / target).is_file():
            original = (root / target).read_text(encoding="utf-8", errors="replace")
            source, source_path = "target-file", _ctx_rel(target)
            sections.extend(_material_sections(
                original, id_prefix="tool:target", source="chat_worker:target-file",
                label=f"# 落点文件 {target} 全文", sink=sink, cm=cm))
        # 点名输入件逐件读入（v21 R61）：任务/锚点带 inputs 优先，否则按任务句 split_io
        # 现算；每件装 tool-result（清单＋内容＋来源＋bytes＋sha），中文文件名可识别。
        inputs_rows: list[dict] = []
        declared_inputs = [norm_path(x) for x in (task.get("inputs") or []) if norm_path(x)]
        if not declared_inputs:
            declared_inputs = [p for p in split_io(str(task.get("text", "")),
                                                   str(task.get("target", "")))["inputs"]
                               if p != norm_path(str(task.get("target", "")))]
        # 目录输入展开（v17 R52'）：点名目录＝读该目录下单层普通文本件（隐藏项跳过、
        # 排序确定、最多 40 件），逐件入清单；不递归、不跟符号链接。
        dir_inputs = False
        expanded: list[str] = []
        for p in declared_inputs:
            rel0 = _ctx_rel(p)
            d = (root / rel0) if rel0 else None
            if d is not None and d.is_dir():
                dir_inputs = True
                try:
                    kids = sorted(x for x in d.iterdir()
                                  if x.is_file() and not x.name.startswith("."))
                except OSError:
                    kids = []
                for k in kids[:40]:
                    expanded.append(norm_path(f"{p}/{k.name}"))
            else:
                expanded.append(p)
        declared_inputs = expanded
        if dir_inputs:
            io_mode = "dir-aggregate"
        else:
            io_mode = split_io(str(task.get("text", "")),
                               str(task.get("target", "")))["io_mode"]
        for p in declared_inputs:
            rel = _ctx_rel(p)
            row = {"path": p, "bytes": 0, "sha": "", "status": "missing"}
            if not rel:
                row["status"] = "protected"
                inputs_rows.append(row)
                continue
            if whitelist_problem(rel):
                row["status"] = "protected"
                inputs_rows.append(row)
                continue
            f = _ctx_file(root, root, rel)
            if f is None:
                inputs_rows.append(row)
                continue
            try:
                body = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                row["status"] = "unreadable"
                inputs_rows.append(row)
                continue
            row.update({"bytes": f.stat().st_size, "sha": cp.sha16(body),
                        "status": "empty" if not body.strip() else "full"})
            sections.extend(_material_sections(
                body, id_prefix=f"tool:input.{task['no']}.{len(inputs_rows)}",
                source="chat_worker:named-inputs",
                label=f"# 输入文件 {rel} 全文", sink=sink, cm=cm))
            if row["status"] == "full" and not source_path:
                source, source_path = "named-inputs", rel
                if original is None:
                    original = body
            inputs_rows.append(row)
        inputs_missing = [r["path"] for r in inputs_rows
                          if r["status"] in ("missing", "unreadable", "protected")]
        inputs_partial = [r["path"] for r in inputs_rows
                          if r["status"] in ("missing", "unreadable", "protected", "empty")]
        if inputs_rows and not source_path:
            source = "named-inputs"

        if target and not (root / target).is_file() and not inputs_rows:
            # 无落点探针（v1 B1／v21 R61）：允许 CJK 路径、逐件收集（不再命中第一个就 break）
            for m in path_tokens(str(task["text"]))[:8]:
                if (root / m).is_file():
                    original = (root / m).read_text(encoding="utf-8", errors="replace")
                    source, source_path = "text-probe", _ctx_rel(m)
                    sections.extend(_material_sections(
                        original, id_prefix="tool:probe",
                        source="chat_worker:text-probe",
                        label=f"# 任务句提到文件 {m} 全文", sink=sink, cm=cm))

        # 前序已成功任务落点全文（跨 τ、按任务号升序、只读 root 内相对路径）
        done_ok = {p["task"] for e in events if e["type"] == "task.done"
                   for p in [e["payload"]] if p.get("verdict") == "accept"}
        prior_paths: list[str] = []
        prior_ids: list[str] = []
        prior_files: dict[int, str] = {}
        prior_read: dict[int, bool] = {}
        priors: list[dict] = []
        if plan:
            priors = sorted((t for t in plan.get("tasks", [])
                             if t["no"] < task["no"] and t["no"] in done_ok),
                            key=lambda t: t["no"])
        for t in priors:
            rel = _ctx_rel(_last_proposal_path(events, t["no"])
                           or str(t.get("target", "") or ""))
            prior_files[t["no"]] = rel
            prior_read[t["no"]] = False
            if not rel:
                continue
            f = _ctx_file(root, out_root, rel) or _ctx_file(root, root, rel)
            if f is None:
                continue
            try:
                body = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            prior_read[t["no"]] = True
            prior_paths.append(rel)
            secs = _material_sections(
                body, id_prefix=f"tool:prior.T{t['no']}",
                source="chat_worker:prior-output",
                label=f"# 来源 T{t['no']}「{t['text']}」落点 {rel}", sink=sink, cm=cm)
            sections.extend(secs)
            prior_ids.extend(s["id"] for s in secs)

        # history：前序摘要／note／脚本 stdout；已否案单独一节（不抢摘要预算）
        hist_lines: list[str] = []
        hist_refs: list[str] = []
        same_tau = [t for t in priors if t["tau"] == task["tau"]]
        cross_tau = [t for t in priors if t["tau"] != task["tau"]]
        for t in same_tau:
            if not hist_lines:
                hist_lines.append("# 同 τ 前序任务产出（摘要）")
            rel = prior_files.get(t["no"], "")
            hist_lines.append(f"· T{t['no']} {t['text']}（落点 {rel or '—'}）")
            _hist_note_line(hist_lines, hist_refs, events, t, sink)
        for t in cross_tau:
            if "# 前序已成功任务产出（全文·跨 τ·按任务号升序）" not in hist_lines:
                hist_lines.append("# 前序已成功任务产出（全文·跨 τ·按任务号升序）")
            rel = prior_files.get(t["no"], "")
            hist_lines.append(f"· 来源 T{t['no']}「{t['text']}」落点 {rel or '—'}")
            _hist_note_line(hist_lines, hist_refs, events, t, sink)
            if not rel:
                hist_lines.append("（落点路径不可读入〔绝对路径/越级〕——跳过）")
            elif not prior_read.get(t["no"]):
                hist_lines.append("（落点文件不在场或越 root——跳过）")
        for t in priors:
            ev = _last_check_payload(events, t["no"])
            if ev is not None and ev.get("run_command"):
                out = str(ev.get("run_stdout") or "").strip()
                hist_lines.append(f"# 前序脚本运行输出（T{t['no']}，"
                                  f"exit={ev.get('run_exit', '—')}）")
                hist_lines.append(out or "（无 stdout）")
                hist_refs.append(f"artifact:{sink.put(out or '（无 stdout）')}.json")
        hist = _history_section(hist_lines, hist_refs, section_id="history:000-summary",
                                sink=sink, cm=cm)
        if hist is not None:
            sections.append(hist)
        rej_lines: list[str] = []
        rej_refs: list[str] = []
        if rejected_cases:
            rej_lines.append("# 已否案（不得复用）")
            for c in rejected_cases:
                line = f"·「{c.get('text', '')}」——{c.get('why', '')}"
                rej_lines.append(line)
                rej_refs.append(f"artifact:{sink.put(line)}.json")
        for e in events:
            p = e["payload"]
            if e["type"] != "verdict.auto" or p.get("verdict") != "reject":
                continue
            prop = next((x["payload"] for x in events
                         if x["type"] == "edit.proposed"
                         and x["payload"].get("task") == p.get("task")
                         and x["payload"].get("attempt") == p.get("attempt")), None)
            if prop and not prop.get("no_change"):
                line = (f"· T{p.get('task')} 提案 {prop.get('path')}"
                        f"（{str(p.get('reason', '机械红'))[:160]}）")
                rej_lines.append(line)
                rej_refs.append(f"artifact:{sink.put(line)}.json")
        if len(rej_lines) > 8:                          # 长会话防爆：只留头部＋最近几条
            rej_lines = rej_lines[:2] + ["· …（更早已否案见账）"] + rej_lines[-5:]
            rej_refs = [f"artifact:{sink.put(x)}.json" for x in rej_lines]
        rej = _history_section(rej_lines, rej_refs, section_id="history:999-rejected",
                               sink=sink, cm=cm)
        if rej is not None:
            sections.append(rej)

        # verify-result：最近 evidence.checked（本任务优先，其次前序）
        vtext = _verify_result_text(events, task["no"])
        if vtext:
            sec = cm.verify_result_section(vtext, store=sink)
            if sec is not None:
                sections.append(sec)

        # memory：聊天记忆命中才出节
        sections.extend(_memory_sections(mem, task, cm))

        # session-legacy：park 遗产有料才出节
        if session_legacy:
            sec = cm.session_legacy_section(session_legacy, store=sink)
            if sec is not None:
                sections.append(sec)

        plan_doc = {"task": {"budget": budget, "agent": CTX_AGENT_ID,
                             "round": task["no"]},
                    "section": sections}
        mod.declare_slots(plan_doc, reg)
        res = mod.assemble(plan_doc, reg, artdir, allow_foreign=True)
    except WorkerError:
        raise
    except Exception as exc:                          # noqa: BLE001 — 拒装一律失败关闭
        raise _ctx_error(exc) from exc

    cards = list(res["sections"])
    text = _render_cards(cards)
    kept = {c["id"]: c for c in cards}
    dropped_ids = {d.get("id") for d in res["dropped"] or []}
    prior_truncated = any(
        i in dropped_ids or kept.get(i, {}).get("mode") == "pointer"
        for i in prior_ids)
    truncated = (bool(res["dropped"]) or prior_truncated
                 or any(c.get("mode") == "pointer" for c in cards))
    kinds: list[str] = []
    for card in cards:
        kind = str(card.get("kind") or "")
        if kind and kind not in kinds:
            kinds.append(kind)
    candidate_match = {str(s.get("id")): str(s.get("match", "")) for s in sections}
    rows = [{"id": c["id"], "kind": c["kind"], "mode": c["mode"],
             "tokens": c["tokens"],
             "match": c.get("match") or candidate_match.get(c["id"], "")}
            for c in cards]
    return {"source": source, "lines": len(text.splitlines()), "chars": len(text),
            "truncated": truncated, "sha": cp.sha16(text), "text": text,
            "original": original, "source_path": source_path,
            "prior_paths": prior_paths, "prior_truncated": prior_truncated,
            "char_truncated": False, "kinds": kinds,
            "inputs": inputs_rows, "inputs_missing": inputs_missing,
            "inputs_partial": inputs_partial,
            "inputs_truncated": any(r["status"] == "full" for r in inputs_rows)
            and truncated,
            "io_mode": io_mode,
            "tokens": int(res["used_tokens"]), "budget": int(budget),
            "dropped": list(res["dropped"] or []), "sections": rows,
            "artifacts_dir": str(artdir)}

# ─────────────────────────────────────────────────────────────────────────
# 干活人席位：LlmWorker（LLM）＋ScriptedWorker（剧本演员保底）＋缺席回退
# ─────────────────────────────────────────────────────────────────────────
class LlmWorker:
    """干活人·LLM（LlmProposer 同款底座照抄：三级解析→预算→curl→解析→录音）。
    出口＝{"path", "content", "note", "via": "llm"}；越形＝该次缺席（不重试到好看）。
    预算越线也走缺席闭集「预算上限」——由 Runner 截住转退人触发③（闭集复用不复立）。"""

    def __init__(self, *, policy_llm: dict | None = None, transport=None,
                 recordings_dir: Path = RECORDINGS_DIR, budget: SessionBudget | None = None):
        self.transport = transport or cp._curl_transport
        if transport is not None:
            self.base, self.model = "fixture://scripted", "fixture-actor"
            self.api_key, self.source = "", "fixture"
        else:
            self.base, self.model, self.api_key, self.source = cp.resolve_endpoint(policy_llm)
        pol = policy_llm if policy_llm is not None else cp._policy_llm()
        self.timeout = int(pol.get("timeout_seconds", 90))
        self.budget = budget if budget is not None else SessionBudget(
            budget_calls=int(pol.get("budget_calls", 4)),
            budget_tokens=int(pol.get("budget_tokens", 8000)))
        self.recordings_dir = Path(recordings_dir)

    @property
    def calls(self) -> int:
        return self.budget.calls

    @property
    def tokens(self) -> int:
        return self.budget.tokens

    def grant_budget(self, calls: int = 1, tokens: int = 2000) -> None:
        """退人③答 y：放行一次预算（上限上调如实记——下次越线再退人，不静默放量）。"""
        self.budget.grant(calls, tokens)

    def work(self, task: dict, ctx: dict) -> dict:
        if not self.base:
            raise ProposerAbsent("端点未配置")
        if self.budget.over_line():
            raise ProposerAbsent("预算上限")
        try:
            resp = self.transport(
                f"{self.base}/chat/completions",
                {"Content-Type": "application/json",
                 "Authorization": f"Bearer {self.api_key}".rstrip(),
                 "x-opencode-session": WORKER_HEADER},
                {"model": self.model,
                 "messages": [{"role": "system", "content": WORKER_PROMPT_HEAD},
                              {"role": "user", "content": ctx["text"]}],
                 "temperature": 0},
                self.timeout)
        except ProposerAbsent:
            raise                                    # 缺席闭集原样抛（不许改写理由）
        except (TimeoutError, subprocess.TimeoutExpired) as e:
            # E3：超时/无返回如实——理由仍在闭集（端点不可达），细节挂 .detail 进播报
            err = ProposerAbsent("端点不可达")
            err.detail = "超时/无返回"
            raise err from e
        try:
            raw = resp["choices"][0]["message"].get("content") or ""
            tokens = int(resp.get("usage", {}).get("total_tokens", 0))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            err = ProposerAbsent("响应不合形")          # E3：无返回细节如实挂 .detail
            err.detail = "无返回"
            raise err from e
        if not str(raw).strip():
            err = ProposerAbsent("响应不合形")
            err.detail = "无返回"
            raise err
        self.budget.spend(tokens)
        qh = cp.query_hash(ctx["text"])
        rh = cp.response_hash(qh, raw)
        cp.write_recording({"proposer": WORKER_HEADER, "response_hash": rh, "query_hash": qh,
                            "endpoint": self.base, "model": self.model,
                            "endpoint_source": self.source, "raw": raw,
                            "usage_tokens": tokens, "task": task.get("no"),
                            "fixture": self.transport is not cp._curl_transport},
                           self.recordings_dir)
        doc = self._json(raw)
        path = str(doc.get("path", "")).strip()
        note = str(doc.get("selfcheck", "")).strip()
        if not path or "content" not in doc or not isinstance(doc["content"], str) or not note:
            err = ProposerAbsent("响应不合形")
            if not path:
                err.detail = "fields:path"
            elif "content" not in doc:
                err.detail = "fields:content"
            elif not isinstance(doc["content"], str):
                err.detail = "fields:content_type"
            else:
                err.detail = "fields:note"
            raise err
        return {"path": path, "content": doc["content"], "note": note, "via": "llm"}

    @staticmethod
    def _json(raw: str) -> dict:
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            err = ProposerAbsent("响应不合形")
            err.detail = "json:none"
            raise err
        try:
            doc = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            err = ProposerAbsent("响应不合形")
            err.detail = "json:decode"
            raise err from e
        if not isinstance(doc, dict):
            err = ProposerAbsent("响应不合形")
            err.detail = "json:not_object"
            raise err
        return doc


def _sanitize_detail(detail: str) -> str:
    """缺席 detail 去密钥/端点头（账内不得出现钥匙串与整段响应）。"""
    d = str(detail or '')
    if not d:
        return ""
    d = re.sub(r"sk-[A-Za-z0-9_.-]+", "***", d)
    d = re.sub(r"Bearer\s+[A-Za-z0-9_.:-]+", "Bearer ***", d)
    d = re.sub(r"Authorization\s*:.*", "Authorization: ***", d, flags=re.I)
    d = re.sub(r"https?://[^\s，。；]+", "***", d)
    d = d.replace("<whole response>", "***").replace("整段响应 body", "***")
    d = re.sub(r"<[^>]{1,60}>", "***", d)
    return d[:200]


class ScriptedWorker:
    """剧本演员（缺省保底，缺席回退先例）：确定性占位产出——落点 .py 文件在场且在
    白名单内＝原样回附＋占位注记行；否则按 τ 产最小可过检件（code/test→stubs/<锚>-stub.py；
    config/doc→notes/<锚>-note.md）。保护面落点改道 notes/stubs（演员不闯保护面）。"""

    def work(self, task: dict, ctx: dict) -> dict:
        target = str(task.get("target", "") or "").strip()
        if (target and target.endswith(".py") and not whitelist_problem(target)
                and ctx.get("original") is not None and not ctx.get("truncated")):
            # 截断面不回附（超 2000 行的落点回附会带上截断标记——机械必红，不闯）
            content = ctx["original"].rstrip("\n") + \
                f"\n# 剧本演员占位回附（{task['anchor']}）\n"
            return {"path": target, "content": content,
                    "note": "剧本演员：落点原样回附＋占位注记", "via": "scripted"}
        if task["tau"] in ("code", "test"):
            path = f"stubs/{task['anchor']}-stub.py"
            content = f"# 剧本演员占位（{task['text']}）\n"
            if task["tau"] == "test":
                content += "\n\ndef test_stub_true():\n    assert True\n"
        else:
            path = f"notes/{task['anchor']}-note.md"
            content = f"# {task['text']}\n\n剧本演员占位产出。\n"
        return {"path": path, "content": content,
                "note": "剧本演员：最小可过检占位件", "via": "scripted"}


class WorkerSeat:
    """干活人席位（照 3a DecomposerSeat 纪律）：主席缺席→剧本演员顶位＋一行进流
    （hypothesis.progress）；缺席粘滞：首败换席本会话不回。生产（fixture_ok=False）
    除「端点未配置」「预算上限」外一律上抛（硬失败不静默换演员）；瞬时缺席（端点不可达/
    端点报错/响应不合形）冷却 SEAT_RETRY_COOLDOWN_S 后重探主席一次（有界，不粘滞）。"""

    def __init__(self, primary, fallback, note_sink, *, fixture_ok: bool = False,
                 ledger=None, clock=time.time):
        self.primary = primary
        self.active = primary
        self.fallback = fallback
        self._note_sink = note_sink
        self._ledger = ledger
        self.absent_reason = ""
        self.fixture_ok = bool(fixture_ok)
        self.clock = clock
        self._last_absent_at = None

    def _note(self, text: str) -> None:
        try:
            self._note_sink(text)
        except Exception:                            # noqa: BLE001 — 播报面不承重
            pass

    def _record_absent(self, reason: str, detail: str = "", seat: str = "worker") -> None:
        """R16/R20：缺席逐跳结构化进引擎账（死 sink 也不丢）。"""
        row = {"seat_absent": True, "seat": seat, "reason": reason}
        clean = _sanitize_detail(detail)
        if clean:
            row["detail"] = clean
        if self._ledger is not None:
            try:
                self._ledger("hypothesis.progress", row)
            except Exception:                        # noqa: BLE001
                pass

    def work(self, task: dict, ctx: dict) -> dict:
        # 冷却后重探主席（同一请求内不重探；只对瞬时类）
        if (self.active is not self.primary and not self.fixture_ok
                and self._last_absent_at is not None
                and (self.clock() - self._last_absent_at) >= SEAT_RETRY_COOLDOWN_S):
            self.active = self.primary
        try:
            return self.active.work(task, ctx)
        except ProposerAbsent as e:
            if e.reason == "预算上限":
                raise                          # 闭集值照传——Runner 转退人③
            detail = str(getattr(e, "detail", "") or "")
            self.absent_reason = e.reason
            self._last_absent_at = self.clock()
            self._record_absent(e.reason, detail, seat="worker")
            if not self.fixture_ok:
                # 生产：不静默换剧本演员——上抛由 Runner 落「重试尽」硬失败
                raise
            if self.fallback is None:
                raise
            if self.active is self.primary:
                reason = e.reason + (f"·{detail}" if detail else "")
                self._note(f"干活人缺席（原因：{reason}）——回退剧本演员顶位"
                           "（缺席如实记，流不瘫）")
                self.active = self.fallback
            return self.active.work(task, ctx)

    def grant_budget(self, calls: int = 1, tokens: int = 2000) -> None:
        if hasattr(self.primary, "grant_budget"):
            self.primary.grant_budget(calls, tokens)

    def usage(self) -> tuple[int, int]:
        w = self.primary if self.active is self.primary else self.active
        return (getattr(w, "calls", 0), getattr(w, "tokens", 0))


def make_worker_seat(name: str, note_sink, *, policy_llm: dict | None = None,
                     transport=None, recordings_dir: Path = RECORDINGS_DIR,
                     budget: SessionBudget | None = None, fixture_ok: bool = False,
                     ledger=None):
    if name == "scripted":
        return WorkerSeat(ScriptedWorker(), ScriptedWorker(), note_sink,
                          fixture_ok=True, ledger=ledger)
    if name == "llm":
        primary = LlmWorker(policy_llm=policy_llm, transport=transport,
                            recordings_dir=recordings_dir, budget=budget)
        fallback = ScriptedWorker() if fixture_ok else None
        return WorkerSeat(primary, fallback, note_sink, fixture_ok=fixture_ok,
                          ledger=ledger, clock=time.time)
    raise WorkerError(f"干活人不在闭集 [scripted, llm]：{name!r}")


# ─────────────────────────────────────────────────────────────────────────
# Executor：收表执法（白名单＋lint）＋执行（工作区隔离缺省／--live 带前像）＋检查执法
# ─────────────────────────────────────────────────────────────────────────
class Executor:
    """执行器（安全优先）：缺省一切写落工作区（真仓只读）；--live 才写真仓且写前逐文件
    记 before 哈希。检查在工作区（live 时真仓）跑，命令＋退出码＋输出尾部＝check 硬证。"""

    def __init__(self, root: Path, workspace: Path, *, live: bool = False):
        self.root = Path(root)
        self.workspace = Path(workspace)
        self.live = live

    @property
    def dest_root(self) -> Path:
        """落点根：--live＝真仓；隔离工作区在根内＝镜像；工作区在根外＝回真仓。"""
        if self.live:
            return self.root
        try:
            Path(self.workspace).relative_to(self.root)
            return self.workspace
        except ValueError:
            return self.root

    def resolve(self, path: str) -> Path:
        """落点解析：工作区镜像（根内时）／真仓（--live 或工作区在根外）。"""
        return self.dest_root / path

    def vet(self, path: str, content: str) -> tuple[str, str]:
        """收表：("pass"|"reject"|"block", 理由)。block＝白名单外（退人①）；
        reject＝lint 红（自动拒）；pass＝收表过。非 .py 文件 lint 跳过。"""
        problem = whitelist_problem(path)
        if problem:
            return ("block", problem)
        if not str(path).endswith(".py"):
            return ("pass", "白名单内·非 .py lint 跳过")
        tmp = self.workspace / ".vet"
        tmp.mkdir(parents=True, exist_ok=True)
        vet_file = tmp / "proposal.py"
        vet_file.write_text(content, encoding="utf-8")
        shell = None
        try:
            proc = subprocess.run([sys.executable, "-m", "py_compile", ".vet/proposal.py"],
                                  capture_output=True, text=True, timeout=60,
                                  cwd=str(self.workspace))
            if proc.returncode == 0:
                shell = subprocess.run([sys.executable, "-c", CODE_SHELL_CODE,
                                        ".vet/proposal.py"], capture_output=True,
                                       text=True, timeout=60, cwd=str(self.workspace))
        finally:
            vet_file.unlink(missing_ok=True)
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()
            return ("reject", "py_compile 红：" + (tail[-1] if tail else f"rc={proc.returncode}"))
        if shell is not None and shell.returncode != 0:
            tail = (shell.stderr or shell.stdout or "").strip().splitlines()
            return ("reject", "代码空壳：" + (tail[-1] if tail else f"rc={shell.returncode}"))
        return ("pass", "白名单内·py_compile 绿·非空壳")

    def write(self, path: str, content: str, *, create_ok: bool = True,
              backup_dir: Path | None = None,
              overwrite_protected: bool = False) -> dict:
        """执行：写文件。live 写前逐文件记 before 哈希（事件留档）；隔离面记工作区镜像
        前像。现存件写前备份（backup_dir 给定才备；backup_path 进 edit.executed）；
        create_ok=False 且目标不存在＝拒写（v21 R60 目标存在性纵深）。"""
        dest = self.resolve(path)
        if not create_ok and not dest.is_file():
            raise WorkerError(f"目标不存在且未获新建许可：{path}")
        before_bytes = dest.stat().st_size if dest.is_file() else 0
        before = cp.sha16(dest.read_text(encoding="utf-8", errors="replace")) if dest.is_file() else ""
        backup_path = ""
        if dest.is_file() and backup_dir is not None:
            bdir = Path(backup_dir)
            bdir.mkdir(parents=True, exist_ok=True)
            bname = f"{norm_path(path).replace('/', '_')}.{before[:8]}.bak"
            try:
                shutil.copy2(dest, bdir / bname)
            except OSError as e:
                raise WorkerError(f"写前备份失败（不写盘）：{e}") from e
            try:
                backup_path = str((bdir / bname).relative_to(self.workspace))
            except ValueError:
                backup_path = str(bdir / bname)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        ws_rel = ""
        if not self.live:
            try:
                ws_rel = str(self.workspace.relative_to(self.root))
            except ValueError:
                ws_rel = str(self.workspace)
        return {"live": self.live, "before_sha": before, "after_sha": cp.sha16(content),
                "before_bytes": before_bytes, "backup_path": backup_path,
                "created": not bool(before), "overwrite_protected": bool(overwrite_protected),
                "workspace": ws_rel}

    def check(self, tau: str, path: str, task_text: str = '', *,
              exempt_terms: bool = False, sources: list[dict] | None = None,
              coverage_mode: str = "merge",
              facts_findings: list[dict] | None = None) -> dict:
        """检查执法（按落点扩展名族选型；doc 族＝非空＋无占位＋拒绝语义＋声明字段；
        v23 R64 再扫内部编排术语；v21 R62 合并源件覆盖核）；命令＋退出码＋输出尾部＝
        check 型硬证；硬证分型 hard（非 .py 代码＝形状检查 hard:false，不自动收）。"""
        ws = self.dest_root
        py = sys.executable

        def run(cmd: list[str], timeout: int = CHECK_TIMEOUT, display: str = "") -> dict:
            """display＝账面命令名（内联检查脚本不把整段代码进命令串/拒绝理由）。"""
            shown = display or " ".join(cmd)
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True,
                                      timeout=timeout, cwd=str(ws))
                out = ((proc.stdout or "") + (proc.stderr or "")).strip()
                return {"kind": "check", "verdict": "pass" if proc.returncode == 0 else "fail",
                        "command": shown, "exit": proc.returncode,
                        "tail": out[-TAIL_LEN:],
                        "run_stdout": (proc.stdout or "").strip()[:RUN_STDOUT_LEN]}
            except subprocess.TimeoutExpired as e:
                out = str(e.stdout or b"" or "") + str(e.stderr or b"" or "")
                return {"kind": "check", "verdict": "fail", "command": shown,
                        "exit": -1, "tail": (f"超时 {timeout}s；" + out)[-TAIL_LEN:],
                        "run_stdout": str(e.stdout or "")[:RUN_STDOUT_LEN]}

        ext = Path(str(path)).suffix.lower().lstrip(".")
        enforce = ENFORCE_OF_EXT.get(ext, "doc")       # 扩展名族→执法型（缺省 doc 族）
        terms: dict = {"hits": [], "line": 0, "exempt": False}
        hard = True
        check_family = enforce
        if enforce == "config":                        # .toml：机械解析
            ev = run([py, "-c", "import tomllib,sys; tomllib.load(open(sys.argv[1], 'rb'))",
                      path], display=f"toml-parse（tomllib）{path}")
        elif enforce == "doc":
            ev = run([py, "-c", DOC_CHECK_CODE, path, *declared_fields(task_text)],
                     display=f"doc-check（os.path.getsize/命中占位字样/拒绝措辞/声明字段）{path}")
        else:                                          # code 族（.py）：空壳检查＋py_compile（硬证）
            ev = first = run([py, "-c", CODE_SHELL_CODE, path], display=f"code-shell（ast）{path}")
            if first["verdict"] == "pass":
                ev = second = run([py, "-m", "py_compile", path])
                ev = {"kind": "check",
                      "verdict": second["verdict"],
                      "command": f"{first['command']}；{second['command']}",
                      "exit": second["exit"],
                      "tail": (first["tail"] + "｜" + second["tail"])[-TAIL_LEN:]}
                if second["verdict"] == "pass":
                    try:
                        content = (ws / path).read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        content = ""
                    looks_test = (Path(path).name.startswith("test") or "def test_" in content
                                  or "unittest" in content)
                    if looks_test or str(tau) == "code":
                        third = run([py, path])
                        ev = {"kind": "check",
                              "verdict": "pass" if third["verdict"] == "pass" else "fail",
                              "command": f"{ev['command']}；{third['command']}",
                              "exit": third["exit"],
                              "tail": (ev["tail"] + "｜" + third["tail"])[-TAIL_LEN:],
                              "run_command": third["command"], "run_exit": third["exit"],
                              "run_stdout": third.get("run_stdout", "")}
        if ext in NONPY_CODE_EXT:
            # 非 .py 代码：只作形状检查（非空），不作硬证、不自动 accept（v7 R12'）
            ev = run([py, "-c", DOC_CHECK_CODE, path], display=f"shape-check {path}")
            hard = False
            check_family = "code-other"
        # v23 R64：文档/代码注释面内部编排术语扫描（纵深；原命令保留，另记 terms_command）
        try:
            body = (ws / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            body = ""
        terms = terms_scan(body, exempt=exempt_terms)
        terms_cmd = f"internal-terms{'' if not exempt_terms else ' exempt'}"
        if terms["hits"]:
            ev["verdict"] = "fail"
            ev["tail"] = (ev.get("tail", "") + "｜命中内部编排术语："
                          + "、".join(f"第{h['line']}行:{h['term']}" for h in terms["hits"][:4]
                                     )) [-TAIL_LEN:]
        internal = internal_scan(body)               # R49：内部任务编号形（doc/code 同扫）
        if internal["hits"]:
            ev["verdict"] = "fail"
            ev["internal"] = internal
        # v21 R62：合并/汇总源件覆盖核
        cov = None
        if sources:
            coverage_mode = "summary" if (coverage_mode == "summary" or len(sources) == 1) else "merge"
            cov = source_coverage(body, sources, coverage_mode)
            if not cov["ok"]:
                ev["verdict"] = "fail"
        facts = None
        if facts_findings:
            facts = {"entities_unsourced": facts_findings, "hard": False}
            ev["verdict"] = "fail"
        if ENFORCE_OF_TAU.get(str(tau), "code") != enforce:
            ev["tau_corrected"] = f"{tau}→{enforce}"   # τ 纠偏留痕（不判红不重试）
        ev["hard"] = hard
        ev["check_family"] = check_family
        ev["terms"] = terms
        ev["terms_command"] = terms_cmd
        if cov is not None:
            ev["source_coverage"] = cov
        if facts is not None:
            ev["facts"] = facts
        return ev


# ─────────────────────────────────────────────────────────────────────────
# Runner：干活循环（账驱动、投影可续跑、五触发退人、治理静默）
# ─────────────────────────────────────────────────────────────────────────
def _last(events: list, type_: str, match=None) -> dict | None:
    for e in reversed(events):
        if e["type"] == type_ and (match is None or match(e["payload"])):
            return e["payload"]
    return None


def task_idle_timeout() -> int:
    """R26/R28 watchdog 阈值（缺省单点 TASK_IDLE_TIMEOUT_S；测试面 env 可覆盖）。"""
    for key in ("SIH_CHAT_TASK_IDLE_TIMEOUT_S", "SIH_CHAT_IDLE_TIMEOUT_S"):
        raw = os.environ.get(key)
        if not raw:
            continue
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            continue
    return TASK_IDLE_TIMEOUT_S


def _stall_limit(timeout: int) -> float:
    """等待宽限（秒）：亚 5 秒的测试阈值按 +3 秒探活拍数（避免秒级睡桩误判）；生产照原值。"""
    t = float(timeout)
    return t if t >= 5 else t + 3


class Runner:
    """干活循环：消费 task.staged（T 位）逐任务自动跑。一切状态从会话账投影（断线重开
    ＝重放＋续跑）；退人卡＝唯一打扰面（五触发闭集）；自动收/自动退流里仅一行；
    全部判定进账（无声≠无痕）。"""

    def __init__(self, sess, seat, *, root: Path = ROOT, workspace: Path,
                 live: bool = False, rejected_cases: list, clock=time.time,
                 memory=None, session_legacy: dict | None = None):
        self.sess = sess
        self.seat = seat
        self.root = Path(root)
        self.workspace = Path(workspace)
        self.executor = Executor(self.root, self.workspace, live=live)
        self.rejected_cases = rejected_cases
        self.clock = clock
        self.memory = memory                        # 聊天记忆（history 条目按任务词命中才出节）
        self.session_legacy = session_legacy        # park 遗产（有料才经 session-legacy 出节）
        self._pending_prop = None                    # (task, attempt, prop) 引擎内存（正文不进账）
        self._ctx_cache: dict[tuple, dict] = {}
        self._aux_checks: dict[tuple, dict] = {}     # 写前/写后辅助读数（items/paths/minimal/rewrite）
        self._last_prop_content: dict[int, str] = {} # 本试正文（R27 同文重试判）
        self._prev_prop_content: dict[int, str | None] = {}  # 上一试正文
        self._last_error_key: dict[int, str] = {}   # R25 上一试错误键（同因即停）
        self._wd_cur = None
        self._wd_seq = None
        self._wd_at = None
        self._abandoned = False

    # —— 投影件（纯账现算）——
    def plan(self) -> dict | None:
        return _last(self.sess.events, "plan.built")

    def _win(self) -> list[dict]:
        """当前计划窗内的事件（自最后 plan.built 起）：任务号在计划内编号、跨轮复用
        （每轮都从 T1 起）——一切按 (task, attempt) 记账的投影只在窗内看，别轮同号
        不算本轮的账（档位批前的隐含单轮假设：多轮确认后第二轮会被第一轮的
        task.done/ctx/vetted 撞号误判已毕——auto 档多轮连跑必踩，本批修正）。"""
        idx = 0
        for i, e in enumerate(self.sess.events):
            if e["type"] == "plan.built":
                idx = i
        return self.sess.events[idx:]

    def tasks(self) -> list[dict]:
        pl = self.plan()
        return list(pl.get("tasks", [])) if pl else []

    def done_of(self, no: int) -> dict | None:
        """任务终态：窗内该任务最后一个 task.done（隔离到期复核可翻案——后赢）。"""
        out = None
        for e in self._win():
            if e["type"] == "task.done" and e["payload"].get("task") == no:
                out = e["payload"]
        return out

    def attempts_of(self, no: int) -> int:
        return sum(1 for e in self._win()
                   if e["type"] == "task.started" and e["payload"].get("task") == no)

    def pending_escalation(self) -> dict | None:
        """未答的退人卡（最后 surfaced 无 answered 跟随）。"""
        for e in reversed(self.sess.events):
            if e["type"] == "escalate.answered":
                return None
            if e["type"] == "escalate.surfaced":
                return e["payload"]
        return None

    # —— 主入口：跑到无未毕任务或退人暂停 ——
    def run(self) -> None:
        while True:
            if self.pending_escalation() is not None:
                return                              # 退人待答：暂停（答完由引擎再调本循环）
            if self._watchdog_tick():
                return                              # 任务超时退人（v7 R28'）
            if not self._surface_expired_quarantine():
                return                              # 隔离到期退人（一次一张）
            undone = [t for t in self.tasks() if self.done_of(t["no"]) is None]
            if not undone:
                return                              # 全毕：交付卡由渲染面投影
            self._advance(undone[0])

    def _watchdog_tick(self) -> bool:
        """任务级 watchdog（R26/R28）：同一未毕任务账无新事件超阈即写「任务超时」退人。

        重启自愈：新 Runner（进程刚起）遇账内已有 task.started 且无终态 ⇒ 视为僵账，
        直接写 verdict.auto{timeout,recovered_on_restart}＋「任务超时」卡（不改旧账）。
        """
        timeout = task_idle_timeout()
        undone = [t for t in self.tasks() if self.done_of(t["no"]) is None]
        cur = undone[0]["no"] if undone else None
        now = self.clock()
        seq = len(self.sess.events)
        if cur is not None and self._wd_cur is None:
            st = _last(self._win(), "task.started", lambda p: p.get("task") == cur)
            idle0 = None
            path = getattr(self.sess, "path", None)
            if st is not None and path is not None:
                try:
                    idle0 = now - Path(path).stat().st_mtime      # 账静止秒数（重启面）
                except OSError:
                    idle0 = None
            if idle0 is not None and idle0 >= _stall_limit(timeout):
                self.sess.append("verdict.auto",
                                 {"task": cur, "attempt": int(st.get("attempt", 1)),
                                  "verdict": "reject", "timeout": True,
                                  "recovered_on_restart": True,
                                  "idle_s": int(idle0),
                                  "reason": "重启遇僵账：task.started 静止超阈（watchdog 自愈）"})
                self._surface("任务超时",
                              f"T{cur} 账停在 task.started 且已 {int(idle0)} 秒无新事件"
                              f"（阈值 {timeout} 秒·重启自愈）——"
                              "y 继续等／n 结束该任务／q 隔离", cur)
                self._wd_cur, self._wd_seq, self._wd_at = cur, len(self.sess.events), now
                return True
        if cur is not None and self._wd_cur == cur:
            if seq == self._wd_seq and (now - (self._wd_at or now)) >= timeout:
                self.sess.append("verdict.auto",
                                 {"task": cur, "attempt": self.attempts_of(cur),
                                  "verdict": "reject", "timeout": True,
                                  "reason": f"任务超时：{timeout} 秒无进展（watchdog）"})
                self._surface("任务超时",
                              f"T{cur} 已 {timeout} 秒无进展（watchdog）——"
                              "任务卡死：y 继续等／n 结束该任务／q 隔离", cur)
                self._wd_at, self._wd_seq = now, seq
                return True
        self._wd_cur, self._wd_seq, self._wd_at = cur, seq, now
        return False

    def _surface(self, trigger: str, detail: str, task: int | None, **extra) -> None:
        if trigger not in ESCALATE_TRIGGERS:
            raise WorkerError(f"退人触发越闭集 {list(ESCALATE_TRIGGERS)}：{trigger!r}")
        payload = {"task": task, "trigger": trigger,
                   "detail": _sanitize_detail(detail)}
        payload.update(extra)
        self.sess.append("escalate.surfaced", payload)

    def _surface_expired_quarantine(self) -> bool:
        """隔离到期查（ANC-05：过期即退——退人⑤复核；答 y/n 均落新终态、答 q 换新期限，
        故不会重复浮面）。返回 False＝已浮面需暂停。"""
        now = self.clock()
        for t in self.tasks():
            d = self.done_of(t["no"])
            if d and d.get("verdict") == "quarantined":
                try:
                    expired = _ts(d["deadline"]) < now
                except (KeyError, TypeError, ValueError):
                    expired = False
                if expired:
                    self._surface("隔离到期",
                                  f"T{t['no']} 隔离期限 {d['deadline']} 已过——复核："
                                  f"{d.get('review', '')}", t["no"])
                    return False
        return True

    # —— 起试前复核（v21 R60/R61；旧账/旧计划也不得进 worker）——
    def _preflight(self, task: dict) -> bool:
        text = str(task.get("text", "") or "")
        target = str(task.get("target", "") or "")
        io = split_io(text, target)
        if io["io_mode"] == "edit" and target and not any(c in text for c in _CREATE_CUES):
            create_ok = any(
                e["type"] == "hypothesis.progress"
                and e["payload"].get("code") == "target-create-confirmed"
                and norm_path(e["payload"].get("target", "")) == norm_path(target)
                for e in self.sess.events)
            chk = target_exists_check(self.root, target)
            if not chk["exists"] and not create_ok:
                self.sess.append("hypothesis.progress",
                                 {"code": "target-missing", "target": target,
                                  "note": f"改稿目标不存在：{target}"})
                self._surface("缺输入",
                              f"改稿目标不存在：{target}（{chk['why']}）。是要新建吗？"
                              "回复 y 按新建处理／n 取消；不会静默新建。", task["no"])
                return False
        inputs = [norm_path(x) for x in (task.get("inputs") or io.get("inputs") or [])]
        bad = input_readiness(self.root, inputs)
        if bad:
            miss = "、".join(f"{b['path']}（{b['why']}）" for b in bad[:4])
            self.sess.append("hypothesis.progress",
                             {"code": "input-missing", "missing": bad,
                              "note": f"缺输入文件：{miss}"})
            self._surface("缺输入",
                          f"缺输入文件：{miss}。请确认路径、补文件或说明换用哪些文件；"
                          "没读齐我不开工。", task["no"])
            return False
        return True

    # —— 单任务推进（投影步进：起试→上下文→提案→收表→执行→检查→判定）——
    def _preflight(self, task: dict) -> bool:
        """拆解/执行前目标与输入闸（v21 R60'/R61'，v20 R58/R59）：缺即退「缺输入」，
        零 worker 零写盘。返回 True＝可继续；False＝已停（退人或经既有终态）。
        答 y（补件/授权新建）＝本次放行一次（账内已答面为准，不猜）。"""
        no = task.get("no", 1)
        text = str(task.get("text", "") or "")
        target = norm_path(str(task.get("target", "") or ""))
        io = split_io(text, target)
        answered = _last(self._win(), "escalate.answered",
                         lambda p: p.get("task") == no and p.get("trigger") == "缺输入")
        authorized = answered is not None and answered.get("answer") == "y"
        create = any(c in text for c in _CREATE_CUES)
        tpath = (self.root / target) if target else None
        # R59' 目标类型：目录只作输入面（汇总源），不作单文件写落点
        target_dirish = bool(tpath is not None and (
            tpath.is_dir() or (not Path(target).suffix and "目录" in text)))
        if target and target_dirish and io["io_mode"] not in (
                "merge", "summary", "dir-aggregate"):
            self.sess.append("hypothesis.progress",
                             {"code": "target-type-mismatch", "task": no,
                              "target": target,
                              "note": f"T{no} 落点是目录（{target}）——单文件写不入目录"})
            self._surface("缺输入", f"T{no} 落点是目录（{target}）——单文件写不入目录", no)
            return False
        # R44' 空落点（改稿类）：唯一在场件安全解析；多件/无件即问，不猜
        if not target and io["io_mode"] == "edit" and not authorized:
            cands = [p for p in path_tokens(text) if (self.root / p).is_file()]
            if len(cands) == 1:
                task["target"] = cands[0]          # 唯一解析（内存任务面；账内计划不动）
            else:
                self.sess.append("hypothesis.progress",
                                 {"note": f"T{no} 改稿类任务没有点名落点",
                                  "code": "target-missing", "task": no})
                self._surface("缺输入",
                              f"T{no} 改稿类任务没有落点——请点名要改哪个文件"
                              "（只能安全解析一个已存在件；多件/无件不猜）", no)
                return False
        # R61' 输入清单：合并/汇总/改写须点名输入；逐件核在场（目录输入交装配面展开）
        inputs = io["inputs"]
        # rewrite 的源＝落点旧稿本身（不改写多源合并），不要求另点名输入
        if io["io_mode"] in ("merge", "summary") and not inputs and not authorized:
            self._surface("缺输入", f"T{no} 合并/汇总未点名输入件——先给来源再动笔", no)
            return False
        if inputs:
            bad = input_readiness(self.root, inputs)
            if bad and not authorized:
                self._surface("缺输入",
                              f"T{no} 点名输入件不可用：" + "；".join(
                                  f"{b['path']}（{b['why']}）" for b in bad[:4]), no)
                return False
        target_abs = (self.root / target) if target else None
        absent = bool(target_abs is not None and not target_abs.is_file())
        task["create_ok"] = True if (create or authorized or absent
                                     or io["io_mode"] not in ("edit", "rewrite")) else False
        return True

    def _work_watched(self, fn, timeout: int) -> tuple[str, dict | None, BaseException | None]:
        """干活人调用放守护线程里等：超阈＝放弃等待（孤儿线程不写账，结果不回主流程）。

        R26/R28：主线程不得被干活人无限阻塞；迟到结果即使回来也不入 accept。
        """
        box: dict = {}

        def _call() -> None:
            try:
                box["v"] = fn()
            except BaseException as exc:             # noqa: BLE001 — 原样回主线程
                box["e"] = exc

        th = threading.Thread(target=_call, daemon=True)
        th.start()
        limit = _stall_limit(timeout)
        t0 = time.monotonic()
        while th.is_alive():
            if self._abandoned:
                return ("abandoned", None, None)
            if (time.monotonic() - t0) >= limit:
                self._abandoned = True
                return ("timeout", None, None)
            th.join(0.05)
        if "e" in box:
            return ("error", None, box["e"])
        return ("ok", box.get("v"), None)

    def abandon_current(self, canceled: bool = False) -> None:
        """放弃当前任务（R28）：置放弃键；canceled=True 逐条写未毕任务 reject 终态。"""
        self._abandoned = True
        if not canceled:
            return
        plan = self.plan() or {}
        plan_no = plan.get("plan", 1)
        for t in self.tasks():
            if self.done_of(t["no"]) is not None:
                continue
            self.sess.append("task.done",
                             {"plan": plan_no, "task": t["no"], "verdict": "reject",
                              "attempts": self.attempts_of(t["no"]),
                              "evidence": "—", "path": "",
                              "canceled": True, "failure_delivery": True,
                              "reason": "人力取消（未毕任务结束，不交付）"})

    def _advance(self, task: dict) -> None:
        no = task["no"]
        if not self._preflight(task):
            return                                  # R60/R61：目标/缺失先退人，零 worker
        self._abandoned = False
        win = self._win()
        attempt = self.attempts_of(no)
        if attempt == 0 or _last(win, "verdict.auto",
                                 lambda p: p.get("task") == no
                                 and p.get("attempt") == attempt) is not None:
            attempt += 1                            # 新试（首试或末试已判）
            self.sess.append("task.started",
                             {"plan": (self.plan() or {}).get("plan", 1), "task": no,
                              "tau": task["tau"], "target": task.get("target", ""),
                              "attempt": attempt, "inputs": task.get("inputs", []),
                              "io_mode": task.get("io_mode", "")})
        ctx = self._ensure_ctx(task, attempt)
        prop_payload = _last(win, "edit.proposed",
                             lambda p: p.get("task") == no and p.get("attempt") == attempt)
        if prop_payload is not None and prop_payload.get("no_change"):
            return                                  # ②已浮面/已答（终态由答面落）
        if prop_payload is None:
            self.sess.append("hypothesis.progress",
                             {"note": f"T{no} 开工（{str(task.get('text', ''))[:24]}）",
                              "phase": "start", "task": no, "attempt": attempt})
            t0 = self.clock()
            timeout = task_idle_timeout()
            status, prop, err = self._work_watched(lambda: self.seat.work(task, ctx), timeout)
            if status == "timeout":
                self.sess.append("verdict.auto",
                                 {"task": no, "attempt": attempt, "verdict": "reject",
                                  "timeout": True,
                                  "reason": f"任务超时：{timeout} 秒无进展（watchdog 中止等待）"})
                self.sess.append("hypothesis.progress",
                                 {"timeout": True, "phase": "work", "task": no,
                                  "attempt": attempt,
                                  "last_seq": len(self.sess.events) - 1})
                self._surface("任务超时",
                              f"T{no} 已 {timeout} 秒无进展（watchdog）——"
                              "任务卡死：y 继续等／n 结束该任务／q 隔离", no)
                return
            if status == "abandoned":
                return
            if status == "error":
                if isinstance(err, ProposerAbsent):
                    if err.reason == "预算上限":
                        calls, tokens = self.seat.usage()
                        self._surface("预算越线",
                                      f"干活人预算越线（已用 调用 {calls}·tokens {tokens}）",
                                      no)
                        return
                    detail = _sanitize_detail(str(getattr(err, "detail", "") or ""))
                    reason = err.reason + (f"·{detail}" if detail else "")
                    self.sess.append("verdict.auto",
                                     {"task": no, "attempt": attempt, "verdict": "reject",
                                      "reason": f"干活调用缺席：{reason}"})
                    self._retry_or_surface(task, attempt, f"干活调用缺席：{reason}")
                    return
                raise err
            if (self.clock() - t0) >= PROGRESS_NOTE_AFTER_S:
                self.sess.append("hypothesis.progress",
                                 {"note": "仍在处理（已 30 秒）", "phase": "work",
                                  "task": no, "attempt": attempt,
                                  "elapsed_s": int(self.clock() - t0)})
            if prop.get("no_change"):
                self.sess.append("edit.proposed",
                                 {"task": no, "attempt": attempt, "no_change": True,
                                  "note": str(prop.get("note", "")),
                                  "via": prop.get("via", "")})
                self._surface("软证落地",
                              f"T{no} 干活人报无改动（{prop.get('note', '')}）——"
                              "无硬证而任务要收口", no)
                return
            if prop.get("via") == "scripted":
                # E4：剧本演员占位产出＝软证降级——只落提案账，不写盘/不 vet/不 check/
                # 不自动 verdict、不自动 task.done；人工 y/n/q 既有落账路径照旧收尾。
                self.sess.append("edit.proposed",
                                 {"task": no, "attempt": attempt, "path": prop["path"],
                                  "sha": cp.sha16(prop["content"]),
                                  "bytes": len(prop["content"].encode("utf-8")),
                                  "note": prop.get("note", ""), "via": "scripted"})
                self._surface("软证落地",
                              f"T{no} 剧本演员占位产出（via=scripted）——降级未交付，"
                              "待人工处置", no)
                return                               # _pending_prop 不设（自动面绝不 accept）
            self.sess.append("edit.proposed",
                             {"task": no, "attempt": attempt, "path": prop["path"],
                              "sha": cp.sha16(prop["content"]),
                              "bytes": len(prop["content"].encode("utf-8")),
                              "note": prop.get("note", ""), "via": prop.get("via", "")})
            self._pending_prop = (task, attempt, prop)
            self._prev_prop_content[no] = self._last_prop_content.get(no)
            self._last_prop_content[no] = str(prop.get("content", ""))
        elif (self._pending_prop is None or self._pending_prop[0]["no"] != no
              or self._pending_prop[1] != attempt):
            # 断线重入：提案正文不在场（账只存指纹）——机械红退一试重起，不猜正文
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "reject",
                              "reason": "断线重入·提案正文不在场（重新起试）"})
            self._retry_or_surface(task, attempt, "断线重入")
            return
        self._vet_execute_check(task, attempt, ctx)

    def _ensure_ctx(self, task: dict, attempt: int) -> dict:
        no = task["no"]
        ckey = ((self.plan() or {}).get("plan", 1), no, attempt)   # 窗键（跨轮同号不串缓存）
        cached = self._ctx_cache.get(ckey)
        if cached is not None:
            return cached
        p = _last(self._win(), "ctx.assembled",
                  lambda q: q.get("task") == no and q.get("attempt") == attempt)
        if p is not None:
            # 重入面：从账时点前的前缀重拼（确定性——同任务同前缀同文）；
            # 同 (task, attempt) 跨轮撞号时取最后一处（窗内那处——窗是账的后缀）
            idx = max(i for i, e in enumerate(self.sess.events)
                      if e["type"] == "ctx.assembled"
                      and e["payload"].get("task") == no
                      and e["payload"].get("attempt") == attempt)
            ctx = assemble_context(task, events=self.sess.events[:idx],
                                   plan=self.plan(), rejected_cases=self.rejected_cases,
                                   root=self.root, out_root=self._ctx_out_root(),
                                   memory_entries=self.memory,
                                   session_legacy=self.session_legacy,
                                   artifacts_dir=self._ctx_artifacts_dir())
        else:
            ctx = assemble_context(task, events=self.sess.events, plan=self.plan(),
                                   rejected_cases=self.rejected_cases, root=self.root,
                                   out_root=self._ctx_out_root(),
                                   memory_entries=self.memory,
                                   session_legacy=self.session_legacy,
                                   artifacts_dir=self._ctx_artifacts_dir())
            text = str(task.get("text", "") or "")
            if aggregate_request(text):
                spec = source_spec(text)
                d = self.root / str(spec.get("dir") or "")
                exts = tuple(spec.get("exts") or ("md",))
                found: list[Path] = []
                try:
                    if spec.get("dir") and d.is_dir():
                        found = sorted(p for p in d.iterdir()
                                       if p.is_file() and p.suffix.lower().lstrip(".")
                                       in exts)
                except OSError:
                    found = []
                spec["truncated"] = max(0, len(found) - 20)
                found = found[:20]
                rows: list[dict] = []
                scan: list[dict] = []
                for f in found:
                    try:
                        txt = f.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    rel = str(f.relative_to(self.root)).replace(os.sep, "/")
                    rows.append({"path": rel, "bytes": len(txt.encode("utf-8"))})
                    scan.append({"path": rel, "text": txt})
                ctx["source"] = "directory-scan"
                ctx["sources"] = rows
                ctx["scan_sources"] = scan
                ctx["source_spec"] = spec
                kinds = list(ctx.get("kinds") or [])
                if "tool-result" not in kinds:
                    kinds.append("tool-result")
                ctx["kinds"] = kinds
            self.sess.append("ctx.assembled",
                             {"task": no, "attempt": attempt, "source": ctx["source"],
                              "lines": ctx["lines"], "chars": ctx["chars"],
                              "truncated": ctx["truncated"], "ctx_sha": ctx["sha"],
                              "prior_files": len(ctx.get("prior_paths") or []),
                              "prior_truncated": bool(ctx.get("prior_truncated")),
                              "kinds": list(ctx.get("kinds") or []),
                              "sources": list(ctx.get("sources") or []),
                              "source_spec": dict(ctx.get("source_spec") or {}),
                              "inputs": list(ctx.get("inputs") or []),
                              "tokens": int(ctx.get("tokens", 0)),
                              "budget": int(ctx.get("budget", 0)),
                              "dropped": list(ctx.get("dropped") or [])})
        self._ctx_cache[ckey] = ctx
        return ctx

    def _ctx_out_root(self) -> Path:
        """前序产出实际落地根（R42-W21 D1）：与 Executor.dest_root 同口径。"""
        return self.executor.dest_root

    def _ctx_artifacts_dir(self) -> Path:
        """上下文物件库落工作区（--live 也不写进真仓根——隔离产物只落工作区）。"""
        return self.workspace / ".ctx-artifacts"

    # —— 收表→执行→检查→判定（一段机械流；①放行后续跑同路）——
    def _record_check(self, no: int, attempt: int, tau: str, path: str,
                      task_text: str = '', *, ctx: dict | None = None,
                      task: dict | None = None) -> dict:
        """检查执法落账（evidence.checked）：命令＋退出码＋输出尾部＝check 硬证；τ 与
        落点扩展名族不符时附 tau_corrected。v21 R62：合并/汇总源件覆盖核；v22 R63：
        事实体裁素材写作的来源核；v23 R64：内部编排术语扫描（terms_command）；v7：
        非 .py 代码 hard:false（形状检查，不作硬证）。"""
        sources: list[dict] | None = None
        coverage_mode = "merge"
        exempt = internal_terms_exempt(str((task or {}).get("text", "") or task_text))
        facts: list[dict] | None = None
        ws = self.executor.dest_root
        try:
            body = (ws / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            body = ""
        inputs = list((ctx or {}).get("inputs") or [])
        io_mode = str((ctx or {}).get("io_mode") or "")
        if inputs and io_mode in ("merge", "summary", "rewrite"):
            sources = []
            for row in inputs:
                if row.get("status") not in ("full", "empty"):
                    continue
                f = _ctx_file(self.root, self.root, str(row.get("path", "")))
                if f is None:
                    continue
                try:
                    txt = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                sources.append({"path": row.get("path", ""), "text": txt})
            coverage_mode = "summary" if (io_mode in ("summary", "dir-aggregate")
                                          or len(sources) == 1) else "merge"
        text = str((task or {}).get("text", "") or task_text)
        facts: dict | None = None
        factless: dict | None = None
        if task is not None and io_mode not in ("merge", "summary", "rewrite"):
            genre = fact_genre(text)
            if genre or factless_write_request(text, text):
                src_extra = [str((ctx or {}).get("original") or ""), text]
                for row in inputs:
                    f = _ctx_file(self.root, self.root, str(row.get("path", "")))
                    if f is not None:
                        try:
                            src_extra.append(f.read_text(encoding="utf-8", errors="replace"))
                        except OSError:
                            pass
                for srow in list((ctx or {}).get("scan_sources") or []):
                    src_extra.append(str(srow.get("text") or ""))
                fr = facts_readings(body, text, "\n".join(src_extra),
                                    factless=factless_write_request(text, text))
                facts = fr
                if fr.get("factless"):
                    factless = fr["factless"]
        findings = list((facts or {}).get("entities_unsourced") or [])
        ev = self.executor.check(tau, path, task_text, exempt_terms=exempt,
                                 sources=sources, coverage_mode=coverage_mode,
                                 facts_findings=findings or None)
        if facts is not None:
            ev["facts"] = facts
        if facts and not facts.get("exempt") and (facts.get("unsourced") or findings):
            ev["verdict"] = "fail"
            ev["tail"] = (str(ev.get("tail", "")) + "｜无据事实/无源条目（R31/R63/R57）")[-TAIL_LEN:]
        # v17 R54'：草稿占位符如实标（过 10 处＝先补素材，不冒充做完）
        draft = draft_readings(body, text)
        if draft["count"]:
            ev["draft"] = draft
            if draft["too_many"] and not draft.get("exempt"):
                ev["verdict"] = "fail"
                ev["tail"] = (str(ev.get("tail", ""))
                              + f"｜草稿占位 {draft['count']} 处（>10）：先补素材或明写模板")[-TAIL_LEN:]
        elif fact_genre(text) or draft_text_request(text) \
                or any(g in text for g in _TEXT_GENRES):
            ev["draft"] = draft
        # R40 编号条目覆盖；R52 目录汇总覆盖；R41 模板短语
        items = item_coverage(body, text) if task is not None else None
        if items and items.get("missing") and not items.get("exempt"):
            ev["verdict"] = "fail"
            ev["tail"] = (str(ev.get("tail", ""))
                          + "｜条目缺：" + "、".join(items["missing"])[:120])[-TAIL_LEN:]
        template = template_readings(body, text)
        aggregate = None
        if str((ctx or {}).get("source") or "") == "directory-scan":
            scan = list((ctx or {}).get("scan_sources") or [])
            missing = aggregate_missing(body, scan)
            aggregate = {"missing": missing, "sources": len(scan), "mode": "directory-scan"}
            if missing:
                ev["verdict"] = "fail"
                ev["tail"] = (str(ev.get("tail", ""))
                              + f"｜汇总缺 {len(missing)} 件源件关键项")[-TAIL_LEN:]
        payload = {"task": no, "attempt": attempt, "kind": ev["kind"],
                   "verdict": ev["verdict"], "command": ev["command"],
                   "exit": ev["exit"], "tail": ev["tail"]}
        for key in ("hard", "check_family", "terms", "terms_command", "draft",
                    "source_coverage", "facts", "tau_corrected", "internal"):
            if key in ev:
                payload[key] = ev[key]
        if ev["verdict"] != "pass":
            k, c = error_key_of(str(ev.get("tail", "") or ""))
            payload["error_key"], payload["error_class"] = k, c
        if factless is not None:
            payload["factless"] = factless
        if items is not None:
            payload["items"] = items
        if template:
            payload["template"] = template
        if aggregate is not None:
            payload["aggregate"] = aggregate
        aux = self._aux_checks.pop((no, attempt), None)
        for key in ("paths", "minimal", "rewrite"):
            if aux and key in aux:
                payload[key] = aux[key]
        if ev.get("run_command"):
            payload["run_command"] = ev["run_command"]
            payload["run_exit"] = ev.get("run_exit", -1)
            payload["run_stdout"] = ev.get("run_stdout", "")
        # 输入清单读数（v21 R61）：读没读齐可机械核
        if inputs:
            payload["inputs"] = inputs
        self.sess.append("evidence.checked", payload)
        return ev

    @staticmethod
    def _same_content(a: str, b: str) -> bool:
        """原样回写判：去行尾换行差异后逐字节相等（＝零改动覆写）。"""
        return a.rstrip("\n") == b.rstrip("\n")

    def _source_collision(self, ctx: dict, path: str, content: str) -> str:
        """R42-W21 D2 写前拦（受控错误；不自动改名、不静默写同名）：提案落点与**本任务
        上下文读入的源文件**同一路径时拒，走既有机械红／退人通道。

        等价判据（同路径为前提）二选一即拦：
          a) 源是任务句探针读入的输入件（source=text-probe）——落点不是本任务要写的
             对象，而是在覆写输入源（隔离面造同名副本／--live 覆写原件）；
          b) 源是落点自己（source=target-file）且提案内容与读入原文一致——零改动回写：
             只为造同名副本（隔离面）或空覆写原件（--live），不是真编辑。
        落点自己原文有真改动（source=target-file 且内容变了）＝正常编辑，照放（既有
        只读→改→写真仓能力不动；chat-entry --selftest 的 --live 改值例依赖此面）。
        """
        norm = _ctx_rel(path)
        src = _ctx_rel(str(ctx.get("source_path") or ""))
        if not norm or not src or norm != src:
            return ""
        if ctx.get("source") in ("text-probe", "named-inputs"):
            return (f"落点是任务输入源文件本身（{src}＝任务句读入的上下文源），拒绝覆写"
                    "（不自动改名、不静默写同名——产出请落别的路径）")
        if self._same_content(content, str(ctx.get("original") or "")):
            return (f"落点是任务输入源文件本身（{src}＝落点自己，提案内容与读入原文一致＝"
                    "零改动回写），拒绝覆写（不自动改名、不静默写同名）")
        return ""

    def _vet_execute_check(self, task: dict, attempt: int, ctx: dict) -> None:
        no = task["no"]
        text = str(task.get("text", "") or "")
        win = self._win()
        prop = (self._pending_prop[2] if self._pending_prop is not None
                and self._pending_prop[0]["no"] == no
                and self._pending_prop[1] == attempt else None)
        if prop is None:
            raise WorkerError(f"T{no} 第 {attempt} 试提案正文不在场（不可执行——fail-closed）")
        v = _last(win, "edit.vetted",
                  lambda p: p.get("task") == no and p.get("attempt") == attempt)
        if v is None:
            verdict, reason = self.executor.vet(prop["path"], prop["content"])
            self.sess.append("edit.vetted", {"task": no, "attempt": attempt,
                                             "verdict": verdict, "reason": reason})
            v = {"verdict": verdict, "reason": reason}
        if v["verdict"] == "block":
            # ①受保护面：浮卡待答（答 y 放行续走；答 n/q 已落终态——done_of 不再进）
            if self.pending_escalation() is not None:
                return
            answered = _last(win, "escalate.answered",
                             lambda p: p.get("task") == no and p.get("trigger") == "受保护面")
            if answered is None or answered.get("answer") != "y":
                self._surface("受保护面",
                              f"T{no} 提案落点越白名单：{prop['path']}——{v['reason']}", no)
                return                              # 未放行：停（答 y 后续跑本函数）
        elif v["verdict"] == "reject":
            if _last(win, "verdict.auto",
                     lambda p: p.get("task") == no and p.get("attempt") == attempt) is None:
                self.sess.append("verdict.auto",
                                 {"task": no, "attempt": attempt, "verdict": "reject",
                                  "reason": v["reason"]})
                self._retry_or_surface(task, attempt, v["reason"])
            return
        if _last(win, "verdict.auto",
                 lambda p: p.get("task") == no and p.get("attempt") == attempt) is not None:
            return                                  # 该试已判（重入面）
        # R27 同文重试（写前最先判）：第二试正文与上一试同（只换 sha/加空行/末尾换行）
        # ＝未针对上次拒绝原因修正——先于落点撞源自检，给用户明确原因
        prev_content = self._prev_prop_content.get(no)
        if attempt > 1 and prev_content is not None \
                and str(prop["content"]).strip() \
                and self._same_content(str(prev_content), str(prop["content"])):
            reason = "未针对上次拒绝原因修正（同文重试，append_only/zero-change）"
            self.sess.append("evidence.checked",
                             {"task": no, "attempt": attempt, "kind": "check",
                              "verdict": "fail", "command": "edit-guard", "exit": 1,
                              "tail": reason, "hard": False,
                              "error": {"kind": "zero-change", "why": reason}})
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "reject",
                              "reason": reason})
            self._retry_or_surface(task, attempt, reason)
            return
        # v13/v22 R42：点名输出路径契约（写前主闸——不因新建/旧件而豁免）
        expected = named_output_paths(str(task.get("text", "") or ""))
        got_n = norm_path(prop["path"])
        collide = self._source_collision(ctx, prop["path"], prop["content"])
        if collide:                                 # R42-W21 D2：落点撞自家读入源＝写前拦
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "reject",
                              "reason": collide})
            self._retry_or_surface(task, attempt, collide)
            return                                  # 不自动改名、不静默写同名
        # v11/v22 R38：覆写保护（已交付件跨计划优先最高；非本单点名现存件默认零写）
        dest = self.executor.resolve(prop["path"])
        named = set(expected)
        named.update(path_tokens(str(task.get("text", "") or "")))
        tgt_n = norm_path(str(task.get("target", "") or ""))
        if tgt_n:
            named.add(tgt_n)
        delivered = delivered_paths(self.sess.events)
        delivered_before = got_n in delivered
        protected = bool(dest.is_file() and got_n not in named)
        if protected:
            if self.pending_escalation() is not None:
                return
            answered = _last(win, "escalate.answered",
                             lambda p: p.get("task") == no and p.get("trigger") == "受保护面")
            if answered is None or answered.get("answer") != "y":
                before_bytes = dest.stat().st_size
                self.sess.append("hypothesis.progress",
                                 {"code": "overwrite-protected", "path": prop["path"],
                                  "before_bytes": before_bytes,
                                  "delivered_before": delivered_before,
                                  "note": f"落点已有件且非本单点名：{prop['path']}"})
                self._surface("受保护面",
                              f"T{no} 覆写保护：{prop['path']} 已存在且非本单点名"
                              f"（已交付={delivered_before}，{before_bytes} B）——"
                              "回复 y（带 actor）先备份再写／n 拒／q 隔离", no,
                              overwrite=True, delivered_before=delivered_before,
                              path=prop["path"], before_bytes=before_bytes)
                return
        aux_paths: dict | None = None
        if got_n.startswith("notes/"):
            aux_paths = {"skipped": "auxiliary", "actual": got_n}
        elif expected and not any(got_n == e or got_n.endswith("/" + e) for e in expected):
            pc = {"expected": (expected[0] if len(expected) == 1 else "／".join(expected)),
                  "actual": got_n, "where": "write-preview", "match": False}
            self.sess.append("evidence.checked",
                             {"task": no, "attempt": attempt, "kind": "check",
                              "verdict": "fail", "command": "path-contract",
                              "exit": 1, "tail": "路径不符点名（写前拒）", "hard": False,
                              "paths": pc})
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "reject",
                              "reason": f"路径不符点名：expected={'／'.join(expected)} "
                                        f"actual={got_n}", "path_contract": pc})
            self._retry_or_surface(task, attempt, "路径不符点名")
            return                                  # 零写盘、零 edit.executed
        elif expected:
            aux_paths = {"expected": expected[0], "actual": got_n, "match": True}
        # v23 R64：写前内部编排术语扫描（命中零写盘/零 edit.executed/零 accept）
        exempt = internal_terms_exempt(str(task.get("text", "") or ""))
        terms = terms_scan(prop["content"], exempt=exempt)
        if terms["hits"]:
            evp = {"task": no, "attempt": attempt, "kind": "check", "verdict": "fail",
                   "command": "internal-terms", "hard": False, "terms": terms,
                   "terms_command": "internal-terms"}
            self.sess.append("evidence.checked", evp)
            reason = ("内部编排术语进入交付内容：第 "
                      f"{terms['line']} 行「{terms['hits'][0]['term']}」")
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "reject",
                              "reason": reason})
            self._retry_or_surface(task, attempt, "内部编排术语")
            return
        # R43/R55 写前改稿核：最小改动（旧句整句抹掉）/整篇重写残留旧稿段落
        ws_dir = self.executor.dest_root
        baseline = baseline_text(self.root, prop["path"], workspace=ws_dir)
        _rw_cue = any(c in text for c in ("整篇重写", "全文重写", "全部重写", "重写一遍",
                                          "整篇改", "整篇润色", "润色一遍", "整篇改写"))
        if _rw_cue:
            minimal = {"skipped": "full-rewrite-requested"}
        elif targeted_index(text) or not str(baseline or "").strip():
            minimal = minimal_edit_readings(baseline, prop["content"], text)
        else:
            minimal = {"skipped": "not-directed"}
        rw = rewrite_readings(baseline, prop["content"], text, attempt)
        bad = ""
        if minimal.get("removed") and not rewrite_content_request(text):
            bad = "改稿最小改动核：旧句被整句抹掉（" + minimal["removed"][0][:30] + "）"
        elif rw and rw.get("retained"):
            bad = "整篇重写残留旧稿段落（" + str(rw["retained"][0])[:30] + "）"
        aux: dict = {}
        if aux_paths:
            aux["paths"] = aux_paths
        aux["minimal"] = minimal
        if rw is not None:
            aux["rewrite"] = rw
        self._aux_checks[(no, attempt)] = aux
        if bad:
            evp = {"task": no, "attempt": attempt, "kind": "check", "verdict": "fail",
                   "command": "edit-guard", "exit": 1, "tail": bad[:TAIL_LEN],
                   "hard": False, "minimal": minimal}
            if rw is not None:
                evp["rewrite"] = rw
            if aux_paths:
                evp["paths"] = aux_paths
            self.sess.append("evidence.checked", evp)
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "reject",
                              "reason": bad})
            self._retry_or_surface(task, attempt, bad)
            return
        # v14 R47'/v9 R33：零字节/空内容提案不落盘（覆盖式清空不在自动面；新建空件放行）
        if not str(prop["content"]).strip() and dest.is_file():
            reason = ("destructive：零字节/空内容提案覆盖既有非空件——"
                      "写前拒、不落盘、不交付（没有可交付正文）")
            self.sess.append("edit.proposed",
                             {"task": no, "attempt": attempt, "path": prop["path"],
                              "sha": cp.sha16(prop["content"]),
                              "bytes": 0, "destructive": True,
                              "note": str(prop.get("note", "")),
                              "via": prop.get("via", "")})
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "reject",
                              "reason": reason, "destructive": True})
            self._retry_or_surface(task, attempt, reason)
            return
        ex = self.executor.write(prop["path"], prop["content"],
                                 create_ok=bool(task.get("create_ok", True)),
                                 backup_dir=(self.workspace / BACKUP_DIRNAME)
                                 if dest.is_file() else None,
                                 overwrite_protected=protected)
        self.sess.append("edit.executed",
                         {"task": no, "attempt": attempt, "path": prop["path"],
                          "live": ex["live"], "before_sha": ex["before_sha"],
                          "after_sha": ex["after_sha"], "workspace": ex["workspace"],
                          "before_bytes": ex.get("before_bytes", 0),
                          "backup_path": ex.get("backup_path", ""),
                          "overwrite_protected": bool(ex.get("overwrite_protected")),
                          "delivered_before": delivered_before})
        ev = self._record_check(no, attempt, task["tau"], prop["path"],
                                str(task.get("text", "") or ""), ctx=ctx, task=task)
        if ev["verdict"] == "pass":
            if ev.get("hard") is False:
                # v7 R12'/推荐包：非 .py 代码形状检查不作硬证——不自动 accept，退软证
                self.sess.append("verdict.auto",
                                 {"task": no, "attempt": attempt, "verdict": "reject",
                                  "reason": "形状检查通过但不作硬证（hard:false）",
                                  "hard": False})
                self._surface("软证落地",
                              f"T{no} 落点为非 .py 代码，只过形状检查（hard:false）——"
                              "不作硬证、不自动收；人工 y 仅记 trace:软证", no)
                return
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "accept",
                              "reason": "检查绿（硬证 check·pass）",
                              "hard": True})
            done = {"task": no, "verdict": "accept",
                    "attempts": self.attempts_of(no),
                    "evidence": "check:pass", "path": prop["path"],
                    "hard_evidence_seq": len(self.sess.events) - 1}
            if ev.get("draft"):                    # v17 R54'：草稿占位如实标（不冒充做完）
                done["draft"] = True
                done["needs_input"] = {"count": int(ev["draft"].get("count", 0)),
                                       "items": [h["text"] for h in
                                                 ev["draft"].get("placeholders", [])[:6]]}
            self.sess.append("task.done", done)
        else:
            rb = self._rollback(prop["path"], ex, dest, self.workspace / BACKUP_DIRNAME)
            if rb.get("rolled_back"):
                self._mark_last_check(no, attempt, rb)
                self.sess.append("hypothesis.progress",
                                 {"task": no, "attempt": attempt,
                                  "code": "write-rolled-back", "rollback": rb,
                                  "note": f"T{no} 检查红已回滚（{prop['path']}）"})
            self.sess.append("verdict.auto",
                             {"task": no, "attempt": attempt, "verdict": "reject",
                              "reason": (f"检查红：{ev['command']} rc={ev['exit']}"
                                         f"（{str(ev.get('tail') or '')[:120]}）")})
            self._retry_or_surface(task, attempt, "检查红")

    def _rollback(self, path: str, ex: dict, dest: Path, bdir: Path) -> dict:
        """失败尝试回滚（v14 R46'）：有写前备份＝还原原件；新建件＝删掉试作。"""
        out: dict = {"rolled_back": False, "path": path}
        try:
            bp = str(ex.get("backup_path") or "")
            if bp:
                bp_path = Path(bp)
                bak = bp_path if bp_path.is_absolute() else (self.workspace / bp)
            else:
                bak = None
            if bak is not None and bak.is_file():
                shutil.copy2(bak, dest)
                out.update({"rolled_back": True, "restored_from": ex["backup_path"]})
                return out
            if not ex.get("before_sha"):
                dest.unlink(missing_ok=True)        # 新建件：删掉试作（不留 0B/半成品）
                out.update({"rolled_back": True, "removed_new": True})
        except OSError as e:
            out["error"] = str(e)
        return out

    def _mark_last_check(self, no: int, attempt: int, rb: dict) -> None:
        for e in reversed(self.sess.events):
            if (e["type"] == "evidence.checked" and e["payload"].get("task") == no
                    and e["payload"].get("attempt") == attempt):
                e["payload"]["rollback"] = rb
                return

    def _retry_or_surface(self, task: dict, attempt: int, why: str) -> None:
        no = task["no"]
        key, cls = error_key_of(why)
        prev = self._last_error_key.get(no)
        self._last_error_key[no] = key
        same = attempt > 1 and prev == key
        if same:
            for e in reversed(self.sess.events):
                if e["type"] == "verdict.auto" and e["payload"].get("task") == no \
                        and e["payload"].get("attempt") == attempt:
                    e["payload"]["same_error"] = True
                    e["payload"]["error_key"], e["payload"]["error_class"] = key, cls
                    break
            self._surface("重试尽",
                          f"T{no} 同因第二次即停（{key}·{why}）", no, same_error=True)
            return
        if attempt <= RETRY_MAX:
            self.sess.append("retry.counted",
                             {"task": no, "attempt": attempt, "max": RETRY_MAX})
        else:
            self._surface("重试尽",
                          f"T{no} 已试 {attempt} 试皆机械红（重试上限 {RETRY_MAX}·{why}）", no)

    # —— 退人卡答（y/n/q 三键；答完由引擎再调 run() 回自动循环）——
    ANSWER_NOTES = {
        ("受保护面", "y"): "放行本次写入", ("受保护面", "n"): "拒本次提案（计一试）",
        ("软证落地", "y"): "软证收下（如实记）", ("软证落地", "n"): "拒（计一试）",
        ("预算越线", "y"): "放行一次预算（+1 调用/+2000 tokens）",
        ("预算越线", "n"): "预算不放行（终判）", ("重试尽", "y"): "人力收下末次提案",
        ("重试尽", "n"): "终判拒", ("隔离到期", "y"): "复核收下", ("隔离到期", "n"): "到期退（ANC-05）",
        ("缺输入", "y"): "补件/授权新建后续跑", ("缺输入", "n"): "缺输入不收（终判拒）",
        ("任务超时", "y"): "继续等/重试本任务", ("任务超时", "n"): "结束该任务（拒）",
    }

    def answer(self, ans: str, actor=None, actor_source=None) -> None:
        esc = self.pending_escalation()
        if esc is None:
            return
        trigger, no = esc["trigger"], esc.get("task")
        if ans not in ("y", "n", "q"):
            return                                  # 键面外不落账（引擎面拦）
        if not actor:
            return                                  # A5：无 actor 的答复不落账（保持待答）
        note = self.ANSWER_NOTES.get((trigger, ans), "隔离")
        if ans == "q":
            note = {"受保护面": "隔离：人工复核路径取舍", "软证落地": "隔离：人工补硬证后复核",
                    "预算越线": "隔离：人工决定是否追加预算", "重试尽": "隔离：人工兜底改案后复核",
                    "隔离到期": "再隔离一轮（复核条件照旧）",
                    "缺输入": "隔离：人工补输入后复核",
                    "任务超时": "隔离：人工排查卡点后复核"}[trigger]
        self.sess.append("escalate.answered",
                         {"task": no, "trigger": trigger, "answer": ans, "note": note,
                          "actor": actor, "actor_source": actor_source or ""})
        if trigger == "受保护面":
            if ans == "n":
                self._reject_current(no, "白名单拒（人力 n）")
            elif ans == "q":
                self._quarantine(no, "提案落点越白名单，人工复核路径取舍")
            # y＝放行：续跑走 run()（正文在引擎内存）
        elif trigger == "软证落地":
            if ans == "y":
                # R24'/A5：剧本演员占位即便人力 y 也不得冒充交付——只退回不 accept
                prop = _last(self._win(), "edit.proposed",
                             lambda p: p.get("task") == no)
                if (prop or {}).get("via") == "scripted":
                    self.sess.append("task.done",
                                     {"task": no, "verdict": "reject",
                                      "attempts": self.attempts_of(no),
                                      "evidence": "trace:软证·剧本占位", "path": "",
                                      "reason": "剧本演员占位产出：人力 y 只退回不交付（零 accept）"})
                else:
                    self.sess.append("task.done",
                                     {"task": no, "verdict": "accept",
                                      "attempts": self.attempts_of(no),
                                      "evidence": "trace:软证·人力放行", "path": "",
                                      "reason": "无硬证软证收口（人力放行，如实记）"})
            elif ans == "n":
                self._reject_current(no, "软证不落地（人力 n）")
            else:
                self._quarantine(no, "无硬证收口，人工补硬证后复核")
        elif trigger == "预算越线":
            if ans == "y":
                self.seat.grant_budget(1, 2000)     # 放行一次（下次越线再退人）
            elif ans == "n":
                self.sess.append("task.done",
                                 {"task": no, "verdict": "reject",
                                  "attempts": self.attempts_of(no), "evidence": "—",
                                  "reason": "预算不放行（人力 n，终判）"})
            else:
                self._quarantine(no, "预算越线，人工决定是否追加预算")
        elif trigger == "重试尽":
            if ans == "y":
                self._human_accept_last(no)
            elif ans == "n":
                self.sess.append("task.done",
                                 {"task": no, "verdict": "reject",
                                  "attempts": self.attempts_of(no),
                                  "evidence": self._last_evidence(no),
                                  "reason": "重试尽·终判拒（人力 n）"})
            else:
                self._quarantine(no, "重试尽，人工兜底改案后复核")
        elif trigger == "隔离到期":
            if ans == "y":
                self.sess.append("task.done",
                                 {"task": no, "verdict": "accept",
                                  "attempts": self.attempts_of(no),
                                  "evidence": self._last_evidence(no), "path": "",
                                  "reason": "隔离到期复核收下（人力 y）"})
            elif ans == "n":
                self.sess.append("task.done",
                                 {"task": no, "verdict": "reject",
                                  "attempts": self.attempts_of(no),
                                  "evidence": self._last_evidence(no),
                                  "reason": "隔离到期未过复核——过期即退（ANC-05）"})
            else:
                self._quarantine(no, "到期再隔离一轮（复核条件照旧）")
        elif trigger == "缺输入":
            if ans == "y":
                prog = _last(self._win(), "hypothesis.progress",
                             lambda p: p.get("code") == "target-missing")
                if prog and str(prog.get("target") or "").strip():
                    self.sess.append("hypothesis.progress",
                                     {"code": "target-create-confirmed",
                                      "target": prog["target"],
                                      "note": f"人力确认按新建处理：{prog['target']}"})
                self.sess.append("hypothesis.progress",
                                 {"code": "input-missing-ack",
                                  "note": "人力答复 y：补件/授权新建后续跑"})
            elif ans == "n":
                self.sess.append("task.done",
                                 {"task": no, "verdict": "reject",
                                  "attempts": self.attempts_of(no),
                                  "evidence": "—", "path": "",
                                  "reason": "缺输入不收（人力 n，终判）"})
            else:
                self._quarantine(no, "缺输入，人工补输入/授权新建后复核")
        elif trigger == "任务超时":
            if ans == "y":
                self._wd_at = self.clock()          # 继续等：重置计时，不立即再浮
                self.sess.append("hypothesis.progress",
                                 {"code": "timeout-ack",
                                  "note": "人力答复 y：继续等/重试本任务"})
            elif ans == "n":
                self.sess.append("task.done",
                                 {"task": no, "verdict": "reject",
                                  "attempts": self.attempts_of(no),
                                  "evidence": "—", "path": "",
                                  "reason": "任务超时结束（人力 n）"})
            else:
                self._quarantine(no, "任务超时，人工排查卡点后复核")

    # —— 答后辅助件 ——
    def _reject_current(self, no: int, reason: str) -> None:
        attempt = self.attempts_of(no)
        self.sess.append("verdict.auto",
                         {"task": no, "attempt": attempt, "verdict": "reject",
                          "reason": reason})
        task = next((t for t in self.tasks() if t["no"] == no), None)
        if task is not None:
            self._retry_or_surface(task, attempt, reason)

    def _human_accept_last(self, no: int) -> None:
        """④答 y：人力收下最后一次提案——若未执行先照落地（执行＋检查如实记），再收。

        v7/推荐包：硬证红零 accept——末次 evidence 为硬证 fail（hard 非 False）时，
        人不背书；只软证/无硬证才记 trace:软证。"""
        task = next((t for t in self.tasks() if t["no"] == no), None)
        attempt = self.attempts_of(no)
        executed = _last(self.sess.events, "edit.executed",
                         lambda p: p.get("task") == no and p.get("attempt") == attempt)
        if executed is None and task is not None and self._pending_prop is not None \
                and self._pending_prop[0]["no"] == no and self._pending_prop[1] == attempt:
            prop = self._pending_prop[2]
            ex = self.executor.write(prop["path"], prop["content"])
            self.sess.append("edit.executed",
                             {"task": no, "attempt": attempt, "path": prop["path"],
                              "live": ex["live"], "before_sha": ex["before_sha"],
                              "after_sha": ex["after_sha"], "workspace": ex["workspace"],
                              "before_bytes": ex.get("before_bytes", 0),
                              "backup_path": ex.get("backup_path", "")})
            self._record_check(no, attempt, task["tau"], prop["path"],
                               str(task.get("text", "") or ""), ctx={}, task=task)
        ev = _last(self.sess.events, "evidence.checked",
                   lambda q: q.get("task") == no and q.get("attempt") == attempt)
        prop = _last(self.sess.events, "edit.proposed",
                     lambda q: q.get("task") == no and q.get("attempt") == attempt)
        via_scripted = (prop or {}).get("via") == "scripted"
        # R24'：人力 y 只在“真 pass 硬证”上收口；剧本占位/无真证一律拒（零 accept）
        if via_scripted or ev is None or ev.get("verdict") != "pass" \
                or ev.get("hard") is False:
            self.sess.append("task.done",
                             {"task": no, "verdict": "reject",
                              "attempts": self.attempts_of(no),
                              "evidence": (f"{ev.get('kind', 'check')}:{ev.get('verdict')}"
                                           if ev else "trace:无机械检查"),
                              "path": "", "reason": "重试尽·无真 pass 硬证不受人力背书（零 accept）"})
            return
        self.sess.append("task.done",
                         {"task": no, "verdict": "accept",
                          "attempts": self.attempts_of(no),
                          "evidence": "check:pass·人力放行", "path":
                          (executed or {}).get("path", ""),
                          "reason": "重试尽·硬证绿（人力放行，如实记）"})

    def _quarantine(self, no: int, review: str) -> None:
        self.sess.append("task.done",
                         {"task": no, "verdict": "quarantined",
                          "attempts": self.attempts_of(no),
                          "evidence": self._last_evidence(no),
                          "review": review, "deadline": _iso(self.clock() + QUARANTINE_HOURS * 3600),
                          "reason": "人力 q——隔离（ANC-05 带复核与期限）"})

    def _last_evidence(self, no: int) -> str:
        p = _last(self.sess.events, "evidence.checked", lambda q: q.get("task") == no)
        if p is None:
            return "trace:无机械检查"
        return f"{p['kind']}:{p['verdict']}"


# ─────────────────────────────────────────────────────────────────────────
# 交付卡数据（纯投影）：n/m 成、逐任务证据链、已否复用、工作区
# ─────────────────────────────────────────────────────────────────────────
def delivery_data(events: list, root=None) -> dict | None:
    """最后一个已确认计划的交付数据；任一任务无终态→None（未毕不交付）。纯账现算。

    root 给定时按盘面核产物（存在且字节 > 0）；不可交付行单列 failures、不进 deliverable。
    """
    confirmed_idx = -1
    plan = None
    req_id = ""
    plan_no = None
    for i, e in enumerate(events):
        if e["type"] == "plan.built":
            plan = e["payload"]
        elif e["type"] == "plan.confirmed":
            confirmed_idx, plan_at_confirm = i, plan
            req_id = str(e["payload"].get("request_id") or "")
            plan_no = e["payload"].get("plan", (plan or {}).get("plan"))
    if confirmed_idx < 0:
        # 本树测试面/单计划直跑：未落 plan.confirmed 时按最后 plan.built 投影（未毕仍不交付）
        plan_at_confirm = plan
        confirmed_idx = max((i for i, e in enumerate(events) if e["type"] == "plan.built"),
                            default=-1)
        if confirmed_idx < 0 or not plan_at_confirm:
            return None
    tasks = list(plan_at_confirm.get("tasks", []))
    if not tasks:
        return None
    done: dict[int, dict] = {}
    for e in events[confirmed_idx + 1:]:
        if e["type"] == "task.done":
            done[e["payload"]["task"]] = e["payload"]
    if any(t["no"] not in done for t in tasks):
        return None
    rows = []
    for t in tasks:
        d = done[t["no"]]
        attempts = sum(1 for e in events[confirmed_idx + 1:]
                       if e["type"] == "task.started" and e["payload"].get("task") == t["no"])
        rows.append({"no": t["no"], "verdict": d.get("verdict"),
                     "attempts": attempts or int(d.get("attempts", 1)),
                     "evidence": d.get("evidence", "—"), "path": d.get("path", ""),
                     "draft": bool(d.get("draft")),
                     "needs_input": d.get("needs_input") or None})
    rejected_shas: set[str] = set()                 # 已否复用：机械红退案 sha 再入提案面
    reuse = 0
    last_prop: dict[tuple, str] = {}
    for e in events[confirmed_idx + 1:]:
        p = e["payload"]
        if e["type"] == "edit.proposed" and not p.get("no_change"):
            if p.get("sha") in rejected_shas:
                reuse += 1
            last_prop[(p.get("task"), p.get("attempt"))] = p.get("sha", "")
        elif e["type"] == "verdict.auto" and p.get("verdict") == "reject":
            sha = last_prop.get((p.get("task"), p.get("attempt")))
            if sha:
                rejected_shas.add(sha)
    ws = _last(events, "edit.executed")
    n = sum(1 for r in rows if r["verdict"] == "accept")
    failures: list[dict] = []
    deliverable: list[dict] = []
    for r in rows:
        why = ""
        if r["verdict"] != "accept":
            why = str(done.get(r["no"], {}).get("reason") or "未收口")
        elif not str(r["path"] or "").strip():
            why = "无落点（不可交付）"
        elif root is not None:
            try:
                b = (Path(root) / norm_path(r["path"]).strip()).stat().st_size \
                    if norm_path(r["path"]) else 0
                if b <= 0:
                    why = "产物 0 字节（不可交付）"
            except OSError:
                why = "产物不在盘（不可交付）"
        if why:
            failures.append({"no": r["no"], "verdict": r["verdict"],
                             "evidence": r["evidence"], "reason": why})
        else:
            deliverable.append(r)
    verified = all(str(r["path"] or "").strip() for r in deliverable)
    ok = bool(rows) and not failures and n == len(rows) and verified
    ni_total = sum(int((r.get("needs_input") or {}).get("count", 0)) for r in rows)
    terms_hits: list[dict] = []                     # v23 R64'：交付面术语读数（机械可核）
    for e in events[confirmed_idx + 1:]:
        if e["type"] != "evidence.checked":
            continue
        terms = (e["payload"].get("terms") or {})
        if terms.get("hits") and not terms.get("exempt"):
            terms_hits.extend(terms["hits"])
    needs_input = [{"no": r["no"], "items": (r.get("needs_input") or {}).get("items", [])}
                   for r in rows if r.get("needs_input")]
    return {"n": n, "m": len(rows), "rows": rows, "reuse": reuse,
            "ok": ok, "failures": failures, "verified": verified,
            "deliverable": deliverable,
            "request_id": req_id, "plan": plan_no,
            "draft": any(r.get("draft") for r in rows),
            "needs_input": needs_input,
            "needs_input_total": ni_total,
            "terms_hits": terms_hits,
            "workspace": (ws or {}).get("workspace", ""),
            "live": (ws or {}).get("live", False)}
