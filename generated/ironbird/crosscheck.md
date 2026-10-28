<!-- source: py@edf2c0e368731662 · rust@9d2c667b26c7f3d8 · py-ledger@ee63ffca63719b0d · rust-ledger@ee63ffca63719b0d -->
# 真机对表报告（Rust 核心 v0 × 铁鸟 Python；生成物，勿手改）

一句话结论：4 任务、56 事件，逐事件对表偏差 0 条、门面红 0 条，整本字节对照逐字节一致——真机过铁鸟验收单（RUL rust-core-v0：同一夹具、同一装配册，双源账本逐事件哈希一致）。

## 一、对表口径

- 双源：铁鸟 Python（py/ironbird/，实测侧参考实现）× 真机 Rust（rust/sihankor-core/，运行时内核 v0）。
- 同一组源：铭牌／装配册／夹具复用法源侧同一份数据件（Rust 零私设规则）；batch 事件源指纹含 devices.py／gateway.py／evidence.py（法源侧参考实现件——双源同一组，RUL rust-core-v0 §四、preflight-screws §四）。
- 逐事件四查：事件数／类型序列／每事件 payload（含每步 in_hash／out_hash 与验收判定）／prev·hash 链（双源各自链验＋逐位相等）；外加整本字节对照。

## 二、逐任务对照（每步进出口哈希双源对照）

### T1 clock_age_check · clock

| 步 | 设备 | in py/rust | out py/rust | 判 |
|---|---|---|---|---|
| 0 | clock_pair | 44136fa3/44136fa3 | 765cef30/765cef30 | 同 |
| 1 | diff_time | 8eade40a/8eade40a | 23ed5751/23ed5751 | 同 |
| 2 | threshold_gate | acf4c352/acf4c352 | 33e006d2/33e006d2 | 同 |

- 验收：门 age_below_threshold｜verdict pass/pass｜passed 是/是

### T2 find_card_hits · card-a

| 步 | 设备 | in py/rust | out py/rust | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | 1fa7bfe3/1fa7bfe3 | 同 |
| 1 | read_bytes | b04a2ce6/b04a2ce6 | b98f3aee/b98f3aee | 同 |
| 2 | normalize_text | 4154f9de/4154f9de | 86eb18ff/86eb18ff | 同 |
| 3 | search_keyword | 1884f7c7/1884f7c7 | 755b3869/755b3869 | 同 |

- 验收：门 hits_carry_file_and_pos｜verdict pass/pass｜passed 是/是

### T3 find_card_hits · card-b

| 步 | 设备 | in py/rust | out py/rust | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | 31d3b026/31d3b026 | 同 |
| 1 | read_bytes | 2dfab5f4/2dfab5f4 | c73c4a03/c73c4a03 | 同 |
| 2 | normalize_text | d8139f60/d8139f60 | 16e782c5/16e782c5 | 同 |
| 3 | search_keyword | 8355049c/8355049c | 56c180a2/56c180a2 | 同 |

- 验收：门 hits_carry_file_and_pos｜verdict pass/pass｜passed 是/是

### T4 find_card_hits · card-c

| 步 | 设备 | in py/rust | out py/rust | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | b451e70b/b451e70b | 同 |
| 1 | read_bytes | 0407847b/0407847b | 4f96f16f/4f96f16f | 同 |
| 2 | normalize_text | 65e0937b/65e0937b | 62489c68/62489c68 | 同 |
| 3 | search_keyword | 3e62bb36/3e62bb36 | 25832ebc/25832ebc | 同 |

- 验收：门 hits_carry_file_and_pos｜verdict pass/pass｜passed 是/是

## 三、偏差清单与门面红（零偏差显式写零，不编造）

- 对表偏差 0 条——逐事件（类型序列／payload／prev／hash／链）全对上；零偏差如实写零。
- 门面红 0 条（构建／跑批／双跑确定性／新鲜度全绿）。

## 四、双源哈希

- py@`edf2c0e368731662`（铁鸟源指纹＝batch 事件同一组：铭牌／计划／设备／网关／夹具）
- rust@`9d2c667b26c7f3d8`（Rust crate 源哈希：Cargo.toml／Cargo.lock／src／tests 按路径序逐件）
- py-ledger@`ee63ffca63719b0d`｜rust-ledger@`ee63ffca63719b0d`（双源账本头；双源各自链验绿）
- 构建面：cargo build --release 绿（产物 target/ 不入仓）；双跑确定性：两跑字节同。

## 五、限度

- 对表靶＝铁鸟（PoC 级地面联试，Python 法源侧参考实现），不是真世界。
- 身份派生与公式解析不在 Rust 内核（D7：暂留 Python 法源侧，候 v1）——ROADMAP 阶段四验收行「身份」项候 v1 补。
- 预测侧（plans 的 predict 口径）与偏差四分类住 Python 法源侧；Rust 只跑实测侧。
- 环境与口径全录：core/law/rulings/rust-core-v0.md；本批三螺丝（不确定度传播＋证据族执法面）见 core/law/rulings/preflight-screws.md。

