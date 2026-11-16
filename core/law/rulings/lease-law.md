# 租约立法（工地签还六法条、租约账与扫场三态）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、来历与裁定原话

- 用户裁定原话（2026-11-16）：「租约按照你的建议开始施工」。
- 定位原话：把施工工地（worktree）当**租约**管起来——建场即签约、收工即归还。
- 前人实现只读参照：sih-engine 的 lease.rs 及其 SPEC-018/020/027（不 import、不抄码，只取教训）。
- 前人血泪（本批照单修正）：只报不执（--fix 才走既有通道）；人判类永不动；冲突三态处置不重立（引用 collect）。

## 二、法条册（第 11 本模型书）

- 法条面：core/mathematical-model/lease.toml，六法条 LSE-01..06，各带 expression／gloss／derived_from／axiom_context 四件。
- LSE-01 排他：同 branch 至多一张未归还的租约。
- LSE-02 基线钉死：签约当场把基线提交、持有者、签约时间一并钉死（钉 commit，不只钉分支名）。
- LSE-03 漂移即滞涨：主分支比基线前进过阈值即滞涨。
- LSE-04 到期三态：滞涨又没续约即到期；到期只有三种处置（auto_clean／human_decide／clean）。
- LSE-05 归还完整：验收、合并、清场、账行四样齐了才算归还（执法面＝taskbook collect 的机械合并收尾）。
- LSE-06 押金：在手租约数不许超过押金上限。
- 册内零数值：阈值与上限都是自由变量，参数全住政策件。

## 三、政策件（判据面）

- 判据住 core/law/lease-policy.toml：态闭集（sealed／active／stale／expired／returned）＋事件闭集（四型）＋参数（漂移阈值、押金上限、墙钟口径可选默认关）＋扫场三态＋接线＋租约账字段闭集。
- py/lease.py 只求值：闭集、阈值、处置、字段、账路全部现读政策件；代码零私设规则。
- 装载即验：缺段／越闭集／坏类型一律拒载（fail-closed，不猜默认值）。

## 四、租约账与接线

- 账住 core/law/lease.ndjson：只追加＋哈希链，四事件型；字段闭集现读政策件；篡改中间行必被链验抓住。
- 与任务书运行账的关联：租约行带 run_id，两账各自独立、字段互指。
- 接线住 py/taskbook.py：dispatch 建场成功落 sealed 行（带基线 commit 与 run_id）；collect 合并成功落 returned 行；collect 红或中止不落（租约保持非终态，下趟 sweep 会现形）。
- 归还行只由 collect 落（close 五绿在 collect 手里）；扫场只判到期。

## 五、扫场三态与只报不执

- 三态判定：工地不在盘＝auto_clean；工地在盘且分支未合＝human_decide；已合未拆＝clean。
- 只报不执是红线：报告模式一件东西都不动、不写账；--fix 才动，且只走既有 git 通道（git worktree prune／git worktree remove／git branch -d）。
- human_decide 类永不动、永不落行——机器不替人决分叉。

## 六、边界

- 不 push、不 sign（本件待签）；不实现罚则（立式候批）；不实现心跳与 pid 探针（前人有，我们工地进程模型不同，候真需要再议）。
- 租期计量采「主分支前进提交数」为主，墙钟口径留参数位默认关。
- 本件不改既有门序与门数；租约工具非独立门（CLI 注册表 in_gates=false）。
- 冲突三态处置（同一内容让位／纯追加并集／真分叉退人）住 taskbook collect，本件引用不重立。
- 自报叙述随批补笔（core/law/agents-template.toml）：叙述里不写死本数（册数由渲染时现抽，地图段机械渲）——原「六本模型书」改为「模型书与材料册」。

来源：2026-11-16 租约立法批（分支 law/lease）——用户裁定原话「租约按照你的建议开始施工」；前人实现 sih-engine lease.rs 及其 SPEC-018/020/027 只读参照；签发人与日期见提交信息。
