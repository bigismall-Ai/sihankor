# 生产写恢复预决（PRODUCTION-PREDECISIONS §4）

- 日期：2026-12-05
- 状态：**预决已并入；当前仍未授权生产写。**
- 权威：`experiments/rigs/redesign-2026-12-05/PRODUCTION-PREDECISIONS.md` §4
- 人工授权：`CCR-ZCODE-DIRECTION-CORRECTION-002.md`——用户单人批准，OpenCode 建单并执行，mcode CLI 独立验收，ZCode 裁决。

## 1. 当前口径

mcode CLI 独立验收通过并完成独立收工后，**立即恢复生产写入**：

- 不再要求用户第二次人类批准。
- 不再额外保持红停。
- 独立验收不是第二次批准。
- `acceptor != approver` 继续保留：批准者是用户，验收者是 mcode。

## 2. 恢复前五项机器预检

恢复必须仍处于已授权的停写窗口／授权范围内，并全部通过：

1. 生产哨兵；
2. 写者锁；
3. DB holder；
4. 页账；
5. master 预检。

任一验收、收工或预检失败，都不得恢复生产写入，保持 C 红停。

## 3. 可执行契约

`py/governance_integration/recovery_policy.py` 提供纯函数式 `ProductionWriteRecoveryPrecheck`：

- 九项布尔条件全部为真才返回 `RESTORE_PRODUCTION_WRITES`；
- 任一为假返回 `HALTED` 并给出首个失败原因；
- `SECOND_HUMAN_APPROVAL_REQUIRED = False`。

该契约不访问生产、不执行写恢复，只把预决写成可测试的机器判定。

## 4. 边界

- V1/V2 未全绿前不得生产写入。
- 仍需真实用户授权单、停写窗口与批准令引用机械核验。
- 不得生产复原、切换、重放 seq1442/1443、改旧见证或执行 seq6。
