
import sqlite3
import json
import csv
import os
import time
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple

class DatabaseManager:
    def __init__(self, db_path: str, log_file: str, tz):
        self.db_path = db_path
        self.log_file = log_file
        self.tz = tz
        self._init_learning_db()
        self._init_log_file()

    def _init_learning_db(self):
        """Initializes the SQLite database for UI interactions and learning."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            cursor = conn.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA busy_timeout=5000")
            except: pass
            
            # Table for UI Interactions
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS ui_interactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    event_type TEXT,
                    element_tag TEXT,
                    element_id TEXT,
                    element_text TEXT,
                    element_class TEXT,
                    page_context TEXT,
                    action_data TEXT,
                    metadata TEXT
                )
            """)
            
            # Table for Knowledge Base (Learned Patterns)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_base (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    feature_name TEXT UNIQUE,
                    description TEXT,
                    confidence_score REAL,
                    usage_count INTEGER DEFAULT 1,
                    last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Table for Validation Rules
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS validation_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    field_name TEXT UNIQUE,
                    pattern TEXT,
                    min_val REAL,
                    max_val REAL,
                    error_message TEXT
                )
            """)
            
            # Table for Trade History (Machine Learning Dataset)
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
                    market_state TEXT, -- JSON containing more features like EMA, BB, etc.
                    prediction_confidence REAL,
                    pattern_key TEXT
                )
            """)

            # Table for Pattern Insights (Machine Learning Brain)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS ml_insights (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern_key TEXT UNIQUE, -- e.g. "trend:buy|rsi:low|vol:high"
                    total_trades INTEGER DEFAULT 0,
                    successful_trades INTEGER DEFAULT 0,
                    avg_profit REAL DEFAULT 0,
                    last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Table for Live Bot Status (Synchronization)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS bot_status (
                    id INTEGER PRIMARY KEY DEFAULT 1,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    balance REAL,
                    equity REAL,
                    floating_profit REAL,
                    open_positions INTEGER,
                    current_price REAL,
                    spread INTEGER,
                    free_margin REAL,
                    margin_level REAL,
                    status_text TEXT
                )
            """)
            
            # Migration: Add columns if they don't exist
            try: cursor.execute("ALTER TABLE bot_status ADD COLUMN free_margin REAL")
            except sqlite3.OperationalError: pass

            try: cursor.execute("ALTER TABLE bot_status ADD COLUMN margin_level REAL")
            except sqlite3.OperationalError: pass
            
            try: cursor.execute("ALTER TABLE trade_history ADD COLUMN market_state TEXT")
            except sqlite3.OperationalError: pass

            try: cursor.execute("ALTER TABLE trade_history ADD COLUMN prediction_confidence REAL")
            except sqlite3.OperationalError: pass

            try: cursor.execute("ALTER TABLE trade_history ADD COLUMN pattern_key TEXT")
            except sqlite3.OperationalError: pass

            try: cursor.execute("ALTER TABLE bot_status ADD COLUMN free_margin REAL")
            except sqlite3.OperationalError: pass

            # Migration for pending_signals
            try: cursor.execute("ALTER TABLE pending_signals ADD COLUMN rsi REAL")
            except sqlite3.OperationalError: pass
            try: cursor.execute("ALTER TABLE pending_signals ADD COLUMN trend TEXT")
            except sqlite3.OperationalError: pass
            try: cursor.execute("ALTER TABLE pending_signals ADD COLUMN volatility REAL")
            except sqlite3.OperationalError: pass

            # Table for Notifications
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    type TEXT,
                    message TEXT,
                    is_read INTEGER DEFAULT 0
                )
            """)

            # Table for Strategy Performance (Persistent Learning)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS strategy_performance (
                    strategy TEXT PRIMARY KEY,
                    win_rate REAL DEFAULT 50.0,
                    avg_profit REAL DEFAULT 0.0,
                    total_trades INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'active', -- active, paused, disabled
                    last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Table for Asset Metrics (Multi-Asset Screening)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS asset_metrics (
                    symbol TEXT PRIMARY KEY,
                    asset_class TEXT,
                    volatility REAL,
                    expected_return REAL,
                    sharpe REAL,
                    spread REAL,
                    commission REAL,
                    margin_requirement REAL,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Table for Portfolio Allocation decisions
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS portfolio_allocations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    symbol TEXT,
                    allocation_pct REAL,
                    reason_json TEXT
                )
            """)

            # Ensure asset_metrics has extras_json column for extended metadata
            try:
                cursor.execute("PRAGMA table_info('asset_metrics')")
                cols = [r[1] for r in cursor.fetchall()]
                if "extras_json" not in cols:
                    cursor.execute("ALTER TABLE asset_metrics ADD COLUMN extras_json TEXT")
            except: pass

            # Table for Scheduler Status
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS scheduler_status (
                    id INTEGER PRIMARY KEY DEFAULT 1,
                    last_run DATETIME,
                    active INTEGER DEFAULT 1,
                    applied_json TEXT
                )
            """)

            # Table for Parameter Changes History
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS parameter_changes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    source TEXT,
                    reason TEXT,
                    applied_params TEXT
                )
            """)

            # Table for Centralized System Logs
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS system_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    level TEXT,
                    category TEXT,
                    message TEXT,
                    metadata TEXT
                )
            """)

            # Table for Pending Signals (Inter-Process Communication)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pending_signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    symbol TEXT,
                    side TEXT, -- buy, sell
                    confidence REAL,
                    volume REAL,
                    target_profit REAL,
                    stop_loss REAL,
                    status TEXT DEFAULT 'pending', -- pending, executing, completed, failed, cancelled
                    executor_id TEXT,
                    rsi REAL,
                    trend TEXT,
                    volatility REAL
                )
            """)
            
            # Optimization Indexes for ML Queries
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_trade_trend ON trade_history(trend)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_trade_rsi ON trade_history(rsi)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_trade_volatility ON trade_history(volatility)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_trade_result ON trade_history(result)")
            
            # Table for Optimized Parameters (Self-Optimization Engine)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS optimized_parameters (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    parameter_json TEXT, -- JSON of all optimized params
                    performance_score REAL,
                    is_active INTEGER DEFAULT 0
                )
            """)
            
            # Index for UI Interaction analysis
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_ui_text ON ui_interactions(element_text)")
            
            conn.commit()
            conn.close()
            print("[LEARNING] Knowledge Base & Interaction DB Initialized.")
        except Exception as e:
            print(f"[ERROR] Failed to init learning DB: {e}")

    def _init_log_file(self):
        """Initializes the CSV log file with headers if it doesn't exist."""
        if not os.path.exists(self.log_file):
            with open(self.log_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['Timestamp', 'Symbol', 'Type', 'Volume', 'Price', 'Profit', 'Balance', 'Result'])

    def log_system_event(self, level: str, category: str, message: str, metadata: dict = None):
        """Centralized logging for bot decisions and system events to DB and File."""
        try:
            # 1. Log to Database (SQLite)
            retries = 3
            while retries > 0:
                try:
                    conn = sqlite3.connect(self.db_path, timeout=5)
                    cursor = conn.cursor()
                    try:
                        cursor.execute("PRAGMA busy_timeout=5000")
                    except: pass
                    meta_json = json.dumps(metadata) if metadata else None
                    cursor.execute("INSERT INTO system_logs (level, category, message, metadata) VALUES (?, ?, ?, ?)", 
                                   (level, category, message, meta_json))
                    conn.commit()
                    conn.close()
                    break
                except sqlite3.OperationalError as oe:
                    if "locked" in str(oe).lower():
                        retries -= 1
                        time.sleep(0.2)
                        continue
                    else:
                        raise
            
            # 2. Log to Text File (Daily Log)
            log_dir = "logs"
            if not os.path.exists(log_dir):
                os.makedirs(log_dir)
            
            today = datetime.now(self.tz).strftime('%Y-%m-%d')
            log_filename = os.path.join(log_dir, f"bot_log_{today}.log")
            
            timestamp = datetime.now(self.tz).strftime('%Y-%m-%d %H:%M:%S')
            log_entry = f"[{timestamp}] [{level}] [{category}] {message}"
            if metadata:
                log_entry += f" | {json.dumps(metadata)}"
            
            with open(log_filename, 'a', encoding='utf-8') as f:
                f.write(log_entry + "\n")
                
        except Exception as e:
            print(f"[LOG ERROR] Failed to log event: {e}")

    def notify(self, type: str, message: str):
        """Saves a notification to the database for the dashboard."""
        try:
            timestamp = datetime.now(self.tz).strftime('%Y-%m-%d %H:%M:%S')
            retries = 3
            while retries > 0:
                try:
                    conn = sqlite3.connect(self.db_path, timeout=5)
                    cursor = conn.cursor()
                    try:
                        cursor.execute("PRAGMA busy_timeout=5000")
                    except: pass
                    cursor.execute("""
                        INSERT INTO notifications (timestamp, type, message)
                        VALUES (?, ?, ?)
                    """, (timestamp, type, message))
                    conn.commit()
                    conn.close()
                    break
                except sqlite3.OperationalError as oe:
                    if "locked" in str(oe).lower():
                        retries -= 1
                        time.sleep(0.2)
                        continue
                    else:
                        raise
            
            # Also log as a system event
            self.log_system_event("INFO", "NOTIFICATION", message, {"type": type})
            
        except Exception as e:
            print(f"[ERROR] Failed to save notification: {e}")

    def record_interaction(self, event_type, element_tag, element_id, element_text, element_class, page_context, action_data=None, metadata=None):
        """Saves a UI interaction event to the database with Jakarta timestamp."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO ui_interactions 
                (timestamp, event_type, element_tag, element_id, element_text, element_class, page_context, action_data, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (datetime.now(self.tz).strftime('%Y-%m-%d %H:%M:%S'), 
                  event_type, element_tag, element_id, element_text, element_class, page_context, 
                  json.dumps(action_data) if action_data else None,
                  json.dumps(metadata) if metadata else None))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[ERROR] DB Record failure: {e}")

    def log_trade(self, symbol, side, volume, price, profit, balance, result, rsi=None, trend=None, volatility=None, strategy=None, prediction_confidence=None, atr=None, market_regime=None, confluence: dict = None):
        """Logs a trade and updates the ML Pattern Brain."""
        timestamp = datetime.now(self.tz).strftime('%Y-%m-%d %H:%M:%S')
        
        # 1. Capture extended market state (for future deeper ML)
        market_state = {
            "rsi": rsi,
            "trend": trend,
            "volatility": volatility,
            "atr": atr,
            "market_regime": market_regime,
            "hour": datetime.now(self.tz).hour,
            "day": datetime.now(self.tz).weekday()
        }
        if confluence:
            market_state["confluence"] = confluence
        # Small account guard flags
        market_state["account_small"] = True if (balance is not None and balance < 120.0) else False
        market_state["micro_entry"] = True if (volume is not None and volume <= 0.01) else False

        # 2. Define Zones for Pattern Key
        rsi_zone = "neutral"
        if rsi is not None:
            if rsi < 30: rsi_zone = "oversold"
            elif rsi > 70: rsi_zone = "overbought"
        
        vol_zone = "low"
        if volatility is not None:
            if volatility > 5.0: vol_zone = "high"
            elif volatility > 2.0: vol_zone = "moderate"

        pattern_key = f"trend:{trend}|rsi:{rsi_zone}|vol:{vol_zone}|side:{side}"
        is_success = 1 if (result == 'TARGET_REACHED' or profit > 0) else 0

        # 3. SQLite Log (Trade History)
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO trade_history 
                (timestamp, symbol, side, volume, price, profit, balance, rsi, trend, volatility, strategy, result, market_state, prediction_confidence, pattern_key)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (timestamp, symbol, side, volume, price, profit, balance, rsi, trend, volatility, strategy, result, json.dumps(market_state), prediction_confidence, pattern_key))
            
            # 4. Update ML Insights Brain (Active Learning)
            # Only update if result is FINAL (not ENTRY)
            if result != 'ENTRY':
                cursor.execute("""
                    INSERT INTO ml_insights (pattern_key, total_trades, successful_trades, avg_profit)
                    VALUES (?, 1, ?, ?)
                    ON CONFLICT(pattern_key) DO UPDATE SET 
                        total_trades = total_trades + 1,
                        successful_trades = successful_trades + ?,
                        avg_profit = (avg_profit * total_trades + ?) / (total_trades + 1),
                        last_updated = CURRENT_TIMESTAMP
                """, (pattern_key, is_success, profit, is_success, profit))

            conn.commit()
            conn.close()
            
            self.log_system_event("SUCCESS", "ML_LEARNING", f"ML Brain updated for pattern: {pattern_key}", {
                "result": result, "profit": profit, "success": is_success
            })
        except Exception as e:
            self.log_system_event("ERROR", "ML_LOG", f"Failed to update ML brain: {e}")
        
        # 4. CSV Log (Backward Compatibility)
        try:
            with open(self.log_file, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([timestamp, symbol, side, volume, price, profit, balance, result, strategy])
        except: pass

    def record_trade_result(self, profit: float):
        """Helper for market_watcher to record final profit results."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            # Get latest balance to record alongside profit
            cursor.execute("SELECT balance FROM bot_status WHERE id = 1")
            row = cursor.fetchone()
            balance = row[0] if row else 0
            conn.close()
            
            self.update_last_trade_result(profit, balance)
        except Exception as e:
            print(f"[DB-ERROR] record_trade_result failed: {e}")

    def update_last_trade_result(self, profit: float, balance: float, result_label: str = None, time_in_trade: float = None, mfe: float = None, mae: float = None):
        """Updates the last recorded trade with the realized profit/loss."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get latest trade that hasn't been updated (result is ENTRY)
            cursor.execute("SELECT id, market_state, pattern_key FROM trade_history WHERE result = 'ENTRY' ORDER BY id DESC LIMIT 1")
            row = cursor.fetchone()
            
            if row:
                trade_id = row[0]
                pattern_key = row[2]
                result = result_label if result_label else ("TARGET_REACHED" if profit > 0 else "STOP_LOSS")
                
                cursor.execute("""
                    UPDATE trade_history 
                    SET profit = ?, result = ?, balance = ? 
                    WHERE id = ?
                """, (profit, result, balance, trade_id))
                
                # Merge metrics into market_state JSON
                try:
                    ms = json.loads(row[1]) if row[1] else {}
                    if time_in_trade is not None: ms["time_in_trade_sec"] = time_in_trade
                    if mfe is not None: ms["mfe"] = mfe
                    if mae is not None: ms["mae"] = mae
                    cursor.execute("UPDATE trade_history SET market_state = ? WHERE id = ?", (json.dumps(ms), trade_id))
                except Exception as _:
                    pass
                
                print(f"[DB] Updated Trade #{trade_id} Result: {result} (${profit:.2f})")
                
                # Update ML Insights (Delayed Learning) with small-trade weighting
                # If we have the pattern_key, we can update the success rate
                if pattern_key:
                    is_success = 1 if profit > 0 else 0
                    # Detect small-trade by flags and time threshold N
                    try:
                        # Determine small-trade using direct query variables to avoid JSON race
                        cursor.execute("SELECT volume, balance FROM trade_history WHERE id = ?", (trade_id,))
                        v_b = cursor.fetchone()
                        v = float(v_b[0] or 0.0) if v_b else 0.0
                        b0 = float(v_b[1] or 0.0) if v_b else 0.0
                        acc_small = (b0 > 0 and b0 < 120.0)
                        micro_entry = (v <= 0.01)
                        t_sec = float(time_in_trade if (time_in_trade is not None) else 0.0)
                        n_thresh = float(os.getenv("SMALL_TRADE_N_SECONDS", "60"))
                        mode = os.getenv("SMALL_TRADE_WEIGHT_MODE", "ignore").lower()  # 'ignore' or 'halve'
                        is_small = acc_small and micro_entry and ((t_sec == 0.0) or (t_sec > 0 and t_sec < n_thresh))
                    except Exception as _:
                        is_small = False
                        mode = "ignore"
                    
                    # Apply weighting logic
                    if is_small and mode == "ignore":
                        self.log_system_event("INFO", "ML_WEIGHT", f"Ignored small-trade for pattern: {pattern_key}", {
                            "trade_id": trade_id, "time_sec": t_sec, "mode": "ignore"
                        })
                    else:
                        # halve mode: drop 50% success contribution deterministically (trade_id parity)
                        adj_success = is_success
                        if is_small and mode == "halve" and is_success == 1:
                            adj_success = 0 if (trade_id % 2 == 0) else 1
                            self.log_system_event("INFO", "ML_WEIGHT", f"Halved success contribution (parity) for pattern: {pattern_key}", {
                                "trade_id": trade_id, "time_sec": t_sec, "mode": "halve", "adj_success": adj_success
                            })
                    
                        cursor.execute("""
                            INSERT INTO ml_insights (pattern_key, total_trades, successful_trades, avg_profit)
                            VALUES (?, 1, ?, ?)
                            ON CONFLICT(pattern_key) DO UPDATE SET 
                                total_trades = total_trades + 1,
                                successful_trades = successful_trades + ?,
                                avg_profit = (avg_profit * total_trades + ?) / (total_trades + 1),
                                last_updated = CURRENT_TIMESTAMP
                        """, (pattern_key, adj_success if not (is_small and mode == "ignore") else 0, profit, adj_success if not (is_small and mode == "ignore") else 0, profit))
                        print(f"[ML] Updated Insights for pattern: {pattern_key} (Win: {adj_success}, PnL: ${profit:.2f})")
                
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[ERROR] Failed to update trade result: {e}")

    def update_bot_status(self, balance: float, equity: float, profit: float, positions: int, price: float, spread: int, status: str):
        """Updates the live status of the bot for dashboard synchronization."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            cursor = conn.cursor()
            try: cursor.execute("PRAGMA busy_timeout=5000")
            except: pass
            cursor.execute("""
                INSERT OR REPLACE INTO bot_status (id, timestamp, balance, equity, floating_profit, open_positions, current_price, spread, status_text)
                VALUES (1, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?, ?)
            """, (balance, equity, profit, positions, price, spread, status))
            conn.commit()
        except Exception as e:
            pass
        finally:
            if 'conn' in locals(): conn.close()

    def update_scheduler_status(self, applied_params: dict):
        """Record scheduler status and applied parameters."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            cursor = conn.cursor()
            try: cursor.execute("PRAGMA busy_timeout=5000")
            except: pass
            cursor.execute("""
                INSERT OR REPLACE INTO scheduler_status (id, last_run, active, applied_json)
                VALUES (1, CURRENT_TIMESTAMP, 1, ?)
            """, (json.dumps(applied_params),))
            conn.commit()
            conn.close()
            self.log_system_event("INFO", "SCHEDULER", "Applied dynamic parameters", applied_params)
        except Exception as e:
            print(f"[ERROR] Failed to update scheduler status: {e}")

    def record_parameter_change(self, source: str, reason: str, params: dict):
        """Append parameter change to history table."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            cursor = conn.cursor()
            try: cursor.execute("PRAGMA busy_timeout=5000")
            except: pass
            cursor.execute("""
                INSERT INTO parameter_changes (source, reason, applied_params)
                VALUES (?, ?, ?)
            """, (source, reason, json.dumps(params)))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[ERROR] Failed to record parameter change: {e}")

    def get_pattern_stats(self, pattern_key: str):
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            cursor = conn.cursor()
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("SELECT total_trades, successful_trades, avg_profit FROM ml_insights WHERE pattern_key = ?", (pattern_key,))
            row = cursor.fetchone()
            conn.close()
            if not row:
                return None
            total = int(row[0] or 0)
            wins = int(row[1] or 0)
            avgp = float(row[2] or 0.0)
            win_rate = (wins / total * 100.0) if total > 0 else 0.0
            return {"total": total, "wins": wins, "win_rate": win_rate, "avg_profit": avgp}
        except Exception as _:
            return None
