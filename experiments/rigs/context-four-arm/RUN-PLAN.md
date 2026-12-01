# RUN-PLAN：上下文四臂实验真模型发车计划（rev2，2026-12-02）

> 判据件：同目录 `PREREG.md`（§八修订记录，用户授权原文「同意，你来安排，子代理或者mcode cli以及siinfer」）。
> 执行器：同目录 `run_real.py`（OpenAI 兼容 `/chat/completions`，只依赖 Python 3.9+ 标准库）。
> 任务册：同目录 `TASKS.jsonl`（40 题：calib 20／holdout 20，`TASKS.sha256` 两行 PIN 已冻结）。
> **本件只列发车与守护；判据（margin／停手／不补跑）以 PREREG 为准，本件不另立口径。**

## 一、发车前置（全部绿才准开跑）

```bash
cd <rig 目录>    # 即 TASKS.sha256 所在目录（sync 见 §四）

# 1) PIN 自检（两行哈希都对上才算绿）
python3 - <<'EOF'
import hashlib, pathlib
for line in pathlib.Path('TASKS.sha256').read_text().splitlines():
    d, _, name = line.strip().partition('  ')
    ok = hashlib.sha256(pathlib.Path(name.strip()).read_bytes()).hexdigest() == d
    print(name.strip(), 'OK' if ok else 'MISMATCH'); assert ok
EOF

# 2) 零网络自检（PIN＋装配＋D 跑前标定＋判卷五夹具），两端口各一遍：
python3 run_real.py --port qwen      --base-url http://siinfer-si:8220/v1 --model qwen27b-v21-mm --split calib    --out /tmp/c4-dryrun.jsonl --dry-run
python3 run_real.py --port deepseek  --base-url <本机 DeepSeek 根地址>     --model <本机模型名>     --split calib    --out /tmp/c4-dryrun.jsonl --dry-run
# 读数 ok=true 才继续（d_overflow_all 必须 true——D 跑前标定红即不开跑，PREREG §五-3）
```

另有三道硬闸在执行器启动时自动核：PIN 漂移即拒跑；`--api-key-env` 给了而环境变量缺失即拒跑；
输出件已存在即拒覆盖（不补跑）。

## 二、两端口精确命令

### 端口 1：Qwen（siinfer 本地 vLLM，服务 `qwen27b-v21-mm`，端口 8220）

```bash
# 阶段一：calib 烟雾（4 臂 × 20 题 = 80 格）
python3 run_real.py --port qwen \
  --base-url http://siinfer-si:8220/v1 \
  --model qwen27b-v21-mm \
  --split calib --arms A,B,C,D \
  --out /srv/siagent/context-four-arm/calib-qwen.jsonl \
  --workers 2 --cell-timeout 900

# 阶段二：holdout 正批（80 格；须待 margin 冻结后开跑，见 §三）
python3 run_real.py --port qwen \
  --base-url http://siinfer-si:8220/v1 \
  --model qwen27b-v21-mm \
  --split holdout --arms A,B,C,D \
  --out /srv/siagent/context-four-arm/holdout-qwen.jsonl \
  --workers 2 --cell-timeout 900
```

说明：`--port qwen` 自动在请求体附 `chat_template_kwargs.enable_thinking=false`；
siinfer 本地 vLLM 通常免鉴权，故不传 `--api-key-env`；若服务加了鉴权，
加 `--api-key-env SIINFER_API_KEY`（值从环境变量读，不进码、不进日志）。

### 端口 2：DeepSeek（本机）

```bash
# 阶段一：calib 烟雾（80 格）
python3 run_real.py --port deepseek \
  --base-url http://127.0.0.1:<本机端口>/v1 \
  --model <本机 DeepSeek 模型名> \
  --split calib --arms A,B,C,D \
  --out /srv/siagent/context-four-arm/calib-deepseek.jsonl \
  --workers 2 --cell-timeout 900

# 阶段二：holdout 正批（80 格）
python3 run_real.py --port deepseek \
  --base-url http://127.0.0.1:<本机端口>/v1 \
  --model <本机 DeepSeek 模型名> \
  --split holdout --arms A,B,C,D \
  --out /srv/siagent/context-four-arm/holdout-deepseek.jsonl \
  --workers 2 --cell-timeout 900
```

说明：`--port deepseek` 只取 `choices[0].message.content`、不附 Qwen 开关。
本机 DeepSeek 的服务根与模型名以实际接线为准（执行器不私设默认值，必填）；
若走 opencode 本地代理，`--base-url` 填该代理的 OpenAI 兼容根。
执行器**不自动重试、不补跑**：单格超时（>900s）记 `timeout` 落行即过，环境错单列不计质量失败。

## 三、两阶段与预算（PREREG §四：总 320 格 × 900s ＝ 288000s，两阶段都计入）

| 阶段 | 格数 | 预算上限 | 产物 |
|---|---|---|---|
| calib 烟雾（2 端口） | 4 臂×20 题×2 端口＝**160 格** | 144000 s | `/srv/siagent/context-four-arm/calib-{qwen,deepseek}.jsonl` |
| margin 冻结 | — | — | `/srv/siagent/context-four-arm/SMOKE.json`＋`PROVENANCE.json` 回填（见下） |
| holdout 正批（2 端口） | 4 臂×20 题×2 端口＝**160 格** | 144000 s | `/srv/siagent/context-four-arm/holdout-{qwen,deepseek}.jsonl` |

**margin 冻结流程（calib 两端口都收工后才做）**：

```bash
# 1) 按端口分别现算 2×臂间SE（msw=0 ⇒ margin=0 明示接受，margin_source 必填）
python3 - <<'EOF'
import json, sys
sys.path.insert(0, '.')
import metrics as mx
margins, readings = {}, {}
for port in ("qwen", "deepseek"):
    rows = [r for r in mx.load_runs(f"/srv/siagent/context-four-arm/calib-{port}.jsonl")
            if r.get("error_class", "ok") == "ok"]
    by_arm = {}
    for r in rows:
        by_arm.setdefault(r["arm"], []).append(r["quality_pass"])
    readings[port] = by_arm
    margins[port] = mx.noninferiority_margin(by_arm)
smoke = {"margin_source": "smoke:SMOKE.json@calib-两端口", "margins_by_port": margins,
         "readings_by_port": readings}
open("/srv/siagent/context-four-arm/SMOKE.json", "w").write(json.dumps(smoke, ensure_ascii=False, indent=2))
EOF
# 2) 回填 PROVENANCE（margins_by_port＋smoke_sha256）→ 重出 TASKS.sha256 第二行；
#    第一行（TASKS.jsonl 哈希）必须逐字不变；覆盖前把旧 PIN 复制为 TASKS.sha256.rev1-archive 留档。
#    holdout 半集在此之前不得被任何读数碰过（PREREG §六-2）。
```

## 四、物料落位与同步纪律（节律·七／节律·九）

- 产物目录：**`/srv/siagent/context-four-arm/`**（Linux 侧新物料一律落 /srv，不入家目录）。
  本机执行时同样以该路径为目标（macOS 上可先 `mkdir -p`）。
- 从 rig 往运行机同步按**全量 diff 清单**传（`diff -rq <rig> <目标>` 取全部差异件），
  不按报告清单传；逐件 md5 校验；禁 `2>/dev/null` 吞错。
- rig 必传件：`PREREG.md`、`build_tasks.py`、`metrics.py`、`run_real.py`、
  `TASKS.jsonl`、`TASKS.sha256`、`PROVENANCE.json`、`test_build_tasks.py`、`test_run_real.py`
  （测试与冻结件逐字同源，哈希以 PIN 为准）。

## 五、心跳与收工标记（节律·三件齐）

| 件 | 值 |
|---|---|
| 心跳间隔 | **15 分钟一探** |
| 心跳读数 | `<产物目录>/progress-<port>-<split>.json`——核三件：`pid` 进程活着、`done` 计数在涨、`status`≠`budget_exhausted` |
| 收工标记 | `RUN-DONE-<port>-<split>.txt`（内容首行 `"marker": "C4-RUN-DONE"`），每端口×阶段各一枚，共 4 枚 |
| 守护动作 | 四枚标记齐 ⇒ 触发 margin 冻结流程（§三）或 holdout 汇总；停滞（连续两探 done 不涨）⇒ 排查重启 |

守护骨架（本机 `local_relay` 侧或 siinfer crontab 二选一，15 分钟）：

```bash
# 每 15 分钟：对每个在跑组合探活
for f in /srv/siagent/context-four-arm/progress-*.json; do
  python3 - "$f" <<'EOF'
import json, os, sys
p = json.load(open(sys.argv[1]))
alive = os.path.exists(f"/proc/{p['pid']}") if sys.platform.startswith('linux') else True
print(f"{p['port']}/{p['split']}: done={p['done']}/{p['total']} alive={alive} status={p['status']}")
EOF
done
# 收工探测：ls /srv/siagent/context-four-arm/RUN-DONE-*.txt | wc -l   （=2 进 margin 冻结；=4 进汇总）
```

## 六、收卷汇总（每端口一份，判优每端口独立＋cross_port）

```bash
python3 metrics.py --runs /srv/siagent/context-four-arm/calib-qwen.jsonl \
  --smoke /srv/siagent/context-four-arm/SMOKE.json \
  --out /srv/siagent/context-four-arm/SUMMARY-calib-qwen.json
# holdout 同形；两端口全齐后合并读数交主编排（不判优选——判优只按 metrics 输出的
# per-port 裁决与 cross_port 方向，PREREG §二）。
```

读卷纪律（PREREG §五）：首批先按 `error_class` 分类，环境类错误占比不为零即停批排查；
单格超时/总预算用尽/留痕缺失/端口分歧照 PREREG 停手，不补跑。

## 七、未决项（发车前须人/编排拍板）

1. 本机 DeepSeek 端口与模型名（§二占位符）——D 席接线确认后回填。
2. PREREG 人签（当前「待签」）；主编排复核 PIN 具名。
3. holdout 封存具名（calib 读数不得碰 holdout，`holdout_ids_sha256` 对上）。
