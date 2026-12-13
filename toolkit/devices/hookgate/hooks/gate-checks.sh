#!/bin/sh
# 八道判据共用段（2026-12-13 批）：pre-commit 与 pre-merge-commit 都调本件——
#   判据只此一份，两个钩子都只是薄壳；不许复制两份判据。
# 调的设备一律经总台起（`python3 sih <设备>`；位置由总台按键表取，本件不写死位置）。
# 页根：随附 sh 壳（tools/ledger_page_root.sh）已随 36376f2a 删除，不复活——
#   页账形态下核签面要页根，而 git 直驱本钩子时没有提交门设备替它注入（ZCode 2026-12-12 探针：
#   直驱提交在第一道就红「页账形态下体检面无页根可审」）。故核签这一步改经账本正门
#   `ledger-launch` 起：页根仍只由法源给（正门按 py/ledger_page_root.py 唯一实现解出并递进子进程），
#   环境里碰巧有的 SIH_LEDGER_HOME／SIH_LEDGER_DB 不作数（R126.1），先摘掉——正门也会拒继承来的位置旗。
# 快速面三道（任一红即拦）：
#   一、核签红线（`signoff check`：未签包／越权签／包账不符）任一红即拦；
#   二、Lean 语义档（`lean-sketch --all --semantic`：全册按语义档译成 Lean 真类型并逐本
#      类型检查；跑门不改脏工作区）任一红即拦——找不到 lean 也拦（失败关闭，不开懒门）；
#   三、潮汐事务（`tide-poc --hook`：自检＋全档大潮）任一红即拦。
# 尾部另挂：铭牌快面（`plate-map --staged`）／执法登记快面（`enforcement-registry --staged`）
#   （任一红即拦）；执法候选面快面（2026-12-13 R40-o3 批：暂存区的
#   generated/model/enforcement-candidates.tsv 须与按**待提交树**现扫的结果逐字节同，否则拦）；
#   手册续鲜（generated/handbook/HANDBOOK.md 过期即在**待提交树**里重算并随本笔提交，重算红＝拦）。
#   全量面照旧走 `python3 sih gates`。
# 第七道（2026-12-12 R36-HG3 批，用户裁定「硬编码要阻塞」）：硬编码门（`hardcoding-guard --staged`，
#   真拦态 SIH_HARDCODING_GUARD_MODE=block）——暂存面对 HEAD 判：本笔新增硬编码位置串／新件命中／
#   同数替换任一即拦；基线件须有人签（读不到页账即红，失败关闭）。
# 第八道（2026-12-13 R39-DUP3 批，RUL device-tide-and-identity／ZCode 裁 R541）：设备判重门
#   （`plate-map --cards --staged`）——只判本笔索引树：toolkit/devices/ 下新设备必须有能进册的卡、
#   卡必须读得懂且对得上代码、身份（进类型序／出类型序／验收内容）不得与在册设备相同；
#   存量无卡设备只许减不许增（基线两单只减不增）。失败关闭。
# 回执（2026-12-12 R476 批）：八道全绿后、exit 0 之前，把「树哈希＋读数摘要」写进
#   $GDIR/gate-receipt（两行：tree=<git write-tree>／checks=<摘要前 16 位十六进制>）。
#   写者＝本件（pre-commit 与 pre-merge-commit 共用）；贴者＝prepare-commit-msg；
#   验者＝pre-push（推送时逐笔取该提交的树与回执值对表，不等即拦）。
#   任何一道红都不写回执；开头先清旧回执，回执不许跨笔复用。
cd "$(git rev-parse --show-toplevel)" || exit 1
GDIR=$(git rev-parse --git-dir)
rm -f "$GDIR/gate-receipt"
[ -d "$HOME/.elan/bin" ] && PATH="$HOME/.elan/bin:$PATH"
export PATH

# 待提交树（staged tree，2026-12-13 R40-o3 批）：判读与重渲只看**将进提交的内容**（索引），
# 不看工作树。第一道（signoff check）遇「法源面改了、没签」会在工作树留一行 drift 副产物
# （records/ledger/signoffs-legacy/signoffs.ndjson）——旧手册步读工作树，会把这行渲进手册，
# 提交进去的手册对应「没被提交的状态」，干净树复渲即红而闸是绿的（DG1 实锤）。
# 故手册续鲜与执法候选面一律在「索引导出树」上判／渲：导出树＝git checkout-index -a。
# 落位：git-dir 下的专用子目录（不进系统临时目录）；用完即清，只删自己刚建的那一棵。
STAGE_TREE=
cleanup_stage_tree() {
  [ -n "$STAGE_TREE" ] || return 0
  [ -d "$STAGE_TREE" ] || return 0
  case "$STAGE_TREE" in
    "$GDIR"/gate-stage.*) ;;
    *) return 0 ;;
  esac
  python3 - "$STAGE_TREE" <<'PY'
import shutil, sys
p = sys.argv[1] if len(sys.argv) > 1 else ''
if p:
    shutil.rmtree(p, ignore_errors=True)
PY
  STAGE_TREE=
}
mount_stage_tree() {
  [ -n "$STAGE_TREE" ] && return 0
  STAGE_TREE=$(mktemp -d "$GDIR/gate-stage.XXXXXX") || exit 1
  git checkout-index -a --prefix="$STAGE_TREE/" || exit 1
}
trap cleanup_stage_tree EXIT INT TERM

unset SIH_LEDGER_HOME SIH_LEDGER_DB
out1=$(python3 sih ledger-launch --ticket pre-commit -- signoff check 2>&1)
if [ $? -ne 0 ]; then
  echo "[GRA-14 拦] 没有签核包（或有未签包）的提交不许进仓。核签红线："
  echo "$out1" | tail -5
  echo "处置：签包（python3 sih signoff sign <hash> --by 你 --reason 理由）或驳包，或卸下本批改动。"
  exit 1
fi

if ! command -v lean >/dev/null 2>&1; then
  echo "[Lean 语义拦] PATH 里没有 lean（失败关闭：没有判卷机就不放行）。装 elan 或把 ~/.elan/bin 加进 PATH。"
  exit 1
fi
out2=$(python3 sih lean-sketch --all --semantic 2>&1)
if [ $? -ne 0 ]; then
  echo "[Lean 语义拦] 语义档类型检查红（公式翻不成真 Lean 类型或类型不过检，最早一道闸）："
  echo "$out2" | tail -8
  echo "处置：改公式草稿或符号表／种类册后重跑 python3 sih lean-sketch --all --semantic 至绿。"
  exit 1
fi

# 潮汐事务门：自检＋全档大潮（身份/账本/夹具/死边任一红即拦）。
out3=$(python3 sih tide-poc --hook 2>&1)
if [ $? -ne 0 ]; then
  echo "[潮汐事务拦] 潮汐自检红（身份/账本/全档大潮/夹具任一红）："
  echo "$out3" | tail -8
  echo "处置：照输出修法源；重渲 generated/ 后 git add；改既有公式须带 core/law/rebases/ 申报。"
  exit 1
fi

# 铭牌门：只判暂存面——改铭牌卡或聚合面的那一笔，暂存集里必须有新增/修改且已签发的裁定，
# 且索引与聚合面须新鲜。全量面由覆盖门（plate-map --check 内的 HEAD 判法）兜底。
out4=$(python3 sih plate-map --staged 2>&1)
if [ $? -ne 0 ]; then
  echo "[铭牌门拦] 改铭牌卡必须同笔带已签发裁定，且索引/聚合面要一并重生成："
  echo "$out4" | tail -6
  echo "处置：随改立裁定（core/law/rulings/<slug>.md，人签）并重跑 python3 sih plate-map --write。"
  exit 1
fi

# 执法登记门快面：暂存面只判登记册 schema（形状）；authority（改登记必挂已签裁定）归
# 第 25 道门对 HEAD 判——绕得过这里，绕不过那里。
out5=$(python3 sih enforcement-registry --staged 2>&1)
if [ $? -ne 0 ]; then
  echo "$out5" | head -2
  exit 1
fi

# 执法候选面快面（2026-12-13 R40-o3 批）：暂存区里的候选面必须等于「按暂存树现扫」的结果。
# 旧闸只查登记册形状，鲜度只有一条测试管——改了法源件却没重扫也能过闸。失败关闭。
mount_stage_tree
CAND_REL=generated/model/enforcement-candidates.tsv
if [ ! -f "$STAGE_TREE/$CAND_REL" ]; then
  echo "[执法候选拦] 暂存树里缺 ${CAND_REL}（失败关闭）：先跑 python3 sih enforcement-registry scan 重扫后暂存。"
  exit 1
fi
cp "$STAGE_TREE/$CAND_REL" "$STAGE_TREE/.candidates-staged" || exit 1
out5b=$( cd "$STAGE_TREE" && python3 sih enforcement-registry scan 2>&1 )
if [ $? -ne 0 ]; then
  echo "[执法候选拦] 按暂存树重扫失败（失败关闭）："
  echo "$out5b" | tail -5
  exit 1
fi
if ! cmp -s "$STAGE_TREE/$CAND_REL" "$STAGE_TREE/.candidates-staged"; then
  echo "[执法候选拦] 暂存区里的 $CAND_REL 与按暂存树现扫的结果不一致（候选面陈旧）："
  echo "  处置：跑 python3 sih enforcement-registry scan 重扫后重新暂存（git add ${CAND_REL}）。"
  exit 1
fi

# 手册续鲜（handbook auto-refresh）：generated/handbook/HANDBOOK.md 是 `sih handbook` 的机械投影。
# 按**待提交树**（索引导出树）--check：红（暂存树里过期）＝在暂存树当场重算，把结果写回工作树的
# 件并 git add；因此提交进去的手册＝按暂存树渲的那份，与提交后干净树复渲逐字节同（旧实现在工作树
# 渲染，工作树未暂存差异会混入）。重算本身红（输入缺件／形状坏）＝失败关闭拦下，不放行半份手册。
# 本步居各门之后：门红仍先拦，续鲜不代门放行。
mount_stage_tree
out6=$( cd "$STAGE_TREE" && python3 sih handbook --check 2>&1 )
if [ $? -ne 0 ]; then
  if ! refresh=$( cd "$STAGE_TREE" && python3 sih handbook 2>&1 ); then
    echo "[handbook 续鲜拦] generated/handbook/HANDBOOK.md 过期且重算失败（失败关闭）："
    echo "$refresh" | tail -5
    exit 1
  fi
  cp "$STAGE_TREE/generated/handbook/HANDBOOK.md" "generated/handbook/HANDBOOK.md" || exit 1
  git add generated/handbook/HANDBOOK.md
  echo "[handbook 续鲜] generated/handbook/HANDBOOK.md 已过期，按待提交树重渲并随本笔提交。重渲 diff（截前 8 行）："
  echo "$refresh" | head -8
  git diff --cached --numstat -- generated/handbook/HANDBOOK.md
fi

# AGENTS 续鲜（2026-12-13 批）：仓根 AGENTS.md 是 `sih guide --agents` 的机械投影（裁定件一改，
# 「裁定：N 件」那行即陈旧）。--check 红且红因是「AGENTS.md 陈旧或被手改（重渲 diff 非零）」＝
# 当场重渲并 git add 随本笔提交（自愈，不拦）；重渲失败即拦。其它红因照旧拦——只认这一种红因，
# 重渲后若仍红（别的门面问题还在）也照旧拦，不拿续鲜代门放行。本步居各门之后，门红仍先拦。
out6b=$(python3 sih guide --check 2>&1)
if [ $? -ne 0 ]; then
  case "$out6b" in
    *"AGENTS.md 陈旧或被手改（重渲 diff 非零）"*)
      if ! refresh=$(python3 sih guide --agents 2>&1); then
        echo "[AGENTS 续鲜拦] AGENTS.md 陈旧且重渲失败（失败关闭）："
        echo "$refresh" | tail -5
        exit 1
      fi
      git add AGENTS.md
      out6b=$(python3 sih guide --check 2>&1)
      if [ $? -ne 0 ]; then
        echo "[AGENTS 续鲜拦] 重渲后 guide --check 仍红（其它红因照旧拦）："
        echo "$out6b" | tail -8
        exit 1
      fi
      echo "[AGENTS 续鲜] AGENTS.md 已陈旧，重渲并随本笔提交。"
    ;;
    *)
      echo "[guide 拦] guide --check 红（非 AGENTS 陈旧红因照旧拦）："
      echo "$out6b" | tail -8
      exit 1
    ;;
  esac
fi

# 硬编码门：暂存面对 HEAD 判——本笔新增硬编码位置串／新件有命中／同数替换任一即拦；
# 基线件须有人签（读不到页账即红，失败关闭）。真拦态＝SIH_HARDCODING_GUARD_MODE=block。
out7=$(SIH_HARDCODING_GUARD_MODE=block python3 sih hardcoding-guard --staged 2>&1)
if [ $? -ne 0 ]; then
  echo "[硬编码拦] 本笔新增硬编码位置串（新件命中／条数涨／同数替换），或基线件未签："
  echo "$out7" | tail -8
  echo "处置：改成经键表取位（core/paths.toml）并重跑；确属登记位则走豁免登记；基线要动则走人签重钉。"
  exit 1
fi

# 设备判重门：只判这一笔要提交的树——toolkit/devices/ 下新设备必有卡、卡必读得懂且对得上代码、
# 身份（进的类型序，出的类型序，验收内容）不得与在册设备相同；存量无卡设备只许减不许增。失败关闭。
out8=$(python3 sih plate-map --cards --staged 2>&1)
if [ $? -ne 0 ]; then
  echo "[设备判重拦] 新设备没有设备卡／卡读不懂或对不上代码／与在册设备身份相同（重复发明）／存量基线只许减不许增："
  echo "$out8" | tail -12
  echo "处置：新设备补 card.toml（schema architecture-prep/device-card@2，类型名取自 core/law/contract-types.toml）；重复的改为复用或先下架旧的；修卡后重跑。"
  exit 1
fi

# 八道全绿：写回执（tree＝当前索引的树；checks＝八道读数摘要前 16 位）。只用 git，不依赖 shasum／sha256sum。
ALL="$out1
$out2
$out3
$out4
$out5
$out5b
$out6
$out6b
$out7
$out8"
TREE=$(git write-tree) || exit 1
DIGEST=$(printf '%s' "$ALL" | git hash-object --stdin | cut -c1-16)
printf 'tree=%s\nchecks=%s\n' "$TREE" "$DIGEST" > "$GDIR/gate-receipt"
exit 0
