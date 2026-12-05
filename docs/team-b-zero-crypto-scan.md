# Team B 零密码学扫描与普通引用规则报告

> 历史记录：本报告产生于补充裁定 R7 之前，文中“三类 ref 都只按单次对账请求比较”的口径已失效。当前口径以 `docs/zero-crypto-gate.md` 为准：checkpoint 为设备库持久唯一，package／inventory 为单次对账请求。

> 2026-12-05 追加：方向更正 002 已把人工授权改为用户单人批准；默认 Z7 manifest 现新增 `TB-INTEGRATION`。本报告历史读数不覆盖新增目标，当前结果以重新运行 `tools/run_zero_crypto_gate.py` 为准。

- 任务：`Z7-TEAMB-SCAN`
- 日期：2026-12-05
- 工作树：`/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-zero-crypto`
- 分支：`law/redesign-wave4-zero-crypto`
- 基准 HEAD：`7d57de614442131c409e5d03dc1d6686c3b6863e`
- 工具：`tools/zero_crypto_gate.py`
- 机器读数：[`team-b-zero-crypto-scan.json`](team-b-zero-crypto-scan.json)

## 一、结论

**已存在的 4 个 Team B 目标全部通过零密码学机械门；第 5 个集成目标当前不存在，未算通过。**

- 4 个目标均返回 `Z7_GATE_OK`，禁用 import、digest/密码学调用、秘密字段、动态 import 的发现数均为 0。
- 围栏内零密码学门测试：19 项全过，`returncode=0`、`timed_out=false`、`child_process_count=1`。
- 普通引用检查器：9 个用例全部命中预期原因码；同 ref 异内容返回 `REF_CONTENT_CONFLICT`，并要求冻结、禁止干净报告。
- 本单只读扫描外部工作树；未改代码、Team A 三包、生产、分支、自动化，未 merge/push。

## 二、为什么做这件事

ZCode 终裁 Z7 要求 Team B 目标包及运行依赖图绝对禁止 digest、签名、keyring、nonce、证书链和任何默认/非默认摘要；`package_ref/inventory_ref/checkpoint_ref` 只能是带 copy/source 身份的普通不透明引用。相同引用遇到不同内容，只在**单次对账请求**内拒绝，不承诺跨重启或跨离线副本全局唯一。

本单用已实现的机械门检查 Team B 已提交包，并用冻结 golden 的真实规范字节检查引用冲突规则。

## 三、显式目标与读数

| 目标 | 精确路径 | 仓库 HEAD | 结果 | 文件 | import | 本地边 | 外部 import | schema/golden |
|---|---|---|---:|---:|---:|---:|---:|---:|
| I2 基线 | `/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-i2/py/governance_replica` | `0335615fe0c09595ae4a83a9ffbff9e21da87a07` | `Z7_GATE_OK` | 7 | 22 | 1 | 0 | 0/0 |
| I4 基线 | `/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-i4/py/governance_acceptance` | `5444b36df0d6be99cf332aac5541e53b5f0b435a` | `Z7_GATE_OK` | 6 | 17 | 2 | 0 | 0/0 |
| I6 基线 | `/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-i6/py/governance_provider_adapter` | `705ee93b83f80d12221d36c53e21f2d9c3bebf71` | `Z7_GATE_OK` | 4 | 18 | 1 | 0 | 0/0 |
| I2 DecisionClaim | `/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-i2-claims/py/governance_replica` | `7c55995bb7a51c4e0fcdbdd25a2868a618e6355e` | `Z7_GATE_OK` | 8 | 30 | 1 | 0 | 1/1 |
| V1 集成 | `/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-v1-prep/py/governance_integration` | `5ae5a3afef339a57d9addb41221d42661912430a` | `TARGET_NOT_PRESENT` | — | — | — | — | — |

说明：

- “文件”是机械门扫描的目标及本地 import 闭包文件数，不只是目标目录文件数。
- 4 个目标仓根均没有 `pyproject.toml`。这轮门读数均为 `external_imports=0`，所以没有触发 `Z7_DEPENDENCY_GRAPH_INCOMPLETE`；这不等于证明未列出的运行依赖永远不存在。
- I6 的 `secrets.py` 含 `signature/keyring/nonce/certificate` 等拒绝词。它们是秘密材料护栏数据，不是密码学 import 或调用；机械门未误报。

## 四、每个目标的分类结果

| 目标 | 静态 import | digest/密码学调用 | 秘密字段 | 动态 import | 依赖图 | ref 规则 |
|---|---|---|---|---|---|---|
| I2 基线 | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `REF_SCOPE_OK`（仅检查器） |
| I4 基线 | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `REF_SCOPE_OK`（仅检查器） |
| I6 基线 | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `REF_SCOPE_OK`（仅检查器） |
| I2 DecisionClaim | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `Z7_GATE_OK` | `REF_SCOPE_OK`（仅检查器） |
| V1 集成 | `TARGET_NOT_PRESENT` | `TARGET_NOT_PRESENT` | `TARGET_NOT_PRESENT` | `TARGET_NOT_PRESENT` | `TARGET_NOT_PRESENT` | `TARGET_NOT_PRESENT` |

所有已存在目标的 `findings` 都是空数组。机器 JSON 保留了每条完整命令、退出码、计数、分类结果和原因码。

## 五、普通引用规则实测

输入字节来自冻结工件，不是随手编的字符串：

- package：`golden-vectors.json` 第一组 `package.canonical_base64` 解码后的规范包字节。
- inventory：同一组包内 Inventory，按 `i2-event-package-v2.schema.json` 的 `x-inventory-order` 序列化。
- checkpoint：`golden-vectors.json` 第一组 `checkpoint.canonical_base64` 解码后的规范控制记录字节。

| 用例 | 退出码 | 精确原因码 | 关键结果 |
|---|---:|---|---|
| 同 package ref、同字节 | 0 | `DUPLICATE_REFERENCE` | 不冻结，允许干净报告 |
| 同 package ref、异字节 | 1 | `REF_CONTENT_CONFLICT` | `INCOMPLETE_PACKAGE`，冻结，禁止干净报告 |
| 同 inventory ref、异字节 | 1 | `REF_CONTENT_CONFLICT` | `INCOMPLETE_PACKAGE`，冻结，禁止干净报告 |
| 同 checkpoint ref、异字节 | 1 | `REF_CONTENT_CONFLICT` | `INCOMPLETE_PACKAGE`，冻结，禁止干净报告 |
| 不同 kind、同 local id | 0 | `REF_SCOPE_OK` | 三类引用不串键 |
| 跨请求第一次 | 0 | `REF_SCOPE_OK` | 新请求，不继承旧冲突 |
| 跨请求第二次 | 0 | `REF_SCOPE_OK` | 同 ref 换内容也不跨请求冲突 |
| 缺 `source_id` | 2 | `INVALID_OPAQUE_REF` | 失败关闭 |
| 声称跨重启全局作用域 | 2 | `REF_SCOPE_VIOLATION` | 失败关闭 |

边界：以上验证的是 `zero_crypto_gate.py ref-conflicts` 检查器。**没有执行 Team B 包的运行时导出、对账、验收或 provider 路径**，因此不把检查器通过说成包内 ref 运行时实现已经证明。

## 六、围栏测试

复用既有 macOS Seatbelt 围栏 runner，代码树指向本工作树：

```sh
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("z7_fenced_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-zero-crypto"); sys.argv=[str(p),"--pattern","test_zero_crypto_gate.py","--start","runtime/tests"]; raise SystemExit(m.main())'
```

读数：`Ran 19 tests`、`OK`、`returncode=0`、`timed_out=false`、`child_process_count=1`。

## 七、复跑扫描

每个目标都显式传路径，不做全仓发现。完整命令见机器 JSON；以 I2 为例：

```sh
python3 tools/zero_crypto_gate.py gate \
  --repo /Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-i2 \
  --target py/governance_replica \
  --dependency-root py \
  --allow-edge governance_replica:governance_ledger
```

I2 DecisionClaim 另显式加入：

```sh
--schema py/governance_replica/decision_claim_v2.schema.json \
--golden py/governance_replica/decision_claim_v2.golden.json
```

## 八、未证明的事

1. V1 集成目录不存在，不能算绿。
2. 这轮没有包运行时探针，不能证明实际导出/对账/验收/provider 路径的 ref 行为。
3. 零密码学通过不等于 Z1–Z6 已满足；Team B 基线按清单仍是待 v0.4 签核后的适配前状态。
4. 未触碰生产，未把任何结果当作生产验收证据。
