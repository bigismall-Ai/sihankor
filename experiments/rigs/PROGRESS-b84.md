# PROGRESS-b84（限流/待主编排）

批 84：原生意图管线按声明选路＋生产金标端到端（P-214）

## 已完成（离线工件）

- 选路入口：`runtime/bench/runner.py::resolve_plan`（显式单次运行声明 > 题目声明 >
  类别声明 > 任务类别缺省）；拒绝面 fail-closed（空串／未注册计划／非法映射一律拒）。
- 声明面：`runtime/bench/bank.py` 的 `[schema].plan_map` ＋ 索引行 `plan` 指针。
- CLI：`sih bench run --plan <名>`。
- 意图管线端口：`runtime/sihruntime/intentpipe/fill.py` 读 `SIH_INTENTPIPE_*`
  （跑批面从席卡 `providers.toml` 现读本局模型端口；老路 `SIH_BASE_URL` 未动）。
- 新考题：`runtime/tests/test_b84_intent_pre_runner.py`（18 题，全绿）。
- 报告：`experiments/rigs/out-b84.md`。

## 未完成（等主编排）

1. **真机金标端到端**：真 `intent.compiled` ＋ `intent-tree` ＋ 独立判卷齐、环境错误为零。
   （本轮无真模型额度／未上考场机；**不得用 mock 冒充真机**。）
2. **生产类别缺省切换**：未切；未过真机金标前不得切（`bank.toml` 的 `plan_map` 仍不存在）。
3. **补跑验收命令**：
   - ~~批23／批80–86 回归~~ → **已跑：Ran 168 tests, OK（零回红）**
   - `python3 py/gates.py`（**未跑，状态未知**；与 `137f44f` 基线红名单逐门同形；时钟精度红如实单列）
4. **补笔核对**：`python3 runtime/bin/sih handbook` ＋ `docs/HANDBOOK.md`；
   `core/law/cli-registry.toml` ＋ `python3 py/guide.py --json`（CLI 面新增 `--plan` 旗）。

## 边界遵守

未 push、未 sign、未合并；未碰考场机与 `bank.toml` 生产登记册；未碰 smoke8；
未改批86文件；未删旧负向考卷；`AGENTS.md` 零改动；未手改生成物。
