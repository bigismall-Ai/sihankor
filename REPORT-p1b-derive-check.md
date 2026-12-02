# P1-B 推导边反例搜索（derive-check）交付报告

> 轨道：P1-B 推导边反例搜索　｜　工作树：`sihankor-wt-p1b-derive-check`　｜　分支：`feat/p1b-derive-check`
> 底座：D 席（opencode / DeepSeek）　｜　日期：2026-12-02

## 〇、一句话结论（结论先行）

**195 条推导边全部真跑了一遍：查红 0 条；131 条「夹具不足以判定」记黄；64 条在已判定的声明模型里没找到反例（也只算黄，不算证明）。另有 43 条边在「跨案拼解释表」下能拼出父真子假的候选反例——按本门判据不计红，全部列在下面待人裁。**

一句话人话：**新门装上了、能杀（负例自证全绿）、195 条边一条没漏地跑过了；但今天这套见证夹具是「一条公式一摊场景」的写法，父的谓词通常不在子的场景里，所以绝大多数边说不了「能不能推出来」——不是边都对，而是夹具没给到能判的材料。**

## 一、这事为什么开始

254 条公式里有 137 条带 `derived_from`，共 195 条边。今天仓里的检查只覆盖两件事：**上游存不存在**（指针可解）与**身份哈希**（`derived_from` 参与身份派生）。**没有一处检查「子是不是真的能从父推出来」**——一条边写错、把「血缘/引用」当成「逻辑蕴含」，现行门禁全绿。

本批就是补这道门：`derive-check`（门「推导」），复用见证门（witness）的有限模型求值，不另立语义。

## 二、做了什么

### 2.1 新工具 `py/derive_check.py`

- **模型从哪来**：见证夹具 `py/witness/*.toml` 的一个 `case`（`[case.fn]` 解释表＋`[case.assign]` 赋值＋`[case.domains]` 量词域）就是一个有限的**声明模型**。搜索以「边两端的夹具 case」作种子模型，自由变量在夹具声明的有限域上做笛卡尔枚举。
- **求值**：三值（Kleene）求值，逐节点照 `witness.ev` 的口径（`key`/`as_rat`/`eval_num`/量词/类型标注/集合/有理数全部同源）；常驻一条**同口径自证**——全册 664 条夹具用本求值器复算，必须逐条与夹具 `expected` 一致（今日 664/664，0 不确定）。
- **判定分档**（这是本门唯一一条承重规则）：
  - **红**：在**同一个**声明模型里，父（多父取合取）确定为真、子确定为假 → 点名边＋给反例赋值；
  - **黄·线索**：只有「跨案唯一解释」补全才凑出父真子假 → 不是单一声明模型，记线索、**不判红**（`--loose` 诊断口径可把它们按红看，见 §三.2）；
  - **黄**：「有限模型内未找到反例（非证明）」；
  - **黄**：缺域／缺解释项／解释项多值（夹具多场景）→ **点名缺什么，绝不默认为真**。
- **同书一致性**：每本模型书的全册公式在同一赋值下同时求值；找不到单一声明模型里的全真赋值 → 黄（域太小或书自相矛盾），并列出在已判定模型里从未同真的互斥公式对。
- **形态与仓规同构**：stdout 末行单行 JSON（`tool`/`status`/`detail`/`forms_pending`），退出码 0＝绿或黄、1＝红、2＝用法错；`--list`/`--edge`/`--selftest`/`--loose`。
- **负例自证**（内存坏料，不落盘，随门常跑）：
  1. 假边（父真子假显然成立）→ 必红；
  2. 对照·子即父 → 不红（门不是逢边必红）；
  3. 解释项缺 → 黄且点名，绝不判绿；
  4. 同案解释表同键多值 → 该种子判废、不产反例（fail-closed）；
  5. 与见证门同口径·664 条夹具三值复算（今日 664/664 一致）。

### 2.2 四处注册（缺一即红）

| # | 件 | 改了什么 |
|---|---|---|
| ① | `core/law/cli-registry.toml` | 新增 `derive-check` 一行（`in_gates=true`，门「推导」，usage 从工具头注释机械抄） |
| ② | `py/gates.py` | `GATES` 在「见证」之后、「覆盖」之前插「推导」；门序清单与计数 28 道同步 |
| ③ | `core/law/gate-wiring.toml` | 新增 `[[gate]] 推导`：钉面＝执法面＝`py/derive_check.py` |
| ④ | `core/law/model-coverage.toml` | 新增 `unit derive-check`（`provisional` 黄牌，理由：执法登记册无在册法条锚；GRA-10 只核指针可解与波及闭包，不核「子能否从父推出」） |

另：`AGENTS.md` 由 `guide --agents` 重渲（生成物，28 道门现数；`guide --check` 绿）。
另：未碰签名表、模型书、见证夹具；未碰主检出与别的 worktree。

### 2.3 提交（三笔施工＋一笔考卷）

1. `3e070a7 feat(derive-check): 推导边反例搜索工具本体（含闸可杀自证）`
2. `255ed8a law(derive-check): 四处注册——注册表/GATES 门/接门面/通行证＋AGENTS 重渲`
3. `e6ca267 docs(derive-check): 验收报告与读数＋门禁台账落盘`
4. `08ee429 feat: derive-check 实验考卷（闸可杀自证复跑＋读数自洽）`——close 闸要求 diff 含考题件，补 `experiments/rigs/derive_check/test_derive_check.py`（四例：自证全绿／边数与红黄计数自洽／--edge 作用域／用法错退出码）

> 说明：负例自证住工具本体同一文件（单独拆一笔会留下「盘上有 CLI、册上无行」的红中间态），所以随工具本体落；报告笔承载验收证据与读数；考卷笔按 close 闸的考题件面补（见 §七）。

## 三、验收输出

### 3.1 主验收（单命令直跑）

```
$ env PYTHONPATH=py python3 py/derive_check.py
  边 195 条：红 0｜黄·已判定未找到反例（非证明）64｜黄·夹具不足以判定 131｜其中带跨案线索 43
  同书一致性 14 本：全册同真模型 0｜黄 14
  [PASS] 闸可杀·假边父真子假必红
  [PASS] 对照·子即父不红（不逢边必红）
  [PASS] 闸可杀·解释项缺即黄且点名（不默认为真）
  [PASS] 闸可杀·同案解释表同键多值不产反例（fail-closed）
  [PASS] 与见证门同口径·全册 664 条夹具三值复算（不确定 0 条）
{"tool": "derive-check", "status": "ok", "detail": {"edges": 195, "mode": "strict", "red": 0, ...}}
exit=0
```

**195 条边的绿黄红计数**：红 **0**｜黄·已判定未找到反例 **64**｜黄·夹具不足以判定 **131**（本门口径：搜不到即黄、非证明，所以**没有「绿」边**）。

### 3.2 诊断口径（跨案补全也判红，`--loose`，不作门禁默认）

```
$ env PYTHONPATH=py python3 py/derive_check.py --loose
  边 195 条：红 43｜黄·已判定未找到反例（非证明）28｜黄·夹具不足以判定 124
```

这 43 条就是「跨案拼解释表能拼出父真子假」的线索（全部给反例赋值与种子 case，进 JSON `detail.leads`）。它们**不是单一声明模型**（把两个场景的解释表拼在一起，可能拼出任何一方都没申报过的世界），所以默认不判红。清单（边｜种子）：

```
AGT-28←AGT-27 C-AGT-28-b      AGT-29←AGT-19 C-AGT-29-b      AGT-30←AGT-19 C-AGT-30-b
AGT-33←AGT-19 C-AGT-33-b      ANC-05←ANC-04 C-ANC-05-b      ANC-05←GRA-13 C-ANC-05-b
CONV-04←CONV-03 C-CONV-04-d   CONV-06←CONV-05 C-CONV-06-b    EVC-04←AUD-08 C-EVC-04-changed
EVC-04←TID-09 C-EVC-04-changed EVC-07←TID-03 C-EVC-07-no-fact-no-wake
EVC-07←TID-04 C-EVC-07-no-fact-no-wake  EVC-08←AUD-07 B1-13a  EVC-08←GRA-13 B1-13a
EVI-05←EVI-04 C-EVI-05-b      GRA-07←GRA-06 B3-01N          GRA-08←GRA-07 B3-02
INT-10←INT-09 C-INT-10-b      INT-11←INT-09 C-INT-11-b      INT-11←INT-10 C-INT-11-b
INT-12←INT-11 C-INT-12-b      LSE-02←CTX-04 C-LSE-02-b      MEM-02←AGT-20 C-CTX-23-a1
MEM-02←CTX-23 C-CTX-23-a1     MEM-03←ANC-08 C-ANC-08-a      MEM-03←CTX-04 C-ANC-08-a
MEM-09←MEM-03 C-MEM-09-c      MEM-11←MEM-09 C-MEM-09-a      NPL-07←NPL-02 NP-01
NPL-08←NPL-02 NP-01           NPL-13←NPL-12 B4-06           NPL-15←NPL-11 C-NPL-15-b
NPL-15←NPL-14 C-NPL-15-b      NPL-16←NPL-14 C-NPL-16-b      ONT-22←ONT-03 ONT22-02
ONT-23←ONT-17 ONT23-02        ONT-24←THM-04 TT-27            RT-04←AUD-04 RC-07
THM-01←TID-03 TT-42           THM-01←TID-04 TT-42           TID-05←TID-03 TT-16
TID-05←TID-04 TT-16           TID-14←TID-06 TT-18N
```

粗读这批线索可以看出两类：**（甲）定义/加严型**——子不是父的推论，而是在父之上另立定义（如 `GRA-08 dag` 比 `GRA-07 acyclic` 多了三个子图无环合取；`MEM-11 no_lesson → ¬proposal` 与父 `MEM-09 lesson → …` 是互补面）；**（乙）互补/反向型**——如 `NPL-07 suspect ⟺ sig 等 ∧ ¬dup`，父 `NPL-02` 恰是「dup 成立」，故父真则子必假。这些边当「血缘/引用」是合理的，当「蕴含」则不成立——需要人裁把边语义讲清（改注记或拆边），或补联合夹具。

### 3.3 四处注册与相邻门（各自单跑）

```
$ env PYTHONPATH=py python3 py/gate_wiring.py
接门核验绿：覆盖面机核 67 条机核钉／留红码 33 行／门表 5 道；负例四型自证可杀。
$ env PYTHONPATH=py python3 py/model_coverage.py
[PASS] 模型覆盖  绿(fact) 188／绿(ruling) 29／黄 87／红 0／升级清单 29
$ env PYTHONPATH=py python3 py/guide.py --check
guide --check 绿：注册表对盘对表、usage 机械抄、AGENTS 新鲜度三查过；负例四型自证可杀。
（gates 对齐查内存负例：alignment_problems=[]，alignment_selftest=[]，册 60 行／门 28 道）
```

### 3.4 全量门（`py/gates.py` 单次直跑，原文见文末附录）

**28 道门 26/28 绿；「推导」门首跑 PASS。** 两条红都不是本批引入：

- **聊天口（红，环境缺件）**：`[model-assets] 拒载点名：tower_onnx：缺件（不在盘）`——`models/tower/c7-sib4ABC-…onnx` 在 `core/law/model-assets.toml` 里标 `in_git = false`（模型件不入仓），本机 `models/tower/` 目录不存在。与本批零关系，属本机环境红。
- **执法登记（红，台账时点）**：`门禁台账过旧：最新行 commit 494db24 ≠ HEAD 255ed8a`——本批两笔提交在最近一次台账行之后；跑完本门后已按规落一行（`commit=255ed8a, dirty=false`，见 §三.5 后说明）。这是会话分支的已知时点红（正是 `core/law/gate-faces.toml` 会话面跳过它的原因），合并时点全量面会长正。

### 3.5 核签（法源件改动）

```
$ env PYTHONPATH=py python3 py/signoff.py check
98/98 项通过；签核台账与包仓五红线全绿；政策 sp:9971ee029eca4ec2
exit=0
```

本批跑完 `gates.py` 后按规追加一行门禁台账（`commit=255ed8a, dirty=false`，随本报告一笔落盘）。

本批**没有产生签核包**：变更集不含模型书公式改动（无新增/改语句/改派生边），按政策件信号表不命中任何需包档位；`signoff check` 无未签包。若主编排按「法源件改动＝D1」另有口径，需要人工补包——请裁（见 §四）。

## 四、需人签 / 需人裁

1. **43 条跨案线索要不要按红处置**：本门默认只把「同一夹具 case 的声明模型」里的父真子假判红；把跨案唯一解释补全也算红，则 43 条立刻红（`--loose`）。两条路的区别是「单一声明模型」还是「可拼装的解释表」。这是判据口径，应由人裁后落数据件（现在写在工具 docstring 与注释里——按仓规「判据住法源侧」这不合格，见 §五/§六）。
2. **`model-coverage` 的 `derive-check` 是 provisional 黄牌**：要转绿需要执法登记册在册法条（fact 锚）或裁定件（ruling 锚）。本批无权造锚，挂黄待人裁补法条。
3. **签核包**：本批 0 包（见 §3.5）。若需按 D1 备签，请给口径，我出包并把 packet_hash 写进报告（不自签）。

## 五、坑（下批别踩）

0. **close 闸的两条硬门槛**（本批实测）：①分支 diff 必须含考题件（`runtime/tests/test_*.py`／`runtime/proofs/**`／`experiments/rigs/**/test_*.py`）——工具自带内存自证不算，要另落一件考卷；②末笔提交主题行必须是 `feat:/fix:/docs:/chore:` 直缀（`feat(xxx):` 这种带括号 scope 的形会被判不合模板）。这两条第一次 close 时各红一项，补考卷＋改主题词后转绿。

1. **见证夹具是「一公式一摊场景」，不是「一本书一个模型」**：父子两侧谓词通常不在同一个 case 里。195 条边里只有 103 条两端共享符号，92 条连符号都不重叠——纯逻辑蕴含在这种写法下大多不可判。
2. **全册拼表必撞**：全册解释表按「键→值」合并有 359 处同键多值（同一谓词在不同场景取不同值）；按边合并也有 186/195 条边撞值。所以「把夹具并成一张大表」的做法不成立，必须按 case 分模型。
3. **跨案补全会造出没人申报的世界**：把子的负例场景＋父的正例场景拼起来，能稳定拼出「父真子假」——这不是 bug 而是逻辑事实（谓词没有解释时任何边都不是蕴含），但作为门禁判据会产生 43 条「红」，且红不红取决于拼表范围。所以默认只认单一声明模型。
4. **同书一致性今天不可判**：14 本书全部黄（`全册同真模型 0`）。原因同上——每本册子里各公式的自由变量与谓词面不同，一个种子模型最多同时判定几条（agent-runtime 43 条里最多同时为真 4 条）。互斥对读数（如 tide-transaction 611 对）大多是「从未同时被判定」而不是真互斥，我已在输出里区分「已判定过的对」才计入互斥。
5. **`--loose` 不是放宽，是另一种判据**：它把解释表当可拼装的约束集；请当诊断读数用，别当门禁默认。

## 六、没做完

1. **判据没落法源件**：本门的判定分档（单一声明模型判红／跨案补全只记线索／缺项即黄）现在写在 `py/derive_check.py` 的 docstring 与注释里。按仓规「判据住法源侧数据件、代码只求值」，应迁到 `core/law/` 的数据件并随裁定入册——本批无权立新法源件，留作下一批（需裁定）。
2. **边级联合夹具没建**：要让这 195 条边真正可判，需要给每条边补「父子同模型」的夹具（同一个 case 里同时声明父与子的谓词），或按书建规范小模型。本批只读夹具，不碰夹具（工单明令）。
3. **同书一致性只到「不可判」**：需要「每本书一个小域规范模型」才能真判自洽性；今天只能给出「没有单一模型让全册同真」的黄读数。
4. **没有接执法登记册**（不造锚），见 §四.2。

## 七、收工 `taskbook close` 结果（原文）

第一次跑（考卷件未补、末笔主题 `docs(derive-check): …`）：

```
收口闸 close：…（分支 feat/p1b-derive-check／基线 master）
基线红名单来源：台账最近一行（commit=255ed8a0）（2 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名
  ✗ gates 两趟对照（第二趟不劣于基线红名单）——第二趟比基线多红：真机运行时
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）
  ✗ commit 信息含批号/规范前缀——末笔主题行不合固定模板
── 合计：4/5 项红（close 只核验，不合并）
exit=1
```

补考卷（`08ee429`）后复跑：

```
收口闸 close：…（分支 feat/p1b-derive-check／基线 master）
基线红名单来源：台账最近一行（commit=e6ca267a）（3 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——4 笔提交；考题件：experiments/rigs/derive_check/test_derive_check.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_derive_check:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「feat」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
exit=0
```

说明：第一跑的 `真机运行时` 红是**一次性抖动**（同一棵树上单跑 `py/runtime_tests.py` 立即 46/46 绿；第二跑两趟 gates 均无此红）。`聊天口`（本机缺 `models/tower/`，模型件 `in_git=false`）与 `执法登记`（台账行时点落后于在制提交）是基线里的两道已知红，第二跑未变差。**没有 merge 到 master**（close 只核验）。

## 八、下一步（建议顺序）

1. 人裁 §四.1（43 条线索按黄还是按红）——这决定本门下一版判据；
2. 按裁定把判据迁进 `core/law/` 数据件，`derive-check` 从 provisional 转绿（或挂 fact 锚）；
3. 补「边级联合夹具」批次（先挑 10 条高价值边试点：ANC/GRA/MEM/NPL 各 2–3 条），让红/黄读数从「131 条判不了」往下掉；
4. 同书一致性：每本书建一个小域规范模型（可与上条合并），把「互斥对」从「未判定」升级为「真互斥」。

---

## 附：`py/gates.py` 单次直跑原文（2026-12-02，HEAD 255ed8a，工作树干净）

```
  [PASS] 自检        [PASS] 裁定        [PASS] 证书        [PASS] 见证
  [PASS] 推导        [PASS] 覆盖        [PASS] 合拢        [PASS] 词册
  [PASS] 符号        [PASS] 核签        [PASS] 誊写        [PASS] Lean
  [PASS] 通道        [PASS] 视图        [PASS] 铁鸟        [PASS] 真机对表
  [PASS] 内核对表    [PASS] 提交门      [PASS] 自报        [PASS] 装配
  [PASS] 意图链
  [FAIL] 聊天口      ← [model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）
  [PASS] 严酷        [PASS] 防漂
  [FAIL] 执法登记    ← 门禁台账过旧：最新行 commit 494db245697d ≠ HEAD 255ed8a0f667
  [PASS] 模型覆盖    [PASS] 真机运行时  [PASS] 接门
  28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口", "执法登记"]}, "forms_pending": []}
gates exit=1
```

两条红的归因见 §3.4：聊天口＝本机缺 `models/tower/`（模型件 `in_git=false`，不入仓）；执法登记＝台账行时点落后于本批提交（跑完已落新行）。
