"""与学习通网页端一致的登录字段加密。"""

from __future__ import annotations

import base64
import hmac

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

# 2026-01 起 passport2.chaoxing.com 的网页登录由 DES-ECB 升级为 AES-CBC。
# 密钥和 IV 都是同一段 16 字节 ASCII 字符串，输出为密文的 Base64。
LOGIN_AES_KEY = b"u2oh6Vu^HWe4_AES"


def encrypt_login_field(text: str, key: bytes = LOGIN_AES_KEY) -> str:
    """加密登录表单中的一个字段（用户名、密码分别加密）。

    Args:
        text: 明文字符串。
        key: 16 字节 AES 密钥；测试时可显式传入。

    Returns:
        Base64 文本。
    """

    if not isinstance(text, str):
        raise TypeError("text must be str")
    if len(key) != 16:
        raise ValueError("AES-128 key must be exactly 16 bytes")
    cipher = AES.new(key, AES.MODE_CBC, iv=key)
    encrypted = cipher.encrypt(pad(text.encode("utf-8"), AES.block_size, style="pkcs7"))
    return base64.b64encode(encrypted).decode("ascii")


def constant_time_equals(a: str, b: str) -> bool:
    """比较两个字符串，供需要常量时间比较的场景使用。"""

    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
