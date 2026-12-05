# Team B V3 → V5 兼容性对表与合并计划

- 日期：2026-12-05
- 状态：**plan_documented；未执行合并、未改 V3、未改 Team A、未碰生产。**
- V3 工作树：`/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v3`
- V5 工作树：`/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5`
- 共同基线：`3b9436d2c78df424814a4af2c63d88e055abaa9d`
- V3 HEAD：`27798d118672a444831da96087cd3bba8c143cd7`
- V5 HEAD：`e51eab3ed4f1249cce36982cf8341b7efddb4df6`

## 1. 结论

V3 与 V5 的变更路径重叠面很小，只有 3 个 Z7 文件；但其中 `tools/zero_crypto_gate.py` 同时被两边修改。V3 的新 checkpoint scope 尚未贯通权威 schema/golden，且 `page_v2.py`、独立解码器及对应测试的新 scope 改动仍停在 V3 未暂存态。因此不能直接整文件取 V3 版本，也不能为了消除 scope 红灯回退 V5 的 21 schema / 6 golden 覆盖。

合并原则：

1. **V5 的工件覆盖、依赖口径和负例全部保留。**
2. **V3 的 TeamA 9f02e123、V1 整目录和新 scope 全部并入。**
3. scope 冲突只同步 scope 常量、对应测试和权威工件；不得删 schema/golden、不得关闭门、不得把旧 scope 静默当别名。
4. V3 当前仍有暂存和未暂存改动，必须等 V3 owner 收口为最终提交后再并入；本计划不对 V3 做任何写操作。

## 2. 机械基线

### 2.1 V3 当前状态

V3 HEAD 为 `27798d11`，工作树另有：

- 暂存变更 7 个路径：
  - `docs/governance-provider-v4-rereview.md`（新增）
  - `py/governance_integration/__init__.py`
  - `py/governance_integration/contracts.py`
  - `py/governance_integration/fake_adapters.py`
  - `py/governance_integration/human_approval.py`（删除）
  - `py/governance_integration/recovery_policy.py`（删除）
  - `runtime/tests/test_governance_provider_adapter_rereview.py`（新增）
- 未暂存变更 7 个路径：
  - `py/governance_replica/page_v2.py`
  - `runtime/tests/test_decision_claim_golden_decode.py`
  - `runtime/tests/test_governance_replica_page_v2.py`
  - `runtime/tests/test_zero_crypto_gate.py`
  - `tools/decision_claim_golden_decode.py`
  - `tools/zero_crypto_gate.py`
  - `tools/zero_crypto_targets.json`
- 无未跟踪文件。

V3 相对共同基线的全部变更为 **22 个路径**。本文件是本次只读对表快照；V3 owner 收口后必须重算 diff，不能把旧计数当最终事实。

### 2.2 V5 当前状态

V5 HEAD 为 `e51eab3e`，相对共同基线变更 **6 个路径**：

- `docs/z7-dependency-manifest-ruling.md`（新增）
- `runtime/tests/test_zero_crypto_gate.py`
- `tools/run_zero_crypto_gate.py`
- `tools/zero_crypto_artifact_inventory.json`（新增）
- `tools/zero_crypto_gate.py`
- `tools/zero_crypto_targets.json`

### 2.3 重叠读数

- 重叠路径：**3**
- 仅 V3 有：**19**
- 仅 V5 有：**3**

## 3. 全部重叠路径与预期冲突

| 路径 | V3 改动 | V5 改动 | 预期冲突 | 合并策略 |
|---|---|---|---|---|
| `tools/zero_crypto_gate.py` | checkpoint scope 从 `single_i1_device_database` 改为 `single_device_database`；新增旧 scope 负例 | 工件 inventory 校验、digest policy 误报修正、schema/golden 计数、依赖扫描修正、scope 注解判定 | **高：双改同文件**。整文件取 V3 会丢 V5 全部 Z7 加固；整文件留 V5 会丢 V3 新 scope | 以 V5 为底，只同步 `REF_SCOPES`/`DEFAULT_REF_POLICY` 的 checkpoint 值，并把 `KNOWN_REF_SCOPE_VALUES` 更新为新 scope；保留 inventory、digest、dependency、counts 逻辑 |
| `tools/zero_crypto_targets.json` | 只改 `ref_policy.checkpoint_ref` | 填入 21 schema / 6 golden，并保留 V5 ref policy | **高：整文件取 V3 会清空工件覆盖** | 以 V5 为底，只改 `ref_policy.checkpoint_ref`；`schema_files`、`golden_files`、targets、edges、secret guard 全部保持 V5 |
| `runtime/tests/test_zero_crypto_gate.py` | 新增两个旧 scope 负例；更新 OpaqueRef/policy 期望值 | 新增工件覆盖、provider v4 漏列、stdlib-only 依赖、digest policy 等测试 | **中高：测试双改** | 以 V5 为底，加入 V3 两个旧 scope 负例并更新 scope 期望；保留 V5 全部 47 项测试，不得回退到 V3 的 37 项 |

## 4. 仅 V3 路径与逐文件策略

| 路径 | 类别 | 策略 |
|---|---|---|
| `docs/governance-integration-readiness.md` | V1 文档 | 采用 V3 最终版本；与 V1 readiness 实现同批并入 |
| `docs/governance-provider-v4-rereview.md` | Provider 复核文档 | 作为 V3 暂存新增件一并并入；不得手改结论 |
| `py/governance_auth/contracts.py` | TeamA 9f02e123 | 只从 V3 最终提交/已签核提交带入；禁止本地手改或另写实现 |
| `py/governance_auth/manual.py` | TeamA 9f02e123 | 同上；保留单人批准与 fail-closed 行为 |
| `py/governance_integration/__init__.py` | V1 导出面 | 采用 V3 最终版本；与删除旧模块、新增 `verify_readiness.py` 原子并入，避免残留 import |
| `py/governance_integration/contracts.py` | V1＋新 scope | 采用 V3 最终版本；确认 `CHECKPOINT_REF_SCOPE=single_device_database` 与全链一致 |
| `py/governance_integration/fake_adapters.py` | V1 测试夹具 | 采用 V3 最终版本；仅测试用途，不得进入 readiness 证据 |
| `py/governance_integration/human_approval.py` | V1 旧模块删除 | 确认最终树删除；全仓不得再有 import |
| `py/governance_integration/projection.py` | V1 投影修复 | 采用 V3 最终版本；保留 UNKNOWN/人工确认与父引用行为 |
| `py/governance_integration/readiness.py` | V1 readiness 核心 | 采用 V3 最终版本；保留 fake 阻断、真实命令、零写与 resume 约束 |
| `py/governance_integration/recovery_policy.py` | V1 旧模块删除 | 确认最终树删除；由 readiness 的恢复授权证据替代 |
| `py/governance_integration/verify_readiness.py` | V1 新设备 | 作为 V3 最终新增件并入；依赖下列 4 个未变更文件 |
| `py/governance_replica/page_v2.py` | I2＋新 scope | 采用 V3 最终版本；把 checkpoint scope 同步为 `single_device_database`，与 V1/Z7 一致 |
| `runtime/tests/test_decision_claim_golden_decode.py` | 独立解码器回归 | 采用 V3 最终版本；期望新 scope，不得保留旧值断言 |
| `runtime/tests/test_governance_auth.py` | TeamA 9f02e123 回归 | 只从 V3 最终提交带入；与 auth 两文件同批验收 |
| `runtime/tests/test_governance_integration_readiness.py` | V1 回归 | 采用 V3 最终版本；覆盖新 scope、单人批准、resume、fake/零写负例 |
| `runtime/tests/test_governance_provider_adapter_rereview.py` | Provider 复核 | 作为 V3 暂存新增件并入；验证 F-04/F-05/F-06 与单人批准 |
| `runtime/tests/test_governance_replica_page_v2.py` | I2 scope 回归 | 采用 V3 最终版本；断言新 scope 且旧 scope 不混用 |
| `tools/decision_claim_golden_decode.py` | 独立解码器＋新 scope | 采用 V3 最终版本；只同步 scope，保留零密码学与独立解码能力 |

TeamA 提交 `27798d11` 与 `9f02e123` 在上述 3 个 TeamA 路径上机械比较无差异。合并时只认可最终已签核提交，不以本计划替代签核。

## 5. 仅 V5 路径与保留策略

| 路径 | 策略 |
|---|---|
| `docs/z7-dependency-manifest-ruling.md` | 原样保留；这是空依赖清单合法的 explicit stdlib-only 结论 |
| `tools/run_zero_crypto_gate.py` | 原样保留；继续默认加载 artifact inventory 并输出机器 JSON |
| `tools/zero_crypto_artifact_inventory.json` | 原样保留；继续冻结 21 schema / 6 golden 的逐文件覆盖 |

## 6. V3 暂存 diff 之外仍未覆盖的 V1 依赖文件

下列文件不在 V3 的暂存 diff 中，也不在 V3 相对共同基线的变更清单中，但被 V1 新实现直接 import；它们必须保留在最终 V1 目录中。机械核对：V3 与 V5 当前内容逐字节相同。

| 路径 | 用途 |
|---|---|
| `py/governance_integration/canonical.py` | 规范 JSON/base64；被 `__init__`、`contracts`、`consumption`、`decision_claim`、`projection`、`verify_readiness` 使用 |
| `py/governance_integration/consumption.py` | GrantConsumer/控制记录消费；被 `__init__` 导出 |
| `py/governance_integration/decision_claim.py` | DecisionClaim 编解码；被 `__init__` 导出 |
| `py/governance_integration/unfreeze.py` | unfreeze 协调；被 `__init__` 导出 |

因此“V1 整目录”不能只应用暂存 diff；最终目录应保留这 4 个未变更依赖，并同时应用 8 个 V1 变更/新增/删除路径，形成 10 文件闭环。

## 7. 新 scope 的额外同步点与阻断风险

V3 当前未暂存改动已经把 `py/governance_replica/page_v2.py`、`tools/decision_claim_golden_decode.py` 及两份对应测试同步为 `single_device_database`；但权威 schema/golden 仍是旧值 `single_i1_device_database`：

| 权威工件 | 当前旧值 | 合并前要求 |
|---|---|---|
| `contract-rounds/artifacts/schemas/i1-checkpoint-control-v1.schema.json` | `x-ref-scope` 旧值 | 权威工件需由 TeamA/ZCode 收口，V5 不得手改 |
| `contract-rounds/artifacts/schemas/checkpoint-receipt-v1.schema.json` | `x-ref-scope` 旧值 | 同上 |
| `contract-rounds/artifacts/schemas/event-type-registry-v1.schema.json` | `const` 旧值 | 同上 |
| `contract-rounds/artifacts/golden-vectors.json` | `registry_scope` 旧值 | 同上 |
| `contract-rounds/artifacts/z2-control-golden.json` | `checkpoint_ref_scope` 旧值 | 同上 |
| `contract-rounds/artifacts/event-type-registry-v1.json` | `registry_scope` 旧值 | 同上 |

**阻断判定：** 在权威工件统一前，不得把 V3 当前状态直接合入 V5。若强行只改 Z7 gate，V5 扫描上述 schema/golden 会出现 `REF_SCOPE_VIOLATION`；若为了变绿删除工件或放宽旧 scope，会直接违反 V5 已验收边界。

## 8. 必须保留的功能清单

### 8.1 V5 必须保留

- `schema_files_scanned=21`、`golden_files_scanned=6`。
- `tools/zero_crypto_artifact_inventory.json` 逐文件 inventory 校验；漏列/多项返回 `Z7_ARTIFACT_COVERAGE_INCOMPLETE`。
- provider v4 schema/golden 覆盖。
- `docs/z7-dependency-manifest-ruling.md` 的 stdlib-only 空清单口径。
- 外部 import、distribution、依赖清单项未声明时机械红。
- digest policy 禁止声明的正确定义与真实 digest 字段/调用的负例。
- 五层顺序、机器 JSON、`findings=[]` 才可判绿。

### 8.2 V3 必须并入

- TeamA `9f02e123`/`27798d11` 的单人批准修正（仅取最终提交）。
- V1 最终 10 文件目录，包括 `verify_readiness.py` 和两个旧模块删除。
- V1 readiness、projection、resume、fake 阻断、零写与人工确认修复。
- Provider 独立复核新增测试与文档。
- 最终新 checkpoint scope；不得保留代码、测试与权威工件之间的新旧混用状态。

## 9. 合并顺序（待 Lead 放行，不在本计划执行）

1. V3 owner 将当前暂存与未暂存改动收口为最终提交，并确认新 scope 已贯通 `page_v2.py`、解码器、测试和权威工件。
2. 在 V5 上先并入 TeamA 最终提交，只接受已签核字节，不手改 TeamA 三包。
3. 并入 V1 最终提交/补丁，原子应用 `__init__`、两个删除、`verify_readiness.py` 及 readiness/projection/fake/tests/docs。
4. 对 3 个重叠 Z7 文件逐段解决：以 V5 为底，只同步新 scope 与 V3 负例。
5. 确认 `page_v2.py`、独立解码器及对应测试已随 V3 并入；若权威工件未到位，停止并报告，不得回退 V5 覆盖。
6. 跑完整验收清单；全绿后再由 Lead 决定是否提交/合并，本计划不授权 merge/push。

## 10. 合并后验收命令清单

所有 Python 测试继续使用现有 macOS Seatbelt OS 围栏 runner；代码树只读，临时件只落 scratch。

```bash
# governance 全 pattern
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("merge_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_governance_*.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# zero-crypto
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("merge_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_zero_crypto_gate.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# independent decoder
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("merge_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_decision_claim_golden_decode.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# provider 独立复核
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("merge_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration-v5"); sys.argv=[str(p),"--pattern","test_governance_provider_adapter_rereview.py","--start","runtime/tests","--timeout","300"]; raise SystemExit(m.main())'

# Z7 单命令（在同一 OS 围栏中执行）
python3 tools/run_zero_crypto_gate.py
```

Z7 必须同时满足：

- `reason_code=Z7_GATE_OK`
- `schema_files_scanned=21`
- `golden_files_scanned=6`
- `dependency_manifests=0`
- `external_imports=0`
- `findings=[]`
- 五层顺序不变

## 11. 本计划验证

- `git diff --check` 必须通过。
- 机械重算共同基线、V3 总变更、V5 变更与重叠路径，必须与本文件第 2 节一致。
- 本计划不执行 cherry-pick、merge、push、生产写入或自动化。
