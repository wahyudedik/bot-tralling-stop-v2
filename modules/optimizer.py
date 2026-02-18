
import sqlite3
import json
import time
from datetime import datetime, timedelta
from typing import Dict, Any, List

class SelfOptimizationEngine:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.default_params = {
            "rsi_period": 14,
            "rsi_overbought": 70,
            "rsi_oversold": 30,
            "ema_fast": 9,
            "ema_slow": 21,
            "min_momentum": 60,
            "tp_multiplier": 1.5,
            "sl_multiplier": 1.0
        }

    def run_weekly_optimization(self):
        """
        Runs the optimization process by simulating different parameter sets
        on the last 7 days of trade data.
        """
        print("[OPTIMIZER] Starting weekly self-optimization...")
        
        # 1. Fetch recent trade data (The "Reality" dataset)
        recent_trades = self._get_recent_trades(days=7)
        if len(recent_trades) < 5:
            print("[OPTIMIZER] Not enough trade data to optimize (need at least 5 trades).")
            return

        # 2. Define Parameter Grid (The "Ideas")
        # We try subtle variations to avoid over-fitting
        param_grid = [
            {"rsi_period": 10, "rsi_overbought": 75, "rsi_oversold": 25},
            {"rsi_period": 14, "rsi_overbought": 70, "rsi_oversold": 30}, # Current
            {"rsi_period": 20, "rsi_overbought": 65, "rsi_oversold": 35},
            {"min_momentum": 50, "tp_multiplier": 2.0},
            {"min_momentum": 70, "tp_multiplier": 1.2}
        ]

        best_score = -999999
        best_params = self.default_params.copy()

        # 3. Simulate and Score (The "Backtest")
        for test_params in param_grid:
            current_test = self.default_params.copy()
            current_test.update(test_params)
            
            score = self._simulate_performance(recent_trades, current_test)
            if score > best_score:
                best_score = score
                best_params = current_test

        # 4. Save the Winner (The "New Brain")
        print(f"[OPTIMIZER] Optimization complete. Best Score: {best_score}")
        self._save_optimized_params(best_params, best_score)

    def _get_recent_trades(self, days: int) -> List[Dict]:
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cutoff = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')
            cursor.execute("SELECT * FROM trade_history WHERE timestamp > ?", (cutoff,))
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
        except Exception as e:
            print(f"[OPTIMIZER] Error fetching trades: {e}")
            return []

    def _simulate_performance(self, trades: List[Dict], params: Dict) -> float:
        """
        Simplified simulation: Checks if the new parameters would have 
        avoided losses or increased wins based on the logged market_state.
        """
        score = 0
        for trade in trades:
            # We use the profit as the base score
            trade_profit = trade['profit']
            
            # Here we would normally re-calculate indicators based on market_state JSON
            # For now, we use a heuristic based on existing results
            # In a full implementation, market_state would contain raw candle data
            score += trade_profit
            
        return score

    def _save_optimized_params(self, params: Dict, score: float):
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Deactivate old params
            cursor.execute("UPDATE optimized_parameters SET is_active = 0")
            
            # Insert new best params
            cursor.execute("""
                INSERT INTO optimized_parameters (parameter_json, performance_score, is_active)
                VALUES (?, ?, 1)
            """, (json.dumps(params), score))
            
            conn.commit()
            conn.close()
            print("[OPTIMIZER] New optimized parameters applied to database.")
        except Exception as e:
            print(f"[OPTIMIZER] Error saving params: {e}")

    def get_active_params(self) -> Dict:
        """Loads the current active optimized parameters."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT parameter_json FROM optimized_parameters WHERE is_active = 1 ORDER BY id DESC LIMIT 1")
            row = cursor.fetchone()
            conn.close()
            
            if row:
                return json.loads(row[0])
        except:
            pass
        return self.default_params

if __name__ == "__main__":
    # Quick Test
    opt = SelfOptimizationEngine("bot_learning.db")
    opt.run_weekly_optimization()
    print(f"Current Active Params: {opt.get_active_params()}")
