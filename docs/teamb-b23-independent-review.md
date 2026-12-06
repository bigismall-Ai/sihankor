# B23 独立复核单（2026-12-06）

## 结论

B17 未发现范围内缺陷。B18 发现并根治 1 处生产读投影缺陷；B19 发现并根治 2 处失败关闭／信任绑定缺陷。三批聚焦复查均通过，本单不构成签核或放行。

## 缺陷与修复

| 批次 | 缺陷 | 修复与回归 |
|---|---|---|
| B18 | `rows_if_available()` 在“已有 cutover、档案有该流行、该流零活动页”时返回 `None`，默认读者因此回退旧库；旧库已退役时会误红。 | `py/page_ledger/read.py` 改为：无页根或既无 cutover 又该流零页才返回 `None`；有 cutover 时即使零活动页也读取档案并合并页行。新增 `test_12_archive_only_streams_remain_readable_after_old_db_retire`，覆盖三流与取消判定。 |
| B19 | `build_receipt()` 打开 receipt root 失败时，`finally` 仍执行 `os.close(None)`，可能用 `TypeError` 覆盖本应返回的 FAIL 结果。 | `post_apply_identity_receipt.py` 仅在 `root_fd is not None` 时关闭；新增 `test_build_returns_failure_when_receipt_root_cannot_open`。 |
| B19 | `verify_receipt()` 只检查 ISSUE grant SHA 的格式，没有把 receipt 内实际 `authorization.grant_record_sha256` 与部署绑定比较；历史 consumption record 也未重绑 ISSUE grant。 | verify 改为实际 SHA 等值比较；`_consume_once()` 对每条历史记录重绑 `expected_issue_grant_sha256` 与 `issue_grant_record_sha256`。新增 `test_verify_rebinds_receipt_issue_grant_sha_to_deployment`、`test_prior_consumption_issue_grant_binding_is_rechecked`。 |

## 复查读数

- B17 基线：`130/130 OK`。
- B22 对拍＋B18 相关聚焦：`52/52 OK`，含 `tests.test_b22_read_projection_diff`。
- B19 v009 测试：`271/271 OK`；review schema 测试：`41/41 OK`。
- `git diff --check`：通过；共享锁 `teamb-test.lock`：已释放。

## 边界

未碰生产 `/Users/moc/.sih/`，未改 B22 测试、wave4/Team A 树或 tasks/progress；未跑 gates/signoff，未提交、合并、推送或代签。
