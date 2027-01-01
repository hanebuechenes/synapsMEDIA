CREATE SCHEMA IF NOT EXISTS synaps_media;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'synaps_media') THEN
        CREATE ROLE synaps_media LOGIN PASSWORD 'CHANGE_ME_STRONG_SECRET';
    END IF;
END $$;

ALTER ROLE synaps_media SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE synaps_media SET statement_timeout = '60s';
GRANT USAGE, CREATE ON SCHEMA synaps_media TO synaps_media;

CREATE TABLE IF NOT EXISTS synaps_media.media_assets (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_system      VARCHAR(32) NOT NULL,
    source_ref_id      VARCHAR(128),
    storage_tier       VARCHAR(16) NOT NULL DEFAULT 'local_rpool',
    file_path          TEXT NOT NULL,
    format             VARCHAR(16) NOT NULL,
    duration_ms        INTEGER,
    sample_rate        INTEGER DEFAULT 48000,
    peak_db            REAL,
    rms_db             REAL,
    waveform_path      TEXT,
    created_at         TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS synaps_media.clip_variants (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    asset_id           UUID NOT NULL REFERENCES synaps_media.media_assets(id) ON DELETE CASCADE,
    variant_key        VARCHAR(64) NOT NULL,
    target_channel     VARCHAR(32) NOT NULL,
    start_ms           INTEGER NOT NULL DEFAULT 0,
    duration_ms        INTEGER NOT NULL,
    aspect_ratio       VARCHAR(16),
    target_lufs        REAL DEFAULT -14.0,
    output_path        TEXT,
    export_bundle_path TEXT,
    status             VARCHAR(16) NOT NULL DEFAULT 'queued',
    error_log          TEXT,
    created_at         TIMESTAMPTZ DEFAULT now(),
    finished_at        TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_clip_variants_status
    ON synaps_media.clip_variants (status, created_at);

CREATE TABLE IF NOT EXISTS synaps_media.posts (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    brain_product_slug VARCHAR(128),
    title              VARCHAR(255) NOT NULL,
    caption            TEXT,
    hashtags           TEXT[],
    status             VARCHAR(16) NOT NULL DEFAULT 'draft',
    scheduled_at       TIMESTAMPTZ,
    created_at         TIMESTAMPTZ DEFAULT now(),
    updated_at         TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS synaps_media.post_targets (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    post_id            UUID NOT NULL REFERENCES synaps_media.posts(id) ON DELETE CASCADE,
    clip_variant_id    UUID REFERENCES synaps_media.clip_variants(id) ON DELETE SET NULL,
    channel            VARCHAR(32) NOT NULL,
    publish_mode       VARCHAR(16) NOT NULL DEFAULT 'manual',
    external_id        VARCHAR(255),
    external_url       TEXT,
    status             VARCHAR(16) NOT NULL DEFAULT 'pending',
    published_at       TIMESTAMPTZ,
    last_checked_at    TIMESTAMPTZ,
    error_message      TEXT
);

CREATE TABLE IF NOT EXISTS synaps_media.interactions (
    id                 BIGSERIAL PRIMARY KEY,
    post_target_id     UUID NOT NULL REFERENCES synaps_media.post_targets(id) ON DELETE CASCADE,
    channel            VARCHAR(32) NOT NULL,
    interaction_type   VARCHAR(32) NOT NULL,
    author_handle      VARCHAR(128),
    content_text       TEXT,
    value_numeric      REAL DEFAULT 1.0,
    external_event_id  VARCHAR(255),
    occurred_at        TIMESTAMPTZ DEFAULT now(),
    UNIQUE (channel, external_event_id)
);

CREATE INDEX IF NOT EXISTS idx_interactions_lookup
    ON synaps_media.interactions (post_target_id, interaction_type, occurred_at DESC);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA synaps_media TO synaps_media;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA synaps_media TO synaps_media;
