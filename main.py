import os
import sys
import time
import traceback
from dotenv import load_dotenv
from mt_webtrader import MetaTraderWebTrader

def main():
    # Load environment variables
    load_dotenv()
    
    print("==========================================")
    print("   MetaTrader Web AI Bot - Professional   ")
    print("==========================================")
    
    # Configuration
    profile_path = os.getenv("CHROME_PROFILE_PATH")
    headless = os.getenv("HEADLESS", "false").lower() == "true"
    symbol = os.getenv("MT_SYMBOL", "XAUUSD")
    volume = float(os.getenv("MT_VOLUME", "0.01"))
    target_profit = float(os.getenv("MT_DAILY_TARGET", "5.0"))
    max_positions = int(os.getenv("MT_MAX_POSITIONS", "3"))
    side = os.getenv("MT_SIDE", "auto")
    
    # Scalping parameters
    close_pos_profit = float(os.getenv("MT_CLOSE_POS_PROFIT", "0.50"))
    close_pos_loss = float(os.getenv("MT_CLOSE_POS_LOSS", "2.0"))
    
    print(f"[INIT] Symbol: {symbol}")
    print(f"[INIT] Volume: {volume} lot")
    print(f"[INIT] Daily Target: ${target_profit}")
    print(f"[INIT] Scalp Profit: ${close_pos_profit}")
    print(f"[INIT] Max Positions: {max_positions}")
    print(f"[INIT] Strategy Side: {side.upper()}")
    print(f"[INIT] Headless Mode: {headless}")
    
    # Initialize bot
    try:
        bot = MetaTraderWebTrader(chrome_profile_path=profile_path, headless=headless)
    except Exception as e:
        print(f"[CRITICAL] Failed to initialize bot: {e}")
        return

    try:
        # Open Terminal
        bot.open_terminal()
        
        # Login if credentials provided
        if os.getenv("MT_LOGIN") and os.getenv("MT_PASSWORD"):
            print("[INIT] Auto-login credentials detected.")
            bot.login(os.getenv("MT_LOGIN"), os.getenv("MT_PASSWORD"), os.getenv("MT_SERVER"))
        else:
            print("[INIT] No auto-login credentials found. Please login manually if needed.")
            
        # Start trading loop
        print("[INIT] Starting AI Trading Loop...")
        bot.trade_until_profit(
            symbol=symbol,
            target_profit=target_profit,
            volume=volume,
            max_positions=max_positions,
            side=side,
            close_above_profit=close_pos_profit,
            close_below_loss=close_pos_loss
        )
        
    except KeyboardInterrupt:
        print("\n[INFO] Bot stopped by user (Ctrl+C).")
        try:
            print("[SHUTDOWN] Attempting to close all open positions before exit...")
            # Check if driver is still alive before attempting to close positions
            if bot._is_driver_alive():
                bot.close_all_positions()
                print("[SHUTDOWN] All positions closed successfully.")
            else:
                print("[SHUTDOWN ERROR] Browser session already disconnected.")
        except Exception as e:
            print(f"[SHUTDOWN ERROR] Failed to close positions: {e}")
            
    except Exception as e:
        print(f"[CRITICAL] Bot crashed: {e}")
        traceback.print_exc()
    finally:
        print("[INFO] Shutting down...")
        try:
            bot.close()
        except: pass
        print("[INFO] Shutdown complete.")

if __name__ == "__main__":
    main()