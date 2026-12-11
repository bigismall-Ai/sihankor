# 成绩账运行时指纹 runbook（SIH_MODEL_RUNTIME／SIH_MODEL_WEIGHTS_SHA256）

**裁定出处**：2026-12-11 运行时指纹批——warmup20 两处账面缺陷（5 行
`engine_deploy=null`＝补跑驱动漏注 env；`model_root_fingerprint=null`＝权重根
没挂进成绩面）。成绩数据集答不出「哪个运行时＋哪份权重产生的这个数」＝不可
追溯。落账面：`core/evaluation/bank/bank.toml [run].scorecard_fields` 末尾两列
`model_runtime`／`model_weights_sha256`（既有 29 列一字不动，29＋2＝31）；
读法面：`engine/runtime/bench/runner.py`（`SIH_MODEL_RUNTIME_OVERRIDE`（人工
钉死）＞ `SIH_MODEL_RUNTIME`（跑批驱动注入）；`SIH_MODEL_WEIGHTS_SHA256` 各读
各的；空串／未设＝null 缺值桶，**不回退席卡、不抄旧值、不编造**）。

## 权威值口径（谁说了算）

`model_runtime` 的权威值＝**siinfer 侧 `runtime_fingerprint.sh` 每批现算的
输出字符串**（`/srv/siagent/runtime_fingerprint.sh`，从 `/props` 的
`build_info`、启动日志 `n_ctx_slot`、进程 cmdline 的 `-lzm`/`-ot` 实参、权重
文件 sha256 机械拼出）。**不许手写字符串、不许跨批缓存**——换权重没换 sha
就是错值入账。

现役实测派生结果（2026-12-11，供对账参考，**不是**可以抄进驱动的常量）：

```
llamacpp-b13146-ade310008+ple-gpu+c262144+np4+q8_0
```

注意 `c262144` 是**每槽** 262,144 × 4 槽（总窗 1,048,576）；早期手工示例
`llamacpp-1.1.1-dev+13146+ple-gpu+c1048576+np4+q8_0` 的写法（总窗数进 `c` 段、
版本段带 `1.1.1-dev`）**不是权威格式**，别照抄。

## 跑批驱动顶层注入（抄进驱动，不改本仓；每批开跑现算）

```sh
# ① 派生：指纹＝脚本输出，派生失败即停（不许拿旧值或手写串顶上）
SIH_MODEL_RUNTIME="$(ssh siinfer-si /srv/siagent/runtime_fingerprint.sh)" \
  || { echo "PRECHECK FAIL: 指纹派生失败" >&2; exit 1; }
export SIH_MODEL_RUNTIME
# ② 权重根 sha256（换权重必换值；现役＝GGUF Qwen4-35B-A3B Q4_K_M）
export SIH_MODEL_WEIGHTS_SHA256="064e8f1ca0dd253ca8e6ee0120824aec43c005163654e69f7f770bf640197dea"
# ③ 预检三行：缺注入即停；override 在场只警告不拦（人工钉死是合法操作，但要看得见）
[ -n "$SIH_MODEL_RUNTIME" ]        || { echo "PRECHECK FAIL: SIH_MODEL_RUNTIME 未注" >&2; exit 1; }
[ -n "$SIH_MODEL_WEIGHTS_SHA256" ] || { echo "PRECHECK FAIL: SIH_MODEL_WEIGHTS_SHA256 未注" >&2; exit 1; }
[ -z "$SIH_MODEL_RUNTIME_OVERRIDE" ] || echo "WARN: override 在场，将盖过派生值" >&2
```

预检三行的语义：前两行是**闸**（缺注入＝这批注定落 null 行，直接停，不许
带病开跑）；第三行是**灯**（`SIH_MODEL_RUNTIME_OVERRIDE` 在场时 runner 会
拿它盖过派生值——人工钉死合法，但派生值被盖这件事必须当场喊出来，不许
静默）。落账面缺值不拦（null 桶如实记），读侧由
`missing_model_runtime_rows` 计数把漏注的债点出（`sih bench scorecard`／
`bench report` 同键带出）。

## 运行时身份与 --fit 的坑

同一份权重＋不同运行时＝**不同模型身份**：时间线按
`engine_version × model_runtime × 日期` 切组，两批运行时不同不得并成一格比
（`providers.toml [provider.local-qwen]` note 同口径）。

**已实证的坑（2026-12-11 np4 档实测）**：MTP＋`-np 4` 时 llama.cpp 的
`--fit` 会**静默把槽砍 4 倍**。任何时候不信 `--fit` 自己的数——**以启动日志
的 `n_ctx_slot`（`log_forensics.py` 取证）＋显存峰值为准**。指纹里的
`c262144`/`np4` 必须与实际槽数一致：若发现指纹与启动日志
`n_ctx_slot`/`n_slots` 不符，**以启动日志为准、把指纹当异常处理**（这正是
「不静默」——先修派生再开跑，不许带错指纹入账）。

## 换账根口径（append-only 不动；如实不算 bug、换账根不换史）

闭集扩列（29→31）→ 生产册 `bank_sha256` 复合指纹变 → 旧账的行会被供应链
判据判「题库变了」＝**明确 invalid、不出有效分**。这是判据按法条如实工作，
**不算 bug**；处置＝换新 `SIH_BENCH_ROOT` 开新账，旧账 append-only 原样保史。
法源：`core/law/judge-supply-chain.toml`（`bank_mismatch = "invalid"`）、
`core/law/rulings/bench-law.md` §五（bank 身份＝bank.toml＋全部题目册复合
sha256；bank 变化＝行明确 invalid，scorecard 闸红不出有效分，不静默）。
