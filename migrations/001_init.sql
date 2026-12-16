-- 001: initial schema. Every row that belongs to a customer carries tenant_id.
CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- gen_random_uuid()

CREATE TABLE tenants (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name          text NOT NULL,
    email         text NOT NULL,
    api_key_hash  text NOT NULL UNIQUE,          -- sha256 of the key; the key itself is never stored
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE widgets (
    id               text PRIMARY KEY,           -- public id used in the embed snippet, e.g. wgt_k3j9...
    tenant_id        uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    type             text NOT NULL CHECK (type IN ('signup', 'contact', 'cta')),
    title            text NOT NULL,
    description      text NOT NULL DEFAULT '',
    fields           jsonb NOT NULL,
    button_text      text NOT NULL,
    display          jsonb NOT NULL DEFAULT '{}'::jsonb,
    allowed_origins  text[] NOT NULL DEFAULT '{}', -- empty = any origin may embed it
    is_active        boolean NOT NULL DEFAULT true,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX widgets_tenant_created_idx ON widgets (tenant_id, created_at DESC);

CREATE TABLE submissions (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    widget_id        text NOT NULL REFERENCES widgets(id) ON DELETE CASCADE,
    tenant_id        uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    data             jsonb NOT NULL,
    origin           text,
    idempotency_key  text,
    country          text,
    country_code     text,
    city             text,
    geo_provider     text,                        -- which provider answered, or NULL if none did
    notified_at      timestamptz,                 -- set once the notification email went out
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX submissions_widget_idem_key ON submissions (widget_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX submissions_tenant_created_idx ON submissions (tenant_id, created_at DESC);
CREATE INDEX submissions_widget_created_idx ON submissions (widget_id, created_at DESC);

CREATE TABLE spam_events (
    id          bigserial PRIMARY KEY,
    widget_id   text NOT NULL REFERENCES widgets(id) ON DELETE CASCADE,
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    reason      text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX spam_events_tenant_created_idx ON spam_events (tenant_id, created_at DESC);

CREATE TABLE jobs (
    id            bigserial PRIMARY KEY,
    kind          text NOT NULL,
    payload       jsonb NOT NULL,
    status        text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    attempts      int NOT NULL DEFAULT 0,
    max_attempts  int NOT NULL,
    run_at        timestamptz NOT NULL DEFAULT now(),
    last_error    text,
    unique_key    text UNIQUE,                    -- the same side effect is queued at most once
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX jobs_status_run_at_idx ON jobs (status, run_at);

CREATE TABLE alerts (
    id          bigserial PRIMARY KEY,
    tenant_id   uuid REFERENCES tenants(id) ON DELETE CASCADE,
    kind        text NOT NULL,
    message     text NOT NULL,
    ref         text,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX alerts_tenant_created_idx ON alerts (tenant_id, created_at DESC);

CREATE TABLE chaos_flags (
    name     text PRIMARY KEY,
    enabled  boolean NOT NULL DEFAULT false
);
INSERT INTO chaos_flags (name) VALUES ('geo_a_down'), ('geo_b_down'), ('email_fail');
