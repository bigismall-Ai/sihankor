# B-C2 五处核心复核＋B32 §8.4＋I5 §8.3

**结论：R17-01、R16-01、MIG-01、MIG-02 均已关闭，R19 PASS。** 六条控制写路径、受信事件页、B32 `read_checkpoint`、I5 checkpoint-ref 继续 PASS。A/B 文件未改，未跑 gates/signoff，未提交／合并／推送。

## 未关闭缺陷

无。MIG-01／MIG-02 已随 R20 关闭；后续若 A-R3 通知带来新范围，另开复验。

## 本轮定向复验

| 项 | 结论 | 读数 |
|---|---|---|
| R17-01 | **已关闭** | `test_resolve_external_replay_while_frozen_returns_ledger_frozen_without_new_event` 与 `test_explicit_device_mismatch_is_rejected_without_new_event` 各 1/1，exit=0；冻结重放现为 `ledger_frozen`，device mismatch 为 `device_mismatch`，均零新增。 |
| R16-01 | **已关闭** | 原样 `test_page_ledger_v2_write.py`：开始 `2026-12-06T09:45:07Z`，结束 `09:45:28Z`；`n=10000 平均单发=1.68ms 最慢=59.71ms 连写总耗时=16.5s`；26/26，exit=0。 |
| R19 | **PASS** | `test_page_ledger_index_cycle_guard.py` 与账本树 `851f64b8` 逐字节相同（SHA-256 双侧均 `d59f93fe1433bb46347850bc86661ca07c440edc7d4a8bb0ab5a82bb76762d6d`），30/30；`test_page_ledger_indexboot.py` 12/12。写侧新环必经待写页；无批外入边时新环只能完整落在批内，快路径成立；原有自环／两页环／祖先环／rebuild 坏页守卫均保留。store／index／writer 对 `851f64b8` 的 diff 仅包含 R16 删祖先遍历、读侧 `_is_head_exact/_head_hint` 与写侧 `_validate_replacements` 快路径，无其他行为变化。 |
| MIG-01 | **已关闭** | `writer.py:131-145` 在连接既有库前读取 `user_version`；凡 `<3` 一律 `schema_upgrade_required`，不再自动加列或恢复写。R20 startup matrix **7/7**（含纯 v1、已加 `event_type/local_seq` 的 v1，且启动前后快照不变）；W1 两项旧库启动回归各 **1/1**。 |
| MIG-02 | **已关闭** | `migrate_v3.py:1078-1098` 按 `events.id` 升序取行，以已有非空 `local_seq` 最大值加一起填 NULL；`:1296-1302` 把 NULL `local_seq` 列为完整性问题，step 8 在提交前失败并回滚，不能判 `DELIVERED`。A-R3 迁移套件 **19/19**；补充探针 **2/2**：混合值得 `[(1,7),(2,8),(3,9),(4,2)]`，强制 NULL 时返回 `FAILED/8/INTEGRITY_NONEMPTY` 且源库回滚。 |

## PASS 项

| 范围 | 结论与依据 |
|---|---|
| 六条控制写路径 | **PASS**。freeze／unfreeze／checkpoint／Z4 intent／result／compensation 均经 `Ledger.transaction()` 同一 SQLite 库、同一写者锁、同一事务；只写 `ledger_control`，不写 `events`。`PRODUCTION_UNFREEZE_ENABLED=False`。A-R2 **8/8**。 |
| 受信事件页 | **PASS**。`event_payload/serialize_event_page` 对 `CommittedPage` 只取持久 `content/content_type/page_bytes`，不重编码可变 `Event.content`；I5 marker 仅允许 `checkpoint_ref`；checkpoint_ref 跨重启同内容幂等、异内容冲突。A-R4 **5/5**，wiring E2E **13/13**。 |
| B32 `read_checkpoint(request,i1_reader)` | **PASS**。请求三字段闭集、schema 常量、opaque-ref／device 校验齐全；只调用 I1 reader；拒调用方 Checkpoint 对象；核对返回 ref／device；结果为 `i2-read-checkpoint-result/v2` 三字段闭集。适配器 **28/28**，真实核心 E2E 亦通过。 |
| I5 checkpoint-ref | **PASS**。`bind_checkpoint_ref` 只产 `schema_version/checkpoint_ref` 两字段对象；marker 写前与读后均拒绝 scope／through／inventory／内嵌控制记录，只接受该绑定对象；I5 包无 I1 读写调用或导入。A-R5 **8/8**。 |

## 测试读数

| 文件 | 通过 | 失败 | 错误 | exit |
|---|---:|---:|---:|---:|
| `runtime/tests/test_governance_ledger_core.py` | 15 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_a_r1.py` | 10 | 0 | 0 | 0 |
| `runtime/tests/test_page_ledger_store_graph_properties.py` | 29 | 0 | 0 | 0 |
| `runtime/tests/test_page_ledger_v2_write.py` | 26 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_a_r1.py::test_resolve_external_replay_while_frozen_returns_ledger_frozen_without_new_event` | 1 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_a_r1.py::test_explicit_device_mismatch_is_rejected_without_new_event` | 1 | 0 | 0 | 0 |
| `runtime/tests/test_page_ledger_index_cycle_guard.py` | 30 | 0 | 0 | 0 |
| `runtime/tests/test_page_ledger_indexboot.py` | 12 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_a_r2.py` | 8 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_migrate_v3.py` | 19 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_startup_matrix.py` | 7 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_w1.py::test_v1_database_requires_explicit_migration_without_writes` | 1 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_w1.py::test_empty_v1_database_requires_explicit_migration` | 1 | 0 | 0 | 0 |
| MIG 补充探针（混合 `local_seq`／NULL 拒交付） | 2 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_trusted_pages.py` | 5 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_wiring_e2e.py` | 13 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_device_controller_adapter.py` | 28 | 0 | 0 | 0 |
| `runtime/tests/test_step3b_core_i5_ref.py` | 8 | 0 | 0 | 0 |
| **合计** | **216** | **0** | **0** | — |

## 锁事实

- B-C2 **没有手动删除过** `teamb-test.lock`，也没有执行过手工 `rmdir`／`rm -rf` 锁目录。
- B-C2 的锁操作只有 `_shared_lock.shared_test_lock()`：入口由 helper `mkdir` 取得，退出由 helper 在 `finally` 中 `os.rmdir` 释放。
- 上次 `FileNotFoundError` 发生在八个测试模块全部跑完后的 helper 退出阶段；此时 `os.rmdir` 发现锁目录已经不存在。若 B-C2 已成功删除，该调用不会报 `FileNotFoundError`。因此事实是：**在 B-C2 本次释放尝试之前，锁目录已被其他过程移除**；B-C2 没有记录到移除者 PID／时间，不能归因于具体席位。
- 此后 B32、定向缺陷复现、I5、R17／R16 及本轮 MIG 复验均由 B-C2 通过 helper 正常取得并释放；本轮 MIG 复验结束时锁目录不存在，B-C2 未手动删除。

验证边界：唯一锁路径 `…/fix-tmp/teamb-test.lock`，使用 `_shared_lock.shared_test_lock()`；R17／R16 轮的 `HOME/TMPDIR/SIH_LEDGER_DB/SIH_LEDGER_HOME` 指向仓外 `…/fix-tmp/b-c2-r17-r16/{short,bench}/`，本轮 MIG 轮指向 `…/fix-tmp/b-c2-mig/run/` 下隔离目录。表中为各子进程实际退出码。未碰生产、未跑 gates/signoff、未提交。
