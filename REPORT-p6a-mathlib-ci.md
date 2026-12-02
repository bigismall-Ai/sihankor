# REPORT-p6a-mathlib-ci — mathlib 包共享与 CI（P6-A）

- 工作树：`/Users/moc/workspaces/SiAgent/sihankor-wt-p6a-mathlibci`
- 分支：`feat/p6a-mathlib-ci`　基底：`integ/p0-p6`　租约：`ls-0c5e9d0d26faeb27`
- 日期：2026-12-02　席位：D 席（opencode / DeepSeek）
- 落点：只新增/改 `lean/analysis/`、`experiments/rigs/mathlib_cache/`、本报告＋AGENTS 生成物
- 未改：`py/`、`core/`、`generated/`、仓根 `lean-toolchain`

## 〇、一句话结论

**7.2 GB 的 mathlib 包缓存改成仓外单份共享：全新工作树装配 0.03 秒、`lake build` 18.1 秒、零网络调用；本工作树只落 4.1 MB。** 冷机首装仍约 50 分钟，但全仓只烧一次。CI 接法、清理策略、P6 进门方案（挂证书门、缺缓存降黄、跳过一次记一笔欠账）已写成可直接照做的文档。

## 一、这事为什么开始（前因后果）

2026-12-02 用户裁定 Lean 语义分两档：核心档零依赖秒级，分析档可引 mathlib、只进 CI。
P3 把分析档隔离包（`lean/analysis/`）建起来，P4 落了首证。但实测发现一个会拖死流水线的坑：

- mathlib 的 7.2 GB 预编译包住在**每个工作树的** `lean/analysis/.lake/packages`，**不共享**；
- 每开一棵新工作树，就要重新克隆依赖＋下载 9044 个缓存文件，约 **50 分钟、6.8 GB**；
- 合并到集成场时还会再去 GitHub 重下，断网就失败一次 50 分钟。

本轨就是把这个「每树一份」改成「全仓一份」，并把 CI 与进门口径写清楚。

## 二、做了什么（三件）

### 1) 共享包目录（已落地并验收）

- 共享根：`$SIH_LEAN_CACHE`，缺省 `~/.cache/sihankor/lean`（**仓外**）。
- 单版本目录：`<共享根>/mathlib/<key>/packages`，`<key>`＝`lean-toolchain`＋`lake-manifest.json`
  联合 sha256 前 16 位；manifest 换 rev 自动换键，旧键保留可回滚。
- 工作树侧：`lean/analysis/.lake/packages` 换成指向共享目录的符号链接；`.lake/build` 仍本地。
- 装配脚本：`experiments/rigs/mathlib_cache/setup_shared_cache.sh`（幂等、加锁、自动找种子、
  无种子才冷装；macOS 用 `cp -c` 写时复制，其他平台退回 `rsync -aH`）。
- 考题：`experiments/rigs/mathlib_cache/test_shared_cache.py` 三题（链接＋种子、幂等＋换键、
  收养本地目录），不联网、0.2 秒，随 close 的 discover 实跑绿。
- `.lake/` 已被 `lean/analysis/.gitignore` 忽略，7.2 GB 包目录不会入 git（`git check-ignore` 实测命中）。

### 2) CI 接法（文档）

`lean/analysis/CI.md`（README 同步指向）写清：

- 冷机首次：`lake update`＋`lake exe cache get`，下载量约 6.8 GB／9044 文件，约 50 分钟；
  git 失败重试 3 次增量续传、cache get 失败重试 1 次、工具链失败即红、`lake build` 非零即红；
- 热机：新树跑装配脚本后 `lake build`，约 20 秒、不联网；
- 缓存位置、键、两层 CI 缓存（`~/.elan`＋共享根）、保留当前＋1 旧键的清理策略与查引用命令；
- 「不联网」的可复跑验证法（假 curl/wget/ssh ＋ 真 git 记参数）。

### 3) 分析档进门方案（只写方案，未接线）

`lean/analysis/CI.md` §四，给 P6 收口可直接照做：

- **挂证书门**（`py/certificates.py`），不新增第 29 道门——它已有 `env_missing` vs `check_failed`
  的红因分离，缓存缺失天然归「环境缺件＝黄」。
- **降黄不报绿**：`analysis_build` 三态 `built/skipped/failed`；`skipped` 时 JSON 不许写 `ok`，
  带 `yellow` 字段；`py/gates.py`（P6 改）把该门显示成 `[WARN]` 而非 `[PASS]`，退出码不变。
- **跳过一次记一笔欠账**：`core/law/analysis-build-debt.ndjson` 只追加，
  `skip/fail/built` 三型；欠账笔数与年龄现算，stdout 挂黄行，完整账可查。
- 判据顺序 fail-closed：工具链→缓存键→`Mathlib.olean` 哨兵与 mathlib git HEAD→才真跑；
  超时/缺件只降黄，真编不过必红。
- P6 验收清单六条（含「移走缓存仍退出 0 且黄」「必错证明必红」负例）。

## 三、验收读数（真实，原样）

### 3.1 全新工作树（临时 detached worktree，验完已移除）

```
$ git worktree add --detach .../sihankor-wt-p6a-acceptance feat/p6a-mathlib-ci
$ ls -d .../sihankor-wt-p6a-acceptance/lean/analysis/.lake
ls: No such file or directory                      # 确认全新、无缓存

$ experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree .../sihankor-wt-p6a-acceptance
shared-cache: 装配完成（键 6fbccd97db20586f）
  link: .../lean/analysis/.lake/packages -> ~/.cache/sihankor/lean/mathlib/6fbccd97db20586f/packages
SETUP_EXIT=0                                        # 0.03 秒（幂等复跑同读数）

$ cd .../sihankor-wt-p6a-acceptance/lean/analysis
$ time env PATH="$SHIM:$HOME/.elan/bin:$PATH" lake build
Build completed successfully (1722 jobs).
real 18.07
BUILD_EXIT=0

$ time env PATH="$HOME/.elan/bin:$PATH" lake build   # 同树复跑
real 1.41
```

- 网络封锁：假 `curl`/`wget`/`ssh`/`scp` 全程**零命中**；真 `git` 只被调用
  `remote get-url origin`、`rev-parse --verify HEAD`、`diff --exit-code HEAD`（全本地）。
- 本工作树 `.lake` 仅 **4.1 MB**；共享缓存 **7.2 GB** 全仓一份。
- 完整日志与哈希：`experiments/rigs/mathlib_cache/ACCEPTANCE.md`
  与 `acceptance-build.log`（sha256 `fb31fd56…bbf`）。

### 3.2 隔离闸（未受本批影响）

```
$ python3 lean/analysis/check_isolation.py
[analysis-isolation] checked: 包外 20 件 / 包内 2 件；违例 0
GATE_EXIT=0
```

## 四、提交

```
10126f2 feat: P6-A mathlib 缓存共享装配器——仓外单份包缓存按 manifest 键共享（幂等）
188ef89 docs: P6-A 分析档 CI 与共享缓存接法——冷机/热机/清理/P6 进门方案
7e2665c test: P6-A 共享缓存验收记录——全新工作树 18.1 秒、零网络、本树 4.1MB
8a64092 docs: P6-A 完工报告——共享缓存 18.1 秒零网络、CI 与进门方案
4749a1f test: P6-A 共享缓存装配器考题——链接/幂等/换键/收养本地目录
8893102 docs: 补笔——P6-A 报告入根后 AGENTS 重渲
```

## 五、收口（close，原样）

命令：

```
env PYTHONPATH=py python3 py/taskbook.py close \
  --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p6a-mathlibci \
  --branch feat/p6a-mathlib-ci --base integ/p0-p6
```

结果（`CLOSE_EXIT=0`，5/5 全绿）：

```
收口闸 close：...（分支 feat/p6a-mathlib-ci／基线 integ/p0-p6）
基线红名单来源：台账最近一行（commit=8a64092d）（3 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——6 笔提交；考题件：experiments/rigs/mathlib_cache/test_shared_cache.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_shared_cache:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "ok", ... "failed": 0}
CLOSE_EXIT=0
```

说明：基线红名单 3 道（自报／聊天口／执法登记）来自首趟 close 时 AGENTS 未补笔的脏树；
补笔提交后第二趟只剩 2 道（聊天口、执法登记），**不劣于基线、无新增红**。
close 会往 `core/law/gate-ledger.ndjson` 追加跑门行；按纪律本轨未提交该行（不合并、不做台账清位），
留待合并方按 `merge_finish` 流程处理。

## 六、边界与诚实口径

- **冷机首装仍是约 50 分钟**：共享只消除「每树重下」，不消除「全仓第一次下载」。首次需联网，
  已在本机 P3 轨实测过同一路径；本批没有为了验收再烧一次 50 分钟。
- 「全新工作树 18.1 秒」的前提是共享缓存已热（同键已由既有工作树播种）；这正是多工作树场景。
  共享根为空时脚本自动冷装，耗时按 §一。
- 18.1 秒高于旧报告 4.3 秒，是首次 replay 1722 个 job 的元数据开销；仍在 30 秒验收线内，复跑 1.4 秒。
- Linux 上 `cp -c` 不可用，脚本退回 `rsync -aH` 全拷；功能等价，首次播种较慢。
- **未改** `py/gates.py`、`py/certificates.py`：进门方案是文档，代码归 P6 统一改。
- 未新增 `.github/` 工作流；CI 冷启动 50 分钟的真实 runner 读数待首次跑出。

## 七、下一步

1. P6 收口按 `lean/analysis/CI.md` §四落代码：证书门三态＋`yellow` 通道＋欠账 ndjson＋六条验收。
2. 若要真上 CI，按 §五 YAML 建首个工作流，先记录冷启动真实耗时，再决定是否做镜像级预热。
3. 升级 mathlib 时只改 `lakefile.toml` 的 rev＋包内 `lean-toolchain`，脚本自动换键；
   旧键缓存保留一版供回滚，第二版确认无用后再清。
