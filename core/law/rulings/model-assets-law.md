# 模型资产入仓立法（model-assets-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 用户裁定（2026-11-14 原话）：「先把本地模型的本体放进本项目内，不要用本仓外的绝对路径去定位。」——治「绝对路径＋机器漂移」病（.sih 两处路径过期指向 _retired：FT-9A rb2q 包 2026-11-07 退休入 _retired 后 keys.toml/暗格仍指旧径，语义闸批 20 题实跑靠 env 覆盖兜过）。
- 立法四条（施工图 experiments/exp-model-assets-SPEC.md 铁律）：①复制不搬走——源模型库（models/ft8、ft9、experiments 下件）只读，cp 进仓绝不 mv/删改；②仓外绝对路径非法——迁移后一切模型件定位＝仓内相对（相对仓根），装载校验面新增守卫：配置/env 给出仓外绝对路径＝拒载点名（env 覆盖机制保留，值须仓内相对或 SIH_MODELS_ROOT 根下）；③大件不进 git——models/ 整段 .gitignore、白名单小件反排除（界＝≤16MB 且属文本/词表/小 onnx，界住法源 [model] 段），进 git 的是指纹清单；④判据住数据件——清单结构、大小界、动作闭集全住 core/law/model-assets.toml，代码零闭集字面量。
- 迁移五件（在役件以语义闸批实跑所用为准——实跑 env 覆盖所指与 chat 链活桥 lsof 装载记录双证）：c7 判同塔（c7-sib4ABC-s20261028 int8_pc 55MB）／tower 词表（rb2q 包内 vocab 109KB）／c7x5 交叉（40KB 进 git）／ft10dv2 质检闸（194MB）／FT-9A 填卡器在役包（rb2q-ORT-combined-s20261028 整包，包内结构保持）。
- 路径解析序（设计 4）：SIH_MODELS_ROOT env（缺省＝仓根）＞接入件相对值（.sih/keys.toml files 键）＞清单缺省（法源件角色→路径）。解释器（SIH_TOWER_PYTHON/SIH_CHAT_FILL_PYTHON）保持 env/配置形态不强制仓内（解释器非模型本体）。
- 装载即验：塔桥/填卡桥创建（懒启动一次）对清单验 sha256（进程内缓存不逐题重算）；缺件/指纹不符/仓外绝对路径＝拒载点名（fail-closed），缺席闭集照 chat 先例扩「指纹不符」值（塔二值/填卡五值/拆解席八值同扩）。消费面两处都接：py 面（py/model_assets.py＋chat_entry 三桥＋三 runner 守卫）与 runtime 面（runtime/bench/model_assets.py＋local_bridges＋semantic-gate.toml [bridge.models]）——两面同读一份数据件（同文持有纪律），桥协议零改动（验过的绝对路径经子进程 env 递 runner）。
- 命令面：`sih models list`（清单总览：角色/在位/大小/指纹符不符合）／`sih models verify`（全量对表红点名缺件与指纹不符件＋git 在册面对表；红＝退出码 1）。cli-registry 注册 in_gates=false（非独立门）。
- 金标钉死（考题⑥）：迁移后 20 题语义闸读数与迁移前闸账逐字节同（ts 除外）——搬了家没换件，桥行为零变化。

## 二、实测

- 考题先写后码（铁律七）：runtime/tests/test_model_assets.py 先落跑红（ImportError cannot import name 'model_assets'），再写实现转绿（22/22）。
- 五组考题全绿：①仓外绝对路径（env/接入件两级）→装载拒载点名（stderr 点名＋缺席「指纹不符」）＋根下绝对（SIH_MODELS_ROOT 共享形）放行；②指纹不符（篡改内容/篡改清单 sha）→桥装载拒＋verify 红点名；③大件不在 git（porcelain 对大件零输出＋check-ignore 抽查）；④git ls-files models/ 恰列白名单件（与清单 in_git 集对表，16 件）；⑤缺件→verify 红点名缺哪件（目录缺成员＝目录缺件连带点名）＋桥面装载拒。另钉三面：真清单自洽（角色唯一/路径仓内相对/大小界与 in_git 对表/面角色全在册）、py 面 runner 守卫（仓外绝对 env→退出码 3＋stderr 点名，子进程直跑）、`sih models` CLI（list/verify 两档，红＝退出码 1）。
- 金标⑥实跑：迁移后 `runtime/bin/sih bench gate` 全量 20 题零 env 覆盖重跑（走 keys.toml 相对→清单→装载即验新链），闸账第 22–41 行与迁移前第 1–20 行读数逐字节同（ts 除外，序列化整段相等）——桥行为零变化。
- 全量回归：runtime 单测 1142（基线 1120＋本批 22；预存红 1 件 seat_parity 环境态——非本批引入）；仓根 py/gates.py 21/23（「自报」红＝cli-registry 加行后 AGENTS.md 待重渲——重渲补笔后绿；「聊天口」红＝本 worktree 无本机暗格 eye-onnx.local.toml 的已知环境预存红，与基线代码同环境对照红名单逐条相同——非本批引入）。py 面自测 108 项 7 红与基线代码在同环境红名单逐条相同（环境预存）；塔桥面真模型打分冒烟绿（装载即验→守卫放行→真打分）。
- `sih models list` 实跑 20+1 件全 ok；`sih models verify` 实跑 21/21 件 ok＋git 面绿（README 也入清单受管）。

## 三、限度

- 大件不进 git：新 worktree/新克隆里 models/ 大件缺席——设 SIH_MODELS_ROOT 指主检出根共享（README 口径），或按清单逐件自备；装载校验按 sha256 验货，同字节即同件。
- release/模搭锚位只留字段（[[asset]].tag 空置）；网络 fetch 不在本批（边界：不实现）。
- 换装纪律：换模型件＝改清单（新 sha/新冻结来历/换装批次号）——装载即验会拒旧指纹，逼着改清单即逼着留痕。
- 指纹校验面＝桥装载与 verify 命令；py runner 单跑只过守卫（仓外绝对拒载）不重算 sha（避免逐题重复算 500MB 哈希——一桥一验住桥面）。
- 本件为待签草稿：签发前，上述口径只在本仓 runtime/py 面生效。

来源：模型资产入仓批施工图（分支 law/model-assets，2026-11-14）＋用户裁定（2026-11-14「先把本地模型的本体放进本项目内，不要用本仓外的绝对路径去定位」）＋语义闸 bench 首装批（闸账与 env 覆盖实跑面——在役件的核实源）＋chat-entry 塔桥/填卡桥先例（缺席闭集谱系）。
