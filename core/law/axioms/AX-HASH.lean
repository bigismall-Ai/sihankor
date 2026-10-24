/-
================================================================================
AX-HASH.lean — 身份派生的编码单射性：Lean 4 机器检查证明（阶段二·核心二）
================================================================================

对应公理：core/law/axioms/AX-HASH.toml
    axiom_id = "AX-HASH"
    statement = "content_hash(a) = content_hash(b) ⟺ a = b"

【假设声明（本文件不证、只假设）】AX-HASH 本身是密码学假设：现实哈希
（sha256 截 16 位）只有计算意义上的抗碰撞性，「单射」是理想化。本文件把
内容哈希取为不透明函数 contentHash，其单射性以显式公理 contentHash_inj
给出——这是本证书唯一的外加假设，#print axioms 会如实列出。

【证了什么】在 hash 单射假设下，derive_identity 的编码链无歧义：
  1. 编码可逆（inter_split）：用 "|" 拼接的各段都不含 "|" 时，拼接串可以
     逐段拆回原表（split 是 join 的左逆）——「分隔符不冲突」的定理形式。
  2. 身份等价（ident_eq_iff）：si: 身份相等 ⟺ (canon, ctx_version,
     排序后的上游身份表) 三元组相等——身份完全由三元组决定，无歧义编码。
     对应 Python 侧 content_parts ＝ "|".join([canon, ctx] + sorted(ups))。
  3. 顺序不敏感（ctxVersion_perm）：ctx_version 对公理表的任何置换不变
     ——对应 Python 侧 sha16("|".join(sorted(...)))，sorted 吸收顺序。

【与 tide_poc 的对应】
  - contentParts ≅ py/tide_poc.py 的 content_parts：[canon, ctx_version] 拼
    sorted(upstream_idents)，分隔符 "|"。
  - ident ≅ derive_identity 的 si: 档："si:" ++ sha16(...)（此处十六进制截断
    不建模，哈希取抽象单射；单射假设下「身份等价 ⟺ 三元组等价」不受影响）。
  - ctxVersion ≅ ctx_version：sha16("|".join(sorted(versions)))。
  - 排序模型 insSort 建立在抽象全序 le 上（全性 T1＋反对称 T2＋传递 T3 为
    假设），置换不变性对任何全序成立；Python sorted() 是字典序全序，落在
    此口径内。

【实现侧的「分隔符不冲突」论证（散文，不属证明）】canon 由 render 产出，
表达式词法（TOKEN_RE 的算子集）不含 "|"，canon 不含分隔符；ctx_version
与 si:/human: 身份是十六进制串（0-9a-f）加前缀，也不含 "|"；fact_id 经
词法约束不含 "|"。故 content_parts 各段落在 BarFree 侧条件内。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令：lean core/law/axioms/AX-HASH.lean
    通过标准：退出码 0、无 error（#print axioms 应只列
    [propext, Quot.sound, contentHash_inj]——前两个是类型论内置，最后一个是
    本文件显式声明的密码学假设）。
================================================================================
-/

/-- 名字与文本统一用字符表（与 Python 字符串同构）。 -/
abbrev Name := List Char

/-- 分隔符（照 Python content_parts 的 "|"）。 -/
def sep : Name := ['|']

/-- 段不含分隔符。 -/
def BarFree (s : Name) : Prop := '|' ∉ s

/-! ## 显式假设：内容哈希单射（AX-HASH 理想化，不证） -/

opaque contentHash : Name → Name

axiom contentHash_inj : ∀ (a b : Name), contentHash a = contentHash b → a = b

/-! ## 拼接与拆分：joinBar 的可逆性 -/

/-- 用分隔符拼接（照 Python "|".join）。 -/
def inter : Name → List Name → Name
  | _, [] => []
  | _, [s] => s
  | sp, s :: t => s ++ sp ++ inter sp t

/-- 从左到右按分隔符拆分（splitF acc r＝在累计段 acc 上继续扫 r）。
    与 Python str.split("|") 同构（"a|" → [a, []]，"a||b" → [a, [], b]）。 -/
def splitF (acc : Name) : Name → List Name
  | [] => [acc]
  | c :: t => if c = '|' then acc :: splitF [] t else splitF (acc ++ [c]) t

theorem splitF_barfree (acc : Name) : ∀ (s : Name), BarFree s → splitF acc s = [acc ++ s]
  | [], _ => by simp [splitF, List.append_nil]
  | c :: t, h => by
      have hc : c ≠ '|' := by
        intro e; exact h (by simp [e])
      have hbf : BarFree t := by
        intro hm; exact h (List.mem_cons_of_mem _ hm)
      have hacc : (acc ++ [c]) ++ t = acc ++ (c :: t) := by simp
      simp only [splitF]
      split
      · next h => exact absurd h hc
      · rw [splitF_barfree (acc ++ [c]) t hbf, hacc]

theorem splitF_append_bar (acc : Name) : ∀ (s r : Name), BarFree s →
    splitF acc (s ++ '|' :: r) = (acc ++ s) :: splitF [] r
  | [], r, _ => by simp [splitF, List.append_nil]
  | c :: t, r, h => by
      have hc : c ≠ '|' := by
        intro e; exact h (by simp [e])
      have hbf : BarFree t := by
        intro hm; exact h (List.mem_cons_of_mem _ hm)
      have hacc : (acc ++ [c]) ++ t = acc ++ (c :: t) := by simp
      rw [List.cons_append]
      simp only [splitF]
      split
      · next h => exact absurd h hc
      · rw [splitF_append_bar (acc ++ [c]) t r hbf, hacc]

/-- 编码可逆：非空、各段免分隔符的表，拼接后能逐段拆回（split 是 join 的左逆）。 -/
theorem inter_split : ∀ (l : List Name), l ≠ [] → (∀ s ∈ l, BarFree s) →
    splitF [] (inter sep l) = l := by
  intro l hne hbf
  match l with
  | [] => exact absurd rfl hne
  | [s] =>
      have h : splitF [] s = [s] := by
        have h0 := splitF_barfree [] s (hbf s (by simp))
        rw [List.nil_append] at h0
        exact h0
      simpa [inter] using h
  | s :: t :: rest =>
      have hst : splitF [] (s ++ '|' :: inter sep (t :: rest))
          = s :: splitF [] (inter sep (t :: rest)) := by
        have h0 := splitF_append_bar [] s (inter sep (t :: rest)) (hbf s (by simp))
        simpa using h0
      rw [show inter sep (s :: t :: rest) = s ++ '|' :: inter sep (t :: rest) by
            simp [inter, sep], hst,
        inter_split (t :: rest) (by simp) (by
          intro x hx; exact hbf x (List.mem_cons_of_mem _ hx))]

/-- 拼接单射：非空、免分隔符的表由其拼接串唯一决定（编码无歧义）。 -/
theorem inter_inj (l1 l2 : List Name) (h1 : l1 ≠ []) (h2 : l2 ≠ [])
    (b1 : ∀ s ∈ l1, BarFree s) (b2 : ∀ s ∈ l2, BarFree s)
    (he : inter sep l1 = inter sep l2) : l1 = l2 := by
  rw [← inter_split l1 h1 b1, ← inter_split l2 h2 b2, he]

theorem append_left_cancel : ∀ (p a b : Name), p ++ a = p ++ b → a = b
  | [], _, _, h => h
  | c :: t, a, b, h => by
      simp only [List.cons_append] at h
      injection h with _ h'
      exact append_left_cancel t a b h'

/-! ## 排序模型：抽象全序上的插入排序对置换不变 -/

/-- 置换关系（标准生成元：保位／相邻交换／传递）。 -/
inductive Perm : List Name → List Name → Prop
  | nil : Perm [] []
  | skip (a : Name) {l1 l2 : List Name} : Perm l1 l2 → Perm (a :: l1) (a :: l2)
  | swp (a b : Name) (l : List Name) : Perm (a :: b :: l) (b :: a :: l)
  | trn {l1 l2 l3 : List Name} : Perm l1 l2 → Perm l2 l3 → Perm l1 l3

/-- 插入：序 le 下把 a 插入有序表。 -/
def ins : (Name → Name → Bool) → Name → List Name → List Name
  | _, a, [] => [a]
  | le, a, b :: t => if le a b then a :: b :: t else b :: ins le a t

/-- 插入排序（照 Python sorted() 的结构性模型）。 -/
def insSort : (Name → Name → Bool) → List Name → List Name
  | _, [] => []
  | le, a :: t => ins le a (insSort le t)

/-- 排序不生新元素（免分隔符性沿排序保持的度量面）。 -/
theorem ins_mem (le : Name → Name → Bool) (a x : Name) :
    ∀ (l : List Name), x ∈ ins le a l → x = a ∨ x ∈ l := by
  intro l
  induction l with
  | nil =>
      intro h
      left
      simpa [ins] using h
  | cons b t iht =>
      intro h
      by_cases hab : le a b = true
      · rw [show ins le a (b :: t) = a :: b :: t by simp [ins, hab]] at h
        rcases List.mem_cons.mp h with e | hm
        · exact Or.inl e
        · exact Or.inr hm
      · rw [show ins le a (b :: t) = b :: ins le a t by simp [ins, hab]] at h
        rcases List.mem_cons.mp h with e | hm
        · exact Or.inr (by rw [e]; exact List.mem_cons_self)
        · rcases iht hm with e | hm'
          · exact Or.inl e
          · exact Or.inr (List.mem_cons_of_mem _ hm')

theorem insSort_mem (le : Name → Name → Bool) (x : Name) :
    ∀ (l : List Name), x ∈ insSort le l → x ∈ l := by
  intro l
  induction l with
  | nil => intro h; exact h
  | cons a t iht =>
      intro h
      rcases ins_mem le a x (insSort le t) h with rfl | hm
      · exact List.mem_cons_self
      · exact List.mem_cons_of_mem _ (iht hm)

/-- 两次插入可交换（全性 T1＋反对称 T2＋传递 T3）。 -/
theorem ins_comm (le : Name → Name → Bool)
    (T1 : ∀ (a b : Name), le a b = true ∨ le b a = true)
    (T2 : ∀ (a b : Name), le a b = true → le b a = true → a = b)
    (T3 : ∀ (a b c : Name), le a b = true → le b c = true → le a c = true) :
    ∀ (a b : Name) (l : List Name), ins le a (ins le b l) = ins le b (ins le a l) := by
  intro a b l
  induction l with
  | nil =>
      by_cases hab : le a b = true
      · by_cases hba : le b a = true
        · have hab' : a = b := T2 a b hab hba
          subst hab'
          simp [ins, hab]
        · simp [ins, hab, hba]
      · have hba : le b a = true := by
          rcases T1 a b with h | h
          · exact absurd h hab
          · exact h
        simp [ins, hab, hba]
  | cons c t iht =>
      -- 四案：le b c × le a c 的真值组合
      by_cases hbc : le b c = true
      · by_cases hac : le a c = true
        · -- 案 1：a、b 都排在 c 前，只剩 a、b 的相对序
          by_cases hab : le a b = true
          · by_cases hba : le b a = true
            · have hab' : a = b := T2 a b hab hba
              subst hab'
              simp [ins, hbc, hab]
            · simp [ins, hbc, hac, hab, hba]
          · have hba : le b a = true := by
              rcases T1 a b with h | h
              · exact absurd h hab
              · exact h
            simp [ins, hbc, hac, hab, hba]
        · -- 案 2：b 排 c 前、a 排 c 后；a 又排在 b 前则传递性逼出矛盾
          by_cases hab : le a b = true
          · exact absurd (T3 a b c hab hbc) hac
          · simp [ins, hbc, hac, hab]
      · by_cases hac : le a c = true
        · -- 案 3：a 排 c 前、b 排 c 后；b 又排在 a 前则传递性逼出矛盾
          by_cases hba : le b a = true
          · exact absurd (T3 b a c hba hac) hbc
          · simp [ins, hbc, hac, hba]
        · -- 案 4：a、b 都排在 c 后，归结为尾表的归纳假设
          have h1 : ins le a (ins le b (c :: t)) = c :: ins le a (ins le b t) := by
            simp [ins, hac, hbc]
          have h2 : ins le b (ins le a (c :: t)) = c :: ins le b (ins le a t) := by
            simp [ins, hac, hbc]
          rw [h1, h2, iht]

/-- 插入排序对置换不变。 -/
theorem insSort_perm (le : Name → Name → Bool)
    (T1 : ∀ (a b : Name), le a b = true ∨ le b a = true)
    (T2 : ∀ (a b : Name), le a b = true → le b a = true → a = b)
    (T3 : ∀ (a b c : Name), le a b = true → le b c = true → le a c = true) :
    ∀ {l1 l2 : List Name}, Perm l1 l2 → insSort le l1 = insSort le l2
  | _, _, Perm.nil => rfl
  | _, _, Perm.skip _ h => by simp only [insSort]; rw [insSort_perm le T1 T2 T3 h]
  | _, _, Perm.swp a b l => by
      simp only [insSort]
      rw [ins_comm le T1 T2 T3 a b (insSort le l)]
  | _, _, Perm.trn h1 h2 => (insSort_perm le T1 T2 T3 h1).trans (insSort_perm le T1 T2 T3 h2)

/-! ## 身份派生与 ctx_version（照 tide_poc） -/

section Identity
variable (le : Name → Name → Bool)

/-- 身份三元组的编码：canon、ctx_version、排序后的上游身份，"|" 拼接。 -/
def contentParts (canon ctx : Name) (ups : List Name) : Name :=
  inter sep ([canon, ctx] ++ insSort le ups)

/-- si: 档身份："si:" ＋ 内容哈希。 -/
def ident (canon ctx : Name) (ups : List Name) : Name :=
  ['s', 'i', ':'] ++ contentHash (contentParts le canon ctx ups)

/-- 公理上下文版本：排序吸收公理顺序。 -/
def ctxVersion (vs : List Name) : Name :=
  contentHash (inter sep (insSort le vs))

/-- 身份等价：si: 身份相等 ⟺ 三元组（canon、ctx、排序后的上游身份表）相等。
    前提：各段免分隔符（canon／ctx／上游身份都不含 "|"，见文件头散文论证）。 -/
theorem ident_eq_iff {c1 x1 : Name} {u1 : List Name} {c2 x2 : Name} {u2 : List Name}
    (hc1 : BarFree c1) (hx1 : BarFree x1) (hu1 : ∀ s ∈ u1, BarFree s)
    (hc2 : BarFree c2) (hx2 : BarFree x2) (hu2 : ∀ s ∈ u2, BarFree s) :
    ident le c1 x1 u1 = ident le c2 x2 u2
      ↔ c1 = c2 ∧ x1 = x2 ∧ insSort le u1 = insSort le u2 := by
  constructor
  · intro he
    have hhash : contentHash (contentParts le c1 x1 u1)
        = contentHash (contentParts le c2 x2 u2) :=
      append_left_cancel _ _ _ he
    have hp : contentParts le c1 x1 u1 = contentParts le c2 x2 u2 :=
      contentHash_inj _ _ hhash
    have hbf1 : ∀ s ∈ [c1, x1] ++ insSort le u1, BarFree s := by
      intro s hs
      rcases List.mem_append.mp hs with h | h
      · rcases List.mem_cons.mp h with rfl | h
        · exact hc1
        · rcases List.mem_cons.mp h with rfl | h
          · exact hx1
          · cases h
      · exact hu1 s (insSort_mem le s u1 h)
    have hbf2 : ∀ s ∈ [c2, x2] ++ insSort le u2, BarFree s := by
      intro s hs
      rcases List.mem_append.mp hs with h | h
      · rcases List.mem_cons.mp h with rfl | h
        · exact hc2
        · rcases List.mem_cons.mp h with rfl | h
          · exact hx2
          · cases h
      · exact hu2 s (insSort_mem le s u2 h)
    have hl := inter_inj ([c1, x1] ++ insSort le u1) ([c2, x2] ++ insSort le u2)
      (by simp) (by simp) hbf1 hbf2 hp
    simp only [List.cons_append] at hl
    injection hl with e1 h1
    injection h1 with e2 e3
    exact ⟨e1, e2, e3⟩
  · intro ⟨e1, e2, e3⟩
    subst e1; subst e2
    simp only [ident, contentParts, e3]

/-- ctx_version 对公理表的置换不变（顺序被 sorted 吸收）。 -/
theorem ctxVersion_perm (T1 : ∀ (a b : Name), le a b = true ∨ le b a = true)
    (T2 : ∀ (a b : Name), le a b = true → le b a = true → a = b)
    (T3 : ∀ (a b c : Name), le a b = true → le b c = true → le a c = true)
    {l1 l2 : List Name} (h : Perm l1 l2) :
    ctxVersion le l1 = ctxVersion le l2 := by
  show contentHash (inter sep (insSort le l1)) = contentHash (inter sep (insSort le l2))
  rw [insSort_perm le T1 T2 T3 h]

end Identity

/-! ## 服务公式 THM-02 的附加定理（阶段二·体检五，2026-10-24 追加）

  THM-02（tide-transaction.toml）：state(tide.run(x)) = state(full(x))
  ——增量算完等于从头全算。此处证其规格性质（确定性重算下不动点唯一，
  增量段与全量在同一环境下重合）：
  1. stable_unique：前 n 点各自稳定的两环境若在 ≥ n 处一致则全等
     ——确定性重算的不动点唯一。
  2. full_stable：全量重算（sweep n env0）在前 n 点稳定。
  3. incremental_eq_full【主定理·服务 THM-02】：从边界一致（≥ n 处取
     全量值）的环境出发做增量段重算，结果与全量重算相同。
  模型同 AX-PAIRING.lean（hlocal＝拓扑编号使边严格降标的局部性；
  sweep＝按拓扑序逐点重算）——两文件各自独立、零 import。 -/

section Thm02
variable {V : Type} (step : Nat → (Nat → V) → V)

/-- 局部性＝DAG 性（拓扑编号使边严格降标）。 -/
def LocalStep2 : Prop :=
  ∀ (i : Nat) (e1 e2 : Nat → V), (∀ j < i, e1 j = e2 j) → step i e1 = step i e2

def upd2 (env : Nat → V) (k : Nat) (v : V) : Nat → V :=
  fun j => if j = k then v else env j

theorem upd2_self (env : Nat → V) (k : Nat) (v : V) : upd2 env k v k = v := by
  simp [upd2]

theorem upd2_ne {env : Nat → V} {k : Nat} {v : V} {j : Nat} (h : j ≠ k) :
    upd2 env k v j = env j := by
  simp [upd2, h]

/-- 按拓扑序（下标序）逐点重算前 n 点。 -/
def sweep2 : Nat → (Nat → V) → (Nat → V)
  | 0, env => env
  | n+1, env =>
      let sub := sweep2 n env
      upd2 sub n (step n sub)

theorem sweep2_ge : ∀ (n : Nat) (env : Nat → V) (j : Nat), n ≤ j →
    sweep2 step n env j = env j := by
  intro n
  induction n with
  | zero => intro env j _; rfl
  | succ n ih =>
      intro env j hj
      simp only [sweep2]
      rw [upd2_ne (by omega)]
      exact ih env j (by omega)

theorem sweep2_stable (hlocal : LocalStep2 step) : ∀ (n : Nat) (env : Nat → V) (i : Nat), i < n →
    sweep2 step n env i = step i (sweep2 step n env) := by
  intro n
  induction n with
  | zero => intro env i hi; exact absurd hi (by omega)
  | succ n ih =>
      intro env i hi
      simp only [sweep2]
      by_cases hij : i = n
      · rw [hij, upd2_self]
        exact hlocal n _ _ (by
          intro j hj
          rw [upd2_ne (by omega)])
      · rw [upd2_ne (by omega), ih env i (by omega)]
        exact (hlocal i _ _ (by
          intro j hj
          rw [upd2_ne (by omega : j ≠ n)])).symm

/-- 不动点唯一：前 n 点各自稳定的两环境，若在 ≥ n 处一致则处处一致
    ——确定性重算下不动点唯一（有界强归纳）。 -/
theorem stable_unique (hlocal : LocalStep2 step) (n : Nat) (X Y : Nat → V)
    (hX : ∀ i < n, X i = step i X) (hY : ∀ i < n, Y i = step i Y)
    (hout : ∀ j, n ≤ j → X j = Y j) : X = Y := by
  have key : ∀ (k : Nat) (j : Nat), j < k → k ≤ n → X j = Y j := by
    intro k
    induction k with
    | zero => intro j hj _; exact absurd hj (by omega)
    | succ k ih =>
        intro j hj hk
        by_cases hjk : j < k
        · exact ih j hjk (by omega)
        · rw [hX j (by omega), hY j (by omega)]
          exact hlocal j X Y (fun i hi => ih i (by omega) (by omega))
  funext j
  by_cases hj : j < n
  · exact key n j hj (Nat.le_refl n)
  · exact hout j (by omega)

/-- 全量重算在前 n 点稳定。 -/
theorem full_stable (hlocal : LocalStep2 step) (n : Nat) (env : Nat → V) :
    ∀ i < n, sweep2 step n env i = step i (sweep2 step n env) :=
  sweep2_stable step hlocal n env

/-- 主定理（服务 THM-02）：增量段重算＝全量重算。
    前提＝边界一致：增量起点 env1 在未波及段（≥ n）与全量结果一致——
    对应 tide 的增量只重算波及闭包、闭包外沿用已发布值。 -/
theorem incremental_eq_full (hlocal : LocalStep2 step) (n : Nat) (env0 env1 : Nat → V)
    (hbound : ∀ j, n ≤ j → env1 j = sweep2 step n env0 j) :
    sweep2 step n env1 = sweep2 step n env0 := by
  refine stable_unique step hlocal n _ _ ?_ ?_ ?_
  · exact fun i hi => sweep2_stable step hlocal n env1 i hi
  · exact fun i hi => sweep2_stable step hlocal n env0 i hi
  · intro j hj
    rw [sweep2_ge step n env1 j hj]
    exact hbound j hj

end Thm02

/-! ## 公理依赖清单（证书用：除类型论内置公理外，只有显式声明的
    contentHash_inj——密码学假设，AX-HASH 本体按 axiom-upgrade 分诊不升格） -/

#print axioms inter_split
#print axioms inter_inj
#print axioms ident_eq_iff
#print axioms ctxVersion_perm
#print axioms stable_unique
#print axioms incremental_eq_full
