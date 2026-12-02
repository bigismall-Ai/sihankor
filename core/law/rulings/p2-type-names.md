# 类型层立法（sorts 种类词表与 Lean 语义档）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、位置

- 种类词表住 `core/law/sorts.toml`：定义「一个符号属于哪一种东西」，是类型层的法源。
- 符号表 `core/law/signature.toml` 的 `type` 字段用种类词表的名字写；`status = "stable"` 必须 type/term 齐。
- 执法面住 `py/lean_sketch.py --semantic`：关档逐字节保持旧骨架，开档按种类词表出真 Lean 类型。

## 二、口径

- 旧骨架只有一个论域 `U : Type`，`Mem`／`Subset` 互不相干，算子全走无约束桩；它只能验形状，验不了意思。
- 新档把能定类型的符号映射成真 Lean 类型：`id`／`content`／`set`／`count` 等 16 种，各带「能不能比大小」（ordered）与「能不能做算术」（numeric）。
- `≤ ≥ + -` 在 ordered／numeric 种类上直接用真运算，不再套 `uLe`／`uAdd` 桩；定不了的仍走桩并逐条进降级账。
- 生成文件头必须写明本册降级处数与降级原因；不许悄悄降级。

## 三、执行

- 本批试点三本：blobstore（5 条）、evidence（5 条）、session-convergence（6 条）。
- 验收命令：`python3 py/lean_sketch.py --all` 绿；`python3 py/lean_sketch.py --all --semantic` 绿且降级数低于旧档 111；`python3 py/symbols.py` 绿。

## 四、边界

- 语义档只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放 sorry。
- 不引 Mathlib，保持零依赖与秒级构建；Lean 仍只进 CI，不进运行时。
- 关档是回滚面：不传 `--semantic` 时生成物必须与改动前逐字节一致。

## 五、不做

- 不替其余十一本书编类型；它们本批仍走旧译法，头注如实记「无已定类型符号」。
- 不把 `Set` 建成集合论：`set` 用 Lean 的 `List` 表示，成员关系仍走 axiom。
- 不做人签替代：本件待用户裁定，签名与签核包另走核签链。

来源：2026-12-02 P2 类型层施工批（待用户裁定）。
