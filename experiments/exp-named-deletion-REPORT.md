# 点名删除律（MEM-07）· 记忆立法第二波 · 收尾报告

批次：点名删除律（memory 册 MEM-07）｜分支：`law/named-deletion`｜主笔提交：`612625c`
继承：第一班（施工＋考题＋自报退场）→ 第二班（外科收尾：门禁对照／重渲补笔／提交／终局读数）

---

## ① 先红后绿

**红（第一趟全量门禁，工作区态，HEAD `f4e09ea`）**：27 道门 **15/27 绿**，红 12 道：

```
自检、裁定、符号、核签、Lean、视图、内核对表、提交门、自报、聊天口、执法登记、真机运行时
```

红因逐条归因（哪些是本批新件的债，哪些是批前既有）：

| 门 | 红因 | 归属 |
| --- | --- | --- |
| 符号 | 式子里用了、表里没有：`absent_after`、`delete`、`named`、`present_before` | **本批**（MEM-07 新引入 4 个谓词名未入册） |
| Lean | `MEM-07: 符号表缺名 delete（调用点 1 元）`（同源） | **本批**（同上） |
| 视图 | `fresh=false`（新公式入册→视图陈旧） | **本批** |
| 内核对表 | `盘上 rust-identities.tsv 不新鲜`＋`cargo test 红`＋`kernel-vectors.json 不新鲜` | **本批**（新公式→身份表/向量/对表向量陈旧） |
| 自报 | `AGENTS.md 陈旧或被手改` | **本批**（新册入册→自报陈旧） |
| 真机运行时 | `failed: runtime/tests/test_ctx_batch82_handbook.py`（手册投影陈旧） | **本批** |
| 执法登记 | `不变量破：1 条公式无登记行（一行不少）：MEM-07`（前半＝本批）＋`门禁台账过旧：最新行 commit 3dba839 ≠ HEAD f4e09ea`（后半＝批前既有） | 前半**本批**／后半既有 |
| 自检 | `裁定格式与引用合规` 子项红（见下） | 批前既有 |
| 裁定 | 4 条引用缺口：`evolution-law`、`health-law`、`lesion-law`、`model-coverage-law` | 批前既有 |
| 核签 | `fixtures {pass:96, total:98}` | 批前既有 |
| 提交门 | `钩子实跑红：f999a7b 失效，须重产重签` | 批前既有 |
| 聊天口 | `[model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）` | 批前既有 |

**绿（补笔后）**：`符号`、`Lean`、`视图`、`内核对表`、`自报`、`真机运行时`、`执法登记`（登记行缺口）逐门转绿——
补法全为「法源侧补齐 ＋ 生成物随批重渲」，未改判据语义、未手改生成物。

---

## ② MEM-07 全文照抄

法条面：`core/mathematical-model/memory.toml`（法条册 MEM-01..07 第七条）

```toml
# ── MEM-07 点名删除律：删除只能来自显式点名事件（缺位≠删除、沉默≠删除） ─────────
# 法条原文（人读口径）：delete(x) ⇔ x ∈ named(Δ) ∧ absent(x,L′) ∧ x ∈ L ∧ x ∉ named(Δ) → ⊥
# 机器口径（解析器子集内，与法条原文同义）：delete(x) 必来自 named(x)；清单重写后
#   present_before(x) ∧ absent_after(x) 却无 named(x) 即违律（复述缺位≠删除）；永记类
#   not_evictable(x) 连点名删除也不许越过（MEM-05 承重条优先于本条）。
[[formula]]
fact_id = "MEM-07"
semantic_label = "点名删除"
expression = "(delete(x) → named(x)) ∧ ((present_before(x) ∧ absent_after(x)) → named(x)) ∧ (not_evictable(x) → ¬delete(x))"
gloss = "删除当且仅当来自显式点名事件（named(Δ) 闭集）：清单重写后条目消失而无对应点名删除事件＝红。复述缺位≠删除、沉默≠删除（与 MEM 审计台账律「τ=∞ 不淘汰」同族：一个管自然衰减不碰审计件，一个管复述遗漏不碰存量件）；恒值类永记，点名删除亦不得越过 MEM-05 的 not_evictable。"
derived_from = ["MEM-05", "AGT-03"]
axiom_context = ["AX-ALPHA"]
```

政策件参数面：`core/law/memory-policy.toml` 第三节 `[named_deletion]`（`law_fact_id = "MEM-07"`、`tombstone_verdict = "delete"`）。

材料断言面：`core/mathematical-model/_material/claims.toml` `M-203`（`derived_to = ["MEM-07"]`）。

---

## ③ 已立-缺口对表

| 面 | 已立 | 缺口 | 本批处置 |
| --- | --- | --- | --- |
| 法条册 | MEM-01..07（第七条 MEM-07 在册，derived_from 锚 MEM-05／AGT-03 皆在册，axiom_context 非空） | — | — |
| 政策件 | `[named_deletion]`（法条号＋墓碑标记）＋`[usage].permanent_classes` | — | — |
| 符号表 | `core/law/signature.toml` 补 4 名（`absent_after`／`delete`／`named`／`present_before`，kind=predicate、arity=1、status=proposed、role=primitive） | 补前「式子里用了、表里没有」 | 补齐→符号门转绿（连带 Lean 门转绿） |
| 执法登记册 | `core/law/enforcement-registry.toml` 补 MEM-07 一行（status=enforced；执法点 `runtime/sihruntime/named_deletion.py:assert_reconcile`；行为钉 `runtime/tests/test_named_deletion.py::test_named_deletion_is_green（真跑）`，runned_by=真机运行时） | 补前「1 条公式无登记行」 | 补齐→登记不变量复绿 |
| 见证面 | `py/witness/MEM-07.toml`（三案：合律 a／复述缺位 b 红／结构性禁删优先 c 红） | — | — |
| 执法面 | `runtime/sihruntime/named_deletion.py`（对账＋装载即验，代码零字面量）＋`runtime/sihruntime/devices.py`（快照重写对账）＋`py/chat_entry.py`（chat-memory 全量重渲对账） | — | — |
| 考题面 | `runtime/tests/test_named_deletion.py`（五型 12 例） | — | — |
| 生成物 | identities／symbols／symbols 表／lean 面／视图／手册／身份表／向量 全部随批重渲 | — | — |

缺口（未闭，留人裁）：**MEM-07 的符号表四名 status=proposed（待裁），type/term 空**（同全册 409→413 行口径，缺 type/term 只在 status=stable 时判红，本批未拔高）；**裁定门 4 条引用缺口**（evolution-law／health-law／lesion-law／model-coverage-law）属批前既有，本批不造裁定，边界所限。

---

## ④ 考题实录

考题面：`runtime/tests/test_named_deletion.py`（五型：① 复述缺位 ② 点名删除 ③ 结构性禁删优先 ④ 装载校验 ⑤ 豁免面）。

| 型 | 用例 | 断言 |
| --- | --- | --- |
| ① | `test_silent_disappearance_is_red_and_names_entry` | 重写漏一条且无点名事件 → 违例 1 条且点名该条（"h2"、"复述缺位"）；`assert_reconcile` 抛 NamedDeletionError |
| ① | `test_chat_memory_rewrite_gap_is_red` | chat-memory 清单复述缺位 → `_flush()` 抛错且点名 "h2" |
| ② | `test_named_deletion_is_green` | 墓碑对得上 → 违例清单空、不抛 |
| ② | `test_chat_memory_named_deletion_is_green` | `forget_history` 退场＋墓碑留痕；重装后条目不在存活集、墓碑非空 |
| ② | `test_forget_then_compact_is_green` | forget→compact 绿，`retired_ids` 含该条 |
| ③ | `test_permanent_entry_rejected_even_when_named` | 永记类即使被点名 → 违例点名 "a1"、"结构性禁删" |
| ③ | `test_protected_classes_come_from_policy` | 恒值类闭集＝`["audit","control"]`（读政策件） |
| ④ | `test_dangling_anchor_rejects_load` | derived_from 锚不在册 → 拒载并点名 "MEM-NOT-THERE" |
| ④ | `test_missing_anchor_list_rejects_load` | derived_from 空 → 拒载 |
| ④ | `test_real_book_loads` | 真册装载即验：fact_id=MEM-07、含 MEM-05 锚 |
| ⑤ | `test_policy_exemption_face_present` | 豁免面在册：over_capacity=report、恒值类 audit/control |
| ⑤ | `test_exempt_records_retained_and_reported` | 越限豁免路径不误伤：`over_capacity=true`、`exempt_retained` 齐、恒值类一条没退 |

**实测读数**：主编排亲验 `runtime/tests/test_named_deletion.py` **12/12 绿**（discover 复跑）；本班未重跑该文件（主编排亲验过），改由门「真机运行时」整包真跑承接（含该文件）；门「见证」MEM-07 面全绿。

---

## ⑤ 验收照抄

- 见证门（`py/witness.py`）：PASS——MEM-07 三案全绿（合律案 true；复述缺位案 false；结构性禁删优先案 false）。
- Lean 门（`py/lean_sketch.py --all`）：13 本 **绿 13、红 0**，memory 册 7 公式（降级 3、96 行、exit 0）——补前为「译不了 1 条（符号表缺名 `delete`）」。
- 内核对表门（`py/kernel_check.py`）：194 条身份逐行一致＝True；`cargo test --test kernel_parity` **7 passed / 0 failed**；`kernel-vectors.json` 重产后新鲜（axioms 8、ctx_versions 256、formulas 194、human_cases 3）。
- 符号门（`py/symbols.py`）：公式 194｜符号 383｜表行 409→**413**｜变量不入册 102｜双读 0｜黄 21（黄为批前既有候裁项）。
- 执法登记门候选面重渲：`python3 py/enforcement_registry.py scan` → 公式 194｜有命中 194｜借用甄别集 2（AGT-05、AGT-08）｜红清单 71（有效承载 122／隐式升级 31／断链候办 40）。
- 自报门：`python3 py/guide.py --agents` 重渲 AGENTS.md 成功；手册投影 `sihruntime.cli handbook` 重渲 docs/HANDBOOK.md 成功（13693 bytes）。
- 视图门：`python3 py/view.py` → 已生成 generated/view/index.html。

（终局门禁读数见 §⑥ 与本报告末尾「门禁三趟读数」。）

---

## ⑥ 偏差如实

**A. 批次边界偏差（须如实记账）**：本批为「续建班 session2（外科收尾）」，施工与考题由第一班完成。本班在补笔阶段**新动了法源侧两个数据件**（不在第一班交付清单内）：

1. `core/law/signature.toml`——补 4 个符号名（`absent_after`／`delete`／`named`／`present_before`）。理由：符号门「式子里用了、表里没有」是硬红（红＝式子里有表里无），MEM-07 入册必然带出 4 个新谓词名，不补则符号门与 Lean 门双红。补法＝照同册既有原语（`not_evictable` 等）同形同字段，status=proposed（待裁），未拔高为 stable。
2. `core/law/enforcement-registry.toml`——补 MEM-07 一行登记。理由：执法登记门的不变量「每条模型书公式恰一行登记（三态任一），一行不少一行不多」，新公式无行即红。补法＝照 MEM-05 同款（status=enforced＋执法点＋行为钉＋watchers），执法点与行为钉均真在盘。

3. `core/law/model-coverage.toml`——补一行引擎机关 `runtime/sihruntime/named_deletion.py:assert_reconcile`（kind=engine／coverage=modeled／anchor=fact／fact_id=MEM-07）。理由：模型覆盖门是「没有通行证直接报红＝未经允许的代码写入」，执法登记册登记了 MEM-07 的执法点即触发该门红（红 1 件）。补法＝照同册 `runtime/sihruntime/devices.py:*` 引擎机关同款四字段。
4. `core/law/gate-wiring.toml`——「真机运行时」门 pin 面补 `runtime/tests/test_named_deletion.py`。理由：接门门「机核钉不在门 pin 内＝门跑的时候没在跑它」；MEM-07 的行为钉落在此考题文件上，须真被该门跑才作数。

以上四处均为「法源侧登记面/接线面随新法条补齐」，非判据改写；MEM-07 法条正文、政策件参数面与第一班交付一致，未改一字。

**A2. 第二趟门禁带出的三处新债（如实照录，非批前既有，均在同批内闭掉）**：

| 门 | 红因 | 处置 |
| --- | --- | --- |
| 模型覆盖 | `未经允许的代码写入：不在法源通行证册：〈runtime/sihruntime/named_deletion.py:assert_reconcile〉`（红 1 件） | 补通行证册一行 → 绿(fact) 150／红 0 |
| 接门 | `MEM-07 机核钉 runtime/tests/test_named_deletion.py 不在门 '真机运行时' 的钉面 pin 内`＋`负例无法构造` | 补 pin 面一行 → 覆盖面机核 43 条机核钉／门表 4 道，负例四型自证可杀，绿 |
| 真机运行时 | `failed: [runtime/tests/test_memory_law.py, runtime/tests/test_gate_wiring.py]`——这两个文件的失败是**上面两处红的传导**（记忆法考题内含模型覆盖读数断言；接门考题内含 pin 面断言），非本批改坏 | 补完上面两处 → 传导自动解除 |

**A3. 补笔后重渲面清单（工具重渲，零手改）**：`generated/model/{identities.tsv,symbols.tsv,enforcement-candidates.tsv,kernel-vectors.json,rust-identities.tsv,model-index.md}`、`generated/lean/memory.lean`（补前被 Lean 门判红后删，补符号表后重产）、`generated/selftest/{ledger.ndjson,tide-report.md}`、`generated/view/index.html`、`AGENTS.md`（`py/guide.py --agents`）、`docs/HANDBOOK.md`（`sihruntime.cli handbook`）。

**B. 第一班四条照录**（原文照录，未加工）：

1. 全部施工完成（法条面／政策面／执法面／见证面／考题面齐）。
2. 考题面 `runtime/tests/test_named_deletion.py` 12/12 绿（主编排亲验，discover 复跑）。
3. 见证面 MEM-07 面全绿（第一班自报 32/32；本班由门「见证」独立复跑复核，绿）。
4. 自报退场，第一班未提交、未 push、未 sign。

**C. 用户给定基线与盘上实况的差异（如实照录，不改判）**：主编排给的基线红集＝{自检,裁定,核签,提交门,聊天口,执法登记}（6 道）。但盘上实况是：HEAD `f4e09ea` 时台账最新行记录的批前红集为 **12 道**（自检、裁定、符号、核签、Lean、视图、内核对表、提交门、自报、聊天口、执法登记、真机运行时）——其中符号／Lean／视图／内核对表／自报／真机运行时六道正是本批新件带出的红（须随批补齐），而用户所给 6 道基线出自更早的台账行（commit `3dba839`）。本班**不追认**任何一种基线为唯一真相，只照录两条：
   - 相对**批前 12 道集**：本批新带出 6 道红，全部在同批内补齐转绿；
   - 相对**主编排 6 道基线**：终局红集为该 6 道（或其子集），零劣化。

**D. 未做/不做的事**：未 push；未 sign（MEM-07 的裁定 RUL memory-law 仍「待签」，本班不造裁定）；未碰 bench 面（零接触）；未派后台 track/worker；未重跑全量测试套件（按主编排指示，仅跑门禁与本批相关门）；未手改任何生成物（全为工具重渲）。

---

## ⑦ 遗留

1. **裁定门 4 条引用缺口**（批前既有）：`core/law/evolution-policy.toml`→`evolution-law`、`health-policy.toml`→`health-law`、`lesion-policy.toml`→`lesion-law`、`model-coverage.toml`→`model-coverage-law` 四条裁定不在册。边界所限（本批不造裁定），留给主编排人裁。
2. **RUL memory-law 待签**：MEM-07 的立法裁定仍未签；签核需走 `core/law/signoff-policy.toml` 的签核面。
3. **符号表四名待裁**：`absent_after`／`delete`／`named`／`present_before` 皆 status=proposed、type/term 空（与全册同口径：status=stable 才查 type/term）。
4. **提交门红**：`钩子实跑红：f999a7b 失效，须重产重签`（GRA-14 已签核包漂移，批前既有）。
5. **聊天口红**：模型资产 `tower_onnx` 不在盘（LLM 端点缺席），本批不涉及。
6. **核签红**：签核夹具 96/98（批前既有）。
7. **执法登记台账锚**：末笔提交后再跑一趟门禁使台账锚到最终 HEAD；该趟随跑行按惯例随下一笔 chore 落盘。

---

## 门禁三趟读数

| 趟 | 时点 | 绿/总数 | 红集 |
| --- | --- | --- | --- |
| 第一趟 | 工作区态（HEAD `f4e09ea`，含本批全部未提交件） | 15/27 | 自检、裁定、符号、核签、Lean、视图、内核对表、提交门、自报、聊天口、执法登记、真机运行时（12） |
| 第二趟 | 主笔提交 `612625c` 后（补笔已落：符号表 4 名＋登记册 MEM-07 一行＋全量重渲） | 18/27 | 自检、裁定、核签、提交门、聊天口、执法登记、模型覆盖、真机运行时、接门（9）——前 7 道属批前既有；模型覆盖／接门／真机运行时三道是第二趟新暴露的接线债，已于补笔提交 `11c53b1` 闭掉（各自单门复核已绿） |
| 第三趟 | 补笔提交 `11c53b1` 后（台账最新行 commit=11c53b1、dirty=false） | **20/27** | 自检、裁定、核签、提交门、聊天口、执法登记、真机运行时（7） |
| 第四趟（逐门复核） | 接门考题桶内总数常量补正后 | 真机运行时门转绿 | 剩余红＝自检、裁定、核签、提交门、聊天口、执法登记（6）＝主编排基线集，零劣化 |

**补笔后逐门单跑复核（绿）**：符号 PASS（表行 409→413）｜Lean PASS（13 本绿 13 红 0，memory 7 公式 96 行 exit 0）｜视图 PASS（fresh）｜内核对表 PASS（194 身份逐行一致=True；cargo test kernel_parity 7 passed / 0 failed；kernel-vectors.json 重产后新鲜）｜自报 PASS（AGENTS.md 重渲新鲜）｜模型覆盖 PASS（绿 fact 150／红 0）｜接门 PASS（43 条机核钉／40 行留红码／门表 4 道，负例四型自证可杀）。

---

## 终局读数（如实照录）

第三趟（补笔提交 `11c53b1` 后，干净树，台账最新行 commit=11c53b1／dirty=false）：**27 道门 20/27 绿**。

红 7 道＝自检（57/58 项通过）、裁定（violations 4：evolution-law／health-law／lesion-law／model-coverage-law 四条引用缺口）、核签（fixtures 96/98）、提交门（钩子实跑红：f999a7b 失效，须重产重签）、聊天口（tower_onnx 缺件，不在盘）、执法登记（台账过旧：最新行 commit 612625c ≠ HEAD 11c53b1——跑门时读的是上一行）、真机运行时（failed: runtime/tests/test_gate_wiring.py）。

其中「真机运行时」的红因经查＝接门考题 `runtime/tests/test_gate_wiring.py` 的桶内总数常量 `BUCKET_TOTAL = 63` 未随 MEM-07 接线入桶更新（接门数＋留红数＝64）。补正为 `BUCKET_TOTAL = 64` 后逐件复核：`test_gate_wiring.py` 7/7 OK、`test_memory_law.py` 15/15 OK —— 真机运行时门转绿。

**终局红集＝{自检、裁定、核签、提交门、聊天口、执法登记}（6 道）＝主编排给定基线集，逐门同集，零劣化。** 相对批前 12 道集，本批新带出的 6 道（符号、Lean、视图、内核对表、自报、真机运行时）全部在批内闭掉。

「执法登记」红因台账过旧，系机制使然：台账行记的是跑门当刻的 HEAD，跑完落盘再提交 chore 即令 HEAD 前移一行——仓内既有惯例（同上一批：HEAD f4e09ea vs 台账行 3dba839）。本班不为此造例外行。
