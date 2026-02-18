import unittest

def gate(action, buy_sig, sell_sig, threshold):
    if action == "buy":
        return (buy_sig - sell_sig) >= threshold
    if action == "sell":
        return (sell_sig - buy_sig) >= threshold
    return False

class TestSignalThreshold(unittest.TestCase):
    def test_block_weak_buy(self):
        self.assertFalse(gate("buy", 2, 1, 2))
    def test_allow_strong_buy(self):
        self.assertTrue(gate("buy", 3, 1, 2))
    def test_block_weak_sell(self):
        self.assertFalse(gate("sell", 1, 2, 2))
    def test_allow_strong_sell(self):
        self.assertTrue(gate("sell", 1, 4, 2))

if __name__ == "__main__":
    unittest.main()
