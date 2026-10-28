<!-- source: ironbird-acceptance@41078d7cbfd15009 · rust-ledger@21a51df9f30235cf -->
# 真机 PCM 跑批报告（Rust 核心 v0；生成物，勿手改）

一句话结论：4 任务、15 台次设备调用、事件 56 条，账链自验绿；对表结论（与铁鸟 Python 账本逐事件对表）见 generated/ironbird/crosscheck.md。

## 批源指纹（铁鸟验收单同一组源——双源共用，RUL rust-core-v0 §四）

- 铭牌 device-plates.toml：`62be1d4961076c5b`（RUL iron-bird-laws）
- 计划 py/ironbird/plans.toml：`55edcbd5da8a89f7`（ONT-10 三件齐）
- 设备 py/ironbird/devices.py：`3fcbf6805cc8bd40`｜网关 py/ironbird/gateway.py：`96888b2308ff5fa1`（法源侧参考实现——本内核对其行为逐字节复刻）
- 证据件 py/ironbird/evidence.py：`bc1ca6f7a2ee9ec6`（independent_verifier，RUL preflight-screws）
- 夹具：card-a@`f97e09dc`、card-b@`cbb133ef`、card-c@`123c7952`、clock@`aaa7ab51`
- Rust 账本 generated/ironbird/rust-ledger.ndjson：head `21a51df9f30235cf`（事件 56 条，哈希链复刻 tide_poc 机制）

## 一、逐任务执行（设备序列／每步进出口哈希／验收判定）

### T1 clock_age_check · clock

- 步骤序列：clock_pair→diff_time→threshold_gate（3 台设备）

| 步 | 设备 | in_hash | out_hash |
|---|---|---|---|
| 0 | clock_pair | 44136fa3 | 765cef30 |
| 1 | diff_time | 8eade40a | 23ed5751 |
| 2 | threshold_gate | acf4c352 | 33e006d2 |

- 息消：息 4／消 4
- 验收：门 age_below_threshold｜verdict pass｜passed=是（ONT-23＋EVI-04：门判过且独立证据判过才过；不确定度随流受 ONT-24 执法）

### T2 find_card_hits · card-a

- 步骤序列：open_file→read_bytes→normalize_text→search_keyword（4 台设备）

| 步 | 设备 | in_hash | out_hash |
|---|---|---|---|
| 0 | open_file | 44136fa3 | 1fa7bfe3 |
| 1 | read_bytes | b04a2ce6 | b98f3aee |
| 2 | normalize_text | 4154f9de | 86eb18ff |
| 3 | search_keyword | 1884f7c7 | 755b3869 |

- 息消：息 4／消 4
- 验收：门 hits_carry_file_and_pos｜verdict pass｜passed=是（ONT-23＋EVI-04：门判过且独立证据判过才过；不确定度随流受 ONT-24 执法）

### T3 find_card_hits · card-b

- 步骤序列：open_file→read_bytes→normalize_text→search_keyword（4 台设备）

| 步 | 设备 | in_hash | out_hash |
|---|---|---|---|
| 0 | open_file | 44136fa3 | 31d3b026 |
| 1 | read_bytes | 2dfab5f4 | c73c4a03 |
| 2 | normalize_text | d8139f60 | 16e782c5 |
| 3 | search_keyword | 8355049c | 56c180a2 |

- 息消：息 4／消 4
- 验收：门 hits_carry_file_and_pos｜verdict pass｜passed=是（ONT-23＋EVI-04：门判过且独立证据判过才过；不确定度随流受 ONT-24 执法）

### T4 find_card_hits · card-c

- 步骤序列：open_file→read_bytes→normalize_text→search_keyword（4 台设备）

| 步 | 设备 | in_hash | out_hash |
|---|---|---|---|
| 0 | open_file | 44136fa3 | b451e70b |
| 1 | read_bytes | 0407847b | 4f96f16f |
| 2 | normalize_text | 65e0937b | 62489c68 |
| 3 | search_keyword | 3e62bb36 | 25832ebc |

- 息消：息 4／消 4
- 验收：门 hits_carry_file_and_pos｜verdict pass｜passed=是（ONT-23＋EVI-04：门判过且独立证据判过才过；不确定度随流受 ONT-24 执法）

## 二、限度（RUL rust-core-v0 §五）

- 对表靶＝铁鸟（Python 法源侧参考实现），不是真世界；效应件读夹具记录，非真 IO（同 RUL iron-bird-env §五）。
- 身份派生与公式解析不在本内核（D7：暂留 Python 法源侧，候 v1）。
- 预测侧（plans 的 predict 口径）与偏差对照住 Python 法源侧；本侧只跑实测侧。
- Rust 实现自身指纹（crate 源哈希）住 generated/ironbird/crosscheck.md 的 rust@。

