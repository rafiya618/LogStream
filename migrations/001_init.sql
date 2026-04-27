-- migrations/001_init.sql
-- Run via: psql $DATABASE_URL -f migrations/001_init.sql

BEGIN;

-- Advisory lock so concurrent runs don't clash (key = 12345)
SELECT pg_advisory_xact_lock(12345);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Only apply if not already done
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM schema_migrations WHERE version = '001') THEN

        CREATE TABLE logs (
            id          BIGSERIAL PRIMARY KEY,
            ts          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            host        TEXT NOT NULL,
            service     TEXT NOT NULL,
            level       TEXT NOT NULL CHECK (level IN ('DEBUG','INFO','WARN','ERROR','FATAL')),
            message     TEXT NOT NULL,
            payload     JSONB NOT NULL DEFAULT '{}'
        );

        -- GIN index for fast full-text + JSONB search
        CREATE INDEX logs_payload_gin ON logs USING GIN (payload jsonb_path_ops);
        CREATE INDEX logs_message_fts ON logs USING GIN (to_tsvector('english', message));
        CREATE INDEX logs_ts_idx      ON logs (ts DESC);
        CREATE INDEX logs_service_idx ON logs (service, ts DESC);
        CREATE INDEX logs_level_idx   ON logs (level, ts DESC);

        INSERT INTO schema_migrations (version) VALUES ('001');
        RAISE NOTICE 'Migration 001 applied.';
    ELSE
        RAISE NOTICE 'Migration 001 already applied, skipping.';
    END IF;
END;
$$;

COMMIT;
