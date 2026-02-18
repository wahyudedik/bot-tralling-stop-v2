import unittest

def allow_by_pattern(win_rate, total, min_rate, min_total):
    if total < min_total:
        return True
    return win_rate >= min_rate

class TestPatternGate(unittest.TestCase):
    def test_allow_when_insufficient_data(self):
        self.assertTrue(allow_by_pattern(40.0, 3, 55.0, 5))
    def test_block_when_low_winrate(self):
        self.assertFalse(allow_by_pattern(50.0, 10, 55.0, 5))
    def test_allow_when_high_winrate(self):
        self.assertTrue(allow_by_pattern(60.0, 20, 55.0, 5))

if __name__ == "__main__":
    unittest.main()
