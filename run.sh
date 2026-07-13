#!/bin/sh
set -e

# Default port if not provided by Cloud Run
PORT="${PORT:-8080}"
DATABASE_PATH="/data/db.sqlite"

echo "Starting AetherOS initialization..."
echo "Database location: $DATABASE_PATH"

# Ensure the database directory exists
mkdir -p /data

# Check if GCS Replica URL is set
if [ -n "$LITESTREAM_REPLICA_URL" ]; then
    echo "Litestream replica URL found: $LITESTREAM_REPLICA_URL"
    
    # Restore the database from the replica bucket if it exists and local DB is missing
    echo "Checking for existing database backup to restore..."
    if [ ! -f "$DATABASE_PATH" ]; then
        echo "Local database file not found. Restoring from GCS..."
        if litestream restore -if-db-not-exists -if-replica-exists -o "$DATABASE_PATH" "$LITESTREAM_REPLICA_URL"; then
            echo "Database restored successfully or no replica was available yet."
        else
            echo "Warning: Database restore failed, starting clean."
        fi
    else
        echo "Local database already exists. Skipping restore."
    fi

    # Run the application wrapped by Litestream replication
    echo "Starting app with Litestream replication..."
    exec litestream replicate -exec "uvicorn main:app --host 0.0.0.0 --port $PORT" "$DATABASE_PATH" "$LITESTREAM_REPLICA_URL"
else
    echo "No LITESTREAM_REPLICA_URL environment variable set."
    echo "Starting app in standalone mode (no cloud backups)..."
    # Ensure DATABASE_PATH falls back to the current directory if /data is not writeable (for local runs)
    if [ ! -w "/data" ]; then
        export DATABASE_PATH="./db.sqlite"
    else
        export DATABASE_PATH="/data/db.sqlite"
    fi
    exec uvicorn main:app --host 0.0.0.0 --port "$PORT"
fi
