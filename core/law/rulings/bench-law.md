# 题库立法（bench-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 立「题库」为一等公民：法源数据件 runtime/bench/bank.toml（闭集＋选题主规则＋成员索引）＋题目册 runtime/bench/questions/<考场>/<id>.toml（每题一件）＋金标面 runtime/bench/gold/（判卷自验用的考卷材料）＋测试材料面 runtime/bench/materials/（进靶场、给被考方看）＋自命题夹具面 runtime/bench/fixtures/。
- 判据住数据件：类别闭集四类沿用 agents/tasks.toml 的任务类别（bugfix_nodes／bugfix／gui_web／recreate，题库类别→任务类别映射住 [schema].category_map）；环境形闭集两种（local-venv／remote-docker）；判据名闭集两种（nodes_pass／command）＋各自必带参数表（[schema].gate_params／[schema].env_params）。装载即验失败关闭：出处三元组（origin／license／fingerprint）缺一即拒、类别越闭集即拒、判据缺参即拒、环境形缺参即拒、题号重复即拒。代码零闭集字面量——改判据走册子（随裁定），不走改码。
- 银标制口径：每题必带出处（来源名＋许可＋快照指纹）——来源可溯、缺出处不入册。SWE 题的指纹＝数据集快照 sha256（princeton-nlp/swe-bench_Lite 的 data/test-00000-of-00001.parquet）；自命题的指纹＝题面快照 sha256；Terminal-Bench 的指纹＝taskfile 原文 sha256。
- 判卷器金标自验（铁律四）：每题三向——金标→必过、无补丁→必 fail、错补丁→必 fail。错补丁夹具＝在金标已打好的靶场上加一处语义破坏（破坏点逐个试，必有一条让判卷红）；无补丁那一向只认「真失败」（节点报 failed，不认收集错误）——环境坏了不算「题没做对」，否则自验自欺。这条自验是常驻考卷（sih bench selfcheck），判卷器自己也被考。
- 金标绝不喂引擎：跑批器编译给引擎的材料只有题面＋判据参数＋出处；金标补丁与金标实现只在判卷面与自验面可见。runtime/tests/test_bench_bank.py 的「金标隔离」组逐题 grep 这条纪律，跑批器源码里也写死了同一句。
- 零模型调用（铁律）：本批 run 只做 dry-run 档——管线接到「模型缺席如实回退」即算通（ProviderError 原样入 reason，模型事件与 token 必为 0）；真模型档留接口（--provider 传下去即可），本批不调。
- 远端纪律：一切远程操作走 ssh 配置别名（siinfer／siinfer-si／siinfer-inferor 三台用户名各不相同，严禁拼 user@host、严禁猜用户名）；remote-docker 靶场只读验镜像在场，不改装、不起容器。
- 网络纪律：只许 hf-mirror.com（数据集快照）与 github（git clone）；一切下载物落 generated/bench/cache/（不入 git）。装不上的题如实标 env_missing 并从首批剔除换替补（选法同规则），剔除与替补都留痕在册子与报告。
- 生成物面：靶场落 generated/bench/ranges/<id>/、读数落 generated/bench/*.json、成绩账落 generated/bench/scorecard.ndjson（append-only，重放可算分）——生成物不入 git，手改即漂。
- 选题主规则住册子 [selection]，改规则＝改册子（随裁定）：R1 节点数闸（FAIL_TO_PASS 节点数 ∈ [1,10]）；R2 判据形态闸（每个节点须 pytest 可寻址、含 "::"——django 是 django-test-runner 形、sympy 是裸函数名，pytest 寻址不到）；R3 装得起来闸（纯 pip 可装层；astropy 系统依赖重、scikit-learn 源码编译太重、matplotlib 源码编译要 freetype/qhull 源码包）；R4 年代窗（created_at ≥ 2020-01-01——2013–2015 的老仓在本机现代 Python 上语义漂移、判卷不可复现）；R5 确定性抽样（按仓优先序轮转、每仓至多 per_repo_cap 题、仓内按固定种子洗牌，seed=20261114）。
- 首批入册 25 题：自命题 2 道（slugify／multiply，category=recreate，判据 command，env=local-venv）；Terminal-Bench 自建 3 道（cargo-flight-dispatch／interleaved-vigenere／sound-change-cascade，category=recreate，判据 command，env=remote-docker）；SWE-bench Lite 20 道（category=bugfix_nodes，判据 nodes_pass，env=local-venv）。
- 命令面上册：cli-registry 加一行（name=bench，scope=runtime，in_gates=false——runtime 作用域不经本仓壳转发，入口 runtime/bin/sih bench）；判据口径随本件立。

## 二、实测

- 考题先写后码：runtime/tests/test_bench_bank.py 先落、跑出红（ModuleNotFoundError: No module named 'bench'，收集即断），再写实现转绿——装载即验负例十组（缺出处／缺许可／缺指纹／类别越闭集／判据缺参／环境形缺参／题号重复／未知判据名…）、金标双向三组、prepare 一组、dry-run 两组、成绩账两组、金标隔离三组、CLI 面三组。
- 金标自验全库跑（sih bench selfcheck）：22/25 双向全绿——每题三向都验（金标→过、无补丁→真失败、错补丁→红）；3 道 Terminal-Bench 是远端靶场（remote-docker），本地无靶场可判，如实记为跳过，不冒充绿。
- 自验抓出四个真问题（都不是考题写错，是环境与金标的错）：①错补丁夹具原先把金标补丁重复贴一遍，git apply 必冲突（改成「在金标已打好的靶场上加一处语义破坏，破坏点逐个试」）；②判卷面把「收集错误」当成「题没做对」（改成节点级 failed/error 分辨，无补丁那一向只认真失败）；③自命题 multiply 的金标 demo.py 缺 multiply 实现（补上）；④prepare 非幂等——测试补丁重跑重复贴（改成状态件＋`git apply --reverse --check` 探测，已场即跳过）。
- 环境时代钉（本批实测踩出来的，判据住册子 [selection.env_spec]，改钉＝改册子）：pytest≥8 删了 `_pytest.monkeypatch.notset`（flask 老仓的 conftest 还要）→ 老仓钉 `pytest<8`；setuptools≥82 删了 `pkg_resources`（sphinx 3.x／xarray 还要）→ 钉 `setuptools<81`；numpy<2 必须在装本仓之前钉（否则本仓 C 扩展是对着 numpy 2.x 编的，报 numpy.dtype size changed）；jinja2≥3.1 删了 `environmentfilter`、docutils≥0.20 删了 `directive.html`、matplotlib≥3.9 删了 `cm.register_cmap` → 各自钉老版本；sphinx 3.x 一代的 sphinxcontrib-*/alabaster 都要求 sphinx≥5 → 3.x 一代钉老版本、5.x 一代用新版本（按仓＋按版本两套方子）；setuptools≥61 弃用 `use_scm_version` → 仓内版本文件缺生成时按声明补写占位（版本取靶场里装着的跑测器版本）。
- 剔除换替补留痕：matplotlib 两题实测 env_missing（源码编译要 freetype/qhull 源码包，下载源不在本批网络白名单内）→ 按施工图剔除；astropy 实测装不上（要老 setuptools＋erfa 子模块）、scikit-learn 源码编译太重 → 不入首批；替补位按同规则（同 R1–R4＋同种子）轮转补入 pytest-7220 与 sphinx-8474，每仓上限相应由 3 放宽到 4（放宽这件事写进册子，不藏）。
- 干跑档（零模型）：bugfix_nodes 题走引擎 fix 流（preflight 零模型工具步 → 再走一步要模型 → 端口缺席如实回退 model_absent，ProviderError 原样入 reason，模型事件 0、token 0）；recreate 题走工单包线（accept_cmds 取判据、provenance=compiled、sealed_hash 重算，workorder_valid=true）。
- 金标隔离：跑批器喂给引擎的材料只有题面＋判据参数＋出处；逐题 grep 金标 diff 内容（含补丁新增侧）为空——考题组「金标隔离」三组全绿。
- 全量：runtime 单测全绿（基线 1001 不破）、py/gates.py 23/23 全绿（AGENTS/HANDBOOK 补笔后）、sih bench list 25 题（self 2／swe-bench-lite 20／terminal-bench 3；bugfix_nodes 20＋recreate 5；local-venv 22＋remote-docker 3）。
- 服务器 ORACLE 冒烟（只读复跑，走 ssh 配置别名 siinfer，不拼 user@host）：冒烟脚本退出码 0、耗时 15m20s，harbor 表格 0 trial／1 exception（EnvironmentStartTimeoutError，落在 interleaved-vigenere__DfYyCo9）；远端诊断：盘 90%（47G 可用）、docker 25 镜像 22.25GB、build cache 16.9GB、容器 2 个——服务器活着，是环境起不来；按边界不修远端，如实记。

## 三、限度

- 判卷只跑 FAIL_TO_PASS 节点，不判 PASS_TO_PASS（回归面没判）——本批口径如此，判卷通过不等于没改坏别的。
- 错补丁夹具是「语义破坏」而非「另一个合法解」：它证明判卷器能分辨坏解，不证明能分辨所有错解。
- 终端-Bench 三道的远端靶场在本批未实跑判卷（远端靶场，本地无靶场可判——自验如实记跳过）；服务器 ORACLE 冒烟复跑照施工图跑过：`ssh siinfer 'bash ~/terminal-bench/run-smoke.sh'` 退出码 0（15m20s），但 harbor 那道题的 trial 死于 EnvironmentStartTimeoutError（0 trial／1 exception，落在 interleaved-vigenere__DfYyCo9）——服务器还活着，环境起不来：盘 90% 满（47G 可用）、docker 25 个镜像 22.25GB＋build cache 16.9GB。按边界「不修远端」如实记。
- Terminal-Bench 三道的镜像名只记到家族前缀（b34v-*）：确切 tag 仅服务器可见，本机 prepare 的只读镜像核查因此报 absent（docker image inspect 不做通配展开）——这一项如实记为未核。
- SWE 首批只取 Lite 子集里的 20 道，且装得起来闸按本机（macOS arm64）判定——换机要重判（年代钉也得重钉）。
- 自命题两道与 Terminal-Bench 三道是 recreate 类：判据走 accept_cmds 命令退出码，判卷器只能验「命令绿不绿」，验不了语义深度。
- prepare 幂等靠靶场状态件＋`git apply --reverse --check` 探测；--force 会删靶场重建。
- 本件为待签草稿：签发前，上述口径只在本仓 runtime 面生效。

## 四、真模型档补齐批（2026-11-14）

- 补批缘由：基线 657272d 的 `sih bench run` 只造了干跑档——真模型调通了但不判卷不记分（live4 三题实跑证实）。本批把真模型档补齐；判据一律沿用既有面（引擎推进语义、判卷器、成绩账、工单包线），不新立法。第一条里的「零模型调用（铁律）」是题库建设批的口径；真模型档的口径以本节为准（干跑档仍零模型调用）。
- 推进到底：`run` 给 `--provider` 即走真模型档——create 后循环 advance 到终态，复用引擎既有的 pending／awaiting_input 语义（会话自己会停在「提交须人签」的 pending 上）；硬护栏住 CLI 旗（`--max-tokens` 缺省 1500000、`--max-rounds` 缺省 60；缺省值住册子 [run]，改护栏＝改册子随裁定），越线即中止并如实落行 `verdict=aborted`——不假装跑完了。
- 会话持久化：会话目录落 SIH_BENCH_ROOT（缺省 generated/bench/sessions/），绝不 tempfile 销毁——账本留着可回放；干跑档仍走临时目录（它不调模型，没有可回放的东西）。
- 独立判卷：终态后从会话工作区抽补丁（git diff；未跟踪的新文件用 `git add -N` 带进 diff，否则新建文件这类改动会凭空消失）存 generated/bench/patches/<id>.diff，再在靶场的**干净副本**上贴补丁跑 fail_to_pass 节点——判卷独立，不信会话内部 verify；靶场工作树不干净即判副本污染，拒判（`verdict=rejected`），不冒充过。
- 成绩落账：append_score 接进 run（id／verdict／轮数／token 输入输出分列／墙钟／session_id／diff 指针），字段闭集住册子 [run].scorecard_fields；scorecard 重放同分——得分＝过数／总行数，中止与拒判也进分母但单列（旧行没有这些键就按 0 记）。
- 干跑档逐字节不变：`run` 不给 `--provider` 仍是干跑档，输出逐字节不变（runtime/tests/test_bench_real.py 拿现行输出当基线钉着，封口哈希按 16 位十六进制掩码后比）。
- 实测（考题先写后码）：新件先落、跑出红（17 failed／2 passed），再写实现转绿（19/19）；既有题库件 28 passed／2 skipped 不破；runtime 全套 1044 passed（基线 1025＋新件 19）；gates 23/23 全绿。
- 限度：本批零真模型调用——机关用夹具 provider（剧本演员 scripted-writer）验，真跑归主编排；判卷只跑 FAIL_TO_PASS 节点，不判 PASS_TO_PASS（回归面没判）；判卷副本是一次性临时件（会话与补丁件持久、判卷副本不持久）；会话目录实际落 generated/bench/sessions/.sessions/<id>/（引擎自带的一层 .sessions）。

来源：题库建设批施工图（分支 law/bench-bank，2026-11-14）＋SWE-bench Lite 数据集快照（sha256 7a21f37b8bc179c7db5beeb14e88ac538ba283455c776e6b2535bbfb6e3551b4）＋b50 任务件镜像（Terminal-Bench 三道 taskfile 原文）＋真模型档补齐批施工图（分支 law/bench-real，2026-11-14）。

## 五、判卷供应链身份批（P0-6，2026-12-01）

- 缘由：施工总单 P0-6（2026-12-01）——「同一题在不同时间必须能证明跑的是同一判卷环境」。此前判卷镜像按可变 tag 起（`sweb.eval.*:latest` 一类），tag 被上游更新后两批成绩的判卷环境不可比，且成绩单上无任何环境身份可查。
- 立法四件：①镜像 tag 解析为不可变 digest（已钉形态 `@sha256:` 直接认），解析／拉取时刻落**钉住账** `image-digests.ndjson`（只追加）；判卷容器**按 digest 起**（不认 tag 的当下指向）。②同一 bank 条目（题号×镜像名）解析出与钉住账不同的 digest＝tag 漂移＝**fail-closed 拒判**（要换环境须人显式处理钉住账，机器不自旋）。③成绩账固定新增三列 image_digest／bank_sha256／gold_e2e（字段闭集扩位：既有十三列一字不动只追加）；缺 digest／缺 bank 哈希／bank 变化（重放面现算 bank 复合指纹与行内不符）＝行明确 invalid，scorecard 闸红不出有效分，不静默。④gold_e2e 读数**复用既有 `sih bench selfcheck`**（每题结果落 `gold-e2e.ndjson` 只追加账；成绩行现读最近一条；查无＝如实 unknown），零第二套判卷。
- bank 身份＝bank.toml＋全部题目册的复合 sha256（相对 bank 目录的路径＋逐件 sha256 喂进同一哈希——同内容同指纹，与检出位置无关）。
- 判据住 core/law/judge-supply-chain.toml（方案闭集／处置面／需身份的终态集／unknown 状态字面量全现读）；执法面 runtime/bench/supplychain.py（docker 调用缝与 judge._docker 同契约——身份与判卷同一 daemon、考题替身可拦）＋judge.py（解析＋漂移闸）＋runner.py（成绩行三列与身份读数）＋cli.py（selfcheck 落自验账／scorecard 出身份读数）。
- 考题：runtime/tests/test_p06_judge_supply_chain.py——正例（tag→digest 解析、按 digest 起容器、钉住账落行、三新列齐、身份读数有效）；tag 漂移负例（同条目第二 digest＝判卷拒判）；缺 digest 负例（解析不出＝行照落、读数 invalid）；bank 变化负例（重算指纹不符＝invalid）；旧账兼容（十三列旧行装载不红、读数如实点名）。

来源：P0 4–6 施工总单（experiments/rigs/p0-4-6-WORKORDER.md，2026-11-25 用户令「接新基准或改判卷路，先过金标端到端再上大样本」节律·十的供应链面延伸）。
