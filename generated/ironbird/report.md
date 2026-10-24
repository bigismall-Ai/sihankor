<!-- source: ironbird@8858b1a145d8ff2a · ledger@2c6d05ebe85ede4e -->
# 铁鸟 PCM 偏差对照报告（生成物，勿手改）

一句话结论：4 任务、15 台次设备调用，偏差 0（序列 0／哈希 0／闭合 0／验收 0）——本批零偏差，如实写零。

## 批源指纹（源哈希）

- 铭牌 device-plates.toml：`009b266d32b035bf`（七件，RUL iron-bird-laws）
- 计划 py/ironbird/plans.toml：`55edcbd5da8a89f7`（两件组件，ONT-10 三件齐）
- 设备 py/ironbird/devices.py：`2c88996ae01ae719`｜网关 py/ironbird/gateway.py：`49062515fd5be270`
- 夹具：card-a@`f97e09dc`、card-b@`cbb133ef`、card-c@`123c7952`、clock@`aaa7ab51`
- 铁鸟账本 generated/ironbird/ledger.ndjson：head `2c6d05ebe85ede4e`（事件 52 条，哈希链复用 tide_poc 机制）

## 一、逐任务对照（步骤序列／每步哈希／息消配对／验收判定）

### T1 clock_age_check · clock

- 步骤序列：期望 clock_pair→diff_time→threshold_gate｜实测 一致（3 台设备）

| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |
|---|---|---|---|---|
| 0 | clock_pair | 44136fa3/44136fa3 | d2dfa691/d2dfa691 | 同 |
| 1 | diff_time | 9c33eab5/9c33eab5 | 1bb592b8/1bb592b8 | 同 |
| 2 | threshold_gate | d9e0e413/d9e0e413 | 02a2fe6f/02a2fe6f | 同 |

- 息消配对：息 4／消 4——逐边闭合、consumed 对上、accept 全真
- 验收：门 age_below_threshold｜期望 pass｜实测 pass｜passed=是（ONT-23：验收不过不通过）；clock_pair 原始读数连同不确定度入账（本地 ±0.05、原子 ±0.001，记录不重算）

### T2 find_card_hits · card-a

- 步骤序列：期望 open_file→read_bytes→normalize_text→search_keyword｜实测 一致（4 台设备）

| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | bcfe6bbc/bcfe6bbc | 同 |
| 1 | read_bytes | 1e1e0461/1e1e0461 | d459a9cb/d459a9cb | 同 |
| 2 | normalize_text | baa6bdcc/baa6bdcc | 69310a86/69310a86 | 同 |
| 3 | search_keyword | 5ea0fc1d/5ea0fc1d | 466ddada/466ddada | 同 |

- 息消配对：息 4／消 4——逐边闭合、consumed 对上、accept 全真
- 验收：门 hits_carry_file_and_pos｜期望 pass｜实测 pass｜passed=是（ONT-23：验收不过不通过）

### T3 find_card_hits · card-b

- 步骤序列：期望 open_file→read_bytes→normalize_text→search_keyword｜实测 一致（4 台设备）

| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | 1b055669/1b055669 | 同 |
| 1 | read_bytes | 6154181b/6154181b | c5d4c2d6/c5d4c2d6 | 同 |
| 2 | normalize_text | 4a27652f/4a27652f | c3ea1bce/c3ea1bce | 同 |
| 3 | search_keyword | 71d21930/71d21930 | dc32b895/dc32b895 | 同 |

- 息消配对：息 4／消 4——逐边闭合、consumed 对上、accept 全真
- 验收：门 hits_carry_file_and_pos｜期望 pass｜实测 pass｜passed=是（ONT-23：验收不过不通过）

### T4 find_card_hits · card-c

- 步骤序列：期望 open_file→read_bytes→normalize_text→search_keyword｜实测 一致（4 台设备）

| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | a0429a7e/a0429a7e | 同 |
| 1 | read_bytes | 4f733162/4f733162 | 1e254f34/1e254f34 | 同 |
| 2 | normalize_text | 353c508a/353c508a | 65360232/65360232 | 同 |
| 3 | search_keyword | 86db605a/86db605a | 3987c0ed/3987c0ed | 同 |

- 息消配对：息 4／消 4——逐边闭合、consumed 对上、accept 全真
- 验收：门 hits_carry_file_and_pos｜期望 pass｜实测 pass｜passed=是（ONT-23：验收不过不通过）

## 二、偏差量化与归因

- 总偏差 0：序列 0／哈希 0／闭合 0／验收 0。
- 本批零偏差——预测侧与实测侧逐任务逐位对上；零偏差显式写零，不编造。

## 三、设备自证（七件各证铭牌 spec；登记门与纯性最小面）

- [PASS] 登记门·七件铭牌在场且三格齐（NPL-01）
- [PASS] 登记门·全册同口同规格零重复（NPL-02 判重口径最小执行面）
- [PASS] open_file·在场夹具打开成文件源（path／name 齐）
- [PASS] open_file·不开写（打开前后文件字节不变）
- [PASS] open_file·拿不到文件报错不猜（不存在路径必抛）
- [PASS] read_bytes·逐段读＝整读（不解码不改内容）且重读一致（三卡）
- [PASS] normalize_text·小写化＋去多空白＋幂等 f∘f＝f（ONT-20；三卡对夹具记录）
- [PASS] search_keyword·字面性：逐位切片回验＝关键词
- [PASS] search_keyword·完整性：命中数＝count（全部字面出现）
- [PASS] search_keyword·机械性：升序、不重叠、带文件与位置
- [PASS] clock_pair·记录不重算：读数与夹具记录逐字相等
- [PASS] clock_pair·归一对齐：对齐偏差＝本地−原子
- [PASS] clock_pair·不确定度随值入账（双源各带）
- [PASS] diff_time·纯减法：|a−b|，交换律成立，自身差为零
- [PASS] threshold_gate·纯比较：小于过、等于不过、大于不过（age<阈值严格）
- [PASS] threshold_gate·判值口径同证据三值常量（EVI-01：只出三值之一）
- [PASS] 纯件同输入两跑输出逐字同（THM-04 最小口径，pure 定义候办）

## 四、网关拒接自证（闸可杀：每道执法给反例）

- [PASS] 闸可杀·边类型不合拒接（ONT-04）
- [PASS] 闸可杀·口名不对铭牌拒接（ONT-01）
- [PASS] 闸可杀·计划排不在册设备拒接（ONT-15）
- [PASS] 闸可杀·参数空拒接（ONT-16）
- [PASS] 闸可杀·缺验收门拒接（ONT-17）
- [PASS] 闸可杀·fail 判值不得过（ONT-23 真跑）
- [PASS] 闸可杀·账本篡改由链验检出
- [PASS] 闸可杀·执行必入账（ONT-22：血缘现算对表）

## 五、回炉记录（append-only：generated/ironbird/rework-log.ndjson）

### 第 1 轮（实现漂移型）

1. **注入**：{"device": "search_keyword", "variant": "dev_search_keyword_drift", "型": "实现漂移型", "漂移点": "扫描上界少一（off-by-one）——夹具 card-c 把关键词压在正文最末一位（位 14），该写法漂移件抓不到"}
2. **抓到**：{"attest_red": ["search_keyword·完整性：命中数＝count（全部字面出现）"], "by_kind": {"哈希": 1, "序列": 0, "闭合": 0, "验收": 0}, "deviations": 1, "逐条": [{"kind": "哈希", "note": "期望 2 命中（位 [0, 14]），实测 1 命中（位 [0]）", "task": "T4", "where": "步3·search_keyword·out_hash"}]}
3. **归因**：{"定性": "设备实现与铭牌 spec 不符（铭牌 spec：机械字面匹配＝全部字面出现；漂移件漏末位命中）", "涉法源": "core/law/device-plates.toml 的 search_keyword 行（RUL iron-bird-laws §三）——法源与夹具无涉", "证据": ["T4·步3·search_keyword·out_hash（期望 2 命中（位 [0, 14]），实测 1 命中（位 [0]））"]}
4. **处置**：{"回炉通道": "实现漂移走「修设备」正门；法源错才走誊写→公式→潮汐改法通道（本轮不涉）", "处置": "修设备实现——恢复铭牌 spec 的全区间左到右不重叠扫描（devices.dev_search_keyword）", "零改动面": "法源（公理/公式/铭牌）、组件装配册、夹具一律零改动"}
5. **复验**：{"attest_red": [], "by_kind": {"哈希": 0, "序列": 0, "闭合": 0, "验收": 0}, "deviations": 0, "ledger_head": "2c6d05ebe85ede4e", "selfcheck_red": []}

## 六、限度（如实报，不夸口）

- 铁鸟是 PoC 级模拟：地面联试不接真活；效应件读夹具非真 IO（open_file／read_bytes 读夹具数据件，payload 即字节源）；clock_pair 读夹具双源，非真钟。
- 效应件按记录不重算：原始值连同不确定度入账；不确定度只入账不参与传播。
- 预测侧的纯件定值来自夹具记录（造夹具时机械算出并独立核验），预测侧不跑设备代码。
- pure(x) 正式定义候办（THM-04 传播律先行；自证以「纯件两跑同输出」最小口径执行）。
- 环境与口径全录：core/law/rulings/iron-bird-env.md。

