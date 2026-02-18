import os
import unittest
from datetime import datetime
from modules.risk import RiskManager

class TestDailyLossLimit(unittest.TestCase):
    def setUp(self):
        os.environ["RISK_DISABLE_DAILY"] = "0"
        os.environ["RISK_DAILY_DRAWDOWN_PCT"] = "3.0"
        os.environ["RISK_DAILY_LOSS_USD"] = "100"
        os.environ["RISK_COOLDOWN_MINUTES"] = "60"
        os.environ["RISK_MAX_LOT"] = "0.10"
        os.environ["RISK_GAS_MULTIPLIER_MAX"] = "1.0"
        self.rm = RiskManager("bot_learning.db", initial_balance=1000.0)

    def test_block_on_usd_loss(self):
        tz = datetime.now().tzinfo
        # Simulate start of day
        self.rm.last_trade_day = None
        allowed = self.rm.check_risk_management(1000.0, 1000.0, tz)
        self.assertTrue(allowed)
        # Now equity drops by $120
        allowed2 = self.rm.check_risk_management(900.0, 880.0, tz)
        self.assertFalse(allowed2)
        self.assertIsNotNone(self.rm.cooldown_until)

    def test_lot_cap(self):
        lot = self.rm.get_dynamic_lot_size(50000.0, momentum_score=95, free_margin=100000.0, margin_level=1500.0)
        self.assertLessEqual(lot, float(os.getenv("RISK_MAX_LOT")))

if __name__ == "__main__":
    unittest.main()
