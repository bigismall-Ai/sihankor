# DecisionClaim／CCR v0.4 独立解码器（第二实现验证）

- 日期：2026-12-05
- 性质：**v0.4 第二实现独立验证**，不是生产编解码器。
- 边界：**不替代 Team A／Team B／ZCode 三方签核**，不证明生产数据库、迁移或真实 writer 已实现契约。
- 改动范围：本说明、`tools/decision_claim_golden_decode.py`、`runtime/tests/test_decision_claim_golden_decode.py`；集成组装另修改 Team B 的 `governance_replica/claims.py` 与相关测试，不改 Team A 三包或生产路径。

## 1. 为什么做这件事

ZCode 终裁要求 DecisionClaim 的规范字节必须由第二实现独立解码，不能只靠第一实现自己编码后再自己解码。补充裁定 001 的机械缺陷第 6 项进一步要求：第二实现必须覆盖全部 golden 值对象、11 个契约样例、FreezeReceipt、control-request、DecisionClaim 与真实 control binding。

本解码器因此独立读取 schema 和 golden，自己校验字段、自己重建规范字节，再与 golden 逐项对表。

## 2. 覆盖范围

目标覆盖 **49 项**：

| 组 | 数量 | 内容 |
|---|---:|---|
| 主 golden v4 | 15 | event-type registry、legacy mapping、legacy AppendEnvelope，以及 bytes/text/json 三组的 AppendEnvelope、page、Checkpoint、EventPackage |
| 契约样例 | 11 | control-request；Z4 intent/result/compensation；I4 ALLOW/DENY/UNKNOWN binding；I4 ALLOW/non-ALLOW request/conclusion |
| Z2 控制 golden v2 | 19 | freeze/unfreeze request 与 receipt、replay、独立 rejection receipt、Checkpoint request/receipt/replay/rejection、冻结期 Checkpoint 控制行、I5 ref、I2 read request/result、opaque DecisionSlot transport、控制表权威违规拒绝 |
| DecisionClaim v2 | 4 | bytes/text/json 结论与 v2 `DeviceEventRef.supersedes` |

通过时，49 项都重建规范字节，并逐项比对 golden 的 `canonical_base64`／`page_base64`／`independent_decode`。

## 3. 独立性

- 仅使用 Python 标准库：`json`、`base64`、`struct`、`re`、`datetime` 等。
- 不 import 任何 `governance_*` 模块。
- 不 import 或调用 `hashlib`、`hmac`、`cryptography`。
- 不计算 digest，不生成签名，不建立 keyring、nonce 或证书链。
- 测试单独用 AST 检查解码器导入面，确认没有第一实现或密码学依赖。

## 4. 机械规则

1. 所有 JSON 先按严格 UTF-8 解析；重复键、非有限数、非法代理项一律拒绝。
2. DecisionClaim 使用排序键的规范 JSON；其他 CCR 对象按 schema 的 `x-canonical-order`／`required` 顺序重建。
3. base64 必须可逆且重新编码后逐字节相同；缺 padding、多余 padding、非零 pad bits、空白和 URL-safe 变体都拒绝。
4. 未知字段、缺字段、错误 schema version、v1 `stream/seq` supersedes 别名一律拒绝。
5. page 按 `page_schema` 选择 magic 和 header schema，核对 uint64-be header 长度、payload、`content_length` 与整页重序列化字节。
6. projected page 独立核对 source anchor、resolution 的 device/stream/seq/events_id/time/op_id/state/content 绑定；resolution 不冒充业务页。
7. EventPackage 核对 Inventory 连续覆盖、record/page/entry 一致、业务身份与 op_id 唯一、 projected 锚点唯一、父引用闭合、总页字节数。
8. 包内 Checkpoint control ref 必须解析到真实 I1 Checkpoint 记录；Z4 control ref 必须解析到真实 intent/result/compensation 记录，并逐字段核对 binding。
9. Z4 核对 intent 引用、consumer 绑定、CONSUMED 与 consumed 一致性、补偿只有 `rollback_outcome=true` 才算确认。
10. I4 核对 request/binding/conclusion 对应关系；非 ALLOW 不得出现 Grant、execution、evidence-face、check、command 或 reconciliation 字段。
11. 任意 JSON 结论或文本结论中出现 digest／签名／PEM 材料也拒绝，不只依赖信封 schema 的未知字段检查。

## 5. R6／R7 口径

- **R6**：I1 `ledger_control` 只运输 Team B 的版本化不透明 `decision_slots_bytes` 或普通引用。解码器检查 control-request 的 `decision_slots` 只能是 `{schema_version, content_base64}` 或 `{schema_version, ref}`，出现 `entity_kind/entity_id/slot_name` 即拒绝。DecisionClaim 的 slot／conclusion／supersedes 语义仍只由 Team B 拥有。
- **R7**：两种 ref 作用域分别标注、分别检查：
  - `checkpoint_ref`：`single_i1_device_database`，单个设备数据库内持久唯一。
  - `package_ref`／`inventory_ref`：`single_reconcile_request`，只在单次对账请求内比较实际字节。
  - 解码器拒绝把两者混成同一全局唯一性承诺。

## 6. 失败关闭

以下情况在装载或解码阶段直接失败，不返回干净报告：

- DecisionClaim schema／golden 缺失、不可读、重复键或身份错误。
- CCR schema、主 golden、控制 golden 缺失或损坏。
- golden 数量、11 个契约样例、19 个控制向量或 ref scope 标记不完整。
- canonical base64 与重建字节不一致。
- `independent_decode` 任一字段不一致。
- 加载后 schema／golden 被修改或删除。

## 7. 运行

全量自测：

```bash
python3 tools/decision_claim_golden_decode.py
```

输出单行 JSON 报告，包含 49 项计数、ref scope、逐项 canonical base64 与 `matches_golden=true`。

输出某个向量的规范字节：

```bash
python3 tools/decision_claim_golden_decode.py --case claim:text-with-supersedes
```

OS 围栏测试：

```bash
python3 /Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py \
  --start /Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-teamb-integration/runtime/tests \
  --pattern test_decision_claim_golden_decode.py \
  --timeout 300
```

当前集成结果：**18 tests，OK；child_process_count=1；returncode=0；timed_out=false**。权威引用为外部 `contract-rounds/artifacts/` 当前文件；实测 `golden-vectors.json` SHA-256=`e29e3cdda6a0fd85a72365580524b5f7a7f37c0a02755e483b0310c38f795a82`，`i4-acceptance-conclusion-v2.schema.json` SHA-256=`beb67490f43a362b416c1dd36152532a40139b38e76f8d8cb4d3e1b588cc7588`。未修改外部 schema／golden，未放宽解码器。

## 8. 与第一实现的一致性证明

测试对 4 个 DecisionClaim golden 分别调用：

- 本独立解码器；
- 第一实现 `governance_replica.claims.decode_decision_claim`。

逐项比较 `to_dict()`、`conclusion_bytes`、`supersedes.to_dict()` 与 `to_bytes()`，全部一致。该一致性只证明 DecisionClaim v2 的字节契约兼容，不把第一实现的内部规则带入本解码器。

## 9. 不做的事

- 不替代 Team A 对 v0.4 工件的签核。
- 不修改或旁路 I1/I2/I4/I5 生产代码。
- 不执行生产迁移、恢复、重放或写账。
- 不把本解码器通过解释为生产已实现契约。
- 不声称补充裁定其他返工项（例如 R7 的 accepted conclusion 非空证据／命令记录 golden 修订）已经由本件完成。
