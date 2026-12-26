import unittest

from xxt_exporter.crypto import encrypt_login_field


class CryptoAes(unittest.TestCase):
    def test_matches_observed_web_login_vectors(self):
        # 这组向量来自学习通 2026 网页端同算法实现的固定样例。
        self.assertEqual(encrypt_login_field("test-user"), "+Irq4/vrXQYmBDleZs/0Qg==")
        self.assertEqual(encrypt_login_field("test-password"), "xZ9dYlVASzFVINL+G69JXA==")

    def test_plaintext_is_not_present_in_ciphertext(self):
        encrypted = encrypt_login_field("13800000000")
        self.assertNotIn("13800000000", encrypted)
        self.assertRegex(encrypted, r"^[A-Za-z0-9+/]+={0,2}$")

    def test_invalid_key_length(self):
        with self.assertRaises(ValueError):
            encrypt_login_field("x", key=b"short")


if __name__ == "__main__":
    unittest.main()
