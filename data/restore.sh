#!/bin/bash
# Restore Pulsar MVP database from dump

set -e

echo "Stopping containers..."
docker compose down

echo "Removing existing volumes..."
docker volume rm pulsar-mvp_pulsar_pg_data 2>/dev/null || true
docker volume rm pulsar-mvp_pulsar_redis_data 2>/dev/null || true

echo "Creating fresh volumes..."
docker volume create pulsar-mvp_pulsar_pg_data
docker volume create pulsar-mvp_pulsar_redis_data

echo "Starting database..."
docker compose up -d timescaledb redis

echo "Waiting for database to be ready..."
sleep 15

echo "Restoring dump..."
gunzip -c "$(dirname "$0")/dump.sql.gz" | docker exec -i pulsar_timescaledb psql -U postgres -d postgres

echo "Starting all services..."
docker compose up -d

echo "Done! Database restored."
