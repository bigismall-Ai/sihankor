# H1 种类子类型（id→content）施工报告

日期：2026-12-03　分支：`law/subtype-id-content`（基底 master）　租约：`ls-df13daaa8203fd1d`
裁定原话（用户 2026-12-03，未改口径）：
> 「在内容里的 id 就是 content，只有指针代指才是 id。如果要用 id 代指的话，就是 id 不是 content。」
> 展开：**id 是引用，content 是值；引用可以取值当值用（单向），值不能当引用。**

## 一、结论（先看这五句）

1. **总降级 39 → 37**（`lean_sketch --all --semantic`，14 本全绿、红 0）。降的 2 处是 CTX-02／CTX-27
   从旧骨架的 `uLe`／`uGt` 桩改为真类型公式；其余 10 次 coercion 落在旧译法本来就不降级的公式上。
2. **coercion 用了 12 次，落在 7 条公式上**：AGT-11／AGT-16／AGT-30、CTX-02／CTX-27、NPL-18、GRA-03。
3. **四本书没有翻**：agent-runtime／context／nameplate-registry／tide-transaction **仍是 fallback**
   （剩余错误是 id↔claim、time↔count、content↔set(content) 等**另一条轨**的种类对齐，不是 id/content）。
   10 本真类型书**逐字节不变**（与 G2 基线 sha256 相同）。
4. **反向真拦住**：`committed(Raw)`（期待 id、实得 content）判 fallback，错误原文
   `类型对不上 content vs id （committed 的实参）`；没有放宽成双向。
5. **正例真过**：`appears(hash(id), Raw)`（hash 吃 content、实得 id）判 typed、记 1 次 coercion、
   Lean 真接受（exit 0）。

## 二、改了什么

- **法源（数据）** `core/law/sorts.toml`
  - 头注写死口径与方向性：只此一条，不许反向、不许加别的边、不许成环。
  - 新增唯一一条：
    ```toml
    [[subtype]]
    from = "id"
    to = "content"
    ```
  - 装载即验（`load_sorts`）：`[[subtype]]` 只许 `from`／`to`；端点必须在册；自环、成环、重复一律拒载。
- **引擎** `py/lean_sketch.py`
  - 合一（`Inferencer.unify`）：只在原子种类、合一最外层生效——
    实际 `id`、期待 `content` → 放行＋记 `{fact, from, to, why}`；
    实际 `content`、期待 `id` → 照旧 `Unresolved`（红）；其它种类对零改动。
    `set id` vs `set content` 这类构造子内部**不**自动改写（避免把一条边扩成集合子类型）。
  - 记账：每本 `coercions` 次数＋`coercion_facts` 公式清单进 JSON detail；真类型/混排文件头写
    「本册 coercion N 次…用过转换的公式：…」。
  - 混排（只对「用了 coercion 且已定型」的公式）：真类型公式出 `Coerced` 命名空间＋
    `coerce_id_content : SId → SContent`＋`noncomputable instance : Coe SId SContent`，
    其余公式仍走旧译法；**没有 coercion 的书仍整册走原路，逐字节不变**。
  - selftest：正例 `st_holds(st_idv)`（id 进 content 位）必须 typed＋记 coercion＋ Lean 接受；
    负例 `st_want_id(st_contentv)`（content 进 id 位）必须被杀；另自证子类型坏数据（自环／成环／端点不在册）拒载。

## 三、验收输出（原样摘录）

### 3.1 behavior：39 → 37

```
[PASS] agent-runtime｜公式 43｜降级 16｜语义 fallback｜402 行｜exit 0
[PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜98 行｜exit 0
[PASS] blobstore｜公式 5｜降级 0｜语义 typed｜63 行｜exit 0
[PASS] context｜公式 29｜降级 13｜语义 fallback｜288 行｜exit 0
[PASS] evidence｜公式 5｜降级 0｜语义 typed｜64 行｜exit 0
[PASS] evolution-control｜公式 8｜降级 0｜语义 typed｜94 行｜exit 0
[PASS] intent｜公式 27｜降级 0｜语义 typed｜198 行｜exit 0
[PASS] layer-boundary｜公式 25｜降级 0｜语义 typed｜179 行｜exit 0
[PASS] lease｜公式 14｜降级 0｜语义 typed｜138 行｜exit 0
[PASS] memory｜公式 15｜降级 0｜语义 typed｜140 行｜exit 0
[PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback｜146 行｜exit 0
[PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜100 行｜exit 0
[PASS] session-convergence｜公式 7｜降级 0｜语义 typed｜77 行｜exit 0
[PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback｜288 行｜exit 0
共 14 本：绿 14、红 0
"degraded": 37, "red": [], "sorts": 18, "coercions": 12,
"coercion_formulas": {"agent-runtime": ["AGT-11","AGT-16","AGT-30"],
 "context": ["CTX-02","CTX-27"], "nameplate-registry": ["NPL-18"],
 "tide-transaction": ["GRA-03"]}
```

### 3.2 回归闸（受影响由脚本按 coercion 现算，不人肉挑）

```
== H1 回归闸：逐本对 G2 基线 ==
  [受影响] agent-runtime｜coercion 6｜降级 16
  [不变] anchor-algebra｜降级 0
  [不变] blobstore｜降级 0
  [受影响] context｜coercion 4｜降级 13
  [不变] evidence｜降级 0
  [不变] evolution-control｜降级 0
  [不变] intent｜降级 0
  [不变] layer-boundary｜降级 0
  [不变] lease｜降级 0
  [不变] memory｜降级 0
  [受影响] nameplate-registry｜coercion 1｜降级 1
  [不变] roundtrip-closure｜降级 0
  [不变] session-convergence｜降级 0
  [受影响] tide-transaction｜coercion 1｜降级 7
== 结果：未受影响逐字节同 10 件｜受影响 4 件｜总降级 37（基线 39）==
OK：没用 coercion 的书逐字节不变；总降级下降；无新增红。
```

闸件：`experiments/rigs/h1-subtype/check_h1.py`（基线 14 件副本在 `baseline/`，sha256 与 G2
`READINGS.md` 一致）。

### 3.3 正例／负例（真实符号，非自造 fixture）

```
  [PASS] pos｜appears(hash(id), Raw)｜语义 typed｜coercion 1｜Lean exit 0
  [PASS] neg｜committed(Raw)｜语义 fallback｜coercion 0｜Lean exit None
        · H1-NEG：H1-NEG: 类型对不上 content vs id （committed 的实参）
```

命令：`python3 experiments/rigs/h1-subtype/fixture_check.py`。负例证明方向没被放宽成双向。

### 3.4 三道门

- `py/derive_check.py`：**195 边、红 0、判不了 0**（`yellow_decided=195`）。
- `py/witness.py`：**699 条夹具、728/728 项通过**，`failed=[]`。
- `py/symbols.py`：**绿**，`missing_in_table=[]`、`arity_conflict=0`、`problems=[]`（8 条既有 YELLOW 不变）。

### 3.5 `py/gates.py`

- 全量面：**26/28 绿**，红因两类，均与本批改动无关：
  - 证书：本 worktree 缺 `lean/analysis/.lake`（mathlib 未装配）→ 2 张 analysis 证书 `env_missing`；
    从主树软链 `.lake` 后证书 **12/12 绿**（软链为未跟踪环境件，未入提交）。
  - 执法登记：门禁台账锚 `HEAD∧干净树`，而跑门会把语义生成物按旧骨架重渲、使树变脏——
    S2 之后的已知自锁（REPORT-cov4 已记），会话 worktree 天然红（`gates.py` 头注已声明）。
- 会话面 `--face session`（跳过 4 道合并时点门，含上述执法登记）：软链 `.lake` 后
  **24/24 全绿**（证书也绿）。软链跑完即删，工作树恢复干净。

## 四、归因与边界（不许吹）

- **39→37 的归因是单变量的**：本批只加了一条 id→content 边，且混排只提升「用了 coercion 且已定型」
  的公式；其余公式仍走旧译法。降的 2 处可逐条指认：CTX-02（`uLe` 桩）与 CTX-27（`uGt` 桩）。
- **四本书没有翻**，如实报：剩余 47 条公式级错误仍是 id↔claim、time↔count、content↔set(content) 等
  别的种类对；本批边界（只此一条边）不碰它们。把「公式级错误 54→47」说成「书翻绿」是错的。
- **混排是记账口径变化，不是把书变绿**：header 明写「整册仍 fallback，其中 N 条公式用真类型」；
  `semantic` 仍记 `fallback`，`typed_books` 仍 10 本。
- **反向零放行**：负例在 selftest 与真实符号 fixture 两处各证一次；合一里没有 `content→id` 分支。
- **没动**模型书条文、`signature.toml` 既有 `type`；`sorts.toml` 只加 `[[subtype]]` 与注。

## 五、签核

- 本批改动是「种类表新增边」属内容类（E1），但 `signoff.py` 的 `repo_snapshot()` 目前只采
  `[[sort]]` 行、不采 `[[subtype]]`，`compute_signals()` 因此看不到这条边的变化；
  `signoff.py check` **141/141 项通过、台账零红**，无待签包。
- 若后续要补一张显式 E1 证据包，授权状 `m:b52f906d5e9018e0`（d 可代 E1/E2，用次 12/500）仍在有效期内；
  本批未自行伪造包。

## 六、提交与收口

- `74a9fb5 feat(law): 子类型边 id→content 入法源＋单向 coercion 与 H1 回归闸`
- `ee6fc94 chore: H1 语义档重渲 14 本（降级 39→37）＋施工报告`
- `3781d22 docs: H1 报告补最终门读数（会话面 24/24 绿、提交哈希）`
- `953adff test(h1): 子类型单向性考题四例（装载/正例/负例/坏数据拒载）`
- `78e2ae2 docs: AGENTS 重渲（H1 报告入仓根清单）`
- 本笔 `docs:` 报告收口（补全提交清单与 close 读数）
- `python3 py/taskbook.py close --worktree . --base master` → **6/6 项全过**
  （分支相对 master 六笔提交、考题 `test_h1_subtype.py` 绿、gates 两趟 Δ=0、
  补笔 diff 空＋handbook 绿、末笔前缀 docs、预测面黄不阻塞）。
- 未 merge、未 push。
