# K1 漂移归因 —— 施工报告

一句话结论：**裁定已落盘（待签），红线六已改为「不符先归因、成功落 `drift_attributed`、失败才红」；两个场景＋未签负例全部真跑；master 回归仍 141/141，绿。**

## 一、这事为什么开始（前因）

红线六原先拿**现语料**重算旧签包冻住的邻居相似度／公式身份，对不上就直接判红。后果是：任何合法的条文改写（表达改写会改公式身份，也会改旧包邻居面的语料文本）都会把旧签包弄红，实测 #82/#88 即此类。用户 2026-12-03 拍板 D 方案：**漂移可以，但必须能追溯**——旧包记的是签发时点身份，现语料不符时先去已签包里找身份变迁链，找得到就解释、落过程事件，找不到才红。

## 二、干了什么

1. **裁定落盘**：`core/law/rulings/drift-attribution.md`，由 `py/ruling.py render` 从草稿渲染（非手写），七节逐条对应用户口径。当前为**待签**（本代理不自签）。
2. **红线六改造**（`py/signoff.py`）：
   - 新增身份变迁图：从**已签包**（`human_signed`／`evidence_signed`／`delegated_signed`）的 `identity_table`（D1 包）与 `identity_wave.rows`（证据包）取 `prev→new` 有向边；`find_drift_chain` 用 BFS 找多跳路径。代签是「有授权状的机器签」，与证据签同级；被拒签（撤销／越界／过期）不落账，不算。
   - 定排者 sim 不符／确定提名不符时，先看是包内哪条公式的身份从签发时点漂到现语料；有链＝不红并把归因记进 `attributions`，无链＝红，理由点名「公式、旧值、新值、缺链」。
   - `check` 在首次归因时向生产台账幂等追加一行 `drift_attributed`（同 `fact/from/to` 已有即跳过）；夹具临时账本默认不写。
   - `drift_include` 参数承载「本批自身的包可作来源」（防死锁）；未签包不入图。
3. **政策件**：`core/law/signoff-policy.toml` 的 `event_kinds` 扩 `drift_attributed`，新增 `[drift] ruling = "drift-attribution"`，并把上一版 `sp:e3240e0400656796` 冻进 `[[superseded]]`（老包老签零追改）。
4. **法源通行证**：`core/law/model-coverage.toml` 登记 `signoff-policy/drift`（裁定锚，绿），升级清单由 `--calibrate` 重渲。
5. **夹具**：`py/signoff.py` 的 `_fixtures` 新增 6 条 K1 考题（可归因／不可归因／未签不算／本批自认／事件落账幂等／check 自动落账）。
6. **生成面与用例**：`generated/model/enforcement-candidates.tsv` 重扫、`AGENTS.md` 重渲（86→87 裁定）、`docs/HANDBOOK.md` 输入指纹随政策件更新、`runtime/tests/test_memory_law.py` 升级队列计数 29→30。

## 三、结果（真实读数）

### master 回归

在 `/Users/moc/workspaces/SiAgent/sihankor`（master，HEAD 22ecbef，政策 `sp:e3240e0400656796`）原样跑：

```
  141/141 项通过
{"tool": "signoff", "status": "ok", ...}
```

### 本批（分支 law/drift-attribution）

```
$ python3 py/signoff.py check
  [PASS] K1 正例·可归因：旧包记 A→B、已签包记 B→C、现语料 C → 不红且记归因
  [PASS] K1 负例·不可归因：无已签包解释 B→C → 红并点名公式／旧值／新值／缺链
  [PASS] K1 规则五·未签的包即使记 B→C 也不算归因（来源只认已签）
  [PASS] K1 规则六·本批自身的包可作归因来源（防死锁）
  [PASS] K1 过程事件·归因成功落 drift_attributed（包／公式／身份写明；重跑幂等）
  [PASS] K1 台账自洽·drift_attributed 过红线（过程事件不破 prev 链／不重复）
  [PASS] K1 落账路径·check 自动追加 drift_attributed（二次跑不重复）
  [PASS] K1 代签正例·delegated_signed 包记 B→C、现语料 C → 不红且记归因
  [PASS] K1 代签负例·授权已撤销（拒签未落账）不算归因 → 红点名缺链
  150/150 项通过
```

正例的实际归因（独立演示脚本，真实输出）：

```
POSITIVE problems: []
POSITIVE attribution: [('EVI-99', 'si:bbbbbbbbbbbbbbbb', 'si:cccccccccccccccc', ['K1-R'])]
```

负例的实际红单（同一演示脚本）：

```
- 事件 ph:4bad31cda1b 定排者重算漂移：GRA-02 包内 sim 0.5000 ≠ 现算 0.6428；归因失败：公式 EVI-99 身份 si:bbbbbbbbbbbbbbbb → si:cccccccccccccccc 缺链（无已签包解释这一段变迁）
```

### 裁定与门

```
$ python3 py/ruling.py check
  裁定 87 件，格式与引用全绿

$ python3 py/gates.py
  28 道门：27/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书"]}}
```

唯一红＝`证书` 的环境缺件（CONV-07／CONV-01：`lean/analysis/.lake/packages/mathlib` 不在，未验、非证明失败），与开工基线同形。首跑时 `执法登记` 也红，原因是台账行在门跑末尾才落、当次读到上一行；落行后复跑 `执法登记` 绿（27/28 即复跑读数）。

收口闸（`close --base master`）：默认基线取自台账旧行（d57bb96），其红名单不含环境红 `证书`，故差一项；用本批开工基线件（`证书`／`聊天口`／`执法登记` 三道，均为主检出环境或旧账）复跑：

```
合计：0/7 项红（close 只核验，不合并）
  ✓ gates 两趟对照——第二趟不劣于第一趟（Δ=-1 ≤ 带值 1；红 1 道：证书；基线来源：参数件）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）
```

### 提交

- `c61b2b7 law: 立 RUL drift-attribution（待签）——旧签包记签发时点身份，漂移须可追溯`
- `9a9a27e feat(signoff): 红线六身份漂移归因——已签包身份链多跳＋drift_attributed 过程事件`
- `8f22c25 chore: 漂移归因入法源通行证册＋回调生成面与运行时用例计数（29→30）`
- `02c6998 docs: K1 漂移归因施工报告（真实读数＋偏差如实）`
- `5c3c87d docs: AGENTS 补笔（报告入图，裁定 87／地图含 REPORT-k1-drift）`
- `05545ea docs: K1 报告补收口闸读数（close 7/7，基线件口径）`
- `a662840 fix(signoff): 归因来源补 delegated_signed——代签与证据签同级，拒签未落账不算`
- `10bf665 chore: K1 代签归因回调候选面、手册与报告（150/150）`

工作树末态干净，未 merge、未 push。

## 四、如实偏差与限度

1. **裁定待签**：按本仓惯例，裁定由设备渲成待签，签发是用户动作。签发命令：`python3 py/ruling.py sign core/law/rulings/drift-attribution.md --by <签名>`。
2. **归因来源认三类已签事件**：`human_signed`／`evidence_signed`／`delegated_signed`。代签是「有授权状的机器签」，与证据签同级；被拒签（授权已撤销／越界／过期）不落账，故不入图——只认真正落账成功的那一行。未签包与撤单行仍不算。
3. **归因触发面**：只在旧包邻居 sim／确定提名与现语料不符时触发（这就是红线六原先的红点）。身份变了但邻居文本没变（上游身份传递）不产生该红，也就不需要归因。
4. **纯 label/gloss 改动仍不豁免**：它改语料文本但不改公式身份，身份链无从承载；本批没有放宽这类旧包近邻红。若日后要覆盖，需要另一类「文本变迁链」裁定。
5. **内容质量不豁免**：归因只解释文本为何变；字重（L1/L2 现判重）、热集覆盖、铭牌换装、包四查、一包一决全部原样。
6. **落账副作用**：`check` 首次发现可归因漂移会向生产台账追加一行（幂等）；这是裁定要求的「落一行」，不是纯只读检查。

## 五、下一步

1. 用户签发 `drift-attribution.md`。
2. 观察下一次真实条文改写：预期旧包不再因合法改写变红，台账出现 `drift_attributed` 行；若出现无法归因的红，按新红单点名补链。
