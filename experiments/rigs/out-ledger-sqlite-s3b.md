# S3b · 台账 SQLite 化（运行账切库）· 施工微批报告

- 仓：SiAgent/sihankor　分支：law/ledger-sqlite-s3b　基线：53c87e6（＝master HEAD，开工前对表一致）
- 席：mcode cli（M 席）　日期：2026-12-02
- 裁定原话：「台账需要优化，并行推进是常态」「台账进sqlite，用数据库排队事务来管理」

## 一、前因

S1（53c87e6 之前）已把台账底座建起来：`py/ledgerdb.py`＋`core/law/ledger-policy.toml`（流声明
gate／lease／taskbook-runs／signoffs，库路走 `SIH_LEDGER_DB` 环境变量优先，事务只追加＋哈希链，
旧账逐行导入对表）。但**读者一行未切**——taskbook 的运行账仍写文件
`core/law/taskbook-runs.ndjson`：并行派工/并行收稿都往同一个文件尾追加，既无事务也无排队，
撞行/半行/丢行都没有任何机械面兜着。用户裁定的「并行推进是常态」与「用数据库排队事务来管理」
在运行账这一本账上没有落地。

本批＝S3b：**只切 taskbook 运行账这一本账的读写**，其余四本账与所有其他面一行不动。

## 二、设计落地（定死项逐条对表）

| 定死项 | 落地 |
| --- | --- |
| 默认账读写改走 SQLite 流 `taskbook-runs` | `py/taskbook.py` 新增 `_is_default_runs_path`／`_runs_db`／`_ensure_legacy_imported`／`_load_runs_db` 四件；`load_runs`／`append_run_event` 在默认路径上分流 |
| 旧文件只读史＋首次自动 `import_legacy`（幂等） | 流为空（`count_events('taskbook-runs')==0`）且旧账在盘 ⇒ `import_legacy`；导入后流非空 ⇒ 不再导（天然幂等，`dedup_key=legacy:taskbook-runs:<行号>` 兜底） |
| `load_runs(path, policy)` 保留显式临时路径的文件读法 | 非默认路径原逻辑逐字不动；既有考题（`test_taskbook2`／`test_lease_cancel`／`test_dispatch_contract`／`test_p0_model_snapshot`）零改即绿 |
| `append_run_event(draft, path, policy)` 默认路径 → `ledgerdb.append_event(conn,'taskbook-runs',draft['event'],draft['run_id'],payload=draft)` | 同口径落库（`kind`＝事件型、`entity_key`＝run_id、`payload`＝整行、`ts`＝行内 ts）；字段/事件闭集校验**原处不动**（切库不放宽纪律） |
| 调用点一律改走上述两函数 | dispatch／collect／runs／cancel／failure_circuit／close 的落账与读账全部经 `load_runs`／`append_run_event`，无另写补丁 |
| 不碰 `py/lease.py`／`py/enforcement_registry.py`／`py/roadmap_view.py`／`py/ledgerdb.py` | 四个文件零改动（`git diff --stat` 只出 `py/taskbook.py`＋新考题件） |
| 旧账文件一字不改 | 交付后 `git status` 干净：`core/law/taskbook-runs.ndjson` 仍 167 行、字节未变 |

**默认账的判定口径（本批定死）**：路径等于本仓 `ROOT/policy["runs"].path` ⇒ 默认账 ⇒ 走库；
其余（显式临时路径、他仓账）⇒ 走文件。理由两条：既有考题用「沙箱仓＋同相对路径」造临时账
（`repo/core/law/taskbook-runs.ndjson`），若按相对路径尾部认默认会把既有考题全改写；且台账流
`taskbook-runs` 是**本仓账**的声明，他仓账不混进本仓流。

## 三、迁移读数（实测）

- 旧账：`core/law/taskbook-runs.ndjson` 167 行（46 dispatched／73 collected／27 merged／18 expired／3 cancelled），
  逐行过字段闭集与事件闭集：**零多键、零缺键、零越闭集**（写侧迁移不撞校验）。
- 空库＋旧账在盘 ⇒ 首次读自动导入：流 167 行，`verify_chain('taskbook-runs')` **绿（空红单）**，
  再读仍 167 行（不重复）。
- 库读面与文件读面对表：事件计数逐项相同（46/73/27/18/3），逐单折叠（dispatched→collected→merged 等）一致。

## 四、三条验收（照抄读数）

**命令1**（题面给的 `tests.test_taskbook_gate_fix` 仓内不存在——git 全史无此文件，按等效路径改走
`tests.test_taskbook_merge_gate`；受阻协议「改走／等效路径」）：

```
cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_taskbook_runs_db tests.test_taskbook2 tests.test_taskbook_merge_gate 2>&1 | tail -n 3
→ Ran 22 tests … OK (skipped=1)
```
> 补跑（运行账邻接面）：`tests.test_lease_cancel tests.test_taskbook_profile tests.test_taskbook_close_base`
> → `Ran 23 tests in 1.373s / OK`。

**命令2**：

```
cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_ledgerdb tests.test_lease tests.test_b88b_intent_bench_binding 2>&1 | tail -n 3
→ Ran 68 tests in 5.224s / OK
```

**命令3**（临时库路径下）：

```
env SIH_LEDGER_DB=/tmp/s3b_cmd3.sqlite PYTHONPATH=py <PY312> py/taskbook.py runs
→ 运行账：台账库 /tmp/s3b_cmd3.sqlite（流 taskbook-runs）（167 行）
  dispatched：46  collected：73  merged：27  expired：18  cancelled：3
  …（逐单折叠与文件面逐字一致）
→ {"tool": "taskbook", "op": "runs", "status": "ok", …}
```

**基线红原文（实现前，`git stash push -- py/taskbook.py` 后跑新考题件）**：

```
FAIL: test_05_bad_rows_and_out_of_closure_still_red (tests.test_taskbook_runs_db…test_05…)
AssertionError: [] is not true : 越闭集／坏行没被拒载
Ran 5 tests in 0.027s
FAILED (failures=3)
```
> 三红即三处「切库前没有的事」：默认账写不进库（旧实现写文件、旧文件被改）、默认账读不到库行、
> 库侧坏行/越闭集不被拒载。**注**：该次先红跑（旧实现走文件写）把仓内旧账污染了 3 行，当场
> `git checkout -- core/law/taskbook-runs.ndjson` 复原；考题件随后补上「旧账护栏」（setUp 存原字节、
> cleanup 还原），保证坏实现也不污染仓内旧账。

## 五、偏差如实段

1. **验收命令1 的模块名对不上**：题面写 `tests.test_taskbook_gate_fix`，仓内无此文件（`git log
   --all --diff-filter=D` 亦无删除史）。按受阻协议改走等效路径 `tests.test_taskbook_merge_gate`
   （合并闸＋运行账邻接面）。未编造该模块的输出。
2. **先红基线是「回退实现后跑」录的**，不是「实现前」：新考题件与实现同批落盘，无法在实现前存在。
   用 `git stash` 回退 `py/taskbook.py` 制造等价「实现前」盘面，录得上节原文。
3. **跨仓 dispatch/collect 的账仍落他仓文件**：`--repo` 指向他仓时，账路径不是本仓默认路径 ⇒ 走文件。
   本批流声明只覆盖本仓账，跨仓流另议（不在本批边界内）。
4. **collect 末尾那笔「运行账行落盘」提交变空操作**：旧账文件不再变 ⇒ `git add/commit -- <账路径>`
   无改动可提交（git 报 nothing to commit）。合并收尾五步本身不受影响（账行已落库），但台账那笔
   随跑提交自此不再产出 commit —— 属预期（账在库里，不再是文件随跑行）。
5. **库读面的行号语义变了**：红单里的「第 N 行」现在是流内序号（seq），不是文件行号；文案未改
   （仍称「第 N 行」），但 N 的含义随源变。可接受，不影响判读。

## 六、风险

1. **lease 的「在跑会话」面仍读文件（降级，真实缺口）**：`py/lease.py::_session_stopped` 读
   `core/law/taskbook-runs.ndjson` 找 dispatched 行。切库后新派单行只进库、不进文件 ⇒ 该面**看不到
   新会话**，取消租约时「在跑会话」判定退化为「已停」。本批边界明令不碰 lease，故如实记此缺口；
   建议下一批把 lease 的运行账读取面也接库（lease-policy 已有 `taskbook_runs_path` 接线点）。
2. **库落盘面与 git 面分离**：账在 `~/.sih/sihankor/ledger.sqlite`（或 `SIH_LEDGER_DB`），不在仓内 ⇒
   换机/删库即失账（哈希链可验但不可复）。旧账文件仍在仓内作只读史，可重新导入。
3. **并发写**：靠 SQLite 写锁排队（`busy_timeout=5000ms`＋`BEGIN IMMEDIATE`），沿用 S1 底座，未新造阈值。
   高并发下仍可能撞 `database is locked`——底座按 fail-closed 报错，不静默重试丢行。
4. **首次导入的坏行**：旧账若有坏行，`import_legacy` 整本拒载（fail-closed）⇒ 默认账读面直接红。
   本仓旧账实测零坏行，但换仓/换账时需先验旧账。

## 七、变更清单

| 文件 | 改动 |
| --- | --- |
| `py/taskbook.py` | 新增四件切库工具函数（`_ledgerdb`／`_is_default_runs_path`／`_runs_db`／`_ensure_legacy_imported`／`_load_runs_db`）；`load_runs` 默认路径分流到库；`append_run_event` 默认路径落库（闭集校验原处不动）；`cmd_runs` 读面标注库来源；件首 docstring 补三期面说明 |
| `runtime/tests/test_taskbook_runs_db.py` | 新增（S3b 考题面五型：写路径／读路径／迁移／显式临时路径／负例），含旧账护栏 |
| `core/law/taskbook-runs.ndjson` | **零改动**（只读史；字节与行数与基线一致） |
| `py/ledgerdb.py`／`py/lease.py`／`py/enforcement_registry.py`／`py/roadmap_view.py`／`core/law/*.toml` | **零改动** |

提交：`feat: ledger-sqlite-s3b 运行账切库——DB写读＋旧账自动导入`（钩子真跑，**未** `--no-verify`；
未 push、未并 master）。
