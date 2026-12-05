# V1 R2/R3 修复 → V5 兼容性合并计划

- 日期：2026-12-05
- 状态：**plan_documented；未改 V5 代码、未改 Team A、未执行合并、未碰生产。**
- V1 修复提交：`a8fdcfdf745debfa536c1fe1fdba9928d540214f`
- V5 代码比较点：`e51eab3ed4f1249cce36982cf8341b7efddb4df6`
- 共同基线：`5ae5a3afef339a57d9addb41221d42661912430a`
- Scope 权威：**ZCode Scope Clarification 001**（用户转入本会话）

## 1. 结论

`a8fdcfdf` 的六文件修复不是可直接独立 cherry-pick 到 V5 的完整补丁：它假设 V1 readiness overlay、`verify_readiness.py`、fixtures 和包导出已经存在，而 V5 `e51eab3e` 尚未包含这些前置面。合并必须先补 V1 前置 overlay，再应用 R2/R3 六文件，且不得覆盖 V5 的 Z7 工件覆盖与依赖口径。

Scope Clarification 001 已消除旧计划中的外部工件待定项：

- Checkpoint ref 唯一规范值＝`single_i1_device_database`。
- package/inventory ref＝`single_reconcile_request`。
- 外部权威 schema/golden 已是规范值，**不修改、不刷新、不等待**。
- V1、V3、Z7、`page_v2.py`、独立解码器全部按 `single_i1_device_database` 对齐。
- `single_device_database` 仅是历史别名负例，不得作为正向规范值。

## 2. 六文件机械清单

| # | 路径 | a8fdcfdf 变动 | V5 状态 |
|---:|---|---|---|
| 1 | `docs/governance-integration-readiness.md` | 修改 | 重叠 |
| 2 | `py/governance_integration/readiness.py` | 修改 | 重叠 |
| 3 | `py/governance_integration/verify_readiness.py` | 修改 | V5 不存在，新增 |
| 4 | `runtime/tests/governance_readiness_fixtures.py` | 新增 | V5 不存在，新增 |
| 5 | `runtime/tests/test_governance_integration_readiness.py` | 修改 | 重叠 |
| 6 | `runtime/tests/test_governance_integration_readiness_r2_r3_fix.py` | 新增 | V5 不存在，新增 |

- 六文件与 V5 的重叠路径：**3**
- 六文件中 V5 缺失、需新增的路径：**3**
- V5 `e51eab3e` 的 readiness 测试数为 **49**；a8 分支既有 readiness 测试数为 **69**，加 R2/R3 新文件 **14** 项后，目标为 **83**。

## 3. 逐文件合并策略

| 路径 | 预期冲突 | 合并策略 |
|---|---|---|
| `docs/governance-integration-readiness.md` | V5 是旧 readiness 文档，a8 是含 R2/R3 的最终版 | 以 a8 最终版为底，补入 Scope Clarification 001 与 V5 Z7 依赖口径引用；不得保留旧 fake 工件可 ready 的描述 |
| `py/governance_integration/readiness.py` | V5 仅 208 行基线；a8 最终版含 R2 身份绑定、R3 结构校验和 V1 前置类型，直接打小补丁会缺上下文 | 前置 overlay 完成后采用 a8 最终实现；R2 字段、角色/独立性/占位值校验、R3 JSON/schema/golden/harness/provider/Z7/SELFTEST 校验全部保留 |
| `py/governance_integration/verify_readiness.py` | V5 无此文件 | 采用 a8 最终文件；导入 `READINESS_HARNESS_SCHEMA`，保留真实探针、命令身份、结构化断言、HEAD 与独立零写门 |
| `runtime/tests/governance_readiness_fixtures.py` | V5 无此文件；a8 fixture 含历史新 scope 值 | 采用 a8 fixture 后，把两处 `single_device_database` 改为规范值 `single_i1_device_database`；保留 registry 的规范值；新增历史别名负例 |
| `runtime/tests/test_governance_integration_readiness.py` | V5 49 项与 a8 69 项测试面不同 | 以 a8 最终版为底，保留 V5 单人批准/独立验收/恢复写行为（见 §4）；把 scope 期望改为 `single_i1_device_database`，并加入 `single_device_database` 别名负例 |
| `runtime/tests/test_governance_integration_readiness_r2_r3_fix.py` | V5 无此文件 | 采用 a8 最终文件；确保外部权威工件正对照使用规范值，且任何历史别名正向样例均不存在 |

## 4. V5 既有行为不得回退

V5 相对 a8 最终测试面独有的 8 个测试名不必机械复制为重复用例，但其行为必须由 a8 最终测试面等价覆盖：

- 用户单人批准，`second_human_approval_required=false`。
- acceptor 必须不同于 approver。
- 第二次人类批准、越权 requester/approver 均拒绝。
- 已消费、过期、scope 不匹配均失败关闭。
- 验收＋独立收工后恢复写，不要求第二次人类批准。
- 任一验收、收工或五项生产预检失败均保持 `RESUME_BLOCKED`。

a8 最终版对应覆盖包括 `test_policy_is_single_user_approval_with_independent_acceptance`、`test_fake_single_approval_positive_then_repeat_scope_expiry_negatives`、`test_resume_positive_control_then_each_preflight_failure_blocks` 等。合并后仍以 **readiness 83 项**为验收目标，不用重复堆测试凑数。

## 5. 六文件之外的必要前置

V5 尚未具备 a8 分支的 V1 overlay。若只应用六文件，会出现 `ResumeAuthorizationEvidence`、`assess_resume_authorization`、`load_resume_evidence`、`verify_readiness`、`FakeHumanApprovalProvider` 等 import/导出缺失。合并前必须按 V3→V5 计划先补以下前置面：

| 前置路径 | 要求 |
|---|---|
| `py/governance_integration/__init__.py` | 导出 readiness 新类型、R2/R3 API、verify_readiness API；停止导出旧 `human_approval`/`recovery_policy` 权威 |
| `py/governance_integration/fake_adapters.py` | 补入 `FakeHumanApprovalProvider`/receipt，仅测试用途 |
| `py/governance_integration/projection.py` | 补入 V1 投影修复，保持 UNKNOWN 人工确认、父引用与重复身份失败关闭 |
| `py/governance_integration/human_approval.py` | 随 V1 overlay 删除，避免双权威 |
| `py/governance_integration/recovery_policy.py` | 随 V1 overlay 删除，由 readiness 恢复授权证据替代 |
| `py/governance_integration/canonical.py`、`consumption.py`、`decision_claim.py`、`unfreeze.py` | V5 已有且与 V1 逐字节一致，原样保留 |

`py/governance_integration/contracts.py` 的 `CHECKPOINT_REF_SCOPE` 必须保持 V5 的规范值 `single_i1_device_database`，不得借 R2/R3 合并改成历史新别名。

## 6. R2/R3 必须获得的能力

### 6.1 R2 身份绑定

`ResumeAuthorizationEvidence` 必须同时绑定：

- `acceptance_actor/account/process/identity_ref`
- `closure_actor/account/process/identity_ref`
- `acceptance_model=closure_model=minimax-m3.1-flash`
- actor 必须为 `mcode CLI`
- account/process 不得写成用户或 OpenCode
- 收工 account、process、identity ref、`closure_ref` 不得与验收相同
- 缺字段、空串、占位值、fake/placeholder、角色混淆、独立性不足均失败关闭
- 正例仍只要求用户一人批准

### 6.2 R3 工件结构校验

`assess_readiness()` 自身必须机械拒绝：

- `{}`、空文本、`pass`、placeholder/fake 文本
- 缺 `main` 的 Python
- 错误 `$schema`、`$id`、缺 `required`/结构的 schema
- 缺向量、缺版本或版本错误的 golden
- 缺 commands、argv、expected state/reason、write assertions 的 harness
- provider/Z7/SELFTEST 缺结构或错误版本
- 三方签核证据中的 fake/placeholder 字符串

R3 对 `z7-dependency-manifest.txt` 的结构校验必须接受 V5 的合法空清单：`dependency_manifests=[]`、`distributions=[]`、`stdlib_only=true`。不得借 R3 引入 `pyproject.toml` 硬要求。

## 7. Scope Clarification 001 对齐

| 组件 | 唯一允许规范值 | 历史别名处理 |
|---|---|---|
| V1 readiness / V3 integration | `single_i1_device_database` | `single_device_database` 只出现在负例，必须红 |
| Z7 `REF_SCOPES`/manifest | `single_i1_device_database` | 不得改成正向别名 |
| `py/governance_replica/page_v2.py` | `single_i1_device_database` | 保持 V5 当前值 |
| `tools/decision_claim_golden_decode.py` | `single_i1_device_database` | 保持 V5 当前值 |
| 外部权威 schema/golden | `single_i1_device_database` | 已是规范值，不改不刷新 |

a8 分支 fixture/测试中的 `single_device_database` 是合并前必须清理的历史别名，不能带入 V5 正向路径。

## 8. V5 Z7 边界必须保留

- `schema_files_scanned=21`
- `golden_files_scanned=6`
- `tools/zero_crypto_artifact_inventory.json` 逐文件覆盖不变
- provider v4 schema/golden 覆盖不变
- `docs/z7-dependency-manifest-ruling.md` 的 stdlib-only 空清单口径不变
- 外部 import/distribution 未声明仍机械红
- 五层顺序、机器 JSON、`findings=[]` 判定不变

R2/R3 六文件不直接修改 Z7 tools，但新增 readiness 代码仍处于 Z7 的 `py/governance_integration` 扫描目标内，必须保持零密码学、零 digest、标准库-only。

## 9. 合并顺序（待 Lead 放行）

1. 在 V5 先补 V1 前置 overlay（§5），确认包导入与 69 项 readiness 基线通过。
2. 应用 a8 R2/R3 六文件；重叠文件按 §3 逐段合并，不整文件回退 V5。
3. 按 Scope Clarification 001 把所有正向 scope 统一为 `single_i1_device_database`，历史别名只留负例。
4. 确认 V5 Z7 21/6 覆盖、inventory 与 stdlib-only 文档逐字节保留。
5. 跑 §10 全量验收；全绿后交由 Lead 决定提交/合并，本计划不授权 merge/push。

## 10. 合并后验收清单

全部 Python 测试使用现有 macOS Seatbelt OS 围栏 runner。

```bash
# readiness：目标 83
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("r2r3_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_governance_integration_readiness*.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# provider：目标 55
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("r2r3_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_governance_provider_adapter.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# auth：目标 31
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("r2r3_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_governance_auth.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# governance 全 pattern：全绿并记录实际数量
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("r2r3_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_governance_*.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# zero-crypto：目标 47
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("r2r3_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_zero_crypto_gate.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# independent decoder：目标 18
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("r2r3_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_decision_claim_golden_decode.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# Z7 单命令（同一 OS 围栏）
python3 tools/run_zero_crypto_gate.py
```

Z7 必须满足：

- `reason_code=Z7_GATE_OK`
- `schema_files_scanned=21`
- `golden_files_scanned=6`
- `dependency_manifests=0`
- `external_imports=0`
- `findings=[]`
- 五层顺序不变

## 11. 本计划验证

- 机械核对 a8 六文件、V5 重叠 3 个、新增 3 个。
- 机械核对 V5 readiness 49 项、a8 readiness 69 项、R2/R3 新增 14 项，目标 83。
- `git diff --check` 通过。
- 本计划不执行 cherry-pick、merge、push、生产写入或自动化。
