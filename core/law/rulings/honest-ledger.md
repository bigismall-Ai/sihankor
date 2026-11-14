# 收场老实账立法（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 死因分家＋终态闭集入册：题库册 runtime/bench/bank.toml [run] 段新增三闭集（abort_kinds 坏收场死因／skip_terminals 前置闸终态／verdicts 成绩行终态）＋成绩账字段闭集扩两键（abort_kind／ts，现 13 键）。改判据＝改册子（随裁定），不走改码。
- 装载即验（fail-closed）：三闭集验形（非空字符串列表）；verdicts／abort_kinds 空表＝拒载；skip_terminals 空表＝闸关（如实，不猜）；行级 verdict／abort_kind 值越闭集＝拒载（账不认野值）；行缺 abort_kind／ts 键＝记 null 不猜（存量行不打回，零回填）。
- 四源落死因（坏收场分家记账）：eng.create 阶段异常（干跑与真跑两处）→crash；判卷副本污染两处→copy_pollution；护栏越线→guardrail；advance 阶段异常→crash；pass／fail 行 abort_kind 恒 null。
- 拔死常量：跑批器里的 SCORECARD_VERDICTS 四态常量删除；重放改按装载数据的闭集迭代计数；新终态（pending／awaiting_input）单列一桶且计入分母——那两单真烧了 token，保守如实（不混进「红」桶）。
- 判卷前置闸（位置钉死）：absent 检查的 return 块之后、补丁抽出之前。终态 ∈ skip_terminals 的会话——不抽补丁、不写 patches/、不判卷（这单没交卷，判了也是判空气）；但仍落成绩行：verdict＝终态名、diff＝空、abort_kind＝null、reason 说清为什么不判。
- 终态名住册子：终态名↔引擎状态键的映射住册子 [terminals] 段，跑批器源码零终态字面量（终态名与状态键两边同源，防行号漂移把闸挤到写盘之后）。
- 日报投影（新增件 runtime/bench/report.py，纯投影）：只读成绩账（scorecard.ndjson）＋闸账（gate.ndjson）两本账，零外部源、零写盘；时戳三桶拆分——键不在→no_date 桶，键在但形不合（非字符串／不匹配时戳形／strptime 抛错）→ts_malformed 桶并逐件点名，形合→按日期进桶；no_date 是否亮旗跟政策件走（对应账的字段闭集含时戳键且 no_date 非空→亮旗，存量债可见，不另造特例）。
- 计数闭集单一事实源：成绩账的终态与死因闭集现读题库册（装载面给的轴清单），闸账的字段闭集与出路闭集现读语义闸法源件；投影件源码零闭集字面量（改判据＝改数据件，不改投影件）。
- 日报 v1 只并排计数：两账各出总行数／日期桶／no_date／ts_malformed，成绩账另加终态计数与死因计数（死因列可空，null 单列一桶）；不做两账 join、不做跨账聚合（多行对一题的对表是二期另批）。
- 命令面上册：cli-registry 加一行（name=bench-report，path=runtime/bench/report.py，scope=runtime，in_gates=false——runtime 作用域不经本仓壳转发），bench 行并提 report 子命令与新口径；判据口径随本件立。
- 校准开关接闸（立线批前的捎带件）：core/law/semantic-gate.toml [semantic.thresholds] 段键名 calibrated→bench_calibrated——旧名与下面 [chat.thresholds] 的同名异义撞车（两处一个名、两个意思），根除之。
- 校准开关的执法面（semantic_gate.py 装载面）：段内出现旧名 calibrated＝拒载（防新旧并存）；bench_calibrated=true 而本闸不消费阈值（mode 在只出读数的一档）＝拒载——翻旗未接线不许静默；false／缺＝照旧直通，闸行为一字不动。
- 立线批红线（本批只记裁定不施工）：翻旗提交必须同批含 toml 改件＋20 题分布冻结件（witness，sha16）＋enforce 消费面＋翻旗裁定记录；红考与翻旗同批交付，缺一即红；坏值不猜线照 py/chat_entry.py:1063-1068 先例。
- 收口矩阵是考题不是改码：runtime/sihruntime/engine.py 一字不动——收尾五态（带 task_done 工牌→MOD-06；工单封口无 batch.judged pass→AGT-19；门或证据非 pass→AGT-08；三条件全假→task.completed）由新考题钉死，先判先收（MOD-06 先于 AGT-19），一次收尾至多一条 task.failed。

## 二、实测

- 先红后绿双阶段（考题先写后码）：红段在 074ee0f 干净树（git archive 出的整树拷贝）上实跑——①-⑤ 组 14 题 12 红（现行行里无 abort_kind 键、无前置闸、replay 无死因桶、越闭集不拒载）；⑦-⑪ 组收集即断（ImportError: cannot import name 'report' from 'bench'——投影件不在盘）；⑫⑬ 组 2 红（旧名不拒载、翻旗静默）；⑥ 组八题照旧绿——矩阵钉的是既有引擎行为（红在「无矩阵考题」不在行为差异，engine.py 零改码）。
- 绿段：①-⑤ 组 14 题全绿、⑥ 组 8 题全绿、⑦-⑪ 组 10 题全绿、⑫⑬ 并入语义闸件 37 题全绿；全量 runtime 单测 1218 题全绿（skipped=7），对基线 1182 题零回归（净增 36＝新考题件数；基线在干净树拷贝上实跑，其中 2 件 model-assets 红是拷贝件的 git 索引工件、在真仓内为绿）。
- 跑批器源码零终态字面量与投影件源码零闭集字面量（两组 grep 考题钉死）；册子改闭集则投影计数键随变（同一件账换册子重渲即证）。
- 全量门禁 py/gates.py 对照零回归；仓根代理须知与运行时手册两份生成物重渲后随批补笔（生成物面，新鲜度由自报门与手册新鲜度考题执法）。

## 三、限度

- 真模型档的会话收在「提交须人签」＝等人——按本批口径这类单不计分（进分母、单列一桶、不吐补丁）：真实跑批的「过数」因此显著下降。这是账说真话的代价，不是回归；「当天真正跑了什么」看日报投影（两账并排）。
- 本批零真模型调用：机关全用夹具 provider（剧本演员 scripted-writer）与引擎方法打桩验；真跑冒烟归主编排。
- 校准立线只记裁定不施工：enforce 消费面、20 题分布冻结件与翻旗裁定记录留待立线批同批交付。
- 日报 v1 不做两账 join（多行对一题的对表是二期另批）；死因与终态的语义判读仍靠人读 reason。
- 既存判卷副本污染的两处（靶场工作树不干净／判卷副本不干净）同归 copy_pollution 一种死因——分家到「判不了」这一级，不再往下细分。

来源：收场老实账批施工图（experiments/exp-honest-ledger-SPEC.md，2026-11-14）＋用户裁定「四条提案都采纳，应该是需要走数学模型驱动的吧？」（2026-11-14）＋两轮红蓝对抗（四代理实读仓内文件，2026-11-14）。
