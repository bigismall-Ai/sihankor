# AX-PAIRING 证书（附加定理档）：拓扑一趟重算的收敛性（服务公式 THM-01）

**一句话结论**：本文件**不证 AX-PAIRING 本体**（息消配对是运行时账本性质，按 axiom-upgrade 分诊候组件层运行时）；证的是**服务公式 THM-01 的附加定理**——DAG 上按拓扑序一趟重算：只动波及闭包内的点（sweep_ge）、每点恰算一次且值稳定（sweep_stable）、**第二趟不动**（sweep_idempotent，即 THM-01 的 recompute(u) ≤ 1 半句：「各走一趟就到头，不会停不下来」）。

对应公理文件：`core/law/axioms/AX-PAIRING.toml`（statement = `"∀ m . flow(m) = 1 ⟺ ebb(m) = 1"`——本体候定未证，见上）。

服务公式：THM-01（`core/mathematical-model/tide-transaction.toml`）＝
`dag(G) → count(flow.all) + count(ebb.all) = 2 * count(edge.all(G)) ∧ recompute(u) ≤ 1`
——公式级证书 schema 只挂公理不挂公式（CERTIFICATE-SCHEMA：一公理一证），故本定理挂靠其公理上下文首件 AX-PAIRING。

## 证了什么（3 条＋1 辅助）

| # | Lean 定理名 | 大白话 |
|---|---|---|
| 1 | `sweep_ge` | 一趟扫描只动前 n 个下标（拓扑重算只覆盖波及闭包，闭包外环境原样） |
| 2 | `sweep_stable` | 一趟扫过后前 n 点的值都已是本趟环境的重算值（每点恰算一次的定理面） |
| 3 | `sweep_idempotent`【主定理·服务 THM-01】 | 第二趟不再改变任何值——一趟拓扑重算后已达不动点（recompute(u) ≤ 1） |
| 辅 | `stable_agree` | 有界强归纳：前 m 点各自稳定的两环境在前 m 点逐点一致（确定性重算下局部不动点唯一） |

## 陈述的实际强度（口径）

1. **DAG 前提的编码**：hlocal＝「节点 i 只读下标 < i 的环境值」（拓扑编号使边严格降标）——dag(G) 即「存在这样的编号」（tide 的 topo(affected) 顺序）。终止性由结构递归（Nat 上的 n）承载。
2. **覆盖面（如实）**：THM-01 的另一半句 `count(flow.all) + count(ebb.all) = 2 * count(edge.all(G))`（每边恰一息一消的计数配对）**未在本文件证**——它是 AX-PAIRING 本体（运行时账本不变量）的直接推论，候组件层运行时；本文件只担「一趟重算」半句。
3. **step 抽象**：重算步是确定性抽象函数（同环境同值），对应 tide 的 recompute；「每点恰算一次」结构面＝sweep 每下标恰一次 upd，定理面给的是更强的「第二趟不动」。

## 假设清单

- `hlocal`（局部性＝DAG 性）：定理的显式假设（LocalStep），非公理。
- 无外加公理假设。`#print axioms`：三条定理只依赖 `[propext, Quot.sound]`。

## 怎么校验

```sh
lean core/law/axioms/AX-PAIRING.lean
```

在仓根直跑；**通过标准：退出码 0、无 error**。不需要 lake、不需要 mathlib。

## 本机校验记录（如实）

### 2026-10-24 · 已校验通过

- 工具链：Lean 4.35.0，`~/.elan/bin/lean`。
- 命令：`lean core/law/axioms/AX-PAIRING.lean`，**退出码 0，无 error 无 warning**。
- `#print axioms`：`sweep_ge`／`sweep_stable`／`sweep_idempotent`＝`[propext, Quot.sound]`。
- 挂接：经 `python3 py/certificates.py --add --axiom AX-PAIRING --proof core/law/axioms/AX-PAIRING.lean`（hash＝sha256:021dc992…634）。
