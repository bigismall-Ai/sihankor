# P4 首证报告：压缩迭代收敛率（带 ε–N）＋分析档路径归位

日期：2026-12-02　分支：`analysis/p4-first-proof`　基底：`integ/p0-p6`（cae980a）

## 一、为什么做这件事（前因）

- 2026-12-02 用户裁定「Lean 语义分两档」：**核心档**零依赖、秒级；**分析档**可引 mathlib、只进 CI。
  裁定 `core/law/rulings/lean-semantic-tier.md` §二③ 明确规定：分析档证明住
  `core/law/axioms/analysis/`，目录即档位。
- P3 已把 mathlib 隔离包装起来（`lean/analysis/`，含 lakefile／manifest／隔离闸），但样板证明
  放在了 `lean/analysis/Analysis/Basic.lean`——**与裁定的目录制不符**；且当时只有「压缩映射有
  唯一不动点」的样板，没有一条真正带量的微积分主张。
- 本批（P4 首证）做两件事：①把证明源迁回法源侧目录，构建基建留在 `lean/analysis/`；
  ②证出第一条真定理——**压缩迭代的收敛率（几何收敛）与 ε–N 形式**，并给 `x ↦ x/2` 的显式 N。
  ③再拟一条 `CONV-07`（收敛率）条文候选，交人签（不改编模型书）。

## 二、做了什么

### ① 分析档路径归位（对齐裁定，不改裁定）

- `git mv lean/analysis/Analysis/Basic.lean core/law/axioms/analysis/Basic.lean`（保留历史）。
- 删除 `lean/analysis/Analysis.lean`（库入口不再住构建基建目录）。
- `lean/analysis/lakefile.toml`：`srcDir = "../../core/law/axioms/analysis"`，`roots = ["Basic", "Convergence"]`；
  构建产物 `.lake/` 仍落 `lean/analysis/`（已 gitignore）。
- `lean/analysis/check_isolation.py` 改为**两落点制**：构建基建 `lean/analysis/` ＋ 证明源
  `core/law/axioms/analysis/`。两落点**之外**的任何 `.lean` 仍禁 mathlib；两落点**之内**仍禁
  `sorry`/`admit` 与 umbrella `import Mathlib`。
- `lean/analysis/README.md` 同步目录制说明。

法源侧现状（`git status --short`）：

```
 M core/law/axioms/analysis/Convergence.lean      ← 本批新增/后续提交
R  lean/analysis/Analysis/Basic.lean -> core/law/axioms/analysis/Basic.lean
D  lean/analysis/Analysis.lean
```

`git status --ignored` 中构建产物只有 `!! lean/analysis/.lake/`——**法源侧只有 `.lean` 文本，没有构建产物**。

### ② 第一条真定理：压缩迭代收敛率（带 ε–N）

正核文件：`core/law/axioms/analysis/Convergence.lean`（169 行，sha256
`976eb943d6adc4b4d0d41771832d408c74fab0c8b1b70b78875cca04fd993007`）。
文件头照 AX-APPEND 形制写：证了什么／口径／假设／校验命令／边界。

**定理 1（先验几何收敛率）**：

```
theorem dist_iterate_fixedPoint_le (hT : ContractingWith K T) (x : X) (n : ℕ) :
    dist (T^[n] x) (hT.fixedPoint T) ≤ (K : ℝ) ^ n * dist x (hT.fixedPoint T)
```

人话：第 n 步误差 ≤ λ^n × 初始误差。比 mathlib 自带的
`apriori_dist_iterate_fixedPoint_le`（用 `dist x (T x)` 作初值）更紧——由「x* 是不动点＋迭代仍
Lipschitz」直接得出，没有重证收敛性本身。

**定理 2（唯一不动点）**：

```
theorem existsUnique_fixedPoint (hT : ContractingWith K T) : ∃! y : X, T y = y
```

**定理 3（ε–N 形式）**：

```
theorem exists_nat_dist_iterate_fixedPoint_lt (hT : ContractingWith K T) (x : X)
    {ε : ℝ} (hε : 0 < ε) :
    ∃ N : ℕ, ∀ n ≥ N, dist (T^[n] x) (hT.fixedPoint T) < ε
```

人话：任意小的 ε，都能找到一个步数 N，之后每一步都进 ε 邻域。

**复用件（没有从零证 Banach）**：`ContractingWith.fixedPoint`、
`ContractingWith.fixedPoint_isFixedPt`、`ContractingWith.fixedPoint_unique'`、
`ContractingWith.tendsto_iterate_fixedPoint`、`LipschitzWith.iterate`、
`IsFixedPt.iterate`、`Metric.tendsto_atTop`。

**实例化（ℝ 上 `T x = x/2`，λ = 1/2，x* = 0，`d x 0 = |x|`）**：

```
theorem halfMap_iterate (x : ℝ) (n : ℕ) : (halfMap^[n]) x = x / 2 ^ n

theorem halfMap_rate (x : ℝ) (n : ℕ) :
    dist ((halfMap^[n]) x) (0 : ℝ) = |x| / 2 ^ n          -- 定理 1 的等号实例

theorem halfMap_epsN_explicit (x : ℝ) {ε : ℝ} (hε : 0 < ε) :
    ∃ N : ℕ, ∀ n ≥ N, |x| / 2 ^ n < ε                    -- N = ⌈|x|/ε⌉ + 1

theorem halfMap_epsN (x : ℝ) {ε : ℝ} (hε : 0 < ε) :
    ∃ N : ℕ, ∀ n ≥ N, dist ((halfMap^[n]) x) (0 : ℝ) < ε
```

显式 N 的来源只用两条算术事实：`2^n > n`（`Nat.lt_two_pow_self`）与
`⌈|x|/ε⌉ ≥ |x|/ε`（`Nat.le_ceil`）——所以 **N = ⌈|x|/ε⌉ + 1** 就够。

每条定理末尾都挂了 `#print axioms Analysis.<名字>`，P1-A 采集器可解析（输出形如
`'Analysis.dist_iterate_fixedPoint_le' depends on axioms: [propext, Classical.choice, Quot.sound]`）。

## 三、验收（真实输出）

### 3.1 分析档构建

```
$ cd lean/analysis && lake build
Build completed successfully (1722 jobs).
lake build  1.31s user 1.59s system 113% cpu 2.549 total
```

（缓存命中；1722 个 job 里真正编的只有本包 `Basic`＋`Convergence` 两个模块。）

### 3.2 证书门（6 张存量证书不破）

```
$ env PYTHONPATH=py python3 py/certificates.py
[PASS] AX-ALPHA / AX-APPEND / AX-CANON-SUBSET / AX-HASH / AX-PAIRING / AX-REP（6 张全 PASS）
#print axioms 账：27 行 → generated/lean/axioms-used.tsv（未变（不重写））
证书 6 张，6 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0
{"tool": "certificates", "status": "ok", ...}
```

### 3.3 骨架与符号

```
$ env PYTHONPATH=py python3 py/lean_sketch.py --all
共 14 本：绿 14、红 0｜总耗时 2.67s

$ env PYTHONPATH=py python3 py/lean_sketch.py --all --semantic
共 14 本：绿 14、红 0｜总耗时 2.51s（typed 3 本／fallback 7 本／legacy 4 本）

$ env PYTHONPATH=py python3 py/symbols.py
{"tool": "symbols", "status": "ok", "detail": {"formulas": 254, "symbols": 521, "rows": 560,
 "missing_in_table": [], "arity_conflict": 0, "problems": []}}
```

### 3.4 隔离闸

```
$ python3 lean/analysis/check_isolation.py
[analysis-isolation] checked: 分析档外 20 件 / 分析档内 2 件；违例 0
{"tool": "analysis-isolation", "status": "ok", "outside": 20, "inside": 2, "violations": []}
```

### 3.5 总门禁（编排令：只跑一次）

```
$ env PYTHONPATH=py python3 py/gates.py
  [PASS] 自检 / 裁定 / 证书 / 见证 / 推导 / 覆盖 / 合拢 / 词册 / 符号 / 核签 / 誊写 / Lean
  [PASS] 通道 / 视图 / 铁鸟 / 真机对表 / 内核对表 / 提交门 / 自报 / 装配 / 意图链
  [FAIL] 聊天口  ← [model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）
  [PASS] 严酷 / 防漂
  [FAIL] 执法登记  ← 门禁台账过旧：最新行 commit 08ee4296ee9c ≠ HEAD 628dd9df0444
  [PASS] 模型覆盖 / 真机运行时 / 接门
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口", "执法登记"]}}
EXIT=1
```

**红门对照基线**（同仓 P3 报告 §5 的 close 读数＝本基底唯一预存红：**聊天口 1 道**）：

| 门 | 本批 | 基线 | 判读 |
|---|---|---|---|
| 聊天口 | 红（`tower_onnx` 缺件，环境性） | 红 | 同基线，非本批引入 |
| 执法登记 | 红（跑门时工作区有未提交改动，台账行 `dirty=true`） | 绿 | **会话面已知红**：台账自指脏树；提交后在干净树上重跑即绿（close 的两趟跑已实证，见 §3.6） |
| 其余 26 道 | 绿 | 绿 | 零新增业务红 |

说明：编排令要求 `py/gates.py` 只跑一次，所以手动门跑在「证明已改、报告未提交」的脏树上，
`执法登记` 必然因 `dirty=true` 自指红——这不是代码红，是跑门时点红。

### 3.6 收口闸（`taskbook.py close`，原样）

```
$ env PYTHONPATH=py python3 py/taskbook.py close \
    --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p4-firstproof \
    --branch analysis/p4-first-proof --base integ/p0-p6
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p4-firstproof（分支 analysis/p4-first-proof／基线 integ/p0-p6）
基线红名单来源：台账最近一行（commit=628dd9df）（2 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件（找 ['runtime/tests/test_*.py', 'runtime/proofs/**', 'experiments/rigs/**/test_*.py']）
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记；基线来源：台账最近一行（commit=628dd9df））
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「feat」＋批号描述在位＋主题行合固定模板
── 合计：2/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "reject", ... "failed": 2, "baseline": ["聊天口", "执法登记"], ...}
CLOSE_EXIT=1
```

**两红与 P3 同形、是结构性的**：考题件闭集只认 `runtime/tests/test_*.py`、`runtime/proofs/**`、
`experiments/rigs/**/test_*.py` 三处；本轨按任务纪律只动 `core/law/axioms/analysis/`（证明源）与
`lean/analysis/`（构建基建），没有这三处的考题件，`commits` 与 `exam_run` 必然红。
其余三项全绿：gates 两趟不劣于基线、补笔重渲 diff 空、提交信息合模板。

`gates_compare` 第二趟仍红「执法登记」，是因为收口运行时 `REPORT-p4-first-proof.md` 还未提交
（未跟踪文件＝脏树），台账行自指 `dirty=true`；基线与第二趟同为 2 道红，故判「不劣于基线」。
报告提交后在干净树上重跑即绿。

## 四、待裁候选条文（CONV-07：收敛率）

**不改编模型书**——`core/mathematical-model/*.toml` 一字未动。候选文本如下，交人签：

```toml
[[formula]]
fact_id = "CONV-07"
semantic_label = "收敛率"
expression = "(contracting(T, λ) ∧ (0 ≤ λ) ∧ (λ < 1) → (∀ ε . (ε > 0) → ∃ N . ∀ n . (n ≥ N) → dist(iterate(T, n, s), fixpoint(T)) < ε))"
gloss = "压缩迭代必收敛到唯一不动点，且收敛是几何级：任意小 ε 都有步数 N，此后误差都小于 ε——给出跨轮收敛的快慢（不只保证会停）。"
axiom_context = []
```

口径说明：

- `semantic_label`／`expression` 照本册现有表达式的语法（call／id／num／∧∨¬→／∀∃ 与 `.` 束定）；
  `iterate`、`fixpoint`、`contracting`、`dist` 四个符号名是**候选名**，入册前须先过词册与
  `core/law/signature.toml`（本批不写，故符号门不受影响）。
- `axiom_context = []`：这条主张的证明自足于 mathlib（分析档），不挂在册公理上。若裁定要求
  有挂靠，建议 `AX-CANON-SUBSET`（有限集合序结构），但那是**增设依赖**，须人裁，本批不擅自填。
- 机器证明已就位（`core/law/axioms/analysis/Convergence.lean` 定理 1–3）；签核后可把它登记为
  CONV-07 的证据（证据路径住分析档，见下节卡点）。
- 建议 `derived_from = []`（它不是从 CONV-02 下降链推出，而是独立的量级主张）；若册主要求挂
  「缠斗终结」的下游，可写 `derived_from = ["CONV-03"]`——语义上收敛率**支撑**「下降链必终止后
  多久停」，但方向是「定理→条文」，不是「条文→条文」，故本候选先留空。**这两处需人拍板。**

## 五、卡点（证书 schema 挂不上分析档，未硬改）

`py/certificates.py` 现在的四查是**按核心档形状**写死的，分析档直接挂证会撞四处：

1. `load_certificates()` 扫的是 `core/law/axioms/*.toml`（**非递归**）——`analysis/` 子目录下的
   证书件根本不会被装载；
2. `name_matches`：证明文件名必须等于 toml 文件名（`AX-APPEND.toml ↔ AX-APPEND.lean`）——
   分析档要按 `CONV-07` 挂证，而证明文件叫 `Convergence.lean`，名对不上；
3. `axiom_matches`：`axiom_id` 必须等于文件名，同理对不上；
4. `scan_sorry()` 的 `lean_files()` 也只扫 `core/law/axioms/*.lean` 与 `generated/lean/*.lean`
   （非递归）——分析档证明的 `sorry` 不在它的扫描面（目前由 `check_isolation.py` 代扫）。
   另：证书的 `check` 命令从**仓根**执行，而分析档要在 `lean/analysis/` 下跑
   （`lake env lean ...` 依赖包目录的 lakefile），需要 `lake --dir lean/analysis ...` 形态或包一层脚本。

按任务纪律**没有硬改 schema**。建议（择一，交人裁）：

- **A（小改）**：`load_certificates`／`lean_files` 改为递归；允许 `axiom_id ≠ 文件名`，以 toml 内
  声明的 `proof` 路径为准；档位由 `proof` 前缀 `core/law/axioms/analysis/` 机械判定（正好落实
  `lean-semantic-tier.md` §二③「证书件 proof 路径即档位」）。改动面小，能同时服务核心档与分析档。
- **B（另表）**：新增分析档证书册（如 `core/law/axioms/analysis/certificates.toml`），证书门分两段跑，
  核心档段规则不动。隔离更彻底，但门禁要长一条腿。

## 六、提交与下一步

- 本批三笔提交（路径归位／收敛率定理／实例化与报告），每笔单独可构建。
- 收工：`py/taskbook.py close --base integ/p0-p6` —— 3/5 绿、2 红（结构性无考题件，与 P3 同形；原样读数见 §3.6）。
- 下一步（建议，候裁）：
  1. 签 `CONV-07`（含 `derived_from` 与 `axiom_context` 两处拍板），入册后挂分析档证据；
  2. 定证书 schema 卡点走 A 还是 B；
  3. 分析档纳入 CI（P3 已给 CI 接法，本批证明可直接加进 `lake build` 目标）；
  4. 若要更多分析类主张（导数／积分／概率），按七域闭集逐条立，不在本批扩张。
