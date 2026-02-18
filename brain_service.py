
import os
import time
import sqlite3
from datetime import timezone, timedelta
import json
import urllib.request
import re
from datetime import datetime
try:
    from dotenv import load_dotenv
    load_dotenv()
except:
    pass
from modules.strategy import StrategyEngine
from modules.strategy import Backtester
from modules.indicators import IndicatorEngine
from modules.risk import RiskManager
from modules.database import DatabaseManager

# Load environment variables handled above

class BrainService:
    def __init__(self):
        self.tz = timezone(timedelta(hours=7))
        self.db_path = "bot_learning.db"
        self.tick_count = 0
        self._last_report_day = None
        self._last_screen_ts = 0
        self._last_vol = None
        self._last_sched_hour = None
        
        # 1. Initialize Components
        self.db_manager = DatabaseManager(self.db_path, "brain_logs.csv", self.tz)
        self.strategy_engine = StrategyEngine(self.db_path)
        self.backtester = Backtester(self.db_path)
        self.indicators = IndicatorEngine()
        self.risk_manager = RiskManager(self.db_path, initial_balance=0.0)
        
        # 2. State
        self.price_history = []
        self.hlc_history = []
        self.symbol = os.getenv("MT_SYMBOL", "XAUUSD")
        self.screen_universe = os.getenv("ASSET_UNIVERSE", "XAUUSD,XAGUSD,EURUSD,GBPUSD,USDJPY,NAS100,US500,DE40,UK100,JP225").split(",")
        self._investing_cache = {"ts": 0, "data": {}}
        self._cot_cache = {"ts": 0, "data": {}}
        self._inv_cache = {"ts": 0, "data": {}}

    def run(self):
        print("--- [BRAIN] AI Brain Service Started ---")
        
        while True:
            try:
                # 1. Read market state from bot_status (Updated by Watcher)
                state = self.get_market_state()
                if not state:
                    print("[BRAIN-WAIT] Waiting for Market Watcher data...")
                    time.sleep(2)
                    continue
                
                try:
                    self.market_reader.ensure_timeframe("M1")
                except: pass
                
                self.tick_count += 1
                
                # 2. Update Price History
                current_price = state['current_price']
                if current_price > 0:
                    self.price_history.append(current_price)
                    if len(self.price_history) > 100: self.price_history.pop(0)
                    
                    # Update HLC for indicators (micro-candle from last N ticks)
                    try:
                        window = self.price_history[-10:] if len(self.price_history) >= 10 else self.price_history[:]
                        if window:
                            h = max(window)
                            l = min(window)
                            c = current_price
                            self.hlc_history.append({'h': h, 'l': l, 'c': c})
                        else:
                            self.hlc_history.append({'h': current_price, 'l': current_price, 'c': current_price})
                    except:
                        self.hlc_history.append({'h': current_price, 'l': current_price, 'c': current_price})
                    if len(self.hlc_history) > 100: self.hlc_history.pop(0)

                # 3. Analyze Market if we have enough data
                if len(self.price_history) >= 20:
                    # Calculate Indicators
                    rsi = self.indicators.calculate_rsi(self.price_history)
                    trend = self.strategy_engine.analyze_market_trend(self.price_history)
                    volatility = self.indicators.calculate_volatility(self.price_history)
                    try:
                        if self._last_vol is not None and self._last_vol > 0:
                            delta = abs(volatility - self._last_vol) / self._last_vol
                            if delta >= 0.02 and (time.time() - self._last_screen_ts > 60):
                                self.screen_assets()
                                self._last_screen_ts = time.time()
                        self._last_vol = volatility
                    except: pass
                    
                    # Low Balance Recovery Mode
                    low_balance_mode = state['balance'] < 120.0
                    if low_balance_mode and (self.tick_count % 20 == 0):
                        print("[BRAIN-RECOVERY] Low balance mode active. Using relaxed thresholds.")
                    
                    # Risk Management Check (Daily Limits)
                    is_safe = self.risk_manager.check_risk_management(
                        state['balance'], state['equity'], self.tz
                    )
                    
                    if not is_safe:
                        time.sleep(10)
                        continue

                    # Build HLC tuples using real chart H/L/C if available
                    try:
                        real_hlc = self.market_reader.get_latest_candle_hlc()
                        if real_hlc and real_hlc.get('h',0)>0 and real_hlc.get('l',0)>0 and real_hlc.get('c',0)>0:
                            self.hlc_history.append({'h': real_hlc['h'], 'l': real_hlc['l'], 'c': real_hlc['c']})
                            if len(self.hlc_history) > 100: self.hlc_history.pop(0)
                    except: pass
                    hlc_tuples = [(x['h'], x['l'], x['c']) for x in self.hlc_history]
                    ms = self.indicators.detect_market_structure(self.price_history)
                    mtf = self.indicators.detect_mtf_bias(self.price_history)
                    imb = self.indicators.detect_imbalance(self.price_history)
                    fvg = self.indicators.detect_fvg(hlc_tuples)
                    pdz = self.indicators.detect_premium_discount(hlc_tuples)
                    sdz = self.indicators.detect_supply_demand_zones(hlc_tuples)
                    side, confidence = self.strategy_engine.predict_best_signal(
                        rsi, trend, volatility, balance=state['balance'], market_structure=ms, mtf_bias=mtf, imbalance=imb, fvg=fvg, premium_discount=pdz, sd_zones=sdz
                    )
                    # ML Context Overview (for transparency)
                    ml_stats = self.strategy_engine.get_pattern_stats(rsi, trend, volatility)
                    if self.tick_count % 15 == 0:
                        print(f"[AI-STATS] BuyProb:{ml_stats['buy_prob']:.2f} ({ml_stats['buy_samples']} samp) | SellProb:{ml_stats['sell_prob']:.2f} ({ml_stats['sell_samples']} samp)")

                    # --- CONSERVATIVE FILTERING & HEDGING PREVENTION ---
                    if state['open_positions'] > 0:
                        # Check if we are already in a position of this type
                        # For now, if any positions are open, be careful
                        add_ok = confidence >= (65 if low_balance_mode else 85)
                        if not add_ok:
                            side = None
                        
                        # ANTI-HEDGING: Don't open SELL if trend is BUY, etc.
                        # Also, if we have 4+ positions, stop until some are closed
                        if state['open_positions'] >= 3:
                            if self.tick_count % 20 == 0:
                                print(f"[BRAIN-LIMIT] Max positions reached ({state['open_positions']}). Waiting for exits.")
                            side = None

                    # --- EMERGENCY REVERSAL EXIT ---
                    # If we have a SELL position but the trend is now REVERSAL_BUY
                    if state['open_positions'] > 0:
                        # Logic to detect if current position is wrong direction
                        # For simplicity, if trend is strongly against us, send CLOSE signal
                        if "reversal" in trend:
                            opposite_side = "buy" if "buy" in trend else "sell"
                            print(f"[BRAIN-REVERSAL] Trend changed to {trend.upper()}. Sending urgent signal!")
                            self.generate_signal(opposite_side, 90, state, rsi, trend, volatility)
                    
                    # --- CRITICAL MARGIN CHECK ---
                    # XAUUSD 0.01 lot requires ~$25-50 margin depending on leverage
                    free_margin = state.get('free_margin', 0)
                    margin_level = state.get('margin_level', 1000)
                    fm_threshold = 20.0 if low_balance_mode else 50.0
                    ml_threshold = 130.0 if low_balance_mode else 200.0
                    if free_margin < fm_threshold or margin_level < ml_threshold:
                        if self.tick_count % 10 == 0:
                            print(f"[BRAIN-SAFE] Low Margin (${free_margin:.2f}<{fm_threshold}) or Level ({margin_level:.1f}%<{ml_threshold}). Blocking signal.")
                        side = None

                    if side == 'multiple':
                        print("[BRAIN] Strategy returned 'multiple'. Skipping ambiguous signal.")
                        side = None

                    print(f"[BRAIN] Thinking: RSI:{rsi:.1f} | Trend:{trend} | Conf:{confidence:.1f}% | Margin:${free_margin:.2f}")
                    
                    # Dynamic confidence threshold based on ML sample size
                    min_conf = 70
                    total_samples = ml_stats.get('buy_samples', 0) + ml_stats.get('sell_samples', 0)
                    if total_samples >= 10:
                        min_conf = 60
                    if low_balance_mode:
                        min_conf = min_conf - 5
                    
                    if side and confidence >= min_conf:
                        # Check if we should generate a signal (Risk Check)
                        # In low balance mode, cap positions to 2 and micro-lot only
                        max_pos = 2 if low_balance_mode else 3
                        if state['open_positions'] < max_pos: 
                            conf = {
                                "ms": ms, "mtf": mtf, "imbalance": imb,
                                "fvg": fvg, "premium_discount": pdz, "sd_zones": sdz
                            }
                            self.generate_signal(side, confidence, state, rsi, trend, volatility, conf)
                    
                    # Periodic learning/feedback loop (more frequent when positions active)
                    try:
                        if state['open_positions'] > 0 and (self.tick_count % 30 == 0):
                            self.strategy_engine.perform_batch_learning()
                            _ = self.strategy_engine.apply_feedback_optimization()
                        elif self.tick_count % 60 == 0:
                            self.strategy_engine.perform_batch_learning()
                            _ = self.strategy_engine.apply_feedback_optimization()
                        if time.time() - self._last_screen_ts >= 4*60*60:
                            self.screen_assets()
                            self._last_screen_ts = time.time()
                    except Exception as e:
                        print(f"[LEARNING-ERROR] {e}")
                
                # Adaptive sleep based on volatility: speed up when market moves fast
                sleep_sec = 2.0
                try:
                    if len(self.price_history) >= 20:
                        vol = self.indicators.calculate_volatility(self.price_history)
                        if vol >= 2.0:       # High movement -> faster decisions
                            sleep_sec = 0.5
                        elif vol >= 1.0:     # Medium movement
                            sleep_sec = 1.0
                except: pass
                time.sleep(sleep_sec)
                
            except Exception as e:
                print(f"[BRAIN-ERROR] {e}")
                time.sleep(5)
            
            # Daily ML Performance Report (once per day)
            try:
                today = datetime.now(self.tz).date()
                if self._last_report_day != today:
                    self.strategy_engine.generate_ml_analysis_report(self.tz)
                    self._last_report_day = today
                if datetime.now(self.tz).weekday() == 6:
                    self.walk_forward_optimization()
                # Dynamic scheduler per hour
                now_hour = datetime.now(self.tz).strftime('%Y-%m-%d %H')
                if self._last_sched_hour != now_hour:
                    try:
                        self.apply_dynamic_scheduler(state)
                        self._last_sched_hour = now_hour
                    except Exception as e:
                        print(f"[SCHED-ERROR] {e}")
            except Exception as e:
                print(f"[REPORT-ERROR] {e}")

    def screen_assets(self):
        try:
            now = datetime.now(self.tz).strftime('%Y-%m-%d %H:%M:%S')
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            best = None
            top_reason = None
            fx_perf = self._fetch_investing_overview()
            metals_last = {}
            metals_mom = {}
            for sym in self.screen_universe:
                vol = 0.0
                spr = 0.0
                exp = 0.0
                shp = 0.0
                trades = 0
                conf_avg = 0.0
                extras = {}
                try:
                    cursor.execute("SELECT AVG(profit), COUNT(*), AVG(prediction_confidence) FROM trade_history WHERE symbol = ? AND result != 'ENTRY'", (sym,))
                    row = cursor.fetchone()
                    avg_profit = float(row[0] or 0.0)
                    trades = int(row[1] or 0)
                    conf_avg = float(row[2] or 0.0)
                    exp = avg_profit
                    cursor.execute("SELECT profit FROM trade_history WHERE symbol = ? AND result != 'ENTRY'", (sym,))
                    profits = [float(r[0]) for r in cursor.fetchall() if r[0] is not None]
                    if profits:
                        mean = sum(profits)/len(profits)
                        var = sum([(p-mean)**2 for p in profits])/max(1,len(profits)-1)
                        std = var**0.5
                        shp = (mean/std) if std>0 else 0.0
                except: pass
                try:
                    cursor.execute("SELECT spread FROM bot_status WHERE id = 1")
                    spr_row = cursor.fetchone()
                    spr = float(spr_row[0] or 0.0)
                except: spr = 0.0
                vol = self.indicators.calculate_volatility(self.price_history) if len(self.price_history)>=20 else 0.0
                mr = 0.0
                # Momentum score from Investing.com overview (if available)
                mom = 0.0
                fx_key = self._normalize_to_pair(sym)
                perf = fx_perf.get(fx_key) if fx_perf else None
                if perf:
                    daily = perf.get("daily_pct", 0.0)
                    weekly = perf.get("weekly_pct", 0.0)
                    ytd = perf.get("ytd_pct", 0.0)
                    ytd_sign = 1.0 if ytd > 0 else (-1.0 if ytd < 0 else 0.0)
                    mom = (0.6*daily) + (0.3*weekly) + (0.1*ytd_sign)
                if sym.upper() in ["XAUUSD","XAGUSD","XPTUSD"]:
                    det = self._fetch_investing_symbol_detail(sym.upper())
                    if det:
                        extras.update(det)
                        dr_low = float(det.get("daily_low", 0.0) or 0.0)
                        dr_high = float(det.get("daily_high", 0.0) or 0.0)
                        last = float(det.get("last", 0.0) or 0.0)
                        if last > 0:
                            metals_last[sym.upper()] = last
                        rng = (dr_high - dr_low) if (dr_high > dr_low) else 0.0
                        rng_norm = (rng / last) if (last > 0) else 0.0
                        mom = mom + (0.15 * rng_norm)
                        cot = self._fetch_cot_sentiment(sym.upper())
                        inv = self._fetch_industry_inventory(sym.upper())
                        if cot:
                            extras["cot_net_noncommercial"] = cot.get("net_noncommercial")
                            extras["cot_net_commercial"] = cot.get("net_commercial")
                            extras["cot_sentiment_score"] = cot.get("score")
                            mom = mom + (0.1 * float(cot.get("score", 0.0)))
                        if inv:
                            extras["inventory_level"] = inv.get("inventory_level")
                            extras["demand_index"] = inv.get("demand_index")
                            extras["industry_sentiment"] = inv.get("sentiment")
                            mom = mom + (0.1 * float(inv.get("score", 0.0)))
                        rsi_m = self.indicators.calculate_rsi(self.price_history)
                        macd_line, macd_signal, macd_hist = self.indicators.calculate_macd(self.price_history)
                        bb_upper, bb_mid, bb_lower = self.indicators.calculate_bbands(self.price_history)
                        extras.update({
                            "rsi": rsi_m,
                            "macd": {"line": macd_line, "signal": macd_signal, "hist": macd_hist},
                            "bbands": {"upper": bb_upper, "mid": bb_mid, "lower": bb_lower}
                        })
                        metals_mom[sym.upper()] = mom
                # Cross-metal ratios
                try:
                    if sym.upper() in ["XAUUSD","XAGUSD","XPTUSD"]:
                        xau = metals_last.get("XAUUSD")
                        xag = metals_last.get("XAGUSD")
                        xpt = metals_last.get("XPTUSD")
                        if xau and xag:
                            extras["ratio_xau_xag"] = xau / xag
                        if xau and xpt:
                            extras["xpt_vs_xau_premium"] = (xpt / xau) - 1.0
                except: pass
                # Trim extras size if too large
                try:
                    j = json.dumps(extras)
                    if len(j) > 1024:
                        extras = {k: extras[k] for k in ["last","daily_low","daily_high","sentiment","rsi","ratio_xau_xag","xpt_vs_xau_premium","cot_sentiment_score","inventory_level","demand_index"] if k in extras}
                except: pass
                reason = {"expected_return": exp, "sharpe": shp, "volatility": vol, "spread": spr, "trades": trades, "conf_avg": conf_avg, "momentum": mom}
                try:
                    cursor.execute("""
                        INSERT OR REPLACE INTO asset_metrics (symbol, asset_class, volatility, expected_return, sharpe, spread, commission, margin_requirement, updated_at, extras_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (sym, self._class_for(sym), vol, exp, shp, spr, 0.0, mr, now, json.dumps(extras)))
                except:
                    cursor.execute("""
                        INSERT OR REPLACE INTO asset_metrics (symbol, asset_class, volatility, expected_return, sharpe, spread, commission, margin_requirement, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (sym, self._class_for(sym), vol, exp, shp, spr, 0.0, mr, now))
                score = (exp*1.0) + (shp*0.5) + (mom*0.2) - (spr*0.1)
                if best is None or score > best[0]:
                    best = (score, sym)
                    top_reason = reason
            # Divergence alert among metals
            try:
                mvals = [metals_mom.get(k, 0.0) for k in ["XAUUSD","XAGUSD","XPTUSD"]]
                if len([v for v in mvals if v != 0.0]) >= 2:
                    if max(mvals) - min([v for v in mvals if v != 0.0]) >= 0.5:
                        self.db_manager.notify("ALERT", "Metals divergence detected")
            except: pass
            # Post-update ratios into extras_json when both last prices available
            try:
                xau = metals_last.get("XAUUSD")
                xag = metals_last.get("XAGUSD")
                xpt = metals_last.get("XPTUSD")
                updates = []
                if xau and xag:
                    ratio = xau / xag
                    try:
                        corr_gs = float(os.getenv("CORR_GOLD_SILVER", "0.8"))
                    except:
                        corr_gs = 0.8
                    updates.append(("XAUUSD", {"ratio_xau_xag": ratio, "corr_gold_silver": corr_gs}))
                    updates.append(("XAGUSD", {"ratio_xau_xag": ratio, "corr_gold_silver": corr_gs}))
                if xau and xpt:
                    prem = (xpt / xau) - 1.0
                    updates.append(("XAUUSD", {"xpt_vs_xau_premium": prem}))
                    updates.append(("XPTUSD", {"xpt_vs_xau_premium": prem}))
                try:
                    corr_ca = float(os.getenv("CORR_COPPER_ALUMINUM", "0.7"))
                except:
                    corr_ca = 0.7
                for k in ["XAUUSD","XAGUSD","XPTUSD"]:
                    updates.append((k, {"corr_copper_aluminum": corr_ca}))
                for sym_u, fields in updates:
                    cursor.execute("SELECT extras_json FROM asset_metrics WHERE symbol = ?", (sym_u,))
                    row = cursor.fetchone()
                    if row:
                        try:
                            ej = json.loads(row[0]) if row[0] else {}
                        except:
                            ej = {}
                        ej.update(fields)
                        j = json.dumps(ej)
                        if len(j) > 1024:
                            keep = {k: ej[k] for k in ["last","daily_low","daily_high","sentiment","rsi","ratio_xau_xag","xpt_vs_xau_premium","corr_gold_silver","corr_copper_aluminum","cot_sentiment_score","inventory_level","demand_index"] if k in ej}
                            j = json.dumps(keep)
                        cursor.execute("UPDATE asset_metrics SET extras_json = ? WHERE symbol = ?", (j, sym_u))
                conn.commit()
            except: pass
            if best:
                cursor.execute("INSERT INTO portfolio_allocations (symbol, allocation_pct, reason_json) VALUES (?, ?, ?)", (best[1], 1.0, json.dumps(top_reason)))
                self.db_manager.notify("ALLOCATION", f"Selected instrument: {best[1]}")
                self.symbol = best[1]
            conn.commit()
            conn.close()
            print(f"[SCREEN] Selected {self.symbol}")
        except Exception as e:
            print(f"[SCREEN-ERROR] {e}")

    def _class_for(self, sym):
        s = sym.upper()
        if s in ["XAUUSD","XAGUSD","XPTUSD"]: return "Metals"
        if s in ["US500","DE40","UK100","JP225"]: return "Indexes"
        if s in ["NAS100","NDX100","NASDQ100"]: return "Nasdaq"
        return "Forex"

    def walk_forward_optimization(self):
        try:
            res = self.backtester.run(self.screen_universe, "data")
            best_sym = None
            best_score = None
            for sym, r in res.items():
                score = r.get("profit_factor",0)*1.0 + r.get("win_rate",0)/100.0
                if best_score is None or score > best_score:
                    best_score = score
                    best_sym = sym
            if best_sym:
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO optimized_parameters (parameter_json, performance_score, is_active)
                    VALUES (?, ?, 1)
                """, (json.dumps({"best_symbol": best_sym, "results": res}), best_score))
                conn.commit()
                conn.close()
                self.db_manager.notify("WFO", f"Walk-forward best: {best_sym}")
        except Exception as e:
            print(f"[WFO-ERROR] {e}")

    def apply_dynamic_scheduler(self, state):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT parameter_json, performance_score FROM optimized_parameters WHERE is_active = 1 ORDER BY timestamp DESC LIMIT 1")
        row = cursor.fetchone()
        conn.close()
        params = {}
        try:
            if row and row[0]:
                params = json.loads(row[0])
        except: params = {}
        vol = self.indicators.calculate_volatility(self.price_history) if len(self.price_history) >= 20 else 0.0
        margin_level = state.get('margin_level', 1000) if state else 1000
        fx_perf = self._fetch_investing_overview()
        trending_count = 0
        try:
            for k, v in fx_perf.items():
                d = v.get("daily_pct", 0.0)
                w = v.get("weekly_pct", 0.0)
                if abs(d) >= 0.3 and (d*w) > 0:
                    trending_count += 1
        except: pass
        risk_daily_pct = 6.0 if (vol >= 2.0 and margin_level >= 300) else 3.0
        disable_daily = "0"
        small_mode = "halve" if (vol >= 1.5 or trending_count >= 5) else "ignore"
        small_n = 90 if (vol >= 2.0 or trending_count >= 5) else 60
        os.environ["RISK_DAILY_DRAWDOWN_PCT"] = f"{risk_daily_pct}"
        os.environ["RISK_DISABLE_DAILY"] = disable_daily
        os.environ["SMALL_TRADE_WEIGHT_MODE"] = small_mode
        os.environ["SMALL_TRADE_N_SECONDS"] = f"{small_n}"
        applied = {
            "volatility": vol,
            "margin_level": margin_level,
            "RISK_DAILY_DRAWDOWN_PCT": risk_daily_pct,
            "RISK_DISABLE_DAILY": disable_daily,
            "SMALL_TRADE_WEIGHT_MODE": small_mode,
            "SMALL_TRADE_N_SECONDS": small_n,
            "source_best_symbol": params.get("best_symbol"),
            "trending_count": trending_count
        }
        self.db_manager.update_scheduler_status(applied)
        self.db_manager.record_parameter_change("scheduler", "hourly_update", applied)
        self.db_manager.log_system_event("INFO", "ADAPTER", "Scheduler applied with Investing overview", applied)
    def get_market_state(self):
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM bot_status WHERE id = 1")
            row = cursor.fetchone()
            conn.close()
            return dict(row) if row else None
        except: return None

    def generate_signal(self, side, confidence, state, rsi, trend, volatility, confluence: dict = None):
        try:
            # Calculate Lot and Targets
            lot = self.risk_manager.get_dynamic_lot_size(
                state['balance'], 
                momentum_score=confidence, 
                free_margin=state.get('free_margin', 0),
                margin_level=state.get('margin_level', 1000)
            )
            
            # Simple Targets
            target_profit = round(state['balance'] * 0.01, 2)
            stop_loss = round(state['balance'] * 0.02, 2)
            
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Check if there's already a pending signal for this side
            cursor.execute("SELECT id FROM pending_signals WHERE side = ? AND status = 'pending'", (side,))
            if cursor.fetchone():
                conn.close()
                return

            cursor.execute("""
                INSERT INTO pending_signals (symbol, side, confidence, volume, target_profit, stop_loss, status, executor_id, rsi, trend, volatility)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
            """, (self.symbol, side, confidence, lot, target_profit, stop_loss, json.dumps(confluence or {}), rsi, trend, volatility))
            
            print(f"[BRAIN] SIGNAL GENERATED: {side.upper()} | Conf: {confidence:.1f}% | Lot: {lot} | RSI: {rsi:.1f}")
            
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[BRAIN-SIGNAL-ERROR] {e}")

    def _normalize_to_pair(self, sym: str) -> str:
        s = sym.upper()
        if len(s) == 6 and "/" not in s:
            return s[:3] + "/" + s[3:]
        return s.replace("_", "/")

    def _fetch_investing_overview(self) -> dict:
        try:
            # Simple cache for 5 minutes
            now = time.time()
            if (now - self._investing_cache.get("ts", 0)) < 300:
                return self._investing_cache.get("data", {})
            url = "https://id.investing.com/currencies"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            data = {}
            # Regex parse rows like "EUR/USD1,1853...Prb.%..."
            pairs = ["EUR/USD","GBP/USD","USD/JPY","USD/CHF","AUD/USD","EUR/GBP","USD/CAD","GBP/JPY","USD/IDR","EUR/IDR"]
            for p in pairs:
                # Daily change percentage pattern near pair name
                # This is a simplified heuristic and may need adjustments per site changes
                pat = re.compile(re.escape(p) + r".*?([-+]?\d+,\d+)\%.*?1 Minggu.*?([-+]?\d+,\d+)\%.*?YTD.*?([-+]?\d+,\d+)\%", re.DOTALL)
                m = pat.search(html)
                daily = weekly = ytd = 0.0
                if m:
                    try:
                        daily = float(m.group(1).replace(".","").replace(",","."))
                        weekly = float(m.group(2).replace(".","").replace(",","."))
                        ytd = float(m.group(3).replace(".","").replace(",","."))
                    except: pass
                data[p] = {"daily_pct": daily, "weekly_pct": weekly, "ytd_pct": ytd}
            self._investing_cache = {"ts": now, "data": data}
            return data
        except Exception as e:
            try:
                self.db_manager.log_system_event("ERROR", "ADAPTER", f"Failed to fetch Investing overview: {e}", {})
            except: pass
            return self._investing_cache.get("data", {})

    def _fetch_cot_sentiment(self, sym: str) -> dict:
        try:
            now = time.time()
            if (now - self._cot_cache.get("ts", 0)) < 3600:
                data = self._cot_cache.get("data", {})
                val = data.get(sym)
                if val: return val
            url = os.getenv("COT_SOURCE_URL", "")
            if not url:
                return {}
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                txt = resp.read().decode("utf-8", errors="ignore")
            mapping = {"XAUUSD": "Gold", "XAGUSD": "Silver", "XPTUSD": "Platinum"}
            key = mapping.get(sym, "")
            pat = re.compile(rf"{key}.*?Noncommercial.*?Net\s*Positions.*?([-+]?\d+).*?Commercial.*?Net\s*Positions.*?([-+]?\d+)", re.DOTALL|re.IGNORECASE)
            m = pat.search(txt)
            net_nc = net_c = 0.0
            if m:
                try:
                    net_nc = float(m.group(1))
                    net_c = float(m.group(2))
                except: pass
            score = 0.0
            try:
                score = max(-1.0, min(1.0, (net_nc / 100000.0)))
            except: score = 0.0
            val = {"net_noncommercial": net_nc, "net_commercial": net_c, "score": score}
            self._cot_cache = {"ts": now, "data": {**self._cot_cache.get("data", {}), sym: val}}
            return val
        except:
            return {}

    def _fetch_industry_inventory(self, sym: str) -> dict:
        try:
            now = time.time()
            if (now - self._inv_cache.get("ts", 0)) < 3600:
                data = self._inv_cache.get("data", {})
                val = data.get(sym)
                if val: return val
            url = os.getenv("INVENTORY_SOURCE_URL", "")
            if not url:
                return {}
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                txt = resp.read().decode("utf-8", errors="ignore")
            mapping = {"XAUUSD": "Gold", "XAGUSD": "Silver", "XPTUSD": "Platinum"}
            key = mapping.get(sym, "")
            inv = 0.0
            dem = 0.0
            m_inv = re.search(rf"{key}.*?Inventory.*?([-+]?\d+(?:\.\d+)?)", txt, re.DOTALL|re.IGNORECASE)
            m_dem = re.search(rf"{key}.*?Demand.*?Index.*?([-+]?\d+(?:\.\d+)?)", txt, re.DOTALL|re.IGNORECASE)
            if m_inv:
                try: inv = float(m_inv.group(1))
                except: pass
            if m_dem:
                try: dem = float(m_dem.group(1))
                except: pass
            score = 0.0
            try:
                score = max(-1.0, min(1.0, (dem - inv) / 100.0))
            except: score = 0.0
            sentiment = "Neutral"
            try:
                sentiment = "Bullish" if score > 0.2 else ("Bearish" if score < -0.2 else "Neutral")
            except: pass
            val = {"inventory_level": inv, "demand_index": dem, "sentiment": sentiment, "score": score}
            self._inv_cache = {"ts": now, "data": {**self._inv_cache.get("data", {}), sym: val}}
            return val
        except:
            return {}

    def _fetch_investing_symbol_detail(self, sym: str) -> dict:
        try:
            slug = sym.lower()
            if slug == "xauusd":
                url = "https://id.investing.com/currencies/xau-usd"
            elif slug == "xagusd":
                url = "https://id.investing.com/currencies/xag-usd"
            elif slug == "xptusd":
                url = "https://id.investing.com/currencies/xpt-usd"
            else:
                return {}
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            last = 0.0
            m_last = re.search(r"(Spot Gold|Spot Silver|Spot Platinum).*?(\d{1,3}(?:\.\d{3})*,\d+)", html, re.DOTALL|re.IGNORECASE)
            if m_last:
                try: last = float(m_last.group(2).replace(".","").replace(",","."))
                except: last = 0.0
            dr_low = dr_high = 0.0
            m_range = re.search(r"Range Harian.*?(\d{1,3}(?:\.\d{3})*,\d+)\s*-\s*(\d{1,3}(?:\.\d{3})*,\d+)", html, re.DOTALL|re.IGNORECASE)
            if m_range:
                try:
                    dr_low = float(m_range.group(1).replace(".","").replace(",","."))
                    dr_high = float(m_range.group(2).replace(".","").replace(",","."))
                except: pass
            sentiment = ""
            m_sent = re.search(r"Sentimen\s*Pasar.*?(Bullish|Bearish|Netral)", html, re.DOTALL|re.IGNORECASE)
            if m_sent:
                sentiment = m_sent.group(1).capitalize()
            return {"last": last, "daily_low": dr_low, "daily_high": dr_high, "sentiment": sentiment}
        except Exception as e:
            try:
                self.db_manager.log_system_event("ERROR", "ADAPTER", f"Failed detail fetch {sym}: {e}", {})
            except: pass
            return {}

if __name__ == "__main__":
    brain = BrainService()
    brain.run()
