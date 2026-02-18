
from typing import List, Tuple

class IndicatorEngine:
    def calculate_ema(self, prices: List[float], period: int) -> float:
        """Calculates Exponential Moving Average (EMA)."""
        if len(prices) < period:
            return sum(prices) / len(prices) if prices else 0.0
        
        multiplier = 2 / (period + 1)
        ema = sum(prices[:period]) / period # Initial SMA
        
        for price in prices[period:]:
            ema = (price - ema) * multiplier + ema
            
        return ema

    def calculate_atr(self, high_low_close_history: List[Tuple[float, float, float]], period: int = 14) -> float:
        """
        Calculates Average True Range (ATR) for volatility.
        Requires history of (High, Low, Close).
        """
        if len(high_low_close_history) < 2:
            return 0.0
            
        tr_list = []
        for i in range(1, len(high_low_close_history)):
            high, low, _ = high_low_close_history[i]
            prev_close = high_low_close_history[i-1][2]
            
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            tr_list.append(tr)
            
        if not tr_list: return 0.0
        
        # Simple ATR (Average of TRs) for simplicity without pandas
        if len(tr_list) < period:
            return sum(tr_list) / len(tr_list)
        return sum(tr_list[-period:]) / period

    def calculate_rsi(self, prices: List[float], period: int = 14) -> float:
        """Calculates Relative Strength Index (RSI)."""
        if len(prices) < period + 1:
            return 50.0
        
        gains = []
        losses = []
        for i in range(1, len(prices)):
            diff = prices[i] - prices[i-1]
            if diff > 0:
                gains.append(diff)
                losses.append(0)
            else:
                gains.append(0)
                losses.append(abs(diff))
        
        if len(gains) < period:
            return 50.0
            
        avg_gain = sum(gains[-period:]) / period
        avg_loss = sum(losses[-period:]) / period
        
        if avg_loss == 0:
            return 100.0
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        return rsi

    def calculate_volatility(self, price_history: List[float]) -> float:
        """Calculates market volatility based on price history (Standard Deviation)."""
        if len(price_history) < 20:
            return 1.0 # Default
        
        mean = sum(price_history[-20:]) / 20
        variance = sum((x - mean) ** 2 for x in price_history[-20:]) / 20
        return variance ** 0.5

    def calculate_macd(self, prices: List[float], fast: int = 12, slow: int = 26, signal: int = 9) -> Tuple[float, float, float]:
        if len(prices) < slow + signal:
            return (0.0, 0.0, 0.0)
        def ema(series: List[float], period: int) -> float:
            if len(series) < period:
                return sum(series) / len(series) if series else 0.0
            m = 2 / (period + 1)
            e = sum(series[:period]) / period
            for p in series[period:]:
                e = (p - e) * m + e
            return e
        macd_line = ema(prices, fast) - ema(prices, slow)
        signal_line = ema(prices[-(slow+signal):], signal)  # focus recent
        hist = macd_line - signal_line
        return (macd_line, signal_line, hist)

    def calculate_bbands(self, prices: List[float], period: int = 20, dev: float = 2.0) -> Tuple[float, float, float]:
        if len(prices) < period:
            avg = sum(prices) / len(prices) if prices else 0.0
            return (avg, avg, avg)
        window = prices[-period:]
        mid = sum(window) / period
        var = sum((x - mid) ** 2 for x in window) / period
        sd = var ** 0.5
        upper = mid + dev * sd
        lower = mid - dev * sd
        return (upper, mid, lower)

    def detect_market_regime(self, prices: List[float], atr: float) -> str:
        """
        Classifies market into: TRENDING_UP, TRENDING_DOWN, SIDEWAYS, HIGH_VOLATILITY.
        Uses EMA Crossover Strategy (Golden Cross / Death Cross).
        """
        if len(prices) < 50: return "neutral"
        
        # Volatility Check (Circuit Breaker Logic)
        avg_price = sum(prices[-10:]) / 10
        if avg_price > 0 and (atr / avg_price) * 100 > 0.3: # Higher threshold (0.3%) for "High Volatility"
            return "high_volatility"
            
        ema20 = self.calculate_ema(prices, 20)
        ema50 = self.calculate_ema(prices, 50)
        current_price = prices[-1]
        
        # Trend Check - EMA Crossover Logic
        # Golden Cross: EMA20 crosses ABOVE EMA50
        if ema20 > ema50:
            # Strong Uptrend: Price is also above EMA20
            if current_price > ema20:
                return "trending_up"
            # Weak Uptrend / Pullback: Price below EMA20 but EMA20 still > EMA50
            else:
                return "neutral" # Wait for confirmation
                
        # Death Cross: EMA20 crosses BELOW EMA50
        elif ema20 < ema50:
            # Strong Downtrend: Price is also below EMA20
            if current_price < ema20:
                return "trending_down"
            # Weak Downtrend / Correction: Price above EMA20 but EMA20 still < EMA50
            else:
                return "neutral" # Wait for confirmation
            
        return "sideways"

    def detect_sudden_volatility_spike(self, price_history: List[float], current_price: float) -> bool:
        """
        Circuit Breaker: Detects sudden price spikes (Flash Crash / News).
        Returns True if trading should be suspended.
        """
        if len(price_history) < 5: return False
        
        # Calculate percentage change in last 5 ticks (approx 5-10 seconds)
        last_price = price_history[-5]
        change_pct = abs((current_price - last_price) / last_price) * 100
        
        # Increase threshold for XAUUSD which is naturally volatile
        # 0.5% was too sensitive. Increased to 2.0% for safer 'news only' detection.
        if change_pct > 2.0:
            return True
            
        return False

    def detect_market_structure(self, prices: List[float], lookback: int = 5):
        n = len(prices)
        if n < max(lookback * 3, 15):
            return {
                "bias": "neutral",
                "bos_up": False,
                "bos_down": False,
                "choc_up": False,
                "choc_down": False,
                "equal_high": False,
                "equal_low": False
            }
        def swings(arr, lb):
            highs = []
            lows = []
            for i in range(lb, len(arr) - lb):
                window = arr[i - lb:i + lb + 1]
                if arr[i] == max(window):
                    highs.append((i, arr[i]))
                if arr[i] == min(window):
                    lows.append((i, arr[i]))
            return highs, lows
        highs, lows = swings(prices, lookback)
        if len(highs) < 2 or len(lows) < 2:
            return {
                "bias": "neutral",
                "bos_up": False,
                "bos_down": False,
                "choc_up": False,
                "choc_down": False,
                "equal_high": False,
                "equal_low": False
            }
        last_high, prev_high = highs[-1], highs[-2]
        last_low, prev_low = lows[-1], lows[-2]
        is_hh = last_high[1] > prev_high[1]
        is_hl = last_low[1] > prev_low[1]
        is_lh = last_high[1] < prev_high[1]
        is_ll = last_low[1] < prev_low[1]
        bos_up = is_hh and is_hl
        bos_down = is_lh and is_ll
        choc_up = is_hh and is_ll
        choc_down = is_lh and is_hl
        tolerance = max(0.01, abs(prices[-1]) * 0.0002)
        equal_high = abs(last_high[1] - prev_high[1]) <= tolerance
        equal_low = abs(last_low[1] - prev_low[1]) <= tolerance
        bias = "buy" if bos_up else ("sell" if bos_down else "neutral")
        return {
            "bias": bias,
            "bos_up": bos_up,
            "bos_down": bos_down,
            "choc_up": choc_up,
            "choc_down": choc_down,
            "equal_high": equal_high,
            "equal_low": equal_low
        }

    def downsample_prices(self, prices: List[float], factor: int) -> List[float]:
        if factor <= 1 or len(prices) < factor:
            return prices[:]
        return [prices[i] for i in range(factor - 1, len(prices), factor)]

    def detect_mtf_bias(self, prices: List[float]) -> dict:
        m5 = self.downsample_prices(prices, 5)
        m15 = self.downsample_prices(prices, 15)
        s_m5 = self.detect_market_structure(m5)
        s_m15 = self.detect_market_structure(m15)
        return {
            "m5_bias": s_m5.get("bias"),
            "m15_bias": s_m15.get("bias"),
            "m5_bos_up": s_m5.get("bos_up"),
            "m5_bos_down": s_m5.get("bos_down"),
            "m15_bos_up": s_m15.get("bos_up"),
            "m15_bos_down": s_m15.get("bos_down")
        }

    def detect_imbalance(self, prices: List[float], window: int = 20) -> dict:
        if len(prices) < window + 2:
            return {"imbalance_up": False, "imbalance_down": False}
        diffs = [prices[i] - prices[i - 1] for i in range(1, len(prices))]
        avg_move = sum(abs(x) for x in diffs[-window:]) / window
        last_move = diffs[-1]
        if abs(last_move) > avg_move * 2.0:
            return {"imbalance_up": last_move > 0, "imbalance_down": last_move < 0}
        return {"imbalance_up": False, "imbalance_down": False}

    def detect_fvg(self, hlc: List[Tuple[float, float, float]], min_gap_ratio: float = 0.0002):
        """
        Detects Fair Value Gap (FVG) using 3-candle logic:
        Bullish FVG: High(n-1) < Low(n+1)
        Bearish FVG: Low(n-1) > High(n+1)
        Returns last FVG direction and gap size if present.
        """
        if len(hlc) < 3:
            return {"fvg_up": False, "fvg_down": False, "gap": 0.0}
        h1, l1, _ = hlc[-3]
        h2, l2, _ = hlc[-2]
        h3, l3, _ = hlc[-1]
        price_ref = hlc[-1][2]
        gap_up = max(0.0, (l3 - h1))
        gap_down = max(0.0, (l1 - h3))
        threshold = max(0.01, abs(price_ref) * min_gap_ratio)
        if gap_up >= threshold:
            return {"fvg_up": True, "fvg_down": False, "gap": gap_up}
        if gap_down >= threshold:
            return {"fvg_up": False, "fvg_down": True, "gap": gap_down}
        return {"fvg_up": False, "fvg_down": False, "gap": 0.0}

    def detect_premium_discount(self, hlc: List[Tuple[float, float, float]], lookback: int = 10):
        """
        Determines whether current close trades in premium (> midpoint of range) or discount (< midpoint).
        """
        if len(hlc) < lookback:
            return {"premium": False, "discount": False, "mid": 0.0}
        highs = [h for (h, _, _) in hlc[-lookback:]]
        lows = [l for (_, l, _) in hlc[-lookback:]]
        close = hlc[-1][2]
        rng_high = max(highs)
        rng_low = min(lows)
        mid = (rng_high + rng_low) / 2.0
        premium = close > mid
        discount = close < mid
        return {"premium": premium, "discount": discount, "mid": mid}

    def detect_supply_demand_zones(self, hlc: List[Tuple[float, float, float]], lookback: int = 20):
        """
        Simple S&D zones based on recent pivots:
        Demand: recent pivot low zone
        Supply: recent pivot high zone
        Zone width scaled by ATR proxy (avg range).
        """
        n = len(hlc)
        if n < lookback + 2:
            return {"in_demand": False, "in_supply": False}
        highs = [h for (h, _, _) in hlc[-lookback:]]
        lows = [l for (_, l, _) in hlc[-lookback:]]
        closes = [c for (_, _, c) in hlc[-lookback:]]
        avg_range = sum(h - l for (h, l, _) in hlc[-lookback:]) / lookback
        width = max(avg_range * 0.25, 0.05)
        pivot_high = highs[-2]
        pivot_low = lows[-2]
        supply_top = pivot_high
        supply_bottom = pivot_high - width
        demand_top = pivot_low + width
        demand_bottom = pivot_low
        close = closes[-1]
        in_supply = close <= supply_top and close >= supply_bottom
        in_demand = close >= demand_bottom and close <= demand_top
        return {
            "supply_top": supply_top, "supply_bottom": supply_bottom,
            "demand_top": demand_top, "demand_bottom": demand_bottom,
            "in_supply": in_supply, "in_demand": in_demand
        }
