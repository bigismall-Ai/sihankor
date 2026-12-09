# 批⑳丁 完工报告：判卷证据深度升级（按节点提取失败块 ＋ not_found 带输出尾部）

日期：2026-11-21　｜　施工面：`bench/judge.py`（官方命令路的证据捕获）＋
`tests/test_judge_evidence_depth.py`
（**没动** runner／engine／cli／context／convert——下游零改动，见 §三）

## 〇、病根（一句话）

管道全通（bench 判回 → `retry_evidence.json` → 下一局 verify-result 段 inline 在场），
但**证据内容浅**：失败行只有 `-rA` **摘要行**（异常尾巴是 pytest 自己截的），**真正的
traceback 块就在判卷输出里**（`output` 全文在场）却没被按节点提取；`not_found` 行更是
**零现场**（只有一句「没有结果行」）——收集崩的 ImportError 就在 output 尾部，工人拿到
也不知道往哪查。

真容（2026-11-21 四题复跑第二轮实锤）：

```
FAILED astropy/timeseries/tests/test_sampled.py::test_required_columns - asse...
{"status": "not_found", "summary": "官方命令输出里没有这个节点的结果行"}
```

## 二、改动点（逐条）

| 文件 | 改了什么 |
|---|---|
| `bench/judge.py` | ① 新增**失败块提取**段（`_failure_block`／`_header_matches_node`／`_leaf_name`／`_node_candidates`）——按**分隔线形制**定位，**零题目知识**；② `_official_node_row` 加 `output` 形参：failed／error → `failure_excerpt`＝**该节点的失败块**（上限 4000 字符，**超出取尾部**）；not_found → `failure_excerpt`＝**输出尾部**（最后 40 行），summary 原句后缀「（输出尾部已附）」；passed → **照旧空串**；③ `_judge_docker_by_official_cmd` 把 `output` 透传给逐节点判定行；④ 模块文档串补本批口径（口径可见）。 |
| `tests/test_judge_evidence_depth.py` | **新增 27 道考题**（四组＋护栏，见 §三）。 |

### 定位规则（形制通用，零题目知识——不写任何仓库名）

| 形 | 块头 | 块尾 |
|---|---|---|
| pytest | `_` 分隔线包住的标签（`____ 节点名 ____`／`____ ERROR at setup of test_x ____`／`____ ERROR collecting path/to/test_x.py ____`） | 下一个块头／下一个 `=` 分隔横幅／输出末尾 |
| unittest | `FAIL:`／`ERROR:` 开头的行（`FAIL: test_x (mod.Class.test_x)`） | 同上 |

* 标签与节点的**叶名**对上才认（叶名＝`path/to/test_x.py::test_a`／
  `test_a (mod.Class.test_a)`／`pkg.mod.Class.test_a` 的最后那一段）；
* 档位（先精确后宽松，**宁可不准也不串门**）：逐字 4 → 以叶名开头 3 → 基名／token 2 →
  类限定／`.py` 路径 1；同档取第一个（确定性）；
* 失败块**上限 4000 字符，超出取尾部**（现场在尾部：异常类型与消息都在尾上）；
* 输出里**没有**失败块 → **退回摘要行**（不硬凑、不空掉）；
* not_found 的尾部＝最后 **40 行**非空行（色码剥掉——那是显示控制码，不是现场）。

## 三、下游零改动预期（核对结论）

工单规格三：丙的材料组装处**优读 `failure_excerpt`**。**核对结论：丙已经是这个口径**
——`bench/runner.py` 的 `build_retry_evidence` 取值顺序是
`failure_excerpt` →（空则）`summary`，**本批不需要改 runner 一处**（runner 家族照绿，
逐条读数不变）。

打回材料落件（`retry_evidence.json`）里节点的 `summary` 字段＝**完整失败块**
（不再只是 `-rA` 摘要行）；not_found 节点的证据＝**输出尾部**（收集崩现场在场）。

## 四、考题（`tests/test_judge_evidence_depth.py`：**27 道**，四组＋护栏）

照工单四组：

1. **failed 节点**（①）→ `failure_excerpt` 含断言原文／traceback 现场（源码行＋文件
   行号）／块头；**不止**摘要行那一行；第二个 failed 节点取**它自己**的块；
   输出里没有块 → **退回摘要行**（不硬凑）。
2. **error 节点**（②）→ 同上（`ImportError` 原文＋`ERROR at setup of …` 块头）；
   **不吞**邻块。
3. **not_found 节点**（③）→ `failure_excerpt`＝**输出尾部**（收集崩的 ImportError
   在场）；是**末尾**那几行（输出更长时开头那几行不在场）；行数有帽（40）；
   summary **保留原句**并追加「（输出尾部已附）」；输出为空 → summary **原句照旧**
   （不谎称附了尾部）。
4. **passed 节点**（④）→ `failure_excerpt` **照旧空串**、行**逐字照旧**（回归）；
   **多节点各取各块不串门**（三块互不含对方的异常）；失败块超上限 → **取尾部**。

外加护栏：unittest 形（`FAIL:`／`ERROR:` 块）同样提取；带色码输出照样提取；
**端到端**官方命令路（节点行带现场／not_found 带尾部）；**下游零改动**（丙的材料
组装处优读 `failure_excerpt`——断言材料里的 summary ＝ 失败块全文）；**零题目知识**
（实现里不许出现夹具的仓库名／实例名）。

跑法：`cd runtime && python3 -m unittest discover -s tests -p "test_judge*.py" -v`

## 五、家族结果（本机实测）

| 家族 | 结果 |
|---|---|
| `tests/test_judge_evidence_depth.py`（**新增**） | **27 绿** |
| `tests/test_judge_docker.py` | **32 绿** |
| `tests/test_judge_ansi.py` | **16 绿** |
| `tests/test_judge_sympy_bin_test.py` | **26 绿** |
| `tests/test_judge_exception_suffix.py` | **32 绿** |
| `tests/test_judge_copy_symlink.py` | **4 绿**（1 跳过＝夹具缺件） |
| `tests/test_swebench_official_cmd.py` | **43 绿** |
| `tests/test_swebench_env_prelude.py` | **25 绿** |
| `tests/test_swebench_convert.py` | **22 绿** |
| `tests/test_runner_swebench.py` | **66 绿**（1 跳过＝入册脚本组要生成的题册目录不在场） |
| `tests/test_ctx_batch20c_bench_retry_evidence.py`（丙） | **14 绿** |
| `tests/test_accept_retry_loop.py` | **22 绿** |
| `tests/test_bench_runner_transport.py` | **16 绿** |
| `tests/test_bench_bank.py` | **30 绿**（2 跳过） |
| `tests/test_bench_gate_report.py` | **10 绿** |
| `tests/test_bench_intent_seat.py` | **10 绿** |
| `tests/test_bench_split.py` | **25 绿** |

## 六、考场机待验清单（本工位无真容器，交主编排在考场机执行）

1. **真容器实跑**：官方镜像里跑带 traceback 的 pytest／unittest 命令，核对失败块
   提取的块边界与真容一致（pytest 的 `____ 节点名 ____`、unittest 的 `FAIL:` 形）——
   本批按官方 harness 真容写成，**若真容另有形态需按真容改正则**（改的是**行形**，
   不是仓库名）。
2. **端到端打回**：某实例工人补丁引发收集崩（ImportError）→ 判卷行 `not_found` →
   `retry_evidence.json` 里的节点证据**含 ImportError 现场**（不再只有一句「没有
   结果行」）；失败节点的材料**含 traceback 块**（不再只有 `-rA` 摘要行）。
3. **批量重判**：四题复跑那批卷重判一遍，比对改前／改后证据深度（改前一行摘要 →
   改后整块现场）。

## 七、口径遗留（如实报备）

1. **同档取第一个**：块头标签只带叶名（不带文件路径）时，同名用例在**不同文件**里会
   取到**第一个**块（pytest 的块头形制本身不带路径）——官方命令通常只跑一个模块，
   撞名概率极低；工单指定口径，不猜。
2. **收集崩的块按 `.py` 路径认**：节点在同文件里 → 整个文件的收集崩块都算它的现场
   （收集崩**本来就影响整个文件**）——这是真容语义，不是串门。
3. **失败块超上限取尾部**：块的**开头**（块头行、源码首行）会丢——现场（异常类型与
   消息、文件行号）在尾部，按工单口径取尾部。
4. **not_found 的尾部是最后 40 行**：比 40 行更早的现场不在场（如输出极长时，
   中段的 ImportError 堆栈可能被挤掉）——工单指定口径，不猜。
5. **零题目知识**：本件只做「分隔线形制解析」——实现里**不含任何仓库名／实例名**
   （考题里有护栏断言：夹具的仓库名不许出现在 `judge.py` 里）。

## 八、整墙逐模块对照（HEAD 基线 worktree）

口径：改动树 `/private/tmp/mcode-rig-b19` vs **HEAD 基线 worktree**
（`git worktree add /private/tmp/mcode-baseline-20d HEAD`＝`7f0410c`，无本批
改动）——**同一条命令**逐文件跑（`python3 -m unittest discover -s tests -p
"<文件名>"`），比对每个文件的摘要行（`Ran N tests` ＋ `OK`／`FAILED`／跳过数）；
两树**并行**跑，单文件 60s 超时护栏（超时的文件在两树同样出现 → 口径一致，
不影响差异判定）。

（对照结果见下节 —— 本报告随对照日志一并更新。）

### 对照结果

| 对照项 | 基线（HEAD `7f0410c`） | 改动后 | 结论 |
|---|---|---|---|
| 测试文件数 | 149 | **150**（新增本批考题文件 1） | 预期差异 1 处（基线树无该文件） |
| 共同文件逐条对照 | — | **149 个文件里 149 个逐条字面相同**（`Ran N tests` ＋ `OK`／`FAILED` 读数） | ✅ 行为零差异 |
| 实质差异文件数 | — | **0** | ✅ |
| 新增文件 | — | `test_judge_evidence_depth.py` → **Ran 27 / OK** | 本批新增（预期） |
| 既红（两树**逐条相同**，与本批无关） | 20 个文件级 | 20 个文件级 | 病因＝本工位缺运行时件（`core/law/memory-policy.toml` 等）与既有面自身的红 |
| 超时（60s 护栏内） | `test_bench_real.py`、`test_enforcement_registry.py` | **同两件** | 两树**同点**卡住（口径一致，不影响差异判定） |
| 判卷／官方命令／转换器／runner 一族 | 全绿 | 全绿（读数逐条相同） | ✅ |

既红清单（两树**逐条相同**，不在此重复列名）：`test_anchors_ext.py`、
`test_ctx_batch81_capability.py`、`test_ctx_batch82_handbook.py`、
`test_ctx_batch87_assets.py`、`test_ctx_cold_hot.py`、`test_evolution_trigger.py`、
`test_feedback.py`、`test_fv_phase1.py`、`test_gate_wiring.py`、
`test_handbook_freshness.py`、`test_intent_b3_metering.py`、`test_intent_b4_render.py`、
`test_intent_hypothesis_e2e.py`、`test_intent_llm_absent_wrap.py`、`test_law_sentences.py`、
`test_loop_survey.py`、`test_model_assets.py`、`test_mutation_policy.py`、
`test_selfhost_bridge.py`、`test_taskbook.py`。

对照脚本与原始结果：`/tmp/wall_compare_20d.py`（同一条命令逐文件跑、两树并行、
单文件 60s 护栏）、`/tmp/wall_results_20d.json`（逐文件读数原始档）。

**本批改动面＝`bench/judge.py` ＋ 新考题文件 ＋ 本报告**；另有一处**跑测副产物**：
`generated/ctx-legacy-whitelist.log` 追加了几行（测试夹具登记旧账的白名单留痕，
append-only 账——丙 checkpoint 同样是这么带进来的，**不是源码改动**）。

