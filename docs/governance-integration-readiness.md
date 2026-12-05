# Governance Integration Readiness（V1 适配器准备）

- 日期：2026-12-05
- 状态：**`BLOCKED_PENDING_V04_SIGNOFF`**
- 生产状态：`production_writes_authorized=false`
- 本批只新增 Team B 适配准备包、防假绿探针、机器判定 CLI、契约测试与本文档；不实现 Team A M-A1～M-A5，不做最终跨团队接线，不合并、不推送、不碰生产。

## 1. 为什么做

Team A 的 v0.4 公开面尚未签核，Team B 又不能提前 import/call 尚不存在的 API。因此先把未来接口边界写成可检查的 Protocol 和数据契约，用 fake adapters 验证正例与可杀负例；等 v0.4 schema、golden、测试矩阵和三方签核齐备后，再替换 fake 为真实实现。

本批同时补齐红测 harness 的防假绿面：工件存在不等于实现存在，退出码为 0 不等于契约通过，fake adapter 不得被当作 V1 readiness 证据。

## 2. 人工授权口径（方向更正 002）

当前授权模式以 `CCR-ZCODE-DIRECTION-CORRECTION-002.md` 为准：

| 角色 | 当前身份 |
|---|---|
| 工单创建／执行 | OpenCode |
| 唯一人类批准者 | 用户本人 |
| 独立验收者 | mcode CLI（`minimax-m3.1-flash`） |
| 冲突裁决 | ZCode |

- `required_approvals=1`，`high_risk_approvals=1`。
- provider 描述为 `human-single-approval`。
- 不需要第二个人类批准者；独立验收是执行后的独立机器复核，**不是第二次批准**。
- `acceptor != approver` 继续保留：批准者是用户，验收者是 mcode CLI，两者不冲突。
- 一次性工单、范围绑定、有效期、消费一次、失败关闭、三盏灯分离全部保留。
- 外部 provider 失败不得静默退回人工模式。

`HumanApprovalPolicy` 与 `FakeHumanApprovalProvider` 只定义和测试上述接缝；fake 不是生产实现，也不是 readiness 证据。

### 2.1 验收通过后的生产写恢复（PRODUCTION-PREDECISIONS §4）

- mcode CLI 独立验收通过并完成独立收工后，立即恢复生产写入；不需要用户第二次人类批准。
- 恢复必须仍在已授权的停写窗口／授权范围内。
- 生产哨兵、写者锁、DB holder、页账、master 预检必须全部通过；V1/V2 与 v0.4 签核也必须齐备。
- 任一验收、收工、窗口、范围或预检失败，机器判定 `RESUME_BLOCKED`，不得恢复。
- `resume_authorized` 从属于真实 readiness：工件、签核、探针或独立零写任一未过，即使 resume 证据自报全绿，也必须为 `false`。
- `ResumeAuthorizationEvidence` 只记录机器证据；本批不执行生产恢复，`production_writes_authorized=false` 不变。

## 3. M-A1～M-A5 协议接缝

| 未来公开面 | Team B Protocol | 数据契约 | 本批 fake |
|---|---|---|---|
| M-A1 有效 COMMITTED 投影导出 | `CommittedProjectionSource` | `RawEventRow`、`CommittedPage`、`EventRecord`、`Inventory`、`EventPackage` | `FakeProjectionSource` |
| M-A2 设备级冻结 | `DeviceController` | `FreezeRequest`、`FreezeReceipt`、`ControlRejectionReceipt` | `FakeDeviceController` |
| M-A3 Checkpoint 单一权威 | `CheckpointAuthority` | `CheckpointRequest`、`Checkpoint`、`CheckpointReceipt`、`CheckpointControlRef` | `FakeCheckpointAuthority` |
| M-A4 完整 AppendEnvelope 与真实事务 | `LedgerEventAppender` | `AppendEnvelope`、`AppendReceipt`、`DeviceEventRef` | `FakeLedgerAppender` |
| M-A5 GrantConsumer 两流程 | `GrantConsumer`、`ConsumptionControlStore`、`RecoverySwitch` | `Grant`、`AuthorizationRequest`、`ConsumeResult`、intent/result/compensation 控制记录 | `FakeGrantConsumer`、`FakeConsumptionControlStore`、`FakeRecoverySwitch` |

Team B 另拥有 `DecisionClaimV2` 的版本化 slot/conclusion/supersedes 规范；Team A 未来只运输规范字节。`DecisionClaimTransport` 与 `FakeDecisionClaimTransport` 只验证运输，不解释 I4 业务规则。

## 4. 失败关闭规则

- v0.4 schema、golden、独立解码器、测试矩阵、provider 契约、Z7 manifest/依赖清单/五层门单命令、方向更正 002 或三方签核缺任一件，`assess_readiness()` 返回 `BLOCKED_PENDING_V04_SIGNOFF`。
- 未解决 UNKNOWN、pending APPLYING、孤儿 resolution、非法状态链、缺父、重复父、重复业务身份、跨设备行均拒绝导出；`UNKNOWN→COMMITTED/ABORTED` 必须带非空 `manual_confirmation` 人工确认引用，否则 `manual_confirmation_required`。
- `AppendRequest.device != writer_id`、冻结态新业务写、同 op_id 异内容、冻结状态不可读均失败关闭。
- Checkpoint ref 的作用域是**单设备数据库持久唯一**；package_ref/inventory_ref 的作用域是**单次对账请求**，不承诺跨重启或跨离线副本全局唯一。
- accepted 控制回执保留首次 `created_at/control_seq`；rejected/timeout/unconfirmed 统一使用独立 `control-rejection-receipt/v1`。
- injected GrantConsumer 与 manual Grant 回调互斥；无真实 `transaction()` 不进入生产流程。
- rollback 只有显式返回 `True` 且补偿控制记录可靠提交才算确认；False、None、异常、超时、崩溃均为 `compensation_unknown`。
- DecisionClaim schema/golden 未齐时，冲突门失败关闭，不返回干净报告。
- 人工批准只要求用户一人；重复消费、越范围、过期、验收者与批准者同人均失败关闭。

## 5. `verify_readiness` CLI

命令形：

```bash
env PYTHONPATH=py python3 -m governance_integration.verify_readiness \
  --artifact-root /path/to/v0.4-artifacts \
  --signoff /path/to/signoff.json \
  --repo-root /path/to/sihankor \
  --resume-evidence /path/to/resume-evidence.json
```

`--resume-evidence` 可选；提供后，CLI 同时执行生产写恢复机器判定。证据必须声明 `minimax-m3.1-flash` 独立验收与独立收工、原始用户单人批准引用、窗口／范围引用，以及生产哨兵、写者锁、DB holder、页账、master 预检全通过。任一缺失即 `RESUME_BLOCKED` 并非零退出；readiness 本身未过时，`resume_authorized=false` 且 `resume_authorization.missing` 首项为 `readiness:<state>`。不提供该证据时 `resume_authorized=false`，但不影响单纯的 V1 适配器接线判定。

未提供 `--artifact-root`、缺少 v0.4 工件、缺少或错误签核、命令不存在、命令未真实执行、命令身份／输出证据不符、结构化结果不符、HEAD 变化或独立零写测量失败时，CLI 均输出机器 JSON 并以非零退出。独立零写在执行前复制受保护文件基线，执行后逐字节比较；同尺寸、同 mtime 的改写也会进入 `changed_files`。`READY_FOR_V04_WIRING` 只表示“允许进入适配器接线”，不表示最终接线完成；`final_wiring_status` 始终为 `BLOCKED_PENDING_V04_SIGNOFF`。

机器 JSON 必含：

- `artifact_status`：工件、签核与 harness 状态；
- `human_approval_policy`：单人批准与独立验收口径；
- `resume_authorized`／`resume_authorization`：生产写恢复证据、缺失项与 `second_human_approval_required=false`；
- `expected_state`／`expected_reason` 与 `actual_state`／`actual_reason`；
- `write_assertions`：每个探针的期望／实际业务、控制、文件、生产写增量；
- `command_identity`：探针输出中的 `case_id/argv/cwd/implementation_kind/implementation_evidence` 与 harness 声明是否逐项一致；
- `command_existence`：命令是否存在；
- `real_execution`：是否真实启动子进程、身份是否匹配、超时与子进程数；
- `exit_codes`：每个探针的真实退出码；
- `head`：执行前后 HEAD；
- `snapshots`：执行前后文件快照；
- `independent_zero_write`：执行前副本与执行后文件逐字节比对＋git HEAD/status 的独立零写测量；
- `commands`：逐探针的结构化判定。

`redtest-harness-v0.4.json` 必须声明 `schema_version=redtest-harness/v0.4`、`implementation_kind=real`、非空 `implementation_evidence` 和非空 `commands`。每个命令必须给出 `expected_state`、`expected_reason`、`expected_exit_code` 与完整 `write_assertions`，并在 stdout 最后一行输出包含 `state`、`reason_code`、`write_assertions`、`command_identity` 的 JSON。`command_identity` 必须逐项回显该命令的 `case_id/argv/cwd/implementation_kind/implementation_evidence`；只打印预期状态 JSON、没有身份绑定证据的命令不得 PASS。`implementation_kind=fake` 固定返回 `BLOCKED_FAKE_IMPLEMENTATION`，不得 PASS。

## 6. 防假绿与负例覆盖

所有负例先跑同夹具正对照，并同时断言状态、原因码和写增量，不只检查退出码。

| 场景 | 正对照 | 负例期望 |
|---|---|---|
| 缺 schema/golden | 完整 DecisionClaim schema/golden 可解码 | `DecisionClaimUnavailable` |
| 缺 signoff | 三方签核齐备 | `BLOCKED_PENDING_V04_SIGNOFF` |
| 错误类型 | 合法 AppendEnvelope 追加成功 | `invalid_envelope_type` |
| UNKNOWN | 外部 APPLYING＋COMMITTED 投影成功 | `unresolved_external_unknown`；UNKNOWN→终态缺确认引用 `manual_confirmation_required` |
| 补偿不明 | 消费＋业务写提交成功 | `COMPENSATION_UNKNOWN/compensation_unknown` |
| ALLOW×blocked | production ALLOW 正向灯 | quarantine、三灯全 false、gate=BLOCKED |
| 冻结期 Checkpoint | 冻结期新 Checkpoint 允许 | 新业务写 `ledger_frozen`；Checkpoint `ΔBusiness=0/ΔControls=1` |
| ref scope 混用 | Checkpoint 与 package/inventory 分域 | schema/golden 作用域互换即红 |
| event_type 缺失 | 显式 event_type 可用 | `event_type must be a non-empty string` |
| 重复身份/op_id | 唯一业务身份可导出 | `duplicate_stream_seq`／`duplicate_op_id` |
| fake 实现 | 真实子进程＋身份绑定输出＋零写 | `BLOCKED_FAKE_IMPLEMENTATION`；只打印预期 JSON 也红 |
| 假退出码 | 退出码 0 且结构／身份正确 | 退出码 0 但状态/原因/写增量/命令身份错误即红 |
| 偷写保护目录 | 独立零写测量通过 | 执行前副本逐字节比对发现新增、删除或同尺寸同 mtime 改写即红 |
| 生产写恢复 | readiness 全绿＋mcode 验收＋收工＋窗口／范围＋全部预检通过 | readiness 或任一预检失败 `RESUME_BLOCKED`，不要求第二次人类批准 |

## 7. 补充裁定 001 覆盖

| 裁定 | 本批覆盖 |
|---|---|
| R1 冻结期 Checkpoint 允许 | fake 验证冻结态不变、`ΔBusiness=0`、`ΔControls=1` |
| R2 ALLOW×blocked 合法但只 quarantine | `BlockedAcceptanceFact` 验证三灯全 false、gate=BLOCKED |
| R3 unfreeze 由集成层验权 | `UnfreezeCoordinator` 先验真实 I3 Grant/人工批准证明，I1 只留痕；false/unknown/过期/错 control_seq 不调用 I1 |
| R4 event_type 旧值不得猜 | readiness 要求现行 `event-type-registry-v1.json`、`legacy-event-type-map-v1.json` 及两份对应 schema；投影缺 event_type 直接失败 |
| R5 Z4 复用同一 ledger_control | 所有 Z4 `ControlReceipt.authority` 固定为 `i1.ledger_control`，action 为 intent/result/compensation |
| R6 DecisionSlot 归 Team B | I1 只运输不透明字节/引用；本包定义 Team B `DecisionClaimV2` |
| R7 Checkpoint 与 package/inventory ref 分域 | `CHECKPOINT_REF_SCOPE=single_i1_device_database`；`PACKAGE_REF_SCOPE=single_reconcile_request`；CLI 机械拒绝作用域互换 |
| R8 拒绝/超时独立回执 | `ControlRejectionReceipt` 与 accepted-only Freeze/Checkpoint receipt 分离 |
| R9 provider/Z7 工件与单命令 | readiness 强制要求 provider v0.4 contract/golden、Z7 target manifest、dependency manifest、five-layer gate 单命令 |
| R10 写增量统一 | `WriteDelta(business, controls, files)`；Checkpoint 与补偿测试显式断言业务/控制增量 |

## 8. 测试

唯一验收命令（使用指定 OS 围栏 runner）：

```bash
python3 - <<'PY'
import importlib.util
import sys
from pathlib import Path
runner = Path('/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py')
code = Path('/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-v1-prep')
spec = importlib.util.spec_from_file_location('v1_readiness_fenced_runner', runner)
module = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(module)
module.CODE = code
sys.argv = [str(runner), '--start', 'runtime/tests', '--pattern', 'test_governance_integration_readiness.py', '--timeout', '300']
raise SystemExit(module.main())
PY
```

本批结果：**69 tests OK**，`child_process_count=1`，`returncode=0`，`timed_out=false`。

覆盖：真实 runtime-checkable Protocol、fake 正例、有效 COMMITTED 投影、Checkpoint control ref、设备冻结、AppendEnvelope 回执、GrantConsumer 两流程、DecisionClaim v2 运输、缺工件、错误类型、UNKNOWN、补偿不明、R1～R10 补充裁定、方向更正 002 单人批准、fake 实现防假绿、机器 JSON、真实子进程、命令身份／输出证据绑定、结构化断言、执行前副本逐字节零写测量（含同尺寸同 mtime 改写）、UNKNOWN→终态人工确认引用，以及 readiness 从属的 mcode 独立验收／收工生产写恢复证据和五项预检失败负例。

## 9. 当前边界

- `FINAL_WIRING_STATUS = BLOCKED_PENDING_V04_SIGNOFF` 保持不变；最终接线仍被 v0.4 签核门阻断。
- `PRODUCTION_UNFREEZE_ENABLED = False`；生产 unfreeze 仍需真实验权链路实现并测试。
- 本包不 import `governance_ledger/governance_auth/governance_recovery`，也不调用其尚不存在的 v0.4 API。
- fake 通过只证明契约接缝自洽，不证明 Team A v0.4 已实现或已签核。
- 不新增代理、不创建自动化、不合并、不推送、不碰生产。
