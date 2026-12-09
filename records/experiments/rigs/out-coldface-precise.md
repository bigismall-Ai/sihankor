# 冷面归属改两跳精确链（2026-12-02 施工微批 law/coldface-precise-ownership）

- 仓：SiAgent/sihankor　席：mcode cli（M 席）　分支：law/coldface-precise-ownership
- 单：experiments/rigs/spec-coldface-precise.md　基线：master HEAD 77d2736（已对表：开工 `git log -3 --oneline --decorate` 确认 HEAD＝master＝77d2736，工作树干净）

## 一、前因

2026-12-02 执行前查重实证批在真实会话账上抓到冷面真 bug：`_tried_of_tool` 的启发式（同轮同人的最后一次工具调用）在真实 fail 账 `s1418f4cb77` 上把门 fail 的「试过什么」**误归属到 report_verdict**，而两跳精确链正确归属 run_tests。门 fail 的 `gate.evaluated` 载荷不带 `actor`／`turn`，启发式退到「账上最后一条 tool.returned」——同轮最后一条恰是 `report_verdict`（出证后汇报），不是真正跑失败的那次调用。冷面摘要进热面检查点给模型看（CTX-24）——摘要指错路＝模型看到的失败清单是错的。

本批把 `runtime/sihruntime/coldface.py` 的 gate fail 条目归属从启发式改为两跳精确链：**门 → 证据 → 调用**，两跳全用既有字段（`gate.evaluated.payload.evidence`、`evidence.produced.payload.id`／`.refs`、`tool.returned.payload.out_hash`／`.tool`／`.args_hash`），零新增事件型／组件／公式／载荷键／阈值。

## 二、基线红原文（实现前跑命令1）

```
FFFFF.................................
======================================================================
FAIL: test_fallback_does_not_borrow_other_tool (tests.test_coldface_precise.GateFailFallback.test_fallback_does_not_borrow_other_tool)
附哨：回退时也不许拿账上别的调用充数（不许静默误归属）。
----------------------------------------------------------------------
Traceback (most recent call last):
  File ".../runtime/tests/test_coldface_precise.py", line 176, in test_fallback_does_not_borrow_other_tool
    self.assertEqual(tried, {"tool": "", "args_fp": ""})
AssertionError: {'tool': 'report_verdict', 'args_fp': 'ada7a59981df5089'} != {'tool': '', 'args_fp': ''}
- {'args_fp': 'ada7a59981df5089', 'tool': 'report_verdict'}
+ {'args_fp': '', 'tool': ''}

======================================================================
FAIL: test_fallback_when_evidence_id_has_no_produced (tests.test_coldface_precise.GateFailFallback.test_fallback_when_evidence_id_has_no_produced)
evidence id 无对应 produced ⇒ 空串两格；death/ledger 照常。
----------------------------------------------------------------------
Traceback (most recent call last):
  File ".../runtime/tests/test_coldface_precise.py", line 149, in test_fallback_when_evidence_id_has_no_produced
    self.assertEqual(entry["tried"], {"tool": "", "args_fp": ""})
AssertionError: {'tool': 'run_tests', 'args_fp': '5f201d544b77cb15'} != {'tool': '', 'args_fp': ''}
- {'args_fp': '5f201d544b77cb15', 'tool': 'run_tests'}
+ {'args_fp': '', 'tool': ''}

======================================================================
FAIL: test_fallback_when_refs_point_nowhere (tests.test_coldface_precise.GateFailFallback.test_fallback_when_refs_point_nowhere)
refs 指空（空列表／指不存在的 out_hash）⇒ 空串两格。
----------------------------------------------------------------------
Traceback (most recent call last):
  File ".../runtime/tests/test_coldface_precise.py", line 164, in test_fallback_when_refs_point_nowhere
    self.assertEqual(res["entries"][0]["tried"], {"tool": "", "args_fp": ""},
AssertionError: {'tool': 'run_tests', 'args_fp': '5f201d544b77cb15'} != {'tool': '', 'args_fp': ''}
- {'args_fp': '5f201d544b77cb15', 'tool': 'run_tests'}
+ {'args_fp': '', 'tool': ''} : refs=[]：解析不出就不许静默误归属

======================================================================
FAIL: test_never_misattributes_to_same_round_last_tool (tests.test_coldface_precise.GateFailOwnership.test_never_misattributes_to_same_round_last_tool)
附哨：条目不许指向 report_verdict（启发式旧行为＝误归属现场）。
----------------------------------------------------------------------
Traceback (most recent call last):
  File ".../runtime/tests/test_coldface_precise.py", line 115, in test_never_misattributes_to_same_round_last_tool
    self.assertNotEqual(tried["tool"], "report_verdict",
AssertionError: 'report_verdict' == 'report_verdict' : 门 fail 指到 report_verdict ＝ 冷面摘要指错路

======================================================================
FAIL: test_real_shape_owns_run_tests (tests.test_coldface_precise.GateFailOwnership.test_real_shape_owns_run_tests)
真实形态：同轮还落了 report_verdict，门 fail 仍须归 run_tests。
----------------------------------------------------------------------
Traceback (most recent call last):
  File ".../runtime/tests/test_coldface_precise.py", line 105, in test_real_shape_owns_run_tests
    self.assertEqual(entry["tried"], {"tool": "run_tests",
AssertionError: {'tool': 'report_verdict', 'args_fp': 'ada7a59981df5089'} != {'tool': 'run_tests', 'args_fp': '5f201d544b77cb15'}
- {'args_fp': 'ada7a59981df5089', 'tool': 'report_verdict'}
+ {'args_fp': '5f201d544b77cb15', 'tool': 'run_tests'}

----------------------------------------------------------------------
Ran 38 tests in 0.040s

FAILED (failures=5)
```

红例形态与真实账逐字对得上：`{'tool': 'report_verdict', 'args_fp': 'ada7a59981df5089'}` ＝ 旧启发式在真实账上的误归属；正解 `{'tool': 'run_tests', 'args_fp': '5f201d544b77cb15'}`。

## 三、实现说明（回退口径 b 的落点）

改动只落在 `runtime/sihruntime/coldface.py`，四处：

1. **门分支改走精确链**（`fold()` 的 `gate.evaluated`／verdict=fail 分支）：原
   `tried=_tried_of_tool(payload, returns) or {"tool": f"gate:{…}", "args_fp": sha16(…)}`
   改为 `tried=_tried_of_chain(payload, evidence_index, by_hash)`。
2. **新增 `_index_evidence(events)`**：扫既有事件型 `evidence.produced`，建「证据 id → payload」索引（第一跳的锚）。索引键就是事件 payload 已有的 `id`——零新增载荷键。
3. **新增 `_tried_of_chain(payload, evidence_index, by_hash)`**：两跳精确链。
   - 第一跳：`payload.evidence`（ev:<id> 列表）→ 索引里找 `payload.id` 匹配的 `evidence.produced`；
   - 第二跳：该证据 `payload.refs`（out_hash 列表）→ `_index_returns` 产出的 `by_hash` 里回查 `payload.out_hash` 匹配的 `tool.returned`，取 tool＋args_hash 产 `tried = {"tool": …, "args_fp": args_hash}`。
   - **回退口径 b 的落点**：两跳任一解析不出（evidence id 无对应 produced／refs 指空）⇒ `return {"tool": "", "args_fp": ""}`。条目**仍在** entries（死状是账面事实，不许因归属解析失败而消失），death／ledger 照常（照 dropped 源无归属条目的既有形）。旧口径 a（丢弃条目）与旧 `gate:<门名>` 兜底**一并退役**——后者正是「静默误归属」的另一种形态。
4. **头注补一段**：把两跳链与口径 b 写进件头（叙述随码走，判据零私设）。

不动的东西（逐条对过）：`_tried_of_tool` 原样保留供 `task.failed` 分支（该分支无证据链，本批不删不扩）；`task.failed`／`dropped` 两源分支一字未动；条目规格三件（tried/death/ledger）与键序一字未动；`summary_text` 零改动；`core/law/context-kinds.toml` 的 `[cold_face]` 段零改；零新增事件型（`evidence.produced` 是既有型，发射面在 `gateway.py::record_evidence`）、组件、公式、载荷键、阈值。

## 四、验收读数

解释器一律用绝对路径 `/Users/moc/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12`（系统 python3＝3.9 无 tomllib）。

- **命令1**（实现后）：
  `cd runtime && env PYTHONPATH=.:../py <py3.12> -m unittest tests.test_coldface_precise tests.test_ctx_cold_hot 2>&1 | tail -n 3`
  ```
  Ran 38 tests in 0.043s

  OK
  ```
- **命令2**：
  `cd runtime && env PYTHONPATH=.:../py <py3.12> -m unittest tests.test_workorder 2>&1 | tail -n 3`
  ```
  Ran 23 tests in 2.834s

  OK
  ```
- **既有冷面考卷**：`tests.test_ctx_cold_hot` 全绿随命令1 同跑（38＝新卷 9 题＋既有卷 29 题，无回红）。
- **全量 runtime 回归（基线对表）**：本批另跑了**全量** `unittest discover -s tests`，并与**改动前基线**（另开工作树检 77d2736，同解释器同命令）逐项对表：
  - 基线 77d2736：`Ran 3507 tests` ／ `FAILED (failures=55, errors=31, skipped=23)`
  - 本批 4d7122f：`Ran 3516 tests` ／ `FAILED (failures=55, errors=31, skipped=22)`
  - **红名集合逐字相同**（86 条 FAIL/ERROR 名单 `diff` 为空）⇒ **零新增红、零修复红**：本批未引入任何回归；既有 86 条红是**改动前就在**的环境红（主因＝子进程裸 `python3` 是 3.9 无 `tomllib`，与本批改动无关；施工单「执行受阻协议」已预告此事）。
  - 测试数 +9＝本批新增卷的 9 个测试方法；skipped 差 1 已定位：`test_b67_roadmap_view::test_05_real_ledger_smoke` 因 `py/roadmap_view.py::find_workspace` 向上找 `.backlog/events.ndjson`——主工作树祖先 `/Users/moc/workspaces/SiAgent/.backlog/events.ndjson` 在场故不跳，基线树在 `/tmp` 下无此锚故跳。**路径环境差异，非本批行为。**

- **真实账复算**（只读参照，`runtime/.sessions/s1418f4cb77/ledger.ndjson`）：门 fail 条目现为
  `{"tried": {"tool": "run_tests", "args_fp": "5f201d544b77cb15"}, "death": {"event": "gate.evaluated", "verdict": "fail", …}}`
  —— 与施工单要求的正解逐字一致（旧行为 `report_verdict`／`ada7a59981df5089`）。
  冷面摘要正文（`summary_text`）现为 `- run_tests#5f201d54｜gate.evaluated/fail`。
- **真实账全扫**（主检出 `.sessions/*/ledger.ndjson` 只读遍历）：门 fail 事件 11 件 ⇒ 精确链归属成功 11 件、口径 b 回退 0 件。

## 五、偏差如实

1. **全账扫描的计数口径与施工单所述 119/119 不同**：本机主检出 `.sessions/` 下门 fail 事件只有 11 件（11/11 归属成功、零回退）；施工单所述「232 本真实会话账／119 门事件」的语料不在本机 `.sessions/` 目录内（`experiments/rigs/RUNTIME-COMPLETION-PLAN.md` 亦不在本仓）。本批的归属正确性**未依赖**该计数：改法本身在真实账 `s1418f4cb77` 上逐字复现正解，且新考卷把该形态固化成红例。**偏差性质＝语料面不可得，不是实现偏差。**
2. **考题题数比单上多**：单上列 4 类（真实形态红例／回退例／不误伤例／重放确定性），本批落 **9 个测试方法**——回退例拆成「evidence id 无 produced」「refs 指空（空列表／指不存在）」「回退时不许借别的调用充数」三支，真实形态例拆成「归 run_tests」「不许归 report_verdict」「同 out_hash 重复落账仍归 run_tests」三支，另加回退形态的重放确定性一支。**超题不超纲**：每支都是单上已定口径的展开，无新判据、无新阈值。
3. **新卷独立成文件**：`runtime/tests/test_coldface_precise.py`（未并进 `test_ctx_cold_hot.py`）——照单执行。
4. 其余：**零偏差**（钩子真跑、无 `--no-verify`、未并 master 未 push、边界内未越线）。

## 六、风险清单

1. **口径 b 的可见后果**：门 fail 的证据链解析不出时，冷面摘要该行显示 `- (未记工具)#｜gate.evaluated/fail`（`summary_text` 的既有空值形，未改）。这是「不指错路」的代价——宁可空着，不指错。真实账 11/11 解析成功，回退形态只在畸形账上出现。
2. **`gate:` 兜底退役**：改前无证据的门 fail 会显示 `gate:<门名>` 指纹，改后为空串。仓内无消费者依赖该前缀（已 grep 全 runtime 面：`gate:` 前缀只出现在 `devices.py` 的错误码 `gate:<名>:not-pass` 面，与冷面 tried 无关）。
3. **`by_hash` 前缀键**：第二跳复用 `_index_returns` 的 `by_hash`，它同时登记了 out_hash 全长键与前 8 位前缀键（既有 dropped 源已在用同一索引）。refs 指全长哈希时走全长键，命中确定；refs 恰为 8 位前缀时会命中前缀键（与既有 dropped 源同款容差，不新增面）。
4. **事件面依赖**：两跳依赖账上同时存在 `evidence.produced` 与 `tool.returned`。若某次会话账被截断到只剩门事件，两跳解析不出 ⇒ 落口径 b（空串），**不猜、不扩事件面**（照受阻协议）。
5. **`task.failed` 源仍走启发式**：该源无证据链，误归属风险原样留存（单上明令本批不删不扩）。
6. **跨进程纯净性**：`_index_evidence` 与 `_index_returns` 同为纯函数、同为全账扫描，同账重放逐字节同（考题④与既有考题⑤形同证）。
7. **全量面的既有 86 条红不属本批，但需主编排知情**：基线与本批红名集合逐字相同（见 §四），主因是子进程裸 `python3`＝3.9 无 `tomllib`。本批**未修**这些红（不在本单边界内）；若后续要在 CI 收它们，需另派一笔把测试子进程的解释器口径钉住。

## 七、变更文件清单

| 文件 | 性质 |
|---|---|
| `runtime/sihruntime/coldface.py` | 实现：门 fail 归属改两跳精确链（新增 `_index_evidence`／`_tried_of_chain`，门分支换链，头注补一段） |
| `runtime/tests/test_coldface_precise.py` | 新增考卷：9 个测试方法（真实形态主例三支＋回退三支＋不误伤＋重放确定性两支） |
| `experiments/rigs/out-coldface-precise.md` | 本报告 |

未改：`core/law/context-kinds.toml`、`runtime/sihruntime/gateway.py`、`runtime/sihruntime/context.py`、`runtime/sihruntime/engine.py`、`runtime/sihruntime/workorder.py`、`core/law/enforcement-registry.toml`、数学册（无新增公式故无数学册重渲面）。
