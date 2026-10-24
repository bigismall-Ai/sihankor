# 真机 Rust 核心 v0（运行时内核过铁鸟验收单）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、范围（D7 口径）

- Rust v0＝运行时内核：设备（七件照铭牌）＋网关（唯一组合点执法）＋账本哈希链＋PCM 执行，落位 `rust/sihankor-core/`（lib `sihankor_core`＋bin `sihankor-pcm`）。身份派生与公式解析暂留 Python 法源侧（`py/tide_poc.py` 等），候 v1 才议搬家。
- 真机验收＝过铁鸟同一套 PCM 验收单：对同一夹具（`py/ironbird/fixtures/`）、同一装配册（`py/ironbird/plans.toml`）、同一铭牌（`core/law/device-plates.toml`），Rust 产出的事件流与铁鸟 Python 账本逐事件哈希一致——本批达成整本逐字节一致（4 任务、52 事件、偏差 0，`generated/ironbird/crosscheck.md`）。铁鸟保留为地面对照台（第十四道门不动，两道门并存）。
- 零私设规则红线：铭牌、装配册、夹具全部复用法源侧同一份数据文件，Rust 不复制第二份口型或阈值；设备行为全部对得上铁鸟法源编号（ONT-01/02/03/04/08/10/12/15/16/17/20/22/23＋TID-03/04＋EVI-01），与 `py/ironbird/devices.py`／`gateway.py` 同口径。

## 二、防腐层与依赖策略

- 外部 crate 只许出现在 `rust/sihankor-core/src/boundary/`：`crypto.rs` 用 sha2 0.10（sha256 摘要）、`toml_in.rs` 用 toml 0.8（法源侧数据件解析，转成自有 `TVal`）。核心模块（`canon`／`ledger`／`devices`／`gateway`／`pcm`）一律自有类型（`JVal`／`TVal`／`Val`／`VData`／`Event`／`Ledger`），不认识外部 crate。
- 依赖路线走了 crates.io（网络可达，rsproxy 拉包成功），不走零依赖投影退路（退路口径：法源侧生成器投 `contract.tsv`＋Rust 自带 sha256，本批未用、留档备查）。serde 不进直接依赖（canonical JSON 须逐字节复刻 Python 串法，serde_json 的紧凑形不是本口径，故哈希输入面手写）。
- `Cargo.lock` 随仓（构建可复现）；构建产物不入仓（`.gitignore` 加 `rust/**/target/`）。

## 三、哈希复刻口径（对表一致的承重面）

- sha16＝`sha256(utf-8 串).hexdigest()[:16]`（小写十六进制前 16 位），与 `py/tide_poc.py` 同式。
- canonical JSON＝Python `json.dumps(x, ensure_ascii=False, sort_keys=True)` 逐字节复刻：键按码点排序（UTF-8 字节序＝码点序）；分隔符 `", "` 与 `": "`（带空格）；字符串只转义 `"`、`\`、\n、\r、\t、\b、\f 与 <0x20 控制字符（`\u00xx` 小写），非 ASCII 不转义。
- 事件哈希＝`sha16(prev + "|" + type + "|" + canonical_json(payload))`；prev 链自 GENESIS（`"0"×16`）；序列化行＝事件对象的 canonical JSON＋换行（键序 hash／payload／prev／t／type）。
- 浮点＝Python `repr(float)` 口径：最短往返十进制、整值补 `.0`。复刻域＝`1e-4 ≤ |x| < 1e16` 或 0——域外 Python 走指数记法（如 `1e+16`／`1e-05`），本内核不复刻，域外报错不猜（这是已声明的复刻边界，不是数据规则）。`NaN`／`±Infinity` 照 Python json 默认。
- 命中位置按码点计数（Python `str.find` 的索引口径，非字节偏移）；`\s` 归一集＝Python re（str 型）全集，与 Rust std `is_whitespace` 不同（后者不含 U+001C–001F），逐点照 Python 列；base64＝标准带填充。
- 单元测试向量全部由 Python 侧实跑产出（sha16／canon_val／hash_val／hash_inputs／浮点／转义各面逐条对照，出处注明在测试内）；`tests/parity.rs` 对盘上铁鸟账本（`generated/ironbird/ledger.ndjson`）整本逐字节对表——cargo test 全绿即自含一次验收。

## 四、batch 事件源指纹口径

- Rust 账本 batch 事件与铁鸟同一组源指纹（铭牌／计划／设备／网关／夹具），其中 devices／gateway 指 `py/ironbird/devices.py`／`gateway.py`——它们是定义被复刻语义的法源侧参考实现件，双源指纹同一组（这是达成逐字节一致的必要条件，也是诚实口径：batch 声明的是「本批对着哪套验收单跑」，不声明「跑批代码是谁」）。
- Rust 实现自身的指纹住 `generated/ironbird/crosscheck.md` 的 `rust@`（crate 内 .rs/.toml 按路径序逐件哈希再压一条）——实现一变即变，对表报告随之红。

## 五、限度（如实报，不夸口）

- Rust 不解析法源公式、不派生身份（D7：身份派生与公式解析暂留 Python 法源侧，候 v1）——ROADMAP 阶段四验收行的「身份」项候 v1 补。
- 对表靶是铁鸟（PoC 级地面联试），不是真世界；效应件读夹具记录非真 IO、clock_pair 读夹具双源非真钟、不确定度只入账不传播（限度同 RUL iron-bird-env §五）。
- 预测侧（plans 的 predict 口径）与偏差四分类住 Python 法源侧；Rust PCM 只跑实测侧（预测侧本就不跑设备代码，两侧口径见 RUL iron-bird-env §二）。
- 装配册解析是「按法源侧 plans.toml 现形解析」：结构越闭集（缺键报错不猜），Python 面的部分拒接（如缺 slot 的 ONT-01 判）在 Rust 面表现为解析期报错——判罚通道不同、结果同为拒，异形件不进正式批。
- 回炉演练（漂移变体注入）住 Python 侧（`devices.DRIFT_VARIANTS`）；Rust 登记表只有正装七件。真机侧的实现漂移由第十五道门抓（负例已验：注入上界少一→T4 步 3 八条偏差逐位点名）。

来源：2026-10-24 阶段四（ROADMAP §阶段四、决策 D7；法源链＝RUL iron-bird-env（环境与 PCM 口径）＋RUL iron-bird-laws（铭牌七件）＋layer-boundary.toml（ONT-03/04/10/15/16/17/22/23）＋tide-transaction.toml（TID-03/04）＋evidence.toml（EVI-01）；对表执法面 py/ironbird/crosscheck.py；签发人与日期见提交信息）。
