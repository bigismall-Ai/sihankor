# AX-ALPHA 证书：canonical 的 α-不变性（Lean 4 机器检查证明）

**一句话结论**：把公式里的约束变量换名（α-换名）不改变规范化输出——`AX-ALPHA.lean` 在与 tide_poc 解析子集同构的小项语言上机器检查地证成了 `canon(α换名(P)) = canon(P)`；作为对照，**自由变量换名一般会改变 canon**（canon(x = x) ≠ canon(y = y)），这正是 tide_poc 另立 canon_free 第二规范形作判重证据的理由。

对应公理文件：`core/law/axioms/AX-ALPHA.toml`（statement = `"∀ P . canon(rename(P)) = canon(P)"`）。

## 证了什么（2 条）

| # | Lean 定理名 | 大白话 |
|---|---|---|
| 主 | `ax_alpha` | 约束变量换名（α-换名）不改变规范化输出：canon(αRen ρ P []) = canon P |
| 对照 | `free_rename_changes_canon` | 自由变量换名改变 canon：canon(x = x) ≠ canon(y = y)——canon 对自由变量保名 |

## 陈述的实际强度（升格时必须照抄的口径）

1. **rename(P) 的口径**：公理原句的 rename(P) 未写明避捕获条件。定理把它钉为两条教科书条件（这不是弱化，是换名可良定义的前提）：
   - **新名新鲜**（Hfresh）：换名映射 ρ 的每个像不与式内任何名字相同（含函数名、约束名）——防捕获；
   - **换名单射**（Hinj）：ρ 的像两两不同——防遮蔽塌缩。
   两条正是 py/prop_tests.py 换名避撞实践（「新名不得与式内任何既存 ident 撞」）的公理化。若无此条件，原句按字面是**假**的：把绑定名换成其作用域内某自由变量的名字（捕获）会改变 canon。
2. **同构子集**：小项语言含标识符、函数套用（多实参）、二元连接词、一元否定、量词（单绑定＋可选域名注解）；tide_poc 的多绑定头 ∀ x, y . B 同构于叠层单绑定（curry 化）；数字／元组／类型注解不含绑定变量，不进子集。渲染规则逐条照 tide_poc.render（绑定序占位名 q0,q1,…、自由变量保名、域注解外层环境、函数名不换名、复合节点加括号）。
3. **证明骨架**：按项尺寸强归纳（List/Option 子项无自动归纳假设），核心引理是「渲染与 α-换名可交换」——两套环境（原始名→ρ 像、ρ 像→占位名、原始名→占位名）在式内每个名字上一致。

## 假设清单

无外加假设。`#print axioms ax_alpha`＝`[propext, Quot.sound]`（Lean 类型论标准逻辑基）；`free_rename_changes_canon` 同。

## 怎么校验

```sh
lean core/law/axioms/AX-ALPHA.lean
```

在仓根直跑；**通过标准：退出码 0、无 error**；末尾 `#print axioms` 两行 info 属正常。不需要 lake、不需要 mathlib。

## 本机校验记录（如实）

### 2026-10-24 · 已校验通过

- 工具链：Lean 4.35.0（arm64-apple-darwin24.6.0，commit eb6cafb7290e8bd5f2937522d8d804f58f02bafc，Release），`~/.elan/bin/lean`。
- 命令：`lean core/law/axioms/AX-ALPHA.lean`，**退出码 0，无 error 无 warning**。
- `#print axioms`：`ax_alpha`、`free_rename_changes_canon` 均只依赖 `[propext, Quot.sound]`。
- 挂接：经 `python3 py/certificates.py --add --axiom AX-ALPHA --proof core/law/axioms/AX-ALPHA.lean`（check 当场跑过，hash＝sha256:aec541a9…b2259）。
