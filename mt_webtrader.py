
import os
import sqlite3
import time
import traceback
from math import floor
from datetime import datetime
try:
    import pytz
except:
    pytz = None
from typing import Optional

# Multi-tasking Engine
from concurrent.futures import ThreadPoolExecutor

# Modules
from modules.database import DatabaseManager
from modules.indicators import IndicatorEngine
from modules.risk import RiskManager
from modules.strategy import StrategyEngine
try:
    from modules.mt5_connector import MT5WebConnector
except:
    MT5WebConnector = None
from modules.market_reader import MarketReader
from modules.trade_executor import TradeExecutor
from modules.news_filter import NewsFilter
from modules.intermarket import IntermarketAnalyzer
from modules.optimizer import SelfOptimizationEngine

class MetaTraderWebTrader:
    def __init__(self, chrome_profile_path: Optional[str] = None, headless: bool = False):
        # 1. Initialize Low-Level Connector
        self.connector = MT5WebConnector(chrome_profile_path, headless)
        self.driver = self.connector.driver # Compatibility
        
        # 2. Initialize Sub-Modules
        self.market_reader = MarketReader(self.connector)
        self.trade_executor = TradeExecutor(self.connector, self.market_reader)
        self.news_filter = NewsFilter()
        self.intermarket = IntermarketAnalyzer()
        self.optimizer = SelfOptimizationEngine("bot_learning.db")
        
        # 3. Load Optimized Parameters
        self.params = self.optimizer.get_active_params()
        print(f"[INIT] Loaded Optimized Params: RSI({self.params['rsi_period']}), Momentum({self.params['min_momentum']}%)")
        
        # 3. Initialize Logic Modules
        if pytz:
            self.tz = pytz.timezone('Asia/Jakarta')
        else:
            self.tz = datetime.now().tzinfo
        self.db_path = "bot_learning.db"
        self.log_file = f"trade_report_{datetime.now(self.tz).strftime('%Y%m%d')}.csv"
        
        self.db_manager = DatabaseManager(self.db_path, self.log_file, self.tz)
        self.indicators = IndicatorEngine()
        self.risk_manager = RiskManager(self.db_path, None) # Initial balance set later
        self.strategy_engine = StrategyEngine(self.db_path)
        
        # 4. State Variables
        self.daily_losses = 0
        self.max_daily_losses = 5
        self.leverage = 100
        self.max_spread = float(os.getenv("MT_MAX_SPREAD", 50.0))
        
        # ANTI-LOOP PROTECTION - Circuit Breaker
        self.position_retry_count = 0
        self.max_position_retries = int(os.getenv("CIRCUIT_BREAKER_MAX_RETRIES", "5") or "5")
        self.last_position_retry_time = 0
        self.position_retry_cooldown = int(os.getenv("CIRCUIT_BREAKER_COOLDOWN_SECONDS", "300") or "300")
        self.consecutive_position_failures = 0
        self.emergency_halt_until = None
        self.emergency_halt_duration = int(os.getenv("CIRCUIT_BREAKER_EMERGENCY_HALT_MINUTES", "10") or "10") * 60
        self.trading_sessions = {
            "asia": {"start": 7, "end": 15},
            "london": {"start": 14, "end": 22},
            "new_york": {"start": 20, "end": 4},
            "test": {"start": 0, "end": 24},
        }
        self.allowed_sessions = os.getenv("MT_ALLOWED_SESSIONS", "asia,london,new_york,test").split(",")
        self.entry_cooldown_sec = int(os.getenv("MT_ENTRY_COOLDOWN_SEC", "90") or "90")
        try:
            self.min_grid_distance = float(os.getenv("MT_GRID_DISTANCE", "0.50"))
        except:
            self.min_grid_distance = 0.50
        try:
            self.daily_profit_usd = float(os.getenv("RISK_DAILY_PROFIT_USD", "0") or "0")
        except:
            self.daily_profit_usd = 0.0
        try:
            self.max_position_minutes = int(os.getenv("MAX_POSITION_MINUTES", "10") or "10")
        except:
            self.max_position_minutes = 10
        self.trend_bias_only = os.getenv("STRATEGY_TREND_BIAS", "on").lower() in ["on","true","1"]
        try:
            self.trail_min_peak = float(os.getenv("TRAIL_MIN_PEAK", "0.3"))
        except:
            self.trail_min_peak = 0.3
        try:
            self.signal_threshold = int(os.getenv("SIGNAL_THRESHOLD", "2") or "2")
        except:
            self.signal_threshold = 2
        self.use_mtf_bias = os.getenv("USE_MTF_BIAS", "on").lower() in ["on","true","1"]
        try:
            self.volatility_min_pct = float(os.getenv("VOLATILITY_MIN_PCT", "0.03"))
        except:
            self.volatility_min_pct = 0.03
        try:
            self.min_pattern_win_rate = float(os.getenv("MIN_PATTERN_WIN_RATE", "55"))
        except:
            self.min_pattern_win_rate = 55.0
        try:
            self.min_pattern_trades = int(os.getenv("MIN_PATTERN_TRADES", "5"))
        except:
            self.min_pattern_trades = 5
        
        # Multi-tasking Engine: ThreadPool for non-blocking I/O
        # We use only 1 worker for logging to prevent race conditions on DB/File
        self.io_executor = ThreadPoolExecutor(max_workers=1)
        
        # Reset cooldown if force_close exists
        if os.path.exists("force_close.txt"):
            try: os.remove("force_close.txt")
            except: pass

    # --- Delegation Methods (API Compatibility) ---

    def open_terminal(self):
        self.connector.open_terminal()

    def login(self, login, password, server):
        self.connector.login(login, password, server)

    def close(self):
        self.connector.close()

    def get_balance(self):
        return self.market_reader.get_balance()

    def get_equity(self):
        return self.market_reader.get_equity()
        
    def get_total_profit(self):
        return self.market_reader.get_total_profit()
        
    def get_positions_count(self):
        return self.market_reader.get_positions_count()
        
    def close_all_positions(self):
        self.trade_executor.close_all_positions()
        
    def buy(self, symbol, volume):
        return self.trade_executor.place_market_order(symbol, "buy", volume)
        
    def sell(self, symbol, volume):
        return self.trade_executor.place_market_order(symbol, "sell", volume)

    # --- Logic Methods ---

    def log_system_event(self, level, category, message):
        self.db_manager.log_system_event(level, category, message)

    def log_trade(self, *args, **kwargs):
        self.db_manager.log_trade(*args, **kwargs)

    def update_stats_after_close(self, profit: float):
        self.risk_manager.update_stats_after_close(profit, self.tz)
        # Update DB trade result using the dedicated method in db_manager
        self.db_manager.update_last_trade_result(profit, self.get_balance())

    def is_trading_session_active(self) -> bool:
        now = datetime.now(self.tz)
        hour = now.hour
        active = []
        for name, session in self.trading_sessions.items():
            if session["start"] < session["end"]:
                if session["start"] <= hour < session["end"]: active.append(name)
            else:
                if hour >= session["start"] or hour < session["end"]: active.append(name)
        
        is_allowed = any(s in self.allowed_sessions for s in active)
        if not is_allowed and active:
            print(f"[INFO] Trading paused. Active: {active}. Allowed: {self.allowed_sessions}")
        return is_allowed

    def get_dynamic_lot_and_targets(self, balance: float, free_margin: float = 0.0):
        lot = self.risk_manager.get_dynamic_lot_size(balance, free_margin=free_margin)
        # Target 2% of balance per session. Minimum $1.0
        daily_target = round(balance * 0.02, 2)
        if daily_target < 1.0: daily_target = 1.0
        # Stop loss 3% of balance. Minimum $2.0
        daily_sl = round(balance * 0.03, 2)
        if daily_sl < 2.0: daily_sl = 2.0
        return lot, daily_target, daily_sl

    def trade_until_profit(self, symbol: str, target_profit: float, volume: float = 0.01, max_positions: int = 3, side: str = "auto", close_above_profit: Optional[float] = None, close_below_loss: Optional[float] = None, trailing_stop: Optional[float] = None):
        """
        Main Trading Loop.
        """
        # Dynamic Params Initialization
        initial_balance = self.get_balance()
        initial_margin = self.market_reader.get_market_snapshot(symbol).get('free_margin', 0)
        if initial_balance > 0:
            dyn_lot, dyn_target, dyn_sl = self.get_dynamic_lot_and_targets(initial_balance, initial_margin)
            print(f"\n[MONEY MANAGEMENT] Balance: ${initial_balance:.2f} | Lot: {dyn_lot} | Target: ${dyn_target}")
            volume = dyn_lot
            target_profit = dyn_target
            
        print(f"[EA] Starting Strategy on {symbol}. MaxPos={max_positions}, Vol={volume}")
        if close_above_profit: print(f"[EA] Scalping Target: ${close_above_profit}")
        if close_below_loss: print(f"[EA] Scalping Stop Loss: ${close_below_loss}")
        
        self.risk_manager.initial_balance = initial_balance
        self.price_history = []
        self.hlc_history = []
        self.high_water_mark = 0
        
        # High-speed loop parameters
        self.tick_count = 0
        
        self.last_processed_price = 0
        self.position_start_time = None
        
        while self.connector.is_driver_alive():
            try:
                self.tick_count += 1
                
                # 1. EYES (Atomic Sync - Zero Latency)
                snapshot = self.market_reader.get_market_snapshot(symbol)
                
                # 2. BRAIN (Instant Extraction & Decision)
                current_price = float(snapshot.get('ask') or 0)
                current_balance = float(snapshot.get('balance') or 0)
                current_equity = float(snapshot.get('equity') or 0)
                current_free_margin = float(snapshot.get('free_margin') or 0)
                total_profit = float(snapshot.get('profit') or 0)
                pos_count = int(snapshot.get('positions') or 0)
                current_spread = int(snapshot.get('spread') or 0)

                # Track position time for emergency exit
                if pos_count > 0:
                    if self.position_start_time is None:
                        self.position_start_time = time.time()
                else:
                    self.position_start_time = None
                
                # DEBUG: Check if we are actually getting data
                if self.tick_count % 50 == 0:
                    print(f"[HEARTBEAT] Tick {self.tick_count} | Price: {current_price} | Bal: ${current_balance:.2f} | Pos: {pos_count} | DXY: {self.intermarket.get_dxy_sentiment()}")

                # Check for UI Errors only every 5 ticks to save performance
                if self.tick_count % 5 == 0:
                    ui_error = self.market_reader.get_ui_errors()
                    if ui_error: print(f"[UI_ALERT] {ui_error}")

                if current_price <= 0 or current_balance <= 0:
                    if self.tick_count % 20 == 0:
                        print(f"[EYES-WAIT] Data not ready (Price: {current_price}, Bal: {current_balance}). Retrying...")
                    time.sleep(1) # Wait longer if no data
                    continue

                # 2. Sync to DB & Logging (Every 4 ticks ~ approx 1-2 seconds)
                if self.tick_count % 4 == 0:
                    status_msg = "Trading" if pos_count > 0 else "Waiting for signal"
                    # CRITICAL: Ensure we use current_balance and current_equity from snapshot
                    self.db_manager.update_bot_status(
                        current_balance, current_equity, total_profit, 
                        pos_count, current_price, current_spread, status_msg
                    )
                    if self.tick_count % 8 == 0:
                        margin_info = f" | Margin: ${current_free_margin:.2f}" if current_free_margin > 0 else ""
                        print(f"[SYNC] Bal: ${current_balance:.2f} | Eq: ${current_equity:.2f}{margin_info} | PnL: ${total_profit:.2f} | Pos: {pos_count}")

                # 3. CRITICAL DECISIONS (The "Reflex")
                # MARGIN RECOVERY: If margin is low but signal is strong, close worst position
                if pos_count >= max_positions or (current_free_margin > 0 and current_free_margin < (current_balance * 0.2)):
                    # Check if we have a very strong potential signal
                    potential_signals = self.strategy_engine.analyze_market(self.indicators, self.price_history, self.hlc_history, self.params)
                    if potential_signals.get('confidence', 0) > 85:
                        print(f"[MARGIN-RECOVERY] High confidence signal ({potential_signals['confidence']}%) but low margin/max pos. Freeing space...")
                        if self.trade_executor.close_one_position():
                            pos_count -= 1
                            time.sleep(1) # Wait for UI sync

                if pos_count > 0:
                    # TIME-BASED EMERGENCY EXIT
                    # If position is negative and held too long
                    if self.position_start_time and (time.time() - self.position_start_time) > (self.max_position_minutes * 60):
                        if total_profit < 0:
                            print(f"[EMERGENCY] Position held for >20 mins with negative profit (${total_profit}). Closing to prevent further loss.")
                            if self.trade_executor.close_all_positions():
                                self.position_start_time = None
                                self.update_stats_after_close(total_profit)
                                continue

                    # HARD STOP LOSS (Per Trade Protection)
                    # If total floating loss exceeds 1.5% of balance or a fixed $1.5 for small accounts
                    sl_threshold = max(1.5, current_balance * 0.015) 
                    if total_profit <= -sl_threshold:
                        print(f"[HARD-SL] Floating loss (${total_profit}) hit limit (${-sl_threshold}). Emergency Closure!")
                        if self.trade_executor.close_all_positions():
                            self.position_start_time = None
                            self.update_stats_after_close(total_profit)
                            continue

                    # ALWAYS PROFIT ENGINE: Trailing Stop & Profit Lock-in
                    if total_profit > self.high_water_mark:
                        old_mark = self.high_water_mark
                        self.high_water_mark = total_profit
                        if floor(total_profit) > floor(old_mark) and total_profit > 1.0:
                            print(f"[PROFIT-PEAK] New Profit Peak: ${total_profit:.2f} | Lock-in level active.")
                    
                    # Dynamic Trailing based on current profit
                    if self.high_water_mark > self.trail_min_peak: 
                        # Level 1: Small Profit ($0.5 - $2.0)
                        if self.high_water_mark < 2.0:
                            lock_in_level = max(0.1, self.high_water_mark * 0.5)
                        # Level 2: Moderate Profit ($2.0 - $5.0)
                        elif self.high_water_mark < 5.0:
                            lock_in_level = self.high_water_mark * 0.7 # Lock 70% (Increased from 60%)
                        # Level 3: High Profit ($5.0 - $10.0)
                        elif self.high_water_mark < 10.0:
                            lock_in_level = self.high_water_mark * 0.85 # Lock 85% (Increased from 80%)
                        # Level 4: Extreme Profit (> $10.0)
                        else:
                            lock_in_level = self.high_water_mark * 0.95 # Lock 95% - EXTREME PROTECT
                        
                        # PANIC DROP PROTECTION: If profit drops > $1.0 in one tick at high profit
                        if self.high_water_mark > 3.0 and (self.high_water_mark - total_profit) > 1.0:
                            print(f"[PANIC-CLOSE] Profit dropped too fast from ${self.high_water_mark} to ${total_profit}. Closing!")
                            lock_in_level = total_profit + 0.01 # Force trigger

                        if total_profit < lock_in_level:
                            print(f"[ALWAYS-PROFIT] Locking in ${total_profit:.2f} (Peak was ${self.high_water_mark:.2f})")
                            # ULTRA-RELIABLE CLOSURE
                            for _ in range(3): # Try 3 times
                                if self.trade_executor.close_all_positions():
                                    self.high_water_mark = 0
                                    self.update_stats_after_close(total_profit)
                                    break
                                time.sleep(0.5)
                            continue

                    # HARD PROFIT CAP (5% of balance or $10 fixed for small accounts)
                    # For $100 balance, cap is $10.
                    profit_cap = max(10.0, current_balance * 0.05)
                    if total_profit >= profit_cap:
                        print(f"[HARD-TP] Profit Cap hit: ${total_profit}. Closing everything!")
                        for _ in range(3):
                            if self.trade_executor.close_all_positions():
                                self.high_water_mark = 0
                                self.update_stats_after_close(total_profit)
                                break
                            time.sleep(0.5)
                        continue

                    if (close_above_profit and total_profit >= close_above_profit) or (total_profit >= target_profit):
                        print(f"[FLASH] Target Reached: ${total_profit}")
                        if self.trade_executor.close_all_positions():
                            self.high_water_mark = 0
                            self.io_executor.submit(self.update_stats_after_close, total_profit)
                            continue
                else:
                    self.high_water_mark = 0
                    self.position_start_time = None

                # 4. STRATEGY OPTIMIZATION (Multi-Technique Engine)
                # If price hasn't changed, don't re-calculate indicators (unless it's been many ticks)
                if current_price == self.last_processed_price and self.tick_count % 10 != 0:
                    time.sleep(0.01)
                    continue
                
                self.last_processed_price = current_price

                # MARKET REGIME DETECTION (The "Wisdom")
                self.price_history.append(current_price)
                if len(self.price_history) > 100: self.price_history.pop(0)
                
                rsi = self.indicators.calculate_rsi(self.price_history)
                volatility = self.indicators.calculate_volatility(self.price_history)
                vol_pct = 0.0
                if current_price > 0:
                    vol_pct = (volatility / current_price) * 100.0
                
                regime = "sideways"
                if len(self.price_history) >= 50:
                    ema50 = self.indicators.calculate_ema(self.price_history, 50)
                    ema20 = self.indicators.calculate_ema(self.price_history, 20)
                    if abs(ema20 - ema50) > (current_price * 0.0005): # Lowered threshold for trending
                        regime = "trending"
                # Short-term trend for bias gate
                ema5 = self.indicators.calculate_ema(self.price_history, 5)
                mtf_bias = self.indicators.detect_mtf_bias(self.price_history) if self.use_mtf_bias else {"m5_bias":"neutral","m15_bias":"neutral"}
                
                # MULTI-TECHNIQUE SIGNAL MATRIX
                # Use Dynamic Parameters from Self-Optimization Engine
                rsi_period = self.params.get("rsi_period", 14)
                rsi_ob = self.params.get("rsi_overbought", 70)
                rsi_os = self.params.get("rsi_oversold", 30)
                min_momentum_val = self.params.get("min_momentum", 75)

                # Re-calculate RSI with optimized period
                rsi = self.indicators.calculate_rsi(self.price_history, period=rsi_period)
                
                momentum_score = 0
                tech_signals = {"buy": 0, "sell": 0}

                # Technique 1: Scalping (RSI)
                if rsi < rsi_os: tech_signals["buy"] += 1
                if rsi > rsi_ob: tech_signals["sell"] += 1

                # Technique 2: Trend Following (EMA Cross)
                ema20 = self.indicators.calculate_ema(self.price_history, 20)
                if ema5 > ema20: tech_signals["buy"] += 1
                if ema5 < ema20: tech_signals["sell"] += 1

                # Technique 3: Breakout (Price vs EMA)
                if current_price > ema20: tech_signals["buy"] += 1
                if current_price < ema20: tech_signals["sell"] += 1

                # Technique 4: Intermarket Intelligence (DXY Correlation)
                dxy_sentiment = self.intermarket.get_dxy_sentiment()
                if dxy_sentiment == "bearish": # Dollar Weak -> Gold Strong
                    tech_signals["buy"] += 1
                elif dxy_sentiment == "bullish": # Dollar Strong -> Gold Weak
                    tech_signals["sell"] += 1

                # Calculate Final Signal & Momentum Score
                # Now we have 4 techniques, max signals = 4
                if tech_signals["buy"] > tech_signals["sell"]:
                    final_signal = "buy"
                    momentum_score = (tech_signals["buy"] / 4) * 100
                elif tech_signals["sell"] > tech_signals["buy"]:
                    final_signal = "sell"
                    momentum_score = (tech_signals["sell"] / 4) * 100
                else:
                    final_signal = "neutral"
                    momentum_score = 0

                # Adaptive Thresholds using Optimized Parameter
                if regime == "trending":
                    min_momentum_to_entry = min_momentum_val - 15 # Dynamic based on optimizer
                else:
                    min_momentum_to_entry = min_momentum_val + 15

                # 5. RISK & REALITY ADAPTATION
                if self.tick_count % 30 == 0:
                    print(f"[THINK] Regime: {regime.upper()} | Momentum: {momentum_score:.0f}% | Signal: {final_signal.upper()} | FreeMargin: ${current_free_margin}")
                
                # NEWS FILTER CHECK (The "Shield")
                is_news_danger, news_msg = self.news_filter.is_danger_zone(buffer_minutes=30)
                if is_news_danger:
                    if self.tick_count % 50 == 0:
                        print(f"[NEWS-SHIELD] Trading paused: {news_msg}")
                    # If we have open positions, we might want to tighten trailing stop or just let it be.
                    # For now, we just prevent NEW entries.
                    pass 

                if not self.is_trading_session_active():
                    time.sleep(1)
                    continue

                if current_spread > self.max_spread:
                    if self.tick_count % 50 == 0: print(f"[WARNING] High Spread: {current_spread}")
                    continue
                if self.volatility_min_pct > 0 and vol_pct < self.volatility_min_pct:
                    if self.tick_count % 50 == 0: print(f"[WAIT] Low Volatility: {vol_pct:.3f}%")
                    continue

                # 6. ACTION (The "Hands")
                if pos_count < max_positions:
                    # Decide Action based on Multi-Technique Matrix
                    action = "none"
                    if not is_news_danger: # Only allow entry if no high impact news
                        if final_signal == "buy" and momentum_score >= min_momentum_to_entry:
                            action = "buy"
                        elif final_signal == "sell" and momentum_score >= min_momentum_to_entry:
                            action = "sell"
                    elif self.tick_count % 100 == 0:
                        print(f"[NEWS-BLOCK] Entry blocked by news: {news_msg}")

                    if action != "none" and (side == "auto" or action == side):
                        diff_ok = False
                        if action == "buy":
                            diff_ok = (tech_signals["buy"] - tech_signals["sell"]) >= self.signal_threshold
                        else:
                            diff_ok = (tech_signals["sell"] - tech_signals["buy"]) >= self.signal_threshold
                        if not diff_ok:
                            action = "none"
                        if self.use_mtf_bias and action != "none":
                            m5b = mtf_bias.get("m5_bias")
                            m15b = mtf_bias.get("m15_bias")
                            if m5b != "neutral" or m15b != "neutral":
                                if action == "buy" and (m5b == "sell" and m15b == "sell"):
                                    action = "none"
                                if action == "sell" and (m5b == "buy" and m15b == "buy"):
                                    action = "none"
                        if action != "none":
                            rsi_zone = "neutral"
                            if rsi < 30: rsi_zone = "oversold"
                            elif rsi > 70: rsi_zone = "overbought"
                            vol_zone = "low"
                            if volatility > 5.0: vol_zone = "high"
                            elif volatility > 2.0: vol_zone = "moderate"
                            pattern_key = f"trend:{final_signal}|rsi:{rsi_zone}|vol:{vol_zone}|side:{action}"
                            stats = self.db_manager.get_pattern_stats(pattern_key)
                            if stats and stats["total"] >= self.min_pattern_trades and stats["win_rate"] < self.min_pattern_win_rate:
                                action = "none"
                        # AGGRESSIVE MOMENTUM GAS
                        # Calculate dynamic lot using RiskManager's new logic
                        dynamic_lot = self.risk_manager.get_dynamic_lot_size(current_balance, momentum_score, current_free_margin)
                        
                        # Hard safety for small accounts
                        if current_balance < 100: dynamic_lot = 0.01
 
                        # Reality Check: Free Margin
                        margin_per_lot = 2500
                        if current_free_margin < (dynamic_lot * margin_per_lot * 1.5):
                            print(f"[REALITY] Margin Low (${current_free_margin}). Attempting to recover...")
                            if self.trade_executor.close_one_position():
                                print("[REALITY] Position closed. Retrying next tick.")
                            continue

                        print(f"[ACTION] Multi-Technique Signal: {action.upper()} | Momentum: {momentum_score}% | Lot: {dynamic_lot}")
                        # Anti-Broker Algo: Slight random delay
                        import random
                        time.sleep(random.uniform(0.05, 0.2))

                        # Daily Profit Stop
                        if self.daily_profit_usd > 0 and total_profit >= self.daily_profit_usd:
                            print(f"[DAILY-PROFIT] Target ${self.daily_profit_usd:.2f} reached (${total_profit:.2f}). Pausing trading.")
                            for _ in range(3):
                                if self.trade_executor.close_all_positions():
                                    break
                                time.sleep(0.5)
                            # Set cooldown via RiskManager
                            try:
                                from datetime import timedelta
                                cd_min = int(os.getenv("RISK_COOLDOWN_MINUTES", "120") or "120")
                                self.risk_manager.cooldown_until = datetime.now(self.tz) + timedelta(minutes=cd_min)
                            except: pass
                            continue

                        # Trend-bias gate
                        if self.trend_bias_only:
                            if (ema5 > ema20 and action == "sell") or (ema5 < ema20 and action == "buy"):
                                # Skip counter-trend entries
                                continue

                        allow = self._should_open_new_position(snapshot, symbol, action, max_positions)
                        if not allow:
                            time.sleep(0.05)
                            continue
                        if self.trade_executor.place_market_order(symbol, action, dynamic_lot):
                            self.position_start_time = time.time() # Set start time for emergency exit
                            self.io_executor.submit(
                                self.log_trade, symbol, action, dynamic_lot, current_price, 
                                0, current_balance, "ENTRY", rsi, final_signal, volatility, "multi-tech"
                            )
                            self.high_water_mark = 0 # Reset for new cycle
                            self.last_processed_price = 0 # Force refresh
                            time.sleep(0.5)
                
                # Ultra-Short Tick Delay
                time.sleep(0.01)
                
            except Exception as e:
                print(f"[CRITICAL ERROR] Loop: {e}")
                import traceback
                traceback.print_exc()
                time.sleep(1)

    def reset_circuit_breaker(self):
        """Manual reset untuk circuit breaker (untuk testing atau emergency)"""
        self.position_retry_count = 0
        self.consecutive_position_failures = 0
        self.emergency_halt_until = None
        self.last_position_retry_time = 0
        print("[CIRCUIT BREAKER] Manual reset completed")
    
    def get_circuit_status(self):
        """Get status circuit breaker untuk monitoring"""
        current_time = time.time()
        return {
            'retry_count': self.position_retry_count,
            'max_retries': self.max_position_retries,
            'consecutive_failures': self.consecutive_position_failures,
            'emergency_halt': self.emergency_halt_until and current_time < self.emergency_halt_until,
            'halt_until': datetime.fromtimestamp(self.emergency_halt_until).strftime('%H:%M:%S') if self.emergency_halt_until and current_time < self.emergency_halt_until else None,
            'last_retry': datetime.fromtimestamp(self.last_position_retry_time).strftime('%H:%M:%S') if self.last_position_retry_time else None
        }
    
    def _should_open_new_position(self, snapshot: dict, symbol: str, action: str, max_positions: int) -> bool:
        try:
            current_time = time.time()
            
            # CIRCUIT BREAKER: Check emergency halt
            if self.emergency_halt_until and current_time < self.emergency_halt_until:
                print(f"[CIRCUIT BREAKER] Trading halted until {datetime.fromtimestamp(self.emergency_halt_until).strftime('%H:%M:%S')}")
                return False
            
            # Reset retry counter jika sudah lewat cooldown period
            if current_time - self.last_position_retry_time > self.position_retry_cooldown:
                if self.position_retry_count > 0:
                    print(f"[CIRCUIT BREAKER] Reset retry counter after cooldown")
                self.position_retry_count = 0
                self.consecutive_position_failures = 0
            
            bal = float(snapshot.get('balance') or 0.0)
            eq = float(snapshot.get('equity') or 0.0)
            pos = int(snapshot.get('positions') or 0)
            spr = float(snapshot.get('spread') or 0.0)
            ml = float(snapshot.get('margin_level') or 1000.0)
            
            if pos >= max_positions:
                self.position_retry_count += 1
                self.last_position_retry_time = current_time
                self.consecutive_position_failures += 1
                
                print(f"[CIRCUIT BREAKER] Position limit reached ({pos}/{max_positions}). Retry #{self.position_retry_count}")
                
                # EMERGENCY HALT jika terlalu banyak retry
                if self.position_retry_count >= self.max_position_retries:
                    self.emergency_halt_until = current_time + self.emergency_halt_duration
                    halt_minutes = self.emergency_halt_duration / 60
                    print(f"[CIRCUIT BREAKER] EMERGENCY HALT activated for {halt_minutes} minutes!")
                    return False
                
                # Progressive backoff
                backoff_time = min(30, 2 ** self.consecutive_position_failures)  # Exponential backoff max 30s
                print(f"[CIRCUIT BREAKER] Waiting {backoff_time}s before retry...")
                time.sleep(backoff_time)
                return False
            if spr > self.max_spread:
                return False
            if not self.risk_manager.check_risk_management(bal, eq, self.tz):
                return False
            if ml < 150:
                return False
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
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

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    
    profile_path = os.getenv("CHROME_PROFILE_PATH")
    headless = os.getenv("HEADLESS", "false").lower() == "true"
    symbol = os.getenv("MT_SYMBOL", "XAUUSD")
    
    bot = MetaTraderWebTrader(chrome_profile_path=profile_path, headless=headless)
    
    try:
        bot.open_terminal()
        if os.getenv("MT_LOGIN"):
            bot.login(os.getenv("MT_LOGIN"), os.getenv("MT_PASSWORD"), os.getenv("MT_SERVER"))
            
        bot.trade_until_profit(symbol, 10.0) # Default target, will be overridden by dynamic
        
    except KeyboardInterrupt:
        print("\n[INFO] Bot stopped by user.")
    finally:
        bot.close()
