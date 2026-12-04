# out-ledger-cutover-w2 —— 冻结＋水位线（W2 席交付报告）

> 席：W2（冻结＋水位线＋搬账口径）。分支 `law/ledger-cutover-w2-migration`，基线 `master 757ab31f`。
> 授权：用户裁定 2026-12-04「冻结＋水位线（冻结前只进档案，冻结后条条有页）」＋同日批准
> `checkpoint_every_batches` 100→1。本文是给 W3（诚实门）的接线依据。

---

## ① 为什么改（死锁）

活页账 v2 时期有两套互相打架的口径，形成闭合死锁：

| 口 | 在哪 | 主张 |
|---|---|---|
| 迁移 | `py/page_ledger/migrate.py` | 旧行只导成 JSONL 档案＋一张 `genesis` 锚页，**不逐条进页** |
| 对表 | `py/page_ledger/cli.py::_streams_compare` | 旧库 **live 行没页即红**，只豁免 `origin=legacy` |
| 退役 | `retire-old` | 要求两本**零差**才许退 |

生产实测（`~/.sih/sihankor/ledger.sqlite`，只读现算，1332 行）：

```
stream         legacy   live   合计
gate            380     451    831
lease           184     115    299
taskbook-runs   175      27    202
signoffs          0       0      0        （签收流走 v2 signoff 页，不在此面）
```

575 条 live 行（451＋115＋27＋生产又有新增 → 现算 843＋306＋202＝1351）**永远补不上页**，
旧库永远退不了。这就是死锁。

### 1b. 生产锚悬空（用户实测补充，已成设计输入）

- 生产页根 `ledger/` 里那张 `genesis`（`pg:1ad1a885…`）声明
  `archive_root = ar:e0350737…`、`archive_page_count = 991`。
- 该档案**在盘上不存在**：`ledger/` 下无 `archive/`，`~/.sih/sihankor/` 只有 sqlite。
  全仓 grep 该 root 唯一命中就是这张 genesis 页自己。
- 即：生产锚指向一个不存在的旧快照（991 行，早于当前 1351 行）。

**设计处置**（不改那张 genesis 页一个字节、不碰生产 `ledger/`）：

- 新 `cutover` 页把旧 `genesis` 当**史锚**（`refs` 里记 `page:<genesis_id>`），新档案取代它；
- `verify` / `reconcile` 的 `detail.archive_check` 把这张悬空史锚**点名**进
  `dangling_history`（附 `state=missing`），但默认**不判红**（内容寻址页不可改、只追加；
  严格模式 `--require-archive` 时升级为红）。

---

## ② 新口径定义

一句话：**冻结那一刻之前的全部旧行只进档案＋锚页；冻结之后的行必须条条有页。**
分界线＝`cutover` 页上的三流水位。

- **档案面**（`seq ≤ watermark.max_seq`）：只核两条——
  ① 条数（`rows`）；② 该流旧库链末行哈希（`last_hash`）。**不要求有页**。
- **活动面**（`seq > watermark.max_seq`）：每实体必须有页、行面与终态须与页账相等，
  缺一即红。
- **无 `cutover` 页而旧库在场**：退回逐实体比（兼容影子期），`detail` 明标
  `"no_watermark": true`，交 W3 门判红。旧库已退役（`<db>.retired` 在场）则不再索取水位页。
- 放弃 v2 的 `origin=legacy` 豁免（临时口径，本批退役）。

### 2b. 判据修订：`checkpoint_every_batches` 100 → 1（用户 2026-12-04 批准）

原值 100 与台账门冲突：门跑 `verify --require-checkpoint`，判「已收口批的页必被某
检查点覆盖」（`checkpoint.uncovered`）；100 意味着收口后第 1～99 个批还没被覆盖 ⇒ 每批
假红。改 1 后 `close_batch` 每次收口即落一张合并检查点，**覆盖与收口同步**；门口径一字
不弱化。这是**判据修订**（数据件改、writer 只求值），影响面＝所有走 `close_batch` 的批
（gate 单行批／lease 生命周期批／taskbook run 批）。代价读数见 §⑤。

---

## ③ 改了哪些文件

| 文件 | 改动 |
|---|---|
| `core/law/ledger-policy.toml` | 新增 `[page].cutover_kind = "cutover"`；新增 `[page.kinds.cutover]`（control／human_by=true／semantic=`archive_root`／public＝`{archive_root,archive_page_count,frozen_at,watermarks}`）；`checkpoint_every_batches` 100→1（注释写理由＋批准日） |
| `py/page_ledger/policy.py` | `KINDS` 15→16（加 `cutover`）；新增 `CUTOVER_STREAMS`／`WATERMARK_KEYS` 闭集；`PAGE_KEYS` 加 `cutover_kind`（13→14 标量）；指针校验加 `cutover_kind`；`[pending]` 段不动 |
| `py/page_ledger/migrate.py` | 新增 `stream_watermarks`／`latest_cutover`／`cutover_watermarks`／`archive_check`／`freeze`；复用既有 `_iter_rows`／`_write_archive`（未另起灶）；docstring 补冻结口径 |
| `py/page_ledger/cli.py` | 新子命令 `freeze`（`--db/--root/--archive/--by/--via/--refreeze`）；`_streams_compare` 改水位口径（档案面／活动面分判、`no_watermark` 标、弃 legacy 豁免）；`_db_stream_rows` 加 `with_chain`（带 seq/hash）；`verify`／`reconcile` 加 `--archive/--require-archive` 与 `detail.archive_check`；`retire-old` 报告加 `frozen_face`／`active_face` 两行读数 |
| `py/page_ledger/extverify.py` | 快照 [page] 键闭集加 `cutover_kind`；指针校验加 `cutover_kind`（外验同口径） |
| `runtime/tests/test_page_ledger_cutover.py` | **新文件**，20 例（正例／负例／幂等／史锚／CLI／水位 API） |
| `runtime/tests/test_page_ledger_policy.py` | kind 闭集 15→16；新增 `cutover_kind`／`cutover` 规则断言；`merge_modes_and_human_by` 加 cutover；`checkpoint_every_batches == 1` |
| `runtime/tests/test_page_ledger_migrate.py` | 未改（既有断言与新口径不冲突，全绿） |

**新增 `[page]` 标量键 1 个**：`cutover_kind`。理由＝W3/外验要机械认「哪张是水位线页」，
用指针键比硬编码字符串干净。**影响面已一次改齐**：`policy.PAGE_KEYS`、
`extverify.SNAPSHOT_PAGE_KEYS`、两处指针校验循环、`export.policy_snapshot`（自动带全键、
无需改）。**没有**新增 `[page]` 的其它控制指针（batch 形 `batch:cutover:<ts>:<档案前缀>`
＋立即 `close_batch` 落清单，避开了「加 control 指针键」）。

---

## ④ 接口合同（给 W3 诚实门直接接线）

### 4.1 `freeze` 命令

```
python3 -m page_ledger.cli freeze --db <old.sqlite> --root <dir> [--archive <file>]
                                  [--by <name>] [--via <tool>] [--refreeze]
```

- 只读开旧库（URI `mode=ro`），三流各算水位 `{rows, legacy_rows, max_seq, last_hash}`。
- 档案**真写**：默认 `<旧库同目录>/archive/epoch-<ts>-<档案内容前12hex>.ndjson`（仓外，不入 git）。
- 写 `cutover` 页锚住 `archive_root`＋三流水位，`parents`＝当时全部头，`batch`＝
  `batch:cutover:<ts>:<archive_root前12hex>` 并**立即收口**（清单＋合并检查点）。
- 幂等：水位／档案全同＝复用（`reused:true`，不叠账）；水位变了＝**拒**（须显式
  `--refreeze`，旧 cutover 留史、新页接后）。
- fail-closed：旧库缺件／流缺／链坏／档案异字节／页账不合规 ⇒ 一律抛错（退出 1）。

stdout 末行 JSON（`status=ok|red`）：

```json
{"tool":"page-ledger","status":"ok","detail":{
  "db":"…","root":"…","reused":false,
  "archive":"…/archive/epoch-20261204T134106Z-5ee74945d00a.ndjson",
  "archive_root":"ar:sha256(档案字节)","archive_page_count":1351,
  "frozen_at":"2026-12-04T13:41:06Z",
  "watermarks":{"gate":{"stream":"gate","rows":843,"legacy_rows":380,"max_seq":1351,"last_hash":"…"},
                "lease":{…},"taskbook-runs":{…}},
  "post_freeze":{"gate":{"rows":843},"lease":{"rows":306},"taskbook-runs":{"rows":202}},
  "cutover":"pg:…","manifest":"pg:…","checkpoint":"pg:…","supersedes":["pg:<genesis>"]
}}
```

### 4.2 `reconcile --db` 的关键 detail 字段（W3 逐字对接）

```
detail.watermark = {"present": true|false, "page": <cutover pg:…|null>, "retired": bool}
detail.streams[<stream>] = {
  "db_rows": int, "page_rows": int,
  "watermark": {"max_seq": int, "rows": int, "legacy_rows": int, "last_hash": str},
  "archive":    {"rows": int, "problems": [...]},      # seq ≤ max_seq，只核条数/last_hash
  "post_freeze":{"rows": int, "missing_entities": int},# seq > max_seq，须条条有页
  "legacy_only_entities": int,
  "problems": [...]
}
detail.streams[<stream>]["no_watermark"] = true      # 仅无 cutover 页的兼容期
detail.archive_check = {
  "state": "ok"|"red",
  "anchors":[{page_id,kind,archive_root,archive_page_count,state:present|missing|root_mismatch|bad_root,historical,path,count_ok,note?}],
  "dangling_history":[{page_id,kind,archive_root,state}],   # 史锚悬空：点名不判红
  "problems":[...], "candidates":[{path,sha256,rows,problems}]
}
detail.problems = [ … 全账红单（含档案面/活动面/archive_check 红）… ]
```

**判红口径（W3 照此定档）**：
- `detail.problems` 非空 ⇒ 红；
- 有 `cutover` 页时：`watermark.present=true`；
- 无 `cutover` 页而旧库在场：任一 `streams[*].no_watermark==true` ⇒ 红（影子期兼容，W3 判）；
- `archive_check.state=="red"` ⇒ 红（**cutover 锚**悬空/异字节/坏形）；
- `archive_check.dangling_history` 只点名史锚悬空（生产那张 genesis），**默认不判红**；
  要升级为红用 `verify --require-archive`。

### 4.3 `retire-old`

```
python3 -m page_ledger.cli retire-old --root <dir> --db <old.sqlite> [--streams …] [--by n] [--via t]
```

复用同一口径：只看**冻结后活动面零差**即可退。报告含两行读数：
`detail.frozen_face = {stream: rows}`、`detail.active_face = {stream: rows}`。零差写 `<db>.retired`。

### 4.4 `verify` / `reconcile` 档案可解析（给诚实门）

```
python3 -m page_ledger.cli verify --root <dir> [--require-checkpoint]
                                  [--db <old.sqlite>] [--archive <file> ...]
                                  [--require-archive]
```

- `detail.archive_check` 四态（present／missing／root_mismatch／bad_root）。
- 档案候选面＝显式 `--archive` ＋ `--db` 旁 `archive/` ＋ 旧库缺省位
  （`[db].default_path`／`SIH_LEDGER_DB`）旁 `archive/` ＋ 页根旁 `archive/`。
  页上不写档案路径（路径会泄绝对路径、撞导出禁词），可解析性靠「候选哈希 vs 页上 root」。

### 4.5 覆盖口径（门侧）

判据修订后 `checkpoint_every_batches=1`：**每批收口即落一张检查点**，覆盖与收口同步。
**门侧不要再想「等第 100 批」**——覆盖判定照旧一字不弱化（`checkpoint.uncovered` 不变）。

---

## ⑤ 端到端读数（临时目录，旧库副本 1351 行）

演示脚本摘要（临时库 ＋ 临时页根，`--archive` 落仓外临时目录）：

| 步 | 命令 | 末行 JSON 关键读数 | exit |
|---|---|---|---|
| 1 迁移 | `migrate --db old.sqlite --root ledger --archive archive/epoch-0.ndjson` | `rows:1351, streams:{gate:843,lease:306,taskbook-runs:202}, archive_root:ar:5ee74945…` | 0 |
| 2 冻结 | `freeze --db old.sqlite --root ledger --by moc` | `reused:false, cutover:pg:2d08a2ab…, archive_root:ar:5ee74945…, count:1351, checkpoint:pg:790c62ec…, manifest:pg:994b5acb…, supersedes:[pg:<genesis>]` | 0 |
| 3 验账 | `verify --root ledger --require-checkpoint` | `status:ok pages:4 checkpoints:1 problems:0 archive_check:ok` | 0 |
| 4 对表 | `reconcile --root ledger --db old.sqlite` | `status:ok problems:0 watermark.present:true`；gate `{db:843, archive.rows:843, post_freeze.rows:0}` | 0 |
| 5 造行 | 旧库 append 1 gate live 行（未双写） | — | — |
| 6 对表 | `reconcile --root ledger --db old.sqlite` | `status:red problems:5`；`gate post_freeze={rows:1, missing_entities:1}`；红单：`gate：冻结后 live 行在旧库而页账缺（1 实体）：['pf1']` | 1 |
| 7 补页 | `writer.emit + close_batch`（同形 gate 页） | — | 0 |
| 8 对表 | `reconcile …` | `status:ok problems:0`；`gate post_freeze={rows:1, missing_entities:0}` | 0 |
| 9 再冻 | `freeze`（水位已变、无 --refreeze） | `status:red`：`旧库水位已变（冻结后又长了行）——拒冻（fail-closed）：先补页，或显式 --refreeze` | 1 |
| 10 退役 | `retire-old --root ledger --db old.sqlite` | `status:ok`；`frozen_face:{gate:843,lease:306,taskbook-runs:202}`；`active_face:{gate:1,lease:0,taskbook-runs:0}`；`MARKER_OK` | 0 |

补充读数：

- **幂等**：同水位再 freeze ⇒ `reused:true`，`cutover` 不变，页数不变（4→4）。
- **档案缺席**（删 archive/）：`verify` ⇒ `state:red`，红单 `锚页 pg:<cutover>（cutover）档案缺席（锚悬空）`。
- **生产账**（`--root ledger`，未改一字节）：`status:ok`，`archive_check.state:ok`，
  `dangling_history` 恰 1 条＝生产那张悬空 `genesis`（`state:missing`）。
  `--require-archive` 时该史锚升级为红。

### 5b. `checkpoint_every_batches` 1 vs 100 代价读数（50 批，每批 1～3 页）

| 键值 | 账本页文件总数 | 检查点数 | 写 50 批耗时 | verify --require-checkpoint 耗时 | verify 结果 |
|---|---|---|---|---|---|
| **1**（新） | 200 | 50 | 0.959 s | **0.253 s** | 绿（exit 0） |
| 100（旧） | 150 | 0 | 0.768 s | 0.213 s | **红（exit 1）**（未覆盖） |

结论：每批建检查点使 verify 从 0.21 s→0.25 s（+约 0.04 s），**远低于 1 秒阈值**；
页文件数多 50 张（检查点自身），属预期。代价可接受，**不把键改回 100**。

---

## ⑥ 测试末 5 行

`cd runtime && PYTHONPATH=.:../py python3.12 -m unittest discover -s tests -p 'test_page_ledger_cutover.py' -v`

```
test_60_cli_freeze_ok_then_refuse ... ok
test_61_cli_freeze_missing_args_usage ... ok
test_62_cli_freeze_missing_db_usage ... ok
test_70_stream_watermarks_shape ... ok
test_71_missing_db_refused ... ok
----------------------------------------------------------------------
Ran 20 tests in 0.600s

OK
```

全簇 `test_page_ledger_*.py`：`Ran 508 tests in 185.976s / FAILED (failures=10)`。

**如实记录：10 红分三类，全部与本次改动无冲突或为已批准判据修订的必然结果**：

| # | 测试 | 性质 |
|---|---|---|
| 1 | `test_page_ledger_gate.GateRegistration.test_40_gates_row_and_order` | **既有维护类红，不属本批**：门数 33 vs 断言 30（W3 地盘） |
| 2 | `test_page_ledger_v2_write.Benchmark10k.test_90_benchmark_10k` | **既有维护类红，不属本批**：10k 基准 10.2ms>10ms（W4 地盘） |
| 3-6 | `test_page_ledger_migrate_signoffs.MigrateRealLedgerTest.*`（4 例） | **既有维护类红，不属本批**：候选面/真实签收账行数漂移（W1 地盘） |
| 7-8 | `test_page_ledger_signoff_pages.{FormulaParityTest,GRA14…}`（2 例） | **既有维护类红，不属本批**（旧签收账 268 vs 260，W1 地盘） |
| 9 | `test_page_ledger_gate.SixNegatives.test_05_uncovered_red` | **已批准判据修订（100→1）的必然结果**：`seed_closed` 先 `close_batch`（现在自动建一张检查点）再 `checkpoint` 建第二张、然后测试删掉**其中一张**——仍有一张覆盖在，故 verify 绿（原 100 时只有一张可删）。**回退 100 即绿（已实测证）** |
| 10 | `test_page_ledger_adapters.FlagOn.test_20_gate_dual_write_and_page_verifiable` | **已批准判据修订（100→1）的必然结果**：断言 `page_count()==3`，现 gate 单行批收口顺带建一张检查点 ⇒ 4。**回退 100 即绿（已实测证）** |

第 9/10 两例在边界外文件（`test_page_ledger_gate.py`／`test_page_ledger_adapters.py`），
**不属我可改范围**；我按用户令「不许自行把键改回去」保持 `=1`，并把这两例列为
**待 W3/W4 侧更新断言的待办**（修法很轻：第 9 例删掉两张检查点里的一张或改断言语义；
第 10 例 `page_count()` 期望改成 `4` 或「≥3 且含一张 checkpoint」）。

`test_page_ledger_cutover.py`（新）20/20 绿；`test_page_ledger_policy.py` 36/36 绿；
`test_page_ledger_migrate.py` 9/9 绿；`test_page_ledger_extverify.py` 21/21 绿。

---

## ⑦ 偏差与待裁点

**已获批准，不再列为待裁**：
- `checkpoint_every_batches` 100→1（用户 2026-12-04 原话「同意」）。代价读数见 §5b，
  verify 0.25 s（<1 s 阈值），**不把键改回去**。

**待裁点（需 W3/W4/用户知情）**：

1. **边界外两例断言需随修订更新**（§⑥ 第 9/10）——`test_page_ledger_gate.py::test_05_uncovered_red`
   与 `test_page_ledger_adapters.py::test_20`。这是判据修订的直接后果，非逻辑缺陷；
   修法见上。**建议由 W3 门批或适配器维护方顺手改断言语义**，我不越界。
2. **10k 基准叠加影响**：`test_90_benchmark_10k` 本就 10.2 ms 超 10 ms（既有红），
   `=1` 使每批多一张检查点、写路径更重——**与 W4 的 10k 读数可能叠加影响**。我不改
   W4 测试与阈值（越界），如实标记：若 W4 重跑读数继续变差，需把该阈值与本次修订一并重估。
3. **生产 `ledger/` 尚未真正冻结**：本批只在临时目录验证全链；生产那张悬空 `genesis`
   保持原样（按令不动）。真正上线需用户批一次「对生产旧库跑 freeze ＋ 把档案落
   `~/.sih/sihankor/archive/`」——`.gitignore` 无需加行（档案默认已在仓外、生产页根外）。
   报告结论：**档案默认落位＝仓外**（旧库同目录 `archive/`），不入 git。
4. **旧锚史口径的严格度**：`dangling_history` 默认只点名不判红。若 W3 诚实门要「零悬空」，
   用 `--require-archive` 即可升级为红（已实现）；是否把该旗设为门默认＝W3/用户裁。

**未做（越界或非本批）**：
- 未改 `py/page_ledger/{writer,store,index,checkpoint}.py` 内部逻辑（只读；未新增只读工具函数）。
  注：`freeze` 复用 `close_batch`（其内部按政策键自动建检查点），我未改 writer。
- 未改 `py/gates.py`、`core/law/gate-wiring.toml`（W3 的）、`migrate_signoffs.py`、
  `signoffs.ndjson`、`signoff-approval-scope.toml`（W1 的）、`generated/`。
- 未写 `~/.sih`、未改生产库、未碰生产 `ledger/`（全部测试临时目录／临时库）。
