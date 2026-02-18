import sqlite3
import time
import os
import sys
from datetime import datetime

# Database Path
DB_PATH = "bot_learning.db"

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

def get_connection():
    try:
        return sqlite3.connect(DB_PATH)
    except Exception as e:
        print(f"[ERROR] Could not connect to database: {e}")
        return None

def show_header():
    print("==================================================")
    print("       AI TRADING BOT - LIVE DASHBOARD            ")
    print("==================================================")
    print(f"Last Update: {datetime.now().strftime('%H:%M:%S')}")
    print("--------------------------------------------------")

def show_live_status(cursor):
    print("\n--- Live Bot Status (Synced) ---")
    cursor.execute("""
        SELECT balance, equity, floating_profit, open_positions, current_price, status_text, timestamp 
        FROM bot_status WHERE id = 1
    """)
    row = cursor.fetchone()
    if row:
        bal, eq, pnl, pos, price, status, ts = row
        pnl_color = "+" if pnl >= 0 else ""
        print(f"Status  : {status}")
        print(f"Balance : ${bal:,.2f}    Equity: ${eq:,.2f}")
        print(f"Profit  : {pnl_color}${pnl:,.2f}    Positions: {pos}")
        print(f"Price   : ${price:,.2f}    (Last Sync: {ts.split(' ')[1] if ' ' in ts else ts})")
    else:
        print("Bot is not running or not synced yet.")

def show_overall_stats(cursor):
    print("\n--- Account Performance ---")
    cursor.execute("""
        SELECT 
            COUNT(*) as total_trades,
            SUM(CASE WHEN profit > 0 THEN 1 ELSE 0 END) as wins,
            SUM(profit) as total_profit,
            AVG(profit) as avg_profit
        FROM trade_history
        WHERE result != 'ENTRY' 
          AND profit < 1000000 AND profit > -1000000 -- Filter out bug data
    """)
    row = cursor.fetchone()
    if row and row[0] > 0:
        total, wins, profit, avg = row
        win_rate = (wins / total) * 100
        
        # Sanity Check for Display
        display_profit = profit if profit is not None else 0.0
        
        print(f"💰 Total Profit : ${display_profit:.2f}")
        print(f"📊 Win Rate     : {win_rate:.1f}% ({wins}/{total})")
        print(f"📈 Avg Trade    : ${avg:.2f}")
    else:
        print("Waiting for trade data...")

def show_strategy_performance(cursor):
    print("\n--- Strategy Performance ---")
    cursor.execute("""
        SELECT strategy, win_rate, avg_profit, total_trades, status 
        FROM strategy_performance 
        ORDER BY win_rate DESC LIMIT 5
    """)
    rows = cursor.fetchall()
    if not rows:
        print("No strategy data yet.")
    else:
        print(f"{'Strategy':<25} | {'Win Rate':<8} | {'Avg PnL':<8} | {'Status':<8}")
        for r in rows:
            # Fix display for huge numbers (likely from demo account reset/init bug)
            avg_pnl = r[2]
            if abs(avg_pnl) > 10000: avg_pnl = 0.0 
            print(f"{r[0]:<25} | {r[1]:.1f}%    | ${avg_pnl:.2f}    | {r[4]}")

def show_top_patterns(cursor):
    print("\n--- Top Learned Patterns (AI Brain) ---")
    cursor.execute("""
        SELECT pattern_key, successful_trades, total_trades, avg_profit 
        FROM ml_insights 
        WHERE total_trades >= 2
        ORDER BY (successful_trades * 1.0 / total_trades) DESC LIMIT 3
    """)
    rows = cursor.fetchall()
    if not rows:
        print("AI is still learning patterns...")
    else:
        for r in rows:
            key = r[0].replace("trend:", "T:").replace("rsi:", "R:").replace("vol:", "V:").replace("side:", "S:")
            win_rate = (r[1] / r[2]) * 100
            print(f"🧠 {key[:40]}... -> {win_rate:.0f}% Win (${r[3]:.2f})")

def show_recent_trades(cursor):
    print("\n--- Recent Trades ---")
    cursor.execute("""
        SELECT timestamp, symbol, side, profit, result 
        FROM trade_history 
        ORDER BY id DESC LIMIT 5
    """)
    rows = cursor.fetchall()
    if not rows:
        print("No trades recorded yet.")
    else:
        print(f"{'Time':<10} | {'Sym':<6} | {'Side':<4} | {'PnL':<8} | {'Result'}")
        for r in rows:
            time_str = r[0].split(' ')[1] if ' ' in r[0] else r[0]
            print(f"{time_str:<10} | {r[1]:<6} | {r[2]:<4} | ${r[3]:<8.2f} | {r[4]}")

def main():
    while True:
        conn = get_connection()
        if conn:
            try:
                cursor = conn.cursor()
                clear_screen()
                show_header()
                show_live_status(cursor)
                show_overall_stats(cursor)
                show_strategy_performance(cursor)
                show_top_patterns(cursor)
                show_recent_trades(cursor)
            except Exception as e:
                print(f"Error querying data: {e}")
            finally:
                conn.close()
        
        print("\n[Ctrl+C to Exit]")
        try:
            time.sleep(5)
        except KeyboardInterrupt:
            print("Exiting dashboard...")
            sys.exit(0)

if __name__ == "__main__":
    main()