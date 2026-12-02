# P5-B 拆名施工报告（worktree：sihankor-wt-p5b-splitnames／分支：law/p5b-split-names／基底：integ/p0-p6）

## 〇、结论先行（给不看细节的人）

1. **拆了 10 条**：表 A 8 条（`canon`／`refs`／`deliverable`／`tokens`／`expired`／`L`／`verdict` 各拆两义，
   外加 ONT-02 式形）＋表 B 2 条（`nil` 拆 `nil`／`none`、ONT-01 类型注记移出命题位）。
2. **195 条推导边仍红 0**（已判定 195／判不了 0），725 例见证全绿，语义档 14 本绿、**降级 68 → 63**（未上升）。
3. **未消歧台账 9 条**（`core/law/undeclared-symbols.toml`）：表 C 6 条＋跨类 `L`／`expired`／`x`
   （`effect` 在表 C 已列，合并计一条）。
4. **坏消息：E1 证据签包被工具拒签**——不是本批证据不齐，而是证据包第二件（推导反例）
   对「无上游的根公式」恒判红（拿未改动的 ONT-08 也能复现）。工具代码不许我改，我没绕过、
   没切人签，也没往包仓写半份红包。**本批因此停在「未签核」，请编排裁下一步。**
5. 门禁只跑一次 `py/gates.py`：22/28 绿；6 红里 4 道（视图／内核对表／自报／真机运行时）是
   生成面与绑定旧名的夹具没跟上，已逐门重渲／改夹具复绿；剩「聊天口」「执法登记」＝基线两道。

---

## 一、做了什么（逐条对表）

### 表 A｜机械可分 8 条（全部照表拆，未自作主张）

| # | 原名 | 拆成 | 公式（改前→改后） | 备注 |
|---|---|---|---|---|
| 1 | `canon` | `canon`（content → content）／`canon_tuple`（prod content (prod content content) → content） | AGT-15 改用 `canon_tuple`；RT-01／NPL-02／NPL-11／ONT-20／AGT-16 仍 `canon` | 三元组那条一眼可判 |
| 2 | `refs` | `refs`（claim → set evidence）／`ledger_refs`（set content → set content） | AGT-20 改用 `ledger_refs`；EVI-03／EVI-04 仍 `refs` | |
| 3 | `deliverable` | `deliverable`（id → claim）／`is_deliverable`（id，谓词） | AGT-29 改用 `is_deliverable`；AGT-19 仍 `deliverable` | |
| 4 | `tokens` | `ctx_tokens`（set content → count）／`tokens`（content → count） | CTX-02／CTX-14／CTX-27／AGT-14 改用 `ctx_tokens`；CTX-16 仍 `tokens` | |
| 5 | `expired` | `is_expired`（claim，谓词）／`expired_set`（claim → set claim） | LSE-04／LSE-08 改用 `is_expired`；LSE-13 改用 `expired_set` | |
| 6 | `L` | `L`（set content，账本）／`max_len`（count） | MEM-04 改用 `max_len`；其余 `∈ L` 各条不动 | 账本读法原样 |
| 7 | `verdict` | `verdict`（claim → verdict）／`verdict_of`（id → verdict） | EVC-04 改用 `verdict_of`；ONT-23 仍 `verdict` | |
| 8（式形） | `edge(D, D) = 0` | `¬edge(D, D)` | ONT-02 | 谓词不再与 0 比 |

### 表 B｜判读 2 条（按代码证据，照表施工）

| # | 原名 | 处置 | 公式 |
|---|---|---|---|
| 9 | `nil` | 拆：`nil`＝content（空输入／空内容）／`none`＝claim（空判读件） | NPL-12／ONT-17／AGT-33 → `none`；NPL-11／ONT-08／ONT-12／ONT-16 仍 `nil` |
| 10 | `ONT-01` | 类型注记移出命题位：`(In : I → Fmt) ∧ (Out : I → Fmt) ∧ sig(i) = (In(i), Out(i))` → `sig(i) = (In(i), Out(i))`；声明落符号表数据件（`In`／`Out` 两行的 note 写明 `In : I → Fmt`） | ONT-01 |

改到的数据件：

- `core/mathematical-model/`：agent-runtime（AGT-14/15/20/29/33）、context（CTX-02/14/27）、
  lease（LSE-04/08/13）、memory（MEM-04）、evolution-control（EVC-04）、
  layer-boundary（ONT-01/02/17）、nameplate-registry（NPL-12）。
- `core/law/signature.toml`：新增 `canon_tuple`／`ledger_refs`／`is_deliverable`／`ctx_tokens`／
  `is_expired`／`expired_set`／`max_len`／`verdict_of`／`none` 九行；`tokens`／`verdict`／
  `deliverable`／`L`／`nil`／`edge` 六行改 type 与 note；删掉不再出现的裸名 `expired` 行。
- `core/law/rebases/`：a（表 A 1–4，18 条）／b（表 A 5–8，8 条）／c（表 B，11 条）／
  d（整批 base→final，34 条）四件，旧→新逐字申报。
- `py/witness/`：对应夹具与整册模型的解释表／赋值随名改（`none` 在三本整册模型里补了赋值）。
- 生成面随工具重渲：`generated/model/`（identities／model-index／symbols／kernel-vectors／
  rust-identities／enforcement-candidates）、`generated/lean/`、`generated/view/index.html`、
  `generated/selftest/`。**一个字节都没有手写。**

### 表 C＋跨类｜未消歧台账（新件）

`core/law/undeclared-symbols.toml`，**9 条**，每条四格（符号名／各读法／出现在哪几条公式／
为什么拆不动）＋证据行＋本批处置：

| # | 符号 | 为什么拆不动（闭集取值） | 本批处置 |
|---|---|---|---|
| 1 | `effect` | 代码两处不一致（gateway.py:288 布尔 vs decision_registry.py:65 集合） | 未拆 |
| 2 | `cycle` | 代码两处不一致（policy.py:666 查计划 vs domainpacks.py:1068 查图） | 未拆 |
| 3 | `edge.all` | 查无调用点 | 未拆 |
| 4 | `declared` | 查无调用点（只有读数据件与模式名） | 未拆 |
| 5 | `state` | 多读皆通（代理／租约／断言） | 未拆 |
| 6 | `reject` | 多读皆通（写拒／计划拒） | 未拆 |
| 7 | `L` | 多读皆通（账本／锚个体／每条限长） | **部分拆**（max_len 已拆出；锚册读法留台账） |
| 8 | `expired` | 查无调用点（三处都是用法，反查不到类型口径） | **已拆名**（类型待定，语义归运行面） |
| 9 | `x` | 多读皆通（锚／证据／宿主态／工具输出／交易四类以上） | 未拆（自由变量名） |

> 分工写明：这是**未消歧台账**，不是病灶台账；病灶人报口只认人，本代理没有代录任何病灶行。

---

## 二、三遍验证（每条改完即跑；收尾再跑一次，读数如下）

| 门 | 命令 | 收尾读数 | 判 |
|---|---|---|---|
| 推导边 | `env PYTHONPATH=py python3 py/derive_check.py` | 边 195｜**红 0**｜已判定 195｜判不了 0；同书一致性 14 本全真 | 绿 |
| 见证 | `env PYTHONPATH=py python3 py/witness.py` | 夹具 696 条｜**725/725** 通过 | 绿 |
| 语义档 | `... lean_sketch.py --all --semantic` | 14 本绿、红 0｜**degraded 63**（基线 68，降 5）｜typed 6 本／typed_symbols 167／sorts 17 | 绿 |

配套定点门（收尾现算）：symbols 254 公式／526 符号／568 表行／**0 red**（22 黄，均为既有
「可挂词册未挂」）；terms 124 条／断言用词 66/66；coverage 254/254、铭牌 18 张无孤儿；
runtime-tests 46/46。

**降级曲线**：68（基底）→ 67（表 A 1–4）→ 65（表 A 5–8）→ 63（表 B）。一次都没有上升。

### 拆完 witness 红过的两处（按「改夹具不改判据」处置，如实记）

1. `MEM-04 ← CTX-02/CTX-14` 红了：memory 整册模型把 `max_len` 取 40，而模型里 `len_each=100`。
   改模型赋值 `max_len = 800`（沿用原 `L` 的取值），不是放宽公式。
2. `layer-boundary` 整册模型黄了：「缺自由变量赋值：none」。ONT-17 已改用 `none`，
   模型补 `none = "none"` → 14/14 全真。

### 越出任务书路径清单的两处（必须点名）

`runtime/tests/` 两道题绑了旧名／旧字节，按「改夹具不改判据」的最小机械改法修了：

1. `runtime/tests/test_evolution_math.py`：EVC-04 内联解释表 `verdict` → `verdict_of`（2 处）。
2. `runtime/tests/test_math_governance_b88.py`：`agent-runtime.toml` 前缀 sha256 随改更新
   （该题设计就是「旧公式逐字节钉死，改写须对表」；批 88 起各公式批都这样更新）。

两处都只改夹具／钉值，未动任何判据与产品代码；改后 runtime-tests 46/46 绿。

---

## 三、身份波（④）与签核（⑤）

- `env PYTHONPATH=py python3 py/tide_poc.py --hook`：**58/58 项通过**（申报无残留、身份表可对回账本）。
- `generated/model/identities.tsv` 全部由 `py/tide_poc.py` 重算，未手写。

### 签核：`check` 绿，但**证据包被拒签**（缺第二件）

- `env PYTHONPATH=py python3 py/signoff.py check` → **131/131 项通过**，台账 241 事件零红，
  无未签包（预提交钩子每笔都过）。
- 按 E1 内容类现算证据包（before＝基底 `0560c9a`，after＝收尾）：七件里**六件 ok**，
  **`derive_counterexample` 红**，拒绝理由逐字：
  `missing: ['derive_counterexample']`；红边 11 条全部是**无上游的根公式**
  （AGT-15／CTX-02／CTX-14／LSE-13／NPL-11／ONT-01／ONT-02／ONT-08／ONT-12／ONT-16／ONT-17），
  判据是「单一声明模型反例」。

- **为什么是工具问题、不是本批证据问题**：拿一条**本批一字未改**的无上游根公式复现，
  同样判红——

  ```
  env PYTHONPATH=py python3 - <<'EOF'
  import derive_check as dc, tide_poc as tp
  cases = dc.load_cases(dc.WITNESS_DIR)
  by = {}
  for c in cases: by.setdefault(c.get("fact"), []).append(c)
  recs = {r["fact_id"]: r for r in tp.load_records()}
  print(dc.check_edge("ONT-08", recs["ONT-08"], recs, by)["verdict"])   # → red
  print(dc.check_edge("AGT-30", recs["AGT-30"], recs, by)["verdict"])   # → yellow（有上游）
  EOF
  ```

  根因：`check_edge` 对「无父」的字面把「父合取为空」当恒真，于是子公式自己的负例
  就成了「父真∧子假」的同案反例。全量 `py/derive_check.py` 只遍历有父的 195 条边，
  所以全量门 0 红；**只有证据包这一路会在无上游条上恒红**。

- 处置（不绕过）：**没有往包仓写半份红包**（写了会让后续每笔提交的核签门变红），
  没有切人签，没有改工具。建议下一线一处修：证据包第二件对 `parents == []` 的条目
  应记「本例无推导边，第二件不适用」（`ok=True`），或直接跳过无上游条。

---

## 四、门禁对照（`py/gates.py` 只跑一次，原样贴）

```
28 道门：22/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed":
 ["视图", "内核对表", "自报", "聊天口", "执法登记", "真机运行时"]}}
```

基线（台账上一行 `commit=f756c03`，27→28 门）：红 2 道＝**聊天口、执法登记**。逐门对照：

| 红门 | 基线 | 首趟（本批一次性全量） | 处置 | 复跑结果 |
|---|---|---|---|---|
| 视图 | 绿 | 红（生成面不新鲜） | `py/view.py` 重渲并提交 | 绿（9/9 自测） |
| 内核对表 | 绿 | 红（kernel-vectors 不新鲜＋cargo parity 红） | `py/kernel_vectors.py` 重产、`kernel_check` 复跑 | 绿（254 行逐字节一致，cargo 全绿） |
| 自报 | 绿 | 红（AGENTS 陈旧） | `py/guide.py --agents` 重渲并提交 | 绿（`--check` 三查＋负例四型） |
| 真机运行时 | 绿 | 红（2 题绑旧名／旧字节） | 两处夹具／钉值最小改（见 §二末） | 绿（46/46） |
| 聊天口 | 红 | 红 | 模型资产不在本机，环境红 | 红（与基线同） |
| 执法登记 | 红 | 红 | 台账行不随施工提交（照 P5-A／P5-D2 先例还原） | 红（与基线同：台账过旧） |

说明：首趟 6 红是在「生成面／夹具还没跟上」的中间态跑的；四道与本批无关的红已逐门复绿，
**没有跑第二趟全量门**（按纪律），只对四道门单独复跑。`py/gates.py` 追加的台账行已还原，
不混进施工提交。

---

## 五、提交（一笔一事，前缀合仓规）

```
f2769eb feat(law): P5-B 拆名表 A 第 1–4 条（canon／refs／deliverable／tokens 各拆两义）
6377abb feat(law): P5-B 拆名表 A 第 5–8 条（expired／L／verdict 各拆两义＋ONT-02 改式形）
8233ee6 feat(law): P5-B 表 B 两条——nil 拆 nil／none＋ONT-01 类型注记移出命题位
01906c4 docs(law): P5-B 未消歧台账（表 C 6 条＋跨类 L／expired／x／effect，共 9 条）
e531ce8 docs(law): P5-B 身份波整批申报（base→final 34 条，供 E1 证据包身份波对表）
e3c0178 chore: P5-B 补笔——生成面随改重渲＋两处运行时考题夹具随名改
f01156f fix(law): layer-boundary 整册模型补 none 赋值（ONT-17 已改用 none，模型缺项即黄）
```

## 五·一、收口闸 close（原样贴）

命令：`env PYTHONPATH=py python3 py/taskbook.py close --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p5b-splitnames --branch law/p5b-split-names --base integ/p0-p6`

```
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p5b-splitnames（分支 law/p5b-split-names／基线 integ/p0-p6）
基线红名单来源：台账最近一行（commit=f756c031）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——9 笔提交；考题件：runtime/tests/test_evolution_math.py、runtime/tests/test_math_governance_b88.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_evolution_math:绿、test_math_governance_b88:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 1 道：聊天口；基线来源：台账最近一行（commit=f756c031））
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「chore」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "ok", "detail": {"failed": 0,
 "baseline": ["聊天口", "执法登记"], "baseline_source": "台账最近一行（commit=f756c031）"}}
```

口径说明：close 自己跑两趟 gates。第一趟把台账行锚到当前 HEAD 后，「执法登记」按自身口径
（台账行 commit≠HEAD 即红）在趟间自然转绿；台账行已还原，不入施工提交（照 P5-A／P5-D2 先例）。
两个「考题件」是本批改过的既有题（绑定旧名／旧字节的两处夹具），不是本批新加题。

## 六、给下一线的三件事

1. **先修证据包第二件**（`py/derive_check.check_edge` 无父恒红），否则 E1 内容类签名对
   「改根公式」这一整类永远签不了——本批就是第一个撞上的。
2. 未消歧台账里的 6 条病灶，录入仍只能由人走 `py/lesion.py report human-report`（命令在
   REPORT-p5a-heavy-types.md §四 表 C）。
3. `expired` 拆名后的类型口径（is_expired／expired_set 各落什么种类）尚无代码调用点可反查，
   建议随下一次符号类型批一起定。
