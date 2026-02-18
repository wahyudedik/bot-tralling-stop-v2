import os
import sqlite3
import unittest
from datetime import datetime, timedelta
from modules.risk import RiskManager

class GuardTester:
    def __init__(self):
        self.db_path = "bot_learning.db"
        self.tz = datetime.now().tzinfo
        self.risk_manager = RiskManager(self.db_path, None)
        self.max_spread = 50.0
        self.entry_cooldown_sec = 90
        self.min_grid_distance = 0.50
    def _should_open_new_position(self, snapshot: dict, symbol: str, action: str, max_positions: int) -> bool:
        try:
            bal = float(snapshot.get('balance') or 0.0)
            eq = float(snapshot.get('equity') or 0.0)
            pos = int(snapshot.get('positions') or 0)
            spr = float(snapshot.get('spread') or 0.0)
            ml = float(snapshot.get('margin_level') or 1000.0)
            if pos >= max_positions:
                return False
            if spr > self.max_spread:
                return False
            if not self.risk_manager.check_risk_management(bal, eq, self.tz):
                return False
            if ml < 150:
                return False
            conn = sqlite3.connect(self.db_path, timeout=10)
            cursor = conn.cursor()
            try: cursor.execute("PRAGMA busy_timeout=3000")
            except: pass
            cursor.execute("SELECT timestamp, price FROM trade_history WHERE symbol = ? AND result = 'ENTRY' ORDER BY id DESC LIMIT 1", (symbol,))
            row = cursor.fetchone()
            conn.close()
            now = datetime.now(self.tz)
            if row and row[0]:
                try:
                    last_ts = datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S')
                except:
                    last_ts = now
                if (now - last_ts).total_seconds() < self.entry_cooldown_sec:
                    return False
                try:
                    last_price = float(row[1] or 0.0)
                    cur_price = float(snapshot.get('ask') or snapshot.get('bid') or 0.0)
                    if abs(cur_price - last_price) < self.min_grid_distance:
                        return False
                except:
                    pass
            return True
        except:
            return False

class TestOvertradingGuard(unittest.TestCase):
    def setUp(self):
        self.wt = GuardTester()
        self.wt.db_path = "test_guard.db"
        conn = sqlite3.connect(self.wt.db_path, timeout=10)
        cursor = conn.cursor()
        try:
            cursor.execute("PRAGMA busy_timeout=3000")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trade_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME,
                    symbol TEXT,
                    side TEXT,
                    volume REAL,
                    price REAL,
                    profit REAL,
                    balance REAL,
                    rsi REAL,
                    trend TEXT,
                    volatility REAL,
                    strategy TEXT,
                    result TEXT,
                    market_state TEXT,
                    prediction_confidence REAL,
                    pattern_key TEXT
                )
            """)
            cursor.execute("DELETE FROM trade_history")
            conn.commit()
        except:
            try:
                conn.rollback()
            except: pass
        finally:
            conn.close()
        os.environ["RISK_DISABLE_DAILY"] = "0"
        os.environ["RISK_DAILY_DRAWDOWN_PCT"] = "3.0"

    def test_cooldown_blocks_entry(self):
        conn = sqlite3.connect(self.wt.db_path, timeout=10)
        cursor = conn.cursor()
        try: cursor.execute("PRAGMA busy_timeout=3000")
        except: pass
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute("INSERT INTO trade_history (timestamp, symbol, side, volume, price, profit, balance, rsi, trend, volatility, strategy, result, market_state, prediction_confidence, pattern_key) VALUES (?, 'XAUUSD', 'buy', 0.01, 100.0, 0, 100.0, 50, 'neutral', 1.0, 'test', 'ENTRY', '{}', 80.0, 'trend:neutral|rsi:neutral|vol:low|side:buy')", (ts,))
        conn.commit()
        conn.close()
        snap = {"balance": 100.0, "equity": 100.0, "positions": 0, "spread": 10.0, "margin_level": 1000.0, "ask": 100.5}
        allow = self.wt._should_open_new_position(snap, "XAUUSD", "buy", 3)
        self.assertFalse(allow)

    def test_grid_distance_blocks_entry(self):
        conn = sqlite3.connect(self.wt.db_path, timeout=10)
        cursor = conn.cursor()
        try: cursor.execute("PRAGMA busy_timeout=3000")
        except: pass
        ts = (datetime.now() - timedelta(seconds=120)).strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute("INSERT INTO trade_history (timestamp, symbol, side, volume, price, profit, balance, rsi, trend, volatility, strategy, result, market_state, prediction_confidence, pattern_key) VALUES (?, 'XAUUSD', 'buy', 0.01, 100.0, 0, 100.0, 50, 'neutral', 1.0, 'test', 'ENTRY', '{}', 80.0, 'trend:neutral|rsi:neutral|vol:low|side:buy')", (ts,))
        conn.commit()
        conn.close()
        snap = {"balance": 100.0, "equity": 100.0, "positions": 0, "spread": 10.0, "margin_level": 1000.0, "ask": 100.2}
        allow = self.wt._should_open_new_position(snap, "XAUUSD", "buy", 3)
        self.assertFalse(allow)

    def test_daily_drawdown_blocks_entry(self):
        snap = {"balance": 100.0, "equity": 96.0, "positions": 0, "spread": 10.0, "margin_level": 1000.0, "ask": 101.0}
        allow = self.wt._should_open_new_position(snap, "XAUUSD", "buy", 3)
        self.assertFalse(allow)

    def test_allows_entry_when_safe(self):
        conn = sqlite3.connect(self.wt.db_path, timeout=10)
        cursor = conn.cursor()
        try: cursor.execute("PRAGMA busy_timeout=3000")
        except: pass
        ts = (datetime.now() - timedelta(seconds=300)).strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute("INSERT INTO trade_history (timestamp, symbol, side, volume, price, profit, balance, rsi, trend, volatility, strategy, result, market_state, prediction_confidence, pattern_key) VALUES (?, 'XAUUSD', 'buy', 0.01, 100.0, 0, 100.0, 50, 'neutral', 1.0, 'test', 'ENTRY', '{}', 80.0, 'trend:neutral|rsi:neutral|vol:low|side:buy')", (ts,))
        conn.commit()
        conn.close()
        snap = {"balance": 100.0, "equity": 100.0, "positions": 0, "spread": 10.0, "margin_level": 1000.0, "ask": 101.0}
        allow = self.wt._should_open_new_position(snap, "XAUUSD", "buy", 3)
        self.assertTrue(allow)

if __name__ == "__main__":
    unittest.main()
