# B24 账本底座同步与仓外持久根复跑（2026-12-06）

## 结论

按 ZCode 机械清单，从 wave4 提交 `851f64b8bf7a73f51d7b3ca84e2f5adbe05554ae` 同步账本线文件；清单 **45/45 SHA-256 一致**。B27 仓外持久根 runner 复跑 B24 原 31 件账本测试：**31/31 文件、325/325 测试全绿，exit 全 0**。

## 同步与校验

- 清单：`experiments/rigs/ledger-migration-rehearsal/cutover-2026-12-06/zcode/b24-sync-list.txt`。
- 44 件按提交写入并逐件复核；`py/page_ledger/read.py` 本来同 SHA，按清单跳过。
- `runtime/tests/test_page_ledger_e2e.py` 目标 SHA 为 `6401d86b65eba3f734c71b6874e5023f7b2da391265b84e0f2ed59c0eaac5fc9`，与清单一致；源提交已含拓扑序写页，不需另加回旧两行。
- 六个 A 核心文件未列入清单、未触碰。

## 仓外持久根复跑

- 外部根：`/Users/moc/workspaces/SiAgent/experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-b24-rerun/`。
- `SIH_LEDGER_DB`、`SIH_LEDGER_HOME`、`HOME`、`TMPDIR`、`SIH_TEST_TMP_ROOT` 全部指向该仓外持久根；runner 逐件断言不得逃逸到系统临时目录。
- 共享锁 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock`：持锁单进程串行，结束已释放。
- 首轮仓内临时根曾在第 31 件报 `lease-explicit.ndjson` 未生成；本次仓外持久根复跑同件 16/16 OK。

| # | 文件 | Ran | Exit | 结果 |
|---:|---|---:|---:|---|
| 1 | `test_ledger_recovery_generation.py` | 9 | 0 | OK |
| 2 | `test_ledger_state_failclosed.py` | 12 | 0 | OK |
| 3 | `test_ledgerdb_backup_guard.py` | 15 | 0 | OK |
| 4 | `test_ledgerdb_import_archive_atomicity.py` | 3 | 0 | OK |
| 5 | `test_ledgerdb_import_archive_order_properties.py` | 5 | 0 | OK |
| 6 | `test_ledgerdb_import_archive_path_fence.py` | 6 | 0 | OK |
| 7 | `test_ledgerdb_import_archive_validation.py` | 10 | 0 | OK |
| 8 | `test_ledgerdb_import_path_fence.py` | 6 | 0 | OK |
| 9 | `test_ledgerdb_payload_json_properties.py` | 3 | 0 | OK |
| 10 | `test_ledgerdb_readonly_path_fence.py` | 7 | 0 | OK |
| 11 | `test_ledgerdb_redstop_fence.py` | 14 | 0 | OK |
| 12 | `test_ledgerdb_writable_path_fence.py` | 7 | 0 | OK |
| 13 | `test_page_ledger_archive_read_properties.py` | 11 | 0 | OK |
| 14 | `test_page_ledger_archive_write_fence.py` | 7 | 0 | OK |
| 15 | `test_page_ledger_cli_auth_matrix.py` | 23 | 0 | OK |
| 16 | `test_page_ledger_db_input_fence.py` | 6 | 0 | OK |
| 17 | `test_page_ledger_freeze_recovery.py` | 9 | 0 | OK |
| 18 | `test_page_ledger_graph_properties.py` | 6 | 0 | OK |
| 19 | `test_page_ledger_index_atomicity.py` | 3 | 0 | OK |
| 20 | `test_page_ledger_index_cycle_guard.py` | 30 | 0 | OK |
| 21 | `test_page_ledger_index_rebuild_atomicity.py` | 3 | 0 | OK |
| 22 | `test_page_ledger_migrate_api_auth_fence.py` | 9 | 0 | OK |
| 23 | `test_page_ledger_migrate_api_input_fence.py` | 6 | 0 | OK |
| 24 | `test_page_ledger_path_fence.py` | 16 | 0 | OK |
| 25 | `test_page_ledger_read_merge.py` | 30 | 0 | OK |
| 26 | `test_page_ledger_reindex_auth.py` | 4 | 0 | OK |
| 27 | `test_page_ledger_retire_marker_fence.py` | 5 | 0 | OK |
| 28 | `test_page_ledger_store_graph_properties.py` | 29 | 0 | OK |
| 29 | `test_page_ledger_store_path_fence.py` | 11 | 0 | OK |
| 30 | `test_recovery_generation_event_uid.py` | 4 | 0 | OK |
| 31 | `test_writer_dual_write_contract.py` | 16 | 0 | OK |
| **合计** | **31 件** | **325** | **全 0** | **全 OK** |

逐件日志位于上述外部根的 `01-<test_stem>/test.log` 至 `31-<test_stem>/test.log`。

## 未覆盖项

- `test_page_ledger_v2_write`：**未覆盖**，不在 B24 原 31 件内，未擅自扩大。
- `test_ctx_batch9_locator`：**未覆盖**，不在 B24 原 31 件内，未擅自扩大。

## 边界

未碰生产 `/Users/moc/.sih/`，未跑 gates/signoff，未提交、合并、推送或代签；未改 A 核心六文件、wave4/Team A 树或 tasks/progress。
