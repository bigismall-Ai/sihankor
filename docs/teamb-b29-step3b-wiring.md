# B29 step3B 接线工程清单

- 日期：2026-12-06
- 状态：**step3B-only 代码／测试已放行；生产、正式 cutover、提交／合并／推送未放行。**
- 结论：B 队独占的三项接线缝已实现并跑绿；账本核心适配与正式翻开关逐项留在待办，不提前最终接线。

## 一、B 队独占可直接实现（本轮已落）

| 文件／函数 | 改什么 | 对应测试 | 缺省关闭开关 |
|---|---|---|---|
| `py/governance_integration/readiness.py::resolve_artifact_root`；`__init__.py` 导出 | 显式 `--artifact-root` 优先；否则只读环境变量 `SIH_GOVERNANCE_V04_ARTIFACT_ROOT`；未设置即 `None`，不改变 readiness 判定 | `runtime/tests/test_b29_step3b_wiring.py::ArtifactRootResolutionTests`（缺省 off、环境回退、显式优先） | `SIH_GOVERNANCE_V04_ARTIFACT_ROOT`，缺省空 |
| `py/governance_integration/verify_readiness.py::_scratch_base`、`verify_readiness(scratch_root=...)`、`_parser`、`main` | 新增 `--scratch-root`：在受保护根之外建持久 scratch 基目录，单次运行子目录用完即删；scratch 落在 repo／artifact／protected root 内直接红，不创建 | 同文件 `ReadinessScratchTests`（持久基目录复用并清理、保护根内拒绝） | `--scratch-root`，缺省 `None`＝旧临时目录行为 |
| `py/governance_provider_adapter/router.py::provider_v4_enabled`、`build_authorization_router`；`__init__.py` 导出 | 新增 provider v0.4 组合工厂：关时只返 manual router 且不碰外部 provider；开时强制外部 provider、打开真实 `AdapterSlot`，失败即抛，外部失败不回退 manual | 同文件 `ProviderRouterTests`（flag 值、关态零调用、开态真实 slot、缺 provider、失败不回退） | `SIH_GOVERNANCE_PROVIDER_V04`，缺省 off |

## 二、需 A 队账本核心配合（B 只写适配器，不改核心）

| 接线目标 | A 队核心文件／接口需求 | B 队落点／函数 | 对应测试／开关 |
|---|---|---|---|
| `LedgerEventAppender` | `py/governance_ledger/contracts.py::{AppendRequest,Event}` 现缺 `event_type` 与稳定设备内 `events_id/local_seq`；`py/governance_ledger/writer.py::Ledger` 需暴露真实 `transaction()` 上下文。两字段未补前不得猜映射 | 新适配器 `to_append_request(envelope)`、`append(envelope)`、`preview_next_ref(...)`、`transaction()`；跨设备 parent、content_type、state 逐项校验 | 新增 `test_step3b_ledger_appender_adapter.py`；工厂开关 `SIH_GOVERNANCE_V04_WIRING` 缺省 off |
| `CommittedProjectionSource` | `py/governance_replica/exporter.py::LedgerPackageExporter.export` 目前产 v1 package，且上游 `Event` 缺 `event_type/local_seq`；需 A 先对齐 v2 字段或给出稳定映射 | 新适配器 `export_package(request)`：OpaqueRef→package/inventory ref，UNKNOWN／APPLYING／孤儿 resolution 失败关闭 | 新增投影适配器正负例；同一缺省 off 开关 |
| `DeviceController`／`CheckpointAuthority` | `py/governance_replica/freeze.py::ReplicaFreezer` 只有 freeze，缺 unfreeze 与 I1 单权威 checkpoint／control_seq；需 A 提供真实控制账接口 | 新适配器 `freeze/unfreeze/is_frozen`、`write_checkpoint/read_checkpoint`；拒绝回执保持独立六字段形 | 新增控制适配器测试；生产 unfreeze 仍保持 `PRODUCTION_UNFREEZE_ENABLED=False` |
| `GrantConsumer`／`RecoverySwitch` | `py/governance_auth/contracts.py::Grant` 只有回调，缺持久 exactly-once consumer／control store；`py/governance_recovery/protocol.py::RecoveryProtocol.switch` 返回 `SwitchResult`，需 A 明确原子 `commit_active` 与 integration `SwitchReceipt` 的映射 | 新适配器 `consume/rollback`、`commit_active`；intent→consume→result＋business 同事务，失败不重试、不回滚 ACTIVE | 新增消费／恢复适配器测试；缺省 off |
| B24 核心同步 | `py/ledgerdb.py` 的 `connect_ro`、`import_archive` 全 JSON payload、recovery_generation；`py/page_ledger/read.py` 与 Team A 定稿逐字节一致 | B24 独占，B29 不改 | B24 两套测试；不属于 B29 直做范围 |

## 三、必须等进一步放行（不提前最终接线）

| 放行后动作 | 文件／函数 | 前置条件 |
|---|---|---|
| 正式 readiness cutover：把活跃 artifact root 绑到候选根并生成 C1／E1／CUT／REV／F3B | `py/governance_integration/verify_readiness.py::main`；消费者 readiness 配置 | S1 三方签核＋R1 step3B-only release／窗口；本清单不授权写这些执行件 |
| 翻开 provider 生产路由并接真实 consumer 调用点 | `py/governance_provider_adapter/router.py::build_authorization_router`；实际 consumer 入口 | S1／R1＋真实 consumer 归属确认；仅翻 `SIH_GOVERNANCE_PROVIDER_V04=1` 不算完成接线 |
| 活页账正式切读／双写／退役旧库 | `py/taskbook.py::_load_rows_default`、`py/lease.py::_load_rows_default/_runs_db_dispatched`、`py/enforcement_registry.py::_load_rows_default`；writer 三流适配器 | S1／R1＋生产窗口＋B24/B28 预检；只翻 `SIH_PAGE_LEDGER=1`／`SIH_PAGE_LEDGER_READ=1`，代码已有缺省 off |
| 生产写、提交、合并、推送、代签 | `/Users/moc/.sih/`、git、签核件 | 均未放行；`FINAL_WIRING_STATUS=BLOCKED_PENDING_V04_SIGNOFF` 保持不变 |

## 四、验证与边界

- 持共享锁、单进程串行：`env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -m unittest -v tests.test_b29_step3b_wiring tests.test_governance_provider_adapter tests.test_governance_integration_readiness` → **134 tests，OK**。
- 追加 `tests.test_b25_no_production_path_writes` → **7 tests，OK**；`git diff --check` 通过。
- 未跑 gates/signoff，未碰生产 `/Users/moc/.sih/`，未改 B20 runner、`py/ledgerdb.py`、B24 两套测试、B27 修复文件、wave4/Team A 树或 tasks/progress；未提交／合并／推送／代签。
- 锁事件如实记：首次测试前锁目录已存在，脚本未 `set -e` 而继续并由 trap 删除该旧锁；随后以 `set -e` 重新取得锁完成上述 134 项复跑，锁已释放。
