# Z7 依赖清单口径：显式 stdlib-only 允许空清单

- 日期：2026-12-05
- 适用范围：`law/redesign-wave4-teamb-integration-v4-z7` 候选树
- 结论：**在当前目标包机械证明只使用 Python 标准库与已登记本地包的前提下，`dependency_manifests=[]`、`distributions=[]`、`stdlib_only=true` 是合法且失败关闭的依赖声明。**

## 1. 权威依据

- `CCR-ZCODE-RULING.md` Z7：目标包与运行依赖图绝对禁止密码学、签名、keyring、nonce、证书链及任何 digest；没有要求必须存在某种包管理器文件。
- `CCR-ZCODE-SUPPLEMENTAL-RULING-001.md` 机械缺陷第 9 项：要求补 Z7 目标 manifest、依赖清单与五层门单命令；其中的“依赖清单”是机器可读声明，不限定文件格式或必须非空。
- `contract-rounds/artifacts/Z7-REF-SCOPE-ZEROCRYPTO-GATE.md` §8.3：若工作树没有 Python 依赖清单，门应记录 `dependency_manifest_absent`，不得据此声称依赖面已证明为零；须由目标仓补清单或签明 stdlib-only 结论。

本文件即当前候选树的 stdlib-only 结论，配合下列机械证据与测试生效。

## 2. 当前候选树的机械事实

在基线 `3b9436d2c78df424814a4af2c63d88e055abaa9d` 加 Z7 修复后的候选树上：

```bash
git ls-files 'pyproject.toml' 'requirements*.txt' 'setup.py' 'setup.cfg' 'uv.lock' 'poetry.lock' 'Pipfile*'
```

结果为空：当前候选树没有 tracked Python 包管理器清单或 lockfile。

`tools/zero_crypto_dependencies.json` 因此显式声明：

```json
{
  "dependency_manifests": [],
  "distributions": [],
  "stdlib_only": true
}
```

Z7 单命令对目标包与本地 import 闭包实测 `external_imports=0`、`dependency_manifests=0`。这不是“未检查”，而是“只允许标准库与已登记本地包”的失败关闭声明。

## 3. 门禁规则

1. `stdlib_only=true` 且依赖清单、distribution 均为空时，合法；但任何外部 import 仍机械红。
2. `stdlib_only=true` 时出现任何 distribution，机械红；不得用声明外部依赖的方式绕过标准库边界。
3. `stdlib_only=false` 时，任何外部 import 必须能在 `distributions` 中逐项找到声明，否则机械红。
4. 依赖清单文件中的每个 distribution 必须逐项出现在 `distributions` 中，否则机械红。
5. 任何被禁 distribution 在任何模式下都机械红。
6. 将来引入第三方依赖时，必须同时更新依赖清单/distribution 声明与测试；不得静默保留空清单。

## 4. 边界

- 本结论只覆盖当前 V4-Z7 候选树的目标包与本地 import 闭包，不覆盖无关子项目、生成物或生产环境。
- 不授权任何密码学依赖、可选 SHA-256、生产写入、合并或推送。
- `production_writes_authorized=false`。
