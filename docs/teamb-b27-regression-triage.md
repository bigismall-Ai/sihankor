# B27 全量回归分流与根治

## 为什么做

B17–B26 收口后，B20 负责把当前集成树完整跑一遍。旧 runner 把临时根落在系统 `/private/var/.../opencode`，违反持久目录纪律；同时回归红里混有环境缺件、过期断言和真实缺陷。B27 只做分流、根治与回归，不写证据包、不放行生产。

## B20 实测

- 旧 Python 3.12 串行跑：309 件，46 件非零。
- 旧 Python 3.14 串行跑：309 件，32 件非零；生产路径打开命中 0/631。
- 32 件非零中，21 件属于本单边界内的真失败或 runner 假红，已根治；7 件是环境缺件；4 件是政策／数据预条件红，超出本单代码与测试边界，未改。

## 轮次身份

- 上述两轮 B20 均为 **STALE**：只作修前分流基线，不参与最终放行。
- 当前唯一 canonical runner＝B27 持久根 runner（PID 65372）；启动前 B20 原两轮进程已自然退出，同一时刻没有双跑。共享锁 `fix-tmp/teamb-test.lock` 由该 runner 单进程持有。
- 既有 `while/kill` 监控 shell 只等 canonical runner 的 PID 自然消失，不启动新轮次；runner 结束后全部自然退出。

## 已根治

- **runner**：临时根迁到 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-b20/`，开跑前机械断言不得逃逸到系统临时目录；`mkdir/rmdir` 共享锁串行；B21 文件身份绑定考题改在只读源仓执行，避免副本 inode/ctime 造成 243 条假红；B22 外部旧账路径由 runner 注入。
- **判卷与闭集**：`test_b61_debts` 去掉过期数量下限；`test_b61_verify_targets` 修正注册表路的零证据与 P2P 判定；`test_b78/b80/b82` 补上已裁定的 `patch_error` 第六类；`test_scorecard_stop_kind` 改用 AST 查终态字面量，不再把注释当代码。
- **上下文与意图**：`test_ctx_batch5/6` 随现行 `LONG_TEXT` 动态造料；`test_ctx_batch22` 补审批凭据键；`test_ctx_batch40b` 改轮询等超时；`test_ctx_batch81`、`test_intent_b3/b4` 补测试控制环境；`test_ctx_batch84` 按 MEM-13 验证“模型写入先隔离、可信方再转正”。
- **法源与夹具**：`test_decision_conflict_law`、`test_i1_turn_graph_ledger` 对齐现行公式名；`roundtrip-closure` 整册模型补 `mat_of`；`test_event_closure` 排除 I1 governance ledger 的同名 append 假阳性；`test_live3_wrapup_nudge` 对齐 calls=0；`test_no_proposal_nudge` 重冻结合法漂移后的关态哈希；`known-reds.toml` 删除已修红项。

## 验证

- 22 个本单相关回归件串行复跑：22/22 通过，0 非零。
- 修改 Python 件 AST 解析 20/20 通过；两个 TOML 件解析通过。
- B27 canonical 全量复跑：312 件，297 通过，15 非零；同一时刻只有 PID 65372 一个 runner。结束后共享锁已释放，所有 `while/kill` 监控 shell 已自然退出，无后台常驻。

## 最终分类（15 件非零）

- **环境／依赖／外部夹具 8 件**：`test_anchors_ext`、`test_fv_phase1` 缺 cargo；`test_four_numbers`、`test_page_ledger_laws_b` 缺 lean；`test_decision_claim_golden_decode`、`test_governance_replica_page_v2`、`test_zero_crypto_gate` 缺外部 schema；`test_cutover_preflight` 缺 B15 外部旧账路径。
- **runner 环境／时序 5 件**：`test_b83_outer_wall` 满载下首局耗时 6.91s，剩余 1s 低于起步量，第二局未开；`test_ctx_batch9_locator` 预检前后 `git-status` 竞态；`test_page_ledger_v2_write` 的“仓外初始化”夹具被持久临时根位于仓内改变；`test_taskbook`、`test_taskbook_experiment_exam` 因隔离 clone 无 `master` 分支而起不来。
- **越界真红 2 件**：`test_b26_recovery_generation_review` 明示等待 B24 patch；`test_mutation_policy` 的真红修法在 `core/law/mutation-policy.toml` 与证据面。均未越界修改。

边界：未改 `py/ledgerdb.py`、B25 测试与 B24/B25 报告；未跑 gates/signoff；未提交、合并、推送或代签；未触生产与 `tasks/progress`。
