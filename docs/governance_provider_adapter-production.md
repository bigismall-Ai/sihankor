# I6 生产组合文档｜AdapterSlot × I3 授权 × Z4 消费

> 状态：生产组合说明，不改变代码、Team A 三包或 Z4 合同。
> 基线：`law/redesign-wave4-i6`，`ae0cfee19404aef8a28ec120772e1474dab48552`。
> 范围：只说明现有 I3／I6 边界如何与 Z4 的两种消费流程组合；本文不是新的授权源、消费者实现或部署记录。

## 一、结论与边界

生产入口只有一种授权组合：

```text
调用方
  → I3 AuthorizationRouter(manual, AdapterSlot, timeout=T)
  → I3 authorize_with_provider(slot, request, timeout=T)
  → AdapterSlot.authorize(request)
  → I3 authorize_with_provider(固定身份视图, request, timeout=T)
  → 外部 provider.describe() / provider.authorize()
```

硬超时只由 I3 的 `authorize_with_provider` 执行；`AdapterSlot` 不另设计时器，不在外层重试，也不把超时改判成允许。配置了外部槽后，I3 `AuthorizationRouter` 不得回退到 `ManualProvider`。

Z4 只消费 I3 最终给出的、仍然新鲜且未消费的 `Grant`。Z4 不重新解释 provider 的原始决定，不自行签发授权，也不自行代替 consumer 写入“已消费”。consumer 是消费事实的唯一权威。

本组合不引入 SDK、网络客户端、密钥、签名、摘要（digest）或新的身份协议。provider 描述、决定、授权引用和证据引用都只是普通数据与普通字符串引用；不能把引用当作密码学证明。

## 二、唯一硬超时组合

### 2.1 开机探测也在 I3 边界内

`AdapterSlot.open()` 不是直接调用 provider 的 `describe()`，而是把只做描述探测的 provider 视图交给 `authorize_with_provider`。该视图在 I3 完成描述校验后返回惰性的 `DENY/DESCRIBE_ONLY`，不会调用真实 provider 的 `authorize()`。

因此开机描述同样受 I3 硬超时约束。成功时钉住 `provider_id` 与 `version`；失败、超时、不可用、非 `external` 模式或身份漂移都进入 `FAILED`，不会留下半开槽。

### 2.2 授权调用只走 I3

正式授权时，`AdapterSlot.authorize()` 使用钉住描述的 `_PinnedProvider` 视图，再次调用 I3 `authorize_with_provider`。I3 在新线程中执行 provider 调用并等待结果；超时返回 `UNKNOWN`，不把后台晚到结果当作本次授权结果。

- `AuthorizationRouter` 的外层硬超时覆盖整个 slot 调用，端到端等待以该外层为上限。
- slot 内的 I3 边界约束其 `describe()` 与 `authorize()`；直接使用 slot 时，这一层就是唯一硬超时来源。
- 两层使用同一个明确、有限、正数的 `timeout_seconds=T`；生产配置不得使用 `None`、无穷或非数。
- I3 的超时是停止等待并失败关闭，不是强杀 provider 线程。晚到结果只能按 generation token 规则处理，不能改变已返回的结论。

### 2.3 超时与异常后的动作

| 情况 | 槽状态 | 返回 | 后续 |
|---|---|---|---|
| `open()` 超时或异常 | `FAILED` | `False` | 不调用真实授权；只能显式重新 `open()` |
| 授权超时 | `FAILED` | `UNKNOWN/PROVIDER_TIMEOUT` | 不自动重试；只能显式重新 `open()` |
| provider 异常 | `FAILED` | `UNKNOWN/PROVIDER_FAILURE` | 不泄漏异常原文 |
| 非 `Decision` 或畸形决定 | `FAILED` | `UNKNOWN/MALFORMED_DECISION` | 不复制原始载荷 |
| 正常 `DENY` | `OPEN` | `DENY` | 不产生 grant，不消费 |
| 正常 `ALLOW` | `OPEN` | 带新鲜 I3 `Grant` 的 `ALLOW` | 交给 Z4 消费流程 |
| 外部槽失败 | `FAILED` | 非 `ALLOW` | 路由器不得改用 manual |

## 三、generation token：晚到结果不能复活槽

`generation`（别名 `generation_token`）是单调递增的槽生命周期序号，不是授权令牌，也不能替代 `grant_ref`。

1. 开始一次 `open()` 或 `authorize()` 时，在锁内读取当前 generation，并进入 `CALLING`。
2. 调用返回后，只有 generation 仍相同且状态仍为 `CALLING`，结果才能提交槽状态。
3. 失败关闭、显式重开和 `close()` 都推进 generation；重开成功也使用新一代。
4. 旧调用晚到时返回 `UNKNOWN/STALE_RESULT`；若槽已关闭则返回 `UNKNOWN/SLOT_NOT_OPEN`。旧结果不得改写状态、能力描述、原因码或 generation。
5. `close()` 是终态，后续 `open()` 抛 `SlotClosedError`；晚到的 `ALLOW`、`DENY`、`UNKNOWN` 都不能把 `CLOSED` 改回 `OPEN`。

这条规则只防止旧授权调用污染槽生命周期。Z4 是否允许执行，仍取决于当次 consumer 对 grant 与幂等键的原子判定。

## 四、Z4 消费的共同前置条件

调用方必须显式选择一条分支：`NORMAL`（账本 intent 正常消费）或 `RECOVERY`（I5 恢复后消费）。分支缺失、未知或同时多选，必须在任何 intent、consumer 或业务写入前拒绝；不得靠默认值补成“正常分支”。

两条分支共同遵守：

- 输入必须是 I3 的 `ALLOW` 决定，并携带与请求、provider 身份及版本完全绑定的新鲜 `Grant`。
- grant 必须未过期、未撤销、未消费，`operation_id` 为空，`attempt=0`；决定中的授权引用必须等于 `grant_ref`。
- 幂等身份是三元组 **`(grant_ref, operation_id, attempt)`**。三元组与载荷均相同才是重放，返回既有结果，不再次消费、不重复业务写入；同键不同载荷、复用已消费 grant 或改用其他键绕过消费均拒绝。
- consumer 是唯一有权把 grant 记为已消费的组件。编排层、manual 回调、恢复器和业务函数都不能直接写 `consumed=True` 或伪造消费结果。
- manual 回调只提供人工确认或证据引用，不直接改消费状态。回调与 consumer 的消费判定互斥：同一 grant／operation 的回调重入必须被拒绝或串行化为既有结果，不能绕过 consumer 再消费一次。
- 幂等判定、消费结果和业务写入必须使用同一个本地事务边界；不得先独立提交消费、再尝试业务写入。

## 五、流程 A：NORMAL，intent → consumer → 原子提交

```text
写账本 intent（已提交，可恢复）
  → 调用唯一 consumer
  → 一个本地事务：
      result 事件 + grant.consumed + business 同变
  → 提交
```

1. 先写 intent，记录分支、work order、grant 引用、operation、attempt 与幂等三元组。intent 是恢复线索，不是消费成功证明。
2.  intent 提交后调用 consumer。consumer 在事务内重新检查幂等键、grant 新鲜度和绑定关系；不能只信调用方传来的 `ALLOW`。
3. consumer 返回可提交结果后，在**同一个 SQLite 事务**中写 result、把 grant 标为已消费并完成 business 状态变更。三项要么全提交，要么全回滚。
4. 事务失败不得留下“已消费但 business 未写”或“business 已写但未消费”的半成品；已提交 intent 保留，按 RECOVERY 分支处理。
5. consumer 在提交前失败或结果不确定时，不得由编排层补写消费成功。重复调用只按幂等三元组返回既有结果或拒绝冲突。

## 六、流程 B：RECOVERY，ACTIVE 提交后消费

```text
I5 恢复确认 ACTIVE 已提交
  → 进入 RECOVERY 分支
  → 调用唯一 consumer 完成消费
  → 任一失败：HALTED
```

1. 恢复流程以 I5 的 `ACTIVE` 已提交事实为前提，不得回滚或改写 `ACTIVE` 来“配合”授权消费。
2. `ACTIVE` 提交后才允许 consumer 进行消费；恢复器不能因为进程重启就把 intent 当成已消费。
3. 消费仍走同一个 consumer、同一个幂等三元组和同一个原子提交规则。恢复不是第二次授权，也不是第二次业务执行。
4. consumer 超时、异常、冲突、grant 失效、事务失败或结果不确定，恢复状态一律进入 `HALTED`；保留现场，不自动重试、不改写旧账、不猜测外部结果。
5. `HALTED` 后的人工处理必须留下新的处理记录，并通过 consumer 的幂等面收敛；不能直接手改 consumed 或 business。

## 七、consumer 唯一权威与 manual 回调互斥

consumer 的判定顺序固定为：验幂等三元组 → 验 grant 绑定与新鲜度 → 验分支及恢复前置 → 原子写消费与业务 → 返回结果。任何前置失败都不能产生消费成功记录。

manual 回调与 consumer 的关系是“提供证据”与“执行消费”的关系，不是两个并行的消费写者：

- 回调不得调用另一个写者直接设置消费位，不得在 consumer 事务外提前提交 business。
- 同一消费键上，回调重入、并发回放和恢复重放都必须汇入 consumer 的同一判定，不能形成第二套状态机。
- 回调不能把 provider 的异常文本、密钥、签名或任意载荷带入账本；只接收普通引用与封闭原因码。

## 八、`compensation_unknown`：结果不确定就停

当业务或补偿动作已经可能产生外部副作用，但本地无法确认其结果时，状态记为 **`compensation_unknown`**：

- 不写成成功，不写成已补偿，不自动重试，不猜测外部系统状态。
- 保留原 intent、原幂等三元组、原 grant 引用和已落账结果；需要人工或外部查询提供新的普通证据引用。
- 在结果重新由 consumer 收敛前，相关恢复流程保持 `HALTED`。
- `compensation_unknown` 是“不知道”的显式状态，不是允许继续执行的占位状态。

## 九、无 SDK／密钥／签名／digest 的生产约束

- `AdapterSlot` 只依赖 I3 合同与普通 Python 数据；不包含 IdP SDK、HTTP 客户端、云厂商 SDK 或 manual provider 实现。
- 不接收 API key、access token、Bearer、私钥、PEM、密钥 URL 或含凭据的查询参数；secret guard 在 provider 调用前或结果接纳前失败关闭。
- provider 返回的 `authorization_ref`、`evidence_ref`、`approved_by` 只是非空普通字符串引用，不承载、不验证签名。
- 本组合不新增摘要字段、不生成 digest、不把 digest 当授权或消费证明；追溯依赖只追加账、幂等键、事务原子性和 generation token。
- 不接受隐式 fallback provider。未配置外部槽时，I3 才按自身合同选择 manual；一旦配置外部槽，失败不能降级到 manual。
- manual 的当前人工授权口径是用户单人批准（`human-single-approval`、`required_approvals=1`、`high_risk_approvals=1`）：OpenCode 建单并执行，用户批准，mcode CLI 独立验收；不要求第二个人类，`acceptor != approver` 保留。

## 十、验收与证据

本件只新增本文，不改代码。基线复跑：

```bash
env PYTHONPATH=py python3 -m unittest runtime.tests.test_governance_provider_adapter
env PYTHONPATH=py python3 -m unittest runtime.tests.test_governance_provider_adapter runtime.tests.test_governance_auth
```

2026-12-05 实测：I6 围栏 **32 项通过**；I6＋I3 合计 **61 项通过**。覆盖内容包括：开机与授权硬超时、无重试、无 manual 回退、generation token、关闭后晚到结果不复活、grant 绑定与新鲜度、畸形决定失败关闭、secret guard、包内无 SDK／加密依赖。

文档机械检查：必需章节与关键约束均在本文可检索；`git diff --check` 无空白错误。Z4 两种流程的运行时验收仍以 Z4 合同及其自身围栏为准，本文不把 I6 单包测试冒充为 Z4 端到端测试。
