# Lean 门禁接法

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、位置

- Lean 只进 CI，不进运行时（承 axiom-upgrade 的执法边界）。
- 版本钉死：仓根 `lean-toolchain` 写 `leanprover/lean4:v4.35.0`；升级须改此文件并全证书重跑。

## 二、机器

- 安装：CI 用 elan 官方脚本，缓存 `~/.elan`（约 3GB）；不把工具链入仓。
- 执行：`py/certificates.py` 扫 `core/law/axioms/*.toml` 的 provenance.certificate，逐张核四样：证明文件在、sha256 对、同名换后缀、axiom_id 对。
- 四样全过才原样跑 check 命令；退出码 0 为绿，任一红即整门红。

## 三、生成

- 证书 hash 不自动生成：人跑 `py/certificates.py --print-hash <file>` 取值，写进 toml 后提交。
- 防的是「证着 A 提交 B」：hash 与文件必须逐字对上，门禁不替你更新。

## 四、升级

- 改 lean-toolchain → 全证书重跑 → 红则修证明或降档为性质测试（证据档），不得静默摘证。

## 五、不做

- 不引 Mathlib：证明保持零依赖，首次构建才秒级。
- 运行时不调用 lean/lake；出现即红。
- 不做签名与透明日志：现阶段证书是证据，不是法律文书。

来源：2026-10-22 用户裁定（Lean 工具链 CI 接法）。
