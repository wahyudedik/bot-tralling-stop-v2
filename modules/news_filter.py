
import requests
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
import pytz
import time

class NewsFilter:
    def __init__(self, tz_name='Asia/Jakarta'):
        self.tz = pytz.timezone(tz_name)
        self.news_url = "https://www.forexfactory.com/ffcal_week_this.xml"
        self.high_impact_events = []
        self.last_update = 0
        self.update_interval = 3600  # Update news every hour
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
    def _fetch_news(self):
        """Fetches news from ForexFactory RSS/XML feed."""
        try:
            now = time.time()
            if now - self.last_update < self.update_interval and self.high_impact_events:
                return

            # If it failed recently, don't keep hammering the server
            if now - self.last_update < 300: # 5 mins cooldown after failure
                return

            print("[NEWS] Updating economic calendar...")
            response = requests.get(self.news_url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                root = ET.fromstring(response.content)
                events = []
                for event in root.findall('event'):
                    impact_el = event.find('impact')
                    impact = impact_el.text if impact_el is not None else ""
                    
                    if impact == 'High':
                        title = event.find('title').text if event.find('title') is not None else "Unknown Event"
                        country = event.find('country').text if event.find('country') is not None else "ALL"
                        date_str = event.find('date').text
                        time_str = event.find('time').text
                        
                        try:
                            full_date_str = f"{date_str} {time_str}"
                            dt_naive = datetime.strptime(full_date_str, "%m-%d-%Y %I:%M%p")
                            est = pytz.timezone('US/Eastern')
                            dt_est = est.localize(dt_naive)
                            dt_utc = dt_est.astimezone(pytz.UTC)
                            
                            events.append({
                                'title': title,
                                'country': country,
                                'time_utc': dt_utc
                            })
                        except Exception as e:
                            pass
                
                self.high_impact_events = events
                self.last_update = now
                print(f"[NEWS] Found {len(events)} High Impact events for this week.")
            else:
                print(f"[NEWS] Failed to fetch news (Status: {response.status_code}). Using cached data.")
                self.last_update = now # Still update timestamp to trigger cooldown
        except Exception as e:
            print(f"[NEWS] Connection Error: {e}. Retrying in 5 minutes.")
            self.last_update = now # Update timestamp to trigger cooldown

    def is_danger_zone(self, buffer_minutes=30) -> tuple[bool, str]:
        """
        Checks if current time is within 30 minutes of a high impact news event.
        Returns (is_danger, news_title)
        """
        self._fetch_news()
        
        now_utc = datetime.now(pytz.UTC)
        
        for event in self.high_impact_events:
            event_time = event['time_utc']
            diff = (event_time - now_utc).total_seconds() / 60.0
            
            # Danger Zone: 30 mins before until 30 mins after
            if -buffer_minutes <= diff <= buffer_minutes:
                # If it's a USD event, it's definitely a danger for XAUUSD
                # If it's other major currencies, it's also risky
                if event['country'] in ['USD', 'ALL']:
                    return True, f"CRITICAL: {event['title']} ({event['country']})"
                
        return False, ""

if __name__ == "__main__":
    # Test
    nf = NewsFilter()
    is_danger, msg = nf.is_danger_zone()
    print(f"Danger: {is_danger}, Message: {msg}")
