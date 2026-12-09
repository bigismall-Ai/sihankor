"""预算册装载面（core/law/budget-policy.toml）——判据住法源，本件只求值。

预算册归一批（2026-11-14，用户裁定原话：「预算不可越的数值可以改成 0，就是不设预算。」
＋「所有的跟预算相关的地方的预算需要归一到某一个具体的设置」）：预算数值归一到一张
册——场景×代理矩阵；原址（capabilities.toml 各能力面行／bench 册子 [run]／chat
SessionBudget 缺省）只留指针，数值不再散落。

本件是 runtime 面的读册器；py 面同式副本在 ``py/budget_policy.py``。从
``CORE-BEGIN`` 到 ``CORE-END`` 两枚标记之间的核心段**逐字节相同**——
``runtime/tests/test_budget_manifest.py`` 对表盯住（改一面必须同批改另一面）。
代码面零跨面 import：runtime 面不 import py/ 的任何模块，py 面不 import runtime/ 的。

装载即验（fail-closed）：册缺席／段缺席／代理段缺席／缺键／值非法（负数／非整数／
非表）＝拒载点名。装载结果记忆化（不每轮重读；册子改了即换血）。
"""
from __future__ import annotations 

import os 
import tomllib 
from pathlib import Path 
import desk_wake as _wake # noqa: E402  仓位置一律按键取

def __getattr__ (name :str ):
    """模块级位置常量：**用到时再求值**（PEP 562）。

    导入期不取路径——本模块可被不经总台唤醒的路径直接 import（测试侧导法）；
    真用到时由 desk_wake 失败关闭（工具不许自己找仓根）。
    """
    _lazy ={
    'BUDGET_POLICY':lambda :_wake .path_join ('core_law','budget-policy.toml'),
    }
    if name in _lazy :
        return _lazy [name ]()
    raise AttributeError (f"module {__name__ !r } has no attribute {name !r }")


class BudgetPolicyError (Exception ):
    """预算册不合口径（缺件／缺段／缺键／值非法）——一律拒载（失败关闭）。"""


def _repo_root ()->Path :
    """仓根＝往上找带 core/law 的那层（两面副本用同一条算法，核心段逐字节相同）。"""
    here =Path (__file__ ).resolve ()
    for candidate in here .parents :
        if (candidate /"core"/"law").is_dir ():
            return candidate 
    raise BudgetPolicyError (f"找不到仓根（往上没有 core/law）：{here }")


ROOT =_repo_root ()
BUDGET_POLICY_ENV ="SIH_BUDGET_POLICY"

# ==== CORE-BEGIN ====（两面同式段：从这里到 CORE-END 逐字节相同；
#   runtime/tests/test_budget_manifest.py 对表盯住——改了这里必须同批改副本）


# ==========================================================================
# 一、册子定位与读取
# ==========================================================================
def policy_path (path :Path |None =None )->Path :
    """册子路径：显式路径 > 环境变量 SIH_BUDGET_POLICY > 仓内默认件。"""
    if path is not None :
        return Path (path )
    env =str (os .environ .get (BUDGET_POLICY_ENV ,"")or "").strip ()
    return Path (env )if env else __getattr__('BUDGET_POLICY') 


def _read_toml (path :Path )->dict :
    """读 TOML。缺件／坏件＝拒载（不猜、不降级）。"""
    try :
        return tomllib .loads (path .read_text (encoding ="utf-8"))
    except (OSError ,UnicodeDecodeError ,tomllib .TOMLDecodeError )as exc :
        raise BudgetPolicyError (f"预算册读不了（fail-closed）：{path }：{exc }")from exc 


        # ==========================================================================
        # 二、形状校验（装载即验）
        # ==========================================================================
def _budget (raw ,where :str ,*,require_context :bool )->dict :
    """预算表校验（fail-closed）：表 → calls／tokens 齐 → 值合法。

    值域：整数且 ≥ 0（**0＝该档不设**——用户裁定原话：「预算不可越的数值可以改成
    0，就是不设预算。」）；布尔不是整数，显式拒。context_tokens（单轮上下文上限）
    仍要正数——它的 0 语义候裁定另批（本批不扩档）。
    """
    if not isinstance (raw ,dict ):
        raise BudgetPolicyError (f"{where } 的预算不是表（fail-closed）：{raw !r }")
    out :dict [str ,int ]={}
    for key ,value in raw .items ():
        if isinstance (value ,bool )or not isinstance (value ,int ):
            raise BudgetPolicyError (
            f"{where } 的预算 {key } 必须是整数（fail-closed）：{value !r }")
        if value <0 :
            raise BudgetPolicyError (
            f"{where } 的预算 {key } 不能为负（0＝不设预算）：{value }")
        out [str (key )]=int (value )
    for key in ("calls","tokens"):
        if key not in out :
            raise BudgetPolicyError (f"{where } 的预算缺 {key }（fail-closed）")
    if require_context :
        if "context_tokens"not in out :
            raise BudgetPolicyError (
            f"{where } 的预算缺 context_tokens（CTX-14 预算须声明，fail-closed）")
        if out ["context_tokens"]<=0 :
            raise BudgetPolicyError (
            f"{where } 的 context_tokens 必须为正（0 语义候裁定另批）："
            f"{out ['context_tokens']}")
    return out 


def _validate (doc :dict ,path :Path )->dict :
    """整册校验（fail-closed）：[meta] 段齐 → [[agent]] 段齐 → [scene.*] 段齐。"""
    meta =doc .get ("meta")
    if not isinstance (meta ,dict ):
        raise BudgetPolicyError (f"预算册缺 [meta] 段（fail-closed）：{path }")
    for key in ("ruling_date","ruling_quotes","calibration","zero_semantics"):
        value =meta .get (key )
        if isinstance (value ,list ):
            if not value or not all (isinstance (v ,str )and v .strip ()for v in value ):
                raise BudgetPolicyError (
                f"预算册 [meta].{key } 须是非空字符串数组（fail-closed）")
        elif isinstance (value ,str ):
            if not value .strip ():
                raise BudgetPolicyError (f"预算册 [meta].{key } 为空（fail-closed）")
        else :
            raise BudgetPolicyError (f"预算册 [meta] 缺 {key }（fail-closed）")
    raw_agents =doc .get ("agent")
    if not isinstance (raw_agents ,list )or not raw_agents :
        raise BudgetPolicyError (f"预算册缺 [[agent]] 段（fail-closed）：{path }")
    agents :dict [str ,dict ]={}
    for idx ,seg in enumerate (raw_agents ,1 ):
        if not isinstance (seg ,dict ):
            raise BudgetPolicyError (
            f"预算册第 {idx } 个 [[agent]] 段不是表（fail-closed）")
        name =seg .get ("name")
        if not isinstance (name ,str )or not name .strip ():
            raise BudgetPolicyError (
            f"预算册第 {idx } 个 [[agent]] 段缺 name（fail-closed）")
        name =name .strip ()
        if name in agents :
            raise BudgetPolicyError (f"预算册 [[agent]] 段 name 重复：{name }（fail-closed）")
        if "budget"not in seg :
            raise BudgetPolicyError (
            f"预算册 [[agent]] 段 {name } 缺 budget（fail-closed）")
        agents [name ]=_budget (seg ["budget"],f"预算册 [[agent]] 段 {name }",
        require_context =True )
    raw_scene =doc .get ("scene")
    if raw_scene is None :
        raw_scene ={}
    if not isinstance (raw_scene ,dict ):
        raise BudgetPolicyError ("预算册 [scene] 必须是表（fail-closed）")
    scenes :dict [str ,dict [str ,dict ]]={}
    for group ,entries in raw_scene .items ():
        if not isinstance (entries ,dict ):
            raise BudgetPolicyError (
            f"预算册 [scene.{group }] 必须是表（fail-closed）")
        bucket :dict [str ,dict ]={}
        for name ,seg in entries .items ():
            where =f"预算册 [scene.{group }.{name }]"
            if not isinstance (seg ,dict ):
                raise BudgetPolicyError (f"{where } 不是表（fail-closed）")
            if "budget"not in seg :
                raise BudgetPolicyError (f"{where } 缺 budget（fail-closed）")
            bucket [str (name )]=_budget (seg ["budget"],where ,require_context =False )
        scenes [str (group )]=bucket 
    return {"meta":dict (meta ),"agent":agents ,"scene":scenes }


    # ==========================================================================
    # 三、装载（记忆化：不每轮重读）
    # ==========================================================================
_CACHE :dict [tuple ,dict ]={}


def load_budget_policy (path :Path |None =None )->dict :
    """装载预算册（fail-closed，装载即验）——结果记忆化。

    记忆化键＝（路径, mtime_ns, 尺寸）：册子改了即换血（灰测面照此改册即生效），
    没改就不重读（运行面秒级律）。
    """
    p =policy_path (path )
    try :
        st =p .stat ()
    except OSError as exc :
        raise BudgetPolicyError (f"预算册缺件（fail-closed）：{p }：{exc }")from exc 
    key =(str (p ),st .st_mtime_ns ,st .st_size )
    cached =_CACHE .get (key )
    if cached is not None :
        return cached 
    policy =_validate (_read_toml (p ),p )
    _CACHE .clear ()
    _CACHE [key ]=policy 
    return policy 


def reset_cache ()->None :
    """记忆化清空（换册即换血；测试面用）。"""
    _CACHE .clear ()


    # ==========================================================================
    # 四、回读（代理段／场景段／指针）
    # ==========================================================================
def agent_budget (name :str ,path :Path |None =None )->dict :
    """代理段预算：按 [[agent]] 段的 name 字段索引（缺席＝拒载点名）。"""
    policy =load_budget_policy (path )
    budget =policy ["agent"].get (str (name ))
    if budget is None :
        raise BudgetPolicyError (
        f"预算册没有代理段 {name }（fail-closed）——现册代理段："
        f"{'、'.join (sorted (policy ['agent']))}")
    return dict (budget )


def scene_budget (group :str ,name :str ,path :Path |None =None )->dict :
    """场景段预算：现读 [scene.<组>.<名>]（缺席＝拒载点名）。"""
    policy =load_budget_policy (path )
    bucket =policy ["scene"].get (str (group ))
    if bucket is None :
        raise BudgetPolicyError (
        f"预算册没有场景组 {group }（fail-closed）——现册场景组："
        f"{'、'.join (sorted (policy ['scene']))}")
    budget =bucket .get (str (name ))
    if budget is None :
        raise BudgetPolicyError (
        f"预算册没有场景段 {group }.{name }（fail-closed）——现册该组场景："
        f"{'、'.join (sorted (bucket ))}")
    return dict (budget )


def chat_session_budget (path :Path |None =None )->dict :
    """chat 会话共享预算：现读 [scene.chat.session]。"""
    return scene_budget ("chat","session",path )


def bench_writer_budget (path :Path |None =None )->dict :
    """bench 内层写作预算：现读 [scene.bench.writer]。"""
    return scene_budget ("bench","writer",path )


def resolve_budget_pointer (pointer :str ,path :Path |None =None )->dict :
    """指针回读：`budget-policy:agent.<name>` ／ `budget-policy:scene.<组>.<名>`。

    指针形住册头（改指针＝改册）；形不合／解析不到＝拒载点名（fail-closed）。
    """
    text =str (pointer or "").strip ()
    if not text :
        raise BudgetPolicyError ("预算指针为空（fail-closed）")
    scheme ,_ ,rest =text .partition (":")
    parts =[p for p in rest .strip ().split (".")if p ]
    if scheme !="budget-policy"or len (parts )<2 :
        raise BudgetPolicyError (
        f"预算指针形不合（fail-closed）：{pointer !r }——须 budget-policy:agent.<name> "
        "或 budget-policy:scene.<组>.<名>")
    if parts [0 ]=="agent":
        if len (parts )!=2 :
            raise BudgetPolicyError (f"预算指针形不合（fail-closed）：{pointer !r }")
        return agent_budget (parts [1 ],path )
    if parts [0 ]=="scene":
        if len (parts )!=3 :
            raise BudgetPolicyError (f"预算指针形不合（fail-closed）：{pointer !r }")
        return scene_budget (parts [1 ],parts [2 ],path )
    raise BudgetPolicyError (f"预算指针形不合（fail-closed）：{pointer !r }")

    # ==== CORE-END ====
