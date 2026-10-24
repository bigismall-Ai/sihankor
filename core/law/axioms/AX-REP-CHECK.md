# AX-REP 证书：表示层闭包与拼装反例（Lean 4 机器检查证明）

**一句话结论**：Rep 的闭包半句（两条 Rep 拼起来仍是 Rep）是归纳定义的直接推论——机器检查地「归纳即闭包」；同时给出机器检查反例：可逆换形拼幂等投影的复合**既不可逆也不幂等**，对应 layer-split 裁定「拼装封闭是立法选择，不是推导结论」。

对应公理文件：`core/law/axioms/AX-REP.toml`（statement = `"∀ i . ∀ j . Rep(i) ∧ Rep(j) → Rep(after(i, j))"`）。

## 证了什么（5 条）

| # | Lean 定理名 | 大白话 |
|---|---|---|
| 主 | `rep_closure` | 闭包半句（AX-REP 本体）：Rep f 与 Rep g 拼起来的复合仍是 Rep——归纳定义的直接推论 |
| 见证 | `rep_convAC`／`rep_projAB` | 两个生成元各是一条 Rep（对换 a↔c 的自逆换形；a、b 塌 a 的幂等投影） |
| 反例一 | `mixed_not_invertible` | convert 拼 project 的复合不可逆：a、b 同映到 c，撤销键无法两全 |
| 反例二 | `mixed_not_idempotent` | 同一复合不幂等：a 经一遭到 c、再遭到 a，回不到 c |

## 陈述的实际强度（口径）

1. **Rep 的定义**：按 ONT-09＋AX-REP 归纳定义（conv＝可逆换形〔ONT-06 撤销键口径〕、proj＝幂等投影〔ONT-07 口径〕、comp＝after(f, g) 先 g 后 f）。闭包条款「拼起来仍是 Rep」能成立；但拼起来的算子**不再保证任何生成元律**——两条反例钉死这一点。
2. **半升格口径**（axiom-upgrade 分诊）：可逆／幂等两律可证可测；闭包半句永留立法。本证书把「立法而非推导」从散文升为机器检查反例。
3. 反例论域取三元集 X3（最小非平凡舞台：塌缩需两点、对换需三点）。

## 假设清单

无外加假设。`#print axioms`：`rep_closure`、`mixed_not_invertible`、`mixed_not_idempotent` 全部**零公理依赖**。

## 怎么校验

```sh
lean core/law/axioms/AX-REP.lean
```

在仓根直跑；**通过标准：退出码 0、无 error**。不需要 lake、不需要 mathlib。

## 本机校验记录（如实）

### 2026-10-24 · 已校验通过

- 工具链：Lean 4.35.0，`~/.elan/bin/lean`。
- 命令：`lean core/law/axioms/AX-REP.lean`，**退出码 0，无 error 无 warning**。
- `#print axioms`：三条定理零公理依赖。
- 挂接：经 `python3 py/certificates.py --add --axiom AX-REP --proof core/law/axioms/AX-REP.lean`（hash＝sha256:a5ac14ef…f737）。
