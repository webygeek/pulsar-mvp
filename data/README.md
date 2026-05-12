# Pulsar MVP Data Backup

This folder contains a compressed SQL dump of the Pulsar MVP database.

## Contents
- `dump.sql.gz` - Full database backup (schema + data)

## Restore Instructions

### Option 1: Restore to existing database
```bash
# Stop containers
docker compose down

# Drop and recreate volumes
docker volume rm pulsar-mvp_pulsar_pg_data pulsar-mvp_pulsar_redis_data
docker volume create pulsar-mvp_pulsar_pg_data
docker volume create pulsar-mvp_pulsar_redis_data

# Start database
docker compose up -d timescaledb redis

# Wait for database to be ready
sleep 10

# Restore dump
gunzip -c dump.sql.gz | docker exec -i pulsar_timescaledb psql -U postgres -d postgres

# Start all services
docker compose up -d
```

### Option 2: Full Docker Compose restore
```bash
docker compose down
docker volume rm pulsar-mvp_pulsar_pg_data pulsar-mvp_pulsar_redis_data
docker compose up -d timescaledb redis
sleep 10
gunzip -c data/dump.sql.gz | docker exec -i pulsar_timescaledb psql -U postgres -d postgres
docker compose up -d
```

## What's Included
- Economic events (NFP, CPI, PCE, GDP, etc.)
- Price candles (EURUSD, GBPUSD, USDJPY, GOLD, etc.)
- Event reactions and calibrations
- Daily extremes state
- Chain/rule edges
- Consensus data

## Size
- Compressed: ~300MB
- Uncompressed: ~2GB+
