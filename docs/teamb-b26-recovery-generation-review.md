# B26：恢复代次复核（一页）

## 结论

Team A 的恢复代次主链可用：旧 11 列库升级后旧行按代次 0 读取，序号取 `max(MAX(seq), sqlite_sequence.events)`，恢复 finalize 幂等且拒绝代次回退，事件与状态同事务回滚；旧档案前缀字节与五键 cutover 页保持兼容。

发现 **1 个 B24-owned 缺陷**：档案写出允许任意 JSON payload，但档案重建只接受对象 payload，导致合法档案无法重建。本树未越界改 `py/ledgerdb.py`，精确补丁需求见下。

## 复核范围与读数

只读来源：

- `experiments/rigs/ledger-migration-rehearsal/final-audit/RECOVERY-GENERATION-IMPLEMENTATION.md`
- 同目录 `RECOVERY-GENERATION-E2E-TESTS.md`
- Team A `py/ledgerdb.py`、`py/page_ledger/migrate.py`、`runtime/tests/test_ledger_recovery_generation.py`

Team A 原 8 例端到端套件：**8/8 OK**。B26 新增复核：**5/6 OK，1 个已知 B24 缺陷红**（不是环境或调用参数问题）。B26 额外覆盖了 Team A 原套件未单独断言的“升级 DDL 回滚”“档案导入半批回滚”“失败后序号不烧号”。

当前集成树尚无 `recover_generation` API，因此 B26 测试默认只读加载 Team A 参考树；B24 合入后可用 `SIH_B26_LEDGER_ROOT=<含 recovery API 的树>` 对准复跑。测试不写 Team A，只写集成树 `experiments/rigs/redesign-2026-12-05/fix-tmp/` 下的隔离临时库。

## 已核实

- 旧行缺 `recovery_generation` 时默认 0，UID 为 `g0:s1441`；缺省读行形仍是原 11 列。
- 旧库只有 `seq=1441`、`sqlite_sequence=1443` 时，状态高水位为 1443，恢复后追加为 1444。
- finalize 重跑结果相同；代次回退整笔拒绝且状态不变。
- append、finalize、schema 升级、档案导入失败均回滚事件、状态与序号；重试不烧号。
- 代次 0 旧档案逐字节保留；代次 1 新行才附 `recovery_generation`，不写派生 `event_uid`。
- 档案重建保留原 `seq/hash/recovery_generation`，继续追加从高水位之上取号。
- 旧五键 cutover 页、genesis 档案、cutover 档案在 finalize 后字节不变，CLI verify/reconcile 通过。

## B24 精确补丁需求（本树未执行）

位置：Team A `py/ledgerdb.py` 的 `import_archive()`，当前为第 1360–1361 行：

```python
if not isinstance(row["payload"], dict):
    raise LedgerError(f"档案第 {lineno} 行 payload 不是对象（拒载）")
```

问题：`append_event()` 接受任意可 JSON 规范化 payload，`_write_archive()` 也会照写；重建器却拒绝 list、字符串、数字、布尔、null。复现：追加 payload `[1, {"x": 2}]` → 写档案 → 空库 `import_archive()` 报“payload 不是对象”。

最小补丁：删除上述 dict-only 拒绝；保留外层 `row` 必须是对象、JSON 解析、缺键/序号/代次校验与既有 canonical payload 哈希复算。`json.loads` 已保证 payload 是合法 JSON 值，现有 `canonical_json()` 与 `compute_hash()` 可原样处理。回归即 `test_06_archive_roundtrip_accepts_every_json_payload_the_writer_accepts`，应改为通过。

## 复跑命令

在集成树仓根，先持共享锁，再单进程串行；结束删除锁目录：

```sh
mkdir experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock
# 持锁期间：
env PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  tests.test_b26_recovery_generation_review -v   # workdir=runtime
rmdir experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock
```

未碰生产或 `~/.sih`，未跑 gates/signoff，未提交、合并、推送、代签，未改 Team A、`py/ledgerdb.py`、tasks/progress。
