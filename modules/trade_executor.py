
import time
from typing import Optional
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from .mt5_connector import MT5WebConnector
from .market_reader import MarketReader
import os

class TradeExecutor:
    def __init__(self, connector: MT5WebConnector, market_reader: MarketReader):
        self.connector = connector
        self.market_reader = market_reader
        self.driver = connector.driver
        self.wait = connector.wait

    def open_new_order(self):
        """Attempts to open the 'New Order' dialog using multiple strategies."""
        print("[DEBUG] Attempting to open New Order dialog...")
        
        if self._is_order_dialog_open():
            print("[DEBUG] New Order dialog already open.")
            return

        # Strategy 1: Toolbar 'New Order' button
        toolbar_xpaths = [
            "//button[contains(@title,'New Order')]",
            "//button[.//span[contains(normalize-space(.),'New Order')]]",
            "//button[contains(normalize-space(.),'New Order')]",
            "//*[contains(@class,'toolbar')]//*[contains(text(),'New Order')]",
            "//div[contains(@class,'button') and contains(.,'New Order')]"
        ]
        if self.connector.click_any(toolbar_xpaths, timeout=3):
            if self._wait_for_order_dialog(timeout=5): return

        # Strategy 2: 'Create New Order' button in the middle
        create_new_order_xpaths = [
            "//button[contains(normalize-space(.),'Create New Order')]",
            "//div[contains(normalize-space(.),'Create New Order')]//button",
            "//*[contains(text(),'Create New Order')]",
            "//div[contains(@class,'empty')]//button"
        ]
        if self.connector.click_any(create_new_order_xpaths, timeout=3):
            if self._wait_for_order_dialog(timeout=5): return

        # Strategy 3: Keyboard shortcut (F9)
        try:
            ActionChains(self.driver).send_keys(Keys.F9).perform()
            if self._wait_for_order_dialog(timeout=5): return
        except: pass

        # Strategy 4: JS Force Click
        if self.connector.js_click_by_text("New Order") or self.connector.js_click_by_text("Create New Order"):
            if self._wait_for_order_dialog(timeout=5): return

    def _is_order_dialog_open(self) -> bool:
        """Checks if the order dialog is currently visible."""
        try:
            dialog_indicators = [
                "//*[contains(normalize-space(.),'Buy by Market')]",
                "//*[contains(normalize-space(.),'Sell by Market')]",
                "//*[contains(normalize-space(.),'Market Execution')]",
                "//div[contains(@class,'window')]//input[@type='number']",
                "//div[contains(@class,'dialog')]//*[contains(text(),'Order')]"
            ]
            for xp in dialog_indicators:
                try:
                    el = self.driver.find_elements(By.XPATH, xp)
                    if el and any(e.is_displayed() for e in el):
                        return True
                except: continue
            return False
        except: return False

    def _wait_for_order_dialog(self, timeout=5) -> bool:
        start = time.time()
        while time.time() - start < timeout:
            if self._is_order_dialog_open(): return True
            time.sleep(0.5)
        return False

    def execute_trade(self, symbol: str, side: str, volume: float) -> bool:
        """Main entry point for executing a trade (compatible with bot_ui_service)."""
        side = side.lower()
        if side in ['buy', 'sell']:
            return self.place_market_order(symbol, side, volume)
        elif side == 'entry':
            # Default 'entry' to BUY or you can logic it based on market reader
            return self.place_market_order(symbol, 'buy', volume)
        elif side == 'close':
            return self.close_all_positions()
        elif side == 'multiple':
            print("[TRADE] 'MULTIPLE' signal detected. Ignoring ambiguous signal.")
            return False
        else:
            print(f"[ERROR] Unknown side: {side}")
            return False

    def place_market_order(self, symbol: str, side: str, volume: float):
        """Places a market order and VERIFIES if it actually opened."""
        print(f"[TRADE] Attempting to {side.upper()} {volume} lot...")
        
        # 1. Get initial position count and margin
        snapshot_init = self.market_reader.get_market_snapshot(symbol)
        initial_count = snapshot_init['positions']
        initial_free_margin = snapshot_init['free_margin']
        
        try:
            broker_max = int(os.getenv("MT_BROKER_MAX_POSITIONS", "100") or "100")
            if initial_count >= broker_max:
                print(f"[LIMIT] Positions at limit ({initial_count}/{broker_max}). Implementing SMART cleanup...")
                
                # SMART POSITION CLEANUP STRATEGY
                cleanup_success = False
                max_cleanup_attempts = 3
                
                for attempt in range(max_cleanup_attempts):
                    print(f"[LIMIT] Cleanup attempt {attempt + 1}/{max_cleanup_attempts}")
                    
                    # Strategy 1: Close losing positions first
                    if attempt == 0:
                        print("[LIMIT] Attempting to close worst performing position...")
                        self.close_worst_position()
                    
                    # Strategy 2: Close oldest position
                    elif attempt == 1:
                        print("[LIMIT] Attempting to close oldest position...")
                        self.close_oldest_position()
                    
                    # Strategy 3: Close smallest position
                    else:
                        print("[LIMIT] Attempting to close smallest position...")
                        self.close_smallest_position()
                    
                    # Wait progressively longer for position update
                    wait_time = 3.0 + (attempt * 2.0)  # 3s, 5s, 7s
                    print(f"[LIMIT] Waiting {wait_time}s for position update...")
                    time.sleep(wait_time)
                    
                    # Double-check position count
                    snap_check = self.market_reader.get_market_snapshot(symbol)
                    new_count = snap_check['positions']
                    
                    if new_count < initial_count:
                        print(f"[LIMIT] SUCCESS: Positions reduced from {initial_count} to {new_count}")
                        cleanup_success = True
                        break
                    else:
                        print(f"[LIMIT] Position count unchanged: {new_count}")
                
                if not cleanup_success:
                    print(f"[LIMIT] FAILED: Unable to free position space after {max_cleanup_attempts} attempts")
                    print(f"[LIMIT] EMERGENCY: Halting new position attempts for 10 minutes to prevent loop")
                    
                    # Log the critical error
                    try:
                        self.connector.db.log_system_event("CRITICAL", "POSITION_LIMIT_LOOP", 
                            f"Blocked {side.upper()} {volume} - unable to free positions after {max_cleanup_attempts} attempts")
                    except: 
                        pass
                    
                    # Return False to trigger circuit breaker in main loop
                    return False
                
                # Final check after cleanup
                snap_final = self.market_reader.get_market_snapshot(symbol)
                if snap_final['positions'] >= broker_max:
                    print(f"[LIMIT] Still at limit after cleanup ({snap_final['positions']}/{broker_max})")
                    return False
            # First, try to set the volume in the input field (One Click Trading)
            volume_script = f"""
                function setVolume(val) {{
                    var inputs = document.querySelectorAll('input[type="number"], .volume-input input, [class*="volume"] input');
                    for (var i = 0; i < inputs.length; i++) {{
                        var inp = inputs[i];
                        if (inp.offsetWidth > 0) {{
                            inp.focus();
                            inp.value = "";
                            inp.value = val;
                            
                            // Dispatch multiple events for different frameworks
                            ["input", "change", "blur"].forEach(ev => {{
                                inp.dispatchEvent(new Event(ev, {{ bubbles: true }}));
                            }});
                            return true;
                        }}
                    }}
                    return false;
                }}
                return setVolume("{volume}");
            """
            self.driver.execute_script(volume_script)
            time.sleep(1.0) 

            btn_selector = 'button.buy' if side.lower() == 'buy' else 'button.sell'
            click_script = f"""
                var btn = document.querySelector('{btn_selector}, .button-{side.lower()}, [class*="{side.lower()}"]');
                if (btn) {{
                    // Visual feedback and multiple events
                    btn.style.border = "2px solid yellow";
                    var events = ['mousedown', 'mouseup', 'click'];
                    events.forEach(ev => {{
                        btn.dispatchEvent(new MouseEvent(ev, {{ view: window, bubbles: true, cancelable: true }}));
                    }});
                    return true;
                }}
                return false;
            """
            success_click = self.driver.execute_script(click_script)
            
            if not success_click:
                print(f"[ERROR] Could not find {side.upper()} button in UI.")
                return False

            # 2. Wait and Verify
            print(f"[TRADE] Click sent. Verifying {side.upper()} (Max 15s)...")
            for i in range(15): 
                time.sleep(1)
                
                if self.connector.handle_one_click_disclaimer():
                    print("[TRADE] Disclaimer handled mid-trade. Retrying click...")
                    self.driver.execute_script(click_script)
                    continue

                ui_error = self.market_reader.get_ui_errors()
                if ui_error:
                    # ... (keep existing error handling logic)
                    error_category = "TRADE_ERROR"
                    if "money" in ui_error.lower() or "margin" in ui_error.lower():
                        error_category = "MARGIN_ERROR"
                        print(f"[FAILED] Margin Error: {ui_error}")
                    elif "closed" in ui_error.lower() or "off quotes" in ui_error.lower():
                        error_category = "MARKET_CLOSED"
                        print(f"[FAILED] Market Status: {ui_error}")
                    elif "invalid" in ui_error.lower() or "lot" in ui_error.lower():
                        error_category = "INVALID_ORDER"
                        print(f"[FAILED] Invalid Order Params: {ui_error}")
                    elif "positions limit" in ui_error.lower():
                        error_category = "POSITION_LIMIT"
                        print(f"[FAILED] Position Limit: {ui_error}. Retrying with backoff and freeing space.")
                        broker_max = int(os.getenv("MT_BROKER_MAX_POSITIONS", "100") or "100")
                        backoff = 0.5
                        freed = False
                        for _ in range(4):
                            self.close_one_position()
                            time.sleep(backoff)
                            snapx = self.market_reader.get_market_snapshot(symbol)
                            if int(snapx.get('positions') or 0) < broker_max:
                                freed = True
                                break
                            backoff = min(4.0, backoff * 2)
                        if freed:
                            self.driver.execute_script(click_script)
                            continue
                        try:
                            self.connector.db.log_system_event("ERROR", "POSITION_LIMIT", f"{side.upper()} {volume} failed: {ui_error}")
                        except: pass
                        return False
                    else:
                        print(f"[FAILED] UI Error Detected: {ui_error}")
                    
                    if hasattr(self.connector, 'db'):
                        self.connector.db.log_system_event("ERROR", error_category, f"{side.upper()} {volume} failed: {ui_error}")
                    return False

                # Advanced verification: Check position count OR margin change
                snapshot_now = self.market_reader.get_market_snapshot(symbol)
                current_count = snapshot_now['positions']
                current_free_margin = snapshot_now['free_margin']
                
                # If positions increased, it's a success
                if current_count > initial_count:
                    print(f"[SUCCESS] {side.upper()} verified by position count! ({current_count})")
                    return True
                
                # If free margin dropped significantly (at least $10 for XAUUSD), it likely opened
                if initial_free_margin - current_free_margin > 10.0:
                    print(f"[SUCCESS] {side.upper()} verified by margin drop! (-${initial_free_margin - current_free_margin:.2f})")
                    return True
            
            print(f"[FAILED] Order click sent but no confirmation after 15s. Check account history or logs.")
            return False

        except Exception as e:
            print(f"[ERROR] Exception during {side.upper()} execution: {e}")
            return False

    def close_one_position(self):
        """Closes exactly one position to free up margin."""
        print("[MANAGE] Margin low. Closing one position to free up space...")
        try:
            script = """
                var btns = document.querySelectorAll('button, div[role="button"], span');
                for (var i = 0; i < btns.length; i++) {
                    var el = btns[i];
                    var text = (el.innerText || el.textContent || "").trim().toLowerCase();
                    var title = (el.getAttribute('title') || "").toLowerCase();
                    var cls = (el.className || "").toLowerCase();
                    
                    if ((text === 'x' || title.includes('close') || cls.includes('close')) && 
                        el.offsetWidth > 0 && el.offsetHeight > 0) {
                        
                        var rect = el.getBoundingClientRect();
                        if (rect.top > window.innerHeight * 0.4) {
                            el.click();
                            return true;
                        }
                    }
                }
                return false;
            """
            success = self.driver.execute_script(script)
            if success:
                time.sleep(1.0)
                self.connector.handle_one_click_disclaimer()
                return True
            return False
        except Exception as e:
            print(f"[ERROR] Failed to close one position: {e}")
            return False

    def close_all_positions(self):
        """Closes all open positions by clicking all 'x' buttons."""
        print("[TRADE] Closing all positions...")
        try:
            script = """
                var btns = document.querySelectorAll('button, div[role="button"], span');
                var count = 0;
                for (var i = 0; i < btns.length; i++) {
                    var el = btns[i];
                    var text = (el.innerText || el.textContent || "").trim().toLowerCase();
                    var title = (el.getAttribute('title') || "").toLowerCase();
                    var cls = (el.className || "").toLowerCase();
                    
                    if ((text === 'x' || title.includes('close') || cls.includes('close')) && 
                        el.offsetWidth > 0 && el.offsetHeight > 0) {
                        
                        var rect = el.getBoundingClientRect();
                        if (rect.top > window.innerHeight * 0.4) {
                            el.click();
                            count++;
                        }
                    }
                }
                return count;
            """
            closed_count = self.driver.execute_script(script)
            if closed_count > 0:
                time.sleep(1.0)
                self.connector.handle_one_click_disclaimer()
                return True
            return False
        except Exception as e:
            print(f"[ERROR] Close all failed: {e}")
            return False

    def close_oldest_position(self):
        """Finds and closes the oldest position (first opened)."""
        print("[TRADE] Closing oldest position...")
        try:
            script = r"""
                var rows = document.querySelectorAll('tr, .trade-item, [class*="position-row"]');
                var oldest_idx = -1;
                var oldest_time = Date.now();
                
                for (var i = 0; i < rows.length; i++) {
                    var r = rows[i];
                    if (r.offsetHeight <= 0) continue;
                    var txt = (r.innerText || "").toLowerCase();
                    if (!(txt.includes('buy') || txt.includes('sell'))) continue;
                    
                    // Find time info (common patterns)
                    var timeMatch = txt.match(/(\d{1,2}:\d{2})|(\d{1,2}h\s*\d{1,2}m)|(\d{1,2}m\s*\d{1,2}s)/);
                    if (timeMatch) {
                        oldest_idx = i; // First position in list is usually oldest
                        break;
                    }
                }
                
                if (oldest_idx >= 0) {
                    var targetRow = rows[oldest_idx];
                    var closeBtn = targetRow.querySelector('button, [title*="Close"], .close-button, span');
                    if (closeBtn) {
                        closeBtn.click();
                        return 1;
                    }
                }
                return 0;
            """
            result = self.driver.execute_script(script)
            if result > 0:
                time.sleep(1.0)
                self.connector.handle_one_click_disclaimer()
                return True
            return False
        except Exception as e:
            print(f"[ERROR] Failed to close oldest position: {e}")
            return False

    def close_smallest_position(self):
        """Finds and closes the position with smallest volume/lot size."""
        print("[TRADE] Closing smallest position...")
        try:
            script = r"""
                var rows = document.querySelectorAll('tr, .trade-item, [class*="position-row"]');
                var smallest_idx = -1;
                var min_volume = 999999;
                
                for (var i = 0; i < rows.length; i++) {
                    var r = rows[i];
                    if (r.offsetHeight <= 0) continue;
                    var txt = (r.innerText || "").toLowerCase();
                    if (!(txt.includes('buy') || txt.includes('sell'))) continue;
                    
                    // Find volume/lot size (common patterns)
                    var volMatch = txt.match(/(\d+\.?\d*)\s*lot/);
                    if (volMatch) {
                        var volume = parseFloat(volMatch[1]);
                        if (volume < min_volume) {
                            min_volume = volume;
                            smallest_idx = i;
                        }
                    }
                }
                
                if (smallest_idx >= 0) {
                    var targetRow = rows[smallest_idx];
                    var closeBtn = targetRow.querySelector('button, [title*="Close"], .close-button, span');
                    if (closeBtn) {
                        closeBtn.click();
                        return 1;
                    }
                }
                return 0;
            """
            result = self.driver.execute_script(script)
            if result > 0:
                time.sleep(1.0)
                self.connector.handle_one_click_disclaimer()
                return True
            return False
        except Exception as e:
            print(f"[ERROR] Failed to close smallest position: {e}")
            return False

    def close_worst_position(self):
        """Finds and closes the position with the biggest loss to save margin."""
        print("[TRADE] Emergency: Closing worst position to free margin...")
        try:
            script = r"""
                var rows = document.querySelectorAll('tr, .trade-item, [class*="position-row"]');
                var worst_idx = -1;
                var max_loss = 0;
                
                for (var i = 0; i < rows.length; i++) {
                    if (r.offsetHeight > 0 && (r.innerText.toLowerCase().includes('buy') || r.innerText.toLowerCase().includes('sell'))) {
                        // Profit is usually the last or second to last column
                        var cells = r.querySelectorAll('td, div');
                        var last_cell = cells[cells.length - 1];
                        var profit_text = last_cell ? last_cell.innerText.replace(/[^\d.-]/g, '') : "0";
                        var profit = parseFloat(profit_text) || 0;
                        
                        if (profit < max_loss) {
                            max_loss = profit;
                            worst_idx = i;
                        }
                    }
                }
                
                if (worst_idx !== -1) {
                    var close_btn = rows[worst_idx].querySelector('button, [title*="Close"], .close-button, span:contains("x")');
                    if (!close_btn) {
                        // Fallback to finding 'x' in that row
                        var all_btns = rows[worst_idx].querySelectorAll('button, span, div');
                        for(var j=0; j<all_btns.length; j++) {
                            if(all_btns[j].innerText.trim().toLowerCase() === 'x') {
                                close_btn = all_btns[j]; break;
                            }
                        }
                    }
                    if (close_btn) {
                        close_btn.click();
                        return true;
                    }
                }
                return false;
            """
            return self.driver.execute_script(script)
        except Exception as e:
            print(f"[ERROR] Failed to close worst position: {e}")
            return False

    def manage_active_trades(self, snapshot):
        """Handles trailing stop and per-position profit protection using UI scanning."""
        try:
            balance = float(snapshot.get('balance', 0) or 0)
            current_price = float(snapshot.get('ask', 0) or snapshot.get('bid', 0) or 0)
            atr = float(snapshot.get('atr', 0) or 0)
            # ATR-aware thresholds
            atr_pct = (atr / current_price) if (current_price and atr) else 0.0
            # Base target scaled by volatility
            # Low vol (<0.03%): smaller target; High vol (>0.1%): larger target
            if atr_pct >= 0.001:      # >= 0.10%
                base_target_pct = 0.006
                trailing_giveback = 0.45
                micro_fraction = 0.60
            elif atr_pct >= 0.0005:   # >= 0.05%
                base_target_pct = 0.004
                trailing_giveback = 0.40
                micro_fraction = 0.50
            else:
                base_target_pct = 0.003
                trailing_giveback = 0.30
                # Scalp mode: in very low volatility, take smaller profits faster
                micro_fraction = 0.45
            base_target = max(0.5, round(balance * base_target_pct, 2))
            hard_stop_loss = round(balance * -0.02, 2)
            
            script = r"""
                (function(){
                    // Persistent store for per-ticket peak profits
                    if (!window.TRADE_PEAKS) window.TRADE_PEAKS = {};
                    
                    var actions = { closed: 0, inspected: 0, micro_closed: 0 };
                    var rows = document.querySelectorAll('tr, .trade-item, [class*="position-row"]');
                    for (var i = 0; i < rows.length; i++) {
                        var r = rows[i];
                        if (r.offsetHeight <= 0) continue;
                        
                        var txt = (r.innerText || "").toLowerCase();
                        if (!(txt.includes('buy') || txt.includes('sell'))) continue;
                        actions.inspected++;
                        
                        // Extract ticket id (7+ digits in row text)
                        var ticketMatch = txt.match(/\d{7,}/);
                        var ticket = ticketMatch ? ticketMatch[0] : ("row_"+i);
                        
                        // Extract profit: usually last cell
                        var cells = r.querySelectorAll('td, div');
                        var last_cell = cells[cells.length - 1];
                        var profitText = last_cell ? (last_cell.innerText || last_cell.textContent || "0") : "0";
                        profitText = profitText.replace(/[^\d\-.]/g, '');
                        var profit = parseFloat(profitText) || 0;
                        
                        // Track peak profit
                        var peak = window.TRADE_PEAKS[ticket] || profit;
                        if (profit > peak) peak = profit;
                        window.TRADE_PEAKS[ticket] = peak;
                        
                        // Determine thresholds from injected config
                        var baseTarget = window.TRAIL_CFG ? window.TRAIL_CFG.baseTarget : 1.0;
                        var giveback = window.TRAIL_CFG ? window.TRAIL_CFG.trailingGiveback : 0.35;
                        var hardSL = window.TRAIL_CFG ? window.TRAIL_CFG.hardSL : -1000;
                        
                        // Close logic:
                        var shouldClose = false;
                        // 1) Hard stop-loss per position
                        if (profit <= hardSL) {
                            shouldClose = true;
                        }
                        // 2) If profit passed target and then dropped by giveback%
                        var passedTarget = peak >= baseTarget;
                        var drop = (peak - profit);
                        var dropPct = peak > 0 ? (drop / peak) : 0;
                        if (passedTarget && dropPct >= giveback) {
                            shouldClose = true;
                        }
                        // 3) Micro scalping exit: If profit exceeds microFrac of target without drop (slow markets)
                        var microFrac = window.TRAIL_CFG ? window.TRAIL_CFG.microFrac : 0.60;
                        if (!shouldClose && profit >= (baseTarget * microFrac)) {
                            // Use micro close to realize small gains quickly
                            shouldClose = true;
                            actions.micro_closed++;
                        }
                        
                        if (shouldClose) {
                            // Try close button in row
                            var closeBtn = r.querySelector('button, [title*="Close"], .close-button, span');
                            var clicked = false;
                            if (closeBtn) { 
                                closeBtn.click(); 
                                clicked = true;
                            } else {
                                // Fallback: click any 'x' in visible area near bottom
                                var btns = r.querySelectorAll('button, span, div');
                                for (var j=0; j<btns.length; j++) {
                                    var t = (btns[j].innerText || btns[j].textContent || '').trim().toLowerCase();
                                    if (t === 'x') { btns[j].click(); clicked = true; break; }
                                }
                            }
                            if (clicked) actions.closed++;
                        }
                    }
                    return actions;
                })();
            """
            # Provide thresholds to page context
            self.driver.execute_script("window.TRAIL_CFG = { baseTarget: arguments[0], trailingGiveback: arguments[1], hardSL: arguments[2], microFrac: arguments[3] };", base_target, trailing_giveback, hard_stop_loss, micro_fraction)
            result = self.driver.execute_script(script)
            if result and result.get('closed', 0) > 0:
                time.sleep(1.0)
                self.connector.handle_one_click_disclaimer()
                print(f"[TRADE] Trailing Stop closed {result.get('closed', 0)} position(s).")
                return True
            return False
        except Exception as e:
            print(f"[ERROR] manage_active_trades failed: {e}")
            return False
