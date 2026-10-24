# 结构性文本材料 · 材料册规格（法源侧承重配方）

用户口述不直接入库；入库的是归一化后的结构性文本材料（精矿）。
本件是回溯闭合模型（roundtrip-closure.toml）的对账对象，也是誊写员
（py/transcriber.py，铭牌 core/law/device-plates.toml）的落册配方——
断言怎么写、处置怎么流转，判据住本件，设备只执行。

材料正文住 core/mathematical-model/_material/claims.toml（数据件）；
本件住法源侧（core/law/），升级搬家自原 _material/SCHEMA.md
（RUL transcriber-v1 §一；旧址留一行指针注释）。

## 断言条目 schema

```toml
[[claim]]
id = "M-001"                # 编号，全局唯一
text = "落潮每条边都要回执。" # 一句一断言，禁复合句
terms = ["落潮", "回执"]     # 绑词册（core/law/terms.toml；RT-03 执法面对表）
disposition = "derived"     # derived / pending / rejected
derived_to = ["TID-04"]     # 炼成了哪些公式（derived 时必填）
note = "…"                  # 可选：出处与备注
```

## 四条硬规矩

1. 哈希打在规范格式上：字段排序、格式定死；两人誊同一番话应得同一份材料。
2. 誊写是判断：归一化由锚定设备誊写（誊写员 v1 纯机械），落地前人点头确认「这确实是我要说的」。
3. 处置台账是消费方：每条断言必有 disposition；无处置的断言即孤儿（在册、无消）。
4. 口述不入库：原始口述的冷档是会话记录本身；责任追溯靠事件（谁誊、哪场、何时点头），不靠内容拷贝。

## 处置状态机（RT-11／RT-12 执法）

- 三态：pending（待定）→ derived（已炼成，必带落点）／rejected（已弃）。
- RT-11（未签不得炼）：`disp.pending(m) ∧ ¬disp.signed(m) → ¬disp.derived(m)`——
  停在待定且无人签的断言，不得算已炼成。设备面执法：誊写员 --commit 落册一律 pending，
  转 derived 只走 --sign（人签，必带签名人）。
- RT-12（转移留痕）：`disp.move(m, p, d) → logged(disp.record(m, p, d))`——
  处置一挪就要留事件，事件可重放。设备面执法：每次 --sign 向
  core/law/material-events.ndjson 追加 logged 事件（append-only 哈希链、无时间戳无随机）；
  誊写员 --check 重放事件账对回 claims.toml 现态。

## 消费方

- RT-01：公式溯源指断言的规范格式哈希
- RT-02／RT-03／RT-04：覆盖、无走私、回指可解三项检查的对照基准（rt_check 执法）
- RT-05：新鲜度对照（材料版本 vs 公式溯源版本）
- RT-11／RT-12：处置状态机的两条公式本体

## 执法范围（当前）

存量公式全部有材料锚（誊写补齐批已清零，覆盖门 coverage.py 执法「新增公式缺材料或见证即红」），
不设永久豁免清单。经誊写员落册的断言走事件账（material-events.ndjson）；
誊写员建成前在册的存量断言不在事件账内（RUL transcriber-v1 §四限度）。
