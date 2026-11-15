<!-- source: ironbird@1675636dc89fa7dc · ledger@e304ebf85dad7fe1 -->
# 铁鸟 PCM 偏差对照报告（生成物，勿手改）

一句话结论：4 任务、15 台次设备调用，偏差 0（序列 0／哈希 0／闭合 0／验收 0）——本批零偏差，如实写零。

## 批源指纹（源哈希）

- 铭牌 device-plates.toml：`70d33968dcb1dda5`（七件＋独立复算件，RUL iron-bird-laws／preflight-screws）
- 计划 py/ironbird/plans.toml：`55edcbd5da8a89f7`（两件组件，ONT-10 三件齐）
- 设备 py/ironbird/devices.py：`3fcbf6805cc8bd40`｜网关 py/ironbird/gateway.py：`39d33823ccc9c06d`
- 证据件 py/ironbird/evidence.py：`bc1ca6f7a2ee9ec6`（independent_verifier，RUL preflight-screws）
- 夹具：card-a@`f97e09dc`、card-b@`cbb133ef`、card-c@`123c7952`、clock@`aaa7ab51`
- 铁鸟账本 generated/ironbird/ledger.ndjson：head `e304ebf85dad7fe1`（事件 56 条，哈希链复用 tide_poc 机制）

## 一、逐任务对照（步骤序列／每步哈希／息消配对／验收判定）

### T1 clock_age_check · clock

- 步骤序列：期望 clock_pair→diff_time→threshold_gate｜实测 一致（3 台设备）

| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |
|---|---|---|---|---|
| 0 | clock_pair | 44136fa3/44136fa3 | 765cef30/765cef30 | 同 |
| 1 | diff_time | 8eade40a/8eade40a | 23ed5751/23ed5751 | 同 |
| 2 | threshold_gate | acf4c352/acf4c352 | 33e006d2/33e006d2 | 同 |

- 息消配对：息 4／消 4——逐边闭合、consumed 对上、accept 全真
- 证据：`ev:199044b7…`｜判定 pass｜producer independent_verifier（EVI-03：账面只存 id 与判定，不存正文；独立复算自夹具期望面，不调组件）
- 验收：门 age_below_threshold｜期望 pass｜实测 pass｜证据判 pass｜passed=是（ONT-23＋EVI-04：门判过且证据判过才过）；clock_pair 双源不确定度随值入账（本地 ±0.05、原子 ±0.001，记录不重算）并沿 diff_time→threshold_gate 保守包络传播（本地包络 0.05 一路随流，ONT-24 执法）

### T2 find_card_hits · card-a

- 步骤序列：期望 open_file→read_bytes→normalize_text→search_keyword｜实测 一致（4 台设备）

| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | 1fa7bfe3/1fa7bfe3 | 同 |
| 1 | read_bytes | b04a2ce6/b04a2ce6 | b98f3aee/b98f3aee | 同 |
| 2 | normalize_text | 4154f9de/4154f9de | 86eb18ff/86eb18ff | 同 |
| 3 | search_keyword | 1884f7c7/1884f7c7 | 755b3869/755b3869 | 同 |

- 息消配对：息 4／消 4——逐边闭合、consumed 对上、accept 全真
- 证据：`ev:71305844…`｜判定 pass｜producer independent_verifier（EVI-03：账面只存 id 与判定，不存正文；独立复算自夹具期望面，不调组件）
- 验收：门 hits_carry_file_and_pos｜期望 pass｜实测 pass｜证据判 pass｜passed=是（ONT-23＋EVI-04：门判过且证据判过才过）

### T3 find_card_hits · card-b

- 步骤序列：期望 open_file→read_bytes→normalize_text→search_keyword｜实测 一致（4 台设备）

| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | 31d3b026/31d3b026 | 同 |
| 1 | read_bytes | 2dfab5f4/2dfab5f4 | c73c4a03/c73c4a03 | 同 |
| 2 | normalize_text | d8139f60/d8139f60 | 16e782c5/16e782c5 | 同 |
| 3 | search_keyword | 8355049c/8355049c | 56c180a2/56c180a2 | 同 |

- 息消配对：息 4／消 4——逐边闭合、consumed 对上、accept 全真
- 证据：`ev:b98fc646…`｜判定 pass｜producer independent_verifier（EVI-03：账面只存 id 与判定，不存正文；独立复算自夹具期望面，不调组件）
- 验收：门 hits_carry_file_and_pos｜期望 pass｜实测 pass｜证据判 pass｜passed=是（ONT-23＋EVI-04：门判过且证据判过才过）

### T4 find_card_hits · card-c

- 步骤序列：期望 open_file→read_bytes→normalize_text→search_keyword｜实测 一致（4 台设备）

| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |
|---|---|---|---|---|
| 0 | open_file | 44136fa3/44136fa3 | b451e70b/b451e70b | 同 |
| 1 | read_bytes | 0407847b/0407847b | 4f96f16f/4f96f16f | 同 |
| 2 | normalize_text | 65e0937b/65e0937b | 62489c68/62489c68 | 同 |
| 3 | search_keyword | 3e62bb36/3e62bb36 | 25832ebc/25832ebc | 同 |

- 息消配对：息 4／消 4——逐边闭合、consumed 对上、accept 全真
- 证据：`ev:e98d6e03…`｜判定 pass｜producer independent_verifier（EVI-03：账面只存 id 与判定，不存正文；独立复算自夹具期望面，不调组件）
- 验收：门 hits_carry_file_and_pos｜期望 pass｜实测 pass｜证据判 pass｜passed=是（ONT-23＋EVI-04：门判过且证据判过才过）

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
- [PASS] clock_pair·不确定度随值入 unc 槽（双源各带，ONT-24）
- [PASS] diff_time·纯减法：|a−b|，交换律成立，自身差为零
- [PASS] diff_time·不确定度传播（ONT-24）：出口包络＝进口包络 max(0.05, 0.001)＝0.05，不缩小
- [PASS] threshold_gate·纯比较：小于过、等于不过、大于不过（age<阈值严格）
- [PASS] threshold_gate·判值口径同证据三值常量（EVI-01：只出三值之一）
- [PASS] threshold_gate·判定随流携带不确定度（ONT-24）：出口包络＝被测值包络 0.05，参数零不确定度
- [PASS] 纯件同输入两跑输出逐字同（THM-04 最小口径，pure 定义候办）

## 四、网关拒接自证（闸可杀：每道执法给反例）

- [PASS] 闸可杀·边类型不合拒接（ONT-04）
- [PASS] 闸可杀·口名不对铭牌拒接（ONT-01）
- [PASS] 闸可杀·计划排不在册设备拒接（ONT-15）
- [PASS] 闸可杀·参数空拒接（ONT-16）
- [PASS] 闸可杀·缺验收门拒接（ONT-17）
- [PASS] 闸可杀·fail 判值不得过（ONT-23 真跑；证据判过也救不回）
- [PASS] 闸可杀·不确定度缩小拒记（ONT-24 真跑：diff_time 吞 0.05 进口包络）
- [PASS] 闸可杀·组件自证拒（EVI-02 真跑：producer＝担断言者）
- [PASS] 闸可杀·账本篡改由链验检出
- [PASS] 闸可杀·只篡 t 也由链验检出（R-08 五本对齐）
- [PASS] 闸可杀·执行必入账（ONT-22：血缘现算对表）
- [PASS] 闸可杀·证据指空即红（EVI-03 引用完整性：gate 证据 id 对回账上证据事件）
- [PASS] 证据三值闭集（EVI-01：独立复算只出 pass/fail/unknown）
- [PASS] 独立复算件铭牌在场三格齐（NPL-01，RUL preflight-screws）

## 五、证据节（EVI 执法面：独立复算×验收吃证据，RUL preflight-screws §二）

- T1 clock_age_check：`ev:199044b744f9ecad`｜判定 pass｜producer independent_verifier｜门吃证据：verdict pass ∧ 证据 pass → passed=是
- T2 find_card_hits：`ev:71305844ace7754f`｜判定 pass｜producer independent_verifier｜门吃证据：verdict pass ∧ 证据 pass → passed=是
- T3 find_card_hits：`ev:b98fc646becdcf49`｜判定 pass｜producer independent_verifier｜门吃证据：verdict pass ∧ 证据 pass → passed=是
- T4 find_card_hits：`ev:e98d6e03cb6559a2`｜判定 pass｜producer independent_verifier｜门吃证据：verdict pass ∧ 证据 pass → passed=是
- 负例双证见 §四：组件自证（producer＝担断言者）拒（EVI-02）；gate 证据指空即红（EVI-03）。

## 六、回炉记录（append-only：generated/ironbird/rework-log.ndjson）

### 第 1 轮（实现漂移型）

1. **注入**：{"device": "search_keyword", "variant": "dev_search_keyword_drift", "型": "实现漂移型", "漂移点": "扫描上界少一（off-by-one）——夹具 card-c 把关键词压在正文最末一位（位 14），该写法漂移件抓不到"}
2. **抓到**：{"attest_red": ["search_keyword·完整性：命中数＝count（全部字面出现）"], "by_kind": {"哈希": 1, "序列": 0, "闭合": 0, "验收": 0}, "deviations": 1, "逐条": [{"kind": "哈希", "note": "期望 2 命中（位 [0, 14]），实测 1 命中（位 [0]）", "task": "T4", "where": "步3·search_keyword·out_hash"}]}
3. **归因**：{"定性": "设备实现与铭牌 spec 不符（铭牌 spec：机械字面匹配＝全部字面出现；漂移件漏末位命中）", "涉法源": "core/law/device-plates.toml 的 search_keyword 行（RUL iron-bird-laws §三）——法源与夹具无涉", "证据": ["T4·步3·search_keyword·out_hash（期望 2 命中（位 [0, 14]），实测 1 命中（位 [0]））"]}
4. **处置**：{"回炉通道": "实现漂移走「修设备」正门；法源错才走誊写→公式→潮汐改法通道（本轮不涉）", "处置": "修设备实现——恢复铭牌 spec 的全区间左到右不重叠扫描（devices.dev_search_keyword）", "零改动面": "法源（公理/公式/铭牌）、组件装配册、夹具一律零改动"}
5. **复验**：{"attest_red": [], "by_kind": {"哈希": 0, "序列": 0, "闭合": 0, "验收": 0}, "deviations": 0, "ledger_head": "2c6d05ebe85ede4e", "selfcheck_red": []}

### 第 2 轮（实现漂移型）

1. **注入**：{"device": "search_keyword", "variant": "dev_search_keyword_drift", "型": "实现漂移型", "漂移点": "扫描上界少一（off-by-one）——夹具 card-c 把关键词压在正文最末一位（位 14），该写法漂移件抓不到"}
2. **抓到**：{"attest_red": ["search_keyword·完整性：命中数＝count（全部字面出现）"], "by_kind": {"哈希": 1, "序列": 0, "闭合": 0, "验收": 0}, "deviations": 1, "逐条": [{"kind": "哈希", "note": "期望 2 命中（位 [0, 14]），实测 1 命中（位 [0]）", "task": "T4", "where": "步3·search_keyword·out_hash"}]}
3. **归因**：{"定性": "设备实现与铭牌 spec 不符（铭牌 spec：机械字面匹配＝全部字面出现；漂移件漏末位命中）", "涉法源": "core/law/device-plates.toml 的 search_keyword 行（RUL iron-bird-laws §三）——法源与夹具无涉", "证据": ["T4·步3·search_keyword·out_hash（期望 2 命中（位 [0, 14]），实测 1 命中（位 [0]））"]}
4. **处置**：{"回炉通道": "实现漂移走「修设备」正门；法源错才走誊写→公式→潮汐改法通道（本轮不涉）", "处置": "修设备实现——恢复铭牌 spec 的全区间左到右不重叠扫描（devices.dev_search_keyword）", "零改动面": "法源（公理/公式/铭牌）、组件装配册、夹具一律零改动"}
5. **复验**：{"attest_red": [], "by_kind": {"哈希": 0, "序列": 0, "闭合": 0, "验收": 0}, "deviations": 0, "ledger_head": "0926f25a789a0778", "selfcheck_red": []}

## 七、限度（如实报，不夸口）

- 铁鸟是 PoC 级模拟：地面联试不接真活；效应件读夹具非真 IO（open_file／read_bytes 读夹具数据件，payload 即字节源）；clock_pair 读夹具双源，非真钟。
- 不确定度随值传播并受 ONT-24 保守下界执法（出口包络 ≥ 进口包络）；传播公式未立——设备侧取进口包络＝满足律的最小选择，候真实不确定度数据再修法（RUL preflight-screws §一，修订 RUL iron-bird-env §五对应条目）。
- 预测侧的纯件定值来自夹具记录（造夹具时机械算出并独立核验），预测侧不跑设备代码。
- 独立复算件只验「期望面满足门判据」，不重跑组件；组件本值的对表仍靠 §一 哈希对照（证据的独立性边界见 RUL preflight-screws §二）。
- pure(x) 正式定义候办（THM-04 传播律先行；自证以「纯件两跑同输出」最小口径执行）。
- 环境与口径全录：core/law/rulings/iron-bird-env.md；本批三螺丝：core/law/rulings/preflight-screws.md。

