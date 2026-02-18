
import sqlite3
from typing import Optional, Tuple
from datetime import datetime, timedelta

class StrategyEngine:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.min_samples = 3

    def analyze_market_trend(self, price_history: list) -> str:
        """
        Improved Momentum Analysis:
        - Calculates price change over the last few ticks.
        - Checks for consistent direction.
        """
        if len(price_history) < 10:
            return "neutral"
        
        # Look back for trend confirmation
        current = price_history[-1]
        prev_short = price_history[-3] # Short term momentum
        prev_long = price_history[-10] # Long term trend
        
        diff_short = current - prev_short
        diff_long = current - prev_long
        
        # Threshold for noise (e.g. 0.05 for XAUUSD)
        threshold = 0.05 
        
        # Trend Reversal Detection: 
        # If long trend was SELL but short momentum is strongly BUY
        if diff_long < -threshold and diff_short > threshold * 2:
            return "reversal_buy"
        if diff_long > threshold and diff_short < -threshold * 2:
            return "reversal_sell"
            
        if diff_short > threshold:
            return "buy"
        elif diff_short < -threshold:
            return "sell"
        
        return "neutral"

    def predict_best_signal(self, rsi: float, trend: str, volatility: float, strategy: str = None, balance: float = None, market_structure: dict = None, mtf_bias: dict = None, imbalance: dict = None, fvg: dict = None, premium_discount: dict = None, sd_zones: dict = None) -> Tuple[Optional[str], float]:
        """
        AI Prediction Engine: Hybrid logic combining ML Brain and Heuristics.
        Returns: (side, confidence_score)
        """
        confidence = 0.0
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # 1. Query the ML Insights Brain for the specific pattern
            rsi_zone = "neutral"
            if rsi < 30: rsi_zone = "oversold"
            elif rsi > 70: rsi_zone = "overbought"
            
            vol_zone = "low"
            if volatility > 5.0: vol_zone = "high"
            elif volatility > 2.0: vol_zone = "moderate"

            # Check both Buy and Sell potential for this market state
            cursor.execute("""
                SELECT pattern_key, successful_trades, total_trades, avg_profit 
                FROM ml_insights 
                WHERE pattern_key LIKE ?
            """, (f"trend:{trend}|rsi:{rsi_zone}|vol:{vol_zone}|%",))
            
            patterns = cursor.fetchall()
            best_side = None
            max_prob = 0.0
            total_samples = 0
            buy_prob = 0.0
            sell_prob = 0.0
            buy_avg = 0.0
            sell_avg = 0.0
            buy_cnt = 0
            sell_cnt = 0
            
            for p_key, success, total, avg_p in patterns:
                prob = success / total if total > 0 else 0
                total_samples += total
                side_candidate = p_key.split('|side:')[-1].lower()
                if side_candidate == 'buy':
                    # Weighted average across patterns
                    buy_prob = max(buy_prob, prob)
                    buy_avg = (buy_avg * buy_cnt + (avg_p or 0)) / (buy_cnt + 1) if buy_cnt > 0 else (avg_p or 0)
                    buy_cnt += total
                elif side_candidate == 'sell':
                    sell_prob = max(sell_prob, prob)
                    sell_avg = (sell_avg * sell_cnt + (avg_p or 0)) / (sell_cnt + 1) if sell_cnt > 0 else (avg_p or 0)
                    sell_cnt += total
                # Choose best single pattern when enough samples exist
                if prob > max_prob and total >= self.min_samples:
                    if side_candidate in ['buy', 'sell']:
                        max_prob = prob
                        best_side = side_candidate
            
            # 2. Market Structure Confluence
            if market_structure:
                if market_structure.get("bos_up"):
                    best_side = "buy" if not best_side else best_side
                    max_prob = max(max_prob, 0.5)
                elif market_structure.get("bos_down"):
                    best_side = "sell" if not best_side else best_side
                    max_prob = max(max_prob, 0.5)
                if market_structure.get("equal_high") and best_side == "buy":
                    max_prob = max_prob * 0.9
                if market_structure.get("equal_low") and best_side == "sell":
                    max_prob = max_prob * 0.9
            
            # 3. Multi-Timeframe Alignment
            if mtf_bias:
                m5 = mtf_bias.get("m5_bias")
                m15 = mtf_bias.get("m15_bias")
                if best_side and ((m5 == best_side) or (m15 == best_side)):
                    max_prob = max_prob + 0.1
                if m5 and m15 and m5 == m15 and not best_side:
                    best_side = m5
                    max_prob = max(max_prob, 0.5)
                if m5 and m15 and m5 != m15:
                    max_prob = max_prob * 0.9

            # 4. Imbalance Bias
            if imbalance:
                if imbalance.get("imbalance_up") and (best_side == "buy" or not best_side):
                    max_prob = max(max_prob, 0.5)
                    best_side = "buy" if not best_side else best_side
                if imbalance.get("imbalance_down") and (best_side == "sell" or not best_side):
                    max_prob = max(max_prob, 0.5)
                    best_side = "sell" if not best_side else best_side

            # 5. Heuristic Fallback/Validation (Legacy logic)
            # If ML has a strong opinion, use it. Otherwise, use heuristics.
            # --- AGGRESSIVE AI: Lowered threshold from 0.6 (60%) to 0.4 (40%) to trust AI more
            if best_side and max_prob > 0.4:
                base_conf = max_prob * 100
                # Confidence boost based on average profit and total sample size
                profit_boost = min(10.0, max(0.0, (buy_avg if best_side == 'buy' else sell_avg)))
                sample_boost = min(10.0, (total_samples / 20.0) * 10.0)  # +10 if >= 20 samples overall
                confidence = min(95.0, base_conf + profit_boost + sample_boost)
                print(f"[AI] Strong Pattern Match: {best_side} | Prob:{max_prob:.2f} | Conf:{confidence:.1f}% | Samples:{total_samples}")
                return best_side, confidence
            
            # 6. FVG + Premium/Discount + S&D confluence
            side_hint = None
            conf_bonus = 0.0
            if fvg:
                if fvg.get("fvg_up"):
                    side_hint = "buy"
                    conf_bonus += 5.0
                elif fvg.get("fvg_down"):
                    side_hint = "sell"
                    conf_bonus += 5.0
            if premium_discount:
                if premium_discount.get("discount"):
                    side_hint = "buy" if not side_hint else side_hint
                    conf_bonus += 5.0
                elif premium_discount.get("premium"):
                    side_hint = "sell" if not side_hint else side_hint
                    conf_bonus += 5.0
            if sd_zones:
                if sd_zones.get("in_demand"):
                    side_hint = "buy" if not side_hint else side_hint
                    conf_bonus += 5.0
                if sd_zones.get("in_supply"):
                    side_hint = "sell" if not side_hint else side_hint
                    conf_bonus += 5.0
            if side_hint:
                return side_hint, min(85.0, 55.0 + conf_bonus)
            
            # --- NEW: Aggressive Recovery Logic (for negative PnL) ---
            # If recent trades are lossy, switch to counter-momentum or mean-reversion
            if balance is not None:
                # If balance is stagnant or dropping, try more aggressive reversal
                # --- AGGRESSIVE: Widened RSI bands for easier entry
                if rsi < 35: return "buy", 85.0
                if rsi > 65: return "sell", 85.0

            # 6. Fallback to Heuristic Pattern Matching
            query = """
                SELECT side, COUNT(*) as success_count, AVG(profit) as avg_profit
                FROM trade_history
                WHERE (result = 'TARGET_REACHED' OR profit > 0)
                  AND trend = ?
                  AND rsi BETWEEN ? AND ?
                  AND volatility BETWEEN ? AND ?
            """
            params = [trend, rsi - 5, rsi + 5, volatility - 1.5, volatility + 1.5]
            
            if balance is not None:
                if balance < 110.0: query += " AND balance < 120.0"
                else: query += " AND balance >= 120.0"
            
            query += " GROUP BY side ORDER BY success_count DESC, avg_profit DESC LIMIT 1"
            cursor.execute(query, tuple(params))
            best = cursor.fetchone()
            
            conn.close()
            
            if best:
                side, count, profit = best
                min_success = 3 if (balance and balance < 110.0) else 2
                if count >= min_success:
                    if side == 'buy' and rsi > 70: return None, 0.0
                    if side == 'sell' and rsi < 30: return None, 0.0
                    
                    confidence = 50.0 + (count * 5) # Base confidence for heuristic
                    return side, min(confidence, 90.0)
            
            # 7. Market Structure Bias if no strong ML/heuristic result
            if not best_side and market_structure:
                bias = market_structure.get("bias")
                if bias in ["buy", "sell"]:
                    return bias, 55.0

            # 8. Logical bias based on RSI extremes (Aggressive Mode)
            if rsi < 30: return "buy", 60.0
            if rsi > 70: return "sell", 60.0
            
            # 9. Momentum Follow (Weak but sometimes effective)
            if trend != "neutral":
                return trend, 40.0
            
            return None, 0.0
        except Exception as e:
            print(f"[ERROR] AI Prediction error: {e}")
            return None, 0.0

    def get_pattern_stats(self, rsi: float, trend: str, volatility: float):
        """
        Returns aggregated ML insight for current market state:
        { buy_prob, sell_prob, buy_avg_profit, sell_avg_profit, buy_samples, sell_samples }
        """
        stats = {
            "buy_prob": 0.0, "sell_prob": 0.0,
            "buy_avg_profit": 0.0, "sell_avg_profit": 0.0,
            "buy_samples": 0, "sell_samples": 0
        }
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            rsi_zone = "neutral"
            if rsi < 30: rsi_zone = "oversold"
            elif rsi > 70: rsi_zone = "overbought"
            vol_zone = "low"
            if volatility > 5.0: vol_zone = "high"
            elif volatility > 2.0: vol_zone = "moderate"
            cursor.execute("""
                SELECT pattern_key, successful_trades, total_trades, avg_profit 
                FROM ml_insights 
                WHERE pattern_key LIKE ?
            """, (f"trend:{trend}|rsi:{rsi_zone}|vol:{vol_zone}|%",))
            rows = cursor.fetchall()
            conn.close()
            for p_key, success, total, avg_p in rows:
                if total <= 0: continue
                prob = success / total
                side_candidate = p_key.split('|side:')[-1].lower()
                if side_candidate == 'buy':
                    stats["buy_prob"] = max(stats["buy_prob"], prob)
                    stats["buy_avg_profit"] = avg_p or stats["buy_avg_profit"]
                    stats["buy_samples"] += total
                elif side_candidate == 'sell':
                    stats["sell_prob"] = max(stats["sell_prob"], prob)
                    stats["sell_avg_profit"] = avg_p or stats["sell_avg_profit"]
                    stats["sell_samples"] += total
        except Exception as e:
            print(f"[ERROR] get_pattern_stats failed: {e}")
        return stats

    def perform_batch_learning(self):
        """
        Batch Learning: Analyzes recent trades to update internal strategy weights.
        This simulates 'Experience Replay' by learning from past actions in batches.
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Analyze last 50 trades
            cursor.execute("""
                SELECT strategy, COUNT(*) as total, SUM(profit) as net_profit, 
                       SUM(CASE WHEN profit > 0 THEN 1 ELSE 0 END) as wins
                FROM trade_history 
                ORDER BY timestamp DESC LIMIT 50
            """)
            stats = cursor.fetchall()
            
            if stats:
                print("\n[LEARNING] Batch Update - Recent Performance (Last 50 Trades):")
                for strat, total, profit, wins in stats:
                    if strat:
                        win_rate = (wins / total * 100) if total > 0 else 0
                        print(f"  - Strategy: {strat} | Win Rate: {win_rate:.1f}% | Net Profit: ${profit:.2f}")
                        
                        # Determine Status
                        status = 'active'
                        if win_rate < 30 and total >= 5:
                            status = 'paused'
                            print(f"  [ADAPTIVE] PAUSING Strategy '{strat}' due to low win rate ({win_rate:.1f}%)")
                        
                        # Update Strategy Performance Table
                        cursor.execute("""
                            INSERT INTO strategy_performance (strategy, win_rate, avg_profit, total_trades, status, last_updated)
                            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                            ON CONFLICT(strategy) DO UPDATE SET
                                win_rate = ?,
                                avg_profit = ?,
                                total_trades = total_trades + ?,
                                status = ?,
                                last_updated = CURRENT_TIMESTAMP
                        """, (strat, win_rate, profit/total, total, status, win_rate, profit/total, total, status))
            
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[ERROR] Batch learning failed: {e}")

    def apply_feedback_optimization(self):
        """
        Feedback Loop: Adjusts internal parameters based on recent performance.
        If we have a losing streak, it tightens the risk.
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Look at last 5 trades
            cursor.execute("SELECT profit FROM trade_history ORDER BY timestamp DESC LIMIT 5")
            recent_profits = [row[0] for row in cursor.fetchall()]
            conn.close()
            
            if not recent_profits: return "neutral"

            losses = [p for p in recent_profits if p < 0]
            if len(losses) >= 3:
                print("[FEEDBACK] AI detected losing streak. Auto-tightening risk management.")
                return "tighten"
            elif all(p > 0 for p in recent_profits) and len(recent_profits) >= 3:
                print("[FEEDBACK] AI detected winning streak. Performance is optimal.")
                return "optimal"
        except: pass
        return "neutral"

    def generate_ml_analysis_report(self, tz):
        """Generates a detailed ML Analysis report in Markdown/HTML format."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # 1. Performance by Pattern (Success Rate > 50% and enough trades)
            cursor.execute("""
                SELECT pattern_key, total_trades, successful_trades, avg_profit 
                FROM ml_insights 
                WHERE total_trades >= 2
                ORDER BY (successful_trades * 1.0 / total_trades) DESC, total_trades DESC 
                LIMIT 10
            """)
            top_patterns = cursor.fetchall()
            
            # 2. Daily Performance Trend (Last 7 days)
            cursor.execute("""
                SELECT date(timestamp) as d, COUNT(*), SUM(profit) 
                FROM trade_history 
                GROUP BY d 
                ORDER BY d DESC 
                LIMIT 7
            """)
            daily_stats = cursor.fetchall()
            
            # 3. Decision Insights
            cursor.execute("SELECT COUNT(*) FROM trade_history")
            total_history = cursor.fetchone()[0] or 0
            
            # 4. Strategy Win Rate
            cursor.execute("""
                SELECT strategy, COUNT(*), SUM(CASE WHEN profit > 0 THEN 1 ELSE 0 END)
                FROM trade_history
                WHERE strategy IS NOT NULL
                GROUP BY strategy
            """)
            strategy_stats = cursor.fetchall()
            
            conn.close()
            
            report_path = "ml_performance_report.md"
            with open(report_path, "w") as f:
                f.write("# Trading Bot AI Learning Report\n\n")
                f.write(f"**Report Generated:** {datetime.now(tz).strftime('%Y-%m-%d %H:%M:%S')} (WIB)\n")
                f.write(f"**Total Historical Trades Analyzed:** {total_history}\n\n")
                
                f.write("## Strategy Efficiency\n")
                f.write("| Strategy | Total Trades | Win Rate | Avg Profit |\n")
                f.write("|----------|--------------|----------|------------|\n")
                for strat, total, wins in strategy_stats:
                    rate = (wins / total * 100) if total > 0 else 0
                    f.write(f"| {strat} | {total} | {rate:.1f}% | - |\n")
                
                f.write("\n## Top 10 Profitable Market Patterns (ML Insights)\n")
                f.write("| Pattern Key | Trades | Success Rate | Avg Profit |\n")
                f.write("|-------------|--------|--------------|------------|\n")
                if not top_patterns:
                    f.write("| No patterns learned yet | 0 | 0% | $0.00 |\n")
                else:
                    for key, total, success, avg_p in top_patterns:
                        rate = (success / total * 100) if total > 0 else 0
                        f.write(f"| {key} | {total} | {rate:.1f}% | ${avg_p:.2f} |\n")
                
                f.write("\n## Last 7 Days Performance Trend\n")
                f.write("| Date | Trades | Total Profit |\n")
                for d, count, prof in daily_stats:
                    f.write(f"| {d} | {count} | ${prof:.2f} |\n")
                    
        except Exception as e:
            print(f"[ERROR] Failed to generate ML report: {e}")

class Backtester:
    def __init__(self, db_path: str):
        self.db_path = db_path
    def run(self, symbols: list, data_dir: str):
        results = {}
        try:
            for sym in symbols:
                results[sym] = {"profit_factor": 0.0, "win_rate": 0.0, "avg_daily": 0.0, "max_consec_loss_days": 0}
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            for sym in symbols:
                cursor.execute("SELECT date(timestamp), SUM(profit), SUM(CASE WHEN profit>0 THEN 1 ELSE 0 END), COUNT(*) FROM trade_history WHERE symbol = ? GROUP BY date(timestamp)", (sym,))
                rows = cursor.fetchall()
                if not rows: 
                    continue
                daily_profits = [r[1] or 0.0 for r in rows]
                wins = sum([r[2] or 0 for r in rows])
                trades = sum([r[3] or 0 for r in rows])
                gains = sum([p for p in daily_profits if p>0])
                losses = -sum([p for p in daily_profits if p<0])
                pf = (gains / losses) if losses>0 else 0.0
                win_rate = (wins / trades * 100) if trades>0 else 0.0
                avg_daily = (sum(daily_profits) / len(daily_profits)) if daily_profits else 0.0
                consec = 0
                max_consec = 0
                for p in daily_profits:
                    if p < 0: 
                        consec += 1
                        if consec > max_consec: max_consec = consec
                    else:
                        consec = 0
                results[sym] = {
                    "profit_factor": pf,
                    "win_rate": win_rate,
                    "avg_daily": avg_daily,
                    "max_consec_loss_days": max_consec
                }
            conn.close()
        except Exception as e:
            print(f"[ERROR] Backtest failed: {e}")
        return results
