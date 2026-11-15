#!/usr/bin/env bash
# =============================================================================
# siinfer 磁盘迁移小活 —— 三段式驱动器（本地跑，全程走 ssh 配置别名 siinfer）
#
# 红线（已在代码里锁死，改脚本前先看这里）：
#   R1 远程一律走 ssh 配置别名 siinfer —— 严禁拼 user@host、严禁猜用户名。
#   R2 不动在跑容器：全程无 stop / rm / restart / kill / pause / exec 容器。
#   R3 不动 /srv/Services 既有内容：全程不写 /srv/Services。
#   R4 不重启 docker daemon：全程无 systemctl restart docker / service docker restart。
#   R5 不删任何非 docker 自管文件：全程无 rm（唯一"删"是 docker 自管 prune 与 mv 搬家）。
#   R6 需 root 的步骤（docker data-root 迁 /srv 等）只报告方案与影响面，不执行。
#
# 阶段：
#   ① 侦察（只读）：df -h / /srv + 挂载、docker ps（在跑容器名，只记不动）、
#      du -sh ~/terminal-bench 与 ~/b50-taskfiles、ls /srv、sudo -n true 探无密码 sudo。
#   ② 安全清理（不停服务）：docker builder prune -f（构建缓存，可再生）
#      ＋ docker image prune -f（只清 dangling；严禁 -a，任务镜像 b34v/b55 要保）。
#   ③ 搬家与冒烟：~/terminal-bench/tb/jobs → /srv/bench/jobs（原位留符号链接），
#      mkdir -p /srv/bench/{jobs,work}；再跑 ssh siinfer 'bash ~/terminal-bench/run-smoke.sh'
#      （ORACLE 零 token），抄回结果与 harbor result.json 摘要。
#
# 用法：
#   ./siinfer-disk-migration.sh                 # 全流程，改动前会逐段要确认
#   ./siinfer-disk-migration.sh --recon-only    # 只跑 ① 侦察（全只读）
#   ./siinfer-disk-migration.sh --yes           # 不问，直接跑（清理前仍打印计划）
#   ./siinfer-disk-migration.sh --no-smoke      # 跳过冒烟（省 ~15 分钟）
#   ./siinfer-disk-migration.sh --smoke-timeout 3600
# =============================================================================
set -euo pipefail

HOST_ALIAS="siinfer"          # R1：只用别名
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=20)
RECON_ONLY=0
ASSUME_YES=0
RUN_SMOKE=1
SMOKE_TIMEOUT=3600
REPORT_DIR="."

usage() { sed -n '2,40p' "$0"; exit 0; }

while [ $# -gt 0 ]; do
  case "$1" in
    --recon-only)    RECON_ONLY=1 ;;
    --yes|-y)        ASSUME_YES=1 ;;
    --no-smoke)      RUN_SMOKE=0 ;;
    --smoke-timeout) SMOKE_TIMEOUT="${2:?--smoke-timeout 需要秒数}"; shift ;;
    --report-dir)    REPORT_DIR="${2:?--report-dir 需要目录}"; shift ;;
    -h|--help)       usage ;;
    *) echo "未知参数：$1" >&2; usage ;;
  esac
  shift
done

STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$REPORT_DIR"
LOG_DIR="$REPORT_DIR/siinfer-ops-$STAMP"
mkdir -p "$LOG_DIR"
REPORT="$LOG_DIR/report.md"

say()  { printf '\n\033[1m== %s ==\033[0m\n' "$*"; }
info() { printf '   %s\n' "$*"; }
warn() { printf '\033[33m   [!] %s\033[0m\n' "$*"; }
fail() { printf '\033[31m   [x] %s\033[0m\n' "$*" >&2; }

# ---- 远程执行原语：只接受别名，不接受 user@host -------------------------
rsh() { ssh "${SSH_OPTS[@]}" "$HOST_ALIAS" "$@"; }

confirm() {   # $1 = 确认提示
  if [ "$ASSUME_YES" = "1" ]; then info "[已按 --yes 自动确认] $1"; return 0; fi
  if [ ! -t 0 ]; then fail "非交互终端且未给 --yes，停在：$1"; return 1; fi
  printf '\n\033[1;33m   >>> %s\033[0m\n   继续？(yes/no) ' "$1"
  ans=""
  read -r ans || ans=""
  [ "$ans" = "yes" ] || { info "已跳过：$1"; return 1; }
  return 0
}

# =============================================================================
say "阶段 0：连接与别名自检（只读）"
# =============================================================================
if ! ssh -G "$HOST_ALIAS" >/dev/null 2>&1; then
  fail "ssh 配置里没有别名 '$HOST_ALIAS'（本机 ~/.ssh/config）"; exit 2
fi
info "别名 '$HOST_ALIAS' 已在 ssh 配置中解析。"
if ! rsh 'echo __ok__ && hostname && whoami' >"$LOG_DIR/phase0.txt" 2>&1; then
  fail "连不上 '$HOST_ALIAS'。看下面这段（多半是密钥/网络）："; cat "$LOG_DIR/phase0.txt"; exit 2
fi
info "连通 ok  主机：$(sed -n '2p' "$LOG_DIR/phase0.txt")  用户：$(sed -n '3p' "$LOG_DIR/phase0.txt")"

# =============================================================================
say "阶段 ① 侦察（全只读，不写任何东西）"
# =============================================================================
rsh 'bash -s' >"$LOG_DIR/phase1-recon.txt" 2>&1 <<'EOS'
set -u
hr() { echo; echo "----- $1 -----"; }

hr "①-A df -h（系统盘与 /srv 各自容量）"
df -h
hr "①-B df -h / /srv（点名两处）"
df -h / /srv 2>&1
hr "①-C 挂载点（findmnt -T 追到真实挂载）"
findmnt -T /     -o TARGET,SOURCE,FSTYPE,SIZE,USED,AVAIL,USE% 2>/dev/null || echo "(findmnt 不可用)"
findmnt -T /srv  -o TARGET,SOURCE,FSTYPE,SIZE,USED,AVAIL,USE% 2>/dev/null || echo "(findmnt 不可用)"
hr "①-D inode（df -i：盘满也可能满在 inode 上）"
df -i / /srv 2>&1
hr "①-E 在跑容器（只记名字，绝不动）"
docker ps --format "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.ID}}" 2>&1
hr "①-F docker 关键信息（RootDir / 存储驱动 / 版本）"
docker info --format "DockerRootDir={{.DockerRootDir}} StorageDriver={{.Driver}} ServerVersion={{.ServerVersion}}" 2>&1
echo "--- RootDir 所在盘（供 data-root 迁 /srv 的方案面用，只读）---"
ROOTDIR=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null)
[ -n "$ROOTDIR" ] && df -h "$ROOTDIR" 2>&1 || true
hr "①-G docker 空间账（system df）"
docker system df 2>&1
hr "①-H 镜像清单（b34v/b55 任务镜像基线）"
docker images --format "{{.Repository}}:{{.Tag}}\t{{.Size}}" 2>&1
hr "①-I 家目录占用"
du -sh ~/terminal-bench 2>&1
du -sh ~/b50-taskfiles   2>&1
hr "①-J terminal-bench 结构（顶层 + tb/jobs 在不在）"
ls -la ~/terminal-bench 2>&1
echo "--- tb/ ---"; ls -la ~/terminal-bench/tb 2>&1
echo "--- tb/jobs（若有）---"; ls -ld ~/terminal-bench/tb/jobs 2>&1; du -sh ~/terminal-bench/tb/jobs 2>&1
hr "①-K /srv 现状（只读看，不写 /srv/Services）"
ls -la /srv 2>&1
echo "--- /srv 各项占用（只读）---"; du -sh /srv/* 2>&1 | head -20
hr "①-L sudo 免密可用性探测"
if sudo -n true 2>/dev/null; then echo "SUDO_NOPASSWD=YES"; else echo "SUDO_NOPASSWD=NO  (sudo -n true 失败：$(sudo -n true 2>&1 | head -1))"; fi
echo "--- 当前用户对 /srv /srv/bench 是否可写 ---"
[ -w /srv ] && echo "/srv writable=YES" || echo "/srv writable=NO"
[ -w /srv/bench ] && echo "/srv/bench writable=YES" || echo "/srv/bench writable=NO (不存在或不可写)"
hr "①-M 冒烟脚本里的落盘线索（只读 grep，找 jobs/结果目录/env 旋钮）"
grep -nE 'jobs|JOBS|OUTPUT|RESULT|harbor|HARBOR|tb/|TB_|WORKDIR|workdir|--output' ~/terminal-bench/run-smoke.sh 2>&1 | head -40
echo "--- run-smoke.sh 头部（找默认路径/环境变量）---"
head -40 ~/terminal-bench/run-smoke.sh 2>&1
EOS
cat "$LOG_DIR/phase1-recon.txt"

# =============================================================================
if [ "$RECON_ONLY" = "1" ]; then
  say "阶段 ① 侦察完成（--recon-only，后续全部跳过）"
  exit 0
fi

# =============================================================================
say "阶段 ② 安全清理（不停服务）"
# =============================================================================
CONTAINERS_BEFORE="$(rsh 'docker ps --format "{{.Names}}"' 2>/dev/null | sort || true)"
IMAGES_BEFORE="$(rsh 'docker images --format "{{.Repository}}:{{.Tag}}"' 2>/dev/null | sort || true)"
DF_BEFORE="$(rsh 'df -h / | tail -1' 2>/dev/null || true)"

cat <<'PLAN'
   计划（严格按你给的边界）：
     1) docker builder prune -f   → 清构建缓存（可再生），目标释放 ~16.9GB
     2) docker image prune -f     → 只清 dangling 镜像（绝不用 -a）
     3) 不 stop/rm 任何容器；不重启 daemon；不碰 /srv/Services；不删非 docker 文件
     4) 清后 df -h 对照 + 复核容器仍在跑 + 复核 b34v/b55 镜像仍在
PLAN

if confirm "执行阶段 ② 清理（builder prune -f + image prune -f）？"; then
  rsh 'bash -s' >"$LOG_DIR/phase2-clean.txt" 2>&1 <<'EOS'
set -u
echo "----- 清理前 df -h / -----"; df -h /
echo "----- 清理前 docker system df -----"; docker system df
echo "----- 容器基线（清理前）-----"; docker ps --format "{{.Names}}\t{{.Image}}\t{{.Status}}"
echo
echo "----- [1/2] docker builder prune -f -----"
docker builder prune -f 2>&1
echo "----- [2/2] docker image prune -f （只清 dangling）-----"
docker image prune -f 2>&1
echo
echo "----- 清理后 df -h / -----"; df -h /
echo "----- 清理后 df -h /srv -----"; df -h /srv
echo "----- 清理后 docker system df -----"; docker system df
echo "----- 容器复核（应与清理前一致）-----"; docker ps --format "{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.ID}}"
echo "----- 任务镜像复核（b34v/b55 应仍在）-----"; docker images --format "{{.Repository}}:{{.Tag}}\t{{.Size}}" | grep -Ei 'b34v|b55' || echo "(未找到 b34v/b55 标签镜像)"
echo "----- 全部镜像（清理后）-----"; docker images --format "{{.Repository}}:{{.Tag}}\t{{.Size}}"
EOS
  cat "$LOG_DIR/phase2-clean.txt"
else
  warn "阶段 ② 被跳过（未确认）"
fi

# =============================================================================
say "阶段 ③ 搬家到 /srv/bench"
# =============================================================================
cat <<'PLAN'
   计划：
     1) mkdir -p /srv/bench/{jobs,work}
     2) ~/terminal-bench/tb/jobs 存在则搬到 /srv/bench/jobs，原位留符号链接
        （搬完核对；若搬不动如实报，不强删）
     3) /srv 不可写且无免密 sudo → 如实报「需 root」，不硬来
PLAN

if confirm "执行阶段 ③ 搬家（/srv/bench + jobs 符号链接）？"; then
  rsh 'bash -s' >"$LOG_DIR/phase3-migrate.txt" 2>&1 <<'EOS'
set -u
OLD="$HOME/terminal-bench/tb/jobs"
NEW="/srv/bench/jobs"
WORK="/srv/bench/work"

mk() {  # mkdir -p，必要时借免密 sudo；都不行就如实报
  if mkdir -p "$1" 2>/dev/null; then echo "MKDIR OK  $1"; return 0; fi
  if sudo -n mkdir -p "$1" 2>/dev/null; then
    echo "MKDIR OK (sudo -n)  $1"
    sudo -n chown "$(id -u):$(id -g)" "$1" 2>/dev/null || true
    return 0
  fi
  echo "MKDIR FAIL  $1 —— 权限不足且无免密 sudo；如需 root 权限，请用户裁定后重跑。"
  return 1
}

mk "$WORK" || true
mk "$NEW"  || true

if [ ! -d "$NEW" ]; then
  echo "SKIP：$NEW 未建成，搬家中止（原 jobs 原地不动）。"
elif [ -L "$OLD" ]; then
  echo "SKIP：$OLD 已是符号链接（→ $(readlink -f "$OLD")），不重复搬。"
elif [ ! -d "$OLD" ]; then
  echo "SKIP：$OLD 不存在（无旧 jobs 可搬）；今后跑批落盘请指向 $NEW。"
else
  echo "----- 旧 jobs 概况 -----"
  du -sh "$OLD" 2>&1
  find "$OLD" -mindepth 1 -maxdepth 1 | wc -l | sed 's/^/顶层条目数：/'
  # /srv 余量够不够（跨盘 mv = 复制 + 删源）
  NEED_KB=$(du -sk "$OLD" 2>/dev/null | awk '{print $1}')
  AVAIL_KB=$(df -k "$NEW" 2>/dev/null | awk 'NR==2{print $4}')
  echo "需要约 ${NEED_KB}KB，/srv 可用 ${AVAIL_KB}KB"
  if [ -n "$AVAIL_KB" ] && [ -n "$NEED_KB" ] && [ "$AVAIL_KB" -lt "$((NEED_KB + 1048576))" ]; then
    echo "SKIP：/srv 余量不足（留 1G 缓冲），本次不搬，等用户裁定。"
  else
    FAILLOG=/tmp/.mvfail.$$
    : >"$FAILLOG"
    while IFS= read -r -d '' p; do
      if ! mv -- "$p" "$NEW/" 2>>"$FAILLOG"; then :; fi
    done < <(find "$OLD" -mindepth 1 -maxdepth 1 -print0)
    if [ -s "$FAILLOG" ]; then echo "----- 搬运失败明细 -----"; cat "$FAILLOG"; fi
    rm -f "$FAILLOG"
    LEFT=$(find "$OLD" -mindepth 1 -maxdepth 1 | wc -l)
    if [ "$LEFT" -eq 0 ]; then
      if rmdir "$OLD" 2>/dev/null && ln -s "$NEW" "$OLD"; then
        echo "搬家 OK：$OLD → 符号链接 → $NEW"
      else
        echo "搬家：内容已移走，但建符号链接失败（原位现为空目录）"
      fi
    else
      echo "搬家未完成：原位还剩 $LEFT 个条目，未建符号链接（fail-closed），请人工核对。"
    fi
  fi
fi

echo "----- 搬家后核对 -----"
ls -ld /srv/bench /srv/bench/jobs /srv/bench/work 2>&1
ls -ld "$OLD" 2>&1
echo "--- /srv/bench/jobs 顶层 ---"; ls -la "$NEW" 2>&1 | head -20
echo "--- /srv/bench 内容占用 ---"; du -sh /srv/bench/* 2>&1
echo "--- 确认没碰 /srv/Services ---"; ls -ld /srv/Services 2>&1
echo "--- 系统盘 df（搬家后）---"; df -h /
EOS
  cat "$LOG_DIR/phase3-migrate.txt"
else
  warn "阶段 ③ 被跳过（未确认）"
fi

# =============================================================================
say "阶段 ③-b ORACLE 冒烟（零 token）"
# =============================================================================
SMOKE_RC="n/a"
if [ "$RUN_SMOKE" = "1" ]; then
  if confirm "复跑 ssh siinfer 'bash ~/terminal-bench/run-smoke.sh'？（历史耗时约 15 分钟，ORACLE 零 token）"; then
    set +e
    rsh 'bash ~/terminal-bench/run-smoke.sh' >"$LOG_DIR/phase3-smoke.log" 2>&1
    SMOKE_RC=$?
    set -e
    echo "冒烟退出码：$SMOKE_RC"
    tail -60 "$LOG_DIR/phase3-smoke.log"
  else
    warn "冒烟被跳过（未确认）"
    SMOKE_RC="skipped"
  fi
else
  warn "冒烟被跳过（--no-smoke）"
  SMOKE_RC="skipped"
fi

# =============================================================================
say "阶段 ③-c harbor result.json 摘要（照抄）"
# =============================================================================
rsh 'bash -s' >"$LOG_DIR/phase3-harbor.txt" 2>&1 <<'EOS'
set -u
echo "----- 找 result.json（近 1 天）-----"
find "$HOME/terminal-bench" /srv/bench -name 'result.json' -type f -newermt '-1 day' 2>/dev/null | head -20
echo "----- 全部 result.json（取新）-----"
NEWEST=$(find "$HOME/terminal-bench" /srv/bench -name 'result.json' -type f -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)
if [ -n "$NEWEST" ]; then
  echo "最新：$NEWEST"
  echo "----- 内容照抄 -----"
  cat "$NEWEST"
else
  echo "(未找到 result.json)"
fi
echo "----- harbor 目录/日志里的表格摘要（如有）-----"
find "$HOME/terminal-bench" /srv/bench -maxdepth 4 \( -name '*.log' -o -name 'summary*' -o -name 'report*' \) -type f -newermt '-1 day' 2>/dev/null | head -10 | while IFS= read -r f; do
  echo "=== $f ==="; tail -40 "$f"
done
EOS
cat "$LOG_DIR/phase3-harbor.txt"

# =============================================================================
say "阶段 ④ 收尾核对"
# =============================================================================
rsh 'bash -s' >"$LOG_DIR/phase4-verify.txt" 2>&1 <<'EOS'
set -u
echo "----- 容器仍在跑 -----"; docker ps --format "{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.ID}}"
echo "----- 镜像清单 -----"; docker images --format "{{.Repository}}:{{.Tag}}\t{{.Size}}"
echo "----- df -h -----"; df -h
echo "----- docker system df -----"; docker system df
echo "----- /srv/bench -----"; ls -la /srv/bench 2>&1
EOS
cat "$LOG_DIR/phase4-verify.txt"

# =============================================================================
# 出报告
# =============================================================================
{
  echo "# siinfer 磁盘迁移小活 —— 执行报告"
  echo
  echo "- 时间：$(date '+%F %T %Z')"
  echo "- 目标机：ssh 配置别名 \`$HOST_ALIAS\`（未拼 user@host）"
  echo "- 日志目录：\`$LOG_DIR\`"
  echo
  echo "## ① 侦察读数"
  echo '```'
  cat "$LOG_DIR/phase1-recon.txt"
  echo '```'
  echo
  echo "## ② 清理前后 df 对照"
  echo '```'
  [ -f "$LOG_DIR/phase2-clean.txt" ] && cat "$LOG_DIR/phase2-clean.txt" || echo "(阶段 ② 未执行)"
  echo '```'
  echo
  echo "## ③ 搬家清单"
  echo '```'
  [ -f "$LOG_DIR/phase3-migrate.txt" ] && cat "$LOG_DIR/phase3-migrate.txt" || echo "(阶段 ③ 未执行)"
  echo '```'
  echo
  echo "## ③-b 冒烟结果（退出码：${SMOKE_RC}）"
  echo '```'
  [ -f "$LOG_DIR/phase3-smoke.log" ] && tail -120 "$LOG_DIR/phase3-smoke.log" || echo "(未跑)"
  echo '```'
  echo
  echo "## ③-c harbor result.json 摘要（照抄）"
  echo '```'
  cat "$LOG_DIR/phase3-harbor.txt"
  echo '```'
  echo
  echo "## ④ 收尾核对"
  echo '```'
  cat "$LOG_DIR/phase4-verify.txt"
  echo '```'
} >"$REPORT"

say "完成"
info "报告：$REPORT"
info "日志：$LOG_DIR"
