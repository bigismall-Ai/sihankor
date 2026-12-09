# 自举二批——轮尽自动交卷＋会话安全验收面（law/selfhost-bridge）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、试点读数（自举试点五轮连跑，2026-11-15）

- 自举试点＝sih 对自身施工（自举工单①「shell 牢笼」）在真仓会话分支上跑真活管线，五轮连跑取证。
- 漫游病已由领地锚治愈：两局零越界（越界拒两态在工作树上零发生）。
- 实现与考题质量高：材料下发即落码（牢笼实现＋考题两段均按工单材料落地，语义经主编排核验）。
- 残余病一＝**交付转化不发生**：五种提示面手段（催交／收敛／停滞／无提案收口／交付提醒）全部无效——MiniMax 建筑工 30 轮内 present／task_done 零次，AGT-07 轮尽空卷（真活冒烟 s5da56876e1 同病：30 轮 24 shell 1 write 零交付）。提示面已到边界，机械兜底接手。
- 残余病二＝**真仓会话分支管线验收结构性不可过**：全套门禁四道门对会话工作树天然红——执法登记（门禁台账锚 HEAD∧干净树）、核签与提交门（签核随数据件改动漂移）、自报（投影新鲜度）。四道门不是做错了，是时点错了：只在合并时点有意义。

## 二、治法一：轮尽自动交卷（机械兜底，不赌模型自觉）

- 触发：交付型步（工牌持 present＋task_done）撞 AGT-07 轮数上限时，先查会话工作树相对 base_commit 的实际改动（与 present 对账同一读法：git diff --name-status＋未跟踪）。
- 有改动 → 引擎机械执行 present（targets＝实际改动集合，kind 照 git 实况：A→created／M→modified／D→deleted）＋task_done（summary 写明「轮尽自动交卷（机械兜底）：改动清单如下」）——两条 tool.invoked 带 `auto=true` 开放键标记（不新增事件型），「模型亲手调用」与「引擎代执行」账上分得开；然后照常进验收步：管线真跑包线内 accept_cmds（墙钟钳放宽到 900s——施工类验收管线第二条是全套门禁会话面，300s 施工钳不够跑完 20 道门），pass→completed／fail→task.failed（诚实判，无重试——AGT-07 已耗尽，打回重试语义不动：打回只在轮数未尽时发生）。
- 无改动 → 照旧 task.failed（空卷不冒充交付）；机械调用被网关拒（预算 AGT-06 等）→ 不接手、不豁免任何闸，照旧判死。
- 边界：只对交付工牌生效（writer 提案面照旧走 no_proposal 逻辑）；模型自己 present 过的不重复（只机械补 task_done 收尾）；no_proposal／delivery_nudge 两提醒不动（自动交卷是它们的下游兜底，不是替代）。

## 三、治法二：会话安全验收面（gates --face session）

- 新面：`py/gates.py --face session`——跳过对会话分支天然红的四道门（执法登记、核签、提交门、自报）＝跳 4 道、跑 20 道；输出明标「会话面：跳过 N 道（合并时点跑全量面）」；全量面（缺省）行为逐字节不变。
- 跳过清单住数据件 core/law/gate-faces.toml（[face.session] skip）——装载即验（点名不存在的门＝拒载，fail-closed，一道门都不跑）。
- 会话面不落门禁台账行：台账锚「HEAD∧干净树」的执法位在合并时点；会话克隆里的行无执法位，还会把台账件摆进会话树污染交付对账集合（present 实况）。
- 施工类验收接线：accept_cmds 第二条的通行形改为 `env PYTHONPATH=src python3 py/gates.py --face session`（自举工单照此编）。
- 闸职责边界：会话面只挪时点、不是豁免——四道门在合并时点由主编排照旧跑全量面。

## 四、双面纪律（会话面与全量面）

- 会话面**只用于施工类验收步**（accept_cmds 真跑真提交的会话分支管线）。
- **合并时点必须跑全量面**（缺省 24 道）——主编排照旧，缺省行为逐字节不变。
- 判读侧据此分面：会话面读数标「会话面」，不许冒充全量面结论。

## 五、工单①战利品落正与判卷附具退役

- 两笔 cherry-pick 落正（源 /tmp/sih-selfhost/base 分支 master，语义与试点报告一致）：shell 牢笼实现（devices.py 模型面内容级越界检查——父目录攀爬与工作区外绝对路径拒两态、验收面 inherit_env=True 豁免、根前缀豁免修正）＋牢笼考题（runtime/tests/test_shell_jail.py 四例：越界拒／界内过／验收面豁免）。
- 判卷附具 tools/selfhost-pipeline-gate.py **不进仓**（考卷材料，非交付物）：其「全套门禁＋预存红容忍」判卷面被 `--face session` 取代——退役缘由＝附具是手工模拟面，门面入册后由 gates 本体执法，不再养第二副判卷秤。

## 六、随批后果与边界

- 本批不 push、不合并、不 sign、不跑真模型；轮尽自动交卷只对交付工牌；打回重试语义不动。
- 测试夹具用完删净（考题九组＋牢笼四例全绿；全套 unittest 基线不破）。
- 试点读数的原始素材（五轮账本、会话目录）存自举试点区，本件只留结论与指针。

来源：runtime/sihruntime/engine.py（AGT-07 收口点、_auto_deliver_at_exhaustion、_judge_and_finish accept_timeout_s）；engine/runtime/sihruntime/tools.py（invoke marks）；py/gates.py（--face session、load_gate_faces）；core/law/gate-faces.toml（跳过清单数据件）；core/law/workorder-policy.toml（包线闭集）；core/law/rulings/construction-class-law.md（施工类验收管线通行形）；runtime/tests/test_selfhost_bridge.py（考题九组）；runtime/tests/test_shell_jail.py（牢笼四例）
