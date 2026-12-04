/-
  RT-05 新鲜（公式级定理，S1 两条公式补条件批 2026-12-04）。

  公式（core/mathematical-model/roundtrip-closure.toml）：
    stale.test(form) ⟺ prov(form) ≠ cur(mat_of(form))

  补条件依据：原式写 `≠ cur(material)`，material 是自由变量，模型里只有把
  `cur` 写成常函数（擦掉 material 参数）才能让全称式成立——那是「定义凑公式」，
  不是证明，RT-05 已据此撤出公式级。本批新增符号
  `mat_of : set claim -> content`（这份公式对应哪份材料），把材料作用域收进
  公式本体；stale.test 的元数不变（仍是 set claim），RT-06 不受影响。

  定义出处：stale.test 的定义就是这条公式本身（定义式定理）；mat_of／prov／cur
  的落地见 core/law/axioms/models/roundtrip.lean 各 def 头部——
  mat_of 从公式自带的 material 标签投影材料内容，prov 从 mint 标签投影铸印，
  cur 取内容寻址读法（材料当前指纹即其内容，非常函数）。

  证明边界：证的是「按本模型的 def 展开，两边同义」，不是运行时材料架的实现；
  模型文件末尾有一真一假两例，说明 stale.test 不空转。#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_RT_05 (form : List SClaim) :
    stale.test form ↔ prov form ≠ cur (mat_of form) := Iff.rfl

#print axioms F_RT_05
