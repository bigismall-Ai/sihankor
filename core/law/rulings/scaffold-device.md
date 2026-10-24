# 设备脚手架（工具面纯生成器：一句话规格进、五件待签草稿出）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、口径（工具面、草稿待签、五件出、人签落正门）

- scaffold（py/scaffold.py）是工具面纯生成器：一句话规格进、五件待签草稿出；判据不私设——不判规格对错、不产事件、不写法源，生成物全部 resolved=false 语义（每件文件头标「脚手架草稿，人审改后走正门」），人点头才落正。
- 五件出（落 drafts/scaffold/<名>/，drafts/ 已 gitignore；--out-dir 可指定他处）：铭牌草稿（NPL-01 三格：sig 按 --in/--out 机械推——效应件 nil〔ONT-08／ONT-12〕、单口裸名、多口元组括号；spec=规格句、prov=「待签：人填出处」；--effect 标效应类并在 spec 注「记录不重算」）；Python 实现骨架（devices.py 风格片段：函数骨架＋docstring 契约＋自证模板——纯件预置「两跑同输出」断言〔THM-04 最小口径〕、效应件预置「读到的值连同不确定度入账」骨架〔ONT-24〕）；Rust 骨架（devices.rs 风格片段：同名函数骨架＋对表钩子注释）；见证夹具三例（正／反／边界，期望值 TODO 人填，量词域若需要给模板）；PCM 最小任务（plans.toml 单设备组件片段＋夹具目录骨架＋predict 字段模板——world:*／expect:* 前缀按件类预选）。
- 人签落正门的路径（四步齐才算合入）：铭牌人签（三格齐、prov 填真实出处裁定、ruling 填裁定 slug，合入 core/law/device-plates.toml）→ 实现合入（py/ironbird/devices.py 的 REGISTRY 与 rust/sihankor-core/src/devices.rs 的 registry_get 双侧同批——单侧扩即红，RUL rust-core-v1 纪律）→ 夹具填值（期望面人算并独立核验，RUL iron-bird-env §二）→ 对表门绿（铁鸟门＋真机对表门重跑绿）。
- 自检 --check：对五件模板自身做格式门（铭牌三格齐、夹具有域＝三例齐且输入域对铭牌入口、plans 类型字面闭合＝全部类型字面落在铭牌口型闭集内、predict 前缀闭集 world:／expect:、Python 片段可编译、Rust 片段带对表钩子）＋负例夹具若干证闸可杀；检的是形状不是语义。--check <草稿目录> 可对人改过的草稿目录跑同一批格式门。
- 同批配套（另一件工单）：覆盖门（py/coverage.py）扩「铭牌必有考卷」查——每张在册铭牌必须被 py/ironbird/plans.toml 至少一个组件引用，未引用且未 sealed＝设备孤儿红（AUD-02／AUD-05 孤儿纪律的设备面执法＋节律六「凡设备必被盯」）；sealed=true 封存豁免（退役封存位，只认真布尔），不红但计数报告。本草稿第 5 件 plans-fragment.toml 即新设备的最小考卷，堵的正是「铭牌在册却无人考」的孤儿洞。

## 二、限度（如实报，不夸口）

- scaffold 不上铭牌、不进 gates：纯生成器、不进运行时、不落账面（与 transcriber 不同：transcriber 落法源事件故走铭牌登记门）；候裁：若将来立铭牌，即被孤儿门盯。
- 生成物是形状不是判据：期望值、夹具种类、predict 口径、验收判据全 TODO 人填；world:*／expect:* 与夹具种类（card／clock）是法源闭集，扩集走正门（人签改 devices.expect_face_value 与 pcm.predict_step_value、pcm.load_fixtures，双侧同批）。
- 草稿落 drafts/（gitignore），不进 git、不自动写入法源；--check 只证格式门可杀，不证语义正确——语义正确由人签后的对表门与铁鸟 PCM 承担。
- 名字与规格都是占位：设备名概念本名人定（承已立名、名属概念不属仓，立名前查词册），scaffold 不起名、不查词册（工具面不接词册，候裁）；一句话规格原文入 spec，scaffold 不改写不补义。
- sig 切形在草稿门与 devices.parse_plate_sig 是同一机械规则的两处落笔（前者查形状、后者合入后由网关实切执法），不构成第二语义权威。

来源：2026-10-24 scaffold 批工单一（授权链＝NPL-01 铭牌制＋RUL iron-bird-laws／iron-bird-env 设备族与考卷口径＋AUD-02／AUD-05 孤儿纪律；签发人与日期见提交信息）。

## 附 · 孤儿门宽口径（值守面，随本裁定签发）

铭牌必有考卷的三取一（主编排决策，用户 scaffold 明令授权）：plans 组件引用｜**watch 值守面**｜sealed 封存。
watch 住铭牌（数据），真身由 py/coverage.py load_watch_refs 机械验：gate:须为 GATES 清单门名、
gateway:须见于 ironbird 源码——指空即红，不给谎报值守的走私道。首例：transcriber＝gate:誊写、
independent_verifier＝gateway:independent_verifier（网关以验官身份每批实跑）。

来源：2026-10-22 会话用户明令 scaffold 与孤儿门（ZCode 编排代录）。
