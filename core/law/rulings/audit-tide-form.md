# 审计、潮汐、公式位 下挂迁移

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- `audit`：动作与对象分开，`audit.run(tide.process)` 与 `audit.process`。
- `tide`：一次运行与整体过程分开，`tide.run(x)` 与 `tide.process`。
- `F` 一字母三用：格式域（ONT-01）改名 `Fmt`；公式变量改小写 `form`；按视图取公式用 `form.of(v)`。

## 二、映射

- ONT-01：`(In : I → F)`／`(Out : I → F)` → `Fmt`。
- NPL-06：`audit(tide)` → `audit.run(tide.process)`。
- AUD-01：`readonly(audit)`／`idempotent(audit)` → `audit.process`。
- THM-02：`tide(x)` → `tide.run(x)`。
- RT-01／RT-05／RT-06：变量 `F` → `form`；RT-03：`F(v)` → `form.of(v)`。

## 三、波及

- 8 条公式身份变：AUD-01、NPL-06、ONT-01、RT-01、RT-03、RT-05、RT-06、THM-02。
- 逐条申报见 `core/law/rebases/audit-tide-form.toml`；其余 36 条不动。

## 四、边界

- `form` 是变量名不是符号；符号表只收 `form.of` 与 `Fmt`。
- 本批只改名，不改语义；见证与断言不动。

来源：2026-10-22 用户裁定（全量迁移继续；一名一义，名词单数，动词下挂）。
