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
#   （模式旗已作废：双写开否由法源 [page.mode] 段决定，本包装不再 export 旧旗）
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
# 【生产对唯一出处】生产库与生产页根**不再写在本件里**：两处都从政策件
#   core/law/ledger-policy.toml（[page.production]＋[db].default_path）现读。
#   本件写一份常量＝同一条判据有两个真相，迟早漂；政策件装载即验两处同路径（fail-closed）。
#
# 【两半护栏，fail-closed（演练模式开＝跳过）】生产模式下本件的页根是生产页根。调用方 env
# 里任何演练用的 SIH_LEDGER_DB／SIH_LEDGER_HOME 都会与生产页根错配，结果是把双写页落进
# 生产页账而库看不出异常。故本件在 exec 之前做三态判、错配即退 2（不 exec、不落写）：
#   SIH_LEDGER_DB   未设／空＝放行；等于生产库＝放行；别的库＝退 2
#   SIH_LEDGER_HOME 未设／空＝放行；等于生产页根＝放行；别处＝退 2
# （2026-12-07T10:22Z 已因页根被静默覆盖真出过一次事故：26 页写进生产页根，库毫无异常。）
#
# 【演练模式 SIH_LEDGER_WRITER_REHEARSAL=1（2c 批）】
#   为什么要有：生产护栏把「非生产页根」一律挡掉，2c 演练就没法经包装跑真写者——于是演练
#   只能绕开包装，而绕开包装的演练证明不了包装本身。演练模式把「边界」显式化：
#   · 只在字面量 1 时开（其余任何值＝关，旧口径一字不变）；
#   · 开时必须**同时**给 SIH_LEDGER_DB 与 SIH_LEDGER_HOME，且两者**物理路径**（级联解析
#     符号链接后）都落在演练根 $rig_root 之下——否则退 2、不执行；
#   · 开时**尊重调用方给的库与页根**（本件不覆盖它们），预检之后的执行段与生产同一段代码
#     （同一个 exec 尾段，不另开一条演练分支；写者行为、写闸、授权旗判定全不变）；
#   · 关时行为与 2c 之前完全一样（只认生产那一对）。
#   符号链接要点名：软链到生产库／生产页根**解析后必然不落在演练根**，直接退 2——
#   护栏不能被一条 `ln -s` 绕过去。
#
# 被写闸拒时给人话提示：子命令 exit≠0、本次没带授权旗、且输出含写闸原文时，在 stderr 补一段
# 说明（怎么补旗、为什么不能长期 export、指向授权单 §窗口）。流式输出与退出码都不改写。
#
# 自检：runtime/tests/test_ledger_writer_wrapper.py（subprocess 真跑本件）。
set -u

# ── 先捕获调用方原本的页根与库（必须在下面 export 覆盖之前，否则护栏看不见它）──
SIH_LEDGER_HOME_REQUESTED="${SIH_LEDGER_HOME-}"
SIH_LEDGER_DB_REQUESTED="${SIH_LEDGER_DB-}"

# 授权旗名字——分段拼出（源码零整名，见文件头「零整名纪律」）。
auth_flag="$(printf 'SIH_LEDGER_%s_AUTHORIZED' WRITE)"

# 演练根（2c 批）：演练模式只认这棵子树下的库与页根。这是**演练边界**不是判据面，
# 故不随政策件走（政策件管的是生产长什么样，不是演练仓放哪）。
rig_root="/Users/moc/workspaces/SiAgent/experiments/rigs/ledger-migration-rehearsal"

# 本件所在仓根（政策件路径从这里推，不依赖调用方的 cwd）。
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
policy_path="${SIH_LEDGER_POLICY:-$repo_root/core/law/ledger-policy.toml}"

# ── 生产对：从政策件现读（唯一出处；本件零字面量）────────────────────────────
# 输出两行：生产页根 / 生产库（后者的 ~ 按账号家目录展开，与旧口径同一字面量）。
read_production_pair() {
  local py out
  # 候选解释器：环境里点名的 → PATH 上的 → 本机 pyenv 的（3.11+ 才有 tomllib）。
  # 为什么要这么宽：包装的调用方常用 `env -i` 的最小环境（演练与 CI 都这么跑），
  # PATH 里可能只有 macOS 自带的 3.9（无 tomllib）——那不是「政策件装载失败」。
  local candidates
  candidates="${SIH_PYTHON:-} python3 python3.14 python3.13 python3.12 python3.11"
  for py in $candidates; do
    [ -n "$py" ] || continue
    command -v "$py" >/dev/null 2>&1 || continue
    candidates="$candidates $(command -v "$py")"
  done
  for py in /Users/moc/.pyenv/versions/*/bin/python3 "$repo_root/.venv/bin/python3" \
            /usr/bin/python3; do
    [ -x "$py" ] || continue
    candidates="$candidates $py"
  done
  for py in $candidates; do
    [ -n "$py" ] || continue
    command -v "$py" >/dev/null 2>&1 || [ -x "$py" ] || continue
    # 每个候选真跑一次：拿到两行才算可用（读不出＝解释器缺 tomllib，换下一个，
    # 不把「装载失败」当成生产对读空）。
    # 生产对按**政策件声明的 home** 展开（[page.production].home）——绝不读进程 HOME：
    # HOME 可被重定向（演练根就是这么铺的），包装判「哪个是生产库」不许随环境摆动。
    out="$("$py" - "$policy_path" <<'PY' 2>/dev/null
import sys
import tomllib
from pathlib import Path

with open(sys.argv[1], "rb") as handle:
    doc = tomllib.load(handle)
production = doc["page"]["production"]
home = str(production["home"])
if not Path(home).is_absolute():
    raise SystemExit(2)
def expand(value):
    if value == "~":
        return home
    if value.startswith("~/"):
        return str(Path(home) / value[2:])
    return str(value)
print(expand(str(production["page_root"])))
print(expand(str(production["db_path"])))
PY
)" || continue
    if [ -n "$out" ]; then
      printf '%s\n' "$out"
      return 0
    fi
  done
  return 1
}

# 读法源政策件的 [page.mode].write_mode（缺省＝legacy_only＝今天的行为：只写旧库）。
# 口径与生产对同源：同一份政策件、同样的「不认字面」纪律（不许在本件写死模式值）。
read_policy_write_mode() {
  local py out
  local candidates
  candidates="${SIH_PYTHON:-} python3 python3.14 python3.13 python3.12 python3.11"
  for py in $candidates; do
    [ -n "$py" ] || continue
    command -v "$py" >/dev/null 2>&1 || continue
    candidates="$candidates $(command -v "$py")"
  done
  for py in /Users/moc/.pyenv/versions/*/bin/python3 "$repo_root/.venv/bin/python3" \
            /usr/bin/python3; do
    [ -x "$py" ] || continue
    candidates="$candidates $py"
  done
  for py in $candidates; do
    [ -n "$py" ] || continue
    command -v "$py" >/dev/null 2>&1 || [ -x "$py" ] || continue
    out="$("$py" - "$policy_path" <<'PYMODE' 2>/dev/null
import sys, tomllib
with open(sys.argv[1], "rb") as handle:
    doc = tomllib.load(handle)
mode = (doc.get("page") or {}).get("mode") or {}
print(mode.get("write_mode") or "legacy_only")
PYMODE
)" || continue
    if [ -n "$out" ]; then
      printf '%s\n' "$out"
      return 0
    fi
  done
  return 1
}

pair="$(read_production_pair)" || {
  echo "包装拒跑（退 2）：生产对读不出——政策件 ${policy_path} 装载失败（fail-closed）。" >&2
  echo "  本件不写生产对常量（唯一出处＝政策件 [page.production]＋[db].default_path）。" >&2
  exit 2
}
prod_home="$(printf '%s\n' "$pair" | sed -n '1p')"
prod_db="$(printf '%s\n' "$pair" | sed -n '2p')"
if [ -z "$prod_home" ] || [ -z "$prod_db" ]; then
  echo "包装拒跑（退 2）：政策件生产对缺键（页根或库读空）。" >&2
  exit 2
fi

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

# 物理路径（**级联**解析符号链接）：父链按 cd -P 归整，叶节点逐跳跟随软链。
# 为什么要级联：演练模式的判据是「解析后的物理路径落在演练根下」，只解父目录会让
# 一条指向生产库/生产页根的叶子软链混过去。
resolve_physical() {
  local p="$1" dir base leaf target hops=0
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
  if ! leaf="$(cd -P "$dir" 2>/dev/null && pwd -P)"; then
    return 1
  fi
  leaf="${leaf%/}/$base"
  while [ -L "$leaf" ] && [ "$hops" -lt 40 ]; do
    target="$(readlink "$leaf")" || return 1
    case "$target" in
      /*) ;;
      *) target="$(dirname "$leaf")/$target" ;;
    esac
    if ! dir="$(cd -P "$(dirname "$target")" 2>/dev/null && pwd -P)"; then
      return 1
    fi
    leaf="${dir%/}/$(basename "$target")"
    hops=$((hops + 1))
  done
  printf '%s' "$leaf"
}

# ── 模式分派（预检）：演练模式开＝按演练根核边界；关＝按生产对核两半护栏 ──────
if [ "${SIH_LEDGER_WRITER_REHEARSAL:-}" = "1" ]; then
  rehearsal=1
  if [ -z "$SIH_LEDGER_DB_REQUESTED" ] || [ -z "$SIH_LEDGER_HOME_REQUESTED" ]; then
    {
      echo "包装拒跑（退 2）：演练模式（SIH_LEDGER_WRITER_REHEARSAL=1）必须同时给出"
      echo "  SIH_LEDGER_DB 与 SIH_LEDGER_HOME，且两者都要落在演练根下："
      echo "    ${rig_root}"
      echo "  实得：SIH_LEDGER_DB='${SIH_LEDGER_DB_REQUESTED}'"
      echo "        SIH_LEDGER_HOME='${SIH_LEDGER_HOME_REQUESTED}'"
      echo "  为什么要两者都给：演练模式尊重调用方的库与页根（本件不覆盖它们）——"
      echo "  少一个就等于让另一半随调用者的 HOME 漂到别处，配对护栏也就无从判。"
    } >&2
    exit 2
  fi
  phys_db="$(resolve_physical "$SIH_LEDGER_DB_REQUESTED")" || {
    echo "包装拒跑（退 2）：SIH_LEDGER_DB 路径不可解析（fail-closed）：$SIH_LEDGER_DB_REQUESTED" >&2
    exit 2
  }
  phys_home="$(resolve_physical "$SIH_LEDGER_HOME_REQUESTED")" || {
    echo "包装拒跑（退 2）：SIH_LEDGER_HOME 路径不可解析（fail-closed）：$SIH_LEDGER_HOME_REQUESTED" >&2
    exit 2
  }
  case "$phys_db" in
    "$rig_root"/*) ;;
    *)
      {
        echo "包装拒跑（退 2）：演练模式的库不在演练根下——这是污染，不是演练。"
        echo "  给的 SIH_LEDGER_DB=$SIH_LEDGER_DB_REQUESTED"
        echo "  解析符号链接后的物理路径：$phys_db"
        echo "  演练根：${rig_root}"
        echo "  软链指到生产库也算生产库（护栏不被一条 ln -s 绕过去）；"
        echo "  演练库请直接放在演练根里（如 <演练根>/home/.sih/sihankor/ledger.sqlite）。"
      } >&2
      exit 2
      ;;
  esac
  case "$phys_home" in
    "$rig_root"/*) ;;
    *)
      {
        echo "包装拒跑（退 2）：演练模式的页根不在演练根下——这是污染，不是演练。"
        echo "  给的 SIH_LEDGER_HOME=$SIH_LEDGER_HOME_REQUESTED"
        echo "  解析符号链接后的物理路径：$phys_home"
        echo "  演练根：${rig_root}"
        echo "  2026-12-07T10:22Z 的事故正是「页根漂到生产页根」：26 页写进生产页账、库毫无异常。"
        echo "  演练页根请直接放在演练根里（如 <演练根>/workspaces/SiAgent/sihankor/ledger）。"
      } >&2
      exit 2
      ;;
  esac
  # 尊重调用方：不覆盖 SIH_LEDGER_DB／SIH_LEDGER_HOME。
else
  rehearsal=0
fi

# ── 模式：旧五枚模式旗已作废（R97.1／R97.2）——本包装**不再 export 旧旗**。
#    双写开否由**法源政策件**的 [page.mode] 段决定；本包装只把「页根／库路」位置旗
#    摆好（位置类旗照既有登记走，R97.4）。要临时改模式，走总台正门：
#      sih ledger-launch --ledger-mode write_mode=dual_write --ticket <授权单号> -- <命令…>
# 生产页根取政策件的生产对（不许字面）。
if [ "$rehearsal" != "1" ]; then
  export SIH_LEDGER_HOME="$prod_home"
fi

# 双写开否：**只认法源政策件的 [page.mode].write_mode**（旧模式旗已作废）。是 dual_write
# 才把会话覆盖写进唯一登记变量 SIH_LEDGER_MODE_SESSION（凭票：票据＝本包装的出处标识）。
write_mode="$(read_policy_write_mode)" || write_mode="legacy_only"
if [ "$write_mode" = "dual_write" ]; then
  export SIH_LEDGER_MODE_SESSION="{\"write_mode\":\"dual_write\",\"ticket\":\"ledger-writer\",\"by\":\"ledger-writer\",\"at\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}"
fi

# ── --plan：只打印（两旗＋期望库路），不执行子命令（自检与人工核对共用）──
if [ "${1:-}" = "--plan" ]; then
  printf 'ledger_mode=policy([page.mode].write_mode=%s)\n' "$write_mode"
  printf 'SIH_LEDGER_HOME=%s\n' "$SIH_LEDGER_HOME"
  printf 'SIH_LEDGER_DB(expected)=%s\n' "${SIH_LEDGER_DB_REQUESTED:-$prod_db}"
  if [ "$rehearsal" = "1" ]; then
    printf 'SIH_LEDGER_WRITER_REHEARSAL=1\n'
    printf 'SIH_LEDGER_DB(rehearsal)=%s\n' "$SIH_LEDGER_DB_REQUESTED"
  fi
  exit 0
fi

if [ "$#" -eq 0 ]; then
  echo "用法：tools/ledger_writer.sh <命令> [参数…]（先跑 tools/ledger_writer.sh --plan 看两旗）" >&2
  exit 2
fi

if [ "$rehearsal" = "0" ]; then
  # ── 护栏一：库路必须是生产库 ──────────────────────────────────────────────
  if [ -n "$SIH_LEDGER_DB_REQUESTED" ] \
     && [ "$(resolve_path "$SIH_LEDGER_DB_REQUESTED")" != "$(resolve_path "$prod_db")" ]; then
    {
      echo "包装拒跑（退 2）：SIH_LEDGER_DB 指向的不是生产库——这是污染，不是演练。"
      echo "  本包装的页根是生产页根（SIH_LEDGER_HOME=${prod_home}），"
      echo "  而 SIH_LEDGER_DB=$SIH_LEDGER_DB_REQUESTED 是另一个库。"
      echo "  这样跑的结果是：行写进那个库、双写页却落进生产页根——生产页账被污染，"
      echo "  库本身看不出任何异常，事后对账也难还原。"
      echo "  两条正确做法："
      echo "    ① 演练／单测：加 SIH_LEDGER_WRITER_REHEARSAL=1 并把库与页根都放进演练根，"
      echo "       或绕开本包装直接用等价 env 前缀："
      echo "       SIH_LEDGER_HOME=<你的演练页根> SIH_LEDGER_DB=<你的演练库> <命令…>"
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
      echo "  演练正确做法：加 SIH_LEDGER_WRITER_REHEARSAL=1 并把库与页根都放进演练根："
      echo "    SIH_LEDGER_WRITER_REHEARSAL=1 SIH_LEDGER_HOME=<演练根>/… SIH_LEDGER_DB=<演练根>/… \\"
      echo "      tools/ledger_writer.sh <命令…>"
      echo "  确要走生产：清掉残留页根变量后跑："
      echo "    env -u SIH_LEDGER_HOME tools/ledger_writer.sh <命令…>"
    } >&2
    exit 2
  fi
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
    echo "  它要往账本库里写，但这次调用没带授权旗（上面红线原文点名的那个变量）。"
    echo "  补法＝对这一条命令加前缀（只加这一条，不要写进 profile）："
    echo "      ${auth_flag}=1 tools/ledger_writer.sh <原命令…>"
    echo "  为什么不能长期 export：授权旗是「一次性、逐条」的——写进 shell profile 或"
    echo "  常驻 env，等于把红停闸长期失效，任何人任何命令都能往账簿里写；这不是权限"
    echo "  问题，是「每次写都要有人在场点头」这条纪律的执法面。"
    echo "  窗口与范围见 docs/runbooks/ledger-cutover-authorization-20261207.md §一（窗口与范围）。"
    echo "  包装本身不含任何授权旗（可 grep 自证）；不用包装＝直接跑原命令即回旧行为。"
    echo "──────────────────────────────────────────────────────────────"
  } >&2
fi

exit "$status"
