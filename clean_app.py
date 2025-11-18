#!/usr/bin/env python3
"""
Clean Options Dashboard - Modern Architecture
A clean, modular options trading dashboard with focus on usability
"""

from flask import Flask, render_template, jsonify, request
from flask_cors import CORS
import redis
import json
import logging
import os
from datetime import datetime
import requests

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class OptionsDataManager:
    """Clean data management for options data"""
    
    def __init__(self, redis_host='localhost', redis_port=6380):
        try:
            self.redis_client = redis.Redis(
                host=redis_host, 
                port=redis_port, 
                db=0, 
                decode_responses=True
            )
            self.redis_client.ping()
            logger.info(f"✓ Connected to Redis at {redis_host}:{redis_port}")
        except Exception as e:
            logger.error(f"✗ Redis connection failed: {e}")
            self.redis_client = None
    
    def get_health_status(self):
        """Get system health information"""
        if not self.redis_client:
            return {'status': 'unhealthy', 'error': 'Redis not connected'}
        
        try:
            self.redis_client.ping()
            keys_count = len(self.redis_client.keys('*'))
            info = self.redis_client.info()
            
            return {
                'status': 'healthy',
                'keys_count': keys_count,
                'redis_version': info.get('redis_version', 'unknown'),
                'used_memory_mb': round(info.get('used_memory', 0) / (1024 * 1024), 2),
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            return {'status': 'unhealthy', 'error': str(e)}
    
    def get_exchanges(self):
        """Get available exchanges"""
        return [
            {'id': 'bybit', 'name': 'Bybit', 'available': True},
            {'id': 'binance', 'name': 'Binance', 'available': False}
        ]
    
    def get_assets(self):
        """Get available assets"""
        return ['BTC', 'ETH', 'SOL']
    
    def get_current_price(self, asset='BTC'):
        """Get current price with Bybit API fallback"""
        try:
            # Try Bybit API first
            symbol_map = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT', 'SOL': 'SOLUSDT'}
            symbol = symbol_map.get(asset, f'{asset}USDT')
            
            response = requests.get(
                f'https://api.bybit.com/v5/market/tickers?category=spot&symbol={symbol}', 
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get('retCode') == 0 and data.get('result', {}).get('list'):
                    price = float(data['result']['list'][0]['lastPrice'])
                    logger.info(f"✓ Got live {asset} price: ${price:,.2f}")
                    return price
        except Exception as e:
            logger.warning(f"Bybit API error: {e}")
        
        # Fallback prices
        fallback_prices = {'BTC': 67000, 'ETH': 4400, 'SOL': 150}
        price = fallback_prices.get(asset, 50000)
        logger.warning(f"Using fallback price for {asset}: ${price:,.2f}")
        return price
    
    def get_all_strikes(self, asset='BTC'):
        """Get all available strikes for an asset from Redis first"""
        strikes = set()
        
        # First try to get from Redis
        try:
            if self.redis_client:
                # Get all keys that match the pattern for options (note: Redis keys have "option:" prefix)
                pattern = f"option:*{asset}*"
                keys = self.redis_client.keys(pattern)
                
                logger.info(f"Found {len(keys)} Redis keys for {asset}")
                
                for key in keys:
                    try:
                        # Remove "option:" prefix and parse option symbols to extract strikes
                        symbol = key.replace('option:', '')
                        if '-' in symbol:
                            parts = symbol.split('-')
                            if len(parts) >= 4 and parts[0] == asset:
                                strike = float(parts[2])
                                strikes.add(strike)
                    except:
                        continue
                
                if strikes:
                    strikes_list = sorted(list(strikes))
                    logger.info(f"✓ Got {len(strikes_list)} strikes from Redis for {asset}")
                    return strikes_list
        except Exception as e:
            logger.warning(f"Redis strikes error: {e}")
        
        # Try options API as fallback
        try:
            response = requests.get(f'http://localhost:8000/api/symbols?asset={asset}', timeout=5)
            if response.status_code == 200:
                data = response.json()
                symbols = data.get('symbols', [])
                
                if symbols:
                    for symbol in symbols:
                        parts = symbol.split('-')
                        if len(parts) >= 4:
                            try:
                                strike = float(parts[2])
                                strikes.add(strike)
                            except:
                                continue
                    
                    if strikes:
                        strikes_list = sorted(list(strikes))
                        logger.info(f"✓ Got {len(strikes_list)} strikes from API for {asset}")
                        return strikes_list
        except Exception as e:
            logger.warning(f"Options API error: {e}")
        
        # Generate fallback strikes
        current_price = self.get_current_price(asset)
        fallback_strikes = []
        
        if asset == 'BTC':
            base = round(current_price / 1000) * 1000
            for i in range(-20, 21):
                strike = base + (i * 1000)
                if strike > 0:
                    fallback_strikes.append(strike)
        elif asset == 'ETH':
            base = round(current_price / 200) * 200
            for i in range(-20, 21):
                strike = base + (i * 200)
                if strike > 0:
                    fallback_strikes.append(strike)
        else:  # SOL
            base = round(current_price / 25) * 25
            for i in range(-20, 21):
                strike = base + (i * 25)
                if strike > 0:
                    fallback_strikes.append(strike)
        
        logger.info(f"✓ Generated {len(fallback_strikes)} fallback strikes for {asset}")
        return sorted(fallback_strikes)
    
    def get_expiries(self, asset='BTC'):
        """Get all available expiry dates from Redis first"""
        expiries = set()
        
        # First try to get from Redis
        try:
            if self.redis_client:
                # Get all keys that match the pattern for options (note: Redis keys have "option:" prefix)
                pattern = f"option:*{asset}*"
                keys = self.redis_client.keys(pattern)
                
                for key in keys:
                    try:
                        # Remove "option:" prefix and parse option symbols to extract expiries
                        symbol = key.replace('option:', '')
                        if '-' in symbol:
                            parts = symbol.split('-')
                            if len(parts) >= 4 and parts[0] == asset:
                                expiry = parts[1]
                                expiries.add(expiry)
                    except:
                        continue
                
                if expiries:
                    # Sort chronologically
                    def parse_expiry_date(expiry_str):
                        try:
                            return datetime.strptime(expiry_str, '%d%b%y')
                        except:
                            return datetime.min
                    
                    expiries_list = sorted(list(expiries), key=parse_expiry_date)
                    logger.info(f"✓ Got {len(expiries_list)} expiries from Redis for {asset}")
                    return expiries_list
        except Exception as e:
            logger.warning(f"Redis expiries error: {e}")
        
        # Try options API as fallback
        try:
            response = requests.get(f'http://localhost:8000/api/symbols?asset={asset}', timeout=5)
            if response.status_code == 200:
                data = response.json()
                symbols = data.get('symbols', [])
                
                if symbols:
                    for symbol in symbols:
                        parts = symbol.split('-')
                        if len(parts) >= 4:
                            expiry = parts[1]
                            expiries.add(expiry)
                    
                    if expiries:
                        # Sort chronologically
                        def parse_expiry_date(expiry_str):
                            try:
                                return datetime.strptime(expiry_str, '%d%b%y')
                            except:
                                return datetime.min
                        
                        expiries_list = sorted(list(expiries), key=parse_expiry_date)
                        logger.info(f"✓ Got {len(expiries_list)} expiries from API for {asset}")
                        return expiries_list
        except Exception as e:
            logger.warning(f"Expiries API error: {e}")
        
        # Fallback expiries
        from datetime import timedelta
        fallback_expiries = []
        base_date = datetime.now()
        
        for days in [1, 2, 3, 7, 14, 30, 60, 90, 180, 365]:
            exp_date = base_date + timedelta(days=days)
            fallback_expiries.append(exp_date.strftime('%d%b%y').upper())
        
        logger.info(f"✓ Generated {len(fallback_expiries)} fallback expiries for {asset}")
        return fallback_expiries
    
    def get_options_data(self, asset, strikes, expiries, option_type='both'):
        """Get options data for specified strikes and expiries from Redis first"""
        options_data = []
        
        # First try to get from Redis
        try:
            if self.redis_client:
                logger.info(f"Fetching options data from Redis for {asset}")
                
                for strike in strikes:
                    for expiry in expiries:
                        # Check both call and put options
                        option_types = []
                        if option_type == 'both':
                            option_types = ['C', 'P']
                        elif option_type == 'call':
                            option_types = ['C']
                        elif option_type == 'put':
                            option_types = ['P']
                        
                        for opt_type in option_types:
                            symbol = f"{asset}-{expiry}-{int(strike)}-{opt_type}"
                            
                            # Try both with and without -USDT suffix
                            redis_keys_to_try = [
                                f"option:{symbol}",
                                f"option:{symbol}-USDT"
                            ]
                            
                            redis_data = None
                            used_key = None
                            
                            for redis_key in redis_keys_to_try:
                                try:
                                    # Try to get data from Redis hash with proper key format
                                    redis_data = self.redis_client.hgetall(redis_key)
                                    if redis_data:
                                        used_key = redis_key
                                        break
                                except Exception as e:
                                    logger.debug(f"Redis key {redis_key} error: {e}")
                                    continue
                            
                            if redis_data:
                                logger.info(f"Found Redis data with key: {used_key}")
                                
                                try:
                                    option_info = redis_data
                                    
                                    # Format data consistently (Redis hash values are strings, need conversion)
                                    def safe_float(value, default=0.0):
                                        try:
                                            return float(value) if value else default
                                        except:
                                            return default
                                    
                                    formatted_data = {
                                        'symbol': used_key.replace('option:', ''),  # Use the actual symbol from Redis
                                        'markPrice': safe_float(option_info.get('mark_price')),
                                        'volume24h': safe_float(option_info.get('volume_24h')),
                                        'openInterest': safe_float(option_info.get('open_interest')),
                                        'impliedVolatility': safe_float(option_info.get('mark_iv')),
                                        'delta': safe_float(option_info.get('delta')),
                                        'gamma': safe_float(option_info.get('gamma')),
                                        'theta': safe_float(option_info.get('theta')),
                                        'vega': safe_float(option_info.get('vega')),
                                        'lastPrice': safe_float(option_info.get('last_price')),
                                        'askIv': safe_float(option_info.get('ask_iv')),
                                        'bidIv': safe_float(option_info.get('bid_iv')),
                                        'underlyingPrice': safe_float(option_info.get('underlying_price')),
                                        'indexPrice': safe_float(option_info.get('index_price')),
                                        'turnover24h': safe_float(option_info.get('turnover_24h'))
                                    }
                                    
                                    options_data.append(formatted_data)
                                    
                                except Exception as e:
                                    logger.debug(f"Redis data format error for {used_key}: {e}")
                                    continue
                
                if options_data:
                    logger.info(f"✓ Got {len(options_data)} options from Redis for {asset}")
                    return options_data
        except Exception as e:
            logger.warning(f"Redis options data error: {e}")
        
        # Fallback to options API
        try:
            logger.info(f"Falling back to API for {asset} options data")
            response = requests.get(f'http://localhost:8000/api/symbols?asset={asset}', timeout=10)
            if response.status_code == 200:
                symbols_data = response.json()
                symbols = symbols_data.get('symbols', [])
                
                # Filter symbols
                filtered_symbols = []
                for symbol in symbols:
                    if symbol.startswith(f'{asset}-'):
                        parts = symbol.split('-')
                        if len(parts) >= 4:
                            symbol_expiry = parts[1]
                            symbol_strike = float(parts[2])
                            symbol_type = parts[3].lower()
                            
                            if symbol_strike in strikes and symbol_expiry in expiries:
                                if option_type == 'both' or \
                                   (option_type == 'call' and symbol_type == 'c') or \
                                   (option_type == 'put' and symbol_type == 'p'):
                                    filtered_symbols.append(symbol)
                
                # Get detailed data from API
                api_options_data = []
                for symbol in filtered_symbols[:100]:
                    try:
                        detail_response = requests.get(f'http://localhost:8000/api/options/{symbol}', timeout=3)
                        if detail_response.status_code == 200:
                            option_data = detail_response.json()
                            api_options_data.append(option_data)
                    except:
                        continue
                
                logger.info(f"✓ Got {len(api_options_data)} options from API for {asset}")
                return api_options_data
        except Exception as e:
            logger.warning(f"Options data API error: {e}")
        
        logger.warning(f"No options data found for {asset}")
        return []

# Initialize Flask app
app = Flask(__name__)
CORS(app)

# Initialize data manager
data_manager = OptionsDataManager()

# Routes
@app.route('/')
def index():
    """Main dashboard page"""
    return render_template('clean_dashboard.html')

@app.route('/api/health')
def health():
    """Health check endpoint"""
    return jsonify(data_manager.get_health_status())

@app.route('/api/exchanges')
def exchanges():
    """Get available exchanges"""
    return jsonify({'exchanges': data_manager.get_exchanges()})

@app.route('/api/assets/<exchange>')
def assets(exchange):
    """Get available assets for exchange"""
    return jsonify({'assets': data_manager.get_assets()})

@app.route('/api/current-price/<exchange>/<asset>')
def current_price(exchange, asset):
    """Get current price for asset"""
    price = data_manager.get_current_price(asset)
    return jsonify({'current_price': price})

@app.route('/api/strikes/<exchange>/<asset>')
def strikes(exchange, asset):
    """Get all strikes for asset"""
    all_strikes = data_manager.get_all_strikes(asset)
    current_price = data_manager.get_current_price(asset)
    
    # Find ATM and create default selection
    atm_strike = min(all_strikes, key=lambda x: abs(x - current_price))
    atm_index = all_strikes.index(atm_strike)
    
    # Default strikes: 30 around ATM (current market price)
    start_idx = max(0, atm_index - 15)
    end_idx = min(len(all_strikes), start_idx + 30)
    # Adjust if we don't have enough strikes after ATM
    if end_idx - start_idx < 30:
        start_idx = max(0, end_idx - 30)
    default_strikes = all_strikes[start_idx:end_idx]
    
    return jsonify({
        'all_strikes': all_strikes,
        'default_strikes': default_strikes,
        'current_price': current_price,
        'atm_strike': atm_strike
    })

@app.route('/api/expiries/<exchange>/<asset>')
def expiries(exchange, asset):
    """Get all expiries for asset"""
    all_expiries = data_manager.get_expiries(asset)
    default_expiries = all_expiries[:3]  # First 3 expiries as default
    
    return jsonify({
        'all_expiries': all_expiries,
        'default_expiries': default_expiries
    })

@app.route('/api/options-data/<exchange>/<asset>', methods=['POST'])
def options_data(exchange, asset):
    """Get options data for specified parameters"""
    try:
        request_data = request.get_json() or {}
        strikes = request_data.get('strikes', [])
        expiries = request_data.get('expiries', [])
        option_type = request_data.get('option_type', 'both')
        
        if not strikes or not expiries:
            return jsonify({'error': 'Missing strikes or expiries'}), 400
        
        options = data_manager.get_options_data(asset, strikes, expiries, option_type)
        current_price = data_manager.get_current_price(asset)
        
        return jsonify({
            'data': options,
            'count': len(options),
            'current_price': current_price,
            'filters': {
                'strikes': strikes,
                'expiries': expiries,
                'option_type': option_type
            }
        })
    
    except Exception as e:
        logger.error(f"Error getting options data: {e}")
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    print("🚀 Starting Clean Options Dashboard...")
    port = int(os.environ.get('PORT', 5003))
    print(f"📊 Dashboard URL: http://localhost:{port}")
    print(f"🔗 Redis: localhost:6380")
    print("=" * 50)
    
    try:
        app.run(host='0.0.0.0', port=port, debug=False)
    except KeyboardInterrupt:
        print("\n⏹️ Shutting down...")
    except Exception as e:
        print(f"❌ Error: {e}")