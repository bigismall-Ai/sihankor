#!/bin/sh
# 页根注入件的壳（R126.1）——只读解析器，零写面。
#
# 用法：sh tools/ledger_page_root.sh [--policy <法源件路径>]
#   stdout：页根一行（法源 core/law/ledger-policy.toml 的 [page.production].page_root，
#           按**声明的 home** 展开——绝不读进程 HOME）；旧路形态＝静默（stdout 空）。
#   stderr：明报红（取不到／环境值不一致）——原样透传给调用方（不许被壳吃掉）。
#   退出码：0＝有页根（或旧路形态静默）／2＝取不到页根／3＝环境值与法源不一致。
#
# 为什么要有壳：钩子与包装器是 sh 面，解析逻辑住在 py/ledger_page_root.py（唯一实现）——
# 壳只负责找一台有 tomllib 的解释器并转发（读法照 tools/ledger_writer.sh 的先例：
# 解释器候选要宽——调用方常用 env -i 的最小环境）。
set -u
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo_root" || exit 2

errfile="$(mktemp "${TMPDIR:-/tmp}/ledger-page-root.XXXXXX" 2>/dev/null || echo /tmp/ledger-page-root.$$)"

candidates="${SIH_PYTHON:-} python3 python3.14 python3.13 python3.12 python3.11"
for py in $candidates; do
  [ -n "$py" ] || continue
  command -v "$py" >/dev/null 2>&1 || continue
  candidates="$candidates $(command -v "$py")"
done
for py in "$repo_root"/.venv/bin/python3 /usr/bin/python3; do
  [ -x "$py" ] || continue
  candidates="$candidates $py"
done

for py in $candidates; do
  command -v "$py" >/dev/null 2>&1 || [ -x "$py" ] || continue
  # 每个候选真跑一次：拿到退出码 0／2／3 才算可用（读不出＝换下一个，
  # 不把「解释器缺 tomllib」当成「法源缺段」——两件红的修法不同）。
  out="$(PYTHONPATH="$repo_root/py" "$py" "$repo_root/py/ledger_page_root.py" "$@" 2>"$errfile")"
  status=$?
  case "$status" in
    0|2|3)
      [ -n "$out" ] && printf '%s\n' "$out"
      # 只有红（2／3）才把红话透传给调用方；绿时的留痕（求值 trace）不污染 stderr。
      if [ "$status" -ne 0 ] && [ -s "$errfile" ]; then
        cat "$errfile" >&2
      fi
      rm -f "$errfile" 2>/dev/null || true
      exit "$status"
      ;;
  esac
done

echo "[页根注入] 找不到能读政策件的 python（缺 tomllib）——红停，不退旧面。" >&2
rm -f "$errfile" 2>/dev/null || true
exit 2
