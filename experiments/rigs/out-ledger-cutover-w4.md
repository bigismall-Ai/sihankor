# W4 席交付——维护件：生成物重渲＋10k 写径性能

分支 `law/ledger-cutover-w4-maint`，基线 `master 757ab31f`（合并目标已前进至 `363867c1`）。
日期 2026-12-04。授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」→ v2 spec §3
（写径地基）→ 用户 2026-12-04 补充指令（预算处置权，原话「同意」）。

---

## ① 两件维护类红的真因

### 红 1：`test_page_ledger_laws_b.py::GeneratedFace::test_candidates_fresh`

- **表象**：`generated/model/enforcement-candidates.tsv` 与机械重渲逐字节不符。
- **真因（经核实，非本席问题）**：**基线旧**。本席在分支上跑
  `python3 py/enforcement_registry.py scan`，**零 diff**（tsv md5 前后同为
  `dffcd0500f411c126e0fa085ad00a65d`）。另用 `python3.12` 直调
  `er.candidates_freshness_problems()` 返回 `[]`（py3.14／py3.12 两口径皆干净）。
- **处置**：**本席零改动，未提交任何 tsv 改动**。该红已由主仓 `363867c1` 的重渲消除
  （用户补充指令第 1 条所述事实，与实测一致）。
- **随渲派生物**：无（`scan` 只写 tsv 一件，`git status` 零新增）。

### 红 2：`test_page_ledger_v2_write.py::Benchmark10k::test_90_benchmark_10k`

- **表象**：10k 页平均单发 10.27ms（另两次基线读数 12.68／13.57／15.63ms），预算 10ms。
- **真因**：**不是页文件 fsync**，而是**每发 emit 的两次 O(n) 全扫与一次索引库开关**。
  逐段计时（10k 页，`cProfile`＋分段埋点，原始输出见附录 A）：

| 段 | 每次 emit | 占基线总耗时 |
|---|---|---|
| `_fast_head` → `_count_page_files`（**每发把 pages 目录全 listdir 一遍**） | 4.68 ms | 44% |
| `index.close()`（**每发关库，WAL 检查点＋释放 fd**） | 2.37 ms | 22% |
| `index.heads()`（`NOT IN (SELECT parent FROM edges)` 全表对差） | 1.08 ms | 10% |
| `index.upsert`（单页单事务提交） | 0.80 ms | 8% |
| `store.write`（页原子写＋**fsync**——持久性本体） | 0.65 ms | 6% |
| `index` 开库（`_setup_pragmas`＋schema 检查） | 0.41 ms | 4% |

- **结论**：**页落盘的持久性成本只占 6%**；94% 的预算被「每发全扫目录＋每发开关索引库」吃掉。
  真修有充足空间，**不需要也不允许**碰页文件的原子写与 fsync。

---

## ② 改了什么

只动两件（均在允许清单内）：`py/page_ledger/writer.py`、`py/page_ledger/index.py`。
**未动 `close_batch`／`batch_key_*`／`emit_many` 的任何逻辑**（W5 席并行改这些，零交集）。

### `py/page_ledger/index.py`（+26 行，2 处）

1. `INDEX_SYNC_MODE = "NORMAL"` ＋ `_setup_pragmas()` 设 `PRAGMA synchronous = NORMAL`：
   WAL 下索引提交不再逐次 fsync。**只对索引（派生面）**——索引可由页目录 `rebuild` 重建，
   崩溃最多丢最近几条索引行，`index.count() vs 页目录页数` 一对表即回退全扫自愈。
   **页文件持久性一字未动**（`store.write` 的 write→flush→fsync→os.replace 原样）。
2. 新增 `PageIndex.is_head(page_id)`：O(log n) 判「在册且无子页」——供头提示二次验真，
   取代表 `heads()` 全表对差的最贵那一档。

### `py/page_ledger/writer.py`（+166 行净增）

新增内部件（全部为 emit 路径的缓存/复用实现，函数级清单）：

| 函数 | 作用 |
|---|---|
| `_db_identity()` | 索引库文件身份（dev, ino）——删/重建即换 ino |
| `_index_cache()` / `_head_hints()` | **线程本地**缓存容器（每线程自己一套） |
| `_acquire_index()` | 复用索引连接：同 ino 复用，换文件/删文件即关旧开新，本线程有界 16 条 |
| `_register_index()` | 首写建库的连接登记进复用缓存 |
| `_dir_signature()` | 页目录条目签名（mtime_ns＋size＋ino），目录增删必变 |
| `_count_page_files()` | 原函数，加签名缓存＋**每 32 次命中强制真核一遍**（`_COUNT_RESCAN_EVERY`） |
| `_note_page_added()` | 本进程落页后同步计数（＋1）与头提示 |
| `_head_hint()` | 头提示命中（目录签名＋页数＋`index.is_head()` 三重验）才给 |

改动既有函数：`_fast_head()`（改用 `_acquire_index`＋头提示，复用连接不关闭）、
`emit()`（索引连接改为复用、落页后 `_note_page_added`）。

**语义等价的三道保险**（都写进代码注释）：

- 连接复用**按线程隔离**（旧路径每发新开连接天然线程安全，缓存后每线程自己一条，等价不弱化）；
- 头提示三重验真：目录签名变、页数不符、或 `is_head` 判已有子页 → 一律作废并真查 `heads()`；
- 计数缓存**每 32 发强制真数一遍**，把「盘外手写混入」的假信窗口压到 ≤32 发。

### 语义等价验证（不是推理，是实测）

自写对表器把 **HEAD 旧实现 vs 工作区新实现**装进两个独立包，同一工作负载逐页对比：
自动定父链 30 发、显式 parents 造双分支分叉、多头下自动定父必拒、双分支各 10 发、
同字节幂等重放、ops 落库与清空、盘外补页后回退认出新头、页集指纹。

```
old==new : True          ← page_id／parents／ops／页集 sha256 全部逐条相同
```

另外 5 组对抗探针（他进程补页 / 盘外删页 / 索引删后重建 / 多头拒写 / 连写链单调）：
**6/6 PASS**。

---

## ③ 3 次读数（基线 vs 改后）

**机器负载诚实披露**：取证期间本机 load average 6.4–11.7（他席在跑 CPU 密集任务），
故读数波动较大；下表同时给出走查中的多次读数，最慢一次也远低于预算。

### 真修前基线（`git stash` 屏蔽本席改动后真跑，n=10000）

| 次 | 平均单发 | 最慢 | 连写总耗时 | 结果 |
|---|---|---|---|---|
| 1 | 15.63 ms | 1753.70 ms | 153.2 s | FAIL |
| 2 | 12.68 ms | 213.33 ms | 124.3 s | FAIL |
| 3 | 13.57 ms | 421.23 ms | 133.1 s | FAIL |

（本席首次复现红时为 10.27 / 10.76 ms——同一预算在不同负载下擦线，故「擦线 0.76ms」
的原始描述属实。）

### 真修后（3 次正式读数，n=10000，连续无干扰批次）

| 次 | 平均单发 | 最慢 | 连写总耗时 | 结果 |
|---|---|---|---|---|
| 1 | 1.26 ms | 47.30 ms | 12.3 s | OK |
| 2 | 1.29 ms | 63.57 ms | 12.7 s | OK |
| 3 | 1.30 ms | 38.58 ms | 12.7 s | OK |

**均值 1.28 ms；最慢 1.30 ms；波动 0.04 ms（±3%）。相对 10ms 预算余量 87%。**

加固（周期性真核）落地后的补充读数（高负载下 5 连跑）：

| 次 | load | 平均单发 |
|---|---|---|
| 1 | 7.61 | 2.08 ms |
| 2 | 7.45 | 1.88 ms |
| 3 | 8.30 | 1.97 ms |
| 4 | 10.21 | 2.04 ms |
| 5 | 11.68 | 1.68 ms |

**均值 1.93 ms，最大 2.08 ms，全部 <10ms。**（含一次极端干扰批 7.60ms 亦通过——
那次的「最慢 8827ms」是别的进程抢 CPU 的单点，非本席路径。）

### 负担分离：写页速度 vs 收口／检查点开销（W2 的 `checkpoint_every_batches`）

用户提醒 W2 已把 `checkpoint_every_batches` 100 → 1。为免混淆，用内存 policy 副本做分离读数
（**不改仓内 policy 文件**；均在收口段，不在写页段）：

| 口径 | 写页均值 | 收口耗时 | 收口后检查点数 |
|---|---|---|---|
| `=100`（W2 前） | 1.24 ms/发 | 846.6 ms | 0 |
| `=1`（W2 后） | 1.29 ms/发 | 965.7 ms | 1 |

**结论**：检查点只影响**收口段**（约 +120ms／批，建 1 份检查点页），
**写页速度 1.24 → 1.29ms 基本不变**（差 0.05ms 属噪声）。10k 基准读数里不含收口段
（基准只计量逐发 emit；收口在计时结束后才跑），故 W2 改动不会污染本席读数。

---

## ④ 测试末 5 行（真跑）

半页账规矩册（本席任务一的验收面）：

```
----------------------------------------------------------------------
Ran 19 tests in 25.207s

OK
```

10k 基准（任务二验收面）：

```
test_90_benchmark_10k (tests.test_page_ledger_v2_write.Benchmark10k.test_90_benchmark_10k) ... ok

----------------------------------------------------------------------
Ran 1 test in 22.611s

OK

[bench] n=10000 平均单发=1.86ms 最慢=66.70ms 连写总耗时=18.2s
```

活页账全套（`discover -p 'test_page_ledger_*.py'`）：**487 例，7 红**，
红名单**与本席改动前完全一致**（改前 8 红＝这 7 条＋benchmark；改后 7 红）——
即本席零回归，且正好消掉一件红。7 条全部**非本席**：

全套末 5 行（`experiments/rigs` 留存的 final.log 摘录）：

```
FAIL: test_legacy_line_digest_matches_old_face_on_real_ledger (test_page_ledger_signoff_pages.FormulaParityTest.test_legacy_line_digest_matches_old_face_on_real_ledger)
FAIL: test_old_check_ignores_flags (test_page_ledger_signoff_pages.Gra14UntouchedTest.test_old_check_ignores_flags)
----------------------------------------------------------------------
Ran 487 tests in 122.988s
FAILED (failures=7)
[bench] n=10000 平均单发=2.00ms 最慢=103.23ms 连写总耗时=19.7s
```

| 红 | 归属 | 证据 |
|---|---|---|
| `test_page_ledger_gate::test_40_gates_row_and_order`（33≠30 门） | **W3** | 门数变化属 W3；`git stash` 掉本席改动后同样 33≠30 |
| `test_page_ledger_migrate_signoffs` 4 条（260≠268 等） | **W1／数据漂移** | 签收计数；屏蔽本席改动后同样红 |
| `test_page_ledger_signoff_pages` 2 条（260≠268） | **W1** | 同上 |

（严格对表：未应用本席改动时跑全套 487 例＝**8 红**（上表 7 条＋benchmark）；
应用后＝**7 红**。失败集合是严格子集，无一条新增。）

---

## ⑤ 预算要不要改：**不要**（已按用户裁定顺序执行）

用户裁定（2026-12-04，原话「同意」）给的顺序是**先真修并给 3 次读数；读数已 <10ms 则
不许动预算**（不许为预防性放宽而改）。

- 真修后正式 3 次读数：1.26 / 1.29 / 1.30 ms，**均值 1.28ms**，余量 87%。
- 高负载 5 连跑：最大 2.08 ms，仍**远低于 10ms**。
- ⇒ **按裁定第 2 条，本席不动预算**。`runtime/tests/test_page_ledger_v2_write.py`
  **一字未改**（`10.0` 阈值与「10ms 预算」注释原样保留），本席 diff 不含该文件。
- **是否实际动过阈值：否。**（15ms 授权保留未用；若未来别席换底座导致真修失效，
  再按用户裁定第 1／3 条格式动它，并保留「落盘保证不得弱化」告诫。）

---

## ⑥ 偏差

1. **任务一的 tsv 未提交**：按用户补充指令第 1 条，实测零 diff，故不改不提交（不是漏做）。
2. **负载干扰**：本机 load 6.4–11.7，读数有单点尖峰（最慢一次 8827ms 系他进程抢 CPU）。
   取数已多轮重复，正式 3 次读数取的是相对连续的批次，最慢一次亦通过。
3. **`synchronous=NORMAL` 的边界**：这是索引（派生面）的持久性档位，不涉及页文件。
   若合并审阅认为索引也应保持 FULL，可把 `INDEX_SYNC_MODE` 改回 `"FULL"`——此时
   **预计回落约 1.0ms/发**（关库检查点成本回来一部分），仍在预算内，只是余量变小；
   本席按「索引可重建」的既有口径选了 NORMAL，留作合并时的一个可选拨点。
4. **W5 并行**：本席未碰 `close_batch`／`batch_key_*`／`emit_many`。本席改的既有函数只有
   `_fast_head` 与 `emit`（索引获取与落页后缓存同步两处），供合并对表。
