import os
import unittest

class TrendGate:
    def __init__(self, bias_only=True):
        self.bias_only = bias_only
    def allow(self, action, ema5, ema20):
        if not self.bias_only:
            return True
        if ema5 > ema20 and action == "sell":
            return False
        if ema5 < ema20 and action == "buy":
            return False
        return True

class TestTrendBiasGate(unittest.TestCase):
    def setUp(self):
        os.environ["STRATEGY_TREND_BIAS"] = "on"
        self.g = TrendGate(bias_only=True)
    def test_block_counter_trend_sell(self):
        self.assertFalse(self.g.allow("sell", ema5=10, ema20=9))
    def test_block_counter_trend_buy(self):
        self.assertFalse(self.g.allow("buy", ema5=9, ema20=10))
    def test_allow_with_trend(self):
        self.assertTrue(self.g.allow("buy", ema5=10, ema20=9))
        self.assertTrue(self.g.allow("sell", ema5=9, ema20=10))

if __name__ == "__main__":
    unittest.main()
