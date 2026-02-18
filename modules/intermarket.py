
import requests
import re
import time
from datetime import datetime

class IntermarketAnalyzer:
    def __init__(self):
        # We use a reliable public source for DXY (US Dollar Index)
        # Yahoo Finance is a good fallback for real-time-ish data
        self.url = "https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?interval=1m&range=1d"
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        self.last_dxy_price = 0
        self.dxy_history = []
        self.last_update = 0
        self.update_interval = 30 # Check DXY every 30 seconds
        
    def get_dxy_sentiment(self) -> str:
        """
        Analyzes DXY trend.
        Returns: "bullish" (Dollar Strengthening), "bearish" (Dollar Weakening), or "neutral"
        """
        now = time.time()
        if now - self.last_update > self.update_interval:
            self._update_dxy()
            self.last_update = now
            
        if len(self.dxy_history) < 2:
            return "neutral"
            
        # Simple trend analysis: Compare current price to average of last 5 minutes
        current = self.dxy_history[-1]
        previous_avg = sum(self.dxy_history[-6:-1]) / len(self.dxy_history[-6:-1])
        
        change_pct = (current - previous_avg) / previous_avg * 100
        
        if change_pct > 0.01: # 0.01% increase is significant for DXY in 1m
            return "bullish"
        elif change_pct < -0.01:
            return "bearish"
        
        return "neutral"

    def _update_dxy(self):
        """Fetches latest DXY price from Yahoo Finance API."""
        try:
            response = requests.get(self.url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                price = data['chart']['result'][0]['meta']['regularMarketPrice']
                
                if price:
                    self.dxy_history.append(price)
                    if len(self.dxy_history) > 60: # Keep 1 hour of data
                        self.dxy_history.pop(0)
                    self.last_dxy_price = price
                    # print(f"[INTERMARKET] DXY Price Updated: {price}")
            else:
                pass
        except Exception as e:
            # print(f"[INTERMARKET] Error fetching DXY: {e}")
            pass

if __name__ == "__main__":
    # Test
    ia = IntermarketAnalyzer()
    print(f"DXY Sentiment: {ia.get_dxy_sentiment()}")
    time.sleep(2)
    print(f"DXY Sentiment: {ia.get_dxy_sentiment()}")
