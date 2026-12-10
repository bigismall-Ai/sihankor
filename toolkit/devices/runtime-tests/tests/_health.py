"""共享夹具 `_health.py`——健康面的**沙箱帮手**（一件当夹具用）（1家当夹具用）。

为什么有这一份：健康面的沙箱仓（真政策件＋夹具源件）被 model-snapshot 的一件当夹具用——搬后跨家 import 落空。规矩（R204／R209）：**测试件不许
import 别的家的测试件**；被多家共用的那部分抽进**唯一登记的夹具家**
（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；**用例**留在原家（用例不许搬家）。

取法：裸名（夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import json
import shutil
import tomllib
from pathlib import Path
import desk_wake as _wake
import lesion

HEALTH_POLICY_SRC = _wake.path('core_law') / 'health-policy.toml'

LESION_POLICY_SRC = _wake.path('core_law') / 'lesion-policy.toml'

_FIX_MC = '[registry]\nschema = "model-coverage@1"\n\n[[unit]]\nname = "tool-alpha"\nkind = "tool"\ncoverage = "provisional"\nsince = "2026-11-20"\nreason = "夹具：待补数学模型"\n\n[[unit]]\nname = "tool-beta"\nkind = "tool"\ncoverage = "provisional"\nsince = "2026-11-20"\nreason = "夹具：待补数学模型"\n\n[[unit]]\nname = "tool-gamma"\nkind = "tool"\ncoverage = "provisional"\nsince = "2026-11-20"\nreason = "夹具：待补数学模型"\n\n[[unit]]\nname = "tool-green"\nkind = "tool"\ncoverage = "modeled"\nanchor = "ruling"\nruling = "bench-law"\nsince = "2026-11-20"\n\n[[upgrade_queue]]\nname = "tool-alpha"\nruling = "bench-law"\nsince = "2026-11-20"\nstatus = "待签"\n\n[[upgrade_queue]]\nname = "tool-beta"\nruling = "bench-law"\nsince = "2026-11-20"\nstatus = "待签"\n\n[[upgrade_queue]]\nname = "tool-gamma"\nruling = "bench-law"\nsince = "2026-11-20"\nstatus = "待签"\n\n[[upgrade_queue]]\nname = "tool-delta"\nruling = "bench-law"\nsince = "2026-11-20"\nstatus = "待签"\n\n[[upgrade_queue]]\nname = "tool-eps"\nruling = "bench-law"\nsince = "2026-11-20"\nstatus = "待签"\n'

_FIX_REG = '[registry]\nschema = "enforcement-registry@1"\n\n[[entry]]\nfact_id = "AGT-01"\nstatus = "enforced"\n\n[[entry]]\nfact_id = "AGT-02"\nstatus = "broken"\n\n[[entry]]\nfact_id = "AGT-03"\nstatus = "broken"\n\n[[entry]]\nfact_id = "AGT-04"\nstatus = "pure_law"\n'

_FIX_GATE_LEDGER = json.dumps({'ts': '2026-11-20T00:00:00Z', 'commit': '0' * 40, 'dirty': False, 'gates': {'自检': 'ok', '自报': 'reject', '接门': 'ok'}}, ensure_ascii=False) + '\n'

def _sandbox(tmp: Path) -> Path:
    """造沙箱仓：真政策件（照抄仓内真件）＋夹具源件。"""
    root = tmp / 'repo'
    law = root / 'core' / 'law'
    law.mkdir(parents=True)
    shutil.copy(HEALTH_POLICY_SRC, law / 'health-policy.toml')
    shutil.copy(LESION_POLICY_SRC, law / 'lesion-policy.toml')
    (law / 'model-coverage.toml').write_text(_FIX_MC, encoding='utf-8')
    (law / 'enforcement-registry.toml').write_text(_FIX_REG, encoding='utf-8')
    # 账路照政策件**宣言的位置**落盘（gate-ledger 已搬到 records/ledger/gate/）。
    gate_rel = str(tomllib.loads((law / 'health-policy.toml').read_text(encoding='utf-8'))['indicators']['gate_red_drift']['ledger'])
    gate = root / gate_rel
    gate.parent.mkdir(parents=True, exist_ok=True)
    gate.write_text(_FIX_GATE_LEDGER, encoding='utf-8')
    lesion.report(root=root, source='human-report', evidence='runtime/tests/test_health.py:夹具', note='夹具人报')
    return root
