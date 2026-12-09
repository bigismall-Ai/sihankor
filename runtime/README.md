# sih 运行时 · 多代理改代码（MVP）

**一句话：三个 AI 在一份真 git 克隆里干活——写手提补丁、落盘员打进会话分支、
独立验收员跑测试；提交进历史前必须你签字，签的是「那一版树」，签完能回滚。**

对外接口冻结版见 [`API.md`](API.md)。

---

## 30 秒演示

```bash
cd runtime

# 0. 造一个自建靶场 git 仓（三次提交，HEAD 是红的）
python3 bin/make-playground

# 1. 下命令：修掉 add 的回归
python3 bin/sih run --task "修复 add 函数"
#    → 写手提补丁 → 打进会话分支 → 独立验收 → 停在「待你签字提交」

# 2. 看它想提交什么（diff + 测试证据 + 树哈希）
python3 bin/sih forms

# 3. 你签字，它提交到会话分支 sih/<会话号>
python3 bin/sih approve ap:xxxxxxxxxxxx --by 你的名字 --reason "只改一行"

# 4. 事后检查
python3 bin/sih status --session <会话号>
python3 bin/sih replay <会话号> --check     # 链、物件、字节三重体检
python3 bin/sih rollback <会话号>           # 回滚到会话起点（原仓始终没被碰）
python3 bin/sih view <会话号>               # 时间线
```

跑测试（20 例；经跑测器，单件一进程。裸起 `cd runtime && python3 -m unittest …`
按设计不再支持——测试件的根与导入环境由跑测器给，测试件自己不找根，R143.3）：

```bash
# 从仓根跑（清单经 --gen-manifest 现算；或自写 sihankor-test-manifest@1 清单件）
python3 py/runtime_tests.py --gen-manifest
python3 py/runtime_tests.py --run-manifest generated/test-manifest.json
# 只跑一件：写一份只含该件的清单（files[] 给仓根相对位），再 --run-manifest
```

---

## 它到底做了什么

| 角色 | 谁 | 能干什么 | 不能干什么 |
|---|---|---|---|
| 写手 | `writer` | 读文件、搜词、看 git、提补丁 | 不许落盘、不许提交 |
| 落盘员 | `applier` | 打进当前分支、算树哈希、提交、回滚 | 没有审批不许提交 |
| 验收员 | `verifier` | 跑测试、出「过/不过」 | 不许改文件、不许给自己打分 |
| 门卫 | `gateway.py` | 所有工具/模型调用从这里过 | 越权、超预算、没签字一律拦 |
| 账本 | `ledger.py` | 每步一条，哈希链串起来 | 改一个字节就对不上 |

git 流程（`fix_bug` 计划）：

```
investigate（写手）→ apply（打进会话分支，自动）
→ verify（独立验收）→ commit（写历史，必须人签；绑树哈希）
```

- **只在会话克隆里动**：`Engine.create` 把源仓 `git clone` 到 `.sessions/<id>/work`，
  再开一条 `sih/<id>` 分支；原仓的 HEAD 和分支永远不变。
- **`push` 根本没登记**：铭牌册里没有这个工具，调它直接 `AGT-02` 拒。
- **提交绑树**：审批哈希含 `git write-tree` 的树哈希；批完又改一个字节，
  就会重新要签，旧签字不作废也不顶用。
- **验收不过不许提交**：门或证据不是 `pass`，任务直接失败，HEAD 停在起点。
- **回滚**：`git reset --hard <会话起点>` + `git clean -fd`，账本里留一条
  `session.rolled_back`。

深层规矩（法源：`core/mathematical-model/agent-runtime.toml`——runtime 读法、不带法；本目录不再存法）：AGT-01～14（AGT-09 撤，与 EVI-02 重复），覆盖章程、工具在册、
每步入账、预算、轮数、委派不扩权、取消传播、验证独立、副作用人签、提交绑树、不推远程，
外加 AGT-13 上下文只记引用、AGT-14 花费按上下文复算（RUL context-ledger）。

上下文接法（`ctx@1`，`--ctx` 显式开；C3 实验臂用它，历史臂原样）：每轮模型调用前先落 `context.assembled`（只存版本、引用与逐节账），
正文进物件库；装配判据住 `core/law/context-kinds.toml`（法源侧），运行时只求值。
每轮输入 token 记在 `model.requested.input_tokens`，输出记在
`model.responded.output_tokens`，花费两段相加；`sih replay --check` 复核五道：
配对、引用可取、种类在册、丢弃留痕、花费不越预算。

`schema` 闸（批 1a，SYNTHESIS2）：**不认识即红**。账本无 `session.opened`、或
`ctx_schema` 缺失／不是字符串／不在已知闭集（今天只有 `ctx@1`）→ 复核报问题，不豁免
（`None`／`""`／`0`／`False` 一律按不认识判）；扩 schema
必须同笔提交带上它的校验器。唯一的放行口是**显式旧账白名单**：环境变量
`SIH_CTX_LEGACY_WHITELIST` 指向仓内（`sihankor/` 下、不含软链）的一份 TOML，条目形
`[[legacy]] session="s…" ledger_sha256="<整本账字节的 sha256>" why="…" signed_by="…"`，
须 id 与内容哈希双双对上、`why` 非空；变量不设或文件不在场＝名单空＝不放行。
**每个会话都进本复核**——旧臂（从未开 ctx 的会话）缺 `ctx_schema` 即红，只能走白名单；
命中时向 `generated/ctx-legacy-whitelist.log` 追加一条留痕（时间用账本头代替，不写系统钟）。

---

## 治理开关（批 23 起：免签不再住在一个臂名里）

| 开关 | 语义 |
|---|---|
| （缺省） | 生产：提交**恒须人签**（`require_approval=True`，没有命令行钥匙能关掉） |
| `--allow-self-verify` | 允许同一个人既写又验（独立开关、入账；计划用 `--plan fix_bug_self`） |
| `--mode control --control-id <id>` | 对照臂：`id` 必须在**跑前入 git** 的 `agents/control-sessions.txt` 里；命中走 `exec@ctl` 纪元，照记「未签」；未命中＝与生产完全一样 |

历史 `--arm B/C/D` 已从命令行删除；`arm` 只作为旧账字段保留（读账仍认，放行不再看它）。
裸臂 A（无网关、无账本、无独立验收）不在本运行时里跑，
由 `experiments/exp-runtime-ab/run_arm.py` 直接调模型和工具。

## 执行面审计（批 23）

```bash
python3 bin/sih audit --sessions .sessions --retro        # 文本：三数并列＋八出口
python3 bin/sih audit --sessions .sessions --json         # 报告 JSON（键闭集）
```

报告**必须**同时打 `exec@0`（旧账，冻结清单）与 `exec@2:<铭牌表哈希>`（本批）两行；
`covered_packet`／`decided_all`／`gap_auto`／`open_ask` 缺一行即报告无效，禁止合并成
一个「总合规率」。空分母只报 `n/a`。挂起会话判 `INCOMPLETE`，不许 PASS。

## 工单面（AGT-17~20，RUNTIME_API 2 增量）

判据住 `core/law/workorder-policy.toml`（包线快照字段闭集五格／来源标记三值／
事件词表三型／verdict 三值）——runtime 只求值，不带法。三道执法：

- **开工须认准**（AGT-17）：`create(workorder=<dict 或 JSON 件>)` 开仓前验字段闭集
  ＋`sealed_hash` 重算＋来源假设认准（意图事件账 `core/law/intent-events.ndjson`
  该假设 state=C，账不在场＝未认准）；不带工单的旧 str 任务只认
  `SIH_WO_LEGACY_WHITELIST` 白名单（照 `SIH_CTX_LEGACY_WHITELIST` 同款结构，
  条目 `task_sha16`＋`why`＋`signed_by`；变量不设＝名单空＝一律拒）。
- **封口即冻结**（AGT-18）：每批（`advance`）开始网关重算工单哈希对封口哈希，
  对不上→`workorder.voided`＋任务失败。
- **验收即心跳／失败留证**（AGT-19／20）：`task_done` 全过先跑包线内验收命令落
  `batch.judged`（exit 0=pass／非 0=fail／跑不了=unknown），pass 才 completed；
  fail／unknown 的命令全文＋输出进物件库，账上只存 `evidence_ref`。

工单出生在 `py/chat_entry.py`（plan.confirmed 后封包线快照，政策件读不了即不封）；
负例五型见 `tests/test_workorder.py`。

---

## 目录

```
runtime/
  bin/sih                 命令行入口
  bin/make-playground     造自建靶场 git 仓
  sihruntime/
    canon.py              规范 JSON + sha16（与 py/tide_poc.py 同口径）
    ledger.py             只追加哈希链账本
    artifacts.py          内容寻址物件库（账本只存引用）
    context.py            上下文装配适配器（调法源侧装配器；账本只记 ctx_version／ctx_ref）
    devices.py            工具实现 + 铭牌（文件/测试/git；push 故意不登记）
    policy.py             代理工牌与小队计划（数据件，加载即验）
    providers.py          模型端口：剧本演员 + OpenAI 兼容适配器
    gateway.py            唯一副作用点（执法面）
    engine.py             事件溯源调度器（账本是唯一事实源）
    cli.py                run/forms/approve/status/replay/rollback/view
  agents/
    agents.toml           工牌（writer / writer_self / applier / verifier）
    plan.toml             小队计划（fix_bug / fix_bug_self）
  （法源在仓根 core/mathematical-model/agent-runtime.toml——runtime 读法、不带法）
  tests/test_mvp.py       正例 5 + 负例 11 + 端口/守卫 4
  API.md                  对外接口冻结版
  .sessions/              运行时数据（gitignore）
  .playground/            自建靶场（gitignore，可重建）
```

---

## 接真模型

把 `agents/agents.toml` 里的 `provider` 改成 `openai-compatible`，`model` 填模型名，
再给环境变量（DeepSeek／vLLM／OpenAI 都通）：

```bash
# OpenCode Go 订阅端点（默认；本批只许 DeepSeek V4.1 Flash）
export SIH_BASE_URL="https://opencode.ai/inference/go/openai/v1"
export SIH_API_KEY="oc_sk_..."
# 或 OpenCode Console 按量付费端点：
# export SIH_BASE_URL="https://opencode.ai/inference/openai/v1"
# 或任何 OpenAI 兼容端点：
# export SIH_BASE_URL="https://api.deepseek.com/v1"
# export SIH_API_KEY="sk-..."
# 写手和验收员用不同模型（不同供应商）——D 臂才叫真独立；本批预算只许 DeepSeek，
# 所以这一维暂缓（见 PREREG §二）。
python3 bin/sih --agents agents/agents.go.toml run --task "修复 add 函数"
```

> OpenCode 的两种常见拒绝：`402 Insufficient account funds`＝账户余额不足（Console
> 按量付费端点）；`403 FreeTierError`＝免费模型只能在 OpenCode 客户端里用。
> **Go 订阅必须走 `/inference/go/openai/v1`**，走普通 `/inference/openai/v1`
> 会按 Console 余额计费并可能 402。

适配器只做最小映射（工具调用 → `tool` 动作，文本 → `final`），已用假 transport
自测过；真模型联调尚未做。

---

## 限度（实话）

- **单机、单会话、串行**：没有并发、取消、子代理委派（AGT-05/08 只立条款）。
- **剧本演员**：默认写手/验收员是确定性脚本，演示机制不演示智能。
- **审批是记名，不是密码学签名**：不可抵赖性本批不承诺。
- **回滚是硬回滚**：会丢掉会话分支上未提交的改动（补丁物件仍在账本物件库里）。
- **账本无时间戳**（为了确定性）；真实耗时需另记旁路日志。
- **只改克隆**：不推远程、不碰原仓；接真仓的「推送/开 PR」不在本批。

---

## 下一步

1. 真模型联调（两个不同供应商），跑 `experiments/exp-runtime-ab/` 的对照实验。
2. 并发与取消（AGT-05/08 转执法）。
3. 与仓里既有门禁的关系：运行时只跑廉价不变量，法源仓的 17 道门照旧。
