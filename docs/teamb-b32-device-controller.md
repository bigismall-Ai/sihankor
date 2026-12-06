# B32：DeviceController／CheckpointAuthority 适配器与 A 队接口需求

- 日期：2026-12-06
- 状态：**仅 step3B-only 适配器与 fake 控制账测试；生产、gates/signoff、提交均未放行。**
- 结论：B 队不猜映射、不改账本核心，已按冻结契约新增适配器；A 队尚未提供真实 I1 控制账，缺接口或坏读数一律失败关闭。

## 一、B 队落点与边界

| 落点 | 行为 |
|---|---|
| `py/governance_integration/device_controller.py::DeviceControllerAdapter` | `freeze` 把完整冻结请求交 A 队控制账；`is_frozen` 只读权威状态；`unfreeze` 在 `PRODUCTION_UNFREEZE_ENABLED=False` 下直接返回独立拒绝回执，不调用控制账 |
| 同文件 `CheckpointAuthorityAdapter` | `write_checkpoint`／`read_checkpoint` 只走 I1 单权威，不用副本冻结文件、包目录或内存缓存替代 |
| 同文件 `build_device_control_adapters` | 共享开关 `SIH_GOVERNANCE_V04_WIRING` 缺省 off；未传 `environ` 时读取真实进程环境；开启但未提供控制账即失败关闭 |
| `runtime/tests/test_step3b_device_controller_adapter.py` | fake 控制账正负例：成功、独立六字段拒绝、缺接口、超时／后端异常归一拒绝、状态未知、绑定不符、checkpoint 读写与错设备拒绝、生产 unfreeze 不调用后端 |

成功回执分别是冻结契约的 `FreezeReceipt`／`CheckpointReceipt`；拒绝回执始终重新构造为 `ControlRejectionReceipt`，只含 `schema_version/control_id/action/device_id/reason_code/created_at` 六字段，不透传后端私有字段。后端超时归一为 `timeout`，其他后端异常或无法确认的回写结果分别归一为 `freeze_unconfirmed`／`checkpoint_unconfirmed`。

## 二、A 队必须提供的真实控制账接口

统一注入一个对象，提供下列四个方法；参数／返回值均为普通字典映射。适配器不 import A 队包，A 队可在 I1 核心内实现后注入。

1. **`append_control(request) -> receipt`**
   - `request`：完整 `ledger-control-request/v1` 字段，包括 `control_id/device_id/action/actor/reason/authorization_ref/event_refs/decision_slots` 及可选绑定字段。
   - 必须原子提交并按 `control_id` 做请求字节级幂等；同 ID 不同请求返回 `invalid_request` 拒绝。
   - 成功返回 `freeze-receipt/v1` 全字段，含真实单调 `control_seq`、RFC3339 `created_at`、与动作一致的状态；拒绝返回下述六字段回执。
2. **`read_control_state(device_id) -> {"frozen": bool}`**
   - 只从已提交控制账读；不得猜默认为 active。缺状态、类型不是布尔、读取失败均失败关闭。
3. **`append_checkpoint(checkpoint) -> receipt`**
   - 输入含 `checkpoint_ref/device_id/scope/through_local_seq/inventory_ref`；与冻结控制共用同一 I1 控制序号权威。
   - 成功返回 `checkpoint-receipt/v1` 全字段及真实 `control_seq/created_at`；checkpoint ref 重放须字节一致，冲突返回 `checkpoint_ref_conflict`。
4. **`read_checkpoint(checkpoint_ref, expected_device_id) -> checkpoint`**
   - 只返回 I1 已提交的 `i1-checkpoint-control/v1`，包含同源 inventory 绑定、`control_seq/created_at`；缺失或设备不符必须报错。

**拒绝回执**：`accepted=false` 加 `schema_version="control-rejection-receipt/v1"`、`control_id/action/device_id/reason_code/created_at`。冻结拒绝的 `control_id` 必须回显请求；checkpoint 拒绝为 `checkpoint:<local_id>`、`action="checkpoint"`。适配器把后端 `TimeoutError` 归一为 `timeout`；冻结／checkpoint 写路径的其他后端异常归一为 `freeze_unconfirmed`／`checkpoint_unconfirmed`，均返回上述独立六字段回执。只读状态与 checkpoint 读取仍失败关闭抛错，不伪造拒绝回执。

## 三、验收与未放行事项

- 共享锁 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock` 下单进程串行：`env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -m unittest -v tests.test_step3b_device_controller_adapter`。A-C3 D1/D4/D5 探针先固化为红测（**23 tests：2 failures、4 errors**），修复后同命令 **23 tests，OK**；临时 `HOME/TMPDIR/SIH_LEDGER_DB/SIH_LEDGER_HOME` 均落仓外 `experiments/rigs/redesign-2026-12-05/fix-tmp/B-F2/`，锁已释放。首次从仓根调用测试模块路径失败（ImportError），改为约定 runtime 工作目录后真跑通过。
- A 队接口未落地前不得接 `ReplicaFreezer` 或任何生产库；不得翻开生产 unfreeze；不得跑 gates/signoff，不提交、不合并、不推送。
