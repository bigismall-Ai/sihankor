# 共享缓存脚本旧路径改指分析档现址（lean-cache-script-repoint）

签发人：moc（用户 2026-12-13「后面都是你代签就好了」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 搬家把 Lean 分析档从旧位 `lean/analysis` 迁到 `core/formal/lean`（搬家表 path-map.csv:276-283：`lean-toolchain` 与 `lean/analysis/{lakefile.toml,lake-manifest.json,lean-toolchain,README.md,CI.md,check_isolation.py}` 逐条迁定）。共享缓存装配器 `experiments/rigs/mathlib_cache/setup_shared_cache.sh` 第 70 行仍写死旧位，脚本自身预检即报「不是分析档工作树」，分析档的 mathlib 依赖无从装配。
- 后果落在证书检查：本机离线 mathlib 缓存现成（`~/.cache/sihankor/lean/mathlib/6fbccd97db20586f/packages`，mathlib build 8656 个 olean），但脚本不认现分析档 → 依赖装配不到 → 两张分析档公式级证书 CONV-07／CONV-01 记 `env_missing`，46 张跑不到全数。
- 工具链口径：证书检查取分析档自己钉的版本（`core/formal/lean/lean-toolchain`＝`leanprover/lean4:v4.35.0`），而不是 PATH 最前面的别的档。

## 二、改前改后与证书检查前后读数

- 改前：`PKG_ROOT="$WORKTREE/lean/analysis"`。克隆检出基 2d4dbd5b 跑 `--dry-run`（隔离 HOME）原句：`setup-shared-cache: 不是分析档工作树（缺 …/clone/lean/analysis/lake-manifest.json）`（退出 1）。
- 改后：删去旧位字面，改经键 `formal_lean_workspace` 取现址——先认同键 env `SIH_FORMAL_LEAN_WORKSPACE`，否则直读键表 `core/paths.toml` 该键的 `current`，相对值按工作树根拼全；取不到即失败关闭。先例：硬编码拦截器自身即直读键表、按键取位（`hardcoding-guard` 头注「键表直读 core/paths.toml（主干可跑口径）」），本件照此，不写搬家前位置串。
- 改后 `--dry-run`（克隆检出 176e0f2e）：`预检通过（键 6fbccd97db20586f）`，计划仅一条「建符号链接 <clone>/core/formal/lean/.lake/packages → 共享缓存 packages」，`dry-run: 只预演，未改动任何文件`，退出 0——脚本已认出现分析档工作树。
- 证书检查改前（2d4dbd5b，v4.35.0，未装 mathlib）：`证书 46 张（公理 8＋公式级 38），44 绿；红因：证明失败 0／环境缺件 2／未跑 0`，缺件＝CONV-07、CONV-01。
- 缓存装配与构建（176e0f2e，v4.35.0）：按脚本头注正式路子装配；实测只写两处——产品目录内的共享根锁与克隆内的 `.lake/packages` 链，不改 `~/.cache`。`lake build`＝`Build completed successfully (1723 jobs)`（退出 0）。
- 证书检查改后（176e0f2e，v4.35.0，已装 mathlib）：`证书 46 张（公理 8＋公式级 38），46 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0`；设备末行 `status: ok`、`failed: []`、`env_missing: []`，退出 0。

## 三、同类排查清单（该改未改的、不该改的）

- 排法：以搬家表 old_path 为对照，在 git 跟踪的非 Python 件（`*.sh`／`*.toml`／`*.yml`／`*.yaml`／`Makefile`／`lakefile*`／`*.lean`／`*.json`，不含 `records/**`、`generated/**`）按路径 token 边界匹配（避免把新位 `engine/runtime/...` 里的旧位子串误报）。范围 734 件，原始命中 866 处／173 件；逐处判读后仅 4 处属活取位（含本单点名 1 处）。
- 该改未改（同件或别件活取位，本单只点名第 70 行，余列 ZCode）：①同件 143 行 `cand="$wt/lean/analysis/.lake/packages"`（自动找同胞种子，活取位，搬家表 path-map.csv:281-283）；②`experiments/rigs/l1-minigen/check_baseline.sh:24,31` `python3 py/lean_sketch.py`（活命令用旧位）；③`engine/runtime/config/tasks.toml:92` `render_cmds = ["python3 py/guide.py --agents", "python3 runtime/bin/sih handbook"]`（验收前机械执行，旧位盘上已不存在）；④`engine/runtime/config/infra.toml:17,18,31` 的 `contract`／`code`／`watch` 仍写 `runtime/sihruntime/blobstore.py`、`runtime/tests/test_ctx_batch66_blobinfra.py`（人查登记值，非执行位，陈旧）。
- 不该改（各一句理由）：`core/paths.toml` 200 处＝键表自身的 `current`／`legacy_name`／`evidence` 登记，改它即动判据面；`core/law` 与 `core/mathematical-model` 的 `note`／`reason`／`evidence` 及公理 `.lean` 注释＝出处与注释记述（历史说明旧名，属不该改）；`tests/fixtures/witness`、设备卡「K-P2 迁移未做」＝说明旧名事实；`docs` 扫描 json、实验记录、h1 baseline＝历史／生成留档；`state/evolution/watch-*.json` 10 处＝运行态缓存旧键（不匹配即自然失效）；脚本 4／207／320 行＝注释与提示串，不取位；`gate-checks.sh:8`、`tools/ledger_writer.sh:5-8,49`＝注释示例。

## 四、如实记

- 起草出自本单（R40-W7-lean 收尾小批三），ZCode 签前逐条复核。银标口径：读数与起草者一致，非与用户逐条核过。
- 出处逐条：搬家对应见 `experiments/rigs/redesign-2026-12-05/rehearsal-p4-r9/r10/path-map-final.csv:276-283`；键位与取法见 `core/paths.toml` 键 `formal_lean_workspace`（补登注记「法源证书检查命令 … 据此取位，不再写死位置」）；先例见 `toolkit/devices/hardcoding-guard/src/hardcoding_guard.py` 头注与 `KEY_TABLE_PARTS`；改前改后证书读数与本机缓存键为本批设备实跑。置信度：文件事实与读数字面复核，高；同类排查的「活取位」判定按消费面读码核对，中高（逐条已列）。
- 签发：ZCode 代签（`ruling sign`），随本批提交入册。
- 后续（R40-W7-lean2，2026-12-14）：第三节所列余下四处活取位，①②④已改指现位并真跑验证（见 `core/law/rulings/nonpython-oldpath-repoint.md`）；③`engine/runtime/config/tasks.toml` 那两行因该件是资产 A4（签核包整件绑文件指纹），须重产重签后再落，另批办理。

来源：本单（ZCode 发 R40-W7-lean 收尾小批三）起草，设备实跑读数对表。
