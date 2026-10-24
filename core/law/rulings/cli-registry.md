# CLI 注册表与统一入口（承重配方数据件＋sih 薄壳＋GATES 单一事实源＋guide 自报与 AGENTS 生成物化）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、口径（注册表立制、薄壳、单一事实源、guide 三层、AGENTS 生成物化、命名、加命令正门）

- 注册表（core/law/cli-registry.toml）是全部 CLI 的承重配方数据件：仓内每件命令行工具一行（name 连字符小写／path 相对仓根／usage 从工具头注释首行机械抄／in_gates／note）；键闭集六枚，多余即拒（py/cli_registry.py 加载失败关闭）。runtime（他窗在制的 sih 运行时，主检出未跟踪目录）不收编，只登记指针行 scope="runtime"（path 指主检出 runtime/bin/sih，本 worktree 无此件；经本仓壳调用即报「未收编」退出 2）。
- sih（py/sih.py）统一入口是薄壳：`python3 py/sih.py <名> [参数…]`＝名→注册表 path，参数原样转发（cwd＝仓根、PYTHONPATH 补 py/，退出码透传）；未知名→列可用命令退出 2；无参＝用法＋命令清单（全部从注册表现读）。壳里每多一行逻辑都是私设规则——壳不认识任何命令、不解析不拦不译不包 stdout；加命令＝注册表加一行，壳零改动。
- GATES 单一事实源＝注册表：py/gates.py 的 GATES 表只写「（门名、注册表命令名、固定参数）」，路径运行时从注册表解析；门与册双向对齐——注册表 in_gates=true 的行必须恰好被 GATES 引用一次（引用不在册／引用 in_gates=false／in_gates=true 无人引用／一名多门，四型都红），对齐查进 gates 自检并带内存负例三型自证（翻标志／删行／塞假行，抓不到任一型＝对齐查自身坏即红）。
- guide（py/guide.py）自报三层：事实层＝盘上实况（identities.tsv／claims.toml／rulings/／device-plates／GATES／注册表／文件系统——全部机械抽取现数，一个数字不手写）；模板层＝core/law/agents-template.toml（AGENTS 叙述与版面判据：两根结构解释、五条红线指针、克隆者须知——指路不抄原文，改叙述走模板随裁定）；渲染层＝guide 渲染（双模：默认人读文本、--json 给 agent；--agents 渲仓根 AGENTS.md）。
- AGENTS.md 生成物化：头标「生成物·勿手改·python3 py/guide.py --agents 重渲」；新鲜度＝重渲 diff 零，手改即红（guide --check 执法，随第十八道「自报」门进 gates——AGENTS 从此是生成物不是手写件，叙述改版面走模板件，数字永不落档：AGENTS 里的数字是渲染时现抽的，重渲即随盘换血）。
- guide --check 三查（负例内存自证，闸可杀）：一查注册表对盘对表——py/ 与 py/ironbird/ 下带 __main__ 守卫的脚本必须恰在册（缺行＝册外有 CLI 即红、多行＝册上指空即红）；二查 usage 机械抄——每行 usage 须与 path 件头注释首行逐字同（改头注释首行不同批改册即红）；三查 AGENTS 新鲜度（盘上缺件或重渲 diff 非零即红）。
- 命名口径：sih 作用域＝本仓根（py/ 与 py/ironbird/ 的 CLI）；runtime/bin/sih 是独立作用域的另一个运行时入口（未收编），两名不撞；远期收编走裁定并子命令化（本表指针行先行占位）。
- 加命令正门：新 CLI＝注册表加一行（usage 机械抄头注释首行）＋裁定口径；被门引用须 in_gates=true 且 GATES 同批加门（对齐查红逼同步）；py/ 下带 __main__ 的新脚本不上册即自报门红。加门＝GATES 加一行＋注册表该行 in_gates=true 同批。

## 二、限度（如实报，不夸口）

- usage 是机械抄的头注释首行，原文里的门序描述（「第十六道」等）抄自当批头注释，可能与现行门序有出入——以 GATES 现行为准，本表不改写不补义。
- 注册表管调用面（怎么找到、怎么转发），不管语义对错（判据归各门与裁定）；in_gates=false 不是「不重要」，是「不单独成门」（kernel-vectors 被 kernel-check 实跑、prop-tests 是独立性质测试、scaffold 是纯生成器、gates 不自引用）。
- guide 与 AGENTS 的数字面是「今日盘况」不是「历史承诺」：门数公式数随批变，重渲即换血；本裁定与 AGENTS 皆不承重证据——查证据以法源件与账册为唯一权威源（与工作区总账同口径）。
- 薄壳透传退出码、不翻译不包裹：转发件的 stdout（含其末行 JSON）原样过壳；壳报错只有三型（未知名／runtime 指针行／path 指空），没有第四型。
- 两笔分工（同一裁定两件工单）：第一笔落注册表＋加载器＋sih＋GATES 单一事实源与对齐查＋coverage 值守面真身正则机械适配（GATES 改三元组形，门名抿取同步）＋本裁定；第二笔落 agents-template＋guide＋第十八道自报门＋AGENTS 首渲＋ROADMAP／BACKLOG 对表。

## 三、验收（本批实跑记录，两笔各自全绿口径）

- 双向对齐查负例（临时改注册表、验毕还原，git diff 净）：翻一行 in_gates=true→false→gates 对齐查红「第 7 道门『词册』引用 terms：in_gates=false」；改一行 path→对应门 subprocess 跑失败红；gates 每跑自带内存负例三型自证。
- 自报门负例：注册表缺行（册外凭空脚本）→guide --check 红；usage 手改一字→红；AGENTS 手改一字节→新鲜度红；还原复验归零。
- sih 走一遍全部命令的用法路径（每件经壳转发可达，轻量面抽查见批报告）。
- 存量公式与公理零改动零指纹漂移（identities.tsv 未动；replay 对上）。

来源：2026-10-24 CLI 批工单（授权链＝ROADMAP 贯穿红线「判据住法源侧」＋RUL first-flight 提交执法面＋RUL scaffold-device 值守面宽口径先例；签发人与日期见提交信息）。
