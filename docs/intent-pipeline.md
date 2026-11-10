# 意图管线（intent pipeline）：一句话 → 一棵任务树

- 位置：`runtime/sihruntime/intentpipe/`
- 版本：`sih-intent-local@1`（M1 闭环／M2 折叠／M3 指标／M4 独立交付验证）
- 一句话：把「一句话需求」拆成一棵可执行的树；拆解判据全在本仓，模型只当被问的人。

## 一、它是什么

同一句需求，人看是目标，机器要的是「先干什么、后干什么、每块怎么验收」。本管线
把这句话拆成**两层任务树**：

```
root（这件事一句话）
├── n1（一块可单独验收的活）
├── n2
└── n3
```

每一步都是**出卡 → 填卡 → 收表**：

| 步 | 人话 | 代码 |
|---|---|---|
| 出卡 | 按固定模板问一个只问一件事的问题 | `cards.py`（root／child 两种卡） |
| 填卡 | 模型回一个严格 JSON；截断就再问一次 | `fill.py`（`max_tokens` 默认 8192） |
| 收表三闸 | 格式／覆盖／矛盾，任一不过就打回重问（≤2 次） | `validate.py` |
| 挂枝 | 子卡必须挂在根声明的承接面（`face`）上，同面不重复 | `attach.py` |
| 折叠 | 同面并、近面并、空卡删、层折叠兜底 | `fold.py`（四段律 P1–P4） |
| 收口 | 契约校验＋读数（节点/边/分支/粒度/耗时/token） | `contract.py`／`readings.py`／`metrics.py` |

输出固定七字段：

```json
{"ok": true, "mode": "decompose", "tree": {...}, "readings": {...},
 "rejected": [], "errors": [], "pipeline_sha": "…"}
```

`pipeline_sha` 是**判据指纹**：模板、要点、三闸规则、挂枝规则、填卡参数、折叠策略
任改一处就换指纹。账上看到它，就知道这一单跑的是哪套判据。

## 二、怎么跑

### 1. 直接跑管线（本仓原生，无子进程）

```bash
cd runtime
env PYTHONPATH=. python3 - <<'PY'
from sihruntime.intentpipe import pipeline, fill
from sihruntime.providers import OpenAICompatible

provider = OpenAICompatible(
    base_url="https://api.minimax.cn/v1",
    api_key="<从环境变量读，不要写进文件>",
    model="MiniMax-M3.1-Flash",
)
out = pipeline.decompose("修一个登录超时的回退路径",
                         fill=fill.from_provider(provider))
print(out["ok"], out["readings"]["nodes"], out["readings"]["tokens"])
PY
```

### 2. 走编排层（`intent_pre` 计划）

```bash
cd runtime
env PYTHONPATH=. \
  SIH_PLAN=intent_pre \
  SIH_PROVIDER=minimax \
  SIH_MODEL=MiniMax-M3.1-Flash \
  SIH_REASONING_EFFORT=low \
  MINIMAX_API_KEY=... \
  python3 -m sihruntime.cli run --task "修一个登录超时的回退路径"
```

`intent_pre` 的第一步 `intent_decompose` 是**零模型工具步**：它只递设备，不调聊天模型；
真正的模型调用发生在意图管线内部（填卡）。树随后被压成 `intent-tree` 小节
（`compress.py`，≤600 token）装进写手上下文。

> 编排层开工有工单／旧任务白名单闸（AGT-17）。只想验证意图一步时，用临时计划
> 只挂 `intent_decompose`，别按生产计划整跑。

### 3. 环境变量

| 变量 | 作用 | 缺省 |
|---|---|---|
| `SIH_BASE_URL` | 本地直跑端口地址（OpenAI 兼容 `/v1`） | 空＝未配置，失败关闭 |
| `SIH_API_KEY` | 钥匙（只从环境读，不落盘） | 空 |
| `SIH_MODEL` | 模型名 | 端口自带 |
| `SIH_PROVIDER` | 编排层供应商名录名（`minimax`／`opencode-go`／`local-qwen`） | 工牌自带 |
| `SIH_REASONING_EFFORT` | 思考档位 `low/medium/high`；空＝请求体不出现该键 | 空 |
| `SIH_INTENTPIPE_CMD` | **兼容／回退面**：显式给出才走外部子进程适配器 | 空＝走本地管线 |
| `SIH_INTENTPIPE_TIMEOUT` | 外部适配器超时（秒） | 60 |

## 三、边界（明确不做什么）

1. **不接判官 ONNX**：本管线只做「拆解」，不做「判卷」。判官（本地小模型）是另一条
   线；接的时候按法提案的域界办——判官只判卡片类，通用意图走云。当前仓内没有
   ONNX 运行时依赖，也没有判官端口。
2. **不读预研目录**：`intentpipe/**` 不许出现 `sia-harness/`、`experiments/` 或
   `/Users/`。唯一例外是 `assets/ASSETS-PROVENANCE.md`（出处文本，记录源件路径）。
3. **默认零子进程**：`adapter.py` 是全包唯一 `subprocess` 点，只有显式设
   `SIH_INTENTPIPE_CMD` 才走；默认链路不 import 它（M4 测试钉死）。
4. **不写盘、不记账**：填卡不读钥匙、不写文件；树进会话物件库、token 进账由编排层
   （`engine._intent_receipt`）做。
5. **不做通用意图**：输入是「一句话需求」，不是开放域问答／创作。域校验
   （`contract.SUPPORTED_DOMAINS`）不在名单即 `domain_violation`。

## 四、数据（银标快照从哪来）

`runtime/sihruntime/intentpipe/assets/`

| 项 | 值 |
|---|---|
| 银标案 | `silver/K-102.json`、`K-120.json`、`K-207.json`、`K-208.json`、`K-346.json`、`K-368.json`（6 案，2195 字节） |
| 源件 | `experiments/plan-2026-11/exec/qat06/judge/SILVER-TREES-20.json`（sha256 `597542d2…d2b88`，8119 字节） |
| 取件口径 | 源件中该案对象体的**原始字节**（不改键序/空白/数组序），逐案 sha 记在 `assets/ASSETS-PROVENANCE.md` |
| 性质 | **银标**（G 席起草，逐案带 `disagreement`），不是金标；读数口径是「与银标一致」 |
| 用途 | `metrics.edge_f1` 的对照面；`readings.assemble(silver=…)` 回填 `silver_id` 与 `edge_f1` |

银标只读：`metrics.silver_tree()` 在内存里把 `groups/points` 展成 `Tree`，不写回资产。
扩样时按同一口径补搬，并更新 PROVENANCE 的行号与 sha。

## 五、失败语义（fail-closed）

失败一律 `ok=false`＋闭集 `reason`，**不交空树、不交半棵树**：

| reason | 什么时候 |
|---|---|
| `bad_input` | 形不对：空文本、未知键、类型不对 |
| `over_budget` | 正文超字数、节点数超上限、成本触顶 |
| `domain_violation` | `options.domain` 不在准许名单 |
| `upstream_unavailable` | 端口没配／三次不过闸／端口回的不是文本 |
| `structure_invalid` | 树不合契约（悬空边、环、多根、孤岛） |

重试规则：

- 填卡截断（`stop_reason=max_tokens/length`）→ 同一张卡再问一次；第二次仍截断，
  如实标 `truncated=true`，由收表闸判拒。
- 收表三闸不过 → 只重问被拒的卡，最多 2 次；用尽仍不过 → 整单 `ok=false`。
- 端口未配（没有 `SIH_BASE_URL` 且没注入 `fill`）→ 当场失败，不静默出空树。

编排层侧：设备成功 → `external.requested`＋`external.called`（token 进同一本花费账）
＋`intent.compiled`；设备失败 → `intent.degraded{reason}`，会话照旧 `task.failed`。

## 六、回退（计划不启用即回旧路）

- **默认不吃新链路**：只有显式选 `intent_pre` 计划才跑意图拆解；`fix_bug_pre` 及旧
  计划一字不动，行为与 M1 前一致。
- **外部上游兼容面**：显式设 `SIH_INTENTPIPE_CMD` 即改走 `adapter.py`（旧子进程协议，
  stdin/stdout 一行 JSON）；不设则永远走本地 `pipeline`，不会「悄悄换路」。
- **判据回退**：`pipeline_sha` 随判据变；账上对不上指纹时，按旧指纹对应的提交查旧
  判据，不改历史账。
- **数据回退**：银标快照是逐字节切片；翻案／扩样只追加新案或按同口径重取，不就地
  改旧资产。

## 七、自验

```bash
cd runtime && env PYTHONPATH=. python3 -m unittest discover -s tests -p 'test_intent*.py'
cd runtime && env PYTHONPATH=. python3 -m unittest discover -s tests
cd .. && env PYTHONPATH=py python3 py/gates.py     # 23/23
```

M4 的独立性硬验收：`runtime/tests/test_intent_m4_independence.py`——护栏拦
`open`／`Path.read_text`／`os.scandir`／`subprocess.*`，在禁域命中即红；静态扫描
`intentpipe/**` 的路径与 `subprocess`（两处例外：PROVENANCE 文本、显式回退适配器）。
