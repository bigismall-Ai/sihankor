# B-F5 AdjudicationAppendRequest 中立信封（2026-12-06）

- 范围：只新增 `py/governance_integration/adjudication.py`、`runtime/tests/test_step3b_adjudication.py` 与本文；未改 Team A 核心、B-F1 `ledger_appender.py`、其他席或生产文件；未跑 gates/signoff，未提交／合并／推送。
- 缘由：CCR 2.3 要求 Team B 把 I2 quorum verdict 转成中立 `AdjudicationAppendRequest`，经真实账本事务追加后再映射回 I2 回执；此前只有 Protocol，没有可执行转换面。
- 结论：**B-F5 聚焦测试 10 tests OK**。Z7 复验指出的 `governance_integration -> governance_replica` 依赖边已移除，改由组合根注入 I2 回执构造器；未修改任何 zero-crypto 清单。

## 实现

### 中立信封

`AdjudicationAppendRequest` 顶字段闭集为：

```text
op_id, actor, auth_ref, event_class, content, stream=None, parents=()
```

- `from_mapping(...)` 对缺字段、未知顶层字段失败关闭；`content` 只收 `record/verdict` 两键，嵌套 record/verdict 也按各自字段闭集校验。
- `event_class` 只允许 `production/synthetic/quarantine`；production 必须非空 `auth_ref`，非 production 必须 `auth_ref=null`。
- `parents` 只接受同设备 `stream:seq` 字符串，规范化后去重；跨设备证据留在 record content，不冒充本机父引用。
- `to_mapping()`／`canonical_bytes` 提供稳定、无 digest 的规范 JSON 视图。

### quorum verdict → 信封 → I2 回执

- `adjudication_request_from_verdict(...)` 只接受 `valid=true` 且票数达到 required 的 quorum；非 ALLOW（`valid=false`）直接失败关闭，不能生成信封或借用 `auth_ref`。
- `AdjudicationLedgerSink.append(record, verdict)` 先做结构化 Protocol 校验；invalid quorum 返回 `accepted=false/adjudication_ref=null`，零事务、零追加。
- valid quorum 在 `LedgerEventAppender.transaction()` 内调用 CCR 2.3 `append(...)`，事件类型为 `adjudication.append`，成功回执映射为 `adjudication_ref=f"{stream}:{seq}"`；幂等重放返回首次位置。
- I2 `AdjudicationReceipt` 构造器由组合根以 `receipt_type=...` 注入；适配器不 import `governance_replica`，因此不新增 Z7 未授权依赖边。

## 验证

持全队唯一共享锁 `/Users/moc/workspaces/SiAgent/experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock`（只做 `mkdir`／`rmdir`，等锁超过 3 分钟即停），在 `runtime/` 单进程串行执行：

```bash
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py \
  TMPDIR=/private/var/folders/xp/z0252_qj1bj3fsb9prgqfc4w0000gn/T/opencode \
  python3 -m unittest -v tests.test_step3b_adjudication
```

读数：**Ran 10 tests，OK**。覆盖正例全链、非 ALLOW 零写且不伪造授权、顶层／content／verdict 字段越闭集拒绝、缺字段、production auth_ref 规则、回执构造器注入、幂等重放与核心拒绝不返回成功回执。

## 边界

- 本批只落 step3B-only 适配面；未接生产组合根，未授权生产写。
- 未运行 gates/signoff，未碰 `/Users/moc/.sih/`，未提交／合并／推送／代签。
