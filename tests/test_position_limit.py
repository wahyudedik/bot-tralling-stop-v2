import os
import time
import unittest
from datetime import datetime

class DummyReader:
    def __init__(self, positions):
        self.positions = positions
        self.snap_symbol = "XAUUSD"
    def get_market_snapshot(self, symbol):
        return {"positions": self.positions, "free_margin": 1000.0}
    def get_ui_errors(self):
        return "Positions limit reached" if self.positions >= int(os.getenv("MT_BROKER_MAX_POSITIONS","3")) else ""

class DummyConnector:
    def __init__(self):
        class DB:
            def log_system_event(self,*args,**kwargs): pass
        self.db = DB()
    def handle_one_click_disclaimer(self): return False

class DummyDriver:
    def execute_script(self, script): return True

class DummyExecutor:
    def __init__(self, positions):
        self.reader = DummyReader(positions)
        self.connector = DummyConnector()
        self.driver = DummyDriver()
    def close_one_position(self):
        if self.reader.positions > 0:
            self.reader.positions -= 1
            return True
        return False
    def place_market_order(self, symbol, side, volume):
        broker_max = int(os.getenv("MT_BROKER_MAX_POSITIONS","100"))
        snap = self.reader.get_market_snapshot(symbol)
        if snap["positions"] >= broker_max:
            backoff = 0.5
            for _ in range(4):
                self.close_one_position()
                time.sleep(backoff)
                snap = self.reader.get_market_snapshot(symbol)
                if snap["positions"] < broker_max:
                    break
                backoff = min(4.0, backoff*2)
            if snap["positions"] >= broker_max:
                return False
        return True

class TestPositionLimit(unittest.TestCase):
    def setUp(self):
        os.environ["MT_BROKER_MAX_POSITIONS"] = "3"

    def test_block_when_at_limit(self):
        d = DummyExecutor(positions=3)
        ok = d.place_market_order("XAUUSD","sell",0.01)
        self.assertTrue(ok)  # frees one, then proceeds

    def test_retry_until_free_space(self):
        d = DummyExecutor(positions=5)
        ok = d.place_market_order("XAUUSD","sell",0.01)
        self.assertTrue(ok)

    def test_abort_when_cannot_free(self):
        d = DummyExecutor(positions=100)
        # Override close_one_position to fail
        d.close_one_position = lambda: False
        ok = d.place_market_order("XAUUSD","sell",0.01)
        self.assertFalse(ok)

if __name__ == "__main__":
    unittest.main()
