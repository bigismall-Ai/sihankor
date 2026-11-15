# 红队攻击书 · 内核形式化验证靶点（exp-fv-core，方案批）

> 本件是**方案件**，不是施工件。红队只出攻击书，不改一行引擎代码。
> 基线：`c95910e`（分支 `fv/roundtable`，worktree `sihankor-wt-fv`）。
> 被扫面：`runtime/sihruntime/`（Python 执行根，git 跟踪 254 件）＋`rust/sihankor-core/`（真机内核，git 跟踪 23 件）。
> 行号口径：**本 worktree 的实际行号**。施工图任务书里给的 `engine.py:2827-2960` 是另一份快照的行号，本件以实测为准（见 `VERDICT.md` 偏差节）。

## 一、为什么现在打这里

- 本仓的火力一直压在「法」上：公理册、模型书、裁定、模板、词册、符号表、铭牌、政策、注册表（`core/law/`、`core/mathematical-model/`），Lean 基建已深（`lean-toolchain` = `leanprover/lean4:v4.35.0`，`core/law/axioms/` 已有 7 个 `.lean` ＋ 证书 schema）。
- 缺的是**运行时代码的性质验证**。`core/law/rulings/axiom-upgrade.md` 附表 A 自己承认这件事：AX-PAIRING 判「**候定**——息消配对是运行时账本性质，需运行时不变量（候组件层运行时）」。也就是说，**账本性质在法源册里被显式挂起，没有落任何验证**。
- pstack 先例已被用户点名（2026-11-15 裁定「这块比抄三样更重要」）：`research/pstack-claude/CHANGES.md:425-435` 记 0.9.79 三处修复**全部来自模型化**——`lean/Model/WatchPoll.lean`（轮询算术）、`tla/PiScheduler.tla`（调度器）、`tla/OrchStoreLock.tla`（锁）。三个都是自家生产代码，模型随修复一起进仓。
- 本仓 `runtime/` 里的引擎没有对应物：会写文件、会起子进程、会重跑命令、会在并发下改只追加账本，而测试面**只覆盖了作者想得到的那一格**。

## 二、攻法（照 pstack `create-formal-verification-skill/SKILL.md` 的选靶标准）

> "A good target is a promise the code makes, where a break harms users and tests rarely reach the case that breaks it. Choose the strongest such target in the repo, not the one that is easiest to verify."

所以每一击的判据都是三条同时成立：**① 代码许了某个诺；② 破了会疼（丢账／假绿／死／空转）；③ 现有测试够不着那一格**。第 ③ 条逐击给出「为什么测试够不着」的具体行号——没有这一条的击不算数。

## 三、总榜（十击）

| 击 | 一句话 | 机制类 | 后果类 | 最险度 |
|---|---|---|---|---|
| R-01 | 工单验收包线「一条过一条挂」→ 本单照样收工为绿 | 状态机 + 判定口径 | **假绿** | ★★★★★ |
| R-02 | 只追加账本的哈希链在并发写时算错 `prev`/`t` → 整本会话不可读 | 并发/交错 | **丢账** | ★★★★★ |
| R-03 | 打回计数注释与通知都说「连续 fail N 次」，代码算的是「累计含 fail 的批次数」 | 口径漂移 | 数字说谎 | ★★★★☆ |
| R-04 | 终局 reason「验收不过 ×N（命令逐条）」的 N 与列出的命令条数对不上 | 口径漂移 | 数字说谎 | ★★★☆☆ |
| R-05 | 账上 `task.completed.tokens` 与预算判死口径不是同一个数（估+实 vs 只吃实付） | 口径漂移 | 数字说谎 | ★★★★☆ |
| R-06 | 铭牌锁表读-改-写丢更新；同名 tmp 文件互踩；解析失败静默清空整表 | 并发/交错 | 丢账（静默） | ★★★★☆ |
| R-07 | 包线内验收命令每轮「逐条原样重跑」——副作用被执行 N 次 | 副作用/幂等 | 重复副作用 | ★★★☆☆ |
| R-08 | 账本链验口径三本不一：`t` 字段两本不查、一本查；负例夹具只篡 payload | 对表一致性 | 真机判绿 | ★★★☆☆ |
| R-09 | 验收命令表里的非 dict 行被静默跳过 → 包线内命令少跑且账上无痕 | fail-open | 假绿 | ★★★☆☆ |
| R-10 | Rust 浮点复刻域外硬报错 → 真机对面拒绝合法的 Python 账本 | 逐输入 | 对表不可用 | ★★☆☆☆ |

---

## R-01 · 工单验收包线「一条过一条挂」→ 本单照样收工为绿

### 攻击点

`runtime/sihruntime/engine.py:3417-3430`（`_finish` 的 AGT-19 闸）＋ `runtime/sihruntime/engine.py:3212-3236`（`_judge_and_finish` 的收口分派）。

机制一句话：**收工闸判的是「有没有任何一条判卷 pass」，不是「所有判卷都 pass」**。

```python
# engine.py:3419-3422
if st.get("workorder_sealed"):
    judged_pass = any(str(p.get("verdict") or "") == "pass"
                      for p in st.get("batch_judged") or [])
    if not judged_pass:          # ← 只有「一条都没过」才拦
        s.ledger.append("task.failed", {...})
        return
```

而 `engine.py:3212-3213` 把 `st["batch_judged"]` **覆写成本轮判卷的行**（不是折叠出来的全史）：

```python
# engine.py:3212-3213
st = dict(st)
st["batch_judged"] = judged_rows
```

于是 `fail` 存在时的两条收口路径都绕不开这个 `any`：

```python
# engine.py:3223-3235
if fail_rows:
    limit = self._accept_retry_max(st)
    fail_n = _fail_batch_count(s)
    if limit > 0 and fail_n <= limit:
        return "retry"
    if limit > 0:
        self._finish(s, st, fail_reason=self._exhausted_reason(s, fail_n, fail_rows))
        return "finish"                       # ← fail_reason 被算出来
    # limit==0＝关：现行行为逐字节不变
self._finish(s, st)                          # ← limit==0 默认路
return "finish"
```

`fail_reason`（"验收不过 ×N（命令逐条）"）只有在 `judged_pass` 为假时才会被写进 `task.failed`；`judged_pass` 为真时，`_finish` 一路走到 `engine.py:3441-3443` 落 **`task.completed`**。

### 失败场景（推演到具体步骤）

前提：工单包线内有**两条**验收命令（`accept_cmds` 是列表，`engine.py:3196` 逐行取 `row["cmd"]`），其中：

- `cmd1 = "test -s out.txt"` → 退出码 0 → verdict `pass`
- `cmd2 = "grep -q GOOD out.txt"` → 退出码 1 → verdict `fail`

步骤：

1. builder 交卷，`engine.py:1887` 命中 `task_done` 且 `result.get("accepted")` 为真 → `engine.py:1892` 调 `_judge_and_finish`。
2. `engine.py:3196-3208` 逐条跑两条命令，判出 `judged_rows = [pass, fail]`，两条 `batch.judged` 事件落账（证据在物件库，引用在账上——AGT-20 引用式是对的）。
3. `engine.py:3217-3218` 切出 `fail_rows = [fail]`。
4. 若计划声明了 `accept_retry_max = N`（`engine.py:3239-3247` 从 `plan.toml` 现读，**计划没声明＝0＝关**）：
   - 4a. `fail_n ≤ N` → `engine.py:3228` 返回 `"retry"`，打回 builder；
   - 4b. 额度耗尽 → `engine.py:3231` 调 `_finish(..., fail_reason="验收不过 ×N（命令逐条）：grep -q GOOD out.txt → 退出码 1")`。
5. `_finish` 走 `engine.py:3419-3422`：`judged_pass = any(pass in [pass, fail])` = **真** → AGT-19 闸**不拦**。
6. 无门（`st["gate"]` 为空）→ `engine.py:3439` 算花费 → `engine.py:3441` 落 **`task.completed`**。

终局：账上 `task.completed`（绿），终局 reason 里**一个字都不提** `cmd2` 挂了。失败只在 `batch.judged` 事件里躺着，而 `runtime/sihruntime/exec_audit.py:475-476` 判终局时只认事件型（`task.completed` → `terminal = "completed"`），不看判卷内容。

`limit == 0`（默认，`engine.py:3234-3235`）时更直接：第 4 步整段跳过，直接落 `task.completed`。

### 后果

**假绿**。工单包线是本仓对「谁说了算」的落地（`core/law/rulings/workorder-law.md`、`roundtable-law.md` 一脉）——包线内验收命令是收工的唯一判据源。包线里一条命令挂了却收工为绿，等于**验收闸被降级成「至少跑过一条」**。更疼的是：失败证据还在账上，所以事后复核的人看得到 `batch.judged fail`，但看到的是 `task.completed`——**账上自相矛盾，而终局判据不看那个矛盾**。

### 为什么现有测试够不着

- `runtime/tests/test_workorder.py:265-283`（neg4）：绕过判卷，手搓 `st` 直击 `_finish`，只有「**一条都没判过**」这一种情形。
- `runtime/tests/test_workorder.py:420-421`（`test_neg4_judged_fail_refuses_completion`）：**一条**验收命令失败 → 无 pass → AGT-19 拦 → 红。绿。
- `runtime/tests/test_accept_retry_loop.py:471-483`：`accept_retry_max = 0` 的金标准（`GOLDEN_FAILED`）期待 reason = "工单会话无 batch.judged pass（包线内验收命令没判过，不许 completed）"——这条 reason **只在一条都没过时才可能出现**。夹具也只挂一条命令。

**混合判定面（一条 pass ＋ 一条 fail）零覆盖。** 不是测试写得不好，是测试的形状（单命令工单）恰好绕开了唯一会出事的格子。

### 验法建议

- **首选：TLA+ 模型检查**。这击是次序/判定面，不是逐输入面：把 `_judge_and_finish` → `_finish` 的收口写成小状态机（状态＝本轮判卷行集合、是否 sealed、收口出口），性质＝**"本轮判卷含 fail ⇒ 终局事件不是 `task.completed`"**。pstack 同型先例可抄：`tla/PiScheduler.tla`（一个 pending 槽 + 一个 sealed 旗 + 一串 timer 表，性质写成 `NoRearmByCutRun` / `FreshRunNotRefused` 那种单行不变量）。
- **更轻的备选：性质测试（证据档）**。这一击的输入空间极小——判卷行集合 × `accept_retry_max` × 是否 sealed——完全可以**穷举**。用本仓现成的 `py/prop_tests.py` 形态（自退出 0/1、末行单行 JSON 汇总）对着**真 Python**跑，性质＝"任意判卷行组合下，收口出口与行集合一致"。
- **闸可杀的变异体（mutant）**：`engine.py:3420-3421` 的 `any` 改成 `all`——变异后性质必须红，红在 R-01 那一格上。

---

## R-02 · 只追加账本的哈希链在并发写时算错 `prev`/`t` → 整本会话不可读

### 攻击点

`runtime/sihruntime/ledger.py:50-69`（`Ledger.append`）。

机制一句话：**锁只护住了写，没护住"算 prev/t/hash"这一步——读-改-写三段里的前两段在锁外面。**

```python
# ledger.py:50-69
def append(self, type_: str, payload: dict) -> dict:
    prev = self.head                    # ← 锁外：从内存 self.events 算
    ev = {
        "type": type_, "payload": payload,
        "t": len(self.events),          # ← 锁外
        "prev": prev,                   # ← 锁外
        "hash": chain_hash(prev, type_, payload),
    }
    line = canonical_json(ev) + "\n"
    self.path.parent.mkdir(parents=True, exist_ok=True)
    with self.path.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)  # ← 锁在这里才拿到
        try:
            fh.write(line); fh.flush()
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
    self.events.append(ev)
    return ev
```

`flock` 在 `runtime/sihruntime/ledger.py:62` 确实存在——**看起来是加了并发保护的**，这正是它危险的地方：审查者会以为账本写是串行的。

### 失败场景

两个进程同时往**同一会话**的账本追加（`sih` CLI 在两个终端跑同一会话；或引擎进程 ＋ 旁路审计进程）：

- P1 读到内存 `self.events` 末尾是 H_k，算出 `prev=H_k, t=k`；
- P2 同样算出 `prev=H_k, t=k`；
- P1 拿锁写第 k+1 行（`prev=H_k, t=k`）；
- P2 拿锁写第 k+2 行（`prev=H_k, t=k`）——**`prev` 指回同一条，`t` 也重复**。

盘上账本现在有两条 `t=k` 的事件。

### 后果

**丢账，且是「整本不可读」级别的丢**。下次加载（`ledger.py:22-34`）时 `verify()`（`ledger.py:36-44`）逐条核对：

```python
# ledger.py:38-40
for i, ev in enumerate(self.events):
    if ev.get("t") != i or ev.get("prev") != prev:
        return False
```

第二条事件 `t=k` 而 `i=k+1` → `verify()` 返 False → `ledger.py:33-34` 抛 `LedgerError("哈希链校验失败：…")`。**会话账本自此读不出来**：不是「丢最后几条」，是整本打不开。`fold()`（`engine.py:346`）跑不了 → 状态算不出 → 会话既不能续跑也不能复核。

pstack 在自家锁上抓到过同型（`research/pstack-claude/CHANGES.md:435`）："The orchestration store's lock release can no longer delete a lock that a forced takeover has just written. The release read the lock, saw its own pid, and unlinked the lock by path as a separate step."——**读-查-改三段分离**是同一族病。

### 为什么现有测试够不着

`ledger.py` 的并发面是**两个进程共享一个文件**。现有测试全部是单进程、单 `Ledger` 实例：`runtime/tests/` 里没有多进程写同一账本的夹具；`runtime/sihruntime/ledger.py:36-44` 的 `verify()` 只在**加载时**查链，进程内追加后不再查（`append` 从不 `verify()`）。**同一个进程内的链断也是查不出来的**——`append` 写完从不回验。

### 验法建议

- **TLA+ 模型检查**：把 `append` 建成两动作——`Compute`（从快照算 `prev/t/hash`）与 `Write`（持锁落盘）——交错性质＝"任意交错下，盘上链的 `prev` 严格递增且 `t` 严格递增"。pstack 同型先例可抄 `tla/OrchStoreLock.tla`（该模型在 0.9.79 抓到真 bug 后随修复进仓；上游后来把它删了，删的理由与本击无关——是 orch CLI 整体退役，见 `CHANGES.md:123`）。
- **更轻的备选：Lean 证明**——把链不变式写成定理（"append 保持链良构"），但**证明的是模型不是这份 Python**，要照 pstack `SKILL.md` 的 "True to the code" 纪律逐行对回 `ledger.py:50-69`。
- **最轻的备选：并发性质测试**——起两个进程各写 N 条，断言 `verify()` 仍为真、`t` 严格递增。这条最贴实现，且能直接当回归测试。
- **闸可杀的变异体**：把 `flock` 挪到 `prev` 计算之前（即真修法），变异体＝"把 `prev = self.head` 移到 `with` 块外面"——现在的代码本身就是那个变异体；另设一个变异体＝"锁只护写不护算"（现状），性质必须红。

---

## R-03 · 打回计数：注释与通知都说「连续 fail N 次」，代码算的是「累计含 fail 的批次数」

### 攻击点

`runtime/sihruntime/engine.py:543-546`（`_fail_batch_count`），对面是 `engine.py:544` 的 docstring、`engine.py:3342-3343` 的通知正文、`runtime/tests/test_accept_retry_loop.py:16-17` 的设计说明。

```python
# engine.py:543-546
def _fail_batch_count(session: Session) -> int:
    """账上「判卷出过 fail」的批次数（连续 fail 次数——重试耗尽判据）。"""
    return sum(1 for batch in judged_batches(session)
               if any(str(row.get("verdict") or "") == "fail" for row in batch))
```

代码算的是**累计**：历史上**每一批**里只要出现过 fail 就计一次，不管中间有没有过 pass。docstring 却说「连续 fail 次数」。

### 失败场景

`engine.py:3342-3343` 把这个数直接印给模型看：

```python
lines = [f"【验收打回】第 {fail_n} 次验收不过（连续 fail {fail_n} 次，"
         f"上限 {limit}），打回重做——剩余可重试 {limit - fail_n} 次。"]
```

批次第 1 轮：fail（fail_n=1）。第 2 轮：全 pass → `_judge_and_finish` 走 `engine.py:3235` 收工，会话结束——**所以"fail→pass→fail"这种非连续序列在一会话内其实构造不出来**（一过就收工）。

但"连续"这个词在两处被写死为法律用语：`engine.py:544`（docstring）、`engine.py:3342`（通知）、`runtime/tests/test_accept_retry_loop.py:16`（设计说明"连续 fail 次数＞上限 → task.failed"）。**判据、通知、测试三处说的都是"连续"，代码算的是"累计"**——今天两者碰巧一致（因为 pass 即收工），**一旦有人加一条"过了可以继续打回下一条命令"的路径，两者立刻分叉**。这正是形式化验证该抓的东西：**一个靠巧合成立的等式**。

顺带一处真漂移：`_fail_batch_count` 数的单位是**批**，而 `engine.py:3265-3269` 的 `_exhausted_reason` 逐条列的是**命令**。见 R-04。

### 后果

**数字说谎（今天潜伏，明天可爆）**。用户的核签台账、模型的打回通知、终局 reason 三处读的都是同一个 `fail_n`，但没人能说清它到底数的是"连续次数"还是"累计批数"。本仓的红线之一是"数字渲染时机械抽取"——口径与实现分叉会让这个纪律失守。

### 为什么现有测试够不着

`runtime/tests/test_accept_retry_loop.py:441-448` 只断言了 `reason` 里出现「验收不过 ×3」和命令名——**测的是字符串内容，不是 `fail_n` 的语义**。要暴露这一击，得构造"非连续 fail 序列"，而当前引擎在 pass 后必然收工（`engine.py:3235`），**夹具构造不出来**——这正是"测试够不着"的标准形态：**要么构造不出，要么构造了也不知道该断言什么**。

### 验法建议

- **Lean 证明（最贴）**：把"fail 计数"定义成一个纯函数 `failCount : List Batch → Nat`，证一条**语义定理**：*failCount 的语义是"含 fail 的批数"，而不是"连续 fail 段数"*；并证一条**接口定理**：*通知文本里出现的"连续"与 `failCount` 的实际语义一致*（当前**不成立**——这就是这一击的证法价值）。
- **更轻：性质测试**——枚举批次序列，断言 `failCount` 与"连续段数"的差值只在"pass 之后又 fail"的序列上非零。
- **TLA+ 不推荐**：这是纯函数语义，不是次序问题。

---

## R-04 · 终局 reason「验收不过 ×N（命令逐条）」的 N 与列出的命令条数对不上

### 攻击点

`runtime/sihruntime/engine.py:3261-3271`（`_exhausted_reason`）对 `engine.py:3225`（`fail_n = _fail_batch_count(s)`）与 `engine.py:3217-3218`（`fail_rows`）。

```python
# engine.py:3261-3271
def _exhausted_reason(self, s: Session, fail_n: int,
                      fail_rows: list[dict]) -> str:
    """重试耗尽的终局 reason：「验收不过 ×N（命令逐条）」——命令逐条点名。"""
    items: list[str] = []
    for row in fail_rows:
        ...
        items.append(f"{cmd or '（命令缺失）'} → 退出码 {code}")
    return (f"验收不过 ×{fail_n}（命令逐条）：" + "；".join(items)) if items \
        else f"验收不过 ×{fail_n}（命令逐条）"
```

`fail_n` 的单位是**批**（`engine.py:543-546`），`items` 的单位是**命令**（本轮判卷里 verdict=fail 的行）。两件事被拼进同一句话。

### 失败场景

工单包线内三条验收命令，本轮判卷：`cmd1` fail、`cmd2` fail、`cmd3` fail；此前已有一批含 fail（`fail_n = 2`）。

- `fail_n = _fail_batch_count(s)` = 2（**两批**）；
- `items` = 3 条（本轮**三条命令**）；
- reason = `"验收不过 ×2（命令逐条）：cmd1 → 退出码 1；cmd2 → 退出码 1；cmd3 → 退出码 1"`。

**"×2" 后面列了 3 条命令。** 同一句话里两个数打架，读者（人、模型、审计脚本）无从判断哪个对。

### 后果

**数字说谎，且落在终局 reason 上**——那是复盘时第一眼看的字段。本仓有 `core/law/rulings/honest-ledger.md`（诚实账本裁定）与 `audit-tide-form.md`，对"账上数字必须能被机械重算"有明确期待；这条 reason **不能被机械重算**。

（附带：这一击的 reason 还有一段"沉默期"——`engine.py:3229-3233` 算出来的 `fail_reason` 在 R-01 那条路径上**被整段丢弃**，所以这句自相矛盾的文案在默认配置下**根本不会出现在账上**。两击互为因果。）

### 为什么现有测试够不着

`runtime/tests/test_accept_retry_loop.py:441-448` 断言 `assertIn("验收不过 ×3", reason)` 且 `assertIn("grep -q GOOD out.txt", reason)`——**只断言"含某串"，不断言 N 与命令条数一致**。而且它的夹具是单命令（`×3` 来自三轮同一命令），**批次与命令在夹具里恰好同数**，所以这个矛盾永远显不出来。

### 验法建议

- **性质测试（最轻、够用）**：断言"reason 里 `×N` 的 N ＝ 被点名命令的条数"（或反向裁定：把文案改成"×N 批、M 条命令"，并让 N、M 都是账上可重算的数）。这是纯文本×账本的对表性质，**对着真 Python 跑**即可。
- **Lean 证明**：把 reason 的渲染定义成函数，证"渲染出的两个数都能从判卷行集合重算出来"。

---

## R-05 · 账上 `task.completed.tokens` 与预算判死口径不是同一个数

### 攻击点

`runtime/sihruntime/engine.py:331-343`（`spend_total`）对 `runtime/sihruntime/gateway.py:270-293`（`_spent_tokens`）。

两个函数都叫"这单花了多少 token"，都从同一本账现算，**但公式不同**：

```python
# engine.py:331-343（写进 task.completed.tokens 的那个）
def spend_total(session: Session) -> int:
    total = 0
    for ev in session.ledger.events:
        p = ev["payload"]
        if ev["type"] == "model.requested":
            total += int(p.get("input_tokens", 0))     # ← 估算（装配面报，含全部历史）
        elif ev["type"] == "model.responded":
            total += int(p.get("output_tokens", p.get("tokens", 0)))   # ← 实付
        elif ev["type"] == "external.called":
            total += int(p.get("tokens", 0))
    return total
```

```python
# gateway.py:274-293（预算判死真正吃的那个）
# ... `model.requested` 的 input_tokens 是**估算**（装配面报的、含全部历史——
# 逐轮相加＝O(n²) 滚雪球，30 万实付能被 120 万估算线掐死...），只进预警读数
        if ev["type"] == "model.responded":
            spend += int(p.get("tokens", 0))           # ← 只认实付
        elif ev["type"] == "external.called":
            spend += int(p.get("tokens", 0))
```

预算判定在 `gateway.py:898`（`if bt > 0 and self._spent_tokens(actor) > bt`）与 `gateway.py:1042`（外部调用同一条口径）。而 `engine.py:3441-3443` 把 `spend_total(s)` 写进 `task.completed`：

```python
s.ledger.append("task.completed", {
    "steps": list(st["done_steps"]), "tokens": tokens, "tool_calls": calls,
})
```

### 失败场景

两条事件的最小账（`runtime/tests/test_ctx_batch32_usage.py:301-310` 里就是这么摆的）：

| 事件 | 载荷 |
|---|---|
| `model.requested` | `input_tokens: 100`（**估算**） |
| `model.responded` | `tokens: 40, output_tokens: 40`（**实付**） |

- `spend_total(session)` = 100 + 40 = **140** ← 写进 `task.completed.tokens`
- `_spent_tokens(actor)` = **40** ← 预算判死用的

**同一本账、同一时刻、两个数：140 vs 40。** 而 `gateway.py:276-278` 的注释自己说了估算面"逐轮相加＝O(n²) 滚雪球"——真实会话（几十轮）里，账上那个数会比实付大一个量级以上。

### 后果

**账上数字说谎**。`task.completed.tokens` 是会话最终的那笔账（复盘、报表、审计都读它），而它算的不是实付。预算批（`law/budget-actuals`，2026-11-15，用户裁定原话"一本账（实付制，估算只预警不判死）"）已经把**判死面**钉成实付，但**账面**没跟上——两个面说两种话。

### 为什么现有测试够不着（这一击最狠的一点）

`runtime/tests/test_ctx_batch32_usage.py:301-310` **把这个差异钉死了**：

```python
ledger.append("model.requested", {"actor": "writer", "turn": 0, "input_tokens": 100})
ledger.append("model.responded", {"actor": "writer", "turn": 0, ...,
                                   "tokens": 40, "output_tokens": 40, ...})
...
self.assertEqual(spend_total(session), 140)   # ← 140 被断言成"正确值"
```

**现有测试不是漏了它，是把它当成正确答案固定下来了。** 照 pstack `SKILL.md` 的 "Able to fail"：一个从来没红过的检查证明不了任何事——这里的检查连"该红"的方向都被写死了。任何未来想把两套口径对齐的改动，**都会先撞红这个测试**，从而被误判成"回归"。

### 验法建议

- **首选：口径对表性质测试**（证据档）：同一本账上，`spend_total` 与 `_spent_tokens` 必须相等（或各自改名、各自声明口径，且差额可解释）。这条性质今天**红**，正是它的价值——它是"闸可杀"的第一课。
- **Lean 证明（可后置）**：证"两口径之差 ＝ 估算项之和"这条**分解定理**——把差值写成可重算的表达式，账上就能同时挂两个数且各自可核。
- **TLA+ 不推荐**：无交错，纯口径。

---

## R-06 · 铭牌锁表读-改-写丢更新；同名 tmp 文件互踩；解析失败静默清空整表

### 攻击点

`runtime/sihruntime/engine.py:745-767`（`_ensure_lock`）。

```python
# engine.py:751-767
table = plate_table()
doc: dict = {}
if self.plates_lock.is_file():
    try:
        doc = json.loads(self.plates_lock.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        doc = {}                       # ← 解析失败：整表静默清空
    if not isinstance(doc, dict):
        doc = {}
if epoch in doc and isinstance(doc[epoch], dict):
    return
doc[epoch] = table
self.plates_lock.parent.mkdir(parents=True, exist_ok=True)
tmp = self.plates_lock.with_suffix(self.plates_lock.suffix + ".tmp")   # ← 固定名
tmp.write_text(json.dumps(doc, ...) + "\n", encoding="utf-8")
tmp.replace(self.plates_lock)          # ← 原子 rename，但 doc 是陈的
```

### 失败场景

两个引擎进程（不同会话、不同纪元）同时 `_ensure_lock`：

1. P1 读盘上 `doc = {"epochA": {...}}`，算出 `doc["epochB"] = tableB`；
2. P2 读盘上**同一份** `doc = {"epochA": {...}}`，算出 `doc["epochC"] = tableC`；
3. P1 写 tmp → rename；P2 写 tmp → rename；
4. **盘上只剩 epochC，epochB 被整条覆盖掉**（丢更新）。

更狠的一条：**两个进程写的是同一个 tmp 路径**（`plates.lock.json.tmp`）。P1 `write_text` 写到一半，P2 也 `write_text` 同一个文件 → 交错字节 → `tmp.replace` 把**截断/交错的 JSON** 搬成正本。下一次有人读：

- `json.loads` 抛 `JSONDecodeError` → `engine.py:756-757` **静默 `doc = {}`** → **整张铭牌锁表被清空，无一条报错**。

### 后果

**丢账（静默）**。铭牌锁表是"本纪元用了哪块铭牌"的对表面（`core/law/device-plates.toml` 的执行侧投影）；整表清空后，**纪元与铭牌的对应关系凭空消失，且没有任何错误信号**。它不是"这次写坏了"，是"整本账没了还装作没事"——这在本仓的 fail-closed 纪律下是最刺眼的一类。

### 为什么现有测试够不着

`_ensure_lock` 是**跨进程**的写-改-写；现有测试全是单进程调用一次，看不到丢更新；**解析失败分支（`engine.py:756-757`）没有任何测试覆盖**——它把"锁表坏了"翻译成"锁表是空的"，从外面看不出差别。

### 验法建议

- **TLA+ 模型检查**：把"读-算-写-rename"建成四动作，交错性质＝"任意交错下，已写纪元永不被静默抹掉"＋"落盘文件恒为可解析 JSON"。pstack 同型：`tla/OrchStoreLock.tla`（`CHANGES.md:435` 记它抓到过真 bug）。
- **更轻：性质测试**——(a) 造一个损坏的锁表 JSON，断言 `_ensure_lock` **报红**而不是静默清空；(b) 断言两次不同纪元的 `_ensure_lock` 之后两纪元都在（单进程即可复现丢更新的语义面）。
- **Lean**：链不变式过重，这击不需要。

---

## R-07 · 包线内验收命令每轮「逐条原样重跑」——副作用被执行 N 次

### 攻击点

`runtime/sihruntime/engine.py:3196-3208`（判卷循环）＋ `runtime/sihruntime/engine.py:3380`（引擎自己写明的语义）。

```python
# engine.py:3196-3200
for row in envelope.get("accept_cmds") or []:
    ...
    cmd = str(row.get("cmd") or "")
    verdict, receipt = self._run_accept_cmd(s, cmd)
```

```python
# engine.py:3380（打回通知的最后一句，引擎自己说的）
lines.append("改完重新 present＋task_done 交卷（包线内验收命令逐条原样重跑）。")
```

`_run_accept_cmd`（`engine.py:3384-3392`）直接调 `device_shell(s.work, cmd)`——**在会话工作区内真跑一条 shell 命令**（`runtime/sihruntime/devices.py:4184-4238`，`/bin/sh -lc`，超时上限 300 秒，`devices.py:4196-4198` 钳位）。

### 失败场景

工单包线内一条验收命令带副作用：`"python3 scripts/migrate.py"`（写库）／`"make publish"`（推包）／`"sh scripts/count.sh >> counter.txt"`（累加）。

- 第 1 轮判卷：跑一遍 → 副作用发生 1 次 → fail；
- 打回，builder 改完再交卷 → 第 2 轮判卷：**全包线重跑** → 副作用又发生 1 次（且第 1 条命令的副作用**又发生一次**，哪怕它第 1 轮已经 pass）；
- unknown 退人面（`engine.py:3219-3222`）→ 人答「继续」→ 下一轮**再全包线重跑**。

N 条命令 × M 轮判卷 ＝ 副作用被执行 N×M 次。**引擎在通知里明确告诉模型"会原样重跑"，但包线封口时（`workorder.sealed`）没有任何一条命令被标注"纯读/幂等"。**

### 后果

**重复副作用**（重复迁移、重复发布、重复累加），且**失败证据本身会污染下一轮**：第 1 轮 `cmd1`（纯读）pass、`cmd2`（有副作用）fail；第 2 轮 `cmd2` 因为第 1 轮的副作用已经生效而 pass → 绿。**验收变成了自证**。

### 为什么现有测试够不着

`runtime/tests/test_accept_retry_loop.py` 的夹具命令是 `"test -s out.txt"` / `"grep -q GOOD out.txt"`——**全是纯读**。副作用语义在这个仓里**根本没有被建模过**，测试自然够不着。

### 验法建议

- **首选：性质测试**——夹具里放一条"计数命令"（`sh -c 'echo x >> counter.txt'`），断言 N 轮判卷后计数器的值 ＝ 期望的重跑次数（或断言"带副作用命令只许跑一次"这条被写进包线 schema 的规则）。
- **TLA+ 备选**：把"包线命令 × 判卷轮次"的执行建模为计数器，性质＝"幂等命令的执行次数不影响判定"。**建模价值低、代码改动价值高**——这击更像**法源侧的立法缺口**（包线 schema 该不该声明命令纯度），而不只是验证缺口。
- **Lean/Kani 不适用**。

---

## R-08 · 账本链验口径三本不一：`t` 字段两本不查、一本查；负例夹具只篡 payload

### 攻击点

四本"链验"实现，对同一份账给三种答案：

| 实现 | 位置 | 查 `prev` | 查 `hash` | **查 `t`** |
|---|---|---|---|---|
| 运行时账本 | `runtime/sihruntime/ledger.py:36-44` | ✔ | ✔ | **✔**（`:39`） |
| 铁鸟核心 | `py/tide_poc.py:419-426` | ✔ | ✔ | ✘ |
| 铁鸟网关 | `py/ironbird/gateway.py:246-255` | ✔ | ✔ | ✘ |
| 真机内核 | `rust/sihankor-core/src/ledger.rs:103-112` | ✔ | ✔ | ✘ |

```python
# runtime/sihruntime/ledger.py:38-40（唯一查 t 的一本）
for i, ev in enumerate(self.events):
    if ev.get("t") != i or ev.get("prev") != prev:
        return False
```

```rust
// rust/sihankor-core/src/ledger.rs:105-107（不查 t）
for ev in &self.events {
    if ev.prev != prev || ev.recompute_hash()? != ev.hash {
        return Ok(false);
    }
```

### 失败场景

把一份账的某条事件的 `t` 改掉（重编号、抹掉序号痕迹），**其余字段一字不动**：

- `py/tide_poc.verify_chain` → **绿**（不查 `t`）
- `py/ironbird/gateway.chain_verify` → **绿**
- `rust .../ledger.rs::chain_verify` → **绿**
- `runtime/sihruntime/ledger.py::verify` → **红**（抛 `LedgerError`）

**同一份字节，四本验法两种答案。** 后果的分量在于：本仓法源写着"Python 面与 Rust 面对表一致（铁鸟对真机）"（`AGENTS.md` 命令面、`core/law/rulings/rust-core-v1.md`），而**对表门用的恰恰是不查 `t` 的那一本**：

- `py/ironbird/crosscheck.py:273`（Python 侧链验）与 `py/ironbird/crosscheck.py:309-310`（Rust 侧链验）都用 `gw.chain_verify`——**两边都不查 `t`**；
- `py/ironbird/crosscheck.py:128-135` 的事件序对表只比 `(e["t"], e["type"])` 的**序列**，不比单条 `t` 是否自洽。

**所以真机对表门查不出 `t` 断链。**

### 后果

**真机判绿**。`t` 是事件的物理序号，是"这本账没有丢条/没有重排/没有插条"的直接证据；不查它，链验只能证明"内容没被改"，证明不了"结构没被拆"。三本不查的验法对 `t` 篡改一律放行。

### 为什么现有测试够不着

`py/ironbird/pcm.py:321-326` 是"闸可杀"负例夹具：

```python
tampered = copy.deepcopy(events)
tampered[-1]["payload"]["verdict"] = "unknown"
rec("闸可杀·账本篡改由链验检出",
    not gw.chain_verify(tampered) and gw.chain_verify(events))
```

**篡的是 payload**（内容面）——而 payload 恰恰是链验唯一认真查的面。`t`（结构面）**没有任何负例夹具**。

### 验法建议

- **首选：Lean 证明（对表等价性）**——证"三本链验对同一事件集合的判定相同"或明确定义"链验的规范语义（含 `t`）"并让三本都照它实现。pstack 同型先例：`lean/Model/WatchPoll.lean` 就是"把一个数值函数的语义逐条钉死"的做法。
- **更轻：性质测试 + 负例夹具**——给 `t` 篡改补一条负例（`py/ironbird/pcm.py` 加一例），让三本验法对同一份篡改账给同一答案。**这是"闸可杀"的最小补法**。
- **TLA+ 不推荐**：无交错。

---

## R-09 · 验收命令表里的非 dict 行被静默跳过 → 包线内命令少跑且账上无痕

### 攻击点

`runtime/sihruntime/engine.py:3196-3198`：

```python
for row in envelope.get("accept_cmds") or []:
    if not isinstance(row, dict):
        continue                        # ← 静默跳过，不记、不报
```

包线（`workorder.sealed`）是**冻结**的判据面；开仓时 `AGT-17` 校验过 accept_cmd 的字段闭集（`runtime/tests/test_workorder.py:12` 负例⑤"验收命令缺 provenance 字段 → 开仓拒"）。但**开仓校验**与**判卷执行**用的是两段代码，形状不一致。

### 失败场景

包线文件里 `accept_cmds` 写成：

```toml
accept_cmds = [
  { cmd = "test -s out.txt", provenance = "..." },
  "grep -q GOOD out.txt",          # ← 少写一对花括号（YAML/TOML 手写易犯）
]
```

- 第 1 行正常判卷（pass）；
- 第 2 行**被 `continue` 掉**——命令没跑，账上**没有任何一条 `batch.judged`** 记录它（`engine.py:3203` 的落账在 `continue` 之后）；
- `judged_rows = [pass]` → 无 fail → `engine.py:3235` 收工；
- `_finish` 的 AGT-19 闸：`any(pass)` → 绿 → `task.completed`。

**结果：包线里有一条验收命令从未被执行，账上也查不到它曾经存在**，而工单收工为绿。

（若 `accept_cmds` 全部是非 dict 行，则 `judged_rows` 为空 → `engine.py:3422` 的 `any` 为假 → AGT-19 拦下 → 红。所以**这一击的杀伤面是"部分跳过"**，不是"全跳过"。）

### 后果

**假绿 + 无痕**。与 R-01 同族（验收闸被悄悄放宽），但 R-01 至少在账上留了 fail 行；这一击**连痕迹都不留**。

### 为什么现有测试够不着

`runtime/tests/test_workorder.py` 的负例⑤（`:285` 起）测的是**开仓拒**（字段缺失 → AGT-17 拒），不是**判卷期跳过**。没有任何夹具构造"包线已封口、但 accept_cmds 含非 dict 行"。

### 验法建议

- **首选：性质测试**——性质＝"封口包线内声明的验收命令条数 ＝ 判卷期实际执行的条数 ＝ 账上 `batch.judged` 行数"。违者必须**报错**，不许 `continue`。
- **更轻：Schema 收紧 ＋ 一次负例**——判卷期遇非 dict 行即 fail-closed 落 `task.failed`（与本仓"缺件即红"的纪律一致）。
- **TLA+ 不推荐**。

---

## R-10 · Rust 浮点复刻域外硬报错 → 真机对面拒绝合法的 Python 账本

### 攻击点

`rust/sihankor-core/src/canon.rs:106-127`（`py_float_repr`）对 `rust/sihankor-core/src/boundary/json_in.rs`（手写 JSON 读入）。

```rust
// canon.rs:116-121
let a = f.abs();
if !(1e-4..1e16).contains(&a) {
    return Err(CoreError::new(format!(
        "浮点 {f} 出复刻域（|x| 须在 [1e-4, 1e16)——Python repr 指数记法域不复刻，报错不猜）"
    )));
}
```

域外是**硬错误**（不是"照 Python 渲染"）。这个域本身是对的（Python `repr` 在 `|x|≥1e16` 或 `|x|<1e-4` 走指数记法），**但"报错"的后果是整份文档读不进来**。

### 失败场景

Python 侧产出的对照向量（`generated/model/kernel-vectors.json`）或任何一份含大数值的账本里出现 `1e16`、`1.5e-5`、`1e300` 这样的浮点：

- Python `json.dumps` 正常渲染成 `1e+16`／`1e-05`；
- Rust 侧 `canonical_json` 抛 `CoreError` → 整份向量/账本**读不进来** → 真机对表（`py/ironbird/crosscheck.py`）拿不到 Rust 侧产物。

Rust 侧 `canon.rs:9-11` 的模块注释把这条写成了"**已声明的复刻边界，不是数据规则**"——**声明是诚实的，但后果是"对面拒收"而不是"边界外按 Python 渲染"**。两者的区别在规模：小数域外出现一次，整个真机面就哑了。

（另附一条同族小口：`canon.rs:59-73` 渲染对象时排序但**不去重**。Python `dict` 键唯一，`json.dumps(sort_keys=True)` 不可能产出重复键；`json_in.rs` 的读入面"键值序保留原序"（模块头注释），若输入文件有重复键，Rust 侧会渲染出 `{"a": 1, "a": 2}`——**Python 侧永远产不出的字节串**，进链即两面对不上。）

### 后果

**对表不可用**（大面哑火）＋**跨语言字节分歧**（重复键）。两者都在"真机对真身"这条主轴上。

### 为什么现有测试够不着

`rust/sihankor-core/src/canon.rs:194-213`（`float_repr_matches_python`）只测**域内**的九个值 ＋ 域外两个（`1e16`、`0.00001`）**断言为 Err**——**把"报错"钉成了正确行为**，没有任何测试问"域外能不能读进来"。

### 验法建议

- **首选：Kani（rust 专属，pstack 选型先例"逐输入类→代码验证器"）**——对 `py_float_repr` 做**全域**性质证明：*"对任意 f64 输入，本函数要么产出与 Python `repr` 逐字相同的串，要么产出一个**可被边界层降级处理**的标记（而不是整个文档失败）"*。Kani 的无符号/浮点支持足以覆盖这一域。
- **更轻：性质测试**——用 Python `repr` 当 oracle，在**含域外值的样本**上对表 Rust 与 Python 的输出（先定"报错"还是"降级"的立法口径，再对表）。
- **Lean 不适用**（这是代码行为，不是数学定理）。

---

## 四、十击的横向读法

| 类别 | 击 | 共同根因 |
|---|---|---|
| **假绿（fail-open）** | R-01、R-09 | 验收闸判的是"有没有一条过"或"跳过不算"，不是"全部过且一条不少" |
| **并发/交错** | R-02、R-06 | 读-改-写分离；锁只护了最后一段写 |
| **口径漂移** | R-03、R-04、R-05、R-08 | 同一个概念有多套算法/文案，各算各的，没有对表 |
| **副作用** | R-07 | 验收命令的纯度没有进入封口 schema |
| **逐输入** | R-10 | 跨语言复刻域的选择是硬错误而非降级 |

**五条红线的投影**：这一批击全部落在 `AGENTS.md` 五条红线的第 1 条（"公式是唯一说了算的东西；一切门禁 fail-closed"）和第 4 条（"每法有消费者、每检查有反例（闸可杀，不自证）"）上。**R-05、R-08、R-10 还额外踩了"现有检查把错误行为钉成正确"这条**——它们比没检查更危险。

## 五、本批没做的（留白，别越界）

- 没有跑任何一次 lean／TLC／Kani（宿主闸挡解释器，且本批是方案批）。本件所有"实测"结论均来自**静态读码**与**已有测试夹具的代码**，未编造任何工具输出。
- 没有改 `runtime/` 或 `rust/` 一行代码（方案批，引擎零改动）。
- 没有核 `runtime/agents/plan.toml` 里 `recreate_loop.accept_retry_max` 的**实际现值**（只读了 `engine.py:3239-3247` 的读取口径）——R-01 的默认路是否已触发，取决于盘上计划档的现值，**待主编排终端实跑确认**（见 `VERDICT.md` 偏差节）。
- 没有统计 `accept_cmds` 在真实工单里出现**多于一条**的频率——这决定 R-01/R-09 的现实暴露面，**待主编排终端实跑**。
