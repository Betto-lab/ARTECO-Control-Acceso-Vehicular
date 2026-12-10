CREATE TABLE IF NOT EXISTS drivers (
    id BIGSERIAL PRIMARY KEY,
    document_type VARCHAR(3) NOT NULL,
    document_number VARCHAR(20) NOT NULL,
    first_names VARCHAR(120) NOT NULL,
    paternal_surname VARCHAR(120),
    maternal_surname VARCHAR(120),
    data_source VARCHAR(12) NOT NULL DEFAULT 'MANUAL',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT drivers_document_unique
        UNIQUE (document_type, document_number),

    CONSTRAINT drivers_document_type_check
        CHECK (document_type IN ('DNI', 'CE')),

    CONSTRAINT drivers_document_format_check
        CHECK (
            (document_type = 'DNI'
                AND document_number ~ '^[0-9]{8}$')
            OR
            (document_type = 'CE'
                AND document_number ~ '^[0-9]{9}$')
        ),

    CONSTRAINT drivers_source_check
        CHECK (data_source IN ('FACTILIZA', 'MANUAL')),

    CONSTRAINT drivers_names_check
        CHECK (length(trim(first_names)) > 0)
);

CREATE TABLE IF NOT EXISTS vehicle_drivers (
    vehicle_id BIGINT NOT NULL REFERENCES vehicles(id),
    driver_id BIGINT NOT NULL REFERENCES drivers(id),
    relationship VARCHAR(20) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT FALSE,
    authorized_by TEXT,
    authorized_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (vehicle_id, driver_id),

    CONSTRAINT vehicle_drivers_relationship_check
        CHECK (relationship IN ('OWNER', 'AUTHORIZED_DRIVER')),

    CONSTRAINT vehicle_drivers_authorization_check
        CHECK (
            NOT active
            OR (
                authorized_by IS NOT NULL
                AND authorized_at IS NOT NULL
            )
        )
);

CREATE INDEX IF NOT EXISTS vehicle_drivers_driver_idx
    ON vehicle_drivers (driver_id);

ALTER TABLE access_events
    ADD COLUMN IF NOT EXISTS driver_id BIGINT;

ALTER TABLE access_events
    ADD CONSTRAINT access_events_vehicle_driver_fk
    FOREIGN KEY (vehicle_id, driver_id)
    REFERENCES vehicle_drivers (vehicle_id, driver_id);

CREATE INDEX IF NOT EXISTS access_events_driver_idx
    ON access_events (driver_id, occurred_at DESC);

CREATE TABLE IF NOT EXISTS driver_audit (
    id BIGSERIAL PRIMARY KEY,
    driver_id BIGINT NOT NULL REFERENCES drivers(id),
    vehicle_id BIGINT REFERENCES vehicles(id),
    actor_sub TEXT NOT NULL,
    action VARCHAR(40) NOT NULL,
    previous_state JSONB,
    new_state JSONB,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT driver_audit_action_check
        CHECK (action IN (
            'REGISTER_DRIVER',
            'UPDATE_DRIVER',
            'DEACTIVATE_DRIVER',
            'REACTIVATE_DRIVER',
            'LINK_VEHICLE',
            'AUTHORIZE_DRIVER',
            'REVOKE_DRIVER'
        ))
);

CREATE INDEX IF NOT EXISTS driver_audit_driver_idx
    ON driver_audit (driver_id, occurred_at DESC);


CREATE TABLE IF NOT EXISTS driver_face_references (
    driver_id BIGINT PRIMARY KEY REFERENCES drivers(id),
    object_key VARCHAR(512) NOT NULL UNIQUE,
    object_version_id TEXT NOT NULL,
    consent_actor_sub TEXT NOT NULL,
    consent_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    revoked_by TEXT,
    deleted_at TIMESTAMPTZ,
    CONSTRAINT face_reference_expiry_check
        CHECK (expires_at > consent_at)
);
