-- Usage statistics, fed by the events of the platform (exchange uml.events). Every event row is keyed by the
-- envelope's eventId: a redelivered or republished event finds its row already there and changes nothing.

-- One row per model call (`usage.recorded`), whatever came of it. Latency percentiles are computed from these rows
-- at query time: a percentile cannot be summed, so no daily table could hold it.
CREATE TABLE usage_events (
    event_id          uuid PRIMARY KEY,
    occurred_at       timestamptz   NOT NULL,
    received_at       timestamptz   NOT NULL DEFAULT now(),
    user_id           uuid          NOT NULL,
    project_id        uuid,
    job_id            uuid,
    step              text          NOT NULL,
    attempt           integer       NOT NULL CHECK (attempt >= 0),
    requested_model   text,
    model             text          NOT NULL,
    tokens_in         integer       NOT NULL CHECK (tokens_in >= 0),
    tokens_out        integer       NOT NULL CHECK (tokens_out >= 0),
    cost_usd          numeric(18, 8) NOT NULL CHECK (cost_usd >= 0),
    notional_cost_usd numeric(18, 8) NOT NULL CHECK (notional_cost_usd >= 0),
    latency_ms        integer       NOT NULL CHECK (latency_ms >= 0),
    status            text          NOT NULL CHECK (status IN ('ok', 'error', 'timeout')),
    outcome           text,
    cache_hit         boolean       NOT NULL,
    fallback          boolean       NOT NULL,
    error_code        text
);

CREATE INDEX usage_events_occurred_at_idx ON usage_events (occurred_at);
CREATE INDEX usage_events_user_idx ON usage_events (user_id, occurred_at);
CREATE INDEX usage_events_project_idx ON usage_events (project_id, occurred_at);

-- Running totals per calendar day (Asia/Ho_Chi_Minh, the day of the quota), user and model, added to in the same
-- transaction that stores the event. Only sums live here; anything else is read from usage_events.
CREATE TABLE usage_daily (
    day               date          NOT NULL,
    user_id           uuid          NOT NULL,
    model             text          NOT NULL,
    requests          bigint        NOT NULL,
    tokens_in         bigint        NOT NULL,
    tokens_out        bigint        NOT NULL,
    cost_usd          numeric(18, 8) NOT NULL,
    notional_cost_usd numeric(18, 8) NOT NULL,
    -- Calls with status error or timeout. A rejected answer (status ok, errorCode output.*) is a model that
    -- answered, and counts in usage_events.outcome instead.
    errors            bigint        NOT NULL,
    PRIMARY KEY (day, user_id, model)
);

CREATE INDEX usage_daily_user_idx ON usage_daily (user_id, day);

-- One row per job status change (`ai.job.queued|running|succeeded|failed|cancelled`).
CREATE TABLE job_events (
    event_id          uuid PRIMARY KEY,
    type              text          NOT NULL,
    occurred_at       timestamptz   NOT NULL,
    received_at       timestamptz   NOT NULL DEFAULT now(),
    job_id            uuid          NOT NULL,
    user_id           uuid          NOT NULL,
    project_id        uuid          NOT NULL,
    task              text          NOT NULL,
    status            text          NOT NULL,
    duration_ms       bigint        CHECK (duration_ms >= 0),
    total_tokens_in   bigint        NOT NULL CHECK (total_tokens_in >= 0),
    total_tokens_out  bigint        NOT NULL CHECK (total_tokens_out >= 0),
    repair_rounds     integer       NOT NULL CHECK (repair_rounds >= 0),
    error_code        text,
    warning_count     integer       CHECK (warning_count >= 0)
);

CREATE INDEX job_events_job_idx ON job_events (job_id);
CREATE INDEX job_events_user_idx ON job_events (user_id, occurred_at);
