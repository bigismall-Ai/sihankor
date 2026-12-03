# mathlib 共享包缓存装配器

`lean/analysis` 的 mathlib 预编译包（`.lake/packages`，7.2 GB）默认每个工作树一份；
新开一棵树就要重下约 6.8 GB／约 50 分钟。本目录的脚本把它换成**仓外单份共享缓存**的符号链接，
新工作树只留约 4 MB 本地产物，构建 20 秒内完成、不联网。

## 用法

```bash
# 幂等：已装配则 0.03 秒返回；缓存为空则自动找同胞工作树克隆，找不到才冷机联网首装
experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree /path/to/worktree

# 装配＋验收构建＋计时
experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree /path/to/worktree --verify

# 指定共享根（默认 $SIH_LEAN_CACHE 或 ~/.cache/sihankor/lean）
experiments/rigs/mathlib_cache/setup_shared_cache.sh --shared /data/sihankor-lean

# 指定种子（跳过自动探测）
experiments/rigs/mathlib_cache/setup_shared_cache.sh --seed-from /other/worktree/lean/analysis/.lake/packages
```

参数速查：`--worktree` 目标工作树根；`--shared` 共享缓存根；`--seed-from` 播种源；
`--verify` 装配后跑 `lake build` 并计时。退出码：0 装配好，1 环境/参数问题，2 仅 `--verify` 时构建失败。

## 三条速查

- **怎么跑**：`bash experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree /path/to/worktree`（必须用 bash；用 `sh` 调用会在开头直接报错退出，不会半跑）。
- **先预演**：加 `--dry-run`——只做预检并打印计划，不建目录、不建锁、不改名、不建链（跑完盘上零变化）。
- **失败怎么办**：脚本自动回滚（把改名的本地 `packages` 搬回原位、还原旧链接）并打印「恢复命令」；照抄那几条即可人工核对，修好原因后重跑本命令。

## 布局与键

```
$SIH_LEAN_CACHE/                       # 缺省 ~/.cache/sihankor/lean，仓外
  mathlib/
    <key>/packages/                    # 7.2 GB，全仓共用一份
  .mathlib-cache.lock/                 # 装配串行锁（用完自动删）
<worktree>/lean/analysis/.lake/
  packages -> $SIH_LEAN_CACHE/mathlib/<key>/packages
  build/                               # 本工作树本地，约 4 MB
```

`<key>`＝`lean-toolchain`＋`lake-manifest.json` 联合 sha256 前 16 位。升级 mathlib 换键，
旧键缓存保留可回滚；脚本换链接不删旧缓存。

## 幂等与安全

- 同键已链接：零动作。
- 目标树里有**本地真目录**且共享为空：直接 `mv` 收进共享（同卷瞬时），再补链接。
- 目标树里有**别来源的本地目录**：改名 `.lake/packages.local-<时间戳>` 留档，不销毁，再链接。
- 共享为空且无种子：走冷机首装（`lake update`＋`lake exe cache get`，联网，约 50 分钟），装完即收进共享。
- 并发：同一共享根用 `mkdir` 锁串行化装配；多工作树同时 `lake build` 只读共享缓存，安全。
  **不要**在两个工作树同时跑 `lake update`（会改依赖检出）。
- macOS 用 `cp -c`（APFS clonefile，20 秒、写时复制）；其他平台自动退回 `rsync -aH` 全拷。

## 清理

保留当前键＋至多 1 个旧键。删旧键前先查有没有工作树还链接它：

```bash
du -sh "$SIH_LEAN_CACHE"/mathlib/*
find /path/to/workspace -path '*/lean/analysis/.lake/packages' -type l \
  -exec readlink {} \; | grep '<旧key>'
rm -rf "$SIH_LEAN_CACHE/mathlib/<旧key>"
```

完整 CI 接法、失败重试与 P6 进门方案见 `lean/analysis/CI.md`；验收读数见 `ACCEPTANCE.md`。
