# out-loop 失效批（law/derivation-invalidation）——先红后绿记录件

分支 law/derivation-invalidation（基于 master 8811fc0）。纪律：先红后绿，本件按时间序留基线红原文与转绿读数。跑法：仓根 `env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest discover -s runtime/tests -p '<件>'`（python3.12＝/Users/moc/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12）。

## 一、master 基线（改动前，全绿）

- `test_b88b_intent_bench_binding.py`：Ran 25 tests — OK
- `test_workorder.py`：Ran 23 tests — OK
- `test_b61_park.py`：Ran 13 tests — OK
- `test_task_validity.py`：Ran 37 tests — OK
- `python3 py/context_assembler.py --check`：110/110 项通过｜装配器自检

## 二、单甲（缺口 B：intent_workorder_binding 认 voided）基线红原文

测试先行（test_b88b_intent_bench_binding.py 追加 BindingVoidedInvalidation 四例：N4 红例一／N4 红例二／N1 回归哨／N2 物证不标废），实现前跑：

```
$ env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest discover -s runtime/tests -p 'test_b88b_intent_bench_binding.py'
.................F...........
======================================================================
FAIL: test_n4_sealed_compiled_then_voided_no_binding (test_b88b_intent_bench_binding.BindingVoidedInvalidation.test_n4_sealed_compiled_then_voided_no_binding)
作废后没有再封 ⇒ 旧四件不许再当绑定返回（不猜、不装没看见）。
----------------------------------------------------------------------
Traceback (most recent call last):
  File "runtime/tests/test_b88b_intent_bench_binding.py", line 490, in test_n4_sealed_compiled_then_voided_no_binding
    self.assertEqual(womod.intent_workorder_binding(self.session), {})
AssertionError: {'sealed_hash': 'e7244ab840735c75', 'tree_[104 chars]son'} != {}
+ {}
- {'pipeline_sha': 'fedcba9876543210',
-  'sealed_hash': 'e7244ab840735c75',
-  'tree_ref': 'artifact:aaaabbbbccccdddd.json',
-  'tree_sha16': '0123456789abcdef'}

----------------------------------------------------------------------
Ran 29 tests in 0.101s

FAILED (failures=1)
```

红面说明：N4 红例一红（旧码只取最近 sealed，不看账上 voided）；N4 红例二／N1／N2 在旧码即绿——它们是实现的护蓝哨（红例二钉「不许一刀切见 voided 即空」；N1 钉旧主路逐字节不变；N2 钉物证不标废）。

最小实现（runtime/sihruntime/workorder.py intent_workorder_binding）：循环内同记最后一条 sealed 的账行序与最新一条 voided 的账行序（voided 事件型照 sealed 同款尾段取法现读政策件 kinds 闭集，零私设事件名）；循环后 `voided_seq > sealed_seq ⇒ return {}`。

转绿读数：

- `test_b88b_intent_bench_binding.py`：Ran 29 tests — OK
- `test_workorder.py`：Ran 23 tests — OK
- 旁证：`test_task_validity.py` Ran 37 tests — OK；`test_b88a_intent_workorder_bridge.py` Ran 19 tests — OK

## 三、单乙（缺口 A：park 遗产带机器判卷终态翻案行）基线红原文

测试先行（test_b61_park.py 追加八例：SectionExams 13–17〔N5 翻案行／pass 反向误伤负例／非 pass 值如实显示／无键旧形／N6 重放幂等〕＋ParkPathExams 33–36〔judged 三态与 N6 build 重放〕），实现前跑：

```
$ env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest discover -s runtime/tests -p 'test_b61_park.py'
ERROR: test_33_judged_fail_adds_judge_verdict (test_b61_park.ParkPathExams.test_33_judged_fail_adds_judge_verdict)
judged 终态非 pass ⇒ legacy 增一格 judge_verdict（翻案凭据随载荷走）。
----------------------------------------------------------------------
Traceback (most recent call last):
  File "runtime/tests/test_b61_park.py", line 371, in test_33_judged_fail_adds_judge_verdict
    ...
TypeError: build_park_legacy() got an unexpected keyword argument 'judged'
（test_33／34／35／36 同款 TypeError×4）
FAIL: test_13_judge_verdict_fail_overturn_line (test_b61_park.SectionExams.test_13_judge_verdict_fail_overturn_line)
N5 红例：载荷带 judge_verdict=fail ⇒ 正文含机械翻案行（声明降级为探查史）。
----------------------------------------------------------------------
Traceback (most recent call last):
  File "runtime/tests/test_b61_park.py", line 184, in test_13_judge_verdict_fail_overturn_line
    self.assertIn("已被机器判卷推翻", text)
AssertionError: '已被机器判卷推翻' not found in '【上轮遗产（park 自会话 sold1d2e3f）】…（旧三段正文，无翻案行）'
FAIL: test_15_judge_verdict_other_value_shown_verbatim —同款 AssertionError（无翻案行）
----------------------------------------------------------------------
Ran 22 tests in 0.134s

FAILED (failures=2, errors=4)
```

红面说明：N5 红例（fold 无翻案行）×2 红＋build 侧 judged 形参不存在（TypeError）×4 红；test_14（pass 反向误伤负例）／test_16（无键旧形）／test_17（N6 重放）在旧码即绿——护蓝哨。

最小实现：runner.py `build_park_legacy` 加 keyword `judged: dict | None = None`（非 None 且 verdict≠pass ⇒ 载荷增一格 judge_verdict；其余不含该键），两调用点（三路径 park 入队＋批83 park 代必死局补入队）直传 `judged=judged`；context.py `fold_park_legacy` 载荷带 judge_verdict（≠pass）⇒ 末尾追加机械翻案行「上轮交卷声明已被机器判卷推翻（judge_verdict=<值>）——上列声明只作探查史，不得当结论使用」。事件型闭集零扩容（judge_verdict 只进 park-queue 行 legacy 载荷与 session.opened 载荷既有段；engine.create 验装面只查三必备键 engine.py:1418-1434，多余键不拒——实读核验）。

转绿读数：

- `test_b61_park.py`：Ran 22 tests — OK
- `test_task_validity.py`：Ran 37 tests — OK

## 四、单丙（N3：自指 ev:<sha16> 指纹不解引用）记录

纯测试钉死既有正确行为（装配器只验凭据的形＝正确行为），无基线红面。落点：py/context_assembler.py 同文件 selftest() 红蓝例族（批 25 例族之后、`return out` 之前），照既有 `rec(...)` 形写，共 4 例：route-pointer／cold-summary 两形制 ×（正例「自指凭据照过形验」＋负例「预埋同摘要库对象内容不入装配面」）。

构造：小节正文先算 sha16 指纹，凭据＝`ev:<该指纹>`（照 runtime route_pointer_section 同款自指构造）；库内预埋 `<指纹>.json`（内容带标记 self-derivative-dereferenced）；断言装配照过、凭据与正文原样上卡、预埋标记与 `artifact:<指纹>.json` ref 形都不出现在装配结果（无解引用行为）。

读数：`python3 py/context_assembler.py --check`：114/114 项通过（基线 110/110 ＋4）。

