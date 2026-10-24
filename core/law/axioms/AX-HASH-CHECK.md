# AX-HASH 证书：身份派生的编码单射性（Lean 4 机器检查证明）

**一句话结论**：在「内容哈希单射」这一**显式声明、不证只假设**的密码学假设下，derive_identity 的编码链无歧义——"|" 拼接在段不含分隔符时可逆（分隔符不冲突的定理形式），si: 身份相等 ⟺ (canon, ctx_version, 排序后的上游身份) 三元组相等，且 ctx_version 对公理顺序不敏感。

对应公理文件：`core/law/axioms/AX-HASH.toml`（statement = `"content_hash(a) = content_hash(b) ⟺ a = b"`）。

## 证了什么（4 条）

| # | Lean 定理名 | 大白话 |
|---|---|---|
| 1 | `inter_split` | 编码可逆：非空、各段免 "\|" 的表，"\|" 拼接后能逐段拆回原表（split 是 join 的左逆） |
| 2 | `inter_inj` | 拼接单射：免分隔符的非空表由其拼接串唯一决定（编码无歧义） |
| 3 | `ident_eq_iff` | **主定理**：si: 身份相等 ⟺ canon 相等 ∧ ctx 相等 ∧ 排序后的上游身份表相等——身份完全由三元组决定 |
| 4 | `ctxVersion_perm` | 顺序不敏感：ctx_version 对公理表的任何置换不变（sorted 吸收顺序） |

## 假设清单（显式声明，`#print axioms` 如实列出）

- `contentHash_inj`：内容哈希单射——**AX-HASH 本体是密码学假设不是定理**（axiom-upgrade 分诊：不升格），本证书不证它、只拿它当假设用。单射假设下「身份等价 ⟺ 三元组等价」不受 Python 侧十六进制截断影响。
- 排序模型的 T1/T2/T3（全性／反对称／传递）：抽象全序公理，对任何全序成立；Python sorted() 是字典序全序，落在此口径内。
- BarFree 侧条件：编码各段不含 "\|"。实现侧成立（散文论证，见 .lean 文件头）：canon 由 render 产出、表达式词法不含 "\|"；ctx_version 与身份串是十六进制加前缀。

## 陈述的实际强度

1. **三元组的第三格**：等价关系落在「排序后的上游身份表」上，不是上游表本身——排序前的上游顺序不同不影响身份（这与实现一致：content_parts 只吃 sorted(ups)）。
2. **退化角**：拼接可逆性要求表非空（[] 与 [""] 拼接都是空串——Python "|".join 同款退化）；content_parts 首两格恒在，表长 ≥ 2，不落退化区。
3. **hash 只假设不构造**：sha256/截断不建模；结论是「单射下身份由三元组唯一决定」，不是「sha256 是单射」（后者为假，16 位截断有碰撞界）。

## 扩面（阶段二·体检五，2026-10-24 追加）：服务公式 THM-02 的附加定理

THM-02（tide-transaction.toml）：`state(tide.run(x)) = state(full(x))`——增量算完等于从头全算。
本文件追加其规格性质（确定性重算下不动点唯一、增量段＝全量）：

| # | Lean 定理名 | 大白话 |
|---|---|---|
| 1 | `stable_unique` | 不动点唯一：前 n 点各自稳定的两环境若在 ≥ n 处一致则全等（有界强归纳） |
| 2 | `full_stable` | 全量重算（sweep2 n env0）在前 n 点稳定 |
| 3 | `incremental_eq_full`【服务 THM-02】 | 边界一致（≥ n 处取全量值）时，增量段重算＝全量重算 |

模型同 AX-PAIRING.lean（hlocal＝拓扑编号使边严格降标；两文件各自独立、零 import）。
`#print axioms`：`stable_unique`／`incremental_eq_full`＝`[propext, Quot.sound]`，无新假设。
公式级证书 schema 只挂公理不挂公式，故挂靠 THM-02 的公理上下文件 AX-HASH。
追加后经 `certificates.py --add --force` 更新 hash（sha256:0223dc38…2aa8）。

## 怎么校验

```sh
lean core/law/axioms/AX-HASH.lean
```

在仓根直跑；**通过标准：退出码 0、无 error**；`#print axioms` 应只见 `[propext]`／`[contentHash_inj, propext]`。

## 本机校验记录（如实）

### 2026-10-24 · 已校验通过

- 工具链：Lean 4.35.0（同 AX-APPEND-CHECK 记录），`~/.elan/bin/lean`。
- 命令：`lean core/law/axioms/AX-HASH.lean`，**退出码 0，无 error 无 warning**。
- `#print axioms`：`inter_split`／`inter_inj`／`ctxVersion_perm`＝`[propext]`；`ident_eq_iff`＝`[contentHash_inj, propext]`（外加假设如实列出）。
- 挂接：经 `python3 py/certificates.py --add --axiom AX-HASH --proof core/law/axioms/AX-HASH.lean`（check 当场跑过，hash＝sha256:2d21909a…f4a）。

### 2026-10-24 · THM-02 扩面后再校验通过

- 命令：`lean core/law/axioms/AX-HASH.lean`，**退出码 0，无 error 无 warning**（原四定理＋THM-02 三定理全过）。
- `#print axioms`：`stable_unique`／`incremental_eq_full`＝`[propext, Quot.sound]`；原四定理不变。
- 证书 hash 更新：sha256:0223dc38…2aa8（经 `certificates.py --add --force`，check 当场跑过）。
