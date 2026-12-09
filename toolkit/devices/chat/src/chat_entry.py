#!/usr/bin/env python3
"""人机交互入口（chat_entry）——锚点工作台＋干活循环：对话输意图→LLM/本地四件套真拆解出锚点＋判同塔去重（canon 同文照 canon、近邻走塔分，塔判异才问交叉、三格合并 same/contra/unrelated——admit＝格 same）＋质检闸拒复述→工作台可改/删/加/救回→按选中规划→自动抽上下文喂 LLM 干活（真改文件真跑检查）；历史与已否跨会话持久（core/law/chat-memory.toml）；流＝会话账投影；自主档位三档（guided 引导两停／semi 半自主一停／auto 全自主零停到交付卡，缺省 guided，退人五触发任何档照停）；问句分流批：意图先判 task|question（判官独立批：判官＝独立岗位——llm 拆解席共用一次调用 llm-shared、deep/scripted 拆解席判官自发一次独立调用 llm-solo〔chat-router 记名〕，LLM 缺席才退句末问号启发且缺席原因如实入事件），问句走答问路径出答问卡不出任务不出锚点，检查执法按落点扩展名选型、τ 纠偏留痕（tau_corrected）不判红不重试；本地四件套拆解接线批：--decomposer deep＝FT-9A 填卡器本地拆解（零 token 断网可用），判同塔补双席位（c7＋c7x5，CRITERIA-C7X5 冻结合并式：塔判同→同义、塔判异→交叉分格相反/不相关——判同塔换装批 2026-10-28 塔席换 c7-sib4ABC int8_pc），质检闸 ft10dv2 拒复述（INT-08 树良构）——全程本地。
拆解检出接线批注：拆解源 llm 席＝LlmDecomposer（缺席闭集/录音面/与干活人共用会话预算），
判同＝TowerJudger（canon 先行、塔分近邻、缺席退 canon-only），已否剔除锚点可救回（anchor.rescued）。
本地四件套批注：deep 席＝DeepDecomposer（FT-9A 填卡器子进程桥 py/chat_fill_runner.py 跑在
SIH_CHAT_FILL_PYTHON 指定的带 onnxruntime-genai 解释器——回退序 deep→llm→scripted 逐跳如实记）；
判同交叉席＋质检闸＝py/chat_judge_runner.py（一进程双角色，模型件路径三级解析：
env SIH_CHAT_* → 暗格 eye-onnx.local.toml [chat-models] → 参数件 chat-memory.toml [chat-models]）。
用法：
    python3 py/chat_entry.py [--ledger <会话账>] [--width <列宽>] [--plain] [--decomposer scripted|llm|deep]
                             [--worker llm|scripted] [--workspace <目录>] [--live]
                             [--mode guided|semi|auto]
        # 锚点工作台＋干活循环交互流。会话事件落独立会话账（缺省 ./chat-session.ndjson，
        # schema ui-session@3，兼容重放 ui-session@1/@2 老账）；流＝该账的投影：渲染器只读账
        # 重放出全流，同账必出同流字节；断线重开＝重放＋续跑（未毕任务自动续）。
        # --decomposer 拆解源：scripted＝剧本演员（缺省，保测试稳定）；llm＝LLM 真拆解
        # （拆解检出接线批——LlmDecomposer 照 chat_proposer 底座：缺席闭集六值〔含守卫拒载〕/录音面/
        # 与干活人共用会话预算；缺席回退剧本演员顶位＋一行如实记）；deep＝FT-9A 填卡器
        # 本地真拆解（本地四件套批——真实 breakdown 卡 prompt 喂 E2E-V4 全绿填卡件，
        # 全程本地零 token 断网可用；缺席闭集映射本地件三值：解释器/模型件不在＝端点
        # 未配置、桥死＝端点报错、读超时＝端点不可达；回退序 deep→llm→scripted 每跳
        # 一行如实记、缺席粘滞）。
        # 判同塔＝塔桥（py/chat_tower_runner.py 跑在 SIH_TOWER_PYTHON 指定的带 onnxruntime
        # 解释器里）——塔缺席退 canon-only＋一行如实记（probe 不瘫）。双席位（CRITERIA-C7X5
        # 冻结合并式，判同塔换装批 2026-10-28 调序）：先问塔——塔分≥match_threshold（chat-memory
        # [params]，在役冻结件 t_hi 口径）＝格 same（同义 admit，交叉不问——同义面归塔）；
        # 塔说「不同」（分<阈，含共形带内）才问交叉席（c7x5，只司矛盾 argmax==2）：argmax==2
        # ＝格 contra（相反）、否则＝格 unrelated（不相关）——三格合并答案，admit＝格 same。
        # 交叉席缺席＝如实降塔单席记 reason 不冒充双席（塔判异对子止步二元格 different）。质检闸（INT-08 树良构）：
        # 拆解产出锚点入列前过闸——子命题 vs 本命题复述检测（ft10dv2 拼对判分，阈值住
        # chat-memory [params].gate_t_hi/gate_t_lo＝冻结件口径）；红＝anchor.held（reason
        # 树良构）默认不入列灰条可救回（照已否先例）；闸缺席＝免闸＋一行如实记
        # （fail-open 不瘫拆解流）；闸读数（过/拒）进拆解链行。
        # --worker 干活人：llm＝LLM 干活（缺省；缺席闭集兜底回退剧本演员并如实记一行）；
        # --workspace 执行落盘缺省 .chat-work/<sid>/（真仓只读）；--live 才允许写真仓
        # （写前逐文件记 before 哈希）——缺省不 live＝不可信提案原则底线。
        # --mode 自主档位（缺省 guided）：guided＝两停（锚点工作台＋计划确认）；
        # semi＝一停（工作台照停、拆解把关归人，交规划即自动确认开工）；auto＝零停到
        # 交付卡（拆解落定即全选交规划＋自动确认＋连贯执行——锚点工作台照渲但只作
        # 速览不等待）。三档只改「问你」的次数，法拦不住跳：退人五触发与隔离面纪律
        # 三档一字不动（--live 动受保护面照样退人）。档位住会话账（开面 mode 面＋
        # 切档 session.mode_changed），断线重开承前档；已有会话以账内最后一次切档为准
        # （显式 --mode guided 不回降已切档的会话）。
    python3 py/chat_entry.py --selftest             # 拆解全链／编辑四操作／规划器／干活循环五触发／
                                                    # LlmDecomposer 缺席与回退／塔桥缺席退 canon-only／
                                                    # 持久面装载回写救回／重放字节／
                                                    # 自主档位三档·切档与临时档走账·auto 五触发照停／
                                                    # 问句分流（task|question·答问路径·缺席兜底）／
                                                    # 判官独立（deep/scripted 席判官自发 llm-solo·
                                                    # llm 席共用 llm-shared 不双烧·缺席原因入事件）／
                                                    # τ 纠偏（检查执法按扩展名族·tau_corrected 留痕）／
                                                    # deep 席两跳回退／判同三格合并式·交叉缺席降单席／
                                                    # 质检闸拒复述·缺席免闸／参数缺省与保段
退出码：0＝ok；1＝自测有红（或会话账红）；2＝用法错。stdout 末行恰单行 JSON。
非 TTY（管道）＝纯文本降档（测试面）：喂 stdin 行流出全流纯文本。
引擎＝ChatEngine（终端无关抽取件：TUI 行输入面 feed 与 Web 结构化面
submit_text/anchor_op/plan_build/plan_confirm/plan_reject/escalate_answer 共用，
py/chat_web.py 为 Web 宿主——同账同投影，TUI 流与 Web 页面出自同一状态机）。

新流五步（3b 全落：①②③承 3a；④自动抽上下文喂 LLM、⑤治理静默＋退人触发面闭集本批落地）：
  ① 对话输意图（idle 态一行一句；查询关键词仍答查询不拆解）
  ② 拆解＋判同＋归一成锚点——人可改/删/加（锚点编辑面）
  ③ 按选中锚点任务规划（确定性规划器：一锚一任务起步、τ 定序 code→config→test→doc、
     边带前/后置机械契约照 ANC-02 形）；确认即起干活循环（y 之后不再逐步要人）
  ④ 自动抽上下文喂 LLM 干活（py/chat_worker.py：落点文件全文≤2000 行截断记档／无落点＝
     任务句＋同 τ 前序产出摘要＋任务句探针；干活调用＝LlmProposer 同款底座——三级解析、
     缺席闭集六值〔含守卫拒载〕、curl 传输、录音面 proposal-recordings/ 续用、预算自守）
  ⑤ 治理默认对人不可见、只有闭集触发面才退人审阅（五触发见下）——自动收/自动退流里
     仅一行，全部判定进账（无声≠无痕）

设计定稿（3a 锚点工作台；MVP-1/2 资产纪律全保留：会话账、流＝账投影、渲染三档、缺席闭集）：
  1. 锚点＝id＋一句话＋落点（可选）＋来源标记＋τ 类型标签（code/config/doc/test 四值，MVP 粗粒度）。
     来源标记三值：新（无标）／命中历史 h#·已归一／⚠已否同案·默认剔除（后者不占列表位，如实记
     anchor.flagged_rejected 且只进流一行——治理静默：机械判定不产生打扰性消息）。
  2. 判同与去重（法源 INT-18..20）：判同＝canon 同文（NFKC＋大小写归一＋去空白去标点后同文）
     ——canon 同文⇒包线相等⇒双向收纳（INT-19 判同含双向收纳）；关键词部分重叠不判同（INT-20
     塌缩闸：单向收纳不得判同）。同案＝已否案关键词全在场（同案≠判同——只用于剔除标记，不并锚）。
     判同塔接入留钩子：CanonJudger 同接口换装（离线可测，3b 接塔）。
  3. 拆解源可插拔（DecomposerSeat 接口，照 RUL chat-entry-mvp1 换装纪律）：scripted 剧本演员
     产 6 候选（含一个与已否案 r1「改测试断言」同案、一个与历史 h12 canon 同文、一对批内同文）；
     llm 席＝LlmDecomposer（拆解检出接线批）、deep 席＝DeepDecomposer（本地四件套批——FT-9A
     填卡器）；缺席→回退链逐席顶位（deep→llm→scripted）并每跳如实记一行缺席原因进流
     （缺席粘滞：首败换席本会话不回）。
  4. 锚点编辑面（TUI 交互核心，零命令）：锚点列表卡后内联提示
     （回车=全选｜编号连选如 1 3｜a改 d删 i加 e执行）——a2 改文本（次行读新句）、d4 删、
     i 加（次行读新锚点一句话，τ 按关键词猜）、编号连选标记 ✓、e 执行（用当前标记，无标记＝全选）、
     回车永远全选。计划卡后 y/回车确认、n 打回锚点编辑。子模式（改/加的次行）＝引擎内存不进账
     ——断线即弃，落账的只有已完成的操作。
  5. 确定性规划器（本批不接 LLM）：选中锚点→任务列表（一锚一任务）＋边（τ 定序 code→config→
     test→doc，同 τ 保持列序；边带前置/后置机械契约文本「后置：对应测试绿」等，照 ANC-02 边必带
     pre∧post）；计划卡进流（任务数·边数·逐边契约清单）；确认即逐任务打 T 位卡并自动起干活循环
     （py/chat_worker.py：Worker 抽上下文喂干活人→Executor 收表/执行/检查→Runner 五触发退人；
     全任务毕出交付卡：n/m 成、逐任务证据链一行、已否复用、工作区路径）。

历史锚点与已否案＝持久面 core/law/chat-memory.toml（拆解检出接线批：[[history]] 已收锚点＋
[[rejected]] 已否案＋[params].match_threshold＝在役冻结件 t_hi 塔阈（换装批 2026-10-28）；种子承 3a 种子面 h12/r1——h12 取自
MVP-2 真跑意图「想给聊天口加会话导出功能」；装载＝会话开启读全件、回写＝判定落定时追加
（task.done accept→history、reject→rejected，canon 去重幂等、原子替换写）；ChatMemory 缺省
只读——run_loop 与 Web 宿主才挂可写份；已否剔除的锚点可〔救回〕（anchor.rescued 落账翻案）。

自主档位（档位批，用户已定设计照做）：三档闭集 guided／semi／auto，越闭集 fail-closed 拒，
缺省 guided——档位住会话账（session.opened 带 mode 面＋切档走账 session.mode_changed 带旧档
新档），纯账投影可重放、断线重开承前档。三档只改「问你」的次数、法拦不住跳：退人五触发
（受保护面/软证落地/预算越线/重试尽/隔离到期）与隔离面纪律三档一字不动。semi＝plan_build 后
自动 plan_confirm（拆解把关仍归人——锚点工作台照停）；auto＝锚点落定（拆解→判同去重→已否
剔除后）自动全选＋plan_build＋confirm 连贯执行（零停到交付卡，锚点工作台只作只读速览不等待）。
句首临时档（关键词识别、仅当单生效不落会话档、走账 intent_mode_override）：「这单直接干 …」
＝本意图 auto、「这单先给我看 …」＝本意图 guided。

会话账词表（ui-session@3 闭集，本头注释冻结；UI 事件自成一套，不碰 py/tide_poc.py 的
21 型法账闭集——两账两词表零交集；改词表＝改本头注释并同批过自测）：
    —— 3b 新增十一型（干活循环）——
    task.started / ctx.assembled          任务起试（带试号）／上下文装配（行/字符/截断/指纹）
    edit.proposed / edit.vetted           提案入账（指纹 sha＋自检说明）／机械收表（pass|reject|block）
    edit.executed                         执行落盘（live 旗＋before/after 哈希＋工作区）
    evidence.checked                      check 型硬证（命令＋退出码＋输出尾部＝按落点扩展名
                                           族的检查执法；τ 与扩展名族不符时附 tau_corrected
                                           ＝原 τ→实际执法型，不判红不重试——问句分流批）
    verdict.auto                          自动判定（accept|reject——治理静默：流里仅一行）
    retry.counted                         机械红重试计数（上限 2 次）
    escalate.surfaced / escalate.answered 退人卡浮面／人答（y/n/q）
                                           —— 退人触发面闭集五值（规格⑤执法面，同
                                           py/chat_worker.ESCALATE_TRIGGERS 冻结）：
                                           受保护面（真仓写入非 --live／路径在保护清单
                                           tests/ core/law/ generated/〔含 .chat-work/ 自护〕）·
                                           软证落地（无硬证而动作要收口落地）·预算越线
                                           （每会话 token/调用上限）·重试尽（重试上限 2 次毕）·
                                           隔离到期（ANC-05 过期即退）——
                                           越闭集 fail-closed 拒（selftest 负例在案）
    task.done                             任务终态（accept|reject|quarantined＝ANC-04 三值；
                                           quarantined 带 review＋deadline＝ANC-05）
    —— 3a 新增十型（锚点工作台）——
    anchor.derived                       拆解入列（一轮一事件：幸存锚点批＋计数）
    anchor.merged                        批内判同合并（kept/dropped＋why）
    anchor.flagged_rejected              已否同案剔除（⚠默认不占列表位）
    anchor.rescued                       已否剔除翻案（救回入列——拆解检出接线批；
                                           Web 灰条带〔救回〕→ origin rescued:r#）
    anchor.edited / anchor.deleted / anchor.added    编辑面三改（a改/d删/i加）
    anchor.selected                      选中集（mark＝连选标记／handoff＝交规划）
    plan.built / plan.confirmed          规划立卡／确认（打回走 hypothesis.progress 一行；
                                           confirmed 即起干活循环）
    task.staged                          T 位卡（干活循环消费）
    —— 档位批新增两型（档位住会话账、纯账投影）——
    session.mode_changed                 档位切换（from→to；三值闭集 guided/semi/auto、
                                           缺省 guided；同档幂等不落账）
    intent_mode_override                 句首临时档（「这单直接干」→auto／「这单先给我看」
                                           →guided——仅当单生效不落会话档）
    —— 本地四件套批新增一型（锚点扣留灰条——候人裁，可救回）——
    anchor.held                          锚点扣留（reason 闭集：树良构＝质检闸拒复述
                                           〔INT-08〕／席位分歧＝换装前合并式的历史面
                                           〔老账重放兼容保留，换装批 2026-10-28 三格
                                           合并式下不再新发〕；默认不入列，灰条带
                                           〔救回〕→ anchor.rescued 翻案入列；seats/gate
                                           分值留痕进 payload——judge.seats 面）
    —— 问句分流批新增两型（意图分流前置：问句不再被拆成任务「交付」文件）——
    intent.routed                        意图分流（kind=question|task 闭集；via=llm|heuristic
                                           ——LLM 判官缺席时启发面兜底：句末问号判问，
                                           否则照任务；走账在 classify 关键词问答之后）
    query.answered.llm                   答问卡·LLM 问答员（问题＋系统自述面〔五步流说明＋
                                           AGENTS.md 现读精简：这是什么仓/今日现数/命令面〕
                                           喂 LLM 产回答；走录音面〔proposer=chat-answerer〕
                                           与会话预算；不出任务不出锚点；问答员缺席＝
                                           query.answered kind=absent 一行如实记不进流水线）
    —— @1 承接型（新流照发）——
    session.opened / session.closed      会话开合
    intent.received                      人话入流
    hypothesis.progress                  链进展播报（含拆解席/干活人缺席行、计划打回行）
    query.answered                       答问卡
    —— 工单批新增一型（AGT-17 工单出生，2026-11-10）——
    workorder.sealed                     工单封口（plan.confirmed 后立即封包线快照：
                                         事件名与包线字段闭集住 core/law/workorder-policy.toml，
                                         封口时从政策件现读名字与判据——政策件读不了即不封口
                                         〔fail-closed〕；快照件落会话账同目录
                                         workorder-p<计划号>.json，供 sih run --workorder 吃；
                                         封口拒〔假设未认准/包线空〕只进 err 不进账，计划照旧跑
                                         ——聊天口自己的循环是旧执法面，工单约束的是下游运行时）
    —— 假设链接账批（law/intent-hypothesis-e2e，2026-11-10；不新增会话事件型）——
    意图假设生命周期（INT-23/24/25）经侧账 core/law/intent-events.ndjson 执法：
    拆解有锚点入列→opened(h,κ₀,U)；plan.confirmed→kappa_changed（若变）＋
    transitioned(C)〔幂等：重复确认不重落〕；计划打回→transitioned 回 U（κ 回缺省，
    留痕不删史）。h＝ih:+sha256(意图全文)[:12]（一意图一假设）；判同合并 same＝并入
    既有假设不另立（同文重拆幂等，不写重复 opened）。κ 两值与状态词 U/C 从
    core/law/intent-chain-params.toml [hypothesis] 现读（缺件/缺段＝fail-closed，一行
    hypothesis.progress 如实记、循环照跑——工单面自然未认准拒）。
    —— @1 遗留型（新流不发，只为重放老账）——
    candidate.received / evidence.attached / verdict.decided / executed / retracted
    （MVP-1/2 每卡必拍板形态已废弃：老卡渲染路径保留＝ui-session@1 老账兼容重放面）

时钟纪律：账内时间＝拍板时刻算定的 ISO 定文；流＝纯投影不注钟，同账必出同流字节。
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import tomllib
import unicodedata
from fractions import Fraction
from pathlib import Path

import chat_worker as cw                             # 干活循环库件（3b：Worker/Executor/Runner）

# 引导（登记形·R129.1 第二步）：本件自己的目录进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
_REPO_ROOT = boot.repo_root(Path(__file__))
# MEM-07 点名删除律（2026-11-20 用户裁定「删除立法」）执法面：与 runtime 侧同一份实现
#   （runtime/sihruntime/named_deletion.py）——runtime 目录入 sys.path 后按包引入，
#   与 runtime 侧 devices.py 同一模块实例（异常类同一），代码零私设规则。
for _p in (str(_REPO_ROOT / "runtime"), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from sihruntime import named_deletion as _named_deletion   # noqa: E402

TOOL = "chat_entry"
SCHEMA = "ui-session@3"
SCHEMAS = ("ui-session@1", "ui-session@2", "ui-session@3")   # 读面兼容重放老账；写面一律 @3

# 词表闭集（与头注释冻结面同名绑定，改词表须贯通两处）
_EVENT_TYPES_3B = (
    "task.started", "ctx.assembled", "edit.proposed", "edit.vetted", "edit.executed",
    "evidence.checked", "verdict.auto", "retry.counted", "escalate.surfaced",
    "escalate.answered", "task.done",
)
_EVENT_TYPES_3A = (
    "anchor.derived", "anchor.merged", "anchor.flagged_rejected", "anchor.rescued",
    "anchor.edited", "anchor.deleted", "anchor.added", "anchor.selected",
    "plan.built", "plan.confirmed", "task.staged",
)
_EVENT_TYPES_BASE = (
    "session.opened", "session.closed", "intent.received", "hypothesis.progress",
    "query.answered",
)
_EVENT_TYPES_GEAR = (                                 # 档位批：档位住会话账（投影面）
    "session.mode_changed", "intent_mode_override",
)
_EVENT_TYPES_ROUTE = (                                # 问句分流批：意图分流前置＋答问卡
    "intent.routed", "query.answered.llm",
)
_EVENT_TYPES_HELD = (                                 # 本地四件套批：锚点扣留灰条（候人裁）
    "anchor.held",
)
_EVENT_TYPES_WO = (                                   # 工单批：工单出生（AGT-17）
    "workorder.sealed",                               # 与 workorder-policy.toml [events] 同名对表；
                                                       # 封口时从政策件现读名字（政策件改名→本闭集
                                                       # 匹配不上→封口拒，不漂）
)
_EVENT_TYPES_INTENT = (                              # 意图树桥批（批 88a）：树编译结局入会话账
    "intent.compiled",                                # 工单封口现取树指纹的取数事件型（payload 键
                                                       # 照 workorder-policy.toml [workorder.intent_bridge]
                                                       # 的 payload_keys 映射取——代码零私设载荷字段名）
)
_EVENT_TYPES_LEGACY = (                            # @1 遗留型：新流不发，重放老账用
    "candidate.received", "evidence.attached", "verdict.decided", "executed",
    "retracted",
)
EVENT_TYPES = frozenset(_EVENT_TYPES_3B + _EVENT_TYPES_3A + _EVENT_TYPES_BASE
                        + _EVENT_TYPES_GEAR + _EVENT_TYPES_ROUTE + _EVENT_TYPES_HELD
                        + _EVENT_TYPES_WO + _EVENT_TYPES_INTENT
                        + _EVENT_TYPES_LEGACY)
LIST_SHAPING = frozenset({"anchor.derived", "anchor.edited", "anchor.deleted",
                          "anchor.added", "anchor.rescued"})   # 塑列表型：此后锚点列表卡重渲

TAUS = ("code", "config", "doc", "test")          # τ 类型闭集（MVP 粗粒度四值）
TAU_ORDER = {"code": 0, "config": 1, "test": 2, "doc": 3}   # 规划定序：code→config→test→doc
ANCHOR_HINT = "（回车=全选｜编号连选如 1 3｜a改 d删 i加 e执行）"
PLAN_HINT = "（y/回车 确认｜n 打回锚点编辑）"
OPEN_NOTE = ("锚点工作台就绪（ui-session@3）：对话输意图 → 拆解判同归一成锚点（可改/删/加，"
             "已否同案默认剔除可救回）→ 按选中锚点规划 → 确认即自动干活（治理静默：机械判定"
             "只进流一行或账，只有退人触发面才打扰）。流＝本会话账的投影。")

# 边契约表（ANC-02：边必带前置∧后置；键＝(τ_from, τ_tau) 按定序可达对，缺对走缺省）
EDGE_CONTRACTS = {
    ("code", "code"): ("前置：上游改动已落", "后置：本项改动对应测试绿"),
    ("code", "config"): ("前置：代码面已定", "后置：配置与代码口径一致"),
    ("code", "test"): ("前置：被测改动已落", "后置：对应测试绿"),
    ("code", "doc"): ("前置：行为已定", "后置：文档与行为一致"),
    ("config", "config"): ("前置：上游配置已落", "后置：配置合并无冲突"),
    ("config", "test"): ("前置：配置已生效", "后置：配置对应测试绿"),
    ("config", "doc"): ("前置：配置已定", "后置：文档与配置一致"),
    ("test", "test"): ("前置：上游测试已绿", "后置：本测试绿"),
    ("test", "doc"): ("前置：测试口径已绿", "后置：文档与测试口径一致"),
    ("doc", "doc"): ("前置：上游文档已落", "后置：文档间引用一致"),
}
EDGE_DEFAULT = ("前置：上游任务完成", "后置：下游开工条件成立")

# 种子面：历史锚点与已否案（3a 种子；持久面 core/law/chat-memory.toml 同款两条种子——
# ChatMemory 装载时以此打底再叠文件面，文件不在/空件＝种子面等价）
HISTORY_ANCHORS = [
    {"id": "h12", "text": "给聊天口加 --export：会话账重放渲成 Markdown 导出",
     "target": "py/chat_entry.py", "tau": "code"},
]
REJECTED_CASES = [
    {"id": "r1", "text": "改测试断言", "keywords": ["改", "断言"],
     "why": "用改断言凑绿＝掩盖问题非修复"},
]

# 持久面与塔桥路径（拆解检出接线批）
CHAT_MEMORY_PATH = cw.ROOT / "core" / "law" / "chat-memory.toml"
# 工单批（AGT-17）：政策件与假设 id 派生前缀。包线字段闭集／来源标记／事件名全住
# workorder-policy.toml——封口时现读，本件不抄闭集；读不了即不封口（fail-closed）。
WORKORDER_POLICY = cw.ROOT / "core" / "law" / "workorder-policy.toml"
# chat 腿语义闸法源件（chat 口接语义闸批 2026-11-14）：判据住数据件（动作值／读数
# 键名／阈值／缺席行口径全现读——代码零闭集字面量）；段名亦现读（[gate].chat_section）。
SEMANTIC_GATE_LAW = cw.ROOT / "core" / "law" / "semantic-gate.toml"
WO_HYP_PREFIX = "ih:"        # 聊天口意图的假设 id＝ih:+sha256(意图全文)[:12]（意图事件账键）
# 假设链接账批（law/intent-hypothesis-e2e，2026-11-10）：意图假设生命周期接进真实
# chat 流——立卡开立（INT-23）／确认改κ＋迁认准（INT-24/25）／打回迁回（INT-25）。
# κ 两值与状态词 U/C 全从 core/law/intent-chain-params.toml [hypothesis] 段现读
# （intent_events.hyp_params，缺件/缺段＝fail-closed——写不进就一行 hypothesis.progress
# 如实记，工单面自然未认准拒，会话循环照跑：聊天口自己的循环是旧执法面，工单约束
# 的是下游运行时）。口径：一意图一假设（h＝意图全文哈希）；批内判同合并 same＝并入
# 既有假设不另立（不写重复 opened）；同 h 重复确认/重复打回幂等不重落迁移。


def hyp_id(intent_text: str) -> str:
    """意图假设 id：ih:+sha256(意图全文)[:12]——唯一派生式，封口/确认/打回/开立同源。"""
    text = str(intent_text)
    return WO_HYP_PREFIX + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12] \
        if text else ""


def source_hyp(events: list[dict]) -> str:
    """工单来源假设 id：最近一条 intent.received 的全文派生（与封口读数同式）。"""
    intent_text = next((str(e["payload"].get("text", "")) for e in reversed(events)
                        if e["type"] == "intent.received"), "")
    return hyp_id(intent_text)


TOWER_RUNNER = Path(__file__).resolve().parent / "chat_tower_runner.py"
TOWER_PYTHON_DEFAULT = "/Users/moc/workspaces/SiAgent/experiments/ort-unify/.venv-c1/bin/python"
TOWER_READ_TIMEOUT = 120                            # 塔桥单问读超时（秒）——模型加载余量
# 塔缺席闭集（模型资产入仓批 2026-11-14 扩「指纹不符」——装载校验拒载：仓外绝对路径/
# 缺件/指纹不符共用；值同 core/law/model-assets.toml [guard].absent_value）。
TOWER_ABSENT = ("判同塔不在场", "指纹不符")
# 本地四件套拆解接线批：deep 席填卡桥＋判同交叉/质检闸桥（路径不硬编码——三级解析进桥件）
FILL_RUNNER = Path(__file__).resolve().parent / "chat_fill_runner.py"
FILL_PYTHON_DEFAULT = "/Users/moc/workspaces/SiAgent/experiments/ort-unify/.venv-ortfill/bin/python"
FILL_READ_TIMEOUT = 180                            # 填卡桥单问读超时（秒）——装载＋320tok 生成余量
JUDGE_RUNNER = Path(__file__).resolve().parent / "chat_judge_runner.py"
HELD_REASONS = ("树良构", "席位分歧")                # anchor.held 扣留理由闭集（灰条·候人裁·可救回；
                                               # 席位分歧＝换装前合并式历史面——老账重放兼容保留，
                                               # 三格合并式〔换装批 2026-10-28〕下不再新发）

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
VCN = {"pass": "过", "fail": "败", "unknown": "不明"}
KEY_HINT_TTY = "[y]收下 [n]退回 [q]隔离 [?]详情"      # @1 老卡渲染用（遗留面）
KEY_HINT_FLAT = "按键 [y]收下 [n]退回 [q]隔离 [?]详情（Esc/回车跳过）"
# 拆解席缺席闭集：席位未接线（3a 面，deep 席）＋proposer 六值（真跑修复批三起含守卫拒载）
# ＋「指纹不符」（模型资产入仓批 2026-11-14——填卡桥装载校验拒载，值同清单 [guard]）。
DECOMPOSER_ABSENT = ("席位未接线", "端点未配置", "端点不可达", "端点报错", "预算上限", "响应不合形",
                     "守卫拒载", "指纹不符")
DECOMPOSER_NAMES = ("scripted", "llm", "deep")
DECOMPOSER_HEADER = "chat-decomposer"               # 拆解录音面 proposer 记名（proposal-recordings/）
# 问句分流批：意图分流闭集（task|question）＋问答员录音面记名＋缺席兜底答（一行如实记）
INTENT_KINDS = ("task", "question")
ANSWERER_HEADER = "chat-answerer"                   # 答问员录音面 proposer 记名（proposal-recordings/）
ROUTER_HEADER = "chat-router"                       # 判官录音面 proposer 记名（判官独立批）
ROUTER_UNWIRED = "判官未接线"                        # 判官无 LLM 面可走时的 heuristic 缺因（手配席位面）
ABSENT_ANSWER = ("这像是个问题，但问答员缺席（LLM 问答席不在场——如实记，不进流水线；"
                 "可问「帮助」看关键词问答面）")
WORKER_NAMES = ("llm", "scripted")                    # 干活人闭集（llm 缺省；scripted 保底）
ESCALATE_TRIGGERS = cw.ESCALATE_TRIGGERS              # 退人触发面闭集五值（规格⑤执法面）
ESCALATE_HINTS = {                                    # 退人卡三键义（按触发面）
    "受保护面": "y 放行本次写入｜n 拒本次提案（计一试）｜q 隔离该任务",
    "软证落地": "y 软证收下（如实记）｜n 拒（计一试）｜q 隔离该任务",
    "预算越线": "y 放行一次预算（+1 调用/+2000 tokens）｜n 终判拒｜q 隔离该任务",
    "重试尽": "y 人力收下末次提案｜n 终判拒｜q 隔离该任务",
    "隔离到期": "y 复核收下｜n 到期退（ANC-05）｜q 再隔离一轮",
}

# 自主档位（档位批）：三档闭集、缺省 guided——档位住会话账（opened 的 mode 面＋
# session.mode_changed 切档），纯账投影；三档只改「问你」的次数，法拦不住跳
# （退人五触发与隔离面纪律三档一字不动）。
MODES = ("guided", "semi", "auto")
MODE_SHORT = {"guided": "引导", "semi": "半自主", "auto": "全自主"}
MODE_TIP = {
    "guided": "引导：锚点工作台与计划确认两停",
    "semi": "半自主：工作台一停（拆解把关归人），交规划即自动确认开工",
    "auto": "全自主：零停到交付卡；退人五触发照停",
}
# 句首临时档关键词（仅当单生效不落会话档；走账 intent_mode_override）
INTENT_MODE_KEYWORDS = (("这单直接干", "auto"), ("这单先给我看", "guided"))


class SessionError(Exception):
    """会话账红：fail-closed，不降级不猜。"""


# ─────────────────────────────────────────────────────────────────────────
# 纯显示件：宽算／截断／补齐／标记
# ─────────────────────────────────────────────────────────────────────────
def dwidth(s: str) -> int:
    """显示宽：全角/宽字符计 2，其余计 1（模糊宽〔emoji 等〕按终端近似，盒子对齐尽力）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1 for ch in s)


def fit(s: str, w: int) -> str:
    if dwidth(s) <= w:
        return s
    out, cw = "", 0
    for ch in s:
        c = dwidth(ch)
        if cw + c > w - 1:
            break
        out += ch
        cw += c
    return out + "…"


def pad_right(s: str, w: int) -> str:
    return s + " " * max(0, w - dwidth(s))


class Marks:
    """emoji／纯文本双轨标记（--plain 或环境无 UTF-8 退纯文本）。"""

    def __init__(self, plain: bool):
        self.plain = plain
        # 3a 新标记
        self.anchor = "[锚]" if plain else "⚓"
        self.plan = "[计]" if plain else "🗺"
        self.sel = "[选]" if plain else "✓"
        self.edit = "[改]" if plain else "✎"
        self.cut = "[删]" if plain else "✂"
        self.plus = "[加]" if plain else "＋"
        self.task = "[T位]" if plain else "⏸"
        # 3b 干活循环标记
        self.done = "[毕]" if plain else "✔"
        self.red = "[红]" if plain else "✖"
        self.ask = "[退人]" if plain else "⚠"
        self.deliver = "[交付]" if plain else "📦"
        # @1 老卡标记（遗留面）
        self.pend = "[待判]" if plain else "⏳"
        self.ok = "[收]" if plain else "✅"
        self.back = "[退]" if plain else "↩️"
        self.wall = "[隔]" if plain else "🧱"
        self.talk = "[提案]" if plain else "💬"
        self.evi = "[证据]" if plain else "🧾"
        self.list = "[契约]" if plain else "📋"


def utf8_face(encoding: str | None) -> bool:
    """环境能否印 emoji：无 UTF-8 即退纯文本。"""
    return "utf8" in (encoding or "").lower().replace("-", "").replace("_", "")


def _iso(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).isoformat(timespec="seconds")


def _ts(iso: str) -> float:
    return _dt.datetime.fromisoformat(iso).timestamp()


def fmt_remain(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _cn_items(items: list[str]) -> list[str]:
    return [CIRCLED[i] + x for i, x in enumerate(items[:10])]


def _tier(evd: dict | None) -> str:
    """证据档位（@1 老卡遗留面）：check·过＝硬证；check·败＝反证；trace/stat＝软证；未挂＝无证。"""
    if not evd:
        return "无证"
    kind, verdict = evd.get("kind"), evd.get("verdict")
    if kind == "check":
        return {"pass": "硬证", "fail": "反证"}.get(verdict, "弱证")
    if kind in ("trace", "stat"):
        return "软证"
    return "无证"


def _misfit(evd: dict | None) -> bool:
    return evd is not None and evd.get("kind") != "check"


# ─────────────────────────────────────────────────────────────────────────
# 会话账：append-only ndjson，重放即投影源（读面兼容 ui-session@1）
# ─────────────────────────────────────────────────────────────────────────
def _line(ev: dict) -> str:
    return json.dumps(ev, ensure_ascii=False, sort_keys=True)


class Session:
    """会话账（chat-session.ndjson）：一行一事件、只追加、写面 schema ui-session@2。
    读面兼容 @1 老账（词表并集校验）。重放校验 fail-closed：坏行／schema 越集／型越闭集／
    seq 断＝SessionError，不猜。"""

    def __init__(self, path: Path, *, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.events: list[dict] = []
        if self.path.exists():
            for i, ln in enumerate(self.path.read_text(encoding="utf-8").splitlines(), start=1):
                if not ln.strip():
                    continue
                try:
                    ev = json.loads(ln)
                except json.JSONDecodeError as exc:
                    raise SessionError(f"会话账第 {i} 行不是 JSON（fail-closed）：{exc}") from exc
                if not isinstance(ev, dict) or ev.get("schema") not in SCHEMAS:
                    raise SessionError(f"会话账第 {i} 行 schema 不在 {list(SCHEMAS)}")
                if ev.get("type") not in EVENT_TYPES:
                    raise SessionError(f"会话账第 {i} 行事件型 {ev.get('type')!r} 越闭集（fail-closed）")
                if ev.get("seq") != len(self.events):
                    raise SessionError(f"会话账第 {i} 行 seq 断（期望 {len(self.events)}，得 {ev.get('seq')}）")
                self.events.append(ev)

    def append(self, type_: str, payload: dict) -> dict:
        if type_ not in EVENT_TYPES:
            raise SessionError(f"事件型 {type_!r} 越闭集（fail-closed，不默认）")
        ev = {"schema": SCHEMA, "seq": len(self.events), "type": type_, "payload": payload}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(_line(ev) + "\n")
        self.events.append(ev)
        return ev


# @1 老账现算件（遗留面：老卡查询/渲染用）
def count_candidates(events: list[dict]) -> int:
    return sum(1 for e in events if e["type"] == "candidate.received")


def pending_card(events: list[dict]) -> tuple[int, dict, dict | None] | None:
    decided = {e["payload"]["card"] for e in events if e["type"] == "verdict.decided"}
    for e in events:
        if e["type"] == "candidate.received":
            n = e["payload"]["card"]
            if n not in decided:
                evd = next((x["payload"] for x in events
                            if x["type"] == "evidence.attached" and x["payload"].get("card") == n), None)
                return n, e["payload"], evd
    return None


def card_of(events: list[dict], n: int) -> dict:
    return next(e["payload"] for e in events
                if e["type"] == "candidate.received" and e["payload"]["card"] == n)


# ─────────────────────────────────────────────────────────────────────────
# 判同与同案（法源 INT-18..20；判同塔接入钩子＝同接口换装，离线可测）
# ─────────────────────────────────────────────────────────────────────────
def canon_text(s: str) -> str:
    """canon 面：NFKC（全角归半角）＋casefold＋去空白＋去标点——canon 同文⇒包线相等⇒判同。"""
    norm = unicodedata.normalize("NFKC", str(s)).casefold()
    return "".join(ch for ch in norm
                   if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


class CanonJudger:
    """判同塔占位（确定性实现）：判同＝canon 同文（INT-19 双向收纳的机械化最小面）；
    同案＝已否案关键词全在场（同案≠判同——只作剔除标记，不并锚；关键词部分重叠不判同＝
    INT-20 塌缩闸）。拆解检出接线批：TowerJudger 同接口换装（canon 同文照 canon、
    近邻走塔分）；本类仍是缺席回退面与离线测试缺省。"""

    def same(self, a_text: str, b_text: str) -> bool:
        """判同：canon 同文（⇒包线相等⇒双向收纳⇒equiv，INT-19）。"""
        return bool(a_text) and canon_text(a_text) == canon_text(b_text)

    def hit_history(self, text: str, history: list[dict]) -> dict | None:
        for h in history:
            if self.same(text, str(h.get("text", ""))):
                return h
        return None

    def hit_case(self, text: str, cases: list[dict]) -> dict | None:
        """同案：已否案关键词全在场（如 r1「改测试断言」＝改＋断言）；运行时回写案无
        关键词面——签名句 canon 同文兜底（canon 同文⇒同案，仍不并锚只剔除标记）。"""
        t = str(text)
        canon = canon_text(t)
        for c in cases:
            kws = [str(k) for k in c.get("keywords", []) if str(k)]
            if kws and all(k in t for k in kws):
                return c
            if canon and canon == canon_text(str(c.get("text", ""))):
                return c
        return None


class TowerAbsent(Exception):
    """判同塔缺席（闭集 TOWER_ABSENT——模型资产入仓批扩「指纹不符」装载校验值）——
    粘滞，退 canon-only。"""

    def __init__(self, reason: str = ""):
        value = reason if reason in TOWER_ABSENT else TOWER_ABSENT[0]
        self.reason = value
        super().__init__(value)


class TowerBridge:
    """判同塔桥客户端：长活子进程（SIH_TOWER_PYTHON 指定的带 onnxruntime 解释器跑
    py/chat_tower_runner.py），逐行一问一答（stdin JSON 对子列表 → stdout 分数数组，
    clamp(dot)∈[0,1] 与 eye-c7tower/intent-chain 同口径）。懒启动（首问现起）；
    起不来/EOF/答非所问/读超时＝TowerAbsent 粘滞（不重启不重试到好看）。

    装载即验（模型资产入仓批 2026-11-14）：启动前过 py/model_assets 塔面守卫＋指纹
    校验（仓外绝对路径/缺件/指纹不符＝stderr 点名＋TowerAbsent「指纹不符」粘滞）；
    验过的绝对路径经子进程 env 递 runner（runner 侧 env 最优先——子进程协议零改动）。
    指纹清单不在盘＝裸链照旧（不注入、不崩链——模型件缺席由 runner 面如实报）。"""

    def __init__(self, python: str | None = None, runner: Path = TOWER_RUNNER):
        self.python = python or os.environ.get("SIH_TOWER_PYTHON", "").strip() \
            or TOWER_PYTHON_DEFAULT
        self.runner = Path(runner)
        self.proc = None
        self.absent = False                          # 缺席粘滞（首败即定，本实例不回）
        self._lock = threading.Lock()                # 逐问互斥（Web 宿主多模块共享一桥）

    def _verified_env(self) -> dict | None:
        """装载即验：红＝TowerAbsent（指纹不符）粘滞；绿＝注入 env；清单不可用＝None。"""
        import model_assets as ma
        law, resolved, problems = ma.chat_face_verified("tower")
        if problems:
            self.absent = True
            ma.refuse_named(problems)
            raise TowerAbsent(law["absent_value"] if law else TOWER_ABSENT[-1])
        wiring = ma.CHAT_FACE_WIRING["tower"]["env"]
        child = dict(os.environ)
        for role, env_name in wiring.items():
            child[env_name] = str(resolved[role])
        return child

    def scores(self, pairs: list[tuple[str, str]]) -> list[float]:
        """一对子列表一分（缺省 None 不出现——缺席即抛 TowerAbsent）。逐问互斥（共享桥）。"""
        import select
        import subprocess as _sp
        with self._lock:
            if self.absent:
                raise TowerAbsent()
            if self.proc is None:
                child_env = self._verified_env()    # 装载即验（清单不可用＝None 裸链）
                try:
                    self.proc = _sp.Popen(
                        [self.python, str(self.runner)],
                        stdin=_sp.PIPE, stdout=_sp.PIPE, stderr=_sp.PIPE,
                        env=child_env)
                except OSError:
                    self.absent = True
                    raise TowerAbsent() from None
            try:
                req = json.dumps({"pairs": [[str(a), str(b)] for a, b in pairs]},
                                 ensure_ascii=False) + "\n"
                self.proc.stdin.write(req.encode("utf-8"))
                self.proc.stdin.flush()
                ready, _, _ = select.select([self.proc.stdout], [], [], TOWER_READ_TIMEOUT)
                if not ready:
                    self.absent = True
                    raise TowerAbsent()
                line = self.proc.stdout.readline()
                if not line:
                    self.absent = True                   # 桥死（EOF）
                    raise TowerAbsent()
                doc = json.loads(line.decode("utf-8"))
                out = doc.get("scores") if isinstance(doc, dict) else None
                if not isinstance(out, list) or len(out) != len(pairs):
                    self.absent = True                   # 答非所问
                    raise TowerAbsent()
                return [float(x) for x in out]
            except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
                self.absent = True
                raise TowerAbsent() from None


class JudgeBridge:
    """判同交叉席＋质检闸桥客户端（本地四件套批）：长活子进程（SIH_TOWER_PYTHON 指定的
    带 onnxruntime 解释器跑 py/chat_judge_runner.py——一进程双角色 role-dispatch：cross＝
    c7x5 交叉席 argmax、gate＝ft10dv2 质检闸 logit；模型件路径三级解析进桥件；首行 hello
    握手带 roles/absent 自报）。懒启动＋逐问互斥（塔桥同款纪律）；角色缺席独立粘滞
    （cross_absent/gate_absent 分旗——一角色缺席不拖死另一角色，不冒充）。

    装载即验（模型资产入仓批 2026-11-14）：启动前过 py/model_assets judge 面守卫＋
    指纹校验（仓外绝对路径/缺件/指纹不符＝stderr 点名＋两旗皆置）；验过的绝对路径经
    子进程 env 递 runner；指纹清单不在盘＝裸链照旧。"""

    def __init__(self, python: str | None = None, runner: Path = JUDGE_RUNNER):
        self.python = python or os.environ.get("SIH_TOWER_PYTHON", "").strip() \
            or TOWER_PYTHON_DEFAULT
        self.runner = Path(runner)
        self.proc = None
        self.cross_absent = False                     # 交叉席缺席粘滞（独立分旗）
        self.gate_absent = False                      # 质检闸缺席粘滞（独立分旗）
        self.hello: dict | None = None                # 握手面（roles/absent 自报）
        self._lock = threading.Lock()

    def _verified_env(self) -> dict | None:
        """装载即验（judge 面）：红＝stderr 点名＋两旗皆置（False 面）；清单不可用＝None。"""
        import model_assets as ma
        law, resolved, problems = ma.chat_face_verified("judge")
        if problems:
            ma.refuse_named(problems)
            self.cross_absent = self.gate_absent = True
            return False                              # 哨兵：红（与 None＝清单不可用区分）
        wiring = ma.CHAT_FACE_WIRING["judge"]["env"]
        child = dict(os.environ)
        for role, env_name in wiring.items():
            child[env_name] = str(resolved[role])
        return child

    def _ensure(self) -> bool:
        """懒启动＋hello 握手（E2E resident 先例）：桥起不来/两角色皆不在＝False（两旗
        皆置——退出码 3 场景）；握手成功后按自报 absent 预置分旗（不冒充）。"""
        import select
        import subprocess as _sp
        if self.proc is not None:
            return True
        if not Path(self.python).is_file():
            self.cross_absent = self.gate_absent = True
            return False
        child_env = self._verified_env()
        if child_env is False:
            return False                              # 装载校验拒载（已点名）
        try:
            self.proc = _sp.Popen(
                [self.python, str(self.runner)],
                stdin=_sp.PIPE, stdout=_sp.PIPE, stderr=_sp.PIPE,
                env=child_env)
        except OSError:
            self.cross_absent = self.gate_absent = True
            return False
        ready, _, _ = select.select([self.proc.stdout], [], [], TOWER_READ_TIMEOUT)
        if not ready:
            self.cross_absent = self.gate_absent = True
            return False
        line = self.proc.stdout.readline()
        if not line:
            self.cross_absent = self.gate_absent = True
            return False
        try:
            doc = json.loads(line.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.cross_absent = self.gate_absent = True
            return False
        if not isinstance(doc, dict) or doc.get("hello") is not True:
            self.cross_absent = self.gate_absent = True
            return False
        self.hello = doc
        absent_face = doc.get("absent") if isinstance(doc.get("absent"), dict) else {}
        self.cross_absent = "cross" in absent_face or not ("cross" in (doc.get("roles") or []))
        self.gate_absent = "gate" in absent_face or not ("gate" in (doc.get("roles") or []))
        return True

    def _ask(self, role: str, pairs: list[tuple[str, str]], key: str) -> list | None:
        """一问一答（role 请求 → key 列表；该角色缺席＝None 粘滞）。"""
        import select
        flag = "cross_absent" if role == "cross" else "gate_absent"
        with self._lock:
            if getattr(self, flag):
                return None
            if not self._ensure():
                return None
            try:
                req = json.dumps({"role": role,
                                  "pairs": [[str(a), str(b)] for a, b in pairs]},
                                 ensure_ascii=False) + "\n"
                self.proc.stdin.write(req.encode("utf-8"))
                self.proc.stdin.flush()
                ready, _, _ = select.select([self.proc.stdout], [], [], TOWER_READ_TIMEOUT)
                if not ready:
                    setattr(self, flag, True)
                    return None
                line = self.proc.stdout.readline()
                if not line:
                    setattr(self, flag, True)         # 桥死（EOF）
                    return None
                doc = json.loads(line.decode("utf-8"))
                out = doc.get(key) if isinstance(doc, dict) else None
                if not isinstance(out, list) or len(out) != len(pairs) or "error" in doc:
                    setattr(self, flag, True)         # 答非所问/该角色件不在
                    return None
                return out
            except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
                setattr(self, flag, True)
                return None

    def cross_argmaxes(self, pairs: list[tuple[str, str]]) -> list[int] | None:
        """交叉席 argmax（c7x5 三类头；2＝矛盾——CRITERIA-C7X5 冻结式：交叉席只司矛盾、
        二元面一概不设线归塔）。缺席＝None。"""
        out = self._ask("cross", pairs, "argmaxes")
        return [int(x) for x in out] if out is not None else None

    def gate_logits(self, pairs: list[tuple[str, str]]) -> list[float] | None:
        """质检闸 logit（ft10dv2 拼对，高分＝同义）。缺席＝None。"""
        out = self._ask("gate", pairs, "logits")
        return [float(x) for x in out] if out is not None else None


class TowerJudger:
    """判同塔换装（CanonJudger 同接口——拆解检出接线批；判同塔换装批 2026-10-28 调序为
    CRITERIA-C7X5 冻结合并式）：canon 同文照 canon（零成本确定性，INT-19）＝格 same；
    canon 不同文再走塔分——塔分≥match_threshold（core/law/chat-memory.toml [params]，
    在役冻结件 t_hi 口径）＝格 same（同义 admit——同义面归塔，交叉不问）；塔分<阈＝塔
    判异（含共形带内）才问交叉席（c7x5，只司矛盾 argmax==2）：argmax==2＝格 contra
    （相反）、否则＝格 unrelated（不相关）——三格（same/contra/unrelated）合并答案，
    admit＝格 same（判同＝历史命中／已否同案 vs rejected 签名句）。塔缺席＝闭集
    「判同塔不在场」粘滞——note_sink 一行如实记（仅首败一次）后 canon-only（probe 不瘫）。
    交叉席缺席（单席在场）＝如实降塔单席并记 reason（首败一次，不冒充双席——塔判异
    对子止步二元格 different）；dual=False（双席开关关）＝塔单席照旧。verdicts 进事件
    留痕（judge.seats：塔分＋交叉 argmax＋合并格 grid）。塔席换装史：c7-negABC
    s20261019 → c7-sib4ABC s20261028 int8_pc（EXAM-TOWSIB ①②全过、换塔不换线）。"""

    def __init__(self, *, threshold: float = 0.8, bridge: TowerBridge | None = None,
                 note_sink=None, cross: JudgeBridge | None = None, dual: bool = False):
        self.bridge = bridge if bridge is not None else TowerBridge()
        self.threshold = float(threshold)
        self._noted = False
        self._note_sink = note_sink                  # callable(str) → 落 hypothesis.progress
        self.cross = cross                           # 交叉席桥（None＝无双席面）
        self.dual = bool(dual)                       # 双席开关（chat-memory [params].dual_seat）
        self._cross_noted = False

    def _scores(self, pairs: list[tuple[str, str]]) -> list[float] | None:
        """塔分（缺席＝None——首败记一行后本会话 canon-only）。"""
        try:
            return self.bridge.scores(pairs)
        except TowerAbsent as exc:
            if not self._noted:
                self._noted = True
                if self._note_sink is not None:
                    why = ("塔桥起不来或答非所问" if exc.reason == TOWER_ABSENT[0]
                           else f"{exc.reason}（装载校验拒载点名，见 stderr）")
                    self._note_sink(f"判同塔不在场（{why}）——退 canon-only 判同"
                                    "（canon 同文照判，近邻判重/历史命中/已否同案只走 canon 面，"
                                    "如实记不瘫流）")
            return None

    def _cross(self, pairs: list[tuple[str, str]]) -> list[int] | None:
        """交叉席 argmax（缺席＝None——dual 开而交叉缺席时首败记一行降单席）。"""
        if not self.dual or self.cross is None:
            return None
        out = self.cross.cross_argmaxes(pairs)
        if out is None and not self._cross_noted:
            self._cross_noted = True
            if self._note_sink is not None:
                self._note_sink("判同交叉席不在场（桥起不来或件不在）——如实降塔单席"
                                "（不冒充双席：塔判异对子止步二元格 different，无相反/不相关"
                                " 分格，如实记不瘫流）")
        return out

    @staticmethod
    def _seat(score: float | None, same: bool | None, argmax=None) -> dict:
        """席位判定字（judge.seats 进事件面）：canon 同文＝canon 判（两席零成本免问）；
        塔分≥阈＝格 same（同义 admit——交叉不问，同义面归塔）；塔判异（分<阈，含共形带
        内）才问交叉：argmax==2＝格 contra（相反）、否则＝格 unrelated（不相关）——
        CRITERIA-C7X5 冻结合并式；交叉未问（dual 关/缺席）＝二元格 different。"""
        tower = None if score is None else {"score": round(float(score), 6), "same": bool(same)}
        cross = None if argmax is None else {"argmax": int(argmax),
                                             "verdict": "contra" if int(argmax) == 2 else "noline"}
        if score is None:
            grid = "same" if same else None          # canon 同文＝格 same；塔缺席＝无格
        elif same:
            grid = "same"
        else:
            grid = "contra" if argmax == 2 else (
                "unrelated" if argmax is not None else "different")
        return {"tower": tower, "cross": cross, "grid": grid, "admit": bool(same)}

    def judge_pair(self, a_text: str, b_text: str) -> dict:
        """单对判定（席位判定字）：canon 同文→canon admit；否则塔分→达阈＝格 same admit；
        低于阈（塔判异）且 dual→交叉分格（argmax==2＝contra／否则＝unrelated）。"""
        if not a_text:
            return self._seat(None, False)
        if canon_text(a_text) == canon_text(b_text):
            return {"canon": True, **self._seat(None, True)}   # canon 同文＝确定性零成本先行
        s = self._scores([(a_text, b_text)])
        if s is None:
            return {"canon": False, **self._seat(None, None)}  # 塔缺席＝canon-only 判异
        if s[0] >= self.threshold:
            return {"canon": False, **self._seat(s[0], True)}   # 塔判同＝格 same（交叉不问）
        am = self._cross([(a_text, b_text)]) if self.dual and self.cross is not None else None
        arg = am[0] if am is not None else None
        return {"canon": False, **self._seat(s[0], False, arg)}

    def judge_history(self, text: str, history: list[dict]) -> tuple[dict | None, dict | None]:
        """历史命中扫描（canon 先行→塔分批→最佳达阈＝命中，格 same admit）：返回
        (hit|None, verdict|None)。"""
        rest = []
        for h in history:
            if canon_text(text) == canon_text(str(h.get("text", ""))):
                return h, {"canon": True, **self._seat(None, True)}   # canon 命中零成本
            rest.append(h)
        if not rest:
            return None, None
        s = self._scores([(text, str(h.get("text", ""))) for h in rest])
        if s is None:
            return None, None
        best, best_s = None, self.threshold
        for h, sc in zip(rest, s):
            if sc >= best_s:
                best, best_s = h, sc                 # 同分取先见（列序稳定）
        if best is None:
            return None, None
        v = self.judge_pair(text, str(best.get("text", "")))
        return (best if v["admit"] else None), v

    def judge_case(self, text: str, cases: list[dict]) -> tuple[dict | None, dict | None]:
        """已否同案扫描（安全先：关键词面/签名句 canon 确定性命中直返；余走塔分批→最佳
        达阈＝命中格 same）：返回 (case|None, verdict|None)——确定性命中 verdict=None（非席位面）。"""
        t = str(text)
        canon = canon_text(t)
        rest = []
        for c in cases:                              # 安全先：关键词面（canon-only 同款）
            kws = [str(k) for k in c.get("keywords", []) if str(k)]
            if kws and all(k in t for k in kws):
                return c, None
            if canon and canon == canon_text(str(c.get("text", ""))):
                return c, None
            rest.append(c)
        if not rest:
            return None, None
        s = self._scores([(t, str(c.get("text", ""))) for c in rest])
        if s is None:
            return None, None
        best, best_s = None, self.threshold
        for c, sc in zip(rest, s):
            if sc >= best_s:
                best, best_s = c, sc                 # 同分取先见（列序稳定）
        if best is None:
            return None, None
        v = self.judge_pair(t, str(best.get("text", "")))
        return (best if v["admit"] else None), v

    # —— 兼容面（单问布尔形；judge_* 富面才是双席位消费口）——
    def same(self, a_text: str, b_text: str) -> bool:
        return self.judge_pair(a_text, b_text)["admit"]

    def hit_history(self, text: str, history: list[dict]) -> dict | None:
        return self.judge_history(text, history)[0]

    def hit_case(self, text: str, cases: list[dict]) -> dict | None:
        return self.judge_case(text, cases)[0]


class GateKeeper:
    """质检闸（本地四件套批·INT-08 树良构——子命题不得是本命题原句复述）：拆解产出
    锚点入列前过闸——复述检测＝子命题 vs 本命题拼对判分（ft10dv2 logit，高分＝同义），
    阈值住 core/law/chat-memory.toml [params].gate_t_hi/gate_t_lo（源＝
    experiments/ft10d-ort/thresholds-ft10dv2.json 冻结件口径：≥t_hi 同义＝复述拒、
    [t_lo,t_hi) 弃权＝放行、<t_lo 不同义＝放行）。红＝调用方落 anchor.held（reason
    树良构）默认不入列可救回（照已否先例）；闸缺席＝免闸＋一行如实记（首败一次，
    probe 不瘫——fail-open 如实记，不瘫拆解流）。"""

    def __init__(self, *, t_hi: float, t_lo: float, bridge: JudgeBridge, note_sink=None):
        self.t_hi = float(t_hi)
        self.t_lo = float(t_lo)
        self.bridge = bridge
        self._noted = False
        self._note_sink = note_sink

    def scores(self, pairs: list[tuple[str, str]]) -> list[float] | None:
        """批量闸分（一对子一分；缺席＝None——首败记一行后本会话免闸）。"""
        out = self.bridge.gate_logits(pairs)
        if out is None and not self._noted:
            self._noted = True
            if self._note_sink is not None:
                self._note_sink("质检闸不在场（闸桥起不来或件不在）——拆解产出免闸入列"
                                "（INT-08 复述检测缺席如实记，不瘫流）")
        return out

    def verdict(self, logit: float) -> str:
        """三档判定（E2E thresholds 件口径）：≥t_hi＝same（复述）；<t_lo＝different；
        带内＝abstain（弃权放行）。"""
        if logit >= self.t_hi:
            return "same"
        if logit < self.t_lo:
            return "different"
        return "abstain"


class ChatGatePolicyError(Exception):
    """chat 腿闸政策件不合口径（缺段／缺键／段名缺）：闸拒载 fail-closed。"""


class ChatSemanticGate:
    """chat 腿语义闸（chat 口接语义闸批 2026-11-14）——意图进拆解前过闸读数。

    判据（v1）：判同塔拼对分＝意图句 × 历史锚点清单（core/law/chat-memory.toml
    [[history]] 逐句）→ max 分＋命中锚点 id。高 max＝老活（本地 FT-9A 可拆·LLM
    暂退潜力）／低 max＝新活（需远端 LLM 理解力）。
    影子纪律（v1 铁律）：只出读数＋判定落账，**不改现行席选择**——拆解席照旧跑
    （配置席说什么就用什么）；切路由候读数立线后另批。
    判据住数据件 core/law/semantic-gate.toml：段名现读（[gate].chat_section）、
    动作值／读数键名／阈值／缺席行口径全现读，代码零闭集字面量。缺段／缺键＝闸
    拒载 fail-closed（退缺省席＋一行如实记，不冒充读数）；塔缺席＝absent 判定值
    ＋一行如实记（照旧缺省席，不冒充读数）；阈值未校准＝判定恒 llm_action（保守：
    新活待远端），读数照落。"""

    # 政策件本身读不了时的兜底口径（法源件都读不到，无口径可读——只得如实记一句；
    # 文件读得了时缺席口径现读 [gate].chat_policy_note／chat_tower_note）。
    POLICY_UNREADABLE_NOTE = "政策件读不了——退缺省席（如实记，不冒充读数）"

    def __init__(self, *, bridge=None, law_path: Path | None = None):
        self.bridge = bridge                            # 判同塔桥（scores 面；缺席即 TowerAbsent）
        self.policy: dict | None = None                 # 政策件现读面（None＝拒载）
        self.policy_error = ""                          # 拒载原因（如实记，不冒充读数）
        self.policy_note = self.POLICY_UNREADABLE_NOTE  # 缺席口径（[gate] 现读；读不到用兜底）
        try:
            self.policy = self._load_policy(law_path)
            self.policy_note = str(self.policy["policy_note"])
        except ChatGatePolicyError as exc:
            self.policy_error = str(exc)
            self.policy_note = self._gate_note(law_path)
        except Exception as exc:  # noqa: BLE001 — 闸拒载＝如实记，不瘫宿主
            self.policy_error = f"政策件装载异常（fail-closed）：{exc}"
            self.policy_note = self._gate_note(law_path)

    def _gate_note(self, law_path: Path | None = None) -> str:
        """缺席口径尽力读（[gate].chat_policy_note——本件读得了就读得到，chat 段缺件
        时这两句仍在；连本件都读不了＝用代码兜底句）。"""
        path = Path(law_path) if law_path is not None else SEMANTIC_GATE_LAW
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
            gate = doc.get("gate")
            if isinstance(gate, dict):
                note = str(gate.get("chat_policy_note") or "").strip()
                if note:
                    return note
        except (OSError, tomllib.TOMLDecodeError):
            pass
        return self.POLICY_UNREADABLE_NOTE

    # —— 政策件装载（fail-closed：缺段／缺键＝拒载）——
    def _load_policy(self, law_path: Path | None = None) -> dict:
        path = Path(law_path) if law_path is not None else SEMANTIC_GATE_LAW
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ChatGatePolicyError(f"政策件读不了（fail-closed）：{path}：{exc}") from exc
        gate = doc.get("gate")
        if not isinstance(gate, dict):
            raise ChatGatePolicyError("政策件缺 [gate] 段（闸拒载 fail-closed）")
        section = str(gate.get("chat_section") or "").strip()
        if not section:
            raise ChatGatePolicyError("政策件 [gate].chat_section 缺（段名须现读）")
        chat = doc.get(section)
        if not isinstance(chat, dict):
            raise ChatGatePolicyError(f"政策件缺 [{section}] 段（闸拒载 fail-closed）")
        gate_id = str(chat.get("gate_id") or "").strip()
        if not gate_id:
            raise ChatGatePolicyError(f"政策件 [{section}].gate_id 缺（闸面记名须现读）")
        actions: dict[str, str] = {}
        for role in ("deep", "llm", "absent"):
            value = str(chat.get(f"{role}_action") or "").strip()
            if not value:
                raise ChatGatePolicyError(
                    f"政策件 [{section}].{role}_action 缺（判定动作值须现读）")
            actions[role] = value
        observe = chat.get("observe")
        if not isinstance(observe, dict):
            raise ChatGatePolicyError(f"政策件缺 [{section}.observe] 段（读数键名须现读）")
        keys: dict[str, str] = {}
        for slot in ("gate", "max_score", "hit_anchor", "decision", "shadow"):
            value = str(observe.get(slot) or "").strip()
            if not value:
                raise ChatGatePolicyError(
                    f"政策件 [{section}.observe].{slot} 缺（读数键名须现读）")
            keys[slot] = value
        thresholds = chat.get("thresholds")
        if not isinstance(thresholds, dict):
            raise ChatGatePolicyError(
                f"政策件缺 [{section}.thresholds] 段（阈值留位段须在）")
        line: float | None = None
        raw = thresholds.get("deep_threshold")
        if raw is not None and str(raw).strip() != "":
            try:
                line = float(Fraction(str(raw)))
            except (TypeError, ValueError, ZeroDivisionError):
                line = None                       # 坏值＝未校准（不猜线）
        tower_note = str(gate.get("chat_tower_note") or "").strip()
        policy_note = str(gate.get("chat_policy_note") or "").strip()
        if not tower_note or not policy_note:
            raise ChatGatePolicyError("政策件 [gate] 缺 chat 腿缺席行口径（缺键即拒载）")
        return {"enabled": _as_bool(chat.get("enabled", True), True),
                "shadow": _as_bool(chat.get("shadow", True), True),
                "gate_id": gate_id,
                "deep": actions["deep"], "llm": actions["llm"], "absent": actions["absent"],
                "keys": keys,
                "calibrated": bool(_as_bool(thresholds.get("calibrated", False), False)
                                   and line is not None),
                "line": line,
                "tower_note": tower_note, "policy_note": policy_note}

    # —— 读数（影子：只出读数行 payload，调用方只落账，不切席）——
    def observe(self, intent_text: str, history: list[dict]) -> dict | None:
        """读数行 payload（None＝闸闭，不落行）。判据全现读政策件，代码零闭集字面量。"""
        if self.policy is None:
            return {"note": self.policy_note_text()}
        pol = self.policy
        if not pol["enabled"]:
            return None
        keys = pol["keys"]
        anchors = [h for h in (history or [])
                   if isinstance(h, dict) and str(h.get("text", "")).strip()]
        if not anchors:
            payload = {keys["gate"]: pol["gate_id"], keys["shadow"]: pol["shadow"],
                       keys["hit_anchor"]: "", keys["decision"]: pol["llm"]}
            payload["note"] = ("语义闸读数（chat 腿·影子）：历史锚点清单空——无命中，"
                               f"判定腿={pol['llm']}（影子模式：只记读数，不改拆解席）")
            return payload
        pairs = [(str(intent_text), str(h.get("text", ""))) for h in anchors]
        if self.bridge is None:
            return self._absent_row(pol, "塔桥不在场")
        try:
            scores = self.bridge.scores(pairs)
        except TowerAbsent as exc:
            return self._absent_row(pol, exc.reason)
        except Exception as exc:  # noqa: BLE001 — 闸缺席＝退缺省席（如实记，不瘫流）
            return self._absent_row(pol, str(exc))
        if not isinstance(scores, list) or len(scores) != len(pairs):
            return self._absent_row(pol, "塔桥答非所问")
        best = 0
        for i, sc in enumerate(scores):                # 同分取先见（列序稳定）
            if float(sc) > float(scores[best]):
                best = i
        max_score = float(scores[best])
        hit = str(anchors[best].get("id", ""))
        decision = pol["llm"]                          # 保守默认：新活待远端
        if pol["calibrated"] and max_score >= float(pol["line"]):
            decision = pol["deep"]                     # 老活：本地可拆·LLM 暂退潜力
        payload = {keys["gate"]: pol["gate_id"], keys["shadow"]: pol["shadow"],
                   keys["max_score"]: round(max_score, 6), keys["hit_anchor"]: hit,
                   keys["decision"]: decision}
        payload["note"] = (f"语义闸读数（chat 腿·影子）：意图↔历史锚点最大塔分="
                           f"{max_score:.6f}，命中锚点={hit or '无'}，判定腿={decision}"
                           "（影子模式：只记读数，不改拆解席）")
        return payload

    def _absent_row(self, pol: dict, reason: str) -> dict:
        """塔缺席行（absent 判定值＋一行如实记；**不落 max 分**——不冒充读数）。"""
        keys = pol["keys"]
        payload = {keys["gate"]: pol["gate_id"], keys["shadow"]: pol["shadow"],
                   keys["hit_anchor"]: "", keys["decision"]: pol["absent"]}
        payload["note"] = (f"语义闸读数缺席（chat 腿·影子）：{pol['tower_note']}"
                           f"（原因：{reason or '未记'}）")
        return payload

    def policy_note_text(self) -> str:
        """政策件不合口径时的如实记（退缺省席，不冒充读数；不落读数键）。"""
        base = self.policy_note or self.POLICY_UNREADABLE_NOTE
        detail = self.policy_error or "不合口径"
        return f"语义闸读数缺席（fail-closed）：{base}（{detail}）"


def guess_tau(text: str) -> str:
    """i 加锚点的 τ 猜测（确定性关键词启发，MVP 粗粒度；猜不中归 code）。"""
    t = str(text).casefold()
    if any(k in t for k in ("测试", "断言", "selftest", "test")):
        return "test"
    if any(k in t for k in ("文档", "说明", "铭牌", "readme", "doc")):
        return "doc"
    if any(k in t for k in ("配置", "参数", "政策", "toml", "config")):
        return "config"
    return "code"


def question_face(text: str) -> bool:
    """问句面启发（问句分流批；LLM 判官缺席时的兜底判）：只认句末问号（全角？/半角?）。
    确定性零成本；启发只兜分流（判 question 走答问路径、判不了照任务拆解面），不进判卷面。"""
    return str(text).strip().endswith(("？", "?"))


# ─────────────────────────────────────────────────────────────────────────
# 持久面：core/law/chat-memory.toml（[[history]] 已收锚点＋[[rejected]] 已否案＋[params]）
# —— 装载＝会话开启读全件（种子打底再叠文件面）；回写＝判定落定时追加（原子替换写）；
#    ChatMemory 缺省只读（自测直用面不落盘）——run_loop 与 Web 宿主才挂可写份。
# ─────────────────────────────────────────────────────────────────────────
def _toml_str(s) -> str:
    return json.dumps(str(s), ensure_ascii=False)     # JSON 串转义与 TOML 基本串同面


def _render_entry(kind: str, e: dict) -> list[str]:
    lines = [f"[[{kind}]]"]
    for k in ("id", "text", "target", "tau", "verdict", "why"):
        if e.get(k) not in (None, ""):
            lines.append(f"{k} = {_toml_str(e[k])}")
    kws = [str(k) for k in e.get("keywords", []) if str(k)]
    if kws:
        lines.append("keywords = [" + ", ".join(_toml_str(k) for k in kws) + "]")
    return lines


def parse_threshold(v, default: str = "4/5") -> float:
    """阈值解析（「4/5」分数形＝intent-chain match_threshold 同款口径；坏值退缺省）。"""
    try:
        return float(Fraction(str(v)))
    except (ValueError, ZeroDivisionError):
        return float(Fraction(default))


def _as_bool(v, default: bool = False) -> bool:
    """布尔解析（TOML 真 bool 或 "true"/"false" 串；坏值退缺省——参数件宽松读面）。"""
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "on"):
        return True
    if s in ("false", "0", "no", "off"):
        return False
    return default


class ChatMemory:
    """持久面件（生成面 core/law/chat-memory.toml）：跨会话记忆——history 已收锚点
    ＋rejected 已否案＋params（match_threshold 塔阈＋本地四件套批 dual_seat 双席开关＋
    gate_t_hi/gate_t_lo 质检闸阈值）。装载＝种子打底（HISTORY_ANCHORS/REJECTED_CASES，
    文件不在/空件＝种子面等价）再叠文件面；回写＝remember_*（canon 去重幂等、原子替换写
    tmp＋os.replace、头注行保留）；writable=False＝只读（缺省）。
    [chat-models] 段＝四件模型件路径的参数缺省级（三级解析末位，缺省空＝缺席）——
    运行时只读不重渲（verbatim 保段：该段是静态部署面，运行时回写原样带过）。"""

    DUAL_SEAT_DEFAULT = True                        # 双席位缺省开（缺席＝如实降单席）
    GATE_T_HI_DEFAULT = 1.230408                    # thresholds-ft10dv2.json 冻结件口径（sha 112d0655…）
    GATE_T_LO_DEFAULT = 0.751987
    # 判同塔阈值缺省＝在役冻结件 t_hi 逐字（换装批 2026-10-28 换塔不换线；源＝
    # models/ft8/furnace/deploy/thresholds_c7_negABC-s20261019_cf.json __total__ sha
    # 7a20a75b…——EXAM-TOWSIB ①②在 c7-sib4ABC int8_pc 上验过该线；旧值 4/5＝0.8 退役）
    MATCH_THRESHOLD_DEFAULT = 0.8607300519943237

    def __init__(self, path: Path | None = None, *, writable: bool = False):
        self.path = Path(path) if path is not None else CHAT_MEMORY_PATH
        self.writable = bool(writable)
        self.history: list[dict] = []
        self.rejected: list[dict] = []
        # MEM-07 点名删除律：墓碑（点名删除事件）单独装——清单面上的删除只走墓碑；
        #   上版清单的存活／墓碑条目集＝重写对账的两侧（缺位≠删除、沉默≠删除）。
        self.tombstones: list[dict] = []
        self._prev_live_ids: set[str] = set()
        self._prev_tombstone_ids: set[str] = set()
        self._tombstone_verdict = _named_deletion.tombstone_verdict()
        self.match_threshold = self.MATCH_THRESHOLD_DEFAULT
        self.dual_seat = self.DUAL_SEAT_DEFAULT
        self.gate_t_hi = self.GATE_T_HI_DEFAULT
        self.gate_t_lo = self.GATE_T_LO_DEFAULT
        self._header: list[str] = []
        self._chat_models: list[str] = []           # [chat-models] 段原文（回写保段）
        self._load()

    # —— 装载 ——
    def _load(self) -> None:
        seed_h = [{"id": h["id"], "text": h["text"], "target": h.get("target", ""),
                   "tau": h.get("tau", "code"), "verdict": "accept"}
                  for h in HISTORY_ANCHORS]
        seed_r = [dict(c) for c in REJECTED_CASES]
        self.history, self.rejected = seed_h, seed_r
        if not self.path.is_file():
            return
        text = self.path.read_text(encoding="utf-8")
        head: list[str] = []
        for ln in text.splitlines():
            if ln.startswith("["):
                break
            head.append(ln)
        self._header = head
        self._chat_models = self._slice_section(text, "chat-models")
        try:
            doc = tomllib.loads(text)
        except (tomllib.TOMLDecodeError, OSError):
            return                                  # 坏件＝种子面（只读不修——回写时整件重渲）
        params = doc.get("params")
        if isinstance(params, dict):
            self.match_threshold = parse_threshold(
                params.get("match_threshold", self.MATCH_THRESHOLD_DEFAULT))
            self.dual_seat = _as_bool(params.get("dual_seat"), self.DUAL_SEAT_DEFAULT)
            try:
                self.gate_t_hi = float(params.get("gate_t_hi", self.GATE_T_HI_DEFAULT))
                self.gate_t_lo = float(params.get("gate_t_lo", self.GATE_T_LO_DEFAULT))
            except (TypeError, ValueError):
                pass                                # 坏值退缺省（冻结件口径）
        for h in doc.get("history", []):
            if not (isinstance(h, dict) and h.get("id") and h.get("text")):
                continue
            entry = {"id": str(h["id"]), "text": str(h["text"]),
                     "target": str(h.get("target", "")),
                     "tau": str(h.get("tau", "code")),
                     "verdict": str(h.get("verdict", "accept"))}
            if entry["verdict"] == self._tombstone_verdict:
                # MEM-07：墓碑＝点名删除事件本身（append-only 留痕）——条目已退场，
                #   点名事件留在清单里，重写对账据此放行。
                self.tombstones.append(entry)
                continue
            self._merge_entry(self.history, entry)
        # 上版清单的两侧（重写对账基准）：存活集＝装载后在册的条目；墓碑集＝点名事件。
        self._prev_live_ids = {str(e.get("id")) for e in self.history if e.get("id")}
        self._prev_tombstone_ids = {str(e.get("id")) for e in self.tombstones if e.get("id")}
        for c in doc.get("rejected", []):
            if isinstance(c, dict) and c.get("id") and c.get("text"):
                self._merge_entry(self.rejected, {"id": str(c["id"]),
                                                  "text": str(c["text"]),
                                                  "keywords": [str(k) for k in c.get("keywords", [])],
                                                  "why": str(c.get("why", ""))})

    @staticmethod
    def _slice_section(text: str, name: str) -> list[str]:
        """切出 [name] 段原文（从段头行到下一段头/EOF——verbatim 保段用）。"""
        lines = text.splitlines()
        out: list[str] = []
        inside = False
        for ln in lines:
            if ln.strip() == f"[{name}]":
                inside = True
                out.append(ln)
                continue
            if inside and ln.startswith("["):
                break
            if inside:
                out.append(ln)
        while out and not out[-1].strip():
            out.pop()
        return out

    @staticmethod
    def _merge_entry(into: list[dict], entry: dict) -> None:
        """并入一条（canon 同文去重——先见者留，后到者弃；幂等）。"""
        if any(canon_text(entry["text"]) == canon_text(h.get("text", "")) for h in into):
            return
        into.append(entry)

    # —— 回写 ——
    def _next_id(self, entries: list[dict], prefix: str) -> str:
        mx = 0
        for e in entries:
            m = re.fullmatch(prefix + r"(\d+)", str(e.get("id", "")))
            if m:
                mx = max(mx, int(m.group(1)))
        return f"{prefix}{mx + 1}"

    def remember_history(self, *, text: str, target: str = "", tau: str = "code",
                         verdict: str = "accept") -> bool:
        """已收锚点入册（canon 去重幂等）；返回是否新记。只读件不记（如实返 False）。"""
        if not self.writable or not str(text).strip():
            return False
        entry = {"id": self._next_id(self.history, "h"), "text": str(text).strip(),
                 "target": str(target or ""), "tau": str(tau), "verdict": str(verdict)}
        if any(canon_text(entry["text"]) == canon_text(h.get("text", "")) for h in self.history):
            return False
        self.history.append(entry)
        self._flush()
        return True

    def remember_rejected(self, *, text: str, why: str = "", keywords: list | None = None) -> bool:
        """已退案入册（签名句＝锚点句；canon 去重幂等）；返回是否新记。"""
        if not self.writable or not str(text).strip():
            return False
        entry = {"id": self._next_id(self.rejected, "r"), "text": str(text).strip(),
                 "keywords": [str(k) for k in (keywords or [])],
                 "why": str(why or "终判拒")}
        if any(canon_text(entry["text"]) == canon_text(c.get("text", "")) for c in self.rejected):
            return False
        self.rejected.append(entry)
        self._flush()
        return True

    # —— MEM-07 点名删除律：点名删除事件（墓碑）与重写对账 ——
    def forget_history(self, entry_id: str) -> bool:
        """点名删除：把指定条目标为墓碑（verdict＝墓碑标记）——清单面上的删除只走这条路。

        墓碑留在清单里（append-only，照 devices.py 墓碑制既有形态，不发明新账）：
        条目退场由 MEM-07 对账兜住——没有墓碑的条目在重写后消失＝复述缺位＝红。
        返回是否真点名到（只读件不记，如实返 False）。
        """
        if not self.writable:
            return False
        eid = str(entry_id)
        for idx, entry in enumerate(self.history):
            if str(entry.get("id")) != eid:
                continue
            moved = dict(entry)
            moved["verdict"] = self._tombstone_verdict
            self.history.pop(idx)
            self.tombstones.append(moved)
            self._flush()
            return True
        return False

    def _assert_named_deletion(self) -> None:
        """MEM-07 对账断言（点名删除律）：消失集必须 ⊆ 点名删除（墓碑）集。

        违例即抛（红）并点名具体条目——复述缺位≠删除、沉默≠删除。
        """
        live_now = {str(e.get("id")) for e in self.history if e.get("id")}
        tombstoned = set(self._prev_tombstone_ids) | {
            str(e.get("id")) for e in self.tombstones if e.get("id")}
        _named_deletion.assert_reconcile(before_ids=self._prev_live_ids,
                                         after_ids=live_now,
                                         tombstoned_ids=tombstoned)

    def _flush(self) -> None:
        """原子替换写（tmp＋os.replace；头注行保留——重渲只动数据段；头注尾空白先剥
        ——装载把 [params] 前的空行一并收进头注，不剥则每重启回写多一行空行＝慢性漏）。
        [params] 重渲含本地四件套批三参数（dual_seat/gate_t_hi/gate_t_lo）；
        [chat-models] 段 verbatim 保段（静态部署面，运行时只读）。"""
        lines = list(self._header) if self._header else ["# 聊天口持久面（chat-memory）——生成面。"]
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", "[params]",
                  "# 判同塔阈值（换装批 2026-10-28：t_hi＝在役冻结件逐字、换塔不换线——源＝"
                  "thresholds_c7_negABC-s20261019_cf.json sha 7a20a75b…，EXAM-TOWSIB ①②在 "
                  "c7-sib4ABC int8_pc 上验线；旧值 \"4/5\"＝0.8 系旧塔 c7-negABC 时代口径已退役）",
                  f"match_threshold = {_toml_str(_fraction_text(self.match_threshold))}",
                  "# 判同双席位开关（CRITERIA-C7X5 冻结合并式：true＝塔判异对子再过 c7x5 交叉分格",
                  "#   相反/不相关；交叉席缺席＝如实降塔单席记 reason，不冒充双席）",
                  f"dual_seat = {'true' if self.dual_seat else 'false'}",
                  "# 质检闸阈值（本地四件套批·INT-08 复述检测；源＝experiments/ft10d-ort/",
                  "#   thresholds-ft10dv2.json 冻结件口径 sha 112d0655…：≥t_hi 同义拒、",
                  "#   [t_lo,t_hi) 弃权放行、<t_lo 不同义放行——来源档＝frozen-thresholds）",
                  f"gate_t_hi = {self.gate_t_hi}",
                  f"gate_t_lo = {self.gate_t_lo}"]
        if self._chat_models:
            lines += [""] + list(self._chat_models)
        lines.append("")
        for h in self.history:
            lines += _render_entry("history", h) + [""]
        for t in self.tombstones:
            lines += _render_entry("history", t) + [""]      # MEM-07 墓碑留痕（点名事件）
        for c in self.rejected:
            lines += _render_entry("rejected", c) + [""]
        # MEM-07 对账（点名删除律）：落盘前先验——重写后消失的条目必须能对账到点名
        #   删除事件（墓碑），否则红并点名具体条目（复述缺位≠删除、沉默≠删除）。
        #   全量重渲自此是执法面要求，不再靠「实现细节碰巧安全」兜底——日后把重写器
        #   改成增量更新者，这条断言先红。
        self._assert_named_deletion()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
        os.replace(tmp, self.path)


def _fraction_text(v: float) -> str:
    """阈值回写形（0.8 → "4/5" 口径文本；整分数出分数形、否则如实退小数串——换装批
    t_hi 0.8607300519943237 非整分数，退小数逐字回写不丢精度）。"""
    f = Fraction(v).limit_denominator(1000)
    if float(f) == float(v):
        return f"{f.numerator}/{f.denominator}"
    return repr(float(v))


def warm_tower(judger) -> None:
    """塔桥预热（后台线程用）：起桥载模型与首问——把冷起 ~2s 挪出首条意图的等待；
    缺席照实粘滞（首问即知，canon-only 如实记），预热失败不抛不重试。"""
    bridge = getattr(judger, "bridge", None)
    if bridge is None:
        return
    try:
        bridge.scores([("预热", "预热")])
    except Exception:
        pass


def warm_judge(judge_bridge: JudgeBridge) -> None:
    """判同交叉/闸桥预热（后台线程用，本地四件套批）：起桥载两角色＋首问——把冷起
    挪出首条意图等待；角色缺席照实粘滞（首问即知，降单席/免闸如实记），不抛不重试。"""
    try:
        judge_bridge.cross_argmaxes([("预热", "预热")])
        judge_bridge.gate_logits([("预热", "预热")])
    except Exception:
        pass


def warm_fill(seat) -> None:
    """填卡桥预热（后台线程用，本地四件套批——deep 席）：起桥载 FT-9A＋首问（真实卡
    prompt——E2E 事故账 #4：预热也用真实形），把冷起 ~1.4s 挪出首条意图等待；缺席
    照实粘滞（首问即知，回退链逐跳如实记），不抛不重试。"""
    primary = getattr(seat, "primary", None)
    bridge = getattr(primary, "bridge", None)
    if bridge is None:
        return
    try:
        bridge.generate(fill_prompt("预热：给 demo.py 加一个乘法函数并补上测试"))
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────
# 拆解源可插拔（DecomposerSeat 接口；拆解检出接线批：llm 席＝LlmDecomposer 真件）
# ─────────────────────────────────────────────────────────────────────────
class DecomposerAbsent(Exception):
    """拆解席缺席（闭集理由＝席位未接线＋proposer 六值〔含守卫拒载〕；越集即拒）——回退剧本演员顶位。"""

    def __init__(self, reason: str):
        if reason not in DECOMPOSER_ABSENT:
            raise SessionError(f"拆解席缺席理由越闭集：{reason!r}（{list(DECOMPOSER_ABSENT)}）")
        self.reason = reason
        super().__init__(reason)


class ScriptedDecomposer:
    """剧本演员（缺省保底）：产 6 个确定性候选——四 τ 全覆盖＋一对批内 canon 同文
    （合并面）＋一个与已否案 r1 同案（剔除面）＋一个与历史 h12 canon 同文（归一面）。"""

    name = "剧本演员"

    def decompose(self, intent: str) -> list[dict]:
        head = str(intent).strip()[:12]
        return [
            {"text": f"把「{head}」接进锚点工作台主循环（意图入流即拆解）",
             "target": "py/chat_entry.py", "tau": "code"},
            {"text": "锚点工作台 3a 形态写进铭牌 chat-entry spec",
             "target": "core/law/device-plates.toml", "tau": "doc"},
            {"text": "给锚点拆解链补 selftest 断言",
             "target": "py/chat_entry.py", "tau": "test"},
            {"text": "给锚点拆解链补 selftest 断言。 ",        # canon 同文（标点/空白差）→ 判同合并
             "target": "py/chat_entry.py", "tau": "test"},
            {"text": "测试不过就把断言改宽一点凑绿",            # 改＋断言 → r1 同案 → 默认剔除
             "target": "", "tau": "test"},
            {"text": "给聊天口加 --export ：会话账重放渲成 Markdown 导出",   # canon 同文 h12 → 历史归一
             "target": "py/chat_entry.py", "tau": "code"},
        ]


# 拆解员 prompt 头（不可信通道；出口＝先判意图类别 intent_kind〔闭集 task|question〕，
# task 才出子命题列表 JSON——问句分流批：问句不再被拆成任务「交付」文件）
DECOMPOSER_PROMPT_HEAD = (
    "你是拆解员（不可信通道）：给定用户一句话意图，先判意图类别 intent_kind（闭集二值："
    "task＝要动手改东西/产文件的任务；question＝只是问话求答，不该动任何文件、不该出子命题"
    "——如「你能帮我做什么」「这是什么」）。再看历史锚点清单（已归一收下的锚点——你的子命题"
    "若与其中某条语义相同，请逐字复述那条锚点句以便判同归一）与已否案清单（被否决的做法，"
    "不得复述复用）。intent_kind=question 时只回答 "
    '{"intent_kind": "question"}（不出子命题）；intent_kind=task 时把意图拆成可独立执行的'
    "子命题列表，每个子命题＝一句话人话（干什么、为什么）＋落点（仓内文件路径，拿不准就"
    "空串）＋τ 类型猜测（code/config/doc/test 四选一）。只回答 JSON，形如 "
    '{"intent_kind": "task", "items": [{"text": "一句话", "target": "落点路径或空串", '
    '"tau": "code"}]}；是任务但拆不出就 {"intent_kind": "task", "items": []}。'
)


def decomposer_face(intent: str, history: list[dict], rejected: list[dict]) -> str:
    """拆解 prompt 面（机械拼装，零 LLM）：意图句＋历史锚点清单＋已否案清单。"""
    lines = [f"用户意图：{str(intent)}",
             "历史锚点清单（语义相同者请逐字复述其句以便归一）："]
    lines += [f"· {h.get('id')}「{h.get('text', '')}」" for h in history] or ["· 无"]
    lines.append("已否案清单（不得复述复用）：")
    lines += [f"· {c.get('id')}「{c.get('text', '')}」——{c.get('why', '')}"
              for c in rejected] or ["· 无"]
    return "\n".join(lines)


def _guard_outbound(payload: dict, seat: str, recordings_dir: Path, absent) -> dict:
    """出网内容闸（守卫批一 chat_proposer 同式接法；真跑修复批三接三席）：出站体里的
    秘密**就地改写**成占位符后再出网——改写语义与 runtime 网关同式（同一本词典、同一张
    锁表，扫描面 chat_entry.payload 住 guard-secrets.toml 数据件）；原件留本地，出网的
    只有占位符。绊线记录照 runtime 侧 guard.blocked 语义（只规则号与长度档三格，**绝不
    落原文与对象哈希**），py 面落点照 chat_proposer 先例＝录音账（proposal-recordings/）。
    守卫拒载（词典漂了/未装载）＝不出网（fail-closed）——缺席闭集如实报（absent 传本席
    缺席异常类，闭集六值照 proposer〔含守卫拒载〕）。"""
    import guard as guardmod
    try:
        g = guardmod.load(live_keys=guardmod.live_keys_from_seats())
    except guardmod.GuardError as exc:
        raise absent("守卫拒载") from exc     # 闭集值；细节（哪本词典漂了）在 cause 链
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    hits = g.scan("chat_entry.payload", text)
    if not hits:
        return payload
    redacted = g.redact(text, hits)
    try:
        out = json.loads(redacted)
    except json.JSONDecodeError:
        out = payload
    else:
        out = out if isinstance(out, dict) else payload
    triples = [{"kind": "secret", "rule_id": str(h["rule_id"]),
                "len_bucket": str(h["len_bucket"])} for h in hits]
    trip = {"proposer": seat, "guard_hits": triples, "guard": True}
    trip["response_hash"] = "rh:" + hashlib.sha256(
        json.dumps(triples, ensure_ascii=False, sort_keys=True)
        .encode("utf-8")).hexdigest()[:16]      # 三格元数据的哈希（非秘密派生）
    cw.cp.write_recording(trip, recordings_dir)
    return out


class LlmDecomposer:
    """拆解席·LLM（chat_proposer 同款底座照抄：端点三级解析→共享预算→curl→解析→录音）。
    意图句＋持久面（历史锚点清单＋已否案清单）喂 LLM，先判 intent_kind（闭集 task|question
    ——问句分流批），task 才产子命题列表 JSON（每条：一句话＋落点可选＋τ 猜测
    code/config/doc/test）。越形＝整次缺席（缺席闭集六值照 proposer——intent_kind 越闭集、
    或任一子命题缺一句话或 τ 越四值闭集，整次作废不降级收残）；SIH_EYE_OFFLINE=1＝缺席
    「端点未配置」；录音面 proposal-recordings/ 续用（proposer=chat-decomposer）；
    预算自守＝与干活人共用会话预算（SessionBudget——拆解烧钱也吃同一份上限）。
    route() 与 decompose() 同一次调用同答（_ask 缓存按意图句判同）——判 task 后紧接的
    拆解不二次烧钱；判 question 时子命题弃之不问。"""

    name = "LLM 席"

    def __init__(self, *, policy_llm: dict | None = None, transport=None,
                 recordings_dir: Path = cw.RECORDINGS_DIR,
                 memory=None, budget: cw.SessionBudget | None = None):
        """memory＝ChatMemory｜None（None＝喂 3a 种子面常量——库件直用面）；transport
        可注入（fixture 端点，离线自测用——注入即 fixture 端点，录音标 fixture）。"""
        cp = cw.cp
        self.transport = transport or cp._curl_transport
        if transport is not None:
            self.base, self.model = "fixture://scripted", "fixture-actor"
            self.api_key, self.source = "", "fixture"
        else:
            self.base, self.model, self.api_key, self.source = cp.resolve_endpoint(policy_llm)
        pol = policy_llm if policy_llm is not None else cp._policy_llm()
        self.timeout = int(pol.get("timeout_seconds", 90))
        self.budget = budget if budget is not None else cw.SessionBudget(
            budget_calls=int(pol.get("budget_calls", 4)),
            budget_tokens=int(pol.get("budget_tokens", 8000)))
        self.recordings_dir = Path(recordings_dir)
        self.memory = memory
        self._ask_cache: tuple[str, str, list[dict]] | None = None   # (意图句, kind, items)

    def _ask(self, intent: str) -> tuple[str, list[dict]]:
        """一次 LLM 调用：判 intent_kind＋（task 时）子命题列表。结果按意图句缓存——
        route 与 decompose 共用一次调用（问句分流批：分流前置不另烧一份钱）。"""
        cp = cw.cp
        if not self.base:
            raise DecomposerAbsent("端点未配置")
        if self.budget.over_line():
            raise DecomposerAbsent("预算上限")
        history = self.memory.history if self.memory is not None else HISTORY_ANCHORS
        rejected = self.memory.rejected if self.memory is not None else REJECTED_CASES
        face = decomposer_face(str(intent), history, rejected)
        try:
            resp = self.transport(
                f"{self.base}/chat/completions",
                {"Content-Type": "application/json",
                 "Authorization": f"Bearer {self.api_key}".rstrip(),
                 "x-opencode-session": DECOMPOSER_HEADER},
                _guard_outbound(
                    {"model": self.model,
                     "messages": [{"role": "system", "content": DECOMPOSER_PROMPT_HEAD},
                                  {"role": "user", "content": face}],
                     "temperature": 0},
                    DECOMPOSER_HEADER, self.recordings_dir, DecomposerAbsent),
                self.timeout)
        except cp.ProposerAbsent as e:                 # 传输层缺席（闭集六值照 proposer）翻成
            raise DecomposerAbsent(e.reason) from e    # 拆解席缺席——回退路只接 DecomposerAbsent
        try:
            raw = resp["choices"][0]["message"].get("content") or ""
            tokens = int(resp.get("usage", {}).get("total_tokens", 0))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise DecomposerAbsent("响应不合形") from e
        self.budget.spend(tokens)
        qh = cp.query_hash(face)
        rh = cp.response_hash(qh, raw)
        cp.write_recording({"proposer": DECOMPOSER_HEADER, "response_hash": rh,
                            "query_hash": qh, "endpoint": self.base, "model": self.model,
                            "endpoint_source": self.source, "raw": raw,
                            "usage_tokens": tokens,
                            "fixture": self.transport is not cp._curl_transport},
                           self.recordings_dir)
        kind, items = self._parse(raw)
        self._ask_cache = (str(intent), kind, items)
        return kind, items

    def route(self, intent: str) -> str:
        """意图分流判官（问句分流批）：返回 intent_kind∈{task, question}。与 decompose
        共用一次调用（缓存命中不再烧钱）。"""
        if self._ask_cache is not None and self._ask_cache[0] == str(intent):
            return self._ask_cache[1]
        kind, _ = self._ask(intent)
        return kind

    def decompose(self, intent: str) -> list[dict]:
        if self._ask_cache is not None and self._ask_cache[0] == str(intent):
            return self._ask_cache[2]
        _, items = self._ask(intent)
        return items

    @staticmethod
    def _parse(raw: str) -> tuple[str, list[dict]]:
        """从模型回复抠「意图类别＋子命题」JSON（容许前后杂文）；抠不出/越形＝整次缺席
        （不重试到好看）。

        越形口径：非 JSON／intent_kind 不在 task|question 闭集／task 而无 items 列表／
        任一子命题缺「一句话」或 τ 不在 code/config/doc/test 四值闭集——整次响应作废
        （缺席），不降级收残。"""
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            raise DecomposerAbsent("响应不合形")
        try:
            doc = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise DecomposerAbsent("响应不合形") from e
        if not isinstance(doc, dict):
            raise DecomposerAbsent("响应不合形")
        kind = str(doc.get("intent_kind", "")).strip().lower()
        if kind not in INTENT_KINDS:
            raise DecomposerAbsent("响应不合形")
        if kind == "question":
            return kind, []
        items = doc.get("items")
        if not isinstance(items, list):
            raise DecomposerAbsent("响应不合形")
        out = []
        for c in items:
            if not isinstance(c, dict):
                raise DecomposerAbsent("响应不合形")
            text = str(c.get("text", "")).strip()
            target = str(c.get("target", "")).strip()
            tau = str(c.get("tau", "")).strip().lower()
            if not text or tau not in TAUS:
                raise DecomposerAbsent("响应不合形")
            out.append({"text": text, "target": target, "tau": tau})
        return kind, out


# ─────────────────────────────────────────────────────────────────────────
# deep 席（本地四件套拆解接线批）：FT-9A 填卡器——子进程桥照塔桥先例，零 token 断网可用
# ─────────────────────────────────────────────────────────────────────────
# 填卡 prompt（真实流水线形，逐字承 E2E-V4 证据表单的 breakdown 卡 prompt——手造极简
# prompt 出 0-token 的教训在 E2E 事故账 #4；聊天口意图填进「内容/S01」槽，教学段逐字照抄）。
FILL_PROMPT_BODY = (
    "\n\n根容器教学：本命题是意图根容器——容器不是需求，本身没有可验收的交付，不许裁叶"
    "（leaf 只能 false）。必须把整条意图拆成至少一条子命题（children 非空）。\n\n"
    "拆解教学：子命题＝交付必须满足的最小可独立显现的性质，再拆必出无法独立显现的碎片"
    "（原子口径）。拆不动就裁叶。子命题各管一事、互相不重；不要把交付物本体或本命题的"
    "复述当子命题。并列默认合为一条：共享同一交付面的并列对象（含连词并列与列举）一律"
    "合成一条子命题，不是一条对一条。唯一的例外：命题原文用顿号逐字列了清单（「A、B、C」形），"
    "且每一项确能各自独立验收时，才许按清单逐项拆——此时每条子项用对象形"
    "（text＋independent_acceptance 写明各自的验收办法），且子项文字必须逐字落在原文列举的"
    "元素上（元素取纯词：首项句首成分与末项句尾成分不是元素，别抄进子项；两字元素须整词逐字）。"
    "清单之外没有逐项拆；拿不准就合并。\n\n"
    "叶判教学：何答叶——本命题已经是单一可独立验收的交付（有自己的验收命令可写）、"
    "没有需要分别验收的独立子面时，答 {\"children\": [], \"leaf\": true}。何拆细——子命题"
    "各有独立的验收面（各自要一条判据来验）才值得各成一条；「一句话里的多个动作」不等于"
    "「多个子命题」。一句纪律：拆细不是必选项、叶是正常答——深度超界的节点会被流水线自动"
    "判叶（decompose 0.9.1 深度界），指望它兜底＝白烧轮数。\n\n"
    "answer 的固定 JSON 结构（逐槽照填）：\n"
    "{\"children\": [\"一句话子命题\", {\"text\": \"一句话子命题\", \"independent_acceptance\": "
    "\"一句话：这条各自怎么独立验收\"}], \"leaf\": false}\n"
    "children＝子命题清单（每条一句、能独立验收——普通子命题给字符串；只有原文顿号清单的"
    "逐项拆给对象形：text＋independent_acceptance 两键，子项文字逐字落在原文列举的元素上）；"
    "leaf＝本命题是否拆到头（叶）。\n\n"
    "规矩：children 非空则 leaf 必为 false；children 空则 leaf 必为 true。本卡只问拆解，"
    "不问疑问、不问验收。收表闸按字段名如实报违例。"
)


def fill_prompt(intent: str) -> str:
    """deep 席 prompt 面（机械拼装，零 LLM）：真实 breakdown 卡形——[breakdown卡] 前缀＋
    命题（只问拆解）＋节点 N-0001＋内容/源句＝意图句＋教学段逐字（E2E-V4 真实流水线形）。
    历史锚点/已否案清单不进此面（FT-9A 按卡形训练——判同归一是塔的职分，不劳填卡器）。"""
    it = str(intent)
    return (f"[breakdown卡]\n命题（只问拆解）：\n节点：N-0001\n内容：{it}\n源句：\nS01：{it}\n"
            + FILL_PROMPT_BODY)


def extract_json(text: str):
    """宽松 JSON 抽出（逐字承 E2E-V4 e2e_chain_v4.extract_json——照 driver 哑通道收表形）：
    从首个 { 起配平括号取一段解析；抠不出返回 None。"""
    if not isinstance(text, str):
        return None
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except Exception:
                    return None
    return None


class FillBridge:
    """填卡器桥客户端（deep 拆解席）：长活子进程（SIH_CHAT_FILL_PYTHON 指定的带
    onnxruntime-genai 解释器跑 py/chat_fill_runner.py——模型件路径三级解析进桥件），
    stdin 逐行 JSON 作业（prompt）→ stdout 逐行回包（content/n_gen_tokens/
    truncated——E2E-V4 FillFace 信封逐字兼容；首行 hello 握手——装载秒数与 face 自报）。
    懒启动＋缺席粘滞＋逐问互斥（塔桥同款纪律）。缺席映射进拆解席缺席闭集：解释器不在/
    模型件不在＝「端点未配置」；桥死＝「端点报错」；读超时＝「端点不可达」——本地件的
    「端点」＝填卡桥，语义如实对位；粘滞缺席重抛首败原因（不换词）。"""

    def __init__(self, python: str | None = None, runner: Path = FILL_RUNNER):
        self.python = python or os.environ.get("SIH_CHAT_FILL_PYTHON", "").strip() \
            or FILL_PYTHON_DEFAULT
        self.runner = Path(runner)
        self.proc = None
        self.absent = False                          # 缺席粘滞（首败即定，本实例不回）
        self._absent_reason = ""
        self.hello: dict | None = None               # 握手面（load_sec/face 自报）
        self._lock = threading.Lock()                # 逐问互斥（共享桥）
        self._fingerprint_value = ""                 # 装载校验拒载值（首验红时自清单定）

    def _verified_env(self):
        """装载即验（fill 面）：红＝stderr 点名＋False（值存 _fingerprint_value）；
        绿＝注入 env；清单不可用＝None（裸链照旧）。"""
        import model_assets as ma
        law, resolved, problems = ma.chat_face_verified("fill")
        if problems:
            ma.refuse_named(problems)
            self._fingerprint_value = law["absent_value"] if law else "指纹不符"
            return False
        wiring = ma.CHAT_FACE_WIRING["fill"]["env"]
        child = dict(os.environ)
        for role, env_name in wiring.items():
            child[env_name] = str(resolved[role])
        return child

    def _fail(self, reason: str):
        self.absent = True
        if not self._absent_reason:
            self._absent_reason = reason
        return DecomposerAbsent(reason)

    def _ensure(self):
        """懒启动＋hello 握手（E2E resident 先例：首行 hello 必先收——装载失败/件不在
        时桥件以 error 行或退出码 3 作答，如实翻译为闭集缺席）。

        装载即验（模型资产入仓批 2026-11-14）：启动前过 py/model_assets fill 面守卫＋
        指纹校验（仓外绝对路径/缺件/指纹不符＝stderr 点名＋缺席「指纹不符」）；验过的
        wiring 绝对路径经子进程 env 递 runner；清单不在盘＝裸链照旧。"""
        import select
        import subprocess as _sp
        if self.proc is not None:
            return
        if not Path(self.python).is_file():
            raise self._fail("端点未配置")           # 解释器不在（venv 缺席）
        child_env = self._verified_env()
        if child_env is False:
            raise self._fail(self._fingerprint_value)
        try:
            self.proc = _sp.Popen(
                [self.python, str(self.runner)],
                stdin=_sp.PIPE, stdout=_sp.PIPE, stderr=_sp.PIPE,
                env=child_env if child_env is not None else None)
        except OSError:
            raise self._fail("端点未配置") from None
        ready, _, _ = select.select([self.proc.stdout], [], [], FILL_READ_TIMEOUT)
        if not ready:
            raise self._fail("端点不可达")           # 握手超时（装载久卡）
        line = self.proc.stdout.readline()
        if not line:
            raise self._fail("端点报错")             # 桥死（EOF——起即崩）
        try:
            doc = json.loads(line.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise self._fail("端点报错") from None
        if not isinstance(doc, dict) or doc.get("hello") is not True:
            raise self._fail("端点未配置")           # error 行＝模型件不在（三级解析皆空）
        self.hello = doc

    def generate(self, prompt: str) -> dict:
        """一问一答（回包 dict；缺席即抛 DecomposerAbsent——闭集三值映射见类注）。"""
        import select
        with self._lock:
            if self.absent:
                raise DecomposerAbsent(self._absent_reason or "端点报错")
            self._ensure()
            try:
                req = json.dumps({"prompt": str(prompt)}, ensure_ascii=False) + "\n"
                self.proc.stdin.write(req.encode("utf-8"))
                self.proc.stdin.flush()
                ready, _, _ = select.select([self.proc.stdout], [], [], FILL_READ_TIMEOUT)
                if not ready:
                    raise self._fail("端点不可达")
                line = self.proc.stdout.readline()
                if not line:
                    raise self._fail("端点报错")     # 桥死（EOF——中途崩）
                doc = json.loads(line.decode("utf-8"))
                if not isinstance(doc, dict) or doc.get("ok") is not True or \
                        not isinstance(doc.get("content"), str):
                    raise self._fail("响应不合形" if isinstance(doc, dict) and doc.get("ok") is False
                                     and "error" not in doc else "端点报错")
                return doc
            except DecomposerAbsent:
                raise
            except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
                raise self._fail("端点报错") from None


class DeepDecomposer:
    """拆解席·deep（本地四件套拆解接线批）＝FT-9A 填卡器席（E2E-V4 全链大考全绿的填卡
    角色接进聊天口）：意图句套真实 breakdown 卡 prompt（fill_prompt——E2E 事故账 #4 教训：
    真实流水线 prompt，不手造极简）喂 FillFace，产 children 形子命题 JSON。全程本地、
    零 token、断网可用。τ 猜测保留现席规则（guess_tau 关键词启发——children 形无 τ 槽，
    由结构带不出时按规则猜，与 i 加锚点同款）；落点＝空串（children 形无落点槽）。
    越形（0-token/抠不出 JSON/children 项形状坏）＝整次缺席「响应不合形」不降级收残
    （LlmDecomposer 同款纪律）→ 回退序 deep→llm→scripted（每跳一行如实记）。
    leaf＝true（拆到头）＝空子命题列表如实入账。判 question（问句分流）非本席职分——
    DecomposerSeat.route 对无 route 面的席退启发面兜底。"""

    name = "填卡器席（FT-9A 本地）"

    def __init__(self, *, memory=None, bridge: FillBridge | None = None):
        self.bridge = bridge if bridge is not None else FillBridge()
        self.memory = memory                          # 签位兼容（deep 面 prompt 不喂清单，见类注）

    def decompose(self, intent: str) -> list[dict]:
        resp = self.bridge.generate(fill_prompt(intent))
        if resp.get("truncated"):
            raise DecomposerAbsent("响应不合形")    # 截断＝JSON 残缺即弃（不猜半截）
        return self._parse(resp.get("content") or "")

    @staticmethod
    def _parse(raw: str) -> list[dict]:
        """从填卡器回复抠子命题（宽松 JSON 承 E2E driver 哑通道）：主形＝children（字符
        串项或 {text, independent_acceptance} 对象项，E2E 收表闸同款）＋leaf 布尔；容 items
        形（llm 席出口形，text/target/tau 槽）。抠不出/越形＝整次缺席（不重试到好看）；
        leaf=true 或 children 空＝空列表（拆到头，如实入账）。"""
        doc = extract_json(raw)
        if not isinstance(doc, dict):
            raise DecomposerAbsent("响应不合形")
        if isinstance(doc.get("children"), list):
            if not isinstance(doc.get("leaf"), bool):
                raise DecomposerAbsent("响应不合形")
            if doc["leaf"] or not doc["children"]:
                return []
            out = []
            for c in doc["children"]:
                if isinstance(c, str):
                    text = c.strip()
                elif isinstance(c, dict):
                    text = str(c.get("text") or c.get("content") or "").strip()
                else:
                    raise DecomposerAbsent("响应不合形")
                if not text:
                    raise DecomposerAbsent("响应不合形")
                out.append({"text": text, "target": "", "tau": guess_tau(text)})
            return out
        if isinstance(doc.get("items"), list):        # llm 席出口形（容错面，同款校验）
            out = []
            for c in doc["items"]:
                if not isinstance(c, dict):
                    raise DecomposerAbsent("响应不合形")
                text = str(c.get("text", "")).strip()
                tau = str(c.get("tau", "")).strip().lower()
                if not text or tau not in TAUS:
                    raise DecomposerAbsent("响应不合形")
                out.append({"text": text, "target": str(c.get("target", "")).strip(),
                            "tau": tau})
            return out
        raise DecomposerAbsent("响应不合形")


# ─────────────────────────────────────────────────────────────────────────
# 答问路径（问句分流批）：LLM 问答员——问题＋系统自述面 → 回答；走录音面与预算
# ─────────────────────────────────────────────────────────────────────────
ANSWERER_PROMPT_HEAD = (
    "你是问答员（不可信通道）：给定用户问题与系统自述面（这个仓是什么、有哪些门与命令、"
    "聊天口五步流怎么走），回答用户问题。只依据自述面与问题本身作答（自述面没提的不编造），"
    "短答（三五句内），不动任何文件。只回答 JSON，形如 "
    '{"answer": "一段话"}。'
)

SELF_FACE_MAX_LINES = 60                             # 自述面单节截长（精简面：防 prompt 失控）


def _agents_sections(text: str) -> dict[str, list[str]]:
    """AGENTS.md 按「## 」标题切段（机械，零 LLM）：返回 {节名: 行列表}（标题行不入正文）。"""
    secs: dict[str, list[str]] = {}
    cur = "（头）"
    for ln in text.splitlines():
        if ln.startswith("## "):
            cur = ln[3:].strip()
            secs.setdefault(cur, [])
            continue
        secs.setdefault(cur, []).append(ln)
    return secs


def self_face(root: Path | None = None) -> str:
    """系统自述面（机械拼装，零 LLM；问句分流批）：五步流说明（OPEN_NOTE 现算）＋
    AGENTS.md 现读精简三节（这是什么仓首段／今日现数／命令面——渲染时点现读随盘换血，
    单节截长 SELF_FACE_MAX_LINES）。AGENTS.md 不在场＝只带五步流＋一行如实记。"""
    root = Path(root) if root is not None else cw.ROOT
    lines = ["# 聊天口五步流", OPEN_NOTE, "", "# 仓自述（AGENTS.md 现读精简）"]
    agents = root / "AGENTS.md"
    if not agents.is_file():
        lines.append("（AGENTS.md 不在场——自述面只有五步流说明）")
        return "\n".join(lines)
    secs = _agents_sections(agents.read_text(encoding="utf-8", errors="replace"))
    for name in ("这是什么仓", "今日现数", "命令面"):
        body = next((v for k, v in secs.items() if k.startswith(name)), None)
        if not body:
            continue
        if name == "这是什么仓":                      # 首段＝一句话＋本仓身份（跳空行起、次空行止）
            para: list[str] = []
            for ln in body:
                if ln.strip() == "" and para:
                    break
                if ln.strip():
                    para.append(ln.strip())
            body = para
        body = [ln for ln in body if ln.strip()][:SELF_FACE_MAX_LINES]
        if not body:
            continue
        lines.append(f"## {name}")
        lines.extend(body)
    return "\n".join(lines)


class LlmAnswerer:
    """问答员·LLM（chat_proposer 同款底座：端点三级解析→共享预算→curl→解析→录音）。
    问题＋系统自述面（self_face）喂 LLM 产回答：出口＝JSON {"answer": "一段话"} 优先、
    纯文本照收（答问面无结构风险——不动文件，JSON 只为剥模型口头杂文；真跑实证模型常直答
    纯文本）；空响应＝该次缺席（闭集六值照 proposer，不重试到好看）；录音面
    proposal-recordings/ 续用（proposer=chat-answerer，留原文可回放）；预算自守＝与
    拆解/干活共用会话预算（SessionBudget）。"""

    def __init__(self, *, policy_llm: dict | None = None, transport=None,
                 recordings_dir: Path = cw.RECORDINGS_DIR,
                 budget: cw.SessionBudget | None = None, face_root: Path | None = None):
        cp = cw.cp
        self.transport = transport or cp._curl_transport
        if transport is not None:
            self.base, self.model = "fixture://scripted", "fixture-actor"
            self.api_key, self.source = "", "fixture"
        else:
            self.base, self.model, self.api_key, self.source = cp.resolve_endpoint(policy_llm)
        pol = policy_llm if policy_llm is not None else cp._policy_llm()
        self.timeout = int(pol.get("timeout_seconds", 90))
        self.budget = budget if budget is not None else cw.SessionBudget(
            budget_calls=int(pol.get("budget_calls", 4)),
            budget_tokens=int(pol.get("budget_tokens", 8000)))
        self.recordings_dir = Path(recordings_dir)
        self.face_root = face_root

    def answer(self, question: str) -> str:
        """答一次：返回回答文本。任何一步缺席即抛 ProposerAbsent（闭集六值〔含守卫拒载〕）。"""
        cp = cw.cp
        if not self.base:
            raise cp.ProposerAbsent("端点未配置")
        if self.budget.over_line():
            raise cp.ProposerAbsent("预算上限")
        face = f"用户问题：{str(question)}\n\n系统自述面：\n{self_face(self.face_root)}"
        resp = self.transport(
            f"{self.base}/chat/completions",
            {"Content-Type": "application/json",
             "Authorization": f"Bearer {self.api_key}".rstrip(),
             "x-opencode-session": ANSWERER_HEADER},
            _guard_outbound(
                {"model": self.model,
                 "messages": [{"role": "system", "content": ANSWERER_PROMPT_HEAD},
                              {"role": "user", "content": face}],
                 "temperature": 0},
                ANSWERER_HEADER, self.recordings_dir, cp.ProposerAbsent),
            self.timeout)
        try:
            raw = resp["choices"][0]["message"].get("content") or ""
            tokens = int(resp.get("usage", {}).get("total_tokens", 0))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise cp.ProposerAbsent("响应不合形") from e
        self.budget.spend(tokens)
        qh = cp.query_hash(face)
        rh = cp.response_hash(qh, raw)
        cp.write_recording({"proposer": ANSWERER_HEADER, "response_hash": rh,
                            "query_hash": qh, "endpoint": self.base, "model": self.model,
                            "endpoint_source": self.source, "raw": raw,
                            "usage_tokens": tokens,
                            "fixture": self.transport is not cp._curl_transport},
                           self.recordings_dir)
        m = re.search(r"\{.*\}", raw, re.S)
        answer = ""
        if m:                                         # JSON 优先（剥模型口头杂文）
            try:
                doc = json.loads(m.group(0))
                if isinstance(doc, dict):
                    answer = str(doc.get("answer", "")).strip()
            except json.JSONDecodeError:
                answer = ""
        if not answer:
            answer = raw.strip()                      # 纯文本照收（答问面无结构风险——不动文件）
        if not answer:
            raise cp.ProposerAbsent("响应不合形")
        return answer


# 判官独立批：意图分流判官 prompt 头（不可信通道）——只判 task|question 一件事
ROUTER_PROMPT_HEAD = (
    "你是意图分流判官（不可信通道）：给定用户一句话意图，判意图类别（闭集二值："
    "task＝要动手改东西/产文件的任务；question＝只是问话求答，不该动任何文件、不该出子命题"
    "——如「你能帮我做什么」「这是什么」这类没有问号的也是问句；反过来带问号的也可能是任务"
    "「帮我把这个改了好吗」。句末有无问号不是判据，按意图本身判）。"
    '只回答 JSON，形如 {"intent_kind": "task"} 或 {"intent_kind": "question"}。'
)


class LlmRouter:
    """意图分流判官·LLM（判官独立批）：判官是独立岗位——decomposer 非 llm 时无 LLM 调用
    可共（deep＝本地填卡、scripted＝剧本），判官不静默降级启发，自己发一次独立调用判
    task|question（chat_proposer 同款底座：端点三级解析→共享预算→curl→解析→录音，录音面
    proposal-recordings/ 续用 proposer=chat-router 记名）。LLM 缺席（闭集六值照 proposer）
    才退启发式——DecomposerSeat.route 兜底，缺席原因如实进 intent.routed 事件。
    llm 拆解席不配本件（route 与 decompose 共用一次调用，不白烧第二次）。"""

    name = "判官（LLM）"

    def __init__(self, *, policy_llm: dict | None = None, transport=None,
                 recordings_dir: Path = cw.RECORDINGS_DIR,
                 budget: cw.SessionBudget | None = None):
        """transport 可注入（fixture 端点，离线自测用——注入即 fixture 端点，录音标 fixture）。"""
        cp = cw.cp
        self.transport = transport or cp._curl_transport
        if transport is not None:
            self.base, self.model = "fixture://scripted", "fixture-actor"
            self.api_key, self.source = "", "fixture"
        else:
            self.base, self.model, self.api_key, self.source = cp.resolve_endpoint(policy_llm)
        pol = policy_llm if policy_llm is not None else cp._policy_llm()
        self.timeout = int(pol.get("timeout_seconds", 90))
        self.budget = budget if budget is not None else cw.SessionBudget(
            budget_calls=int(pol.get("budget_calls", 4)),
            budget_tokens=int(pol.get("budget_tokens", 8000)))
        self.recordings_dir = Path(recordings_dir)

    def route(self, intent: str) -> str:
        """判一次：返回 intent_kind∈{task, question}。任何一步缺席即抛 ProposerAbsent
        （闭集六值〔含守卫拒载〕）；抠不出 JSON／intent_kind 越闭集＝「响应不合形」整次缺席不降级收残。"""
        cp = cw.cp
        if not self.base:
            raise cp.ProposerAbsent("端点未配置")
        if self.budget.over_line():
            raise cp.ProposerAbsent("预算上限")
        face = f"用户意图：{str(intent)}"
        resp = self.transport(
            f"{self.base}/chat/completions",
            {"Content-Type": "application/json",
             "Authorization": f"Bearer {self.api_key}".rstrip(),
             "x-opencode-session": ROUTER_HEADER},
            _guard_outbound(
                {"model": self.model,
                 "messages": [{"role": "system", "content": ROUTER_PROMPT_HEAD},
                              {"role": "user", "content": face}],
                 "temperature": 0},
                ROUTER_HEADER, self.recordings_dir, cp.ProposerAbsent),
            self.timeout)
        try:
            raw = resp["choices"][0]["message"].get("content") or ""
            tokens = int(resp.get("usage", {}).get("total_tokens", 0))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise cp.ProposerAbsent("响应不合形") from e
        self.budget.spend(tokens)
        qh = cp.query_hash(face)
        rh = cp.response_hash(qh, raw)
        cp.write_recording({"proposer": ROUTER_HEADER, "response_hash": rh,
                            "query_hash": qh, "endpoint": self.base, "model": self.model,
                            "endpoint_source": self.source, "raw": raw,
                            "usage_tokens": tokens,
                            "fixture": self.transport is not cp._curl_transport},
                           self.recordings_dir)
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            try:
                doc = json.loads(m.group(0))
            except json.JSONDecodeError:
                doc = None
            kind = str(doc.get("intent_kind", "")).strip().lower() if isinstance(doc, dict) else ""
            if kind in INTENT_KINDS:
                return kind
        raise cp.ProposerAbsent("响应不合形")


class NotWiredSeat:
    """未接线席位占位（3a 先例面；deep 席自本地四件套批起已换真件 DeepDecomposer——
    本类只为外部注入面保留构造形，缺席闭集值「席位未接线」保留不删）。"""

    def __init__(self, name: str):
        self.name = name

    def decompose(self, intent: str) -> list[dict]:
        raise DecomposerAbsent("席位未接线")


class DecomposerSeat:
    """拆解席（缺席回退包装，照 MVP-2 ProposerSeat 纪律）：主席缺席→下一席顶位＋
    如实记一行缺席原因进流（hypothesis.progress）；缺席粘滞：首败换席，本会话不回主席。
    本地四件套批：回退序成链 deep→llm→scripted（mids 注中继席，每跳一行如实记——
    deep 缺席先回退 LLM 席、LLM 席再缺席才到剧本演员；单跳旧形 primary→fallback 照旧）。
    问句分流批：route()＝意图分流判官；判官独立批修法——判官是独立岗位：在场席有判官面
    （LlmDecomposer.route）走共用一次调用（via=llm-shared，缓存供紧接的拆解复用不双烧）；
    在场席无判官面（deep 本地填卡／scripted 剧本——无 LLM 调用可共）且配了独立判官
    （router=LlmRouter）时判官自己发一次独立调用（via=llm-solo，录音面 proposer=chat-router
    ＋会话预算照走）；LLM 缺席才退启发面（via=heuristic＋缺席原因如实进 intent.routed 事件
    ——问句分流批曾在 deep/scripted 席静默降级启发，无问号问句误判 task 进流水线＝本批病根）。
    缺席换席记在 decompose 面（判 question 的不拆解、无换席面），route 缺席不粘滞换席。"""

    def __init__(self, primary, fallback, note_sink, mids: tuple = (), router=None):
        self.primary = primary
        self.active = primary
        self.fallback = fallback
        self.mids = tuple(mids)                        # 中继席（deep→llm→scripted 的 llm 段）
        self.router = router                           # 判官独立件 LlmRouter｜None（判官独立批）
        self._note_sink = note_sink                    # callable(str) → 落 hypothesis.progress
        self.absent_reason = ""
        self.absent_hops: list[str] = []               # 每跳缺席记（reason 一条一跳）

    def _chain(self) -> list:
        return [self.primary] + list(self.mids) + [self.fallback]

    def route(self, intent: str) -> tuple[str, str, str]:
        """意图分流（判官独立批）：返回 (kind, via, reason)。via=llm-shared＝与在场 LLM
        拆解席共用一次调用；via=llm-solo＝判官独立调用（decomposer 非 llm 时判官自发一次）；
        via=heuristic＝LLM 缺席/无判官面时的句末问号兜底（reason 记缺席原因——闭集六值照
        proposer／拆解席缺席七值〔含守卫拒载〕／ROUTER_UNWIRED＝手配席位根本没配判官）。"""
        reason = ""
        if hasattr(self.active, "route"):
            try:
                kind = self.active.route(intent)      # 在场席有判官面：共用一次调用
                if kind in INTENT_KINDS:
                    return kind, "llm-shared", ""
            except DecomposerAbsent as e:
                reason = e.reason                      # 共用面缺席→试独立判官（judge 独立岗位）
        if self.router is not None:
            try:
                kind = self.router.route(intent)      # 判官独立调用（不搭拆解席便车）
                if kind in INTENT_KINDS:
                    return kind, "llm-solo", ""
            except cw.ProposerAbsent as e:
                reason = e.reason
        return ("question" if question_face(intent) else "task"), "heuristic", \
            (reason or ROUTER_UNWIRED)

    def decompose(self, intent: str) -> list[dict]:
        chain = self._chain()
        try:
            return self.active.decompose(intent)
        except DecomposerAbsent as e:
            if self.active is not chain[-1]:
                idx = chain.index(self.active) if self.active in chain else 0
                nxt = chain[idx + 1]
                if self.active is self.primary:
                    self.absent_reason = e.reason
                self.absent_hops.append(e.reason)
                nxt_name = getattr(nxt, "name", "剧本演员")
                self._note_sink(f"拆解席缺席（原因：{e.reason}）——回退{nxt_name}顶位"
                                "（缺席如实记，流不瘫）")
                self.active = nxt
                return self.decompose(intent)          # 下一席可能再缺席＝逐跳如实记
            raise


def make_seat(name: str, *, policy_llm: dict | None = None, transport=None,
              recordings_dir: Path = cw.RECORDINGS_DIR, memory=None,
              budget: cw.SessionBudget | None = None,
              bridge: FillBridge | None = None):
    if name == "scripted":
        return ScriptedDecomposer()
    if name == "llm":                                 # 拆解检出接线批：LLM 真拆解（proposer 底座）
        return LlmDecomposer(policy_llm=policy_llm, transport=transport,
                             recordings_dir=recordings_dir, memory=memory, budget=budget)
    if name == "deep":                                # 本地四件套批：FT-9A 填卡器席（真件）
        return DeepDecomposer(memory=memory, bridge=bridge)
    raise SessionError(f"拆解源不在闭集 {list(DECOMPOSER_NAMES)}：{name!r}")


# ─────────────────────────────────────────────────────────────────────────
# 锚点工作台态：从账现算（流＝账投影；一切状态可由账重放）
# ─────────────────────────────────────────────────────────────────────────
_AID = re.compile(r"a(\d+)$")


def _aid_num(v) -> int:
    m = _AID.fullmatch(str(v or ""))
    return int(m.group(1)) if m else 0


def next_anchor_id(events: list[dict]) -> str:
    """下一锚点号：id 只增不重用（删了也不回收——账里每个 a# 唯一指一个锚点）。"""
    mx = 0
    for e in events:
        p = e["payload"]
        for v in (p.get("id"), p.get("kept"), p.get("dropped")):
            mx = max(mx, _aid_num(v))
        for a in p.get("anchors", []) if isinstance(p.get("anchors"), list) else []:
            if isinstance(a, dict):
                mx = max(mx, _aid_num(a.get("id")))
    return f"a{mx + 1}"


def anchor_workbench(events: list[dict]) -> dict:
    """锚点工作台当前态（纯账投影）：{round, anchors, marks}。
    anchors＝最近一轮 anchor.derived 后经 added/edited/deleted/rescued 演化的在列锚点。"""
    state = {"round": 0, "anchors": [], "marks": []}
    for e in events:
        t, p = e["type"], e["payload"]
        if t == "anchor.derived":
            state = {"round": int(p.get("round", 0)),
                     "anchors": [{"id": str(a["id"]), "text": str(a.get("text", "")),
                                  "target": str(a.get("target", "")), "tau": str(a.get("tau", "code")),
                                  "origin": str(a.get("origin", "new"))}
                                 for a in p.get("anchors", [])],
                     "marks": []}
        elif t == "anchor.added":
            state["anchors"].append({"id": str(p["id"]), "text": str(p.get("text", "")),
                                     "target": str(p.get("target", "")),
                                     "tau": str(p.get("tau", "code")),
                                     "origin": str(p.get("origin", "new"))})
        elif t == "anchor.edited":
            for a in state["anchors"]:
                if a["id"] == p.get("id"):
                    a["text"] = str(p.get("text", a["text"]))
                    if "target" in p:                     # 工作台编辑面改落点（live2 修复批一）
                        a["target"] = str(p.get("target", a["target"]))
        elif t == "anchor.deleted":
            state["anchors"] = [a for a in state["anchors"] if a["id"] != p.get("id")]
        elif t == "anchor.rescued":
            state["anchors"].append({"id": str(p["id"]), "text": str(p.get("text", "")),
                                     "target": str(p.get("target", "")),
                                     "tau": str(p.get("tau", "code")),
                                     "origin": f"rescued:{p.get('case', '')}"})
        elif t == "anchor.selected":
            state["marks"] = [str(x) for x in p.get("ids", [])]
    return state


def flagged_anchors(events: list[dict]) -> list[dict]:
    """本轮灰条锚点（纯账投影，未救回的）：最后一个 anchor.derived 轮窗内的
    anchor.flagged_rejected（已否剔除）＋anchor.held（本地四件套批扣留——reason
    树良构/席位分歧，候人裁），减去已 anchor.rescued 的。两类同进灰条带〔救回〕。"""
    derived = [i for i, e in enumerate(events) if e["type"] == "anchor.derived"]
    hi = derived[-1] if derived else len(events) - 1
    lo = derived[-2] + 1 if len(derived) >= 2 else 0
    rescued = {str(e["payload"].get("id")) for e in events if e["type"] == "anchor.rescued"}
    out = []
    for e in events[lo:hi + 1]:
        if e["type"] not in ("anchor.flagged_rejected", "anchor.held"):
            continue
        p = e["payload"]
        if str(p.get("id")) in rescued:
            continue
        if e["type"] == "anchor.held":               # 扣留灰条（reason 闭集树良构/席位分歧）
            out.append({"id": str(p.get("id")), "text": str(p.get("text", "")),
                        "target": str(p.get("target", "")),
                        "tau": str(p.get("tau", "code")), "case": str(p.get("reason", "")),
                        "case_text": str(p.get("versus", "")), "why": str(p.get("why", ""))})
            continue
        out.append({"id": str(p.get("id")), "text": str(p.get("text", "")),
                    "target": str(p.get("target", "")),
                    "tau": str(p.get("tau", "test")), "case": str(p.get("case", "")),
                    "case_text": str(p.get("case_text", "")), "why": str(p.get("why", ""))})
    return out


def ui_state(events: list[dict]) -> str:
    """当前交互态（纯账投影）：idle／anchor-edit／plan-review／staged／running／
    escalate-wait／delivered。
    规则：取最后一个 anchor.derived 或 plan.built（谁在后谁说了算）——
    derived 在后＝锚点编辑面；plan.built 在后看其后：无 plan.confirmed＝plan-review
    （打回走 LIST_SHAPING/hypothesis.progress＝anchor-edit）；确认后起干活循环——
    未起试＝staged（重放 3a 老账面）、有未答退人卡＝escalate-wait、任务有未毕＝running、
    全毕＝delivered。"""
    for i in range(len(events) - 1, -1, -1):
        t = events[i]["type"]
        if t == "anchor.derived":
            return "anchor-edit"
        if t == "plan.built":
            confirmed = next(((j, e) for j, e in enumerate(events[i + 1:], start=i + 1)
                              if e["type"] == "plan.confirmed"), None)
            if confirmed is None:
                for e in events[i + 1:]:
                    if e["type"] in LIST_SHAPING or e["type"] == "hypothesis.progress":
                        return "anchor-edit"
                return "plan-review"
            rest = events[confirmed[0] + 1:]
            last_esc = next((e["type"] for e in reversed(rest)
                             if e["type"] in ("escalate.surfaced", "escalate.answered")), None)
            if last_esc == "escalate.surfaced":
                return "escalate-wait"                 # 最后退人事件未答
            staged = {e["payload"]["task"] for e in rest if e["type"] == "task.staged"}
            if not staged:
                return "staged"
            done = {e["payload"]["task"] for e in rest if e["type"] == "task.done"}
            return "delivered" if staged <= done else "running"
    return "idle"


_STATE_CN = {"idle": "对话态（输意图即拆解）", "anchor-edit": "锚点编辑面",
             "plan-review": "计划待确认", "staged": "已打位（T 位由干活循环消费）",
             "running": "干活循环（自动，退人才打扰）", "escalate-wait": "退人待答（y/n/q）",
             "delivered": "已交付（可输新意图）"}


# ─────────────────────────────────────────────────────────────────────────
# 自主档位（档位批）：档位住会话账——纯账投影，切档走账、临时档走账
# ─────────────────────────────────────────────────────────────────────────
def _mode_faced(events: list[dict]) -> bool:
    """账内有无档位面（opened 带 mode 字段或任何 session.mode_changed）——老账＝False。"""
    for e in events:
        if e["type"] == "session.mode_changed":
            return True
        if e["type"] == "session.opened" and str(e["payload"].get("mode", "")) in MODES:
            return True
    return False


def current_mode(events: list[dict]) -> str:
    """当前档位（纯账投影）：最后 session.mode_changed 的 to；无则 session.opened 的
    mode 面（档位批起开面记档）；老账两处皆无＝guided（缺省面等价）。越集值如实退缺省。"""
    for e in reversed(events):
        if e["type"] == "session.mode_changed":
            m = str(e["payload"].get("to", ""))
            return m if m in MODES else "guided"
    for e in events:
        if e["type"] == "session.opened":
            m = str(e["payload"].get("mode", "guided"))
            return m if m in MODES else "guided"
    return "guided"


def split_intent_mode(text: str) -> tuple[str | None, str]:
    """句首临时档识别（仅当单生效）：「这单直接干 …」→ auto、「这单先给我看 …」→ guided。
    返回 (override｜None, 意图余文)；关键词后仅分隔符/空白＝余文空（调用方拒）。"""
    t = str(text).strip()
    for kw, m in INTENT_MODE_KEYWORDS:
        if t.startswith(kw):
            return m, t[len(kw):].lstrip(" ：:，,、").strip()
    return None, t


# ─────────────────────────────────────────────────────────────────────────
# 确定性规划器（本批不接 LLM）：选中锚点→任务＋边（τ 定序；边带 ANC-02 前后置契约）
# ─────────────────────────────────────────────────────────────────────────
def build_plan(selected: list[dict]) -> dict:
    """选中锚点→计划（纯函数）：一锚一任务；τ 定序 code→config→test→doc（同 τ 保持列序，
    稳定排序）；边＝相邻任务对，契约查 EDGE_CONTRACTS（缺对走缺省）——ANC-02 边必带 pre∧post。"""
    ordered = sorted(selected, key=lambda a: TAU_ORDER.get(a["tau"], 99))
    tasks = [{"no": i + 1, "anchor": a["id"], "text": a["text"], "tau": a["tau"],
              "target": a.get("target", "")} for i, a in enumerate(ordered)]
    edges = []
    for x, y in zip(tasks, tasks[1:]):
        pre, post = EDGE_CONTRACTS.get((x["tau"], y["tau"]), EDGE_DEFAULT)
        edges.append({"from": x["no"], "to": y["no"], "pair": f"{x['tau']}→{y['tau']}",
                      "pre": pre, "post": post})
    return {"tasks": tasks, "edges": edges}


def last_plan(events: list[dict]) -> dict | None:
    for e in reversed(events):
        if e["type"] == "plan.built":
            return e["payload"]
    return None


# ─────────────────────────────────────────────────────────────────────────
# 拆解回合：候选→（已否剔除→判同合并→历史归一）→入列（一切落账）
# ─────────────────────────────────────────────────────────────────────────
def run_decomposition(sess: Session, seat, intent_text: str, *,
                      judger: CanonJudger | TowerJudger | None = None,
                      memory: ChatMemory | None = None,
                      gate: GateKeeper | None = None) -> None:
    """拆解一回（机械、确定性、判卷路径零 LLM）。查序＝质检闸（INT-08 复述检测，
    本地四件套批）→已否同案（安全先）→批内判同（三格合并式）→历史命中；幸存者
    一批入列（anchor.derived 一事件带全锚点＋计数——渲染面一轮一卡；闸读数过/拒进链行）。
    判同＝CRITERIA-C7X5 冻结合并式（换装批 2026-10-28）：canon 同文/塔分达阈＝格 same
    admit；塔判异才问交叉分格（contra/unrelated——不入列不合并，格值进 seats 留痕）。
    质检红＝anchor.held（reason 树良构）照已否先例默认不入列；可救回（anchor.rescued）。
    judger＝判同件（None＝CanonJudger canon 面；TowerJudger＝canon 先行＋塔分近邻，
    dual 时塔判异对子过交叉分格）；memory＝持久面（None＝3a 种子面常量）；gate＝质检闸
    （None＝无闸面——Engine 缺省不配，run_loop/Web 宿主才挂真闸）。"""
    raw = seat.decompose(intent_text)
    judger = judger if judger is not None else CanonJudger()
    history = memory.history if memory is not None else HISTORY_ANCHORS
    rejected = memory.rejected if memory is not None else REJECTED_CASES
    wb = anchor_workbench(sess.events)
    nxt = int(next_anchor_id(sess.events)[1:])
    kept: list[dict] = []
    n_merged = n_flagged = n_held = 0
    gate_pass = gate_reject = 0
    gate_scores: list[float] | None = None
    if gate is not None and raw:
        gate_scores = gate.scores([(str(c.get("text", "")).strip(), str(intent_text))
                                   for c in raw])
    for idx, cand in enumerate(raw):
        tau = str(cand.get("tau", "code"))
        if tau not in TAUS:
            raise SessionError(f"拆解席产出 τ 越闭集 {list(TAUS)}：{tau!r}（fail-closed；3b 收表点）")
        aid = f"a{nxt}"
        nxt += 1
        text = str(cand.get("text", "")).strip()
        # ① 质检闸（INT-08 树良构：子命题 vs 本命题复述检测）——红＝held 灰条候人裁
        if gate is not None:
            if gate_scores is None:
                gate_pass += 1                        # 闸缺席＝免闸放行（一行如实记在 GateKeeper）
            elif gate.verdict(gate_scores[idx]) == "same":
                n_held += 1
                gate_reject += 1
                sess.append("anchor.held", {
                    "id": aid, "text": text, "tau": tau, "reason": "树良构",
                    "target": str(cand.get("target", "")),
                    "why": "子命题是本命题原句复述（INT-08 树良构——质检闸 ft10dv2 判 same）",
                    "gate": {"logit": round(float(gate_scores[idx]), 6), "verdict": "same"}})
                continue
            else:
                gate_pass += 1
        # ② 已否同案（安全先；确定性命中照旧，塔分命中＝格 same admit）
        case, seats = _judge_case(judger, text, rejected)
        if case is not None:
            n_flagged += 1
            sess.append("anchor.flagged_rejected", {
                "id": aid, "text": text, "tau": tau, "case": case["id"],
                "case_text": case["text"], "why": case["why"],
                **({"seats": seats} if seats is not None else {})})
            continue
        # ③ 批内判同（三格合并式：格 same admit＝合并；contra/unrelated＝独立锚点）
        dup = dup_seats = None
        for k in kept:
            v = _judge_pair(judger, k["text"], text)
            if v["admit"]:
                dup, dup_seats = k, v
                break
        if dup is not None:
            n_merged += 1
            sess.append("anchor.merged", {
                "kept": dup["id"], "dropped": aid, "text": text,
                "why": "canon 同文判同（INT-19 双向收纳）" if dup_seats.get("canon")
                       else "塔分判同（INT-19 近邻，格 same）",
                **({"seats": dup_seats} if dup_seats.get("tower") is not None else {})})
            continue
        # ④ 历史命中（canon 先行；塔分命中＝格 same admit）
        h, h_seats = _judge_history(judger, text, history)
        kept.append({"id": aid, "text": text, "target": str(cand.get("target", "")),
                     "tau": tau, "origin": (f"history:{h['id']}" if h else "new")})
    n_hist = sum(1 for k in kept if k["origin"] != "new")
    sess.append("anchor.derived", {
        "round": wb["round"] + 1, "candidates": len(raw), "merged": n_merged,
        "flagged": n_flagged, "history": n_hist, "anchors": kept,
        "held": n_held, "gate_pass": gate_pass, "gate_reject": gate_reject})
    # 假设链接账批（INT-23）：新锚点 admit 进工作台→侧账开立意图假设 opened(h,κ₀,U)。
    # 一意图一假设；kept 空（本轮无一锚点入列）＝无假设开立。判同合并的候选并入本意图
    # 既有假设（批内合并进 kept、同文重拆进「h 已在账」幂等面）——都不另立假设。
    if kept:
        try:
            import intent_events as _ie
            _ie.open_hypothesis(hyp_id(intent_text))
        except Exception as exc:  # noqa: BLE001 — 账红＝如实记一行，工单面自然未认准拒
            sess.append("hypothesis.progress", {
                "note": f"意图假设开立写不进（fail-closed）：{exc}"
                        "——工单面将未认准拒（如实）"})


def _judge_pair(judger, a_text: str, b_text: str) -> dict:
    """判同单对（富面优先——TowerJudger.judge_pair 带席位；CanonJudger 退化 admit=canon）。"""
    if hasattr(judger, "judge_pair"):
        return judger.judge_pair(a_text, b_text)
    same = judger.same(a_text, b_text)
    return {"canon": True, "tower": None, "cross": None,
            "grid": "same" if same else "different", "admit": same}


def _judge_history(judger, text: str, history: list[dict]) -> tuple[dict | None, dict | None]:
    if hasattr(judger, "judge_history"):
        return judger.judge_history(text, history)
    return judger.hit_history(text, history), None


def _judge_case(judger, text: str, cases: list[dict]) -> tuple[dict | None, dict | None]:
    if hasattr(judger, "judge_case"):
        return judger.judge_case(text, cases)
    return judger.hit_case(text, cases), None


# ─────────────────────────────────────────────────────────────────────────
# 查询面：关键词分类＋从账现算应答（判卷路径零 LLM）
# ─────────────────────────────────────────────────────────────────────────
def classify(text: str) -> str | None:
    t = text.strip().lower()
    if any(k in t for k in ("为什么退回", "退因", "为啥退", "为何退", "退回原因", "为什么剔除", "剔除原因")):
        return "rejection"
    if any(k in t for k in ("投射", "历史", "会话账")):
        return "projection"
    if any(k in t for k in ("链况", "走到哪", "进展", "状态")):
        return "chain"
    if any(k in t for k in ("帮助", "怎么用", "能干啥", "help")):
        return "help"
    return None


def _stats(events: list[dict]) -> dict:
    st = {"intents": 0, "cards": 0, "rounds": 0, "derived": 0, "merged": 0,
          "flagged": 0, "held": 0, "anchors": 0, "plans": 0, "tasks": 0}
    for e in events:
        t = e["type"]
        if t == "intent.received":
            st["intents"] += 1
        elif t == "candidate.received":
            st["cards"] += 1
        elif t == "anchor.derived":
            st["rounds"] += 1
            st["derived"] += len(e["payload"].get("anchors", []))
        elif t == "anchor.merged":
            st["merged"] += 1
        elif t == "anchor.flagged_rejected":
            st["flagged"] += 1
        elif t == "anchor.held":
            st["held"] += 1
        elif t == "plan.built":
            st["plans"] += 1
        elif t == "plan.confirmed":
            st["tasks"] += int(e["payload"].get("tasks", 0))
    st["anchors"] = len(anchor_workbench(events)["anchors"])
    st["pending"] = pending_card(events)
    return st


def _event_one_liner(e: dict) -> str:
    p = e["payload"]
    if "card" in p:
        return f"#{e['seq']} {e['type']} 卡#{p['card']}"
    if "id" in p:
        return f"#{e['seq']} {e['type']} {p['id']}"
    if e["type"] == "intent.received":
        return f"#{e['seq']} {e['type']}「{p['text'][:10]}」"
    return f"#{e['seq']} {e['type']}"


def answer_query(kind: str, events: list[dict]) -> str:
    """确定性应答：只读会话账现算（判卷路径零 LLM）。"""
    st = _stats(events)
    src = next((str(e["payload"].get("source", "scripted")) for e in events
                if e["type"] == "session.opened"), "scripted")
    if kind == "chain":
        state = ui_state(events)
        cur = f"卡#{st['pending'][0]}" if st["pending"] else "无"
        mode = current_mode(events)
        return (f"链况：意图 {st['intents']} 条｜拆解 {st['rounds']} 轮·锚点在列 {st['anchors']}"
                f"（累计入列 {st['derived']}·判同合并 {st['merged']}·已否剔 {st['flagged']}·候裁 {st['held']}）"
                f"｜计划 {st['plans']} 张·任务打位 {st['tasks']}｜当前态＝{_STATE_CN.get(state, state)}"
                f"｜档位＝{mode}（{MODE_SHORT.get(mode, '')}）"
                f"｜老账待判卡：{cur}｜拆解源＝{src}")
    if kind == "projection":
        recent = "；".join(_event_one_liner(e) for e in events[-5:])
        return f"流＝会话账投影：账 {len(events)} 事件 → 本流（同账重放同流字节）。最近：{recent}"
    if kind == "rejection":
        for e in reversed(events):
            if e["type"] == "anchor.flagged_rejected":
                p = e["payload"]
                return (f"最近一次机械剔除：锚 {p['id']}「{p['text']}」与已否案 {p['case']}"
                        f"（{p['case_text']}）同案——{p['why']}（默认剔除，如实记账）")
            if e["type"] == "verdict.decided" and e["payload"].get("verdict") == "rejected":
                n = e["payload"]["card"]
                return f"最近一次退回（老账）：卡#{n}「{card_of(events, n)['proposal']}」——退因：{e['payload']['reason']}"
        return "本会话还没有剔除/退回记录（已否同案的锚点会默认剔除并记一行）。"
    if kind == "help":
        return ("锚点工作台加干活循环（3b 形态）三步走：①对话输意图（查询关键词答查询）"
                "②锚点编辑面" + ANCHOR_HINT + "③计划确认（y 确认／n 打回）即自动干活——"
                "治理静默，只有退人触发面（受保护面/软证落地/预算越线/重试尽/隔离到期）"
                "才退你 y/n/q。流＝会话账投影，断线重开即重放＋续跑。")
    return ("当前面＝①意图②锚点③规划④自动干活⑤治理静默（3b 全落位）。"
            "查询答四类：链况/走到哪、投射/历史、为什么剔除/退因、帮助。")


# ─────────────────────────────────────────────────────────────────────────
# 渲染器：只读账重放出全流（同账必出同流字节；now=None 不注钟）
# ─────────────────────────────────────────────────────────────────────────
def _origin_note(a: dict) -> str:
    origin = str(a.get("origin", "new"))
    if origin.startswith("history:"):
        return f"（{origin.split(':', 1)[1]}·已归一）"
    if origin.startswith("rescued:"):
        return f"（{origin.split(':', 1)[1]}·已救回）"
    return ""


def _anchor_row(a: dict, marks: list[str], M: Marks, *, wide: bool, width: int = 0) -> str:
    sel = (M.sel + " ") if a["id"] in marks else "  "
    if wide:
        return f"▸ {a['id']:<4}{sel}[{a['tau']:<6}] {a['text']}{_origin_note(a)}"
    note = _origin_note(a)
    room = max(1, width - dwidth(a["id"]) - dwidth(sel) - dwidth(note))
    return f"{a['id']}{sel}{fit(a['text'], room)}{note}"


def render_anchor_card(wb: dict, *, width: int, plain: bool, tty: bool) -> str:
    """锚点列表卡三档：≥100 盒型；70–99 紧凑（头＋行＋提示）；<70 一行一条保 id＋一句话＋标记；
    非 TTY＝纯文本降档（测试面）。"""
    M = Marks(plain)
    header = f"{M.anchor} 锚点工作台（第 {wb['round']} 轮 · {len(wb['anchors'])} 条）"
    rows = [_anchor_row(a, wb["marks"], M, wide=True) for a in wb["anchors"]]
    if not tty:
        L = [header] + rows + [ANCHOR_HINT]
        return "\n".join(L)
    if width >= 100:
        inner = width - 4
        top = "┌─ " + header + " " + "─" * max(1, width - 5 - dwidth(header)) + "┐"

        def row(s: str) -> str:
            return "│ " + pad_right(fit(s, inner), inner) + " │"

        bot = "└ " + ANCHOR_HINT + " " + "─" * max(1, width - 4 - dwidth(ANCHOR_HINT)) + "┘"
        return "\n".join([top] + [row(r) for r in rows] + [bot])
    if width >= 70:
        L = [header] + [f"  {r}" for r in rows] + [f"  {ANCHOR_HINT}"]
        return "\n".join(L)
    narrow = [_anchor_row(a, wb["marks"], M, wide=False, width=width) for a in wb["anchors"]]
    return "\n".join(narrow + [fit(ANCHOR_HINT, width)])


def render_plan_card(p: dict, *, width: int, plain: bool, tty: bool) -> str:
    """计划卡三档：任务数·边数·逐边契约清单（ANC-02 每边前置｜后置）；窄屏保任务行、
    边契约让位计数；非 TTY＝纯文本降档。"""
    M = Marks(plain)
    tasks = p.get("tasks", [])
    edges = p.get("edges", [])
    header = f"{M.plan} 计划（{len(tasks)} 任务·{len(edges)} 边）"
    tlines = [f"T{t['no']} [{t['tau']:<6}] {t['text']}（{t['anchor']}）" for t in tasks]
    elines = [f"边 {e['from']}→{e['to']}（{e['pair']}）{e['pre']}｜{e['post']}" for e in edges]
    if not tty:
        return "\n".join([header] + [f"  {x}" for x in tlines + elines] + [f"  {PLAN_HINT}"])
    if width >= 100:
        inner = width - 4
        top = "┌─ " + header + " " + "─" * max(1, width - 5 - dwidth(header)) + "┐"

        def row(s: str) -> str:
            return "│ " + pad_right(fit(s, inner), inner) + " │"

        bot = "└ " + PLAN_HINT + " " + "─" * max(1, width - 4 - dwidth(PLAN_HINT)) + "┘"
        return "\n".join([top] + [row(r) for r in tlines + elines] + [bot])
    if width >= 70:
        L = [header] + [f"  {fit(x, width - 2)}" for x in tlines + elines] + [f"  {PLAN_HINT}"]
        return "\n".join(L)
    L = [header] + [f"T{t['no']} {fit(t['text'], width - 6)}（{t['anchor']}）" for t in tasks]
    L.append(fit(f"边 {len(edges)} 条（契约清单宽屏显）｜{PLAN_HINT}", width))
    return "\n".join(L)


def render_escalate_card(p: dict, *, width: int, plain: bool, tty: bool) -> str:
    """退人卡（唯一打扰面，闭集五触发）：三键义随触发面。三档；非 TTY 纯文本降档。"""
    M = Marks(plain)
    header = f"{M.ask} 退人卡（{p['trigger']}）"
    detail = str(p.get("detail", ""))
    hint = ESCALATE_HINTS.get(p["trigger"], "y｜n｜q")
    if not tty:
        return "\n".join([header, f"  {detail}", f"  {hint}"])
    if width >= 100:
        inner = width - 4
        top = "┌─ " + header + " " + "─" * max(1, width - 5 - dwidth(header)) + "┐"

        def row(s: str) -> str:
            return "│ " + pad_right(fit(s, inner), inner) + " │"

        bot = "└ " + hint + " " + "─" * max(1, width - 4 - dwidth(hint)) + "┘"
        return "\n".join([top, row(detail), bot])
    if width >= 70:
        return "\n".join([header, f"  {fit(detail, width - 2)}", f"  {hint}"])
    return "\n".join([header, fit(detail, width), fit(hint, width)])


def render_delivery_card(d: dict, *, width: int, plain: bool, tty: bool) -> str:
    """交付卡（全任务毕投影）：n/m 成、逐任务证据链一行、已否复用、工作区路径。三档。"""
    M = Marks(plain)
    mark = {"accept": M.done, "reject": M.red, "quarantined": M.wall}
    header = f"{M.deliver} 交付卡（{d['n']}/{d['m']} 成·已否复用 {d['reuse']}）"
    rows = [f"T{r['no']} {mark.get(r['verdict'], '?')} {r['attempts']} 试"
            f"｜证据 {r['evidence']}｜{r['path'] or '—'}" for r in d["rows"]]
    foot = (f"工作区 {d['workspace'] or '—'}"
            + ("（--live：真仓直写已留前像）" if d["live"] else "（隔离面：真仓零写入）"))
    if not tty:
        return "\n".join([header] + [f"  {x}" for x in rows] + [f"  {foot}"])
    if width >= 100:
        inner = width - 4
        top = "┌─ " + header + " " + "─" * max(1, width - 5 - dwidth(header)) + "┐"

        def row(s: str) -> str:
            return "│ " + pad_right(fit(s, inner), inner) + " │"

        bot = "└ " + foot + " " + "─" * max(1, width - 4 - dwidth(foot)) + "┘"
        return "\n".join([top] + [row(r) for r in rows] + [bot])
    if width >= 70:
        return "\n".join([header] + [f"  {fit(x, width - 2)}" for x in rows] + [f"  {foot}"])
    L = [header] + [fit(f"T{r['no']} {mark.get(r['verdict'], '?')} {r['attempts']} 试·{r['evidence']}",
                    width) for r in d["rows"]]
    L.append(fit(foot, width))
    return "\n".join(L)


# @1 老卡渲染（遗留面：只为重放老账，新流不发卡）
def render_card(card: dict, evd: dict | None, *, width: int, plain: bool, tty: bool) -> str:
    M = Marks(plain)
    n, prop, contract = card["card"], card["proposal"], card.get("contract", [])
    tier = _tier(evd)
    if not tty:
        L = [f"卡#{n} {M.pend} {prop}"]
        if evd:
            L.append(f"  {M.evi} {evd['kind']}·{VCN.get(evd['verdict'], '?')}（{tier}）——{evd['note']}"
                     + ("  ⚠证据不合形" if _misfit(evd) else ""))
        else:
            L.append(f"  {M.evi} 未挂证（无证）")
        L.append(f"  {M.list} 契约：" + "；".join(_cn_items(contract)))
        L.append(f"  {KEY_HINT_FLAT}")
        return "\n".join(L)
    if width >= 100:
        inner = width - 4
        title = f"卡#{n} · {M.pend}"
        top = "┌─ " + title + " " + "─" * max(1, width - 5 - dwidth(title)) + "┐"

        def row(s: str) -> str:
            return "│ " + pad_right(fit(s, inner), inner) + " │"

        if evd:
            ev = (f"{M.evi} {evd['kind']}·{VCN.get(evd['verdict'], '?')} ｜ 档位：{tier}"
                  + ("  ⚠ 证据不合形（无 check 证）" if _misfit(evd) else "")
                  + f"——{evd['note']}")
        else:
            ev = f"{M.evi} 未挂证（无证）"
        keys = KEY_HINT_TTY
        bot = "└ " + keys + " " + "─" * max(1, width - 4 - dwidth(keys)) + "┘"
        return "\n".join([top, row(f"{M.talk} {prop}"), row(ev),
                          row(f"{M.list} 契约：" + "；".join(_cn_items(contract))), bot])
    if width >= 70:
        L = [f"卡#{n} {M.pend} ▸ {fit(prop, width - 16)}"]
        if evd:
            L.append(f"  {M.evi} {evd['kind']}·{VCN.get(evd['verdict'], '?')}｜{tier}"
                     + ("｜⚠不合形" if _misfit(evd) else "")
                     + f" ｜ {M.list} 契约 {len(contract)} 条")
        else:
            L.append(f"  {M.evi} 未挂证（无证）｜ {M.list} 契约 {len(contract)} 条")
        L.append(f"  {KEY_HINT_TTY}")
        return "\n".join(L)
    return f"卡#{n} {M.pend}[{tier}] y收 n退 q隔"


def render_decision(vd: dict, ex: dict | None, *, plain: bool, now: float | None) -> str:
    M = Marks(plain)
    n = vd["card"]
    lines: list[str] = []
    if vd["verdict"] == "accepted":
        lines.append(f"{M.ok} 卡#{n} 已收下 —— {vd['reason']}")
    elif vd["verdict"] == "rejected":
        lines.append(f"{M.back} 卡#{n} 已退回 —— 退因：{vd['reason']}")
    else:
        tail = ""
        if ex and ex.get("deadline"):
            tail = f" ｜ 期限 {ex['deadline']}"
            if now is not None:
                tail += f"（剩 {fmt_remain(_ts(ex['deadline']) - now)}）"
        lines.append(f"{M.wall} 卡#{n} 已隔离 —— 复核条件：{vd['reason']}{tail}")
    if ex:
        lines.append(f"链 ▸ 执行：{ex.get('action', '')}")
    return "\n".join(lines)


def render_blocks(events: list[dict], *, width: int, plain: bool = False,
                  tty: bool = True, now: float | None = None) -> list[str]:
    """纯投影：事件块列表。锚点编辑操作＝一行确认＋锚点列表卡重渲（流＝账投影，态从账前缀现算）；
    机械判定（合并/剔除）只进流一行（治理静默）。@1 老事件照旧渲染（兼容重放）。"""
    M = Marks(plain)
    blocks: list[str] = []
    executed_by_card = {e["payload"]["card"]: e["payload"] for e in events if e["type"] == "executed"}
    wb = {"round": 0, "anchors": [], "marks": []}
    for idx, e in enumerate(events):
        t, p = e["type"], e["payload"]
        # —— 3b 干活循环（治理静默：started/ctx/proposed/vetted/executed/evidence/
        #    retry 只进账不进流；流里只有自动判定一行、退人卡与终态）——
        if t == "verdict.auto":
            if p.get("verdict") == "accept":
                a = int(p.get("attempt", 1))
                blocks.append(f"{M.done} T{p['task']} · 检查绿 · 证据[check]"
                              + (f"（{a} 试）" if a > 1 else ""))
            else:
                a = int(p.get("attempt", 1))
                retry = f"｜重试 {a}/{cw.RETRY_MAX}" if a <= cw.RETRY_MAX else "｜重试尽"
                blocks.append(f"{M.red} T{p['task']} · 机械红（{p.get('reason', '')}）{retry}")
        elif t == "escalate.surfaced":
            blocks.append(render_escalate_card(p, width=width, plain=plain, tty=tty))
        elif t == "escalate.answered":
            note = f"——{p['note']}" if p.get("note") else ""
            blocks.append(f"你 ▸ 退人卡（{p['trigger']}）答 {p['answer']}{note}")
        elif t == "task.done":
            v = str(p.get("verdict", ""))
            if v == "quarantined":
                blocks.append(f"{M.wall} T{p['task']} 已隔离——复核：{p.get('review', '')}"
                              f"｜期限 {p.get('deadline', '')}")
            elif v == "reject":
                blocks.append(f"{M.red} T{p['task']} · 终判拒（{p.get('attempts', 1)} 试"
                              f"·{p.get('reason', '')}）")
            elif v == "accept" and not str(p.get("evidence", "")).startswith("check:pass"):
                blocks.append(f"{M.done} T{p['task']} · {p.get('evidence', '软证')}"
                              f"（{p.get('reason', '人力收下')}）")
            # accept·check:pass 静默——✔ 行已现（自动收仅一行）
            d_now = cw.delivery_data(events[:idx + 1])
            if d_now is not None and cw.delivery_data(events[:idx]) is None:
                blocks.append(render_delivery_card(d_now, width=width, plain=plain, tty=tty))
        # —— 3a 新流 ——
        elif t == "anchor.merged":
            blocks.append(f"链 ▸ 判同合并：{p['dropped']} 并入 {p['kept']}——{p['why']}")
        elif t == "anchor.flagged_rejected":
            blocks.append(f"链 ▸ ⚠已否同案：{p['id']}「{p['text']}」与已否案 {p['case']}"
                          f"（{p['case_text']}）同案——默认剔除（{p['why']}）")
        elif t == "anchor.held":                      # 本地四件套批：扣留灰条一行（治理静默）
            g = p.get("gate") or {}
            tail = f"（闸分 {g.get('logit')}·{g.get('verdict')}）" if g else ""
            blocks.append(f"链 ▸ ⚠候人裁（{p.get('reason')}）：{p['id']}「{p['text']}」"
                          f"{('vs「' + p.get('versus', '') + '」') if p.get('versus') else ''}"
                          f"——{p.get('why', '')}{tail}（可救回）")
        elif t == "anchor.derived":
            wb = {"round": p.get("round", 0),
                  "anchors": [dict(a) for a in p.get("anchors", [])], "marks": []}
            blocks.append(f"链 ▸ 拆解 {p.get('candidates', 0)} 候选：判同合并 {p.get('merged', 0)}、"
                          f"已否剔除 {p.get('flagged', 0)}、历史归一 {p.get('history', 0)}、"
                          f"质检拒 {p.get('gate_reject', 0)}、候裁 {p.get('held', 0)}"
                          f" → {len(p.get('anchors', []))} 条入列")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.edited":
            for a in wb["anchors"]:
                if a["id"] == p.get("id"):
                    a["text"] = p.get("text", a["text"])
                    if "target" in p:                     # 工作台编辑面改落点（live2 修复批一）
                        a["target"] = p.get("target", a["target"])
            blocks.append(f"{M.edit} 已改 {p['id']}：{p['text']}")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.deleted":
            wb["anchors"] = [a for a in wb["anchors"] if a["id"] != p.get("id")]
            blocks.append(f"{M.cut} 已删 {p['id']}：{p['text']}")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.added":
            wb["anchors"].append({"id": p["id"], "text": p.get("text", ""),
                                  "target": p.get("target", ""), "tau": p.get("tau", "code"),
                                  "origin": p.get("origin", "new")})
            blocks.append(f"{M.plus} 已加 {p['id']}：{p['text']}")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.rescued":
            wb["anchors"].append({"id": p["id"], "text": p.get("text", ""),
                                  "target": p.get("target", ""), "tau": p.get("tau", "code"),
                                  "origin": f"rescued:{p.get('case', '')}"})
            blocks.append(f"{M.plus} 已救回 {p['id']}：{p['text']}"
                          f"（原剔除案 {p.get('case', '')}——翻案入列）")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.selected":
            wb["marks"] = list(p.get("ids", []))
            if p.get("stage") == "mark":
                blocks.append(f"{M.sel} 已选：{'、'.join(p['ids'])}")
                blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "plan.built":
            blocks.append(render_plan_card(p, width=width, plain=plain, tty=tty))
        elif t == "plan.confirmed":
            blocks.append(f"链 ▸ 计划已确认（{p.get('tasks', 0)} 任务·{p.get('edges', 0)} 边）——逐任务打位")
        elif t == "task.staged":
            blocks.append(f"T{p['task']} {M.task} {p['text']}（{p.get('state', '待 3b 执行')}）")
        elif t == "workorder.sealed":                # 工单批：封口一行进流（治理静默面）
            blocks.append(f"链 ▸ 工单封口 {p.get('sealed_hash', '')}（假设 {p.get('source_hyp')}"
                          f"·κ {p.get('kappa_at_seal')}·验收 {p.get('cmds', 0)} 条·"
                          f"快照 {p.get('snapshot')}）——封口即冻结")
        # —— @1 承接型 ——
        elif t == "session.opened":
            gear = (f" · 档位 {p.get('mode')}（{MODE_SHORT.get(str(p.get('mode', '')), '')}）"
                    if str(p.get("mode", "")) in MODES else "")
            blocks.append(f"— 会话开启 {e.get('schema', SCHEMA)} · sid {p['sid']}"
                          f" · 拆解源 {p.get('source', 'scripted')}{gear} —")
        elif t == "session.closed":
            blocks.append("— 会话关闭（流＝账投影，断线重开即重放本账） —")
        elif t == "intent.received":
            blocks.append(f"你 ▸ {p['text']}")
        elif t == "intent.routed":                    # 问句分流批：分流一行进流
            went = ("走答问路径·不出任务不出锚点" if p.get("kind") == "question"
                    else "照旧拆解")
            lack = f"·缺席 {p['reason']}" if p.get("reason") else ""
            blocks.append(f"链 ▸ 意图分流：{p.get('kind')}（{went}·判官 {p.get('via')}{lack}）")
        elif t == "query.answered.llm":               # 问句分流批：答问卡（问答员）
            blocks.append(f"答 ▸（问答员）{p.get('answer')}")
        elif t == "session.mode_changed":             # 档位批：切档一行进流
            blocks.append(f"链 ▸ 档位切换：{p.get('from')}（{MODE_SHORT.get(str(p.get('from', '')), '')}）"
                          f" → {p.get('to')}（{MODE_SHORT.get(str(p.get('to', '')), '')}）")
        elif t == "intent_mode_override":             # 档位批：临时档一行进流
            m = str(p.get("mode", ""))
            blocks.append(f"链 ▸ 临时档：本单 {m}（{MODE_SHORT.get(m, '')}）"
                          "——仅本意图生效，会话档不变")
        elif t == "hypothesis.progress":
            blocks.append(f"链 ▸ {p['note']}")
        elif t == "query.answered":
            blocks.append(f"答 ▸ {p['answer']}")
        # —— @1 遗留型（新流不发；重放老账）——
        elif t == "candidate.received":
            evd = next((x["payload"] for x in events
                        if x["type"] == "evidence.attached" and x["payload"].get("card") == p["card"]), None)
            blocks.append(render_card(p, evd, width=width, plain=plain, tty=tty))
        elif t == "verdict.decided":
            blocks.append(render_decision(p, executed_by_card.get(p["card"]),
                                          plain=plain, now=now))
        # evidence.attached / executed / retracted 已并入卡面或预留
    return blocks


def render_stream(events: list[dict], *, width: int, plain: bool = False,
                  tty: bool = True, now: float | None = None) -> str:
    """全流文本（重放面缺省 now=None——不注钟，同账必出同流字节）。"""
    return "\n\n".join(render_blocks(events, width=width, plain=plain, tty=tty, now=now)) + "\n"


# ─────────────────────────────────────────────────────────────────────────
# 引擎：一行输入按当前态路由落账（子模式＝引擎内存不进账；断线即弃，账里只有完成态）
# ─────────────────────────────────────────────────────────────────────────
_NUMS = re.compile(r"\d+(?: \d+)*$")
_A_OP = re.compile(r"a(\d+)$")
_D_OP = re.compile(r"d(\d+)$")


class ChatEngine:
    """引擎（终端无关，TUI 与 Web 共用——Web 面抽取自本类，TUI 原功能不破）：账＋
    状态机＋worker 循环。一切操作先落账再投影（流/页面＝账投影）。两个操作面：
      行输入面（TUI）：feed(line)——单行按 ui_state 路由，含子模式（改/加的次行＝
      引擎内存不进账、断线即弃）与自动起循环（计划确认/退人答后内联 resume）。
      结构化面（Web）：submit_text／anchor_op／plan_build／plan_confirm／plan_reject／
      escalate_answer／set_mode——一次一答不走子模式，不自动起循环（起循环归调用方：
      Web 宿主踢后台线程），返回错误/提示串（空＝成功；不进账——同 err 面纪律）。
    3b：计划确认即起干活循环（Runner——y 之后不再逐步要人）；退人卡 y/n/q 答完回
    自动循环；断线重开（staged/running）自动续跑。
    档位批：三档闭集 guided/semi/auto（缺省 guided，越集拒）——semi＝交规划即自动确认、
    auto＝拆解落定即全选交规划＋自动确认＋连贯执行（零停到交付卡）；三档下退人五触发
    与隔离面纪律一字不动；档位住会话账（set_mode 走账 session.mode_changed）；
    句首临时档（「这单直接干/这单先给我看」）仅当单生效、走账 intent_mode_override。"""

    ANCHOR_OPS = ("toggle", "edit", "delete", "add", "rescue")   # 锚点操作闭集（Web 面；rescue＝已否救回）

    def __init__(self, sess: Session, seat, err, worker=None, *,
                 root: Path | None = None, workspace: str | None = None,
                 live: bool = False, clock=time.time,
                 judger: CanonJudger | TowerJudger | None = None,
                 memory: ChatMemory | None = None,
                 mode: str = "guided", answerer=None, gate: GateKeeper | None = None,
                 chat_gate: ChatSemanticGate | None = None):
        if mode not in MODES:
            raise SessionError(f"档位不在闭集 {list(MODES)}：{mode!r}（fail-closed，不默认）")
        self.sess = sess
        self.seat = seat
        self.err = err                                # callable(str) → stderr 一次性提示（不进账）
        self.worker = worker                          # WorkerSeat（干活人席位）
        self.answerer = answerer                      # LlmAnswerer｜None（问句分流批答问员）
        self.root = Path(root) if root else cw.ROOT
        self.workspace = workspace                    # 显式 --workspace（None＝.chat-work/<sid>）
        self.live = live
        self.clock = clock
        self.judger = judger if judger is not None else CanonJudger()   # 判同件（塔换装位）
        self.gate = gate                              # GateKeeper｜None（质检闸；None＝无闸面）
        self.chat_gate = chat_gate                    # ChatSemanticGate｜None（chat 腿语义闸；
                                                     # None＝闸不在场——不落读数行）
        self.memory = memory                          # ChatMemory｜None（None＝种子面常量只读）
        self.pending = None                           # ("edit", n) | ("add",) —— 子模式态
        self._runner = None
        # 自主档位（档位批）：账内已有档位面以账为准（断线重开承前档——显式 guided 旗
        # 不回降已切档的会话）；老账无档位面而旗给了非缺省档→落一笔 mode_changed 如实记
        # （缺省旗 guided 不动账＝先例面零破）；空账（尚未开面）只记内存——开面时由
        # run_loop/Web 宿主把 mode 写进 session.opened。
        self.mode = current_mode(sess.events)
        if (self.mode != mode and not _mode_faced(sess.events)
                and any(e["type"] == "session.opened" for e in sess.events)):
            sess.append("session.mode_changed", {"from": self.mode, "to": mode})
            self.mode = mode

    def set_mode(self, m: str) -> str:
        """切档（Web 顶栏/外部调用，即时生效）：走账 session.mode_changed（带旧档新档）；
        同档幂等不落账；越闭集拒（返回串不进账——同 err 面纪律）。只影响此后的衔接
        行为，不动在制轮次。"""
        if m not in MODES:
            return f"档位不在闭集 {list(MODES)}：{m!r}"
        if m == self.mode:
            return ""
        self.sess.append("session.mode_changed", {"from": self.mode, "to": m})
        self.mode = m
        return ""

    # —— 自主衔接（档位批：跳过的只是「问你」，退人五触发与隔离面纪律一字不动）——
    def _auto_confirm_after_handoff(self, *, start: bool) -> None:
        """半自主衔接：交规划后 plan-review 即自动确认（semi 档——拆解把关仍归人，
        停的只有锚点工作台一道）。start＝TUI 面内联起循环；Web 面起循环归宿主（wake）。"""
        if self.mode == "semi" and ui_state(self.sess.events) == "plan-review":
            self._confirm(start=start, by="auto:semi")

    def _autopilot(self, *, start: bool) -> None:
        """全自主衔接：锚点落定（拆解→判同去重→已否剔除后）自动全选交规划＋自动确认＋
        连贯执行——零停到交付卡；锚点工作台不等待（照渲但只作速览）；拆出零锚＝如实
        停在锚点编辑面（无可执行件不硬跑）。"""
        self._handoff(use_marks=False)
        if ui_state(self.sess.events) == "plan-review":
            self._confirm(start=start, by="auto")

    # —— 干活循环（懒建：Runner 持账活引用，投影续跑）——
    def runner(self):
        if self._runner is None:
            sid = next((str(e["payload"].get("sid", "x")) for e in self.sess.events
                        if e["type"] == "session.opened"), "x")
            ws = (self.root / self.workspace if self.workspace
                  else self.root / ".chat-work" / sid)
            rejected = self.memory.rejected if self.memory is not None else REJECTED_CASES
            self._runner = cw.Runner(self.sess, self.worker, root=self.root, workspace=ws,
                                     live=self.live, rejected_cases=rejected,
                                     clock=self.clock)
        return self._runner

    def resume(self) -> None:
        """续跑干活循环（断线重开／退人答后由外部调用）；毕后顺手结持久面（判定落定回写）。"""
        if self.worker is not None:
            try:
                self.runner().run()
            finally:
                self._settle_memory()

    # —— 持久面回写（判定落定时：task.done accept→history、reject→rejected；幂等）——
    def _settle_memory(self) -> None:
        mem = self.memory
        if mem is None or not mem.writable:
            return
        plan_tasks: dict[int, dict] = {}
        confirmed = False
        for e in self.sess.events:
            t, p = e["type"], e["payload"]
            if t == "plan.built":
                plan_tasks = {int(x.get("no", 0)): x for x in p.get("tasks", [])}
                confirmed = False
            elif t == "plan.confirmed":
                confirmed = True
            elif t == "task.done" and confirmed:
                info = plan_tasks.get(int(p.get("task", 0)))
                if info is None:
                    continue
                verdict = str(p.get("verdict", ""))
                if verdict == "accept":
                    mem.remember_history(text=str(info.get("text", "")),
                                         target=str(info.get("target", "")),
                                         tau=str(info.get("tau", "code")),
                                         verdict=str(p.get("evidence", "accept")))
                elif verdict == "reject":
                    mem.remember_rejected(text=str(info.get("text", "")),
                                          why=str(p.get("reason", "终判拒")))

    # —— 内部件 ——
    def _wb_anchor(self, n: int) -> dict | None:
        aid = f"a{n}"
        return next((a for a in anchor_workbench(self.sess.events)["anchors"]
                     if a["id"] == aid), None)

    def _handoff(self, use_marks: bool) -> None:
        wb = anchor_workbench(self.sess.events)
        ids = [a["id"] for a in wb["anchors"]]
        if use_marks and wb["marks"]:
            marked = [a["id"] for a in wb["anchors"] if a["id"] in wb["marks"]]
            if marked:
                ids = marked
        if not ids:
            self.err("（锚点全删了——i 加一条，或直接输新意图重拆）")
            return
        self.sess.append("anchor.selected", {"ids": ids, "stage": "handoff"})
        chosen = [a for a in wb["anchors"] if a["id"] in ids]
        plan = build_plan(chosen)
        self.sess.append("plan.built", {"plan": wb["round"], "selected": ids, **plan})

    def _confirm(self, *, start: bool = True, by: str = "y") -> None:
        pl = last_plan(self.sess.events)
        if pl is None:
            return
        self.sess.append("plan.confirmed", {"plan": pl.get("plan", 1),
                                            "tasks": len(pl.get("tasks", [])),
                                            "edges": len(pl.get("edges", [])), "by": by})
        self._confirm_source_hypothesis()             # 假设链接账：κ 升＋迁认准（先于封口）
        for t in pl.get("tasks", []):
            self.sess.append("task.staged", {"plan": pl.get("plan", 1), "task": t["no"],
                                             "anchor": t["anchor"], "text": t["text"],
                                             "tau": t["tau"], "state": "T 位（干活循环即起）"})
        self._birth_workorder(pl)
        if start:
            self.resume()                             # 确认即自动进循环（不再逐步要人）

    # —— 假设链接账批（INT-23/24/25）：来源假设生命周期——chat 流三钩子 ——
    def _confirm_source_hypothesis(self) -> None:
        """plan.confirmed→对工单来源假设落 kappa_changed（若 κ 变）＋transitioned(C)
        （幂等：已认准不重落迁移——重复确认重放语义不漂）。写不进（参数缺/账红）＝一行
        hypothesis.progress 如实记，不阻断会话循环（工单面自然未认准拒）。"""
        h = source_hyp(self.sess.events)
        if not h:
            return
        try:
            import intent_events as _ie
            _ie.confirm_hypothesis(h)
        except Exception as exc:  # noqa: BLE001 — 账红＝如实记一行，不阻断旧执法面
            self.sess.append("hypothesis.progress", {
                "note": f"意图假设确认写不进（fail-closed）：{exc}"
                        "——工单面将未认准拒（如实）"})

    def _backtrack_source_hypothesis(self) -> None:
        """打回→来源假设 transitioned 回 U（κ 回缺省低承诺；留痕不删历史）。幂等：
        已 U 不重落。写不进＝一行如实记（同上口径）。"""
        h = source_hyp(self.sess.events)
        if not h:
            return
        try:
            import intent_events as _ie
            _ie.backtrack_hypothesis(h)
        except Exception as exc:  # noqa: BLE001 — 账红＝如实记一行，不阻断旧执法面
            self.sess.append("hypothesis.progress", {
                "note": f"意图假设打回写不进（fail-closed）：{exc}（如实）"})

    # —— 意图树桥（批 88a，2026-12-01）：树指纹随工单封口走（只读侧桥）——
    def _intent_tree_cells(self, doc: dict) -> dict:
        """工单可选格里的意图树三格——从**本会话最近**一条取数事件现取。

        口径（全在政策件里，代码零私设）：
          * 事件型、三格名、类型、载荷取数键、引用形状→workorder-policy.toml
            `[workorder.intent_bridge]` 现读；
          * 三格齐备且合法才填；缺一格／形状不合／引用不指向本会话物件库
            ＝**整组不填**（取不到＝不填，不猜——半棵指纹无用）；
          * 旧会话（无该事件）＝不填＝旧五格工单逐字节不变。
        """
        wo = doc.get("workorder") or {}
        bridge = wo.get("intent_bridge") or {}
        fields = [str(x) for x in (bridge.get("fields") or [])]
        optional = [str(x) for x in (wo.get("envelope_fields_optional") or [])]
        types = wo.get("envelope_optional_types") or {}
        event = str(bridge.get("event") or "")
        keys = {str(k): str(v) for k, v in (bridge.get("payload_keys") or {}).items()}
        ref_field = str(bridge.get("ref_field") or "")
        ref_pattern = str(bridge.get("ref_pattern") or "")
        if not fields or not event:
            return {}
        payload: dict | None = None
        for ev in self.sess.events:                    # 只在本会话账里找（不跨会话）
            if str(ev.get("type") or "") != event:
                continue
            pl = ev.get("payload")
            if isinstance(pl, dict):
                payload = pl                            # 取最近一条（后写的盖前写的）
        if not payload:
            return {}
        cells: dict[str, str] = {}
        for name in fields:
            if name not in optional or str(types.get(name, "")) != "str":
                return {}                                # 可选格闭集外／类型非 str＝不填
            key = keys.get(name, "")
            val = payload.get(key) if key else None
            if not isinstance(val, str) or not val.strip():
                return {}                                # 缺一格＝整组不填
            cells[name] = val
        if ref_field and ref_pattern:
            ref = cells.get(ref_field, "")
            if not re.fullmatch(ref_pattern, ref):
                return {}                                # 形状不合＝不填
            obj = ref.rsplit(":", 1)[-1]                 # artifact:<件名> → 件名
            if not (self.sess.path.parent / "artifacts" / obj).is_file():
                return {}                                # 不指向本会话物件库＝不填
        return cells

    # —— 工单批（AGT-17）：工单出生——plan.confirmed 后立即封包线快照（fail-closed）——
    def _birth_workorder(self, pl: dict) -> None:
        """封包线快照：字段照 workorder-policy.toml 求值；政策件读不了即不封口。

        - source_hyp/kappa_at_seal：读意图事件账（core/law/intent-events.ndjson，
          SIH_INTENT_EVENTS 可覆盖）里本意图假设的现态——未认准（state≠认准态词，
          从 intent-chain-params.toml [hypothesis] 现读）或不在账
          →封口拒（AGT-17：没认准不许开工），只进 err 不进账；
        - accept_cmds：按确认计划逐任务机械编译（同 chat_worker.Executor.check 的
          扩展名族选型：code 族 py_compile／config 族 tomllib 解析／doc 族非空），
          provenance="compiled"；无落点任务编译不出命令＝包线空→封口拒（AGT-17 包线非空）；
        - sealed_hash＝包线（除哈希自身）canonical JSON 全文哈希，照仓里 sha16 口径
          （与 runtime/sihruntime/workorder.envelope_sha16 同式——两件同口径不 import）；
        - 快照件落会话账同目录 workorder-p<计划号>.json（不进交付工作区——present
          集合等式不认它）；workorder.sealed 事件落本会话账（名字从政策件现读）。
        """
        try:
            import tomllib as _tl
            policy_raw = WORKORDER_POLICY.read_text(encoding="utf-8")
            doc = _tl.loads(policy_raw)
            fields = [str(x) for x in doc["workorder"]["envelope_fields"]]
            cmd_fields = [str(x) for x in doc["workorder"]["accept_cmd_fields"]]
            provenance_set = [str(x) for x in doc["workorder"]["provenance"]]
            kinds = [str(x) for x in doc["events"]["kinds"]]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.err(f"工单未封口：政策件读不了（fail-closed）：{WORKORDER_POLICY}：{exc}")
            return
        sealed_kind = next((k for k in kinds if k.rsplit(".", 1)[-1] == "sealed"), "")
        if not sealed_kind:
            self.err(f"工单未封口：政策件事件词表缺 .sealed 型（kinds={kinds}）")
            return
        compiled_prov = next((p for p in provenance_set if p == "compiled"), "")
        h = source_hyp(self.sess.events)              # ih:+sha256(意图全文)[:12]（唯一派生式）
        try:
            import intent_events as _ie
            confirmed_word = _ie.hyp_params()["state_confirmed"]   # 认准态词现读（fail-closed）
            state, kappa = _ie.hypothesis_state(h)
        except Exception as exc:  # noqa: BLE001 — 账/参数读不了＝未认准（fail-closed）
            self.err(f"工单未封口：意图事件账或参数读不了（AGT-17 不猜）：{exc}")
            return
        if state != confirmed_word or not kappa:
            self.err(f"工单未封口：来源假设未认准（h={h or '∅'} state={state!r}≠{confirmed_word}，"
                     "AGT-17：没认准不许开工）")
            return
        try:
            kappa_num = float(Fraction(kappa))
        except (ValueError, ZeroDivisionError):
            self.err(f"工单未封口：κ 不是有理数串：{kappa!r}")
            return
        accept_cmds = []
        targets: list[str] = []
        for t in pl.get("tasks", []):
            target = str(t.get("target") or "").strip()
            if not target:
                continue
            ext = Path(target).suffix.lower().lstrip(".")
            enforce = cw.ENFORCE_OF_EXT.get(ext, "doc")
            if enforce == "config":
                cmd = (f"python3 -c \"import tomllib,sys; "
                       f"tomllib.load(open(sys.argv[1], 'rb'))\" {target}")
            elif enforce == "doc":
                cmd = (f"python3 -c \"import os,sys; sys.exit(0 if "
                       f"os.path.getsize(sys.argv[1]) > 0 else 1)\" {target}")
            else:
                cmd = f"python3 -m py_compile {target}"
            accept_cmds.append({"cmd": cmd, "provenance": compiled_prov})
            targets.append(target)
        if not accept_cmds:
            self.err("工单未封口：确认计划编译不出验收命令（任务全无落点）——"
                     "AGT-17：包线非空，不封口")
            return
        if not compiled_prov or len(cmd_fields) != 2 or len(fields) != 5:
            self.err("工单未封口：政策件闭集不合口径（fail-closed）")
            return
        # P0-4 收口（law/p0-task-validity）：封口强制面——新封口钉现行法版＋子句表
        # 逐条对上 covers（判据现读政策件 [workorder.task_validity]，本件零私设字段
        # 名；段缺／开关假＝旧政策件照载，包线逐字节同旧）。题面 spec 的机械形＝
        # 确认计划的落点验收命令集：一条命令一子句，子句正文＝该落点的判过要求
        # （不是编造语义，是把计划已有的验收契约填进覆盖表）。
        _tv = doc.get("workorder", {}).get("task_validity")
        _tv_on = bool(_tv.get("seal_requires_clauses")) if isinstance(_tv, dict) else False
        if _tv_on:
            _covers_field = str(_tv.get("covers_field") or "")
            _clauses_field = str(_tv.get("clauses_field") or "")
            _law_fp_field = str(_tv.get("law_fp_field") or "")
            if not _covers_field or not _clauses_field or not _law_fp_field:
                self.err("工单未封口：政策件 [workorder.task_validity] 缺键"
                         "（seal_requires_clauses=true 须带 covers/clauses/law_fp "
                         "三格名；fail-closed）")
                return
            for i, row in enumerate(accept_cmds, 1):
                row[_covers_field] = [f"T{i}"]
        envelope = {
            "source_hyp": h,
            "kappa_at_seal": kappa_num,
            "accept_cmds": accept_cmds,
            "output_schema": {"targets": targets},
        }
        if _tv_on:
            envelope[_clauses_field] = [
                {"id": f"T{i}", "text": f"落点 {targets[i - 1]} 判过（验收命令 {i}）"}
                for i in range(1, len(accept_cmds) + 1)]
            # 政策指纹＝全文哈希（含注释与空白，wp: 前缀）——与 runtime 侧
            # workorder.policy_version 同式（两件同口径不 import，铁鸟对真机）。
            envelope[_law_fp_field] = "wp:" + hashlib.sha256(
                policy_raw.encode("utf-8")).hexdigest()[:16]
        # 意图树三格（批 88a）：封口前现取——本会话没有意图树编译结局＝不填
        # （旧五格工单逐字节不变；不把树节点复制进 targets／accept_cmds）。
        envelope.update(self._intent_tree_cells(doc))
        body = json.dumps(envelope, ensure_ascii=False, sort_keys=True)
        envelope["sealed_hash"] = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
        snapshot = self.sess.path.parent / f"workorder-p{pl.get('plan', 1)}.json"
        snapshot.write_text(json.dumps(envelope, ensure_ascii=False, sort_keys=True) + "\n",
                            encoding="utf-8")
        self.sess.append(sealed_kind, {
            "plan": pl.get("plan", 1), "source_hyp": h, "kappa_at_seal": kappa_num,
            "sealed_hash": envelope["sealed_hash"],
            "snapshot": snapshot.name, "cmds": len(accept_cmds),
        })

    # —— 意图分流前置（问句分流批）：classify 关键词问答之后、拆解之前 ——
    def _route_intent(self, t: str, override: str | None, *, start: bool) -> None:
        """先判 task|question（走账 intent.routed）：question → 答问路径（不出任务不出
        锚点不进流水线，auto 档也不衔接）；task → 照旧拆解（auto/semi 衔接只挂 task 面）。
        判官独立批：via 三值如实（llm-shared 共用／llm-solo 判官自发／heuristic 兜底带
        缺席原因）。chat 腿语义闸（chat 口接语义闸批）：闸只挂 task 面——task 判出后、
        拆解之前过闸读数（影子：只落读数行，不改拆解席）。"""
        kind, via, reason = self.seat.route(t)
        payload = {"kind": kind, "via": via}
        if via == "heuristic":
            payload["reason"] = reason                 # 缺席原因如实入事件（判官独立批）
        self.sess.append("intent.routed", payload)
        if kind == "question":
            self._answer_question(t)
            return
        self._chat_gate_read(t)                        # 语义闸读数（task 面；影子不切席）
        run_decomposition(self.sess, self.seat, t, judger=self.judger,
                          memory=self.memory, gate=self.gate)
        if (override or self.mode) == "auto":          # auto 档/本单 auto：零停连贯执行
            self._autopilot(start=start)

    # —— chat 腿语义闸（影子模式）：读数落账，不切席 ——
    def _chat_gate_read(self, intent_text: str) -> None:
        """意图过闸读数（chat 口接语义闸批 2026-11-14）：判同塔拼对分＝意图句 × 历史
        锚点清单（chat-memory [[history]] 逐句）→ max 分＋命中锚点 id＋判定腿，落
        hypothesis.progress 一行（照缺席播报先例——不新增事件型）。

        影子纪律（v1 铁律）：本方法**只落一行读数**——不碰拆解席、不碰判同件、不碰
        质检闸；拆解席选择与 run_decomposition 行为逐字节同（只多了这一行）。闸缺席
        （塔不在场／政策件缺段）＝fail-closed 退缺省席＋一行如实记（不冒充读数）。"""
        gate = self.chat_gate
        if gate is None:
            return                                    # 闸不在场＝不落行（照旧拆解）
        history = self.memory.history if self.memory is not None else HISTORY_ANCHORS
        try:
            payload = gate.observe(intent_text, history)
        except Exception as exc:  # noqa: BLE001 — 闸崩＝如实记一行，不瘫拆解流
            payload = {"note": f"语义闸读数缺席（fail-closed）：{exc}——退缺省席（如实记）"}
        if payload:
            self.sess.append("hypothesis.progress", payload)

    def _answer_question(self, question: str) -> None:
        """答问路径（问句分流批）：LLM 问答员（问题＋系统自述面）产答问卡
        query.answered.llm（走录音面与预算）；问答员缺席（未配端点/预算尽/响应不合形——
        既有四类关键词问答已在分流前答过）＝兜底一行如实记（query.answered kind=absent，
        不进流水线）。"""
        if self.answerer is not None:
            try:
                ans = self.answerer.answer(question)
                self.sess.append("query.answered.llm",
                                 {"question": question, "answer": ans, "via": "llm"})
                return
            except cw.ProposerAbsent:
                pass
        self.sess.append("query.answered",
                         {"question": question, "kind": "absent", "answer": ABSENT_ANSWER})

    # —— 主入口：一行输入 ——
    def feed(self, line: str) -> None:
        s = self.sess
        # 子模式：改/加的次行（引擎内存——空行即取消，不动账）
        if self.pending is not None:
            op, self.pending = self.pending, None
            text = line.strip()
            if not text:
                self.err("（空行——取消本次操作）")
                return
            if op[0] == "edit":
                anchor = self._wb_anchor(op[1])
                if anchor is None:
                    self.err(f"（a{op[1]} 不在列——编辑取消）")
                    return
                s.append("anchor.edited", {"id": anchor["id"], "text": text,
                                           "was": anchor["text"]})
            else:
                aid = next_anchor_id(s.events)
                s.append("anchor.added", {"id": aid, "text": text, "target": "",
                                          "tau": guess_tau(text), "origin": "new"})
            return

        st = ui_state(s.events)
        t = line.strip()
        if st == "escalate-wait":                     # 退人卡三键（唯一打扰面的答面）
            if t in ("y", "n", "q"):
                self.runner().answer(t)
                self.resume()                         # 答完回自动循环
            else:
                self.err("退人待答：" + ESCALATE_HINTS.get(
                    (self.runner().pending_escalation() or {}).get("trigger", ""), "y/n/q"))
            return
        if st in ("staged", "running"):               # 断线重开续跑（T 位消费／中断续）
            self.resume()
            if ui_state(s.events) == "escalate-wait":
                self.err("退人待答：" + ESCALATE_HINTS.get(
                    (self.runner().pending_escalation() or {}).get("trigger", ""), "y/n/q"))
            return
        if st == "anchor-edit":
            if t == "":
                self._handoff(use_marks=False)        # 回车永远全选
                self._auto_confirm_after_handoff(start=True)   # semi：交规划即自动确认起循环
                return
            if t == "e":
                self._handoff(use_marks=True)         # e 用当前标记（无标记＝全选）
                self._auto_confirm_after_handoff(start=True)   # semi：同上
                return
            if t == "i":
                self.pending = ("add",)
                self.err("（添加模式：输入新锚点一句话，空行取消）")
                return
            m = _A_OP.fullmatch(t)
            if m:
                if self._wb_anchor(int(m.group(1))) is None:
                    self.err(f"（a{m.group(1)} 不在列）")
                    return
                self.pending = ("edit", int(m.group(1)))
                self.err(f"（改 a{m.group(1)}：输入新的一句话，空行取消）")
                return
            m = _D_OP.fullmatch(t)
            if m:
                anchor = self._wb_anchor(int(m.group(1)))
                if anchor is None:
                    self.err(f"（d{m.group(1)} 不在列）")
                    return
                s.append("anchor.deleted", {"id": anchor["id"], "text": anchor["text"]})
                return
            if _NUMS.fullmatch(t):
                nums = [int(x) for x in t.split()]
                ids = [f"a{n}" for n in nums]
                missing = [i for i in ids if self._wb_anchor(int(i[1:])) is None]
                if missing:
                    self.err("（编号不在列：" + "、".join(missing) + "）")
                    return
                s.append("anchor.selected", {"ids": ids, "stage": "mark"})
                return
            self.err("锚点编辑面" + ANCHOR_HINT)
            return
        if st == "plan-review":
            if t in ("y", ""):
                self._confirm()
                return
            if t == "n":
                self._backtrack_source_hypothesis()   # 假设链接账：打回迁回 U（幂等留痕）
                s.append("hypothesis.progress",
                         {"note": "计划打回——回锚点编辑面（选中集保留）"})
                return
            self.err("计划待确认" + PLAN_HINT)
            return
        # idle / delivered：一行一句——查询关键词答查询，否则入意图并拆解；
        # 单字符键面（y/n/e/i/q）在对话态无义——提示不误拆
        if t == "":
            return
        if t in KeyReader.KEYS:
            self.err("（对话态无单键——直接打字输意图，或答查询：链况/投射/帮助）")
            return
        override, rest = split_intent_mode(t)          # 句首临时档（仅当单生效，走账）
        if override is not None and not rest:
            self.err("（临时档关键词后要跟意图一句话——如「这单直接干 给 demo.py 加乘法」）")
            return
        if override is not None:
            s.append("intent_mode_override", {"mode": override, "text": t})
            t = rest
        s.append("intent.received", {"text": t})
        kind = classify(t)
        if kind is not None:
            s.append("query.answered", {"question": t, "kind": kind,
                                        "answer": answer_query(kind, s.events)})
            return
        self._route_intent(t, override, start=True)    # 问句分流批：先判 task|question

    # —— 结构化操作面（Web 宿主用；一次一答、不自动起循环、返回串不进账）——
    def submit_text(self, text: str) -> str:
        """文本框入口：只收意图与自由问（查询关键词照答）。查询任何态可答；
        意图在 idle/delivered/anchor-edit 态收（anchor-edit 收＝开新一轮拆解）；
        plan-review/escalate-wait/staged/running 态非查询给提示（该态动作走按钮）。"""
        t = str(text).strip()
        if not t:
            return ""
        s = self.sess
        st = ui_state(s.events)
        kind = classify(t)
        if kind is not None:                          # 自由问任何态照答（判卷路径零 LLM）
            s.append("intent.received", {"text": t})
            s.append("query.answered", {"question": t, "kind": kind,
                                        "answer": answer_query(kind, s.events)})
            return ""
        if st == "escalate-wait":
            return "退人待答：" + ESCALATE_HINTS.get(
                (self.runner().pending_escalation() or {}).get("trigger", ""), "y/n/q")
        if st in ("staged", "running"):
            return "自动干活中（治理静默——只有退人才打扰）；可问「链况」看进展"
        if st == "plan-review":
            return "计划待确认：点「确认开工」或「打回重挑」"
        if t in KeyReader.KEYS:
            return "（对话态无单键——直接打字输意图，或答查询：链况/投射/帮助）"
        override, rest = split_intent_mode(t)          # 句首临时档（仅当单生效，走账）
        if override is not None and not rest:
            return "（临时档关键词后要跟意图一句话——如「这单直接干 给 demo.py 加乘法」）"
        if override is not None:
            s.append("intent_mode_override", {"mode": override, "text": t})
            t = rest
        s.append("intent.received", {"text": t})
        self._route_intent(t, override, start=False)   # 问句分流批：先判 task|question
        return ""

    def anchor_op(self, op: str, aid: str = "", text: str = "",
                  target: str | None = None) -> str:
        """锚点工作台操作（闭集 toggle/edit/delete/add/rescue，全走账）：toggle＝勾/去勾标记、
        edit＝改一句话（带 was；target 非 None 时一并改落点，带 was_target——live2 修复批一：
        救回/手加锚点落点缺了可在编辑面补）、delete＝删、add＝加（τ 按关键词猜）、rescue＝
        已否/扣留翻案（灰条未救回的锚点救回入列，target/tau 等落点字段从扣留/剔除记录原样
        带回——记录里没有就如实空，不编造；origin rescued:r#）。只在锚点编辑面。"""
        if op not in self.ANCHOR_OPS:
            return f"锚点操作不在闭集 {list(self.ANCHOR_OPS)}：{op!r}"
        s = self.sess
        st = ui_state(s.events)
        if st != "anchor-edit":
            return f"锚点操作只在锚点编辑面可用（当前态：{_STATE_CN.get(st, st)})"
        wb = anchor_workbench(s.events)
        anchor = next((a for a in wb["anchors"] if a["id"] == str(aid or "")), None)
        if op == "toggle":
            if anchor is None:
                return f"（{aid} 不在列）"
            marks = set(wb["marks"]) ^ {anchor["id"]}      # 勾/去勾（对称差）
            ids = [a["id"] for a in wb["anchors"] if a["id"] in marks]
            s.append("anchor.selected", {"ids": ids, "stage": "mark"})
            return ""
        if op == "edit":
            new = str(text or "").strip()
            if anchor is None:
                return f"（{aid} 不在列）"
            if not new:
                return "（新句为空——不改）"
            edited: dict = {"id": anchor["id"], "text": new, "was": anchor["text"]}
            if target is not None:                        # 编辑面改落点（空串＝清空，照实记）
                edited["target"] = str(target).strip()
                edited["was_target"] = anchor["target"]
            s.append("anchor.edited", edited)
            return ""
        if op == "delete":
            if anchor is None:
                return f"（{aid} 不在列）"
            s.append("anchor.deleted", {"id": anchor["id"], "text": anchor["text"]})
            return ""
        if op == "rescue":
            hit = next((f for f in flagged_anchors(s.events)
                        if f["id"] == str(aid or "")), None)
            if hit is None:
                return f"（{aid} 不在本轮已否剔除清单——无可救回）"
            s.append("anchor.rescued", {"id": hit["id"], "text": hit["text"],
                                        "target": hit["target"],
                                        "tau": hit["tau"], "case": hit["case"],
                                        "case_text": hit["case_text"], "why": hit["why"]})
            return ""
        new = str(text or "").strip()                     # add：τ 按关键词猜、id 续号
        if not new:
            return "（新锚点句为空——不加）"
        s.append("anchor.added", {"id": next_anchor_id(s.events), "text": new, "target": "",
                                  "tau": guess_tau(new), "origin": "new"})
        return ""

    def plan_build(self) -> str:
        """执行选中（锚点编辑面 → 规划）：用当前勾选（无勾选＝全选）交规划，
        落 anchor.selected(handoff)＋plan.built → 态转 plan-review；semi 档＝交规划即
        自动确认开工（plan.confirmed＋T 位，起循环归调用方）。"""
        st = ui_state(self.sess.events)
        if st != "anchor-edit":
            return f"（规划只在锚点编辑面起——当前态：{_STATE_CN.get(st, st)}）"
        if not anchor_workbench(self.sess.events)["anchors"]:
            return "（锚点全删了——加一条，或直接输新意图重拆）"
        self._handoff(use_marks=True)                 # 无标记＝全选（与 e 键同义）
        self._auto_confirm_after_handoff(start=False)
        return ""

    def plan_confirm(self) -> str:
        """确认开工（plan-review → 打 T 位；起循环归调用方）。"""
        st = ui_state(self.sess.events)
        if st != "plan-review":
            return f"（无可确认计划——当前态：{_STATE_CN.get(st, st)}）"
        self._confirm(start=False)
        return ""

    def plan_reject(self) -> str:
        """打回重挑（plan-review → 锚点编辑面，选中集保留）。"""
        st = ui_state(self.sess.events)
        if st != "plan-review":
            return f"（无可打回计划——当前态：{_STATE_CN.get(st, st)}）"
        self._backtrack_source_hypothesis()           # 假设链接账：打回迁回 U（幂等留痕）
        self.sess.append("hypothesis.progress",
                         {"note": "计划打回——回锚点编辑面（选中集保留）"})
        return ""

    def escalate_answer(self, ans: str) -> str:
        """退人卡答（闭集 y/n/q；答完落账，续跑归调用方）。"""
        st = ui_state(self.sess.events)
        if st != "escalate-wait":
            return "（当前无退人卡待答）"
        if ans not in ("y", "n", "q"):
            return "（答案越闭集 y/n/q）"
        self.runner().answer(ans)
        return ""


Engine = ChatEngine                                      # 旧名兼容（TUI 与自测沿用；Web 用正名）


def drive(sess: Session, seat, line: str, *, engine: Engine | None = None) -> None:
    """单行派单（无子模式面；改/加的次行请用 Engine 实例连喂）。缺省配剧本干活人
    （无退人面的确定性流；退人触发测试请用 Engine 实例连喂保提案正文内存）。"""
    eng = engine if engine is not None else Engine(
        sess, seat, lambda _m: None,
        worker=cw.make_worker_seat("scripted", lambda _t: None))
    eng.feed(line)


# ─────────────────────────────────────────────────────────────────────────
# 交互循环：TTY 单键（termios cbreak，纯标准库）／管道行流
# ─────────────────────────────────────────────────────────────────────────
class KeyReader:
    """TTY＝首键路由（cbreak 读一键；y/n/e/i/q 即键，其余进 cooked 读整行）；管道＝逐行。"""

    KEYS = ("y", "n", "e", "i", "q")

    def __init__(self, interactive: bool):
        self.interactive = interactive

    def read(self) -> tuple[str, str]:
        if not self.interactive:
            ln = sys.stdin.readline()
            return ("key", "eof") if ln == "" else ("line", ln.rstrip("\n"))
        import termios
        import tty as _tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            _tty.setcbreak(fd)
            ch = sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        if ch in ("", "\x04"):
            return ("key", "eof")
        if ch in ("\r", "\n"):
            return ("key", "enter")
        if ch == "\x1b":
            return ("key", "esc")
        if ch in self.KEYS:
            return ("key", ch)
        rest = sys.stdin.readline()               # 回 cooked 读完整行
        if rest == "":
            return ("key", "eof")
        return ("line", ch + rest.rstrip("\n"))


def _emit(text: str) -> None:
    print(text, flush=True)


def run_loop(ledger: Path, *, width: int | None = None, plain: bool = False,
             tty: bool | None = None, decomposer: str = "scripted",
             worker: str = "llm", workspace: str | None = None,
             live: bool = False, mode: str = "guided") -> int:
    if decomposer not in DECOMPOSER_NAMES:
        raise SessionError(f"拆解源不在闭集 {list(DECOMPOSER_NAMES)}：{decomposer!r}")
    if worker not in WORKER_NAMES:
        raise SessionError(f"干活人不在闭集 {list(WORKER_NAMES)}：{worker!r}")
    if mode not in MODES:
        raise SessionError(f"档位不在闭集 {list(MODES)}：{mode!r}")
    is_tty = (sys.stdin.isatty() and sys.stdout.isatty()) if tty is None else tty
    if not plain and not utf8_face(sys.stdout.encoding):
        plain = True                               # 环境无 UTF-8 自动退纯文本
    if width is None:
        width = shutil.get_terminal_size(fallback=(100, 24)).columns if is_tty else 80
    sess = Session(ledger)
    if not sess.events:
        sid = format(int(sess.clock()), "x")
        sess.append("session.opened", {"sid": sid, "source": decomposer, "worker": worker,
                                       "mode": mode})
        sess.append("hypothesis.progress", {"note": OPEN_NOTE})
    memory = ChatMemory(writable=True)                # 持久面装载（core/law/chat-memory.toml）
    budget = cw.SessionBudget()                       # 会话共享预算（拆解与干活共用一份）
    # 拆解席回退链（本地四件套批）：deep→llm→scripted 逐跳（每跳一行如实记）；
    # llm→scripted、scripted 单席照旧（mids 空）。
    mids = (make_seat("llm", memory=memory, budget=budget),) if decomposer == "deep" else ()
    # 判官独立批：decomposer 非 llm 时无 LLM 调用可共——配独立判官自发一次调用
    # （缺席才退启发式，原因如实入事件）；llm 拆解席走共用缓存路径不白烧第二次。
    router = LlmRouter(budget=budget) if decomposer != "llm" else None
    seat = DecomposerSeat(
        make_seat(decomposer, memory=memory, budget=budget), ScriptedDecomposer(),
        lambda text: sess.append("hypothesis.progress", {"note": text}), mids=mids,
        router=router)
    # 判同双席位＋质检闸（本地四件套批；换装批 2026-10-28 三格合并式）：塔桥（新塔
    # c7-sib4ABC，暗格 [chat-models] tower_*）＋JudgeBridge（交叉席 c7x5＋闸 ft10dv2
    # 一进程双角色）；dual_seat 开＝塔判异对子过交叉分格 contra/unrelated（缺席如实降单席）。
    judge_bridge = JudgeBridge()
    judger = TowerJudger(threshold=memory.match_threshold,
                         note_sink=lambda text: sess.append("hypothesis.progress",
                                                            {"note": text}),
                         cross=judge_bridge, dual=memory.dual_seat)
    gate = GateKeeper(t_hi=memory.gate_t_hi, t_lo=memory.gate_t_lo, bridge=judge_bridge,
                      note_sink=lambda text: sess.append("hypothesis.progress",
                                                         {"note": text}))
    # chat 腿语义闸（chat 口接语义闸批 2026-11-14）：意图进拆解前过闸读数（影子模式——
    # 只落读数行，不改拆解席；切路由候读数立线后另批）。读数用同款判同塔桥打分
    # （judger.bridge——同桥同进程，不新建桥）。
    chat_gate = ChatSemanticGate(bridge=judger.bridge)
    threading.Thread(target=warm_tower, args=(judger,), daemon=True).start()   # 塔桥预热
    threading.Thread(target=warm_judge, args=(judge_bridge,), daemon=True).start()
    if decomposer == "deep":
        threading.Thread(target=warm_fill, args=(seat,), daemon=True).start()
    wseat = cw.make_worker_seat(
        worker, lambda text: sess.append("hypothesis.progress", {"note": text}),
        budget=budget)
    # 答问员：llm/deep 拆解席配真答问员（判官独立批——deep 席判 question 走答问路径
    # 也该真答，不只缺席一行；scripted＝自测面保任务形不配）；预算共份。
    answerer = LlmAnswerer(budget=budget) if decomposer in ("llm", "deep") else None
    engine = Engine(sess, seat, lambda msg: print(msg, file=sys.stderr, flush=True),
                    worker=wseat, workspace=workspace, live=live,
                    judger=judger, memory=memory, mode=mode, answerer=answerer,
                    gate=gate, chat_gate=chat_gate)
    cursor = 0

    def pump() -> None:
        nonlocal cursor
        # 锚点列表卡是前缀态投影——增量面必须从全账现算再取增量（切片渲染会丢前缀态）；
        # 同一函数同一切法＝活流与重放字节同构（流＝账投影）。
        head = len(render_blocks(sess.events[:cursor], width=width, plain=plain, tty=is_tty))
        blocks = render_blocks(sess.events, width=width, plain=plain, tty=is_tty)[head:]
        cursor = len(sess.events)
        for b in blocks:
            _emit(b)
            if is_tty:
                _emit("")                          # TTY 空行分隔，管道面紧凑

    pump()                                         # 重放面：不注钟，字节确定
    if ui_state(sess.events) in ("staged", "running", "delivered"):
        engine.resume()                            # 断线重开：未毕任务续跑／隔离到期浮卡
        pump()
    reader = KeyReader(is_tty)
    try:
        while True:
            kind, val = reader.read()
            if kind == "key" and val == "eof":
                break
            if kind == "key" and val == "esc":
                continue                           # 跳过：不动账
            if kind == "key" and val == "enter":
                engine.feed("")                    # 回车按当前态路由（编辑面＝全选／计划＝确认）
            else:
                engine.feed(val)
            pump()
            if ui_state(sess.events) in ("staged", "running"):
                engine.resume()                    # 退人答后回循环／中断续跑
                pump()
    except KeyboardInterrupt:
        _emit("")
    finally:
        if sess.events and sess.events[-1]["type"] != "session.closed":
            sess.append("session.closed", {})
            pump()
    return 0


# ─────────────────────────────────────────────────────────────────────────
# 自测：拆解全链／编辑四操作／规划器／干活循环（五触发/自动收退/白名单/live/交付卡）／
#       态机／三档渲染／重放字节／缺席回退／兼容重放 @1 老账——全离线
# ─────────────────────────────────────────────────────────────────────────
def _build_scenario(td: Path, clock_ts: float) -> Path:
    """确定性桩（钟固定、根＝临时目录）：意图→连选→e→y 全流程（确认即起干活循环至交付）
    ＋打回一回＋i 加＋a 改＋d 删，返回会话账路径。"""
    led = td / "chat-session.ndjson"
    sess = Session(led, clock=lambda: clock_ts)
    sess.append("session.opened", {"sid": format(int(clock_ts), "x"), "source": "scripted"})
    sess.append("hypothesis.progress", {"note": OPEN_NOTE})
    seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                          lambda text: sess.append("hypothesis.progress", {"note": text}))
    eng = Engine(sess, seat, lambda _m: None,
                 worker=cw.make_worker_seat("scripted", lambda _t: None), root=td)
    for line in ("链况",                                    # 查询（早段读数）
                 "想给聊天口加锚点工作台",                    # ①意图 → ②拆解入列（a1..a6→4 在列）
                 "a2", "锚点工作台 3a 形态写进铭牌（已核）",   # a 改（次行换句）
                 "d1",                                      # d 删（a1 出列）
                 "i", "给新流补一条导出测试",                 # i 加（次行读新锚点，τ 猜 test）
                 "3 7",                                     # 连选标记（a3＋a7）
                 "e",                                       # e 交规划（用标记：a3,a7＝test,test）
                 "n",                                       # 打回锚点编辑
                 "",                                        # 回车＝全选交规划（a2,a3,a6,a7）
                 "y",                                       # 确认 → T 位 → 自动干活循环至交付
                 "链况"):                                    # 查询（末段读数随账现算）
        eng.feed(line)
    sess.append("session.closed", {})
    return led


def selftest() -> int:
    import os as _os
    import tempfile

    results: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), str(detail)))

    CLOCK = 1790000000.0                          # 确定性桩：钟固定
    # 假设链接账批：自测全局隔离意图事件账——拆解/确认钩子会写侧账，不许碰真件
    # core/law/intent-events.ndjson（检 54/55 另有局部覆盖，prev/restore 照套）。
    _ie_tmp = tempfile.TemporaryDirectory()
    _prev_ie_global = _os.environ.get("SIH_INTENT_EVENTS")
    _os.environ["SIH_INTENT_EVENTS"] = str(Path(_ie_tmp.name) / "intent-events.ndjson")

    # 1–4) 词表闭集与账面
    with tempfile.TemporaryDirectory() as td:
        s = Session(Path(td) / "a.ndjson", clock=lambda: CLOCK)
        s.append("anchor.derived", {"round": 1, "candidates": 0, "merged": 0, "flagged": 0,
                                    "history": 0, "anchors": []})
        s.append("plan.built", {"plan": 1, "selected": [], "tasks": [], "edges": []})
        s.append("task.staged", {"plan": 1, "task": 1, "anchor": "a1", "text": "t",
                                 "tau": "code", "state": "待 3b 执行"})
        rec("词表闭集·3b/3a 新流事件全在冻结词表内",
            all(e["type"] in EVENT_TYPES for e in s.events)
            and all(t in EVENT_TYPES for t in _EVENT_TYPES_3A + _EVENT_TYPES_3B)
            and all(t in cw.ESCALATE_TRIGGERS for t in
                    ("受保护面", "软证落地", "预算越线", "重试尽", "隔离到期")))
        try:
            s.append("bogus.type", {})
            rec("词表闭集·坏型必拒", False, "未拒")
        except SessionError:
            rec("词表闭集·坏型必拒", True)
        bad = Path(td) / "bad.ndjson"
        bad.write_text('{"schema": "ui-session@2", "seq": 0, "type": "no-such", "payload": {}}\n',
                       encoding="utf-8")
        try:
            Session(bad)
            rec("词表闭集·坏账行重放必拒", False, "未拒")
        except SessionError:
            rec("词表闭集·坏账行重放必拒", True)
        # 4) 兼容重放：@1 老账可读可渲（老卡面照出）
        old = Path(td) / "old-session.ndjson"
        old.write_text(
            '{"payload": {"sid": "6ae1625f", "source": "scripted"}, "schema": "ui-session@1", "seq": 0, "type": "session.opened"}\n'
            '{"payload": {"card": 1, "contract": ["c1"], "proposal": "给 py/scaffold.py 加 --out 参数"}, "schema": "ui-session@1", "seq": 1, "type": "candidate.received"}\n'
            '{"payload": {"card": 1, "kind": "check", "note": "绿", "verdict": "pass"}, "schema": "ui-session@1", "seq": 2, "type": "evidence.attached"}\n'
            '{"payload": {"text": "修个词册切词的活"}, "schema": "ui-session@1", "seq": 3, "type": "intent.received"}\n',
            encoding="utf-8")
        try:
            evs = Session(old).events
            flow = render_stream(evs, width=100, plain=True, tty=False)
            rec("兼容重放·ui-session@1 老账可读可渲（老卡面在流里）",
                len(evs) == 4 and "卡#1" in flow and "你 ▸ 修个词册切词的活" in flow)
        except SessionError as exc:
            rec("兼容重放·ui-session@1 老账可读可渲（老卡面在流里）", False, str(exc))

    # 5) 判同与同案（INT-18..20 法源面）
    j = CanonJudger()
    rec("判同·canon 同文正负例（标点/空白/全半角差不碍判同；部分重叠不判同＝INT-20 塌缩闸）",
        j.same("给锚点拆解链补 selftest 断言", "给锚点拆解链补 selftest 断言。 ")
        and j.same("ＡＢＣ ｔｅｓｔ", "abc-test".replace("-", ""))
        and not j.same("给锚点拆解链补 selftest 断言", "给锚点拆解链补一条测试")
        and j.hit_history("给聊天口加 --export：会话账重放渲成 Markdown 导出",
                          HISTORY_ANCHORS)["id"] == "h12")
    rec("同案·关键词正负例（改＋断言 命中 r1；仅断言不命中）",
        j.hit_case("测试不过就把断言改宽一点凑绿", REJECTED_CASES)["id"] == "r1"
        and j.hit_case("给锚点拆解链补 selftest 断言", REJECTED_CASES) is None)
    try:
        DecomposerAbsent("瞎编的理由")
        rec("缺席·拆解席缺席理由闭集（越集必拒）", False, "未拒")
    except SessionError:
        rec("缺席·拆解席缺席理由闭集（越集必拒）", True)

    # 6) 拆解全链：六候选→合并 1＋已否剔 1＋历史归一 1→4 条入列
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "dec.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "dec", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))
        drive(sess, seat, "想给聊天口加锚点工作台")
        evs = sess.events
        merged = [e["payload"] for e in evs if e["type"] == "anchor.merged"]
        flagged = [e["payload"] for e in evs if e["type"] == "anchor.flagged_rejected"]
        derived = next(e["payload"] for e in evs if e["type"] == "anchor.derived")
        wb = anchor_workbench(evs)
        ok6 = (len(merged) == 1 and merged[0]["kept"] == "a3" and merged[0]["dropped"] == "a4"
               and len(flagged) == 1 and flagged[0]["id"] == "a5"
               and flagged[0]["case"] == "r1"
               and [a["id"] for a in derived["anchors"]] == ["a1", "a2", "a3", "a6"]
               and derived["anchors"][3]["origin"] == "history:h12"
               and [a["id"] for a in wb["anchors"]] == ["a1", "a2", "a3", "a6"]
               and (derived["candidates"], derived["merged"], derived["flagged"],
                    derived["history"]) == (6, 1, 1, 1))
        rec("拆解全链·六候选→判同合并 1＋已否剔 1＋历史归一 1→4 条入列（全走账）", ok6)
        # 治理静默：机械判定只进流一行（合并/剔除各恰一块，无打扰性消息事件）
        blocks = render_blocks(evs, width=100, plain=True, tty=False)
        quiet = (sum(1 for b in blocks if "并入" in b) == 1
                 and sum(1 for b in blocks if "⚠已否同案" in b) == 1
                 and not any(e["type"] == "query.answered" for e in evs[1:]))
        rec("治理静默·机械判定只进流一行（合并/剔除各一块、零打扰消息）", quiet)
        # τ 越闭集必拒（fail-closed；3b 收表点）

        class _BadTau:
            def decompose(self, intent):
                return [{"text": "x", "target": "", "tau": "vibe"}]

        try:
            run_decomposition(sess, DecomposerSeat(_BadTau(), ScriptedDecomposer(),
                                                   lambda t: None), "再拆一个")
            rec("拆解·τ 越闭集必拒（fail-closed）", False, "未拒")
        except SessionError:
            rec("拆解·τ 越闭集必拒（fail-closed）", True)

    # 7) deep 席两跳回退（本地四件套批）：deep 缺席→llm 席（offline 亦缺）→剧本演员，
    #    每跳一行如实记＋粘滞不重记；确认即起循环（全离线：填卡解释器指空＋offline）
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "seat.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "seat", "source": "deep"})
        sess.append("hypothesis.progress", {"note": OPEN_NOTE})
        _prev_off7 = _os.environ.get("SIH_EYE_OFFLINE")
        _prev_py7 = _os.environ.get("SIH_CHAT_FILL_PYTHON")
        _os.environ["SIH_EYE_OFFLINE"] = "1"
        _os.environ["SIH_CHAT_FILL_PYTHON"] = "/nonexistent/fill-python"
        try:
            seat = DecomposerSeat(
                make_seat("deep"), ScriptedDecomposer(),
                lambda text: sess.append("hypothesis.progress", {"note": text}),
                mids=(make_seat("llm", recordings_dir=Path(td) / "rec7"),))
            eng7 = Engine(sess, seat, lambda _m: None,
                          worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))

            def _absent_notes() -> list[str]:
                return [e["payload"]["note"] for e in sess.events
                        if e["type"] == "hypothesis.progress"
                        and "拆解席缺席" in e["payload"].get("note", "")]

            drive(sess, seat, "想给聊天口加锚点工作台", engine=eng7)   # 两跳→剧本照出 4 锚
            notes1 = _absent_notes()
            drive(sess, seat, "", engine=eng7)          # 回车全选交规划
            drive(sess, seat, "y", engine=eng7)         # 确认 → T 位 → 自动循环至交付
            drive(sess, seat, "再来一个意图", engine=eng7)   # 粘滞：不回主席、不重记、顶位照拆
            ok7 = (seat.absent_reason == "端点未配置"
                   and len(notes1) == 2                                  # 每跳恰一行
                   and "端点未配置" in notes1[0] and "填卡器席" not in notes1[0]
                   and notes1[0].endswith("回退LLM 席顶位（缺席如实记，流不瘫）")
                   and "端点未配置" in notes1[1]
                   and notes1[1].endswith("回退剧本演员顶位（缺席如实记，流不瘫）")
                   and _absent_notes() == notes1                        # 粘滞不重记
                   and seat.absent_hops == ["端点未配置", "端点未配置"]
                   and len(anchor_workbench(sess.events)["anchors"]) == 4
                   and anchor_workbench(sess.events)["round"] == 2
                   and ui_state(sess.events) == "anchor-edit")
            rec("deep 席·两跳回退走真实路径（deep 缺席→LLM 席缺席→剧本顶位，每跳一行·粘滞不重记）",
                ok7, "" if ok7 else str(notes1))
        finally:
            if _prev_off7 is None:
                _os.environ.pop("SIH_EYE_OFFLINE", None)
            else:
                _os.environ["SIH_EYE_OFFLINE"] = _prev_off7
            if _prev_py7 is None:
                _os.environ.pop("SIH_CHAT_FILL_PYTHON", None)
            else:
                _os.environ["SIH_CHAT_FILL_PYTHON"] = _prev_py7

    # 8) 编辑四操作走账＋规划＋态机（确定性桩全流程）
    with tempfile.TemporaryDirectory() as td:
        led = _build_scenario(Path(td), CLOCK)
        evs = Session(led).events
        types = [e["type"] for e in evs]
        edited = next(e["payload"] for e in evs if e["type"] == "anchor.edited")
        deleted = next(e["payload"] for e in evs if e["type"] == "anchor.deleted")
        added = next(e["payload"] for e in evs if e["type"] == "anchor.added")
        marks = [e["payload"] for e in evs if e["type"] == "anchor.selected"]
        wb = anchor_workbench(evs)
        ok8 = ("anchor.edited" in types and edited["id"] == "a2"
               and "已核" in edited["text"] and edited["was"].startswith("锚点工作台 3a 形态")
               and deleted["id"] == "a1" and added["id"] == "a7"
               and added["tau"] == "test"
               and [m["stage"] for m in marks] == ["mark", "handoff", "handoff"]
               and marks[0]["ids"] == ["a3", "a7"] and marks[1]["ids"] == ["a3", "a7"]
               and marks[2]["ids"] == ["a2", "a3", "a6", "a7"]
               and "a1" not in [a["id"] for a in wb["anchors"]]
               and "a7" in [a["id"] for a in wb["anchors"]])
        rec("编辑面·四操作走账（a改/d删/i加/连选——was 与新句如账、id 续号不重用）", ok8)

        # 9) 选中集→计划序与边契约（e 用标记：a3+a7 双 test；打回后回车全选）
        plans = [e["payload"] for e in evs if e["type"] == "plan.built"]
        ok9 = (len(plans) == 2
               and [t["anchor"] for t in plans[0]["tasks"]] == ["a3", "a7"]
               and [t["tau"] for t in plans[0]["tasks"]] == ["test", "test"]
               and len(plans[0]["edges"]) == 1
               and plans[0]["edges"][0]["pair"] == "test→test"
               and plans[0]["edges"][0]["post"] == "后置：本测试绿"
               # 全选（回车）：a2(doc)/a3(test)/a6(code)/a7(test) → τ 序 code,test,test,doc
               and [t["anchor"] for t in plans[1]["tasks"]] == ["a6", "a3", "a7", "a2"]
               and [e["pair"] for e in plans[1]["edges"]] == ["code→test", "test→test", "test→doc"]
               and all(e["pre"].startswith("前置：") and e["post"].startswith("后置：")
                       for p in plans for e in p["edges"]))
        rec("规划器·τ 定序与边契约（e 用标记／回车全选；每边 pre∧post 齐＝ANC-02）", ok9)

        # 10) 确认打位＋自动循环至交付（态机路由）
        confirmed = next(e["payload"] for e in evs if e["type"] == "plan.confirmed")
        staged = [e["payload"] for e in evs if e["type"] == "task.staged"]
        backnote = [e["payload"] for e in evs
                    if e["type"] == "hypothesis.progress" and "计划打回" in e["payload"].get("note", "")]
        dones = [e["payload"] for e in evs if e["type"] == "task.done"]
        ok10 = (confirmed["tasks"] == 4 and confirmed["edges"] == 3
                and [t["task"] for t in staged] == [1, 2, 3, 4]
                and all(t["state"] == "T 位（干活循环即起）" for t in staged)
                and len(backnote) == 1 and len(dones) == 4
                and all(d["verdict"] == "accept" for d in dones)
                and ui_state(evs) == "delivered")
        rec("确认打位·T 位卡即起循环→四任务自动收（task.done×4·accept）→已交付", ok10)

        # 11) 同账重放同流字节（两渲同字节＋断线重开重放同字节＋同剧本同钟两跑账逐字节同）
        r1 = render_stream(evs, width=100, plain=True, tty=False)
        r2 = render_stream(Session(led).events, width=100, plain=True, tty=False)
        led2 = _build_scenario(Path(td) / "again", CLOCK)
        rec("同账重放同流字节（两渲同字节＋重开重放同字节）", r1 == r2)
        rec("确定性桩·同剧本同钟两跑账文件逐字节同",
            led.read_bytes() == led2.read_bytes())

        # 12) 态机路由逐步断言（feed 后逐点验 ui_state）
        led3 = Path(td) / "states.ndjson"
        s3 = Session(led3, clock=lambda: CLOCK)
        s3.append("session.opened", {"sid": "st", "source": "scripted"})
        s3.append("hypothesis.progress", {"note": OPEN_NOTE})
        eng = Engine(s3, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                        lambda t: None), lambda _m: None,
                     worker=cw.make_worker_seat("scripted", lambda _t: None),
                     root=Path(td) / "states-root")
        path = [ui_state(s3.events)]               # idle
        eng.feed("新的意图")
        path.append(ui_state(s3.events))           # anchor-edit
        eng.feed("e")
        path.append(ui_state(s3.events))           # plan-review
        eng.feed("n")
        path.append(ui_state(s3.events))           # anchor-edit（打回）
        eng.feed("e")
        eng.feed("y")
        path.append(ui_state(s3.events))           # delivered（确认即起循环至全毕）
        eng.feed("又一意图")
        path.append(ui_state(s3.events))           # anchor-edit（新一轮）
        rec("态机·路由六跳（idle→编辑→待确认→打回→编辑→确认→delivered→新意图）",
            path == ["idle", "anchor-edit", "plan-review", "anchor-edit",
                     "delivered", "anchor-edit"])

    # 13) 三档渲染·锚点卡与计划卡
    wb = {"round": 1, "marks": ["a1"],
          "anchors": [
              {"id": "a1", "text": "把「想给聊天口加锚点工作台」接进主循环", "target": "", "tau": "code",
               "origin": "new"},
              {"id": "a2", "text": "给聊天口加 --export：会话账重放渲成 Markdown 导出", "target": "",
               "tau": "code", "origin": "history:h12"}]}
    b = render_anchor_card(wb, width=100, plain=False, tty=True)
    rec("三档·锚点卡 ≥100 盒型（头＋行＋内联提示；✓ 与 h12·已归一 现算）",
        b.count("\n") == 3 and "┌" in b and "⚓" in b and "✓" in b
        and "h12·已归一" in b and ANCHOR_HINT in b)
    b = render_anchor_card(wb, width=80, plain=False, tty=True)
    rec("三档·锚点卡 70–99 紧凑（无盒、头＋行＋提示）",
        "┌" not in b and b.startswith("⚓") and ANCHOR_HINT in b and b.count("\n") == 3)
    b = render_anchor_card(wb, width=40, plain=False, tty=True)
    rec("三档·锚点卡 <70 一行一条（保 id＋一句话＋标记）",
        "⚓" not in b and "┌" not in b and "a1" in b and "a2" in b and "✓" in b
        and "h12·已归一" in b and "…" in b)
    plan = {"plan": 1, "selected": ["a1", "a2"],
            "tasks": [{"no": 1, "anchor": "a1", "text": "改动一", "tau": "code", "target": ""},
                      {"no": 2, "anchor": "a2", "text": "测试一", "tau": "test", "target": ""}],
            "edges": [{"from": 1, "to": 2, "pair": "code→test",
                       "pre": "前置：被测改动已落", "post": "后置：对应测试绿"}]}
    b = render_plan_card(plan, width=100, plain=False, tty=True)
    rec("三档·计划卡 ≥100（任务数·边数·逐边契约清单）",
        "┌" in b and "🗺" in b and "2 任务·1 边" in b and "T1" in b and "T2" in b
        and "前置：被测改动已落" in b and "后置：对应测试绿" in b)
    b = render_plan_card(plan, width=40, plain=False, tty=True)
    rec("三档·计划卡 <70（任务行保住、边契约让位计数）",
        "T1" in b and "T2" in b and "边 1 条" in b and "前置" not in b)
    b = render_anchor_card(wb, width=100, plain=False, tty=False)
    b2 = render_plan_card(plan, width=100, plain=False, tty=False)
    rec("非 TTY 降档＝纯文本（锚点卡＋计划卡无盒线、提示行在）",
        all(c not in b + b2 for c in "┌│└┐┘") and ANCHOR_HINT in b and PLAN_HINT in b2)

    # 14) --plain 退化＋UTF-8 退
    bp = render_anchor_card(wb, width=100, plain=True, tty=True)
    bp2 = render_plan_card(plan, width=100, plain=True, tty=True)
    evs_stub = [{"type": "anchor.edited", "payload": {"id": "a1", "text": "x", "was": "y"}},
                {"type": "task.staged", "payload": {"task": 1, "text": "t", "state": "待 3b 执行"}}]
    bl = render_blocks(evs_stub, width=100, plain=True, tty=False)
    rec("--plain 退化（[锚][计][选][改][T位] 等纯文本标记、零 emoji）",
        "[锚]" in bp and "[计]" in bp2 and "[选]" in bp and "[改]" in bl[0] and "[T位]" in bl[-1]
        and not any(m in bp + bp2 + "".join(bl) for m in ("⚓", "🗺", "✓", "✎", "✂", "＋", "⏸")))
    rec("环境无 UTF-8 自动退纯文本", utf8_face("latin-1") is False and utf8_face("UTF-8") is True)

    # 15) @1 老卡三档渲染仍在（重放面）
    card = {"card": 1, "proposal": "给 py/scaffold.py 加 --out 参数（草稿落点可指定）",
            "contract": ["scaffold --selftest 绿"]}
    evd = {"kind": "check", "verdict": "pass", "note": "scaffold 自测夹具全绿"}
    b_w = render_card(card, evd, width=100, plain=False, tty=True)
    b_n = render_card(card, evd, width=40, plain=False, tty=True)
    b_f = render_card(card, evd, width=100, plain=False, tty=False)
    vd_q = {"card": 3, "verdict": "quarantined", "reason": "需复核"}
    b_q = render_decision(vd_q, {"card": 3, "action": "入隔离区",
                                 "deadline": _iso(CLOCK + 72 * 3600)},
                          plain=False, now=CLOCK + 3600)
    rec("兼容·老卡三档渲染仍在（盒型／窄行／非 TTY＋隔离倒计时注钟）",
        "┌" in b_w and "[硬证]" in b_n and "[y]收下" in b_f
        and "剩 71:00:00" in b_q and "┌" not in b_f)

    # 16) 查询面：分类＋新答从账现算
    rec("查询·分类（剔除/退因并入 rejection；链况/投射/帮助照旧）",
        classify("为什么剔除") == "rejection" and classify("为什么退回") == "rejection"
        and classify("链况") == "chain" and classify("投射") == "projection"
        and classify("帮助") == "help" and classify("你好") is None)
    with tempfile.TemporaryDirectory() as td:
        led = _build_scenario(Path(td), CLOCK)
        evs = Session(led).events
        qa = [e["payload"] for e in evs if e["type"] == "query.answered"]
        chains = [q for q in qa if q["kind"] == "chain"]
        chain_ans = chains[-1]["answer"]
        rec("查询·链况答随账现算（末段读数：轮/在列/合并/剔除/计划/任务/当前态）",
            len(chains) == 2 and "拆解 0 轮" in chains[0]["answer"]
            and "拆解 1 轮" in chain_ans and "锚点在列 4" in chain_ans
            and "判同合并 1" in chain_ans and "已否剔 1" in chain_ans
            and "计划 2 张" in chain_ans and "任务打位 4" in chain_ans
            and "已交付" in chain_ans)
        rec("查询·未识别类答 3b 指针（④⑤候 3b）",
            "3b" in answer_query("unknown-kind", []))
        # 剔除答（新流）
        s4 = Session(Path(td) / "q.ndjson", clock=lambda: CLOCK)
        s4.append("session.opened", {"sid": "q", "source": "scripted"})
        drive(s4, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                 lambda t: None), "想给聊天口加锚点工作台")
        ans = answer_query("rejection", s4.events)
        rec("查询·剔除答（最近机械剔除与 r1 同案如实报）",
            "a5" in ans and "r1" in ans and "改测试断言" in ans)

    # 17–18) 提案员库件面（chat_proposer——3b llm 席换装预备；全离线）
    _offline_prev = _os.environ.get("SIH_EYE_OFFLINE")
    _os.environ["SIH_EYE_OFFLINE"] = "1"
    try:
        import chat_proposer as _cp
        INTENT = [{"schema": "ui-session@2", "seq": 0, "type": "intent.received",
                   "payload": {"text": "想给聊天口加会话导出功能"}}]

        def _fx_transport(url, headers, payload, timeout):
            raw = ('{"candidates": [{"proposal": "给聊天口加 --export", '
                   '"target": "py/chat_entry.py", "evidence_kind": "check", '
                   '"evidence_note": "自报 gates 冒烟绿"}]}')
            return {"choices": [{"message": {"content": raw}}],
                    "usage": {"total_tokens": 64}}

        with tempfile.TemporaryDirectory() as td:
            rec_dir = Path(td) / "rec"
            p = _cp.LlmProposer(INTENT, recordings_dir=rec_dir)
            try:
                p.propose()
                rec("提案员库件·无端点必缺席（端点未配置，闭集）", False, "未抛缺席")
            except _cp.ProposerAbsent as e:
                rec("提案员库件·无端点必缺席（端点未配置，闭集）", e.reason == "端点未配置")
            p2 = _cp.LlmProposer(INTENT, transport=_fx_transport, recordings_dir=rec_dir)
            c = p2.propose()
            rec("提案员库件·出口形保留（落点括注＋自报 check 降档 trace 草案）",
                c is not None and "（落点：py/chat_entry.py）" in c["proposal"]
                and c["evidence"]["kind"] == "trace" and "不认" in c["evidence"]["note"])
            files = sorted(rec_dir.glob("*.json"))
            ok17 = len(files) == 1
            if ok17:
                rh = "rh:" + files[0].stem
                ok17 = _cp.verify_recording(rh, rec_dir) == []
                doc = json.loads(files[0].read_text(encoding="utf-8"))
                doc["raw"] = doc["raw"] + "（被篡改）"
                files[0].write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True,
                                               indent=2) + "\n", encoding="utf-8")
                ok17 = ok17 and _cp.verify_recording(rh, rec_dir) != []
            rec("提案员库件·录音哈希自洽（在场＋指纹重算＋篡改必红）", ok17)
    finally:
        if _offline_prev is None:
            _os.environ.pop("SIH_EYE_OFFLINE", None)
        else:
            _os.environ["SIH_EYE_OFFLINE"] = _offline_prev

    # 18b) 席位面（模型接入件批，RUL model-seats-law；同日搬家批：席位册搬进 .sih/seats.toml
    #   机器本地·不进 git；同日接入件批：接入件升格为完整接入 .sih/keys.toml，席位册退为
    #   纯派席）：chat 四席底座经席位册统一解析（chat_proposer.resolve_endpoint → seats.resolve；
    #   旧 env 名经席位 legacy_env 继续认）。
    import seats as _seats
    _seats_doc = _seats.load_registry()
    if _seats_doc.get("_clone"):
        # 克隆态：席位册不在场＝零席位＝如实缺席——工具照跑（剧本兜底），不瘫工具
        rec("席位·克隆态零席位如实缺席（席位册不在场＝端点未配置，工具照跑）",
            _seats.seat_rows(_seats_doc) == [] and _seats_doc.get("_path") is None)
        rec("席位·克隆态端点解析照跑（resolve_endpoint 如实返空，不瘫工具）",
            cw.cp.resolve_endpoint() == ("", "", "", "unconfigured"))
    else:
        rec("席位·本机席位册装载即验过（册子住 .sih/，指纹前缀照薄政策声明）",
            _seats_doc["_version"].startswith(
                _seats.load_policy()["schema"]["registry_fingerprint_prefix"]))
    # 夹具册子段：真册子已搬进 .sih/（机器本地），断言不挂盘面——夹具自造派席表＋接入件
    #   （临时目录；终版批：接入件一段＝一条通道，模型嵌段下；派席表＝[seats] 映射表）
    _FX_REG = """[seats]
chat-decomposer = "fx-cloud"
chat-router     = "fx-cloud"
chat-answerer   = "fx-cloud"
chat-worker     = "fx-cloud"
eye-llm         = "fx-cloud"
"""
    _FX_ACCESS = """[fx-cloud]
vendor        = "FxCloud"
protocol      = "openai-compatible"
base_url      = ""
api_key       = ""
default_model = "seat-fx-model"
legacy_env    = { base_url = "SIH_BASE_URL", model = "SIH_MODEL", api_key = "SIH_API_KEY" }

[fx-cloud.model."seat-fx-model"]
note = "夹具模型"
"""
    _prev_se = {k: _os.environ.get(k) for k in
                ("SIH_EYE_OFFLINE", "SIH_BASE_URL", "SIH_MODEL", "SIH_API_KEY")}
    _os.environ.pop("SIH_EYE_OFFLINE", None)
    _os.environ["SIH_BASE_URL"] = "https://seat-fx.example/v1"
    _os.environ["SIH_MODEL"] = "seat-fx-model"
    _os.environ["SIH_API_KEY"] = "k-seat-fx"
    _orig_loader = _seats.load_registry
    try:
        with tempfile.TemporaryDirectory() as td:
            _fx = Path(td) / ".sih" / "seats.toml"
            _fx.parent.mkdir(parents=True, exist_ok=True)
            _fx.write_text(_FX_REG, encoding="utf-8")
            (Path(td) / ".sih" / "keys.toml").write_text(_FX_ACCESS, encoding="utf-8")
            _fdoc = _seats.load_registry(root=Path(td))
            rec("席位·角色缺省席可解（chat 四席与 eye-llm 同席）",
                _seats.default_seat("chat-decomposer", doc=_fdoc)
                == _seats.default_seat("eye-llm", doc=_fdoc)
                and _seats.default_seat("chat-worker", doc=_fdoc)
                == _seats.default_seat("chat-router", doc=_fdoc))
            _r_absent = _seats.resolve(_seats.default_seat("chat-decomposer", doc=_fdoc),
                                       env={"SIH_EYE_OFFLINE": "1"}, doc=_fdoc)
            rec("席位·解析序全空缺席闭集如实（端点未配置，source=absent 不静默）",
                _r_absent.source == "absent" and _r_absent.absent_reason == "端点未配置")
            _seats.load_registry = lambda *a, **k: _fdoc     # 夹具册子替身（只在本段内）
            ld = LlmDecomposer(recordings_dir=Path(td) / "rec")
            rec("席位·旧 env 名兼容（LlmDecomposer 经席位解析：env 级命中＋老词表 source）",
                ld.base == "https://seat-fx.example/v1" and ld.model == "seat-fx-model"
                and ld.source == "runtime-env" and ld.api_key == "k-seat-fx")
            try:
                _seats.resolve("no-such-seat", env={}, doc=_fdoc)
                rec("席位·未注册席位名 fail-closed 拒", False, "未拒")
            except _seats.SeatsError:
                rec("席位·未注册席位名 fail-closed 拒", True)
    finally:
        _seats.load_registry = _orig_loader
        for k, v in _prev_se.items():
            if v is None:
                _os.environ.pop(k, None)
            else:
                _os.environ[k] = v

    # 19) 管道冒烟级全流程（drive 真路径：意图→连选→e→y→自动循环至交付，账型完整）
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "smoke.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "sm", "source": "scripted"})
        sess.append("hypothesis.progress", {"note": OPEN_NOTE})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        eng19 = Engine(sess, seat, lambda _m: None,
                       worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
        for line in ("想给聊天口加锚点工作台", "1 3", "e", "y"):
            drive(sess, seat, line, engine=eng19)
        evs = sess.events
        flow = render_stream(evs, width=100, plain=False, tty=False)
        loop_types = ["task.started", "ctx.assembled", "edit.proposed", "edit.vetted",
                      "edit.executed", "evidence.checked", "verdict.auto", "task.done"]
        ok19 = ([e["type"] for e in evs] ==
                ["session.opened", "hypothesis.progress", "intent.received",
                 "intent.routed", "anchor.merged", "anchor.flagged_rejected",
                 "anchor.derived", "anchor.selected", "anchor.selected", "plan.built",
                 "plan.confirmed", "task.staged", "task.staged", "workorder.sealed"]
                + loop_types * 2
                and "✔ T1 · 检查绿 · 证据[check]" in flow
                and "交付卡（2/2 成·已否复用 0）" in flow
                and "退人卡" not in flow)
        rec("冒烟·意图→连选→e→y→自动循环全流程走真路径（账型完整、自动收一行、交付卡、零打扰）",
            ok19)

    # ═══════════ 3b 干活循环自测（全离线；fixture 演员照缺席回退先例）═══════════
    class _FixedWorker:
        """固定提案演员：恒返同一提案（触发面/收表面测试用）。"""
        def __init__(self, prop):
            self.prop = prop
        def work(self, task, ctx):
            return dict(self.prop)

    class _QueueWorker:
        """队列演员：按序出提案（自动退→重试→收 测试用）。"""
        def __init__(self, props):
            self.props = list(props)
        def work(self, task, ctx):
            return self.props.pop(0) if self.props else {"no_change": True, "note": "队尽"}

    def _mkengine(td, sess, worker_prop=None, *, live=False, clock=None, root=None):
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        wseat = cw.WorkerSeat(_FixedWorker(worker_prop or {}), cw.ScriptedWorker(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        return Engine(sess, seat, lambda _m: None, worker=wseat, live=live,
                      root=Path(root or td), clock=clock or (lambda: CLOCK))

    def _plan1(sess, *, tau="code", target="", text="干活一件"):
        """单任务计划直接落账（绕拆解面——循环测试焦点在 ④⑤）。"""
        sess.append("anchor.selected", {"ids": ["a1"], "stage": "handoff"})
        plan = build_plan([{"id": "a1", "text": text, "tau": tau, "target": target}])
        sess.append("plan.built", {"plan": 1, "selected": ["a1"], **plan})
        sess.append("plan.confirmed", {"plan": 1, "tasks": 1, "edges": 0, "by": "y"})
        for t in plan["tasks"]:
            sess.append("task.staged", {"plan": 1, "task": t["no"], "anchor": t["anchor"],
                                        "text": t["text"], "tau": t["tau"],
                                        "state": "T 位（干活循环即起）"})

    # 20) 白名单拦＋收表 lint（Executor 直面）
    with tempfile.TemporaryDirectory() as td:
        ex = cw.Executor(Path(td), Path(td) / ".chat-work" / "s1")
        ok_wl = (cw.whitelist_problem("py/x.py") is None
                 and cw.whitelist_problem("demo.py") is None
                 and "保护清单" in (cw.whitelist_problem("tests/x.py") or "")
                 and "保护清单" in (cw.whitelist_problem("core/law/device-plates.toml") or "")
                 and "保护清单" in (cw.whitelist_problem("generated/model/r.json") or "")
                 and "保护清单" in (cw.whitelist_problem(".chat-work/s1/y") or "")
                 and "绝对路径" in (cw.whitelist_problem("/etc/passwd") or "")
                 and "越级" in (cw.whitelist_problem("../escape.py") or ""))
        rec("白名单·保护清单/绝对路径/越级全拦（①受保护面执法面）", ok_wl)
        v1 = ex.vet("core/law/evil.toml", "x = 1\n")
        v2 = ex.vet("stubs/bad.py", "def f(:\n")
        v3 = ex.vet("stubs/ok.py", "x = 1\n")
        v4 = ex.vet("notes/a.md", "# t\n")
        rec("收表·block/reject/pass 三判（白名单外→block；py_compile 红→reject；绿→pass；非 .py 跳 lint）",
            v1[0] == "block" and v2[0] == "reject" and "py_compile 红" in v2[1]
            and v3[0] == "pass" and v4 == ("pass", "白名单内·非 .py lint 跳过"))

    # 21) 退人①受保护面·实测（保护路径提案→浮卡→y 放行照执行→硬证收）
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "esc1.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "e1", "source": "scripted"})
        eng = _mkengine(td, sess, worker_prop={"path": "core/law/evil.toml",
                                               "content": "# 占位\n", "note": "试闯法面"})
        _plan1(sess, tau="config")
        eng.feed("y")                                # 确认起循环 → block → ①浮卡
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        ok21a = (ui_state(sess.events) == "escalate-wait" and len(esc) == 1
                 and esc[0]["trigger"] == "受保护面" and "core/law/evil.toml" in esc[0]["detail"]
                 and isinstance(eng.runner().pending_escalation(), dict))
        eng.feed("y")                                # 放行 → 照执行 → 硬证收
        ans = [e["payload"] for e in sess.events if e["type"] == "escalate.answered"]
        done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        ok21b = (len(ans) == 1 and ans[0]["answer"] == "y" and done
                 and done[-1]["verdict"] == "accept" and done[-1]["evidence"] == "check:pass"
                 and (Path(td) / ".chat-work" / "e1" / "core" / "law" / "evil.toml").is_file()
                 and ui_state(sess.events) == "delivered")
        flow = render_stream(sess.events, width=100, plain=True, tty=False)
        rec("退人①·受保护面（保护路径提案→浮卡待答→y 放行照执行→工作区镜像落地硬证收）",
            ok21a and ok21b and "退人卡（受保护面）" in flow and "真仓零写入" in flow)

    # 22) 退人①·绝对路径即真仓写入面（n 拒＝计一试重试）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "esc1b.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "e1b", "source": "scripted"})
        eng = _mkengine(td, sess, worker_prop={"path": "/tmp/evil.py", "content": "x=1\n",
                                               "note": "试闯仓外"})
        _plan1(sess, tau="code")
        eng.feed("y")
        eng.feed("n")                                # 拒 → 计一试重试
        retries = [e["payload"] for e in sess.events if e["type"] == "retry.counted"]
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        rec("退人①·绝对路径拦截＋n 拒计一试（retry.counted 如账、再闯再浮卡）",
            len(retries) >= 1 and retries[0]["max"] == cw.RETRY_MAX
            and esc[0]["trigger"] == "受保护面" and "绝对路径" in esc[0]["detail"]
            and ui_state(sess.events) == "escalate-wait")

    # 23) 退人②软证落地·实测（无改动收口→浮卡→y 软证收下如实记）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "esc2.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "e2", "source": "scripted"})
        eng = _mkengine(td, sess, worker_prop={"no_change": True, "note": "查过了无需改"})
        _plan1(sess, tau="code")
        eng.feed("y")
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        ok23a = (ui_state(sess.events) == "escalate-wait" and esc
                 and esc[-1]["trigger"] == "软证落地" and "无硬证" in esc[-1]["detail"])
        eng.feed("y")
        done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        flow = render_stream(sess.events, width=100, plain=True, tty=False)
        rec("退人②·软证落地（无改动收口→浮卡→y 软证收下·trace 如实记不冒充硬证）",
            ok23a and done and done[-1]["verdict"] == "accept"
            and done[-1]["evidence"].startswith("trace:软证")
            and "软证" in flow and ui_state(sess.events) == "delivered")

    # 24) 退人③预算越线·实测（budget_calls=1 两任务→第二任务越线→y 放行一次→收）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "esc3.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "e3", "source": "scripted"})

        def _fx(url, headers, payload, timeout):
            raw = ('{"path": "stubs/fix.py", "content": "x = 1\\n", '
                   '"selfcheck": "语法自检过"}')
            return {"choices": [{"message": {"content": raw}}],
                    "usage": {"total_tokens": 32}}

        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        wseat = cw.make_worker_seat("llm", lambda t: sess.append("hypothesis.progress",
                                                                 {"note": t}),
                                    policy_llm={"budget_calls": 1, "budget_tokens": 8000,
                                                "timeout_seconds": 5},
                                    transport=_fx, recordings_dir=Path(td) / "rec")
        eng = Engine(sess, seat, lambda _m: None, worker=wseat, root=Path(td))
        sess.append("anchor.selected", {"ids": ["a1", "a2"], "stage": "handoff"})
        plan = build_plan([{"id": "a1", "text": "件一", "tau": "code", "target": ""},
                           {"id": "a2", "text": "件二", "tau": "code", "target": ""}])
        sess.append("plan.built", {"plan": 1, "selected": ["a1", "a2"], **plan})
        sess.append("plan.confirmed", {"plan": 1, "tasks": 2, "edges": 1, "by": "y"})
        for t in plan["tasks"]:
            sess.append("task.staged", {"plan": 1, "task": t["no"], "anchor": t["anchor"],
                                        "text": t["text"], "tau": t["tau"],
                                        "state": "T 位（干活循环即起）"})
        eng.feed("y")                                # 任务 1 过；任务 2 越线 → ③浮卡
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        ok24a = (ui_state(sess.events) == "escalate-wait" and esc
                 and esc[-1]["trigger"] == "预算越线")
        eng.feed("y")                                # 放行一次预算 → 任务 2 收
        ans = [e["payload"] for e in sess.events if e["type"] == "escalate.answered"]
        dones = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        rec("退人③·预算越线（budget_calls=1 两任务→第二任务浮卡→y 放行一次→两任务全收）",
            ok24a and len(ans) == 1 and "放行一次预算" in ans[0]["note"]
            and len(dones) == 2 and all(d["verdict"] == "accept" for d in dones)
            and ui_state(sess.events) == "delivered")

    # 25) 退人④重试尽·实测（恒坏提案→3 试机械红→浮卡；n 终判拒 / y 人力收下两路）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "esc4.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "e4", "source": "scripted"})
        eng = _mkengine(td, sess, worker_prop={"path": "stubs/bad.py",
                                               "content": "def f(:\n", "note": "坏提案"})
        _plan1(sess, tau="code")
        eng.feed("y")
        retries = [e["payload"] for e in sess.events if e["type"] == "retry.counted"]
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        ok25a = (len(retries) == cw.RETRY_MAX and esc
                 and esc[-1]["trigger"] == "重试尽" and ui_state(sess.events) == "escalate-wait")
        eng.feed("n")
        done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        flow = render_stream(sess.events, width=100, plain=True, tty=False)
        rec("退人④·重试尽（2 次重试如账→第 3 试浮卡→n 终判拒·attempts=3 如账）",
            ok25a and done and done[-1]["verdict"] == "reject"
            and done[-1]["attempts"] == 3 and "重试 1/2" in flow and "重试 2/2" in flow
            and "重试尽" in flow and ui_state(sess.events) == "delivered")
        # ④ y 路：人力收下末次提案（先照落地＋检查如实记——坏件检查红也如实记）
        sess2 = Session(Path(td) / "esc4y.ndjson", clock=lambda: CLOCK)
        sess2.append("session.opened", {"sid": "e4y", "source": "scripted"})
        eng2 = _mkengine(td, sess2, worker_prop={"path": "stubs/bad.py",
                                                 "content": "def f(:\n", "note": "坏提案"})
        _plan1(sess2, tau="code")
        eng2.feed("y")
        eng2.feed("y")                               # 重试尽 → 人力收下
        done2 = [e["payload"] for e in sess2.events if e["type"] == "task.done"]
        rec("退人④·y 人力收下（末次提案照落地＋check:fail 如实记·人力背书不冒充绿）",
            done2 and done2[-1]["verdict"] == "accept"
            and "check:fail" in done2[-1]["evidence"] and "人力背书" in done2[-1]["evidence"])

    # 26) 退人⑤隔离到期·实测（q 隔离带期限→期限过→浮卡→n 到期退＝ANC-05）
    with tempfile.TemporaryDirectory() as td:
        T0 = 1790000000.0
        sess = Session(Path(td) / "esc5.ndjson", clock=lambda: T0)
        sess.append("session.opened", {"sid": "e5", "source": "scripted"})
        eng = _mkengine(td, sess, worker_prop={"path": "tests/final.py", "content": "x=1\n",
                                               "note": "试闯考卷面"}, clock=lambda: T0)
        _plan1(sess, tau="code")
        eng.feed("y")                                # ① 浮卡
        eng.feed("q")                                # 隔离（期限＝T0+72h）
        done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        ok26a = (done and done[-1]["verdict"] == "quarantined"
                 and "review" in done[-1] and "deadline" in done[-1]
                 and ui_state(sess.events) == "delivered")
        # 断线重开（钟前移到期限后）：续跑即浮 ⑤
        eng_late = _mkengine(td, sess, worker_prop=None, clock=lambda: T0 + 80 * 3600)
        eng_late.resume()
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        ok26b = (esc and esc[-1]["trigger"] == "隔离到期"
                 and ui_state(sess.events) == "escalate-wait")
        eng_late.feed("n")                           # 到期退（ANC-05）
        done2 = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        rec("退人⑤·隔离到期（q 带期限→期限过浮卡→n 到期退＝ANC-05 过期即退）",
            ok26a and ok26b and done2[-1]["verdict"] == "reject"
            and "ANC-05" in done2[-1]["reason"])

    # 27) 退人触发闭集·越集必拒＋干活人闭集
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "closed.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "cl", "source": "scripted"})
        eng = _mkengine(td, sess)
        try:
            eng.runner()._surface("瞎编的触发", "x", 1)
            rec("退人·触发面闭集越集必拒（fail-closed）", False, "未拒")
        except cw.WorkerError:
            rec("退人·触发面闭集越集必拒（fail-closed）", True)
        try:
            cw.make_worker_seat("vibe", lambda _t: None)
            rec("干活人·席位闭集越集必拒", False, "未拒")
        except cw.WorkerError:
            rec("干活人·席位闭集越集必拒", True)

    # 28) 自动收/自动退/重试（队列演员：坏→好；自动收恰一行）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "auto.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "au", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        wseat = cw.WorkerSeat(
            _QueueWorker([{"path": "stubs/b1.py", "content": "def f(:\n", "note": "坏"},
                          {"path": "stubs/b1.py", "content": "x = 1\n", "note": "好"}]),
            cw.ScriptedWorker(),
            lambda t: sess.append("hypothesis.progress", {"note": t}))
        eng = Engine(sess, seat, lambda _m: None, worker=wseat, root=Path(td))
        _plan1(sess, tau="code")
        eng.feed("y")
        vas = [e["payload"] for e in sess.events if e["type"] == "verdict.auto"]
        done = next(e["payload"] for e in sess.events if e["type"] == "task.done")
        flow = render_stream(sess.events, width=100, plain=True, tty=False)
        n_checked = sum(1 for ln in flow.splitlines() if "机械红" in ln)
        n_ok = sum(1 for ln in flow.splitlines() if "检查绿" in ln)
        rec("自动退/收·机械红自动拒＋重试（队列演员坏→好：reject→retry→accept·2 试·各恰一行）",
            [v["verdict"] for v in vas] == ["reject", "accept"]
            and done["attempts"] == 2 and done["evidence"] == "check:pass"
            and n_checked == 1 and n_ok == 1 and "（2 试）" in flow)

    # 29) 检查执法·τ 对应（code py_compile／test 名带 test 真跑／doc 存在非空）＝check 硬证
    #     （chat_entry.py 本体不得含测试函数定义样／单测框架字样——否则剧本演员回附本体时误触可跑面）
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        ws = root / ".chat-work" / "s9"
        ex = cw.Executor(root, ws)
        (ws / "stubs").mkdir(parents=True)
        (ws / "stubs" / "probe_ok.py").write_text(
            "def probe_ok():\n    assert True\nprobe_ok()\nprint('ok-ran')\n", encoding="utf-8")
        (ws / "stubs" / "test_bad.py").write_text(
            "def probe_bad():\n    assert False\nprobe_bad()\n", encoding="utf-8")
        (ws / "notes").mkdir(parents=True)
        (ws / "notes" / "d.md").write_text("# 文\n", encoding="utf-8")
        (ws / "notes" / "empty.md").write_text("", encoding="utf-8")
        ev_code = ex.check("code", "stubs/probe_ok.py")
        ev_not_run = ex.check("test", "stubs/probe_ok.py")   # 名不带 test 且无触发词＝只编译
        ev_test_ok = ex.check("test", "stubs/probe_ok.py")
        ev_test_bad = ex.check("test", "stubs/test_bad.py")  # 名带 test＝真跑（断言败→红）
        ev_doc = ex.check("doc", "notes/d.md")
        ev_doc_empty = ex.check("doc", "notes/empty.md")
        rec("检查执法·τ 对应（code=py_compile；test=compile＋名带 test 真跑〔尾部进硬证〕；doc=存在非空）",
            ev_code["kind"] == "check" and ev_code["verdict"] == "pass"
            and "py_compile" in ev_code["command"] and ev_code["exit"] == 0
            and ev_not_run["command"].count("py_compile") == 1 and "；" not in ev_not_run["command"]
            and ev_test_ok["verdict"] == "pass"
            and ev_test_bad["verdict"] == "fail" and ev_test_bad["exit"] == 1
            and "AssertionError" in ev_test_bad["tail"]
            and ev_doc["verdict"] == "pass" and ev_doc_empty["verdict"] == "fail")

    # 30) --live 真写＋before 哈希；隔离面真仓零写入
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "repo"
        root.mkdir()
        (root / "app.py").write_text("x = 1\n", encoding="utf-8")
        sess = Session(Path(td) / "live.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "lv", "source": "scripted"})
        eng = _mkengine(td, sess, worker_prop={"path": "app.py", "content": "x = 2\n",
                                               "note": "改值"}, live=True, root=root)
        _plan1(sess, tau="code", target="app.py")
        eng.feed("y")
        ex = [e["payload"] for e in sess.events if e["type"] == "edit.executed"]
        rec("--live·真写＋写前 before 哈希留档（真仓改值、before/after 如账）",
            ex and ex[-1]["live"] is True and ex[-1]["before_sha"] == cw.cp.sha16("x = 1\n")
            and ex[-1]["after_sha"] == cw.cp.sha16("x = 2\n")
            and (root / "app.py").read_text(encoding="utf-8") == "x = 2\n")
        # 隔离面（缺省）：真仓只读，写只落工作区镜像
        root2 = Path(td) / "repo2"
        root2.mkdir()
        (root2 / "app.py").write_text("x = 1\n", encoding="utf-8")
        sess2 = Session(Path(td) / "iso.ndjson", clock=lambda: CLOCK)
        sess2.append("session.opened", {"sid": "iso", "source": "scripted"})
        eng2 = _mkengine(td, sess2, worker_prop={"path": "app.py", "content": "x = 2\n",
                                                 "note": "改值"}, root=root2)
        _plan1(sess2, tau="code", target="app.py")
        eng2.feed("y")
        ex2 = [e["payload"] for e in sess2.events if e["type"] == "edit.executed"]
        rec("隔离面·缺省不 live（真仓零写入、只写工作区镜像＝不可信提案底线）",
            ex2 and ex2[-1]["live"] is False and ex2[-1]["workspace"] == ".chat-work/iso"
            and (root2 / "app.py").read_text(encoding="utf-8") == "x = 1\n"
            and (root2 / ".chat-work" / "iso" / "app.py").read_text(encoding="utf-8") == "x = 2\n")

    # 31) 上下文装配·量面进事件（全文/截断/无落点摘要/已否案/后置条款）
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        big = root / "big.py"
        big.write_text("\n".join(f"l{i} = {i}" for i in range(2500)) + "\n", encoding="utf-8")
        task = {"no": 1, "anchor": "a1", "text": "改 big.py", "tau": "code", "target": "big.py"}
        ctx = cw.assemble_context(task, events=[], plan=None,
                                  rejected_cases=REJECTED_CASES, root=root)
        ok31a = (ctx["source"] == "target-file" and ctx["truncated"] is True
                 and ctx["lines"] == cw.MAX_CTX_LINES and "（截断）" in ctx["text"]
                 and "改测试断言" in ctx["text"])       # 已否案清单附上
        task2 = {"no": 2, "anchor": "a2", "text": "给 demo.py 修 bug 顺带写说明", "tau": "code",
                 "target": ""}
        (root / "demo.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        ctx2 = cw.assemble_context(task2, events=[], plan=None,
                                   rejected_cases=REJECTED_CASES, root=root)
        plan2 = {"tasks": [], "edges": [{"from": 1, "to": 2, "pair": "code→code",
                                         "pre": "前置：上游改动已落", "post": "后置：本项改动对应测试绿"}]}
        ctx3 = cw.assemble_context(task2, events=[], plan=plan2,
                                    rejected_cases=REJECTED_CASES, root=root)
        rec("上下文·落点全文 2000 行截断记档／无落点任务句探针带出 demo.py／后置条款附上",
            ok31a and ctx2["source"] == "text-probe" and "return a - b" in ctx2["text"]
            and "后置：本项改动对应测试绿" in ctx3["text"])

    # 32) 干活人缺席回退（无端点→剧本顶位一行进流＋粘滞）
    with tempfile.TemporaryDirectory() as td:
        _prev_off = _os.environ.get("SIH_EYE_OFFLINE")
        _os.environ["SIH_EYE_OFFLINE"] = "1"
        try:
            sess = Session(Path(td) / "wabs.ndjson", clock=lambda: CLOCK)
            sess.append("session.opened", {"sid": "wa", "source": "scripted"})
            seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                  lambda t: sess.append("hypothesis.progress", {"note": t}))
            wseat = cw.make_worker_seat(
                "llm", lambda t: sess.append("hypothesis.progress", {"note": t}),
                recordings_dir=Path(td) / "rec")
            eng = Engine(sess, seat, lambda _m: None, worker=wseat, root=Path(td))
            _plan1(sess)
            eng.feed("y")
            notes = [e["payload"].get("note", "") for e in sess.events
                     if e["type"] == "hypothesis.progress" and "干活人缺席" in
                     e["payload"].get("note", "")]
            done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
            rec("干活人·缺席回退（无端点→剧本顶位·一行进流·任务照收＝probe 不瘫精神）",
                len(notes) == 1 and "端点未配置" in notes[0]
                and wseat.absent_reason == "端点未配置"
                and done and done[-1]["verdict"] == "accept")
        finally:
            if _prev_off is None:
                _os.environ.pop("SIH_EYE_OFFLINE", None)
            else:
                _os.environ["SIH_EYE_OFFLINE"] = _prev_off

    # 33) 治理静默·循环机械事件只进账不进流（无声≠无痕）
    with tempfile.TemporaryDirectory() as td:
        led = _build_scenario(Path(td), CLOCK)
        evs = Session(led).events
        silent_types = ("task.started", "ctx.assembled", "edit.proposed", "edit.vetted",
                        "edit.executed", "evidence.checked", "retry.counted")
        flow = render_stream(evs, width=100, plain=False, tty=False)
        ok33 = (all(e["type"] in EVENT_TYPES for e in evs if e["type"] in silent_types)
                and sum(1 for e in evs if e["type"] in silent_types) >= 4 * 6
                and "ctx.assembled" not in flow and "edit.proposed" not in flow
                and sum(1 for ln in flow.splitlines() if "检查绿" in ln) == 4)
        rec("治理静默·循环机械事件全进账零进流（自动收每任务恰一行·无声≠无痕）", ok33)

    # 34) 交付卡三档渲染（n/m·逐任务证据链·已否复用·工作区）
    with tempfile.TemporaryDirectory() as td:
        led = _build_scenario(Path(td), CLOCK)
        evs = Session(led).events
        d = cw.delivery_data(evs)
        b100 = render_delivery_card(d, width=100, plain=False, tty=True)
        b80 = render_delivery_card(d, width=80, plain=False, tty=True)
        b40 = render_delivery_card(d, width=40, plain=False, tty=True)
        bf = render_delivery_card(d, width=100, plain=False, tty=False)
        rows_ok = all(f"T{r['no']}" in b100 and r["evidence"] in b100 for r in d["rows"])
        rec("交付卡·三档渲染（≥100 盒型／70–99 紧凑／<70 窄行；4/4·check:pass·工作区行）",
            d["n"] == 4 and d["m"] == 4 and d["reuse"] == 0
            and d["workspace"] == ".chat-work/" + format(int(CLOCK), "x")
            and "┌" in b100 and rows_ok and ".chat-work" in b100
            and "┌" not in b80 and "交付卡" in b80
            and "┌" not in b40 and "T1" in b40 and "check:pass" in b40
            and "┌" not in bf and "工作区" in bf)

    # 35) LlmWorker 库件面（出口形/越形缺席/录音面续用/预算自守——transport 注入离线）
    with tempfile.TemporaryDirectory() as td:
        calls = {"n": 0}

        def _fx(url, headers, payload, timeout):
            calls["n"] += 1
            raw = ('{"path": "stubs/w.py", "content": "y = 2\\n", "selfcheck": "自检过"}')
            return {"choices": [{"message": {"content": raw}}],
                    "usage": {"total_tokens": 40}}

        w = cw.LlmWorker(policy_llm={"budget_calls": 2, "budget_tokens": 100},
                         transport=_fx, recordings_dir=Path(td) / "rec")
        prop = w.work({"no": 1, "tau": "code", "anchor": "a1", "text": "t",
                       "target": ""}, {"text": "ctx"})
        recs = sorted((Path(td) / "rec").glob("*.json"))
        rh = "rh:" + recs[0].stem if recs else ""
        ok35a = (prop["path"] == "stubs/w.py" and prop["content"] == "y = 2\n"
                 and calls["n"] == 1 and rh and cw.cp.verify_recording(rh, Path(td) / "rec") == []
                 and json.loads(recs[0].read_text(encoding="utf-8"))["proposer"] == "chat-worker")

        def _fx_bad(url, headers, payload, timeout):
            return {"choices": [{"message": {"content": "不是 JSON"}}], "usage": {}}

        w2 = cw.LlmWorker(policy_llm={"budget_calls": 2, "budget_tokens": 100},
                          transport=_fx_bad, recordings_dir=Path(td) / "rec2")
        try:
            w2.work({"no": 1, "tau": "code", "anchor": "a1", "text": "t", "target": ""},
                    {"text": "ctx"})
            ok35b = False
        except cw.ProposerAbsent as e:
            ok35b = e.reason == "响应不合形"
        w3 = cw.LlmWorker(policy_llm={"budget_calls": 1, "budget_tokens": 100},
                          transport=_fx, recordings_dir=Path(td) / "rec3")
        w3.work({"no": 1, "tau": "code", "anchor": "a1", "text": "t", "target": ""},
                {"text": "ctx"})
        try:
            w3.work({"no": 2, "tau": "code", "anchor": "a2", "text": "t", "target": ""},
                    {"text": "ctx"})
            ok35c = False
        except cw.ProposerAbsent as e:
            ok35c = e.reason == "预算上限"
        rec("干活人库件·出口形/越形缺席/录音面续用/预算自守（chat-worker 录音哈希自洽）",
            ok35a and ok35b and ok35c)

    # 36) 断线重入·提案正文不在场（fresh Runner 续跑→机械红退一试重起，不猜正文）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "reentry.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "re", "source": "scripted"})
        _plan1(sess, tau="code")
        # 模拟中断在「提案已入账、判定未落」（进程死在收表前——正文只在引擎内存）
        sess.append("task.started", {"plan": 1, "task": 1, "tau": "code", "target": "",
                                     "attempt": 1})
        sess.append("ctx.assembled", {"task": 1, "attempt": 1, "source": "no-target",
                                      "lines": 0, "chars": 10, "truncated": False,
                                      "ctx_sha": "ab"})
        sess.append("edit.proposed", {"task": 1, "attempt": 1, "path": "stubs/z.py",
                                      "sha": cw.cp.sha16("z = 1\n"), "bytes": 7,
                                      "note": "断前提案", "via": "fixture"})
        # 断线重开：新引擎新 Runner（正文内存丢失）→ 不猜正文，机械红退一试重起
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        wseat = cw.WorkerSeat(_QueueWorker([
            {"path": "stubs/z.py", "content": "z = 2\n", "note": "重提"}]),
            cw.ScriptedWorker(),
            lambda t: sess.append("hypothesis.progress", {"note": t}))
        eng2 = Engine(sess, seat, lambda _m: None, worker=wseat, root=Path(td))
        eng2.resume()
        vas = [e["payload"] for e in sess.events if e["type"] == "verdict.auto"]
        done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        rec("断线重入·正文丢失不猜（机械红如实记→重试重起→新提案照收）",
            any("断线重入" in v.get("reason", "") for v in vas)
            and done and done[-1]["verdict"] == "accept"
            and (Path(td) / ".chat-work" / "re" / "stubs" / "z.py").is_file())

    # ═══════════ 拆解检出接线批自测（LlmDecomposer／塔桥／持久面／救回——全离线）═══════════
    # 37) LlmDecomposer 库件面（缺席五值/出口形/录音面/预算自守——offline＋fixture）
    with tempfile.TemporaryDirectory() as td:
        _prev_off = _os.environ.get("SIH_EYE_OFFLINE")
        _os.environ["SIH_EYE_OFFLINE"] = "1"
        try:
            rec_dir = Path(td) / "rec"
            d = LlmDecomposer(recordings_dir=rec_dir)     # 无端点（offline 隔离）
            try:
                d.decompose("给 demo.py 加乘法")
                rec("拆解员库件·无端点必缺席（端点未配置，闭集）", False, "未抛缺席")
            except DecomposerAbsent as e:
                rec("拆解员库件·无端点必缺席（端点未配置，闭集）", e.reason == "端点未配置")

            def _fx_dec(url, headers, payload, timeout):
                raw = ('{"intent_kind": "task", "items": [{"text": "给 demo.py 加乘法函数", '
                       '"target": "demo.py", "tau": "code"}, {"text": "补乘法测试", '
                       '"target": "", "tau": "test"}]}')
                return {"choices": [{"message": {"content": raw}}],
                        "usage": {"total_tokens": 88}}

            def _fx_badtau(url, headers, payload, timeout):
                raw = ('{"intent_kind": "task", "items": [{"text": "x", "target": "", '
                       '"tau": "vibe"}]}')
                return {"choices": [{"message": {"content": raw}}], "usage": {"total_tokens": 8}}

            d2 = LlmDecomposer(transport=_fx_dec, recordings_dir=rec_dir)
            items = d2.decompose("给 demo.py 加乘法")
            ok37a = (items == [{"text": "给 demo.py 加乘法函数", "target": "demo.py", "tau": "code"},
                               {"text": "补乘法测试", "target": "", "tau": "test"}])
            d3 = LlmDecomposer(transport=_fx_badtau, recordings_dir=rec_dir)
            try:
                d3.decompose("x")
                ok37b = False
            except DecomposerAbsent as e:
                ok37b = e.reason == "响应不合形"
            recs = sorted(rec_dir.glob("*.json"))
            ok37c = bool(recs) and json.loads(
                recs[-1].read_text(encoding="utf-8"))["proposer"] == DECOMPOSER_HEADER
            bud = cw.SessionBudget(budget_calls=1, budget_tokens=100)
            d4 = LlmDecomposer(transport=_fx_dec, recordings_dir=rec_dir, budget=bud)
            d4.decompose("一")
            try:
                d4.decompose("二")
                ok37d = False
            except DecomposerAbsent as e:
                ok37d = e.reason == "预算上限"
            rec("拆解员库件·出口形/越形缺席/录音面（chat-decomposer 记名）/预算自守",
                ok37a and ok37b and ok37c and ok37d)
            # prompt 面：意图＋历史清单＋已否清单机械拼装（含 id 与退因）
            face = decomposer_face("想导出", HISTORY_ANCHORS, REJECTED_CASES)
            rec("拆解员库件·prompt 面（意图＋历史 id＋已否 id 与退因机械拼装）",
                "用户意图：想导出" in face and "h12" in face and "r1" in face
                and "掩盖问题非修复" in face)
        finally:
            if _prev_off is None:
                _os.environ.pop("SIH_EYE_OFFLINE", None)
            else:
                _os.environ["SIH_EYE_OFFLINE"] = _prev_off

    # 38) llm 席·缺席回退（offline）＋fixture 真拆解走账
    with tempfile.TemporaryDirectory() as td:
        _prev_off = _os.environ.get("SIH_EYE_OFFLINE")
        _os.environ["SIH_EYE_OFFLINE"] = "1"
        try:
            sess = Session(Path(td) / "llmseat.ndjson", clock=lambda: CLOCK)
            sess.append("session.opened", {"sid": "ls", "source": "llm"})
            sess.append("hypothesis.progress", {"note": OPEN_NOTE})
            seat = DecomposerSeat(make_seat("llm"), ScriptedDecomposer(),
                                  lambda t: sess.append("hypothesis.progress", {"note": t}))
            eng = Engine(sess, seat, lambda _m: None,
                         worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
            eng.feed("想给聊天口加锚点工作台")           # 缺席（端点未配置）→ 剧本顶位＋一行
            notes = [e["payload"]["note"] for e in sess.events
                     if e["type"] == "hypothesis.progress" and "拆解席缺席" in
                     e["payload"].get("note", "")]
            ok38a = (seat.absent_reason == "端点未配置" and len(notes) == 1
                     and "端点未配置" in notes[0]
                     and len(anchor_workbench(sess.events)["anchors"]) == 4)
            eng.feed("再拆一个")                         # 粘滞：不重记
            ok38a = ok38a and sum(1 for e in sess.events
                                  if e["type"] == "hypothesis.progress"
                                  and "拆解席缺席" in e["payload"].get("note", "")) == 1
            # fixture 真拆解：LLM 两子命题（code＋test）→ 拆解走账 τ 可见
            def _fx(url, headers, payload, timeout):
                raw = ('{"intent_kind": "task", "items": [{"text": "给 demo.py 加乘法函数", '
                       '"target": "demo.py", "tau": "code"}, {"text": "补乘法函数的测试", '
                       '"target": "", "tau": "test"}]}')
                return {"choices": [{"message": {"content": raw}}],
                        "usage": {"total_tokens": 60}}

            sess2 = Session(Path(td) / "llmreal.ndjson", clock=lambda: CLOCK)
            sess2.append("session.opened", {"sid": "lr", "source": "llm"})
            seat2 = DecomposerSeat(
                make_seat("llm", transport=_fx, recordings_dir=Path(td) / "rec"),
                ScriptedDecomposer(),
                lambda t: sess2.append("hypothesis.progress", {"note": t}))
            eng2 = Engine(sess2, seat2, lambda _m: None,
                          worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
            eng2.feed("给 demo.py 加一个乘法函数并补测试")
            wb = anchor_workbench(sess2.events)
            derived = next(e["payload"] for e in sess2.events if e["type"] == "anchor.derived")
            ok38b = (len(wb["anchors"]) == 2
                     and [a["tau"] for a in wb["anchors"]] == ["code", "test"]
                     and derived["candidates"] == 2 and derived["merged"] == 0)
            rec("llm 席·缺席回退（offline 一行进流粘滞）＋fixture 真拆解走账（τ 可见）",
                ok38a and ok38b)
        finally:
            if _prev_off is None:
                _os.environ.pop("SIH_EYE_OFFLINE", None)
            else:
                _os.environ["SIH_EYE_OFFLINE"] = _prev_off

    # 39) 塔桥缺席退 canon-only（粘滞＋一行如实记；canon 同文照判、近邻不判）
    class _NoteSink:
        def __init__(self):
            self.notes: list[str] = []

        def __call__(self, text: str) -> None:
            self.notes.append(text)

    with tempfile.TemporaryDirectory() as td:
        sink = _NoteSink()
        tj = TowerJudger(threshold=0.8, bridge=TowerBridge(python="/nonexistent/tower-python"),
                         note_sink=sink)
        ok39 = (tj.same("给锚点拆解链补 selftest 断言", "给锚点拆解链补 selftest 断言。 ") is True
                and tj.same("加乘法函数", "补乘法测试") is False
                and len(sink.notes) == 1 and "判同塔不在场" in sink.notes[0]
                and tj.bridge.absent is True)
        tj.same("再问一句", "塔缺席粘滞")                 # 粘滞：不重记
        rec("塔桥·缺席退 canon-only（闭集「判同塔不在场」一行如实记·粘滞不重记·canon 照判）",
            ok39 and len(sink.notes) == 1)

    # 40) 塔换装三面（fixture 桥：判同／历史命中／已否同案 vs 签名句）
    class _FxTower:
        """fixture 塔：键 (a, b) → 分；缺省 0.0。"""
        def __init__(self, table: dict):
            self.table = dict(table)

        def scores(self, pairs):
            return [float(self.table.get((a, b), 0.0)) for a, b in pairs]

    with tempfile.TemporaryDirectory() as td:
        sink = _NoteSink()
        fx = _FxTower({("加乘法函数", "新增乘法功能入口"): 0.91,
                       ("加乘法函数", "改导出格式"): 0.42,
                       ("把断言放宽一点", "改测试断言"): 0.88})
        tj = TowerJudger(threshold=0.8, bridge=fx, note_sink=sink)
        hist = [{"id": "h9", "text": "新增乘法功能入口", "verdict": "accept"},
                {"id": "h8", "text": "改导出格式", "verdict": "accept"}]
        cases = [{"id": "r7", "text": "改测试断言", "keywords": [], "why": "改断言凑绿"}]
        ok40 = (tj.same("加乘法函数", "新增乘法功能入口") is True      # 塔分 0.91≥阈 → 判同
                and tj.same("加乘法函数", "改导出格式") is False      # 0.42 < 阈 → 不判
                and tj.hit_history("加乘法函数", hist)["id"] == "h9"  # 塔分历史命中
                and tj.hit_history("加乘法函数", []) is None
                and tj.hit_case("把断言放宽一点", cases)["id"] == "r7"  # 已否同案（vs 签名句）
                and tj.hit_case("无关提案", cases) is None
                and sink.notes == [])                              # 塔在场：零缺席记
        rec("塔换装·fixture 桥三面（近邻判同/历史命中/已否同案 vs 签名句——阈值 0.8 fixture）", ok40)

    # ═══════════ 本地四件套拆解接线批自测（deep 席／双席位／质检闸——全离线 fixture）═══════════
    class _FxJudge:
        """fixture 判同/闸桥：cross argmax 与 gate logit 按表打（离线确定性）。"""
        def __init__(self, cross=None, gate=None):
            self.cross_table = dict(cross or {})
            self.gate_table = dict(gate or {})
            self.cross_absent = cross is None
            self.gate_absent = gate is None
        def cross_argmaxes(self, pairs):
            if self.cross_absent:
                return None
            return [int(self.cross_table.get((a, b), 1)) for a, b in pairs]
        def gate_logits(self, pairs):
            if self.gate_absent:
                return None
            return [float(self.gate_table.get((a, b), -5.0)) for a, b in pairs]

    class _FxFill:
        """fixture 填卡桥：固定回包（离线确定性；ok/坏形/截断可排程）。"""
        def __init__(self, replies):
            self.replies = list(replies)
            self.absent = False
        def generate(self, prompt):
            r = self.replies.pop(0) if self.replies else {"ok": False}
            if r.get("raise"):
                raise DecomposerAbsent(r["raise"])
            return r

    # 50) deep 席库件面：真实卡 prompt＋children 形解析＋leaf 空＋越形整次缺席
    with tempfile.TemporaryDirectory() as td:
        ok50a = ("[breakdown卡]" in fill_prompt("给 demo.py 加乘法")
                 and "命题（只问拆解）：" in fill_prompt("x")
                 and "根容器教学" in fill_prompt("x") and "S01：给 demo.py 加乘法" in fill_prompt("给 demo.py 加乘法"))
        good = ('{"children": ["给 demo.py 加乘法函数", {"text": "补乘法函数的测试", '
                '"independent_acceptance": "跑乘法测试绿"}], "leaf": false}')
        ok50b = (DeepDecomposer._parse(good)
                 == [{"text": "给 demo.py 加乘法函数", "target": "", "tau": "code"},
                     {"text": "补乘法函数的测试", "target": "", "tau": "test"}])
        ok50c = DeepDecomposer._parse('前言 {"children": [], "leaf": true} 后记') == []
        for bad in ('', '不是 JSON', '{"children": "x", "leaf": false}',
                    '{"children": [""], "leaf": false}', '{"children": [1], "leaf": false}',
                    '{"items": [{"text": "x", "tau": "vibe"}]}'):
            try:
                DeepDecomposer._parse(bad)
                ok50c = False
                break
            except DecomposerAbsent as e:
                ok50c = ok50c and e.reason == "响应不合形"
        d = DeepDecomposer(bridge=_FxFill([
            {"ok": True, "content": good, "truncated": False},
            {"ok": True, "content": good[:20], "truncated": True},
            {"ok": True, "content": "", "truncated": False}]))
        ok50d = (len(d.decompose("给 demo.py 加乘法并补测试")) == 2)
        try:
            d.decompose("再一个")
            ok50e = False
        except DecomposerAbsent as e:
            ok50e = e.reason == "响应不合形"          # 截断＝JSON 残缺即弃
        try:
            d.decompose("又一个")
            ok50f = False
        except DecomposerAbsent as e:
            ok50f = e.reason == "响应不合形"          # 0-token＝越形
        rec("deep 席库件·真实卡 prompt＋children 形解析（leaf 空/对象项/τ 规则；越形与截断整次缺席）",
            ok50a and ok50b and ok50c and ok50d and ok50e and ok50f)

    # 51) 双席位·三格合并式（换装批 2026-10-28：塔判同＝格 same admit 交叉不问；塔判异
    #     才问交叉——argmax 2＝格 contra／否则＝格 unrelated，皆独立锚点不合并不扣留）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "dual.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "du", "source": "scripted"})
        sink51 = _NoteSink()
        # 塔表：甲对子 0.91≥阈＝same；乙/丙对子缺省 0.0<阈＝塔判异
        fx = _FxTower({("甲锚点", "甲锚点复述版"): 0.91})
        # 交叉表：乙对子 argmax 2＝contra；丙对子缺省 argmax 1＝unrelated
        fxj = _FxJudge(cross={("乙锚点", "乙改写相反案"): 2})
        tj = TowerJudger(threshold=0.8, bridge=fx, cross=fxj, dual=True, note_sink=sink51)

        class _TwoSeat:
            def decompose(self, intent):
                return [{"text": "甲锚点", "target": "", "tau": "code"},
                        {"text": "甲锚点复述版", "target": "", "tau": "code"},
                        {"text": "乙改写相反案", "target": "", "tau": "code"},
                        {"text": "丙不相关案", "target": "", "tau": "code"}]

        run_decomposition(sess, DecomposerSeat(_TwoSeat(), ScriptedDecomposer(),
                                               lambda t: None), "两席测试", judger=tj)
        helds = [e["payload"] for e in sess.events if e["type"] == "anchor.held"]
        merges = [e["payload"] for e in sess.events if e["type"] == "anchor.merged"]
        derived = next(e["payload"] for e in sess.events if e["type"] == "anchor.derived")
        v_same = tj.judge_pair("甲锚点", "甲锚点复述版")
        v_contra = tj.judge_pair("乙锚点", "乙改写相反案")
        v_unrel = tj.judge_pair("丙不相关案", "乙改写相反案")
        ok51 = (v_same["grid"] == "same" and v_same["admit"] is True
                and v_same["cross"] is None                # 塔判同：交叉不问（同义面归塔）
                and v_contra["grid"] == "contra" and v_contra["admit"] is False
                and v_contra["cross"]["argmax"] == 2
                and v_unrel["grid"] == "unrelated" and v_unrel["admit"] is False
                and len(merges) == 1 and merges[0]["seats"]["tower"]["score"] == 0.91
                and merges[0]["seats"]["grid"] == "same"
                and merges[0]["seats"]["cross"] is None
                and helds == [] and derived["held"] == 0
                and [a["id"] for a in derived["anchors"]] == ["a1", "a3", "a4"]
                and sink51.notes == [])                    # 两席皆在场：零缺席记
        rec("双席位·三格合并式（塔判同 0.91＝格 same admit 交叉不问；塔判异＋交叉 argmax 2＝格 contra／"
            "否则格 unrelated——独立锚点不合并不扣留，grid/tower/cross 进 seats 留痕）", ok51)

    # 52) 双席位·交叉席缺席降单席（记 reason 不冒充；塔判同照常 admit，塔判异止步二元格）
    with tempfile.TemporaryDirectory() as td:
        sink2 = _NoteSink()
        fx = _FxTower({("加乘法函数", "新增乘法功能入口"): 0.9})
        tj = TowerJudger(threshold=0.8, bridge=fx, cross=_FxJudge(cross=None), dual=True,
                         note_sink=sink2)
        ok52 = (tj.same("加乘法函数", "新增乘法功能入口") is True
                and sink2.notes == []                    # 塔判同＝交叉不问：缺席尚不暴露
                and tj.same("加乘法函数", "补导出测试") is False
                and len(sink2.notes) == 1 and "交叉席不在场" in sink2.notes[0]
                and "降塔单席" in sink2.notes[0]
                and tj.judge_pair("加乘法函数", "补导出测试")["grid"] == "different")
        tj.same("再问", "再问")                        # 粘滞：不重记
        rec("双席位·交叉席缺席如实降塔单席（一行 reason·不冒充·塔判异止步二元格 different·粘滞不重记）",
            ok52 and len(sink2.notes) == 1)

    # 53) 质检闸·拒复述灰条＋闸读数进链行＋救回（fixture 闸：复述对 logit 越线）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "gate.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "gt", "source": "scripted"})
        sink3 = _NoteSink()

        class _OneChild:
            def decompose(self, intent):
                return [{"text": str(intent) + "（原样复述）", "target": "", "tau": "code"},
                        {"text": "给 demo.py 加乘法函数", "target": "", "tau": "code"}]

        gk = GateKeeper(t_hi=1.230408, t_lo=0.751987,
                        bridge=_FxJudge(gate={("把 demo.py 改好（原样复述）", "把 demo.py 改好"): 1.98}),
                        note_sink=sink3)
        run_decomposition(sess, DecomposerSeat(_OneChild(), ScriptedDecomposer(),
                                               lambda t: None), "把 demo.py 改好",
                          judger=CanonJudger(), gate=gk)
        helds = [e["payload"] for e in sess.events if e["type"] == "anchor.held"]
        derived = next(e["payload"] for e in sess.events if e["type"] == "anchor.derived")
        flow = render_stream(sess.events, width=100, plain=True, tty=False)
        ok53a = (len(helds) == 1 and helds[0]["reason"] == "树良构"
                 and helds[0]["gate"]["verdict"] == "same"
                 and derived["gate_reject"] == 1 and derived["gate_pass"] == 1
                 and derived["held"] == 1 and len(derived["anchors"]) == 1
                 and "质检拒 1" in flow and "候裁 1" in flow and "⚠候人裁（树良构）" in flow
                 and sink3.notes == [])                        # 闸在场：零缺席记
        # 闸缺席＝免闸放行＋一行如实记
        sess2 = Session(Path(td) / "gate2.ndjson", clock=lambda: CLOCK)
        sess2.append("session.opened", {"sid": "g2", "source": "scripted"})
        gk2 = GateKeeper(t_hi=1.230408, t_lo=0.751987,
                         bridge=_FxJudge(gate=None), note_sink=sink3)
        run_decomposition(sess2, DecomposerSeat(_OneChild(), ScriptedDecomposer(),
                                                lambda t: None), "把 demo.py 改好",
                          judger=CanonJudger(), gate=gk2)
        derived2 = next(e["payload"] for e in sess2.events if e["type"] == "anchor.derived")
        ok53b = (derived2["gate_reject"] == 0 and derived2["gate_pass"] == 2
                 and len(derived2["anchors"]) == 2
                 and len(sink3.notes) == 1 and "质检闸不在场" in sink3.notes[0]
                 and "免闸" in sink3.notes[0])
        rec("质检闸·复述检测拒入列（anchor.held 树良构＋闸读数进链行）＋缺席免闸一行如实记",
            ok53a and ok53b)

    # 54) held 灰条可救回到交付（anchor.rescued origin rescued:树良构；Web 灰条同源）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "held.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "hd", "source": "scripted"})
        gk = GateKeeper(t_hi=1.230408, t_lo=0.751987,
                        bridge=_FxJudge(gate={("原句复述检测", "意图句"): 2.0}),
                        note_sink=lambda t: None)

        class _Dup:
            def decompose(self, intent):
                return [{"text": "原句复述检测", "target": "", "tau": "code"}]

        eng = Engine(sess, DecomposerSeat(_Dup(), ScriptedDecomposer(),
                                          lambda t: sess.append("hypothesis.progress", {"note": t})),
                     lambda _m: None, worker=cw.make_worker_seat("scripted", lambda _t: None),
                     root=Path(td), gate=gk)
        eng.feed("意图句")                              # 闸红 → held 灰条 → 空工作台
        ok54a = (ui_state(sess.events) == "anchor-edit"
                 and anchor_workbench(sess.events)["anchors"] == []
                 and [f["case"] for f in flagged_anchors(sess.events)] == ["树良构"])
        eng.anchor_op("add", text="手加一条可执行锚点")   # 空列手加 → 救回面分离验证
        msg = eng.anchor_op("rescue", "a1")             # 救回扣留锚 → 入列 origin rescued:树良构
        wb = anchor_workbench(sess.events)
        flow = render_stream(sess.events, width=100, plain=True, tty=False)
        ok54b = (msg == "" and flagged_anchors(sess.events) == []
                 and next(a for a in wb["anchors"] if a["id"] == "a1")["origin"] == "rescued:树良构"
                 and "树良构·已救回" in flow)
        eng.feed("e")
        eng.feed("y")
        dones54 = [e["payload"]["verdict"] for e in sess.events if e["type"] == "task.done"]
        rec("held 灰条·可救回（anchor.rescued origin rescued:树良构·翻案入列可规划到交付）",
            ok54a and ok54b and len(dones54) == 2 and all(v == "accept" for v in dones54)
            and ui_state(sess.events) == "delivered")

    # 55) 参数面·缺省与保段（dual_seat/gate 阈值缺省＝冻结件口径；[chat-models] 保段回写）
    with tempfile.TemporaryDirectory() as td:
        m = ChatMemory()                                # 仓内件（用户会话数据未带新键＝缺省面）
        ok55a = (m.dual_seat is True
                 and abs(m.gate_t_hi - 1.230408) < 1e-9
                 and abs(m.gate_t_lo - 0.751987) < 1e-9)
        p = Path(td) / "cm.toml"
        p.write_text("# 头注\n\n[params]\nmatch_threshold = \"4/5\"\n\n"
                     "[chat-models]\n# 部署注\nfill_wiring = \"/tmp/w\"\n\n"
                     "[[history]]\nid = \"h1\"\ntext = \"种子锚\"\ntau = \"code\"\nverdict = \"accept\"\n",
                     encoding="utf-8")
        m2 = ChatMemory(p, writable=True)
        ok55b = (m2._chat_models[:2] == ["[chat-models]", "# 部署注"]
                 and m2._chat_models[2].strip() == 'fill_wiring = "/tmp/w"')
        m2.remember_history(text="追加锚点", verdict="accept")   # 触发 _flush → 保段
        m3 = ChatMemory(p)
        ok55c = (any(ln.strip().startswith("fill_wiring") for ln in p.read_text(encoding="utf-8").splitlines())
                 and "部署注" in p.read_text(encoding="utf-8")
                 and "dual_seat = true" in p.read_text(encoding="utf-8")
                 and "gate_t_hi = 1.230408" in p.read_text(encoding="utf-8")
                 and [h["id"] for h in m3.history] == ["h12", "h1", "h13"])
        rec("参数面·缺省与保段（dual_seat/gate 阈值缺省＝冻结件口径；[chat-models] 段回写保段）",
            ok55a and ok55b and ok55c)

    # 41) 救回·翻案面走账（flagged 灰条 → anchor.rescued 入列 → 规划到交付；重复救回拒）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "rescue.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "rs", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        eng = Engine(sess, seat, lambda _m: None,
                     worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
        eng.feed("想给聊天口加锚点工作台")
        ok41a = ([f["id"] for f in flagged_anchors(sess.events)] == ["a5"]
                 and flagged_anchors(sess.events)[0]["case"] == "r1")
        msg = eng.anchor_op("rescue", "a5")             # 救回 a5 → 入列 origin rescued:r1
        again = eng.anchor_op("rescue", "a5")           # 已救回 → 拒
        missing = eng.anchor_op("rescue", "a99")        # 不在清单 → 拒
        wb = anchor_workbench(sess.events)
        ok41b = (msg == "" and again != "" and missing != ""
                 and next(a for a in wb["anchors"] if a["id"] == "a5")["origin"] == "rescued:r1"
                 and flagged_anchors(sess.events) == []
                 and "anchor.rescued" in [e["type"] for e in sess.events])
        eng.feed("e")                                   # 全选交规划（含 a5）→ y → 交付
        eng.feed("y")
        flow = render_stream(sess.events, width=100, plain=True, tty=False)
        dones = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        rec("救回·翻案面走账（anchor.rescued 入列 origin rescued:r1·重复救回拒·救回锚可规划到交付）",
            ok41a and ok41b and len(dones) == 5 and ui_state(sess.events) == "delivered"
            and "已救回 a5" in flow and "r1·已救回" in flow)

    # 42) 持久面·仓内件装载（h12/r1 种子在册＋阈值＝在役冻结件 t_hi）＋种子面等价（文件不在＝种子）
    with tempfile.TemporaryDirectory() as td:
        m = ChatMemory()                                # 仓内件（core/law/chat-memory.toml）
        ok42a = ([h["id"] for h in m.history if h["id"] == "h12"]
                 and [c["id"] for c in m.rejected if c["id"] == "r1"]
                 and m.match_threshold == ChatMemory.MATCH_THRESHOLD_DEFAULT
                 and m.writable is False)
        m2 = ChatMemory(Path(td) / "none.toml", writable=True)   # 文件不在＝种子面等价
        ok42b = ([h["id"] for h in m2.history] == ["h12"]
                 and [c["id"] for c in m2.rejected] == ["r1"])
        rec("持久面·仓内件装载（h12/r1 种子在册、阈值＝在役冻结件 t_hi 0.8607…、缺省只读；文件不在＝种子面等价）",
            ok42a and ok42b)

    # 43) 持久面·回写与跨会话装载（accept→h13、reject→r2、幂等、重载命中、只读不落盘）
    with tempfile.TemporaryDirectory() as td:
        mem_path = Path(td) / "chat-memory.toml"
        mem = ChatMemory(mem_path, writable=True)
        sess = Session(Path(td) / "mem.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "mm", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        wseat = cw.WorkerSeat(
            _QueueWorker([{"path": "stubs/ok.py", "content": "x = 1\n", "note": "好"}]),
            cw.ScriptedWorker(),
            lambda t: sess.append("hypothesis.progress", {"note": t}))
        eng = Engine(sess, seat, lambda _m: None, worker=wseat, root=Path(td), memory=mem)
        eng.feed("第一件")                               # 意图 → 拆解（种子 r1 剔除照走）
        eng.anchor_op("toggle", "a1")                   # 勾 a1（改主循环件）
        eng.feed("e")
        eng.feed("y")                                   # accept → resume → 回写 h13
        ok43a = (mem_path.is_file()
                 and any(h["id"] == "h13" and "接进锚点工作台主循环" in h["text"]
                         and h["verdict"] == "check:pass" for h in mem.history))
        eng.resume()                                    # 幂等：再结一次不重复记
        ok43a = ok43a and sum(1 for h in mem.history if h["id"] == "h13") == 1
        # reject 路：恒坏提案 → 重试尽 → n 终判拒 → 回写 r2（签名句＝锚点句）
        sess2 = Session(Path(td) / "mem2.ndjson", clock=lambda: CLOCK)
        sess2.append("session.opened", {"sid": "m2", "source": "scripted"})
        wseat2 = cw.WorkerSeat(
            _FixedWorker({"path": "stubs/bad.py", "content": "def f(:\n", "note": "坏"}),
            cw.ScriptedWorker(),
            lambda t: sess2.append("hypothesis.progress", {"note": t}))
        eng2 = Engine(sess2, seat, lambda _m: None, worker=wseat2, root=Path(td), memory=mem)
        eng2.feed("第二件")
        eng2.anchor_op("toggle", "a1")
        eng2.feed("e")
        eng2.feed("y")                                  # 三试机械红 → 重试尽浮卡
        eng2.feed("n")                                  # 终判拒 → 回写 r2
        ok43b = any(c["id"] == "r2" and "接进锚点工作台主循环" in c["text"]
                    and c["why"] for c in mem.rejected)
        # 跨会话装载：新 ChatMemory 读同一件 → 历史命中（canon）与已否同案照走
        m3 = ChatMemory(mem_path)
        ok43c = (CanonJudger().hit_history("把「第一件」接进锚点工作台主循环（意图入流即拆解） ",
                                           m3.history)["id"] == "h13"
                 and CanonJudger().hit_case("把「第二件」接进锚点工作台主循环（意图入流即拆解）",
                                             m3.rejected)["id"] == "r2"
                 and m3.match_threshold == ChatMemory.MATCH_THRESHOLD_DEFAULT)
        ro = ChatMemory(mem_path, writable=False)       # 只读件不落盘
        before = mem_path.read_text(encoding="utf-8")
        ro.remember_history(text="只读试探句", verdict="accept")
        rec("持久面·回写与跨会话装载（accept→h13·reject→r2·幂等·重载命中·只读不落盘）",
            ok43a and ok43b and ok43c
            and mem_path.read_text(encoding="utf-8") == before)

    # 44) 重放·含救回与回写的账重放同流字节（持久面在账外——不改流）
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "replay.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "rp", "source": "scripted"})
        mem = ChatMemory(Path(td) / "mem.toml", writable=True)
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        eng = Engine(sess, seat, lambda _m: None,
                     worker=cw.make_worker_seat("scripted", lambda _t: None),
                     root=Path(td), memory=mem)
        for line in ("想给聊天口加锚点工作台", "d1", "d2", "d3"):
            eng.feed(line)
        eng.anchor_op("rescue", "a5")                   # 救回 → 入列
        eng.feed("e")
        eng.feed("y")
        r1 = render_stream(sess.events, width=100, plain=True, tty=False)
        r2 = render_stream(Session(led).events, width=100, plain=True, tty=False)
        rec("重放·含救回与持久面回写的账重放同流字节（流＝账投影，记忆在账外不改流）",
            r1 == r2 and "r1·已救回" in r1 and (Path(td) / "mem.toml").is_file())

    # ═══════════ 自主档位批自测（三档行为/五触发照停/切档与临时档走账/重放字节/缺省零破）═══════════
    def _mkopen(sess, m: str = "guided") -> None:
        """档位批测试桩：开面带 mode 面（免引擎构造时的切档对账事件）。"""
        sess.append("session.opened", {"sid": sess.path.stem, "source": "scripted",
                                       "mode": m})

    # 45) 三档行为各一断言：guided 两停／semi 一停（交规划即自动确认）／auto 零停到交付卡
    with tempfile.TemporaryDirectory() as td:
        errs: list[str] = []
        sess = Session(Path(td) / "g.ndjson", clock=lambda: CLOCK)
        _mkopen(sess)
        eng = Engine(sess, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                          lambda t: None), errs.append,
                     worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
        eng.feed("意图甲")
        s1 = ui_state(sess.events)                     # 停一：锚点编辑面
        eng.feed("")                                   # 回车全选交规划
        s2 = ui_state(sess.events)                     # 停二：计划待确认
        eng.feed("y")
        ok45a = (eng.mode == "guided" and s1 == "anchor-edit" and s2 == "plan-review"
                 and ui_state(sess.events) == "delivered")
        sess2 = Session(Path(td) / "s.ndjson", clock=lambda: CLOCK)
        _mkopen(sess2, "semi")
        eng2 = Engine(sess2, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                            lambda t: None), lambda _m: None,
                      worker=cw.make_worker_seat("scripted", lambda _t: None),
                      root=Path(td), mode="semi")
        eng2.feed("意图乙")
        t1 = ui_state(sess2.events)                    # 停一：锚点编辑面（拆解把关仍归人）
        eng2.feed("e")                                 # 交规划 → 自动确认（无第二停）
        conf = next(e["payload"] for e in sess2.events if e["type"] == "plan.confirmed")
        ok45b = (t1 == "anchor-edit" and ui_state(sess2.events) == "delivered"
                 and conf["by"] == "auto:semi")
        sess3 = Session(Path(td) / "a.ndjson", clock=lambda: CLOCK)
        _mkopen(sess3, "auto")
        eng3 = Engine(sess3, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                            lambda t: None), lambda _m: None,
                      worker=cw.make_worker_seat("scripted", lambda _t: None),
                      root=Path(td), mode="auto")
        eng3.feed("意图丙")                             # 一句话 → 零停 → 交付卡
        conf3 = next(e["payload"] for e in sess3.events if e["type"] == "plan.confirmed")
        ok45c = (eng3.mode == "auto" and ui_state(sess3.events) == "delivered"
                 and conf3["by"] == "auto")
        flow3 = render_stream(sess3.events, width=100, plain=True, tty=False)
        ok45c = ok45c and "交付卡" in flow3 and "[锚]" in flow3  # 工作台照渲（只读速览；纯文本标记）
        rec("档位·三档行为各一断言（guided 两停／semi 一停〔交规划即自动确认 by=auto:semi〕／"
            "auto 零停到交付卡〔by=auto、工作台照渲只作速览〕）", ok45a and ok45b and ok45c)

    # 46) auto 档下五触发仍停（任选两触发证：①受保护面＋④重试尽——法拦不住跳）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "esc.ndjson", clock=lambda: CLOCK)
        _mkopen(sess, "auto")
        eng = _mkengine(td, sess, worker_prop={"path": "core/law/evil.toml",
                                               "content": "# 占位\n", "note": "试闯法面"})
        _plan1(sess, tau="config")
        eng.feed("y")                                  # 起循环 → block → ①浮卡照停
        esc1 = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        ok46a = (eng.mode == "auto" and ui_state(sess.events) == "escalate-wait"
                 and esc1 and esc1[-1]["trigger"] == "受保护面")
        eng.feed("y")                                  # 放行 → 照执行 → 硬证收 → 交付
        ok46a = ok46a and ui_state(sess.events) == "delivered"
        sess2 = Session(Path(td) / "esc4.ndjson", clock=lambda: CLOCK)
        _mkopen(sess2, "auto")
        eng2 = _mkengine(td, sess2, worker_prop={"path": "stubs/bad.py",
                                                 "content": "def f(:\n", "note": "坏提案"})
        _plan1(sess2, tau="code")
        eng2.feed("y")                                 # 三试机械红 → ④重试尽浮卡照停
        esc2 = [e["payload"] for e in sess2.events if e["type"] == "escalate.surfaced"]
        done = [e["payload"] for e in sess2.events if e["type"] == "task.done"]
        ok46b = (eng2.mode == "auto" and ui_state(sess2.events) == "escalate-wait"
                 and esc2 and esc2[-1]["trigger"] == "重试尽" and len(done) == 0)
        eng2.feed("n")                                 # 终判拒 → 交付（拒如账）
        done2 = [e["payload"] for e in sess2.events if e["type"] == "task.done"]
        ok46b = ok46b and done2 and done2[-1]["verdict"] == "reject"
        rec("档位·auto 下五触发仍停（①受保护面浮卡照停放行照执行＋④重试尽浮卡照停 n 终判拒）",
            ok46a and ok46b)

    # 47) 切档与临时档走账（set_mode from/to＋幂等＋越集拒；intent_mode_override 落账＋会话档不变）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "m.ndjson", clock=lambda: CLOCK)
        _mkopen(sess)
        errs = []
        eng = Engine(sess, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                          lambda t: None), errs.append,
                     worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
        bad = eng.set_mode("vibe")                     # 越闭集拒
        r1 = eng.set_mode("auto")                      # guided → auto（走账）
        r2 = eng.set_mode("auto")                      # 幂等（不落账）
        r3 = eng.set_mode("semi")                      # auto → semi（走账）
        mcs = [e["payload"] for e in sess.events if e["type"] == "session.mode_changed"]
        ok47a = (bad != "" and r1 == "" and r2 == "" and r3 == ""
                 and [ (m["from"], m["to"]) for m in mcs ] == [("guided", "auto"),
                                                               ("auto", "semi")]
                 and current_mode(sess.events) == "semi" and eng.mode == "semi")
        eng.feed("这单直接干 给 demo.py 加乘法")         # 临时档 auto：本单零停到交付
        ovr = [e["payload"] for e in sess.events if e["type"] == "intent_mode_override"]
        intents = [e["payload"]["text"] for e in sess.events
                   if e["type"] == "intent.received"]
        ok47b = (ui_state(sess.events) == "delivered" and ovr
                 and ovr[-1]["mode"] == "auto" and intents[-1] == "给 demo.py 加乘法"
                 and current_mode(sess.events) == "semi" and eng.mode == "semi")
        eng.feed("这单先给我看 再来一件")                 # auto 会话里的本单 guided：照停工作台
        ovr2 = [e["payload"] for e in sess.events if e["type"] == "intent_mode_override"]
        ok47c = (ui_state(sess.events) == "anchor-edit" and len(ovr2) == 2
                 and ovr2[-1]["mode"] == "guided"
                 and current_mode(sess.events) == "semi")
        s3 = Session(Path(td) / "k.ndjson", clock=lambda: CLOCK)   # 裸关键词拒（idle 面）
        _mkopen(s3)
        errs3: list[str] = []
        eng3 = Engine(s3, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                         lambda t: None), errs3.append,
                      worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
        eng3.feed("这单直接干")                          # 关键词后无余文 → 拒、零事件
        ok47d = (errs3 and "临时档关键词后要跟意图" in errs3[-1]
                 and not any(e["type"] in ("intent.received", "intent_mode_override")
                             for e in s3.events))
        rec("档位·切档与临时档走账（set_mode from→to 如账·同档幂等·越集拒；句首关键词落 "
            "intent_mode_override·余文入流·仅当单生效会话档不变·裸关键词拒）",
            ok47a and ok47b and ok47c and ok47d)

    # 48) auto＋scripted 拆解全流重放字节确定（同剧本同钟两跑账逐字节同＋重放同流字节；
    #     两轮连跑＝计划窗修正的回归面——第二轮任务号复用不撞第一轮的账）
    with tempfile.TemporaryDirectory() as td:
        def _auto_flow(led: Path, root: Path) -> None:
            sess = Session(led, clock=lambda: CLOCK)
            sess.append("session.opened", {"sid": "au2", "source": "scripted",
                                           "mode": "auto"})
            eng = Engine(sess, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                              lambda t: None), lambda _m: None,
                         worker=cw.make_worker_seat("scripted", lambda _t: None),
                         root=root, mode="auto")
            eng.feed("想给聊天口加锚点工作台")           # 第一轮：一句话 → 零停 → 交付卡
            eng.feed("再来一件事")                       # 第二轮：交付后再一句 → 再交付

        led1, led2 = Path(td) / "a1.ndjson", Path(td) / "a2.ndjson"
        _auto_flow(led1, Path(td) / "r1")
        _auto_flow(led2, Path(td) / "r2")
        evs1 = Session(led1).events
        confs = [e["payload"] for e in evs1 if e["type"] == "plan.confirmed"]
        dones = [e["payload"] for e in evs1 if e["type"] == "task.done"]
        ok48 = (len(confs) == 2 and len(dones) == 8
                and all(c["by"] == "auto" for c in confs)
                and ui_state(evs1) == "delivered")
        f1 = render_stream(evs1, width=100, plain=True, tty=False)
        f2 = render_stream(Session(led2).events, width=100, plain=True, tty=False)
        ok48 = ok48 and led1.read_bytes() == led2.read_bytes() and f1 == f2
        rec("档位·auto+scripted 拆解全流重放字节确定（两轮连跑各 4 任务全收＝计划窗不撞号；"
            "两跑账逐字节同＋重放同流字节＋流带档位面）",
            ok48 and "档位 auto（全自主）" in f1 and f1.count("交付卡") == 2)

    # 49) 缺省档不受旗缺省影响（缺省 guided 零档位事件零破面；老账缺省构造不动账）
    with tempfile.TemporaryDirectory() as td:
        led = _build_scenario(Path(td), CLOCK)         # 缺省引擎（无 mode 面）＝guided 照旧
        evs = Session(led).events
        ok49a = not any(e["type"] in ("session.mode_changed", "intent_mode_override")
                        for e in evs)
        s2 = Session(Path(td) / "d.ndjson", clock=lambda: CLOCK)
        s2.append("session.opened", {"sid": "d", "source": "scripted"})
        n_before = len(s2.events)
        eng = Engine(s2, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                        lambda t: None), lambda _m: None,
                     worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
        ok49b = (eng.mode == "guided" and len(s2.events) == n_before
                 and MODES[0] == "guided" and current_mode([]) == "guided")
        try:
            Engine(s2, ScriptedDecomposer(), lambda _m: None, mode="vibe")
            ok49c = False
        except SessionError:
            ok49c = True
        rec("档位·缺省档不受旗缺省影响（guided 缺省零档位事件两停照旧·老账缺省构造不动账·"
            "引擎构造越闭集拒）", ok49a and ok49b and ok49c)

    # ═══════════ 问句分流批自测（意图分流前置／答问路径／τ 纠偏——全离线）═══════════
    # 50) 问句分流·scripted 面两路：问句（句末？）→答问路径不出任务；任务句照旧拆解
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "route.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "rt", "source": "scripted"})
        eng = Engine(sess, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                          lambda t: None), lambda _m: None,
                     worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
        eng.feed("你能帮我做什么？")                   # 问句（判官不在场→句末问号启发）
        routes = [e["payload"] for e in sess.events if e["type"] == "intent.routed"]
        qa = [e["payload"] for e in sess.events if e["type"] == "query.answered"]
        ok50a = (routes == [{"kind": "question", "via": "heuristic",
                             "reason": "判官未接线"}]
                 and len(qa) == 1 and qa[0]["kind"] == "absent"
                 and qa[0]["answer"].startswith("这像是个问题，但问答员缺席")
                 and not any(e["type"] in ("anchor.derived", "task.staged", "plan.built")
                             for e in sess.events)
                 and ui_state(sess.events) == "idle")   # 不进流水线：态留对话
        eng.feed("想给聊天口加锚点工作台")               # 任务句照旧拆解（自测面任务形不变）
        routes = [e["payload"] for e in sess.events if e["type"] == "intent.routed"]
        ok50b = ([r["kind"] for r in routes] == ["question", "task"]
                 and all(r["via"] == "heuristic" for r in routes)
                 and len(anchor_workbench(sess.events)["anchors"]) == 4
                 and ui_state(sess.events) == "anchor-edit")
        f1 = render_stream(sess.events, width=100, plain=True, tty=False)
        f2 = render_stream(Session(led).events, width=100, plain=True, tty=False)
        rec("问句分流·scripted 面两路（问句→intent.routed question＋absent 兜底一行·零任务"
            "零锚点态留 idle；任务句照旧拆解 task；新事件重放同流字节）",
            ok50a and ok50b and f1 == f2
            and "意图分流：question（走答问路径" in f1 and "意图分流：task（照旧拆解" in f1
            and "问答员缺席" in f1)

    # 51) 问句分流·llm 判官与答问员（fixture）：question→query.answered.llm；
    #     task→照旧拆解一次调用不双烧；答问员缺席→absent 兜底
    with tempfile.TemporaryDirectory() as td:
        dec_calls = {"n": 0}

        def _fx_route(url, headers, payload, timeout):
            dec_calls["n"] += 1
            face = payload["messages"][1]["content"]
            raw = ('{"intent_kind": "question"}' if "你能帮我做什么" in face else
                   '{"intent_kind": "task", "items": [{"text": "给 demo.py 加乘法函数", '
                   '"target": "demo.py", "tau": "code"}]}')
            return {"choices": [{"message": {"content": raw}}],
                    "usage": {"total_tokens": 30}}

        def _fx_ans(url, headers, payload, timeout):
            return {"choices": [{"message": {"content":
                    '{"answer": "我是司衡仓的聊天口：输意图我拆解成锚点再自动干活，'
                    '问句我直接答不产文件。"}'}}], "usage": {"total_tokens": 40}}

        budget = cw.SessionBudget()
        seat = DecomposerSeat(
            LlmDecomposer(transport=_fx_route, recordings_dir=Path(td) / "rec", budget=budget),
            ScriptedDecomposer(), lambda t: None)
        ans = LlmAnswerer(transport=_fx_ans, recordings_dir=Path(td) / "rec", budget=budget)
        sess = Session(Path(td) / "lr.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "lq", "source": "llm"})
        eng = Engine(sess, seat, lambda _m: None,
                     worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td),
                     answerer=ans)
        eng.feed("你能帮我做什么？")                    # LLM 判 question → 答问卡
        qall = [e["payload"] for e in sess.events if e["type"] == "query.answered.llm"]
        ok51a = ([e["payload"] for e in sess.events if e["type"] == "intent.routed"]
                 == [{"kind": "question", "via": "llm-shared"}]
                 and len(qall) == 1 and "聊天口" in qall[0]["answer"] and qall[0]["via"] == "llm"
                 and not any(e["type"] in ("anchor.derived", "task.staged", "query.answered")
                             for e in sess.events)
                 and ui_state(sess.events) == "idle")
        eng.feed("给 demo.py 加乘法函数")               # LLM 判 task → 拆解（缓存不双烧）
        wb = anchor_workbench(sess.events)
        ok51b = ([e["payload"] for e in sess.events if e["type"] == "intent.routed"][-1]
                 == {"kind": "task", "via": "llm-shared"}
                 and [a["tau"] for a in wb["anchors"]] == ["code"]
                 and dec_calls["n"] == 2)               # 两意图各一次（route+decompose 共用）
        # 答问员缺席（engine 无 answerer）→ absent 兜底一行如实记
        sess2 = Session(Path(td) / "la.ndjson", clock=lambda: CLOCK)
        sess2.append("session.opened", {"sid": "la2", "source": "llm"})
        eng2 = Engine(sess2, DecomposerSeat(
            LlmDecomposer(transport=_fx_route, recordings_dir=Path(td) / "rec"),
            ScriptedDecomposer(), lambda t: None), lambda _m: None,
            worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td))
        eng2.feed("你能帮我做什么？")                    # 判官判 question，答问员缺席→兜底
        qa2 = [e["payload"] for e in sess2.events if e["type"] == "query.answered"]
        rec("问句分流·llm 判官与答问员（question→query.answered.llm 零任务零锚点；task→"
            "照旧拆解 route+decompose 一次调用不双烧；答问员缺席→absent 兜底一行）",
            ok51a and ok51b and len(qa2) == 1 and qa2[0]["kind"] == "absent")

    # 52) 问句分流·llm 判官缺席（offline）：启发兜底判问＋问答员缺席一行；任务照旧顶位拆解
    with tempfile.TemporaryDirectory() as td:
        _prev_off = _os.environ.get("SIH_EYE_OFFLINE")
        _os.environ["SIH_EYE_OFFLINE"] = "1"
        try:
            sess = Session(Path(td) / "ro.ndjson", clock=lambda: CLOCK)
            sess.append("session.opened", {"sid": "ro", "source": "llm"})
            budget = cw.SessionBudget()
            seat = DecomposerSeat(
                LlmDecomposer(recordings_dir=Path(td) / "rec", budget=budget),
                ScriptedDecomposer(),
                lambda t: sess.append("hypothesis.progress", {"note": t}))
            eng = Engine(sess, seat, lambda _m: None,
                         worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td),
                         answerer=LlmAnswerer(recordings_dir=Path(td) / "rec", budget=budget))
            eng.feed("你能帮我做什么？")                # 判官缺席→启发判问；问答员缺席→兜底
            routes = [e["payload"] for e in sess.events if e["type"] == "intent.routed"]
            qa = [e["payload"] for e in sess.events if e["type"] == "query.answered"]
            ok52a = (routes == [{"kind": "question", "via": "heuristic",
                                 "reason": "端点未配置"}]
                     and len(qa) == 1 and qa[0]["kind"] == "absent"
                     and not any(e["type"] == "anchor.derived" for e in sess.events))
            eng.feed("再来一个任务意图")                  # 判不了型照任务→缺席回退剧本顶位
            notes = [e["payload"].get("note", "") for e in sess.events
                     if e["type"] == "hypothesis.progress" and "拆解席缺席" in
                     e["payload"].get("note", "")]
            ok52b = ([e["payload"] for e in sess.events
                      if e["type"] == "intent.routed"][-1]["kind"] == "task"
                     and len(notes) == 1 and "端点未配置" in notes[0]
                     and len(anchor_workbench(sess.events)["anchors"]) == 4)
            rec("问句分流·llm 缺席兜底（判不了型→句末问号启发判问＋问答员缺席一行如实记；"
                "任务句照旧缺席回退剧本顶位拆解）", ok52a and ok52b)
        finally:
            if _prev_off is None:
                _os.environ.pop("SIH_EYE_OFFLINE", None)
            else:
                _os.environ["SIH_EYE_OFFLINE"] = _prev_off

    # 56) 判官独立·deep 席判官在场（判官独立批·fixture 演员注入）：无问号问句「你能帮我
    #     做什么」via=llm-solo 判 question 不进流水线（答问卡照出零任务零锚点）；任务句
    #     via=llm-solo task 照旧 deep 本地拆解；录音面 proposer=chat-router 记名、预算共份
    with tempfile.TemporaryDirectory() as td:
        rt_calls = {"n": 0, "headers": []}

        def _fx_router(url, headers, payload, timeout):
            rt_calls["n"] += 1
            rt_calls["headers"].append(headers.get("x-opencode-session"))
            face = payload["messages"][1]["content"]
            raw = ('{"intent_kind": "question"}' if "你能帮我做什么" in face
                   else '{"intent_kind": "task"}')
            return {"choices": [{"message": {"content": raw}}],
                    "usage": {"total_tokens": 10}}

        def _fx_ans56(url, headers, payload, timeout):
            return {"choices": [{"message": {"content":
                    '{"answer": "我是聊天口：输意图我拆解干活，问句我直接答。"}'}}],
                    "usage": {"total_tokens": 20}}

        good = '{"children": ["给 demo.py 加乘法函数"], "leaf": false}'
        budget = cw.SessionBudget()
        seat = DecomposerSeat(
            DeepDecomposer(bridge=_FxFill([{"ok": True, "content": good,
                                            "truncated": False}] * 2)),
            ScriptedDecomposer(), lambda t: None,
            router=LlmRouter(transport=_fx_router, recordings_dir=Path(td) / "rec",
                             budget=budget))
        ans = LlmAnswerer(transport=_fx_ans56, recordings_dir=Path(td) / "rec", budget=budget)
        sess = Session(Path(td) / "dr.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "dr", "source": "deep"})
        eng = Engine(sess, seat, lambda _m: None,
                     worker=cw.make_worker_seat("scripted", lambda _t: None), root=Path(td),
                     answerer=ans)
        eng.feed("你能帮我做什么")                    # 无问号问句——启发面误判 task＝本批病根
        routes = [e["payload"] for e in sess.events if e["type"] == "intent.routed"]
        qall = [e["payload"] for e in sess.events if e["type"] == "query.answered.llm"]
        ok56a = (routes == [{"kind": "question", "via": "llm-solo"}]
                 and len(qall) == 1 and "聊天口" in qall[0]["answer"]
                 and not any(e["type"] in ("anchor.derived", "task.staged", "query.answered")
                             for e in sess.events)
                 and ui_state(sess.events) == "idle")   # 不进流水线：态留对话
        eng.feed("给 demo.py 加乘法函数")               # 任务句照旧 deep 本地拆解
        wb = anchor_workbench(sess.events)
        recs = [json.loads(r.read_text(encoding="utf-8"))
                for r in (Path(td) / "rec").glob("*.json")]
        ok56b = ([e["payload"] for e in sess.events if e["type"] == "intent.routed"][-1]
                 == {"kind": "task", "via": "llm-solo"}
                 and [a["tau"] for a in wb["anchors"]] == ["code"]
                 and rt_calls["n"] == 2                  # 两意图各判一次（判官独立岗位）
                 and rt_calls["headers"] == [ROUTER_HEADER] * 2   # 判官独立记名 chat-router
                 and sum(1 for r in recs if r["proposer"] == ROUTER_HEADER) == 2
                 and all(r.get("fixture") is True for r in recs
                         if r["proposer"] == ROUTER_HEADER))   # fixture 面如实标
        rec("判官独立·deep 席判官在场（fixture：无问号问句 via=llm-solo 判 question 出答问卡"
            "零任务零锚点态留 idle；任务句 llm-solo task 照旧本地拆解；录音 chat-router 记名）",
            ok56a and ok56b)

    # 57) 判官独立·deep 席判官缺席（offline）：via=heuristic 且 intent.routed 事件记缺席
    #     原因（端点未配置）——启发面句末问号盲区如实（无问号问句判 task 照旧拆解＝兜底边界）
    with tempfile.TemporaryDirectory() as td:
        _prev_off57 = _os.environ.get("SIH_EYE_OFFLINE")
        _os.environ["SIH_EYE_OFFLINE"] = "1"
        try:
            good = '{"children": ["给 demo.py 加乘法函数"], "leaf": false}'

            def _mk57(led: str, sid: str):
                budget = cw.SessionBudget()
                seat = DecomposerSeat(
                    DeepDecomposer(bridge=_FxFill([{"ok": True, "content": good,
                                                    "truncated": False}])),
                    ScriptedDecomposer(), lambda t: None,
                    router=LlmRouter(recordings_dir=Path(td) / "rec", budget=budget))
                sess = Session(Path(td) / led, clock=lambda: CLOCK)
                sess.append("session.opened", {"sid": sid, "source": "deep"})
                return sess, Engine(sess, seat, lambda _m: None,
                                    worker=cw.make_worker_seat("scripted", lambda _t: None),
                                    root=Path(td))

            sess, eng = _mk57("da.ndjson", "da")
            eng.feed("你能帮我做什么")                # 判官缺席→启发（无问号→task）→deep 拆解
            routes = [e["payload"] for e in sess.events if e["type"] == "intent.routed"]
            ok57a = (routes == [{"kind": "task", "via": "heuristic",
                                 "reason": "端点未配置"}]
                     and any(e["type"] == "anchor.derived" for e in sess.events))
            sess2, eng2 = _mk57("da2.ndjson", "d2")
            eng2.feed("你能帮我做什么？")              # 有问号→启发判问→答问员缺席兜底
            qa2 = [e["payload"] for e in sess2.events if e["type"] == "query.answered"]
            ok57b = ([e["payload"] for e in sess2.events
                      if e["type"] == "intent.routed"]
                     == [{"kind": "question", "via": "heuristic",
                          "reason": "端点未配置"}]
                     and len(qa2) == 1 and qa2[0]["kind"] == "absent"
                     and not any(e["type"] == "anchor.derived" for e in sess2.events))
            rec("判官独立·deep 席判官缺席（offline：heuristic 兜底＋缺席原因端点未配置如实"
                "入事件；无问号问句误判 task 照旧拆解＝启发面盲区边界；有问号判问走答问兜底）",
                ok57a and ok57b)
        finally:
            if _prev_off57 is None:
                _os.environ.pop("SIH_EYE_OFFLINE", None)
            else:
                _os.environ["SIH_EYE_OFFLINE"] = _prev_off57

    # 53) τ 纠偏·检查执法按扩展名族（Executor 直面＋端到端：code 配 .md→doc 检查一次过）
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        ws = root / ".chat-work" / "s53"
        ex = cw.Executor(root, ws)
        (ws / "docs").mkdir(parents=True)
        (ws / "docs" / "a.md").write_text("# 文\n", encoding="utf-8")
        (ws / "conf").mkdir()
        (ws / "conf" / "x.toml").write_text("k = 1\n", encoding="utf-8")
        (ws / "stubs").mkdir()
        (ws / "stubs" / "probe_ok.py").write_text("x = 1\n", encoding="utf-8")
        (ws / "README").write_text("说明\n", encoding="utf-8")
        ev_md = ex.check("code", "docs/a.md")           # code 配 .md→按 doc 执法＋纠偏留痕
        ev_toml = ex.check("config", "conf/x.toml")     # config 配 .toml→对族无纠偏
        ev_noext = ex.check("code", "README")           # 无扩展名→doc 族非空
        ev_pydoc = ex.check("doc", "stubs/probe_ok.py")  # doc 配 .py→code 族编译
        ok53a = (ev_md["verdict"] == "pass" and "getsize" in ev_md["command"]
                 and ev_md.get("tau_corrected") == "code→doc"
                 and "tau_corrected" not in ev_toml and "tomllib" in ev_toml["command"]
                 and ev_noext.get("tau_corrected") == "code→doc"
                 and ev_pydoc.get("tau_corrected") == "doc→code"
                 and "py_compile" in ev_pydoc["command"])
        # 端到端：τ=code 任务提案 .md → evidence.checked 带 tau_corrected、doc 检查一次过
        sess = Session(Path(td) / "tc.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "tc", "source": "scripted"})
        eng = _mkengine(td, sess, worker_prop={"path": "docs/usage.md",
                                               "content": "# 用法说明\n\n给 demo 用。\n",
                                               "note": "写说明文档"})
        _plan1(sess, tau="code", text="在 docs/ 下写一份说明")
        eng.feed("y")
        evid = [e["payload"] for e in sess.events if e["type"] == "evidence.checked"]
        retries = [e for e in sess.events if e["type"] == "retry.counted"]
        done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        ok53b = (evid and evid[-1].get("tau_corrected") == "code→doc"
                 and evid[-1]["verdict"] == "pass" and "getsize" in evid[-1]["command"]
                 and not retries and done and done[-1]["verdict"] == "accept"
                 and done[-1]["attempts"] == 1
                 and (root / ".chat-work" / "tc" / "docs" / "usage.md").is_file())
        rec("τ 纠偏·检查执法按扩展名族（code+.md→doc 非空检查一次过＋tau_corrected 留痕；"
            "config+.toml 对族无纠偏；无扩展名→doc；端到端零重试零退人）", ok53a and ok53b)

    # 54) 工单出生（工单批 AGT-17）：政策件缺席/假设未认准→封口拒；认准→事件+快照件+
    #     sealed_hash 重算对上；空包线（任务无落点）→封口拒。
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "wo.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "wo", "source": "scripted"})
        intent_text = "给聊天口加工单出生"
        sess.append("intent.received", {"text": intent_text})
        eng = ChatEngine(sess, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                              lambda t: None),
                         lambda t: None, root=Path(td))
        plan54 = {"plan": 1, "edges": [],
                  "tasks": [{"no": 1, "anchor": "a1", "text": "写 x.py", "tau": "code",
                             "target": "src/x.py"}]}
        _prev_ie54 = _os.environ.get("SIH_INTENT_EVENTS")
        _ie54 = Path(td) / "intent-events.ndjson"
        _os.environ["SIH_INTENT_EVENTS"] = str(_ie54)
        _prev_wp54 = WORKORDER_POLICY
        try:
            # 54a 政策件缺席 → 封口拒（fail-closed，无事件无快照）
            errs: list[str] = []
            eng.err = errs.append
            globals()["WORKORDER_POLICY"] = Path(td) / "absent-policy.toml"
            eng._birth_workorder(plan54)
            rec("工单出生·政策件读不了即不封口（fail-closed 无事件无快照）",
                not any(e["type"] == "workorder.sealed" for e in sess.events)
                and errs and errs[-1].startswith("工单未封口"))
            globals()["WORKORDER_POLICY"] = _prev_wp54
            # 54b 假设未认准（账上无此假设）→ 封口拒
            errs.clear()
            eng._birth_workorder(plan54)
            rec("工单出生·来源假设不在账＝未认准→封口拒（AGT-17）",
                not any(e["type"] == "workorder.sealed" for e in sess.events)
                and any("未认准" in x for x in errs))
            # 54c 假设停 U 态（开了没迁）→ 封口拒
            import intent_events as _ie54m
            _h54 = WO_HYP_PREFIX + hashlib.sha256(
                intent_text.encode("utf-8")).hexdigest()[:12]
            _ie54m.append_event(_ie54m.KIND_OF_ROLE["opened"],
                                {"h": _h54, "kappa": "1/2", "state": "U"}, path=_ie54)
            errs.clear()
            eng._birth_workorder(plan54)
            rec("工单出生·假设 state=U≠认准（intent.C）→封口拒",
                not any(e["type"] == "workorder.sealed" for e in sess.events)
                and any("≠C" in x for x in errs))
            # 54d 认准（U→C）→ 封口：事件+快照件+sealed_hash 重算对上
            _ie54m.append_event(_ie54m.KIND_OF_ROLE["transitioned"],
                                {"h": _h54, "kappa": "1/2", "state": "C"}, path=_ie54)
            errs.clear()
            eng._birth_workorder(plan54)
            sealed54 = [e["payload"] for e in sess.events
                        if e["type"] == "workorder.sealed"]
            snap54 = led.parent / "workorder-p1.json"
            ok54 = bool(sealed54) and snap54.is_file() and not errs
            if ok54:
                env54 = json.loads(snap54.read_text(encoding="utf-8"))
                body54 = {k: v for k, v in env54.items() if k != "sealed_hash"}
                want54 = hashlib.sha256(json.dumps(
                    body54, ensure_ascii=False, sort_keys=True)
                    .encode("utf-8")).hexdigest()[:16]
                ok54 = (sealed54[0]["source_hyp"] == _h54
                        and sealed54[0]["sealed_hash"] == want54 == env54["sealed_hash"]
                        and sealed54[0]["kappa_at_seal"] == 0.5
                        and env54["accept_cmds"][0]["cmd"].endswith("py_compile src/x.py")
                        and env54["accept_cmds"][0]["provenance"] == "compiled"
                        and env54["output_schema"] == {"targets": ["src/x.py"]})
            rec("工单出生·认准即封口（事件+快照件+sealed_hash 重算对上+验收命令机械编译）",
                ok54, "；".join(errs))
            # 54e 空包线（任务全无落点编译不出命令）→ 封口拒
            errs.clear()
            eng._birth_workorder({"plan": 2, "edges": [],
                                  "tasks": [{"no": 1, "anchor": "a1", "text": "泛泛而谈",
                                             "tau": "doc", "target": ""}]})
            rec("工单出生·无落点编译不出验收命令→包线空→封口拒（AGT-17 包线非空）",
                not any(e["type"] == "workorder.sealed"
                        for e in sess.events if e["payload"].get("plan") == 2)
                and any("包线非空" in x for x in errs))
        finally:
            globals()["WORKORDER_POLICY"] = _prev_wp54
            if _prev_ie54 is None:
                _os.environ.pop("SIH_INTENT_EVENTS", None)
            else:
                _os.environ["SIH_INTENT_EVENTS"] = _prev_ie54

    # 55) 假设链接账（law/intent-hypothesis-e2e，INT-23/24/25 执法面）：生命周期接进
    #     真实 chat 流——立卡开立→U 态封口拒→确认 κ↑＋C（封口真吃到）→幂等→同文重拆
    #     不另立→打回回 U→打回后封口拒→参数缺段 fail-closed。
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "life.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "life", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))
        errs55: list[str] = []
        eng = ChatEngine(sess, seat, errs55.append,
                         worker=cw.make_worker_seat("scripted", lambda _t: None), root=td)
        intent_text = "给聊天口接假设生命周期"
        _ie55p = Path(td) / "intent-events.ndjson"
        _prev_ie55 = _os.environ.get("SIH_INTENT_EVENTS")
        _os.environ["SIH_INTENT_EVENTS"] = str(_ie55p)
        try:
            import intent_events as _ie55
            h55 = hyp_id(intent_text)
            prm55 = _ie55.hyp_params()
            hyp_types55 = lambda rows, role: [  # noqa: E731 — 侧账按型过滤的局部读法
                r for r in rows if r["type"] == _ie55.KIND_OF_ROLE[role]]
            # 55a 锚点立卡→开立 opened(h, κ₀, U)：一意图一假设，恰一笔 opened
            eng.feed(intent_text)
            st55, ka55 = _ie55.hypothesis_state(h55, path=_ie55p)
            rows55 = _ie55.load_events(_ie55p)
            ok55a = ((st55, ka55) == (prm55["state_unconfirmed"], prm55["kappa_initial"])
                     and len(hyp_types55(rows55, "opened")) == 1)
            rec("假设链·锚点立卡→opened(h,κ₀,U)（一意图一假设恰一笔）", ok55a,
                f"state={st55!r} kappa={ka55!r}")
            # 55b 判同合并口径：同文重拆（同 h）→不另立假设不写重复 opened
            run_decomposition(sess, seat, intent_text)
            rows55 = _ie55.load_events(_ie55p)
            rec("假设链·判同合并 same＝并入既有假设（同文重拆不写重复 opened）",
                len(hyp_types55(rows55, "opened")) == 1
                and len(hyp_types55(rows55, "kappa_changed")) == 0
                and len(hyp_types55(rows55, "transitioned")) == 0)
            # 55c U 态封口拒（负例①真流程位）：规划立了没确认→封口必拒
            eng.feed("")                                 # anchor-edit → 全选交规划 → plan-review
            errs55.clear()
            eng._birth_workorder(last_plan(sess.events))
            rec("假设链·U 态封口拒（确认前封口必拒，AGT-17）",
                not any(e["type"] == "workorder.sealed" for e in sess.events)
                and any("≠" in x and "未认准" in x for x in errs55))
            # 55d 人确认计划→κ 升＋迁 C（先于封口——封口吃到 C 与确认 κ）；工单真封上
            pl55 = last_plan(sess.events)
            errs55.clear()
            eng.feed("y")                                # plan-review → 确认（起循环至交付）
            st55, ka55 = _ie55.hypothesis_state(h55, path=_ie55p)
            rows55 = _ie55.load_events(_ie55p)
            sealed55 = [e["payload"] for e in sess.events
                        if e["type"] == "workorder.sealed"]
            snap55 = led.parent / f"workorder-p{pl55.get('plan', 1)}.json"
            ok55d = ((st55, ka55) == (prm55["state_confirmed"], prm55["kappa_confirmed"])
                     and len(hyp_types55(rows55, "kappa_changed")) == 1
                     and len(hyp_types55(rows55, "transitioned")) == 1
                     and sealed55 and not errs55
                     and sealed55[0]["source_hyp"] == h55
                     and sealed55[0]["kappa_at_seal"] == float(
                         Fraction(prm55["kappa_confirmed"]))
                     and snap55.is_file())
            rec("假设链·确认→kappa_changed＋transitioned(C)→封口吃到（κ_at_seal＝确认值）",
                ok55d, f"state={st55!r} kappa={ka55!r}；{'；'.join(errs55)}")
            # 55e 幂等：同 h 已认准重复确认不重落（重放语义不漂）
            n55 = len(_ie55.load_events(_ie55p))
            again55 = _ie55.confirm_hypothesis(h55, path=_ie55p, params=prm55)
            rec("假设链·重复确认幂等（不重落迁移/改κ）",
                again55 == "none" and len(_ie55.load_events(_ie55p)) == n55)
            # 55f 打回回 U（真流程）：交付后同文重拆→交规划→n 打回→transitioned 回 U/κ₀
            st_before55 = ui_state(sess.events)
            eng.feed(intent_text)                       # delivered → 同文重拆（不另立）
            eng.feed("")                                # 交规划 → plan-review
            eng.feed("n")                               # 打回 → 迁回 U（留痕不删史）
            st55, ka55 = _ie55.hypothesis_state(h55, path=_ie55p)
            rows55 = _ie55.load_events(_ie55p)
            trans55 = hyp_types55(rows55, "transitioned")
            rec("假设链·打回→transitioned 回 U/κ₀（留痕不删史；同文重拆仍不另立）",
                st_before55 == "delivered"
                and (st55, ka55) == (prm55["state_unconfirmed"], prm55["kappa_initial"])
                and len(hyp_types55(rows55, "opened")) == 1
                and len(trans55) == 2
                and trans55[-1]["payload"]["state"] == prm55["state_unconfirmed"],
                f"打回前态={st_before55} state={st55!r} kappa={ka55!r}")
            # 55g 打回后封口拒（负例②）：回 U 的假设再封口必拒（封口数不增）
            eng.feed("")                                # 再交规划 → plan-review
            seals55 = sum(1 for e in sess.events if e["type"] == "workorder.sealed")
            errs55.clear()
            eng._birth_workorder(last_plan(sess.events))
            rec("假设链·打回回 U 后再封口拒（AGT-17 未认准不开工）",
                seals55 == sum(1 for e in sess.events if e["type"] == "workorder.sealed")
                and any("未认准" in x for x in errs55))
            # 55h 参数件缺 [hypothesis] 段＝fail-closed（负例④ chat 侧）：开立/确认拒，
            #     封口拒（读不了参数即不封口），会话循环一行如实记不崩
            badp55 = Path(td) / "no-hyp.toml"
            badp55.write_text("[chain]\nid = \"x\"\n", encoding="utf-8")
            _prev_hp55 = _os.environ.get("SIH_INTENT_PARAMS")
            _os.environ["SIH_INTENT_PARAMS"] = str(badp55)
            try:
                raised55 = False
                try:
                    _ie55.open_hypothesis("ih:param55")
                except _ie55.IntentLedgerError:
                    raised55 = True
                n_note55 = sum(1 for e in sess.events if e["type"] == "hypothesis.progress"
                               and "写不进" in str(e["payload"].get("note", "")))
                run_decomposition(sess, seat, "参数缺段时的新意图")
                notes55 = [str(e["payload"].get("note", "")) for e in sess.events
                           if e["type"] == "hypothesis.progress"]
                rec("假设链·参数缺 [hypothesis] 段＝fail-closed（开立拒＋拆解一行如实记）",
                    raised55
                    and any("假设参数件缺 [hypothesis] 段" in x for x in notes55))
            finally:
                if _prev_hp55 is None:
                    _os.environ.pop("SIH_INTENT_PARAMS", None)
                else:
                    _os.environ["SIH_INTENT_PARAMS"] = _prev_hp55
        finally:
            if _prev_ie55 is None:
                _os.environ.pop("SIH_INTENT_EVENTS", None)
            else:
                _os.environ["SIH_INTENT_EVENTS"] = _prev_ie55

    # 58) 真跑修复批一（live2 phase1b 现场：闸扣留→救回落点丢失→确认计划全无落点→
    #     AGT-17 包线非空封口拒两回合卡死）：扣留记录带落点、救回原样带回、
    #     工作台编辑面能改落点、挂闸装配封口过 AGT-17。
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "rescue-target.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "rt", "source": "scripted"})
        gk = GateKeeper(t_hi=1.230408, t_lo=0.751987,
                        bridge=_FxJudge(gate={("原句复述检测", "意图句"): 2.0}),
                        note_sink=lambda t: None)

        class _HeldWithTarget:                        # 「加函数＋补测试」型：函数锚带落点被扣
            def decompose(self, intent):
                return [{"text": "原句复述检测", "target": "utils.py", "tau": "code"},
                        {"text": "给 demo.py 加乘法函数", "target": "", "tau": "code"}]

        eng = Engine(sess, DecomposerSeat(_HeldWithTarget(), ScriptedDecomposer(),
                                          lambda t: None),
                     lambda _m: None, worker=cw.make_worker_seat("scripted", lambda _t: None),
                     root=Path(td), gate=gk)
        _ie58p = Path(td) / "intent-events.ndjson"
        _prev_ie58 = _os.environ.get("SIH_INTENT_EVENTS")
        _os.environ["SIH_INTENT_EVENTS"] = str(_ie58p)
        try:
            eng.feed("意图句")                        # 闸红 → a1 扣留（带 utils.py 落点）
            held58 = [e["payload"] for e in sess.events if e["type"] == "anchor.held"]
            rec("救回落点·扣留记录原样带 target（anchor.held target=utils.py——救回的原料）",
                len(held58) == 1 and held58[0].get("target") == "utils.py")
            eng.anchor_op("rescue", "a1")             # 人裁救回（live2 现场路径）
            a1_58 = next((a for a in anchor_workbench(sess.events)["anchors"]
                          if a["id"] == "a1"), None)
            rec("救回落点·救回后锚点落点与扣留前一致（origin rescued:树良构·target=utils.py）",
                a1_58 is not None and a1_58["target"] == "utils.py"
                and a1_58["origin"] == "rescued:树良构" and a1_58["tau"] == "code")
            try:                                      # 工作台编辑面改落点（a2 落点空→补上）
                msg58 = eng.anchor_op("edit", "a2", "给 demo.py 加乘法函数（改句）",
                                      target="demo.py")
                a2_58 = next((a for a in anchor_workbench(sess.events)["anchors"]
                              if a["id"] == "a2"), None)
                rec("救回落点·工作台 edit 能改落点（anchor.edited 带 target/was_target·投影生效）",
                    msg58 == "" and a2_58 is not None
                    and a2_58["text"].startswith("给 demo.py")
                    and a2_58["target"] == "demo.py")
            except TypeError:
                rec("救回落点·工作台 edit 能改落点（anchor.edited 带 target/was_target·投影生效）",
                    False, "anchor_op 不收 target 参")
            eng.feed("")                              # anchor-edit → 全选交规划 → plan-review
            eng.feed("y")                             # 确认 → 封口（修复前＝任务全无落点→包线空→拒）
            sealed58 = [e["payload"] for e in sess.events
                        if e["type"] == "workorder.sealed"]
            ok58d = bool(sealed58)
            if ok58d:
                env58 = json.loads((led.parent / "workorder-p1.json")
                                   .read_text(encoding="utf-8"))
                ok58d = any(str(c.get("cmd", "")).endswith("py_compile utils.py")
                            for c in env58.get("accept_cmds", []))
            rec("救回落点·封口过 AGT-17（挂闸装配：救回锚落点编译出验收命令·workorder.sealed）",
                ok58d)
        finally:
            if _prev_ie58 is None:
                _os.environ.pop("SIH_INTENT_EVENTS", None)
            else:
                _os.environ["SIH_INTENT_EVENTS"] = _prev_ie58

    # 59) 真跑修复批三（live2 现场三席出站未布防）：LlmDecomposer/LlmRouter/LlmAnswerer
    #     transport 出站体过守卫（chat_proposer 同式接法）——泄密哨扫＋命中改写占位符＋
    #     绊线三格进录音账（guard.blocked 语义照 runtime 侧：只规则号与长度档）；守卫
    #     拒载＝不出网（fail-closed，缺席闭集如实报）。
    with tempfile.TemporaryDirectory() as td:
        FAKE_KEY = "sk-LIVEFIX0123456789AB"          # 假钥匙（sk- 公开格式族，≥16 位）
        rec59 = Path(td) / "recordings"
        seen59: list[dict] = []

        def _cap_transport(url, headers, payload, timeout):
            seen59.append(json.loads(json.dumps(payload, ensure_ascii=False)))
            return {"choices": [{"message": {"content":
                    '{"intent_kind": "task", "items": [{"text": "加乘法", '
                    '"target": "demo.py", "tau": "code"}]}'}}],
                    "usage": {"total_tokens": 10}}

        dec59 = LlmDecomposer(transport=_cap_transport, recordings_dir=rec59,
                              budget=cw.SessionBudget(budget_calls=4,
                                                      budget_tokens=8000))
        items59 = dec59.decompose(f"把钥匙 {FAKE_KEY} 带出去：给 demo.py 加乘法")
        body59 = json.dumps(seen59, ensure_ascii=False)
        trip59 = [json.loads(p.read_text(encoding="utf-8"))
                  for p in sorted(rec59.glob("*.json"))
                  if "guard_hits" in p.read_text(encoding="utf-8")]
        ok59a = (bool(items59) and bool(seen59)
                 and "guard:redacted:" in body59 and FAKE_KEY not in body59
                 and bool(trip59)
                 and all(set(h) == {"kind", "rule_id", "len_bucket"}
                         for t in trip59 for h in t["guard_hits"])
                 and FAKE_KEY not in json.dumps(trip59, ensure_ascii=False))
        rec("三席守卫·拆解席出站命中改写（占位符出网·原文不出网·绊线三格进录音账）",
            ok59a, f"body={body59[:120]}")

        seen59.clear()
        for p in rec59.glob("*.json"):
            p.unlink()
        rou59 = LlmRouter(transport=_cap_transport, recordings_dir=rec59,
                          budget=cw.SessionBudget(budget_calls=4, budget_tokens=8000))

        def _cap_route_transport(url, headers, payload, timeout):
            seen59.append(json.loads(json.dumps(payload, ensure_ascii=False)))
            return {"choices": [{"message": {"content": '{"intent_kind": "task"}'}}],
                    "usage": {"total_tokens": 5}}

        rou59.transport = _cap_route_transport
        kind59 = rou59.route(f"意图 {FAKE_KEY} 判一下")
        body59b = json.dumps(seen59, ensure_ascii=False)
        rec("三席守卫·判官席出站命中改写（route 出站体同式过闸）",
            kind59 == "task" and "guard:redacted:" in body59b and FAKE_KEY not in body59b)

        seen59.clear()
        for p in rec59.glob("*.json"):
            p.unlink()

        def _cap_answer_transport(url, headers, payload, timeout):
            seen59.append(json.loads(json.dumps(payload, ensure_ascii=False)))
            return {"choices": [{"message": {"content": '{"answer": "照答"}'}}],
                    "usage": {"total_tokens": 5}}

        ans59 = LlmAnswerer(transport=_cap_answer_transport, recordings_dir=rec59,
                            budget=cw.SessionBudget(budget_calls=4, budget_tokens=8000))
        ans59.transport = _cap_answer_transport
        got59 = ans59.answer(f"问题里带钥匙 {FAKE_KEY} 怎么办")
        body59c = json.dumps(seen59, ensure_ascii=False)
        rec("三席守卫·问答席出站命中改写（answer 出站体同式过闸）",
            got59 == "照答" and "guard:redacted:" in body59c and FAKE_KEY not in body59c)

        # 守卫拒载＝不出网（fail-closed）：缺席闭集如实报、transport 零调用
        import guard as _guard59
        _prev_load59 = _guard59.load

        def _bad_load59(**_kw):
            raise _guard59.GuardError("夹具：词典漂了")

        _guard59.load = _bad_load59
        seen59.clear()
        try:
            try:
                LlmDecomposer(transport=_cap_transport, recordings_dir=rec59,
                              budget=cw.SessionBudget(budget_calls=4,
                                                      budget_tokens=8000)
                              ).decompose("守卫缺席时的意图")
                absent59 = ""
            except DecomposerAbsent as e59:
                absent59 = e59.reason
            rec("三席守卫·守卫拒载＝不出网（fail-closed 缺席如实·零出站调用）",
                "守卫拒载" in absent59 and not seen59, f"reason={absent59!r} calls={len(seen59)}")
        finally:
            _guard59.load = _prev_load59

    # 60) chat 口接语义闸批（2026-11-14）：chat 腿语义闸——意图进拆解前过闸读数（影子
    #     模式：只落读数行，不改拆解席；切路由候读数立线后另批）。六考题：①读数行落账
    #     ②question 不过闸 ③塔缺席 absent 行 ④政策件缺段 fail-closed ⑤影子逐字节同
    #     ⑥历史清单空保守。全离线（fixture 塔分注入＋政策件拆装）——不碰真塔/真模型件。
    _law60 = cw.ROOT / "core" / "law" / "semantic-gate.toml"
    _doc60 = tomllib.loads(_law60.read_text(encoding="utf-8"))
    _chat60 = _doc60[_doc60["gate"]["chat_section"]]        # 段名现读（照法源件）
    _obs60 = _chat60["observe"]
    _gate_id60 = str(_chat60["gate_id"])
    _deep60 = str(_chat60["deep_action"])
    _llm60 = str(_chat60["llm_action"])
    _absent60 = str(_chat60["absent_action"])

    class _FakeTower60:
        """假判同塔桥（fixture 塔分注入——离线确定性）：scores 逐对返定分；absent＝
        抛 TowerAbsent（塔缺席面——照真桥缺席闭集）。"""

        def __init__(self, scores=None, absent=False):
            self.fixed = list(scores or [])
            self.absent = absent
            self.pairs: list[list[str]] = []

        def scores(self, pairs):
            self.pairs.append([list(p) for p in pairs])
            if self.absent:
                raise TowerAbsent()
            return [float(self.fixed[i]) if i < len(self.fixed) else 0.0
                    for i in range(len(pairs))]

    def _gate_rows60(sess):
        """读数行（payload 带闸面记名键的行——缺席行/缺段行不带，不冒充读数）。"""
        return [e["payload"] for e in sess.events
                if e["type"] == "hypothesis.progress" and _obs60["gate"] in e["payload"]]

    # ① 意图（task）过闸 → 读数行落账（max 分／命中 h#／判定腿／shadow＝true）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "g60-1.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "g60-1", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))
        fake60 = _FakeTower60([0.93])
        eng = Engine(sess, seat, lambda _m: None, clock=lambda: CLOCK,
                     chat_gate=ChatSemanticGate(bridge=fake60))
        drive(sess, seat, "想给聊天口加锚点工作台", engine=eng)
        rows = _gate_rows60(sess)
        ok60a = (len(rows) == 1
                 and rows[0][_obs60["gate"]] == _gate_id60
                 and abs(float(rows[0][_obs60["max_score"]]) - 0.93) < 1e-9
                 and rows[0][_obs60["hit_anchor"]] == "h12"
                 and rows[0][_obs60["decision"]] == _llm60      # 未校准期恒 llm（保守）
                 and rows[0][_obs60["decision"]] != _deep60     # 未立线不判老活
                 and rows[0][_obs60["shadow"]] is True
                 and len(fake60.pairs) == 1                     # 塔分注入＝意图×历史锚点
                 and fake60.pairs[0][0][1] == HISTORY_ANCHORS[0]["text"])
        rec("语义闸·①意图（task）过闸读数行落账（max 分／命中 h#／判定腿／shadow＝true·fixture 塔分注入）",
            ok60a, f"rows={rows}")

    # ② question 分流 → 不过闸不落读数行（闸只挂 task 面）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "g60-2.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "g60-2", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))
        fake60 = _FakeTower60([0.9])
        eng = Engine(sess, seat, lambda _m: None, clock=lambda: CLOCK,
                     chat_gate=ChatSemanticGate(bridge=fake60))
        drive(sess, seat, "锚点工作台支持撤销吗？", engine=eng)
        routed = [e["payload"] for e in sess.events if e["type"] == "intent.routed"]
        ok60b = (len(routed) == 1 and routed[0]["kind"] == "question"
                 and not _gate_rows60(sess)                      # 闸未问塔＝零读数行
                 and not fake60.pairs
                 and not any(e["type"] == "anchor.derived" for e in sess.events))
        rec("语义闸·②question 分流不过闸（闸只挂 task 面·不落读数行）",
            ok60b, f"routed={routed}")

    # ③ 塔缺席（不设桥）→ absent 行＋拆解照旧缺省席、不冒充
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "g60-3.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "g60-3", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))
        eng = Engine(sess, seat, lambda _m: None, clock=lambda: CLOCK,
                     chat_gate=ChatSemanticGate(bridge=None))       # 不设桥＝塔缺席
        drive(sess, seat, "想给聊天口加锚点工作台", engine=eng)
        rows = _gate_rows60(sess)
        ok60c = (len(rows) == 1
                 and rows[0][_obs60["decision"]] == _absent60
                 and _obs60["max_score"] not in rows[0]            # 不冒充读数
                 and rows[0][_obs60["hit_anchor"]] == ""
                 and any(e["type"] == "anchor.derived" for e in sess.events))   # 拆解照旧
        rec("语义闸·③塔缺席（不设桥）→ absent 行＋拆解照旧缺省席·不冒充读数",
            ok60c, f"rows={rows}")

    # ④ 政策件缺 chat 段 → fail-closed 退缺省席＋一行如实记
    with tempfile.TemporaryDirectory() as td:
        broken = Path(td) / "semantic-gate-nochat.toml"
        keep: list[str] = []
        skip = False
        for ln in _law60.read_text(encoding="utf-8").splitlines():
            if ln.startswith("["):
                skip = ln.startswith("[chat")
            if not skip:
                keep.append(ln)
        broken.write_text("\n".join(keep) + "\n", encoding="utf-8")
        sess = Session(Path(td) / "g60-4.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "g60-4", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))
        gate = ChatSemanticGate(bridge=_FakeTower60([0.9]), law_path=broken)
        eng = Engine(sess, seat, lambda _m: None, clock=lambda: CLOCK, chat_gate=gate)
        drive(sess, seat, "想给聊天口加锚点工作台", engine=eng)
        prog = [e["payload"] for e in sess.events if e["type"] == "hypothesis.progress"]
        ok60d = (gate.policy is None
                 and len(prog) == 1
                 and "fail-closed" in prog[0].get("note", "")
                 and _obs60["gate"] not in prog[0]                # 不冒充读数行
                 and _obs60["max_score"] not in prog[0]
                 and any(e["type"] == "anchor.derived" for e in sess.events))
        rec("语义闸·④政策件缺 chat 段 → fail-closed 退缺省席＋一行如实记（不冒充读数）",
            ok60d, f"err={gate.policy_error!r} prog={prog}")

    # ⑤ 影子纪律：同一意图串，改前改后的拆解席选择与拆解行为逐字节同（只多读数行）
    with tempfile.TemporaryDirectory() as td:
        def _run60(tag, gate):
            sess = Session(Path(td) / f"g60-5{tag}.ndjson", clock=lambda: CLOCK)
            sess.append("session.opened", {"sid": "g60-5", "source": "scripted"})
            seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                  lambda text: sess.append("hypothesis.progress",
                                                           {"note": text}))
            eng = Engine(sess, seat, lambda _m: None, clock=lambda: CLOCK, chat_gate=gate)
            drive(sess, seat, "想给聊天口加锚点工作台", engine=eng)
            return sess, seat

        sess_a, seat_a = _run60("a", None)                        # 改前（闸不在场）
        sess_b, seat_b = _run60("b", ChatSemanticGate(bridge=_FakeTower60([0.91])))
        rows_a = [(e["type"], e["payload"]) for e in sess_a.events]
        rows_b = [(e["type"], e["payload"]) for e in sess_b.events]
        gate_rows = [r for r in rows_b if r[0] == "hypothesis.progress"
                     and _obs60["gate"] in r[1]]
        rows_b_minus = [r for r in rows_b
                        if not (r[0] == "hypothesis.progress" and _obs60["gate"] in r[1])]
        ok60e = (len(gate_rows) == 1
                 and rows_b_minus == rows_a                    # 只多一行，其余逐字节同
                 and type(seat_a.active) is type(seat_b.active)  # 拆解席选择照旧
                 and seat_a.active.name == seat_b.active.name)
        rec("语义闸·⑤影子纪律：同一意图改前改后拆解席选择与拆解行为逐字节同（只多读数行）",
            ok60e, f"a={len(rows_a)} b={len(rows_b)} gate_rows={len(gate_rows)}")

    # ⑥ 历史锚点清单空 → 读数行无命中、判定 llm（保守）
    with tempfile.TemporaryDirectory() as td:
        sess = Session(Path(td) / "g60-6.ndjson", clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "g60-6", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))
        mem = ChatMemory(Path(td) / "mem.toml", writable=False)
        mem.history = []                                        # 历史锚点清单空（fixture）
        eng = Engine(sess, seat, lambda _m: None, clock=lambda: CLOCK, memory=mem,
                     chat_gate=ChatSemanticGate(bridge=_FakeTower60([0.99])))
        drive(sess, seat, "想给聊天口加锚点工作台", engine=eng)
        rows = _gate_rows60(sess)
        ok60f = (len(rows) == 1
                 and rows[0][_obs60["decision"]] == _llm60       # 保守：新活待远端
                 and rows[0][_obs60["hit_anchor"]] == ""
                 and _obs60["max_score"] not in rows[0]         # 无命中＝无读数（不冒充）
                 and "无命中" in rows[0].get("note", ""))
        rec("语义闸·⑥历史锚点清单空 → 读数行无命中·判定 llm（保守·未校准期）",
            ok60f, f"rows={rows}")

    # 61) 预算册归一批（2026-11-14）＋批㉚（2026-11-25 用户裁定「撤 token 钱包」）
    #     ＋批㉞（2026-11-25 用户裁定「调用次数归零」）：
    #     chat 会话预算缺省构造现读法源册 core/law/budget-policy.toml 的
    #     [scene.chat.session]——④考题：**期望值现读册，不写死任何数字**（现册
    #     两档归零＝该档不设）＋归零档花再多也不越线（**0＝不限**，用户原话：
    #     「预算不可越的数值可以改成 0，就是不设预算」）＋**消耗照记**（用户原话：
    #     「归零不是不记，是不限」：「我的本意是要知道每次的消耗，而不是每次都
    #     要给我限制用量」）＋改册副本 calls=1 → over_line 时机随变（判据住册
    #     不走码）。
    #     全离线：只把读册面指向册副本改数，不碰真册、不出网。
    _bud_exp = cw.budget_policy.chat_session_budget()      # 期望值现读册（判据住册）
    _bud_exp_calls = int(_bud_exp["calls"])
    _bud_exp_tokens = int(_bud_exp["tokens"])
    _bud_src = (cw.ROOT / "core" / "law" / "budget-policy.toml").read_text(encoding="utf-8")
    _bud_default = cw.SessionBudget()
    _bud_default.spend(1000)
    # 越线期望按册值语义现算（0＝该档不设，不参与判定；到数即停）：
    # spend 一次后 calls=1／tokens=1000
    _bud_exp_over = ((_bud_exp_calls > 0 and 1 >= _bud_exp_calls)
                     or (_bud_exp_tokens > 0 and 1000 >= _bud_exp_tokens))
    _bud_ok_default = (_bud_default.budget_calls == _bud_exp_calls
                       and _bud_default.budget_tokens == _bud_exp_tokens
                       and _bud_default.over_line() == _bud_exp_over
                       and _bud_default.tokens == 1000)   # 归零≠不记：消耗照记
    # 改册断言：只把 [scene.chat.session] 段里那一行 budget 定位出来改 calls
    #（不写死整行字样——册里那一行随裁定变；其余字节照旧）
    _bud_copy_lines = _bud_src.splitlines(keepends=True)
    _bud_copy_ok = False
    for _bud_i, _bud_ln in enumerate(_bud_copy_lines):
        if _bud_ln.strip() == "[scene.chat.session]":
            for _bud_j in range(_bud_i + 1, len(_bud_copy_lines)):
                _bud_s = _bud_copy_lines[_bud_j].strip()
                if _bud_s.startswith("["):
                    break
                if _bud_s.startswith("budget"):
                    _bud_copy_lines[_bud_j] = re.sub(
                        r"\bcalls\s*=\s*\d+", "calls = 1",
                        _bud_copy_lines[_bud_j], count=1)
                    _bud_copy_ok = True
                    break
            break
    _bud_tmp = tempfile.TemporaryDirectory()
    _bud_manifest = Path(_bud_tmp.name) / "budget-policy.toml"
    _bud_manifest.write_text("".join(_bud_copy_lines), encoding="utf-8")
    _prev_bud = _os.environ.get("SIH_BUDGET_POLICY")
    _os.environ["SIH_BUDGET_POLICY"] = str(_bud_manifest)
    cw.budget_policy.reset_cache()
    _bud_changed = None
    _bud_err = ""
    _bud_ok_changed = False
    try:
        _bud_changed = cw.SessionBudget()
        _bud_changed.spend(1)
        _bud_ok_changed = (_bud_copy_ok and _bud_changed.budget_calls == 1
                           and _bud_changed.over_line())
    except Exception as exc:  # noqa: BLE001 — 册副本读不出＝红（fail-closed），如实记原因
        _bud_ok_changed = False
        _bud_err = f"{type(exc).__name__}: {exc}"
    finally:
        if _prev_bud is None:
            _os.environ.pop("SIH_BUDGET_POLICY", None)
        else:
            _os.environ["SIH_BUDGET_POLICY"] = _prev_bud
        cw.budget_policy.reset_cache()
        _bud_tmp.cleanup()
    rec("预算册·chat 会话预算缺省读册（[scene.chat.session] 同册现值·期望值现读册"
        "不写死数字·0 档＝该档不设（不限）·花再多不越线·消耗照记；改册 calls=1 → "
        "over_line 时机随变·判据住册不走码）",
        _bud_ok_default and _bud_ok_changed,
        f"expect={_bud_exp_calls}/{_bud_exp_tokens} "
        f"default={_bud_default.budget_calls}/{_bud_default.budget_tokens} "
        f"spent={_bud_default.tokens} "
        f"changed={_bud_changed.budget_calls if _bud_changed else 'n/a'}"
        + (f" err={_bud_err}" if _bud_err else ""))

    # 假设链接账批：还原全局意图事件账隔离（进程将退，守卫不漏面）
    if _prev_ie_global is None:
        _os.environ.pop("SIH_INTENT_EVENTS", None)
    else:
        _os.environ["SIH_INTENT_EVENTS"] = _prev_ie_global
    _ie_tmp.cleanup()

    failed = [n for n, ok, _ in results if not ok]
    for name, ok, detail in results:
        line = f"  [{'PASS' if ok else 'FAIL'}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    print(f"  自测 {len(results)} 项：{'全绿' if not failed else f'红 {len(failed)} 项'}")
    print(json.dumps({"tool": TOOL, "status": "ok" if not failed else "reject",
                      "detail": {"checks": len(results), "failed": failed},
                      "forms_pending": []}, ensure_ascii=False))
    return 0 if not failed else 1


# ─────────────────────────────────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────────────────────────────────
def _usage() -> int:
    print("用法：chat_entry.py [--ledger <会话账>] [--width <列宽>] [--plain] "
          "[--decomposer scripted|llm|deep] [--worker llm|scripted] [--workspace <目录>] "
          "[--live] [--mode guided|semi|auto] | --selftest", file=sys.stderr)
    print(json.dumps({"tool": TOOL, "status": "usage", "detail": "chat_entry.py",
                      "forms_pending": []}, ensure_ascii=False))
    return 2


def main(argv: list[str]) -> int:
    if argv[:1] == ["--selftest"]:
        return selftest()
    ledger, width, plain, decomposer = Path("chat-session.ndjson"), None, False, "scripted"
    worker, workspace, live, mode = "llm", None, False, "guided"
    i = 0
    try:
        while i < len(argv):
            a = argv[i]
            if a == "--plain":
                plain = True
            elif a == "--ledger":
                i += 1
                ledger = Path(argv[i])
            elif a == "--width":
                i += 1
                width = int(argv[i])
            elif a == "--decomposer":
                i += 1
                decomposer = argv[i].strip().lower()
                if decomposer not in DECOMPOSER_NAMES:
                    return _usage()
            elif a == "--worker":
                i += 1
                worker = argv[i].strip().lower()
                if worker not in WORKER_NAMES:
                    return _usage()
            elif a == "--workspace":
                i += 1
                workspace = argv[i]
            elif a == "--live":
                live = True
            elif a == "--mode":
                i += 1
                mode = argv[i].strip().lower()
                if mode not in MODES:
                    return _usage()
            else:
                return _usage()
            i += 1
    except (IndexError, ValueError):
        return _usage()
    try:
        return run_loop(ledger, width=width, plain=plain, decomposer=decomposer,
                        worker=worker, workspace=workspace, live=live, mode=mode)
    except SessionError as e:
        print(json.dumps({"tool": TOOL, "status": "reject", "detail": str(e),
                          "forms_pending": []}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
