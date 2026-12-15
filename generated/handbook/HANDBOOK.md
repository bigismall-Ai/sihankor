<!-- 本件为机械投影，由 `sih handbook` 生成，勿手改；手改会在下次生成被覆盖。 -->
<!-- inputs_sha: ce406761722352c7 -->

# 运行时手册（机械投影）

## 1. 概览

- 工具总数：35
- 能力面数：6
- 法条数：34
- 已签：31
- 未签：3
- 资产数：6
- 资产已签：5
- 资产漂移：1
- 资产未签：0
- 资产缺失：0
- 资产面：封存旧账（切换后页签不入本表；页账真签见包仓）

## 2. 能力面表

| 能力面 | 工具数 | 预算(calls/tokens/ctx) | 判据 | 挂在哪张计划的哪步 |
|---|---|---|---|---|
| applier | 4 | 0/0/2000 | — | fix_bug:apply、fix_bug:commit、fix_bug_self:apply、fix_bug_self:commit、intent_pre:apply、intent_pre:commit |
| builder | 22 | 0/0/12000 | — | — |
| checker | 4 | 0/0/8000 | tests_pass | fix_bug:verify、intent_pre:verify |
| implementer | 8 | 0/0/12000 | — | fix_bug:investigate、intent_pre:investigate |
| implementer_self | 7 | 0/0/12000 | tests_pass | fix_bug_self:investigate、fix_bug_self:verify |
| preflight | 2 | 0/0/2000 | — | intent_pre:intent_decompose |

## 3. 工具表

| 工具 | 一句话用途 | 出现在哪些能力面 |
|---|---|---|
| apply_patch | 把补丁写进工作目录的当前分支；先验旧哈希。 | applier |
| ask_user | 向人提问并暂停会话（状态转 awaiting_input，与 awaiting_approval 平级）；落 question.asked。 | builder |
| background_job | 后台作业四操作：start 起一条命令（日志 bg/<job_id>.log、pid bg/<job_id>.pid，返回短 hash 的 job_id）；list 列作业；output 取增量（上次读到哪、这次新增多少，带 out_sha）；kill 杀进程组并返回最终退出码。 | builder |
| declare_unknown | 明说「没读全」：reason 必填，missing 必须逐项等于『要求读的减已读的』（CTX-19 不足必留清单）；差集不符即拒。 | — |
| dump | 一次读工作目录内一个文本文件的**全文**（不设 start/end，不截行）。 | — |
| edit_file | 在文件里做唯一片段替换：old 必须恰好出现 count 次，否则拒（错误里写明实际出现几次）。 | builder、implementer |
| expand | 按行取回指针卡（artifact:<sha16>.json）里的原文；1 起行号，可省 end 表示到末尾。 | implementer |
| git_branch | 建／切一条沙箱分支；只在会话克隆里动，不碰原仓。 | — |
| git_commit | 把暂存内容提交到当前分支；先验树哈希，防批完又改；高风险，须人签。 | applier |
| git_diff | 看工作区相对 HEAD 的改动；只读。 | builder、checker、implementer、implementer_self |
| git_rollback | 把工作区硬回滚到会话起点（只允许会话自己的 base）；提交历史里留回炉记录。 | applier |
| git_status | 看当前分支、工作区是否干净；只读。 | builder、implementer、implementer_self |
| git_tree | 把工作区改动暂存并算出树哈希（提交审批绑的就是它）。 | applier |
| glob | 按路径模式列文件（支持 *／**／?）；结果相对会话工作区，越界即拒；默认跳过 .git／node_modules／.venv／__pycache__；路径字典序，limit 默认 200，超出标 truncated。 | builder |
| intent_decompose | 把一句话需求拆成任务树（M1 起默认走本仓本地管线：出卡→填卡→收表三闸→挂枝；模型只经 provider 层，可用 SIH_BASE_URL／SIH_API_KEY 指端口）。 | preflight |
| memory | 长期记忆：read（query?／k=10，按 BM25×score 排序）、append（text 必填，kind 缺省 lesson，confidence 缺省 0.6）、edit（id＋新 text，追加新 revision）、forget（id＋reason，追加墓碑）、stats（每 scope 条数／均分／最近更新／WAL 水位）、compact（按分值淘汰到每 scope K=200，WAL 超 5MB 或 1 万行触发；快照原子替换＋WAL 压进 archive（zstd＋字典），落 memory.compacted）、verify（archive＝压缩件 sha16，解压后 sha256 复核，不符即失败关闭）。 | builder |
| preflight | 零模型预检：跑一次项目测试、抽失败堆栈帧（path／symbol／lineno／行段）、清 .pytest_cache 与 __pycache__，并断言工作树字节不变；不调模型、不改树。 | preflight |
| present | 声明「这些文件是本次交付物」。 | builder |
| propose_patch | 生成补丁预览（旧哈希／新哈希／diff），不落盘；优先 old＋new 唯一片段替换，也可 new_content 整文件重写。 | builder、implementer、implementer_self |
| read_file | 读工作目录内一个文本文件；大文件用 1 起始的行号范围只读相关段。 | builder、checker、implementer、implementer_self |
| report_verdict | 验收员提交结构化判定 pass/fail/unknown；不写文件、不改代码。 | checker、implementer_self |
| run_probe | 只跑探针目录下的 pytest（收集面钳在探针目录内，不跑全仓套件）。 | — |
| run_tests | 跑项目自己的测试（pytest 或 unittest 自动识别），输出归一后入账；失败时附带失败堆栈涉及的源文件 `stack_files`（相对工作目录，CTX-18 取数口径）。 | builder、checker、implementer_self |
| search | 在工作目录内按字面找词；只读，不写。 | builder、implementer、implementer_self |
| shell | 在会话工作区内跑一条命令（/bin/sh -lc）：cwd 不得越界，超时即杀进程组；stdout／stderr 各截到 8KB（头 6KB＋尾 2KB，中间标 …truncated N bytes…）；子进程环境清掉 SIH_* 与 *_KEY／*_TOKEN（钥匙不漏进输出）。 | builder |
| symbol_search | 标准库 ast 符号检索（不接 LSP）：扫工作区内 .py，默认跳过 .git／node_modules／.venv／__pycache__／build／dist。 | builder |
| task_done | 收尾闸：本会话至少一次成功 present、交付物此刻仍在且 sha 未变、validation 逐条对上账本里真跑过的 run_tests／shell／background_job 输出、当前步骤挂了 gate 时该门已判 pass。 | builder |
| webfetch | 抓一个 http/https 页面并转正文（markdown＝去 script/style 的朴素文本，text＝原文）。 | builder |
| webindex | 自研搜索索引四操作：add 加源（url 单页／sitemap 站点地图／dir 本地文档目录／seed 一组 URL）；crawl 对已加源增量抓取（守 robots.txt 与 Crawl-delay，单域名串行、间隔≥1 秒，页数上限 200、深度 2、单页 2MB，只收 html/plain/markdown，URL 规范化＋同内容 sha16 去重，逐页落 crawl_log）；stats 报文档数／词项数／最近更新／占用字节；drop 删源（连带文档）。 | builder |
| websearch | 多后端搜索：默认 local＝查我们自建的 SQLite＋FTS5 索引（用 webindex 建索引）；也可选 searxng（需 SIH_SEARCH_URL）或 tavily／brave／exa／serper（各需对应 API key 环境变量）。 | builder |
| worktree_create | 在会话工作区**同级目录**建 `sih-wt-<name>`（detached，不落工作区内）；name 只许 [a-z0-9][a-z0-9-]{0,40}，同名已存在即拒。 | builder |
| worktree_list | 解析 git worktree list --porcelain，返回每块 worktree 的 path／head／branch?／bare?，并用 current 标出当前会话工作区。 | builder |
| worktree_remove | 只删我们建的 `sih-wt-*`（且不在会话工作区内、已在 git 登记）；干净才删。 | builder |
| write_file | 把 content 写进工作目录内的文件：mode=overwrite 整体覆盖、append 追加；create_dirs 缺省 true 自动建父目录。 | builder、implementer |
| write_probe | 把探针测试件写进探针目录（目录名现读探活册 [probe_channel].dir）。 | — |

## 4. 法条表

| 编号 | 一句话 | 状态 |
|---|---|---|
| BLOB-01 | 往返恒等 | 已签 |
| BLOB-02 | 内容寻址 | 已签 |
| BLOB-03 | 不可变（重复写幂等，异内容拒） | 已签 |
| BLOB-04 | 回收可审 | 已签 |
| BLOB-05 | 单一写径（artifact 写入必过 blobstore） | 已签 |
| CTX-01 | 上下文分节装配 | 已签 |
| CTX-02 | 预算不越（预算住章程） | 已签 |
| CTX-03 | 丢弃留痕 | 已签 |
| CTX-04 | 上下文钉版（规范形） | 已签 |
| CTX-05 | 入选有据（回指可解） | 已签 |
| CTX-06 | 摘要保引用 | 已签 |
| CTX-07 | 交接不扩权 | 已签 |
| CTX-08 | 分解要覆盖 | 已签 |
| CTX-09 | 工具输出不可信（须独立复核） | 已签 |
| CTX-10 | 花费可复算 | 已签 |
| CTX-11 | 装配服务意图 | 已签 |
| CTX-12 | 陈旧传播 | 已签 |
| CTX-13 | 交接声明显式 | 已签 |
| CTX-14 | 预算双面 | 已签 |
| CTX-15 | 小节必有已声明种类 | 已签 |
| CTX-16 | 单元预算与指针 | 已签 |
| CTX-17 | 所见即所哈希 | 已签 |
| CTX-18 | 取数覆盖 | 已签 |
| CTX-19 | 不足必留清单 | 已签 |
| CTX-20 | 定位有据 | 已签 |
| CTX-21 | 读数留段 | 已签 |
| CTX-22 | 装配即送达 | 已签 |
| CTX-23 | 凡逐出必标类 | 待签 |
| CTX-24 | 冷面回读检查点 | 待签 |
| CTX-25 | 稳定前缀无易变件 | 已签 |
| CTX-26 | 动态面近生成点 | 已签 |
| CTX-27 | 无损先于有损 | 已签 |
| CTX-28 | 注入槽位声明 | 已签 |
| CTX-23-full | 证伪才许逐出（pure_law） | 待签 |

## 5. 渲染策略表

| kind | 槽位 | 顺序 |
|---|---|---|
| history | channel | — |
| tool-def | channel | — |
| tool-result | channel | — |
| verify-result | history | 10 |
| charter | system | 10 |
| project-rule | system | 20 |
| memory | system | 30 |
| locator | system | 40 |
| cold-summary | system | 50 |
| progress-mirror | system | 55 |
| session-legacy | system | 56 |
| task | user | 10 |
| intent-tree | user_prefix | 10 |

## 6. 判据注册表

| 名字 | 语义一句 |
|---|---|
| command | 跑任务定义里的 `command`（会话工作区里、经 shell）：退出码 0 即 pass。 |
| nodes_pass | 按测试节点判卷：SIH_TEST_SELECTOR > 计划 test_selector > 整项目（旧行为）。 |
| tests_pass | 旧判据（行为逐字节不变）：模型自报 → report_verdict → 最后一次 run_tests。 |

## 7. 待签清单

- CTX-23　凡逐出必标类
- CTX-24　冷面回读检查点
- CTX-23-full　证伪才许逐出（pure_law）

## 8. 资产表

| 资产 | 路径 | 指针 | 现值 | 依据 | 状态 |
|---|---|---|---|---|---|
| A1 | engine/runtime/config/ctx-profiles.toml | profile.long_horizon_bugfix.context_tokens | 32000 | F7/F8 与 F11/F12：16k 1/3、32k 6/6、64k 2/3 | 已签 |
| A2 | engine/runtime/config/ctx-profiles.toml | profile.long_horizon_bugfix.shares.tool-result | 0.42 | 批 15：32k 下 tool-result 份额 .16→.45 定标；批⑳甲乙重配平 −.03 让渡给验收结果段（verify-result）＝现值 .42——批 b58 对账（声明随已批改动更新，照批 68 先例） | 已签 |
| A3 | engine/runtime/config/agents.go.toml | capability.writer.budget.tokens | 600000 | 批 15 实测：每轮约 17k×24 轮≈408k，300k 会在第 18 轮硬停 | 已签 |
| A4 | engine/runtime/config/tasks.toml | task.bugfix.reasoning_effort | low | 批 32：同请求 high→941／low→243 思考 token，掉分验证见批 32 报告 | 漂移 |
| A5 | engine/runtime/config/render_policy.toml | <whole-file> | sha256:110d2fa5a86a200c3bb0c902acbec344a490cce3f74341f7596f1b575209eb89 | 批 68：渲染去向政策件；整件签，任一 kind 去向变更即漂移。冷热面一批（law/ctx-cold-hot）新增 cold-summary 槽位；批⑳甲乙再加 verify-result 通道路由（阶段提示词入 manifest）——**声明已随新文件对账（批 b58，照批 68 先例），签核包与签名待人重产重签（b58 停在人签形）**。批 78 加 progress-mirror 槽位（进步镜去向：system 槽，trusted 事实面照 cold-summary 同款口径）——**声明随已批改动更新，照批 68／b58 先例**，签核包与签名仍待人重产重签。bench 引擎修复批加 session-legacy 槽位（park 重开的上轮遗产去向：system 槽 order 56——trusted 事实面照 cold-summary／progress-mirror 同款口径；四题批实锤：政策件缺此声明 → 渲染失败关闭整包拒发，8 个重开局零消息零 token）——**声明随已批改动更新，照批 68／b58／b78 先例**，签核包与签名仍待人重产重签。 | 已签 |
| A6 | generated/enforcement/hardcode-baseline.json | <whole-file> | sha256:266e23f2e4eaed743c23e8a4ecbf82067688b881039460d3f0fe4798f5e02ad8 | 搬家（B-040，7758f4df）前 @1 基线读数：position_literal 477／root_var_concat 59／segment_rebuild 732／level_count 483／law_command 38／law_position 9；搬家后按当前树 ec33995a 实算：position_literal 693／root_var_concat 67／segment_rebuild 605／level_count 126／law_command 0／law_position 1（差异为搬家效应，按当前树 --repin 重钉，版式 @2，repin=true） | 已签 |

## 9. 题库跑批器

| 项 | 值 |
|---|---|
| 题库册 | bank_assets/bank.toml |
| 题数 | 45（在册 45） |
| 考场分布 | self 2、swe-bench-lite 20、swe-rebench 20、terminal-bench 3 |
| 类别分布 | bugfix_nodes 40、recreate 5 |
| 环境形分布 | local-venv 22、remote-docker 23 |
| 真模型档护栏 | max_tokens=0｜max_rounds=0 |
| 成绩账字段闭集 | question、round、tokens、tokens_in、tokens_out、verdict、source、wall_seconds、session_id、diff、reason、abort_kind、image_digest、bank_sha256、gold_e2e、ts、engine_version、engine_deploy、provider、model、ts_start、ts_end、lineage、attempt、diff_bytes、coverage_class、failure_class、judged_nodes、network_route、model_runtime、model_weights_sha256 |
| 成绩行终态闭集 | pass、fail、aborted、rejected、pending、awaiting_input |
| 坏收场死因闭集 | crash、guardrail、copy_pollution、transport、truncated、empty、external_cancel、wrapper_timeout |
| 前置闸终态闭集 | pending、awaiting_input |

## 10. 轮次预算与收口参数

| 能力面 | 轮数上限 | 收敛比例 | 停滞轮数 |
|---|---|---|---|
| applier | 0 | — | — |
| builder | 0 | — | 3 |
| checker | 0 | — | — |
| implementer | 0 | 2/3 | 3 |
| implementer_self | 0 | — | — |
| preflight | 0 | — | — |

- 收敛提醒：步内预算已用比例达阈值、且本步尚无提案产物 → 恰投一次（「预算已过三分之二，开始收敛」）。
- 停滞提醒：连续若干轮无新证据（新文件读取或新搜索模式，按账本现算）→ 恰投一次（「调查似在打转」）。
- 两道提醒各自独立：谁先满足谁投，都满足各投一次，不互斥。
- 三档数字未校准 v1（校准读数待补）；出处与注记见能力面工牌能力面定义件（键 runtime_config／capabilities.toml）。

| 计划 | 无提案收口比例 | 交付收口比例 |
|---|---|---|
| fix_bug | — | — |
| fix_bug_pre | — | — |
| fix_bug_self | — | — |
| intent_pre | — | — |
| recreate_loop | 1/2 | 1/2 |

- 无提案收口提醒：产提案步（能力面持有 propose_patch 的步——investigate／build 类）轮数过半仍无一次成功补丁提案 → 恰投一次（「请把当前诊断落成补丁提案——部分修复也可交付，空卷将按失败判」）。
- 交付提醒：交付型步（能力面持有 present＋task_done 的步——build 类）轮数过半仍无一次 present 声明（被拒不算——被拒＝没声明成）→ 恰投一次（「请把已落盘的工作用 present 声明、task_done 收尾，让验收管线判定——红了会打回重试，按失败点迭代；没做完的部分如实写进 summary」）。
- 比例住计划件（键 runtime_config／plan.toml）；本单计划没声明就沿用 recreate_loop 段（生产值所在段）；值 "0"／缺段＝关（行为逐字节不变）。
- 无提案收口比例未校准 v1（20 题首分读数：空补丁 5 单 16-21 轮全在 30 轮上限内自然收口），候 bench/chat 多样化后重校。
- 交付比例未校准 v1（真活冒烟 s5da56876e1 读数：30 轮 24 shell 1 write 零交付轮尽空卷），候施工多样化后重校。
