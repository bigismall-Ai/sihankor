# P0.5 签核分工改版（law/p05-signoff-scope）施工报告

> 口径按 2026-12-02 用户当场驳回修正＋编排补裁：删除走潮汐闭合证据签；出错改入永久考题、不整类退回人签；另加「证据欠账」条款；**新增条文从 D1 移入 E1 证据签，D1 收窄为动公理／门与验收口径／引新依赖／退档**。

## 一、前因后果

- **为什么开始**：用户裁定「改数学模型书、符号、种类不应该人来签——这种计算、公式、正例、反例，人的水平不如 LLM；人更多承载大方向裁定」。原核签政策（signoff-policy）把「仅新增公式」定人签（D1），符号表／种类表／词册变动甚至没有机械信号；内容类判断被过度甩给人。
- **干了什么**：立裁定、改政策件、改代码、加夹具；把内容类改成机器凭「证据包」签（新事件 `evidence_signed`），人签面收窄到方向类；删除单独走「潮汐闭合」证据签；人签条目挂「证据欠账」黄账。
- **结果**：核签夹具 118/118 绿（原 98 例全保、新增 20 例），裁定 84 件格式／引用全绿，guide 自报三查绿；政策件改版本身产出**待人签 packet**（我不签）。
- **下一步**：人签发本裁定与政策 packet → 合入；机器面的「证据欠账清单＋每次提醒」候 P0.6 轨。

## 二、做了什么

### 1. 裁定（`core/law/rulings/signoff-scope-v2.md`，设备渲，**待签**）

七节：立法依据／两类对象／内容类证据包（非删除六件、删除七件）／人签保留面／抽样审计与「出错即入考题」／**证据欠账**／硬边界与取代关系。

- 内容类：公式（新增、修改、删除）、符号、种类、词册、见证、推导边、类型。新增条文即改数学模型书（补裁）→ 走 E1 证据签，不再人签；删除（用户修正）→ 走 E2 证据签＋第七件潮汐闭合证明。
- 方向类（人签 D1）：立裁定、改政策、改门／验收口径、引新依赖（mathlib）、**动公理**、退档。D1 之外不再有人签。
- 删除：证据包**第七件＝潮汐闭合证明**；下游引用悬空即点名，闭合不过即 rollback、零落账（用户原话「删了可以走潮汐事务震荡机制」）。
- 出错：**不整类退回人签**；任何错当场落成永久考题（反例夹具＋必要时病灶台账行）；只有「判据本身错」才升级方向类（用户原话「验证机制不是把那一整批都退给人」）。
- 证据欠账：人签＝立假设；可递延、**不报红不阻塞**、**一律挂黄、每次必现**；固定提醒「公理（或该人签条目）证据不足，鲁棒性未验证」＋欠账年龄；档位＝证明＞性质测试＞反例搜索＞无证据、只升不降；**黄永不自动转红**。基线：8 条在册公理，6 条有 Lean 证明，AX-GLOSS／AX-LEX 两条无证据——立法后即挂黄。机器面候 P0.6。
- 取代关系：signoff-d0 的 D1 全域覆盖收窄为方向类；旧三裁定正文不改、留痕不删，冲突处以本件为准。

### 2. 政策件（`core/law/signoff-policy.toml`）

- `dispositions` 闭集扩为 `["auto","evidence","packet","ruling"]`；`event_kinds` 增 `evidence_signed`。
- `[signals]`／`[change_kinds]` 增 `symbols_changed`／`sorts_changed`／`terms_changed`。
- 新档 **E1**（新增／修改公式、符号 type／term／status、种类表、词册、推导边、纯类型补全，处置 `evidence`）——补裁后新增条文（facts_added）从旧 D1 移入本档。
- 新档 **E2**（删除条目，处置 `evidence`，证据包必带第七件潮汐闭合）。
- **D1 收窄**为一个方向类档：`axioms_changed`／`contexts_changed`／`tiers_demoted`（动公理、退档；门与验收口径／引新依赖无机械信号，走政策包同档人签）；原 D2／D3／D4／D5 并入 D1／E1／E2（改公式＝E1，动公理＝D1，动派生边＝E1，删条目＝E2，退档＝D1）。
- 新 `[evidence]` 段：七件闭集；与代码双面绑，恰等才肯载。补裁后第六件对新增条文**必带至少一条反例**。
- 老政策 `sp:9971ee029eca4ec2` 入 `[[superseded]]` 修订链（108 条人签／143 包零追改）；本版指纹 `sp:f552e0ee0bbb4860`。
- 附带登记：`core/law/model-coverage.toml` 增 `signoff-policy/evidence` 黄牌（否则模型覆盖门红）。

### 3. 代码（`py/signoff.py`）

- 新信号与变更种类的比对面：从 `repo_snapshot()` 增读签名表／种类表／词册全表，`compute_signals` 产出三信号，每条带 `affects`（受影响公式现算清单）。
- 新处置 `evidence` 与事件 `evidence_signed`（字段闭集、无时间戳无随机、`packet_hash` 绑证据摘要、一包一决、prev 链、重算必红）。
- **证据包七件现算**（`build_evidence_pack` / `sign_evidence`）：
  1. 见证双向——真跑 `py/witness/*.toml` 夹具（缺正例／反例／算红即不 ok）；
  2. 推导边反例——真跑 `derive_check.check_edge`（同案模型父真∧子假＝红即拒）；
  3. Lean 语义档——真跑 `lean_sketch --all --semantic` 子进程，降级数基线取台账上一条 `evidence_signed`，绿且不增才过；起不来／超时算不了即不 ok；
  4. 身份波＋rebase——逐条比对 `core/law/rebases/*.toml`（fact_id／old／new 三处对上）；
  5. 语义差异摘要——机器从变更明细现算，人可读；
  6. expected=false——受影响公式的负例逐条列档；**新增条文每条必带至少一条反例**，缺反例即本件不 ok；
  7. 潮汐闭合——`tide_poc.affect` 求下游闭包＋扫 after 公式派生边／公理上下文／材料断言回指，悬空即点名、不落账。
  缺任一件即拒签并点名第几件，**绝不降级为 auto**。
- 红线六审计面：政策换版后原逻辑会让存量已签事件审计数从 33 掉到 0（静默摘证）；改为「现版包 ∪ 眼睛插座时代（带 eyes 清单）的修订链老包」照旧回放，审计 75 条、零红——**加强而非削弱**，并如实写在本报告。

### 4. 夹具（`py/signoff.py` 内嵌，与代码同文件故分笔提交）

新增 18 例：E1／E2 定档正例；符号变不被 D0 吞；证据缺①／②／③／⑦各一例必须不签且零落账；方向类（新增公式）仍 D1(packet) 且 `sign_evidence` 拒签；证据包篡改（降级数改 999）即红；缺件却强落 `evidence_signed` 即红；非删除类第七件不要求。

## 三、验收输出（真实粘贴）

```
$ env PYTHONPATH=py python3 py/signoff.py check
  ...
  118/118 项通过
{"tool":"signoff","status":"ok","detail":{"fixtures":{"pass":118,"total":118},
 "ledger":{"events":237,"evidence_signed":0,"human_signed":108,"packet_tiers":["D1"],
 "evidence_tiers":["E1","E2"],"neighbor_audited":75,
 "policy_version":"sp:f552e0ee0bbb4860","packets":144,...}}}
（原 98 例不减少；新增 18 例）

$ env PYTHONPATH=py python3 py/ruling.py check
  裁定 84 件，格式与引用全绿
{"tool":"ruling","status":"ok","detail":{"rulings":84}}

$ env PYTHONPATH=py python3 py/guide.py --check
  guide --check 绿：注册表对盘对表、usage 机械抄、AGENTS 新鲜度三查过；负例四型自证可杀。
```

### `py/gates.py`（编排令：只跑一次）

```
28 道门：24/28 绿
[FAIL] 聊天口      ← [model-assets] 拒载点名：tower_onnx：缺件（不在盘）
[FAIL] 执法登记    ← 门禁台账过旧：最新行 commit 08ee429 ≠ HEAD 3eca0b9——在 HEAD 干净树上重跑
[FAIL] 模型覆盖    ← 未经允许的代码写入：不在法源通行证册：〈signoff-policy/evidence〉（红 1）
[FAIL] 真机运行时  ← runtime/tests/test_memory_law.py failed
```

**红门与基线对照**：

| 红门 | 是否本轨引入 | 处置／依据 |
|---|---|---|
| 聊天口 | 否 | 环境缺模型件 `tower_onnx`；本轨未碰 chat/models。 |
| 执法登记 | 否 | 台账最后一行 commit 08ee429 ≠ 基底 HEAD 3eca0b9；属既有「须在干净 HEAD 重跑」状态，本轨未碰。 |
| 模型覆盖 | **是** | 新 `[evidence]` 判据段未登记。已补 provisional 黄牌；单跑该门复验：**绿(fact) 188／绿(ruling) 29／黄 88／红 0**。按令未重跑整套 gates。 |
| 真机运行时 | 否 | 红在 `runtime/tests/test_memory_law.py`（runtime 另一作用域、未跟踪）；本轨未碰 runtime。 |

> 注：本轨唯一引起的红已当场修掉并单门复验；其余三红与基线环境／另一作用域有关，gates 台账已如实 append 一行（`core/law/gate-ledger.ndjson`，dirty=true、模型覆盖 reject 为修复前状态）。

## 四、待人签 packet（我不签）

- 政策件属方向类，已产整件 sha 包：
  - **packet_hash：`ph:26892d0a0c27f29d`**
  - content_hash：`pp:c0020818f168e865`
  - 包文件：`generated/model/signoff-packets/signoff-policy-scope-v2.json`（**未提交**，见「坑」）
  - 绑定：`core/law/signoff-policy.toml` 整件 sha256 `f552e0ee0bbb4860…`，政策版本 `sp:f552e0ee0bbb4860`
- 签法（由人执行）：`python3 py/signoff.py sign ph:26892d0a0c27f29d --by <你> --reason "<理由>"`
- 裁定本身也待签：`python3 py/ruling.py sign signoff-scope-v2 --by <你>`

## 五、坑（如实记）

1. **政策换版会静默摘掉红线六审计**：原逻辑只审「包内政策版本 == 现版」，换版后存量已签事件审计数 33→0。已改为「现版 ∪ 眼睛插座时代老包」都回放（75 条、零红），否则本轨就是一次静默摘证。
2. **待签 packet 不能随批提交**：提交后它变成「非本批新建」且未签，红线四会红，后续提交全被 GRA-14 钩子拦。故包留在工作树未跟踪；合入前须先签，或由主编排决定随签提交。
3. **新增条文归内容类（已补裁）**：初版按「其余不变」保留新增 fact 的 D1 人签；编排补裁后新增条文已移入 E1 证据签（每条新增必带至少一条反例），D1 收窄为动公理／门与验收口径／引新依赖／退档。旧版 packet `ph:e2034d2bda4d5fea` 作废，改用新版 `ph:26892d0a0c27f29d`。
4. **Lean 语义档件（③）依赖 Lean 工具链且慢**：生产路径是真子进程跑 14 本书；夹具以注入桩避免每次 check 跑 Lean。缺 Lean／超时按「算不了」不签，不静默跳过。
5. **门禁钩子按工作树判定**：政策与代码是双绑（词表恰等才肯载），分笔提交时中间态对不上；本轨按「裁定→政策→代码→夹具」分四笔，每笔提交时工作树已自洽，钩子全绿（无 `--no-verify`）。

## 六、证据包七件：真实现算 / 占位对照

| 件 | 状态 | 说明 |
|---|---|---|
| ① 见证双向 | **真实现算** | 真读 `py/witness/*.toml` 并跑 `witness.run_case`；缺正／反例或算红即不签。 |
| ② 推导边反例 | **真实现算** | 真跑 `derive_check.check_edge`；同案模型父真子假即红。 |
| ③ Lean 语义档 | **真实现算（外部依赖）** | 真跑 `lean_sketch --all --semantic` 子进程＋台账基线；无 Lean／超时＝不签。夹具用注入桩，未在每次 check 真跑 Lean。 |
| ④ 身份波＋rebase | **真实现算** | 身份差分逐条对 `core/law/rebases/*.toml` 的 fact_id／old／new。 |
| ⑤ 语义差异摘要 | **真实现算** | 从变更明细生成人可读行；不作门。 |
| ⑥ expected=false 列档 | **真实现算** | 真读见证夹具负例逐条列档；新增条文每条必带至少一条反例，缺则本件不 ok。 |
| ⑦ 潮汐闭合（删除专用） | **真实现算** | `tide_poc.affect` 下游闭包＋悬空扫描；闭合不过零落账。 |

**另有占位/未落地**：裁定 §六「证据欠账」的**机器面**（现算欠账清单、每次跑门/自报/批报挂黄提醒、欠账年龄）按用户令「候 P0.6 轨」——本轨只立法，未写代码，未假装在跑；未落地前按裁定人工核。

## 七、没做完 / 下一步

- 没做完：裁定与政策 packet 均待人签；证据欠账机器面候 P0.6；gates 未按令重跑第二趟（唯一本轨红已单门复验绿）。
- 下一步（人）：①签裁定；②签 packet `ph:26892d0a0c27f29d`；③把 packet 随签提交（或签名后重产再提交）；④合入 `integ/p0-p6`；⑤P0.6 落证据欠账机器面（8 公理基线、AX-GLOSS／AX-LEX 先挂黄）。

## 八、收口（taskbook close）真实输出

```
$ env PYTHONPATH=py python3 py/taskbook.py close \
    --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p05-signscope \
    --branch law/p05-signoff-scope --base integ/p0-p6
收口闸 close：…（分支 law/p05-signoff-scope／基线 integ/p0-p6）
基线红名单来源：台账最近一行（commit=2325e063）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——4 笔提交；考题件：runtime/tests/test_p05_signoff_scope.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_p05_signoff_scope:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "ok", ... "failed": 0,
 "baseline": ["聊天口", "执法登记"], "baseline_source": "台账最近一行（commit=2325e063）"}
```

> 说明：手动 `py/gates.py` 只跑了一趟（按编排令）；close 闸自带的「两趟对照」是收口流程内置的第二趟，落在干净 HEAD（dirty=false）：红仅剩 `聊天口`（缺模型件）与 `执法登记`（台账须在干净 HEAD 重跑），与基线一致，不劣化。

## 九、补裁记录（2026-12-02 编排令）

- **新增条文从 D1 移到 E1 证据签**：`facts_added` 不再要 packet／人点头；证据包第六件对新增条文**必带至少一条 expected=false 反例**，缺反例即不签。
- 证据包仍七件；非删除类不需要第七件潮汐闭合（补裁明确）。
- **D1 收窄为**：新增／修改公理、改门与验收口径、引新依赖（mathlib）、退档；D1 之外不再有人签。原 D2（改公式）／D3（动公理）／D4（动派生边）／D5（删条目或退档）重新分档：改公式／动派生边→E1，删条目→E2，动公理／退档→D1。
- 裁定正文已写入取代关系：原 signoff-d0 的 D1 定义（「仅新增公式」）由本件取代。
- 验收：`signoff check` **118/118**；`ruling check` 84 件绿；永久考题 `test_p05_signoff_scope` 3 例绿（新增条文→E1、缺①不签、改公理→D1 packet）。
- 政策件再动一次 → **新版待签 packet `ph:26892d0a0c27f29d`**（content `pp:c0020818f168e865`，政策版本 `sp:f552e0ee0bbb4860`）；旧版 `ph:e2034d2bda4d5fea` 作废，未签。

## 十、提交清单

- `law:` 立 RUL signoff-scope-v2（含 AGENTS 重渲）
- `policy:` signoff-policy E1/E2＋evidence_signed＋[evidence] 七件；model-coverage 登记
- `feat(signoff):` evidence 处置与事件＋证据包七件现算
- `feat:` 夹具 118/118（原 98 全保）＋永久考题补裁
- `docs:` 施工报告＋gates 台账留痕
- `feat:` 永久考题 `runtime/tests/test_p05_signoff_scope.py`（3 例；用户「出错即入考题」落地）
- `docs:` 收口两趟 gates 台账补录

来源：2026-12-02 P0.5 签核分工改版批，施工代理（D 席）代录；口径按用户同日两次驳回修正。
