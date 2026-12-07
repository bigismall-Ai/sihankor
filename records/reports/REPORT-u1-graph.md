# U1 图／审计／锚：五条定义式／枚举闭集进公式级（REPORT）

- 仓：`sihankor`｜工作树：`sihankor-wt-u1-graph`｜分支：`law/thm-graph-audit`
- 底座：`master`（`363867c1`）｜租约：`ls-f1266169c0708fab`｜日期：2026-12-04
- 提交：`1503065`（潮汐册）＋`d5ab4b4`（锚点代数册）
- 一句话：**T0 归到 (a) 的五条全部 linked（5/5），无一 assumed、无假公式、无定义凑公式**；
  公式级有定理从 19 条增到 **24/262**，15 本书仍 typed、降级 0、未定 0，33 道门 33/33 绿。

## 一、这事为什么开始

T0 侦察（`experiments/rigs/theorem-line/T0-scout.md`）把 262 条公式切成四类：约 23 条是
「定义式／枚举闭集」——把条文从公理改写成定义，定理基本由 `rfl`／枚举推出。B1 批已用
`nameplate-registry` 跑通「定义层→定理→语句闸→读数」整条管线（12 条），S2 批用
`ledger` 的真证（PGL-03）验过更深的证明路径。本批照抄该管线到三本小书的五条 (a)：

- `tide-transaction`：`GRA-07`（无环）、`GRA-08`（三族无环）、`AUD-07`（跑两遍一个样）
- `anchor-algebra`：`ANC-04`（判定三值闭集）、`ANC-08`（证据分型闭集）

## 二、定义层（每本一处，零 import）

### 2.1 `core/law/axioms/models/tide.lean`

| Lean 声明 | 落地 | 出处 |
|---|---|---|
| `SId := Nat` | 节点编号（只为可判等） | `sorts.toml` id；不抽取运行时分配器 |
| `edge x y` | `(x,y) ∈ edgeRel`（opaque 边表） | `signature.toml` edge : id → id；GRA-06 |
| `G_imp／G_orch／G_prov` | opaque 节点集 | `signature.toml` set id |
| `G` | `G_imp ++ G_orch ++ G_prov` | **GRA-01 的合成律**（不是额外假设） |
| `Reach V a b` | V 内非空路径（inductive） | GRA-06 gloss「绕回自己」 |
| `cycle V` | ∃ x y . 边 x→y ∧ `Reach V y x` | GRA-06；closure 读作「能回到 x」 |
| `acyclic V` | `¬ cycle V` | **GRA-07 的条文**（改写为定义） |
| `dag V` | `acyclic V` | dag 的自然定义（有向无环图＝无环） |
| `after x y` | `x + y`（非恒常函数） | `signature.toml` after；算法不属本条内容 |
| `idempotent x` | `after x x = x` | **AUD-07 的条文**（改写为定义） |
| `reach_mono／cycle_mono` | cycle 对节点集单调 | GRA-08 的承重引理 |

模型边界（已写进文件头）：`G` 是 0 元符号，本模型按 GRA-01 把它构造成三族之并；三族
自身是 opaque 的运行时事实。`cycle` 不依赖任何常函数或 `False`，而是由边表与路径归纳
定义；`closure` 的最小不动点语义未建（GRA-06 因此仍 assumed）。

### 2.2 `core/law/axioms/models/anchor.lean`

| Lean 声明 | 落地 | 出处 |
|---|---|---|
| `SId := Nat` | 名字编号 | `sorts.toml` id |
| `SVerdict` | 三构造子：accept／reject／quarantine | `sorts.toml` verdict「三档之一」；**ANC-04 的闭集** |
| `anchor.accept／reject／quarantine` | 三个构造子 | `signature.toml` 三个零元常量 |
| `anchor.verdict anc` | `anc % 3` 取三值（非恒常函数） | `signature.toml` id → verdict；取值算法不属本条内容 |
| `EKind` | 四构造子：proof／check／trace／stat | **ANC-08 的闭集** |
| `SEvidence` | 带 `kind` 标签的证据记录 | `sorts.toml` evidence |
| `anchor.ekind e` | 按标签投影成 0／1／2／3 | `signature.toml` evidence → id；**不是常函数** |
| `anchor.ekind.proof／check／trace／stat` | 四个互不相同编号 | `signature.toml` 四个零元常量 |

模型边界：verdict／evidence 的取值面在模型里就是「三值／四值类型」，这正是两条条文的
内容；证法是构造子穷举，不是把函数定义成常量。`D(L)` 的五查与 `eps.refs` 引用表未建
（ANC-01／02／03／05／06／09／10 仍 assumed）。

## 三、五条逐条状态

| fact_id | 书 | 状态 | 证明性质 | `#print axioms` | `formula_link --check` 退出码 |
|---|---|---|---|---|---|
| GRA-07 | tide-transaction | **linked** | 定义式（`Iff.rfl`） | 空 | 0 |
| GRA-08 | tide-transaction | **linked** | 单调性＋GRA-01 子集（非定义平铺） | 空 | 0 |
| AUD-07 | tide-transaction | **linked** | 定义式（`Iff.rfl`） | 空 | 0 |
| ANC-04 | anchor-algebra | **linked** | 三构造子穷举（cases） | 空 | 0 |
| ANC-08 | anchor-algebra | **linked** | 四构造子穷举（cases） | 空 | 0 |

**五条全 linked，目标面 0 条 assumed**。实跑原文（每条都打印
`'F_XXX' does not depend on any axioms`）：

```
GRA-07 exit=0   [PASS] GRA-07：定理类型＝同一棵 AST 渲染（F_GRA_07）
GRA-08 exit=0   [PASS] GRA-08：定理类型＝同一棵 AST 渲染（F_GRA_08）
AUD-07 exit=0   [PASS] AUD-07：定理类型＝同一棵 AST 渲染（F_AUD_07）
ANC-04 exit=0   [PASS] ANC-04：定理类型＝同一棵 AST 渲染（F_ANC_04）
ANC-08 exit=0   [PASS] ANC-08：定理类型＝同一棵 AST 渲染（F_ANC_08）
```

定义层本身：`lean models/tide.lean` 退出 0；`lean models/anchor.lean` 退出 0
（零 `sorry`、零 `axiom` 引入结论）。

### 3.1 GRA-08 到底证了什么、没证什么

- `dag` 取自然定义「无环」，**没有**把 `dag` 直接定义成公式整个右侧（那样等于把公式
  抄进定义，是 S1 抓 RT-05 时点名的病）。
- 证的方向：整图无环 ⇒ 三族都不成环。靠 `cycle_mono`（cycle 对节点集单调）＋ GRA-01
  的 `G_imp／G_orch／G_prov ⊆ G`。反方向只取第一合取 `acyclic(G)`。
- **一般图论下「三族各自无环 ⇒ 并图无环」是假的**（跨族边可在并图上成环）。公式右边
  第一合取已经写了 `acyclic(G)`，所以公式本身不要求那个假方向；这一点写进了证明文件头
  与链接件头注。

### 3.2 没有「定义凑公式」

- `cycle` 不是 `False` 占位、不是常函数：它由 opaque 边表与 `Reach` 归纳定义，`Reach`
  可构造出真实路径。
- `anchor.verdict` 不是常函数（`% 3` 三个构造子都取得到）；`anchor.ekind` 按四种标签
  投影成四个互不相同编号，不是把 ekind 定义成某一个常量。两条定理因此是**陪域穷举**，
  对任何同型函数都成立，而不是「只留让它成立的一支」。
- `after` 取加法而非常函数；AUD-07 的证明只用定义展开，不靠加法算法。

### 3.3 假公式检查

五条在自然定义下均为真，未发现需要反例的条目。最接近边界的是 GRA-08 的**反向**读法
（见 §3.1）：它作为独立命题为假，但不是本条公式的方向；本批没有把它偷换成前提。

## 四、语句闸负例（改一处必须红）

把 `GRA-08.lean` 定理语句的第一个 `∧` 改成 `∨`，实跑：

```
$ python3 py/formula_link.py --check GRA-08
  [FAIL] GRA-08：语句链接红——<stdin>:116:13: error: Invalid `⟨...⟩` notation:
    The expected type `acyclic G ∨ ¬cycle G_orch` has more than one constructor
  ...
  <stdin>:135:119: error: Type mismatch
    F_GRA_08
  has type
    dag G ↔ ((acyclic G ∨ ¬cycle G_orch) ∧ ¬cycle G_imp) ∧ ¬cycle G_prov
  but is expected to have type
    dag G ↔ ((acyclic G ∧ ¬cycle G_orch) ∧ ¬cycle G_imp) ∧ ¬cycle G_prov
{"tool": "formula-link", "status": "reject", ...}
NEG_EXIT=1
$ （git checkout 还原后）
```

`python3 py/formula_link.py --selftest`：`负例自证：过（正例 1＋坏料 2）`。

## 五、覆盖与读数

### 5.1 `formula_link --all`

```
  一态覆盖：84/84（linked 24｜assumed 60｜第三态 0）
  语句链接：24/24 绿｜负例自证过
{"tool": "formula-link", "status": "ok", ...}
```

`tide-transaction`（38 条）与 `anchor-algebra`（9 条）本批入一态覆盖线：5 条 linked，
其余 42 条逐条登记 `assumed`（写明 class a/b/c 与重估条件）；既有三本 37 条不变。
**第三态 0**。

### 5.2 `four_numbers --md`（原文）

```
## 四数报账

| 数 | 读数 | 口径 |
|---|---|---|
| 形状 | 262/262 条公式（15/15 本书绿） | lean_sketch 骨架类型检查 |
| 双向见证 | 262/262 条公式 | py/witness/*.toml 正反夹具 |
| 推导边 | 198 条（红 0／已判定 198／判不了 0） | derive_check 现算 |
| 公式级有定理 | 24/262 条公式 | 证书带可验链接件（定理语句与公式逐字对上） |
| 模型级定理 | 4/262 条公式 | 只有定理名＋证明，只证某模型实例（不进公式级） |
```

24 ＝ 既有 19 条 ＋ 本批 5 条。模型级 4 条（BLOB-01／CONV-01／CONV-07／TID-06）未动，
两行分列、不相加。

### 5.3 `lean_sketch --all --semantic`

```
  [PASS] tide-transaction｜公式 38｜降级 0｜语义 typed｜254 行｜exit 0
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜99 行｜exit 0
  共 15 本：绿 15、红 0｜总耗时 6.52s
  引擎/Lean 判定不一致 0 条（无）
```

`fallback_books: []`、`degraded: 0`——**15/15 本仍 typed、降级 0、未定 0**。

### 5.4 证书门

```
证书 36 张（公理 8＋公式级 28），36 绿；红因 0／0／0／0；sorry 命中 0
```

（新工作树先跑 `experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$PWD"`
并在 `lean/analysis` 跑一次 `lake build`，否则分析档两张会报 `env_missing`；这是环境
装配，不是本批引入的红。）

### 5.5 总门禁

隔离台账（`SIH_LEDGER_DB`）连跑两趟：第一趟 32/33（`执法登记` 冷启动，台账为空），
第二趟：

```
  33 道门：33/33 绿
{"tool": "gates", "status": "ok", "detail": {"failed": []}, "forms_pending": []}
```

**关于共享台账的如实说明**：默认台账 `~/.sih/sihankor/ledger.sqlite` 是跨工作树共享的。
本批跑门期间，并行工作树 u2／u3 连续写入更新的 gate 行（`07fc0d7`、`dd8940`、`30ad540`），
默认台账上的 `执法登记` 因此反复报「最新行 commit ≠ HEAD」——这是并行抢写，不是本批
门红；本批在隔离台账上得到自洽的 33/33。若要在共享台账上留绿行，需等并行工作树停写后
重跑，本报告不伪称已做到。

## 六、诚实分类与残余面

1. **五条里 4 条是定义式／枚举闭集**（GRA-07／AUD-07 用 `Iff.rfl`；ANC-04／ANC-08 用
   构造子穷举）。按 T0 口径，它们不新增数学保证；本批新增的是「定理类型＝公式类型」的
   机器保证与可复算的读数。
2. **GRA-08 比纯定义式多一步**（单调性＋子集），但仍属浅层结构事实；T0 原判「定义式」，
   本批没有把 `dag` 定义成整个右侧来凑，而是用自然定义真证了一遍。效果归因：本批五条
   同批改动，效果按 **confounded** 记（多层同批，不拆单条功劳）。
3. **证的是 Lean 模型，不是 runtime**：`cycle` 的边表、`G` 的三族节点集、证据种类标签
   都是模型内的落地；没有对 `runtime/` 做 refinement／抽取。要声称「运行时符合公式」，
   需另做实现证明。
4. **closure／hash／账本三件未建**：GRA-06／GRA-10／TID 系列等 42 条因此如实 assumed，
   没有拿定义式冒充定理（见 `ASSUMED.toml` 逐条理由与重估条件）。
5. **TID-06 仍是模型级**：它有独立语义模型证书，但定理语句不是公式类型，本批不改口径、
   不硬挂链接件。
6. **签核面**：本批不改公式文本、符号、种类、词册，只新增定义层、证明、链接件与证书；
   `signoff.py check` 绿（151/151 自检），无需新签包。

## 七、复算命令（单命令直跑）

```bash
cd sihankor-wt-u1-graph
~/.elan/bin/lean core/law/axioms/models/tide.lean
~/.elan/bin/lean core/law/axioms/models/anchor.lean
python3 py/formula_link.py --check GRA-07
python3 py/formula_link.py --check GRA-08
python3 py/formula_link.py --check AUD-07
python3 py/formula_link.py --check ANC-04
python3 py/formula_link.py --check ANC-08
python3 py/formula_link.py --selftest
python3 py/formula_link.py --all
python3 py/four_numbers.py --md
python3 py/lean_sketch.py --all --semantic
python3 py/certificates.py
python3 py/gates.py
```
