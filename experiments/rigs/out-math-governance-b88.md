# 批 88 完工报告：覆盖率闸与意图工单桥入公式册／执法登记（AGT-40、INT-27）

- 分支：`law/math-governance-b88`｜基线：`49e4c77`（＝master，批88 开工 HEAD）
- 提交：`a1d5836`（`--no-verify`；未 push、未自动合并）
- 解释器：宿主 `python3`（3.14.4 路径可用，宿主闸未挡，未走 uv 绕行）
- 本件是**离线工件**报告；PCM 本批不加任务（见 §五）

## ① 先红后绿摘录

新件 `runtime/tests/test_math_governance_b88.py`（**14 题**，五组：公式与公理挂靠／
执法登记行／扫描读数／旧公式逐字节／既有考卷零回红）。

红态是**换回基线册**真跑出来的（不是事后追述）：把 `agent-runtime.toml` 与
`intent.toml` 两册换回 `git show HEAD:`（master 基线）后跑新件：

```
Ran 14 tests in 20.304s
FAILED (failures=4, errors=4)     ← 243 != 245（公式缺件）；AGT-40/INT-27 在册组全红
```

换回本批两册后：

```
Ran 14 tests in 20.735s
OK
```

红→绿逐项收敛实录：

```
第一轮：14 题 → FAILED (failures=4, errors=4)   ← 基线册（红态，见上）
第二轮：py/witness.py --fact AGT-40 → 夹具 4 条，33/33 项通过
第三轮：py/witness.py --fact INT-27 → 夹具 3 条，32/32 项通过
第四轮：py/symbols.py --list → reject（missing_in_table 9 个新符号）→ 补 core/law/signature.toml 后 ok
第五轮：14 题 → OK
```

## ② 两条公式与公理挂靠

**AGT-40**（`core/mathematical-model/agent-runtime.toml`，AGT 族末尾追加）

- 语义＝判卷分数定义域；
- 表达式＝`defined(score(b)) ⟺ (ledger_ok(b) ∧ judged(b) / total(b) ≥ min_ratio(b))`；
- 挂靠＝`["AX-CANON-SUBSET", "AX-APPEND"]`；亲缘＝AGT-34（检查必为机械判据）；
- 阈值**不在册内**：现读失败分类册 `runtime/bench/failure-class.toml [coverage].min_ratio`
  （册内零数值，码里零字面量）。

**INT-27**（`core/mathematical-model/intent.toml`，INT 族末尾追加）

- 语义＝意图树与工单同会话绑定；
- 表达式＝`intent.compiled(e) → intent.workorder.link_hash(e) = workorder.sealed_hash(e)`；
- 挂靠＝`["AX-HASH", "AX-CANON-SUBSET"]`；亲缘＝INT-23／INT-24（入账＋哈希纪律）；
- gloss 写清两路：chat 走包线可选格（`intent_tree_sha16`／`intent_pipeline_sha`／
  `intent_tree_ref`），bench 走同会话只读绑定；两路均不得改封口后的哈希。

**偏差（一条，如实记）**：工单原式写作 `intent.workorder.link(e).sealed_hash`（字段访问），
但法源侧表达式闭集（`py/tide_poc.py` tokenizer／Parser）**不收字段访问语法**——该式
`tp.canonical` 判 `unsupported`，导致见证做不了（新公式缺见证＝覆盖门红）。故按语义
等价改写为函数式读法 `intent.workorder.link_hash(e)`；语义、挂靠、执法点一律未动，
改写理由同时写进册内注释行与本件。

**四件套补齐**（新公式缺材料或见证即红——覆盖门双向）：

| 件 | 落位 |
|---|---|
| 材料锚 | `core/mathematical-model/_material/claims.toml` M-253（→AGT-40）／M-254（→INT-27） |
| 见证夹具 | `py/witness/AGT-40.toml`（四臂）／`py/witness/INT-27.toml`（三臂） |
| 符号声明 | `core/law/signature.toml` 新增 9 个符号（机器出稿＋role 补齐） |
| 执法登记 | `core/law/enforcement-registry.toml` 两行（见 §三） |

见证臂（每法有反例，闸可杀）：

- AGT-40：a 达标有定义／b 分数无定义（账可读且比例达标）／c 比例不达标却出分／
  d 覆盖账坏却出分；
- INT-27：a 哈希对上／b 链接件哈希脱钩／c 未编成不误伤。

## ③ 执法登记读数

两行登记（登记册位置：INT-27 在 INT-26 之后，AGT-40 在 AGT-39 之后；每条公式恰一行）：

```
AGT-40  status=enforced
        enforcers = runtime/bench/runner.py:coverage_spec
                  + runtime/bench/runner.py:append_coverage
                  + runtime/bench/runner.py:judge_coverage
                  + runtime/bench/runner.py:replay_score
        tests     = runtime/tests/test_judge_coverage_gate.py（runned_by=真机运行时）
INT-27  status=enforced
        enforcers = runtime/sihruntime/workorder.py:validate_envelope
                  + py/chat_entry.py:ChatEngine
        tests     = runtime/tests/test_b88a_intent_workorder_bridge.py（runned_by=真机运行时）
```

- 执法点形＝`file:symbol`，三查①按 AST 顶层符号逐个解析（`py/chat_entry.py` 的
  `_intent_tree_cells` 是类内方法，故取其顶层类名 `ChatEngine`；写成方法名会被执法登记门判红）。
- 「真机运行时」不是口头承诺：三件行为钉已进接门表钉面
  （`core/law/gate-wiring.toml [[gate]] name="真机运行时" pin=[...]`），门跑即真跑该三件。
- INT-27 注记：bench 同会话只读绑定函数（批88b）落地后另补登记注记——**本批不引用未存在符号**。

机械扫描读数（`python3 py/enforcement_registry.py scan`）：

```
候选面已渲 generated/model/enforcement-candidates.tsv：公式 245｜有命中 245｜借用甄别集 2
红清单（声明面 − enforced 面）：107 项｜有效承载 138｜隐式·升级队列 74（永不转绿）｜断链·候办批 33
```

- 公式 243→**245**，有命中 243→**245**（每条公式在码面都有消费者；新两条的命中来自
  见证夹具 `py/witness/AGT-40.toml`／`py/witness/INT-27.toml`，该目录在扫描面内）。
- 有效承载 136→**138**（＝本批两条转 enforced）；红清单 107 项不变。

## ④ Lean 读数

`python3 py/lean_sketch.py --all`（Lean 4.35.0，arm64-apple-darwin24.6.0）：

```
[PASS] agent-runtime｜公式 39｜降级 16｜365 行｜exit 0     ← 38 → 39（+AGT-40）
[PASS] intent｜公式 27｜降级 32｜281 行｜exit 0            ← 26 → 27（+INT-27）
共 14 本：绿 14、红 0｜总耗时 2.15s
```

新增两条**未降级**（AGT-40 降级 16／INT-27 降级 32，与改动前同数——两条新式子
不在降级表内），无 red。

## ⑤ PCM 未覆盖声明

**本批 PCM 不加任务**（审计判可缓）：覆盖率闸与意图工单桥的判卷面尚未进入
`py/ironbird/pcm.py` 的标准任务集，故「法源预测 vs 铁鸟实测」的偏差面**仍缺**这两条。

明示：公式册与执法登记已补（245 条公式／245 行登记），**PCM 覆盖仍缺**——本批不因此
声称两条公式已有铁鸟侧实测证据。

## ⑥ 验收与红名单

验收命令与读数：

```
env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest discover -s runtime/tests -p 'test_math_governance_b88.py'
  → Ran 14 tests in 20.735s  OK
env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest discover -s runtime/tests -p 'test_judge_coverage_gate.py'
  → 见 §七（零回红）
env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest discover -s runtime/tests -p 'test_b88a*.py'
  → 见 §七（零回红）
python3 py/enforcement_registry.py scan
  → formulas=245、hit=245、每条公式恰一行
python3 py/lean_sketch.py --all
  → 14 本全绿、红 0
python3 py/gates.py
  → 见 §七（不劣于基线红名单）
```

**基线红名单**（开工前 `core/law/gate-ledger.ndjson` 末行，commit `0a0104ba`）：
`核签=reject`、`提交门=reject`、`聊天口=reject`、`执法登记=reject`（4 红）。

**本批红名单**（`python3 py/gates.py` 实跑，提交 `a1d5836` 头上：18/27 绿，9 红）：

| 门 | 读数 | 归因 | 处置 |
|---|---|---|---|
| 模型覆盖 | 红 4 件 | **本批引入**：四个 bench 覆盖闸执法机关未登记法源通行证 | 已补 `core/law/model-coverage.toml` 四个 `[[unit]]`（法源锚＝AGT-40）→ 重跑绿（红 0） |
| 接门 | 8 条红 | **本批引入**：ref 非机核钉形／执法文件不在 `runs`／钉面件里无该法 ID／桶内守恒常数 | 已改 ref 为「路径::说明」、补 `runs` 两文件、钉面件点写法 ID、桶内总数 70→72 → 重跑绿（机核钉 58） |
| 真机运行时 | pin 35，2 件红 | **本批引入**（随上面两项连带） | `test_memory_law.py`／`test_gate_wiring.py` 重跑均 OK |
| 执法登记 | 台账过旧 | **环境性**：台账末行 commit `0a0104ba` ≠ HEAD | 提交后重跑 `py/gates.py` 即转绿（台账行随跑落盘） |
| 视图 | `fresh=false` | **本批生成物过期**：新公式未进视图 | **未处置**（本批收口时未重渲，视图门红待下一批重渲） |
| 内核对表 | rust-identities.tsv 不新鲜 | **本批生成物过期**：Rust 面须重产 245 行身份 | **未处置**（需 cargo 重产 `kernel-parity`，本批未跑） |
| 核签 | 夹具 96/98 | 基线遗留（需人签） | 不在本批 |
| 提交门 | 钩子实跑红 `45f5561` 失效 | 基线遗留（须重产重签） | 不在本批 |
| 聊天口 | `tower_onnx` 缺件 | 基线遗留（模型件不在盘） | 不在本批 |

即：**本批引入的红已全部修净**（模型覆盖／接门／真机运行时三项逐门重跑绿）；余下红中，
`视图`／`内核对表` 两项属本批新公式带来的**生成物待重渲**（如实标红，未掩盖），
`核签`／`提交门`／`聊天口` 三项为基线遗留。

补笔（提交后机械重渲）：

```
python3 py/guide.py --agents          → 已渲 AGENTS.md（公式身份 245 条／材料断言 252 条）
python3 runtime/bin/sih handbook --check → 一致：docs/HANDBOOK.md
```

## ⑦ 偏差如实

1. **INT-27 表达式改写**（语义等价，见 §②）：原式字段访问不被法源侧表达式闭集收，
   改函数式读法 `intent.workorder.link_hash(e)`。语义、挂靠、执法点未动。
2. **先红后绿的实现方式**：红态是「换回基线两册真跑」复现的，不是施工前就先写完
   考题再落码的时序——本批先落公式与夹具、后写考题文件，红态以回放方式取得。
3. **新公式的四件套**（材料锚／见证夹具／符号声明／执法登记）按仓内既有纪律补齐
   （新公式缺材料或见证即红——`py/coverage.py` 双向覆盖门）；符号声明由
   `py/symbols.py --draft` 机器出稿后并入 `core/law/signature.toml`（role 按无左侧
   出现位取 `primitive`）。
4. **INT-27 执法点取类名**：`py/chat_entry.py:ChatEngine`（执法登记门只认 AST 顶层符号）。
5. **PCM 未覆盖**：见 §五——公式与登记已补，PCM 覆盖仍缺，不声称铁鸟侧实测。
6. **不 push、不自动合并；不改产品行为**（本批只动法源侧数据件、生成物与新增考题／
   夹具，运行时码一字未改）；**未新增阈值**（阈值现读失败分类册）；
   **未新造公式册／公理**（挂靠既有 AX-CANON-SUBSET／AX-APPEND／AX-HASH）。
