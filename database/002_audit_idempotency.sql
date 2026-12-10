-- ARTECO: audit and request idempotency

ALTER TABLE access_events
    ADD COLUMN IF NOT EXISTS actor_sub TEXT;

ALTER TABLE access_events
    ADD COLUMN IF NOT EXISTS decision_reason VARCHAR(32);

ALTER TABLE access_events
    ADD COLUMN IF NOT EXISTS evidence_key VARCHAR(512);

CREATE TABLE IF NOT EXISTS access_requests (
    actor_sub TEXT NOT NULL,
    request_id UUID NOT NULL,
    payload_hash CHAR(64) NOT NULL,
    response JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (actor_sub, request_id)
);

CREATE TABLE IF NOT EXISTS vehicle_audit (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id BIGINT NOT NULL REFERENCES vehicles(id),
    plate VARCHAR(8) NOT NULL,
    actor_sub TEXT NOT NULL,
    action VARCHAR(24) NOT NULL CHECK (
        action IN (
            'REGISTER_VEHICLE',
            'DEACTIVATE_VEHICLE',
            'REACTIVATE_VEHICLE'
        )
    ),
    previous_active BOOLEAN,
    new_active BOOLEAN NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS vehicle_audit_plate_idx
    ON vehicle_audit (plate, occurred_at DESC);

CREATE INDEX IF NOT EXISTS access_events_authorized_idx
    ON access_events (
        vehicle_id,
        occurred_at DESC,
        event_id DESC
    )
    WHERE authorized = TRUE;
