
import time
from typing import Dict
from selenium.webdriver.common.by import By
from .mt5_connector import MT5WebConnector

class MarketReader:
    def __init__(self, connector: MT5WebConnector):
        self.connector = connector
        self.driver = connector.driver
    
    def get_latest_candle_hlc(self):
        try:
            script = r"""
                function parseHLC(text){
                    var hm = text.match(/H\s([\d.,]+)/i);
                    var lm = text.match(/L\s([\d.,]+)/i);
                    var cm = text.match(/C\s([\d.,]+)/i);
                    var res = {h:0,l:0,c:0};
                    if (hm) res.h = parseFloat(hm[1].replace(/,/g,'')) || 0;
                    if (lm) res.l = parseFloat(lm[1].replace(/,/g,'')) || 0;
                    if (cm) res.c = parseFloat(cm[1].replace(/,/g,'')) || 0;
                    if (res.h>0 && res.l>0 && res.c>0) return res;
                    return null;
                }
                var nodes = document.querySelectorAll('*');
                for (var i=0;i<nodes.length;i++){
                    var el = nodes[i];
                    if (el.offsetWidth<=0 || el.offsetHeight<=0) continue;
                    var t = (el.innerText || el.textContent || '').trim();
                    if (t.length>0 && t.length<160){
                        var detected = parseHLC(t);
                        if (detected) return detected;
                    }
                }
                var chart = document.querySelector('canvas, .chart, [class*=\"chart\"]');
                if (chart){
                    var rect = chart.getBoundingClientRect();
                    var x = rect.left + rect.width * 0.7;
                    var y = rect.top + rect.height * 0.5;
                    var ev = new MouseEvent('mousemove',{clientX:x,clientY:y,view:window,bubbles:true});
                    chart.dispatchEvent(ev);
                    var tips = document.querySelectorAll('[class*=\"tooltip\"], [class*=\"hint\"], [class*=\"overlay\"], [class*=\"info\"]');
                    for (var j=0;j<tips.length;j++){
                        var t = (tips[j].innerText || tips[j].textContent || '').trim();
                        var parsed = parseHLC(t);
                        if (parsed) return parsed;
                    }
                }
                return {h:0,l:0,c:0};
            """
            return self.driver.execute_script(script)
        except:
            return {"h":0,"l":0,"c":0}

    def ensure_timeframe(self, tf: str = "M1") -> bool:
        try:
            script = r"""
                var target = arguments[0].toLowerCase();
                var buttons = document.querySelectorAll('button, div[role=\"button\"], span');
                var active = false;
                for (var i=0;i<buttons.length;i++){
                    var b = buttons[i];
                    var t = (b.innerText || b.textContent || '').trim().toLowerCase();
                    var cls = (b.className || '').toLowerCase();
                    if (t === target){
                        if (cls.includes('active') || cls.includes('selected')) active = true;
                    }
                }
                if (active) return 'OK';
                for (var i=0;i<buttons.length;i++){
                    var b = buttons[i];
                    var t = (b.innerText || b.textContent || '').trim().toLowerCase();
                    if (t === target && b.offsetWidth>0 && b.offsetHeight>0){
                        b.click();
                        return 'CLICK';
                    }
                }
                return 'MISS';
            """
            res = self.driver.execute_script(script, tf)
            return res in ['OK','CLICK']
        except:
            return False

    def get_ui_errors(self) -> str:
        """Checks for error messages in the UI like 'Not enough money'."""
        try:
            script = """
                var errors = [];
                var dialogs = document.querySelectorAll('.dialog, [class*="modal"], [class*="window"]');
                dialogs.forEach(function(d) {
                    if (d.offsetWidth > 0 && d.offsetHeight > 0) {
                        errors.push(d.innerText || d.textContent);
                    }
                });
                // Also look for specific error toast/notification text
                var notifications = document.querySelectorAll('[class*="notification"], [class*="error"]');
                notifications.forEach(function(n) {
                    if (n.offsetWidth > 0 && n.offsetHeight > 0) {
                        var t = (n.innerText || n.textContent).trim();
                        if (t.length > 0 && t.length < 100) errors.push(t);
                    }
                });
                return errors.join(" | ");
            """
            return self.driver.execute_script(script)
        except:
            return ""

    def get_market_snapshot(self, symbol: str) -> Dict[str, float]:
        """
        Captures real-time market data including Price, Spread, Account Info, 
        and Position status in ONE atomic operation for synchronization.
        """
        # Ensure we are on the right page
        if "terminal" not in self.driver.current_url.lower() and "webtrader" not in self.driver.current_url.lower():
            print("[WARNING] Not on trading terminal page. Snapshot might fail.")

        script = r"""
            function extractValue(text, keyword) {
                if (!text) return 0;
                if (keyword) {
                    var regex = new RegExp(keyword + '[:\\s]+([\\d\\s,.-]+)', 'i');
                    var m = text.match(regex);
                    if (m) {
                        return parseFloat(m[1].replace(/[\s,]/g, '')) || 0;
                    }
                    return 0; // Return 0 if keyword specified but not found
                }
                var match = text.match(/[\d,.]+/);
                return match ? parseFloat(match[0].replace(/,/g, '')) : 0;
            }

            var result = {
                bid: 0, ask: 0, balance: 0, equity: 0, profit: 0, 
                free_margin: 0, positions: 0, spread: 0, timestamp: new Date().toISOString()
            };

            var bodyText = document.body.innerText;

            // 1. Get Prices (from Buy/Sell buttons)
            var buyBtn = document.querySelector('button.buy, .button-buy, [class*="buy"]');
            var sellBtn = document.querySelector('button.sell, .button-sell, [class*="sell"]');
            if (buyBtn && sellBtn) {
                result.ask = extractValue(buyBtn.innerText);
                result.bid = extractValue(sellBtn.innerText);
            }

            // 2. Get Balance, Equity, Profit, Free Margin (Summary Bar)
            var summaryEl = document.querySelector('.summary-bar, [class*="summary"], [class*="balance-bar"], [class*="trading-panel"], [class*="status-bar"]');
            if (!summaryEl) {
                // Optimization: Use TreeWalker to find text node with 'Balance'
                var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
                var node;
                while (node = walker.nextNode()) {
                    var t = node.textContent;
                    if (t.includes('Balance') || t.includes('Saldo') || t.includes('Equity')) {
                        summaryEl = node.parentElement;
                        break;
                    }
                }
            }
            var summaryText = summaryEl ? (summaryEl.innerText + " " + bodyText) : bodyText;
            
            // Critical: If Balance is visible in the UI table, prioritize it
            var balanceCells = document.querySelectorAll('.trade-panel-cell, [class*="balance"], [class*="equity"]');
            balanceCells.forEach(function(cell) {
                if (cell.offsetWidth > 0) {
                    var t = cell.innerText || "";
                    if (t.includes('.') && (t.includes('Balance') || t.includes('Equity'))) {
                        summaryText += " " + t;
                    }
                }
            });

            // Comprehensive regex for values (Supports English & Indonesian)
            function findAmount(text, labelEn, labelId) {
                var labels = [labelEn, labelId];
                for (var i = 0; i < labels.length; i++) {
                    var r = new RegExp(labels[i] + '[:\\s]*[\\$€£]?[:\\s]*([+-]?[\\d\\s,]+\\.\\d{2})', 'i');
                    var match = text.match(r);
                    if (match) return parseFloat(match[1].replace(/[\s,]/g, '')) || 0;
                }
                
                var lines = text.split(/\n|\r|\t| {2,}/);
                for (var i = 0; i < lines.length; i++) {
                    for (var j = 0; j < labels.length; j++) {
                        if (lines[i].toLowerCase().includes(labels[j].toLowerCase())) {
                            var combined = lines[i] + (lines[i+1] || "");
                            var valMatch = combined.match(/([\d,]+\.\d{2})/);
                            if (valMatch) return parseFloat(valMatch[1].replace(/,/g, '')) || 0;
                        }
                    }
                }

                for (var i = 0; i < labels.length; i++) {
                    var r = new RegExp(labels[i] + '[:\\s]*[\\$€£]?[:\\s]*([+-]?[\d\s,]+)', 'i');
                    var match = text.match(r);
                    if (match) return parseFloat(match[1].replace(/[\s,]/g, '')) || 0;
                }
                return 0;
            }

            result.balance = findAmount(summaryText, 'Balance', 'Saldo');
            result.equity = findAmount(summaryText, 'Equity', 'Ekuitas');
            result.free_margin = findAmount(summaryText, 'Free margin', 'Margin bebas');
            
            // Extract Margin Level (%)
            var marginLevelRegex = /(Margin level|Tingkat margin)[:\s]+([\d\s,.]+)%/i;
            var marginMatch = summaryText.match(marginLevelRegex);
            if (marginMatch) {
                result.margin_level = parseFloat(marginMatch[2].replace(/[\s,]/g, '')) || 0;
            } else {
                // Calculation if not found: (Equity / Margin) * 100
                // Margin = Equity - Free Margin
                var usedMargin = result.equity - result.free_margin;
                if (usedMargin > 0) {
                    result.margin_level = (result.equity / usedMargin) * 100;
                } else {
                    result.margin_level = 1000; // No margin used
                }
            }
            
            // If Free Margin is 0 but Balance is > 0, and no positions exist, Free Margin should = Equity
            if (result.free_margin === 0 && result.equity > 0) {
                var hasPositions = false;
                var btns = document.querySelectorAll('button, div[role="button"], span');
                for (var i = 0; i < btns.length; i++) {
                    var t = (btns[i].innerText || btns[i].textContent || "").trim().toLowerCase();
                    if (t === 'x' && btns[i].offsetWidth > 0) { hasPositions = true; break; }
                }
                if (!hasPositions) result.free_margin = result.equity;
            }

            // Critical Fallback: if balance is still 0
            if (result.balance === 0 && summaryEl) {
                var numbers = summaryEl.innerText.match(/[\d,]+\.\d{2}/g);
                if (numbers && numbers.length >= 2) {
                    result.balance = parseFloat(numbers[0].replace(/,/g, '')) || 0;
                    result.equity = parseFloat(numbers[1].replace(/,/g, '')) || 0;
                    if (result.free_margin === 0) result.free_margin = result.equity;
                }
            }
            
            // Profit check
            var profitRegex = /(Profit|Keuntungan|Laba)[:\s]+([+-]?\(?[\d\s,]+\.\d{2}\)?)/i;
            var profitMatch = summaryText.match(profitRegex) || bodyText.match(profitRegex);
            
            if (profitMatch) {
                var raw = profitMatch[2].replace(/[\s,]/g, ''); // Fix index to 2
                if (raw.startsWith('(') && raw.endsWith(')')) {
                    raw = '-' + raw.substring(1, raw.length - 1);
                }
                result.profit = parseFloat(raw) || 0;
            }

            // Fallback for Profit
            if (result.profit === 0 && result.equity > 0 && result.balance > 0) {
                result.profit = Math.round((result.equity - result.balance) * 100) / 100;
            }

            // 3. Count Open Positions (More robust detection)
            var count = 0;
            
            // Try specific table selectors first
            var tradeTable = document.querySelector('.trade-panel-table, [class*="trade-list"], [class*="positions-table"], [class*="history-list"]');
            var rows = document.querySelectorAll('tr, .trade-item, [class*="position-row"], [class*="table-row"]');
            
            rows.forEach(function(r) {
                if (r.offsetHeight > 0) {
                    var t = r.innerText.toLowerCase();
                    // A trade row usually contains 'buy' or 'sell' AND a ticket number (long digits) AND a symbol like 'XAUUSD'
                    if ((t.includes('buy') || t.includes('sell')) && 
                        t.includes('xauusd') && 
                        /\d{7,}/.test(t)) {
                        count++;
                    }
                }
            });
            
            // Fallback: Check for 'x' buttons (close buttons) in the trade area
            if (count === 0) {
                var closeButtons = 0;
                var btns = document.querySelectorAll('button, div[role="button"], span');
                btns.forEach(function(b) {
                    var t = (b.innerText || b.textContent || "").trim().toLowerCase();
                    var title = (b.getAttribute('title') || "").toLowerCase();
                    if ((t === 'x' || title.includes('close')) && b.offsetWidth > 0 && b.offsetHeight > 0) {
                        // Ensure it's in the bottom part of the screen where trades usually are
                        var rect = b.getBoundingClientRect();
                        if (rect.top > window.innerHeight * 0.5) {
                            closeButtons++;
                        }
                    }
                });
                if (closeButtons > 0) count = closeButtons;
            }

            result.positions = count;

            // --- CRITICAL POSITION SYNC ---
            // If used margin is detected but positions count is 0, we have a detection failure.
            // We must force positions > 0 to prevent the bot from opening more and causing margin call.
            var usedMargin = result.equity - result.free_margin;
            if (result.positions === 0 && usedMargin > 5.0) {
                // If we have used margin but found no rows, assume at least 1 position exists
                result.positions = 1;
                // Also, if profit wasn't found, use the equity/balance difference
                if (result.profit === 0) {
                    result.profit = Math.round((result.equity - result.balance) * 100) / 100;
                }
            }

            // 4. Force Profit to 0 ONLY if both positions and used margin are 0
            if (result.positions === 0 && usedMargin < 1.0) {
                result.profit = 0;
            }
            
            return result;
        """
        try:
            snapshot = self.driver.execute_script(script)
            
            # Post-processing: Calculate spread if bid/ask are valid
            if snapshot['ask'] > 0 and snapshot['bid'] > 0:
                snapshot['spread'] = round((snapshot['ask'] - snapshot['bid']) * 100, 2)
            
            return snapshot
        except Exception as e:
            print(f"[ERROR] Snapshot failed: {e}")
            return {
                'bid': 0, 'ask': 0, 'balance': 0, 'equity': 0, 'profit': 0, 
                'free_margin': 0, 'positions': 0, 'spread': 0, 'timestamp': time.time()
            }

    def _get_current_price_from_dialog(self, type_str: str) -> float:
        """Reads the current price from the open order dialog with retries."""
        try:
            script = f"""
                var buttons = document.querySelectorAll('button');
                for (var i = 0; i < buttons.length; i++) {{
                    var btn = buttons[i];
                    if (btn.offsetWidth > 0 && btn.offsetHeight > 0) {{
                        var text = btn.innerText || btn.textContent;
                        if (text && text.includes('{type_str}')) {{
                            var clean = text.replace(/[^\\d.]/g, ''); 
                            if (clean.includes('.')) {{
                                var p = parseFloat(clean);
                                if (p > 0) return p;
                            }}
                        }}
                    }}
                }}
                return 0.0;
            """
            return float(self.driver.execute_script(script))
        except:
            return 0.0

    def get_balance(self) -> float:
        """Reads the current account balance using JS."""
        try:
            script = r"""
                var text = document.body.innerText;
                var m = text.match(/Balance[:\s]+([\d\s,]+\.\d{2})/i);
                if (m) {
                    var val = parseFloat(m[1].replace(/[\s,]/g, ''));
                    if (val > 0) return val;
                }
                return 0;
            """
            val = self.driver.execute_script(script)
            return float(val) if val else 0.0
        except: return 0.0

    def get_equity(self) -> float:
        """Reads the current account equity using JS."""
        try:
            script = r"""
                var text = document.body.innerText;
                var m = text.match(/Equity[:\s]+([\d\s,]+\.\d{2})/i);
                if (m) {
                    return parseFloat(m[1].replace(/[\s,]/g, ''));
                }
                return 0;
            """
            val = self.driver.execute_script(script)
            return float(val) if val else 0.0
        except: return 0.0

    def get_total_profit(self) -> float:
        """
        Reads the total floating profit of all open positions.
        """
        # Method 1: Direct JS extraction from the bottom summary bar
        try:
            script = r"""
                var result = 0;
                var bodyText = document.body.innerText;
                // Look for Profit: -1.23 or Profit: (1.23)
                var m = bodyText.match(/Profit[:\s]+([+-]?\(?[\d\s,]+\.\d{2}\)?)/i);
                if (m) {
                    var raw = m[1].replace(/[\s,]/g, '');
                    if (raw.startsWith('(') && raw.endsWith(')')) {
                        raw = '-' + raw.substring(1, raw.length - 1);
                    }
                    var val = parseFloat(raw);
                    if (!isNaN(val)) return val;
                }
                
                // Method 2: Fallback to all spans/divs that might contain profit
                var elements = document.querySelectorAll('span, div');
                for (var i = 0; i < elements.length; i++) {
                    var t = elements[i].innerText;
                    if (t.includes('Profit:') && t.length < 50) {
                        var val = parseFloat(t.replace(/[^0-9.-]/g, ''));
                        if (!isNaN(val)) return val;
                    }
                }
                return 0.0;
            """
            val = self.driver.execute_script(script)
            if val != 0: return float(val)
        except: pass

        # Method 3: Equity - Balance
        try:
            balance = self.get_balance()
            equity = self.get_equity()
            if balance > 0 and equity > 0:
                return round(equity - balance, 2)
        except: pass
        
        return 0.0

    def get_positions_count(self) -> int:
        """Returns the number of open positions."""
        try:
            script = r"""
                var count = 0;
                // MT5 Web Terminal specific: look for trade rows
                // Usually rows contain 'buy' or 'sell' and a symbol like 'XAUUSD'
                var rows = document.querySelectorAll('div[role="row"], .trade-item, tr');
                var foundByRow = 0;
                for (var i = 0; i < rows.length; i++) {
                    var t = rows[i].innerText || "";
                    if ((t.toLowerCase().includes('buy') || t.toLowerCase().includes('sell')) && 
                        (t.includes('XAUUSD') || t.match(/[A-Z]{6}/))) {
                        foundByRow++;
                    }
                }
                
                if (foundByRow > 0) return foundByRow;

                // Fallback to 'x' close buttons
                var btns = document.querySelectorAll('button, div[role="button"], span');
                for (var i = 0; i < btns.length; i++) {
                    var b = btns[i];
                    if (b.offsetWidth > 0 && b.offsetHeight > 0) {
                        var t = (b.innerText || b.textContent || '').trim().toLowerCase();
                        var cls = (b.className || '').toLowerCase();
                        var tit = (b.title || '').toLowerCase();
                        
                        if (t === 'x' || cls.includes('close') || tit.includes('close')) {
                            // Only count if it's in the bottom part (Trade/History area)
                            var rect = b.getBoundingClientRect();
                            if (rect.top > window.innerHeight * 0.5) {
                                count++;
                            }
                        }
                    }
                }
                return count;
            """
            return int(self.driver.execute_script(script) or 0)
        except: return 0
