#!/bin/bash
set -e

# Автоматичне створення окремих ізольованих баз даних для патерну Database-per-Service
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE DATABASE sunsub_auth;
    CREATE DATABASE sunsub_subscriptions;
    CREATE DATABASE sunsub_sharing;
    CREATE DATABASE sunsub_notifications;
    GRANT ALL PRIVILEGES ON DATABASE sunsub_auth TO $POSTGRES_USER;
    GRANT ALL PRIVILEGES ON DATABASE sunsub_subscriptions TO $POSTGRES_USER;
    GRANT ALL PRIVILEGES ON DATABASE sunsub_sharing TO $POSTGRES_USER;
    GRANT ALL PRIVILEGES ON DATABASE sunsub_notifications TO $POSTGRES_USER;
EOSQL

