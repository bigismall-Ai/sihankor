<!-- source: py@8858b1a145d8ff2a · rust@121f990f80e3c329 · py-ledger@2c6d05ebe85ede4e · rust-ledger@2c6d05ebe85ede4e -->
# 真机对表报告（Rust 核心 v0 × 铁鸟 Python；生成物，勿手改）

一句话结论：4 任务、52 事件，逐事件对表偏差 0 条、门面红 0 条，整本字节对照逐字节一致——真机过铁鸟验收单（RUL rust-core-v0：同一夹具、同一装配册，双源账本逐事件哈希一致）。

## 一、对表口径

- 双源：铁鸟 Python（py/ironbird/，实测侧参考实现）× 真机 Rust（rust/sihankor-core/，运行时内核 v0）。
- 同一组源：铭牌／装配册／夹具复用法源侧同一份数据件（Rust 零私设规则）；batch 事件源指纹含 devices.py／gateway.py（法源侧参考实现件——双源同一组，裁定 §四）。
- 逐事件四查：事件数／类型序列／每事件 payload（含每步 in_hash／out_hash 与验收判定）／prev·hash 链（双源各自链验＋逐位相等）；外加整本字节对照。

## 二、逐任务对照（每步进出口哈希双源对照）

### T1 clock_age_check · clock

| 步 | 设备 | in py/rust | out py/rust | 判 |
|---|---|---|---|---|
| 0 | clock_pair | 44136fa3/44136fa3 | d2dfa691/d2dfa691 | 同 |
| 1 | diff_time | 9c33eab5/9c33eab5 | 1bb592b8/1bb592b8 | 同 |
| 2 | threshold_gate | d9e0e413/d9e0e413 | 02a2fe6f/02a2fe6f | 同 |

- 验收：门 age_below_threshold｜verdict pass/pass｜passed 是/是

### T2 find_card_hits · card-a

| 步 | 设备 | in py/rust | out py/rust | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | bcfe6bbc/bcfe6bbc | 同 |
| 1 | read_bytes | 1e1e0461/1e1e0461 | d459a9cb/d459a9cb | 同 |
| 2 | normalize_text | baa6bdcc/baa6bdcc | 69310a86/69310a86 | 同 |
| 3 | search_keyword | 5ea0fc1d/5ea0fc1d | 466ddada/466ddada | 同 |

- 验收：门 hits_carry_file_and_pos｜verdict pass/pass｜passed 是/是

### T3 find_card_hits · card-b

| 步 | 设备 | in py/rust | out py/rust | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | 1b055669/1b055669 | 同 |
| 1 | read_bytes | 6154181b/6154181b | c5d4c2d6/c5d4c2d6 | 同 |
| 2 | normalize_text | 4a27652f/4a27652f | c3ea1bce/c3ea1bce | 同 |
| 3 | search_keyword | 71d21930/71d21930 | dc32b895/dc32b895 | 同 |

- 验收：门 hits_carry_file_and_pos｜verdict pass/pass｜passed 是/是

### T4 find_card_hits · card-c

| 步 | 设备 | in py/rust | out py/rust | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | a0429a7e/a0429a7e | 同 |
| 1 | read_bytes | 4f733162/4f733162 | 1e254f34/1e254f34 | 同 |
| 2 | normalize_text | 353c508a/353c508a | 65360232/65360232 | 同 |
| 3 | search_keyword | 86db605a/86db605a | 3987c0ed/3987c0ed | 同 |

- 验收：门 hits_carry_file_and_pos｜verdict pass/pass｜passed 是/是

## 三、偏差清单与门面红（零偏差显式写零，不编造）

- 对表偏差 0 条——逐事件（类型序列／payload／prev／hash／链）全对上；零偏差如实写零。
- 门面红 0 条（构建／跑批／双跑确定性／新鲜度全绿）。

## 四、双源哈希

- py@`8858b1a145d8ff2a`（铁鸟源指纹＝batch 事件同一组：铭牌／计划／设备／网关／夹具）
- rust@`121f990f80e3c329`（Rust crate 源哈希：Cargo.toml／Cargo.lock／src／tests 按路径序逐件）
- py-ledger@`2c6d05ebe85ede4e`｜rust-ledger@`2c6d05ebe85ede4e`（双源账本头；双源各自链验绿）
- 构建面：cargo build --release 绿（产物 target/ 不入仓）；双跑确定性：两跑字节同。

## 五、限度

- 对表靶＝铁鸟（PoC 级地面联试，Python 法源侧参考实现），不是真世界。
- 身份派生与公式解析不在 Rust 内核（D7：暂留 Python 法源侧，候 v1）——ROADMAP 阶段四验收行「身份」项候 v1 补。
- 预测侧（plans 的 predict 口径）与偏差四分类住 Python 法源侧；Rust 只跑实测侧。
- 环境与口径全录：core/law/rulings/rust-core-v0.md。

