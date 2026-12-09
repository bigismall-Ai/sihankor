#!/usr/bin/env python3
"""设备脚手架（scaffold）——一句话规格进，五件待签草稿出。工具面纯生成器，判据不私设。

用法：
    python3 scaffold.py "<一句话规格>" [--in 输入型]... [--out 输出型] [--effect] [--name 设备名] [--out-dir 目录]
    python3 scaffold.py --check [草稿目录]
退出码：0＝ok；1＝check 红；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending——forms_pending 列五件待签草稿）。

设备契约（RUL scaffold-device；本件是工具面：纯生成器、不进运行时、不落账面、不写法源）：
  · 生成物全部 resolved=false 语义＝待签草稿（每件文件头标「脚手架草稿，人审改后走正门」），
    人点头才落正；草稿落 drafts/scaffold/<名>/（drafts/ 已 gitignore），--out-dir 可指定他处。
  · 五件出：
      1. plate.toml           铭牌草稿（NPL-01 三格：sig 按 --in/--out 机械推、spec=规格句、
                              prov=「待签：人填出处」；--effect 标效应类并在 spec 注「记录不重算」）
      2. device.py            Python 实现骨架（devices.py 风格片段：函数骨架＋docstring 契约＋
                              自证模板——纯件预置「两跑同输出」断言〔THM-04 最小口径〕、
                              效应件预置「读到的值连同不确定度入账」骨架〔ONT-24〕；TODO 标人填处）
      3. device.rs            Rust 骨架（devices.rs 风格片段：同名函数骨架＋对表钩子注释，标 TODO）
      4. witness.toml         见证夹具三例（正／反／边界，期望值 TODO 人填，量词域若需要给模板）
      5. plans-fragment.toml  PCM 最小任务（plans.toml 单设备组件片段＋predict 字段模板）
        ＋ fixtures/          夹具目录骨架（世界面＋期望面双面草案一件）
  · 人签落正门的路径（四步齐才算合入，RUL scaffold-device §一）：铭牌人签（三格齐、prov 填
    真实出处裁定）→ 实现合入（ironbird 面 devices 件的 REGISTRY 与
    真机内核 devices.rs 的 registry_get 双侧同批）→ 夹具填值（期望面人算并
    独立核验）→ 对表门绿（铁鸟门＋真机对表门重跑绿）。
  · --check：对五件模板自身做格式门（铭牌三格齐、夹具有域、plans 类型字面闭合＝全部类型
    字面落在铭牌口型闭集内、Python 片段可编译、Rust 片段带对表钩子）＋负例夹具若干证闸可杀；
    检的是形状不是语义——判据人签，本件不私设（不判规格对错、不起名、不查词册）。
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
TOOL = "scaffold"
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
#: 草稿落点＝仓根下的工作草稿目录（非册内位，非法源、非生成物面——drafts/ 已 gitignore）。
DRAFTS = REPO_ANCHOR / "drafts" / "scaffold"
NAME_RE = re.compile(r"[a-z][a-z0-9_]*\Z")           # 设备名＝标识符形（dev_<名>／fn dev_<名> 都要合法）
TODO = "TODO(人填)"
HEADER = "脚手架草稿，人审改后走正门（resolved=false 语义：待签；RUL scaffold-device）"
PREDICT_PREFIXES = ("world:", "expect:")              # 预测面口径前缀闭集（法源闭集，扩集走正门）
FIVE = ("plate.toml", "device.py", "device.rs", "witness.toml", "plans-fragment.toml")
KINDS = ("正", "反", "边界")


def emit(status: str, detail, code: int, forms: list | None = None) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": forms or []}, ensure_ascii=False))
    return code


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


# ==========================================================================
# 一、口形：铭牌 sig 机械推与草稿门切法
#     （权威解析器＝ironbird 面 devices 件的 parse_plate_sig，合入时网关实切；
#      此处只造形状与查形状，同一机械规则，不构成第二语义权威）
# ==========================================================================
def build_sig(ins: list[str], out: str, effect: bool, spec: str) -> str:
    """sig 按 --in/--out 机械推：效应件 nil（ONT-08／ONT-12）；单口裸名；多口元组括号。"""
    if effect:
        left, cat, tail = "nil", "效应件", "；照 ONT-08／ONT-12 无输入口"
    else:
        left = ins[0] if len(ins) == 1 else "(" + ", ".join(ins) + ")"
        cat, tail = "计算件", ""
    return "口：" + left + " → " + out + "（" + cat + "：" + spec + tail + "）"


def _sig_left(sig: str) -> str | None:
    m = re.search(r"口：(.+?)（", sig)
    return m.group(1).strip() if m else None


def draft_sig_ports(sig: str) -> tuple[list[str], list[str]] | None:
    """草稿门切口形：返回 (入口槽名列表, 出口型列表)；效应件入口为空列表；切不出返回 None。"""
    left = _sig_left(sig)
    if left is None:
        return None
    l, arrow, r = left.partition("→")
    if not arrow or not r.strip():
        return None

    def slots(part: str) -> list[str]:
        part = part.strip()
        if part.startswith("(") and part.endswith(")"):
            return [s.strip() for s in part[1:-1].split(",") if s.strip()]
        return [part] if part else []

    ins = slots(l)
    if ins == ["nil"]:
        return [], slots(r)
    return ins, slots(r)


# ==========================================================================
# 二、五件渲染（全部无时间戳无随机：同一规格两跑字节同）
# ==========================================================================
def render_plate(name: str, sig: str, spec: str, effect: bool) -> str:
    spec_line = spec + ("（记录不重算）" if effect else "")
    return "\n".join([
        "# " + HEADER + "。",
        "# 合入路径：人签后按 NPL-01 三格合入 device-plates 铭牌册（core_law 键）——prov 换真实出处裁定、",
        "# ruling 填裁定 slug；同口同规格登记即拒（NPL-02）由登记门执。",
        "# 注意：铭牌合入后即被孤儿门盯（coverage 设备面执法＝AUD-02／AUD-05 孤儿纪律的",
        "# 设备面：每张在册铭牌必须被 ironbird 面 plans 册至少一个组件引用，否则设备孤儿红；",
        "# 本草稿第 5 件 plans-fragment.toml 就是最小考卷）。",
        "",
        "[[plate]]",
        'id = "' + _esc(name) + '"',
        'sig = "' + _esc(sig) + '"',
        'spec = "' + _esc(spec_line) + '"',
        'prov = "待签：人填出处"',
        'ruling = "' + TODO + '：出处裁定 slug"',
        "",
    ])


def render_device_py(name: str, sig: str, spec: str, effect: bool, out: str) -> str:
    cat = "效应件" if effect else "计算件"
    port = _sig_left(sig) or ""
    L = ["# " + HEADER + "。",
         "# 合入路径：ironbird 面 devices 件——dev_" + name + " 与 _attest_" + name + " 并入、",
         '# REGISTRY 登记 "' + name + '": dev_' + name + " 一行、attest_all 的 per 表加一行；",
         "# 前置＝铭牌（本草稿第 1 件 plate.toml）人签合入 device-plates 铭牌册（网关 ONT-15 对表）。",
         ""]
    if not effect:
        L += [
            "def dev_" + name + "(inputs: dict, ctx: dict) -> Val:",
            '    """' + name + "（" + cat + "：" + port + "）——" + spec + "。",
            "",
            "    契约（铭牌 spec 逐句对表，件内不猜）：",
            "      - " + spec + "；",
            "      - 口名逐字取自铭牌 sig（ONT-01）；拿不到／不合口即报错不猜（DeviceError）；",
            "      - 出口不确定度＝进口包络 inherit_unc（ONT-24 最小选择：不缩小、不加码）。",
            '    """',
            "    # " + TODO + "：按铭牌 spec 实现机械行为——判据不私设，照 spec 逐句对表。",
            "    t = inputs[\"" + _esc(_sig_in_hint(sig)) + "\"]  # 口名逐字取自铭牌 sig（ONT-01）",
            "    _ = ctx  # 纯件不读世界（效应件才读 ctx 夹具）",
            "    # " + TODO + "：机械计算……",
            "    n = 0  # " + TODO + "：占位值，换机械算出的真值",
            "    return Val(\"" + _esc(out) + "\", n, inherit_unc(inputs))  # 出口型＝铭牌出口「" + out + "」",
            "",
            "",
            "def _attest_" + name + "(fixtures, run) -> list[tuple[str, bool, str]]:",
            "    \"\"\"自证模板（吃本草稿第 4 件 witness.toml 人填后的三例；铭牌 spec 所言逐句断言）：",
            "    纯件同输入两跑输出逐字同（THM-04 最小口径，pure 正式定义候办）。\"\"\"",
            "    out: list[tuple[str, bool, str]] = []",
            "    # " + TODO + "：正例——夹具输入断言输出＝铭牌 spec 所言（期望值来自 witness.toml 正例）。",
            "    # " + TODO + "：反例——违铭牌行为必抛 DeviceError（报错不猜），不吞不猜。",
            "    # " + TODO + "：边界例——照 spec 定边界（空输入／最末位／极值），期望值人算并独立核验。",
            "    sample = {\"" + _esc(_sig_in_hint(sig)) + "\": Val(\"" + _esc(_sig_in_hint(sig))
            + "\", \"" + TODO + "\")}",
            "    a, b = run(dict(sample), {}), run(dict(sample), {})",
            '    out.append(("两跑同输出（THM-04 最小口径）", canon_val(a) == canon_val(b), ""))',
            "    return out",
            ""]
    else:
        L += [
            "def dev_" + name + "(inputs: dict, ctx: dict) -> Val:",
            '    """' + name + "（" + cat + "：" + port + "）——" + spec + "（记录不重算）。",
            "",
            "    契约（铭牌 spec 逐句对表，件内不猜）：",
            "      - " + spec + "（记录不重算）；",
            "      - 无输入口（ONT-08／ONT-12），有输入即拒；",
            "      - 读到的值连同不确定度一并入账（效应件读世界，世界带来不确定度——ONT-24）。",
            '    """',
            "    if inputs:",
            '        raise DeviceError("' + _esc(name) + ' 无输入口（ONT-08／ONT-12）")',
            "    # " + TODO + "：读夹具世界（RUL iron-bird-env 限度：非真 IO；记录不重算——读到的原始值照录）。",
            '    doc = _read_world(ctx["fixture_rel"])',
            "    # " + TODO + "：从世界面读出值与不确定度（字段照铭牌 spec 定）。",
            "    return Val(\"" + _esc(out) + "\", {" + _esc(TODO) + ": doc.get(" + _esc(TODO) + ")},",
            "               unc={" + _esc(TODO) + ": 0.0})  # " + TODO + "：读到的值连同不确定度入 unc 槽",
            "",
            "",
            "def _attest_" + name + "(fixtures, run) -> list[tuple[str, bool, str]]:",
            "    \"\"\"自证模板（吃本草稿第 4 件 witness.toml 人填后的三例）：记录不重算——",
            "    读数与夹具世界面记录逐字相等；读到的值连同不确定度入 unc 槽（ONT-24）。\"\"\"",
            "    out: list[tuple[str, bool, str]] = []",
            "    # " + TODO + "：正例——读数＝夹具记录逐字相等（记录不重算）。",
            "    # " + TODO + "：反例——拿不到世界即报错不猜。",
            "    # " + TODO + "：边界例——照 spec 定边界。",
            '    v = run({}, {"fixture_rel": ' + _esc(TODO) + ', "fixture_name": ' + _esc(TODO) + "})",
            '    out.append(("读到的值连同不确定度入账（记录不重算，ONT-24）", v.unc is not None, ""))',
            "    return out",
            ""]
    return "\n".join(L)


def _sig_in_hint(sig: str) -> str:
    """生成骨架里示范用的第一个口名（多口取第一口示范，其余口人照添）。"""
    ports = draft_sig_ports(sig)
    if not ports or not ports[0]:
        return TODO
    return ports[0][0]


def render_device_rs(name: str, sig: str, spec: str, effect: bool, out: str) -> str:
    cat = "效应件" if effect else "计算件"
    port = _sig_left(sig) or ""
    L = ["// " + HEADER + "。",
         "// 合入路径：真机内核的 devices.rs——dev_" + name + " 并入、registry_get 的",
         '// match 加 "' + name + '" => Some(dev_' + name + ') 一行；前置＝Python 侧同批合入',
         "//（双侧同批纪律：单侧扩即红，RUL rust-core-v1）。",
         "// 对表钩子：与 ironbird 面 devices 件的 dev_" + name + " 逐字节同口径——合入后",
         "// 真机对表门（crosscheck 设备 --check）必须重跑绿；测试向量照 Python 侧",
         "// 实跑产出（tests 里 hash_val_python_vectors 的向量出处规矩：期望值全部来自 Python 真产出）。",
         "",
         "/// " + name + "（" + cat + "：" + port + "）——" + spec + "。"]
    if not effect:
        slot = _sig_in_hint(sig)
        L += [
            "/// 口名逐字取自铭牌 sig（ONT-01）；出口不确定度＝进口包络（ONT-24 最小选择）。",
            "fn dev_" + name + "(ins: &Inputs, _ctx: &Ctx) -> CoreResult<Val> {",
            "    // " + TODO + "：缺口报错不猜（CoreError::new）；与 Python 侧同式。",
            "    let t = ins.get(\"" + _esc(slot) + "\")",
            "        .ok_or_else(|| CoreError::new(\"" + _esc(name) + " 缺「" + _esc(slot)
            + "」口（铭牌 sig）\"))?;",
            "    // " + TODO + "：按铭牌 spec 实现机械行为（与 Python 侧 dev_" + name + " 同式）。",
            "    let _ = t;",
            "    Ok(Val {",
            "        vtype: \"" + _esc(out) + "\".into(),",
            "        data: VData::Int(0), /* " + TODO + "：占位值，换机械算出的真值 */",
            "        unc: inherit_unc(ins),",
            "    })",
            "}"]
    else:
        L += [
            "/// 无输入口（ONT-08／ONT-12）；读到的值连同不确定度一并入账（记录不重算，ONT-24）。",
            "fn dev_" + name + "(ins: &Inputs, ctx: &Ctx) -> CoreResult<Val> {",
            "    if !ins.is_empty() {",
            "        return Err(CoreError::new(\"" + _esc(name) + " 无输入口（ONT-08／ONT-12）\"));",
            "    }",
            "    // " + TODO + "：读夹具世界（ctx.world_doc；记录不重算——读到的原始值照录，与 Python 同式）。",
            "    let doc = ctx.world_doc(ctx.fixture_rel)?;",
            "    // " + TODO + "：从世界面读出值与不确定度（字段照铭牌 spec 定，与 Python 同式）。",
            "    let _ = doc;",
            "    Ok(Val {",
            "        vtype: \"" + _esc(out) + "\".into(),",
            "        data: VData::Map(vec![/* " + TODO + "：世界面字段 */]),",
            "        unc: Some(VData::Map(vec![/* " + TODO + "：读到的值连同不确定度入 unc 槽 */]),)",
            "    })",
            "}"]
    return "\n".join(L) + "\n"


def render_witness(name: str, sig: str) -> str:
    ports = draft_sig_ports(sig) or ([], [])
    ins, _outs = ports
    L = ["# " + HEADER + "。",
         "# 见证夹具三例（正／反／边界）——期望值 " + TODO + "：造夹具时机械算出并独立核验",
         "# （RUL iron-bird-env §二 期望面口径；预测侧读这里不跑设备）。",
         "# 合入路径：人填值后并入设备自证（ironbird 面 devices 件的 _attest_" + name + "）与 PCM 期望面。",
         ""]
    notes = {
        "正": "为什么这是正例（照铭牌 spec 逐句：spec 所言的行为在该输入上成立）",
        "反": "反例＝违铭牌行为（应报错不猜的输入／应拒绝的用法——DeviceError 必抛）",
        "边界": "边界例（空输入／最末位／极值——照 spec 定边界）",
    }
    for kind, key in (("正", "pos"), ("反", "neg"), ("边界", "edge")):
        L += ["[[case]]",
              'id = "' + _esc(name + "-" + key) + '"',
              'kind = "' + kind + '"',
              'note = "' + _esc(TODO + "：" + notes[kind]) + '"',
              'expect = "' + _esc(TODO + "：期望输出（人算并独立核验）") + '"']
        if ins:
            L.append("[case.input]")
            for slot in ins:
                L.append('"' + _esc(slot) + '" = "' + _esc(TODO + "：" + kind + "例输入（域元素）") + '"')
        else:
            L += ["[case.input]",
                  '"world" = "' + _esc(TODO + "：世界面记录（效应件读夹具世界——记录不重算）") + '"']
        L.append("")
    L += ["# 量词域模板（契约含量词时用——如「全部标题都数到」＝ ∀ 标题 ∈ 文本；人裁是否需要，",
          "# 需要则枚举域元素供自证遍历）：",
          "# [domain]",
          '# "' + _esc(ins[0] if ins else "world") + '" = ["' + _esc(TODO + "：域元素一") + '", "'
          + _esc(TODO + "：域元素二") + '"]',
          ""]
    return "\n".join(L)


def render_plans_fragment(name: str, sig: str, effect: bool, out: str) -> str:
    ports = draft_sig_ports(sig) or ([], [])
    ins = ports[0]
    comp = name + "_smoke"
    L = ["# " + HEADER + "。",
         "# PCM 最小任务（RUL iron-bird-env §二）：把新设备接进一个单设备组件——合入路径",
         "# ironbird 面 plans 册组件节并入、夹具草案并入 ironbird 面夹具目录。",
         "# 注意（闭集三处，扩集走正门＝人签改法源侧实现，双侧同批）：",
         "#   夹具种类闭集现＝card／clock（pcm.load_fixtures）——新种类需扩；",
         "#   预测面口径闭集＝world:file/raw/clock｜expect:normalized/hits/age/verdict",
         "#   （devices.expect_face_value 与 pcm.predict_step_value）——新口径需扩；",
         "#   验收判据声明式闭集＝nonempty／fields／equals（gateway.evaluate_accepts）。",
         "# 组件名与门名是占位（" + TODO + "：人裁实义名）。",
         "",
         "[component." + comp + "]",
         'world = "' + _esc(TODO + "：夹具种类（card／clock；新种类需扩 pcm.load_fixtures 闭集）") + '"',
         "",
         "[component." + comp + ".param]",
         "# ONT-16 参数即规格非空——" + TODO + "：参数照实义改（名与值都是占位）。"]
    binds = []
    for i, slot in enumerate(ins):
        pkey = "p" + str(i)
        L.append(pkey + " = { type = \"" + _esc(slot) + "\", value = \"" + _esc(TODO) + "\" }")
        binds.append('{ slot = "' + _esc(slot) + '", type = "' + _esc(slot)
                     + '", from = { param = "' + pkey + '" } }')
    if not ins:
        L.append("# 效应件无输入口（ONT-08／ONT-12）——param 仍须非空（ONT-16）：给组件留一个人裁参数。")
        L.append("p0 = { type = \"" + _esc(out) + "\", value = \"" + _esc(TODO) + "\" }")
    predict_default = ("world:" if effect else "expect:") + TODO
    L += ["",
          "[[component." + comp + ".plan]]",
          'device = "' + _esc(name) + '"  # 铭牌人签后网关对表（ONT-15）',
          'predict = "' + _esc(predict_default)
          + '"  # 预测面口径：world:*（效应件读世界面）｜expect:*（纯件读夹具记录定值）——前缀闭集',
          "bind = [" + ("\n  " + ",\n  ".join(binds) + ",\n" if binds else "") + "]"]
    if effect:
        L += ["# " + TODO + "：若铭牌出口是元组，照 clock_pair 的 fields 形声明（逐字段名对铭牌）。",
              "out = { type = \"" + _esc(out) + "\" }"]
    else:
        L.append("out = { type = \"" + _esc(out) + "\" }")
    L += ["",
          "[component." + comp + ".accepts]",
          "gate = \"" + _esc(name + "_gate") + "\"  # " + TODO + "：门名照实义改",
          'spec = "' + _esc(TODO + "：验收判据（声明式口径：nonempty／fields／equals）") + '"',
          'on_last = { type = "' + _esc(out) + '", equals = "' + _esc(TODO) + '" }',
          ""]
    return "\n".join(L)


def render_fixture_draft(name: str) -> str:
    return "\n".join([
        "# " + HEADER + "。",
        "# 夹具目录骨架（世界面＋期望面双面，RUL iron-bird-env §二）：人签后并入",
        "# ironbird 面夹具目录的 <名>.toml；注意夹具种类闭集现＝card／clock（pcm.load_fixtures）——",
        "# 新种类需人签扩展（本草稿按 card 形示范，人裁实形）。",
        "",
        "[card]",
        'id = "' + _esc(name + "-fixture") + '"',
        'raw = "' + _esc(TODO + "：世界面正文（效应件读这里；纯件组件也给任务一个世界锚）") + '"',
        "",
        "[expect]",
        '# ' + TODO + "：期望面键名照 predict 口径定（如 normalized／hits／age／verdict 或新键），",
        "# 期望值＝造夹具时机械算出并独立核验（预测侧读这里，不跑设备）。",
        'expectation = "' + _esc(TODO + "：期望值") + '"',
        "",
    ])


def render_all(spec: str, ins: list[str], out: str, effect: bool, name: str) -> dict[str, str]:
    """五件（＋夹具骨架）一次全出：{相对路径: 文件内容}。"""
    sig = build_sig(ins, out, effect, spec)
    return {
        "plate.toml": render_plate(name, sig, spec, effect),
        "device.py": render_device_py(name, sig, spec, effect, out),
        "device.rs": render_device_rs(name, sig, spec, effect, out),
        "witness.toml": render_witness(name, sig),
        "plans-fragment.toml": render_plans_fragment(name, sig, effect, out),
        "fixtures/" + name + "-fixture.toml": render_fixture_draft(name),
    }


# ==========================================================================
# 三、格式门（检形状不检语义；全部纯函数——负例夹具吃同一批函数）
# ==========================================================================
def gate_plate(text: str) -> list[str]:
    """铭牌三格齐（NPL-01）＋ sig 形状（口：…→…（…））。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return ["plate.toml 不是合法 TOML：" + str(e).splitlines()[0][:80]]
    rows = doc.get("plate", [])
    if not isinstance(rows, list) or len(rows) != 1:
        return ["plate.toml 应恰一张 [[plate]]（得 " + str(len(rows)) + " 张）"]
    row = rows[0]
    for k in ("id", "sig", "spec", "prov"):
        if not str(row.get(k, "")).strip():
            problems.append("铭牌缺三格之一：" + k + "（NPL-01：口、规格、出处）")
    if str(row.get("sig", "")).strip() and draft_sig_ports(str(row["sig"])) is None:
        problems.append("铭牌 sig 切不出口形（应形如 口：<口> → <出口>（<类目：…>））")
    return problems


def gate_device_py(text: str, name: str, effect: bool) -> list[str]:
    """Python 片段可编译＋两函数在场＋自证模板对口（纯件两跑／效应件入账）。"""
    problems: list[str] = []
    try:
        compile(text, "device.py", "exec")
    except SyntaxError as e:
        problems.append("device.py 编译不过（第 " + str(e.lineno) + " 行：" + str(e.msg) + "）")
    if "def dev_" + name + "(" not in text:
        problems.append("device.py 缺 dev_" + name + " 函数骨架")
    if "def _attest_" + name + "(" not in text:
        problems.append("device.py 缺 _attest_" + name + " 自证模板")
    want = "读到的值连同不确定度入账" if effect else "两跑同输出"
    if want not in text:
        problems.append("device.py 自证模板缺「" + want + "」预置断言（" + ("效应件入账" if effect else "THM-04 最小口径") + "）")
    if TODO not in text:
        problems.append("device.py 缺 " + TODO + " 人填标记")
    return problems


def gate_device_rs(text: str, name: str) -> list[str]:
    """Rust 片段带同名函数＋registry 挂点＋对表钩子注释。"""
    problems: list[str] = []
    if "fn dev_" + name + "(" not in text:
        problems.append("device.rs 缺 dev_" + name + " 函数骨架")
    if "registry_get" not in text:
        problems.append("device.rs 缺 registry_get 挂点注释（合入位置）")
    if "对表钩子" not in text:
        problems.append("device.rs 缺对表钩子注释（双侧同批纪律，RUL rust-core-v1）")
    if TODO not in text:
        problems.append("device.rs 缺 " + TODO + " 人填标记")
    return problems


def gate_witness(text: str, sig: str) -> list[str]:
    """夹具有域：三例齐（正／反／边界）＋每例输入域＝铭牌入口槽集＋期望值在场。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return ["witness.toml 不是合法 TOML：" + str(e).splitlines()[0][:80]]
    cases = doc.get("case", [])
    kinds = [str(c.get("kind", "")) for c in cases]
    for k in KINDS:
        if k not in kinds:
            problems.append("witness.toml 缺 " + k + " 例（三例缺一不可）")
    ports = draft_sig_ports(sig) if sig else None
    want_slots = set(ports[0]) if ports else set()
    for c in cases:
        cid = str(c.get("id", "?"))
        inp = c.get("input", {})
        if not isinstance(inp, dict):
            problems.append(cid + " 输入域不是表")
            continue
        got = set(inp)
        if got != (want_slots if want_slots else {"world"}):
            problems.append(cid + " 输入域 " + "、".join(sorted(got)) + " ≠ 铭牌入口域 "
                            + ("、".join(sorted(want_slots)) if want_slots else "world（效应件）"))
        if not str(c.get("expect", "")).strip():
            problems.append(cid + " 缺期望值（" + TODO + "）")
    if "量词域" not in text:
        problems.append("witness.toml 缺量词域模板注（含量词契约时人裁启用）")
    return problems


def gate_plans_fragment(text: str, plate_text: str) -> list[str]:
    """plans 类型字面闭合：组件三件齐＋步骤设备＝铭牌 id＋接线类型字面全落在铭牌口型闭集内。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return ["plans-fragment.toml 不是合法 TOML：" + str(e).splitlines()[0][:80]]
    try:
        plate = tomllib.loads(plate_text)["plate"][0]
    except (tomllib.TOMLDecodeError, KeyError, IndexError):
        return ["plans 片段对表需要 plate.toml 先过格式门"]
    sig = str(plate.get("sig", ""))
    ports = draft_sig_ports(sig)
    if ports is None:
        return ["plans 片段对表需要铭牌 sig 先切出口形"]
    ins, outs = ports
    closed = set(ins) | set(outs)                    # 铭牌口型闭集：plans 的类型字面全落在这里
    comps = doc.get("component", {})
    if not comps or len(comps) != 1:
        return ["plans-fragment.toml 应恰一件组件（最小任务＝单设备组件）"]
    cname, comp = next(iter(comps.items()))
    if not str(comp.get("world", "")).strip():
        problems.append(cname + " 缺 world（吃哪种夹具）")
    params = comp.get("param") or {}
    if not params:
        problems.append(cname + " 缺参数（ONT-16 参数即规格非空）")
    for pk, p in params.items():
        if str(p.get("type", "")) not in closed:
            problems.append(cname + " 参数 " + pk + " 型 " + repr(p.get("type"))
                            + " 不在铭牌口型闭集 " + "、".join(sorted(closed)) + " 内")
    steps = comp.get("plan") or []
    if len(steps) != 1:
        problems.append(cname + " 应恰一步（单设备组件；得 " + str(len(steps)) + " 步）")
    for i, st in enumerate(steps):
        if st.get("device") != plate.get("id"):
            problems.append(cname + " 步" + str(i) + " 设备 " + repr(st.get("device"))
                            + " ≠ 铭牌 id " + repr(plate.get("id")))
        pred = str(st.get("predict", ""))
        if not pred.startswith(PREDICT_PREFIXES):
            problems.append(cname + " 步" + str(i) + " predict " + repr(pred)
                            + " 不在口径前缀闭集（world:｜expect:）")
        slots = [b.get("slot") for b in st.get("bind", [])]
        if slots != ins:
            problems.append(cname + " 步" + str(i) + " 口名 " + str(slots) + " ≠ 铭牌入口 " + str(ins))
        for b in st.get("bind", []):
            if b.get("type") not in closed:
                problems.append(cname + " 步" + str(i) + " 边型 " + repr(b.get("type"))
                                + " 不在铭牌口型闭集 " + "、".join(sorted(closed)) + " 内")
            src = b.get("from") or {}
            if "param" in src and src["param"] not in params:
                problems.append(cname + " 步" + str(i) + " 边引用不存在的参数 " + repr(src.get("param")))
        if str((st.get("out") or {}).get("type", "")) not in set(outs):
            problems.append(cname + " 步" + str(i) + " 出口型 " + repr((st.get("out") or {}).get("type"))
                            + " 不在铭牌出口 " + "、".join(outs) + " 内")
    acc = comp.get("accepts") or {}
    if not str(acc.get("gate", "")).strip():
        problems.append(cname + " 缺验收门（ONT-17）")
    if not acc.get("on_last"):
        problems.append(cname + " 验收门没挂口（on_last 缺）")
    elif str(acc["on_last"].get("type", "")) not in set(outs):
        problems.append(cname + " 验收挂口型 " + repr(acc["on_last"].get("type"))
                        + " 不在铭牌出口 " + "、".join(outs) + " 内")
    return problems


def gate_fixture_draft(text: str) -> list[str]:
    """夹具骨架双面齐：世界面节＋期望面节（域＝夹具的输入域与期望域）。"""
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return ["夹具骨架不是合法 TOML：" + str(e).splitlines()[0][:80]]
    problems: list[str] = []
    if "card" not in doc:
        problems.append("夹具骨架缺世界面节（按 card 形示范；新种类人裁后照实形改）")
    if "expect" not in doc:
        problems.append("夹具骨架缺期望面节（expect；预测侧读这里）")
    return problems


def gate_draft_set(files: dict[str, str]) -> list[str]:
    """五件齐＋交叉对表（plans 对铭牌、witness 对铭牌、两种语言面对铭牌 id）。"""
    problems: list[str] = []
    for rel in list(FIVE) + ["fixtures/"]:
        if not any(p == rel or p.startswith("fixtures/") for p in files):
            problems.append("缺 " + rel)
    if problems:
        return problems
    plate_text = files["plate.toml"]
    problems += gate_plate(plate_text)
    try:
        plate = tomllib.loads(plate_text)["plate"][0]
    except (tomllib.TOMLDecodeError, KeyError, IndexError):
        return problems
    name = str(plate.get("id", ""))
    sig = str(plate.get("sig", ""))
    ports = draft_sig_ports(sig)
    effect = ports is not None and not ports[0]
    problems += gate_device_py(files["device.py"], name, effect)
    problems += gate_device_rs(files["device.rs"], name)
    problems += gate_witness(files["witness.toml"], sig)
    problems += gate_plans_fragment(files["plans-fragment.toml"], plate_text)
    for rel, text in files.items():
        if rel.startswith("fixtures/"):
            problems += gate_fixture_draft(text)
    return problems


# ==========================================================================
# 四、负例夹具（闸可杀：每道格式门给坏料证红，不自己证明自己）
# ==========================================================================
def _selftest_fixtures() -> list[tuple[str, bool, str]]:
    spec, ins, out, name = "自检内置样例：数文本里的标题数", ["Text"], "标题数", "sample_device"
    good = render_all(spec, ins, out, False, name)
    good_eff = render_all("自检内置样例：读一次世界钟", [], "钟读数对", True, "sample_effect")

    def red(fn, *a) -> bool:
        return bool(fn(*a))

    out_rec: list[tuple[str, bool, str]] = []

    def rec(nm, ok, detail=""):
        out_rec.append((nm, bool(ok), str(detail)))

    rec("正例·纯件五件过格式门", not gate_draft_set(good),
        "；".join(gate_draft_set(good)[:2]))
    rec("正例·效应件五件过格式门", not gate_draft_set(good_eff),
        "；".join(gate_draft_set(good_eff)[:2]))
    bad = dict(good)
    bad["plate.toml"] = good["plate.toml"].replace('prov = "待签：人填出处"\n', "")
    rec("闸可杀·铭牌缺出处格即红（NPL-01）", red(gate_plate, bad["plate.toml"]))
    bad = dict(good)
    bad["plate.toml"] = good["plate.toml"].replace(
        'sig = "口：Text → 标题数（计算件：' + spec + '）"',
        'sig = "数文本出数，没有口形"')
    rec("闸可杀·铭牌 sig 无口形即红", red(gate_plate, bad["plate.toml"]))
    bad = dict(good)
    bad["device.py"] = good["device.py"] + "\n\ndef broken(:\n"
    rec("闸可杀·Python 片段语法错即红", red(gate_device_py, bad["device.py"], name, False))
    bad = dict(good)
    bad["witness.toml"] = good["witness.toml"].replace('kind = "边界"', 'kind = "旁例"')
    rec("闸可杀·见证缺边界例即红（三例缺一不可）", red(gate_witness, bad["witness.toml"],
        '口：Text → 标题数（计算件：' + spec + "）"))
    bad = dict(good)
    bad["witness.toml"] = good["witness.toml"].replace('"Text" = "', '"别的口" = "', 1)
    rec("闸可杀·见证输入域不对铭牌入口即红", red(gate_witness, bad["witness.toml"],
        '口：Text → 标题数（计算件：' + spec + "）"))
    bad = dict(good)
    bad["plans-fragment.toml"] = good["plans-fragment.toml"].replace(
        '{ slot = "Text", type = "Text", from = { param = "p0" } }',
        '{ slot = "Text", type = "别的型", from = { param = "p0" } }')
    rec("闸可杀·plans 边型不在口型闭集即红", red(gate_plans_fragment, bad["plans-fragment.toml"],
        good["plate.toml"]))
    bad = dict(good)
    bad["plans-fragment.toml"] = good["plans-fragment.toml"].replace(
        'predict = "expect:' + TODO + '"', 'predict = "guess:xxx"')
    rec("闸可杀·predict 口径前缀不在闭集即红", red(gate_plans_fragment, bad["plans-fragment.toml"],
        good["plate.toml"]))
    bad = dict(good)
    bad["device.rs"] = good["device.rs"].replace("fn dev_" + name + "(", "fn dev_other(")
    rec("闸可杀·Rust 片段缺同名函数即红", red(gate_device_rs, bad["device.rs"], name))
    return out_rec


# ==========================================================================
# 五、命令面
# ==========================================================================
def cmd_generate(argv: list[str]) -> int:
    spec = argv[0]                                   # 第一参数＝一句话规格（main 已保证非选项）
    ins, out, effect, name, out_dir = [], None, False, None, None
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--in":
            ins.append(argv[i + 1])
            i += 2
        elif a == "--out":
            out = argv[i + 1]
            i += 2
        elif a == "--effect":
            effect = True
            i += 1
        elif a == "--name":
            name = argv[i + 1]
            i += 2
        elif a == "--out-dir":
            out_dir = argv[i + 1]
            i += 2
        else:
            return emit("usage", "不认识的参数：" + a, 2)
    if not str(spec).strip():
        return emit("usage", 'scaffold.py "<一句话规格>" [--in 输入型]... [--out 输出型] '
                             "[--effect] [--name 设备名] [--out-dir 目录]", 2)
    if effect and ins:
        return emit("usage", "--effect（效应件）与 --in 不可同给：效应件无输入口（ONT-08／ONT-12）", 2)
    if not effect and not ins:
        return emit("usage", "计算件至少一口输入（--in）；效应件（无输入）加 --effect", 2)
    out = out or ("TODO出口型")
    name = name or "unnamed_device"
    if not NAME_RE.match(name):
        return emit("usage", "设备名须是小写字母开头的 snake_case 标识符（dev_<名>／fn dev_<名> 要合法）；"
                             "概念本名人定（承已立名，立名前查词册）", 2)
    files = render_all(spec.strip(), ins, out, effect, name)
    base = Path(out_dir) if out_dir else DRAFTS / name
    base = base if base.is_absolute() else REPO_ANCHOR / base
    for rel, text in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def disp(p: Path) -> str:
        try:
            return str(p.relative_to(ROOT))
        except ValueError:
            return str(p)

    todo_count = sum(text.count(TODO) for text in files.values())
    print("  设备草稿 " + name + "（" + ("效应件" if effect else "计算件") + "）："
          + "口：" + ("nil" if effect else ("、".join(ins))) + " → " + out)
    print("  五件出（＋夹具骨架），全部待签——" + str(todo_count) + " 处 " + TODO + " 人填：")
    for rel in files:
        print("    " + disp(base / rel))
    print("  人签落正门四步（RUL scaffold-device §一）：铭牌人签 → 实现双侧合入 → 夹具填值 → 对表门绿")
    return emit("ok", {"name": name, "dir": disp(base), "effect": effect,
                       "in": ins, "out": out, "todo_marks": todo_count,
                       "files": sorted(files)}, 0,
                forms=sorted(disp(base / rel) for rel in files))


def cmd_check(argv: list[str]) -> int:
    results: list[tuple[str, bool, str]] = []
    if argv:
        d = Path(argv[0])
        d = d if d.is_absolute() else REPO_ANCHOR / d
        if not d.is_dir():
            return emit("reject", "草稿目录不在：" + str(d), 1)
        files: dict[str, str] = {}
        for p in sorted(d.rglob("*.toml")):
            files[str(p.relative_to(d))] = p.read_text(encoding="utf-8")
        for p in sorted(d.rglob("*.py")):
            files[str(p.relative_to(d))] = p.read_text(encoding="utf-8")
        for p in sorted(d.rglob("*.rs")):
            files[str(p.relative_to(d))] = p.read_text(encoding="utf-8")
        problems = gate_draft_set(files)
        try:
            dname = str(d.relative_to(ROOT))
        except ValueError:
            dname = str(d)
        results.append(("草稿目录 " + dname + " 五件过格式门", not problems,
                        "；".join(problems[:3])))
    else:
        results += _selftest_fixtures()
    passed = sum(1 for _, ok, _ in results if ok)
    for nm, ok, detail in results:
        mark = "PASS" if ok else "FAIL"
        line = "  [" + mark + "] " + nm
        if detail and not ok:
            line += "   ← " + detail
        print(line)
    print("  " + str(passed) + "/" + str(len(results)) + " 项通过（检形状不检语义——判据人签，工具面不私设）")
    return emit("ok" if passed == len(results) else "reject",
                {"fixtures": {"pass": passed, "total": len(results)}},
                0 if passed == len(results) else 1)


def main(argv: list[str]) -> int:
    try:
        if not argv:
            return emit("usage", 'scaffold.py "<一句话规格>" [--in 输入型]... [--out 输出型] '
                                 "[--effect] [--name 设备名] [--out-dir 目录] ｜ --check [草稿目录]", 2)
        if argv[0] == "--check":
            return cmd_check(argv[1:])
        if argv[0].startswith("--"):
            return emit("usage", "第一参数应是一句话规格（引号括起），选项跟后面", 2)
        return cmd_generate(argv)
    except (OSError, ValueError, IndexError, tomllib.TOMLDecodeError) as e:
        return emit("error", type(e).__name__ + ": " + str(e), 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
