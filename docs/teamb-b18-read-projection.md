# B18 旧账直接读者清点与合并读投影迁移

- 日期：2026-12-06
- 状态：**代码与考题已落地；最终接线仍待 v0.4。** 未翻生产开关、未碰 `/Users/moc/.sih/`、未跑 gates/signoff、未提交/合并/推送。
- 读投影口径：`SIH_PAGE_LEDGER_READ=1` 时，消费者读 `page_ledger.read.rows_if_available()`＝**冻结档案水位内旧行＋活动页行**；旗关或影子期无页时才回退旧库，旧库已退役则失败关闭。

## 1. 直接读旧账清点

| 文件:行 | 用途 | 判定与处理 |
|---|---|---|
| `py/taskbook.py:2405` | 运行账默认读面 | 已走 `rows_if_available`；本次同步 `read.py` 后自动获得档案合并能力。 |
| `py/lease.py:463` | 租约账默认读面 | 已走 `rows_if_available`；本次同步 `read.py` 后自动获得档案合并能力。 |
| `py/enforcement_registry.py:953` | 门禁账默认读面 | 已走 `rows_if_available`；本次同步 `read.py` 后自动获得档案合并能力。 |
| `py/lease.py:851` | 取消前判断 run 是否仍在跑（`_runs_db_dispatched`） | **原为绕过投影的直读，已迁移**：旗开先读合并投影；旗关/无页才走 `:885` 旧库回退；退役后无页即红。 |
| `py/taskbook.py:1894` | 终局收口 replay，补缺失事件页 | 写侧修复路径，不是业务读面；保留旧 DB 读法，避免把档案历史重发成活动页。 |
| `py/lease.py:416` | 终局收口 replay，补缺失事件页 | 同左；保留旧 DB 读法。 |
| `py/page_ledger/cli.py:638`（读口 `:649`/`:652`） | reconcile/freeze/retire 的旧库对照面 | 对表必须直读旧库，属控制面，不迁。 |
| `py/page_ledger/migrate.py:78`、`:228`（读口 `:85`/`:266`） | 迁移与冻结水位线取旧行 | 旧库是迁移源，属控制面，不迁。 |
| `py/taskbook.py:2477`、`py/lease.py:283`、`py/enforcement_registry.py:461` | 默认读面的影子期旧库回退 | 仅在旗关或该流无页时使用；不是绕过投影。退役标记在场时默认读面拒绝回退。 |
| `py/enforcement_registry.py:443`、`:446` | 写门前开库与首次导入计数 | 写入/导入守卫，不是业务消费方。 |
| `py/ledgerdb.py:392`–`:410` | 旧账底座 `iter_events`／直接 SQL | 底座实现本身，保留。 |

测试里的 `ledgerdb.connect/iter_events` 均为临时夹具或底座自测；`py/governance_ledger/*` 是另一套治理账，不属于本三流旧账。

## 2. 同步清单与字节一致性

源目录：`/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4/py/page_ledger/`

| 文件 | 源/目标 SHA-256 | 结果 |
|---|---|---|
| `read.py` | `e61bd91417f9344feda9505f78fcf38f129442d5020434bd0becbc4adb69f1bd` | `cmp` 一致，原样同步 |
| `archive_read.py` | `f12654e0eefe6114d394b9455d6ee627e610ad81abac2ff49f0d22c304ff2b61` | `cmp` 一致，原样同步 |

其余独占边界件：`py/page_ledger/cli.py`、`py/taskbook.py`、`py/enforcement_registry.py` 无逻辑改动；`py/lease.py` 仅改取消判定读口。新增考题：`runtime/tests/test_b18_read_projection.py`。

## 3. 验证

持共享锁 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock`，单进程串行执行：

```bash
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -m unittest \
  tests.test_b18_read_projection tests.test_page_ledger_readover \
  tests.test_page_ledger_cutover tests.test_lease_cancel_db_runs
```

结果：**46 tests，OK**。覆盖三流档案＋活动页合并、取消判定不直读旧库、档案篡改失败关闭，以及既有读投影/冻结/取消回归。
