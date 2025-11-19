#!/usr/bin/env python3
"""
Simple Options Dashboard Web Application
"""

from flask import Flask, render_template, jsonify, request, make_response
from flask_cors import CORS
import redis
import json
import logging
import os
from datetime import datetime

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Simple Redis client
class SimpleRedisClient:
    def __init__(self, host='localhost', port=6379, db=0):
        try:
            self.redis_client = redis.Redis(host=host, port=port, db=db, decode_responses=True)
            self.redis_client.ping()
            logger.info(f"Connected to Redis at {host}:{port}")
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            self.redis_client = None
    
    def get_health_status(self):
        if not self.redis_client:
            return {'status': 'unhealthy', 'error': 'Not connected'}
        
        try:
            self.redis_client.ping()
            keys_count = len(self.redis_client.keys('*'))
            info = self.redis_client.info()
            
            return {
                'status': 'healthy',
                'keys_count': keys_count,
                'redis_version': info.get('redis_version', 'unknown'),
                'used_memory_mb': round(info.get('used_memory', 0) / (1024 * 1024), 2)
            }
        except Exception as e:
            return {'status': 'unhealthy', 'error': str(e)}
    
    def get_assets(self):
        if not self.redis_client:
            return ['BTC', 'ETH', 'SOL']
        
        try:
            keys = self.redis_client.keys('*')
            assets = set()
            
            for key in keys:
                if ':' in key:
                    symbol_part = key.split(':')[-1]
                    if '-' in symbol_part:
                        asset = symbol_part.split('-')[0]
                        if asset in ['BTC', 'ETH', 'SOL']:
                            assets.add(asset)
            
            return sorted(list(assets)) if assets else ['BTC', 'ETH', 'SOL']
        except Exception as e:
            logger.error(f"Error getting assets: {e}")
            return ['BTC', 'ETH', 'SOL']
    
    def get_current_price(self, asset='BTC'):
        """Get current live price from Bybit API"""
        try:
            import requests
            
            # Get live price directly from Bybit API
            try:
                symbol_map = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT', 'SOL': 'SOLUSDT'}
                symbol = symbol_map.get(asset, f'{asset}USDT')
                
                response = requests.get(f'https://api.bybit.com/v5/market/tickers?category=spot&symbol={symbol}', timeout=10)
                if response.status_code == 200:
                    data = response.json()
                    if data.get('retCode') == 0 and data.get('result', {}).get('list'):
                        price_data = data['result']['list'][0]
                        current_price = float(price_data['lastPrice'])
                        logger.info(f"Got live {asset} price from Bybit API: {current_price}")
                        return round(current_price, 2)
            except Exception as api_error:
                logger.warning(f"Bybit API error: {api_error}")
            
            # Try local options API as backup
            try:
                response = requests.get(f'http://localhost:8000/api/symbols', timeout=5)
                if response.status_code == 200:
                    data = response.json()
                    symbols = data.get('symbols', [])
                    
                    # Look for any option of this asset to get underlying price
                    for symbol in symbols:
                        if symbol.startswith(f'{asset}-'):
                            # Get the option details to extract underlying price
                            option_response = requests.get(f'http://localhost:8000/api/options/{symbol}', timeout=5)
                            if option_response.status_code == 200:
                                option_data = option_response.json()
                                underlying_price = option_data.get('underlying_price')
                                if underlying_price and underlying_price > 0:
                                    logger.info(f"Got {asset} price from options API: {underlying_price}")
                                    return round(float(underlying_price), 2)
                            break  # Only need to check one symbol
            except Exception as api_error:
                logger.warning(f"Options API not available: {api_error}")
            
            # Fallback to Redis spot/futures data
            if not self.redis_client:
                logger.warning(f"No Redis client available for {asset}")
                return self._get_fallback_price(asset)
            
            pattern = f"*{asset}*"
            keys = self.redis_client.keys(pattern)
            logger.info(f"Found {len(keys)} Redis keys for asset {asset}")
            
            spot_prices = []
            
            for key in keys:
                try:
                    data = self.redis_client.get(key)
                    if data:
                        price_data = json.loads(data)
                        
                        # Check for direct price field (spot/futures data)
                        if 'price' in price_data:
                            price = float(price_data['price'])
                            if price > 0:
                                # Prioritize spot prices over futures
                                if ':spot:' in key:
                                    spot_prices.insert(0, price)  # Insert at beginning
                                else:
                                    spot_prices.append(price)
                                logger.debug(f"Found price in {key}: {price}")
                                
                except Exception as e:
                    logger.debug(f"Error parsing price data for key {key}: {e}")
                    continue
            
            # Use the first valid price (prioritizing spot)
            if spot_prices:
                current_price = spot_prices[0]  # Use the first (prioritized) price
                logger.info(f"Using Redis price for {asset}: {current_price}")
                return round(current_price, 2)
            
            # Final fallback
            return self._get_fallback_price(asset)
            
        except Exception as e:
            logger.error(f"Error getting current price for {asset}: {e}")
            return self._get_fallback_price(asset)
    
    def _get_fallback_price(self, asset):
        """Get fallback default prices"""
        defaults = {'BTC': 67000, 'ETH': 4400, 'SOL': 150}
        fallback_price = defaults.get(asset, 50000)
        logger.warning(f"Using fallback price for {asset}: {fallback_price}")
        return fallback_price
    
    def get_options_data_combined(self, asset='BTC', strikes=None, expiries=None, option_type='both'):
        """Get Call and/or Put data combined by strike and expiry"""
        try:
            import requests
            
            # Try to get from options API first
            try:
                # Get symbols for the asset
                response = requests.get(f'http://localhost:8000/api/symbols', timeout=10)
                if response.status_code == 200:
                    symbols_data = response.json()
                    symbols = symbols_data.get('symbols', [])
                    
                    # Filter symbols by asset and selected strikes/expiries
                    filtered_symbols = []
                    for symbol in symbols:
                        if symbol.startswith(f'{asset}-'):
                            # Parse symbol: ETH-16OCT25-4850-C-USDT
                            parts = symbol.split('-')
                            if len(parts) >= 4:
                                symbol_expiry = parts[1]
                                symbol_strike = float(parts[2])
                                symbol_type = parts[3].lower()
                                
                                # Filter by strikes
                                if strikes and symbol_strike not in strikes:
                                    continue
                                    
                                # Filter by expiries
                                if expiries and symbol_expiry not in expiries:
                                    continue
                                    
                                # Filter by option type
                                if option_type == 'call' and symbol_type != 'c':
                                    continue
                                elif option_type == 'put' and symbol_type != 'p':
                                    continue
                                    
                                filtered_symbols.append(symbol)
                    
                    # Get detailed data for filtered symbols
                    combined_data = {}
                    for symbol in filtered_symbols[:100]:  # Limit to prevent overload
                        try:
                            detail_response = requests.get(f'http://localhost:8000/api/options/{symbol}', timeout=5)
                            if detail_response.status_code == 200:
                                option_data = detail_response.json()
                                
                                # Parse symbol details
                                parts = symbol.split('-')
                                expiry = parts[1]
                                strike = float(parts[2])
                                opt_type = parts[3].lower()
                                
                                # Create combined key
                                combo_key = f"{strike}_{expiry}"
                                
                                if combo_key not in combined_data:
                                    combined_data[combo_key] = {
                                        'strike_price': strike,
                                        'expiry_date': expiry,
                                        'call_price': 0, 'put_price': 0,
                                        'call_mark_price': 0, 'put_mark_price': 0,
                                        'call_iv': 0, 'put_iv': 0,
                                        'call_open_interest': 0, 'put_open_interest': 0,
                                        'call_volume': 0, 'put_volume': 0,
                                        'call_delta': 0, 'put_delta': 0,
                                        'call_gamma': 0, 'put_gamma': 0,
                                        'call_theta': 0, 'put_theta': 0,
                                        'call_vega': 0, 'put_vega': 0
                                    }
                                
                                # Fill data based on option type
                                prefix = 'call' if opt_type == 'c' else 'put'
                                combined_data[combo_key][f'{prefix}_price'] = float(option_data.get('last_price', 0))
                                combined_data[combo_key][f'{prefix}_mark_price'] = float(option_data.get('mark_price', 0))
                                combined_data[combo_key][f'{prefix}_iv'] = float(option_data.get('mark_iv', 0)) * 100
                                combined_data[combo_key][f'{prefix}_open_interest'] = float(option_data.get('open_interest', 0))
                                combined_data[combo_key][f'{prefix}_volume'] = float(option_data.get('volume_24h', 0))
                                combined_data[combo_key][f'{prefix}_delta'] = float(option_data.get('delta', 0))
                                combined_data[combo_key][f'{prefix}_gamma'] = float(option_data.get('gamma', 0))
                                combined_data[combo_key][f'{prefix}_theta'] = float(option_data.get('theta', 0))
                                combined_data[combo_key][f'{prefix}_vega'] = float(option_data.get('vega', 0))
                                
                        except Exception as e:
                            logger.debug(f"Error getting option details for {symbol}: {e}")
                            continue
                    
                    # Convert to list and sort
                    result = list(combined_data.values())
                    logger.info(f"Got {len(result)} option combinations for {asset} from API")
                    return sorted(result, key=lambda x: (x['strike_price'], x['expiry_date']))
                    
            except Exception as api_error:
                logger.warning(f"Options API not available: {api_error}")
            
            # Fallback to old Redis method (should not be needed now)
            if not self.redis_client:
                return []
                
        except Exception as e:
            logger.error(f"Error getting options data: {e}")
            return []
        
        try:
            pattern = f"*{asset}*"
            keys = self.redis_client.keys(pattern)
            
            # Group data by strike and expiry
            combined_data = {}
            
            for key in keys:
                try:
                    # Try hash format first (new live data)
                    option_info = self.redis_client.hgetall(key)
                    if not option_info:
                        # Fallback to string format (old data)
                        data = self.redis_client.get(key)
                        if data:
                            option_info = json.loads(data)
                        else:
                            continue
                    
                    # Parse symbol to get strike, expiry, and type
                    symbol = option_info.get('symbol', key.split(':')[-1] if ':' in key else key)
                    parts = symbol.split('-')
                    if len(parts) < 4:
                        continue
                        
                    strike = float(parts[2])
                    expiry = parts[1]
                    option_type = 'call' if parts[3].upper() == 'C' else 'put'
                    
                    if strike <= 0 or not expiry:
                        continue
                    
                    # Filter by selected strikes and expiries
                    if strikes and strike not in strikes:
                        continue
                    if expiries and expiry not in expiries:
                        continue
                    
                    # Create unique key for strike + expiry combination
                    combo_key = f"{strike}_{expiry}"
                    
                    if combo_key not in combined_data:
                        combined_data[combo_key] = {
                            'strike_price': strike,
                            'expiry_date': expiry,
                            'call_price': 0,
                            'put_price': 0,
                            'call_mark_price': 0,
                            'put_mark_price': 0,
                            'call_iv': 0,
                            'put_iv': 0,
                            'call_open_interest': 0,
                            'put_open_interest': 0,
                            'call_volume': 0,
                            'put_volume': 0,
                            'call_delta': 0,
                            'put_delta': 0,
                            'call_gamma': 0,
                            'put_gamma': 0,
                            'call_theta': 0,
                            'put_theta': 0,
                            'call_vega': 0,
                            'put_vega': 0
                        }
                    
                    # Fill in the data based on option type
                    prefix = 'call' if option_type == 'call' else 'put'
                    combined_data[combo_key][f'{prefix}_price'] = float(option_info.get('last_price', 0))
                    combined_data[combo_key][f'{prefix}_mark_price'] = float(option_info.get('mark_price', 0))
                    combined_data[combo_key][f'{prefix}_iv'] = float(option_info.get('mark_iv', 0)) * 100 if option_info.get('mark_iv') else 0
                    combined_data[combo_key][f'{prefix}_open_interest'] = float(option_info.get('open_interest', 0))
                    combined_data[combo_key][f'{prefix}_volume'] = float(option_info.get('volume_24h', 0))
                    combined_data[combo_key][f'{prefix}_delta'] = float(option_info.get('delta', 0))
                    combined_data[combo_key][f'{prefix}_gamma'] = float(option_info.get('gamma', 0))
                    combined_data[combo_key][f'{prefix}_theta'] = float(option_info.get('theta', 0))
                    combined_data[combo_key][f'{prefix}_vega'] = float(option_info.get('vega', 0))
                
                except (json.JSONDecodeError, KeyError, ValueError):
                    continue
            
            # Convert to list and sort
            result = list(combined_data.values())
            
            # Sort by strike price first, then by expiry date chronologically
            def parse_expiry_for_sorting(expiry_str):
                """Convert expiry string like '29OCT25' to datetime for proper chronological sorting"""
                try:
                    return datetime.strptime(expiry_str, '%d%b%y')
                except:
                    return datetime.min
            
            return sorted(result, key=lambda x: (x['strike_price'], parse_expiry_for_sorting(x['expiry_date'])))
        
        except Exception as e:
            logger.error(f"Error getting combined options data: {e}")
            return []
    
    def get_default_strikes(self, asset='BTC', count=11):
        """Get default strike prices using smart percentage-based range around current price"""
        current_price = self.get_current_price(asset)
        if not current_price:
            return []
        
        # Get all available strikes
        all_strikes = self.get_all_strikes(asset)
        if not all_strikes:
            return []
        
        current_price = float(current_price)
        
        # Primary strategy: ±15% range around current price
        percentage_range = 0.15
        lower_bound = current_price * (1 - percentage_range)
        upper_bound = current_price * (1 + percentage_range)
        
        # Get strikes within ±15% of current price
        range_strikes = [s for s in all_strikes if lower_bound <= s <= upper_bound]
        range_strikes.sort()
        
        # If we have enough strikes in range, use them
        if len(range_strikes) >= 15:
            return range_strikes
        
        # If not enough strikes in ±15%, expand to ±20%
        if len(range_strikes) < 15:
            percentage_range = 0.20
            lower_bound = current_price * (1 - percentage_range)
            upper_bound = current_price * (1 + percentage_range)
            range_strikes = [s for s in all_strikes if lower_bound <= s <= upper_bound]
            range_strikes.sort()
            
            if len(range_strikes) >= 15:
                return range_strikes
        
        # Fallback: Use original ITM/ATM/OTM logic if percentage method fails
        atm_strike = min(all_strikes, key=lambda x: abs(x - current_price))
        itm_strikes = [s for s in all_strikes if s < atm_strike]
        itm_strikes.sort(reverse=True)
        otm_strikes = [s for s in all_strikes if s > atm_strike]
        otm_strikes.sort()
        
        selected_strikes = []
        selected_strikes.extend(itm_strikes[:5])  # 5 ITM
        selected_strikes.append(atm_strike)       # ATM
        selected_strikes.extend(otm_strikes[:5])  # 5 OTM
        
        return sorted(selected_strikes)
    
    def get_strikes_with_range_info(self, asset='BTC'):
        """Get strikes organized by ITM/ATM/OTM position for range selector"""
        current_price = self.get_current_price(asset)
        if not current_price:
            return {'error': 'No current price available'}
        
        all_strikes = self.get_all_strikes(asset)
        if not all_strikes:
            return {'error': 'No strikes available'}
        
        current_price = float(current_price)
        all_strikes = sorted(all_strikes)
        
        # Find ATM strike (closest to current price)
        atm_strike = min(all_strikes, key=lambda x: abs(x - current_price))
        atm_index = all_strikes.index(atm_strike)
        
        # Separate ITM (below current), ATM, and OTM (above current) strikes
        itm_strikes = [s for s in all_strikes if s < atm_strike]
        otm_strikes = [s for s in all_strikes if s > atm_strike]
        
        # Sort ITM from highest to lowest (closest to ATM first)
        itm_strikes.sort(reverse=True)
        # Sort OTM from lowest to highest (closest to ATM first)  
        otm_strikes.sort()
        
        # Default range: 5th OTM to 5th ITM
        default_start = otm_strikes[4] if len(otm_strikes) >= 5 else (otm_strikes[-1] if otm_strikes else atm_strike)
        default_end = itm_strikes[4] if len(itm_strikes) >= 5 else (itm_strikes[-1] if itm_strikes else atm_strike)
        
        return {
            'current_price': current_price,
            'atm_strike': atm_strike,
            'all_strikes': all_strikes,
            'itm_strikes': itm_strikes,
            'otm_strikes': otm_strikes,
            'default_range': {
                'start': default_start,  # 5th OTM from ATM
                'end': default_end       # 5th ITM from ATM
            }
        }
    
    def get_all_strikes(self, asset='BTC'):
        """Get all available strike prices for an asset from real options data"""
        try:
            import requests
            
            # Get real strikes from options API
            try:
                response = requests.get(f'http://localhost:8000/api/symbols?asset={asset}', timeout=10)
                if response.status_code == 200:
                    data = response.json()
                    symbols = data.get('symbols', [])
                    
                    if symbols:
                        # Extract strikes from real option symbols
                        strikes = set()
                        for symbol in symbols:
                            # Parse ETH-17OCT25-6000-C-USDT format
                            parts = symbol.split('-')
                            if len(parts) >= 4:
                                try:
                                    strike = float(parts[2])
                                    strikes.add(strike)
                                except:
                                    continue
                        
                        strikes_list = sorted(list(strikes))
                        logger.info(f"Got {len(strikes_list)} real strikes for {asset} from options API")
                        return strikes_list
                        
            except Exception as api_error:
                logger.warning(f"Real options API not available: {api_error}")
            
            # Fallback: generate strikes matching real Bybit patterns  
            current_price = self.get_current_price(asset)
            if current_price:
                strikes = []
                
                if asset == 'BTC':
                    # BTC: Round to nearest 1000, then generate 1000 intervals
                    base = round(current_price / 1000) * 1000
                    for i in range(-15, 16):
                        strike = base + (i * 1000)
                        if strike > 0:
                            strikes.append(strike)
                
                elif asset == 'ETH':
                    # ETH: Round to nearest 200, then generate 200 intervals  
                    base = round(current_price / 200) * 200
                    for i in range(-15, 16):
                        strike = base + (i * 200)
                        if strike > 0:
                            strikes.append(strike)
                
                else:  # SOL
                    # SOL: Round to nearest 25, then generate 25 intervals
                    base = round(current_price / 25) * 25
                    for i in range(-15, 16):
                        strike = base + (i * 25)
                        if strike > 0:
                            strikes.append(strike)
                
                logger.info(f"Generated {len(strikes)} fallback strikes for {asset}")
                return sorted(strikes)
            
            return []
        except Exception as e:
            logger.error(f"Error getting strikes: {e}")
            return []
    
    def get_all_expiries(self, asset='BTC'):
        """Get all available expiry dates for an asset from real options data"""
        try:
            import requests
            
            # Get real expiries from options API
            try:
                response = requests.get(f'http://localhost:8000/api/symbols?asset={asset}', timeout=10)
                if response.status_code == 200:
                    data = response.json()
                    symbols = data.get('symbols', [])
                    
                    if symbols:
                        # Extract expiries from real option symbols
                        expiries = set()
                        for symbol in symbols:
                            # Parse ETH-17OCT25-6000-C-USDT format
                            parts = symbol.split('-')
                            if len(parts) >= 4:
                                expiry = parts[1]  # 17OCT25
                                expiries.add(expiry)
                        
                        # Sort expiries chronologically, not alphabetically
                        def parse_expiry_date(expiry_str):
                            """Convert expiry string like '29OCT25' to datetime for proper sorting"""
                            from datetime import datetime
                            try:
                                # Parse format like "29OCT25"
                                return datetime.strptime(expiry_str, '%d%b%y')
                            except:
                                # Fallback for any parsing issues
                                return datetime.min
                        
                        expiries_list = sorted(list(expiries), key=parse_expiry_date)
                        logger.info(f"Got {len(expiries_list)} real expiries for {asset} from options API (chronologically sorted)")
                        return expiries_list
                        
            except Exception as api_error:
                logger.warning(f"Real options API not available: {api_error}")
            
            # Fallback: generate some reasonable expiry dates
            from datetime import datetime, timedelta
            expiries = []
            base_date = datetime.now()
            
            # Generate weekly and monthly expiries
            for days in [1, 2, 3, 7, 14, 30, 60, 90, 180, 365]:
                exp_date = base_date + timedelta(days=days)
                expiries.append(exp_date.strftime('%d%b%y').upper())
            
            logger.info(f"Generated {len(expiries)} fallback expiries for {asset}")
            return expiries
        except Exception as e:
            logger.error(f"Error getting expiries: {e}")
            return []
    
    def debug_redis_data(self, asset='BTC', limit=3):
        """Debug method to inspect Redis data structure"""
        if not self.redis_client:
            return {}
        
        try:
            pattern = f"*{asset}*"
            keys = self.redis_client.keys(pattern)
            logger.info(f"Total keys found for {asset}: {len(keys)}")
            
            sample_data = {}
            for i, key in enumerate(keys[:limit]):
                try:
                    # Try hash format first (new live data)
                    data = self.redis_client.hgetall(key)
                    if data:
                        sample_data[key] = data
                        logger.info(f"Sample key {key} (hash): {list(data.keys())}")
                    else:
                        # Fallback to string format (old data)
                        string_data = self.redis_client.get(key)
                        if string_data:
                            option_info = json.loads(string_data)
                            sample_data[key] = option_info
                            logger.info(f"Sample key {key} (string): {list(option_info.keys())}")
                except Exception as e:
                    logger.error(f"Error reading key {key}: {e}")
            
            return sample_data
        except Exception as e:
            logger.error(f"Error debugging Redis data: {e}")
            return {}

# Create Flask app
app = Flask(__name__)
CORS(app)

# Initialize Redis client
redis_client = SimpleRedisClient(host='localhost', port=6380)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/view-data')
def view_data():
    response = make_response(render_template('compact_view_data.html'))
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    response.headers['Last-Modified'] = 'Thu, 01 Jan 1970 00:00:00 GMT'
    return response

# Removed unused routes for deleted templates



@app.route('/view-data-fresh')
def view_data_fresh():
    response = make_response(render_template('compact_view_data.html'))
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    response.headers['Last-Modified'] = 'Thu, 01 Jan 1970 00:00:00 GMT'
    return response

@app.route('/bot')
def bot():
    return "<h1>Bot Module</h1><p>Coming soon...</p>"

@app.route('/api/health')
def health():
    return jsonify(redis_client.get_health_status())

@app.route('/api/exchanges')
def get_exchanges():
    return jsonify({
        'exchanges': [
            {'id': 'bybit', 'name': 'Bybit', 'available': True},
            {'id': 'binance', 'name': 'Binance', 'available': False}
        ]
    })

@app.route('/api/assets/<exchange>')
def get_assets(exchange):
    assets = redis_client.get_assets()
    return jsonify({'assets': assets})

@app.route('/api/current-price/<exchange>/<asset>')
def get_current_price(exchange, asset):
    price = redis_client.get_current_price(asset)
    return jsonify({'current_price': price})

@app.route('/api/debug/<asset>')
def debug_asset_data(asset):
    if redis_client:
        debug_data = redis_client.debug_redis_data(asset, limit=3)
        return jsonify({
            'asset': asset,
            'sample_data': debug_data,
            'total_keys': len(redis_client.redis_client.keys(f"*{asset}*")) if redis_client.redis_client else 0
        })
    else:
        return jsonify({'error': 'Redis client not available'}), 500

@app.route('/api/strikes/<exchange>/<asset>')
def get_strike_prices(exchange, asset):
    all_strikes = redis_client.get_all_strikes(asset)
    default_strikes = redis_client.get_default_strikes(asset, count=11)
    current_price = redis_client.get_current_price(asset)
    
    return jsonify({
        'all_strikes': all_strikes,
        'default_strikes': default_strikes,
        'current_price': current_price
    })

@app.route('/api/strikes-range/<exchange>/<asset>')
def get_strikes_range_info(exchange, asset):
    range_info = redis_client.get_strikes_with_range_info(asset)
    return jsonify(range_info)

@app.route('/api/expiries/<exchange>/<asset>')
def get_expiry_dates(exchange, asset):
    all_expiries = redis_client.get_all_expiries(asset)
    
    # Default to first 5 expiries
    default_expiries = all_expiries[:5] if len(all_expiries) >= 5 else all_expiries
    
    return jsonify({
        'all_expiries': all_expiries,
        'default_expiries': default_expiries
    })

@app.route('/api/data/<exchange>/<asset>', methods=['POST'])
def get_options_data(exchange, asset):
    try:
        filters = request.get_json() or {}
        strike_prices = filters.get('strike_prices', [])
        expiry_dates = filters.get('expiry_dates', [])
        option_type = filters.get('option_type', 'both')
        
        # If no filters provided, use defaults
        if not strike_prices:
            strike_prices = redis_client.get_default_strikes(asset, count=11)
        if not expiry_dates:
            all_expiries = redis_client.get_all_expiries(asset)
            expiry_dates = all_expiries[:5] if len(all_expiries) >= 5 else all_expiries
        
        # Get combined Call and Put data
        combined_data = redis_client.get_options_data_combined(
            asset=asset, 
            strikes=strike_prices, 
            expiries=expiry_dates,
            option_type=option_type
        )
        
        return jsonify({
            'data': combined_data,
            'count': len(combined_data),
            'filters': {
                'strike_prices': strike_prices,
                'expiry_dates': expiry_dates
            },
            'current_price': redis_client.get_current_price(asset)
        })
    
    except Exception as e:
        logger.error(f"Error getting options data: {e}")
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    print("Starting Simple Options Dashboard...")
    port = int(os.environ.get('PORT', 5002))
    print(f"URL: http://localhost:{port}")
    print(f"Redis: localhost:6379")
    print("="*50)
    
    try:
        app.run(host='0.0.0.0', port=port, debug=False)
    except KeyboardInterrupt:
        print("\nShutting down...")
    except Exception as e:
        print(f"Error: {e}")