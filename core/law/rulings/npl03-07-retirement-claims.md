# NPL-03／NPL-07 退役落地补记之二：材料断言 M-029／M-080 随退役

签发人：moc（用户 2026-12-13「后面都是你代签就好了」授权 ZCode 代签，ZCode 代跑）。

本件是 `core/law/rulings/npl03-07-retirement-landing.md` 的续补：R40-L2 实跑时提交闸第一道报出两处悬空——材料断言 M-029（「同口却判不了重，先当疑似。」derived_to NPL-07）与 M-080（「疑似判不准就交人裁，不许自动并。」derived_to NPL-03）。甲第六节乙案定 NPL-03／NPL-07 整条退役、「疑似→退人」这个悬置态不存在，故：

- M-029、M-080 两条材料断言随退役整条删除。
- M-080 后半句「不许自动并」不丢：甲第六节明写 NPL-09 `merge(i,j) ⟺ dup(i,j)` 与 NPL-08 `coexist(i,j) ⟺ admit(i) ∧ admit(j) ∧ ¬dup(i,j)` 已蕴含 `coexist(i,j) → ¬merge(i,j)`，不另立断言。
- 其余材料断言一字不动；不改甲、不改前一件补记的任何结论。

来源：R40-L2 施工实跑（ZCode 读数 R592）；`core/mathematical-model/_material/claims.toml` M-029／M-080；`core/law/rulings/device-identity-by-mount.md` 第六节。
