"""desk —— 总台门面（测试经它拿根、逻辑路径句柄与按名命令句柄）。

定位（P3-TESTKIT，ZCode R77.1-4 c）：进 git 的测试不直连设备、不拼路径；
它按名字 import 本门面，从门面拿：

    root()            -> 仓根（一律转发根设备 boot.repo_root()，不自己从 __file__ 往上找）
    paths             -> pathreg.Registry 句柄（**唤醒面**给：惰性取已唤醒那一份，不自建第二套）
    tool(name)        -> 按名取命令句柄 {name, rel, path, interpreter}（转发 boot.tool()）
    call(name, argv)  -> 经**总台正门**（desk_gateway.call 的五键调用单）起该设备，
                         回 {exit, stdout, stderr, last_json}
    markers()         -> root 设备自己的 canonical 标志件组合（转发 boot.markers()）

``call`` 走总台正门：设备子进程由总台起，**唤醒上下文由总台在子进程里现建**（设备不许
自己找仓根）⇒ 门面转发的调用与命令行面 ``python3 sih <名>`` 同一路。回执四格与旧面同
形（exit／stdout／stderr／last_json），末行 JSON 由调用方按契约读；实现只一份
（住 ``desk_gateway``／``boot``，本门面转发），本模块是共享标准库（不是设备）。
"""
from __future__ import annotations
import desk_wake as _wake
import boot
import desk_gateway

def root(start=None):
    """仓根：一律转发 ``boot.repo_root(start)``（本模块不存 marker、不数层级）。

    这是门面的**老合同**（R230 照搬前恢复）：给了起点就按起点解析，没给起点就
    按 cwd／模块位置解析（解析面只有一份——根设备）。唤醒面只管**设备**的项目目录
    （设备不许自己问仓根）；门面的仓根面是「仓根」这一件事本身，不是设备的问法。
    """
    return boot.repo_root(start)

def tool(name):
    """按名取命令句柄（转发 boot.tool → cli_registry.locate）。"""
    return boot.tool(name)

def call(device_name, argv):
    """按名牌跑设备——**经总台正门**（五键调用单），回执四格同旧面。

    总台起子进程 ⇒ 唤醒上下文由总台在子进程里现建（设备不许自己找仓根）。
    """
    res = desk_gateway.call({'tool': device_name, 'face': 'cli',
                             'payload': {'project_dir': str(_wake.project_dir()),
                                         'return_streams': True},
                             'cli': {'argv': [str(a) for a in argv]}})
    stdout = (res.get('streams') or {}).get('stdout', '') or ''
    stderr = (res.get('streams') or {}).get('stderr', '') or ''
    code = res.get('device_exit_code')
    if code is None:
        code = 2 if res.get('status') != 'ok' else 0
        stderr = stderr or str(res.get('reason') or '')
    return {'exit': code, 'stdout': stdout, 'stderr': stderr,
            'last_json': res.get('device_envelope')}

def markers():
    """root 设备自己的 canonical 标志件组合（转发 boot.markers，不存第二套）。"""
    return boot.markers()

def __getattr__(name):
    """模块级惰性取面：``paths`` 走**唤醒面**（已唤醒那一份路径取值面）。

    门面是总台的门面：面由唤醒面给（唤醒上下文是进程内状态，导入期还没有）⇒
    惰性取，不在导入期另建第二套；没唤醒就取不到（失败关闭）。
    """
    if name == 'paths':
        return _wake.provider()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
