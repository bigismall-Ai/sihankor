# 共享 mathlib 缓存验收记录（P6-A）

日期：2026-12-02　机器：macOS arm64（Darwin 24.6.0）　工具链：`leanprover/lean4:v4.35.0`
mathlib：`1e75e9dd53d483fa01eff9ac7d4ea0472ce9d1fa`　缓存键：`6fbccd97db20586f`

## 一、结论

在**全新 git 工作树**（无 `.lake`，detached 于 `feat/p6a-mathlib-ci`）上：

| 步骤 | 读数 |
|---|---|
| 装配共享缓存（幂等脚本） | 0.03 秒（键已在共享根，直接链接） |
| `cd lean/analysis && lake build`（首次） | **18.07 秒**，退出 0，`Build completed successfully (1722 jobs)` |
| 同一树复跑 `lake build` | **1.41 秒**（全 replay） |
| 网络调用 | **0 次**（假 `curl`/`wget`/`ssh`/`scp` 全程未被调用） |
| 本工作树 `.lake` 落盘 | **4.1 MB**（另有共享缓存 7.2 GB，全仓一份） |

对照旧行为：每棵新树冷装约 50 分钟、下载约 6.8 GB。**结论：新工作树冷启动 18.1 秒，不联网。**

## 二、环境与落位

```
工作树   /Users/moc/workspaces/SiAgent/sihankor-wt-p6a-acceptance（临时，验完移除）
分支     feat/p6a-mathlib-ci（detached，HEAD 10126f2）
共享根   /Users/moc/.cache/sihankor/lean
共享包   /Users/moc/.cache/sihankor/lean/mathlib/6fbccd97db20586f/packages（7.2G）
链接     <worktree>/lean/analysis/.lake/packages -> 共享包
```

工作树里原本没有 `.lake`：

```
$ ls -d .../sihankor-wt-p6a-acceptance/lean/analysis/.lake
ls: ...: No such file or directory
```

## 三、装配（原样）

```
$ experiments/rigs/mathlib_cache/setup_shared_cache.sh \
    --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p6a-acceptance
shared-cache: 装配完成（键 6fbccd97db20586f）
  worktree : /Users/moc/workspaces/SiAgent/sihankor-wt-p6a-acceptance
  shared   : /Users/moc/.cache/sihankor/lean/mathlib/6fbccd97db20586f/packages
  link     : .../lean/analysis/.lake/packages -> /Users/moc/.cache/sihankor/lean/mathlib/6fbccd97db20586f/packages
7.2G	/Users/moc/.cache/sihankor/lean/mathlib/6fbccd97db20586f/packages
SETUP_EXIT=0
```

复跑同命令（幂等）：

```
$ time experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree .../sihankor-wt-p6a-acceptance
shared-cache: 已装配（键 6fbccd97db20586f）→ .../mathlib/6fbccd97db20586f/packages
0.03s total
```

## 四、构建与网络封锁（原样）

网络封锁：`PATH` 最前放假 `curl`/`wget`/`ssh`/`scp`（调用即记日志并退出 127），
真 `git` 包一层只记参数。构建命令仍是单命令直跑：

```
$ cd .../sihankor-wt-p6a-acceptance/lean/analysis
$ time env PATH="$SHIM:$HOME/.elan/bin:$PATH" lake build
...
Build completed successfully (1722 jobs).
real 18.07
user 3.23
sys 4.37
BUILD_EXIT=0
```

日志里的 `git` 调用（全部本地，无 fetch/clone/ls-remote）：

```
GIT-CALL: remote get-url origin
GIT-CALL: rev-parse --verify --end-of-options HEAD
GIT-CALL: diff --exit-code HEAD
（×9 个包，各三条同形）
```

网络封锁命中数：

```
$ grep -c "NET-SHIM-BLOCKED" "$SHIM/calls.log"
0
```

复跑（同一工作树，热态）：

```
$ time env PATH="$HOME/.elan/bin:$PATH" lake build
Build completed successfully (1722 jobs).
real 1.41
```

完整构建日志随本件存 `acceptance-build.log`
（sha256 `fb31fd56cb385a8d56d7f13e7d1e5f4d1d9acf2674583e4aec0fd92e193b8bbf`）。

## 五、共享播种（第一次怎么来的）

本机已有两棵装好的工作树（`p3-mathlib-pkg`、`integration`）。装配器首次在空共享根上
自动找同胞工作树作种子，用 APFS clonefile 播种：

```
shared-cache: 从种子克隆（克隆后零拷贝、写时复制）← .../sihankor-wt-integration/lean/analysis/.lake/packages
（7.2G，22 秒）
```

因此「全新工作树」验的是**共享缓存已热**的路径；「共享根为空」的路径由播种日志与
冷机代码路径（`lake update`＋`lake exe cache get`，约 50 分钟）覆盖，未在本次重复烧 50 分钟。

## 六、边界与诚实口径

- 本机 macOS 用 `cp -c` 克隆（写时复制，22 秒）；Linux 上脚本退回 `rsync -aH` 全拷，功能等价、首次较慢。
- 构建的 1722 个 job 里真正被 Lean 编译的只有本包 `Basic`、`Convergence` 两个模块；
  mathlib 本体走官方预编译 olean，**没有从源码编 mathlib**（这是分析档设计口径）。
- 首次构建 18.1 秒略高于旧报告 4.3 秒，原因是本机缓存从另一工作树克隆后首次 replay
  1722 job 的元数据开销；仍在 30 秒验收线内，复跑 1.4 秒。
- 临时验收工作树验完即移除，不留在工作区清单里。
