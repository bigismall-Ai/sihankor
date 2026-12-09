"""multiply 的回归测试（自命题的验收面）。"""

import unittest

from demo import multiply


class MultiplyTests(unittest.TestCase):
    def test_positive_integers(self):
        self.assertEqual(multiply(6, 7), 42)

    def test_zero(self):
        self.assertEqual(multiply(0, 123), 0)
        self.assertEqual(multiply(123, 0), 0)

    def test_negative_numbers(self):
        self.assertEqual(multiply(-4, 5), -20)
        self.assertEqual(multiply(-4, -5), 20)

    def test_identity_and_commutative(self):
        self.assertEqual(multiply(9, 1), 9)
        self.assertEqual(multiply(12, 8), multiply(8, 12))

    def test_float(self):
        self.assertAlmostEqual(multiply(2.5, 4.0), 10.0)


if __name__ == "__main__":
    unittest.main()
