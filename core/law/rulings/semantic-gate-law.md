# 语义闸立法（semantic-gate-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 用户裁定意旨（2026-11-14 原话意旨）：「本地的模型要用起来，我们的 benchmark 至少要过一道这个闸，看看它能干啥」——拆解组件升格为总门房（一切 LLM 参与的前置门，完备输入触发大模型暂退），本批先装 bench 这条腿。
- 立「语义闸」为 bench 考卷进引擎前的全本地前置门：结构完备 fail-closed 判定＋本地模型语义读数，完备即盖章直通（LLM 拆解席暂退记录、机械编译照旧）。本批零远端 LLM（闸全本地，不烧远端 token）；chat 链与引擎执行面不动（后续批）。
- 法源数据件 core/law/semantic-gate.toml（判据住数据件，代码零闭集字面量——动作名／结构项名／读数项名全现读，越闭集／缺段＝闸拒载 fail-closed）。执法面 runtime/bench/semantic_gate.py（闸体）＋runtime/bench/local_bridges.py（本地桥）＋runner.py／cli.py（接线）。
- 结构完备项闭集四项（机械面判定；缺任一项＝hold＋点名缺哪项）：problem_statement 非空／fail_to_pass 节点非空／base_commit 在场／金标件在盘。金标**只验在场，绝不读内容**（金标防泄漏——考题有金丝雀钉着）。v1 面向 nodes_pass＋local-venv 形考卷：command 形（无验收节点）与 remote-docker 形（无起点提交）会如实 hold，不冒充完备。
- 语义读数面：mode=observe（v1 只出读数不卡线）。读数项闭集两项——tower_link＝判同塔拼对分（题面首段截 512 字符↔每个验收节点逐对打分，出 max/mean——塔判的是同义度，此处作弱信号关联读数，语义口径如实记、不当判卷线）；fill_shape＝FT-9A 本地拆解形状（题面截 2048 字符套真实 breakdown 卡 prompt，读数＝子任务数＋τ 分布，τ 猜测＝确定性关键词启发）。阈值段留位标注「未校准 v1——候 20 题读数分布后立卡线」；语义读数 v1 不得触发 hold。
- 动作闭集两项：pass_through（直通盖章·LLM 暂退记录）／hold（结构缺件候人——fail-closed 出口）。两个名字缺一即拒载。
- 本地桥＝子进程薄封装：照抄 py 面三 runner（chat_tower_runner／chat_judge_runner／chat_fill_runner）的 stdin/stdout 协议，runtime 侧不 import py/ 任何件（两根纪律——协作只经子进程契约）。判桥在法源占位在册，v1 读数不消费。桥缺席（解释器不在／模型件不在／子进程死）＝读数行如实记缺席原因（缺席闭集照 chat 先例：塔单值「判同塔不在场」；填卡「端点未配置／端点报错／端点不可达／响应不合形」四值），不冒充、不阻塞结构面判定。模型件路径解析序照 chat_entry 三级解析先例：env＞接入件（.sih/keys.toml 接入段 files 键）＞缺席；解析出的路径经子进程 env 递给 runner（子进程协议零改动）。
- 闸判定次序：政策件装载（fail-closed）→ 结构完备（缺件＝hold＋点名）→ 语义读数（尽力而为、缺席如实）→ 终判 pass_through。零远端：闸体内无任何远端 transport 路径（静态绊线＋动态零调用断言钉着）。
- 命令面：`sih bench gate <id>` 单题过闸（人面读数＋末行 JSON，tool=bench；过＝exit 0、hold＝exit 1）；`sih bench run <id>` 真模型档前置过闸（hold＝拒跑如实记、不落成绩行；过＝跑批照旧）。前置闸只挂真模型档：干跑档输出被 bench-law §四钉死逐字节不变（干跑是零模型管线自检，单题闸读数走 gate 子命令）。
- 闸账 generated/bench/gate.ndjson（append-only，独立于成绩账）：每行＝题号／结构判定／两项语义读数（或缺席原因）／动作／时间戳／LLM 暂退标记；字段闭集住法源 [ledger].fields。重放可重算报告（本地模型确定性：塔推理确定；FT-9A 贪心生成应确定——不确定如实记进限度）。

## 二、实测

- 考题先写后码（铁律七）：runtime/tests/test_semantic_gate.py 先落、跑出红（33 errors：ImportError cannot import name 'semantic_gate' from 'bench'），再写实现转绿（33/33）。
- 七组考题全绿：①结构缺件→hold 点名缺哪项（四种缺件形各一）＋run 前置拒跑（拒跑不落成绩行、闸行如实落账）＋干跑档不经闸；②完备题→pass_through＋闸账行含 LLM 暂退标记＋两项读数在场（fixture 假读数注入）＋金丝雀证金标内容不进闸上下文＋填卡 prompt 真实卡形（[breakdown卡]＋根容器教学）＋真模型档过闸闸行与成绩行两落；③桥缺席→读数行如实记缺席原因（塔「判同塔不在场」／填卡「端点未配置」）＋结构面照判＋闸仍 pass_through＋不冒充＋模型件路径 env＞接入件＞缺席三级解析对表；④零远端：闸体＋桥体源码零远端 transport 静态绊线＋假远端计数器零调用断言；⑤全量 20 题夹具过闸→闸账恰 20 行＋重跑一题读数逐字节同（ts 除外）；⑥政策件缺段／越闭集→闸拒载 fail-closed（七型负例）；⑦CLI 面（gate 子命令注册＋人面读数＋末行 JSON＋注册表对表）。
- 20 题全量过闸实跑（本地模型首份成绩单，读数表见批报告）：闸账恰 20 行、20/20 pass_through（LLM 暂退标记全在）。塔分（27 个同题对＝题面首段↔验收节点）：min/mean/max＝0.403/0.539/0.721；对照跨题对（题面首段↔别题验收节点）mean 0.466，同题＞跨题 22/27——弱信号有分辨力但带宽窄（两分布有重叠，卡线须候分布定，v1 不设线）。FT-9A 对英文 issue 拆解形状：20/20 全拆出恰 2 条子命题（40 条），τ 分布 code 30／doc 5／test 3／config 2，生成 51–109 token（均值 71）——「恒拆两条」是根容器教学段（children 非空）与贪心生成的形状读数，不是语义深度的证据。重跑一题读数逐字节同（塔与 FT-9A 贪心皆确定；闸账 append-only 至 21 行）。
- 全量回归：runtime 单测全绿（1120＝基线 1087＋本批 33；已知预存红 1 件 seat_parity 环境态——非本批引入；既有 test_bench_real 夹具补金标面：原 probe/mini 缺金标被闸如实暴露，补上后 19/19 绿、断言一字未动）；仓根 py/gates.py 对照 21/23 绿（「自报」红＝cli-registry 改行后 AGENTS.md 待重渲补笔——补笔后绿；「聊天口」红＝本 worktree 无本机暗格 eye-onnx.local.toml 的已知环境预存红，非本批引入）。

## 三、限度

- 语义读数 v1 是弱信号关联读数，不是判卷线：mode=observe 只出读数不卡线；卡线候 20 题读数分布后另批立（阈值段已留位）。
- τ 猜测是中文关键词启发（逐字承聊天口 guess_tau）：英文子命题多归 code 桶（本批 40 条里 30 条），英文子串命中 doc/test/config 关键词时也落对应桶——启发粒度粗，τ 分布当形状读数看、不当分类看（FT-9A 中文面水土情评候批）。
- 结构完备面向 nodes_pass＋local-venv 形考卷：command 形与 remote-docker 形考卷会因 fail_to_pass／base_commit 缺件如实 hold——不是题错，是闸的面向如此（后续批按需放宽）。
- 前置闸只挂真模型档：干跑档不经闸（bench-law §四钉死干跑输出逐字节不变——两法不打架的裁定口径）。
- 闸账重放的确定性依赖本地模型确定性：塔推理确定；FT-9A 贪心生成在实测重跑同读数，但贪心之外的因素（换 wiring 包、换解释器）会换读数——模型件路径与解释器住法源件与接入件，换件即换读数属预期。
- 本件为待签草稿：签发前，上述口径只在本仓 runtime 面生效。

来源：语义闸 bench 首装批施工图（分支 law/semantic-gate，2026-11-14）＋用户裁定意旨（2026-11-14「本地的模型要用起来，我们的 benchmark 至少要过一道这个闸，看看它能干啥」）＋bench-law（题库法源，前置闸挂靠的跑批面）＋chat-entry 塔桥／填卡桥先例（py/chat_entry.py TowerBridge／FillBridge——桥纪律与缺席闭集的谱系源）。
