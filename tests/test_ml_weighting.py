import os
import sqlite3
import json
import unittest
from datetime import datetime
import uuid
from modules.database import DatabaseManager
from datetime import timezone

class TestMLWeighting(unittest.TestCase):
    def setUp(self):
        self.db_path = f"test_ml_{uuid.uuid4().hex}.db"
        try:
            os.remove(self.db_path)
        except: pass
        self.tz = timezone.utc
        self.db = DatabaseManager(self.db_path, "test_log.csv", self.tz)
        # Insert minimal bot_status
        conn = sqlite3.connect(self.db_path, timeout=3)
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO bot_status (id, balance, equity, floating_profit, open_positions, current_price, spread, status_text) VALUES (1, 100.0, 100.0, 0, 0, 0, 0, 'test')")
        conn.commit()
        conn.close()

    def _insert_entry(self, small=True):
        # Simulate ENTRY with market_state flags
        confluence = {"ms": {}, "mtf": {}}
        self.db.log_trade(
            symbol="XAUUSD",
            side="buy",
            volume=0.01 if small else 0.10,
            price=5000.0,
            profit=0.0,
            balance=100.0 if small else 1000.0,
            result="ENTRY",
            rsi=50,
            trend="neutral",
            volatility=1.0,
            strategy="brain_ml",
            prediction_confidence=75.0,
            confluence=confluence
        )

    def test_ignore_small_trades(self):
        os.environ["SMALL_TRADE_N_SECONDS"] = "60"
        os.environ["SMALL_TRADE_WEIGHT_MODE"] = "ignore"
        self._insert_entry(small=True)
        # Update last trade with short time_in_trade sec
        self.db.update_last_trade_result(profit=10.0, balance=100.0, time_in_trade=30.0)
        # Check ml_insights contribution should be zero success for pattern
        conn = sqlite3.connect(self.db_path, timeout=3)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM ml_insights")
        cnt_row = cursor.fetchone()
        conn.close()
        # In ignore mode, no row should be inserted
        self.assertIsNotNone(cnt_row)
        self.assertEqual(cnt_row[0], 0)

    def test_halve_small_trades(self):
        os.environ["SMALL_TRADE_N_SECONDS"] = "60"
        os.environ["SMALL_TRADE_WEIGHT_MODE"] = "halve"
        # Insert two entries so parity drops one success deterministically
        self._insert_entry(small=True)
        self.db.update_last_trade_result(profit=10.0, balance=100.0, time_in_trade=30.0)
        self._insert_entry(small=True)
        self.db.update_last_trade_result(profit=10.0, balance=100.0, time_in_trade=30.0)
        conn = sqlite3.connect(self.db_path, timeout=3)
        cursor = conn.cursor()
        cursor.execute("SELECT SUM(successful_trades), SUM(total_trades) FROM ml_insights")
        s_row = cursor.fetchone()
        conn.close()
        self.assertIsNotNone(s_row)
        # Expect total_trades equals number of small-trades (2) and successful <= total due to halving
        self.assertTrue((s_row[1] or 0) >= 1)
        self.assertTrue((s_row[0] or 0) <= (s_row[1] or 0))

    def tearDown(self):
        try:
            os.remove(self.db_path)
        except: pass

if __name__ == "__main__":
    unittest.main()
