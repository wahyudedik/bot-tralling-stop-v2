
import sqlite3
import os
from math import floor
from datetime import datetime, timedelta

class RiskManager:
    def __init__(self, db_path: str, initial_balance: float, max_daily_losses: int = 5, max_drawdown_percent: float = 20.0):
        self.db_path = db_path
        self.initial_balance = initial_balance
        self.max_daily_losses = max_daily_losses
        self.max_drawdown_percent = max_drawdown_percent
        self.daily_losses = 0
        self.daily_wins = 0
        self.consecutive_losses = 0
        self.max_consecutive_losses = 3
        self.total_trades_today = 0
        self.last_trade_day = None
        self.cooldown_until = None
        self.month_start_balance = None
        self.month_start = None
        self.day_start_balance = None

    def get_dynamic_lot_size(self, current_balance: float, momentum_score: float = 0.0, free_margin: float = 0.0, margin_level: float = 1000.0) -> float:
        """
        Calculates lot size dynamically based on:
        1. Current Balance (Equity)
        2. Reality Check: Free Margin available
        3. Margin Level % (Crucial for MT5)
        4. Momentum Score (0-100)
        """
        # --- CRITICAL MARGIN LEVEL SAFETY ---
        # If margin level is low, we MUST reduce lot size drastically
        margin_multiplier = 1.0
        if margin_level < 200:
            print(f"[RISK] CRITICAL MARGIN LEVEL ({margin_level:.1f}%). Minimum lot only.")
            return 0.01
        elif margin_level < 500:
            margin_multiplier = 0.2 # Reduce lot by 80%
            print(f"[RISK] Low Margin Level ({margin_level:.1f}%). Reducing lot by 80%.")
        elif margin_level < 1000:
            margin_multiplier = 0.5 # Reduce lot by 50%
            print(f"[RISK] Moderate Margin Level ({margin_level:.1f}%). Reducing lot by 50%.")

        # REALITY CHECK: If Free Margin is low, reduce lot significantly
        if free_margin > 0 and free_margin < (current_balance * 0.2):
            print(f"[RISK] Low Free Margin (${free_margin:.2f}). Forcing minimum lot 0.01.")
            return 0.01
        
        if current_balance < 50.0:
            return 0.01 # Safety for very small accounts
            
        equity_units = max(0.0, current_balance / 1000.0)
        base_lot = max(0.01, equity_units * 0.01)
        lot = base_lot
        
        # Apply Margin Multiplier
        lot *= margin_multiplier

        # AGGRESSIVE MOMENTUM GAS (Only if margin is healthy) with env cap
        gas_cap = float(os.getenv("RISK_GAS_MULTIPLIER_MAX", "1.0"))
        if margin_level > 1000 and gas_cap > 1.0:
            if momentum_score >= 90:
                lot *= min(gas_cap, 2.0)
                print(f"[GAS] ULTRA HIGH MOMENTUM ({momentum_score})! Lot x{min(gas_cap,2.0):.2f} -> {lot:.2f}")
            elif momentum_score >= 80:
                lot *= min(gas_cap, 1.5)
                print(f"[GAS] HIGH MOMENTUM ({momentum_score})! Lot x{min(gas_cap,1.5):.2f} -> {lot:.2f}")
        elif momentum_score >= 70 and gas_cap > 1.0:
            lot *= min(gas_cap, 1.5)
            print(f"[GAS] STRONG MOMENTUM ({momentum_score})! Lot x{min(gas_cap,1.5):.2f} -> {lot:.2f}")
            
        # SAFETY FOR SMALL ACCOUNTS (< $150)
        if current_balance < 150.0:
            print(f"[RISK] Small balance (${current_balance:.2f}). Forcing lot to 0.01 for safety.")
            lot = 0.01

        # Cap for safety
        # Scaling max lot: $1000 -> 0.5, $10,000 -> 5.0, $100,000 -> 20.0
        if current_balance < 1000:
            max_lot = 0.5
        elif current_balance < 10000:
            max_lot = 2.0
        else:
            # For large balances, allow 0.2 lot per $1000 (e.g., $100k -> 20.0 lot)
            max_lot = (current_balance / 1000) * 0.2
            max_lot = min(max_lot, 50.0) # Absolute hard cap 50.0 lots
        
        # Margin-based capping
        if free_margin > 0:
            # Estimate required margin (approx $10 per 0.01 lot for XAUUSD at 1:100 leverage)
            # This is a rough estimate. If free margin is $30, max lot should be ~0.03
            margin_limit_lot = (free_margin / 10) * 0.01
            if lot > margin_limit_lot:
                print(f"[RISK] Proposed lot {lot:.2f} exceeds margin capacity. Capping to {margin_limit_lot:.2f}")
                lot = margin_limit_lot

        # Fractional Kelly sizing using confidence proxy
        p = max(0.0, min(1.0, momentum_score / 100.0))
        b = 1.0
        f_star = p - (1 - p) / max(0.1, b)
        f_star = max(0.0, min(0.5, f_star))
        lot *= max(0.5, f_star)
        # Absolute per-trade cap
        try:
            max_lot_env = float(os.getenv("RISK_MAX_LOT", "0.10"))
        except:
            max_lot_env = 0.10
        lot = min(lot, max_lot, max_lot_env)
        
        # Ensure minimum lot is 0.01 and step is 0.01
        lot = max(0.01, floor(lot * 100) / 100)
        
        return lot

    def calculate_dynamic_lot(self, current_balance: float, momentum_score: float = 0.0, free_margin: float = 0.0, margin_level: float = 1000.0) -> float:
        # Keep for backward compatibility if needed, but redirects to new method
        return self.get_dynamic_lot_size(current_balance, momentum_score, free_margin, margin_level)

    def check_risk_management(self, current_balance: float, current_equity: float, tz) -> bool:
        """
        Checks if trading is allowed based on risk parameters.
        Returns True if allowed, False if in cooldown or limits reached.
        """
        now = datetime.now(tz)
        today = now.date()
        
        # Reset daily stats if new day
        if self.last_trade_day is None or today > self.last_trade_day:
            print(f"[RISK] New day detected. Resetting daily stats.")
            self.daily_losses = 0
            self.daily_wins = 0
            self.total_trades_today = 0
            self.last_trade_day = today
            self.cooldown_until = None
            self.day_start_balance = current_equity if current_equity and current_equity > 0 else current_balance

        # Init monthly baseline
        if self.month_start is None or today.month != self.month_start:
            self.month_start = today.month
            self.month_start_balance = current_balance
        # 1. Check Daily Loss Limit (configurable)
        daily_pct = float(os.getenv("RISK_DAILY_DRAWDOWN_PCT", "3.0"))
        disable_daily = os.getenv("RISK_DISABLE_DAILY", "0") == "1"
        daily_loss_limit = current_balance * (daily_pct / 100.0)
        current_drawdown = current_balance - current_equity
        
        if not disable_daily and self.daily_losses >= self.max_daily_losses:
            print(f"[RISK-BLOCK] Daily loss limit reached ({self.daily_losses} trades). Stopping for today.")
            return False
            
        if not disable_daily and current_drawdown > daily_loss_limit:
            print(f"[RISK-BLOCK] Current drawdown (${current_drawdown:.2f}) exceeds {daily_pct:.1f}% limit. Stopping.")
            return False
        # Daily USD loss limit vs day start equity
        try:
            usd_limit = float(os.getenv("RISK_DAILY_LOSS_USD", "0") or "0")
        except:
            usd_limit = 0.0
        if not disable_daily and usd_limit > 0 and self.day_start_balance is not None:
            day_loss = max(0.0, self.day_start_balance - current_equity)
            if day_loss >= usd_limit:
                cooldown_min = int(os.getenv("RISK_COOLDOWN_MINUTES", "120") or "120")
                self.cooldown_until = datetime.now(tz) + timedelta(minutes=cooldown_min)
                print(f"[RISK-BLOCK] Daily USD loss ${day_loss:.2f} >= ${usd_limit:.2f}. Cooldown {cooldown_min}m.")
                return False

        # Monthly drawdown limit 6%
        if self.month_start_balance is not None and current_balance < self.month_start_balance:
            dd = (self.month_start_balance - current_balance) / max(1e-6, self.month_start_balance) * 100
            if dd >= 6.0:
                print(f"[RISK-BLOCK] Monthly drawdown {dd:.2f}% exceeds 6% limit.")
                return False
        # 2. Check Cooldown after consecutive losses
        if self.cooldown_until and now < self.cooldown_until:
            remaining = (self.cooldown_until - now).seconds // 60
            if remaining % 5 == 0: # Log every 5 mins
                print(f"[RISK-WAIT] In cooldown for {remaining} more minutes.")
            return False

        return True

    def record_trade_result(self, profit: float):
        """Update risk metrics after a trade closes."""
        if profit < 0:
            self.daily_losses += 1
            self.consecutive_losses += 1
            # If 2 consecutive losses, set 1 hour cooldown
            if self.consecutive_losses >= 2:
                self.cooldown_until = datetime.now() + timedelta(hours=1)
                print(f"[RISK] 2 consecutive losses. Cooldown for 1 hour initiated.")
        else:
            self.daily_wins += 1
            self.consecutive_losses = 0
            self.cooldown_until = None
        #    wait_sec = (self.cooldown_until - now).total_seconds()
        #    print(f"[RISK] Auto Cooldown active. Wait {int(wait_sec)}s...")
        #    # Allow user to manually reset via force_close.txt or simple file flag 'reset_cooldown.txt'
        #    # Or just rely on the __init__ reset logic we added in mt_webtrader.py
        #    return False
        
        # Disable Cooldown for now as per user request (Too aggressive blocking)
        if self.cooldown_until and now < self.cooldown_until:
             print(f"[RISK] Cooldown Active but OVERRIDDEN by User Request. Trading continues.")
             self.cooldown_until = None # Reset it
             self.consecutive_losses = 0

        # Check daily loss limit
        # DISABLE Daily Limit temporarily as per user request to continue trading
        if self.daily_losses >= 100: # Increased limit to 100 to effectively disable it
             print(f"[RISK] Max daily losses ({self.max_daily_losses}) reached. Trading suspended until tomorrow.")
             return False

        # Check Drawdown and Minimum Balance
        if self.initial_balance and self.initial_balance > 0:
            if current_balance > 0:
                # 1. Drawdown Check
                # If initial_balance is very high (demo), drawdown might be huge if current balance is small
                # If current_balance is > $50, we ignore drawdown check for small accounts
                if current_balance < 50.0 or self.initial_balance < 1000.0:
                    drawdown = ((self.initial_balance - current_balance) / self.initial_balance) * 100
                    if drawdown >= self.max_drawdown_percent:
                        # Auto-reset initial balance if it was a demo reset or user added funds
                        if current_balance > self.initial_balance:
                            self.initial_balance = current_balance
                        else:
                            print(f"[RISK] CRITICAL: Max Drawdown reached ({drawdown:.2f}%). Trading suspended.")
                            return False
                
                # 2. Minimum Balance Check
        min_required = 5.0 # Absolute minimum for any trade
        if current_balance < min_required:
            if current_balance > 0:
                print(f"[RISK] CRITICAL: Balance too low (${current_balance:.2f}). Minimum required: ${min_required}")
            else:
                print(f"[RISK] WARNING: Could not read balance (got $0.00). Retrying market scan...")
            return False
        
        # Override for high balance demo accounts that might have dropped a lot but still have plenty
        # If current balance > $50, we are fine.
        
        if current_balance < 15.0:
            print(f"[RISK] Low Balance Warning (${current_balance:.2f}). Switching to Micro-Lot Scalping mode.")
            
        return True

    def update_stats_after_close(self, profit: float, tz):
        """Updates win/loss counters after a position is closed."""
        self.total_trades_today += 1
        if profit < 0:
            self.daily_losses += 1
            self.consecutive_losses += 1
            print(f"[RISK] Trade Loss: {profit}. Daily Losses: {self.daily_losses}, Consecutive: {self.consecutive_losses}")
            
            # Check for 3 consecutive losses
            if self.consecutive_losses >= self.max_consecutive_losses:
                print(f"[RISK] {self.max_consecutive_losses} consecutive losses reached. Cooldown for 4 hours.")
                self.cooldown_until = datetime.now(tz) + timedelta(hours=4)
                self.consecutive_losses = 0 # Reset after triggering cooldown
                
            if self.daily_losses >= self.max_daily_losses:
                print("[RISK] CRITICAL: Max daily losses reached.")
        else:
            self.daily_wins += 1
            self.consecutive_losses = 0 # Reset consecutive losses on a win
            print(f"[RISK] Trade Win: {profit}. Daily Wins: {self.daily_wins}. Consecutive losses reset.")

    def get_adaptive_params(self, balance: float, volatility: float, atr: float = 0.0, market_regime: str = "neutral"):
        """
        Dynamically adjusts trading parameters based on balance, volatility, and market regime.
        Also consults 'Strategy Performance' to avoid weak strategies.
        """
        params = {
            "strategy": "trend_following",
            "lot_multiplier": 1.0,
            "target_multiplier": 1.0,
            "risk_multiplier": 1.0,
            "dynamic_sl": None,
            "dynamic_tp": None,
            "notification": ""
        }
        
        # 0. CALCULATE DYNAMIC LOT SIZE
        params["dynamic_lot"] = self.get_dynamic_lot_size(balance)
        params["notification"] = f"Dynamic Lot: {params['dynamic_lot']} (based on ${balance:.0f})"

        # 1. Market Regime Adaptation (Priority)
        if market_regime == "trending_up":
            params["strategy"] = "trend_following_buy"
            params["target_multiplier"] = 1.5
            params["notification"] = "Uptrend detected. Bias: BUY."
        elif market_regime == "trending_down":
            params["strategy"] = "trend_following_sell"
            params["target_multiplier"] = 1.5
            params["notification"] = "Downtrend detected. Bias: SELL."
        elif market_regime == "sideways":
            params["strategy"] = "mean_reversion"
            params["target_multiplier"] = 0.8
            params["notification"] = "Sideways Market."
        elif market_regime == "high_volatility":
            params["strategy"] = "breakout_caution"
            params["lot_multiplier"] = 0.5
            params["risk_multiplier"] = 1.5
            params["notification"] = "High Volatility Regime."

        # 2. Check Strategy Health (Persistent Learning)
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT status, win_rate FROM strategy_performance WHERE strategy = ?", (params["strategy"],))
            perf = cursor.fetchone()
            conn.close()
            
            if perf:
                status, win_rate = perf
                if status == 'paused' or win_rate < 30.0:
                    params["notification"] += f" | Strategy '{params['strategy']}' PAUSED (WinRate: {win_rate:.1f}%). Switching to Conservative."
                    params["strategy"] = "conservative_scalping" # Fallback
                    params["lot_multiplier"] *= 0.5
        except: pass

        # 3. Balance-based adaptation (Safety Override)
        if balance < 30.0:
            params["strategy"] = "scalping" # Force scalping on low balance
            params["lot_multiplier"] = 0.5 # Extreme caution
            params["target_multiplier"] = 0.3 # Quick small profits
            params["risk_multiplier"] = 0.5 # Tighter stops
            params["notification"] += " | Low Balance (<$30). Forced Scalping Mode."
        elif balance < 101.0: # Specifically for $100-like small accounts
            params["strategy"] = "conservative_scalping"
            params["lot_multiplier"] = 1.0 # Base lot 0.01 is already minimum
            params["target_multiplier"] = 0.5
            params["risk_multiplier"] = 0.5
            params["notification"] += " | Small Balance ($100). Minimum lots (0.01)."
        
        # 4. Dynamic SL/TP based on ATR (Volatility-Based)
        if atr > 0:
            params["dynamic_sl"] = round(atr * 2.0 * params["risk_multiplier"], 2)
            params["dynamic_tp"] = round(atr * 3.0 * params["target_multiplier"], 2)
            
            # Sanity check for Gold (XAUUSD)
            if params["dynamic_sl"] < 1.0: params["dynamic_sl"] = 1.0
            if params["dynamic_tp"] < 1.0: params["dynamic_tp"] = 1.0

        # 5. Volatility-based adjustment (Legacy/Secondary check)
        if volatility > 10.0: # Extreme volatility (Gold)
            params["strategy"] = "wait_for_calm"
            params["notification"] += " | CRITICAL: Extreme Volatility. Pause."
        elif volatility < 0.2: # Extreme Flat Market
            params["strategy"] = "wait_for_volume"
            params["notification"] += " | Low Volume. Pause."

        return params
