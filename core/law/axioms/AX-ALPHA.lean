/-
================================================================================
AX-ALPHA.lean — canonical 的 α-不变性：Lean 4 机器检查证明（阶段二·核心一）
================================================================================

对应公理：core/law/axioms/AX-ALPHA.toml
    axiom_id = "AX-ALPHA"
    statement = "∀ P . canon(rename(P)) = canon(P)"

证了什么（一句话）：对式子做约束变量换名（α-换名）不改变规范化输出；
作为对照，自由变量换名一般会改变规范化输出——这正是 tide_poc 另立
canon_free 第二规范形判重的理由。

与 tide_poc 的同构关系（py/tide_poc.py 一、表达式节）：
  - 小项语言 PExpr ≅ tide_poc 解析子集：标识符 id、函数套用 call f(a, b)、
    二元连接词 bin（∧∨→⟺=∈…）、一元否定 un ¬、量词 quant（∀/∃ 绑定一个
    变量，可带 ∈ 域注解；域注解按 tide_poc 语义是 parse_atom 出的原子，
    本子集取标识符形）。tide_poc 的多绑定头 ∀ x, y . B 同构于叠层单绑定
    ∀ x . ∀ y . B（curry 化），换名逐层等价；数字／元组／类型注解不含
    绑定变量，不进本子集。
  - render ≅ tide_poc.render：约束变量按绑定序改占位名 q0,q1,…（ph c），
    自由变量保持原名；域注解用「外层」环境渲染；函数名不换名；
    复合节点（bin/un/quant）加括号。
  - canon ≅ tide_poc.canonical 的 alpha_normalized 档：canon P = render P [] 0。
  - αRen ≅ 约束变量换名（对应 py/prop_tests.py 的 alpha_rename）：换名映射 ρ
    只作用于绑定名与其约束出现，自由出现与函数名不动。

证明时必须钉的口径（给 rename(P) 补上教科书式的避捕获条件，非弱化）：
  - 新名新鲜（Hfresh）：ρ 的每个像不与式内任何名字（含函数名、约束名）
    相同——防捕获：新名若撞上作用域内的自由变量，自由出现会被误绑。
  - 换名单射（Hinj）：ρ 的像两两不同——防遮蔽塌缩：两个不同绑定点换到
    同名时内层遮蔽外层，绑定关系改变。
  两条正是 py/prop_tests.py 换名避撞实践（「新名不得与式内任何既存
  ident 撽」）的公理化。

主定理：ax_alpha —— canon(αRen ρ P []) = canon P。
对照定理：free_rename_changes_canon —— 自由变量换名改变 canon
（canon(x = x) ≠ canon(y = y)：canon 对自由变量保名）。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令：lean core/law/axioms/AX-ALPHA.lean
    通过标准：退出码 0、无 error（末尾 #print axioms 的 info 输出属正常）。
================================================================================
-/

/-- 名字与渲染文本统一用字符表（与 Python 字符串同构，避开 String 内部表示）。 -/
abbrev Name := List Char

/-- 量词种类：∀ / ∃。 -/
inductive QKind where
  | fa | ex

/-- 小项语言：与 tide_poc 解析子集同构。
    id＝标识符；call＝函数套用；bin＝二元连接词；un＝一元否定；
    quant＝量词（绑定名，可带域名注解；域在绑定作用域之外）。 -/
inductive PExpr where
  | id : Name → PExpr
  | call : Name → List PExpr → PExpr
  | bin : Name → PExpr → PExpr → PExpr
  | un : PExpr → PExpr
  | quant : QKind → Name → Option Name → PExpr → PExpr

/-! ## 作用域环境（先压先查：最新绑定在最前，同 dict 后写覆盖前写） -/

def lk : List (Name × Name) → Name → Option Name
  | [], _ => none
  | (a, b) :: t, x => if a = x then some b else lk t x

/-- 环境中查名换名；查不到保名（自由变量保持原名）。 -/
def ren (env : List (Name × Name)) (x : Name) : Name := (lk env x).getD x

/-- 压入一层绑定（新绑定遮蔽旧绑定）。 -/
def push (env : List (Name × Name)) (x y : Name) : List (Name × Name) := (x, y) :: env

theorem ren_push_eq (env : List (Name × Name)) (x y : Name) :
    ren (push env x y) x = y := by
  simp [ren, lk, push]

theorem ren_push_ne {env : List (Name × Name)} {x y z : Name} (h : z ≠ x) :
    ren (push env x y) z = ren env z := by
  simp only [ren, push, lk]
  split
  · exact absurd ‹x = z› (Ne.symm h)
  · rfl

theorem lk_sound {ρ : List (Name × Name)} {x b : Name} (h : lk ρ x = some b) :
    (x, b) ∈ ρ := by
  induction ρ with
  | nil => simp [lk] at h
  | cons ab t ih =>
      obtain ⟨a, c⟩ := ab
      simp only [lk] at h
      by_cases hx : a = x
      · subst hx; simp at h; subst h; exact List.mem_cons_self
      · split at h
        · next hax => exact absurd hax hx
        · exact List.mem_cons_of_mem _ (ih h)

theorem lk_entry {env : List (Name × Name)} {x y : Name} (h : lk env x = some y) :
    (x, y) ∈ env := lk_sound h

/-! ## 规范化渲染（照 tide_poc.render：约束变量按绑定序改 q0,q1,…） -/

/-- 数字字符（0–9）。 -/
def digit (n : Nat) : Char :=
  match n with
  | 0 => '0' | 1 => '1' | 2 => '2' | 3 => '3' | 4 => '4'
  | 5 => '5' | 6 => '6' | 7 => '7' | 8 => '8' | _ => '9'

/-- 自然数的十进制字符表（0 → "0"，12 → "12"）——照 Python f"{n}"。 -/
def natTxt (n : Nat) : Name :=
  if _h : n < 10 then [digit n] else natTxt (n / 10) ++ [digit (n % 10)]
termination_by n
decreasing_by simp_wf; omega

/-- 占位名 q0, q1, …（照 tide_poc.render 的 f"q{ctr}"）。 -/
def ph (c : Nat) : Name := ['q'] ++ natTxt c

/-- 逗号＋空格连接（照 Python ", ".join；call 实参用）。 -/
def sepBy (sep : Name) : List Name → Name
  | [] => []
  | [s] => s
  | s :: t => s ++ sep ++ sepBy sep t

/-- 复合节点渲染时加括号（照 tide_poc 的 NEEDS_PAREN；type 不在本子集）。 -/
def compound : PExpr → Bool
  | .bin .. | .un .. | .quant .. => true
  | _ => false

def wrapIf (p : PExpr) (s : Name) : Name := if compound p then ['('] ++ s ++ [')'] else s

def qmark : QKind → Name
  | .fa => ['∀']
  | .ex => ['∃']

mutual

/-- 逗号序列渲染（call 实参；照 tide_poc：实参不套括号）。 -/
def renderSeq : List PExpr → List (Name × Name) → Nat → List Name × Nat
  | [], _, c => ([], c)
  | p :: t, env, c =>
      let (s1, c1) := render p env c
      let (ss, c2) := renderSeq t env c1
      (s1 :: ss, c2)

/-- 渲染主体：绑定序分配占位名，环境只遮蔽约束名；自由变量保名。 -/
def render : PExpr → List (Name × Name) → Nat → Name × Nat
  | .id x, env, c => (ren env x, c)
  | .call f args, env, c =>
      let (ss, c') := renderSeq args env c
      (f ++ ['('] ++ sepBy [',', ' '] ss ++ [')'], c')
  | .bin op l r, env, c =>
      let (s1, c1) := render l env c
      let (s2, c2) := render r env c1
      (wrapIf l s1 ++ [' '] ++ op ++ [' '] ++ wrapIf r s2, c2)
  | .un e, env, c =>
      let (s, c') := render e env c
      (['¬'] ++ wrapIf e s, c')
  | .quant k n dom body, env, c =>
      let dpart : Name :=
        match dom with
        | none => []
        | some d => [' ', '∈', ' '] ++ ren env d
      let (bs, c2) := render body (push env n (ph c)) (c + 1)
      (qmark k ++ [' '] ++ ph c ++ dpart ++ [' ', '.', ' '] ++ bs, c2)

end

/-- 规范化：tide_poc.canonical 的 alpha_normalized 档输出。 -/
def canon (p : PExpr) : Name := (render p [] 0).1

/-! ## α-换名（只换约束名；自由出现与函数名不动） -/

/-- ρ 下的像；ρ 未覆盖者保名。 -/
def img (ρ : List (Name × Name)) (x : Name) : Name := (lk ρ x).getD x

/-- α-换名：env 记录「原始绑定名 → ρ 像」的作用域栈。 -/
def αRen (ρ : List (Name × Name)) : PExpr → List (Name × Name) → PExpr
  | .id x, env => .id (ren env x)
  | .call f args, env => .call f (args.map (fun a => αRen ρ a env))
  | .bin op l r, env => .bin op (αRen ρ l env) (αRen ρ r env)
  | .un e, env => .un (αRen ρ e env)
  | .quant k n dom body, env =>
      .quant k (img ρ n) (dom.map (ren env))
        (αRen ρ body (push env n (img ρ n)))

/-! ## 式内名字集（避捕获条件的度量面；照 _all_names 的口径） -/

/-- 式子里出现过的所有名字（含函数名与约束名）。 -/
def namesOf : PExpr → List Name
  | .id x => [x]
  | .call f args => f :: args.flatMap namesOf
  | .bin _ l r => namesOf l ++ namesOf r
  | .un e => namesOf e
  | .quant _ n dom body =>
      n :: (match dom with | some d => [d] | none => []) ++ namesOf body

theorem namesOf_sub_l {op : Name} {l r : PExpr} : namesOf l ⊆ namesOf (.bin op l r) := by
  intro x hx; simp only [namesOf, List.mem_append]; exact Or.inl hx

theorem namesOf_sub_r {op : Name} {l r : PExpr} : namesOf r ⊆ namesOf (.bin op l r) := by
  intro x hx; simp only [namesOf, List.mem_append]; exact Or.inr hx

theorem namesOf_sub_un {e : PExpr} : namesOf e ⊆ namesOf (.un e) := by
  intro x hx; simp only [namesOf]; exact hx

theorem namesOf_sub_call {f : Name} {a : PExpr} : ∀ {args : List PExpr}, a ∈ args →
    namesOf a ⊆ namesOf (.call f args) := by
  intro args ha
  induction args with
  | nil => cases ha
  | cons h0 t ih =>
      rcases List.mem_cons.mp ha with rfl | hm
      · intro x hx
        have h0m : a ∈ a :: t := List.mem_cons_self
        have h1 : x ∈ (a :: t).flatMap namesOf :=
          List.mem_flatMap_of_mem h0m hx
        simp only [namesOf]
        exact List.mem_cons_of_mem _ h1
      · intro x hx
        have h1 : x ∈ namesOf (PExpr.call f t) := ih hm hx
        simp only [namesOf] at h1 ⊢
        rcases List.mem_cons.mp h1 with he | h1'
        · rw [he]; exact List.mem_cons_self
        · simp [h1']

theorem namesOf_sub_dom {k : QKind} {n : Name} {dom : Option Name} {body : PExpr}
    {d : Name} (hd : dom = some d) : d ∈ namesOf (.quant k n dom body) := by
  cases dom with
  | none => exact absurd hd (by simp)
  | some d' =>
      have hdd : d' = d := by injection hd
      subst hdd
      simp [namesOf]

theorem namesOf_sub_body {k : QKind} {n : Name} {dom : Option Name} {body : PExpr} :
    namesOf body ⊆ namesOf (.quant k n dom body) := by
  intro x hx
  cases dom with
  | none =>
      simp only [namesOf]
      exact List.mem_cons_of_mem _ (by simp [hx])
  | some d =>
      simp only [namesOf]
      exact List.mem_cons_of_mem _ (by simp [hx])

theorem namesOf_quant_self {k : QKind} {n : Name} {dom : Option Name} {body : PExpr} :
    n ∈ namesOf (.quant k n dom body) := by
  cases dom <;> simp [namesOf]

/-! ## 结构尺寸（强归纳的度量：List/Option 子项拿不到自动归纳假设） -/

def psize : PExpr → Nat
  | .id _ => 1
  | .call _ args => 1 + (args.map psize).sum
  | .bin _ l r => 1 + psize l + psize r
  | .un e => 1 + psize e
  | .quant _ _ _ body => 1 + psize body

theorem psize_pos (p : PExpr) : 0 < psize p := by
  cases p <;> simp only [psize] <;> omega

theorem psize_mem_le {a : PExpr} : ∀ {args : List PExpr}, a ∈ args →
    psize a ≤ (args.map psize).sum := by
  intro args
  induction args with
  | nil => intro h; cases h
  | cons h0 t ih =>
      intro h
      rcases List.mem_cons.mp h with rfl | hm
      · simp only [List.map_cons, List.sum_cons]; omega
      · have hle := ih hm
        simp only [List.map_cons, List.sum_cons] at *
        omega

/-! ## 单射辅助：新鲜＋单射下，不同名字的 ρ 像不同 -/

theorem img_ne_of_ne {ρ : List (Name × Name)} {P0 : PExpr}
    (Hfresh : ∀ (a b : Name), (a, b) ∈ ρ → b ∉ namesOf P0)
    (Hinj : ∀ (a1 b1 a2 b2 : Name), (a1, b1) ∈ ρ → (a2, b2) ∈ ρ → b1 = b2 → a1 = a2)
    {x n : Name} (hx : x ∈ namesOf P0) (hn : n ∈ namesOf P0) (hne : x ≠ n) :
    img ρ x ≠ img ρ n := by
  intro heq
  simp only [img] at heq
  cases hxn : lk ρ x with
  | none =>
      rw [hxn] at heq; simp only [Option.getD_none] at heq
      cases hnn : lk ρ n with
      | none =>
          rw [hnn] at heq; simp only [Option.getD_none] at heq; exact hne heq
      | some m =>
          have hfresh := Hfresh n m (lk_sound hnn)
          rw [hnn] at heq; simp only [Option.getD_some] at heq
          exact hfresh (by rw [← heq]; exact hx)
  | some m =>
      have hmem : (x, m) ∈ ρ := lk_sound hxn
      cases hnn : lk ρ n with
      | none =>
          rw [hxn, hnn] at heq
          simp only [Option.getD_some, Option.getD_none] at heq
          have hfresh := Hfresh x n (by rw [← heq]; exact hmem)
          exact hfresh hn
      | some k =>
          have hmemn : (n, k) ∈ ρ := lk_sound hnn
          rw [hxn, hnn] at heq; simp only [Option.getD_some] at heq
          exact hne (Hinj x m n k hmem hmemn heq)

/-! ## 序列渲染的逐元素同余（计数器穿线版） -/

theorem renderSeq_map :
    ∀ (l : List PExpr) (envA envB : List (Name × Name)) (h' : PExpr → PExpr) (c : Nat),
    (∀ (a : PExpr), a ∈ l → ∀ (cc : Nat), render (h' a) envA cc = render a envB cc) →
    renderSeq (l.map h') envA c = renderSeq l envB c := by
  intro l envA envB h' c
  induction l generalizing c with
  | nil => intro _; rfl
  | cons a t iht =>
      intro hh
      have ha : a ∈ a :: t := List.mem_cons_self
      simp only [List.map_cons, renderSeq]
      rw [hh a ha c]
      cases hb : render a envB c with
      | mk s ck =>
          simp only [hb] at *
          rw [iht ck (fun a' ha' cc => hh a' (List.mem_cons_of_mem _ ha') cc)]

theorem compound_αRen (ρ : List (Name × Name)) (p : PExpr) (env : List (Name × Name)) :
    compound (αRen ρ p env) = compound p := by
  cases p <;> simp only [αRen, compound]

/-! ## 核心引理：渲染与 α-换名可交换（按尺寸强归纳）
    三个环境：envα＝α-换名作用域（原始名 → ρ 像）；
    envA＝换名后项的渲染作用域（ρ 像 → 占位名）；
    envB＝原项的渲染作用域（原始名 → 占位名）。
    Hpt：对式内每个名字，两条路径的最终换名一致。 -/

theorem render_αRen (ρ : List (Name × Name)) (P0 : PExpr)
    (Hfresh : ∀ (a b : Name), (a, b) ∈ ρ → b ∉ namesOf P0)
    (Hinj : ∀ (a1 b1 a2 b2 : Name), (a1, b1) ∈ ρ → (a2, b2) ∈ ρ → b1 = b2 → a1 = a2) :
    ∀ (N : Nat) (p : PExpr), psize p ≤ N →
    ∀ (envα envA envB : List (Name × Name)) (c : Nat),
    namesOf p ⊆ namesOf P0 →
    (∀ (a b : Name), (a, b) ∈ envα → b = img ρ a) →
    (∀ x ∈ namesOf p, ren envA (ren envα x) = ren envB x) →
    render (αRen ρ p envα) envA c = render p envB c := by
  intro N
  induction N with
  | zero =>
      intro p hp; exact absurd hp (by
        have h := psize_pos p; omega)
  | succ N ih =>
      intro p hp envα envA envB c Hsub Hα Hpt
      match p with
      | .id x =>
          have h := Hpt x (by simp [namesOf])
          simp only [αRen, render, h]
      | .call f args =>
          have hmem : ∀ (a : PExpr), a ∈ args → psize a ≤ N := by
            intro a ha
            have h1 := psize_mem_le ha
            have h2 : psize (PExpr.call f args) = 1 + (args.map psize).sum := by
              simp only [psize]
            omega
          have hel : ∀ (a : PExpr), a ∈ args → ∀ (cc : Nat),
              render (αRen ρ a envα) envA cc = render a envB cc := by
            intro a ha cc
            exact ih a (hmem a ha) envα envA envB cc
              (fun x hx => Hsub (namesOf_sub_call ha hx)) Hα
              (fun x hx => Hpt x (namesOf_sub_call ha hx))
          simp only [αRen, render]
          rw [renderSeq_map args envA envB (fun a => αRen ρ a envα) c hel]
      | .bin op l r =>
          have hl : psize l ≤ N := by
            have h : psize (PExpr.bin op l r) = 1 + psize l + psize r := by simp only [psize]
            omega
          have hr : psize r ≤ N := by
            have h : psize (PExpr.bin op l r) = 1 + psize l + psize r := by simp only [psize]
            omega
          have h1 := ih l hl envα envA envB c
            (fun x hx => Hsub (namesOf_sub_l hx)) Hα
            (fun x hx => Hpt x (namesOf_sub_l hx))
          have h2 := ih r hr envα envA envB (render l envB c).2
            (fun x hx => Hsub (namesOf_sub_r hx)) Hα
            (fun x hx => Hpt x (namesOf_sub_r hx))
          have hcl : compound (αRen ρ l envα) = compound l := compound_αRen ρ l envα
          have hcr : compound (αRen ρ r envα) = compound r := compound_αRen ρ r envα
          simp only [αRen, render] at *
          rw [h1, h2]
          simp only [wrapIf, hcl, hcr]
      | .un e =>
          have he : psize e ≤ N := by
            have h : psize (PExpr.un e) = 1 + psize e := by simp only [psize]
            omega
          have h := ih e he envα envA envB c
            (fun x hx => Hsub (namesOf_sub_un hx)) Hα
            (fun x hx => Hpt x (namesOf_sub_un hx))
          have hc : compound (αRen ρ e envα) = compound e := compound_αRen ρ e envα
          simp only [αRen, render] at *
          rw [h]
          simp only [wrapIf, hc]
      | .quant k n dom body =>
          have hbody' : psize body ≤ N := by
            have h : psize (PExpr.quant k n dom body) = 1 + psize body := by
              simp only [psize]
            omega
          -- 体的 Hpt'：三环境各压一层绑定后仍逐名一致
          have hpt' : ∀ x ∈ namesOf body,
              ren (push envA (img ρ n) (ph c)) (ren (push envα n (img ρ n)) x)
                = ren (push envB n (ph c)) x := by
            intro x hx
            have hxP0 : x ∈ namesOf P0 := Hsub (namesOf_sub_body hx)
            have hn0 : n ∈ namesOf P0 := Hsub namesOf_quant_self
            by_cases hxn : x = n
            · subst hxn
              simp only [ren_push_eq, ren_push_eq]
            · rw [ren_push_ne hxn]
              by_cases hy : ren envα x = img ρ n
              · exfalso
                cases hlx : lk envα x with
                | none =>
                    simp only [ren, hlx, Option.getD_none, img] at hy
                    cases hnn : lk ρ n with
                    | none =>
                        rw [hnn] at hy; simp only [Option.getD_none] at hy
                        exact hxn hy
                    | some m =>
                        have hfresh := Hfresh n m (lk_sound hnn)
                        rw [hnn] at hy; simp only [Option.getD_some] at hy
                        exact hfresh (by rw [← hy]; exact hxP0)
                | some y =>
                    have hren : ren envα x = y := by simp [ren, hlx]
                    have hyimg : y = img ρ x := Hα x y (lk_entry hlx)
                    have heq : img ρ x = img ρ n := by
                      rw [← hyimg, ← hren, hy]
                    exact img_ne_of_ne Hfresh Hinj hxP0 hn0 hxn heq
              · rw [ren_push_ne hy, ren_push_ne hxn, Hpt x (namesOf_sub_body hx)]
          have hbody := ih body hbody' (push envα n (img ρ n))
            (push envA (img ρ n) (ph c)) (push envB n (ph c)) (c + 1)
            (fun x hx => Hsub (namesOf_sub_body hx))
            (fun a b m => by
              rcases List.mem_cons.mp m with h | m'
              · injection h with h1 h2; rw [h2, h1]
              · exact Hα a b m')
            hpt'
          -- 域注解（外层环境渲染，名字级）
          have hdomEq : ∀ (d : Name), dom = some d →
              ren envA (ren envα d) = ren envB d := fun d hd =>
            Hpt d (namesOf_sub_dom hd)
          -- 组装
          simp only [αRen, render]
          cases dom with
          | none =>
              simp only [Option.map_none]
              rw [hbody]
          | some d =>
              simp only [Option.map_some]
              rw [hdomEq d rfl, hbody]

/-! ## 主定理：AX-ALPHA -/

/-- α-换名不改变规范化输出（避捕获口径：新名新鲜＋换名单射）。 -/
theorem ax_alpha (ρ : List (Name × Name)) (P : PExpr)
    (Hfresh : ∀ (a b : Name), (a, b) ∈ ρ → b ∉ namesOf P)
    (Hinj : ∀ (a1 b1 a2 b2 : Name), (a1, b1) ∈ ρ → (a2, b2) ∈ ρ → b1 = b2 → a1 = a2) :
    canon (αRen ρ P []) = canon P := by
  have h := render_αRen ρ P Hfresh Hinj (psize P) P (Nat.le_refl _) [] [] [] 0
    (by intro x hx; exact hx) (by intro a b m; cases m) (by intro x hx; rfl)
  exact congrArg Prod.fst h

/-! ## 对照：自由变量换名一般不保 canon -/

/-- canon 对自由变量保名：换自由变量得不同规范形（canon_free 存在的理由）。 -/
theorem free_rename_changes_canon :
    canon (.bin ['='] (.id ['x']) (.id ['x'])) ≠
    canon (.bin ['='] (.id ['y']) (.id ['y'])) := by
  decide

/-! ## 公理依赖清单（证书用：应只见类型论内置公理） -/

#print axioms ax_alpha
#print axioms free_rename_changes_canon
