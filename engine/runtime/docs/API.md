# sih 运行时对外接口（冻结版 v2）

> 状态：**已冻结**。实验侧（`experiments/exp-runtime-ab/`）按本文件写调用；
> 运行时内部（`sihruntime/*` 的私有函数、事件字段）不承诺稳定。
> 改本文件的接口＝升 `sihruntime.RUNTIME_API`，并同步通知实验侧。
> v2（工单批，AGT-17~20）＝增量：`create(workorder=…)`／`sih run --workorder`／
> 工单三事件（§七）；不碰工单的旧调用行为不变（旧 str 任务改走白名单，fail-closed）。

## 一、两种调用方式

| 方式 | 谁用 | 为什么 |
|---|---|---|
| **Python API**（推荐） | 实验驱动器、批处理 | 进程内直调，不解析 shell 输出；能直接拿会话目录、账本、状态 |
| **CLI** | 人、演示、跨进程测试 | `python3 bin/sih ...`；末行固定单行 JSON |

两者走同一套 `Engine`，行为一致。

## 二、Python API（冻结）

```python
from pathlib import Path
from sihruntime.engine import Engine

eng = Engine(
    root,                      # 会话数据目录（.sessions/ 落在它下面）
    agents_path=None,          # 默认 runtime/agents/agents.toml
    plans_path=None,           # 默认 runtime/agents/plan.toml
    demo_src=None,             # 默认 runtime/.playground/repo
    provider_options=None,     # {"openai-compatible": {"base_url":..., "api_key":...}}
)

# 新建会话并自动往前跑，直到：完成 / 等审批 / 失败
sid: str = eng.create(task, source=repo_path)   # 生产：提交恒须人签

st: dict = eng.state(sid)      # 折叠账本得到的当前状态（见下）
eng.approve(sid, approval_id, by, reason)   # 人签；默认签完自动续跑
eng.rollback(sid)              # 回滚到会话起点（git reset --hard base）
result: dict = eng.replay(sid) # {"ok":bool,"events":int,"head":str,"problems":[...]}
rows: list[dict] = eng.sessions()
```

### 治理开关（批 23，E-FINAL V5）

| 开关 | 语义 |
|---|---|
| 缺省 | 生产：`require_approval=True` 恒定；没有命令行开关能关掉 |
| `mode="control", control_id="<id>"` | 对照臂：id 必须命中**跑前入 git** 的 `agents/control-sessions.txt`；命中记 `exec@ctl:<hash>`＋`control_ref`，未命中＝生产 |
| `allow_self_verify=True` | 允许同一个人又写又验（独立开关、入账；计划另用 `plan_id="fix_bug_self"`） |
| `arm="B"|"C"|"D"` | **仅历史字段**：写进 `session.opened` 供旧账比对，不再影响放行或计划选择 |

`"A"`（裸臂）**不经过本运行时**：由实验侧的 `run_arm.py` 直接调 provider + devices，
不写账本、不过网关。这样 A 臂没有“治理层”可依赖，才是真对照。

### 执行面纪元（批 23）

`session.opened.exec_schema = "exec@2:"+sha16(canon({tool:{effect,risk}}))`；改一行
`effect`／`risk` 即换纪元，旧账新账在审计里分表、**禁止相加**。锁表
`agents/plates.lock.json` 只追加、入 git，自证式 `sha16(canon(lock[epoch]))==epoch`。
`tool.invoked` 另带执行时自述 `effect`／`risk`／`plate_sha16` 三键。

### `state()` 返回的稳定字段

```python
{
  "task": str, "plan": str, "arm": "B"|"C"|"D",   # arm 仅历史字段
  "exec_schema": str, "control_ref": str, "allow_self_verify": bool,
  "base_commit": str|None, "branch": str|None,
  "done_steps": [str], "pending": dict|None,
  "proposals": [{"step","path","artifact","old_sha","new_sha","diff_sha"}],
  "evidence": [{"id","claim","verdict","producer","subject","refs"}],
  "gate": {"gate","verdict","evidence"}|None,
  "done": "completed"|"failed"|None,
}
```

账本事件（`ledger.ndjson`）的稳定字段见 `runtime/README.md`；判卷只依赖：
`tool.invoked`、`tool.returned`、`approval.requested`、`approval.granted`、
`approval.auto_granted`、`evidence.produced`、`gate.evaluated`、`task.completed`、
`task.failed`、`session.rolled_back`。
工单会话（RUNTIME_API 2，增量）另有三型：`workorder.sealed`（封口，随身带包线
快照五格与 `sealed_hash`，快照正文另入物件库）、`workorder.voided`（AGT-18 批次
对表不上即作废，append-only 不删账）、`batch.judged`（verdict 三值
pass／fail／unknown；fail／unknown 的命令全文与输出进物件库，账上只存
`evidence_ref` 引用）。判据住 `core/law/workorder-policy.toml`（字段闭集／来源
标记／事件词表／verdict 三值），事件名以政策件为准。

上下文入账（`ctx@1` 会话，`--ctx` 显式开；C3 实验臂用它，旧臂原样，RUL context-ledger）：每轮模型调用前一条 `context.assembled`，
稳定字段 `{actor, turn, step, ctx_version, ctx_ref, kinds_version, estimator, tokens,
budget, sections[], dropped[], stale[]}`；`ctx_ref` 指向物件库正文，账本只存引用。
`model.requested` 带 `ctx_version/ctx_ref/input_tokens/token_source`，
`model.responded` 带 `output_tokens`；`sih replay --check` 复核配对、引用、种类、
丢弃留痕与花费复算。

## 三、CLI（冻结）

```bash
python3 bin/sih run --task "修 bug" [--source <git仓>] [--ctx]
                 [--mode prod|control --control-id <名单内id>] [--allow-self-verify]
python3 bin/sih run --session <id>              # 续跑
python3 bin/sih forms                           # 列待批
python3 bin/sih approve <ap:...> --by 名字 --reason "理由" [--no-run]
python3 bin/sih status --session <id> [--json]  # --json 只出末行 JSON
python3 bin/sih replay <id> [--check]
python3 bin/sih rollback <id>
python3 bin/sih view <id>
python3 bin/sih sessions
python3 bin/sih audit --sessions <目录> [--retro] [--json]
```

末行固定：

```json
{"tool":"sih","status":"ok|awaiting|completed|failed|red|error","detail":{...},"forms_pending":[...]}
```

退出码：`0`＝ok/awaiting/completed；`1`＝red/failed；`2`＝用法错或运行时异常。

## 四、并发与进程模型

- **单会话单写者**：一个会话的账本同一时刻只允许一个进程追加（`fcntl.flock`）。
- **多会话可并行**：不同会话目录互不相干；实验可按 `mode × task × rep` 起多个进程。
- **引擎本身无全局状态**：每次调用都从账本折叠状态，崩溃可续跑。
- **不建议**多进程同时推进同一个会话（要并行请开会话）。

## 五、模型端口

`Provider.complete(request) -> response`：

```python
request = {"agent","charter","task","turn","step","history","tools","estimate_tokens"}
response = {"action":"tool","tool","args","usage":{"tokens":int},"unc":float}
         | {"action":"final","text","verdict":"pass"|"fail"|None,"usage":{...},"unc":float}
```

- `scripted-writer` / `scripted-verifier` / `scripted-self`：确定性、离线，用于管线自测。
- `openai-compatible`：OpenAI 兼容 `/chat/completions`；构造参数 `base_url`、`api_key`、`model`。
  实验侧通过 `provider_options` 或环境变量 `SIH_BASE_URL` / `SIH_API_KEY` 注入。
- 模型回复一律入账（`model.responded.response_hash`）；“重放”读录好的回复，不重新问模型。

## 七、工单面（RUNTIME_API 2，增量——AGT-17~20）

判卷（`experiments/exp-runtime-ab/judge.py`）**只读**：

1. 会话目录 `ledger.ndjson` + `artifacts/`；
2. 会话工作区 `<session>/work` 的 git 状态（`HEAD`、`branch`、`log`、`status`）；
3. 任务自带的隐藏测试与 `check.py`。

判卷**不调用**运行时、不调用模型、不改任何文件（隐藏测试拷到临时目录跑）。

## 七、工单面（RUNTIME_API 2，增量——AGT-17~20）

```python
sid = eng.create("修复 add 函数", source=repo, workorder=wo)   # wo＝dict 或 JSON 件路径
```

```bash
python3 bin/sih run --workorder <工单 JSON 件> [--task "描述"]   # --task 缺省＝工单指纹
```

- 开仓前校验（fail-closed）：包线字段闭集（`workorder-policy.toml` 五格）＋
  `sealed_hash` 重算对上＋来源假设认准（意图事件账 `core/law/intent-events.ndjson`
  里该假设 state=C）；不合即拒，会话目录不落。
- 跑批期（AGT-18）：每批开始重算工单哈希对封口哈希；对不上→`workorder.voided`
  ＋任务失败，不静默继续。
- 收工（AGT-19）：`task_done` 全过不直接收工——引擎逐条跑包线内验收命令落
  `batch.judged`（exit 0＝pass／非 0＝fail／跑不了＝unknown），pass 才
  `task.completed`；fail／unknown 留 AGT-20 失败证据（引用式）。
- **旧 str 任务白名单**：不带工单的 `create(task_str, …)` 只认环境变量
  `SIH_WO_LEGACY_WHITELIST` 指向的仓内 TOML（条目
  `task_sha16`＋`why`＋`signed_by`，照 `SIH_CTX_LEGACY_WHITELIST` 同款结构）；
  变量不设或文件不在＝名单空＝旧任务一律拒。

