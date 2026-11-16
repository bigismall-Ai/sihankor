# 反哺项 FB-001 处置（采纳）（已签发）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、发现

- 法条锚：AGT-08（agent-runtime.toml）原文「cancelled(p) → ∀ c . child(c, p) → cancelled(c)」。
- 器械：py/enforcement_registry.py:borrow_only_ids。
- 审阅档：generated/model/enforcement-candidates.tsv。
- 发现：AGT-08 在登记册记为 broken（带 deadline『码面清理批』），但按本批新立的三态归因口径：法 ID 只在错误路径借用（borrow-only）＝隐式承载，归因面应落升级队列（永不转绿）而非候办批。登记册 note 的『候办批』口径与三态归因口径不一致——同一行两处口径打架，须人裁：borrow-only 法条到底按『认债候办批』还是按『永不转绿的升级队列』处置。

## 二、候选动作

- 候选动作：人裁 borrow-only 归因口径：或改登记册 AGT-05/08 两行的 status/note（改登记必挂已签裁定），或在 core/law/enforcement-registry.toml [redlist] 段把 borrow-only 的优先位写死（本批已立：规则自上而下、borrow-only 优先于 status——现盘 AGT-05/08 已落升级队列）。
- 兑现口径：数学册批次执行走既有批纪律（修订链＋潮汐重算＋候选面重渲）——本通道不改数学册内容。

## 三、人签面

- 本件候人签发；签发即生效，签发前为草稿。
- agent 永不代裁、永不改数学册（纪律一）。
- 签发后由人跑：python3 py/feedback.py execute FB-001 --ruling feedback-fb-001 --batch <改册批号> 落兑现事件。

签发：用户明令「签发」（2026-11-16，主编排代录记名）；处置＝候选动作①（borrow-only 归升级队列，永不转绿）。

来源：反哺通道 FB-001（core/law/feedback-queue.ndjson）；判据住 core/law/feedback-policy.toml。
