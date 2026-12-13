# 提交闸改「薄壳＋判据真身」后变异登记随迁补记

签发人：moc（用户 2026-12-13「后面都是你代签就好了」授权 ZCode 代签，ZCode 代跑）。

本件是变异政策面（`core/law/mutation-policy.toml` 面「提交门」）的**落地补记**，照 `core/law/rulings/orphan-axiom-retirement-addendum.md` 的惯例另开补记，不回改任何已签正文。

## 一、为什么补

- R40-o2（提交 8a0ee39b／3e6190a2）把提交闸改成两件：`toolkit/devices/hookgate/hooks/pre-commit` 只剩一行转调（薄壳），八道判据搬进同目录 `gate-checks.sh`（判据只此一份）。
- 变异登记 `core/law/mutations/hookgate.mutations` 没有随迁：那条「提交闸在最后一行无条件失败」的变异，靶仍指薄壳，锚 `- exit 0` 已不在薄壳里。结果变异政策测试两例红（「`- ` 块在靶件内出现 0 次」；面「提交门」声明了变异证据却没有一条变异检出它）。
- 两例红在 gate-hardening 支尖 3e6190a2 单跑同红、在基 633c85dc 绿——是该支带进来的回归；该支的独立验收定向清单没带变异政策测试件，漏了（记档，定向清单从此固定带上它）。

## 二、怎么落（只动一处）

- `core/law/mutations/hookgate.mutations`：那条变异的**语义不变**（提交闸最后一行无条件失败，`- exit 0` → `+ exit 1`），靶件改指判据真身 `toolkit/devices/hookgate/hooks/gate-checks.sh`（该件里 `exit 0` 恰一处）；条目下说明靶件来历的注释同步补一句。
- `core/law/mutation-policy.toml` 不动（面「提交门」的证据路径仍是 `mutations/hookgate.mutations`，没有条数清点行要改）。

## 三、不放宽

- 每条变异仍须真被它声明的检出方检出（A1 真过）；变异的形态标准、变异政策的测试判据一字不改；不许删条目来少管一面。
- 薄壳自身（转调那一行）要不要另立一条变异，本件不裁——一个“放行一切”的闸靠它自己是检不出自己的，得另找检出方，留到提交闸收尾批另议。

来源：R40-INT3 合并单树外复核读数（ZCode 读数 R615）；`toolkit/devices/hookgate/hooks/pre-commit`、`hooks/gate-checks.sh`；`core/law/mutation-policy.toml` 第 153–155 行；先例 `core/law/rulings/npl03-07-retirement-landing.md`
