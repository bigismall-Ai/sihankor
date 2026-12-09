# lean/analysis —— 分析档隔离包（可引 mathlib，只进 CI）

制度前提（用户 2026-12-02 同意）：语义分两档——
**核心档**零依赖秒级（`core/law/axioms/*.lean`，`lean AX-*.lean` 直接跑）；
**分析档**（本包）可引 mathlib，只进 CI，运行时零调用。

本包是完全隔离的一棵树：自己带 `lean-toolchain`、`lakefile.toml`、`lake-manifest.json`，
不碰仓根 `lean-toolchain`，也不让分析档两个落点之外的任何 `.lean` 引 mathlib。

**目录制（承 `core/law/rulings/lean-semantic-tier.md` §二③）**：分析档**证明源**住
`core/law/axioms/analysis/`（与核心档同法源树、分目录），本目录 `lean/analysis/`
只放构建基建，构建产物 `.lake/` 也落本目录。`lakefile.toml` 的 `srcDir` 指回法源侧。

## 目录

| 件 | 作用 |
|---|---|
| `lean-toolchain` | 包内工具链钉版：`leanprover/lean4:v4.35.0`（与仓根同版，也与所钉 mathlib commit 要求一致） |
| `lakefile.toml` | 包定义；mathlib 钉死 commit `1e75e9dd53d483fa01eff9ac7d4ea0472ce9d1fa`（2026-10-16），不用 `master` 浮动 |
| `lake-manifest.json` | `lake update` 产出的完整依赖锁（mathlib 及其传递依赖逐条钉 rev） |
| `check_isolation.py` | 隔离闸：分析档外禁 mathlib、档内禁 `sorry`/`admit`、档内禁 umbrella `import Mathlib` |

证明源（住法源侧 `core/law/axioms/analysis/`）：

| 件 | 作用 |
|---|---|
| `Basic.lean` | 最小可用模块＋样板定理（压缩映射唯一不动点，`ℝ` 上 `f x = x/2`） |
| `Convergence.lean` | 收敛率正核：`d (T^[n] x) x* ≤ λ^n · d x x*`、ε–N、`x/2` 实例与显式 N |

## 本地构建（单命令直跑）

```bash
cd lean/analysis
lake exe cache get     # 拉 mathlib 预编译产物（仅冷机首次需要；约 6.8 GB）
lake build             # 编本包（mathlib 产物命中缓存时只编本包 2 个模块）
```

前置：`elan` 在 PATH（`~/.elan/bin`）。工具链已由包内 `lean-toolchain` 指定为 v4.35.0。

**多工作树请先装配共享缓存**（7.2 GB 包目录全仓只留一份，新树构建约 20 秒、不联网）：

```bash
experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$PWD"
```

冷机首装、热机运行、缓存键与清理、CI 与 P6 进门方案详见 [`CI.md`](CI.md)。

## 隔离闸

```bash
python3 lean/analysis/check_isolation.py          # 从脚本位置自动找仓根
python3 lean/analysis/check_isolation.py --root . # 显式指定仓根
```

检查三条（分析档两个落点＝`lean/analysis/` 构建基建＋`core/law/axioms/analysis/` 证明源）：

1. 两个落点之外的**任何** `.lean` 不许 `import Mathlib` / `import Mathlib.X`；
2. 两个落点之内不许 `sorry` / `admit`；
3. 两个落点之内不许 umbrella `import Mathlib`（只许引具体模块）。

退出码：`0`＝绿，`1`＝有违例，`2`＝用法错/仓根不合。stdout 末行是单行 JSON。
注释（`/- -/` 可嵌套、`--`）先剥再匹配，注释里提到 `sorry`/`import Mathlib` 不误报。

## CI 接法

```yaml
# 关键步骤（命令单条直跑，禁管道吞退出码）
- run: |
    curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh -s -- -y --default-toolchain none
    echo "$HOME/.elan/bin" >> "$GITHUB_PATH"
- uses: actions/cache@v4
  with:
    path: |
      ~/.elan
      ~/.cache/sihankor/lean
    key: lean-${{ hashFiles('lean/analysis/lean-toolchain', 'lean/analysis/lake-manifest.json') }}
- run: experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$GITHUB_WORKSPACE"
- run: cd lean/analysis && lake exe cache get
- run: cd lean/analysis && lake build
- run: python3 lean/analysis/check_isolation.py
```

**缓存策略**：两层都要缓存——`~/.elan`（工具链，约 3 GB）与
共享包缓存（`$SIH_LEAN_CACHE`，缺省 `~/.cache/sihankor/lean`；mathlib 检出＋oleans，最大头）。
本地多工作树由 `experiments/rigs/mathlib_cache/setup_shared_cache.sh` 装配同一份缓存；
CI 上的完整接法、缓存键与清理见 [`CI.md`](CI.md)。
`lake exe cache get` 仍然照跑：它按内容哈希补齐缓存没覆盖的 olean，命中即秒回
（本机实测：全部命中时 12 秒，输出 `No files to download`）。
缓存 key 用 `lean-toolchain`＋`lake-manifest.json` 的哈希——**manifest 变了就必须换 key**，
否则会拿旧 rev 的产物冒充新 rev（假绿）。

**实测构建时间**（本机 macOS arm64，2026-12-02，钉版 mathlib `1e75e9d`）：

- 冷启动（无 `.lake/packages`）：`lake update` 克隆 mathlib 及全部传递依赖＋
  `cache get` 下载 9044 个文件（约 6.6 GB 解压后），合计约 **50 分钟**（下载约 1.5 MB/s）；
- 缓存命中：`lake exe cache get` 12 秒（`No files to download`）；
- `lake build`：首次 4.3 秒，复跑 1.4 秒（`Build completed successfully (1722 jobs)`）。
  1722 个 job 里真正编的只有本包 2 个模块，其余全部走 mathlib 预编译产物。
- 不跑 `cache get` 从零编 mathlib 是数小时级，CI 不可接受——所以缓存是硬要求。

**失败回退方案**：
1. `cache get` 失败（缓存服务不可达/哈希不命中）→ 先重试一次；仍失败则只编本包所依赖的
   mathlib 模块子集（`lake build Analysis` 会按依赖编，仍可能很慢），CI 上加超时上限并报黄不报绿；
2. git 拉取失败（网络抖动）→ 重试 `lake update`（增量续传，不重头克隆）；
3. 工具链下载失败 → 用 `~/.elan` 缓存；无缓存则 CI 红（不静默降级）；
4. 任何情况下**不许**把「没编过」报成绿：`lake build` 非零退出即红。

## 升级 mathlib

改两处且必须同版：`lakefile.toml` 的 `rev` 与包内 `lean-toolchain`
（新 commit 的 `lean-toolchain` 是什么就写什么），然后 `lake update` 重生成
`lake-manifest.json`，全量重跑本包与隔离闸。仓根 `lean-toolchain` 是否跟版，见
`REPORT-p3-mathlib-pkg.md` 的红字提醒（核心档要不要跟，需人裁）。
