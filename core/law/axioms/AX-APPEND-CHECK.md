# AX-APPEND 试金石：Lean 4 机器检查证明

**一句话结论**：公理 AX-APPEND 的原句「¬∃ d . d(append(L, e)) = L」按字面读（d＝任意全函数）是**假**的——`AX-APPEND.lean` 第 0 节把这个反例机器检查地证了出来（「去掉最后一项」函数对一切 L、e 满足 `del (L ++ [e]) = L`，追加在任意函数口径下有全左逆）。公理真正成立、也是本文件证成定理的，是它的**「代数上不可表达」**口径：只用账本自己的语言（追加／空表／事件／变量）拼不出删除算子——这正是其数学骨架「自由幺半群无逆元」的字面形式化。

对应公理文件：`core/law/axioms/AX-APPEND.toml`（statement = `"¬∃ d . d(append(L, e)) = L"`）。

## 扩面（阶段二·核心三，2026-10-24）

原四定理（0／A／B／C）不动，本文件追加两节：

| # | Lean 定理名 | 大白话 |
|---|---|---|
| D | `foldl_monoid_hom` ＋ `replay_concat` | fold 是幺半群同态：对结合运算＋双边单位元，foldl(拼接) ＝ op(foldl₁, foldl₂)（List,++,[] → (X,op,e)）；具体层：注册／更新／退役三类事件的身份表重放对账本拼接满足同态（fold_identities 的「分段重放＝整账重放」） |
| E | `chain_verified`／`verified_prefix`／`tamper_breaks` | 哈希链自洽：链良构 ⟹ 验证谓词全程通过且对任意前缀成立；**篡改任一事件的 payload（prev/tag 不动）必破链**（哈希单射下同 tag 两拼相等逼 payload 相等） |

第 E 节哈希取抽象单射 `appendHash_inj`（AX-HASH 同款密码学假设，**显式声明不证**）；`#print axioms tamper_breaks`＝`[appendHash_inj]`，`chain_verified`／`verified_prefix`＝`[propext]`，D 节两定理零公理依赖。既有四定理的依赖清单不变（见下）。扩面后经 `certificates.py --add --force` 更新证书 hash（语句未动、证明文件重哈希，按 CERTIFICATE-SCHEMA「重新证明只更新 hash」款）。

## 好消息／坏消息／要拍板的事

- **好消息**：三层真定理全部形式化完毕，单文件、零 import、只用 Lean 4 核心库（Init），不需要 mathlib、不需要 lake。证明骨架全是长度论证，短且机械。**已本机机器校验通过（Lean 4.35.0，退出码 0，记录见下）。**
- **要拍板的事**：将来把 AX-APPEND 升格为定理时，原句必须改口径——d 从「任意函数」收窄为「追加语言的词项」（定理 C 的陈述），否则第 0 节的反例会挡路；同时需以「事件字母表非空」为前提（取一个见证事件 a）。

## 证了什么（4 条，由弱到强）

| # | Lean 定理名 | 大白话 |
|---|---|---|
| 0 | `ax_append_literal_is_false` | 【反例·证伪】存在全函数 del 使 `del (L ++ [e]) = L` 对一切 L、e 成立——原句按字面直译是假命题 |
| A | `append_length_strict` | 追加保长不等：`length L < length (L ++ [e])`，账越追越长 |
| B | `free_monoid_no_inverse` | 自由幺半群无逆元：有事件 a 在，就不存在 inv 使 `L ++ inv L = []` 对一切 L 成立（追加账本成不了群） |
| C | `no_term_deletion` | 【主定理】删除算子在追加语言中不可定义：任何由 变量／空表／事件常量／++ 拼出的词项 t，都不满足 `evalTerm (L ++ [e]) t = L` 对一切 L、e |

证明思路与逐条口径见 `AX-APPEND.lean` 文件头注释。

## 陈述的实际强度（升格时必须照抄的口径）

1. **d 的口径**：定理 C 的 d 限于账本语言词项（`ATerm`：变量、空表、事件常量、二元拼接），不是任意函数——任意函数版本已被定理 0 证伪。
2. **字母表非空**：定理 B、C 以取到一个具体事件 `a : α` 为前提。α 为空时 `List α` 只有空表一张，删除平凡成立——那不是有真实事件会追加的账本，非公理所指。
3. **无空表例外**：定理 C 的 ∀ 不限 L 非空、不限 e，无需弱化；原句担心的边缘情形不出现在真命题里（出问题的是「任意函数」口径本身）。

## 怎么校验

前提：本机装有 Lean 4（≥ 4.9 即可，例如经 [elan](https://github.com/leanprover/elan) 安装的任何近版工具链；`curl https://elan.lean-lang.org/elan-init.sh -sSf | sh` 后 `elan default stable`）。不需要 lake、不需要 mathlib。

```sh
lean core/law/axioms/AX-APPEND.lean
```

- 在仓根直跑，不落盘任何产物（无 .olean 输出、不建 .lake）。
- **通过标准：退出码 0，无 error**。末尾 `#print axioms` 四行的 info 输出属正常（列各定理的公理依赖，应只有类型论内置公理）。

## 证书入册时的 check 命令（单命令直跑形）

```sh
lean core/law/axioms/AX-APPEND.lean
```

退出码 0 ＝ 通过；非 0 ＝ 拒收。CI 侧等价做法：装 elan 后跑同一命令（GitHub Actions 可用 `leanprover/lean-action` 或 `mathlib-actions/setup-lean` 任选，本文件无包依赖，无须 `lake build`）。

## 本机校验记录（如实）

### 2026-10-22 · 已校验通过 ✅

- 工具链：Lean 4.35.0（arm64-apple-darwin24.6.0，commit eb6cafb7290e8bd5f2937522d8d804f58f02bafc，Release），工具链位于临时目录 `lean-spike/.elan/toolchains/`（借用于并行窗口，非本仓资产）。
- 命令：`lean core/law/axioms/AX-APPEND.lean`，**退出码 0，无 error**。
- `#print axioms` 输出：`ax_append_literal_is_false` 零公理依赖；其余三条仅依赖 `[propext, Quot.sound]`（Lean 类型论标准逻辑基）。修证过程：定理 B 首跑残一个平凡目标（`[()].length = 0`，`rw` 改 `simp`）并曾带 `sorryAx`，修后干净。
- 临时目录会被系统清理；证书入册的 check 命令以 CI 或自装工具链为准（见上节）。

### 2026-10-21 · 首次探测记录（历史）

- `which lake lean elan` → 全部 not found；`~/.elan` 不存在；homebrew／mise／asdf／conda／nix／docker／VS Code 扩展均无。
- 当日结论「未校验候 CI」已被上节推翻，留档不改。

### 2026-10-24 · 扩面后再校验通过（D／E 两节）

- 命令：`lean core/law/axioms/AX-APPEND.lean`，**退出码 0，无 error 无 warning**（既有四定理＋新五定理全过）。
- `#print axioms`：`foldl_monoid_hom`／`replay_concat` 零公理依赖；`chain_verified`／`verified_prefix`＝`[propext]`；`tamper_breaks`＝`[appendHash_inj]`（显式声明的密码学假设）。
- 工具链：Lean 4.35.0，`~/.elan/bin/lean`（本机工具链已从临时目录转正装于 ~/.elan）。
- 证书 hash 更新：sha256:84c9f947…0f57c（经 `certificates.py --add --force`，check 当场跑过）。
