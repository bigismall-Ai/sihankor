#!/usr/bin/env python3
"""总门禁（gates）——一条命令跑完三十三道门；任一红即红。

用法：
    python3 py/gates.py                # 全量面（缺省，33 道门）
    python3 py/gates.py --face session # 会话面（跳 4 跑 25，见下）
退出码：0＝全绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON。

双面（自举二批 law/selfhost-bridge，2026-11-15）：会话分支真跑真提交的真活管
线里，四道门对会话工作树**天然红**——执法登记（门禁台账锚 HEAD∧干净树）、
核签与提交门（签核随数据件改动漂移）、自报（投影新鲜度）——它们只在合并时
点有意义。跳过清单住数据件 core/law/gate-faces.toml（[face.session] skip），
装载即验（点名不存在的门＝拒载）；会话面输出明标「会话面：跳过 N 道（合并
时点跑全量面）」，且**不落门禁台账行**（会话克隆里的台账行无执法位、还会污
染交付对账集合）。全量面（缺省）行为逐字节不变；双面纪律＝会话面只用于施工
类验收步，合并时点必须全量面（RUL selfhost-bridge-law）。

三十三道门（门与册双向对齐：GATES 表只写「门名、注册表命令名、固定参数」，
路径运行时从 CLI 注册表 core/law/cli-registry.toml 解析——单一事实源＝注册表；
注册表 in_gates=true 的行必须恰好被 GATES 引用一次，多／少／重复引用都红，
对齐查进本门自检并带内存负例自证）：
  1. 自检      tide-poc               （身份、拒载、潮汐、账本重放、回指列）
  2. 裁定      ruling check           （格式、编号、引用）
  3. 证书      certificates           （Lean 证明：文件、hash、命令）
  4. 见证      witness                （正反样例）
  5. 推导      derive-check           （推导边反例搜索：夹具声明的有限模型上搜「父真∧子假」，
               单一声明模型反例才判红；另核同书全册能否同时满足）
  6. 覆盖      coverage               （公式有材料锚、有见证；铭牌有考卷）
  7. 合拢      rt-check               （RT-02/03/04/05 四检：覆盖、无走私、回指可解、新鲜）
  8. 词册      terms                  （id/cn/别名/状态/释义，断言用词在册）
  9. 符号      symbols                （式子与符号表对表，派生面重算）
 10. 核签      signoff check          （政策件、签核台账与包仓五红线、D1 收签流、夹具负正测；
              RUL signoff-d0/signoff-packet/preflight-screws §三）
 11. 誊写      transcriber --check    （铭牌、事件链、账图对账；RUL transcriber-v1）
 12. Lean      lean-sketch --all --semantic（语义档：真运算真类型，与已提交生成书同档零差）
 13. 通道      intake --replay-all
 14. 视图      view --check           （模板件、回指列、材料册；RUL view-template）
 15. 铁鸟      pcm --check            （PCM 全跑＋报告新鲜度＋账链自洽＋零未处置偏差；RUL iron-bird-env）
 16. 真机对表  crosscheck --check     （Rust 核心 v0 构建＋跑批＋与铁鸟账本逐事件对表零偏差
              ＋双跑确定性＋报告新鲜度；RUL rust-core-v0）
 17. 内核对表  kernel-check --check   （Rust 判卷机核心 v1 构建＋全册身份重算与 identities.tsv
              逐行逐字节零差＋向量面 cargo test 全绿＋双跑与向量新鲜度；权威不翻，RUL rust-core-v1）
 18. 提交门    hookgate               （GRA-14 执法面在位检查）
 19. 自报      guide --check          （册盘对表：注册表恰罩仓内 CLI；usage 机械抄对表；
              AGENTS.md 生成物新鲜度——手改即红；负例四型自证。RUL cli-registry）
 20. 装配      context-assembler --check（种类注册表失败关闭＋装配六型负例＋正例＋确定性；
              RUL context-assembler）
 21. 意图链    intent-chain --selftest（INT-09..12 夹具即单测；RUL intent-chain-v0）
 22. 聊天口    chat-entry --selftest（锚点工作台＋干活循环＋拆解检出接线＋自主档位＋问句分流＋判官独立＋本地四件套：拆解全链／
              编辑四操作／规划器边契约／五触发退人闭集／自动收退重试／白名单与 --live／
              检查执法硬证（按落点扩展名族·τ 纠偏留痕）／交付卡三档／@1 老账兼容重放／
              LlmDecomposer 缺席回退／塔桥缺席退 canon-only／持久面装载回写救回／重放字节／
              三档行为·切档与临时档走账·auto 五触发照停／问句分流 task|question·
              答问路径与缺席兜底／判官独立（deep/scripted 席判官自发 llm-solo·llm 席共用
              llm-shared 不双烧·缺席原因入事件）／deep 席两跳回退 deep→llm→scripted／判同双席位
              〔CRITERIA-C7X5 三格合并式：塔判同＝格 same admit·塔判异才问交叉分格 contra/
              unrelated·交叉缺席降单席——换装批 2026-10-28 塔席换 c7-sib4ABC〕／质检闸拒复述
              〔INT-08 树良构灰条可救回·缺席免闸〕／参数缺省与 [chat-models] 保段；RUL chat-entry-mvp1）
 23. 严酷      severity check        （严酷台账：只追加账本＋哈希链、认输条件在场、严酷度与证据相符
              〔虚报低报都红〕、claim 在模型书里、状态现算；负例七型自证；RUL severe-testing）
 24. 防漂      header-claims --check （法册头注声明逐条绑机器检查：每条 claim 必有 check 且真跑、
              锚点须逐字在法册里、登记检查不许无人引用；负例五型自证；RUL header-claims）
 25. 台账      page-ledger verify     （活页账全账判定＝诚实门——生产页根 ledger/ 纯只读：
              内容寻址重算＋DAG 闭合＋冲突＋批清单恰一份〔集合相等＋后代汇合〕＋
              检查点单调＋覆盖（--require-checkpoint）＋W3 诚实面：空账永不绿、无 cutover
              的生产形账红「尚未切正」、档案锚须在盘且重算相符、史锚豁免只给被取代者
              （detail.superseded_anchors 点名不静默）；在途批（已开未收口）列
              pending 不红、过期即红（阈值住政策件 [pending]）；spec-page-ledger-v2 §9）
 26. 执法登记  enforcement-registry verify
                                    （每条法条一张执法牌：登记册装载即验＋三查对表〔执法点在场∧
              语义钉在台账最近行真绿∧对表无差〕＋门禁台账判读〔最新行 commit==HEAD ∧
              dirty=false〕＋候选面新鲜；RUL enforcement-registry-law）
 27. 模型覆盖  model-coverage       （代码机关四态闸：modeled 绿／provisional 黄／未登记红；
              RUL model-coverage-law）
 28. 真机运行时 runtime-tests        （接门批新增：runtime 侧考题逐件真跑——门跑的时候就在跑
              那些法条的执法点；钉面清单住 core/law/gate-wiring.toml）
 29. 接门      gate-wiring          （接门批新增：法条↔门表接线覆盖面机核〔钉面在位∧执法面
              在位∧留红码纪律〕＋负例四型自证）
 30. 类型层负例 type-negatives       （F1 类型真值守卫修复批新增：真跑 py/type_negatives.py
              ——装载负例〔`*` 语法已废：返回位／参数位／裸用／嵌套一律装载即拒〕＋
              合一负例〔非集合当集合传、claim／set claim 越出 declared 有限域〕；
              任一「该红不红」即红）
 33. 语句链接  formula-link --all     （B1 单书端到端批新增：定理类型必须定义等价于同一棵
              AST 渲染出的公式类型——证书门只核定理名、C1 链接件只核文字，本门核类型；
              ∧→∨／证成 True 两型负例常驻；另查一态覆盖：入线书每条公式 linked 或 assumed）

环境：证书门需要 PATH 里有 lean；真机对表与内核对表门需要 PATH 里有 cargo。若
~/.elan/bin 或 ~/.cargo/bin 存在而不在 PATH，本脚本自动放到最前（只影响本进程）。
门命令构造（注册表现读）：py/ 顶层件直跑；py/ 子包件（如 py/page_ledger/cli.py）
带相对 import、直跑必 ImportError——机械转模块形 `python3 -m <包.件>` 并补
PYTHONPATH=py（派生自注册表路径，非私设规则；与该件文档用法同款）。
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# 引导（登记形·R129.1 第二步）：本件自己的目录进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根与逻辑键一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
GATE_FACES_PATH = ROOT / "core" / "law" / "gate-faces.toml"
sys.path.insert(0, str(ROOT / "py"))
import cli_registry as cr  # noqa: E402  三方共用同一读法（sih／gates／guide），防漂成两本账
import enforcement_registry as ereg  # noqa: E402  台账写手（R2-2：每跑落一行 commit+dirty 锚树）

# GATES 表＝（门名, 注册表命令名, 固定参数）。路径不写死——运行时从注册表解析
#（单一事实源＝core/law/cli-registry.toml；改门＝注册表与 GATES 同批，对齐查红逼同步）。
GATES = [
    ("自检", "tide-poc", []),
    ("裁定", "ruling", ["check"]),
    ("证书", "certificates", []),
    ("见证", "witness", []),
    ("推导", "derive-check", []),
    ("覆盖", "coverage", []),
    ("合拢", "rt-check", []),
    ("词册", "terms", []),
    ("符号", "symbols", []),
    ("核签", "signoff", ["check"]),
    ("誊写", "transcriber", ["--check"]),
    ("Lean", "lean-sketch", ["--all", "--semantic"]),
    ("通道", "intake", ["--replay-all"]),
    ("视图", "view", ["--check"]),
    ("铁鸟", "pcm", ["--check"]),
    ("真机对表", "crosscheck", ["--check"]),
    ("内核对表", "kernel-check", ["--check"]),
    ("提交门", "hookgate", []),
    ("自报", "guide", ["--check"]),
    ("装配", "context-assembler", ["--check"]),
    ("意图链", "intent-chain", ["--selftest"]),
    ("聊天口", "chat-entry", ["--selftest"]),
    ("严酷", "severity", ["check"]),
    ("防漂", "header-claims", ["--check"]),
    # 台账门（活页账 v2 波三 F＋W3 诚实门）：生产页根 ledger/ 纯只读全账判定——
    # 门序照 plan W7 放执法登记之前（不挪既有门的执法依赖）；页根已入 git，
    # 会话工作树在场即可跑，不入会话面跳过清单。W3 诚实门（用户裁定 2026-12-04
    # 「先修检查，再按检查搬账」）把诚实判据落 verify 内部、门方命令一字不变：
    # 无 cutover 的生产形账⇒红「尚未切正」；档案锚须在盘且重算相符；史锚豁免
    # 仅给被 supersedes 取代者（点名不静默）。门红即如实红——搬账解除，不豁免。
    ("台账", "page-ledger", ["verify", "--root", "ledger", "--require-checkpoint"]),
    ("执法登记", "enforcement-registry", ["verify"]),
    ("模型覆盖", "model-coverage", []),
    ("真机运行时", "runtime-tests", []),
    ("接门", "gate-wiring", []),
    ("类型层负例", "type-negatives", []),
    # 第 30 道门（F2 法源变更签核闸）：凡改过法源面的提交，其公式身份／符号
    # 变更必须被已签事件（human／evidence／delegated，未撤）的 changes 覆盖；
    # merge 提交照算——修的是「git merge 不触发 pre-commit」这条结构性绕过。
    # 基线缺省＝总审计 A3 固定点 9b8b65c4；L2／N1 补签前本门在 master 上预期红。
    ("法源覆盖", "lawcov", ["check"]),
    # 第 32 道门（D1 方向受理程序，RUL signoff-scope-v2 §四之二）：
    # 人一句话不是公理——新裁定（签发日 ≥ 2026-12-04 且不在基线豁免清单）必须
    # 指到一条 signed 方向记录且 frozen_hash 对得上；历史裁定不追溯。
    ("方向受理", "direction", ["gate"]),
    # 第 33 道门（B1 单书端到端批，2026-12-04）：语句级链接——定理类型必须定义等价于
    # 同一棵 AST 渲染出的公式类型（证书门只核定理名、C1 链接件只核文字，本门核类型）；
    # 另查一态覆盖（入线书每条公式 linked 或 assumed，第三态红）。负例常驻两型。
    ("语句链接", "formula-link", ["--all"]),
]


def _gate_cmd(rel_path: str, args: list[str]) -> list[str]:
    """门命令构造（注册表现读，机械派生）：带相对 import 的子包件转模块形 -m。

    判据从件身现读：py/ 子包件头部用 `from .`／`from ..` 相对 import 的
    （如 py/page_ledger/cli.py）直跑必 ImportError——机械转
    `python3 -m <包.件>`（模块名由注册表路径派生，PYTHONPATH=py 由跑门循环补）；
    无相对 import 的子包件（如 py/ironbird/pcm.py，自带直跑引导）照旧直跑，
    既有门行为逐字节不变。
    """
    path = ROOT / rel_path
    parts = Path(rel_path).parts
    if parts and parts[0] == "py" and len(parts) > 2:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            text = ""
        head = text[:8192]
        if any(line.startswith(("from .", "from .."))
               for line in head.splitlines()):
            module = ".".join(Path(rel_path).with_suffix("").parts[1:])
            return [sys.executable, "-m", module, *args]
    return [sys.executable, str(path), *args]


def alignment_problems(rows: list[dict], gates=None) -> list[str]:
    """双向对齐查：注册表 in_gates=true 的行必须恰好被 GATES 引用一次（纯函数，gates 参数供负例）。"""
    table = GATES if gates is None else gates
    problems: list[str] = []
    by_name = {r["name"]: r for r in rows}
    refs = [name for _, name, _ in table]

    for i, (gate, name, _) in enumerate(table, start=1):
        row = by_name.get(name)
        if row is None:
            problems.append(f"第 {i} 道门「{gate}」引用 {name}：注册表无此行")
        elif not row["in_gates"]:
            problems.append(f"第 {i} 道门「{gate}」引用 {name}：注册表 in_gates=false（对不上）")

    counts: dict[str, int] = {}
    for name in refs:
        counts[name] = counts.get(name, 0) + 1
    for name, n in sorted(counts.items()):
        if n > 1:
            problems.append(f"{name} 被 {n} 道门引用（一门一 CLI，同 CLI 双门候裁）")

    for row in rows:
        if row["in_gates"] and row["name"] not in counts:
            problems.append(f"注册表 {row['name']} in_gates=true 却不被任何门引用")
    return problems


def alignment_selftest(rows: list[dict]) -> list[str]:
    """负例自证（内存坏料，不落盘）：篡改注册表副本三型，对齐查必须每型都抓得到。

    抓不到任何一型＝对齐查自身坏＝本门红（闸可杀不是自证，照仓规「每检查有反例」）。
    """
    problems: list[str] = []
    gated_idx = [i for i, r in enumerate(rows) if r["in_gates"]]
    if not gated_idx:
        return ["负例无法构造：注册表没有 in_gates=true 的行"]

    bad_a = copy.deepcopy(rows)                       # 型一：翻掉一行 in_gates → 对不上必红
    bad_a[gated_idx[0]]["in_gates"] = not bad_a[gated_idx[0]]["in_gates"]
    if not alignment_problems(bad_a):
        problems.append("负例型一未抓到：翻 in_gates 标志对齐查不红")

    bad_b = copy.deepcopy(rows)                       # 型二：删一行被引行 → 引用指空必红
    bad_b.pop(gated_idx[0])
    if not alignment_problems(bad_b):
        problems.append("负例型二未抓到：删注册表行对齐查不红")

    bad_c = copy.deepcopy(rows)                       # 型三：塞一行假 in_gates=true → 无人引用必红
    bad_c.append({"name": "no-such-cli", "path": "py/no_such.py", "usage": "假行",
                  "in_gates": True, "note": "", "scope": "repo"})
    if not alignment_problems(bad_c):
        problems.append("负例型三未抓到：in_gates=true 无人引用对齐查不红")
    return problems


def load_gate_faces(path: Path | None = None) -> tuple[dict[str, list[str]],
                                                       list[str]]:
    """装载门面册（失败关闭）：返回 ({face 名: skip 门名表}, 问题表)。

    跳过清单住数据件（core/law/gate-faces.toml 的 [face.<名>] skip）——装载即验：
    文件缺／TOML 坏／skip 不是字符串数组／点名不存在的门／点名重复 → 全记问题，
    调用方（main）见问题即拒载（不猜、不静默按全量面放行）。
    """
    if path is None:
        path = GATE_FACES_PATH
    problems: list[str] = []
    try:
        import tomllib
    except ImportError:  # pragma: no cover — 仓定 Python ≥3.11，防御面
        return {}, ["门面册读不了（tomllib 不可用，须 Python ≥3.11）"]
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return {}, [f"门面册读不了：{exc}"]
    known = {gate for gate, _, _ in GATES}
    faces: dict[str, list[str]] = {}
    sections = doc.get("face")
    if sections is None:
        return {}, ["门面册没有 [face.*] 段（至少要有 face.session）"]
    if not isinstance(sections, dict) or \
            not all(isinstance(v, dict) for v in sections.values()):
        return {}, [f"门面册 face 段形不对（须是 [face.<名>] 表集合）：{type(sections).__name__}"]
    for face, section in sections.items():
        skip = section.get("skip")
        if not isinstance(skip, list) or \
                not all(isinstance(item, str) for item in skip):
            problems.append(f"面 {face}：skip 须是字符串数组（现值 {skip!r}）")
            continue
        if len(set(skip)) != len(skip):
            problems.append(f"面 {face}：skip 点名重复（{skip}）")
            continue
        unknown = [item for item in skip if item not in known]
        if unknown:
            problems.append(f"面 {face}：skip 点名不存在的门 {unknown}"
                            f"（GATES 现有 {len(known)} 道）")
            continue
        faces[face] = list(skip)
    return faces, problems


def gates_for_face(face: str | None, faces: dict[str, list[str]]) -> \
        tuple[list[tuple[str, str, list[str]]], list[str]] | None:
    """按面选门：face=None → 全量 GATES；有面 → 跳过 skip 清单后的子集。

    面不在册 → None（调用方拒载——fail-closed，不静默按全量面放行）。
    """
    if face is None:
        return list(GATES), []
    skip = faces.get(face)
    if skip is None:
        return None
    return [gate for gate in GATES if gate[0] not in skip], list(skip)


def main(argv: list[str]) -> int:
    face: str | None = None
    if argv:
        if len(argv) == 2 and argv[0] == "--face":
            face = argv[1]
        else:
            print(json.dumps({"tool": "gates", "status": "usage", "detail": "gates.py",
                              "forms_pending": []}, ensure_ascii=False))
            return 2

    rows, load_problems = cr.load()
    if load_problems:
        print("  [FAIL] 注册表  （加载失败关闭）")
        for p in load_problems:
            print(f"    - {p}")
        print(json.dumps({"tool": "gates", "status": "reject",
                          "detail": {"registry": load_problems}, "forms_pending": []},
                         ensure_ascii=False))
        return 1

    align = alignment_problems(rows)
    neg = alignment_selftest(rows)
    if align or neg:
        print("  [FAIL] 对齐查  （门与注册表双向对齐）")
        for p in align + neg:
            print(f"    - {p}")
        print(json.dumps({"tool": "gates", "status": "reject",
                          "detail": {"alignment": align, "selftest": neg},
                          "forms_pending": []}, ensure_ascii=False))
        return 1

    # 门面选择（自举二批）：--face session → 按数据件 skip 清单选门；装载即验
    #（点名不存在的门＝拒载），面不在册也拒（fail-closed，不静默按全量面放行）。
    # 拒载判定一律在任何一道门开跑之前（红先于跑，不跑半程冒充全量）。
    skipped: list[str] = []
    if face is not None:
        faces, face_problems = load_gate_faces()
        if face_problems:
            print("  [FAIL] 门面册  （装载即验，失败关闭）")
            for p in face_problems:
                print(f"    - {p}")
            print(json.dumps({"tool": "gates", "status": "reject",
                              "detail": {"gate_faces": face_problems},
                              "forms_pending": []}, ensure_ascii=False))
            return 1
        picked = gates_for_face(face, faces)
        if picked is None:
            print(f"  [FAIL] 门面册没有面 {face!r}（fail-closed）")
            print(json.dumps({"tool": "gates", "status": "reject",
                              "detail": {"face": face, "faces": sorted(faces)},
                              "forms_pending": []}, ensure_ascii=False))
            return 1
        selected, skipped = picked
        print(f"  会话面：跳过 {len(skipped)} 道（{'、'.join(skipped) or '无'}）"
              "（合并时点跑全量面）")
    else:
        selected = list(GATES)

    env = dict(os.environ)
    for tool_dir, tool in ((Path.home() / ".elan" / "bin", "lean"),
                           (Path.home() / ".cargo" / "bin", "cargo")):
        if tool_dir.is_dir() and shutil.which(tool, path=env.get("PATH", "")) is None:
            env["PATH"] = str(tool_dir) + os.pathsep + env.get("PATH", "")

    by_name = {r["name"]: r for r in rows}
    failed = []
    results_map: dict[str, str] = {}
    for name, cli_name, args in selected:
        cmd = _gate_cmd(by_name[cli_name]["path"], args)
        run_env = env
        if len(cmd) > 1 and cmd[1] == "-m":
            py_dir = str(ROOT / "py")
            run_env = dict(env)
            run_env["PYTHONPATH"] = py_dir + (
                os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        proc = subprocess.run(cmd, cwd=ROOT, env=run_env,
                              capture_output=True, text=True, timeout=1800)
        tail = [ln for ln in (proc.stdout + proc.stderr).strip().splitlines() if ln.strip()]
        mark = "PASS" if proc.returncode == 0 else "FAIL"
        print(f"  [{mark}] {name}" + (f"  ← {tail[-1][:160]}" if proc.returncode else ""))
        results_map[name] = "ok" if proc.returncode == 0 else "reject"
        if proc.returncode != 0:
            failed.append(name)

    # 跑门落一行台账（R2-2：{ts, commit, dirty, gates, gates_sha} 只追加——
    # 跑门不留痕＝「最近绿」不可判；dirty 只看已跟踪件，未跟踪在制件不入判读）。
    # 会话面不落行：台账锚「HEAD∧干净树」的执法位在合并时点，会话克隆里的行
    # 无执法位，还会把台账件摆进会话树污染交付对账集合（present 实况）。
    if face is None:
        try:
            ereg.append_ledger_row(results_map)
        except Exception as exc:  # noqa: BLE001  写不进不冒充落行——执法登记门下趟会红
            print(f"  [WARN] 门禁台账落行失败：{exc}")

    detail: dict = {"failed": failed}
    if face is not None:
        detail["face"] = face
        detail["skipped"] = skipped
    print(f"  {len(selected)} 道门：{len(selected) - len(failed)}/{len(selected)} 绿")
    print(json.dumps({"tool": "gates", "status": "ok" if not failed else "reject",
                      "detail": detail, "forms_pending": []},
                     ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
