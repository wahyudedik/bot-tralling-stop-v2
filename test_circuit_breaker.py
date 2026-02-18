#!/usr/bin/env python3
"""
Test script untuk Circuit Breaker Anti-Loop Protection
"""
import os
import time
import sqlite3
from datetime import datetime
from mt_webtrader import MetaTraderWebTrader

def test_circuit_breaker():
    """Test circuit breaker functionality"""
    print("=" * 60)
    print("CIRCUIT BREAKER TEST - Anti Loop Protection")
    print("=" * 60)
    
    # Load environment
    os.environ['CIRCUIT_BREAKER_MAX_RETRIES'] = '3'  # Lower untuk testing
    os.environ['CIRCUIT_BREAKER_COOLDOWN_SECONDS'] = '10'  # 10 detik untuk testing
    os.environ['CIRCUIT_BREAKER_EMERGENCY_HALT_MINUTES'] = '1'  # 1 menit untuk testing
    
    # Initialize bot
    try:
        bot = MetaTraderWebTrader(headless=True)
        print("✓ Bot initialized successfully")
        
        # Test 1: Circuit Breaker Status
        print("\n[TEST 1] Circuit Breaker Status")
        status = bot.get_circuit_status()
        print(f"Initial Status: {status}")
        
        # Test 2: Simulate Position Limit
        print("\n[TEST 2] Simulating Position Limit Scenario")
        
        # Mock snapshot dengan position limit
        mock_snapshot = {
            'balance': 1000.0,
            'equity': 1000.0,
            'positions': 5,  # At limit
            'spread': 10.0,
            'margin_level': 1000.0
        }
        
        max_positions = 5
        
        # Simulate multiple failed attempts
        print("Simulating position limit failures...")
        for i in range(1, 6):
            print(f"\n--- Attempt #{i} ---")
            result = bot._should_open_new_position(mock_snapshot, 'XAUUSD', 'buy', max_positions)
            status = bot.get_circuit_status()
            print(f"Result: {result}, Status: {status}")
            
            if not result and status['emergency_halt']:
                print("🚨 EMERGENCY HALT ACTIVATED!")
                break
        
        # Test 3: Cooldown Test
        print(f"\n[TEST 3] Testing Cooldown Period")
        print("Waiting for cooldown...")
        time.sleep(12)  # Wait for cooldown
        
        # Test reset
        status_after = bot.get_circuit_status()
        print(f"Status after cooldown: {status_after}")
        
        # Test 4: Manual Reset
        print(f"\n[TEST 4] Manual Reset Test")
        bot.reset_circuit_breaker()
        status_reset = bot.get_circuit_status()
        print(f"Status after manual reset: {status_reset}")
        
        print("\n" + "=" * 60)
        print("✅ CIRCUIT BREAKER TEST COMPLETED")
        print("=" * 60)
        
    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_circuit_breaker()