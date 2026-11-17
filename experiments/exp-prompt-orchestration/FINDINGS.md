# 提示词编排与上下文裁剪——五框架侦察汇总（exp-prompt-orchestration）

> 侦察日 2026-11-17/18；五路并行探索席产出（AiCoder／SpeCoder 系／LiteSys＋sgos／Cell／MiniMax-Plugins＋research 存货），本件是主编排的汇总结，原文细节在各探索席报告（会话留档）。目的：为 sihankor 施工会话的「只读不写／打转冻笔」病找通用机关，防过拟合纪律贯穿（只收任务无关的机制，不收 benchmark 特装措辞）。

## 一、按 sihankor 四要素归组的可用机关清单

### A. 工牌 charter（分段与结构）
| 机关 | 出处 | 可借鉴点 |
|---|---|---|
| 三层 rules（全局铁律/角色边界/可复用片段）＋ wiki-link 展开＋L1→L2→L3 固定拼接 | AiCoder rules/global.md(35行)＋rules/*.md＋spec-flow-04-rules.md:451-508 | charter 分层模板，全展开仅 100-140 行——长度纪律本身值得抄 |
| severity=must 标记＋checkbox 形 | AiCoder rules/global.md:6 | 约束「可逐条判违反」，比散文可审计 |
| charter 三段式：固定抬头（身份/同伴）＋可变增量＋固定尾（行为契约/沉默协议）；固定部分先占预算、增量用剩余 | Cell orchestrate.py:573-611（预算分法 596-604：MAX_DELTA_LINES=24、32KB 帽） | 工牌组装的直接样板 |
| front matter 三件套：stage/tools 白名单/human_checkpoints | SpeCoder defaults/skills/*.md:1-8 | 工牌数据化：阶段、工具面、必停点 |
| 角色写通道锁（每角色锁死一条写通道）＋「只读不写：绝不修改…」 | AiCoder rules/architect-agent.md:18 等；SpeCoderBoot spe-master-agent.md:16-27 | 多角色互踩的结构性防呆 |
| 「连续失败 2 次须暂停」一句话进工牌 | SpeCoderBoot spe-executor-agent.md:27 | 零成本防打转 |

### B. 每轮装配（注入什么、怎么省）
| 机关 | 出处 | 可借鉴点 |
|---|---|---|
| watermark 差集增量装配：seq 游标反推（不另存状态）、PASS 也推进游标、「没有新东西根本不派」 | Cell orchestrate.py:531-540＋dispatch-design.md:57-75 | **本报告最值的一条**：多轮装配只补增量；游标从事件流反推防漂移 |
| 探索/精确双档：有 ID 全文（不截断）、无 ID 截断 ≤3 条×500 字＋「truncated, total N」尾注；截断预算写进工具 docstring（选工具前知道成本） | SpeCoder specs.py:47-51,65-97,148-156＋ADR-003 | 工具结果回灌的分档宪法 |
| 大载荷外置 stub：>4KB 落盘、上下文只留「digest＋开头预览＋读回命令」；「落盘失败不许丢内容」「外置不省推理只省上下文」 | Cell blobstore.py:69＋blob-offload.md:23-44 | cat -n 大文件回灌烧预算的直接解 |
| 工具懒加载：平时「真名＋一句话（≤80 字）」、点名后展开、已展开排前面不被裁、丢弃报数 | Cell tool_index.py:49,231-269 | 工具清单本身也是上下文 |
| 按阶段裁工具面（环境变量分组 remove_tool） | SpeCoder server.py:103-141＋ADR-020（8000 字/40 工具帽） | 工具列表按步换装 |
| brief 速览（5 行：计数/阶段/阻塞/下一步）vs 全量看板按需 | SpeCoder dashboard.py:101-146 | 状态注入用 brief 形 |
| 路径路由注入：规则 md 带 paths front matter，触达文件才装配；「（精简版）」命名纪律 | sgos .trae/rules/*.md | 每轮按触达装配的 declarative 实现 |
| 占位符替换后回显「⚙️ 参数已配置」清单 | SpeCoder server.py:1169-1186 | 注入留痕防漂移 |
| 「沉默也记账」（PASS 留最省一行，否则事后无法解释他看过） | Cell notes-b14.md:29-36 | 停滞/沉默留痕 |

### C. 工具结果回灌（格式与纪律）
| 机关 | 出处 | 可借鉴点 |
|---|---|---|
| 截断三件套：truncated 标志＋total 原始计数＋先排序后截（保被截的是低危） | AiCoder base_server.py:111-120＋git_artifact_server.py:246-251 | 回灌残片不冒充全貌 |
| error 信封回喂不中断：unknown 分类一律回喂让模型自救，只有 fatal 才停；「错误是给模型的信息，不是给引擎的异常」 | Cell loop-design.md:46-51 | 工具失败也是信号 |
| payload/observe 分栏：耗时等观测数据不进模型面 | Cell tools.py:267-273 | 计时器噪声不进上下文 |
| 来源标签词表：[工具返回]/[模型知识—待核实] 贴同句标注；冲突并列不静默二选一 | MiniMax openscience CLAUDE.md:113-129＋guardrails.md:234-242 | 模型记忆与工具返回永久可分 |
| 「预期 vs 实际」合约差异表（spec→结构化合约→AST 比对） | SpeCoder contracts.py:317-473 | 锚定的机器化形态 |
| 写后自动回灌：文件保存→影响面分析→高风险输出「⛔ 建议暂停调 apply-skill」 | SpeCoder implement-feature.md:42-44＋impact.py | 回灌即附强制下一步 |

### D. 停滞提醒与防打转（对「冻笔」最对症）
| 机关 | 出处 | 可借鉴点 |
|---|---|---|
| 「永远给一条可执行的具体下一步」：建议带理由＋备选＋**可直接复制的工具调用语句** | SpeCoder skill_orchestrator.py:15-125＋dashboard.py:498-548 | 停滞提醒的最佳形态＝具体下一步而非泛泛催促 |
| 调查面物理封顶：search ≤3 条×500 字、每阶段强制 capture 产物（无产物=违规） | AiCoder document_server.py:91-99＋rules/global.md:11 | 「不催写，让读便宜到不必防」＋「必写保证」 |
| 3 轮循环硬上限＋人工介入报告模板（YAML：原始需求/各轮历史/顽固问题分析） | SpeCoder ADR-013＋code-compliance.md:91 | 超限出口的现成模板 |
| 抖动检测：审计日志阈值（24h×3 次 blocked）自动产教训文件（现象/根因/建议三段） | SpeCoder lessons.py:19-58 | 引擎侧判停滞，不靠 prompt 自觉 |
| 停滞提醒三件：「卡在哪＋已持续多久＋人话 reason」（全部纯函数现算）＋每个决策 return 带人话 reason | Cell compact.py:401-440＋全景总览.md:373-375 | 面板上看得见为什么没动 |
| 「连续失败计数器」（同件坏工具连败封顶）——Cell 自曝未做等裁定 | Cell loop-design.md:129-131 | sihankor 可补上的洞 |
| 同阶段卡住超一次 revise → 流程级诊断建议（调整画像/缩小范围）而非无脑三跑 | MiniMax research-lifecycle SKILL.md:225 | 打回循环的升级出口 |
| get_last_error 单点回灌（修复轮开工先注入上轮错误）＋「盲重试＝假进度」反面教材 | AiCoder pipeline_server.py:134-160＋developer_backend.py:290-292 | 打回重试必须挟带变更 |
| audit_lines 词面核对（asked/done/gaps/unanswered 四清单；「好的/谢谢」不算答）＝模型判官的廉价前置过滤 | Cell compact.py:342-375 | 收尾前机械核对「要的 vs 做的」 |

### E. 防漂移与结构纪律
| 机关 | 出处 | 可借鉴点 |
|---|---|---|
| 压缩触发用「占当轮窗口比」非绝对 token（窗口未知不当作达标放行）＋三层线（可用/硬 0.95/检查 0.8） | Cell trigger.py:12-16＋compact.py:194-218 | 跨模型跑的硬需求 |
| 压缩四件套：用户原话逐字＋助手活可查（指路不复制）＋尾巴原样保留＋摘要显式指令 | Cell compact.py:497-574 | 摘要不撒谎 |
| 换段交接便条对模型伪装成自然衔接（不暴露「你被压缩过」）；bot_told 恒假 | Cell compact.py:560-574 | 换工牌叙述纪律 |
| 规格变测试（先全红）→代码到绿；规格改动只进 CHANGELOG 不回写 | Cell SPEC/00-总纲.md:4 | 规格常驻形态＝红绿测试常驻 CI |
| 炸桩测试证纯函数（把 open/socket 换成会炸的桩跑裁决函数） | Cell compact-design.md:75-79 | 确定性靠跑出来不靠注释 |
| 指针存在性校验（悬空「详见 xxx」全落空的教训） | sgos global.md:32-33 反面 | 装配引用必须验存在 |
| 上下文不完整拒绝开工（画像 [填空] 未填即停）＋访谈可恢复（断点续谈） | MiniMax CLAUDE.md:92-96＋cold-start SKILL.md:98-102 | 防带空白猜测开工 |

## 二、对 sihankor 冻笔病的方向映射（多方向，皆任务无关机制）

- **方向 P1（最对症）｜停滞提醒升级为「具体下一步」**：stall nudge 现在是泛泛催促；改为装配面注入机械现算的「建议下一步：写 <文件>（考题 N 在等）」——从账本现算（已读集合＋考题点名＋零写动作），零任务知识。对应 D 表第 1 条。
- **方向 P2｜重复读降级**：同文件第 N 次读的回灌自动降级（「已读 N 次，无新信息」＋视口收窄或 stub 化）——直接掐断「十连读」的预算烧法。对应 B 表外置 stub＋C 表三件套。
- **方向 P3｜探索预算声明**：search/glob 工具 docstring 预声明预算（≤N 条×M 字＋total），回灌带 truncated/total——调查面物理封顶。对应 B/C 表。
- **方向 P4｜产物存在性门**：工牌加「每 N 轮须有落盘产物」契约＋引擎侧零产计数进装配面（已有 stall nudge，加牙齿）。对应 D 表。
- **方向 P5｜charter 三段重组**（固定头/阶段增量/固定尾＋front matter 数据化）——较大重构，二期。
- **方向 P6｜watermark 增量装配**——多轮只补增量，最大的一条但动装配器核心，二期。
- **方向 P7｜指针存在性校验**——装配面引用验存在，悬空剔除，小而稳。

## 三、防过拟合自查

以上方向全部是**任务无关的机制类**（预算、分档、格式契约、计数器、指针校验），措辞不含任何 benchmark/任务特定内容；判据全部住数据件（册子/工牌/政策），代码只求值。P1 的「建议下一步」由账本现算生成，不编码任务知识——过拟合风险点已在设计层排除。

## 四、research 存货（未开发）

- vendor/ 子目录有 deepseek-harness/mcode/opencode/pi-agent/raven/zcode 六份 harness 源码快照未挖（各家提示词组织一手源码）。
- RESEARCH-CONTEXT-ANCHOR.md（压缩锚解剖——司衡前身手工版上下文管理）。
- 两篇零笔记 context 论文（Agentic Context Engineering／Context Language Models）候精读。
