# RUN-PLAN：上下文四臂实验真模型发车计划（rev2，2026-12-02）

> 判据件：同目录 `PREREG.md`（§八修订记录，用户授权原文「同意，你来安排，子代理或者mcode cli以及siinfer」）。
> 执行器：同目录 `run_real.py`（OpenAI 兼容 `/chat/completions`，只依赖 Python 标准库）。
> 任务册：同目录 `TASKS.jsonl`（40 题：calib 20／holdout 20，`TASKS.sha256` 两行 PIN 已冻结）。
> **本件只列发车与守护；判据（margin／停手／不补跑）以 PREREG 为准。**

## 一、发车前硬闸

1. PIN 自检：`TASKS.jsonl` 与 `PROVENANCE.json` 两行哈希都必须对上。
2. 两端口各跑一次 `--dry-run`：`ok=true`、`d_overflow_all=true`、判卷五夹具全绿。
3. holdout 在 calib 收卷前不得被任何真实读数碰过；以 `PROVENANCE.holdout_ids_sha256` 复算。
4. 输出件不存在；存在即拒覆盖，不补跑。
5. Qwen 服务名必须是 `qwen3.8-27b`（旧名 `qwen27b-v21-mm` 已作废）。

```bash
cd <rig 目录>
python3 run_real.py --port qwen --base-url http://127.0.0.1:8220/v1 \
  --model qwen3.8-27b --split calib --out /srv/siagent/context-four-arm/dry-qwen.jsonl --dry-run
python3 run_real.py --port deepseek --base-url https://amr-link.open-design.ai/v1 \
  --model deepseek-v4.1-flash-eco --split calib \
  --out /Users/moc/workspaces/SiAgent/experiments/rigs/context-four-arm-runs/dry-deepseek.jsonl --dry-run
```

## 二、两端口与产物落位

### 端口 1：Qwen（siinfer 本地 vLLM）

- 端点：`http://127.0.0.1:8220/v1`
- 模型：`qwen3.8-27b`
- 执行位：siinfer-si `/srv/siagent/context-four-arm/rig/`
- 并发：2（不另起 vLLM）
- 输出封顶：`max_tokens=256`、`temperature=0`、`enable_thinking=false`

```bash
python3 run_real.py --port qwen --base-url http://127.0.0.1:8220/v1 \
  --model qwen3.8-27b --split calib --arms A,B,C,D \
  --out /srv/siagent/context-four-arm/calib-qwen.jsonl \
  --workers 2 --cell-timeout 900
# margin 冻结后才开 holdout
python3 run_real.py --port qwen --base-url http://127.0.0.1:8220/v1 \
  --model qwen3.8-27b --split holdout --arms A,B,C,D \
  --out /srv/siagent/context-four-arm/holdout-qwen.jsonl \
  --workers 2 --cell-timeout 900
```

### 端口 2：MiniMax M3.1-Flash（本机直连，5h 窗恢复后）

- 端点：`https://api.minimax.cn/v1`
- 模型：`MiniMax-M3.1-Flash`
- 密钥：只从环境变量 `MINIMAX_API_KEY` 读，不进命令行、不进日志。
- 执行位：本机持久目录 `experiments/rigs/context-four-arm-runs/`；收卷后同步到 siinfer。
- 并发：2；429/5xx 不重试，落环境错后停批排查。
- 输出封顶：`max_tokens=8192`、`temperature=0`（M3.1 思考 token 可占 3000+，4096 余量不足）。
- DeepSeek eco 两次发车分别因 2048 正文耗尽、传输错停止，现场已归档，不计入质量读数。

```bash
export MINIMAX_API_KEY=$(python3 -c 'import tomllib;print(tomllib.load(open(".sih/keys.toml","rb"))["minimax"]["api_key"])')
python3 run_real.py --port minimax --base-url https://api.minimax.cn/v1 \
  --model MiniMax-M3.1-Flash --api-key-env MINIMAX_API_KEY \
  --split calib --arms A,B,C,D \
  --out /Users/moc/workspaces/SiAgent/experiments/rigs/context-four-arm-runs/calib-minimax.jsonl \
  --workers 2 --cell-timeout 900
# margin 冻结后才开 holdout
python3 run_real.py --port minimax --base-url https://api.minimax.cn/v1 \
  --model MiniMax-M3.1-Flash --api-key-env MINIMAX_API_KEY \
  --split holdout --arms A,B,C,D \
  --out /Users/moc/workspaces/SiAgent/experiments/rigs/context-four-arm-runs/holdout-minimax.jsonl \
  --workers 2 --cell-timeout 900
```

## 三、两阶段与预算

| 阶段 | 格数 | 预算上限 | 产物 |
|---|---|---|---|
| calib 烟雾（2 端口） | 4 臂×20 题×2 端口＝160 格 | 144000 s | `calib-{qwen,minimax}.jsonl` |
| margin 冻结 | — | — | `SMOKE.json`＋`PROVENANCE.json` 回填 |
| holdout 正批（2 端口） | 160 格 | 144000 s | `holdout-{qwen,minimax}.jsonl` |

两阶段合计 320 格、288000 秒（80 小时）；单格 900 秒。主编排每 15 分钟把四份 `progress-*.json` 的 `wall_clock_s_sum` 相加，超过 288000 即停，不补跑。

### margin 冻结

calib 两端口收工后：

1. 每端口仅取 `error_class=ok` 的行，按臂收集 `quality_pass`。
2. `metrics.noninferiority_margin` 现算 `2×臂间SE`；`msw=0` 时 margin=0 明示接受。
3. 写 `SMOKE.json`（`margin_source`、`margins_by_port`、`readings_by_port`）。
4. 回填 `PROVENANCE.margins_by_port`＋`smoke_sha256`，重出 `TASKS.sha256` 第二行。
5. `TASKS.jsonl` 第一行必须逐字不变；旧 PIN 复制为 `TASKS.sha256.rev2-pre-smoke` 留档。

## 四、同步纪律

- Linux 新物料一律落 `/srv/siagent/context-four-arm/`。
- rig 同步用 `experiments/rigs/sync_context_four_arm.sh`：全量 rsync＋逐件 SHA-256。
- DeepSeek 本机产物收卷后 rsync 到 `/srv/siagent/context-four-arm/`，再逐件校验。
- 不覆盖生产 bank；本实验不写 `runtime/bench/`。

## 五、心跳与收工标记

| 件 | 值 |
|---|---|
| 心跳间隔 | 15 分钟 |
| 心跳读数 | `progress-<port>-<split>.json`：pid 活着、done 在涨、status 非 budget_exhausted |
| 收工标记 | `RUN-DONE-<port>-<split>.txt`，共 4 枚 |
| 守护动作 | calib 两枚齐→冻结 margin；四枚齐→汇总；连续两探 done 不涨→排查 |

本机守护脚本：`experiments/rigs/context_four_arm_watch.sh`。siinfer 侧由主编排每 15 分钟远端探活并落日志。

## 六、收卷汇总

```bash
python3 metrics.py --runs <calib-qwen.jsonl> --smoke <SMOKE.json> --out <SUMMARY-calib-qwen.json>
python3 metrics.py --runs <calib-deepseek.jsonl> --smoke <SMOKE.json> --out <SUMMARY-calib-deepseek.json>
# holdout 同形；两端口方向由 metrics.cross_port 机械输出：同向才成立，异向记不稳。
```

首批先按 `error_class` 分类；环境类错误占比不为零即停批排查，不得把环境错当质量失败。
