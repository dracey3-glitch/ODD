# Options Dashboard

A comprehensive web application for viewing and analyzing options data from the options-data-b Redis database.

## Features

- **Multi-Exchange Support**: Currently supports Bybit with extensibility for other exchanges
- **Interactive Data Selection**: Step-by-step selection process for exchanges, assets, option types, strike prices, and expiry dates
- **Advanced Filtering**: Multi-select filtering for strike prices and expiry dates with search functionality
- **Responsive Data Table**: Dynamic table with sorting, pagination, and export capabilities
- **Real-time Updates**: Refresh data on-demand with connection status monitoring
- **Clean UI**: Modern dark theme with responsive design
- **Bot Module**: Placeholder for future automated trading features

## Directory Structure

```
options-dashboard/
├── app.py                 # Main Flask application
├── requirements.txt       # Python dependencies
├── .env.example          # Environment variables template
├── README.md             # This file
├── config/
│   └── settings.py       # Configuration settings
├── app/
│   └── redis_client.py   # Redis data client
├── templates/
│   ├── base.html         # Base template
│   ├── index.html        # Home page
│   ├── view_data.html    # Data viewing page
│   ├── bot.html          # Bot placeholder page
│   ├── 404.html          # 404 error page
│   └── 500.html          # 500 error page
└── static/
    ├── css/              # Custom stylesheets (if needed)
    ├── js/               # Custom JavaScript (if needed)
    └── images/           # Static images
```

## Installation

1. **Clone or copy the options-dashboard directory**
2. **Install dependencies:**
   ```bash
   cd options-dashboard
   pip install -r requirements.txt
   ```

3. **Set up environment variables:**
   ```bash
   cp .env.example .env
   # Edit .env file with your configuration
   ```

4. **Configure Redis connection:**
   - Update `REDIS_HOST` in `.env` to point to your options-data-b Redis instance
   - Default: `localhost:6379` (assumes Redis from options-data-b is accessible)

## Running the Application

### Development Mode

```bash
python app.py
```

The application will be available at: http://localhost:5000

### Production Mode

```bash
# Set environment variables
export FLASK_ENV=production
export SECRET_KEY=your-secure-secret-key

# Run with Gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `FLASK_ENV` | development | Flask environment |
| `FLASK_DEBUG` | true | Enable debug mode |
| `FLASK_HOST` | 0.0.0.0 | Host to bind to |
| `FLASK_PORT` | 5000 | Port to run on |
| `SECRET_KEY` | dev-key | Flask secret key |
| `REDIS_HOST` | localhost | Redis host |
| `REDIS_PORT` | 6379 | Redis port |
| `REDIS_DB` | 0 | Redis database number |
| `REDIS_PASSWORD` | None | Redis password (if needed) |
| `DATA_REFRESH_INTERVAL` | 5 | Data refresh interval in seconds |

### Redis Connection

The application connects to the same Redis database used by the options-data-b program to fetch live options data.

**For Docker environment:**
- Set `REDIS_HOST=redis` if running in the same Docker network as options-data-b
- Set `REDIS_HOST=localhost` if running outside Docker but with port forwarding

**Key Structure Expected:**
The application expects Redis keys in the format used by options-data-b:
- Keys contain option symbol information
- Values are JSON objects with option data including strike, expiry, prices, Greeks, etc.

## Usage

### Navigation

1. **Home Page**: Overview and system status
2. **View Data**: Main data analysis interface
3. **Bot**: Placeholder for future automated features

### Data Viewing Process

1. **Select Exchange**: Choose Bybit (others coming soon)
2. **Select Asset**: Choose BTC, ETH, SOL, etc.
3. **Select Option Type**: Choose Call or Put
4. **Select Strike Prices**: Multi-select with filtering
5. **Select Expiry Dates**: Multi-select with filtering
6. **View Data**: Interactive table with all selected combinations

### Features

- **Multi-selection**: Select multiple strike prices and expiry dates
- **Filtering**: Search/filter available options
- **Real-time Updates**: Refresh button for latest data
- **Responsive Design**: Works on desktop and mobile
- **Data Export**: Export functionality (placeholder)

## API Endpoints

- `GET /api/health` - Health check and Redis status
- `GET /api/exchanges` - Available exchanges
- `GET /api/assets/<exchange>` - Assets for exchange
- `GET /api/strikes/<exchange>/<asset>/<type>` - Strike prices
- `GET /api/expiries/<exchange>/<asset>/<type>` - Expiry dates
- `POST /api/data/<exchange>/<asset>/<type>` - Filtered options data

## Development

### Adding New Exchanges

1. Update `SUPPORTED_EXCHANGES` in `config/settings.py`
2. Modify Redis client to handle new exchange data format
3. Update frontend exchange selection

### Extending Data Fields

1. Add new columns to `TABLE_COLUMNS` in `config/settings.py`
2. Update the data parsing in `redis_client.py`
3. Add columns to the frontend table

### Customizing UI

- Modify CSS variables in `base.html`
- Add custom styles in `static/css/`
- Update JavaScript functionality in templates

## Troubleshooting

### Redis Connection Issues

1. **Check Redis is running:**
   ```bash
   # If using Docker
   docker ps | grep redis
   
   # Test connection
   redis-cli -h localhost -p 6379 ping
   ```

2. **Verify data exists:**
   ```bash
   redis-cli -h localhost -p 6379 keys "*"
   ```

3. **Check network connectivity:**
   - Ensure firewall allows connection to Redis port
   - Verify Redis is configured to accept external connections

### Data Loading Issues

1. **No data showing**: Verify options-data-b is running and populating Redis
2. **Partial data**: Check if specific assets/strikes are available in Redis
3. **Slow loading**: Increase timeout settings or check Redis performance

### Common Errors

- **500 Error**: Check Redis connection and logs
- **404 Error**: Verify URL paths and Flask routing
- **Empty dropdowns**: Check Redis data format and parsing logic

## License

This application is designed to work with the options-data-b system and inherits the same usage terms.

## Support

For issues related to:
- **Data accuracy**: Check the main options-data-b system
- **Web interface**: Check this application's logs and configuration
- **Redis connectivity**: Verify network and Redis server status