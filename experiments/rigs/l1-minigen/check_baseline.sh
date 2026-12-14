#!/usr/bin/env bash
# L1 最小泛型（`set *`）逐字节回归闸。
#
# 做法：把改造前的基底提交（f21e382，本批未改动的 HEAD）导出到临时树，
# 在临时树里真跑 lean_sketch --all --semantic，再与本工作树的生成物逐件 cmp。
#   · 新册 ledger 不参与比对（改造前基线 14 件口径，用户 2026-12-03 工单）；
#   · 用了 `count(`／`declared(` 的书允许变（它们用了 `set *`）；
#   · 其余书必须逐字节相同，否则退出码 1。
# 用法（仓根）：bash experiments/rigs/l1-minigen/check_baseline.sh
#   0＝闸过；1＝不该变的书变了；2＝生成器自身跑挂。
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
BASE_COMMIT="f21e382"          # L1 施工前基底（master 同期树）
EXCLUDE="ledger"               # 新册不在 14 件基线内

cd "$ROOT" || exit 2
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "== 1/3 当前树重跑 =="
PATH="$HOME/.elan/bin:$PATH" \
  python3 sih lean-sketch --all --semantic >"$TMP/now.txt" 2>&1 || {
    echo "当前树 lean_sketch 跑挂："; tail -15 "$TMP/now.txt"; exit 2; }

echo "== 2/3 导出改造前基底 ${BASE_COMMIT} 并重跑 =="
mkdir -p "$TMP/base"
git archive "$BASE_COMMIT" | tar -x -C "$TMP/base" || exit 2
# 基底是搬家前布局的历史导出树（无根入口／无键表），按文件名定位它自带的生成器（不写死旧位路径）。
BASE_GEN="$(find "$TMP/base" -maxdepth 4 -type f -name 'lean_sketch.py' -not -path '*/.git/*' | head -1)"
[ -n "$BASE_GEN" ] || { echo "基底树找不到 lean-sketch 生成器"; exit 2; }
(cd "$TMP/base" && env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" \
  python3 "$BASE_GEN" --all --semantic >"$TMP/base.txt" 2>&1) || {
    echo "基底树 lean_sketch 跑挂："; tail -15 "$TMP/base.txt"; exit 2; }

echo "== 3/3 逐件比对（新册 ${EXCLUDE} 不参与）=="
same=0; changed=0; bad=0
for f in "$TMP/base/generated/lean"/*.lean; do
  name="$(basename "$f" .lean)"
  [ "$name" = "$EXCLUDE" ] && continue
  if cmp -s "$f" "$ROOT/generated/lean/$name.lean"; then
    same=$((same + 1)); echo "  [同] $name"
    continue
  fi
  changed=$((changed + 1))
  if grep -qE '(^|[^A-Za-z0-9_.])(count|declared)\(' \
       "$ROOT/core/mathematical-model/$name.toml"; then
    echo "  [变·用 set *，允许] $name"
  else
    echo "  [变·不用 set *，违规] $name"; bad=$((bad + 1))
  fi
done

echo "== 结果：相同 ${same} 件，变化 ${changed} 件（违规 ${bad} 件）=="
if [ "$bad" -ne 0 ]; then
  echo "FAIL：不用 \`set *\` 的书变了"
  exit 1
fi
echo "OK：不用 \`set *\` 的书逐字节不变"
exit 0
