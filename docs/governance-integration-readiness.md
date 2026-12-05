# Governance Integration Readiness（V1 适配器准备）

- 日期：2026-12-05
- 状态：**`BLOCKED_PENDING_V04_SIGNOFF`**
- 生产状态：`production_writes_authorized=false`
- 本批只新增 Team B 适配准备包、契约测试与本文档；不实现 Team A M-A1～M-A5，不做最终跨团队接线，不合并、不推送、不碰生产。
- 追加权威：`CCR-ZCODE-DIRECTION-CORRECTION-002.md`（用户单人批准）与 `PRODUCTION-PREDECISIONS.md` §4（独立验收＋独立收工后立即恢复生产写）。

## 1. 为什么做

Team A 的 v0.4 公开面尚未签核，Team B 又不能提前 import/call 尚不存在的 API。因此先把未来接口边界写成可检查的 Protocol 和数据契约，用 fake adapters 验证正例与可杀负例；等 v0.4 schema、golden、测试矩阵和三方签核齐备后，再替换 fake 为真实实现。

## 2. M-A1～M-A5 协议接缝

| 未来公开面 | Team B Protocol | 数据契约 | 本批 fake |
|---|---|---|---|
| M-A1 有效 COMMITTED 投影导出 | `CommittedProjectionSource` | `RawEventRow`、`CommittedPage`、`EventRecord`、`Inventory`、`EventPackage` | `FakeProjectionSource` |
| M-A2 设备级冻结 | `DeviceController` | `FreezeRequest`、`FreezeReceipt`、`ControlRejectionReceipt` | `FakeDeviceController` |
| M-A3 Checkpoint 单一权威 | `CheckpointAuthority` | `CheckpointRequest`、`Checkpoint`、`CheckpointReceipt`、`CheckpointControlRef` | `FakeCheckpointAuthority` |
| M-A4 完整 AppendEnvelope 与真实事务 | `LedgerEventAppender` | `AppendEnvelope`、`AppendReceipt`、`DeviceEventRef` | `FakeLedgerAppender` |
| M-A5 GrantConsumer 两流程 | `GrantConsumer`、`ConsumptionControlStore`、`RecoverySwitch` | `Grant`、`AuthorizationRequest`、`ConsumeResult`、intent/result/compensation 控制记录 | `FakeGrantConsumer`、`FakeConsumptionControlStore`、`FakeRecoverySwitch` |

Team B 另拥有 `DecisionClaimV2` 的版本化 slot/conclusion/supersedes 规范；Team A 未来只运输规范字节。`DecisionClaimTransport` 与 `FakeDecisionClaimTransport` 只验证运输，不解释 I4 业务规则。

## 3. 失败关闭规则

- v0.4 schema、golden、独立解码器、测试矩阵、provider 契约、Z7 manifest/依赖清单/五层门单命令或三方签核缺任一件，`assess_readiness()` 返回 `BLOCKED_PENDING_V04_SIGNOFF`。
- 未解决 UNKNOWN、pending APPLYING、孤儿 resolution、非法状态链、缺父、重复父、重复业务身份、跨设备行均拒绝导出。
- `AppendRequest.device != writer_id`、冻结态新业务写、同 op_id 异内容、冻结状态不可读均失败关闭。
- Checkpoint ref 的作用域是**单设备数据库持久唯一**；package_ref/inventory_ref 的作用域是**单次对账请求**，不承诺跨重启或跨离线副本全局唯一。
- accepted 控制回执保留首次 `created_at/control_seq`；rejected/timeout/unconfirmed 统一使用独立 `control-rejection-receipt/v1`。
- injected GrantConsumer 与 manual Grant 回调互斥；无真实 `transaction()` 不进入生产流程。
- rollback 只有显式返回 `True` 且补偿控制记录可靠提交才算确认；False、None、异常、超时、崩溃均为 `compensation_unknown`。
- DecisionClaim schema/golden 未齐时，冲突门失败关闭，不返回干净报告。

## 3.1 方向更正 002 与生产写恢复

- 唯一人类批准者是用户；OpenCode 是 requester 与 executor；mcode CLI 是独立 acceptor，模型 `minimax-m3.1-flash`。
- `required_approvals=1`、`high_risk_approvals=1`，provider 描述为 `human-single-approval`；不要求第二个人类。
- `acceptor != approver` 保留；独立验收不是第二次批准。
- 一次性、范围绑定、有效期、消费一次、失败关闭、三盏灯与外部 provider 不降级全部保留。
- mcode CLI 独立验收通过并独立收工后，在授权窗口／范围内，通过生产哨兵、写者锁、DB holder、页账、master 五项机器预检，即立即恢复生产写；无需第二次人类批准。任一失败不得恢复。

## 4. 补充裁定 001 覆盖

| 裁定 | 本批覆盖 |
|---|---|
| R1 冻结期 Checkpoint 允许 | fake 验证冻结态不变、`ΔBusiness=0`、`ΔControls=1` |
| R2 ALLOW×blocked 合法但只 quarantine | `BlockedAcceptanceFact` 验证三灯全 false、gate=BLOCKED |
| R3 unfreeze 由集成层验权 | `UnfreezeCoordinator` 先验真实 I3 Grant/人工批准证明，I1 只留痕；false/unknown/过期/错 control_seq 不调用 I1 |
| R4 event_type 旧值不得猜 | readiness 要求签核版 `event-type-migration-map.json`；投影缺 event_type 直接失败 |
| R5 Z4 复用同一 ledger_control | 所有 Z4 `ControlReceipt.authority` 固定为 `i1.ledger_control`，action 为 intent/result/compensation |
| R6 DecisionSlot 归 Team B | I1 只运输不透明字节/引用；本包定义 Team B `DecisionClaimV2` |
| R7 Checkpoint 与 package/inventory ref 分域 | `CHECKPOINT_REF_SCOPE=single_device_database`；`PACKAGE_REF_SCOPE=single_reconcile_request` |
| R8 拒绝/超时独立回执 | `ControlRejectionReceipt` 与 accepted-only Freeze/Checkpoint receipt 分离 |
| R9 provider/Z7 工件与单命令 | readiness 强制要求 provider v0.4 contract/golden、Z7 target manifest、dependency manifest、five-layer gate 单命令 |
| R10 写增量统一 | `WriteDelta(business, controls, files)`；Checkpoint 与补偿测试显式断言业务/控制增量 |

## 5. 测试

唯一验收命令（使用指定 OS 围栏 runner）：

```bash
python3 /Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py \
  --start /Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration/runtime/tests \
  --pattern test_governance_integration_readiness.py \
  --timeout 300
```

本批结果：**49 tests OK**，`child_process_count=1`，`returncode=0`，`timed_out=false`。

覆盖：真实 runtime-checkable Protocol、fake 正例、有效 COMMITTED 投影、Checkpoint control ref、设备冻结、AppendEnvelope 回执、GrantConsumer 两流程、DecisionClaim v2 运输、缺工件、错误类型、UNKNOWN、补偿不明、R1～R10 补充裁定与零 Team A/零密码学 import 边界。

## 6. 当前边界

- `FINAL_WIRING_STATUS = BLOCKED_PENDING_V04_SIGNOFF` 保持不变。
- `PRODUCTION_UNFREEZE_ENABLED = False`；生产 unfreeze 仍需真实验权链路实现并测试。
- 本包不 import `governance_ledger/governance_auth/governance_recovery`，也不调用其尚不存在的 v0.4 API。
- fake 通过只证明契约接缝自洽，不证明 Team A v0.4 已实现或已签核。
- 独立 CCR golden 解码已复跑通过：18 tests OK；直接引用外部权威工件，未改 schema／golden，未放宽解码器。
