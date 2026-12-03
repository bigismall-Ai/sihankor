/-
================================================================================
BLOB-01.lean — 往返恒等：Lean 4 机器检查证明（核心档，零 import）
================================================================================

对应公式：core/mathematical-model/blobstore.toml

    fact_id    = "BLOB-01"
    expression = "∀ b . get(put(b)) = b"
    口径       = 存进去再取出来必须逐字节还是原来那份；压缩／字典都不许改一个字节。

结论先行（大白话）：

  本文件证明：在「按内容地址只追加、读取取最近一次写入」的存储语义下，
  任何字节串 b 存进去、再按它的地址取出来，取回的仍是 b 本身（some b）。

形式化口径（为什么这样写，逐字交代）：

  * 原句 `get(put(b)) = b` 里的 put 在 blobstore 语义中是「把 b 追加进当前
    存储」，故隐含一个当前存储 s。本文件把它显式化成参数：

        get (addr b) (put addr b s) = some b     对任意初始存储 s

    这不是改条文：puts 的「当前存储」在原句里是隐含上下文；显式化后定理对
    任意初始存储都成立（比原句更强，不是更弱）。
  * `get` 返回 `Option Bytes`（可能不存在），原句的等号按「取到 b」读作
    `= some b`；空存储取不到时返回 none，不在本定理的取值面上。
  * 存储是只追加的日志（承 AX-APPEND 口径）：put 追加到队尾，get 从队尾
    往前找最近一条同址记录——后写覆盖先写，符合内容寻址存储的实际行为。
  * 本条不假设哈希无碰撞；往返恒等（取回自己刚写的那条）不需要单射。
    内容寻址的单射性属 BLOB-02，不在本条内。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令（单命令直跑，不落盘产物）：  lean core/law/axioms/BLOB-01.lean
    通过标准：退出码 0、无 error（末尾 #print axioms 的 info 输出属正常）。
================================================================================
-/

namespace Blobstore

/-- 存储＝只追加的（地址, 字节）记录序列。 -/
abbrev Store (Addr Bytes : Type) := List (Addr × Bytes)

/-- 写入：按内容地址把 b 追加到队尾（AX-APPEND 口径，不覆盖旧记录）。 -/
def put {Addr Bytes : Type} (addr : Bytes → Addr) (b : Bytes)
    (s : Store Addr Bytes) : Store Addr Bytes :=
  s ++ [(addr b, b)]

/-- 读取：从队尾往前找最近一条同址记录（后写优先）。 -/
def get {Addr Bytes : Type} [DecidableEq Addr] (a : Addr) :
    Store Addr Bytes → Option Bytes
  | [] => none
  | (a', b') :: s =>
      match get a s with
      | some b => some b
      | none => if a' = a then some b' else none

/-- 辅助：往只追加日志尾部写一条 (addr b, b) 后，按 addr b 取回必是 b。

    对存储列表做结构归纳：
      * 空表：尾部唯一一条就是 (addr b, b)，命中；
      * 非空：先读尾部（归纳假设已保证读到 some b），命中即返回，
        前面旧记录不会遮蔽后写的那条。 -/
theorem get_append_singleton {Addr Bytes : Type} [DecidableEq Addr]
    (addr : Bytes → Addr) (b : Bytes) (s : Store Addr Bytes) :
    get (addr b) (s ++ [(addr b, b)]) = some b := by
  induction s with
  | nil => simp [get]
  | cons hd tl ih =>
      obtain ⟨a', b'⟩ := hd
      simp [get, ih]

/-- BLOB-01（主定理）：往返恒等。

    任意初始存储 s、任意字节串 b：
        get (addr b) (put addr b s) = some b
    即「存进去再按地址取出来，逐字节还是原来那份」。 -/
theorem blob01_roundtrip {Addr Bytes : Type} [DecidableEq Addr]
    (addr : Bytes → Addr) (b : Bytes) (s : Store Addr Bytes) :
    get (addr b) (put addr b s) = some b := by
  simpa [put] using get_append_singleton addr b s

#print axioms Blobstore.blob01_roundtrip

end Blobstore
