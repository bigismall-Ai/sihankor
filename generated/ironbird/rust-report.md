<!-- source: ironbird-acceptance@8858b1a145d8ff2a · rust-ledger@2c6d05ebe85ede4e -->
# 真机 PCM 跑批报告（Rust 核心 v0；生成物，勿手改）

一句话结论：4 任务、15 台次设备调用、事件 52 条，账链自验绿；对表结论（与铁鸟 Python 账本逐事件对表）见 generated/ironbird/crosscheck.md。

## 批源指纹（铁鸟验收单同一组源——双源共用，RUL rust-core-v0 §四）

- 铭牌 device-plates.toml：`009b266d32b035bf`（RUL iron-bird-laws）
- 计划 py/ironbird/plans.toml：`55edcbd5da8a89f7`（ONT-10 三件齐）
- 设备 py/ironbird/devices.py：`2c88996ae01ae719`｜网关 py/ironbird/gateway.py：`49062515fd5be270`（法源侧参考实现——本内核对其行为逐字节复刻）
- 夹具：card-a@`f97e09dc`、card-b@`cbb133ef`、card-c@`123c7952`、clock@`aaa7ab51`
- Rust 账本 generated/ironbird/rust-ledger.ndjson：head `2c6d05ebe85ede4e`（事件 52 条，哈希链复刻 tide_poc 机制）

## 一、逐任务执行（设备序列／每步进出口哈希／验收判定）

### T1 clock_age_check · clock

- 步骤序列：clock_pair→diff_time→threshold_gate（3 台设备）

| 步 | 设备 | in_hash | out_hash |
|---|---|---|---|
| 0 | clock_pair | 44136fa3 | d2dfa691 |
| 1 | diff_time | 9c33eab5 | 1bb592b8 |
| 2 | threshold_gate | d9e0e413 | 02a2fe6f |

- 息消：息 4／消 4
- 验收：门 age_below_threshold｜verdict pass｜passed=是（ONT-23：验收不过不通过）

### T2 find_card_hits · card-a

- 步骤序列：open_file→read_bytes→normalize_text→search_keyword（4 台设备）

| 步 | 设备 | in_hash | out_hash |
|---|---|---|---|
| 0 | open_file | 44136fa3 | bcfe6bbc |
| 1 | read_bytes | 1e1e0461 | d459a9cb |
| 2 | normalize_text | baa6bdcc | 69310a86 |
| 3 | search_keyword | 5ea0fc1d | 466ddada |

- 息消：息 4／消 4
- 验收：门 hits_carry_file_and_pos｜verdict pass｜passed=是（ONT-23：验收不过不通过）

### T3 find_card_hits · card-b

- 步骤序列：open_file→read_bytes→normalize_text→search_keyword（4 台设备）

| 步 | 设备 | in_hash | out_hash |
|---|---|---|---|
| 0 | open_file | 44136fa3 | 1b055669 |
| 1 | read_bytes | 6154181b | c5d4c2d6 |
| 2 | normalize_text | 4a27652f | c3ea1bce |
| 3 | search_keyword | 71d21930 | dc32b895 |

- 息消：息 4／消 4
- 验收：门 hits_carry_file_and_pos｜verdict pass｜passed=是（ONT-23：验收不过不通过）

### T4 find_card_hits · card-c

- 步骤序列：open_file→read_bytes→normalize_text→search_keyword（4 台设备）

| 步 | 设备 | in_hash | out_hash |
|---|---|---|---|
| 0 | open_file | 44136fa3 | a0429a7e |
| 1 | read_bytes | 4f733162 | 1e254f34 |
| 2 | normalize_text | 353c508a | 65360232 |
| 3 | search_keyword | 86db605a | 3987c0ed |

- 息消：息 4／消 4
- 验收：门 hits_carry_file_and_pos｜verdict pass｜passed=是（ONT-23：验收不过不通过）

## 二、限度（RUL rust-core-v0 §五）

- 对表靶＝铁鸟（Python 法源侧参考实现），不是真世界；效应件读夹具记录，非真 IO（同 RUL iron-bird-env §五）。
- 身份派生与公式解析不在本内核（D7：暂留 Python 法源侧，候 v1）。
- 预测侧（plans 的 predict 口径）与偏差对照住 Python 法源侧；本侧只跑实测侧。
- Rust 实现自身指纹（crate 源哈希）住 generated/ironbird/crosscheck.md 的 rust@。

