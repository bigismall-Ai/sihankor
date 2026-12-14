#!/usr/bin/env bash
# 共享 mathlib 包缓存装配器（幂等、可预演、失败自动回滚）——一个工作树只留小件，7.2 GB 包目录全工作树共用一份。
#
# 背景：lean/analysis 的 mathlib 预编译产物住 <worktree>/lean/analysis/.lake/packages，
# 默认每个工作树各一份；新开工作树就要重下 6.8 GB / 约 50 分钟。本脚本把该目录换成
# 指向「仓外共享缓存」的符号链接，构建产物仍按工作树本地落 .lake/build。
#
# 用法（必须用 bash 调用；用 sh 调用会在开头被拦下，不会半跑）：
#   experiments/rigs/mathlib_cache/setup_shared_cache.sh [--worktree DIR] [--shared DIR]
#                                                        [--seed-from DIR] [--verify] [--dry-run]
#   --worktree   目标工作树根（缺省＝本仓根／当前 git 工作树）
#   --shared     共享缓存根（缺省 $SIH_LEAN_CACHE 或 ~/.cache/sihankor/lean）
#   --seed-from  共享缓存为空时，从哪个已装好的 .lake/packages 克隆（缺省自动找同胞工作树）
#   --verify     装配后跑一次 lake build 并计时（失败即非零退出）
#   --dry-run    只做预检并打印将要做什么，不动盘（不建目录、不建锁、不改名、不建链）
#
# 幂等：缓存键＝lean-toolchain ＋ lake-manifest.json 的 sha256 前 16 位；同键已装配则零动作，
# 换键则仅换链接，旧键缓存保留（可回滚，不删）。
# 安全：先全量预检（种子、可写性、会不会覆盖）再动手；改名与建链失败自动回滚并打印恢复命令。
# 退出码：0＝装配好；1＝环境/参数问题（含预检不过，盘未动）；2＝装配后构建失败（仅 --verify）。
set -euo pipefail

# ---------- 0. 壳自检：必须是 bash，且不是 sh／POSIX 模式（不许半跑） ----------
if [ -z "${BASH_VERSION:-}" ]; then
  echo "setup-shared-cache: 必须用 bash 运行（当前 shell 不是 bash）" >&2
  echo "  改用：bash $0 ..." >&2
  exit 1
fi
if [ "${BASH_VERSINFO[0]}" -lt 3 ]; then
  echo "setup-shared-cache: bash 版本太老（${BASH_VERSION}），需要 bash >= 3" >&2
  exit 1
fi
if shopt -qo posix; then
  echo "setup-shared-cache: 检测到 POSIX/sh 兼容模式（通常是用 sh 调用本脚本）" >&2
  echo "  本脚本依赖 bash 特性；请改用：bash $0 ..." >&2
  exit 1
fi

SELF_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

die() { echo "setup-shared-cache: $*" >&2; exit 1; }
note() { echo "shared-cache: $*"; }

WORKTREE=""
SHARED_ROOT="${SIH_LEAN_CACHE:-$HOME/.cache/sihankor/lean}"
SEED_FROM=""
VERIFY=0
DRY_RUN=0

while [ $# -gt 0 ]; do
  case "$1" in
    --worktree) WORKTREE=${2:?--worktree 需要目录}; shift 2 ;;
    --shared)   SHARED_ROOT=${2:?--shared 需要目录}; shift 2 ;;
    --seed-from) SEED_FROM=${2:?--seed-from 需要目录}; shift 2 ;;
    --verify)   VERIFY=1; shift ;;
    --dry-run)  DRY_RUN=1; shift ;;
    -h|--help)  sed -n '2,30p' "$0"; exit 0 ;;
    *) die "不认识的参数：$1（--help 看用法）" ;;
  esac
done

if [ -z "$WORKTREE" ]; then
  if WORKTREE=$(git -C "$SELF_DIR" rev-parse --show-toplevel); then
    :
  else
    die "不在 git 工作树内，且未给 --worktree（上面是 git 的报错）"
  fi
fi
WORKTREE=$(cd -- "$WORKTREE" && pwd -P) || die "工作树不存在：$WORKTREE"
# 分析档现址经键取（core/paths.toml 的 formal_lean_workspace 键；同键 env 覆盖优先）——
# 搬家前的旧位不再写死（先例：硬编码拦截器本身即直读 core/paths.toml 键表、按键取位）。
# 取键函数：给一棵树根，读它自己的键表，回该树的现址（仓相对或绝对；取不到即非零）。
lean_ws_for() {
  python3 - "$1/core/paths.toml" formal_lean_workspace <<'PY'
import sys
import tomllib

path, key = sys.argv[1], sys.argv[2]
try:
    with open(path, "rb") as fh:
        doc = tomllib.load(fh)
except (OSError, ValueError) as exc:
    sys.exit(f"读不出键表 {path}: {exc}")
for row in doc.get("paths", []):
    if str(row.get("id") or "") == key:
        print(row["current"])
        break
else:
    sys.exit(f"键表里没有键 {key}")
PY
}

LEAN_WS="${SIH_FORMAL_LEAN_WORKSPACE:-}"
if [ -z "$LEAN_WS" ] && ! LEAN_WS=$(lean_ws_for "$WORKTREE"); then
  die "取不到分析档现址键 formal_lean_workspace（$WORKTREE/core/paths.toml）"
fi
case "$LEAN_WS" in
  /*) ;;
  *)  LEAN_WS="$WORKTREE/$LEAN_WS" ;;
esac
PKG_ROOT="$LEAN_WS"
[ -f "$PKG_ROOT/lake-manifest.json" ] || die "不是分析档工作树（缺 $PKG_ROOT/lake-manifest.json）"
[ -f "$PKG_ROOT/lean-toolchain" ] || die "缺 $PKG_ROOT/lean-toolchain"

# ---- 缓存键：工具链＋依赖锁的联合哈希（manifest 换 rev 必须换键，防旧产物冒充） ----
hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -c1-64
  else shasum -a 256 "$1" | cut -c1-64; fi
}
compute_key() {
  { hash_file "$PKG_ROOT/lean-toolchain"; hash_file "$PKG_ROOT/lake-manifest.json"; } \
    | hash_file /dev/stdin | cut -c1-16
}
KEY=$(compute_key)
[ -n "$KEY" ] || die "算不出缓存键（哈希工具异常）"
SHARED_KEY_DIR="$SHARED_ROOT/mathlib/$KEY"
SHARED_PKGS="$SHARED_KEY_DIR/packages"
LINK="$PKG_ROOT/.lake/packages"

# ---------- 1. 只读探测：现有链接/目录是什么状态 ----------
LINK_KIND=missing          # missing | symlink | dir
LINK_TARGET=""             # symlink 的原始 readlink 值
LINK_CUR_REAL=""           # symlink 解析后的真实目录（坏链为空）
if [ -L "$LINK" ]; then
  LINK_KIND=symlink
  LINK_TARGET=$(readlink "$LINK") || die "读不出链接目标：$LINK"
  if [ -d "$LINK" ]; then LINK_CUR_REAL=$(cd -P -- "$LINK" && pwd -P); fi
elif [ -e "$LINK" ]; then
  [ -d "$LINK" ] || die ".lake/packages 既不是目录也不是链接（是普通文件）：$LINK"
  LINK_KIND=dir
fi

SHARED_REAL=""
if [ -d "$SHARED_PKGS" ]; then SHARED_REAL=$(cd -P -- "$SHARED_PKGS" && pwd -P); fi

shared_has_mathlib() { [ -d "$SHARED_PKGS/mathlib" ]; }

# ---------- 2. 定计划（纯计算，不动盘） ----------
LOCAL_ACTION=none          # none | adopt | archive
if [ "$LINK_KIND" = dir ]; then
  if [ -d "$LINK/mathlib" ] && ! shared_has_mathlib; then
    LOCAL_ACTION=adopt
  else
    LOCAL_ACTION=archive
  fi
fi

HAVE_SHARED=0
if [ "$LOCAL_ACTION" = adopt ] || shared_has_mathlib; then HAVE_SHARED=1; fi

NEED_SEED=0
if [ "$HAVE_SHARED" = 0 ]; then NEED_SEED=1; fi

NEED_LINK=1
if [ "$LINK_KIND" = symlink ] && [ "$HAVE_SHARED" = 1 ] && [ -n "$LINK_CUR_REAL" ] \
   && [ "$LINK_CUR_REAL" = "$SHARED_REAL" ]; then
  NEED_LINK=0
fi

NOOP=0
if [ "$LOCAL_ACTION" = none ] && [ "$NEED_SEED" = 0 ] && [ "$NEED_LINK" = 0 ]; then NOOP=1; fi

SEED_MODE=""               # clone | cold
if [ "$NEED_SEED" = 1 ]; then
  if [ -z "$SEED_FROM" ]; then
    # 自动找同胞工作树作种子（只读 git 查询；不写任何东西）
    if WT_LIST=$(git -C "$WORKTREE" worktree list --porcelain); then
      while IFS= read -r line; do
        case "$line" in
          "worktree "*) wt=${line#worktree } ;;
          *) continue ;;
        esac
        [ "$wt" = "$WORKTREE" ] && continue
        # 同胞树的分析档现址也经各自的键表取（与上面主工作树同一取键写法），不写死搬家前旧位。
        cand=""
        if ws=$(lean_ws_for "$wt" 2>/dev/null) && [ -n "$ws" ]; then
          case "$ws" in
            /*) cand="$ws" ;;
            *)  cand="$wt/$ws" ;;
          esac
          cand="$cand/.lake/packages"
        fi
        # 种子本身可能是符号链接（别的已装配工作树）——解析到真实目录再克隆，防链套链。
        if [ -n "$cand" ] && [ -d "$cand/mathlib" ]; then SEED_FROM=$(cd -P -- "$cand" && pwd -P); break; fi
      done <<< "$WT_LIST"
    fi
  fi
  if [ -n "$SEED_FROM" ]; then
    SEED_MODE=clone
  else
    SEED_MODE=cold
  fi
fi

# ---------- 3. 全量预检：种子在不在、目标可不可写、会不会覆盖（只读） ----------
nearest_existing() {
  local p=$1 parent
  while [ ! -e "$p" ]; do
    parent=$(dirname -- "$p")
    [ "$parent" = "$p" ] && break
    p=$parent
  done
  printf '%s\n' "$p"
}
check_writable() {  # $1 人话描述  $2 路径（可尚不存在）
  local p
  p=$(nearest_existing "$2")
  [ -d "$p" ] || die "$1：路径上有非目录文件挡路：$p"
  [ -w "$p" ] || die "$1：不可写：$p"
}

# 3a. 已有共享目录的形态
if [ -e "$SHARED_ROOT" ] && [ ! -d "$SHARED_ROOT" ]; then
  die "共享缓存根不是目录：$SHARED_ROOT"
fi
if [ -e "$SHARED_KEY_DIR" ] && [ ! -d "$SHARED_KEY_DIR" ]; then
  die "缓存键路径被非目录文件占用：$SHARED_KEY_DIR"
fi
if [ -e "$SHARED_PKGS" ] && [ ! -d "$SHARED_PKGS" ]; then
  die "共享包路径被非目录文件占用：$SHARED_PKGS"
fi
if [ -d "$SHARED_PKGS" ] && ! shared_has_mathlib; then
  if [ -n "$(ls -A "$SHARED_PKGS")" ]; then
    die "共享包目录存在但不是 mathlib（内容不为空，怕覆盖）：$SHARED_PKGS"
  fi
fi

# 3b. 需要的写权限（只在真会动手时才要求；已装配的只读缓存仍可幂等返回）
if [ "$NOOP" = 0 ]; then
  if [ "$LOCAL_ACTION" != none ] || [ "$NEED_LINK" = 1 ] || [ "$SEED_MODE" = cold ]; then
    check_writable "工作树 .lake 目录" "$PKG_ROOT/.lake"
  fi
  if [ "$NEED_SEED" = 1 ] || [ ! -d "$SHARED_KEY_DIR" ]; then
    check_writable "共享缓存目录" "$SHARED_KEY_DIR"
  fi
fi

# 3c. 种子与冷机首装的前置
if [ "$SEED_MODE" = clone ]; then
  SEED_FROM=$(cd -P -- "$SEED_FROM" && pwd -P) || die "种子目录不存在：$SEED_FROM"
  [ -d "$SEED_FROM/mathlib" ] || die "种子目录里没有 mathlib：$SEED_FROM"
  check_writable "共享缓存目录" "$SHARED_KEY_DIR"
elif [ "$SEED_MODE" = cold ]; then
  if ! command -v lake >/dev/null 2>&1; then
    if [ -x "$HOME/.elan/bin/lake" ]; then export PATH="$HOME/.elan/bin:$PATH"
    else die "共享缓存为空、无种子，且找不到 lake（先装 elan，见 lean/analysis/CI.md）"; fi
  fi
  check_writable "工作树 .lake 目录" "$PKG_ROOT/.lake"
fi

# ---------- 4. 打印计划 ----------
echo "shared-cache: 预检通过（键 ${KEY}）"
echo "  worktree : $WORKTREE"
echo "  shared   : $SHARED_PKGS"
if [ "$NOOP" = 1 ]; then
  echo "  计划     : 无动作（已装配）"
else
  n=0
  plan_step() { n=$((n+1)); echo "  计划 ${n}.  : $*"; }
  case "$LOCAL_ACTION" in
    adopt)   plan_step "收养本地包目录 → 共享缓存（同卷 mv，瞬时，不复制）" ;;
    archive) plan_step "本地包目录与共享不同源，改名留档 → $PKG_ROOT/.lake/packages.local-<时间戳>" ;;
  esac
  case "$SEED_MODE" in
    clone)   plan_step "从种子克隆 → ${SHARED_PKGS}（APFS clonefile；跨卷退回 rsync）← $SEED_FROM" ;;
    cold)    plan_step "冷机首装（lake update + lake exe cache get，联网约 50 分钟）" ;;
  esac
  if [ "$NEED_LINK" = 1 ]; then plan_step "建符号链接 $LINK → ${SHARED_PKGS}（临时链 + 替换，失败回滚）"; fi
fi

if [ "$DRY_RUN" = 1 ]; then
  echo "  dry-run  : 只预演，未改动任何文件"
  exit 0
fi

# ---------- 5. 执行（带回滚） ----------
LOCK="$SHARED_ROOT/.mathlib-cache.lock"
LOCK_OWNED=0
cleanup_lock() { if [ "$LOCK_OWNED" = 1 ]; then rm -rf "$LOCK"; fi; }
trap cleanup_lock EXIT

# 回滚状态（每一步动手前登记，失败时按相反顺序撤销）
MOVED_TO=""                # 被移走的本地原目录现在在哪（archive 路径或共享包路径）
MOVED_IS_SHARED=0          # 移进共享后回滚要搬回原位，不能删
CREATED_SHARED=0           # 本次新建的共享包目录（回滚可删）
KEEP_SHARED_ON_ROLLBACK=0  # 冷机下载的缓存回滚时保留（别删 7 GB）
LINK_REPLACED=0            # 本次动过 LINK（回滚要删新链／还原旧链）
COLD_PARTIAL=0             # 冷机首装可能留下残件
ROLLBACK_DONE=0

print_recovery() {
  echo "shared-cache: 恢复命令（如需人工核对）：" >&2
  if [ "$LINK_REPLACED" = 1 ]; then
    echo "  rm -f '$LINK'     # 删掉本次建的链接（若还在）" >&2
    if [ "$LINK_KIND" = symlink ] && [ -n "$LINK_TARGET" ]; then
      echo "  ln -s '$LINK_TARGET' '$LINK'     # 还原执行前的链接" >&2
    fi
  fi
  if [ -n "$MOVED_TO" ] && [ "$MOVED_TO" != "$SHARED_PKGS" ]; then
    echo "  mv '$MOVED_TO' '$LINK'     # 把改名的本地包目录搬回原位" >&2
  elif [ "$MOVED_IS_SHARED" = 1 ]; then
    echo "  mv '$SHARED_PKGS' '$LINK'     # 把收进共享的本地包目录搬回原位" >&2
  fi
}

rollback() {
  [ "$ROLLBACK_DONE" = 1 ] && return 0
  ROLLBACK_DONE=1
  set +e
  echo "shared-cache: 装配失败，开始回滚（撤销本次已做的改动）" >&2
  if [ "$LINK_REPLACED" = 1 ] && { [ -L "$LINK" ] || [ -e "$LINK" ]; }; then
    if [ -L "$LINK" ]; then rm -f "$LINK"; fi
  fi
  if [ "$CREATED_SHARED" = 1 ] && [ "$MOVED_IS_SHARED" = 0 ] \
     && [ "$KEEP_SHARED_ON_ROLLBACK" = 0 ] && [ -d "$SHARED_PKGS" ]; then
    rm -rf "$SHARED_PKGS"
    echo "shared-cache: 已删除本次未完成的共享包目录 $SHARED_PKGS" >&2
  fi
  if [ "$COLD_PARTIAL" = 1 ] && [ -d "$LINK" ] && [ ! -L "$LINK" ]; then
    rm -rf "$LINK"
    echo "shared-cache: 已删除冷机首装留下的残件 $LINK" >&2
  fi
  if [ -n "$MOVED_TO" ] && [ -d "$MOVED_TO" ] && [ ! -e "$LINK" ] && [ ! -L "$LINK" ]; then
    mv "$MOVED_TO" "$LINK"
    echo "shared-cache: 已把本地包目录搬回原位：$LINK" >&2
  fi
  if [ "$LINK_REPLACED" = 1 ] && [ "$LINK_KIND" = symlink ] && [ ! -e "$LINK" ] && [ ! -L "$LINK" ]; then
    ln -s "$LINK_TARGET" "$LINK"
    echo "shared-cache: 已还原旧链接：$LINK -> $LINK_TARGET" >&2
  fi
  if [ "$KEEP_SHARED_ON_ROLLBACK" = 1 ] && [ -d "$SHARED_PKGS" ]; then
    echo "shared-cache: 冷机首装已下载的缓存保留在 ${SHARED_PKGS}（复跑直接复用）" >&2
  fi
  print_recovery
  echo "shared-cache: 回滚结束（盘已恢复到执行前状态）" >&2
}

on_err() {
  local status=$?
  trap - ERR
  rollback
  exit "$status"
}
set -E
trap on_err ERR

# 测试专用故障注入（只用于验收回滚；正常使用不设此变量）
fault_point() {
  if [ "${SIH_CACHE_FAULT:-}" = "$1" ]; then
    echo "setup-shared-cache: 测试故障注入 SIH_CACHE_FAULT=$1" >&2
    false
  fi
}

run_verify() {
  if ! command -v lake >/dev/null 2>&1; then
    if [ -x "$HOME/.elan/bin/lake" ]; then export PATH="$HOME/.elan/bin:$PATH"; fi
  fi
  command -v lake >/dev/null 2>&1 || die "找不到 lake，无法 --verify（先装 elan，见 lean/analysis/CI.md）"
  echo "shared-cache: 验收 lake build（单命令直跑）"
  START=$(date +%s)
  if ! ( cd "$PKG_ROOT" && lake build ); then
    echo "shared-cache: lake build 失败（装配本身已完成，未回滚）" >&2
    exit 2
  fi
  END=$(date +%s)
  echo "shared-cache: lake build 用时 $((END - START)) 秒"
}

# 已装配＝零动作（不建目录、不建锁，只读缓存也能幂等返回）
if [ "$NOOP" = 1 ]; then
  note "已装配（键 ${KEY}）→ $SHARED_PKGS"
  if [ "$VERIFY" = 1 ]; then run_verify; fi
  exit 0
fi

mkdir -p "$SHARED_KEY_DIR"

# 5a. 并发保护：同一共享缓存同时只许一个装配/播种者
if ! mkdir "$LOCK"; then
  STALE=0
  if [ -f "$LOCK/pid" ]; then
    if ! LOCK_PID=$(cat "$LOCK/pid"); then LOCK_PID=""; fi
    if [ -n "$LOCK_PID" ] && ! kill -0 "$LOCK_PID"; then STALE=1; fi
  else
    STALE=1   # 没有 pid 文件的锁视为残缺锁
  fi
  if [ "$STALE" = 1 ]; then
    echo "shared-cache: 清理陈旧锁 $LOCK" >&2
    rm -rf "$LOCK"
    mkdir "$LOCK"
  else
    die "共享缓存锁被占用：${LOCK}（可能是另一进程在播种；确认无进程后删掉该目录）"
  fi
fi
LOCK_OWNED=1
echo $$ > "$LOCK/pid"

# 5b. 处置本地包目录：收养或改名留档
case "$LOCAL_ACTION" in
  adopt)
    note "收养本地包目录（键 ${KEY}）→ $SHARED_PKGS"
    if [ -d "$SHARED_PKGS" ]; then rmdir "$SHARED_PKGS"; fi
    mv "$LINK" "$SHARED_PKGS"
    MOVED_TO="$SHARED_PKGS"
    MOVED_IS_SHARED=1
    ;;
  archive)
    ARCHIVE="$PKG_ROOT/.lake/packages.local-$(date +%Y%m%d-%H%M%S)"
    SUFFIX=1
    while [ -e "$ARCHIVE" ]; do ARCHIVE="$PKG_ROOT/.lake/packages.local-$(date +%Y%m%d-%H%M%S)-$SUFFIX"; SUFFIX=$((SUFFIX+1)); done
    note "本地包目录与共享不同源，改名留档 → $ARCHIVE"
    mv "$LINK" "$ARCHIVE"
    MOVED_TO="$ARCHIVE"
    ;;
esac
fault_point after-move

# 5c. 共享缓存为空：克隆种子或冷机首装（先落临时目录，成功后 rename，原子）
if [ "$NEED_SEED" = 1 ] && ! shared_has_mathlib; then
  if [ "$SEED_MODE" = clone ]; then
    note "从种子克隆（克隆后零拷贝、写时复制）← $SEED_FROM"
    SEED_TMP="$SHARED_PKGS.tmp.$$"
    rm -rf "$SEED_TMP"
    if cp -cR "$SEED_FROM" "$SEED_TMP"; then
      :
    else
      note "clonefile 不可用（上面是系统报错），退回 rsync 全拷（较慢）"
      rm -rf "$SEED_TMP"
      mkdir -p "$SEED_TMP"
      rsync -aH "$SEED_FROM/" "$SEED_TMP/"
    fi
    [ -d "$SEED_TMP/mathlib" ] || die "克隆结果里没有 mathlib：$SEED_TMP"
    if [ -d "$SHARED_PKGS" ]; then rmdir "$SHARED_PKGS"; fi
    mv "$SEED_TMP" "$SHARED_PKGS"
    CREATED_SHARED=1
  else
    note "共享缓存为空且无可克隆种子——走冷机首装（联网，约 50 分钟）"
    if [ "$LINK_KIND" = symlink ]; then
      rm -f "$LINK"
      LINK_REPLACED=1
    fi
    ( cd "$PKG_ROOT" && lake update && lake exe cache get )
    COLD_PARTIAL=1
    [ -d "$LINK/mathlib" ] || die "冷机首装没产出 mathlib：$LINK"
    if [ -d "$SHARED_PKGS" ]; then rmdir "$SHARED_PKGS"; fi
    mv "$LINK" "$SHARED_PKGS"
    CREATED_SHARED=1
    KEEP_SHARED_ON_ROLLBACK=1
  fi
  fault_point after-seed
fi
[ -d "$SHARED_PKGS/mathlib" ] || die "共享缓存仍缺 mathlib：$SHARED_PKGS"

# 5d. 建链接：先建临时链再替换，失败可回滚（BSD mv 会跟随指向目录的旧链，故显式删旧链）
fault_point before-link
if [ "$NEED_LINK" = 1 ]; then
  mkdir -p "$PKG_ROOT/.lake"
  TMP_LINK="$LINK.tmp.$$"
  rm -f "$TMP_LINK"
  ln -s "$SHARED_PKGS" "$TMP_LINK"
  LINK_REPLACED=1
  rm -f "$LINK"          # 只删链接本身；-f 对真目录会失败，真目录已在 5b 处置
  mv "$TMP_LINK" "$LINK"
fi

trap - ERR
note "装配完成（键 ${KEY}）"
echo "  worktree : $WORKTREE"
echo "  shared   : $SHARED_PKGS"
echo "  link     : $LINK -> $(readlink "$LINK")"
if ! du -sh "$SHARED_PKGS"; then note "（du 读体积失败，不影响装配）"; fi

if [ "$VERIFY" = 1 ]; then run_verify; fi
