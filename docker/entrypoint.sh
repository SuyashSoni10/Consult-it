#!/bin/sh
# Prepare the database, load the care plans and demo patients, then serve the app.
set -e

python - <<'PY'
import asyncio, sys
from sqlalchemy import text
from app.db.session import get_engine

async def wait():
    for _ in range(60):
        try:
            async with get_engine().connect() as c:
                await c.execute(text("select 1"))
            break
        except Exception as exc:
            print(f"waiting for the database ({type(exc).__name__})", flush=True)
            await asyncio.sleep(2)
    else:
        sys.exit("the database never became ready")
    await get_engine().dispose()

asyncio.run(wait())
PY

alembic upgrade head          # tables and safety triggers
python -m app.db.seed          # 20 care plans, vocabulary, sources (no-op when unchanged)
python -m app.db.demo          # demo patients, dates moved to today

exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers
