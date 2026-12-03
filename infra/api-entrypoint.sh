#!/bin/sh
# Migrate, seed (idempotent: demo users and fixture catalog only if missing), then serve.
set -e
python -m alembic -c backend/alembic.ini upgrade head
if [ "${SEED_ON_START:-true}" = "true" ]; then
  python scripts/seed.py > /dev/null && echo "seed: ok"
fi
exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'
