# I3 授权接口交付报告

- 席位：I3（授权接口）
- 分支：`law/redesign-i3-auth`
- 基线：`master@04597065`
- 日期：2026-12-05
- 结论：一次性工单、人工双人复核、三盏灯分离、外部 provider 失败关闭与 I1 追加接线协议均已实现；目标测试 29 项全绿。

## 一、交付文件

只新增任务允许的 8 个文件：

- `py/governance_auth/__init__.py`
- `py/governance_auth/contracts.py`
- `py/governance_auth/manual.py`
- `py/governance_auth/provider.py`
- `py/governance_auth/lights.py`
- `py/governance_auth/store.py`
- `runtime/tests/test_governance_auth.py`
- `experiments/rigs/redesign-i3/REPORT.md`

未修改现有源码、生产 `ledger/`、`~/.sih` 或 master；未 import 或修改 I1；未跑生产门。

## 二、公开接口

包面 `governance_auth` 导出：

- 数据契约：`WorkOrder`、`Approval`、`AuthorizationRequest`、`Grant`、`Decision`、`ConsumeResult`、`ProviderDescription`、`LightState`、`AppendResult`。
- 枚举：`RiskLevel`、`DecisionStatus`、`WorkOrderStatus`、`ConsumeStatus`、`WriteZone`。
- 默认实现：`ManualProvider`。
- 外部边界：`ExternalProvider`（`Protocol`）、`authorize_with_provider(...)`、`AuthorizationRouter`。
- 三盏灯：`Lights`，常量 `AUTHORIZED`／`EXECUTED`／`ACCEPTED`。
- 追加入线：`EventAppender`（`Protocol`）、`append_with_authorization(appender, grant, request)`、`GovernanceStore`。

冻结接口均落位：

```python
class ManualProvider:
    def create_work_order(self, ...) -> WorkOrder: ...
    def approve(self, work_order_id, *, principal, evidence_ref) -> Approval: ...
    def authorize(self, request) -> Decision: ...
    def consume(self, grant_ref, *, operation_id) -> ConsumeResult: ...

class ExternalProvider(Protocol):
    def describe(self) -> ProviderDescription: ...
    def authorize(self, request) -> Decision: ...

class Lights:
    def authorized(...) -> None
    def executed(...) -> None
    def accepted(...) -> None
    def snapshot(...) -> LightState
```

## 三、manual 默认流程

1. `create_work_order` 冻结工单号、版本、目标、操作、范围、期望状态版本、风险级、有效期、请求人；工单号不可复用。
2. `approve` 记录批准人普通引用。默认要求两名不同批准人；请求人不得批准自己的生产写；同一批准人重复签字不计第二票。
3. 高风险工单至少保留两名批准人，即使调用方把默认批准数降为一名，也会被高风险下限拉回两名。
4. `authorize` 逐项核对工单号、版本、目标、操作、范围、期望状态版本、风险、请求人和有效期；过期、撤销、已消费、批准数不足均返回非 ALLOW。
5. 授权前重复调用返回同一授权引用，不制造第二张授权；首次 `consume` 产生 `attempt=1` 并把工单钉为已消费。
6. 重复消费返回 `REPLAY`，不产生新授权；重试的新 attempt 由集成层执行账记录，不能绕过一次性授权。

## 四、三盏灯

`Lights` 分别记录：

- `AUTHORIZED`：授权引用存在；
- `EXECUTED`：执行引用与执行账号存在；
- `ACCEPTED`：独立验收引用与验收账号存在。

硬顺序为 `AUTHORIZED → EXECUTED → ACCEPTED`。执行者不能验收自己的执行；`LightState` 只暴露三个独立布尔值与引用，不提供 `GREEN`／`green` 合并态。

## 五、provider 边界

- 未配置外部 provider 时，`AuthorizationRouter` 使用 `ManualProvider`。
- 一旦配置外部 provider，`describe()` 或 `authorize()` 报错、超时、返回 UNKNOWN、返回非 `Decision`、范围／版本／目标／操作／有效期不匹配，均失败关闭。
- 外部 provider 失败后绝不静默回退到 manual；测试用计数 manual 证明回退调用数为零。
- 本席不实现 SDK、不托管密钥、不解析签名、不引入密码学库；只保留 `describe()`／`authorize()` 抽象与普通引用。
- 测试以 AST 扫描包内 import，排除 `cryptography`、`Crypto`、`hashlib`、`hmac`、`ssl`、`jwt`、`nacl`。

## 六、I1 追加入线协议

`EventAppender` 只要求：

```python
def append(self, event_type: str, payload: Mapping[str, Any]) -> Any: ...
```

`append_with_authorization(appender, grant, request)` 在同一事务边界内完成授权消费与 `authorization.consumed` 事件追加：

- appender 提供 `transaction()` 时，消费与追加都在该事务内；
- fake appender 无事务时也可验证协议；
- 追加失败会回滚本席可回滚的内存消费，避免假消费；
- 事件只写工单／授权／操作／attempt／provider 等引用与绑定字段，不写密钥或签名材料。

`GovernanceStore` 另把授权区、执行区、验收区设为三个独立 appender，并校验写人集合；执行写人不得同时拥有授权区或验收区写权。

## 七、测试

验收命令：

```bash
cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest tests.test_governance_auth -v
```

覆盖：双人批准、自批拒绝、重复批准者、高风险双批准、一次性消费、重复消费、过期、撤销、范围／目标／操作／状态版本不符、三盏灯顺序、禁止自验、provider 异常／超时／UNKNOWN／畸形／范围不符失败关闭、禁止静默回退、无密码学 import、fake appender 原子接线、三区写权分离。

末 5 行：

```text
test_work_order_is_consumed_once_and_replay_is_rejected ... ok
----------------------------------------------------------------------
Ran 29 tests in 0.020s

OK
```

## 八、偏差与边界

- 功能偏差：无。
- 明确边界：`ManualProvider` 当前是进程内状态机；持久化由 I1／集成层的三区只追加账承担。真实事务、外部 provider SDK、OS 账号与目录权限均不在本席实现范围内。
- 生产状态未改变，未执行 merge／rebase／push。
