# 司衡仓（sihankor）

> 公式是唯一说了算的东西；代码只是执法；人话只是解释；一切实测对不上的法，按制度回炉。

一句话定位：数学模型驱动的法源与执法面——判据住法源侧数据件，代码只求值；模型书与材料册经潮汐事务（tide-poc）入册、渲染、自检；账本与生成物由工具随批重渲。

## 目录导览

| 目录 | 内容 |
|---|---|
| `core/` | 法源根。`core/law/` 住公理册（`axioms/`）、裁定（`rulings/`）、词册、政策、模板、注册表、铭牌；`core/mathematical-model/` 住模型书与材料册；`core/paths.toml` 是位置键表 |
| `toolkit/devices/` | 设备本位。每台设备一个目录，代码在 `<设备>/src/`，登记面是 `toolkit/registry.toml` |
| `engine/` | 引擎。`engine/runtime/` 是运行时，`engine/kernel/` 是真机内核 |
| `py/` | 引导件与仓务总台（`desk_wake`／`desk_gateway` 等）；统一入口 `sih` 也在此 |
| `generated/` | 生成物面（勿手改）。模型身份、Lean 骨架、自检报告、总览视图、手册等随批重渲 |
| `docs/` | 文档面。`ROADMAP.md`／`BACKLOG.md` 是规划冷档，其余为设计记录与运行手册 |
| `records/` | 记录根 |
| `tests/` | 仓内回归面（不变量、绊线、库自测） |

## 怎么读

1. 仓根 `AGENTS.md`——结构与红线入口（生成物，由 `sih guide --agents` 渲，模板住 `core/law/agents-template.toml`）。
2. `generated/handbook/HANDBOOK.md`——能力面／工具／法条／判据的机械投影（由 `sih handbook` 渲）。
3. `generated/view/index.html`——单文件模型总览（由 `sih view` 渲，含检索书节），人双击即可看。
4. 往下读法源：裁定正文在 `core/law/rulings/`，模型书在 `core/mathematical-model/`。

## 官方命令入口

统一入口是薄壳：读 `core/law/cli-registry.toml` 把命令原样转发给对应设备，壳里零私设规则。

```text
python3 sih                     # 无参即列全部命令
python3 sih view --check        # 重渲并与盘上逐字节比对（视图新鲜度）
python3 sih guide --check       # 注册表对盘、usage 机械抄、AGENTS 新鲜度、注入面抽针
python3 sih handbook --check    # 手册与现算逐字节一致
python3 sih tide-poc --hook     # 潮汐自检（钩子面）
```

提交门：`core.hooksPath` 指 `toolkit/devices/hookgate/hooks`；普通提交过门，缺核签包即拦。克隆后先设这一项再干活。

## 生成物与文档的边界

- **潮汐产出**：`generated/model/identities.tsv`、`generated/model/model-index.md`、`generated/selftest/` 由 `tide-poc` 渲染；`generated/lean/*.lean` 由 `lean-sketch` 渲染。
- **机械投影**：`AGENTS.md`（`sih guide --agents`）、`generated/handbook/HANDBOOK.md`（`sih handbook`）由提交门续鲜；`generated/view/index.html` 由 `sih view` 渲染。
- **静态文档**：`README.md`、`docs/ROADMAP.md`、`docs/BACKLOG.md` 及其他 `docs/*.md` 不纳入潮汐事务，也不随生成器自动更新，需随批人工对表。

## 红线

- 不手改 `generated/**`、`AGENTS.md`：生成物头注带源指纹，人改即下一次重渲对不上；改动走重渲（随批提交）。
- 判据住法源侧数据件（`core/law/`、`core/mathematical-model/`），代码只求值；改判据走法源（随裁定／签核），不走改码。
- 法源改动走入库通道（`intake`）与核签（`signoff`），不是改文件就算入册。
- 一切经仓务总台：设备之间零 import、零直呼；位置按键取（`core/paths.toml`），不写死。
- 文档只解释、不承重；证据以法源件与账本为准，不以本件或散文为准。
