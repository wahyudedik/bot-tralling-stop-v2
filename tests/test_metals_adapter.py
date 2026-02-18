import unittest
import sqlite3
import json
import uuid
from datetime import datetime
from brain_service import BrainService

class TestMetalsAdapter(unittest.TestCase):
    def setUp(self):
        self.brain = BrainService()
        # Use isolated DB for tests
        self.brain.db_path = f"test_metals_{uuid.uuid4().hex}.db"
        self.brain.db_manager = self.brain.db_manager.__class__(self.brain.db_path, "brain_logs.csv", self.brain.tz)
        self.brain.db_manager._init_learning_db()
        # Seed minimal market state
        conn = sqlite3.connect(self.brain.db_path, timeout=5)
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO bot_status (id, balance, equity, floating_profit, open_positions, current_price, spread, status_text) VALUES (1, 100.0, 100.0, 0, 0, 2000.0, 20, 'ok')")
        conn.commit()
        conn.close()
        # Inject synthetic price history to compute indicators and momentum
        self.brain.price_history = [i * 0.5 + 2000 for i in range(60)]

    def test_parser_edge_cases(self):
        # Override detail fetch to simulate extreme spread/gap and valid fields
        def fake_detail(sym):
            if sym == "XAUUSD":
                return {"last": 2020.5, "daily_low": 2010.0, "daily_high": 2035.0, "sentiment": "Bullish"}
            if sym == "XAGUSD":
                return {"last": 23.5, "daily_low": 23.0, "daily_high": 24.0, "sentiment": "Neutral"}
            if sym == "XPTUSD":
                return {"last": 950.0, "daily_low": 940.0, "daily_high": 970.0, "sentiment": "Bearish"}
            return {}
        self.brain._fetch_investing_symbol_detail = fake_detail
        # Override overview to stable values
        def fake_overview():
            return {
                "EUR/USD": {"daily_pct": 0.2, "weekly_pct": 0.3, "ytd_pct": 2.0},
                "USD/JPY": {"daily_pct": 0.1, "weekly_pct": 0.2, "ytd_pct": -1.0}
            }
        self.brain._fetch_investing_overview = fake_overview
        # Limit universe to metals
        self.brain.screen_universe = ["XAUUSD","XAGUSD","XPTUSD"]
        self.brain.screen_assets()
        conn = sqlite3.connect(self.brain.db_path, timeout=5)
        cursor = conn.cursor()
        cursor.execute("SELECT extras_json FROM asset_metrics WHERE symbol = 'XAUUSD'")
        row_xau = cursor.fetchone()
        cursor.execute("SELECT extras_json FROM asset_metrics WHERE symbol = 'XAGUSD'")
        row_xag = cursor.fetchone()
        cursor.execute("SELECT extras_json FROM asset_metrics WHERE symbol = 'XPTUSD'")
        row_xpt = cursor.fetchone()
        conn.close()
        self.assertIsNotNone(row_xau)
        self.assertIsNotNone(row_xag)
        self.assertIsNotNone(row_xpt)
        ex_xau = json.loads(row_xau[0])
        ex_xag = json.loads(row_xag[0])
        ex_xpt = json.loads(row_xpt[0])
        # Check ratio and premium fields exist
        self.assertIn("ratio_xau_xag", ex_xau)
        self.assertIn("ratio_xau_xag", ex_xag)
        self.assertIn("xpt_vs_xau_premium", ex_xau)
        self.assertIn("xpt_vs_xau_premium", ex_xpt)
        # Inject COT and inventory adapters
        def fake_cot(sym):
            return {"net_noncommercial": 50000.0, "net_commercial": -30000.0, "score": 0.5}
        def fake_inv(sym):
            return {"inventory_level": 20.0, "demand_index": 40.0, "sentiment": "Bullish", "score": 0.4}
        self.brain._fetch_cot_sentiment = fake_cot
        self.brain._fetch_industry_inventory = fake_inv
        self.brain.screen_assets()
        conn = sqlite3.connect(self.brain.db_path, timeout=5)
        cursor = conn.cursor()
        cursor.execute("SELECT extras_json FROM asset_metrics WHERE symbol = 'XAUUSD'")
        row_xau2 = cursor.fetchone()
        conn.close()
        ex_xau2 = json.loads(row_xau2[0])
        self.assertIn("cot_sentiment_score", ex_xau2)
        self.assertIn("inventory_level", ex_xau2)
        self.assertIn("demand_index", ex_xau2)

    def test_extras_size_limit(self):
        # Monkeypatch detail to return large extras
        def big_detail(sym):
            base = {"last": 2000.0, "daily_low": 1990.0, "daily_high": 2010.0, "sentiment": "Bullish"}
            base.update({f"k{i}": i for i in range(0, 500)})
            return base
        self.brain._fetch_investing_symbol_detail = big_detail
        self.brain._fetch_investing_overview = lambda: {}
        self.brain.screen_universe = ["XAUUSD"]
        self.brain.screen_assets()
        conn = sqlite3.connect(self.brain.db_path, timeout=5)
        cursor = conn.cursor()
        cursor.execute("SELECT extras_json FROM asset_metrics WHERE symbol = 'XAUUSD'")
        row = cursor.fetchone()
        conn.close()
        self.assertIsNotNone(row)
        s = row[0]
        self.assertTrue(len(s) <= 1024)

    def test_momentum_stability_high_vol(self):
        # High vol price history
        self.brain.price_history = [2000 + ((-1)**i) * (i*5) for i in range(60)]
        self.brain._fetch_investing_symbol_detail = lambda s: {"last": 2000.0, "daily_low": 1950.0, "daily_high": 2050.0, "sentiment": "Neutral"}
        self.brain._fetch_investing_overview = lambda: {}
        self.brain.screen_universe = ["XAUUSD"]
        self.brain.screen_assets()
        # Ensure no exception and asset_metrics populated
        conn = sqlite3.connect(self.brain.db_path, timeout=5)
        cursor = conn.cursor()
        cursor.execute("SELECT symbol, allocation_pct, reason_json FROM portfolio_allocations")
        rows = cursor.fetchall()
        conn.close()
        self.assertTrue(len(rows) >= 1)

if __name__ == "__main__":
    unittest.main()
