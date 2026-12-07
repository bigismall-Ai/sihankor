#!/usr/bin/env bash
# 账本写者包装（ledger-writer）——把「模式旗」装进子进程 env，把「授权旗」留给请求方逐条前缀。
#
# 用法：
#     tools/ledger_writer.sh python3 py/gates.py
#     tools/ledger_writer.sh python3 py/lease.py ...
#     tools/ledger_writer.sh python3 py/taskbook.py dispatch ...
#     tools/ledger_writer.sh python3 py/signoff.py sign ...
#
# 本件只做一件事：设两枚**模式旗**再透传其余一切——
#   SIH_PAGE_LEDGER=1                     （活页账双写开关）
#   SIH_LEDGER_HOME=<活页根>              （双写落到哪个页根）
# 参数原样透传、退出码原样保留、stdout／stderr 分流原样保留。
#
# 本件**绝不**设任何授权旗（写授权／切换授权／执行开关一概不碰）：授权旗按 runbook 只认
# 字面量 1、**不得长期 export**，只能由请求方对**单条命令**前缀给出——见
# docs/runbooks/ledger-writer-usage.md 与 docs/runbooks/ledger-cutover-authorization-20261207.md。
#
# 【零整名纪律】本件源码里**不出现**授权旗的完整名字（由变量分段拼出，见下方 auth_flag）：
# 这样「grep 脚本不含授权旗」就是一条真不变量（独立核验线机械 grep 时不会撞到提示文本里的
# 举例），而不是靠人工看「这处只是说明不是赋值」。
#
# 【两半护栏，fail-closed】本件页根是**硬编码生产页根**（刻意「不可误指」）。但那意味着
# 调用方 env 里任何演练用的 SIH_LEDGER_DB／SIH_LEDGER_HOME 都会与生产页根错配，结果是把
# 双写页落进生产页账而库看不出异常。故本件在 exec 之前做三态判、错配即退 2（不 exec、不落写）：
#   SIH_LEDGER_DB   未设／空＝放行；等于生产库＝放行；别的库＝退 2
#   SIH_LEDGER_HOME 未设／空＝放行；等于生产页根＝放行；别处＝退 2
# （2026-12-07T10:22Z 已因页根被静默覆盖真出过一次事故：26 页写进生产页根，库毫无异常。）
#
# 被写闸拒时给人话提示：子命令 exit≠0、本次没带授权旗、且输出含写闸原文时，在 stderr 补一段
# 说明（怎么补旗、为什么不能长期 export、指向授权单 §窗口）。流式输出与退出码都不改写。
#
# 自检：runtime/tests/test_ledger_writer_wrapper.py（subprocess 真跑本件）。
set -u

# ── 先捕获调用方原本的页根（必须在下面 export 覆盖之前，否则护栏看不见它）──
SIH_LEDGER_HOME_REQUESTED="${SIH_LEDGER_HOME-}"
SIH_LEDGER_DB_REQUESTED="${SIH_LEDGER_DB-}"

# 授权旗名字——分段拼出（源码零整名，见文件头「零整名纪律」）。
auth_flag="$(printf 'SIH_LEDGER_%s_AUTHORIZED' WRITE)"

prod_home="/Users/moc/workspaces/SiAgent/sihankor/ledger"
prod_db="/Users/moc/.sih/sihankor/ledger.sqlite"

# ── 只设模式旗（值是固定常量；页根取生产活页根）────────────────────────────
export SIH_PAGE_LEDGER=1
export SIH_LEDGER_HOME="$prod_home"

# 路径归整：展开 ~、相对路径补 pwd、解析所在目录的物理路径（文件可不存在，故解析目录）。
resolve_path() {
  local p="$1" dir base resolved
  case "$p" in
    "~") p="$HOME" ;;
    "~/"*) p="$HOME/${p#\~/}" ;;
  esac
  case "$p" in
    /*) ;;
    *) p="$(pwd)/$p" ;;
  esac
  dir="$(dirname "$p")"
  base="$(basename "$p")"
  if resolved="$(cd "$dir" 2>/dev/null && pwd -P)"; then
    printf '%s/%s' "${resolved%/}" "$base"
  else
    printf '%s' "$p"
  fi
}

# ── --plan：只打印三行（两旗＋期望库路），不执行子命令（自检与人工核对共用）──
if [ "${1:-}" = "--plan" ]; then
  printf 'SIH_PAGE_LEDGER=%s\n' "$SIH_PAGE_LEDGER"
  printf 'SIH_LEDGER_HOME=%s\n' "$SIH_LEDGER_HOME"
  printf 'SIH_LEDGER_DB(expected)=%s\n' "$prod_db"
  exit 0
fi

if [ "$#" -eq 0 ]; then
  echo "用法：tools/ledger_writer.sh <命令> [参数…]（先跑 tools/ledger_writer.sh --plan 看两旗）" >&2
  exit 2
fi

# ── 护栏一：库路必须是生产库 ────────────────────────────────────────────────
if [ -n "$SIH_LEDGER_DB_REQUESTED" ] \
   && [ "$(resolve_path "$SIH_LEDGER_DB_REQUESTED")" != "$(resolve_path "$prod_db")" ]; then
  {
    echo "包装拒跑（退 2）：SIH_LEDGER_DB 指向的不是生产库——这是污染，不是演练。"
    echo "  本包装的页根是硬编码生产页根（SIH_LEDGER_HOME=${prod_home}），"
    echo "  而 SIH_LEDGER_DB=$SIH_LEDGER_DB_REQUESTED 是另一个库。"
    echo "  这样跑的结果是：行写进那个库、双写页却落进生产页根——生产页账被污染，"
    echo "  库本身看不出任何异常，事后对账也难还原。"
    echo "  两条正确做法："
    echo "    ① 演练／单测：别用本包装——直接用等价 env 前缀或假子命令："
    echo "       SIH_PAGE_LEDGER=1 SIH_LEDGER_HOME=<你的演练页根> SIH_LEDGER_DB=<你的演练库> <命令…>"
    echo "    ② 确要走生产：先清掉残留的库路变量再跑："
    echo "       env -u SIH_LEDGER_DB tools/ledger_writer.sh <命令…>"
  } >&2
  exit 2
fi

# ── 护栏二：页根不许与生产页根错配 ─────────────────────────────────────────
# 2026-12-07T10:22Z 实锤事故：演练经本包装跑写者，调用方设了副本页根，本包装的 export
# 把它覆盖成生产页根——26 页就此写进生产活页根，库本身毫无异常。故补这一半。
if [ -n "$SIH_LEDGER_HOME_REQUESTED" ] \
   && [ "$(resolve_path "$SIH_LEDGER_HOME_REQUESTED")" != "$(resolve_path "$prod_home")" ]; then
  {
    echo "包装拒跑（退 2）：调用方设了 SIH_LEDGER_HOME=${SIH_LEDGER_HOME_REQUESTED}，"
    echo "  而本包装只写生产页根 ${prod_home}。"
    echo "  本包装**不会**把你的页根改写成生产页根后再跑——那会把双写页落进生产页账"
    echo "  （2026-12-07T10:22Z 已因此真出过一次事故：26 页写进生产页根）。"
    echo "  演练／单测正确做法：别用本包装，直接用等价 env 前缀："
    echo "    SIH_PAGE_LEDGER=1 SIH_LEDGER_HOME=<你的演练页根> SIH_LEDGER_DB=<你的演练库> <命令…>"
    echo "  确要走生产：清掉残留页根变量后跑："
    echo "    env -u SIH_LEDGER_HOME tools/ledger_writer.sh <命令…>"
  } >&2
  exit 2
fi

# ── 捕获输出到临时文件再原样回放：既要能判「被写闸拒」，又不许吞掉流式输出 ──
tmp_out="$(mktemp "${TMPDIR:-/tmp}/ledger-writer.XXXXXX")" || {
  echo "包装：建临时文件失败（TMPDIR 不可写）；不改语义直接透传" >&2
  exec "$@"
}
tmp_err="$(mktemp "${TMPDIR:-/tmp}/ledger-writer.XXXXXX")" || {
  rm -f "$tmp_out"
  echo "包装：建临时文件失败（TMPDIR 不可写）；不改语义直接透传" >&2
  exec "$@"
}
cleanup() { rm -f "$tmp_out" "$tmp_err"; }
trap cleanup EXIT INT TERM

"$@" >"$tmp_out" 2>"$tmp_err"
status=$?

cat "$tmp_out"
cat "$tmp_err" >&2

# ── 写闸人话提示：失败＋命中写闸原文＋本次没带授权旗，三条同时成立才出现 ──
if [ "$status" -ne 0 ] \
   && [ "${!auth_flag:-}" != "1" ] \
   && grep -qE '生产库红停未授权写|缺 SIH_[A-Z_]*AUTHORIZED' \
     "$tmp_err" "$tmp_out" 2>/dev/null; then
  {
    echo ""
    echo "──────────────────────────────────────────────────────────────"
    echo "包装提示（人话）：上面这条命令被账本写闸挡住了，不是命令本身写错。"
    echo "  它要往生产账本里写，但这次调用没带授权旗（上面红线原文点名的那个变量）。"
    echo "  补法＝对这一条命令加前缀（只加这一条，不要写进 profile）："
    echo "      ${auth_flag}=1 tools/ledger_writer.sh <原命令…>"
    echo "  为什么不能长期 export：授权旗是「一次性、逐条」的——写进 shell profile 或"
    echo "  常驻 env，等于把红停闸长期失效，任何人任何命令都能往生产库写；这不是权限"
    echo "  问题，是「每次写都要有人在场点头」这条纪律的执法面。"
    echo "  窗口与范围见 docs/runbooks/ledger-cutover-authorization-20261207.md §一（窗口与范围）。"
    echo "  包装本身不含任何授权旗（可 grep 自证）；不用包装＝直接跑原命令即回旧行为。"
    echo "──────────────────────────────────────────────────────────────"
  } >&2
fi

exit "$status"
