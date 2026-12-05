# I6 生产组合文档｜Provider v0.4 × I3 授权 × Z4 消费

> 状态：provider v0.4 契约与 golden 已落地；生产仍零写，`production_writes_authorized=false`。
> 基线：`law/redesign-wave4-provider-v04`，基于 I6 `f0abb41f`。
> 范围：只说明 I6 适配器、I3 真实类型与集成层的边界；本文不是新的授权源、consumer、生产路由器或部署记录。

## 一、一句话结论

外部 provider 仍然只有两个方法，形状不变：

```text
describe() -> I3 ProviderDescription
authorize(request: I3 AuthorizationRequest) -> I3 Decision
```

I6 只做三件事：用 I3 真实类型运输描述、请求、决定和 Grant；用 I3 的硬超时边界围住 provider 调用；用 generation token 拒绝晚到结果。**consumer 与生产路由归 I3／集成层，I6 不实现、不替代。**

```text
调用方
  → I3 AuthorizationRouter(manual, AdapterSlot, timeout=T)
  → I3 authorize_with_provider(slot, request, timeout=T)
  → AdapterSlot.authorize(request)
  → I3 authorize_with_provider(固定身份视图, request, timeout=T)
  → 外部 provider.describe() / provider.authorize()
  → I3 Decision / Grant
  → 集成层的唯一 consumer 或 manual 旧回调
```

配置外部槽后，provider 失败、超时、返回 UNKNOWN 或畸形结果都失败关闭；I3 路由器不得回退到 `ManualProvider`。I6 也不自动重试、不自动补偿、不静默降级。

### 1.1 人工授权只有用户一人批准

按 `CCR-ZCODE-DIRECTION-CORRECTION-002.md`，当前活跃口径撤销“人工双人复核／dual-control／required_approvals=2”：

- 唯一人类批准者是用户本人；不需要第二个人类批准者。
- OpenCode 代表用户创建一次性工单，也是执行者；请求者与执行者记录为 OpenCode 执行身份。
- 批准者记录为用户身份。
- provider v0.4 固定 `mode=human-single-approval`、`required_approvals=1`、`high_risk_approvals=1`。
- mcode CLI 是独立验收者，不是第二次批准；`acceptor != approver` 保留，即 mcode 与用户分离。
- 一次性工单、范围绑定、有效期、消费一次、失败关闭、三盏灯分离全部保留。

### 1.2 生产恢复预先裁定

mcode CLI 独立验收与独立收工都通过后，立即恢复生产写入，不再要求用户第二次人类批准。恢复前必须同时满足：

1. 窗口与范围匹配；
2. 生产哨兵通过；
3. 写者锁通过；
4. DB holder 通过；
5. 页账通过；
6. master 预检通过。

任一失败即不得恢复。该预先裁定不改变当前 `production_writes_authorized=false`；V1／V2 未全绿前仍不得生产写入，也不授权生产复原、切换、旧证据改写或 seq 重放。

## 二、provider v0.4 契约工件

| 文件 | 作用 |
|---|---|
| `py/governance_provider_adapter/provider-v4.schema.json` | 版本化 schema；精确字段白名单；未知字段、缺字段、旧 v1 均拒绝 |
| `py/governance_provider_adapter/provider-v4.golden.json` | 18 个冻结向量；每个同时保存 JSON 值、规范文本与规范 base64 字节 |
| `py/governance_provider_adapter/contract.py` | 规范编码／解码与 I3 真实类型投影；不调用 provider、不消费 Grant、不写账 |
| `runtime/tests/test_governance_provider_adapter.py` | 真实适配器回归＋golden 独立重编码＋负例 |

schema 覆盖六种记录：

- `provider-describe/v4`：真实 I3 `ProviderDescription`，描述固定为 `human-single-approval`。
- `provider-approval-policy/v4`：用户单人批准、OpenCode 请求／执行、用户批准、mcode 独立验收。
- `provider-decision/v4`：真实 I3 `Decision`＋`AuthorizationRequest`＋可选 `Grant`；ALLOW／DENY／UNKNOWN 分型。
- `provider-lifecycle/v4`：generation、状态、超时、调用计数、晚到结果、fallback／retry 零调用证据。
- `provider-integration-boundary/v4`：R3／R5／R8 的集成层边界，以及 mcode 独立验收＋独立收工后的生产恢复预检。
- `provider-control-rejection/v4`：rejected／timeout／unconfirmed 的独立 R8 回执外形。

golden 覆盖：describe、用户单人批准政策、ALLOW／DENY／UNKNOWN、Grant 全字段绑定、generation 失败／重开／关闭、open 硬超时、authorize 硬超时、晚到结果拒绝、禁止 fallback、禁止重试，以及 R3／R5／R8 与生产恢复边界。

## 三、规范字节与零密码学

规范字节固定为 UTF-8 JSON：

1. 无 BOM、无结尾换行、无无意义空白。
2. 对象键按 schema 的 `x-canonical-order`；数组顺序是字节的一部分。
3. 非 ASCII 直接输出 UTF-8；不做 Unicode 归一化。
4. 时间统一为 UTC `Z`；拒绝 NaN／Infinity、重复键、未知键和缺键。
5. 解码后重新编码必须逐字节等于原字节，否则判 `NONCANONICAL_BYTES`。
6. 顶层 provider v1 和未知版本判 `UNSUPPORTED_SCHEMA_VERSION`。
7. 任何 API key、access token、Bearer、PEM、私钥、签名、证书、密钥 URL 或凭据查询参数均失败关闭。

本组合没有 SDK、HTTP 客户端、网络调用、密钥、签名、摘要（digest）或证书验证。`authorization_ref`、`evidence_ref`、`approved_by` 都只是普通不透明引用，不是密码学证明。base64 只是可逆编码，不是 digest。

## 四、I3 硬超时与 generation token

`AdapterSlot.open()` 把只做描述探测的视图交给 I3 `authorize_with_provider`，因此开机 `describe()` 与正式 `authorize()` 都受同一个 I3 硬超时约束。I6 不另设计时器。

- `open()` 超时／异常：`FAILED`，不调用真实授权；只能显式重新 `open()`。
- `authorize()` 超时：`UNKNOWN/PROVIDER_TIMEOUT`，`FAILED`；不自动重试。
- provider 异常：`UNKNOWN/PROVIDER_FAILURE`；不泄漏异常原文。
- 畸形决定：`UNKNOWN/MALFORMED_DECISION`；不复制原始载荷。
- 正常 DENY：保持 `OPEN`，无 Grant、无消费。
- 正常 ALLOW：保持 `OPEN`，返回与请求、provider 身份及版本绑定的新鲜 I3 Grant。

`generation`（别名 `generation_token`）是单调递增的生命周期序号，不是授权令牌。失败关闭、显式重开和 `close()` 都推进 generation；旧调用晚到时只能返回 `UNKNOWN/STALE_RESULT` 或 `UNKNOWN/SLOT_NOT_OPEN`，不得改写状态、能力描述、原因码或 generation。

## 五、R3：unfreeze 验权在集成层，I1 只留痕

R3 的权威边界固定为：

- I1 只检查 `authorization_ref` 非空、action／state 合法，并持久化完整审计；I1 不解析 Grant、不验证签名、不自行批准。
- 受权集成层必须在调用 I1 unfreeze 前验证引用指向真实 I3 Grant 或人工批准，并核对 principal、device、当前 `control_seq` 与有效期。
- false、unknown、过期一律失败关闭。
- 生产 unfreeze 在该验权链路实现并测试前保持关闭；开发 synthetic 也不得把“非空引用”冒充“已验证授权”。

I6 不批准 unfreeze，也不把 provider 的普通引用升级成授权证明。

## 六、R5：Z4 三类控制记录复用单张 `ledger_control`

Z4 的 intent／result／compensation 不另建授权控制表，统一写入 I1 单张只追加 `ledger_control`：

| action | 载荷落点 | 是否业务页 |
|---|---|---|
| `authorization.consume.intent` | `request_bytes`／`receipt_bytes` | 否 |
| `authorization.consume.result` | `request_bytes`／`receipt_bytes` | 否 |
| `authorization.consume.compensation` | `request_bytes`／`receipt_bytes` | 否 |

索引字段仍是 `control_id/device_id/action/previous_control_seq/event_head_id/state_after`。控制记录不分配 `local_seq`、不进入业务页集合、不点亮 I4 生产三灯。

两个消费流程保持分离：

1. **账本写流程**：intent 先单独提交 → 唯一 consumer 在事务外消费一次 → result＋`authorization.consumed`＋业务事件在同一个本地事务提交。
2. **恢复切换流程**：I5 `ACTIVE` 原子替换提交后才允许消费；失败或不确定即 `HALTED`，不回滚 ACTIVE、不自动重试、不 fallback manual。

注入 `GrantConsumer` 时，consumer 是唯一消费权威，严禁同时调用 Grant 的 `_consume/_rollback`；未注入时 manual Grant 旧回调是唯一消费口。两者不得同时供应。consumer 接收 `(grant, request)`，逐字段校验 `(grant_ref, operation_id, attempt)` 与全部绑定。rollback 只有明确返回 `True` 才算补偿确认；False、异常、超时、崩溃均为 `compensation_unknown`。

## 七、R8：拒绝／超时使用独立回执形状

rejected／timeout／unconfirmed 不使用 accepted 回执外形，统一采用独立的 `control-rejection-receipt/v1`：

```text
schema_version/control_id/action/device_id/reason_code/created_at
```

- `control_id`、`device_id` 可为 null；`echo` 可缺省或 null。
- 不要求缺字段的非法请求回显成“完整合法 Checkpoint ref”。
- 禁止携带 accepted 回执字段 `accepted/control_seq/checkpoint_ref`。
- provider v0.4 golden 分别冻结 rejected、timeout、unconfirmed 三个外形；I1 集成层负责把 provider 安全原因码映射到 I1 自己的 R8 闭集。

## 八、验收命令与证据

所有测试只在现有 macOS Seatbelt OS 围栏中运行，代码树只读，写入落 scratch；不执行 gates／signoff／page_ledger，不指向生产账本：

```bash
python3 /Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py \
  --start "$PWD/runtime/tests" \
  --pattern test_governance_provider_adapter.py \
  --timeout 300
```

2026-12-05 实测：**50 项通过，18 个 provider-v4 golden 向量逐字节独立重编码通过**；围栏 `child_process_count=1`、`returncode=0`、`timed_out=false`。测试使用真实 I3 类型与真实 `AdapterSlot`，只替换外部 provider 输入；无网络、IdP、SDK 或生产状态。
