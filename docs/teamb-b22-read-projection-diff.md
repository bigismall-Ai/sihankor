# B22 旧读法 vs 合并读投影逐行对拍

- 日期：2026-12-06
- 结论：**考题已落地；冻结后有活动页时逐行对拍全绿，但“冻结后该流零活动页”暴露 1 个生产缺陷，三流同时红。** 按令未改生产，交 B23 修。
- 数据源：B15 验收留下的 1442 行隔离副本 `sihankor-wt-arch-prep/experiments/rigs/architecture-prep/adjudications/evidence/ADR-005/current-1442-accident/ledger.sqlite`，SHA-256 `e157ccb492bec4f361d81a2cbde797d1c1b10676e7a561c60975a262464948c9`；计数 `gate=917 / lease=321 / taskbook-runs=204`。测试以 `mode=ro&immutable=1` 开源件，SQLite backup 到临时域，源件哈希复跑不变。

## 覆盖与读法

新增 `runtime/tests/test_b22_read_projection_diff.py`，5 例：

1. 源件身份、1442 行与三流计数、只读复制不变。
2. gate 旧库读法 vs 合并读投影逐行同序同内容。
3. lease 旧库读法 vs 合并读投影逐行同序同内容。
4. taskbook-runs 旧库读法 vs 合并读投影逐行同序同内容。
5. 冻结档案＋冻结后正式双写活动页（gate 1／lease 2／run 2）合并后 1447 行，逐行对拍并重复运行同序同形。

期望行形由测试独立写出（公开面＋ts＋ops），不借用生产 `OPS_FIELDS`；新读面调用时 mock `ledgerdb.iter_events` 为红，确保没有偷读旧库。

## 本轮结果

持共享锁 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock`，单进程串行，`PYTHONDONTWRITEBYTECODE=1`：

```bash
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -m unittest -v \
  tests.test_b22_read_projection_diff
```

**Ran 5 tests：2 OK／3 FAIL。** 源件例与“档案＋活动页”例通过；gate／lease／taskbook-runs 三个纯档案例均在同一处失败：读旗开后仍回退旧库，被 `iter_events` 禁令当场抓获。

## 交 B23 的生产缺陷

`py/page_ledger/read.py:227` 的 `rows_if_available()` 先用 `stream_has_pages()` 判断该流是否有**活动页**；无活动页即返回 `None`。但冻结后 `cutover` 已在账，档案行本身就是承重读源，不能按“影子期空页”处理。于是三模块默认读者分别回退到 `enforcement_registry.py:976`、`lease.py:482`、`taskbook.py:2423` 的旧库读法。

B23 修复方向：区分“无 cutover 的影子期”与“已有 cutover、该流零活动页”；后者必须直接返回档案行。B22 未改任何生产文件。

## 边界

未改 B17／B19／B18 文件，未碰生产 `/Users/moc/.sih/`、Team A 树或 tasks/progress；未跑 gates/signoff，未提交、合并、推送或代签。测试锁已 `rmdir`。

锁事件如实补记：初次发现锁目录为 13:27 的空陈旧目录，早于两个等待进程；清理后按等待顺序运行。B22 两轮正式回跑均先成功 `mkdir` 再单进程持锁。其间一次只读调试命令在 `mkdir` 已失败时仍设了 trap，误删了当时锁目录；未写生产，最终 B22 回跑在 B17 进程退出后重新取得锁，特此报告。
