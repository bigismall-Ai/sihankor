//! sha256 摘要——外部 crate `sha2` 的唯一出现处（防腐层）。
//! 核心模块（ledger 等）只调本函数，拿到的是普通字节数组。

use sha2::{Digest, Sha256};

/// sha256 摘要（32 字节）。
pub fn sha256(data: &[u8]) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(data);
    let out = hasher.finalize();
    let mut buf = [0u8; 32];
    buf.copy_from_slice(&out[..]);
    buf
}
