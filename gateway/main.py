"""
LogStream WebSocket Gateway
- /ws  — live tail: subscribes to Redis "logs" channel, pushes to all browser clients
- /api/logs — search/filter endpoint backed by PostgreSQL GIN indexes
"""

import asyncio
import json
import logging
import os
from datetime import datetime

import psycopg2
import psycopg2.extras
import redis.asyncio as aioredis
from aiohttp import web
from aiohttp.web import Request, Response, WebSocketResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("gateway")

DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL    = os.environ.get("REDIS_URL", "redis://localhost:6379")

# ---------------------------------------------------------------------------
# WebSocket fan-out
# ---------------------------------------------------------------------------

connected_ws: set[WebSocketResponse] = set()

async def ws_handler(request: Request):
    ws = WebSocketResponse()
    await ws.prepare(request)
    connected_ws.add(ws)
    log.info("WS client connected. Total: %d", len(connected_ws))
    try:
        async for _ in ws:
            pass  # ignore incoming messages
    finally:
        connected_ws.discard(ws)
        log.info("WS client disconnected. Total: %d", len(connected_ws))
    return ws

async def redis_subscriber(app):
    redis = await aioredis.from_url(REDIS_URL)
    pubsub = redis.pubsub()
    await pubsub.subscribe("logs")
    log.info("Subscribed to Redis channel 'logs'")
    async for message in pubsub.listen():
        if message["type"] != "message":
            continue
        data = message["data"]
        if isinstance(data, bytes):
            data = data.decode()
        dead = set()
        for ws in list(connected_ws):
            if ws.closed:
                dead.add(ws)
                continue
            try:
                await ws.send_str(data)
            except Exception:
                dead.add(ws)
        connected_ws.difference_update(dead)

# ---------------------------------------------------------------------------
# Query API  GET /api/logs
# Params: q, service, level, from, to, limit
# ---------------------------------------------------------------------------

def db_query(q, service, level, from_ts, to_ts, limit):
    conn = psycopg2.connect(DATABASE_URL)
    conditions = ["1=1"]
    params: list = []

    if q:
        conditions.append("to_tsvector('english', message) @@ plainto_tsquery('english', %s)")
        params.append(q)
    if service:
        conditions.append("service = %s")
        params.append(service)
    if level:
        conditions.append("level = %s")
        params.append(level.upper())
    if from_ts:
        conditions.append("ts >= %s")
        params.append(from_ts)
    if to_ts:
        conditions.append("ts <= %s")
        params.append(to_ts)

    where = " AND ".join(conditions)
    sql = f"""
        SELECT id, ts, host, service, level, message, payload
        FROM logs
        WHERE {where}
        ORDER BY ts DESC
        LIMIT %s
    """
    params.append(min(int(limit or 200), 1000))

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    conn.close()

    result = []
    for r in rows:
        r = dict(r)
        r["ts"] = r["ts"].isoformat()
        result.append(r)
    return result

async def logs_api(request: Request):
    p       = request.rel_url.query
    loop    = asyncio.get_event_loop()
    rows    = await loop.run_in_executor(
        None,
        db_query,
        p.get("q"), p.get("service"), p.get("level"),
        p.get("from"), p.get("to"), p.get("limit", 200),
    )
    return Response(
        text=json.dumps(rows),
        content_type="application/json",
        headers={"Access-Control-Allow-Origin": "*"},
    )

async def services_api(request: Request):
    conn = psycopg2.connect(DATABASE_URL)
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT service FROM logs ORDER BY service")
        services = [r[0] for r in cur.fetchall()]
    conn.close()
    return Response(
        text=json.dumps(services),
        content_type="application/json",
        headers={"Access-Control-Allow-Origin": "*"},
    )

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

async def start_subscriber(app):
    app["subscriber"] = asyncio.create_task(redis_subscriber(app))

async def stop_subscriber(app):
    app["subscriber"].cancel()

def make_app():
    app = web.Application()
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/api/logs", logs_api)
    app.router.add_get("/api/services", services_api)
    app.on_startup.append(start_subscriber)
    app.on_cleanup.append(stop_subscriber)
    return app

if __name__ == "__main__":
    web.run_app(make_app(), host="0.0.0.0", port=8080)
