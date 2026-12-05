# I1 核心账本交付报告

日期：2026-12-05

分支：`law/redesign-i1-ledger`

基线：`master@04597065`

范围：只在临时 SQLite 库上实现并自测；未碰生产账本、未跑生产门、未改既有 `py/ledgerdb.py`、`py/gates.py`、`py/page_ledger/*`。

## 结论

I1 已实现“每设备一个本地 SQLite 只追加账本＋单写者事务＋零密码学”核心。冻结接口 `Ledger.__init__ / append / append_in_transaction / read / integrity` 已落地，15 个验收用例全绿。

## 实现

新增文件：

- `py/governance_ledger/contracts.py`：`AppendRequest`、`Event`、`AppendResult`、错误类型与请求规范化。
- `py/governance_ledger/store.py`：SQLite schema、只追加触发器、内容字节编码、读面与完整性复算。
- `py/governance_ledger/writer.py`：`fcntl.flock` 单写者、事务追加、序号分配、版本检查、幂等、外部写状态机。
- `py/governance_ledger/invariants.py`：生产门类别谓词与外部状态迁移谓词。
- `py/governance_ledger/__init__.py`：公开导出。
- `runtime/tests/test_governance_ledger_core.py`：15 个核心验收用例。
- 本报告。

关键存储面：

- `events` 保存不可变事件，身份为 `(stream, seq)`；`op_id` 全库唯一。
- `objects(object_key, version)` 保存对象当前版本；版本只能沿事件序列重建核对，非法改版会被触发器拒绝。
- 事件表拒绝 `UPDATE`、`DELETE`，并额外拒绝同身份 `INSERT OR REPLACE` 覆盖。
- 写库文件权限为 `0640`，锁文件为 `0600`；普通账号可用 `connect_readonly()`／SQLite `mode=ro` 只读访问。
- 内容以原字节或确定性 JSON 字节保存；核心不算摘要、不建哈希链、不解析签名、不托管密钥、不生成 nonce。

## 冻结接口

```python
class Ledger:
    def __init__(self, path, *, writer_id, stream_id): ...
    def append(self, request, *, auth_ref=None) -> AppendResult: ...
    def append_in_transaction(self, conn, request, *, auth_ref=None) -> AppendResult: ...
    def read(self, *, stream=None, after_seq=0) -> list[Event]: ...
    def integrity(self) -> list[str]: ...
```

`AppendResult` 固定含 `event, created, state, reason_code`。请求可用 `AppendRequest` 或映射；映射键 `class` 映射到 `Event.event_class`，同时提供 `class_` 别名。

为接入 I3／I5，另提供：

- `Ledger.connect()`：持锁期间打开写者连接。
- `Ledger.connect_readonly()`：普通账号只读连接。
- `Ledger.external_state(op_id)`：读取外部操作当前状态。
- `Ledger.resolve_external(op_id, state, ...)`：追加显式解决标记；从 `UNKNOWN` 到终态必须带 `manual_confirmation` 引用。
- `can_satisfy_production_gate(event)`／`production_only(events)`：真实门只认已提交且带 `auth_ref` 的 `production` 事件。

## 不变量

1. 同一流序号从 1 开始连续分配；拒绝和回滚不消费序号。
2. 事件身份 `(stream, seq)` 唯一；`op_id` 稳定，重复同内容返回首次事件，换内容返回 `op_id_reuse`。
3. `expected_version` 必须等于对象当前版本；成功后才加 1，版本冲突不落事件。
4. `production` 事件必须有 `auth_ref`；核心只保存不透明引用，不实现授权判断。
5. `synthetic`、`quarantine` 永远不能满足生产门。
6. 授权消费与事件追加可放在同一调用方事务内；`append_in_transaction` 使用 savepoint，不替调用方提交外层事务。
7. 任一步存储失败都会回滚事件与版本，不留半条。
8. `integrity()` 复算 `PRAGMA integrity_check`、外键、触发器在位、序号连续、对象版本与事件序列一致、生产授权引用、外部状态迁移合法性。
9. 外部生产写从 `APPLYING` 开始；写者重启时仍未解决的 `APPLYING` 只追加一条 `quarantine/UNKNOWN` 标记，绝不重放外部副作用。存在未解决 `UNKNOWN` 时，新的生产写入被拒。

## 测试

验收命令：

```bash
cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest tests.test_governance_ledger_core -v
```

覆盖：追加／读回／序号连续、事件与对象表 UPDATE/DELETE 拒绝、身份覆盖拒绝、op_id 幂等与复用拒绝、版本冲突、生产授权引用、synthetic/quarantine 隔离、单写者 flock 与进程死亡释放、事务回滚、存储故障原子回滚、只读连接、I3 同事务授权消费、integrity 复算、APPLYING 崩溃转 UNKNOWN 且不自动重试、显式 ABORTED/COMMITTED。

末 5 行：

```text
test_update_and_delete_are_rejected_by_triggers ... ok
----------------------------------------------------------------------
Ran 15 tests in 0.160s

OK
```

## 偏差与边界

- 工作区总账要求的 `briefing sync` 无法执行：当前 `sia-harness/bin/` 无 `briefing`，`bin/components guide briefing` 也返回未注册；因此没有可回显的真实 `fp@1`，未伪造指纹。
- `objects` 是当前版本索引，不是证据本体；证据本体是不可变 `events`。索引只允许按 `+1` 递增，`integrity()` 会把它与事件序列逐项对账。
- 崩溃后的 `UNKNOWN` 以一条只追加 `quarantine` 标记落账；首次原事件仍保留 `APPLYING`，当前状态由 `external_state()`／重放结果报告为 `UNKNOWN`。
- `flock` 只约束合作进程，且按本地文件系统语义工作；root、同 OS 账号或控制全部副本者仍可绕过，这是 D4 已接受的信任边界。
- 普通账号只读依赖 OS 账号／组／ACL 配置；核心只提供文件权限和 `mode=ro` 连接，不替代部署侧权限治理。
