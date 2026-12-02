#!/usr/bin/env bash
# 共享 mathlib 包缓存装配器（幂等）——一个工作树只留小件，7.2 GB 包目录全工作树共用一份。
#
# 背景：lean/analysis 的 mathlib 预编译产物住 <worktree>/lean/analysis/.lake/packages，
# 默认每个工作树各一份；新开工作树就要重下 6.8 GB / 约 50 分钟。本脚本把该目录换成
# 指向「仓外共享缓存」的符号链接，构建产物仍按工作树本地落 .lake/build。
#
# 用法：
#   experiments/rigs/mathlib_cache/setup_shared_cache.sh [--worktree DIR] [--shared DIR]
#                                                        [--seed-from DIR] [--verify]
#   --worktree   目标工作树根（缺省＝本仓根／当前 git 工作树）
#   --shared     共享缓存根（缺省 $SIH_LEAN_CACHE 或 ~/.cache/sihankor/lean）
#   --seed-from  共享缓存为空时，从哪个已装好的 .lake/packages 克隆（缺省自动找同胞工作树）
#   --verify     装配后跑一次 lake build 并计时（失败即非零退出）
#
# 幂等：缓存键＝lean-toolchain ＋ lake-manifest.json 的 sha256 前 16 位；同键已装配则零动作，
# 换键则仅换链接，旧键缓存保留（可回滚，不删）。
# 退出码：0＝装配好；1＝环境/参数问题；2＝装配后构建失败（仅 --verify）。
set -euo pipefail

SELF_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

die() { echo "setup-shared-cache: $*" >&2; exit 1; }

WORKTREE=""
SHARED_ROOT="${SIH_LEAN_CACHE:-$HOME/.cache/sihankor/lean}"
SEED_FROM=""
VERIFY=0

while [ $# -gt 0 ]; do
  case "$1" in
    --worktree) WORKTREE=${2:?--worktree 需要目录}; shift 2 ;;
    --shared)   SHARED_ROOT=${2:?--shared 需要目录}; shift 2 ;;
    --seed-from) SEED_FROM=${2:?--seed-from 需要目录}; shift 2 ;;
    --verify)   VERIFY=1; shift ;;
    -h|--help)  sed -n '2,30p' "$0"; exit 0 ;;
    *) die "不认识的参数：$1（--help 看用法）" ;;
  esac
done

if [ -z "$WORKTREE" ]; then
  WORKTREE=$(git -C "$SELF_DIR" rev-parse --show-toplevel 2>/dev/null) \
    || die "不在 git 工作树内，且未给 --worktree"
fi
WORKTREE=$(cd -- "$WORKTREE" && pwd -P) || die "工作树不存在：$WORKTREE"
PKG_ROOT="$WORKTREE/lean/analysis"
[ -f "$PKG_ROOT/lake-manifest.json" ] || die "不是分析档工作树（缺 $PKG_ROOT/lake-manifest.json）"
[ -f "$PKG_ROOT/lean-toolchain" ] || die "缺 $PKG_ROOT/lean-toolchain"

# ---- 缓存键：工具链＋依赖锁的联合哈希（manifest 换 rev 必须换键，防旧产物冒充） ----
hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -c1-64
  else shasum -a 256 "$1" | cut -c1-64; fi
}
KEY=$( { hash_file "$PKG_ROOT/lean-toolchain"; hash_file "$PKG_ROOT/lake-manifest.json"; } \
        | hash_file /dev/stdin | cut -c1-16 )
SHARED_PKGS="$SHARED_ROOT/mathlib/$KEY/packages"
mkdir -p "$SHARED_ROOT/mathlib/$KEY"

# ---- 并发保护：同一共享缓存同时只许一个装配/播种者 ----
LOCK="$SHARED_ROOT/.mathlib-cache.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  # 陈旧锁（>2 小时且持有 PID 不在）自动清
  if [ -f "$LOCK/pid" ] && ! kill -0 "$(cat "$LOCK/pid" 2>/dev/null)" 2>/dev/null; then
    rm -rf "$LOCK"
    mkdir "$LOCK" 2>/dev/null || die "共享缓存锁被占用：$LOCK（可能是另一进程在播种）"
  else
    die "共享缓存锁被占用：$LOCK（可能是另一进程在播种；确认无进程后删掉该目录）"
  fi
fi
echo $$ > "$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT

# ---- 目标工作树已有本地包目录：三种处置（同键交接／别键保留／链接已对） ----
LINK="$PKG_ROOT/.lake/packages"
mkdir -p "$PKG_ROOT/.lake"
if [ -L "$LINK" ]; then
  CUR=$(cd -P "$LINK" 2>/dev/null && pwd -P || true)
  if [ "$CUR" = "$(cd -P "$SHARED_PKGS" 2>/dev/null && pwd -P || true)" ] && [ -d "$SHARED_PKGS/mathlib" ]; then
    echo "shared-cache: 已装配（键 ${KEY}）→ $SHARED_PKGS"
    [ "$VERIFY" = 1 ] || exit 0
  else
    rm -f "$LINK"
  fi
elif [ -d "$LINK" ]; then
  if [ -d "$LINK/mathlib" ] && [ ! -d "$SHARED_PKGS/mathlib" ]; then
    # 本地已装好、共享还空：直接「搬」进共享（同一卷上是瞬时 rename），再补链接。
    echo "shared-cache: 收养本地包目录（键 ${KEY}）→ $SHARED_PKGS"
    rmdir "$SHARED_PKGS" 2>/dev/null || true
    mv "$LINK" "$SHARED_PKGS"
  else
    # 本地目录另有来源（别键/手工副本）：不销毁，改名留档后再链接。
    ARCHIVE="$PKG_ROOT/.lake/packages.local-$(date +%Y%m%d-%H%M%S)"
    echo "shared-cache: 本地包目录与共享不同源，改名留档 → $ARCHIVE"
    mv "$LINK" "$ARCHIVE"
  fi
fi

# ---- 共享缓存为空：从种子工作树克隆（APFS clonefile；跨卷时 rsync 全拷） ----
if [ ! -d "$SHARED_PKGS/mathlib" ]; then
  if [ -z "$SEED_FROM" ]; then
    while IFS= read -r line; do
      wt=${line#worktree }
      [ "$wt" = "$WORKTREE" ] && continue
      cand="$wt/lean/analysis/.lake/packages"
      # 种子本身可能是符号链接（别的已装配工作树）——解析到真实目录再克隆，防链套链。
      if [ -d "$cand/mathlib" ]; then SEED_FROM=$(cd -P "$cand" && pwd -P); break; fi
    done < <(git -C "$WORKTREE" worktree list --porcelain 2>/dev/null || true)
  fi
  if [ -n "$SEED_FROM" ]; then
    SEED_FROM=$(cd -P "$SEED_FROM" 2>/dev/null && pwd -P) || die "种子目录不存在：$SEED_FROM"
    [ -d "$SEED_FROM/mathlib" ] || die "种子目录里没有 mathlib：$SEED_FROM"
    echo "shared-cache: 从种子克隆（克隆后零拷贝、写时复制）← $SEED_FROM"
    rmdir "$SHARED_PKGS" 2>/dev/null || true
    if ! cp -cR "$SEED_FROM" "$SHARED_PKGS" 2>/dev/null; then
      echo "shared-cache: clonefile 不可用，退回 rsync 全拷（较慢）"
      mkdir -p "$SHARED_PKGS"
      rsync -aH "$SEED_FROM/" "$SHARED_PKGS/"
    fi
  else
    # 冷机：只能联网首装一次（约 50 分钟，6.8 GB）。装好后立即收进共享缓存。
    echo "shared-cache: 共享缓存为空且无可克隆种子——走冷机首装（联网，约 50 分钟）"
    command -v lake >/dev/null 2>&1 || export PATH="$HOME/.elan/bin:$PATH"
    command -v lake >/dev/null 2>&1 || die "找不到 lake（先装 elan，见 lean/analysis/CI.md）"
    ( cd "$PKG_ROOT" && lake update && lake exe cache get )
    rmdir "$SHARED_PKGS" 2>/dev/null || true
    mv "$LINK" "$SHARED_PKGS"
  fi
fi
[ -d "$SHARED_PKGS/mathlib" ] || die "共享缓存仍缺 mathlib：$SHARED_PKGS"

mkdir -p "$PKG_ROOT/.lake"
ln -sfn "$SHARED_PKGS" "$LINK"
echo "shared-cache: 装配完成（键 ${KEY}）"
echo "  worktree : $WORKTREE"
echo "  shared   : $SHARED_PKGS"
echo "  link     : $LINK -> $(readlink "$LINK")"
du -sh "$SHARED_PKGS" 2>/dev/null || true

if [ "$VERIFY" = 1 ]; then
  command -v lake >/dev/null 2>&1 || export PATH="$HOME/.elan/bin:$PATH"
  echo "shared-cache: 验收 lake build（单命令直跑）"
  START=$(date +%s)
  ( cd "$PKG_ROOT" && lake build )
  END=$(date +%s)
  echo "shared-cache: lake build 用时 $((END - START)) 秒"
fi
