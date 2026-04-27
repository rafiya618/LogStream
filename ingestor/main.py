"""
LogStream Ingestor
- Listens on TCP :9000 for newline-delimited JSON log events
- Batches them and bulk-inserts via COPY (fast path) into PostgreSQL
- Publishes each log to Redis channel "logs" for WebSocket fan-out
"""

import asyncio
import io
import json
import logging
import os
import signal
import time
from datetime import datetime, timezone

import psycopg2
import psycopg2.extras
import redis.asyncio as aioredis

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ingestor")

DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL    = os.environ.get("REDIS_URL", "redis://localhost:6379")
TCP_HOST     = "0.0.0.0"
TCP_PORT     = 9000
BATCH_SIZE   = 500        # flush every N rows
FLUSH_EVERY  = 1.0        # or every N seconds

# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def get_db():
    return psycopg2.connect(DATABASE_URL)

def run_migrations(conn):
    sql_path = os.path.join(os.path.dirname(__file__), "..", "migrations", "001_init.sql")
    if not os.path.exists(sql_path):
        log.warning("Migration file not found, skipping: %s", sql_path)
        return
    with open(sql_path) as f:
        sql = f.read()
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()
    log.info("Migrations applied.")

def bulk_insert(conn, rows: list[dict]):
    """Use COPY for high-throughput inserts."""
    buf = io.StringIO()
    for r in rows:
        ts      = r.get("ts", datetime.now(timezone.utc).isoformat())
        host    = r.get("host", "unknown")
        service = r.get("service", "unknown")
        level   = r.get("level", "INFO").upper()
        if level not in ("DEBUG", "INFO", "WARN", "ERROR", "FATAL"):
            level = "INFO"
        message = r.get("message", "").replace("\t", " ").replace("\n", " ")
        payload = json.dumps(r.get("payload", {}))
        buf.write(f"{ts}\t{host}\t{service}\t{level}\t{message}\t{payload}\n")
    buf.seek(0)
    with conn.cursor() as cur:
        cur.copy_expert(
            "COPY logs (ts, host, service, level, message, payload) FROM STDIN",
            buf,
        )
    conn.commit()
    log.info("Inserted %d rows via COPY.", len(rows))

# ---------------------------------------------------------------------------
# In-memory batch
# ---------------------------------------------------------------------------

class Batcher:
    def __init__(self):
        self._rows: list[dict] = []
        self._lock = asyncio.Lock()
        self._last_flush = time.monotonic()

    async def add(self, row: dict):
        async with self._lock:
            self._rows.append(row)

    async def maybe_flush(self, conn, redis_client) -> int:
        async with self._lock:
            elapsed = time.monotonic() - self._last_flush
            if len(self._rows) < BATCH_SIZE and elapsed < FLUSH_EVERY:
                return 0
            if not self._rows:
                return 0
            rows = self._rows[:]
            self._rows.clear()
            self._last_flush = time.monotonic()

        # DB insert (blocking, run in thread)
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, bulk_insert, conn, rows)

        # Redis fan-out
        pipe = redis_client.pipeline()
        for r in rows:
            pipe.publish("logs", json.dumps(r))
        await pipe.execute()

        return len(rows)

# ---------------------------------------------------------------------------
# TCP server
# ---------------------------------------------------------------------------

batcher = Batcher()

async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    peer = writer.get_extra_info("peername")
    log.info("Agent connected: %s", peer)
    try:
        while True:
            line = await reader.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    continue
                await batcher.add(event)
            except json.JSONDecodeError:
                log.debug("Bad JSON from %s: %s", peer, line[:80])
    except (asyncio.IncompleteReadError, ConnectionResetError):
        pass
    finally:
        log.info("Agent disconnected: %s", peer)
        writer.close()

async def flush_loop(conn, redis_client):
    while True:
        await asyncio.sleep(0.5)
        n = await batcher.maybe_flush(conn, redis_client)
        if n:
            log.debug("Flushed %d rows.", n)

async def main():
    conn         = get_db()
    run_migrations(conn)
    redis_client = await aioredis.from_url(REDIS_URL)

    server = await asyncio.start_server(handle_client, TCP_HOST, TCP_PORT)
    log.info("TCP ingestor listening on %s:%d", TCP_HOST, TCP_PORT)

    loop = asyncio.get_event_loop()
    flush_task = loop.create_task(flush_loop(conn, redis_client))

    def _shutdown(sig, _):
        log.info("Shutting down (%s)…", sig.name)
        flush_task.cancel()
        server.close()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    async with server:
        await server.serve_forever()

if __name__ == "__main__":
    asyncio.run(main())
