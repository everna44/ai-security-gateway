CREATE TABLE IF NOT EXISTS public.request_logs (
    request_id UUID PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL,
    auth_success BOOLEAN,
    policy TEXT CHECK (policy IN ('allow', 'block', 'mask')),
    action TEXT NOT NULL CHECK (action IN ('allow', 'block', 'mask', 'denied', 'invalid', 'error')),
    detected_types TEXT[],
    status_code INTEGER NOT NULL CHECK (status_code BETWEEN 100 AND 599),
    latency_ms BIGINT NOT NULL CHECK (latency_ms >= 0)
);
