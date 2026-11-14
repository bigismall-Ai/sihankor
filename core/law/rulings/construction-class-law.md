# 施工类任务面——换械第一步（task.construction）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、裁定原话

- 「先装施工类任务（验收=验证管线）、再同题对打当毕业考。」——用户裁定（2026-11-15，换械第一步：sih 从考生变工人）。
- 同题对打（与 mcode 对打）＝毕业考，另批施工；本批只装施工类任务面。

## 二、类别与判据（判据住数据件）

- 新任务类别 task.construction 住 runtime/agents/tasks.toml：plan=recreate_loop（复用——builder 交付面工具全在，不造新计划）、gate=command、工具面＝builder 现役（含 worktree_create／worktree_list／worktree_remove 三件，批 63 在役；remove 的 force=True 那一次按 packet 人签，人签纪律不简化）。
- 工单 targets 开集：本类工单 output_schema.targets 允许为空（目标不预钉）——判据住 tasks.toml 的 wo_targets_open 声明，workorder.validate_envelope 按类别放行（bugfix/recreate 照旧须预钉目标；不指定类别＝旧行为逐字节不变）。
- 验收命令住工单快照（accept_cmds，chat 封口面/调用方给），类别校验只验「command 形且非空」；本仓验证管线两条：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests ＋ env PYTHONPATH=src python3 py/gates.py。
- present 对账纪律不变：交付时声明集合＝实际改动，多报少报照拒——开集不松对账。

## 三、验收执行（AGT-19/20 既有执法面）

- judge command 形在会话工作树跑 accept_cmds：退出码 0＝pass、非 0＝fail；判卷零 LLM。
- 管线命令的运行环境＝跑批进程环境（SIH_MODELS_ROOT/PATH 照实继承；devices.shell 新增 inherit_env 口只由引擎验收执行面使用，模型发起的 shell 调用照旧清 SIH_* 防钥匙漏出）。
- 某命令超时/起不来＝诚实记 unknown（环境错≠题没做对——bench-law 语义；单命令墙钟上限 ACCEPT_CMD_TIMEOUT_S=300，超时不冒充 pass 也不判死）。
- 收工闸收紧：AGT-19 从 any-pass 收紧为「无 fail 且有 pass」（bench judge 同口径——退出码全零才 pass）；原口子会让一条红一条绿的判卷批冒充过闸，堵上。

## 四、闸职责边界

- construction 引擎面不重复卡语义闸——闸的施工腿职责在拆解上游（chat 腿影子读数已装：老活本地拆、新活远端拆），引擎面吃的是已拆解已封口的工单快照。
- 「施工腿直通判定」列候办（候用户裁定另批）。

## 五、成绩落账与预算

- sih run --workorder 真跑档（--provider 给定）落成绩账一行：bench runner append_score 同款字段闭集，question＝工单 sealed_hash（16 位），verdict 照终态映射（completed→pass、failed→fail，闭集住 bench 册子 [run].verdicts）；dry/无 provider 不落账不硬凑。
- 预算/轮数照册：护栏段 core/law/budget-policy.toml [scene."task.construction".run]（calls/tokens 两档，0＝该档不设，未校准 v1）——正值档掐进本次引擎实例的工牌预算（bench [scene.bench.writer] 同款机制），执法面＝网关 AGT-06 既有双闸；工牌预算照 budget-policy:agent.builder 指针。

## 六、随批后果与人签边界

- tasks.toml 随批变更 → 资产 A4（task.bugfix.reasoning_effort，包记整件 sha）签后漂移：核签门红灯待「重产重签」（先例 b986ab6：A5 同款处置，明令代录须用户令）——本批不 sign，重产重签候用户裁定。
- 本批不 push、不合并、不跑真模型（真跑冒烟归主编排亲跑）；同题对打毕业考另批。

来源：runtime/agents/tasks.toml；runtime/sihruntime/workorder.py（包线校验按类别放行）；core/law/workorder-policy.toml（包线闭集）；core/law/budget-policy.toml（护栏段）；core/mathematical-model/agent-runtime.toml AGT-17~20
