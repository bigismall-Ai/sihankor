# S4 表达力缺口施工报告（worktree：sihankor-wt-s4-exprgap／分支：law/expr-gap／基底：master）

## 结论先行

1. **台账已立**：`core/law/expr-gap.toml` 落 `declared`、`gate` 两条，各记 readings／gap／impact／decision=not_split／revisit。
2. **黄提示每次必现**：`py/symbols.py` 每次跑都固定输出一行
   `[YELLOW] 表达力缺口 2 条（declared／gate）——缺泛型，非命名问题`（正常跑为第 5 行，见下）。
3. **只读检查已加、无新门**：台账符号不在 `signature.toml` 在册即红；未动 `gate-wiring.toml`、`gate-faces.toml`、`cli-registry.toml`。
4. **负例自证通过**：临时塞入假符号 `no_such_symbol_xyz` → 退出码 1、`[RED] …不在 signature.toml 在册`；恢复后两条 → 退出码 0、绿＋黄。
5. **零误杀**：正常两条全绿；未动 `signature.toml`、`terms.toml`、模型书、`sorts.toml`，未改任何条文一个字。
6. **总门禁 25/28 绿**：红为 `证书／聊天口／执法登记`——前两项是环境缺件（mathlib／tower_onnx），第三项是台账陈旧；对照 `gate-ledger` 最近行（聊天口／执法登记），**无本批新增红**，符号门 PASS。
7. **close 3/5 红**（只核验不合并）：两条是「无考题件」结构性红（本轨只立台账），一条是 `证书` mathlib 环境缺件；补笔与 commit 前缀两项绿。

## 一、为什么做（前因）

S0 取证结论：`declared` 与 `gate` **不是一词两义**，而是同一个谓词／关系被套在不同类型上
（计数、内容、集合；组件、规格、登记册）——属**泛型缺口**，不是命名问题。硬拆会把一个意思
劈成两个，故本轨只立台账、记「为什么不拆、何时重估」，不动条文。

## 二、台账内容

`core/law/expr-gap.toml`，每条六格（readings 内再分 fact_ids／requires）：

| symbol | 读法（fact_id → 要求类型） | impact |
|---|---|---|
| `declared` | AGT-15 字段值；CTX-13 集合；CTX-14 计数；CTX-15／CTX-22 种类；MEM-10 集合 | 3 本书、6 条公式 |
| `gate` | EVI-04 claim；ONT-17／ONT-23 claim；NPL-06 登记册；NPL-12 规格 | 3 本书、5 条公式 |

两条例的 gap 均写「参数化类型：谓词／关系需要接受多种实参种类」；decision 均 `not_split`
（附 decision_note 说明共享语义）；revisit 均写「类型语言支持参数化种类（kind polymorphism／
依值类型）或签名表允许按实参种类写重载签名时」。

## 三、代码改动（仅 `py/symbols.py`）

- 新增 `EXPR_GAP` 常量、`load_expr_gap()`、`check_expr_gap()`：
  - 只读检查：每个 `symbol` 必须在 `signature.toml` 在册，否则红；重复登记、六格缺失、
    decision 越界、readings 结构不合法也红（失败关闭：缺件／坏 TOML 红）。
  - 每次跑门固定追加一行黄，报条数与符号名。
- `--selftest` 增加两例：正常两条 → 绿＋黄；假符号 → 红。内存夹具，不落盘。
- 主流程 detail 增加 `expr_gap` 段（entries／symbols／problems）。
- 未新增门：`py/gates.py`、`core/law/gate-wiring.toml`、`gate-faces.toml` 零改动。

## 四、验收读数

### 4.1 符号门

```
$ env PYTHONPATH=py python3 py/symbols.py
  [YELLOW] 表达力缺口 2 条（declared／gate）——缺泛型，非命名问题
  ...
{"tool": "symbols", "status": "ok", ... "yellows": 19, "expr_gap": {"entries": 2,
 "symbols": ["declared", "gate"], "problems": []}, "problems": []}
退出码 0
```

改动前基线：`status=ok`，`yellows=18`，`problems=[]`；改动后仅多这一行黄（19），无新红。

### 4.2 自证

```
$ env PYTHONPATH=py python3 py/symbols.py --selftest
  [PASS] 正常条目绿
  [PASS] formula_symbol 不在册 → 红
  [PASS] code_ref 指空 → 红
  [PASS] debt=pending → 黄且不红
  [PASS] 缺口台账正常两条 → 绿＋黄提示
  [PASS] 缺口台账 symbol 不在册 → 红
退出码 0
```

### 4.3 台账负例（落盘实测，跑后已恢复）

```
negative exit=1
  [RED] 表达力缺口 no_such_symbol_xyz 的 symbol 不在 signature.toml 在册
  [YELLOW] 表达力缺口 3 条（declared／gate／no_such_symbol_xyz）——缺泛型，非命名问题
restored exit=0
```

### 4.4 总门禁（红门对照基线，末次跑于提交后 HEAD 8e0e8e0）

```
$ env PYTHONPATH=py python3 py/gates.py
  [PASS] 符号
  [PASS] 自报
  ...
  28 道门：25/28 绿
{"tool": "gates", "status": "reject",
 "detail": {"failed": ["证书", "聊天口", "执法登记"]}}
退出码 1
```

对照基线（`core/law/gate-ledger.ndjson` 最近一行，commit d57bb96b，dirty=true）：
红名单＝`聊天口、执法登记`；本趟多出的 `证书` **不是本批引入**——

- `证书`：单跑 `py/certificates.py` 为 10 绿／2 红，红因全部是
  `check_status=env_missing`（`lean/analysis/.lake/packages/mathlib` 未装配，**不是证明失败**）；
  证明失败 0。worktree 不共享 `lean/analysis/.lake` 构建物，属工地环境差异。
- `聊天口`：`[model-assets] 拒载点名：tower_onnx：缺件`，模型文件不在盘，属环境差异。
- `执法登记`：门禁台账最新行 commit c08a893 ≠ HEAD 8e0e8e0，属台账陈旧（本批未重写门禁台账）。
- `自报`：提交前跑时曾因新件未入库而判 AGENTS.md 陈旧；已按机器重渲提交（8e0e8e0），
  末次跑 `[PASS] 自报`，`py/guide.py --check` 绿。

符号门（第 9 道）本趟 **PASS**；其余 24 道亦 PASS。无本批新增代码红；
`证书／聊天口` 为环境缺件，`执法登记` 为台账陈旧（基线同项）。

### 4.5 收口闸 close（`--base master`，只核验不合并）

```
$ env PYTHONPATH=py python3 py/taskbook.py close \
    --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-s4-exprgap \
    --branch law/expr-gap --base master
── 合计：3/5 项红（close 只核验，不合并）
```

- ✗ 考题件：本轨只立台账＋只读检查，未新增 `runtime/tests/test_*.py`（结构性红，
  与 S2 等小轨同形；台账结构校验已进 `symbols --selftest` 两例）。
- ✗ 考题实跑：无考题件名可跑（同上）。
- ✗ gates 两趟对照：第二趟比基线多红 `证书`——即 4.4 的 mathlib 环境缺件，非本批引入。
- ✓ 补笔检查：`guide --agents` 重渲 diff 空＋`handbook --check` 绿。
- ✓ commit 前缀：`chore`＋批号描述在位。

## 五、边界与未做

- 未碰 `signature.toml`、`terms.toml`、`core/mathematical-model/*.toml`、`sorts.toml`（另一轨在改）。
- 未改任何条文一个字；未 merge；close 走 `--base master`。
- 台账只登两条（S0 点名面），其余符号若后续发现同类泛型缺口照同六格补登。

## 六、改动清单

- 新增 `core/law/expr-gap.toml`
- 修改 `py/symbols.py`
- 新增 `REPORT-s4-exprgap.md`（本件）
- 重渲 `AGENTS.md`（生成物，机器补记新件入图；非条文改动）

提交（细粒度，未 merge）：
`05364af` 台账 → `13d17a2` 只读检查 → `6033c62` 报告 → `8e0e8e0` AGENTS 重渲。

效果归因：本批为单轨同组件改动（台账＋读它的同一检查），非跨组件多变量；
黄提示的出现可直接归因于 `py/symbols.py` 的 `check_expr_gap()` 被调用，且由
`expr-gap.toml` 两条驱动（负例实测可证）。
