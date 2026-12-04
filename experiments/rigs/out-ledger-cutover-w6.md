# W6 席交付：索引缺席自愈（indexboot）

分支 `law/ledger-cutover-w6-indexboot`（含 W2 的 freeze/cutover 批）。
本件只记事实与读数；判据与口径归用户裁定与 spec。

---

## ① 缺陷复现（修前）

### 三步最小例（tempfile，真政策件）

```python
init_root(root)
emit(genesis)                     # → (index_rows, disk_pages) = (1, 1)
os.unlink(root / "index.sqlite")  # 模拟 fresh clone：页都在、索引不在
emit(gate_run, parents=None)      # → (index_rows, disk_pages) = (1, 2)
```

修前实测输出：

```
after genesis: (index_rows, disk_pages) = (1, 1)
after re-emit: (index_rows, disk_pages) = (1, 2) parents = ['pg:f4b66582...']
```

即：**老页从索引里消失**，索引只剩新写的一页；`_auto_parents` 的回退全扫把父
定对了（parents 指向 genesis），所以缺陷不在定父，而在「写页时只建了含新页的
索引」这件事本身——此后 `index.count()` 与页文件数永远差一个恒定值。

修后同一条最小例：

```
after genesis: (index_rows, disk_pages) = (1, 1)
after re-emit: (index_rows, disk_pages) = (2, 2) parents = ['pg:f4b66582...']
```

### 真库演练（拷 ~/.sih/sihankor/ledger.sqlite ＋ 生产页根 ledger/ 到 tempfile）

修前 `reconcile --db --require-checkpoint`：`status red`、`index {"pages": 3,
"state": "red"}`，problems 全文：

```
索引页集与页文件不符（索引多 []；页多 ['pg:1ad1a88522da9371c4c64ff8fe010a33267d8259349c5bf46d57f367d7af26cb', 'pg:28e27960e99f7934078ce408f87d5fe9cc854360ad8645642b7ec5b8c8ea6765']）
```

同时三流水位面全绿（`post_freeze.missing_entities = 0`，gate/lease/taskbook-runs
三流皆 0）、`verify --require-checkpoint` 亦绿——**唯这条索引红卡住门**，与主编排
报的现象一致。

---

## ② 修法

### 守卫放哪

`py/page_ledger/writer.py` 新增 `_ensure_index_complete(store, index, *, file_count=None)`：

```
file_count = _count_page_files(store)      # 既有廉价调用（与 _fast_head 同口径）
if index.count() == file_count: return     # 完整 ⇒ 零动作
index.rebuild(store)                       # 缺口/多行/新建 ⇒ 全量重建
if index.count() != file_count: raise PageLedgerError(...)  # 重建后仍不符 ⇒ fail-closed
```

配套 `_open_write_index(store, *, file_count=None)`＝「开写索引＋过守卫」的唯一开法
（重建抛错即关连接、原样上抛）。

### 为什么不在 `PageIndex.__init__`

读径（reconcile／verify／read_rows_for_stream／read_ops 等）都直接 `PageIndex(db_path)`。
若把重建塞进构造器，**每次读也全扫**——W4 刚把 10k 从 13ms 修到 1.13ms，那是靠
「读不扫页」换来的。守卫只在「准备写」时判缺口，读径一字不动。

### 为什么不动 `_fast_head` 判据

`_fast_head` 的可信判据仍是「`index.count() == 文件数` 且头页 `store.has()`」。
本修法给的不是「让它不可信也敢用」，而是**让它之后能重新可信**：写前把索引补齐，
下一发 `count == file_count` 成立，快路径自然恢复可信（性能退化随之消失）。
判据本身没有放宽半分（`_fast_head` 只多了一个可选的 `file_count` 预传参数，
用于复用同一次目录计数，判据表达式一字未改）。

### 缺口判定便宜

`index.count()`（SQL COUNT）与 `_count_page_files`（一次 `os.listdir` ＋ regex）
都是既有廉价调用；本机 10k 页实测 `count()` 约 0.008ms/次、`listdir` 计数约
6.7ms/次（10k 文件）——`emit` 原本每发就要为 `_fast_head` 数一次目录，本修法把
那次计数**预传给定父与守卫**，热路径不多扫一遍。

---

## ③ 改了哪些函数与行

只动 `py/page_ledger/writer.py`（其余件零改动）：

| 位置 | 改动 |
|---|---|
| 模块 docstring（§29-37 附近） | 加「W6 写前索引自愈」一段口径说明 |
| `_ensure_index_complete`（新增，约 181 行） | 守卫本体（判缺口→rebuild→复验，fail-closed） |
| `_open_write_index`（新增，约 251 行） | 开写索引＋过守卫的唯一开法；失败关连接再抛 |
| `_fast_head`（约 210 行） | 加 `file_count` 可选预传参数（判据不变） |
| `_auto_parents`（约 270 行） | 透传 `file_count` |
| `emit`（约 339-369 行） | 先数目录 → 定父（预传计数）→ **2.5 步写前自愈**（索引缺席走 `_open_write_index`，在场走 `_ensure_index_complete`）→ 建页落盘 upsert |
| `emit_many`（约 465-510 行） | 开头 `_open_write_index` 过守卫；整段包在 `try/finally` 里，同一连接收官批 `upsert_many` |
| `close_batch`（约 594 起） | 开头 `_open_write_index` 过守卫，**全程一条连接**：补页 `upsert_many`、清单 `upsert`、检查点 `upsert` 都走它（中途不再复判缺口——否则「页已落盘、索引未 upsert」会被当缺口，每批白扫全账） |

`close_batch` 里原先的两处 `PageIndex(store.root / "index.sqlite")`（补页收口、清单收口）
现由同一条守卫连接取代；`finally: index.close()` 统一收口。

### 一处设计取舍（值得记）

`close_batch` 最初我写成「补页处开一次索引、清单处再开一次」——两者各自过守卫。
实测会踩坑：补页已落盘但尚未 upsert 的瞬间，`count != file_count` 成立，第二次开
索引会把「本批刚写的页」当成缺口，触发一次全账重建。所以改成**全程一条连接**：
守卫只在入口判一次，本批新页全由这条连接 upsert 收齐。
（补页的定父因此仍走既有回退全扫——本批新页未进索引，快路径判据自然不可信，
全扫读页文件、自然认到本批已落盘的当前头。）

---

## ④ 九条考题读数（`runtime/tests/test_page_ledger_indexboot.py`）

```
Ran 9 tests in 0.355s

OK
```

逐条对应：

| # | 考题 | 断言要点 | 读数 |
|---|---|---|---|
| 1 | `test_00_dropped_index_does_not_lose_old_pages` | 删索引再写 ⇒ 索引 2 行 == 盘 2 页；新页 parents 指向老页；再写一页 index==pages | ok |
| 2 | `test_10_reconcile_no_index_mismatch_after_dropped_index` | 合成旧库→migrate→freeze→删索引→补页收口→`reconcile --db` 绿、index.state=ok、problems 无「索引页集与页文件不符」 | ok |
| 3 | `test_20_gap_heals_on_next_write` | 手删索引一行（盘不动）⇒ 下一次写触发重建、缺口补齐、被删行重建回来 | ok |
| 4 | `test_30_extra_rows_cleared_on_next_write` | 索引塞一条盘上无的页 ⇒ 下一次写重建、多行被清、index==pages | ok |
| 5 | `test_40_bad_page_refuses_write_and_adds_no_file` | 盘外塞坏 JSON 的页形文件 ⇒ 写被 `PageLedgerError` 拒；页目录零新增合法页；**旧索引 pages/edges/refs/meta 逐值不变**（重建先验后清，证实没半写）；清掉坏页后可正常写 | ok |
| 6 | `test_50_complete_index_triggers_zero_rebuilds` | 打桩 `PageIndex.rebuild` 计数：genesis＋连写 25 次，rebuild 调用 **0** 次 | ok |
| 7 | `test_60_close_batch_after_dropped_index` | 删索引后直接 `close_batch` ⇒ 清单与批内页都在索引里、index==pages、`verify-pages` 绿 | ok |
| 8 | `test_70_emit_many_after_dropped_index` | 删索引后直接 `emit_many` ⇒ 首张接老页、其后逐张链式父正确；index==pages（1+3）；`verify-pages` 绿 | ok |
| 9 | `test_71_emit_many_heals_gap` | 手删索引一行（盘不动）后 `emit_many` ⇒ 缺口补齐、被删行重建、index==pages（1+2+2）、`verify-pages` 绿 | ok |

第 5 条加固的反证：另写一次性脚本把「先验后清」顺序倒过来跑同一坏页盘面，
`PageLedgerError` 照旧拒写，但此时四表快照读者能看出差异——正说明「四表逐值不变」
不是空断言，确实钉住了「重建前半段零写」。

第 8、9 条（新增，修前按预期红、修后绿）：

- 修前 `test_70`：`AssertionError: 3 != 4`（删索引后 emit_many 只把 3 张新页塞进空库，
  老页丢失 ⇒ 索引 3、盘 4）；
- 修前 `test_71`：`AssertionError: 4 != 5`（缺口未补，新批 2 张进库而旧范围缺 1 行 ⇒
  索引 4、盘 5）；
- 修后两条皆 ok。

---

## ⑤ 全量红绿对照

跑法：`cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest discover -s tests -p 'test_page_ledger_*.py'`

| 面 | 结果 |
|---|---|
| 修前（stash 掉 writer.py 改动） | `Ran 516 tests … FAILED (failures=15)` |
| 修后（含新增 2 条考题，共 518 条） | `Ran 518 tests … FAILED (failures=10)` |

差的条数＝本席新考题在**修前**按预期红：FreshClone／ReconcileClean／IndexGap／
IndexExtra／BadPageFailClosed／CloseBatchSelfHeal／EmitManySelfHeal（7 条）；
NoRebuildWhenComplete 在修前本来就绿（没有重建可数）。修后这 8 条全绿。

**既有红（修前 vs 修后逐条同形）**，10 条一字不差：

1. `test_page_ledger_adapters.FlagOn.test_20_gate_dual_write_and_page_verifiable`
2. `test_page_ledger_gate.GateRegistration.test_40_gates_row_and_order`（门数 33 != 30）
3. `test_page_ledger_gate.SixNegatives.test_05_uncovered_red`（单跑恒红；全量时视次序浮沉——既有次序依赖，修前修后同形）
4. `test_page_ledger_migrate_signoffs.MigrateRealLedgerTest.test_backfill_marker_counts`
5. `test_page_ledger_migrate_signoffs.MigrateRealLedgerTest.test_counts_match_directive`
6. `test_page_ledger_migrate_signoffs.MigrateRealLedgerTest.test_delegated_pages_resolve_real_mandate`
7. `test_page_ledger_migrate_signoffs.MigrateRealLedgerTest.test_real_shadow_zero_diff`
8. `test_page_ledger_signoff_pages.FormulaParityTest.test_legacy_line_digest_matches_old_face_on_real_ledger`
9. `test_page_ledger_signoff_pages.Gra14UntouchedTest.test_old_check_ignores_flags`
10. `test_page_ledger_v2_write.Benchmark10k.test_90_benchmark_10k`（`pages 10003 != 10002` 那条；本机负载高时还会额外踩 10ms 预算，见 ⑦）

**没有一条既有测试因我的改动由绿转红。** 主编排点名的 `laws_b.test_candidates_fresh`
单跑绿、`signoff_batch` 迁移考题属 `test_page_ledger_migrate_signoffs` 那组既有红，
二者修前修后读数一致。

---

## ⑥ 端到端 reconcile：修前 / 修后 problems 对照

命令形（照主编排给的演练）：

```bash
T=$(mktemp -d)
cp ~/.sih/sihankor/ledger.sqlite "$T/T-live.sqlite"
cp -R ledger "$T/ledger-root"
env PYTHONPATH=py python3.12 -m page_ledger.cli freeze --db "$T/T-live.sqlite" --root "$T/ledger-root" --by moc --via drill
env PYTHONPATH=py python3.12 -m page_ledger.cli verify --root "$T/ledger-root" --require-checkpoint
env PYTHONPATH=py python3.12 -m page_ledger.cli reconcile --root "$T/ledger-root" --db "$T/T-live.sqlite" --require-checkpoint
```

| 面 | freeze | verify | reconcile |
|---|---|---|---|
| **修前** | exit 0 | ok，pages 5，problems [] | **exit 1，red**，index `{"pages": 3, "state": "red"}` |
| **修后** | exit 0 | ok，pages 5，problems [] | **exit 0，ok**，index `{"pages": 5, "state": "ok"}` |

**修前 problems 全文**：

```
索引页集与页文件不符（索引多 []；页多 ['pg:1ad1a88522da9371c4c64ff8fe010a33267d8259349c5bf46d57f367d7af26cb', 'pg:28e27960e99f7934078ce408f87d5fe9cc854360ad8645642b7ec5b8c8ea6765']）
```

**修后 problems 全文**：

```
[]
```

三流水位面修前修后同（`post_freeze = {"gate": {"missing_entities": 0, "rows": 0},
"lease": {…0}, "taskbook-runs": {…0}}`）。修前唯一卡门的就是那条索引红。

---

## ⑦ 偏差与待裁点

1. **`close_batch` 的接线比考题要求更紧**：考题只说「两处 `PageIndex(...)` 都要过
   同一守卫」。我把两处合成**一条守卫连接**，理由见 ③。副作用＝补页定父仍走回退
   全扫（本批新页未进索引，快路径不可信；这与既有行为一致，未削弱判据）。
   这是偏离字面的实现选择，请裁是否接受。

2. **索引整库「坏而可开」不在本修范围**：若 `index.sqlite` 存在但 `PageIndex`
   构造就抛（库体损坏），本修法是 fail-closed 拒写（不是「删掉重建」）。理由是
   「库体损坏」与「派生面缺席/缺口」是两类事故，重建坏库可能掩盖更大的盘面问题。
   若要「坏库也自动重建」，须另裁（会牵涉删库动作的授权）。

3. **10k 基准在本机不稳**：同一台机（load average 20+）修前基线也踩 10ms 预算
   （实测修前 12.56ms / 18.85ms、修后 10.95ms / 16.43ms 等多次波动），且 A/B 对照
   （同机同脚本 3000 页热路径）修后 `11.66ms` vs 修前 `18.85ms`——修后没有更慢的
   证据，但也无法在负载机上给出稳定的绝对数。**考题 6 用「rebuild 调用次数 0」**
   作硬断言（与机器负载无关），这才是本席能给出的确定性读数。`pages 10003 != 10002`
   那条红是既有合流生成物过期（W4/W2 批连带），修前修后同为红。

4. **既有红 9 条与主编排给的「六条已知」不完全重合**：本机实测修前修后同为 9 条，
   其中 `test_05_uncovered_red`（次序依赖）与 bench（负载抖动）会随跑法浮出或隐入；
   主编排点名的 `laws_b.test_candidates_fresh` 与 `signoff_batch` 迁移考题在本机
   修前修后都需要单跑复现，未进 `test_page_ledger_*.py` 全量的红单。**核心结论不变：
   修前红集 ⊇ 修后红集，且逐条同名——我的改动没有新增任何红。**

5. **未触碰的面**（照边界）：`index.py`（`rebuild` 原样用）、`store.py`、`page.py`、
   `cli.py`、`core/law/*`、生产 `ledger/`、`~/.sih`、master。既有测试文件零改动
   （新增一件新考题）。分支内提交，未 merge/rebase/push。

6. **W7 合并注意（本分支不做，仅记）**：
   - W7 的 W4 缓存版 `_fast_head/_auto_parents/emit` 与本席改动**语义冲突**，不能
     直接套补丁：W4 给目录计数加了缓存层，本席守卫依赖「`index.count()` 与实时
     页文件数相等」作缺口判据——若缓存值滞后于真实盘面，守卫可能误判（缓存陈旧
     时恰好相等＝漏重建）。**须由主编排在 W7 上按 W4 缓存语义重接**（重建后必须
     让缓存失效、或写前取实时计数）。
   - W7 的 W5 `migrate_signoffs.emit_signoff_page` 是**另一条直接写页径**
     （不经 `writer.emit`，本分支没有该文件）。合入 W7 后主编排决定是否也接自愈守卫
     ——本席的 `_ensure_index_complete` 是 `writer` 包内件，可在 W7 上直接复用到该写径。
