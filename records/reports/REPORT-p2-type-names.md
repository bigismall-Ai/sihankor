# P2 类型层施工报告（worktree：sihankor-wt-p2-type-names／分支：law/p2-type-names）

## 结论先行

- **降级数：111 → 109**（`--all --semantic` 全册 14 本绿；旧档 `--all` 仍 111）。
- **三本试点书真类型化通过：3/3**——blobstore（5 条）、evidence（5 条）、session-convergence（6 条）
  全部以真 Lean 类型通过类型检查，降级各 0 处（旧档 blobstore 1、session-convergence 1）。
- **关档逐字节不变：是**。`--semantic` 不传时，`generated/lean/*.lean` 与改动前 shasum 逐件相同（证据见 §四）。
- 三笔细粒度提交已完成；未 merge 到 master。

## 一、做了什么

### 1) 种类词表 `core/law/sorts.toml`（新件）

- 16 个种类：`id`／`content`／`set`／`prod`／`count`／`money`／`time`／`bool`／`state`／
  `verdict`／`ref`／`trace`／`error`／`claim`／`form`／`evidence`。
- 每种给 `name`／`cn`／`meaning`／`lean`／`params`／`ordered`／`numeric`：
  - `count`／`money`／`time` 可序可算（`ordered`／`numeric` 真）；
  - `set` 映射 `List {0}`，`prod` 映射 `Prod {0} {1}`；
  - 其余原子种类映射到 `SId`／`SContent`／`SState` 等不透明 Lean 类型。
- 装载即验（`py/lean_sketch.py:load_sorts`）：缺 `[registry]`、缺字段、越键闭集、
  `params` 与 `{n}` 占位不符、`ordered`／`numeric` 非布尔、重名——一律整册拒载（fail-closed）。
- 裁定指针：`core/law/rulings/p2-type-names.md`（**待签草稿**，不是已签发裁定）。

### 2) 三本试点书符号填类型（`core/law/signature.toml`）

41 个符号填 `type`＋`term`、`status` 提为 `stable`。关键几条：

| 书 | 符号 | 类型 |
|---|---|---|
| blobstore | `blob_stored` | `id -> content`（谓词，返回 Prop） |
| blobstore | `get` / `put` | `id -> content` / `content -> id` |
| blobstore | `write_at` | `id -> content -> state` |
| evidence | `ev` | `set evidence -> claim -> verdict` |
| evidence | `evidence` / `refs` | `state -> set evidence` / `claim -> set evidence` |
| evidence | `state` | `claim -> state` |
| session-convergence | `F` | `id -> set ref` |
| session-convergence | `W_min` / `R` | `id -> count` |
| session-convergence | `pow` / `wf_subset` | `set ref -> set (set ref)` / `set (set ref)` |

- 模型书公式**零改动**。
- `terms.toml` 补 36 条对应词条（`status = "proposed"`），让 stable 的 `term` 指针有落点；
  复用既有 `evidence`／`holder`／`acceptance`／`eviction` 四条。

### 3) `py/lean_sketch.py` 加 `--semantic`（缺省关）

- 关档：不装载 sorts，走原 `render_book`，生成物逐字节不变。
- 开档：
  - 装载 sorts（fail-closed）＋解析符号表 `type` 字段成真签名；
  - 轻量类型推理／合一：符号套用、量词束定变量、自由变量、元组、等式／成员／包含；
  - ordered／numeric 种类上的 `≤ ≥ + - * / ^` 直接用 Lean 真运算；
  - `∈`／`⊆` 用多态 `MemL`／`SubsetL`（L 后缀避 Lean 核心 `Subset` 撞名）；
  - 元组出 `Prod.mk`，`set` 出 `List`；
  - 整册只要有一条公式定不了类型，**整册退旧译法**（不混排真类型与 `U`，避免声明面打架）；
  - 生成文件头写「本册降级 N 处」与原因；fallback／legacy 册也如实写为什么没进真类型。

## 二、验收输出（机器原文，节选）

### ① 关档（硬要求：逐字节不变）

```
共 14 本：绿 14、红 0｜总耗时 3.78s
degraded=111
OFF-BYTE-IDENTICAL-FINAL: yes
```

- 证据：改动前 `generated/lean/*.lean` 的 sha256 存在 `/tmp/p2base/sums.txt`；
  改后关档重跑写 `/tmp/p2off_final.txt`，`diff` 为空。

### ② 开档（语义档）

```
语义档：开｜种类 16｜已定类型符号 41｜未定类型符号 519
[PASS] blobstore｜公式 5｜降级 0｜语义 typed
[PASS] evidence｜公式 5｜降级 0｜语义 typed
[PASS] session-convergence｜公式 6｜降级 0｜语义 typed
共 14 本：绿 14、红 0｜总耗时 3.81s
degraded=109
typed_books=['blobstore','evidence','session-convergence']
fallback_books=['agent-runtime','context','layer-boundary','lease','memory','nameplate-registry','tide-transaction']
legacy_books=4
```

- 109 的构成：三本试点 0；其余 11 本仍走旧译法（7 本用了已定类型符号但整册定不全，
  4 本没有已定类型符号），它们的降级数原样未增。
- 本轨没有把 111 全部消掉，是因为任务只要求三本试点；其余书的类型化是下一步。

### ③ 符号门

```
{"tool": "symbols", "status": "ok", "detail": {"formulas": 254, "symbols": 521,
 "rows": 560, "missing_in_table": [], "arity_conflict": 0, "problems": []}}
```

### 其他门（本轨触及面）

- `py/terms.py`：ok（词条 108，断言用词 66/66 在册）。
- `py/ruling.py check`：ok（裁定 81 件，格式与引用全绿）。
- `py/tide_poc.py --hook`：58/58（sorts 的裁定指针已可解）。
- `py/signoff.py check`：98/98（本轨零模型书改动，无 D1/D2/D3 变更集）。
- `py/rt_check.py`：11/11；`py/view.py --check`：绿；`py/guide.py --check`：绿；
  `py/header_claims.py --check`：绿；`py/intake.py --replay-all`：254/254；
  `py/transcriber.py --check`：6/6；`py/layer_loading.py`：绿；
  `py/model_coverage.py`：红 0；`py/gate_wiring.py`：绿。

## 三、需人签处

1. **`core/law/rulings/p2-type-names.md` 待签**——本轨只落草稿（待签），未代签；
   人签后 sorts.toml 的授权链才闭合。
2. **D1 档法源改动**：`sorts.toml`（新件）＋`signature.toml`（41 条 stable）＋`terms.toml`（36 条）。
   本轨**零模型书改动**，所以 `signoff.py check` 绿、没有 D1/D2/D3 变更集，也就没有 packet hash；
   若集成流程要求对法源件另走签核包，需在合并时点按当时政策补包。
3. **词册 36 条仍是 `proposed`**：符号已 stable，但指向的词条未裁；若要求 term 也 stable，
   需逐条人裁（本轨未擅自提 term 状态）。

## 四、关档逐字节证据

```
$ shasum -a 256 generated/lean/*.lean > /tmp/p2base/sums.txt      # 改动前
$ env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/lean_sketch.py --all
$ shasum -a 256 generated/lean/*.lean > /tmp/p2off_final.txt
$ diff /tmp/p2base/sums.txt /tmp/p2off_final.txt && echo OFF-BYTE-IDENTICAL
OFF-BYTE-IDENTICAL
```

## 五、坑

- **Lean 核心名撞车**：核心已有 `Subset`，直接声明 `axiom Subset : ...` 会「Ambiguous term」；
  改用 `SubsetL`／`MemL`。
- **嵌套类型参数要括号**：`List List SRef` 会被 Lean 读成 `(List List) SRef`；
  类型模板替换时对含空格／箭头的实参加括号，出 `List (List SRef)`。
- **整册 fallback 很保守**：一本书只要一条公式定不了类型，整本退旧译法；
  好处是声明面不混排、Lean 必绿，代价是共享符号的其他书拿不到部分收益。
- **sorts 的 `ruling` 指针会被 `ruling check` 扫**：新法源必须挂一个存在的裁定；
  本轨落待签草稿，未造已签发裁定。
- **stable 的 `term` 必须有落点**：`symbols.py` 会查 term 在 `terms.toml` 里；
  本轨补 36 条词条，全部标 proposed。

## 六、没做完／下一步

- 其余 11 本书仍未类型化（519 个符号未定类型）；本轨只做了三本试点。
- 未做「按公式混排」：目前是整册 typed 或整册 legacy；下一步可给未定类型符号加 `U` 侧别名桥，
  让一本书里能类型化的公式先吃到收益。
- 未做词条人裁与裁定人签（见 §三）。
- 建议下一批优先：把 `agent-runtime`／`context`／`lease`／`memory` 的共享符号补类型，
  再评估逐公式 fallback；同时把 `sorts.toml` 的 `set` 表示（List）是否要换成真集合类型提交裁定。

## 七、提交

```
c46a5dd feat(law): 立种类词表 sorts.toml（16 种类）＋待签裁定
76fcf99 feat(law): 三本试点书符号填真类型（41 条 stable）＋词册 36 条
c623afa feat(lean): lean_sketch 加 --semantic 类型档（关档逐字节不变）
```

（本报告另起一笔提交。）

## 八、收口结果（`taskbook.py close` 原文摘要）

收口在 HEAD `713b9f9` 上跑，**4/5 项红**（close 只核验，不合并）：

```
✗ commits       分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
✗ exam_run      考题实跑绿——没有可跑的考题件名（test_*.py）
✗ gates_compare 第二趟比基线多红：自报（基线：聊天口／执法登记／真机运行时；第二趟：自报／聊天口）
✗ supplement    AGENTS.md 重渲后与提交里那件不同（补笔没做或做了没提交）
✓ commit_prefix 前缀「docs」＋批号描述在位＋主题行合固定模板
```

判读：

- `gates_compare` 的「自报」红＝AGENTS.md 在我们提交报告后又多了两个入图新件（`sorts.toml`、`REPORT-p2-type-names.md`），
  重渲 diff 非空；这是生成物续鲜，不是代码/判据红。
- `commits`／`exam_run` 红＝本轨是法源＋工具轨，diff 里没有 `runtime/tests/test_*.py` 一类考题件；
  taskbook close 的考题件政策与「只改法源/工具」的轨不匹配，未伪造考题件凑绿。
- `执法登记` 基线红＝门禁台账锚 HEAD；会话工作树里 gates 跑出的两行台账已按纪律丢弃（见 §九），
  等合并时点由主编排统一跑一次 gates 落新行。

## 九、收口后的处置（不改代码）

- 提交 `7ae385f`：只提交 `AGENTS.md` 重渲（sorts＋报告入图），`py/guide.py --check` 已复跑绿。
- 丢弃 `core/law/gate-ledger.ndjson` 的两行会话台账（`git checkout --` 该件）——会话工作树不落执法台账行，
  台账由合并时点的全量门统一写。
- 按编排令**没有跑第二趟全量门**；工作树已 clean。若重跑 close，预期只剩 `commits`／`exam_run` 两项
  （考题件政策不匹配）＋ `gates_compare` 应降到基线子集；最终以合并时那一次全量门读数为准。
