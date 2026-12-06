# B33：GrantConsumer／RecoverySwitch 适配器与 A 队接口需求

- 日期：2026-12-06
- 状态：**仅 step3B-only 适配器与测试；生产、gates/signoff、提交均未放行。**
- 结论：B 队不猜 A 队映射、不改账本核心；已修复 A-C3 的 D1／D7、B-C2 的 D6，以及 B-F4 真实 Ledger 暴露的授权事件规范编码问题。A 队真实持久消费账或原子 `commit_active` 未注入时一律失败关闭。

## 一、B 队落点与边界

| 落点 | 行为 |
|---|---|
| `GrantConsumerAdapter` | 实现冻结 `GrantConsumer` 协议的 `consume/rollback`；逐字段核对 grant／request／result 绑定，消费只调用一次，异常或坏结果不自动重试；在 `transaction()` 内调用 `consume` 直接失败关闭 |
| 同文件 `transaction()` | 只转发 A 队真实 T2 上下文管理器；T2 仅覆盖 `result＋authorization.consumed＋业务事件`，不覆盖已提交 intent 或事务外 consumer |
| `RecoverySwitchAdapter` | 把 A 队 `SwitchResult` 映射为 `SwitchReceipt`；`committed=true/uncertain=false` 即已提交，只继续核对 `active=target_active`，不再因 `ok=false/state=HALTED` 误报坏回执；已提交后 HALTED 通过 `halted_after_commit` 让协调器直接返回 `HALTED`，不消费、不重试、不回滚 ACTIVE |
| `_authorization_envelope` | 授权事件 content 按真实 Ledger 规则编码：UTF-8、键排序、固定紧凑分隔符、禁 NaN；授权事件 `op_id` 使用请求 `operation_id`，payload 的 `business_op_id` 仍指向业务事件 |
| `_append_event` | 真实适配器提供完整信封兼容钩子时优先复用；旧 fake／协议适配器仍走 `append(envelope)`，不改 A 核心 |
| `build_grant_consumer_adapters` | 共享开关 `SIH_GOVERNANCE_V04_WIRING` 缺省 off；关闭时零触碰，开启但缺任一接口即红 |

账本写固定为两段：**T1 intent 先单独提交 → consumer 在事务外消费一次 → T2 同事务提交 result＋`authorization.consumed`＋业务事件**。T2 异常只回滚 terminal 写，已提交 intent 与 consumer 结果不被伪回滚。适配器不调用 manual 回调、不 fallback、不重试消费、不提供 ACTIVE 回滚方法；已提交后 HALTED 仍保留 `committed=true`，不自动续跑、不回滚 ACTIVE。

## 二、A 队必须提供的真实接口

统一注入两个对象；参数／返回值可为冻结 dataclass 或普通映射，但字段不得缺失或类型漂移。

1. **`PersistentGrantStore.consume(grant, request) -> ConsumeResult`**
   - 必须持久化 exactly-once 消费，键至少绑定 `grant_ref/work_order_id/operation_id/attempt` 与完整请求字节；同键同请求只返回首次结果，不重复副作用，同键异请求失败关闭。
   - 返回 `consumed/grant_ref/work_order_id/operation_id/attempt/status/reason`；`CONSUMED` 必须 `consumed=true`，`REPLAY/REJECTED` 必须 `false`；attempt 必须与 grant 一致。
2. **`PersistentGrantStore.rollback(grant, request, attempt=...) -> bool`**
   - 必须持久、幂等；只有明确返回 `True` 才算补偿确认。`False/None/异常/超时` 均未知，不得由适配器升级为成功。
3. **`PersistentGrantStore.transaction()`**
   - 返回真实上下文管理器，仅作为 T2：覆盖 result、`authorization.consumed` 与 business 的同一本地事务；正常退出原子提交，异常整体回滚。缺失或非上下文管理器即失败关闭。intent 由 `ConsumptionControlStore.append_intent` 在 T1 先提交，consumer 在 T2 外调用。
4. **`AtomicActiveSwitch.commit_active(round_id=..., gen_id=..., source_active=..., target_active=...)`**
   - 必须单权威 compare-and-swap：校验 source 后原子替换 ACTIVE，不得先消费 grant、不得自动重试、不得回滚已提交 ACTIVE。
   - 返回 `round_id/ok/state/active/committed/uncertain/marker_head`；`committed=true/uncertain=false/active=target_active` 即有效提交，即使核心因已提交后异常返回 `ok=false/state=HALTED` 也必须保留提交事实；失败须 `ok=false`，uncertain 可为 true，marker_head 为非负整数。

## 三、验证与未放行事项

- 红测先固化：共享开关未接、consumer 可在 T2 内调用、已提交 HALTED 被判坏回执、授权事件 JSON 非 Ledger 规范编码，均在修前失败。
- 共享锁 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock` 仅用 `mkdir/rmdir`，等锁超过 180 秒即停；`runtime/` 单进程串行：`tests.test_step3b_grant_consumer_adapter` → **30 tests，OK**；同锁加跑既有 `GrantConsumerFlowTests` → **42 tests，OK**；B-F4 真实核心对应用例 `tests.test_step3b_wiring_e2e.Step3BWiringE2ETest.test_b33_ledger_write_intent_consume_result_flow` 最终复跑状态见下。
- B-F4 对应用例曾修后通过；最终复跑时该测试文件正被并发改写，先缺 `_authorization_envelope`  import、后缺 `_b33_ledger_write_pending_reason`，均报 `NameError`。B-F3 未越界修改该文件；同一 mkdir 锁下用真实 Ledger／store／appender／consumer 重跑等价 ledger-write 探针 → **`REAL_CORE_B33_LEDGER_WRITE_OK`**。
- 覆盖：共享开关缺省 off／零触碰、intent-first 两段边界、T2 回滚不吞 intent／consumer、消费／回滚不重试、ACTIVE 已提交后 HALTED、授权事件规范 JSON 与 op_id 绑定、ACTIVE 成功／不确定／失败映射及永不回滚 ACTIVE。
- 未跑 gates/signoff，未碰生产 `/Users/moc/.sih/`，未改 A 核心或其他席文件，未提交／合并／推送／代签。
