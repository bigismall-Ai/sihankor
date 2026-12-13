# 设备身份按挂载判·第六节 NPL-04 一行订正

签发人：moc（用户 2026-12-13「后面都是你代签就好了」授权 ZCode 代签，ZCode 代跑）。

本件是已签裁定 `core/law/rulings/device-identity-by-mount.md` 的**订正件**：只改那份裁定第六节表里 NPL-04 那一行的「新式子」，甲其余各条与本行其余各列一字不动。已签正文不回改——照 `core/law/rulings/orphan-axiom-retirement-addendum.md` 的惯例，另开补记，不回改已签发正文。

## 一、为什么订正

甲第六节给 NPL-04 的新式子是 `In(i)=In(j) ∧ Out(i)=Out(j) ∧ Acc(i)≠Acc(j) → coexist(i,j)`；同一张表给 NPL-08 的新式子是 `coexist(i,j) ⟺ admit(i) ∧ admit(j) ∧ ¬dup(i,j)`。两句放在一起：结论 `coexist` 里带着两个 `admit` 前提，前件里却没有——按甲自己的定义，这条**推不出来**。实跑 Lean（v4.36.0）报错原文：`unsolved goals … ⊢ i.cardOk = true → j.cardOk = true → …`。这不是证明写法的问题，是式子少写了前提。

## 二、订正后的式子

NPL-04 新式子改为：

`admit(i) ∧ admit(j) ∧ In(i)=In(j) ∧ Out(i)=Out(j) ∧ Acc(i)≠Acc(j) → coexist(i,j)`

读法不变：**两台都进得了册、同口、验收面不同，就是合法共存**（不是重复）。甲第二节的 `coexist` 定义与 NPL-08 的新式子照旧，不动。

## 三、限度

- 本件只订正这一行。甲第六节其余六条改式子（NPL-02／05／08／10／12／13）、NPL-03／NPL-07 整条退役、NPL-11 退出身份链，照甲执行。
- 订正不是放宽：补的是「进得了册」这个前提，恰好是甲第二节第 3 条「进不了册的不参与判重」的同一把尺；没有改成恒真，也没有动判重口径。
- 实现层的名字撞车（Lean 核心已有 `Acc`）是落地细节：法条符号仍叫 `Acc`，定义层用不撞名的 Lean 名，由语句级链接件的符号表对表——不改法条。

来源：R40-L1 施工实跑（ZCode 读数 R572）；`core/law/rulings/device-identity-by-mount.md` 第二节、第六节；`core/law/rulings/orphan-axiom-retirement-addendum.md`（不回改已签正文的惯例）。
