CREATE TABLE IF NOT EXISTS vehicle_alert_contacts (
    vehicle_id BIGINT PRIMARY KEY REFERENCES vehicles(id),
    phone VARCHAR(16) NOT NULL,
    consent_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    registered_by TEXT NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    CHECK (phone ~ '^\+[1-9][0-9]{7,14}$')
);

CREATE TABLE IF NOT EXISTS whatsapp_alerts (
    event_id VARCHAR(24) PRIMARY KEY
        REFERENCES access_events(event_id),
    vehicle_id BIGINT NOT NULL REFERENCES vehicles(id),
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
    provider_message_id VARCHAR(64) UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (status IN (
        'PENDING', 'SENDING', 'ACCEPTED',
        'DELIVERED', 'FAILED', 'UNKNOWN'
    ))
);

CREATE INDEX IF NOT EXISTS whatsapp_alerts_status_idx
    ON whatsapp_alerts (status, created_at);
