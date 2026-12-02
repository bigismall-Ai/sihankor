# chat-memory 生成面规范形对齐小批（out-chat-memory-canonical）

> **工单**：施工小批——chat-memory 生成面漂移对齐（主编排已实查病根）
> **基线**：主仓 `sihankor` master `0b1aa2d`；自建 worktree 分支 `law/chat-memory-canonical`（不 push、不并 master、不 `--no-verify`）
> **解释器**：`/Users/moc/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12`（下称 PY312）
> **一句话**：`core/law/chat-memory.toml` 是运行时生成面，提交版却是更长的历史注释＋裸 float，与 `ChatMemory._flush()` 的生成规范形不同——任何可写会话首写即改脏。本批先落红测，再把提交版重渲成生成器规范形，红转绿。

---

## 一、病根（实查）

- `core/law/chat-memory.toml` 不是手写静态件，而是**运行时生成面**：`py/chat_entry.py` 的
  `ChatMemory._flush()`（`py/chat_entry.py:1395-1433`）在 `remember_history`／`remember_rejected`／
  `forget_history` 每次落账时**原子替换全量重渲**该件。
- `_flush()` 把 `[params]` 段注释**写死在代码里（短版）**，且阈值写形为
  `match_threshold = _toml_str(_fraction_text(self.match_threshold))`——`_fraction_text` 对
  `0.8607300519943237` 退小数串 `"0.8607300519943237"`，再经 `_toml_str`（`json.dumps`）成**带引号串**。
- 提交版（HEAD `0b1aa2d`）则是**更长的历史注释**（塔阈 4 行／双席 3 行／质检闸 3 行／`[chat-models]`
  段前 4 行）＋**裸 float** `0.8607300519943237`。两者格式不同 ⇒ 任何可写会话（用户加历史锚点或
  已否案）落账时都会把该件重渲成另一形，产生**持续漂移**（每次回写都改脏）。

## 二、先红：基线红原文

新增 `runtime/tests/test_chat_memory_canonical.py`（三型：规范形／幂等／数据面哨），实现未改前跑：

```
$ PY312 -m unittest discover -s runtime/tests -p 'test_chat_memory_canonical.py' -v
test_flush_reproduces_committed_bytes (test_chat_memory_canonical.CanonicalForm.test_flush_reproduces_committed_bytes) ... FAIL
test_flush_preserves_entry_counts (test_chat_memory_canonical.DataSurface.test_flush_preserves_entry_counts) ... ok
test_flush_idempotent (test_chat_memory_canonical.Idempotent.test_flush_idempotent) ... ok

======================================================================
FAIL: test_flush_reproduces_committed_bytes (test_chat_memory_canonical.CanonicalForm.test_flush_reproduces_committed_bytes)
----------------------------------------------------------------------
Traceback (most recent call last):
  File ".../runtime/tests/test_chat_memory_canonical.py", line 55, in test_flush_reproduces_committed_bytes
    self.assertEqual(
AssertionError: '# 聊天[468 chars]同塔阈值（换装批 2026-10-28：t_hi＝在役冻结件逐字、换塔不换线——源＝thre[1824 chars]）"\n' != '# 聊天[468 chars]同塔阈值（判同塔换装批 2026-10-28：t_hi＝在役冻结件逐字、换塔不换线——源＝\[2198 chars]）"\n'
Diff is 3461 characters long. Set self.maxDiff to None to see it. : 提交版与 ChatMemory._flush 生成规范形不一致——任何可写会话都会把该件改脏

Ran 3 tests in 0.010s

FAILED (failures=1)
```

- 红＝主测「提交版 ≠ 生成器规范形」（unittest 默认截断 diff；测试类已设 `maxDiff = None`，全文见 §三）。
- 幂等测与数据面哨在基线即绿（生成器本身确定、数据面未丢）——红只指向格式漂移。

## 三、规范形 diff 摘要（提交版 → 生成器规范形）

用临时副本跑 `ChatMemory(path=临时, writable=True)` 再 `_flush()`，产出与提交版只差 `[params]` 区
（`git diff` 读数：**7 insertions / 15 deletions**，全在注释与阈值书写形；数据段零改动）：

```diff
 [params]
-# 判同塔阈值（判同塔换装批 2026-10-28：t_hi＝在役冻结件逐字、换塔不换线——源＝
-#   models/ft8/furnace/deploy/thresholds_c7_negABC-s20261019_cf.json __total__ sha
-#   7a20a75b…，EXAM-TOWSIB ①②在 c7-sib4ABC-s20261028 int8_pc 上验线；
-#   旧值 "4/5"＝0.8 系旧塔 c7-negABC-s20261019 时代口径，随塔退役留此注释存档）
-match_threshold = 0.8607300519943237
-# 判同双席位开关（CRITERIA-C7X5 冻结合并式，换装批 2026-10-28 调序：
-#   true＝塔判异对子再过 c7x5 交叉分格相反/不相关；
-#   交叉席缺席＝如实降塔单席记 reason，不冒充双席）
+# 判同塔阈值（换装批 2026-10-28：t_hi＝在役冻结件逐字、换塔不换线——源＝thresholds_c7_negABC-s20261019_cf.json sha 7a20a75b…，EXAM-TOWSIB ①②在 c7-sib4ABC int8_pc 上验线；旧值 "4/5"＝0.8 系旧塔 c7-negABC 时代口径已退役）
+match_threshold = "0.8607300519943237"
+# 判同双席位开关（CRITERIA-C7X5 冻结合并式：true＝塔判异对子再过 c7x5 交叉分格
+#   相反/不相关；交叉席缺席＝如实降塔单席记 reason，不冒充双席）
 dual_seat = true
-# 质检闸阈值（本地四件套拆解接线批·INT-08 树良构——子命题不得是本命题原句复述；
-#   源＝experiments/ft10d-ort/thresholds-ft10dv2.json 冻结件口径 sha 112d065599c236f7：
-#   ≥t_hi 同义＝复述拒、[t_lo,t_hi) 弃权放行、<t_lo 不同义放行——来源档 frozen-thresholds）
+# 质检闸阈值（本地四件套批·INT-08 复述检测；源＝experiments/ft10d-ort/
+#   thresholds-ft10dv2.json 冻结件口径 sha 112d0655…：≥t_hi 同义拒、
+#   [t_lo,t_hi) 弃权放行、<t_lo 不同义放行——来源档＝frozen-thresholds）
 gate_t_hi = 1.230408
 gate_t_lo = 0.751987
 
-# 四件模型件路径·参数缺省级（本地四件套拆解接线批；三级解析末位：
-# env SIH_CHAT_FILL_WIRING/SIH_CHAT_C7X_ONNX/SIH_CHAT_C7X_TOK/SIH_CHAT_GATE_ONNX/SIH_CHAT_GATE_TOK
-# → 本机暗格 eye-onnx.local.toml [chat-models] → 此处空缺省＝缺席闭集回退；
-# FT-9A 首选 lastcut 包、chain 包为备——换包只改暗格不进仓）
 [chat-models]
```

逐条列明：

1. **阈值书写形**：`match_threshold = 0.8607300519943237`（裸 float）→ `match_threshold = "0.8607300519943237"`
   （引号串）。值不变（`parse_threshold` 用 `float(Fraction(str(v)))`，串形同路解析）。
2. **塔阈注释 4 行 → 1 行**（生成器短版）：删「判同塔换装批」的「判同塔」；源路径缩为文件名
   （`models/ft8/furnace/deploy/…__total__` 不再保留）；`c7-sib4ABC-s20261028` → `c7-sib4ABC`；
   末句「随塔退役留此注释存档」→「已退役」。
3. **双席注释 3 行 → 2 行**：删「换装批 2026-10-28 调序」；「分格相反/不相关；」并句。
4. **质检闸注释 3 行 → 3 行（措辞压缩）**：「拆解接线批·INT-08 树良构——子命题不得是本命题原句复述」
   →「批·INT-08 复述检测」；sha `112d065599c236f7` → `112d0655`；「来源档 frozen-thresholds」
   →「来源档＝frozen-thresholds」。
5. **`[chat-models]` 段前 4 行说明注释被生成器丢弃**：`_slice_section` 只切 `[chat-models]` 段头及其
   段内行，段前注释既不属于头注（header 只取首个 `[` 前）也不属于段，回写即不保留。这是本批规范形
   的必然结果（若要保留须改生成器，本批未改——见 §五风险）。

数据面（写回前机器验证，脚本内断言，不手写）：
`history` 8 条、`rejected` 2 条、`[chat-models]` 7 键与 HEAD **逐条相等**；`history+rejected` 数据段文本
与 HEAD **逐字节相同**；头注（`[params]` 前）与 `[chat-models]` 段与 HEAD **逐字节相同**；四个 params
值语义不变（阈值 `0.8607300519943237`、`dual_seat=true`、`gate_t_hi=1.230408`、`gate_t_lo=0.751987`）。
文件字节数 4255 → 3678（减少的 577 字节全在注释压缩与段前注释删除）。

## 四、测试读数

新测（规范形对齐后）：

```
$ PY312 -m unittest discover -s runtime/tests -p 'test_chat_memory_canonical.py' -v
test_flush_reproduces_committed_bytes ... ok
test_flush_preserves_entry_counts ... ok
test_flush_idempotent ... ok
Ran 3 tests in 0.009s
OK
```

既有相关件（`rg -l 'ChatMemory|chat-memory' runtime/tests` 全量＋`chat_entry` 引用件，逐件跑）：

| 考题件 | 读数 |
|---|---|
| `test_named_deletion.py` | Ran 12 · OK |
| `test_memory_law.py` | Ran 15 · OK |
| `test_evolution_charter.py` | Ran 7 · OK |
| `test_evolution_trigger.py` | Ran 10 · OK |
| `test_b88a_intent_workorder_bridge.py` | Ran 19 · OK |
| `test_budget_manifest.py` | Ran 41 · OK |
| `test_intent_hypothesis_e2e.py` | Ran 9 · OK |
| `test_intent_llm_absent_wrap.py` | Ran 2 · OK |
| `test_math_governance_b88.py` | Ran 14 · OK |
| `test_b26_fix_eyes_budget.py`（另检 chat-session 引用） | Ran 8 · OK |

合计 10 件／137 例，全绿；加新测共 140 例。

整机自测（旁证，非本批闸）：

- `PY312 py/chat_entry.py --selftest`：**116 项，红 1 项**——「预算册·chat 会话预算缺省读册」
  （读数 `default=0/0 spent=1000 changed=0`）。该检查只读 `core/law/budget-policy.toml`
  的 `[scene.chat.session] budget = { calls = 0, tokens = 0 }`，而自测期望 `calls = 4`——
  **在未改动的 master 上同样红**（同一读数），与本批无关（既有漂移，未在本批修）。
- `PY312 py/chat_web.py --selftest`：23 项，红 1 项——其唯一红是委派 `chat_entry --selftest`
  的「114 项等量全绿」检查；`chat_web` 硬编码期待字符串「自测 114 项：全绿」，当前自测为
  116 项（既有计数漂移），且其唯一红因仍是上面的预算项。与本批无关。

## 五、风险

1. **生成器注释是短版**：`[params]` 四条注释的完整版（`models/ft8/...__total__` 路径、
   `c7-sib4ABC-s20261028` 验线版本、sha `112d065599c236f7` 全量、四件模型件的三处 env 清单）
   在规范形里被压缩/删除。**未来若改数据件里的注释，必须同改 `py/chat_entry.py` `_flush()`**，
   否则下一次可写会话回写会把改动冲掉；本批新测会先红（`test_flush_reproduces_committed_bytes`
   即该纪律的机械绊线）。
2. **`[chat-models]` 段前说明注释丢失**：环境变量清单（`SIH_CHAT_FILL_WIRING` 等）、暗格
   `eye-onnx.local.toml`、FT-9A 换包说明不再住数据件。同一说明仍见于 `py/chat_entry.py` 头注释
   （`env SIH_CHAT_* → 暗格 → 参数件`）与 `core/law/plates/chat-entry.toml`，但数据件本身不承载。
   若要求数据件保留该段，须改生成器（让 `_slice_section` 带段前注释）——本批按工单「只重渲
   `[params]` 格式与阈值书写形、不新增常驻工具/不改规则」未做。
3. **阈值读面**：数据件里 `match_threshold` 现在是字符串。仓内唯一消费方 `ChatMemory._load` 经
   `parse_threshold` 兼容（串/分数形/坏值退缺省）；若有仓外脚本直接 `tomllib` 读并当 float 用，
   需自行 `float(...)`——这是规范形的既定口径（生成器写引号串）。
4. **未来数据增长不受影响**：测试比较「提交版 vs 当前生成器输出」，新增历史/已否条目后只要仍由
   `_flush` 生成，格式一致即绿；手工改参数注释/阈值书写形会红——设计意图。

## 六、偏差如实

- 只新增 `runtime/tests/test_chat_memory_canonical.py` 一件、改 `core/law/chat-memory.toml` 一件；
  无新增组件/事件型/公式，未改 `py/chat_entry.py`（生成器未动）。
- 规范化写回用一次性脚本（worktree 内跑、未入仓）：临时副本跑 `ChatMemory(...)._flush()` →
  写回前机器断言数据面（history/rejected/chat-models 相等、params 值语义相等）→ 覆盖仓内件。
- 主仓（`/Users/moc/workspaces/SiAgent/sihankor`）未写入任何件；只读跑了一次 `chat_entry --selftest`
  作对照（主仓 8 红 vs worktree 1 红，差异源自主仓有未跟踪的本机暗格 `eye-onnx.local.toml`，
  worktree 无该文件——与本批无关；worktree 唯一红＝预算册项，主仓同红）。
- 报告落 `experiments/rigs/`（仓内 `out-*.md` 批次报告惯例，随本笔提交）。
- 未 push、未并 master、未 `--no-verify`。
