#!/usr/bin/env python3
"""
Circuit Breaker Monitoring Dashboard
Real-time monitoring untuk anti-loop protection
"""
import os
import time
import json
from datetime import datetime
from flask import Flask, render_template_string, jsonify
import threading

try:
    from mt_webtrader import MetaTraderWebTrader
except ImportError:
    MetaTraderWebTrader = None

app = Flask(__name__)

# Global bot instance
bot = None
last_status = {}

def initialize_bot():
    """Initialize bot instance"""
    global bot
    try:
        bot = MetaTraderWebTrader(headless=True)
        print("✅ Bot initialized for monitoring")
        return True
    except Exception as e:
        print(f"❌ Failed to initialize bot: {e}")
        return False

def get_circuit_breaker_status():
    """Get current circuit breaker status"""
    global last_status
    try:
        if bot and hasattr(bot, 'get_circuit_status'):
            last_status = bot.get_circuit_status()
            last_status['timestamp'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            last_status['bot_status'] = 'connected'
        else:
            last_status = {
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'bot_status': 'disconnected',
                'error': 'Bot not initialized'
            }
    except Exception as e:
        last_status = {
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'bot_status': 'error',
            'error': str(e)
        }
    return last_status

@app.route('/')
def dashboard():
    """Main dashboard"""
    status = get_circuit_breaker_status()
    
    html_template = '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>Circuit Breaker Monitor</title>
        <meta http-equiv="refresh" content="5">
        <style>
            body { font-family: Arial, sans-serif; margin: 20px; background: #f5f5f5; }
            .container { max-width: 800px; margin: 0 auto; background: white; padding: 20px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
            .header { text-align: center; color: #333; margin-bottom: 30px; }
            .status-card { background: #f8f9fa; padding: 15px; border-radius: 8px; margin: 10px 0; border-left: 4px solid #007bff; }
            .alert { padding: 10px; border-radius: 5px; margin: 10px 0; }
            .alert-danger { background: #f8d7da; border: 1px solid #f5c6cb; color: #721c24; }
            .alert-warning { background: #fff3cd; border: 1px solid #ffeaa7; color: #856404; }
            .alert-success { background: #d4edda; border: 1px solid #c3e6cb; color: #155724; }
            .metric { display: inline-block; margin: 10px 20px 10px 0; }
            .metric-value { font-size: 24px; font-weight: bold; color: #007bff; }
            .metric-label { font-size: 12px; color: #666; }
            .controls { margin-top: 20px; text-align: center; }
            .btn { padding: 10px 20px; margin: 5px; border: none; border-radius: 5px; cursor: pointer; }
            .btn-primary { background: #007bff; color: white; }
            .btn-danger { background: #dc3545; color: white; }
            .btn:hover { opacity: 0.8; }
            .log { background: #f8f9fa; padding: 10px; border-radius: 5px; font-family: monospace; font-size: 12px; max-height: 200px; overflow-y: auto; }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>🔧 Circuit Breaker Monitor</h1>
                <p>Anti-Loop Protection Dashboard</p>
            </div>
            
            <div class="status-card">
                <h3>📊 Current Status</h3>
                <div class="metric">
                    <div class="metric-value">{{ status.retry_count }}</div>
                    <div class="metric-label">Retry Count</div>
                </div>
                <div class="metric">
                    <div class="metric-value">{{ status.consecutive_failures }}</div>
                    <div class="metric-label">Failures</div>
                </div>
                <div class="metric">
                    <div class="metric-value">{% if status.emergency_halt %}🚨{% else %}✅{% endif %}</div>
                    <div class="metric-label">Emergency Halt</div>
                </div>
            </div>
            
            {% if status.emergency_halt %}
            <div class="alert alert-danger">
                <strong>🚨 EMERGENCY HALT ACTIVE</strong><br>
                Halt Until: {{ status.halt_until }}<br>
                Trading is temporarily disabled to prevent infinite loops.
            </div>
            {% endif %}
            
            {% if status.consecutive_failures > 3 %}
            <div class="alert alert-warning">
                <strong>⚠️ High Failure Rate Detected</strong><br>
                Consecutive failures: {{ status.consecutive_failures }}<br>
                Circuit breaker is actively preventing overtrading.
            </div>
            {% endif %}
            
            <div class="status-card">
                <h3>🔄 Bot Connection</h3>
                <p>Status: <strong>{{ status.bot_status }}</strong></p>
                <p>Last Update: {{ status.timestamp }}</p>
                {% if status.error %}
                <p>Error: <span style="color: red;">{{ status.error }}</span></p>
                {% endif %}
            </div>
            
            <div class="controls">
                <button class="btn btn-primary" onclick="window.location.href='/api/status';">🔄 Refresh Status</button>
                <button class="btn btn-danger" onclick="if(confirm('Reset circuit breaker?')) window.location.href='/api/reset';">🔄 Reset Circuit Breaker</button>
            </div>
            
            <div class="status-card">
                <h3>📋 Configuration</h3>
                <p>Max Retries: <strong>{{ status.max_retries or '5' }}</strong></p>
                <p>Cooldown: <strong>{{ status.cooldown or '300' }} seconds</strong></p>
                <p>Auto-refresh: <strong>5 seconds</strong></p>
            </div>
        </div>
    </body>
    </html>
    '''
    
    return render_template_string(html_template, status=status)

@app.route('/api/status')
def api_status():
    """API endpoint for status"""
    status = get_circuit_breaker_status()
    return jsonify(status)

@app.route('/api/reset')
def api_reset():
    """API endpoint to reset circuit breaker"""
    try:
        if bot and hasattr(bot, 'reset_circuit_breaker'):
            bot.reset_circuit_breaker()
            return jsonify({'success': True, 'message': 'Circuit breaker reset successfully'})
        else:
            return jsonify({'success': False, 'message': 'Bot not available for reset'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

def run_monitor():
    """Run the monitoring dashboard"""
    print("🚀 Starting Circuit Breaker Monitor Dashboard...")
    print("📊 Dashboard available at: http://localhost:8080")
    print("🔄 API endpoints:")
    print("   - GET /api/status - Get circuit breaker status")
    print("   - GET /api/reset - Reset circuit breaker")
    print("\n⚡ Press Ctrl+C to stop the monitor")
    
    if initialize_bot():
        app.run(host='0.0.0.0', port=8080, debug=False)
    else:
        print("❌ Cannot start monitor - bot initialization failed")

if __name__ == "__main__":
    run_monitor()