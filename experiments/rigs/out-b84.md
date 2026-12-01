# 批 84 完工报告：原生意图管线按声明选路＋生产金标端到端（P-214）

- 分支：`law/intent-pre`｜基线：`137f44f`（＝master，批86 HEAD）
- 解释器：`/Users/moc/.pyenv/versions/3.14.4/bin/python3`（宿主闸未挡，未走 uv 绕行）
- 本件是**离线工件**报告；真机金标端到端未做（见 §六 遗留）

## ① 先红后绿摘录

新件 `runtime/tests/test_b84_intent_pre_runner.py`（**18 题**）。

先红（施工前基线）：新件不存在；选路入口不存在（`runner.resolve_plan` 无此函数）；
`bank.schema` 无 `plan_map`；`Question` 无 `plan` 字段；意图管线只认老路口径
（`SIH_BASE_URL`），跑批面**没有**把本局模型端口交给意图管线的通路。

施工中红→绿实录（同一批命令，逐步收敛）：

```
第一轮：Ran 18 tests → FAILED (errors=4)   ← 四处 AGT-17（旧 str 任务不在白名单）
第二轮：Ran 18 tests → FAILED (errors=4)   ← 换白名单文本后仍红：会话对象无 .get
第三轮：Ran 18 tests → FAILED (errors=1)   ← E2E 走到 commit 步（git_tree KeyError）→ 限步数
第四轮：Ran 18 tests → OK (18 tests, 1.975s)
```

最终读数：

```
env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest test_b84_intent_pre_runner
Ran 18 tests in 1.975s
OK
```

## ② 选路优先级与改动清单

**优先级（一条链，四档，照工单）**：

1. 显式单次运行声明 —— CLI `sih bench run --plan <名>`（`default=None`＝没声明）
2. 题目声明 —— 册子索引行的 `plan` 指针（`[[question]] plan = "..."`）
3. 类别声明 —— 册子 `[schema].plan_map`（`类别 = "计划名"`）
4. 任务类别缺省 —— `agents/tasks.toml` 的 `plan` 字段（**现行行为，一个字节未动**）

第 4 档返回「不覆盖」＝空串，引擎照旧从任务类别取缺省计划；第 1–3 档解析出计划名。

**改动清单**：

| 件 | 改什么 |
|---|---|
| `runtime/bench/runner.py` | 新增 `plan_map`／`question_plan`／`plan_registry`／`resolve_plan`／`_registered_plan`／`plan_uses_intent`／`intentpipe_env`；`run_dry`／`_run_real_inner`／`run_real_iterative`／`run_real_freeze_split` 收 `plan` 形参并透传；`eng.create(..., plan_id=...)`；回执增 `plan`／`plan_source` 两键 |
| `runtime/bench/bank.py` | `[schema].plan_map` 可选段（装载即验：值空串拒载、类别不在闭集拒载点名）；索引行 `plan` 指针（非空字符串否则拒载）；`Question.plan` 字段 |
| `runtime/bench/cli.py` | `sih bench run --plan`（缺省 `None`＝没声明）；两档跑批面透传 |
| `runtime/sihruntime/intentpipe/fill.py` | `provider_from_env()` 增读 `SIH_INTENTPIPE_BASE_URL`／`_API_KEY`／`_MODEL`；**老路口径 `SIH_BASE_URL` 一个字节未动**（专属变量缺省时回落老路） |
| `runtime/tests/test_b84_intent_pre_runner.py` | 新件 18 题 |

**不碰的**：生产 `bank.toml`（`plan_map` 不加、全量类别缺省不动）、远端 679 题登记册、
批86 文件、`AGENTS.md`、生成物。

**拒绝面（失败关闭）**：显式声明空串→拒跑；声明指向未注册计划→拒跑（引擎册**双查**：
跑批册不在册即拒，引擎册不在册即拒）；类别声明值空串→**拒载**；类别不在类别闭集→**拒载**。
**任何一条都不静默回退到 `fix_bug_pre`**（回退会让「声明了 intent_pre 却跑了旧路」看不见）。

## ③ 生产工件（session/turn/payload_ref/pipeline_sha）

E2E 用**真 Engine＋可回放端口**（本地假 OpenAI 兼容端点，127.0.0.1:0）走完整
`intent_pre`（原生 `intentpipe` 本地管线：出卡→填卡→三闸→挂枝→折叠，**不是第二套拆解器**）：

- `session.opened.plan` = `intent_pre`（开档即记账）
- 账上 `intent.compiled`：`pipeline_sha` 非空、`tokens > 0`、`nodes > 0`
- 账上 `external.requested` ＋ `external.called`（tokens > 0）
- 真实生产请求体（写手那一轮）**含 `intent-tree:` 小节**（`payload_ref`＝渲染体）
- 失败臂（上游缺席）：`intent.degraded`（带 reason）＋ `task.failed`；**无** `intent.compiled`；
  请求体**不含** `intent-tree:`；计划仍是 `intent_pre`（没降级成旧路）

**端口适配口径**：意图管线的端口＝**本局那个模型端口**（现读席卡
`agents/providers.toml`：地址／模型／钥匙名）——同一地址、同一模型、同一把钥匙；
**不把席卡别名（`local-qwen` 这类）当 provider 名**（别名不是 `make_provider` 的键）。

## ④ 验收照抄与红名单

```
env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest -v test_b84_intent_pre_runner
→ Ran 18 tests, OK

env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest -v \
    test_bench_batch23_transport_r1r6.SwitchFlipTest test_b80_mirror_directives \
    test_b81_probe_channel test_b82_directive_persistence test_b83_outer_wall \
    test_b86_starve_admission
→ Ran 168 tests in 62.538s — OK（批23断点／批80–86 零回红）

python3 py/gates.py
→ **本轮未跑（时间预算耗尽；未跑≠绿）**
```

**红名单**：本轮**没有**新增红——新件 18 题全绿；批23／批80–86 回归 168 题全绿。
仍未跑：`python3 py/gates.py`（**状态未知，未跑≠绿**）——须由主编排补跑并与 `137f44f`
基线红名单逐门同形比对（已知时钟精度红只能如实单列）。

## ⑤ 偏差如实

1. **实现落点自选**：通用计划解析入口落在 `runtime/bench/runner.py`（`resolve_plan`），
   声明面在**题库册**（`[schema].plan_map` ＋ 索引行 `plan`），不是落在 `tasks.toml`
   ——工单说的是「题目/类别声明」，题库册是题面/类别声明的自然所在；`tasks.toml`
   的任务类别↔计划接缝**一字未动**（缺省零变化的保证）。
2. **计划注册的判据用「只读投影」**：`plan_registry()` 直接读 `agents/plan.toml` 的
   `[plan.*]` 名字（轻量）；真校验仍归引擎装载面（`load_plan` 失败即拒载），引擎册
   再做一次双查。不另造第二套计划册。
3. **意图管线端口走**新环境变量族（`SIH_INTENTPIPE_*`）而不是复用 `SIH_BASE_URL`——
   理由：老路口径是引擎主模型的既有语义（`SIH_BASE_URL` 直指），动它会波及老路字节面。
4. **失败臂的「空树」**：设备侧已有 fail-closed（空树抛 `DeviceError`），本批**未改设备**，
   只用考题钉住「不交空树／不降级」。
5. **考题文本用了夹具白名单里的旧 str 任务文本**（AGT-17 旧式 str 任务过渡豁免面，
   `runtime/tests/_control_env.py` 扫测试件字面量自动登记）——不是新开豁免。
6. **真机金标端到端没做**（见 §六）——本轮只完成离线工件。

## ⑥ 遗留

1. **真机金标端到端**（真 `intent.compiled` ＋ `intent-tree` ＋ 独立判卷齐，环境错误为零）
   ——待主编排在考场机亲跑；`PROGRESS-b84.md` 记着这件事。
2. **生产类别缺省切换**——未切（`bank.toml` 的 `plan_map` 仍不存在，全量类别仍走现行缺省）。
   未过真机金标前不得切。
3. **smoke 扩样**——smoke8 在并行在途，本批不碰。
4. **补跑两条未跑的验收命令**（批23／批80–86 回归＋`py/gates.py`），与 `137f44f` 基线
   红名单逐门同形比对。
5. `sih handbook`／`docs/HANDBOOK.md` 与 `core/law/cli-registry.toml`／`py/guide.py --json`
   的补笔核对：CLI 面新增 `--plan` 旗（`sih bench run`）——**补笔核对本轮未跑**，
   须由主编排/补笔批核（本批未改注册表，也未手改生成物）。
