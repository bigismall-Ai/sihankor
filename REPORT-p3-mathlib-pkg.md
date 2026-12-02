# REPORT-p3-mathlib-pkg — P3 mathlib 隔离包（分析档）

- 工作树：`/Users/moc/workspaces/SiAgent/sihankor-wt-p3-mathlib-pkg`
- 分支：`feat/p3-mathlib-pkg`（基线 `master`；close 跑于 `43a9581`，其后的报告提交不改代码面）
- 落点：只新增 `lean/analysis/` 一棵树（8 件）＋ `AGENTS.md` 一笔生成物重渲
- 未改：`py/`、`core/`、仓根 `lean-toolchain`、`generated/`
- 报告日期：2026-12-02

## 一、为什么做（前因后果）

用户 2026-12-02 同意语义分两档：**核心档零依赖秒级**（`core/law/axioms/*.lean`，
`lean AX-*.lean` 直接跑），**分析档可引 mathlib、只进 CI**。此前
`core/law/rulings/lean-gate.md` §五 对全仓一刀切「不引 Mathlib」，分析类证明
（压缩映射不动点、P4 首证）没有落点。本轨落一个**完全隔离**的分析包：自己的工具链、
自己钉死的 mathlib、自己的隔离闸；核心档一字未动。

## 二、做了什么（三笔提交）

```
43a9581 feat: P3 分析档隔离闸——包外禁 mathlib／包内禁 sorry
5f24f1a feat: P3 分析档样板定理——压缩映射唯一不动点实例化
1092d52 feat: P3 分析档隔离包脚手架——钉 mathlib 1e75e9d（v4.35.0）
```

包内结构（`lean/analysis/`）：

| 件 | 内容 |
|---|---|
| `lean-toolchain` | `leanprover/lean4:v4.35.0`（与仓根同版；与所钉 mathlib commit 要求一致，**不升版**） |
| `lakefile.toml` | 包名 `sihankor-analysis`；mathlib 钉 commit `1e75e9dd53d483fa01eff9ac7d4ea0472ce9d1fa`（2026-10-16），**不用 `master` 浮动** |
| `lake-manifest.json` | `lake update` 全量依赖锁（mathlib＋plausible／LeanSearchClient／importGraph／proofwidgets／aesop／batteries／Qq／Cli 逐条钉 rev） |
| `Analysis.lean` | 库入口（`import Analysis.Basic`） |
| `Analysis/Basic.lean` | 最小模块：只 import `Mathlib.Topology.MetricSpace.Contracting` 与 `Mathlib.Topology.UniformSpace.Real`（**无 `import Mathlib`**）＋样板定理 |
| `check_isolation.py` | 隔离闸（三条，退出码 0/1/2，末行单行 JSON） |
| `README.md` | 包说明＋本地构建＋隔离闸＋CI 接法＋缓存策略＋失败回退 |
| `.gitignore` | `.lake/`、`.build/` 不入仓 |

**为什么钉 2026-10-16 这个 commit**：mathlib master 于 2026-11-16 升 `v4.36.0`、
2026-11-19 升 `v4.37.0-rc1`；仓根钉 `v4.35.0`。`1e75e9d` 是 mathlib 升 4.36.0-rc1 前
最后一版、其 `lean-toolchain` 正是 `v4.35.0`——包内工具链因此与核心档同版，CI 不必装
第二套 elan 工具链，核心档也不被迫跟版。

**样板定理**（`Analysis/Basic.lean`）：`noncomputable def halfMap : ℝ → ℝ := fun x => x / 2`，
证 `ContractingWith (1/2) halfMap`，再用 mathlib 现成的
`ContractingWith.exists_fixedPoint`（存在）与 `ContractingWith.fixedPoint_unique'`（唯一）
得 `∃! x : ℝ, halfMap x = x`。这是 P4 首证的地基。

## 三、验收输出（真实读数，原样）

### 1) 工具链与钉版

```
$ cat lean/analysis/lean-toolchain
leanprover/lean4:v4.35.0
$ lean --version      # 包目录内
Lean (version 4.35.0, arm64-apple-darwin24.6.0, commit eb6cafb7290e8bd5f2937522d8d804f58f02bafc, Release)
$ grep -A4 '\[\[require\]\]' lean/analysis/lakefile.toml
[[require]]
name = "mathlib"
git = "https://github.com/leanprover-community/mathlib4.git"
rev = "1e75e9dd53d483fa01eff9ac7d4ea0472ce9d1fa"
```

### 2) 依赖与缓存（真跑过，非假装）

```
$ lake update
info: sihankor-analysis: no previous manifest, creating one from scratch
info: mathlib: fetching revision '1e75e9dd53d483fa01eff9ac7d4ea0472ce9d1fa' ...
...
Downloaded: 9044 file(s) [attempted 9044/9044 = 100%]
Still decompressing downloaded files...
Decompressed 9044 file(s)
LAKE_UPDATE_EXIT=0

$ lake exe cache get
Using cache from origin: (some leanprover-community/mathlib4)
No files to download
Already decompressed 9044 file(s)
CACHE_GET_EXIT=0
```

- 首次全量：克隆 mathlib 及全部传递依赖＋下载 9044 个缓存文件，**约 50 分钟**
  （本机网络约 1.5 MB/s）。`.lake` 合计 7.2 GB，其中 mathlib 产物 6.6 GB。
- 期间 git 走本地代理出现过两次 `SSL_ERROR_SYSCALL`（第一次 `lake update` 直接红），
  重试后增量续传通过——**这不是假成功**：失败退出码已如实留在 `.build/update.log`。

### 3) 编译（真过）

```
$ cd lean/analysis && lake build
⚠ [1720/1722] Replayed Analysis.Basic
warning: Analysis/Basic.lean: imports `Mathlib.Topology.MetricSpace.Contracting` from package
  `mathlib`, which is designed for use with the module system; consider adding `module` ...
✔ [1721/1722] Built Analysis
Build completed successfully (1722 jobs).
LAKE_BUILD_EXIT=0
```

- 首次真编本包 2 个模块：4.3 秒；紧接着复跑：1.4 秒（全 replay）。
- **诚实口径**：1722 个 job 里真正被 Lean 编译的只有本包 `Analysis.Basic` 与 `Analysis`
  两个模块；**mathlib 本体没有被编译**——用的是 mathlib 官方预编译缓存（9044 个 olean）。
  这是分析档的设计口径（只进 CI、靠 cache 秒级），不是从源码编 mathlib。

### 4) 隔离闸

```
$ python3 lean/analysis/check_isolation.py
[analysis-isolation] checked: 包外 20 件 / 包内 2 件；违例 0
{"tool": "analysis-isolation", "status": "ok", "outside": 20, "inside": 2, "violations": []}
GATE_EXIT=0
```

闸可杀（反例夹具，临时树实跑）：

```
$ # 包外 core/Bad.lean 写 import Mathlib.Topology.Basic；包内写 import Mathlib + sorry
[analysis-isolation] RED core/Bad.lean:1: 包外文件 import mathlib（import Mathlib.Topology.Basic）
[analysis-isolation] RED lean/analysis/Bad.lean:1: 禁 `import Mathlib` 一把梭，只引具体模块
[analysis-isolation] RED lean/analysis/Bad.lean:4: 分析档内禁 `sorry`（证明不许留洞）
EXIT=1
```

注释里的 `import Mathlib` / `sorry` 不误报（块注释先剥、可嵌套）；隐藏目录
（`.git`/`.lake`/`.build`）跳过。

### 5) 收口（`taskbook.py close`，原样）

```
$ env PYTHONPATH=py python3 py/taskbook.py close \
    --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p3-mathlib-pkg \
    --branch feat/p3-mathlib-pkg --base master
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p3-mathlib-pkg（分支 feat/p3-mathlib-pkg／基线 master）
基线红名单来源：台账最近一行（commit=d267c935）（1 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件（找 ['runtime/tests/test_*.py', 'runtime/proofs/**', 'experiments/rigs/**/test_*.py']）
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 1 道：聊天口）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「feat」＋批号描述在位＋主题行合固定模板
── 合计：2/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "reject", ... "failed": 2 ...}
CLOSE_EXIT=1
```

**两红是结构性的，不是本轨没做事**：策略件的「考题件」闭集只认三处
`runtime/tests/test_*.py`、`runtime/proofs/**`、`experiments/rigs/**/test_*.py`；
本轨按纪律只新增 `lean/analysis/`，包内自检（`check_isolation.py`）不在这三处。
gates 两趟、补笔、前缀三项全绿。

## 四、CI 接法说明

完整版见 `lean/analysis/README.md` §CI 接法；摘要：

```yaml
- run: |
    curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh -s -- -y --default-toolchain none
    echo "$HOME/.elan/bin" >> "$GITHUB_PATH"
- uses: actions/cache@v4
  with:
    path: |
      ~/.elan
      lean/analysis/.lake/packages
    key: lean-${{ hashFiles('lean/analysis/lean-toolchain', 'lean/analysis/lake-manifest.json') }}
- run: cd lean/analysis && lake exe cache get
- run: cd lean/analysis && lake build
- run: python3 lean/analysis/check_isolation.py
```

- **缓存策略**：两层都缓存——`~/.elan`（约 3 GB）＋`lean/analysis/.lake/packages`
  （mathlib 检出与 oleans，最大头）。`cache key` 必须含 `lake-manifest.json` 哈希；
  manifest 换 rev 而 key 不换＝拿旧产物假绿。
- **实测构建时间**（本机 macOS arm64）：冷启动约 50 分钟（克隆＋9044 文件 cache）；
  缓存命中 `cache get` 12 秒、`lake build` 4.3 秒（复跑 1.4 秒）。
- **失败回退**：①`cache get` 失败先重试，仍失败则退「按依赖子集编译＋CI 超时上限」，
  报黄不报绿；②git 拉取失败重试 `lake update`（增量续传）；③工具链失败即红，不静默降级；
  ④`lake build` 非零退出即红——**任何情况下不许把「没编过」报成绿**。

## 五、需人签处

1. **【红字】核心档工具链要不要跟 mathlib 升版**：本轨的解题法是「mathlib 钉在
   v4.35.0 那一版」，**核心档因此不用跟版**。若以后要把 mathlib 追到 v4.36/v4.37+，
   仓根 `lean-toolchain` 必须同版，按 `lean-gate.md` §四 要**全证书重跑**——
   这件事要人裁，本轨不动。
2. **裁定缺口**：`core/law/rulings/lean-gate.md` §五 仍写「不引 Mathlib」，
   与用户 2026-12-02 的两档口径尚未对齐。按纪律本轨未改 `core/`，需一笔裁定/修订
   把「分析档可引、只进 CI」写进法源，否则后人读法源仍会判本包违制。
3. **考题件口径**：close 的两红源于策略件只认 `runtime/`／`experiments/rigs/` 下的
   `test_*.py`。分析档的自检要不要接进 close（例如给 `lean/analysis/` 开一个
   `[close.exam_roots]` 前缀，命令形状 `python3 check_isolation.py`），需政策件裁定。
4. **AGENTS.md 重渲**：新增根目录 `lean/` 使 `guide --agents` 地图行变化，已随本轨
   重渲提交（生成物，非手改）；请复核。

## 六、坑（按踩坑顺序）

1. **`ℝ≥0` 不是随时可见**：不 `open scoped NNReal` 时它被解析成 `ℝ ≥ 0`（Prop），
   报一堆 `LE Type`／`OfNat Type 0` 的怪错。样板定理里已加 `open scoped ... NNReal`。
2. **`fun x => x / 2` 的 def 必须 `noncomputable`**（依赖 `Real.instDivInvMonoid`）。
3. **`rw [h, hK]` 会直接关闭目标**，后面再写 `exact le_rfl` 报 `No goals to be solved`。
4. **mathlib master 已不是 v4.35.0**：直接 `master` 浮动会逼核心档跟着升版；必须钉 commit。
5. **网络不稳**：本地代理下 git 出现过 `SSL_ERROR_SYSCALL`，`lake update` 首跑红；
   重试脚本（5 次、增量续传）第二次才全绿。CI 上同样要重试。
6. **`lake update` 会顺带构建 mathlib 的 `cache` 可执行文件并触发全量 cache get**，
   所以它耗时不只「解析依赖」；日志里看到 9044 文件下载属正常。
7. **AGENTS.md 是生成物**：新增根目录会让地图行过期，`close` 的补笔检查会红；
   必须重渲一笔随批提交。
8. **提交信息有固定模板**：`feat: <批号> <一句话>`（`core/law/merge-review-policy.toml`
   的 `pattern`）；带 scope 的 `feat(lean-p3): ...` 会被 close 的前缀检查判红。
9. 收口会往 `core/law/gate-ledger.ndjson` 追加行；本轨未提交该行（不合并、不做台账清位），
   留待合并方按 `merge_finish` 流程清位。

## 七、没做完 / 下一步

- **没做完**：真实 CI 配置未落（仓内无 `.github/`，本轨只给接法说明，未新增流水线文件）；
  mathlib 缓存只在 macOS 本机验证过，未在 CI runner 复现；P4 首证本身未开工。
- **下一步**：
  1. 人裁定 §五 的 1–3 项（核心档跟版策略、lean-gate §五 修订、考题件口径）；
  2. 在 CI 加工作流（照 README 片段），首次跑先验冷启动 50 分钟是否可接受，
     可考虑把 `~/.elan` 与 `.lake/packages` 预热成镜像级缓存；
  3. P4 首证直接 `import Analysis.Basic` 起步，新增模块继续只引具体 mathlib 模块；
  4. 合并方按 `merge_finish` 流程做台账清位时，把 `gate-ledger.ndjson` 的随跑行一并处理。
