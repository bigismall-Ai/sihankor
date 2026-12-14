# 两张性质测试证书重钉指纹（axioms-pin-refresh）

签发人：moc（用户 2026-12-13「后面都是你代签就好了」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么重钉

- 搬家后证明文件内容变了、证书钉没跟着换：两张证据档证书都钉 `toolkit/devices/prop-tests/src/prop_tests.py` 的 sha256；该脚本在搬家（7758f4df）及后续重构（4ce09542、3f9ffbf4、01462cc1 等）后内容已变，sha256 从钉时值漂到现值，证书门按「hash 与文件现内容一致」判红、`check` 未跑（`not_run`）。
- AX-GLOSS 钉的是什么：`prop_tests.py` 里的 AX-GLOSS 测试族（`selector = "AX-GLOSS"`），可测律「hash(pair(Phi, G)) = hash(Phi)」——人话不进指纹；证据档，非形式证明。
- AX-LEX 钉的是什么：同一共享脚本里的 AX-LEX 测试族（`selector = "AX-LEX"`），可测律「∀ x . registered(x) → terms(x) ⊆ W」——词面函数读法；证据档，非形式证明。
- 两族同住一份共享脚本，脚本一改即同批全部重挂（按 `core/law/axioms/CERTIFICATE-SCHEMA.md` 证据档条「多族共享脚本则同批全部重挂」）。

## 二、重钉前后读数（逐张）

- 取值只走设备：`python3 sih certificates --print-hash toolkit/devices/prop-tests/src/prop_tests.py` → `sha256:01790afb90ca4bd29358a353024a5d6d8158f0fd4084e6c4a1bc4a0870e2ac3a`。
- AX-GLOSS：改前证书钉 `sha256:522244e6eb4bbcfd4613abfe09c167b91b490eca9b1ec336f496f30d40e8e903`，`hash_matches=False`、`check_status=not_run`（红）；改后钉 `sha256:01790afb90ca4bd29358a353024a5d6d8158f0fd4084e6c4a1bc4a0870e2ac3a`，证书门 PASS。
- AX-LEX：改前证书钉同一旧值，`hash_matches=False`、`check_status=not_run`（红）；改后钉同一新值，证书门 PASS。
- 只改 certificate.hash 一处字段值，provenance 其余字段一字不动（按 CERTIFICATE-SCHEMA「重新证明（换证明器或重写证明文件、语句未动）：只更新 hash」款，不算指纹变更、无须 rebase）。
- 其余 44 张证书改前改后逐张红绿相同（42 绿；CONV-07／CONV-01 两张照旧红，见三）。

## 三、不在本件范围（CONV-01／CONV-07，分析档）

- 本件只重钉两张性质测试证据档证书（AX-GLOSS、AX-LEX），不碰分析档公式级证书 CONV-01／CONV-07；这两张不在本件点名件内。
- 本机确有离线 mathlib 共享缓存（`~/.cache/sihankor/lean/mathlib/6fbccd97db20586f/packages`，mathlib build 8656 个 olean），但官方装配脚本 `experiments/rigs/mathlib_cache/setup_shared_cache.sh` 仍按搬家前路径取 `lean/analysis`（脚本第 70 行），搬家后分析档工作区在 `core/formal/lean`，脚本按现状不认这棵树——该脚本不在本件点名件内，不动它。
- 工具链对表：分析档 lakefile 钉的 lean-toolchain 是 v4.35.0，本批证书门按 v4.36.0 置 PATH；两档不一致时分析档不认共享缓存产物，故按本批口径 CONV-01／07 仍如实记 `env_missing`（未验、非证明失败），留后续批次按搬家后路径与工具链对口处理。

## 四、如实记

- 起草出自本单（R40-W7-wrap 收尾小批一），ZCode 签前逐条复核。银标口径：读数与起草者一致，非与用户逐条核过。
- 出处逐条：证书四格与 `hash` 语义见 `core/law/axioms/CERTIFICATE-SCHEMA.md`「验货门」「证据档」两节；hash 取值写法见 `core/law/rulings/lean-gate.md` §三（取 `--print-hash` 值、写进 toml 后提交）；改前改后读数为本批设备实跑输出（`python3 sih certificates`）；「为何漂」的提交链为 `git log` 现查。置信度：读数字面复核，高；提交链，高；「不在本件范围」的边界取自工单口径，高。
- 签发：ZCode 代签（`ruling sign`），随本批提交入册。
- 后续（R40-W7-lean，2026-12-14）：缓存脚本第 70 行已改经键取分析档现址，按分析档钉的 v4.35.0 跑证书检查 46 张全过——第三节所说 CONV-01／07 的 env_missing 已消，见 `core/law/rulings/lean-cache-script-repoint.md`。

来源：本单（ZCode 发 R40-W7-wrap 收尾小批一）起草，设备实跑读数对表。
