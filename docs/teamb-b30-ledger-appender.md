# B30 LedgerEventAppender 适配器（2026-12-06）

- 范围：step3B-only；只改 `py/governance_integration/ledger_appender.py`、`runtime/tests/test_step3b_ledger_appender_adapter.py` 与本文。未改 Team A 账本核心、生产路径或其他席文件；未跑 gates/signoff，未提交／合并／推送。
- 缘由：A-C3 独立复核（`experiments/rigs/redesign-2026-12-05/A-C3-STEP3B-ADAPTER-REVIEW.md`）在 B30 找到 D1／D2／D3／D6 四项契约错误。本批只闭环这四项。
- 结论：七条 A-C3 回归探针先落红测（5 failure／1 error，1 条原行为已通过），修后 **B30 42 tests OK**；真实 Team A `Ledger` 隔离库探针亦通过。生产仍未接线。

## 修复内容

### D1：共享开关缺省关闭

- 工厂只读共享开关 `SIH_GOVERNANCE_V04_WIRING`，缺省及未知值均为 off；仅 `1`／`on` 开启。
- 旧专用名 `SIH_GOVERNANCE_V04_WIRING_LEDGER_APPENDER` 不再作为开启依据。
- 关闭时工厂返回 `None`，且不触碰核心对象。

### D2：append 必须在真实事务内

- 公开 `append(...)` 与内部 `_append_envelope(...)` 都要求调用方先进入 `appender.transaction()`；事务外调用抛 `AppendError(reason_code="transaction_required")`，不会退化为核心自带事务或内存假事务。
- `transaction()` 只转发核心的真实上下文管理器；缺失、非上下文管理器或在构造后失效均失败关闭。
- 写后字段核对发生在事务提交前。任一不符抛 `CommitUncertain`，由真实事务回滚，不留下半笔事件。

### D3：只接受 COMMITTED／幂等重放

| 核心结果 | 适配器行为 |
|---|---|
| `created=True, state=COMMITTED, reason_code=ok` | 返回成功回执 |
| `created=False, state=COMMITTED, reason_code=idempotent_replay` | 返回首次事件位置与首次回执 |
| `state=REJECTED` | 抛 `AppendError`，保留核心 `reason_code` |
| `state=UNKNOWN` | 抛 `CommitUncertain`，保留核心 `reason_code` |
| `APPLYING`／`ABORTED`／其他非 COMMITTED | 失败关闭，不返回成功回执 |
| 缺事件、坏 `created`、非重放却 `created=False`、写后字段不符 | 失败关闭；写后不符按不确定处理并回滚 |

### D6：公开 API 与回执对齐 CCR 2.3

```python
receipt = appender.append(
    event_type,
    payload,
    *,
    op_id,
    actor,
    auth_ref,
    event_class,
    stream,
    parents,
    device,
)
```

- 上述关键字参数均为必填；`payload` 支持 `bytes`、`text` 与 JSON 值，分别按核心的 bytes／UTF-8 text／规范 JSON 编码核对。
- `parents` 接受同设备 `ParentRef` 或 `stream:seq` 字符串；跨设备父引用在写前拒绝。
- production 必须显式提供非空 `auth_ref`；synthetic／quarantine 必须传 `auth_ref=None`。
- 返回模块内 `LedgerAppendReceipt`，在既有 Team B 兼容字段之上包含 CCR 四字段：
  - `stream`／`seq`：核心事件位置；
  - `record_id`：操作号回执，等于 `event.op_id`，不冒充全局事件 ID；
  - `event_time`：核心持久化事件的 `event.time`，幂等重放返回首次值。
- 完整 `AppendEnvelope` 入口保留为内部辅助 `_append_envelope(...)`；公开 `append(...)` 不再接收信封。

## Team A 核心接口需求

| 接口 | 必须满足的契约 |
|---|---|
| `AppendRequest` | 由组合根注入真实构造器；包内不 import Team A。显式保留 `event_type`、`op_id/actor/content/device/stream/object_key/expected_version/parents/event_class/time/state/external/auth_ref`。 |
| `Event` | 暴露 `event_type`、稳定设备内 `local_seq`（正整数）、`seq`、`time` 与 `content_type`；`parents` 可核对为同设备 `stream:seq`；其余请求字段原样回显。 |
| `Ledger.append(request)` | 在调用方事务内返回 `event/created/state/reason_code`；仅 COMMITTED 新写或 COMMITTED 幂等重放可被适配器判成功。 |
| `Ledger.preview_next_ref(stream, offset=0)` | 只读预览，返回 `device_id/local_seq`，不预留、不写账；`device_id` 必须等于 `writer_id`。 |
| `Ledger.transaction()` | 返回真实上下文管理器；append、授权／控制记录与写后核对在同一事务内提交，异常整体回滚。 |

## 验证

持全队唯一共享锁 `/Users/moc/workspaces/SiAgent/experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock`（只做 `mkdir`／`rmdir`，等锁超过 3 分钟即停上报），在 `runtime/` 单进程串行执行；`TMPDIR` 指向仓外系统临时根：

```bash
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py \
  TMPDIR=/private/var/folders/xp/z0252_qj1bj3fsb9prgqfc4w0000gn/T/opencode \
  python3 -m unittest -v \
  tests.test_step3b_ledger_appender_adapter \
  tests.test_governance_integration_readiness \
  tests.test_step3b_grant_consumer_adapter
```

- A-C3 七条探针：修前 **5 failure／1 error**；修后 **7/7 OK**。
- B30 单文件：**42 tests OK**；与 readiness／B33 同锁串行合计 **140 tests OK**。
- 真实核心隔离探针：事务外追加被拒；事务内 JSON 追加成功；同 op 重放返回首次 `stream/seq/record_id/event_time`，库内仅一条事件。
- 覆盖共享开关缺省 off、旧专用开关无效、事务外失败关闭、真实事务提交／回滚／嵌套、REJECTED／UNKNOWN／APPLYING／ABORTED、幂等重放、公开签名、CCR 回执四字段、payload 类型、父引用与 production auth_ref。

## 边界

- 本批没有修改 `py/governance_integration/contracts.py`；CCR 回执由本模块的 `LedgerAppendReceipt` 提供，并继承既有 `AppendReceipt` 以保留 Team B 兼容字段。
- 未接生产组合根，未修改消费协调器或其他席文件；正式接线仍须后续放行。
- 未跑 gates/signoff，未碰生产 `/Users/moc/.sih/`，未提交／合并／推送／代签。
