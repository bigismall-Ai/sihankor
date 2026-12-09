"""探活策略册装载面（core/law/liveness-policy.toml）＋停滞计时器＋取消标记。

授权链：用户 2026-11-25 裁定「防止无限跑，或者模型内部幻觉死循环，**是引擎的
防故障机制**，而不是拍脑袋的数字兜底」＋内层上限全撤（批㉞）→ 本件 → 执法面
（engine.py 轮次/批次层、runner.py 工位/整题层、providers.py＋gateway.py 在途
事件面、judge.py 判卷墙钟面）。

**最重要的一条红线**：本册的秒数是**停滞判据**（连续无进展时长），**不是时长
配额**；本册不设任何「总时长上限」。任务总耗时再长也不因总时长被杀——只要它
还在持续出可观测进展（长程任务：监控一个月的波动，每轮都有新读数），计时器一直
被重置，永不触发。改判据＝改本件，不走改码（码里零字面量）。

本件是 runtime 面的读册器（py 面不消费本册——无副本）。
"""
from __future__ import annotations 

import fnmatch 
import os 
import signal 
import time 
from pathlib import Path 
import desk_wake as _wake # noqa: E402  仓位置一律按键取

def __getattr__ (name :str ):
    """模块级位置常量：**用到时再求值**（PEP 562）。

    导入期不取路径——本模块可被不经总台唤醒的路径直接 import（测试侧导法）；
    真用到时由 desk_wake 失败关闭（工具不许自己找仓根）。
    """
    _lazy ={
    'LIVENESS_POLICY':lambda :_wake .path_join ('core_law','liveness-policy.toml'),
    }
    if name in _lazy :
        return _lazy [name ]()
    raise AttributeError (f"module {__name__ !r } has no attribute {name !r }")

    #: 册子路径（现读 `core/law/liveness-policy.toml`；环境变量可覆盖——测试用）。
LIVENESS_POLICY_ENV ="SIH_LIVENESS_POLICY"

#: 层名（与执法面的循环一一对应；码里零字面量，名字住本件 `[liveness]` 段的键）。
LAYERS =("job","seat","batch","round")


class LivenessPolicyError (Exception ):
    """探活册不合口径（缺件／坏件／缺段／缺键）——一律拒载（失败关闭）。"""


def _repo_root ()->Path :
    """仓根＝往上找带 core/law 的那层。"""
    here =Path (__file__ ).resolve ()
    for candidate in here .parents :
        if (candidate /"core"/"law").is_dir ():
            return candidate 
    raise LivenessPolicyError (f"找不到仓根（往上没有 core/law）：{here }")


ROOT =_repo_root ()

#: 装载结果记忆化：键＝(件路径, mtime)——册子改了即换血。
_CACHE :dict [tuple [str ,float ],dict ]={}


def policy_path (path :Path |None =None )->Path :
    """册子路径：显式路径 > 环境变量 SIH_LIVENESS_POLICY > 仓内默认件。"""
    if path is not None :
        return Path (path )
    env =str (os .environ .get (LIVENESS_POLICY_ENV ,"")or "").strip ()
    return Path (env )if env else __getattr__('LIVENESS_POLICY') 


def _read_toml (path :Path )->dict :
    import tomllib 
    try :
        return tomllib .loads (path .read_text (encoding ="utf-8"))
    except (OSError ,UnicodeDecodeError ,tomllib .TOMLDecodeError )as exc :
        raise LivenessPolicyError (f"探活册读不了（fail-closed）：{path }：{exc }")from exc 


def load_policy (path :Path |None =None )->dict :
    """装载探活册（fail-closed：缺件／坏件＝拒载点名）。"""
    p =policy_path (path )
    try :
        stamp =p .stat ().st_mtime 
    except OSError as exc :
        raise LivenessPolicyError (f"探活册不在场（fail-closed）：{p }：{exc }")from exc 
    key =(str (p ),stamp )
    if key in _CACHE :
        return _CACHE [key ]
    doc =_read_toml (p )
    for section in ("liveness","cancel","probe","patch_lock","nonconvergence"):
        if section not in doc or not isinstance (doc [section ],dict ):
            raise LivenessPolicyError (f"探活册缺段 [{section }]：{p }")
    for key_name in ("job_stall_s","seat_stall_s","batch_stall_s","round_stall_s",
    "round_notice_stall_s"):
        if key_name not in doc ["liveness"]:
            raise LivenessPolicyError (f"探活册缺键 [liveness].{key_name }：{p }")
    if not str (doc ["cancel"].get ("cancel_marker")or ""):
        raise LivenessPolicyError (f"探活册缺键 [cancel].cancel_marker：{p }")
    _CACHE [key ]=doc 
    return doc 


def _num (doc :dict ,key :str )->float :
    value =doc ["liveness"].get (key )
    try :
        out =float (value )
    except (TypeError ,ValueError ):
        raise LivenessPolicyError (f"[liveness].{key } 不是数：{value !r }")from None 
    return out if out >0 else 0.0 


def stall_threshold (layer :str ,path :Path |None =None )->float :
    """某层的**连续无进展**阈值（秒）；0＝该层不判停滞（不是「上限为零」）。"""
    doc =load_policy (path )
    key =f"{str (layer )}_stall_s"
    if key not in doc ["liveness"]:
        raise LivenessPolicyError (f"探活册无此层：{key }")
    return _num (doc ,key )


def round_notice_threshold (path :Path |None =None )->float :
    """轮次层「时间维停滞提醒」阈值（秒）——提醒不是判死。"""
    doc =load_policy (path )
    return _num (doc ,"round_notice_stall_s")


def probe_ttl_s (path :Path |None =None )->float :
    """局中端口复检的探针结果缓存 TTL（秒）。"""
    doc =load_policy (path )
    try :
        return max (0.0 ,float (doc ["probe"].get ("ttl_s")or 0 ))
    except (TypeError ,ValueError ):
        raise LivenessPolicyError (f"[probe].ttl_s 不是数：{doc ['probe'].get ('ttl_s')!r }")


def patch_lock_mode (path :Path |None =None )->str :
    """R7 锁档位：`block`（缺省，拒用补丁）／`warn`（只落事件，照旧跑）。"""
    doc =load_policy (path )
    mode =str (doc ["patch_lock"].get ("mode")or "block").strip ().lower ()
    if mode not in ("block","warn"):
        raise LivenessPolicyError (f"[patch_lock].mode 越闭集：{mode !r }")
    return mode 


def test_path_patterns (path :Path |None =None )->tuple [str ,...]:
    """命中即算「动了测试文件」的路径模式（fnmatch 口径）。"""
    doc =load_policy (path )
    patterns =doc ["patch_lock"].get ("test_path_patterns")or []
    if not isinstance (patterns ,(list ,tuple )):
        raise LivenessPolicyError ("[patch_lock].test_path_patterns 不是表")
    return tuple (str (p )for p in patterns )


    # ══════════════════════════════════════════════════════════════════════
    # 重复同结果不收敛检测（批㊷ 第⑦件）
    # ══════════════════════════════════════════════════════════════════════


def nonconvergence (path :Path |None =None )->dict :
    """不收敛检测的判据段（现读探活册 `[nonconvergence]`）。"""
    return dict (load_policy (path ).get ("nonconvergence")or {})


def _nc_num (doc :dict ,key :str )->int :
    try :
        value =int (doc .get (key )or 0 )
    except (TypeError ,ValueError ):
        raise LivenessPolicyError (f"[nonconvergence].{key } 不是整数：{doc .get (key )!r }")from None 
    return max (0 ,value )


def nc_nudge_after (path :Path |None =None )->int :
    """N：连续多少次同结果 → 投强提醒。"""
    return _nc_num (nonconvergence (path ),"nudge_after")


def nc_close_after (path :Path |None =None )->int :
    """M：强提醒后再连续多少次仍不变 → 收口。"""
    return _nc_num (nonconvergence (path ),"close_after")


def nc_tools (path :Path |None =None )->tuple [str ,...]:
    """参与检测的工具名集合（现读；空表＝不检测）。"""
    raw =nonconvergence (path ).get ("tools")or []
    if not isinstance (raw ,(list ,tuple )):
        raise LivenessPolicyError ("[nonconvergence].tools 不是表")
    return tuple (str (t ).strip ()for t in raw if str (t ).strip ())


def nc_nonconv_submit_tools (path :Path |None =None )->tuple [str ,...]:
    """重复失败序列的**真实交付**工具名集合（批87补五；现读；缺省＝空）。

    **与绿色计数同源**（同一语义：交付＝`task_done`／`present`；自报判定
    `report_verdict` 不是交付——批87补三口径）。读册器缺省＝空表＝不判交付
    （旧会话逐字节不变）。
    """
    raw =nonconvergence (path ).get ("nonconv_submit_tools")or []
    if not isinstance (raw ,(list ,tuple )):
        raise LivenessPolicyError (
        "[nonconvergence].nonconv_submit_tools 不是表")
    return tuple (str (t ).strip ()for t in raw if str (t ).strip ())


def nc_count_as_judged (path :Path |None =None )->bool :
    """收口后是否**计 judged**（进验收失败分母）——现读，缺省＝计。"""
    return bool (nonconvergence (path ).get ("count_as_judged",True ))


def nc_wrapup_after (path :Path |None =None )->int :
    """催交补一条：连续这么多次同结果且仍失败 → 催交提醒**也**要投。"""
    return _nc_num (nonconvergence (path ),"wrapup_after")


    # ══════════════════════════════════════════════════════════════════════
    # ① 验收全绿不交卷（批㊻ 第①件）
    # ══════════════════════════════════════════════════════════════════════


def nc_green_nudge_after (path :Path |None =None )->int :
    """N：连续多少次「全绿且没交卷」→ 投强催交（提醒不是判死）。"""
    return _nc_num (nonconvergence (path ),"green_stall_nudge")


def nc_green_close_after (path :Path |None =None )->int :
    """M：强催交投出后，再连续多少次「全绿且没交卷」→ 强制收口判卷。"""
    return _nc_num (nonconvergence (path ),"green_stall_close")


def nc_green_submit_tools (path :Path |None =None )->tuple [str ,...]:
    """哪些工具算「交卷了」（绿了就交卷＝不算停滞）。"""
    raw =nonconvergence (path ).get ("green_stall_submit_tools")or []
    if not isinstance (raw ,(list ,tuple )):
        raise LivenessPolicyError ("[nonconvergence].green_stall_submit_tools 不是表")
    return tuple (str (t ).strip ()for t in raw if str (t ).strip ())


def nc_green_count_as_judged (path :Path |None =None )->bool :
    """收口后是否**计 judged**（进验收失败分母）——现读，缺省＝计。"""
    return bool (nonconvergence (path ).get ("green_stall_count_as_judged",True ))


def result_green (result )->bool :
    """跑测结果「**全绿**」的判据（零题目知识）。

    口径：**判卷面给的验收标记优先**（`acceptance_green`——bench 面知道
    「这次跑测覆盖了判卷面的验收节点没有」）；没有这个标记时回落设备自己的
    `passed`（通用口径：这次跑的测试全过）。
    """
    if not isinstance (result ,dict ):
        return False 
    if "acceptance_green"in result :
        return bool (result .get ("acceptance_green"))
    return bool (result .get ("passed"))


def green_stall_streak (history ,tools ,submit_tools ,green_judge =None )->tuple [int ,str ]:
    """尾部连续「**全绿且没交卷**」的跑测次数 ＋ 本段的锚（首枚全绿的输出哈希）。

    口径（批㊻ 第①件）：
      * 从工具历史尾部往前数：**全绿**的跑测计次；遇到「交卷」工具或
        **不再全绿**的跑测即止（**全绿状态一变即归零**）；
      * **不按输出哈希断段**——发现 A 的形状就是「输出一直在变、但一直全绿」，
        按哈希断段会让本机制在发现 A 上永不触发；
      * 锚＝本段**最早**那枚全绿的输出哈希（投递标记带它：换了段＝换了局面，
        不占旧额度——照第⑦件的哈希锚先例）。

    返回 `(次数, 锚哈希)`；一次都没匹配＝`(0, "")`。

    **批87**：`green_judge` 入参＝「这次跑测算不算全绿」的判据（缺省＝既有
    `result_green` 口径，逐字节不变）。引擎侧传**注册目标**口径的判据：
    目标**真实执行且全过** ⇒ 算全绿（**不许因一个与目标无关的
    `acceptance_green`／`narrowed` 标志让会话永远跑测**——smoke8 1252 真工件：
    目标节点已 PASSED，会话却 380 轮反复跑测不能自然收卷）。
    """
    names ={str (t )for t in (tools or ())}
    if not names :
        return 0 ,""
    subs ={str (t )for t in (submit_tools or ())}
    count =0 
    anchor =""
    for item in reversed (list (history or [])):
        if not isinstance (item ,dict ):
            break 
        name =str (item .get ("tool")or "")
        if name in subs :
            break # 交卷了＝这段结束
        if name not in names :
            continue # 别的工具：不计次、也不断段
        judge =green_judge or result_green 
        if not judge (item .get ("result")):
            break # 全绿状态一变＝归零
        count +=1 
        anchor =str (item .get ("out_hash")or anchor )
    return count ,anchor 


def repeat_run (history ,tools ,submit_tools =())->tuple [int ,str ,str ]:
    """history 尾部「同一工具连续同输出哈希」的次数、那枚哈希与那个工具名。

    口径（批㊷ 第⑦件）：只看**尾部连续段**——中途输出变过一次，计数即归零
    （「输出一变即重置」）。`history` 是引擎侧的工具调用历史（每条带
    `tool` 与 `out_hash`）。`tools` ＝参与检测的工具名集合（现读册子）。

    **批87补五**：**非监测工具不参与计数、也不打断目标序列**（`continue`）。
    病根（smoke11 实测 1252）：同一失败 `out_hash` 已连续 **131 次**仍不收口
    ——工人每轮「run_tests 失败 → `report_verdict`／`read_file` → run_tests
    失败」，那些**不参与检测**的工具把尾部连续段**打断**（旧口径 `break`）
    ⇒ 每次只剩 1 次 ⇒ 强提醒／收口**永不触发**。
    口径说清：**不参与 ≠ 打断**——非监测工具既不计数、也不清零。
    监测工具的输出哈希**一变仍立即重置**（段口径不变）；空哈希／坏行照旧
    失败关闭（`break`——读不出证据就不给证据）。
    `submit_tools` ＝**真实交付**工具集合（现读册子；缺省＝空＝不判交付）：
    交付（`task_done`／`present`）**仍断段**（交卷＝这段结束，照补三绿色
    计数的交卷语义对齐）。

    返回 `(次数, 哈希, 工具名)`；一次都没匹配＝`(0, "", "")`。
    """
    names ={str (t )for t in (tools or ())}
    if not names :
        return 0 ,"",""
    subs ={str (t )for t in (submit_tools or ())}
    count =0 
    digest =""
    tool_name =""
    for item in reversed (list (history or [])):
        if not isinstance (item ,dict ):
            break 
        name =str (item .get ("tool")or "")
        if name in subs :
            break # 真实交付＝这段结束（照绿色计数口径）
        if name not in names :
            continue # 非监测工具：不计数、也不打断
        out_hash =str (item .get ("out_hash")or "")
        if not out_hash :
            break # 空哈希＝读不出证据＝失败关闭
        if not digest :
            digest =out_hash 
            tool_name =name 
        elif out_hash !=digest :
            break # 监测目标的哈希一变即重置
        count +=1 
    return count ,digest ,tool_name 


    # ══════════════════════════════════════════════════════════════════════
    # 进展跟踪器（**新信息**才算进展——同输出重复调用不算）
    # ══════════════════════════════════════════════════════════════════════


class ProgressTracker :
    """「新信息」跟踪器——停滞计时的进展口径（批㊷ 第⑦件第 2 点）。

    口径（**收紧**）：进展＝**新信息**，不是「有新行落账」。新信息三型：
      ① 一个**新事件型**出现（此前没见过的型）；
      ② 一个**新输出哈希**出现（工具输出内容变了——**同结果重复不算**）；
      ③ 一个**新文件路径**出现（碰了新料）。

    因此「反复跑同一个测试、输出一个字都不变」的幻觉死循环**永不重置计时器**
    ——停滞闸会照实判它卡住（这正是 18:32 SR 二考那个洞）。

    逐条扫（只看上次扫过之后的新事件），账本长了也不重复扫全本。
    """

    #: 算「新输出哈希」的载荷键。
    HASH_KEYS =("out_hash","sha","artifact")
    #: 算「新文件路径」的载荷键。
    PATH_KEYS =("path","file","source_path")

    def __init__ (self ):
        self ._types :set [str ]=set ()
        self ._hashes :set [str ]=set ()
        self ._paths :set [str ]=set ()
        self ._seen =0 

    def observe (self ,events )->bool :
        """看新事件；**有**新信息则返回 True（调用方据此重置停滞计时器）。"""
        changed =False 
        for ev in list (events or [])[self ._seen :]:
            self ._seen +=1 
            if not isinstance (ev ,dict ):
                continue 
            kind =str (ev .get ("type")or "")
            if kind and kind not in self ._types :
                self ._types .add (kind )
                changed =True 
            payload =ev .get ("payload")
            payload =payload if isinstance (payload ,dict )else {}
            for key in self .HASH_KEYS :
                value =payload .get (key )
                if isinstance (value ,str )and value and value not in self ._hashes :
                    self ._hashes .add (value )
                    changed =True 
            for key in self .PATH_KEYS :
                value =payload .get (key )
                if isinstance (value ,str )and value and value not in self ._paths :
                    self ._paths .add (value )
                    changed =True 
        return changed 


        # ══════════════════════════════════════════════════════════════════════
        # 停滞计时器（连续无进展时长——**不是总时长配额**）
        # ══════════════════════════════════════════════════════════════════════


class StallWatch :
    """某层的「连续无进展」计时器。

    口径（红线）：计时器只数**距上一次可观测进展**过去了多久——进展＝该层完成
    了一次可观测动作（一轮完成／一个新事件落账／一次工具返回）。因此长程任务
    （总时长很长、但每轮都有新读数）**永不触发**——本计时器不设、也不含任何
    「总时长上限」。

    进展的现查口径＝**账本最后一事件的时间**（`Ledger.last_event_at`）：新事件
    落账即重置；一段「什么事件都没落」的空白超过阈值＝停滞。

    `threshold_s` ＝ 0 → 本层不判停滞（照常跑）。
    """

    def __init__ (self ,layer :str ,threshold_s :float ):
        self .layer =str (layer )
        self .threshold_s =float (threshold_s or 0 )

    def check (self ,idle_s :float )->dict |None :
        """超阈则返回停滞事实（供落行用），否则 None。"""
        if self .threshold_s <=0 :
            return None 
        idle =max (0.0 ,float (idle_s ))
        if idle <=self .threshold_s :
            return None 
        return {"layer":self .layer ,"idle_s":round (idle ,3 ),
        "threshold_s":self .threshold_s }


def idle_since (last_event_at :float |None ,now :float |None =None )->float :
    """距账上最后一个事件过去了多少秒（无事件＝0——刚开局不算停滞）。"""
    if last_event_at is None :
        return 0.0 
    import time as _time 
    return max (0.0 ,(_time .monotonic ()if now is None else now )-float (last_event_at ))


    # ══════════════════════════════════════════════════════════════════════
    # 取消标记（外部打断路径——标记文件 + SIGTERM 同语义）
    # ══════════════════════════════════════════════════════════════════════


def cancel_marker_path (path :Path |None =None )->Path :
    """取消标记文件路径（相对仓根；本件 `[cancel].marker` 现读）。"""
    doc =load_policy (path )
    marker =str (doc ["cancel"].get ("cancel_marker")or "").strip ()
    if not marker :
        raise LivenessPolicyError ("[cancel].cancel_marker 空")
    candidate =Path (marker )
    return candidate if candidate .is_absolute ()else (ROOT /candidate )


def _cancel_payload (doc :dict ,key :str ,fallback :str )->str :
    """取消标记载荷（现读 `[cancel]`；缺键＝退回缺省文本——**不炸**）。

    载荷是**协议文本**（写方与读方对表用），不是判据——册子缺键时用缺省值，
    保证旧行为逐字节不变（显式取消载荷＝"cancel requested"，与批㊷ 同）。
    """
    value =str ((doc .get ("cancel")or {}).get (key )or "").strip ()
    return value or fallback 


def cancel_payload_text (path :Path |None =None )->str :
    """显式取消的标记载荷（人写标记时落这段文本）。"""
    return _cancel_payload (load_policy (path ),"cancel_payload","cancel requested")


def sigterm_payload_text (path :Path |None =None )->str :
    """SIGTERM 的标记载荷（信号 handler 落这段文本——与显式取消可辨）。"""
    return _cancel_payload (load_policy (path ),"sigterm_payload","sigterm")


    #: 取消来源闭集（判据侧的两个名字：码里不私设新值——载荷文本住法册）。
CANCEL_SOURCE_SIGTERM ="sigterm"
CANCEL_SOURCE_EXPLICIT ="cancel"


def cancel_source (path :Path |None =None )->str :
    """取消标记的**来源**（现读载荷文本——判据住法册，码里零字面量）。

    返回 `CANCEL_SOURCE_SIGTERM`（SIGTERM 落下的＝外层 wrapper 掐断）／
    `CANCEL_SOURCE_EXPLICIT`（人写标记＝显式叫停）。

    **读不出／形状不认识／标记不在场 ⇒ 按显式取消处置**（旧语义＝保守默认：
    认不出就不改判，不静默把显式取消升级成 wrapper_timeout）。
    """
    try :
        marker =cancel_marker_path (path )
        text =marker .read_text (encoding ="utf-8",errors ="replace").strip ()
    except (LivenessPolicyError ,OSError ):
        return CANCEL_SOURCE_EXPLICIT 
    if not text :
        return CANCEL_SOURCE_EXPLICIT 
    if text ==sigterm_payload_text (path ):
        return CANCEL_SOURCE_SIGTERM 
    return CANCEL_SOURCE_EXPLICIT 


def cancel_requested (path :Path |None =None )->bool :
    """取消标记在场？（各层循环头查——在场即优雅中止，不硬杀。）"""
    try :
        return cancel_marker_path (path ).exists ()
    except LivenessPolicyError :
        return False 


def write_cancel_marker (path :Path |None =None )->Path :
    """落取消标记（SIGTERM handler 走这条——**同一路径语义**，不是硬杀）。"""
    marker =cancel_marker_path (path )
    marker .parent .mkdir (parents =True ,exist_ok =True )
    marker .write_text (cancel_payload_text (path )+"\n",encoding ="utf-8")
    return marker 


def clear_cancel_marker (path :Path |None =None )->bool :
    """消费取消标记（**一次性**请求：被某次跑批兑现后就消失）。

    为什么要消费：取消标记是「叫停**这一局**」的请求，不是「以后所有局都不许跑」。
    不消费的话，一个残留的标记会把**后续**的跑批批次全部叫停（跨局串味）——
    本单施工中实测到过（SIGTERM 落下的标记毒化了同进程里后面几局）。
    返回 True＝标记在场且已删除；False＝不在场（或删不掉）。
    """
    try :
        marker =cancel_marker_path (path )
    except LivenessPolicyError :
        return False 
    try :
        if marker .exists ():
            marker .unlink ()
            return True 
    except OSError :
        return False 
    return False 


def install_cancel_signal_handler (path :Path |None =None )->bool :
    """装 SIGTERM handler：收到即落取消标记（**不是硬杀**——跑批层自己收尾）。

    进程级；只装一次（重复装返回 False）。非主线程装不了（返回 False，不炸）。
    """
    if getattr (install_cancel_signal_handler ,"_installed",False ):
        return False 

        # 标记路径**在装的时候**定死（不在信号到达时现读）——否则册子换了／环境变量
        # 变了，handler 会写到另一个路径上去（跨会话串味）。装时解析一次，之后
        # 一直写这一条。
    try :
        marker =cancel_marker_path (path )
    except LivenessPolicyError :
        marker =None 

    def _handler (signum ,frame ):# noqa: ANN001, ARG001
        try :
            target =marker 
            if target is None :
                target =cancel_marker_path (path )
            target .parent .mkdir (parents =True ,exist_ok =True )
            # 批83：载荷**可辨**——SIGTERM 落 `sigterm_payload`（与显式取消的
            # `cancel_payload` 不同字）⇒ 跑批层能把「外层 wrapper 掐断」与
            # 「人显式叫停」分开记账（死因 external_cancel vs wrapper_timeout）。
            target .write_text (sigterm_payload_text (path )+"\n",encoding ="utf-8")
        except Exception :# noqa: BLE001——落不成就让它跑
            pass 

    try :
        signal .signal (signal .SIGTERM ,_handler )
    except (ValueError ,OSError ,AttributeError ):
        return False 
    install_cancel_signal_handler ._installed =True # type: ignore[attr-defined]
    return True 


    # ══════════════════════════════════════════════════════════════════════
    # R7 锁：工人补丁动测试文件＝拦截
    # ══════════════════════════════════════════════════════════════════════


def parse_patch_targets (patch_text :str )->list [str ]:
    """解析补丁的目标路径（应用**前**解析）。

    口径：`diff --git a/X b/Y` 的 `b/Y`（新建文件亦然）与 `+++ b/Z` 行的 `b/Z`；
    两者都收，去重保序（前者为准——`+++` 行可能被 `/dev/null` 覆盖）。
    """
    out :list [str ]=[]
    seen :set [str ]=set ()

    def _add (raw :str )->None :
        path =str (raw or "").strip ()
        if path .startswith ("a/")or path .startswith ("b/"):
            path =path [2 :]
        if not path or path =="/dev/null":
            return 
        if path in seen :
            return 
        seen .add (path )
        out .append (path )

    for line in str (patch_text or "").splitlines ():
        if line .startswith ("diff --git "):
            rest =line [len ("diff --git "):].strip ()
            parts =rest .split (" ")
            if len (parts )>=2 :
                _add (parts [-1 ])
        elif line .startswith ("+++ "):
            _add (line [4 :].split ("\t")[0 ])
    return out 


def hits_test_paths (paths ,patterns =None )->list [str ]:
    """命中「动了测试文件」的路径清单（fnmatch 口径；`**` 与 `*` 同义）。"""
    pats =tuple (patterns )if patterns is not None else test_path_patterns ()
    hits :list [str ]=[]
    for path in paths or []:
        text =str (path or "").replace ("\\","/")
        for pat in pats :
            norm =str (pat ).replace ("\\","/")
            if fnmatch .fnmatch (text ,norm )or fnmatch .fnmatch ("/"+text ,norm ):
                hits .append (text )
                break 
    return hits 


    # ══════════════════════════════════════════════════════════════════════
    # 会话收敛闸读册器（批61 件4；判据公式住数学册 session-convergence.toml，
    # 数值住本册 [convergence]——照 LIV-05 先例：0／缺省＝闸休眠，引擎零字面量）
    # ══════════════════════════════════════════════════════════════════════


def convergence (path :Path |None =None )->dict :
    """会话收敛闸的配置段（现读探活册 `[convergence]`；缺段＝空表——闸休眠）。"""
    doc =_read_toml (policy_path (path ))
    section =doc .get ("convergence")
    return dict (section )if isinstance (section ,dict )else {}


def conv_enabled (path :Path |None =None )->bool :
    """收敛闸总开关（缺省 False＝休眠——缺段即休眠，不猜）。"""
    return bool (convergence (path ).get ("enabled",False ))


def conv_w_min (path :Path |None =None )->int :
    """W_min：缠斗最小观察窗（失败面跑测观测数；CONV-05 派生）。0／缺省＝休眠。"""
    section =convergence (path )
    raw =section .get ("w_min",0 )
    try :
        return max (0 ,int (raw ))
    except (TypeError ,ValueError ):
        return 0 


def conv_close_window_mult (path :Path |None =None )->int :
    """强制收卷级倍数：缓刑投出后窗口再涨 w_min×本值 → 收 best 快照走判卷。"""
    section =convergence (path )
    raw =section .get ("close_window_mult",2 )
    try :
        return max (1 ,int (raw ))
    except (TypeError ,ValueError ):
        return 2 


def conv_count_as_judged (path :Path |None =None )->bool :
    """收口是否计 judged（进验收失败分母）——现读，缺省＝计。"""
    return bool (convergence (path ).get ("count_as_judged",True ))


    # ══════════════════════════════════════════════════════════════════════
    # 状态条件指令（批80；镜面 v2）——判据与文案现读本册 [mirror_directive] 段
    # ══════════════════════════════════════════════════════════════════════

    #: 三条指令的 id 闭集（判据住本册 [mirror_directive].directive 段；码里零私设）。
MIRROR_DIRECTIVE_IDS =("explore_overdue","construct_stalled","budget_high_water")


def _md_int (section :dict ,key :str ,path :Path )->int :
    """段内整数键（0＝该臂关；越型＝拒载点名）。"""
    raw =section .get (key )
    if not isinstance (raw ,int )or isinstance (raw ,bool )or raw <0 :
        raise LivenessPolicyError (
        f"探活册 [mirror_directive].{key } 须 ≥0 整数（0＝该臂关）：{raw !r }：{path }")
    return int (raw )


def _md_ratio (section :dict ,key :str ,path :Path )->tuple [int ,int ]:
    """段内分数串键（整数比，不走浮点——照 no_proposal_nudge_ratio 体例）。"""
    raw =section .get (key )
    text =str (raw or "").strip ()
    num_s ,sep ,den_s =text .partition ("/")
    if not sep or not num_s .strip ().isdigit ()or not den_s .strip ().isdigit ():
        raise LivenessPolicyError (
        f"探活册 [mirror_directive].{key } 须为分数串（整数比，如 \"2/3\"）：{raw !r }：{path }")
    num ,den =int (num_s ),int (den_s )
    if num <=0 or den <=0 :
        raise LivenessPolicyError (
        f"探活册 [mirror_directive].{key } 须为正分数（分子分母皆 >0）：{raw !r }：{path }")
    return num ,den 


def mirror_directive (path :Path |None =None )->dict :
    """[mirror_directive] 段：状态条件指令的判据与文案（批80）。

    返回：``{"explore_deadline_turn": int, "construct_stall_window": int,
    "budget_high_water_ratio": (num, den), "wall_high_water_s": int,
    "texts": {id: text}}``——**数值与文案一律现读本册**（码里零字面量）。

    装载纪律（fail-closed）：
      * **段缺** ⇒ 返回空表＝**三条指令一条也不投**（照 [convergence] 先例：
        缺段＝闸休眠，不猜）；**不是**默认值兜底——没有默认阈值可猜。
      * 段**在**而键缺／越型／越界 ⇒ 抛 LivenessPolicyError（拒载点名）——
        错判据不许投指令（不跳过不默认）。
    """
    doc =load_policy (path )
    section =doc .get ("mirror_directive")
    if section is None :
        return {}
    if not isinstance (section ,dict ):
        raise LivenessPolicyError (
        f"探活册 [mirror_directive] 须为表：{policy_path (path )}")
    where =policy_path (path )
    thresholds ={
    "explore_deadline_turn":_md_int (section ,"explore_deadline_turn",where ),
    "construct_stall_window":_md_int (section ,"construct_stall_window",where ),
    "wall_high_water_s":_md_int (section ,"wall_high_water_s",where ),
    }
    thresholds ["budget_high_water_ratio"]=_md_ratio (
    section ,"budget_high_water_ratio",where )
    rows =section .get ("directive")
    if not isinstance (rows ,list )or not rows :
        raise LivenessPolicyError (
        f"探活册 [mirror_directive].directive 缺（文案住本册，码里零字面量）：{where }")
    texts :dict [str ,str ]={}
    for row in rows :
        if not isinstance (row ,dict ):
            raise LivenessPolicyError (
            f"探活册 [mirror_directive].directive 条目须为表：{where }")
        did =str (row .get ("id")or "").strip ()
        text =str (row .get ("text")or "").strip ()
        if not did or not text :
            raise LivenessPolicyError (
            f"探活册 [mirror_directive].directive 条目缺 id／text：{row !r }：{where }")
        if did not in MIRROR_DIRECTIVE_IDS :
            raise LivenessPolicyError (
            f"探活册 [mirror_directive].directive 越闭集：{did !r }"
            f"（闭集＝{list (MIRROR_DIRECTIVE_IDS )}）：{where }")
        if did in texts :
            raise LivenessPolicyError (
            f"探活册 [mirror_directive].directive id 重复：{did !r }：{where }")
        texts [did ]=text 
    missing =[d for d in MIRROR_DIRECTIVE_IDS if d not in texts ]
    if missing :
        raise LivenessPolicyError (
        f"探活册 [mirror_directive].directive 缺条目：{missing }：{where }")
    thresholds ["texts"]=texts 
    return thresholds 


    # ══════════════════════════════════════════════════════════════════════
    # 探针通道（批81）——判据现读本册 [probe_channel] 段
    # ══════════════════════════════════════════════════════════════════════

    #: 探针三值闭集（判据住本册 [probe_channel].outcomes；码里零私设闭集值）。
PROBE_OUTCOMES =("green","fail","gap")


def _pc_int (section :dict ,key :str ,where :Path ,*,minimum :int =0 )->int :
    """段内整数键（越型／越界＝拒载点名）。"""
    raw =section .get (key )
    if not isinstance (raw ,int )or isinstance (raw ,bool )or raw <minimum :
        raise LivenessPolicyError (
        f"探活册 [probe_channel].{key } 须 ≥{minimum } 整数：{raw !r }：{where }")
    return int (raw )


def _pc_text (section :dict ,key :str ,where :Path )->str :
    """段内非空文本键（缺／空＝拒载点名）。"""
    raw =section .get (key )
    text =str (raw or "").strip ()
    if not text :
        raise LivenessPolicyError (
        f"探活册 [probe_channel].{key } 缺（非空文本）：{raw !r }：{where }")
    return text 


def probe_channel (path :Path |None =None )->dict :
    """[probe_channel] 段：探针通道的判据（批81）。

    返回：``{"dir": str, "write_tool": str, "run_tool": str,
    "outcomes": (…), "test_prefix": str, "test_suffix": str,
    "timeout_s": int, "report_cap": int}``——**路径／闭集／阈值一律现读本册**
    （码里零字面量）。

    装载纪律（fail-closed，照 [mirror_directive] 同款）：
      * **段缺** ⇒ 返回空表＝**探针通道整体休眠**（两支笔不装、探针目录不判、
        补丁不剥离）——照 [convergence]／[mirror_directive] 先例：缺段＝闸休眠，
        不猜、不默认。
      * 段**在**而键缺／越型／越闭集 ⇒ 抛 LivenessPolicyError（拒载点名）。
    """
    doc =load_policy (path )
    section =doc .get ("probe_channel")
    if section is None :
        return {}
    if not isinstance (section ,dict ):
        raise LivenessPolicyError (
        f"探活册 [probe_channel] 须为表：{policy_path (path )}")
    where =policy_path (path )
    outcomes =section .get ("outcomes")
    if not isinstance (outcomes ,list )or not outcomes :
        raise LivenessPolicyError (
        f"探活册 [probe_channel].outcomes 缺（非空表）：{where }")
    seen :list [str ]=[]
    for row in outcomes :
        name =str (row or "").strip ()
        if name not in PROBE_OUTCOMES :
            raise LivenessPolicyError (
            f"探活册 [probe_channel].outcomes 越闭集：{name !r }"
            f"（闭集＝{list (PROBE_OUTCOMES )}）：{where }")
        if name in seen :
            raise LivenessPolicyError (
            f"探活册 [probe_channel].outcomes 重复：{name !r }：{where }")
        seen .append (name )
    return {
    "dir":_pc_text (section ,"dir",where ),
    "write_tool":_pc_text (section ,"write_tool",where ),
    "run_tool":_pc_text (section ,"run_tool",where ),
    "outcomes":tuple (seen ),
    "test_prefix":_pc_text (section ,"test_prefix",where ),
    "test_suffix":_pc_text (section ,"test_suffix",where ),
    "timeout_s":_pc_int (section ,"timeout_s",where ,minimum =1 ),
    "report_cap":_pc_int (section ,"report_cap",where ),
    }


def probe_dir (path :Path |None =None )->str :
    """探针目录（相对会话工作区）——段缺 ⇒ 空串＝**探针通道休眠**。"""
    return str ((probe_channel (path )or {}).get ("dir")or "")


def probe_tools (path :Path |None =None )->tuple [str ,str ]:
    """探针两支笔的工具名（写入、运行）——段缺 ⇒ 空表＝休眠。"""
    section =probe_channel (path )
    if not section :
        return ("","")
    return (str (section .get ("write_tool")or ""),str (section .get ("run_tool")or ""))


    # ══════════════════════════════════════════════════════════════════════
    # 指令持久化＋装配面断粮（批82）——判据现读本册 [directive_persist] 段
    # ══════════════════════════════════════════════════════════════════════
    #
    # 病根（smoke5／905 机械实证）：批80 的「恰投一次」是**一锤子买卖**——指令投出
    # 一次之后逐轮蒸发（turn4 在场 1 次／turn99 与 turn599 全零）。本段给的是
    # **机械事实**：条件为真期间每轮在场（带未遵循计数）＋解除条件（首次落地动作）
    # ＋断粮的工具名闭集。判据与文案全住法册，码里零字面量。


def _dp_bool (section :dict ,key :str ,where :Path )->bool :
    """段内布尔键（越型＝拒载点名）。"""
    raw =section .get (key )
    if not isinstance (raw ,bool ):
        raise LivenessPolicyError (
        f"探活册 [directive_persist].{key } 须为布尔：{raw !r }：{where }")
    return bool (raw )


def _dp_tools (section :dict ,key :str ,where :Path ,*,allow_empty :bool =False )->tuple [str ,...]:
    """段内工具名闭集（非空表；元素非空串；重复拒）。"""
    raw =section .get (key )
    if isinstance (raw ,list )and not raw and allow_empty :
        return ()
    if not isinstance (raw ,list )or not raw :
        raise LivenessPolicyError (
        f"探活册 [directive_persist].{key } 缺（非空表）：{where }")
    seen :list [str ]=[]
    for row in raw :
        name =str (row or "").strip ()
        if not name :
            raise LivenessPolicyError (
            f"探活册 [directive_persist].{key } 含空工具名：{raw !r }：{where }")
        if name in seen :
            raise LivenessPolicyError (
            f"探活册 [directive_persist].{key } 工具名重复：{name !r }：{where }")
        seen .append (name )
    return tuple (seen )


def _dp_release (section :dict ,where :Path )->dict :
    """逐条指令的**解除工具闭集**（[directive_persist.release] 子表）。

    口径：**逐条不同**（各条指令的「已遵循」动作不是同一件事——照各条文案自身
    的诉求定）。空表＝该指令**不因落地动作解除**（预算高水位＝持久至终态）。
    三条指令**必须逐条在册**（缺一条即拒载点名——不猜）。
    """
    raw =section .get ("release")
    if not isinstance (raw ,dict ):
        raise LivenessPolicyError (
        f"探活册 [directive_persist.release] 须为表：{where }")
    missing =[d for d in MIRROR_DIRECTIVE_IDS if d not in raw ]
    if missing :
        raise LivenessPolicyError (
        f"探活册 [directive_persist.release] 缺条目：{missing }：{where }")
    unknown =[str (k )for k in raw if str (k )not in MIRROR_DIRECTIVE_IDS ]
    if unknown :
        raise LivenessPolicyError (
        f"探活册 [directive_persist.release] 越闭集：{unknown }"
        f"（闭集＝{list (MIRROR_DIRECTIVE_IDS )}）：{where }")
    out :dict [str ,tuple [str ,...]]={}
    for did in MIRROR_DIRECTIVE_IDS :
        out [did ]=_dp_tools (raw ,did ,where ,allow_empty =True )
    return out 


def _dp_text (section :dict ,key :str ,where :Path ,*,slots :tuple [str ,...]=())->str :
    """段内非空文本键（缺／空＝拒载点名）；给了 slots 则占位符必须齐全。"""
    raw =section .get (key )
    text =str (raw or "").strip ()
    if not text :
        raise LivenessPolicyError (
        f"探活册 [directive_persist].{key } 缺（非空文本）：{raw !r }：{where }")
    missing =[slot for slot in slots if slot not in text ]
    if missing :
        raise LivenessPolicyError (
        f"探活册 [directive_persist].{key } 缺占位符 {missing }：{text !r }：{where }")
    return text 


def directive_persist (path :Path |None =None )->dict :
    """[directive_persist] 段：持久化与断粮的判据（批82；批86 加两键）。

    返回：``{"enabled": bool, "starve_tools": (…), "never_starve": (…),
    "retrieval_tools": (…), "release": {id: (…)}, "counter_template": str,
    "starve_template": str, "starve_note": str}``
    ——**闭集与文案一律现读本册**（码里零字面量）。

    装载纪律（fail-closed，照 [probe_channel] 同款）：
      * **段缺** ⇒ 返回空表＝**持久化与断粮整体休眠**（照 [convergence] 先例：
        缺段＝闸休眠，不猜）；
      * 段**在**而键缺／越型／越闭集 ⇒ 抛 LivenessPolicyError（拒载点名）；
      * **点名一致性**：探查相指令的文案必须**逐字包含**探针两支笔的工具名
        （现读 [probe_channel] 段）——指令点名工具是本批的判据之一，文案与工具
        名对不上即**拒载点名**（改名只改法册一处，指令不许漂）；
      * **批86 交叉判据**：never_starve 与 starve_tools 的交集非空 ⇒ 拒载
        （「永不饥饿」是结构判据，不许配置出内伤）；探针两支笔必须在
        never_starve 在册（P-209 微积配对：微分永不入冷面）。
    """
    doc =load_policy (path )
    section =doc .get ("directive_persist")
    if section is None :
        return {}
    if not isinstance (section ,dict ):
        raise LivenessPolicyError (
        f"探活册 [directive_persist] 须为表：{policy_path (path )}")
    where =policy_path (path )
    out ={
    "enabled":_dp_bool (section ,"enabled",where ),
    "starve_tools":_dp_tools (section ,"starve_tools",where ),
    "never_starve":_dp_tools (section ,"never_starve",where ),
    "retrieval_tools":_dp_tools (section ,"retrieval_tools",where ),
    "release":_dp_release (section ,where ),
    "counter_template":_dp_text (section ,"counter_template",where ,
    slots =("{first_turn}","{n}")),
    "starve_template":_dp_text (section ,"starve_template",where ,
    slots =("{tool}","{args}","{ref}")),
    "starve_note":_dp_text (section ,"starve_note",where ),
    }
    if not out ["enabled"]:
        return out 
        # 批86 交叉判据：永不饥饿与断粮两闭集不相交（交集非空＝配置内伤，拒载）。
    overlap =sorted (set (out ["never_starve"])&set (out ["starve_tools"]))
    if overlap :
        raise LivenessPolicyError (
        f"探活册 [directive_persist].never_starve 与 starve_tools 相交："
        f"{overlap }（永不饥饿是结构判据，不许断粮断到微分信号头上）：{where }")
        # 点名一致性：探查相指令的文案必须点名两支笔（探针通道开着才查）。
    probe =probe_channel (path )
    write_tool =str (probe .get ("write_tool")or "")
    run_tool =str (probe .get ("run_tool")or "")
    if write_tool and run_tool :
    # 批86：探针两支笔必须在永不饥饿闭集在册（微分信号永不入冷面）。
        missing_ns =[name for name in (write_tool ,run_tool )
        if name not in out ["never_starve"]]
        if missing_ns :
            raise LivenessPolicyError (
            f"探活册 [directive_persist].never_starve 缺探针工具 "
            f"{missing_ns }（P-209 微积配对：微分永不入冷面；工具名现读 "
            f"[probe_channel] 段）：{where }")
        texts =dict ((mirror_directive (path )or {}).get ("texts")or {})
        text =str (texts .get ("explore_overdue")or "")
        if text :
            missing =[name for name in (write_tool ,run_tool )if name not in text ]
            if missing :
                raise LivenessPolicyError (
                f"探活册 [mirror_directive].directive 的探查相文案未点名探针"
                f"工具 {missing }（工具名现读 [probe_channel] 段）：{where }")
    return out 


def directive_persist_enabled (path :Path |None =None )->bool :
    """持久化＋断粮是否开着（段缺／关＝休眠；读册器抛错时不吞——错判据不静默）。"""
    section =directive_persist (path )
    return bool (section .get ("enabled"))if section else False 


    # ══════════════════════════════════════════════════════════════════════
    # 外层墙钟（批83）——「外层 timeout 不知道局数」那个洞的判据面
    # ══════════════════════════════════════════════════════════════════════
    #
    # 病根（SIGTERM 连环案，主编排 2026-11-30 破案）：bench.cli 单次调用内引擎会
    # **自动开续局**（transport 死／LIV-05 到点），外层 `timeout 8100` 不知道局数
    # ⇒ 残局被 SIGTERM 掐掉 ⇒ 账面记 external_cancel（冒充人叫停）。
    #
    # 本段＝**跑批层**的三个判据（数值住法册，**码里零字面量**）：
    #   * `min_start_s` —— 续局**最低起步量**（外层剩余 < 它 ⇒ 不开新局，改走
    #     既有 park=queued；零新机制）；
    #   * `outer_budget_s` —— 外层预算的**缺省值**（0＝不设；真值由 CLI 旗
    #     `--outer-wall-budget` 覆盖——外层 `timeout` 的秒数是**调用面的输入**，
    #     不是判据）；
    #   * `[transport_backoff].base_s` —— 传输死退避基数（第 N 波退避＝基数×N）。
    #
    # **段缺／键缺 ⇒ 0＝不设**（照 [convergence]／[probe_channel] 先例：缺段＝闸
    # 休眠，不猜、不默认）——**零行为变化**是缺省态。


def _ow_int (section :dict ,key :str )->int :
    """整数取值（缺键／越型 ⇒ 0＝不设；不猜不炸）。"""
    try :
        return max (0 ,int (section .get (key )))
    except (TypeError ,ValueError ):
        return 0 


def outer_wall (path :Path |None =None )->dict :
    """[outer_wall] 段（批83）：``{"min_start_s": int, "outer_budget_s": int}``。

    段缺 ⇒ 两个键都 0（＝闸休眠：没有起步量、没有外层预算 ⇒ 跑批层零行为变化）。
    """
    doc =load_policy (path )
    section =doc .get ("outer_wall")
    if not isinstance (section ,dict ):
        return {"min_start_s":0 ,"outer_budget_s":0 }
    return {"min_start_s":_ow_int (section ,"min_start_s"),
    "outer_budget_s":_ow_int (section ,"outer_budget_s")}


def outer_min_start_s (path :Path |None =None )->int :
    """续局最低起步量（秒）——0＝不设（照旧：每局照开）。"""
    return int (outer_wall (path ).get ("min_start_s")or 0 )


def outer_budget_s (path :Path |None =None )->int :
    """外层墙钟预算缺省（秒）——0＝不设（跑批层不知道外层剩余）。"""
    return int (outer_wall (path ).get ("outer_budget_s")or 0 )


def transport_backoff (path :Path |None =None )->dict :
    """[transport_backoff] 段（批83）：``{"base_s": int}``（段缺 ⇒ 0＝退避不做）。"""
    doc =load_policy (path )
    section =doc .get ("transport_backoff")
    if not isinstance (section ,dict ):
        return {"base_s":0 }
    return {"base_s":_ow_int (section ,"base_s")}


def transport_backoff_base_s (path :Path |None =None )->int :
    """传输死退避基数（秒）——第 N 波退避＝基数×N；0＝关（零间隔重开＝旧行为）。"""
    return int (transport_backoff (path ).get ("base_s")or 0 )
