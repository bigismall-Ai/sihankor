# R1 零元谓词（zero-predicate）施工报告

## 结论先行

**矛盾根因**：同一件事被两条规则从两头卡死——
`py/symbols.py:629-632`（符号门）规定 `status="stable"` 的行 `type` 必须非空；
`py/lean_sketch.py:387-390`（旧代码）又规定 0 元谓词的 `type` 必须为空（否则直接判红拒载）。
0 元谓词（`audit_ok`／`zero_action`）因此永远提不成 stable：填 type 被骨架门杀，不填被符号门杀。

**修法选 (a)**：零元谓词允许 `type = "prop"`。S1 已立第 18 种类 `prop`（`core/law/sorts.toml:106-113`，`lean="Prop"`），它正是「一个命题」的种类，语义正确、公开可锚；只动 `py/lean_sketch.py` 一处（真正的检查在那里），不放松符号门的 stable 不变量（选 (b) 会让 stable 的「必须定形」对所有谓词失效）。豁免是定向的：0 元谓词只许留空或填 `prop`，填别的一律拒；0 元**函数**填 `prop` 一律拒（防 `prop` 变万能位）。

**两条已提成 stable**：`audit_ok`、`zero_action` 均 `type="prop"`、`status="stable"`、`term` 已挂。
`evolution-control` 保持 `typed`；`audit_ok` 所在的 `tide-transaction` 仍 fallback，但原因与它无关（见下）。

**降级 39 → 39**（不上升；14 本全绿，红 0）。

---

## 一、复现（真实输出）

### A. 填 `type="prop"`、`status="stable"`

`py/symbols.py`：**绿**（符号门只看非空，不看语义）：

```
{"tool": "symbols", "status": "ok", ... "arity_conflict": 0, "problems": [] ...}
```

`py/lean_sketch.py --all --semantic`：**红，整册拒载**：

```
[RED] 符号 `audit_ok` 的 type 不合法：0 元谓词 `audit_ok` 的 type 应留空（它已经是一个命题）
{"tool": "lean_sketch", "status": "reject", ...}
```

`zero_action` 同样复现：

```
[RED] 符号 `zero_action` 的 type 不合法：0 元谓词 `zero_action` 的 type 应留空（它已经是一个命题）
```

### B. 填 `type=""`、`status="stable"`

`py/symbols.py`：**红**：

```
[RED] audit_ok 已 stable，type 必须填（未定就不许标 stable）
{"tool": "symbols", "status": "reject", ... "problems": ["audit_ok 已 stable，type 必须填（未定就不许标 stable）"] ...}
```

`py/lean_sketch.py --all --semantic`：绿，14 本、降级 39。

两次输出互斥 ⇒ 矛盾成立。

---

## 二、修法与改动

### 选 (a) 的理由

1. **语义正确**：`prop` 是 S1 已立的第 18 种类，映射 Lean `Prop`；0 元谓词的值域本来就是 `Prop`，写出来不是编造。
2. **只改必要的一处**：真正的拦截在 `parse_sig_type`（`py/lean_sketch.py`）。符号门本来就允许非空 type，无需动它。
3. **不破坏 stable 不变量**：选 (b)（对 prop 类豁免 stable 的「type 非空」）等于给所有谓词开口子，stable 会退化成「可以不写类型」；选 (c) 另立新字段/新种类会动法源结构，超出本轨边界。
4. **豁免定向、不放宽成万能位**：
   - 0 元谓词：`type` 只许留空或 `prop`，别的字符串/种类一律 `SortError`；
   - 0 元函数（返回非 Prop 的普通值）若填 `prop`：`SortError`（`prop` 不是值，不能当函数返回）；
   - 带参函数的既有误记（`intent`／`section` 记 function）是另案候裁，本轨不碰（边界要求）。

### 改动清单

- `py/lean_sketch.py`
  - `parse_sig_type`：0 元谓词允许 `prop`（只认这一种）；0 元非谓词符号返回 `prop` 即拒；
  - 自证：好式加 `st_zero`（0 元谓词 `type="prop"`，真过 Lean）；负例加「0 元函数填 prop 必须拒」＋「0 元谓词留空与填 prop 同签」；
  - 头注同步（0 元谓词口径、自证条数）。
- `core/law/signature.toml`：仅 `audit_ok`、`zero_action` 两行（`type="prop"`、`status="stable"`、`term` 挂上、note 更新）。
- `core/law/terms.toml`：新增词条 `audit-ok`（`zero-action` 原已在册）。

未改其他符号、模型书、witness、生成物（`--semantic` 重渲后与 HEAD 逐字节一致，`git status` 无 generated 变更）。

---

## 三、验收（真实输出）

```
### symbols
ok arity_conflict 0 problems []

### lean_sketch --all --semantic
ok degraded 39 red [] typed 10 fallback ['agent-runtime', 'context', 'nameplate-registry', 'tide-transaction']

### derive_check
ok edges 195 red 0
```

- `py/symbols.py --selftest`：6/6 PASS，`{"status": "ok", "red": []}`。
- `py/lean_sketch.py --all --semantic`：14 本绿、红 0；降级 39（与基线并列，不上升）。
- `evolution-control`（`zero_action` 所在书）：`语义 typed｜降级 0`。
- `tide-transaction`（`audit_ok` 所在书）：仍 `fallback`，但语义错误清单里**没有 AUD-05**，7 条全是既有的 GRA-03／GRA-06／TID-07／TID-11／THM-01／AUD-06／AUD-11 类型不符（与本轨无关）；`AUD-05` 已正常定型。

### 负例（证明 prop 没放宽成万能位）

```
负例被拒： 0 元符号 `fake_zero_fn` 的 kind 是 'function'，返回 prop 说明它是命题——kind 应记 predicate（prop 不许当函数的返回）
对照 0 元函数 type=count： SigType(args=(), ret=Ty(name='count', args=()))
0 元谓词 type=prop： SigType(args=(), ret=Ty(name='Prop', args=()))
selftest_type_layer： 通过（空问题清单）
```

同一负例已固化进 `selftest_type_layer`（每次跑 Lean 门都跑，pre-commit 也带）。

### py/gates.py（一次全跑）

```
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "执法登记"], ...}}
```

两道红均为**基线预存在红**（已用 `git stash` 在未改动的 82daabc 树上原样复现）：

- **证书**：`CONV-07`／`CONV-01` 红因 `env_missing`——「mathlib 包未装配（lean/analysis/.lake/packages/mathlib 不在；未验，非证明失败）」，环境缺件，与本轨无关。
- **执法登记**：`门禁台账过旧：最新行 dirty=true`＋`候选面被手改`——台账最新行停在 d57bb96，本工作树 HEAD 82daabc，属主树既有台账陈旧；stash 后原样复现。

---

## 四、提交

（见下方 `git log` 追加记录：细粒度两笔——先代码修复，再数据填 stable＋本报告；不 merge，close 走 `--base master`。）
