# Provider v0.4 修复后独立复审

- 日期：2026-12-05
- 复审人：Team B 加速队列补位负责人
- 基点：`00ef505381365bbf1b8273321136957b11be807a`
- 范围：只新增 `runtime/tests/test_governance_provider_adapter_rereview.py` 与本文档；未改实现、未改 Team A、未碰生产、未合并、未推送、未创建自动化。
- 结论：**RED（3 项外部 blocker）**。Team B 的 F-01／F-02／F-03 已独立复验通过；F-04～F-06 仍存在于 Team A `ManualProvider`，未被适配层补丁、绕过或复制实现伪装修复。

## 一、前因后果

上一轮 provider v0.4 独立复核在基点 `1d407eb49ba8313067ad993548b9992e74458f13` 报了 6 项红点。随后 Team B 在 `00ef5053` 修复适配层与契约的 F-01～F-03，并把人工单人批准的剩余项明确移交 Team A。本轮是在修复提交之后重新独立验证：Team B 拥有的边界是否真的闭合，以及外部 blocker 是否仍如实存在。

## 二、测试与证据

任务所列 redesign 目录下没有 `run_adr005_fenced_tests.py`；本轮使用上一轮复核记录中已有的 OS 围栏 runner，并在导入后仅把其固定 `CODE` 指向本复审 worktree。runner、围栏与实现均未修改。

既有 provider 55 项基线：

```bash
python3 -c 'import importlib.util, pathlib, sys; runner=pathlib.Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); spec=importlib.util.spec_from_file_location("fenced_runner", runner); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); mod.CODE=pathlib.Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-provider-v04-rereview"); sys.argv=[str(runner), "--start", "runtime/tests", "--pattern", "test_governance_provider_adapter.py", "--timeout", "300"]; raise SystemExit(mod.main())'
```

结果：`Ran 55 tests`、`OK`、`child_process_count=1`、`returncode=0`、`timed_out=false`；`sandbox_root=/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/scratch/adr005-fenced-mk2sfzhu`；`stderr_sha256=ab381cf343d76067b5489b5fa43bef3121ed138f7a5bb4b57d7f5f68745cb2b1`。

本轮新增 23 项独立复审：

```bash
python3 -c 'import importlib.util, pathlib, sys; runner=pathlib.Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); spec=importlib.util.spec_from_file_location("fenced_runner", runner); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); mod.CODE=pathlib.Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-provider-v04-rereview"); sys.argv=[str(runner), "--start", "runtime/tests", "--pattern", "test_governance_provider_adapter_rereview.py", "--timeout", "300"]; raise SystemExit(mod.main())'
```

结果：`Ran 23 tests`、`passes=20`、`failures=2`、`errors=1`、`child_process_count=1`、`returncode=1`、`timed_out=false`；`sandbox_root=/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/scratch/adr005-fenced-vrlxs8ta`；`stderr_sha256=10e435fec5ac8b7f6a82cdf365e4ed5b8dd297c01e245b21907a3e787c8547c9`。全部失败／错误仅对应 F-04～F-06。

## 三、Team B 已独立复验通过

| 项目 | 复验结果 | 证据 |
|---|---|---|
| F-01 | 显式 Grant 批准者为 `user`，Decision 批准者替换、增加或换序均返回 `UNKNOWN/PROVIDER_FAILURE`；槽位 `FAILED`、generation 前进、无 Grant 泄漏、不重试。 | `test_f01_allow_rejects_decision_grant_approver_drift` |
| F-02 | Decision 证据改为其他引用或显式 `null` 均返回 `UNKNOWN/PROVIDER_FAILURE`；不会被 I3 从 Grant 修补后放行。 | `test_f02_allow_rejects_decision_grant_evidence_drift` |
| F-03 正例 | `rejected/timeout/unconfirmed` 的最小六字段回执在 `echo` 缺省或为 `null` 时均接受并可往返编解码。 | `test_f03_r8_minimum_six_field_receipts_are_accepted` |
| F-03 负例 | 六个必需字段缺任意一项仍报 `MISSING_FIELD`；`accepted/control_seq/checkpoint_ref` 仍报 `UNKNOWN_FIELD`。 | `test_f03_r8_each_required_field_is_still_required`、`test_f03_r8_accepted_only_fields_remain_forbidden` |
| 18 golden | 测试本地第二实现直接读 schema 与 golden，独立解码并按 `x-canonical-order` 重编码；18/18 逐字节一致，未调用实现侧编码器完成该审计。 | `test_all_18_golden_vectors_independently_decode_and_reencode` |
| generation | 失败、显式 reopen、close 均使 generation 单调前进。 | `test_generation_advances_on_failure_reopen_and_close` |
| 硬超时 | open 的 describe 探针与 authorize 都经真实 I3 硬超时；超时失败关闭且不重试。 | `test_open_describe_probe_uses_real_i3_hard_timeout`、`test_authorize_uses_real_i3_hard_timeout_without_retry` |
| 晚到结果 | close 或超时后晚到 ALLOW 不能复活槽位，也不能改变已提交的终态 generation。 | `test_late_allow_after_close_cannot_revive_slot`、`test_late_allow_after_timeout_cannot_revive_failed_generation` |
| fallback／retry | fallback 构造在任何调用前被拒；失败槽不消费排队结果、不自动重试。 | `test_fallback_provider_is_rejected_before_any_call`、`test_failed_slot_does_not_retry_or_consume_queued_result` |
| 秘密边界 | 请求附加秘密字段在 provider 调用前拒绝；Decision 附加签名字段与异常文本不泄漏；契约拒绝秘密字段与凭据 URL。 | `test_request_secret_material_is_rejected_before_provider_call`、`test_decision_secret_material_and_exception_text_do_not_leak`、`test_contract_rejects_secret_fields_and_credential_urls` |
| 零 digest／SDK | provider 包无 `hashlib/hmac/cryptography/ssl/jwt` 等导入，也无 ManualProvider 实现。 | `test_provider_package_has_no_digest_crypto_sdk_or_manual_implementation` |

## 四、红点（只报告，未修）

| ID | 要求 | 本轮实测 | 证据 |
|---|---|---|---|
| F-04 | `ManualProvider.describe()` 默认必须是 `human-single-approval`。 | 默认仍返回 `human-dual-control`。 | `test_f04_manual_default_description_is_single_approval`；`py/governance_auth/manual.py:67-74` |
| F-05 | `ManualProvider` 默认 `required_approvals=1`、`high_risk_approvals=1`。 | 默认高风险工单仍要求 2 个批准。 | `test_f05_manual_default_high_risk_order_requires_one_approval`；`py/governance_auth/manual.py:37-49,97-103` |
| F-06 | 必须允许显式 `high_risk_approvals=1`。 | `ManualProvider(required_approvals=1, high_risk_approvals=1)` 仍抛 `ValueError: high_risk_approvals must be at least two`。 | `test_f06_manual_accepts_explicit_high_risk_single_approval`；`py/governance_auth/manual.py:48-49` |

Owner 均为 Team A。provider v0.4 契约与适配层已声明并接受单人高风险 Grant，但真实 `ManualProvider` 仍执行双人策略；这两件事不能互相冒充。Team B 未修改 `governance_auth/`，未在 I6 内补丁、绕过或复制 ManualProvider。

## 五、边界说明

本轮只验证 provider v0.4 契约与本地运行时行为，不代表生产集成已经实施。未运行 mcode 真机验收，未执行生产恢复，未执行 gates/signoff/page_ledger，未指向生产账本。生产写恢复仍须 V1/V2、v0.4 三方签核、真实授权单、停写窗口和六项预检全部通过。

## 六、结构化 review JSON

```json
{
  "schema_version": "provider-v4-independent-rereview/v1",
  "base_head": "00ef505381365bbf1b8273321136957b11be807a",
  "verdict": "RED",
  "production_touched": false,
  "implementation_modified": false,
  "team_a_modified": false,
  "merged": false,
  "pushed": false,
  "automation_created": false,
  "tests": {
    "existing_provider": {"run": 55, "passed": 55, "failed": 0, "errors": 0},
    "rereview": {"run": 23, "passed": 20, "failed": 2, "errors": 1},
    "child_process_count": 1,
    "timed_out": false
  },
  "checks": [
    {"id": "IMPORT_SCOPE", "status": "PASS", "detail": "I3 and I6 imports resolve inside this rereview worktree"},
    {"id": "F01_APPROVER_BINDING", "status": "PASS", "detail": "Decision/Grant approver drift is rejected before ALLOW can be returned"},
    {"id": "F02_EVIDENCE_BINDING", "status": "PASS", "detail": "Decision/Grant evidence drift, including explicit null, is rejected"},
    {"id": "F03_R8_MINIMUM", "status": "PASS", "detail": "minimum six-field rejection receipts are accepted with echo absent or null"},
    {"id": "F03_R8_NEGATIVES", "status": "PASS", "detail": "each required field remains mandatory and accepted-only fields remain forbidden"},
    {"id": "GOLDEN_18", "status": "PASS", "detail": "18/18 vectors independently decoded and re-encoded byte-for-byte"},
    {"id": "GENERATION", "status": "PASS", "detail": "generation advances on failure, explicit reopen, and close"},
    {"id": "OPEN_TIMEOUT", "status": "PASS", "detail": "open describe probe is bounded by the real I3 hard timeout"},
    {"id": "AUTHORIZE_TIMEOUT", "status": "PASS", "detail": "authorize is hard-bounded and does not retry"},
    {"id": "LATE_CLOSE", "status": "PASS", "detail": "late ALLOW cannot revive a closed slot"},
    {"id": "LATE_TIMEOUT", "status": "PASS", "detail": "late ALLOW cannot revive a timed-out failed generation"},
    {"id": "NO_FALLBACK_RETRY", "status": "PASS", "detail": "fallback construction is rejected and failed slots do not retry"},
    {"id": "SECRET_BOUNDARY", "status": "PASS", "detail": "request, decision, exception text, and contract secret boundaries fail closed"},
    {"id": "ZERO_DIGEST_SDK", "status": "PASS", "detail": "provider package has no digest/crypto/SDK imports or ManualProvider implementation"},
    {"id": "F04_MANUAL_DESCRIPTION", "status": "RED", "detail": "default ManualProvider still advertises human-dual-control"},
    {"id": "F05_MANUAL_DEFAULT_COUNT", "status": "RED", "detail": "default high-risk work order still requires two approvals"},
    {"id": "F06_MANUAL_EXPLICIT_HIGH_RISK", "status": "RED", "detail": "explicit high_risk_approvals=1 is still rejected"}
  ],
  "resolved_findings": ["F-01", "F-02", "F-03"],
  "external_blockers": ["F-04", "F-05", "F-06"],
  "findings": [
    {
      "id": "F-04",
      "severity": "RED",
      "owner": "Team A",
      "requirement": "ManualProvider default description must be human-single-approval",
      "observed": "default ManualProvider.describe() returned human-dual-control",
      "evidence": "runtime/tests/test_governance_provider_adapter_rereview.py::test_f04_manual_default_description_is_single_approval"
    },
    {
      "id": "F-05",
      "severity": "RED",
      "owner": "Team A",
      "requirement": "ManualProvider default required_approvals and high_risk_approvals must both be 1",
      "observed": "default high-risk work order required 2 approvals",
      "evidence": "runtime/tests/test_governance_provider_adapter_rereview.py::test_f05_manual_default_high_risk_order_requires_one_approval"
    },
    {
      "id": "F-06",
      "severity": "RED",
      "owner": "Team A",
      "requirement": "ManualProvider must accept high_risk_approvals=1",
      "observed": "ManualProvider(required_approvals=1, high_risk_approvals=1) raised high_risk_approvals must be at least two",
      "evidence": "runtime/tests/test_governance_provider_adapter_rereview.py::test_f06_manual_accepts_explicit_high_risk_single_approval"
    }
  ]
}
```
