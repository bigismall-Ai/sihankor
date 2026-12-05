# Provider v0.4 独立复核红点修复与外部阻断

- 日期：2026-12-05
- 基点：`1d407eb49ba8313067ad993548b9992e74458f13`
- 范围：只改 `py/governance_provider_adapter/`、`runtime/tests/test_governance_provider_adapter.py` 与 `docs/`。
- 边界：未改 `governance_auth/ledger/recovery` 或 Team A 三包；未合并、未推送、未碰生产、未创建自动化。

## 一、前因后果

独立复核在 provider v0.4 基点上发现 6 项红点。ZCode 终裁要求 ALLOW 必须保持真实 I3 Grant 的批准者与证据绑定，补充裁定 R8 要求拒绝回执独立且最小六字段即可接收，方向更正 002 要求人工模式改为用户单人批准。本次修复 Team B 拥有的适配层与契约，并把 Team A 包内的剩余阻断明确移交，不在 Team B 包里私设人工批准规则。

## 二、Team B 已修复

| ID | 修复 | 机械证据 |
|---|---|---|
| F-01 | 在 I3 归一化 ALLOW 之前比较原始 `Decision.approved_by` 与显式 `Grant.approved_by`；最终 ALLOW 再比较一次。增加批准者替换、增加、换序负例。 | `adapter.py::_validate_raw_decision`、`_validate_final_allow`；`test_allow_approver_binding_drift_fails_closed` |
| F-02 | 同样在归一化前与最终校验 `Decision.evidence_ref == Grant.evidence_ref`；显式 null 漂移也不能被 I3 从 Grant 修补后放行。 | `adapter.py::_validate_raw_decision`、`_validate_final_allow`；`test_allow_evidence_binding_drift_fails_closed` |
| F-03 | `control-rejection-receipt/v1` 的 `echo` 与 `detail` 改为可选；规范编码器允许可选字段缺省，同时保持已出现字段的冻结相对顺序。六字段缺任意一项仍拒绝，`accepted/control_seq/checkpoint_ref` 仍拒绝。 | `provider-v4.schema.json`、`contract.py::_canonicalize`；`test_r8_minimum_six_field_rejection_receipt_allows_optional_echo`、`test_r8_receipt_still_requires_each_of_the_six_fields` |

F-01/F-02 的失败结果统一为 `UNKNOWN/PROVIDER_FAILURE`，槽位进入 `FAILED`、generation 前进、无 Grant 泄漏、不自动重试。拒绝回执不要求回显合法 Checkpoint。

## 三、Team B 单人批准边界测试

`test_adapter_does_not_expand_single_human_approval` 使用真实 I3 高风险 Grant（`approved_by=("user",)`）通过真实 `AdapterSlot`，断言适配器返回 ALLOW 且不要求第二个人类；同时断言 provider v0.4 策略的 `required_approvals=1`、`high_risk_approvals=1`。

该测试只证明 Team B 适配层不扩大批准，不代表 Team A `ManualProvider` 已修好。适配器不实现、不替代人工批准策略；外部 provider 失败仍不得回退 manual。

## 四、外部 blocker（F-04～F-06，Owner=Team A）

精确位置：本 worktree 的 `py/governance_auth/manual.py`。

| ID | 当前实测 | Team A 需改项 |
|---|---|---|
| F-04 | `ManualProvider.describe()` 默认返回 `assurance="human-dual-control"`（67–74 行）。 | 默认描述改为 `human-single-approval`，并更新该包相关活跃文档/测试。 |
| F-05 | 构造参数 `required_approvals=2`、`high_risk_approvals=2`（37–49 行）；高风险工单执行 `max(required, self._high_risk_approvals)`（97–103 行），默认要求 2 个批准。 | 两个默认值均改为 `1`；保留正整数校验、不同批准者、越权/重复/过期、一次性 Grant 与自批准禁止。 |
| F-06 | `high_risk_approvals < 2` 直接抛 `ValueError("high_risk_approvals must be at least two")`（48–49 行），显式 `ManualProvider(required_approvals=1, high_risk_approvals=1)` 无法构造。 | 校验改为正整数（至少 1），允许显式高风险单人批准。 |

Team B 按越界纪律未修改上述文件，也没有在适配器内补丁、绕过或复制 Team A 的 `ManualProvider`。这 3 项在 Team A 修复并重跑其包测试与跨团队契约前仍是外部 RED blocker，不能宣称 provider v0.4 六项全绿。

## 五、OS 围栏测试

使用现有 `run_adr005_fenced_tests.py` 与其既有 `ProductionSandbox`（`sandbox-exec`，代码树只读、scratch 独立）。任务所列 redesign 目录下不存在该 runner，实际使用独立复核报告记载的 `sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py`；仅通过 Python 导入把其固定 `CODE` 指向本 worktree，未修改 runner。

```bash
python3 -c 'import importlib.util, pathlib, sys; runner=pathlib.Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); spec=importlib.util.spec_from_file_location("fenced_runner", runner); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); mod.CODE=pathlib.Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-provider-v04"); sys.argv=[str(runner), "--start", "runtime/tests", "--pattern", "test_governance_provider_adapter.py", "--timeout", "300"]; raise SystemExit(mod.main())'
```

结果：`Ran 55 tests`、`OK`、`child_process_count=1`、`returncode=0`、`timed_out=false`。原 18 个 golden 向量独立解码/重编码逐字节一致；generation、open/authorize 硬超时、晚到结果、fallback/retry 与秘密边界测试全部保留并通过。
