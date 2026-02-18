
import os
import time
import sqlite3
import pytz
from datetime import datetime
from dotenv import load_dotenv
from modules.mt5_connector import MT5WebConnector
from modules.market_reader import MarketReader
from modules.trade_executor import TradeExecutor
from modules.database import DatabaseManager

# Load environment variables
load_dotenv()

class BotUIService:
    def __init__(self):
        self.tz = pytz.timezone('Asia/Jakarta')
        self.db_path = "bot_learning.db"
        self.log_file = "trade_report_ui.csv"
        self.consecutive_margin_errors = 0
        self.price_buffer = []
        
        # 1. Initialize DB & Connector
        self.db_manager = DatabaseManager(self.db_path, self.log_file, self.tz)
        self.connector = MT5WebConnector(
            chrome_profile_path="chrome_profile",
            headless=os.getenv("MT_HEADLESS", "False").lower() == "true"
        )
        
        # 2. Initialize UI Components
        self.market_reader = MarketReader(self.connector)
        self.trade_executor = TradeExecutor(self.connector, self.market_reader)
        
        self.symbol = os.getenv("MT_SYMBOL", "XAUUSD")

    def run(self):
        print(f"--- [UI-SERVICE] Terminal & Execution Started ({self.symbol}) ---")
        self.connector.open_terminal()
        
        # Auto-login
        login = os.getenv("MT_LOGIN")
        password = os.getenv("MT_PASSWORD")
        server = os.getenv("MT_SERVER")
        if login and password and server:
            self.connector.login(login, password, server)
            
        print("[UI-SERVICE] Waiting for terminal to sync...")
        time.sleep(10)
        
        while True:
            try:
                # --- PART 1: THE EYES (Update Market State) ---
                snapshot = self.market_reader.get_market_snapshot(self.symbol)
                if not hasattr(self, 'last_ok_ts'):
                    self.last_ok_ts = time.time()
                if snapshot and snapshot.get('balance', 0) > 0:
                    self.last_ok_ts = time.time()
                if snapshot['balance'] > 0:
                    # --- Compute lightweight ATR estimate from recent ticks ---
                    current_price = snapshot.get('ask', 0) or snapshot.get('bid', 0)
                    if current_price and current_price > 0:
                        self.price_buffer.append(current_price)
                        if len(self.price_buffer) > 80: self.price_buffer.pop(0)
                        if len(self.price_buffer) >= 10:
                            diffs = [abs(self.price_buffer[i] - self.price_buffer[i-1]) for i in range(1, len(self.price_buffer))]
                            # Approx ATR: average of last 20 absolute changes
                            atr_est = sum(diffs[-20:]) / min(20, len(diffs))
                            snapshot['atr'] = atr_est
                        else:
                            snapshot['atr'] = 0.0
                    
                    self.update_db_status(snapshot)
                    print(f"[EYES] Bal: ${snapshot['balance']:.2f} | Pos: {snapshot['positions']} | PnL: ${snapshot['profit']:.2f} | Margin: {snapshot.get('margin_level', 100):.1f}%")
                    
                    # --- CRITICAL MARGIN MANAGEMENT ---
                    # If margin level is below 150%, we must free up space
                    margin_level = snapshot.get('margin_level', 1000) # Default to high if not found
                    if margin_level < 150 and snapshot['positions'] > 0:
                        print(f"[CRITICAL] Margin Level Low ({margin_level:.1f}%). Freeing up space...")
                        # Close the position with the highest loss
                        self.trade_executor.close_worst_position()
                        time.sleep(2)
                        continue

                    # --- AUTO TRAILING STOP & PROFIT MONITOR ---
                    if snapshot['positions'] > 0:
                        # 1. Target Profit (Adaptive by ATR): secure gains faster in low volatility
                        current_price = snapshot.get('ask', 0) or snapshot.get('bid', 0)
                        atr = float(snapshot.get('atr', 0) or 0.0)
                        atr_pct = (atr / current_price) if (current_price and atr) else 0.0
                        if atr_pct >= 0.001:      # >= 0.10% volatility
                            target_pct = 0.005     # 0.5% of balance
                        elif atr_pct >= 0.0005:   # >= 0.05%
                            target_pct = 0.003     # 0.3%
                        else:
                            target_pct = 0.0015    # 0.15%
                        target_profit = max(0.10, round(snapshot['balance'] * target_pct, 2))
                        if snapshot['profit'] >= target_profit:
                            print(f"[MONITOR] Profit Target Reached (${snapshot['profit']:.2f}). Securing gains.")
                            self.trade_executor.close_all_positions()
                            self.db_manager.record_trade_result(snapshot['profit'])
                            continue
                        
                        # 2. Individual Trailing Stop (Logic handled in executor)
                        # This will check each position and close if profit drops from peak
                        trail_closed = self.trade_executor.manage_active_trades(snapshot)
                        try:
                            if trail_closed:
                                time.sleep(1)
                                snap2 = self.market_reader.get_market_snapshot(self.symbol)
                                if snap2['positions'] == 0 and getattr(self, 'last_entry_time', None):
                                    time_in = time.time() - self.last_entry_time
                                    self.db_manager.update_last_trade_result(
                                        profit=snap2['profit'],
                                        balance=snap2['balance'],
                                        result_label='EXIT_TRAIL',
                                        time_in_trade=time_in,
                                        mfe=getattr(self, 'mfe', None),
                                        mae=getattr(self, 'mae', None)
                                    )
                                    self.last_entry_time = None
                                    self.mfe = 0.0
                                    self.mae = 0.0
                        except: pass
                        
                        # 3. Emergency Exit: If loss exceeds 3% of balance (Hard stop)
                        max_loss = snapshot['balance'] * -0.03
                        if snapshot['profit'] <= max_loss:
                            print(f"[EMERGENCY] Drawdown Limit Reached (${snapshot['profit']:.2f}). Closing all.")
                            self.trade_executor.close_all_positions()
                            self.db_manager.record_trade_result(snapshot['profit'])
                            continue
                
                # --- PART 2: THE HANDS (Execute Pending Signals) ---
                signal = self.get_pending_signal()
                if signal:
                    # Check if we need to close opposite position first
                    snapshot = self.market_reader.get_market_snapshot(self.symbol)
                    if snapshot['positions'] > 0:
                        print(f"[HANDS-REVERSAL] Closing existing positions before {signal['side'].upper()}")
                        self.trade_executor.close_all_positions()
                        
                        # Wait until positions are actually 0 or timeout (5s)
                        for _ in range(5):
                            time.sleep(1)
                            snapshot = self.market_reader.get_market_snapshot(self.symbol)
                            if snapshot['positions'] == 0:
                                break
                        print(f"[HANDS-REVERSAL] Cleanup complete. Ready for {signal['side'].upper()}")

                    # Check for margin error cooldown
                    if self.consecutive_margin_errors >= 3:
                        print("[HANDS-COOLDOWN] Too many margin errors. Skipping execution for 30s.")
                        self.update_signal_status(signal['id'], 'failed')
                        time.sleep(30)
                        self.consecutive_margin_errors = 0
                        continue

                    print(f"[HANDS] Executing {signal['side'].upper()} | Lot: {signal['volume']}")
                    success = self.trade_executor.execute_trade(
                        symbol=self.symbol,
                        side=signal['side'],
                        volume=signal['volume']
                    )
                    
                    if success:
                        self.consecutive_margin_errors = 0
                        # Track entry timing and reset MFE/MAE stats
                        try:
                            self.last_entry_time = time.time()
                            self.mfe = 0.0
                            self.mae = 0.0
                        except: pass
                        # Log the ENTRY to database for Dashboard & ML
                        # Include confluence metadata from pending_signal.executor_id (JSON)
                        conf = None
                        try:
                            if signal.get('executor_id'):
                                import json as _json
                                conf = _json.loads(signal['executor_id'])
                        except: pass
                        self.db_manager.log_trade(
                            symbol=self.symbol,
                            side=signal['side'],
                            volume=signal['volume'],
                            price=snapshot['ask'] if signal['side'] == 'buy' else snapshot['bid'],
                            profit=0,
                            balance=snapshot['balance'],
                            result='ENTRY',
                            rsi=signal['rsi'],
                            trend=signal['trend'],
                            volatility=signal['volatility'],
                            strategy='brain_ml',
                            prediction_confidence=signal['confidence'],
                            confluence=conf
                        )
                    
                    status = 'completed' if success else 'failed'
                    if not success:
                        # Check UI errors for "Not enough money"
                        ui_err = self.market_reader.get_ui_errors()
                        if "money" in ui_err.lower():
                            self.consecutive_margin_errors += 1
                            print(f"[HANDS-ALERT] Margin Error detected ({self.consecutive_margin_errors}/3)")

                    self.update_signal_status(signal['id'], status)
                    print(f"[HANDS] Execution {status.upper()}")

                # Update MFE/MAE while in trade
                try:
                    if snapshot['positions'] > 0:
                        self.mfe = max(getattr(self, 'mfe', 0.0), snapshot['profit'])
                        self.mae = min(getattr(self, 'mae', 0.0), snapshot['profit'])
                    elif getattr(self, 'last_entry_time', None):
                        # Trade closed, record metrics with label if trailing exit happened earlier
                        time_in = time.time() - self.last_entry_time
                        self.db_manager.update_last_trade_result(
                            profit=snapshot['profit'],
                            balance=snapshot['balance'],
                            result_label=None,
                            time_in_trade=time_in,
                            mfe=getattr(self, 'mfe', None),
                            mae=getattr(self, 'mae', None)
                        )
                        self.last_entry_time = None
                        self.mfe = 0.0
                        self.mae = 0.0
                except: pass

                # Adaptive UI loop speed based on ATR and whether positions exist
                loop_sleep = 1.0
                try:
                    atr = float(snapshot.get('atr', 0) or 0.0)
                    price_ref = snapshot.get('ask', 0) or snapshot.get('bid', 0)
                    atr_pct = (atr / price_ref) if (price_ref and atr) else 0.0
                    if snapshot['positions'] > 0:
                        loop_sleep = 0.5 if atr_pct >= 0.0005 else 0.8
                    else:
                        loop_sleep = 0.8 if atr_pct >= 0.0005 else 1.5
                except: pass
                time.sleep(loop_sleep)
                
            except Exception as e:
                err_msg = str(e)
                print(f"[UI-ERROR] {err_msg}")
                try:
                    if time.time() - getattr(self, 'last_ok_ts', time.time()) > 30:
                        print("[UI-FAILOVER] Connection down >30s. Closing all positions for safety.")
                        self.trade_executor.close_all_positions()
                        self.last_ok_ts = time.time()
                except: pass
                
                if "session" in err_msg.lower() or "disconnected" in err_msg.lower():
                    print("[UI-FATAL] Driver disconnected. Attempting to restart...")
                    try:
                        self.connector.driver.quit()
                    except: pass
                    time.sleep(5)
                    self.connector.open_terminal()
                    # Re-login if needed
                    login = os.getenv("MT_LOGIN")
                    password = os.getenv("MT_PASSWORD")
                    server = os.getenv("MT_SERVER")
                    if login and password and server:
                        self.connector.login(login, password, server)
                
                time.sleep(5)

    def update_db_status(self, snapshot):
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO bot_status 
                (id, timestamp, balance, equity, floating_profit, open_positions, current_price, spread, free_margin, margin_level, status_text)
                VALUES (1, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                snapshot['balance'], snapshot['equity'], snapshot['profit'],
                snapshot['positions'], snapshot['ask'], snapshot['spread'],
                snapshot['free_margin'], snapshot.get('margin_level', 1000), "UI Service Active"
            ))
            conn.commit()
            conn.close()
        except: pass

    def get_pending_signal(self):
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM pending_signals WHERE status = 'pending' LIMIT 1")
            row = cursor.fetchone()
            if row:
                cursor.execute("UPDATE pending_signals SET status = 'executing' WHERE id = ?", (row['id'],))
                conn.commit()
            conn.close()
            return dict(row) if row else None
        except: return None

    def update_signal_status(self, signal_id, status):
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("UPDATE pending_signals SET status = ? WHERE id = ?", (status, signal_id))
            conn.commit()
            conn.close()
        except: pass

if __name__ == "__main__":
    service = BotUIService()
    service.run()
