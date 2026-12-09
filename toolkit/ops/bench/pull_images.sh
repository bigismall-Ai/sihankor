#!/usr/bin/env bash
# 拉取器（pull_images）——按「有镜像」清单逐张 docker pull。
#
# **本批不执行**（500 张要一晚，交主编夜里跑）。这里只交付脚本＋用法注释。
#
# 纪律：
#   * 串行拉（一张一张来，别把考场机带宽/磁盘 IO 打满）
#   * 每张失败重试 2 次（共 3 次尝试）
#   * 断点续跑：本地已存在的镜像跳过（docker image inspect）
#   * 进度落日志：默认 bench/swebench/pull_images.log（可 --log 改）
#
# 用法：
#   # 默认：读 coverage.json 的「有镜像」清单，拉到 swebench/<tag>
#   bash bench/swebench/pull_images.sh
#
#   # 只拉冒烟单那 20 张（先验通路用）
#   bash bench/swebench/pull_images.sh --ids-file bench/swebench/smoke20_ids.txt
#
#   # 换日志路径 / 换 docker 命令 / 只看清单不拉
#   bash bench/swebench/pull_images.sh --log /tmp/pull.log --docker "docker --config ~/.docker"
#   bash bench/swebench/pull_images.sh --list-only
#
# 退出码：0＝全部成功（或全部已在场）；非 0＝有拉取失败（清单见日志「失败」行）。

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BENCH_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

COVERAGE="${SCRIPT_DIR}/coverage.json"
IDS_FILE=""
LOG="${SCRIPT_DIR}/pull_images.log"
DOCKER="${DOCKER:-docker}"
RETRIES=2
LIST_ONLY=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --coverage) COVERAGE="$2"; shift 2 ;;
    --ids-file) IDS_FILE="$2"; shift 2 ;;
    --log) LOG="$2"; shift 2 ;;
    --docker) DOCKER="$2"; shift 2 ;;
    --retries) RETRIES="$2"; shift 2 ;;
    --list-only) LIST_ONLY=1; shift ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) echo "未知参数：$1" >&2; exit 2 ;;
  esac
done

mkdir -p "$(dirname "${LOG}")"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "${LOG}"; }

if [[ ! -f "${COVERAGE}" ]]; then
  log "找不到覆盖清单：${COVERAGE}（先跑 python3 -m bench.swebench.image_map）"
  exit 2
fi

# 取清单：--ids-file 优先（每行一个 instance_id），否则读 coverage.json 的「有镜像」。
if [[ -n "${IDS_FILE}" ]]; then
  mapfile -t INSTANCE_IDS < "${IDS_FILE}"
else
  mapfile -t INSTANCE_IDS < <(python3 - "$COVERAGE" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1], encoding="utf-8"))
for iid in doc.get("有镜像") or []:
    print(iid)
PY
)
fi

if [[ ${#INSTANCE_IDS[@]} -eq 0 ]]; then
  log "清单为空——没什么可拉的"
  exit 0
fi

# 镜像名规则（与 bench/swebench/image_map.py 同款；出处：SWE-bench 官方
# swebench/image_builder/image_spec.py 的 ImageSpec.name：__ → _1776_，全小写）。
tag_of() {
  python3 - "$1" <<'PY'
import sys
iid = sys.argv[1].strip().lower().replace("__", "_1776_")
print(f"sweb.eval.x86_64.{iid}:latest")
PY
}

TOTAL=${#INSTANCE_IDS[@]}
log "开始拉取：共 ${TOTAL} 张｜清单 ${COVERAGE}｜日志 ${LOG}"
OK=0; SKIP=0; FAIL=0; IDX=0
FAILED_IDS=()

for IID in "${INSTANCE_IDS[@]}"; do
  [[ -z "${IID}" ]] && continue
  IDX=$((IDX + 1))
  TAG="$(tag_of "${IID}")"
  IMAGE="swebench/${TAG}"

  if ${DOCKER} image inspect "${IMAGE}" >/dev/null 2>&1; then
    SKIP=$((SKIP + 1))
    log "[${IDX}/${TOTAL}] 已在场，跳过：${IMAGE}"
    continue
  fi

  if [[ ${LIST_ONLY} -eq 1 ]]; then
    log "[${IDX}/${TOTAL}] 待拉：${IMAGE}"
    continue
  fi

  ATTEMPT=0
  RC=1
  while [[ ${ATTEMPT} -le ${RETRIES} ]]; do
    ATTEMPT=$((ATTEMPT + 1))
    log "[${IDX}/${TOTAL}] 拉取（第 ${ATTEMPT}/${RETRIES + 1} 次）：${IMAGE}"
    if ${DOCKER} pull "${IMAGE}" >>"${LOG}" 2>&1; then
      RC=0
      break
    fi
    log "[${IDX}/${TOTAL}] 拉取失败（第 ${ATTEMPT}/${RETRIES + 1} 次）：${IMAGE}"
    sleep $((ATTEMPT * 5))
  done

  if [[ ${RC} -eq 0 ]]; then
    OK=$((OK + 1))
    log "[${IDX}/${TOTAL}] 成功：${IMAGE}"
  else
    FAIL=$((FAIL + 1))
    FAILED_IDS+=("${IID}")
    log "[${IDX}/${TOTAL}] 失败（已重试 ${RETRIES} 次）：${IMAGE}"
  fi
done

log "收官：成功 ${OK}｜已在场跳过 ${SKIP}｜失败 ${FAIL}｜共 ${TOTAL}"
if [[ ${FAIL} -gt 0 ]]; then
  log "失败清单：${FAILED_IDS[*]}"
  exit 1
fi
exit 0
