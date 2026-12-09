# Z7 引用分域与五层零密码学机械门

本件实现 `CCR-ZCODE-RULING.md` Z7 与 `CCR-ZCODE-SUPPLEMENTAL-RULING-001.md` R7 的可执行口径：

- `checkpoint_ref` 的作用域是**单个设备数据库内持久唯一**，由持久存储接口负责跨重启幂等与异内容拒绝。
- `package_ref`／`inventory_ref` 的作用域是**单次对账请求**，不承诺跨重启、跨离线副本全局唯一。
- 三类引用都是普通不透明引用，不是真实性证明；本批任何 digest、SHA、签名、密钥、nonce、证书链均机械红。

## 一、单命令

```sh
python3 sih zero-crypto-gate
```

（H-01 起本闸收编成设备 `zero-crypto-gate`：**经总台**跑；直接跑入口件：
`python3 toolkit/devices/zero-crypto-gate/src/run_zero_crypto_gate.py`。）

默认读取：

- `toolkit/devices/zero-crypto-gate/src/zero_crypto_targets.json`（键 `zero_crypto_targets_json`）：显式目标、允许本地边、ref policy、schema/golden 与秘密护栏数据白名单。
- `toolkit/devices/zero-crypto-gate/src/zero_crypto_dependencies.json`（键 `zero_crypto_dependencies_json`）：显式依赖根、依赖清单、第三方发行件与 stdlib-only 口径。

命令只扫描 manifest 列出的目标及其本地 import 闭包，不做全仓发现。stdout 输出一行机器 JSON；退出码 `0`＝五层全绿，`1`＝机械红，`2`＝manifest／输入错误。

默认 manifest 冻结七个集成目标：I1、I2、I3、I4、I5、I6、TB-INTEGRATION。当前工作树已具备全部目标；缺任一目标时命令仍失败关闭并返回 `Z7_TARGET_MISSING`。只检查选定目标时可显式选择：

```sh
python3 sih zero-crypto-gate \
  --target-id I1 --target-id I3 --target-id I5
```

自定义 manifest：

```sh
python3 sih zero-crypto-gate \
  --target-manifest path/to/targets.json \
  --dependency-list path/to/dependencies.json
```

## 二、五层跑序

机器 JSON 的 `layer_order` 固定为：

1. `imports`：禁止密码学 import、禁止依赖清单／本地依赖图进入密码学设施、本地边逐条授权。
2. `digest_fields_and_calls`：digest／hash／checksum／SHA 字段、默认值、调用、schema 与 golden key。
3. `secret_materials`：签名、keyring、nonce、证书、私钥、token 等字段与 PEM／JWT 秘密材料字面量。
4. `dynamic_imports`：解析常量动态 import；不可解析、文件定位加载、`exec/eval` 动态代码失败关闭。
5. `ref_scope`：校验分域 policy，并真实跑跨请求、跨重启、scope 混用探针。

每层都有独立 `status`、`reason_code`、`counts` 与 `findings`；总 `reason_code` 取第一层失败原因。

## 三、目标 manifest

`toolkit/devices/zero-crypto-gate/src/zero_crypto_targets.json` 的关键形状：

```json
{
  "schema_version": "z7-target-manifest/v1",
  "repo_root": "..",
  "targets": [
    {"id": "I1", "path": "py/governance_ledger"},
    {"id": "I2", "path": "py/governance_replica"},
    {"id": "TB-INTEGRATION", "path": "py/governance_integration"}
  ],
  "schema_files": [],
  "golden_files": [],
  "allowed_local_edges": [
    ["governance_replica", "governance_ledger"]
  ],
  "ref_policy": {
    "package_ref": "single_reconcile_request",
    "inventory_ref": "single_reconcile_request",
    "checkpoint_ref": "single_i1_device_database",
    "digest_mode": "forbidden",
    "sha_mode": "forbidden",
    "global_ref_uniqueness": false,
    "opaque_ref_fields": ["kind", "copy", "source", "device"]
  },
  "secret_guard_data_files": [
    "py/governance_provider_adapter/secrets.py"
  ]
}
```

硬规则：

- `targets` 必须非空；每个目标必须有唯一 `id` 与显式 `path`。
- 目标路径不存在＝`Z7_TARGET_MISSING`；manifest 缺必填键＝`Z7_MANIFEST_INCOMPLETE`。
- `allowed_local_edges` 只授权精确 `from → to` 边；新边未登记即红。
- `secret_guard_data_files` 只放行 I6 `secrets.py` 一类护栏数据中的秘密材料字面量；该文件的 import、调用、字段仍受门约束。
- schema／golden 必须逐文件显式列出，不使用 `artifacts/` 全目录通配。

## 四、依赖清单

`toolkit/devices/zero-crypto-gate/src/zero_crypto_dependencies.json`：

```json
{
  "schema_version": "z7-dependency-list/v1",
  "repo_root": "..",
  "dependency_roots": ["py"],
  "dependency_manifests": [],
  "distributions": [],
  "stdlib_only": true
}
```

- 当前冻结口径为 stdlib-only；任何外部 import 或发行件声明均失败关闭。
- 若未来确有第三方依赖，必须先更新本清单并单独审查；密码学发行件没有豁免开关。
- `dependency_manifests` 只接受显式路径，不自动扫描无关子项目。

## 五、普通引用形状

```json
{
  "kind": "checkpoint_ref",
  "copy": "copy-A",
  "source": "source-A",
  "device": "device-A"
}
```

- 四个字段必须显式存在；未知字段拒绝。
- `copy`／`source` 必须非空；`device` 对 checkpoint 必须非空，对 package／inventory 可为 `null`。
- `kind` 闭集：`package_ref`、`inventory_ref`、`checkpoint_ref`。
- 规范 JSON 字段顺序固定为 `kind/copy/source/device`，只比较实际内容字节，不计算 digest。

### Checkpoint 持久存储接口

`CheckpointStore` 是唯一冲突权威接口：

```python
class CheckpointStore(Protocol):
    def checkpoint(self, ref: OpaqueRef, content_bytes: bytes) -> CheckpointResult: ...
```

仓内提供 stdlib-only 的 `SqliteCheckpointStore`，以 `(device_id, canonical_ref_bytes)` 为主键：

- 首次写入：`CHECKPOINT_CREATED`。
- 跨进程／跨重启同 ref 同字节：`CHECKPOINT_REPLAY_IDEMPOTENT`，保留首次记录。
- 跨进程／跨重启同 ref 异字节：`REF_CONTENT_CONFLICT`，不覆盖、不追加。
- checkpoint 未提供持久存储接口：`CHECKPOINT_STORE_REQUIRED`，失败关闭。

package／inventory 不访问该持久表；它们只在一次 `check_ref_conflicts(...)` 调用内比较字节。

## 六、ref 检查命令

```sh
python3 toolkit/devices/zero-crypto-gate/src/zero_crypto_gate.py ref-conflicts \
  --input path/to/request.json \
  --checkpoint-db path/to/device-checkpoints.sqlite
```

请求形状：

```json
{
  "scope": "typed_ref_domains",
  "observations": [
    {
      "ref": {
        "kind": "package_ref",
        "copy": "copy-A",
        "source": "source-A",
        "device": null
      },
      "content_b64": "AA=="
    }
  ]
}
```

含 checkpoint 观测时必须提供 `--checkpoint-db`；package／inventory 请求不需要数据库。

## 七、精确原因码

| 原因码 | 含义 |
|---|---|
| `Z7_GATE_OK` | 五层全绿 |
| `Z7_IMPORT_OK` | import 层通过 |
| `Z7_DIGEST_OK` | digest 字段／调用层通过 |
| `Z7_SECRET_MATERIAL_OK` | 秘密材料层通过 |
| `Z7_DYNAMIC_IMPORT_OK` | 动态 import 层通过 |
| `Z7_REF_SCOPE_OK` | ref 分域层通过 |
| `Z7_CRYPTO_IMPORT` | 静态或动态导入密码学模块 |
| `Z7_CRYPTO_DEPENDENCY` | 依赖清单或运行依赖图进入密码学设施 |
| `Z7_DEPENDENCY_EDGE_UNAUTHORIZED` | 本地包依赖边未逐条授权 |
| `Z7_DEPENDENCY_GRAPH_INCOMPLETE` | 外部依赖缺少清单或未声明 |
| `Z7_CRYPTO_FIELD` | 代码、schema 或 golden 出现 digest／hash／checksum／SHA 字段 |
| `Z7_CRYPTO_CALL` | digest、密码学 API 或密码学 CLI 调用 |
| `Z7_SHA_UNAUTHORIZED` | 本批出现 SHA／digest 默认值或显式值 |
| `Z7_SECRET_MATERIAL` | 秘密字段或 PEM／JWT 等秘密材料 |
| `Z7_DYNAMIC_IMPORT_UNRESOLVED` | 动态 import／动态代码目标不可解析 |
| `Z7_DYNAMIC_IMPORT_FORBIDDEN` | 文件定位动态加载被禁 |
| `REF_SCOPE_VIOLATION` | ref policy 或源码声称混用作用域／全局唯一 |
| `REF_DEVICE_REQUIRED` | checkpoint 缺显式 device |
| `CHECKPOINT_STORE_REQUIRED` | checkpoint 缺持久存储接口 |
| `REF_CONTENT_CONFLICT` | 同 ref 异实际字节 |
| `CHECKPOINT_CREATED` | checkpoint 首次持久化 |
| `CHECKPOINT_REPLAY_IDEMPOTENT` | checkpoint 跨重启同内容幂等 |
| `DUPLICATE_REFERENCE` | 单请求同 ref 同字节 |
| `REF_SCOPE_OK` | 本次请求未发现 ref 内容冲突 |
| `Z7_MANIFEST_MISSING` | manifest 文件缺失 |
| `Z7_MANIFEST_INCOMPLETE` | manifest 缺必填项 |
| `Z7_MANIFEST_INVALID` | manifest 形状或版本非法 |
| `Z7_TARGET_MISSING` | manifest 声明的目标路径不存在 |
| `Z7_TARGET_EMPTY` | 目标没有 Python 文件 |
| `Z7_TARGET_PARSE_ERROR` | 目标 Python 无法解析 |
| `Z7_DEPENDENCY_LIST_MISSING` | 依赖清单缺失 |
| `Z7_DEPENDENCY_LIST_INVALID` | 依赖清单非法 |
| `Z7_DEPENDENCY_MANIFEST_MISSING` | 显式依赖 manifest 路径不存在 |

## 八、测试

测试文件：`runtime/tests/test_zero_crypto_gate.py`。所有夹具只写 `TemporaryDirectory`，不碰生产路径。

使用既有 macOS Seatbelt 围栏 runner：

```sh
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("z7_fenced_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-zero-crypto"); sys.argv=[str(p),"--pattern","test_zero_crypto_gate.py","--start","runtime/tests"]; raise SystemExit(m.main())'
```

覆盖：五层正例、任意 digest 别名、秘密材料、动态 import 未解析、依赖边、manifest 缺项、scope 混用、缺 device／copy／source、checkpoint 跨重启幂等与冲突、package 跨请求不误报、单命令机器 JSON。

## 九、方向更正 002 与生产预决边界

- 人工授权是用户单人批准：`required_approvals=1`、`high_risk_approvals=1`、`human-single-approval`；OpenCode 建单并执行，mcode CLI 独立验收。
- 单人批准元数据与生产写恢复判定都是普通数据，不引入 digest、签名、密钥、nonce 或证书。
- `TB-INTEGRATION` 已纳入默认目标 manifest，确保 `governance_integration` 的单人批准与写恢复契约继续受五层零密码学门约束。
- 独立验收＋独立收工后立即恢复生产写是后续生产预决；本零密码学门不授权、不执行生产写。
