# 孤儿公理退役批：AX-ORPHAN-DEMO 出册，孤儿检测改用内存夹具

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、退役决定

- AX-ORPHAN-DEMO 出册：删除 core/law/axioms/AX-ORPHAN-DEMO.toml。它不被任何公式的 axiom_context 引用，属「无人盯」的演示法条，按「每法有消费者」红线清出法源。
- 旧注接续不追改：RUL axiom-upgrade 的「演示孤儿，退役候裁定」按历史留痕保留，本裁定即该候裁的处置；BACKLOG「公理升格」节同批收口。

## 二、检测器夹具迁移

- 孤儿检测的正例不再占用真实法源条目：py/tide_poc.py 自测在内存里临时造 TMP-ORPHAN（与隐边假账同法），断言后即删；检测器「闸可杀」不变。
- 报告面只印现况：夹具撤除后重算 audit，末行「孤儿／隐边／死边」不再把自测假样本当盘况。

## 三、影响面与账目

- 零公式引用 → 零身份变化、零 rebase 申报；generated/model/identities.tsv 与 model-index.md 不动。
- 动公理命中 signoff-policy D3（axioms_changed）→ 处置 ruling：本裁定即授权件，不需 packet 档备签；提交门照跑 signoff check 台账红线。
- 重渲面：AGENTS.md（裁定 51→52）、generated/view/index.html（公理 9→8）、generated/model/kernel-vectors.json（公理 9→8、ctx_versions 512→256）；generated/selftest/ 随 tide-poc 重渲后与旧版逐字节相同。
- 改动清单：删 1 件（axioms/AX-ORPHAN-DEMO.toml）、改 1 件（py/tide_poc.py 自测夹具与报告面）、新增 1 件（本裁定）、重渲 3 件（AGENTS.md、view、kernel-vectors）、BACKLOG 收口。

## 四、验法

- python3 py/tide_poc.py 全绿，末行现况审计为 孤儿：[]｜隐边：[]。
- python3 py/gates.py 廿二道门全绿；python3 py/ruling.py check 零违例；python3 py/guide.py --check 新鲜。
- 负例仍可杀：自测 TMP-ORPHAN 与 TID-03→AX-GLOSS 两条坏样本必须各自被抓到（抓不到即红）。

来源：2026-11-07 会话（用户裁定：退役 AX-ORPHAN-DEMO；依 RUL axiom-upgrade「退役候裁定」接续处置）。
