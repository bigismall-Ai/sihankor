# 接门批（断链族统一清偿）· 报告

> 分支：law/model-coverage（续作：通行证批／锚校准批／记忆立法批／FB-002／补笔之上）｜日期：2026-11-19
> 任务书正本：`/Users/moc/workspaces/SiAgent/experiments/exp-gate-wiring-SPEC.md`（在本仓之外）
> 前置批对表：`git log -3`＝e5e7cfb（FB-002 后补笔）／e21a84f（FB-002 签发兑现）／af11aac（记忆立法批补笔二）——
> **偏差如实**：任务书写「从合并后 master 起」，实际 master 未并入本分支（合并口被并行在途挡），
> 故按本仓既有先例（记忆立法批同款口径）在**当前 worktree 同分支续作**：未新起分支、未碰 master、未 push。

---

## ① 先红后绿摘录

| 阶段 | 证据 | 读数 |
|---|---|---|
| 红（考题先写，登记册回退到批前） | `cp /tmp/registry.bak.toml core/law/enforcement-registry.toml`（接门批前的登记册原样）→ `cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_gate_wiring.py"` | `Ran 7 tests … FAILED (failures=5)`——5 型红：断链数未下降（74 ≮ 74）／留红行缺留红码（74 条点名）／机核钉面查红（74 处）／反向摘锚基线即红／留红分布为空 |
| 绿（接线落齐后同一份考题同一棵树） | 同命令（登记册复原） | `Ran 7 tests … OK`（7/7 全绿） |
| 红（反向摘锚·证 A） | 删 AGT-01 的 `tests` 机核钉行 → 跑「接门」门／「执法登记」门 | 接门门红：「AGT-01 watchers 挂着接门新门但无机核钉」；执法登记门红：「AGT-01 enforced 缺 tests（语义钉不在场即谎报）」 |
| 绿（复原） | `cp` 复原 → 再跑两门 | 接门门绿：「覆盖面机核 34 条机核钉／留红码 40 行／门表 4 道；负例四型自证可杀」 |
| 红（反向摘锚·证 B） | 把钉面件 `runtime/tests/test_gate_wiring_laws.py` 里的法 ID `AGT-01` 改成 `AGT-XX` → 跑「接门」门 | 接门门红：「AGT-01 法 ID 不在钉面件 runtime/tests/test_gate_wiring_laws.py 里（门跑时没在跑该条）」 |
| 绿（复原） | 复原钉面件 → 再跑「接门」门 | 接门门绿（同上）＋两份件 `cmp` 逐字节复原一致 |

先红不是改期望值换来的：红阶段是把**登记册回退到接门批前的原样**（以及物理摘锚）真跑出来的，
绿阶段是同一份考题在同一棵树上转绿。考题面＝`runtime/tests/test_gate_wiring.py`（新件，7 例）＋
`runtime/tests/test_gate_wiring_laws.py`（新件，3 例：AGT-01／CTX-14 补钉见证）。

---

## ② 74 项三分归属全点名（重点交付物）

三分口径：**挂锚**＝执法点在盘且该门真跑那件考题（门跑的时候就在跑该条）；
**新钉**＝本批补了考题面（法条此前门表外无任何见证）；
**留红**＝接不上的诚实态（note 带闭集留红码，不消失、不硬绿）。
**合计：挂锚 32 ＋ 新钉 2 ＋ 留红 40 ＝ 74**（断链 74 项逐项点名，无一项含糊）。

**接门批桶内 55 项**：接门 34 ＋ 留红 21；
**其他候办批桶内 19 项**（补钉批 10／判重面批 7／摘要面批 1／判同口径批 1）：全部留红，deadline 仍指本批——
本批只做「点名归属」，不越权替别的候办批清偿（它们的清偿面是判重双钩／摘要卡面／回退闸等实体工程，不属接门）。

| # | 法条 | 原批号 | 归属 | 门 | 钉面／留红码 | 归属依据 |
|---|---|---|---|---|---|---|
| 1 | AGT-01 | 接门批 | **档二·新钉** | 真机运行时 | `runtime/tests/test_gate_wiring_laws.py` | 无章程代理开工拒（真跑·本批补钉） |
| 2 | AGT-02 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_mvp.py` | 未登记工具拒（真跑） |
| 3 | AGT-03 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_gateway_diff.py` | 逐步落账（真跑） |
| 4 | AGT-04 | 接门批 | **留红** | — | 留红码=`no-check-face` | 执法点在盘（context.py verify_session 对回物件），但门表无考题面（法 ID 未落任何 runtime 考题件）——本批未建考题面，归下一批 |
| 5 | AGT-06 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_budget_actuals.py` | 预算双闸实付口径（真跑） |
| 6 | AGT-07 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_budget_actuals.py` | 轮数用尽终局（真跑） |
| 7 | AGT-10 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_exec_audit.py` | 审批面三查（真跑） |
| 8 | AGT-11 | 接门批 | **留红** | — | 留红码=`no-check-face` | 执法点在盘（engine.py 提交须人签面），但门表无考题面——本批未建考题面，归下一批 |
| 9 | AGT-12 | 接门批 | **留红** | — | 留红码=`no-enforcer` | 铭牌册工具闭集执法点缺位（结构性缺席执法），无可挂门表的执法点 |
| 10 | AGT-13 | 接门批 | **留红** | — | 留红码=`no-check-face` | 执法点在盘（context.py verify_session 指空点名），但门表无考题面——本批未建考题面，归下一批 |
| 11 | AGT-15 | 接门批 | **留红** | — | 留红码=`no-check-face` | 执法点在盘（gateway.py 执行面自述 sealed 事件），但门表无考题面——本批未建考题面，归下一批 |
| 12 | AGT-16 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_anchors_ext.py` | 纪元锁表自证（真跑） |
| 13 | AGT-17 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_workorder.py` | 工单包线五格（真跑） |
| 14 | AGT-18 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_anchors_ext.py` | 封口指纹对表拒（真跑） |
| 15 | AGT-19 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_finish_rule_matrix.py` | 收工判定源（真跑） |
| 16 | AGT-20 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_fix_r01_r02.py` | 失败证据引用式入账（真跑） |
| 17 | CTX-06 | 摘要面批 | **留红** | — | 留红码=`no-enforcer` | 摘要保引用无实现（摘要卡面未落），无可挂门表的执法点——归摘要面批 |
| 18 | CTX-08 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 分解覆盖检查无机械面（分解面在拆解席，语义侧）——归补钉批 |
| 19 | CTX-14 | 接门批 | **档二·新钉** | 真机运行时 | `runtime/tests/test_gate_wiring_laws.py` | 能力面缺 context_tokens 拒载（真跑·本批补钉） |
| 20 | CTX-17 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_payload_hash.py` | ctx@2 payload_hash 三见证（真跑） |
| 21 | CTX-18 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_batch7_evidence.py` | covers_read 机械判（真跑） |
| 22 | CTX-19 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_batch7_evidence.py` | declared_unknown 落账带 missing（真跑） |
| 23 | CTX-21 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_batch8b_preflight.py` | 读数留段（真跑） |
| 24 | CTX-22 | 接门批 | **留红** | — | 留红码=`weak-enforcer` | 执法点弱：展开计费面在盘，但「装配即送达」的送达核验无独立机械面——如实留红不拔高 |
| 25 | CTX-23 | 接门批 | **档一·挂锚** | 装配 | `py/context_assembler.py` | dropped_why 闭集装载即验＋逐出留痕（门跑 --check 即在跑） |
| 26 | CTX-24 | 接门批 | **档一·挂锚** | 装配 | `py/context_assembler.py` | cold_face 节律装载即验（门跑 --check 即在跑） |
| 27 | INT-02 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 覆盖缺失不确认无机械面——归补钉批 |
| 28 | INT-03 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 回退闸（回退证据不到线不许回退）无机械面——归补钉批 |
| 29 | INT-04 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 问策划算（信息量高过代价才开口）无机械面——归补钉批 |
| 30 | INT-05 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 弥散标记（后验太散标认不出）无机械面——归补钉批 |
| 31 | INT-07 | 判同口径批 | **留红** | — | 留红码=`needs-ruling` | 判同口径待裁定（CRITERIA-C7X5 合并式收窄 canon 快速路径）——候裁，不硬绿 |
| 32 | INT-08 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_entry 质检闸 ft10dv2），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 33 | INT-13 | 接门批 | **留红** | — | 留红码=`no-check-face` | 执法点在盘（intent_chain run_task π₀ 先验混），但意图链门内夹具只盖 INT-09..12，门内无 INT-13 考题——本批未补，归下一批 |
| 34 | INT-14 | 接门批 | **留红** | — | 留红码=`no-check-face` | 执法点在盘（intent_chain run_task 失配尺 logr），但门内无 INT-14 考题——本批未补，归下一批 |
| 35 | INT-15 | 接门批 | **留红** | — | 留红码=`no-check-face` | 执法点在盘（intent_chain run_task 回退尺），但门内无 INT-15 考题——本批未补，归下一批 |
| 36 | INT-17 | 接门批 | **留红** | — | 留红码=`no-check-face` | 执法点在盘（intent_chain run_task P9 监控读数），但门内无 INT-17 考题——本批未补，归下一批 |
| 37 | INT-19 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_entry 判同塔 canon 判同），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 38 | INT-20 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_entry 判同塌缩闸），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 39 | INT-22 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 假设回退随己闸（κ 定闸）无机械面——归补钉批 |
| 40 | NPL-03 | 判重面批 | **留红** | — | 留红码=`no-enforcer` | 铭牌判重疑似档未落——归判重面批 |
| 41 | NPL-05 | 判重面批 | **留红** | — | 留红码=`no-enforcer` | 「身份认规格文不认人起的名」全量面随判重双钩未落——归判重面批 |
| 42 | NPL-06 | 判重面批 | **留红** | — | 留红码=`no-enforcer` | 判重双钩只落进门拦一钩（大潮扫未落）——归判重面批 |
| 43 | NPL-07 | 判重面批 | **留红** | — | 留红码=`no-enforcer` | 同口判不了重的疑似档未落——归判重面批 |
| 44 | NPL-09 | 判重面批 | **留红** | — | 留红码=`no-enforcer` | 判重合并语义未落——归判重面批 |
| 45 | NPL-10 | 判重面批 | **留红** | — | 留红码=`no-enforcer` | 人裁通道（疑似对子交人裁）未落——归判重面批 |
| 46 | NPL-13 | 判重面批 | **留红** | — | 留红码=`no-enforcer` | 自动判不了交人的通道未落——归判重面批 |
| 47 | RT-01 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 材料规范格式指纹对表缺位（基线指纹申报面盖公式侧非材料侧）——归补钉批 |
| 48 | RT-08 | 补钉批 | **留红** | — | 留红码=`no-check-face` | 断言侧回声有面（RT-02 检），但材料侧「炼过的材料在它这儿都有回声」无独立对表——归补钉批 |
| 49 | ANC-01 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_proposer 收表契约四必填），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 50 | ANC-02 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_entry 规划器边契约），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 51 | ANC-03 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 逐边五查全量机械面未落——归补钉批 |
| 52 | ANC-04 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_entry 终态三值），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 53 | ANC-05 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_worker 隔离带），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 54 | ANC-06 | 补钉批 | **留红** | — | 留红码=`no-enforcer` | 一边拒整链退（链式回滚）无机械面——归补钉批 |
| 55 | ANC-08 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_proposer 证据分型四值），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 56 | ANC-09 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_proposer 证据件必带种类），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 57 | ANC-10 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_proposer 不可信通道收口），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |
| 58 | BLOB-01 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_batch66_blobinfra.py` | 存取往返逐字节恒等（真跑） |
| 59 | BLOB-02 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_batch66_blobinfra.py` | 内容寻址同内容同址（真跑） |
| 60 | BLOB-03 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_batch66_blobinfra.py` | 不可变幂等＋同址异内容拒（真跑） |
| 61 | BLOB-04 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_batch66_blobinfra.py` | 回收只删无引用块＋四格账（真跑） |
| 62 | BLOB-05 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_ctx_batch82_handbook.py` | 单一写径无旁路（真跑） |
| 63 | LSE-01 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_lease.py` | 排他：同 branch 二次签约拒（真跑） |
| 64 | LSE-02 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_lease.py` | 基线钉死：sealed 行带真 commit（真跑） |
| 65 | LSE-03 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_lease.py` | 漂移即滞涨（真跑） |
| 66 | LSE-04 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_lease.py` | 到期三态扫场（真跑） |
| 67 | LSE-05 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_lease.py` | collect 合并落 returned 行（真跑） |
| 68 | LSE-06 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_lease.py` | 押金上限拒签（真跑） |
| 69 | MEM-01 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_memory_law.py` | 校准类指数衰减（真跑） |
| 70 | MEM-02 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_memory_law.py` | 淘汰作用域收窄（真跑） |
| 71 | MEM-03 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_memory_law.py` | 相似去重合并（真跑） |
| 72 | MEM-04 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_memory_law.py` | 注入配额（真跑） |
| 73 | MEM-05 | 接门批 | **档一·挂锚** | 真机运行时 | `runtime/tests/test_memory_law.py` | 用途分层判据（真跑） |
| 74 | MEM-06 | 接门批 | **留红** | — | 留红码=`gate-red` | 执法点在盘（chat_entry 判同塔双阈＋双席交叉），但聊天口门本环境红（LLM 端点缺席）→ 三查②不可满足，不拔高 |

**三分归属守恒自证**（考题①内嵌机检）：接门批桶内 55 ＝ 接门 34 ＋ 留红 21；
机核钉 34 条（挂锚 32 ＋ 新钉 2）＋ 接门批桶内留红 21 ＝ 55 ＝ 桶内总数（考题里以断言锁死）。

---

## ③ 红清单前后读数（登记册 scan 现读，禁手抄）

| 面 | 接门批前 | 接门批后 | 差 |
|---|---|---|---|
| 登记行总数 | 185 | 185 | 0（双向覆盖不变量未破） |
| 有效承载（enforced） | 80 | **114** | ＋34 |
| 断链（broken） | **74** | **40** | −34 |
| 隐式·升级队列（pure_law＋borrow-only） | 31 | 31 | 0 |
| 红清单总数（声明面 − enforced 面） | **105** | **71** | −34 |
| 接门批桶断链 | 55 | 21 | −34 |

批后 scan 原文读数：`红清单（声明面 − enforced 面）：71 项｜有效承载 114｜隐式·升级队列 31｜断链·候办批 40`，
`[候办批·接门批] 21 项：AGT-04、AGT-11、AGT-12、AGT-13、AGT-15、ANC-01、ANC-02、ANC-04…`。

---

## ④ 门跑实证五条实录（覆盖 AGT／LSE／MEM／BLOB／CTX 各至少一条＋反向摘锚）

本批的接线靠**两道新门**承载（判据住 `core/law/gate-wiring.toml`，代码只求值）：
- **「真机运行时」门**（第 26 道，CLI `runtime-tests`）：照覆盖面册的钉面清单，把 runtime 侧考题**逐件真跑**
  （cwd=runtime、PYTHONPATH 指向仓根、每件独立进程）——门跑的时候就在跑那些法条的执法点；
- **「接门」门**（第 27 道，CLI `gate-wiring`）：覆盖面机核三关——①钉面在位（法 ID 真身在该门钉面件里）
  ②执法面在位（执法点落在该门执法面内）③留红码纪律（接不上的必带闭集留红码）＋负例四型自证。

**抽验五条（正向·门真执行该条）**——接门后跑对应门，门读数里带该条的法 ID：

`python3 py/runtime_tests.py` 实录（逐件读数里直接带被见证的法 ID——「门跑的时候就在跑该条」不是话术）：

```
  [PASS] runtime/tests/test_lease.py  ← 见证 LSE-01、LSE-02、LSE-03、LSE-04、LSE-05、LSE-06
  [PASS] runtime/tests/test_ctx_batch66_blobinfra.py  ← 见证 BLOB-01、BLOB-02、BLOB-03、BLOB-04
  [PASS] runtime/tests/test_ctx_batch82_handbook.py  ← 见证 BLOB-05
  [PASS] runtime/tests/test_memory_law.py  ← 见证 MEM-01、MEM-02、MEM-03、MEM-04、MEM-05
  [PASS] runtime/tests/test_workorder.py  ← 见证 AGT-17
  23 件钉面：23/23 绿
```

| # | 法条 | 门 | 门跑实证（读数含该条法 ID） |
|---|---|---|---|
| 1 | AGT-17 | 真机运行时 | `test_workorder.py ← 见证 AGT-17`（工单包线五格＋sealed_hash 装载即验真跑） |
| 2 | LSE-01..06 | 真机运行时 | `test_lease.py ← 见证 LSE-01、LSE-02、LSE-03、LSE-04、LSE-05、LSE-06` |
| 3 | MEM-01..05 | 真机运行时 | `test_memory_law.py ← 见证 MEM-01、MEM-02、MEM-03、MEM-04、MEM-05` |
| 4 | BLOB-01..05 | 真机运行时 | `test_ctx_batch66_blobinfra.py ← 见证 BLOB-01..04` ＋ `test_ctx_batch82_handbook.py ← 见证 BLOB-05` |
| 5 | CTX-23／CTX-24 | 装配（既有门） | 钉面＝执法面＝`py/context_assembler.py`（装载即验的逐出留痕闭集与冷面节律），装配门 `[PASS] 装配` 时即在跑它；接门门机核复核：CTX-23/24 的法 ID 真身在钉面件内、执法点 `_load_dropped_why`／`_check_dropped_whys`／`_load_cold_face` 落在该门执法面内 |

**反向抽验（临时摘一条锚 → 门变红 → 复原绿）**——两型，各证一次：
- **证 A（摘登记册锚）**：删 AGT-01 的 `tests` 机核钉行 →
  接门门红「AGT-01 watchers 挂着接门新门但无机核钉（ref 须取「<钉面路径>::<见证说明>」形——叙述钉不算接门）」；
  执法登记门红「AGT-01 enforced 缺 tests（语义钉不在场即谎报）」；复原后两门复绿。
- **证 B（摘钉面锚）**：把钉面件 `runtime/tests/test_gate_wiring_laws.py` 里的法 ID `AGT-01` 改成 `AGT-XX` →
  接门门红「AGT-01 法 ID 不在钉面件 runtime/tests/test_gate_wiring_laws.py 里（门跑时没在跑该条）」；复原后复绿。
- 复原完整性：两份件 `cmp` 逐字节同（**登记册：复原一致／钉面件：复原一致**）——摘锚是物理摘的，不是话术。

---

## ⑤ 考题实录

新测试件：`runtime/tests/test_gate_wiring.py`（7 例，五型）＋`runtime/tests/test_gate_wiring_laws.py`（3 例，补钉见证）。
跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_gate_wiring.py"`

| 考题 | 型 | 实现 | 读数 |
|---|---|---|---|
| ① 断链数下降且逐项可点名 | 先红后绿 | `test_broken_count_dropped_and_each_item_nameable` | 红（批前登记册）：`FAILED (failures=5)`；绿：`Ran 7 tests … OK` |
| ② 抽验门真实执行（正向：锚在→绿） | 先红后绿 | `test_machine_nails_are_real` | 覆盖面查零红＋十条抽验法 ID 真身在钉面件里（逐字 grep） |
| ③ 反向：摘锚→红（复原绿） | 先红后绿 | `test_reverse_unanchor_turns_red` | 摘锚→覆盖面查有红；复原→零红（另附物理摘锚实录见 ④） |
| ④ 档二留红项如实出现在红清单（不消失不硬绿） | 先红后绿 | `test_red_items_stay_in_redlist_with_code` | 40 条留红行逐条带闭集留红码、status 仍为 broken；留红码分布可点名 |
| ⑤ 登记闭集纪律不破（越值拒载照旧） | 先红后绿 | `test_closed_set_still_rejects` | 覆盖面册越闭集键→拒载；留红码越闭集→核验器抓到；登记册 schema 键闭集未被本批放宽 |

**预注册对照**：任务书预注册「预期①③」——①（断链数下降且逐项可点名）与③（反向摘锚→红→复原绿）
本批**双双兑现**；Y/Z/W 分布如实报不预设：**挂锚 32／新钉 2／留红 40**。

---

## ⑥ 验收照抄

- 考题：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests` ——
  **全墙 1788 例**（＝批前基线 1778 例 ＋ 本批新增两件考题面 10 例：`test_gate_wiring.py` 7 例＋
  `test_gate_wiring_laws.py` 3 例），**终局读数 `Ran 1788 tests in 318.5s / FAILED (failures=6, skipped=7)`**；
  本批新增的 10 例**全绿**；真机运行时门钉面 **23 件全绿**（`23 件钉面：23/23 绿`）。
  全墙红由 **8 → 6**：本批新增的 1 处（面册缺新门）当场修掉，**剩下 6 处逐条对照批前基线全是既有红**
  （对照方法见 ⑦：`git archive 7c32c94~1` 取批前树实跑同款命令）。

### 五趟全量面对照（`python3 py/gates.py`，各趟都在 HEAD 干净树上跑）

| 趟 | 读数 | 红门清单 |
|---|---|---|
| 第一趟（HEAD 7c32c94） | 20/27 绿 | 自检、裁定、核签、提交门、自报、聊天口、执法登记 |
| 第二趟（HEAD 7c32c94） | 20/27 绿 | 自检、裁定、核签、提交门、自报、聊天口、执法登记 |
| **第三趟（补笔后，HEAD f5de635）** | **21/27 绿** | 自检、裁定、核签、提交门、聊天口、执法登记（＝**批前基线同集**） |
| **第四趟（补笔二后，HEAD 3754793）** | **21/27 绿** | 自检、裁定、核签、提交门、聊天口、执法登记（＝**批前基线同集**） |
| **第五趟（补笔三后，HEAD 71b1d61）** | **21/27 绿** | 自检、裁定、核签、提交门、聊天口、执法登记（＝**批前基线同集**，五趟零劣化） |

**零劣化对照**：批前基线（25 道门）红名单＝自检、裁定、核签、提交门、聊天口、执法登记（6 道）；
补笔重渲 AGENTS.md 后**第三／四／五趟皆 21/27 绿，红名单与批前基线逐项同集**（6 道）——多出来的两道门（真机运行时、接门）
**五趟皆 PASS**。第一／二趟多出的那一道红是**自报**，红因单一且机械：**AGENTS.md 因新增两道门／两件 CLI 而陈旧**
（`AGENTS.md 陈旧或被手改（重渲 diff 非零）`）——由「补笔」重渲消掉，第三趟已回绿（如实注记，不掩饰）。

两趟之间**执法登记**门的红因换了一次，如实注记：
- 第一趟红因＝「门禁台账过旧：最新行 commit e5e7cfb ≠ HEAD 7c32c94」（台账锚的是批前那行）；
- 第二趟红因＝「三查②败：语义钉所指门『提交门』『自检』在台账最近行为 reject」——**与批前基线同因**（会话树固有态，
  这两道门只在合并时点有意义，见 `core/law/gate-faces.toml` 的 face.session 跳过清单）。
  即：批后执法登记门的红**不是本批新增**，是批前就有、批后照旧的那一条。
- 新登记的 34 条 enforced 行**没有给执法登记门添新红**：三查②的对象门集里新增的「真机运行时」在五趟台账里皆为 ok。
- **台账锚 HEAD 的固有往复**：执法登记门读「台账最新行 commit==HEAD ∧ dirty=false」——每提交一次就得再跑一趟门才转绿，
  而跑门本身又写一行台账。故本批交付态＝工作树留着**未提交的台账行**（commit＝最终 HEAD，dirty=false），
  与本仓批前基线同形（批前工作树同样留着 commit=e5e7cfb 的未提交台账行）；合并时点跑一次全量面即消（如实注记，不假装已消）。

- 门禁：`python3 py/gates.py` 五趟对照——见上（零劣化：红名单与批前基线同集，只多两道新绿门）。
- 台账随跑落盘：`core/law/gate-ledger.ndjson` 每趟跑门追加一行（commit＋dirty＋gates＋gates_sha），随跑行不动。
- AGENTS/HANDBOOK 重渲补笔（最终提交之后跑）：`python3 py/guide.py --agents`＋`python3 runtime/bin/sih handbook --check`。

---

## ⑦ 偏差如实

1. **基线偏差（任务书口径 vs 实盘）**：任务书标题写「74 项接门」，实读 `broken_by_batch["接门批"]` 现势清单为
   **55 项**（74 是断链总数：55 接门批 ＋ 19 其他候办批）。任务书自注「以登记册 scan 现势为准，不抄本清单」，
   故本批按 scan 现读执行，并**同时对另外 19 项做了三分点名归属**（全部留红、deadline 不动），
   使「Y＋Z＋W＝74」在逐项点名口径下成立（Y=32、Z=2、W=40）。
2. **合并口偏差**：任务书写「从合并后 master 起」，实际 master 未并入本分支（并行在途挡着合并口），
   故在本 worktree 同分支续作（未新起分支、未碰 master、未 push）——与本仓记忆立法批同款口径。
3. **新门是「先码后法」黄牌**：两道新门（真机运行时／接门）在模型册里**没有自己的法条**（数学模型未立），
   按 `core/law/model-coverage.toml` 的四态闸挂**黄牌**（provisional，带挂牌日与理由），不硬造法条锚。
   连带效应：`runtime/tests/test_memory_law.py` 里「黄牌绝对读数 67」的批前夹具随本批新登记三件黄牌机关
   （runtime-tests／gate-wiring／gate-wiring/red）改为「基线 67 ＋ 本批新登记件数」并点名锁死——
   **不是改期望值换绿**，是法侧新增三件机关的如实读数（差额构成写进注释）。
4. **钉面清单是选出来的，不是全量**：runtime 全墙 1778 例要跑 386 秒（含 8 处批前既有红），
   全量入门＝把批前既有红带进新门（劣化）。故「真机运行时」门只跑覆盖面册里**点名的 23 件钉面**
   （每件都见证本批接上的法条），全墙读数另行如实记（见 ⑥）。
5. **未接的 21 项（接门批桶内留红）**：其中 9 项（ANC-01/02/04/05/08/09/10、INT-08/19/20、MEM-06 中的聊天口族）
   卡在**聊天口门本环境红**（LLM 端点缺席／tower_onnx 缺件）→ 三查②不可满足，不是本批能凭空解的；
   4 项（AGT-04/13/15 等）卡在**门表无考题面**（执法点在盘但没有任何考题件点名该法 ID）——
   本批未替它们造考题面（造＝改 runtime 侧测试工程，超出接门批口径），归下一批；
   4 项（INT-13/14/15/17）卡在**意图链门内夹具只盖 INT-09..12**（补门内考题面需动 `py/intent_chain.py` 自检族）。
6. **两处未改的既有红**：自检（tide-poc，批前既有）、裁定（ruling，批前既有 1 处 violations）——
   本批未触碰这两门的判据面，未劣化亦未修复（如实注记，不冒充本批清偿）。
7. **全墙红的逐条归因（批前基线对照，机检）**：批前基线取 `git archive 7c32c94~1` 的**批前树**实跑同款命令对照——
   | 红例 | 批前是否已红 | 归因 |
   |---|---|---|
   | `test_mutation_policy…test_inventory_rows_cover_every_enforced_entry` | **否（本批新增）** | 变异政策件面册缺本批两道新门（＋模型覆盖批遗留的「模型覆盖」面）→ A1 缺面红；**本批当场修**：面册补三行（模型覆盖／真机运行时／接门，kind=builtin，证据指针逐字在盘），修后该例与 `test_policy_problems_empty_on_real_state` 双双转绿，全墙红由 8 降到 6 |
   | `test_mutation_policy…test_sampled_mutations_kill_their_gates` | 是 | 裁定门基线红（ruling violations 1 处既有红）→ 变异对照前置条件不满足；与本批无关 |
   | `test_enforcement_registry…test_gate24_in_gates_table` | 是 | 断言「执法登记门必须末位」——模型覆盖批把第 25 道门加在其后即已破；本批**未加在它之后**（两道新门在模型覆盖之后仍属同族），不冒充本批清偿 |
   | `test_selfhost_bridge…`（default_face／skips_exactly_four／red_gate） | 是 | 门数断言 24／选中 20 被模型覆盖批改成 25／21 即已破 |
   | `test_seat_parity…test_live_access_matches_providers` | 是 | 环境钉（席位后端缺席），批前批后同红 |
8. **边界核验（机检）**：①批前既有 80 条 enforced 行**一行未动**（逐行 diff：无差异）；
   ②29 条 pure_law 行未动；③`core/mathematical-model/`、`docs/`、`rust/`、`models/`、`generated/` 本批 diff 为空
   （数学册内容未改、平行会话在途面未碰）；④未 push、未 sign、未碰 master。

---

## ⑧ 遗留（留红项的候办去向）

| 留红码 | 项数 | 法条 | 候办去向 |
|---|---|---|---|
| `gate-red` | 11 | ANC-01、ANC-02、ANC-04、ANC-05、ANC-08、ANC-09、ANC-10、INT-08、INT-19、INT-20、MEM-06 | **等聊天口门转绿**（LLM 端点／tower_onnx 资产在位）后即可挂锚聊天口门——执法点皆在盘，缺的只是三查②的门绿 |
| `no-check-face` | 9 | AGT-04、AGT-11、AGT-13、AGT-15、INT-13、INT-14、INT-15、INT-17、RT-08 | **补门表考题面**：runtime 侧考题件点名该法 ID，或意图链门内夹具扩到 INT-13..15/17；RT-08 待材料侧独立对表 |
| `no-enforcer` | 18 | AGT-12、ANC-03、ANC-06、CTX-06、CTX-08、INT-02、INT-03、INT-04、INT-05、INT-22、NPL-03、NPL-05、NPL-06、NPL-07、NPL-09、NPL-10、NPL-13、RT-01 | **补执法点**（本批无实体工程面：摘要卡面／判重双钩／回退闸／问策划算／链式回滚等），仍归原候办批（补钉批／判重面批／摘要面批） |
| `weak-enforcer` | 1 | CTX-22 | **补执法面**：现役执法点只管展开计费，「装配即送达」的送达核验无独立机械面——补齐后才许挂锚 |
| `needs-ruling` | 1 | INT-07 | **候裁**：判同口径（CRITERIA-C7X5 合并式）须裁定后重定性 |

另有两项**黄牌遗留**待补数学模型：真机运行时门／接门门的法条（模型册未立；已挂 provisional 并进「待补法清单」）。

---
