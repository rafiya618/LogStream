# LogStream — Distributed Log Aggregation & Analytics Platform

A production-style distributed log pipeline built with Python, TypeScript, PostgreSQL, Redis, Docker, and WebSockets on Linux.

```
Agents (any Linux host)
    │  TCP JSON lines
    ▼
Ingestor (Python asyncio)
    │  COPY → PostgreSQL   │  PUBLISH → Redis pub/sub
    ▼                       ▼
PostgreSQL (logs + GIN)   Redis ("logs" channel)
                               │
                           Gateway (aiohttp + asyncio)
                               │  WebSocket fan-out
                           Browser Dashboard (React + TypeScript)
```

## Quick Start (Docker Compose)

```bash
git clone <repo>
cd logstream
docker compose up --build
```

Then open http://localhost:3000 for the dashboard.

To send demo logs:
```bash
pip install psycopg2-binary redis   # one-time
python demo_logs.py --ingestor localhost:9000 --rate 10
```

## Run Without Docker (Development)

### 1. Start Postgres + Redis
```bash
sudo apt install postgresql redis-server
sudo -u postgres createuser --superuser logstream
sudo -u postgres createdb logstream
sudo -u postgres psql -c "ALTER USER logstream WITH PASSWORD 'logstream';"
```

### 2. Ingestor
```bash
cd ingestor
pip install -r requirements.txt
export DATABASE_URL=postgresql://logstream:logstream@localhost/logstream
export REDIS_URL=redis://localhost:6379
python main.py
```

### 3. Gateway
```bash
cd gateway
pip install -r requirements.txt
export DATABASE_URL=postgresql://logstream:logstream@localhost/logstream
export REDIS_URL=redis://localhost:6379
python main.py
```

### 4. Dashboard
```bash
cd dashboard
npm install
VITE_GATEWAY_URL=http://localhost:8080 npm run dev
# open http://localhost:3000
```

## Deploy Agent on Any Linux Host

```bash
# Tail a log file and ship to ingestor
python agent/agent.py --ingestor 10.0.0.1:9000 --service my-app --tail /var/log/my-app.log

# Install as a systemd service (requires root)
sudo python agent/agent.py install --ingestor 10.0.0.1:9000 --service my-app --tail /var/log/my-app.log

# Pipe any command's output
my-app 2>&1 | python agent/agent.py --ingestor 10.0.0.1:9000 --service my-app
```

## Key Technical Decisions

| Decision | Why |
|---|---|
| `COPY` for bulk inserts | 5–10× faster than `INSERT` for high-throughput log ingestion |
| GIN index on JSONB payload | Sub-50ms full-text + structured field search at 10M rows |
| Redis pub/sub fan-out | Decouples ingestor write path from WebSocket broadcast latency |
| Advisory locks in migrations | Safe schema changes with concurrent multi-node deployments |
| asyncio + TCP | Handles thousands of concurrent agent connections without threads |
| systemd unit generator | One-command agent install on any Linux host |

## Project Structure

```
logstream/
├── docker-compose.yml
├── migrations/
│   └── 001_init.sql          # PostgreSQL schema + GIN indexes
├── ingestor/
│   ├── main.py               # Python asyncio TCP server + bulk COPY
│   ├── requirements.txt
│   └── Dockerfile
├── gateway/
│   ├── main.py               # aiohttp WebSocket + REST query API
│   ├── requirements.txt
│   └── Dockerfile
├── agent/
│   └── agent.py              # Python CLI agent + systemd installer
├── dashboard/
│   ├── src/
│   │   ├── App.tsx           # React + TypeScript live dashboard
│   │   └── main.tsx
│   ├── package.json
│   ├── vite.config.ts
│   └── Dockerfile
└── demo_logs.py              # Test data generator
```
