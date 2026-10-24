# AX-CANON-SUBSET 证书：解析分类的全性与二值性（Lean 4 机器检查证明）

**一句话结论**：canonical 的分类面是全函数且二值无漏标——任何输入要么 parseable（带解析树）要么标 unsupported，且「判 unsupported ⟺ 解析器返回 none」逐字对应 tide_poc.canonical 的 try/except 形，parseable 还是可判定谓词（分类函数就是决策程序）。

对应公理文件：`core/law/axioms/AX-CANON-SUBSET.toml`（statement = `"parseable(e) ∨ mark(e, unsupported)"`）。

## 证了什么（4 条）

| # | Lean 定理名 | 大白话 |
|---|---|---|
| 主 | `classify_two_valued` | 公理原句：任何输入非 parseable 即标 unsupported（全性＋二值性） |
| 对照 | `classify_mark_iff` | 无漏标：判 unsupported ⟺ 不可解析（不误伤可解析输入） |
| 决策 | `decidable_parseable` | parseable 可判定（Decidable 实例，分类函数即决策程序） |
| 全性 | `lex_option_total`／`parse_option_total` | 词法与解析都是全函数、失败以 none 单值表达（ExprError 对应） |

## 陈述的实际强度（口径，如实）

1. **语法子集**：标识符（字母开头＋尾字符集）、算子单字符、∀/∃、一元否定、量词（绑定名＋点）、括号、函数套用（多实参）、二元算子链（**单层、右结合**——tide_poc 是多层优先级、左结合）。二值性与全性不随语法广度／结合性／优先级变化（每条产生式确定性匹配、失败即 none），扩语法不改这两条性质——此为口径而非弱化。
2. **燃料口径（如实挂账）**：递归下降解析器在 Lean 里以燃料（表长＋2）建模；「每层递归至少吃一枚 token、深度≤表长，故燃料不束缚任何可解析输入」是散文论证，**燃料充足性的完全形式化未做**——它不影响已证的四条性质（全性／二值性／不漏标／可判定性对任何燃料调度成立）。词法层无燃料（蓄累式全结构递归）。
3. **全性的承载**：Lean 所有函数皆全，「失败」即返回 none——对应 Python 侧 ExprError 例外被 canonical 捕获后落 unsupported 档。

## 假设清单

无外加假设。`#print axioms`：四条定理全部只依赖 `[propext]`。

## 怎么校验

```sh
lean core/law/axioms/AX-CANON-SUBSET.lean
```

在仓根直跑；**通过标准：退出码 0、无 error**。不需要 lake、不需要 mathlib。

## 本机校验记录（如实）

### 2026-10-24 · 已校验通过

- 工具链：Lean 4.35.0，`~/.elan/bin/lean`。
- 命令：`lean core/law/axioms/AX-CANON-SUBSET.lean`，**退出码 0，无 error 无 warning**。
- `#print axioms`：四条定理只依赖 `[propext]`。
- 挂接：经 `python3 py/certificates.py --add --axiom AX-CANON-SUBSET --proof core/law/axioms/AX-CANON-SUBSET.lean`（hash＝sha256:83fd1d3f…b2fb）。
