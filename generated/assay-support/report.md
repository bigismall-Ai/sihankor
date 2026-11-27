<!-- source: core/law/enforcement-registry.toml@ac19b8ddd0dc8dd7 · py/witness@bed73df795562c97 · py/gates.py@5a133c0f9d952ccd · core/law/gate-ledger.ndjson@cc4abe1036032a4d · generated/selftest/ledger.ndjson@f28c914edfae51a2 · generated/selftest/tide-report.md@2a193a5df0414c74 · core/law/feedback.ndjson@0a08fd64b7cfe7b4 · core/law/feedback-queue.ndjson@60be3056cf504944 · core/law/feedback-policy.toml@f5155ae921805488 · core/formal/tlc-b51@7e6f3ff357ad1c1b -->
# 鉴之经验支撑交付面（工程实践数据·机器投影，生成物，勿手改）


一句话结论：采集面六件——登记册 218 条（136／47／33／2）、witness 夹具 544 例（负例 230）、门禁 27 道（台账最新行红 4 道）、潮汐事件 1663 条、反馈项 3 件（五段全穿 2 件）、TLC 证据 11／11 在位；缺格 0 处——缺即缺，不补数。

## 批源指纹（源哈希）

| 源件 | 内容哈希 |
| --- | --- |
| `core/law/enforcement-registry.toml` | `ac19b8ddd0dc8dd7` |
| `py/witness` | `bed73df795562c97` |
| `py/gates.py` | `5a133c0f9d952ccd` |
| `core/law/gate-ledger.ndjson` | `cc4abe1036032a4d` |
| `generated/selftest/ledger.ndjson` | `f28c914edfae51a2` |
| `generated/selftest/tide-report.md` | `2a193a5df0414c74` |
| `core/law/feedback.ndjson` | `0a08fd64b7cfe7b4` |
| `core/law/feedback-queue.ndjson` | `60be3056cf504944` |
| `core/law/feedback-policy.toml` | `f5155ae921805488` |
| `core/formal/tlc-b51` | `7e6f3ff357ad1c1b` |

采读纪律：源件一律只读打开；本投影是唯一写面；读数全由源件算出，无时刻戳无随机。

## 一、执法登记册四态与分册分布

源件：`core/law/enforcement-registry.toml`｜状态：ok

### 四态计数

| 态 | 条数 |
| --- | --- |
| enforced | 136 |
| pure_law | 47 |
| broken | 33 |
| borrow-only | 2 |

合计：218 条（四态之和 218）

### 分册分布

| 册 | 条数 | enforced | pure_law | broken | borrow-only |
| --- | --- | --- | --- | --- | --- |
| agent-runtime.toml | 27 | 16 | 8 | 1 | 2 |
| anchor-algebra.toml | 9 | 3 | 0 | 6 | 0 |
| blobstore.toml | 5 | 5 | 0 | 0 | 0 |
| context.toml | 29 | 20 | 6 | 3 | 0 |
| evidence.toml | 4 | 4 | 0 | 0 | 0 |
| evolution-control.toml | 8 | 8 | 0 | 0 | 0 |
| intent.toml | 26 | 10 | 3 | 13 | 0 |
| layer-boundary.toml | 25 | 13 | 12 | 0 | 0 |
| lease.toml | 10 | 8 | 2 | 0 | 0 |
| memory.toml | 12 | 6 | 5 | 1 | 0 |
| nameplate-registry.toml | 14 | 3 | 4 | 7 | 0 |
| roundtrip-closure.toml | 12 | 9 | 1 | 2 | 0 |
| tide-transaction.toml | 37 | 31 | 6 | 0 | 0 |

### broken 逐条 note 分类（机械按行内 deadline 归类）

| deadline 分类 | 条数 |
| --- | --- |
| 判同口径批 | 1 |
| 判重面批 | 7 |
| 接门批 | 14 |
| 摘要面批 | 1 |
| 补钉批 | 10 |

| 法条 | 册 | deadline 分类 | note 摘录 |
| --- | --- | --- | --- |
| AGT-12 | agent-runtime.toml | 接门批 | 执法点＝铭牌册工具闭集（push 工具不在册、_plate 必拒——结构性缺席执法）；门表外（witness 公式级见证 |
| CTX-06 | context.toml | 摘要面批 | 执法点缺位：drop=summarize 超份额直接丢不生成摘要（header-claims H-5 declared- |
| CTX-08 | context.toml | 补钉批 | 扫描零执法点命中：分解覆盖检查无机械面（分解面在拆解席，语义侧）；接门批留红：留红码=no-enforcer——分解覆盖 |
| CTX-22 | context.toml | 接门批 | 执法点弱：展开计费面（devices.py CTX-22 注）防预算后门；「装配即送达」的送达核验无独立机械面——如实登 |
| INT-02 | intent.toml | 补钉批 | 扫描零执法点命中（intake.py 提及系解析口径引用非执法）——覆盖缺失不确认无机械面；接门批留红：留红码=no-e |
| INT-03 | intent.toml | 补钉批 | 扫描零执法点命中——回退闸（回退证据不到线不许回退）无机械面；接门批留红：留红码=no-enforcer——回退闸（回退 |
| INT-04 | intent.toml | 补钉批 | 扫描零执法点命中——问策划算（信息量高过代价才开口）无机械面；接门批留红：留红码=no-enforcer——问策划算（信 |
| INT-05 | intent.toml | 补钉批 | 扫描零执法点命中——弥散标记（后验太散标认不出）无机械面；接门批留红：留红码=no-enforcer——弥散标记（后验太 |
| INT-07 | intent.toml | 判同口径批 | 执法点＝判同塔＋交叉席接线（chat 路由）；「两席位不同源且判读一致缺一不放」被 canon 同文单席快速路径收窄（C |
| INT-08 | intent.toml | 接门批 | 执法点＝质检闸 ft10dv2（子命题不得原句复述）；闸桥缺席即免闸如实记（INT-08 缺席面）——门内自检无复述负例 |
| INT-13 | intent.toml | 接门批 | 执法点＝运行面 π₀ 先验混 ⊥ 地板现算（intent_chain）；门内夹具即单测只盖 INT-09..12——补钉 |
| INT-14 | intent.toml | 接门批 | 执法点＝运行面失配尺（logr）现算；「开世界探针」义务无机械闸——补钉候办；接门批留红：留红码=no-check-fa |
| INT-15 | intent.toml | 接门批 | 执法点＝运行面回退尺现算；门内无钉——补钉候办；接门批留红：留红码=no-check-face——执法点在盘（inten |
| INT-17 | intent.toml | 接门批 | 执法点＝P9 监控面运行读数（累计失配增益≥δ×步数）；门内无钉——补钉候办；接门批留红：留红码=no-check-fa |
| INT-19 | intent.toml | 接门批 | 执法点＝canon 同文判同（双向收纳机械化最小面）；聊天口自检正负例真跑——该门本环境红（LLM 端点缺席），三查②不 |
| INT-20 | intent.toml | 接门批 | 执法点＝判同塌缩闸（单向收纳不得判同；部分重叠不判同负例）——聊天口自检真跑，但该门本环境红，三查②不可满足；接门批留红 |
| INT-22 | intent.toml | 补钉批 | 扫描零执法点命中——假设回退随己闸（κ 定闸）无机械面；接门批留红：留红码=no-enforcer——假设回退随己闸（κ |
| NPL-03 | nameplate-registry.toml | 判重面批 | 执法点缺位：铭牌判重疑似档未落（tide_poc 头注「铭牌查重双钩」缓做）；接门批留红：留红码=no-enforcer |
| NPL-05 | nameplate-registry.toml | 判重面批 | 最小面在位（铁鸟零重复断言按口＋规格对）；「身份认规格文不认人起的名」全量面随判重双钩；接门批留红：留红码=no-enf |
| NPL-06 | nameplate-registry.toml | 判重面批 | 双钩只落一钩：进门拦（铁鸟断言面）在位；大潮扫（潮汐面扫铭牌）未落——tide_poc 头注缓做；接门批留红：留红码=n |
| NPL-07 | nameplate-registry.toml | 判重面批 | 执法点缺位：同口判不了重的疑似档未落；接门批留红：留红码=no-enforcer——同口判不了重的疑似档未落——归判重面 |
| NPL-09 | nameplate-registry.toml | 判重面批 | 执法点缺位：判重合并语义未落（随判重面批）；接门批留红：留红码=no-enforcer——判重合并语义未落——归判重面批 |
| NPL-10 | nameplate-registry.toml | 判重面批 | 执法点缺位：人裁通道（疑似对子交人裁）未落；接门批留红：留红码=no-enforcer——人裁通道（疑似对子交人裁）未落 |
| NPL-13 | nameplate-registry.toml | 判重面批 | 执法点缺位：自动判不了交人的通道未落（随判重面批）；接门批留红：留红码=no-enforcer——自动判不了交人的通道未 |
| RT-01 | roundtrip-closure.toml | 补钉批 | 扫描无独立执法点命中：材料规范格式指纹对表缺位（tide 基线指纹申报面盖公式侧非材料侧）——补钉候办；接门批留红：留红 |
| RT-08 | roundtrip-closure.toml | 补钉批 | 断言侧回声有面（RT-02 检）；材料侧「炼过的材料在它这儿都有回声」无独立对表——补钉候办；接门批留红：留红码=no- |
| ANC-01 | anchor-algebra.toml | 接门批 | 执法点＝提案员收表契约（候选句＋落点＋证据类型＋证据内容四必填缺一整次作废，fail-closed）；「在册⇔五元齐」全 |
| ANC-02 | anchor-algebra.toml | 接门批 | 执法点＝规划器边契约表（每边 pre∧post，缺对走缺省仍带契约）；聊天口自检逐边断言真跑——该门本环境红（LLM 端 |
| ANC-03 | anchor-algebra.toml | 补钉批 | 执法点缺位：逐边五查全量机械面未落（干活循环只履行前后置契约）——补钉候办；接门批留红：留红码=no-enforcer— |
| ANC-04 | anchor-algebra.toml | 接门批 | 执法点＝chat 态机终态三值（accept|reject|quarantined）；门内自检无终态越集负例——接门批补 |
| ANC-05 | anchor-algebra.toml | 接门批 | 执法点＝隔离带（72h 期限＋复核条件；过期即退＝退人⑤）——聊天口自检到期负例真跑，但该门本环境红（端点缺席），三查② |
| ANC-06 | anchor-algebra.toml | 补钉批 | 执法点缺位：一边拒整链退（链式回滚）无机械面——补钉候办；接门批留红：留红码=no-enforcer——一边拒整链退（链 |
| MEM-06 | memory.toml | 接门批 | 执法点＝py/chat_entry.py:TowerJudger＋JudgeBridge（判同塔双阈＋双席交叉，缺席如实 |

## 二、witness 夹具与负例计数

源件：`py/witness`｜状态：ok

夹具件 143 本｜案例 544 例｜正例（expected=true）314 例｜负例（expected=false）230 例｜覆盖法条 218 条

| 夹具件 | 案例 | 正例 | 负例 | 期望值非布尔 |
| --- | --- | --- | --- | --- |
| py/witness/AGT-01.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-02.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-03.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-04.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-05.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-06.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-07.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-08.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-10.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-11.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-12.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-13.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-14.toml | 5 | 3 | 2 | 0 |
| py/witness/AGT-15.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-16.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-17.toml | 4 | 2 | 2 | 0 |
| py/witness/AGT-18.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-19.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-20.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-21.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-22.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-23.toml | 3 | 1 | 2 | 0 |
| py/witness/AGT-24.toml | 3 | 1 | 2 | 0 |
| py/witness/AGT-25.toml | 3 | 2 | 1 | 0 |
| py/witness/AGT-26.toml | 3 | 1 | 2 | 0 |
| py/witness/AGT-27.toml | 3 | 1 | 2 | 0 |
| py/witness/AGT-28.toml | 2 | 1 | 1 | 0 |
| py/witness/ANC-01.toml | 2 | 1 | 1 | 0 |
| py/witness/ANC-02.toml | 2 | 1 | 1 | 0 |
| py/witness/ANC-03.toml | 2 | 1 | 1 | 0 |
| py/witness/ANC-04.toml | 2 | 1 | 1 | 0 |
| py/witness/ANC-05.toml | 3 | 1 | 2 | 0 |
| py/witness/ANC-06.toml | 2 | 1 | 1 | 0 |
| py/witness/ANC-08.toml | 2 | 1 | 1 | 0 |
| py/witness/ANC-09.toml | 2 | 1 | 1 | 0 |
| py/witness/ANC-10.toml | 2 | 1 | 1 | 0 |
| py/witness/BLOB-01.toml | 2 | 1 | 1 | 0 |
| py/witness/BLOB-02.toml | 2 | 1 | 1 | 0 |
| py/witness/BLOB-03.toml | 3 | 1 | 2 | 0 |
| py/witness/BLOB-04.toml | 3 | 1 | 2 | 0 |
| py/witness/BLOB-05.toml | 2 | 1 | 1 | 0 |
| py/witness/CTX-01.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-02.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-03.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-04.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-05.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-06.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-07.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-08.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-09.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-10.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-11.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-12.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-13.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-14.toml | 3 | 1 | 2 | 0 |
| py/witness/CTX-15.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-16.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-17.toml | 4 | 2 | 2 | 0 |
| py/witness/CTX-18.toml | 5 | 3 | 2 | 0 |
| py/witness/CTX-19.toml | 5 | 2 | 3 | 0 |
| py/witness/CTX-20.toml | 5 | 3 | 2 | 0 |
| py/witness/CTX-21.toml | 4 | 2 | 2 | 0 |
| py/witness/CTX-22.toml | 9 | 7 | 2 | 0 |
| py/witness/CTX-23.toml | 7 | 4 | 3 | 0 |
| py/witness/CTX-24.toml | 5 | 4 | 1 | 0 |
| py/witness/CTX-25.toml | 2 | 1 | 1 | 0 |
| py/witness/CTX-26.toml | 2 | 1 | 1 | 0 |
| py/witness/CTX-27.toml | 3 | 2 | 1 | 0 |
| py/witness/CTX-28.toml | 3 | 1 | 2 | 0 |
| py/witness/EVC-01.toml | 3 | 2 | 1 | 0 |
| py/witness/EVC-02.toml | 3 | 2 | 1 | 0 |
| py/witness/EVC-03.toml | 4 | 2 | 2 | 0 |
| py/witness/EVC-04.toml | 2 | 1 | 1 | 0 |
| py/witness/EVC-05.toml | 3 | 2 | 1 | 0 |
| py/witness/EVC-06.toml | 2 | 1 | 1 | 0 |
| py/witness/EVC-07.toml | 4 | 2 | 2 | 0 |
| py/witness/EVC-08.toml | 6 | 3 | 3 | 0 |
| py/witness/EVI-01.toml | 3 | 2 | 1 | 0 |
| py/witness/EVI-02.toml | 3 | 1 | 2 | 0 |
| py/witness/EVI-03.toml | 2 | 1 | 1 | 0 |
| py/witness/EVI-04.toml | 3 | 2 | 1 | 0 |
| py/witness/GRA-14.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-01.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-02.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-03.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-04.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-05.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-06.toml | 4 | 2 | 2 | 0 |
| py/witness/INT-07.toml | 3 | 1 | 2 | 0 |
| py/witness/INT-08.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-09.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-10.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-11.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-12.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-13.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-14.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-15.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-16.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-17.toml | 2 | 1 | 1 | 0 |
| py/witness/INT-18.toml | 4 | 2 | 2 | 0 |
| py/witness/INT-19.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-20.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-21.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-22.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-23.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-24.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-25.toml | 3 | 2 | 1 | 0 |
| py/witness/INT-26.toml | 3 | 1 | 2 | 0 |
| py/witness/LSE-01.toml | 2 | 1 | 1 | 0 |
| py/witness/LSE-02.toml | 2 | 1 | 1 | 0 |
| py/witness/LSE-03.toml | 3 | 2 | 1 | 0 |
| py/witness/LSE-04.toml | 3 | 1 | 2 | 0 |
| py/witness/LSE-05.toml | 2 | 1 | 1 | 0 |
| py/witness/LSE-06.toml | 2 | 1 | 1 | 0 |
| py/witness/LSE-07.toml | 3 | 1 | 2 | 0 |
| py/witness/LSE-08.toml | 4 | 2 | 2 | 0 |
| py/witness/LSE-09.toml | 3 | 1 | 2 | 0 |
| py/witness/LSE-10.toml | 3 | 1 | 2 | 0 |
| py/witness/MEM-01.toml | 2 | 1 | 1 | 0 |
| py/witness/MEM-02.toml | 2 | 1 | 1 | 0 |
| py/witness/MEM-03.toml | 2 | 1 | 1 | 0 |
| py/witness/MEM-04.toml | 2 | 1 | 1 | 0 |
| py/witness/MEM-05.toml | 2 | 1 | 1 | 0 |
| py/witness/MEM-06.toml | 2 | 1 | 1 | 0 |
| py/witness/MEM-07.toml | 3 | 1 | 2 | 0 |
| py/witness/MEM-08.toml | 4 | 2 | 2 | 0 |
| py/witness/MEM-09.toml | 4 | 2 | 2 | 0 |
| py/witness/MEM-10.toml | 3 | 1 | 2 | 0 |
| py/witness/MEM-11.toml | 2 | 1 | 1 | 0 |
| py/witness/MEM-12.toml | 3 | 1 | 2 | 0 |
| py/witness/ONT-22.toml | 3 | 2 | 1 | 0 |
| py/witness/ONT-23.toml | 3 | 2 | 1 | 0 |
| py/witness/ONT-24.toml | 3 | 2 | 1 | 0 |
| py/witness/ONT-25.toml | 2 | 1 | 1 | 0 |
| py/witness/ONT-26.toml | 2 | 1 | 1 | 0 |
| py/witness/ONT-27.toml | 2 | 1 | 1 | 0 |
| py/witness/RT-11.toml | 3 | 2 | 1 | 0 |
| py/witness/RT-12.toml | 3 | 2 | 1 | 0 |
| py/witness/comp.toml | 52 | 44 | 8 | 0 |
| py/witness/layer-boundary.toml | 19 | 9 | 10 | 0 |
| py/witness/nameplate-registry.toml | 12 | 6 | 6 | 0 |
| py/witness/roundtrip-closure.toml | 14 | 6 | 8 | 0 |
| py/witness/tide-transaction.toml | 43 | 22 | 21 | 0 |

## 三、门禁逐门状态与红因分类

源件：`py/gates.py＋core/law/gate-ledger.ndjson`｜状态：ok

门表 27 道｜台账行 245 条｜最新行 commit=`a569183a9bf3cdd768f6eeefa1bafa46442baad6`｜dirty=True

红因分类口径：台账只记 ok/reject，不记原因——故分类只落机器可观测的四类标签，逐门原因需另查门自身输出，本投影不编造原因。

| 分类标签 | 命中门数 |
| --- | --- |
| 台账只记 ok/reject·原因不在台账面 | 4 |
| 台账最新行红 | 4 |
| 台账行 dirty | 27 |
| 登记册语义钉面·钉于此门 | 10 |

| 序 | 门 | cli | 台账最新行 | 红因分类 |
| --- | --- | --- | --- | --- |
| 1 | 自检 | tide-poc | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 2 | 裁定 | ruling | ok | 台账行 dirty |
| 3 | 证书 | certificates | ok | 台账行 dirty |
| 4 | 见证 | witness | ok | 台账行 dirty |
| 5 | 覆盖 | coverage | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 6 | 合拢 | rt-check | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 7 | 词册 | terms | ok | 台账行 dirty |
| 8 | 符号 | symbols | ok | 台账行 dirty |
| 9 | 核签 | signoff | reject | 台账最新行红；台账只记 ok/reject·原因不在台账面；台账行 dirty |
| 10 | 誊写 | transcriber | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 11 | Lean | lean-sketch | ok | 台账行 dirty |
| 12 | 通道 | intake | ok | 台账行 dirty |
| 13 | 视图 | view | ok | 台账行 dirty |
| 14 | 铁鸟 | pcm | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 15 | 真机对表 | crosscheck | ok | 台账行 dirty |
| 16 | 内核对表 | kernel-check | ok | 台账行 dirty |
| 17 | 提交门 | hookgate | reject | 台账最新行红；台账只记 ok/reject·原因不在台账面；登记册语义钉面·钉于此门；台账行 dirty |
| 18 | 自报 | guide | ok | 台账行 dirty |
| 19 | 装配 | context-assembler | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 20 | 意图链 | intent-chain | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 21 | 聊天口 | chat-entry | reject | 台账最新行红；台账只记 ok/reject·原因不在台账面；台账行 dirty |
| 22 | 严酷 | severity | ok | 台账行 dirty |
| 23 | 防漂 | header-claims | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 24 | 执法登记 | enforcement-registry | reject | 台账最新行红；台账只记 ok/reject·原因不在台账面；台账行 dirty |
| 25 | 模型覆盖 | model-coverage | ok | 台账行 dirty |
| 26 | 真机运行时 | runtime-tests | ok | 登记册语义钉面·钉于此门；台账行 dirty |
| 27 | 接门 | gate-wiring | ok | 台账行 dirty |

## 四、潮汐自检计数

源件：`generated/selftest/ledger.ndjson＋generated/selftest/tide-report.md`｜状态：ok

自检事件 1663 条｜波及法条 190 条｜报告变更条 1 条

| 事件型 | 条数 |
| --- | --- |
| ebb | 487 |
| flow | 487 |
| formula_registered | 225 |
| formula_retired | 7 |
| gloss_registered | 216 |
| gloss_rejected | 8 |
| identity_underivable | 2 |
| identity_updated | 226 |
| register_rejected | 3 |
| tide_committed | 2 |

## 五、反馈五段管道穿越实数

源件：`core/law/feedback.ndjson＋core/law/feedback-queue.ndjson＋core/law/feedback-policy.toml`｜状态：ok

反馈事件 13 条｜反馈项 3 件｜泊界候裁件 3 件｜五段全穿 2 件

| 段 | 事件型 | 命中项数 | 在册项数 |
| --- | --- | --- | --- |
| registered | 登记 | 3 | 3 |
| parked | 泊界 | 3 | 3 |
| promoted | 人裁 | 3 | 3 |
| executed | 兑现 | 2 | 3 |
| recheck | 对表闭账 | 2 | 3 |

| 事件型 | 条数 |
| --- | --- |
| executed | 2 |
| parked | 3 |
| promoted | 3 |
| recheck | 2 |
| registered | 3 |


## 六、TLC 证据在位性

源件：`core/formal/＋core/formal/tlc-b51/`｜状态：ok

| 证据件 | 件名 | 在位性 |
| --- | --- | --- |
| core/formal/closure-gate.tla | TLA 规格件 | 在位 |
| core/formal/closure-gate-prefix.cfg | 有牙臂 cfg | 在位 |
| core/formal/closure-gate-postfix.cfg | 保险臂 cfg | 在位 |
| core/formal/tlc-b51/run-manifest.md | 运行档 | 在位 |
| core/formal/tlc-b51/prefix-arm-tlc-full-log.txt | 有牙臂全量日志 | 在位 |
| core/formal/tlc-b51/postfix-arm-tlc-full-log.txt | 保险臂全量日志 | 在位 |
| core/formal/tlc-b51/prefix-arm-starvation-sequence.txt | 有牙臂饿死轨迹抽段 | 在位 |
| core/formal/tlc-b51/gate-local-post-tlc.log | 本地闸后日志 | 在位 |
| core/formal/tlc-b51/gate-remote-post-tlc.log | 远端闸后日志 | 在位 |
| core/formal/tlc-b51/run-copy.diff | 运行副本差 | 在位 |
| core/formal/tlc-b51/ClosureGate-run-copy.tla | 运行副本件 | 在位 |

| 臂 | 判词 | 读数在位性 |
| --- | --- | --- |
| 有牙臂 prefix | Invariant Safety is violated | 读数在位 |
| 保险臂 postfix | No error has been found | 读数在位 |

## 七、缺格登记（缺数据即缺格，绝不造数）

本轮六面无缺格。

## 八、生成面自述

- 采集面六件，只读采集，不回流任何源件；本投影是唯一写面。
- 读数全由源件算出：无时刻戳、无随机数、无估算值——同一源态两次渲必字节同。
- 缺即缺：源件不在盘时该格写缺与源路径，不补数、不猜、不拿别处数字顶替。
- 台账最新行随门跑追加，故本投影的新鲜度以台账行变化为准：门跑后须重渲。
