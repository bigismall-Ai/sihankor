"""共享夹具 `_page_ledger_signoff_pages.py`——签核页的**事件帮手**（一件当夹具用）（1家当夹具用）。

为什么有这一份：签核页的事件帮手（政策元数据＋三种签核事件）被 runtime 的一件当夹具用——搬后跨家 import 落空。规矩（R204／R209）：**测试件不许
import 别的家的测试件**；被多家共用的那部分抽进**唯一登记的夹具家**
（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；**用例**留在原家（用例不许搬家）。

取法：裸名（夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import hashlib
import json
import signoff as S

SIGNOFF_POL = S.load_policy()
_DIGEST_KEYS = ('identities_digest', 'closure_digest', 'dedup_digest', 'lint_digest', 'rt_digest', 'neighbors_digest')
POLICY_META = {'id': SIGNOFF_POL['policy']['id'], 'version': SIGNOFF_POL['_version']}

def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)

def _sha16(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]

def _auto_event(prev: str, *, packet_hash: str | None=None) -> dict:
    body = {'policy': dict(POLICY_META), 'tier': 'D0', 'disposition': 'auto', 'basis': {'facts': 1, 'identities_stable': 1, **{k: 'd' + '0' * 15 for k in _DIGEST_KEYS}}, 'changes': [{'fact_id': 'T-1', 'kinds': ['gloss']}]}
    return {'kind': 'auto_signed', 'policy': body['policy'], 'tier': 'D0', 'disposition': 'auto', 'basis': body['basis'], 'changes': body['changes'], 'prev': prev, 'packet_hash': packet_hash or 'ph:' + _sha16(_canon(body))}

def _human_event(prev: str, packet_hash: str, signer: str='moc', reason: str='人签理由') -> dict:
    return {'kind': 'human_signed', 'policy': dict(POLICY_META), 'packet_hash': packet_hash, 'signer': signer, 'reason': reason, 'prev': prev}

def _retract_event(prev: str, target_digest: str, target_kind: str, packet_hash: str, signer: str='moc') -> dict:
    return {'kind': 'signoff_retracted', 'policy': dict(POLICY_META), 'packet_hash': packet_hash, 'target': {'digest': target_digest, 'kind': target_kind}, 'signer': signer, 'reason': '误签撤单', 'prev': prev}

def _d1_packet(pol: dict) -> dict:
    """造一个能过四查的最小 D1 签核包（四查全部按旧面公式重算）。"""
    identity_table = [['T-1', 'a', 'a']]
    basis = {'facts': 1, 'identities_stable': 1, 'identities_digest': 'idx:' + _sha16(_canon(identity_table)), 'closure_digest': 'cl:' + _sha16(_canon([])), 'dedup_digest': 'dd:' + _sha16(_canon([])), 'lint_digest': 'gl:' + _sha16(_canon([])), 'rt_digest': 'rt:' + _sha16(_canon({})), 'neighbors_digest': 'nb:' + _sha16(_canon({'sim': None}))}
    changes = [{'fact_id': 'T-1', 'kinds': ['gloss']}]
    body = {'policy': {'id': pol['policy']['id'], 'version': pol['_version']}, 'tier': 'D1', 'disposition': 'packet', 'basis': basis, 'changes': changes}
    packet = {'policy': body['policy'], 'tier': 'D1', 'tier_name': '方向类（测试包）', 'disposition': 'packet', 'basis': basis, 'changes': changes, 'change_detail': [], 'identity_table': identity_table, 'signals': {}, 'blast_closure': [], 'dedup_scan': [], 'gloss_lint': [], 'rt_four_check': {}, 'neighbors': {'sim': None}, 'packet_hash': 'ph:' + _sha16(_canon(body))}
    packet['content_hash'] = 'pp:' + _sha16(_canon({k: v for k, v in packet.items() if k != 'content_hash'}))
    return packet
