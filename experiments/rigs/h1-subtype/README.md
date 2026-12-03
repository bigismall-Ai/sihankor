# H1 种类子类型（id→content）回归闸

本目录钉住 H1 批（2026-12-03，用户裁定「id 是引用，content 是值；引用可以取值当值用（单向），值不能当引用」）的验收面。

## 基线来源

`baseline/*.lean` 是 **G2 泛型改造回归基线**（分支 `chore/generic-baseline`，提交 `6e7a08d`；原目录
`experiments/rigs/generic-baseline/lean/`）的 14 件逐字节副本，sha256 与 G2 的 `READINGS.md` 一致。
复制到本目录只为让闸可独立复跑；原件未改动。

## 一键跑

```bash
env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 experiments/rigs/h1-subtype/check_h1.py
env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 experiments/rigs/h1-subtype/fixture_check.py
```

`check_h1.py` 的判据：

1. 重跑 `py/lean_sketch.py --all --semantic`，读末行 JSON；
2. **受影响的书由脚本现算**：`books[书].coercions > 0` 才算受影响，允许与基线不同；
   `coercions == 0` 的书必须逐字节相同（不人肉挑）；
3. 总降级数必须 < 39（G2 基线读数）；
4. 任何一本书 `exit != 0` 或 `red > 0` 即失败（不许新增错误）。

`fixture_check.py` 用真符号造两例：

- 正例 `appears(hash(id), Raw)`：`hash` 吃 content、实得 id → 必须 typed、记 coercion、Lean 真接受；
- 负例 `committed(Raw)`：`committed` 吃 id、实得 content → 必须 fallback（错误 `content vs id`），证明方向没被放宽成双向。
