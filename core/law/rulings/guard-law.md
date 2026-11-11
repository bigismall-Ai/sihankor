# 守卫立法（guard-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 立两本词典为出网与执行面的判据：core/law/guard-secrets.toml（秘密面）＋core/law/guard-actions.toml（行动面），另立 core/law/guard-cases.toml（判例件）与 core/law/guard-policy.toml（运行面口径）。代码（py/guard.py 与 runtime/sihruntime/guard.py）只求值，判据零私设。
- **教义限定（本批最重的一条）**：拒（deny）只给词典 deny 档的人签条目——禁的清单住法源，逐案放行仍走人签豁免；**词典外未知一律升人签（ask），设备不私设禁令**。迹象族（suspicious）命中也只升签，不拒。
- 毁灭闸分档：deny 档＝递归删除根/家目录、强推远程、盘毁灭、curl|sh 管道执行；ask 档＝sudo、出网 POST、递归 chmod、mv 越出工作区、find -delete、非强推 git push；安全族（ls/cat/grep/python 单测类）不立条目，缺省放行。
- 秘密面三来源：公开格式族（sk-／oc_sk-／Bearer／PEM 私钥块，正则）；路径级（席位册声明的 local_file 现读，不抄名单）；来源四（在场席位的活钥匙值，运行时注入内存词典，不入册）。
- 拦截语义＝**拦＋就地改写**：命中片段替换成占位符 ⟨guard:redacted:规则号⟩ 后放行，原件留本地物件库；上下文投毒不因一次拦截永久卡死（豁免只按单次请求粒度）。
- 判定边单入口：守卫判定写网关既有的 effect.decided（decision=deny/ask，via=guard，rule=规则号），优先序＝守卫拒＞守卫升签＞铭牌档；guard.blocked 降为细节事件，事件体只三格 {kind, rule_id, len_bucket}——**绝不落对象哈希或原文**。
- 词典指纹钉死：装载时算三本件全文哈希与逐条哈希，对 runtime/agents/guard-lexicon.lock.json（只追加、自证式 sha）；漂一字＝拒载（治「合法但掏空」）。
- 规则↔考题双射：每条规则、每个语法形必有配对判例，装载即验；有规则无考题＝红；--selftest 另跑变异对照（删任一规则其判例必红）。
- 批签剂量阀：批签一批一 args 哈希清单，上限住政策件 [batch] 段；同会话人签越阈值＝升级确认形态（放行须填理由）。
- 事件型登记：guard.blocked（动态落账，事件名从政策件现读）与 approval.batch_granted 登记进 runtime/sihruntime/exec_audit.py 的 EXEC2_EVENT_TYPES，钉数测试同批改。

## 二、实测

- 考题先写后码：判例与自检骨架先落、跑出红（回放 52 条判例全红、退出码 1），再写实现转绿（回放 52/52 绿、双射 18 条规则与 27 个语法形各有判例、变异对照 18/18 必红）。
- 词典篡改一字 → 锁表对表红、两面拒载；删一条规则 → 其判例红＋双射红；三类坏料负例（锁表漂移／删判例／词典掏空）自证可杀。
- 网关双岗实跑：rm -rf / → 拒（effect.decided{deny, via=guard, rule=recursive-delete-root}＋guard.blocked，账上无 tool.invoked）；sudo -n true → 升人签（via=guard, rule=sudo-elevation）；词典外的 python -c "shutil.rmtree('/')" → **ask 不 deny**。
- 秘密改写实跑：工具参数与模型出站体里的 sk- 钥匙均被就地改写成占位符后放行；账上与物件库里都没有原文，也没有任何由秘密派生的哈希（sha256/md5 全面核过）。
- 跨面对表：py/guard.py 与 runtime/sihruntime/guard.py 的核心段逐字节相同，52 条判例两面判定逐条一致；代码面零跨面 import。
- 全套：runtime 单测 928 项全绿、py/guard.py --selftest 绿、py/seats.py --selftest 绿、py/chat_entry.py --selftest 绿、py/intent_chain.py --selftest 绿、23 道门全绿（23/23）。

## 三、限度

- 常见编码（base64 等）不承诺任意变换的检出——本批只承诺公开格式族与字面路径（VERDICT 击 4 的诚实边界）。
- 迹象族只抓系统路径与脚本化删除；工作区内的相对路径删除（如 rm -rf build/）不升签——这条边界已成文契约（判例 act-rm-rf-relative-boundary）。
- 路径级规则只在出网工具参数面判，模型出站体不按路径判；席位探活的 Bearer 头不扫（那正是钥匙的合法用途），只查 URL 里的本地私密件路径。
- 录音与 rendered 写盘前的词典过闸（VERDICT 击 11）不在本批范围；proposal-recordings 移出 git 追踪与历史清扫（重写历史）另批呈裁。
- 批签与疲劳计数只落在网关审批流；引擎的批调用面（tools.batched／tools.deferred）本批不改。
- 本件为待签草稿：签发前，拒（deny）档的禁令清单虽已在法源成文，仍以人签裁定为准。

来源：{'source': '来源：守卫批一施工图（分支 law/guard-gates，2026-11-11）＋红蓝圆桌第二靶裁决 VERDICT.md（14 条落法；击 1/3/6/7/8/9/13 在批一落地，击 11 的录音面与历史清扫另批呈裁）。'}
