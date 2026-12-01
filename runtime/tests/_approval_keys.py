"""测试家当：临时审批密钥环（P0-1 审批认证）。

旧夹具按「自称人名」人签（`gw.grant(id, "moc", …)`）——P0-1 之后人签必须带
**可验证认证**。本件给夹具装一把临时钥匙（仓外临时目录，0600，绝不进 git），
并把密钥环位置用环境变量指给网关／引擎。

用法：
    from _approval_keys import install_keyring, sign_for
    install_keyring(self)                       # 在 setUp 里装
    gw.grant(aid, "moc", "理由", auth=sign_for(gw.ledger, aid, "moc"))
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sihruntime import approval_auth

#: 夹具默认主人（＝落款人）。
OWNER = "moc"
#: 夹具默认钥匙号。
KID = "fixture-key"


def install_keyring(case: unittest.TestCase, owner: str = OWNER,
                    kid: str = KID) -> Path:
    """装一把临时钥匙并把密钥环位置指到环境变量（用例结束自动回收）。"""
    tmp = Path(tempfile.mkdtemp(prefix="apkeys-"))
    path = tmp / "keys.toml"
    approval_auth.new_key(owner, kid=kid, keyring_path=path)
    patcher = mock.patch.dict(os.environ,
                              {approval_auth.keyring_env(): str(path)})
    patcher.start()
    case.addCleanup(patcher.stop)
    case.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
    return path


def sign_for(ledger, approval_id: str, by: str = OWNER) -> dict:
    """给一件待批事项铸认证回执（从账上取绑定，不猜）。"""
    return approval_auth.sign_pending(ledger, approval_id, by)
