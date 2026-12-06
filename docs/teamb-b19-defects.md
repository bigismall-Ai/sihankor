# B19 挂起缺陷根治报告（2026-12-06）

**结论：本席独占的 v009 六件当前已包含所需修复，复跑 309 项聚焦测试全绿；object64 lint 也绿。未发现仍可复现的范围内缺陷，因此本席没有为凑改动而重写代码，只新增本报告。** 未跑 gates/signoff，未提交、合并、推送或代签，未碰生产 `/Users/moc/.sih/`、B17/B18 文件、wave4/Team A 树或 tasks/progress。

## 定位与根治情况

`team-status.ndjson` 的 B19 条目只写“B2 三项非时钟失败与 B4 receipt clock migration”，没有列三个测试 ID。现有独立验收报告 `tests/evidence/regression-20261206/team-b-independent-acceptance-report.md` 把非时钟缺口列为 ISSUE 授权 SHA 来源、CONSUME 授权 SHA 来源、根授权记录 SHA＋文件身份绑定（后两项中的 P0-2 与根授权缺口同源）；本报告按这三项对表。若“B2”另指 `p0-4-b2-*`，该目录自己的最终 gap matrix 已是 PASS，并非当前红项。

| 项目 | 根因 | 当前根治与考题 |
|---|---|---|
| ISSUE 期望 grant SHA | 曾允许从被授权方自报的 root authorization 取期望值，缺少独立信任来源 | `identity_utils._validate_anchor_deployment_policy` 要求封闭的 `receipt_trust_binding`；build/append/verify 只消费外部部署绑定。负例：`test_expected_issue_grant_sha_requires_deployment_or_anchor_binding`、`test_receipt_trust_binding_rejects_root_authorization_action_source`。 |
| CONSUME 期望 grant SHA | 与 ISSUE 同源，verify 路径也须拒绝自报期望值 | 同一外部绑定在 verify 与消费记录中复核；负例：`test_expected_consume_grant_sha_requires_deployment_or_anchor_binding`、`test_consume_record_mismatched_expected_consume_grant_sha256_fails_closed`。 |
| 根授权 SHA＋文件身份 | 仅绑定记录 SHA 不足以发现同字节替换；P0-2 又复用这条未独立绑定链 | 部署配置同时钉记录 SHA 与六字段文件身份，build/append/verify 三处重查；负例：`test_p0_2_root_authorization_binding_is_independent`、`test_root_authorization_identity_drift_blocks_verify`、`test_root_authorization_os_replace_drift_preserves_failure_and_returns_zero_bytes`。 |
| B4 receipt clock migration | 旧 `now=`／裸 datetime 与 canonical `clock_record` 双轨，receipt schema 还会拒收运行时字段 | build/append/verify 统一接收 `ClockReading`，由部署绑定钉 clock 路径、SHA、文件身份、provider 与窗口；一次读取全程复用，非 UTC、缺件、漂移均失败关闭。覆盖：`test_clock_record_is_required_and_datetime_reading_is_rejected`、`test_clock_provider_is_read_once_and_reading_is_reused`、`test_non_utc_offset_clock_provider_is_rejected`、`test_cli_issue_uses_one_clock_provider_read`，以及 gate/finalizer 的共享校验、单快照和旧 CLI 拒绝用例。 |

## object64

红基线不是 B19 六件引入：`672f6168` 已同步 object64 的封闭条件绑定并重绑 manifest，`e0d16763` 仅保留历史红证据。当前复算 **80/80 文件、0 error、1 条既有 warning，PASS**。根因不在本席范围，未改 B17 的 generator/object64/manifest。

## 本席验证

以下测试均在共享锁 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock` 下持锁、单进程串行执行，环境含 `PYTHONDONTWRITEBYTECODE=1`；结束已 `rmdir`。

- `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -m unittest discover -s evidence/r5-consumer-migration/step-03-identity-readiness/schema-bundle/v009/tests -v`：**268 tests，OK**。
- `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -m unittest discover -s evidence/r5-consumer-migration/step-03-identity-readiness/schema-bundle/v009/review -p 'test_*.py' -v`：**41 tests，OK**（现有 schema 契约与 required-set 全量）。
- `schema_lint.py --root …/v009`：**PASS，error_count=0，file_count=80，object_count=80**。该工具会刷新报告时间戳；本席已将这份非预期派生改动精确恢复原字节，未纳入交付。
- 六件 `git diff --check`：通过。

## 未关闭项与所缺条件

B19 范围内无未关闭缺陷。最终全量回归仍属 B20，独立验收／签核仍须有权席位执行；本报告不构成放行。唯一定位条件是：若主编排所称“B2 三项”不是上述独立验收三项，需补原始失败测试 ID 或 raw stderr，才能逐名核对；不能凭简称虚构第三个根因。
