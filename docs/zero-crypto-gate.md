# Z7 零密码学机械门与普通引用冲突检查

本件实现 `CCR-ZCODE-RULING.md` Z7 的可执行子集：静态扫描目标包及其本地依赖图，机械拒绝密码学 import、依赖、字段、默认值和调用；同时提供只在单次对账请求内生效的 `OpaqueRef` 字节冲突检查。

## 边界

- 不扫描全仓，只扫描调用方明确列出的目标、依赖根、schema/golden 与依赖清单。
- 不把注释或 docstring 中的普通词当成密码学实现；判红看 AST、JSON 字段和实际调用。
- `OpaqueRef` 只是定位与命名，不是真实性证明，不由内容生成，也不含 digest、签名、密钥或证书材料。
- 冲突检查不建持久注册表、不写生产、不跨请求保留状态。跨重启或离线副本再次碰面时，只比较本次请求中的实际字节。

## 机器接口

工具：`tools/zero_crypto_gate.py`。两种调用都输出单行 JSON；退出码 `0`＝通过，`1`＝机械红，`2`＝输入或配置错误。

### 1. 零密码学门

```sh
python3 tools/zero_crypto_gate.py gate \
  --repo . \
  --target py/governance_ledger \
  --target py/governance_auth \
  --dependency-root py \
  --dependency-manifest pyproject.toml \
  --schema path/to/schema.json \
  --golden path/to/golden.json \
  --allow-edge governance_replica:governance_ledger
```

也可使用 JSON 配置：

```json
{
  "targets": ["py/governance_ledger"],
  "dependency_roots": ["py"],
  "dependency_manifests": ["pyproject.toml"],
  "schema_files": [],
  "golden_files": [],
  "allowed_local_edges": []
}
```

```sh
python3 tools/zero_crypto_gate.py gate --config path/to/gate.json
```

本地依赖边必须逐条授权；已知密码学/秘密设施没有豁免开关。未列出的外部 import 若没有依赖清单，或清单未声明该依赖，结果为 `Z7_DEPENDENCY_GRAPH_INCOMPLETE`。

### 2. 单请求 ref 冲突检查

输入文件或 stdin：

```json
{
  "scope": "single_reconcile_request",
  "observations": [
    {
      "kind": "package",
      "ref": {"copy_id": "copy-a", "source_id": "source-a", "local_id": "package-1"},
      "content_b64": "AA=="
    },
    {
      "kind": "package",
      "ref": {"copy_id": "copy-a", "source_id": "source-a", "local_id": "package-1"},
      "content_b64": "AQ=="
    }
  ]
}
```

```sh
python3 tools/zero_crypto_gate.py ref-conflicts --input path/to/request.json
```

`kind` 闭集为 `package`、`inventory`、`checkpoint`。三类之间不串键。同 kind、同规范 ref、同字节是重复引用；同 kind、同规范 ref、异字节返回 `REF_CONTENT_CONFLICT`、`INCOMPLETE_PACKAGE`、要求冻结且不允许干净报告。下一次函数调用或 CLI 调用都是新请求，不继承上次冲突。

## 原因码

| 原因码 | 含义 |
|---|---|
| `Z7_GATE_OK` | 扫描面通过 |
| `Z7_CRYPTO_IMPORT` | 静态或动态导入密码学模块 |
| `Z7_CRYPTO_DEPENDENCY` | 依赖清单或本地依赖图进入密码学/秘密设施 |
| `Z7_CRYPTO_FIELD` | 代码、schema 或 golden 出现禁用字段 |
| `Z7_CRYPTO_CALL` | 密码学 API、digest 调用或密码学 CLI |
| `Z7_SHA_UNAUTHORIZED` | 本批出现 SHA/digest 默认值或显式值 |
| `Z7_DEPENDENCY_EDGE_UNAUTHORIZED` | 本地包依赖边未逐条授权 |
| `Z7_DEPENDENCY_GRAPH_INCOMPLETE` | 外部依赖缺少清单或未声明 |
| `INVALID_GATE_CONFIG` | 门配置错误 |
| `INVALID_OPAQUE_REF` | ref 缺字段、空字段、类型错误或有未知字段 |
| `INVALID_REF_KIND` | ref kind 不在闭集 |
| `INVALID_REF_CONTENT` | 内容不是合法 base64 或不可变字节 |
| `INVALID_REF_REQUEST` | 请求形状错误 |
| `REF_SCOPE_VIOLATION` | 请求声称单请求之外的冲突作用域 |
| `REF_CONTENT_CONFLICT` | 单请求内同 ref 异实际字节 |
| `DUPLICATE_REFERENCE` | 单请求内同 ref 同实际字节 |
| `REF_SCOPE_OK` | 本次请求未发现 ref 内容冲突 |

## 测试

测试文件：`runtime/tests/test_zero_crypto_gate.py`。所有夹具只写 `TemporaryDirectory`，不碰生产路径。

使用既有 macOS Seatbelt 围栏 runner 运行（runner 的代码树在本命令中切到本工作树，沙盒实现仍由 runner 原加载路径提供）：

```sh
python3 -c 'import importlib.util,sys; from pathlib import Path; p=Path("/Users/moc/workspaces/SiAgent/sihankor-wt-arch-prep/experiments/rigs/architecture-prep/run_adr005_fenced_tests.py"); s=importlib.util.spec_from_file_location("z7_fenced_runner",p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.load_sandbox(); m.CODE=Path("/Users/moc/workspaces/SiAgent/sihankor-redesign-wave4-zero-crypto"); sys.argv=[str(p),"--pattern","test_zero_crypto_gate.py","--start","runtime/tests"]; raise SystemExit(m.main())'
```

覆盖：正对照、禁止 import、禁止 digest 字段、禁止 digest 调用、禁止依赖、未授权依赖图边、schema 字段、单请求冲突、跨请求不误报、同 ref 同字节、不同 ref 同字节、copy/source 身份缺失、未知 ref 字段、CLI JSON 原因码。
