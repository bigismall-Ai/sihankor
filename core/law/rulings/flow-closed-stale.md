# 记录、合拢、陈旧 下挂迁移

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 凡「一条记录／一堆记录／一个值／一个判断」混用的名字，一律拆成点号下挂。
- 集合节点统一叫 `all`；判断节点叫 `test`；值节点叫 `value`；记录节点叫 `record`。
- 本批迁三族：flow、closed、stale；其余同名混用另案。

## 二、映射

- flow：TID-03 `flow(...)` → `flow.record(...)`；THM-01 `count(flow)` → `count(flow.all)`。
- closed：TID-05／TID-06 的判断 → `closed.test(x)`；TID-07 的值 → `closed.value`。
- stale：RT-05／RT-06 的判断 → `stale.test(F)`；THM-03 的值 → `stale.value`。

## 三、波及

- 9 条公式身份变：TID-03、TID-05、TID-06、TID-07、THM-01、THM-02、THM-03、RT-05、RT-06。
- 逐条申报见 `core/law/rebases/flow-closed-stale.toml`；其余 35 条指纹不变。

## 四、边界

- `audit`、`tide`、`edges`、`F` 也有混用，但不是「记录／集合」这一型，另案裁，本批不动。
- 本批只改名字，不改语义；见证与断言不动。

来源：2026-10-22 用户裁定（全量迁移，集合节点统一用 all）。
