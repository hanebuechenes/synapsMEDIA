#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="/opt/synapsMEDIA"
STATE_DIR="/var/lib/synaps-media"

mkdir -p \
  "$REPO_DIR/sql" \
  "$REPO_DIR/src/synaps_media/api" \
  "$REPO_DIR/src/synaps_media/workers" \
  "$REPO_DIR/src/synaps_media/connectors" \
  "$REPO_DIR/deploy" \
  "$REPO_DIR/scripts" \
  "$STATE_DIR"/{tmp,clips,exports,waveforms,logs}

cat <<'INNER' > "$REPO_DIR/.gitignore"
__pycache__/
*.py[cod]
*.egg-info/
.venv/
venv/
.env
*.sqlite
*.sqlite3
*.dump
*.sql.local
/var/
.DS_Store
INNER

cat <<'INNER' > "$REPO_DIR/.env.example"
SYNAPS_MEDIA_HOST=0.0.0.0
SYNAPS_MEDIA_PORT=8101
SYNAPS_MEDIA_DB_DSN=dbname=synaps_brain user=synaps_media host=/var/run/postgresql
SYNAPS_MEDIA_BASE_DIR=/var/lib/synaps-media
SYNAPS_MEDIA_POLL_SEC=2.0
SYNAPS_MEDIA_MIN_FREE_GB=5.0
SYNAPS_BRAIN_WEBHOOK_SECRET=CHANGE_ME
SYNAPS_MASTER_URL=http://127.0.0.1:8090
INNER

cat <<'INNER' > "$REPO_DIR/requirements.txt"
fastapi>=0.115.0
uvicorn[standard]>=0.30.0
psycopg[binary]>=3.2.0
pydantic>=2.8.0
INNER

cat <<'INNER' > "$REPO_DIR/README.md"
# synapsMEDIA

Zentrales Promotion-, Posting-, Werbe-, Interaktions- und Audio-Clip-Tool fuer das synaps-Oekosystem (`synapsBRAIN`, `synapsMASTER`, `synapsSAMPLE`, `synapsLOOP`, `synapsBINAURAL`).

- **Repo-Pfad:** `/opt/synapsMEDIA`
- **Runtime-Artefakte:** `/var/lib/synaps-media/{tmp,clips,exports,waveforms,logs}`
- **API-Port:** `8101`
- **DB-Schema:** `synaps_media` in `synaps_brain` (PostgreSQL)
INNER

cat <<'INNER' > "$REPO_DIR/sql/001_init_synaps_media.sql"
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
INNER

cat <<'INNER' > "$REPO_DIR/src/synaps_media/__init__.py"
"""synapsMEDIA package."""

__version__ = "0.1.0"
INNER

cat <<'INNER' > "$REPO_DIR/src/synaps_media/config.py"
from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    host: str = os.environ.get("SYNAPS_MEDIA_HOST", "0.0.0.0")
    port: int = int(os.environ.get("SYNAPS_MEDIA_PORT", "8101"))
    db_dsn: str = os.environ.get(
        "SYNAPS_MEDIA_DB_DSN",
        "dbname=synaps_brain user=synaps_media host=/var/run/postgresql",
    )
    base_dir: Path = Path(os.environ.get("SYNAPS_MEDIA_BASE_DIR", "/var/lib/synaps-media"))
    poll_sec: float = float(os.environ.get("SYNAPS_MEDIA_POLL_SEC", "2.0"))
    min_free_gb: float = float(os.environ.get("SYNAPS_MEDIA_MIN_FREE_GB", "5.0"))
    brain_webhook_secret: str = os.environ.get("SYNAPS_BRAIN_WEBHOOK_SECRET", "")

    @property
    def tmp_dir(self) -> Path:
        return self.base_dir / "tmp"

    @property
    def clips_dir(self) -> Path:
        return self.base_dir / "clips"

    @property
    def exports_dir(self) -> Path:
        return self.base_dir / "exports"

    @property
    def waveforms_dir(self) -> Path:
        return self.base_dir / "waveforms"


settings = Settings()
INNER

cat <<'INNER' > "$REPO_DIR/src/synaps_media/connectors/base.py"
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

PublishMode = Literal["auto", "semi_auto", "manual"]


@dataclass
class DispatchResult:
    channel: str
    mode: PublishMode
    status: Literal["sent", "ready_export", "failed"]
    external_id: str | None = None
    external_url: str | None = None
    error: str | None = None


class ChannelConnector(ABC):
    channel: str
    mode: PublishMode

    @abstractmethod
    def publish_or_prepare(self, payload: dict) -> DispatchResult:
        """Veroeffentlicht direkt oder bereitet ein Export-Bundle fuer manuellen Upload vor."""

    @abstractmethod
    def fetch_interactions(self, external_id: str) -> list[dict]:
        """Holt neue Interaktionen (Views, Likes, Kommentare, Klicks)."""
INNER

cat <<'INNER' > "$REPO_DIR/src/synaps_media/api/server.py"
from typing import Any
from fastapi import FastAPI, Header, HTTPException
import psycopg
from pydantic import BaseModel, Field

from synaps_media.config import settings

app = FastAPI(title="synapsMEDIA", version="0.1.0")


class BrainWebhookPayload(BaseModel):
    event: str
    product_slug: str
    title: str
    asset_file_path: str
    source_system: str = "synapsBRAIN"
    caption: str | None = None
    hashtags: list[str] = Field(default_factory=list)
    channels: list[str] = Field(default_factory=lambda: ["youtube", "instagram", "bandcamp"])


class ClipRequest(BaseModel):
    asset_id: str
    variant_key: str
    target_channel: str
    start_ms: int = 0
    duration_ms: int = 15000
    aspect_ratio: str = "audio_only"
    target_lufs: float = -14.0


@app.get("/health")
def health() -> dict[str, Any]:
    try:
        with psycopg.connect(settings.db_dsn, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        COUNT(*) FILTER (WHERE status = 'queued') AS queued_clips,
                        COUNT(*) FILTER (WHERE status = 'processing') AS active_clips,
                        COUNT(*) FILTER (WHERE status = 'failed') AS failed_clips
                    FROM synaps_media.clip_variants
                    """
                )
                queued, active, failed = cur.fetchone()
        db_ok = True
    except Exception as exc:
        return {"service": "synapsMEDIA", "status": "degraded", "db_ok": False, "error": str(exc)}

    return {
        "service": "synapsMEDIA",
        "status": "ok",
        "port": settings.port,
        "db_ok": db_ok,
        "queue": {"queued": queued, "processing": active, "failed": failed},
    }


@app.post("/api/v1/sync/brain-webhook")
def brain_webhook(
    payload: BrainWebhookPayload,
    x_synaps_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    if settings.brain_webhook_secret and x_synaps_signature != settings.brain_webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    with psycopg.connect(settings.db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO synaps_media.media_assets
                    (source_system, source_ref_id, storage_tier, file_path, format)
                VALUES (%s, %s, 'local_rpool', %s, %s)
                RETURNING id
                """,
                (
                    payload.source_system,
                    payload.product_slug,
                    payload.asset_file_path,
                    payload.asset_file_path.rsplit(".", 1)[-1].lower(),
                ),
            )
            asset_id = cur.fetchone()[0]

            cur.execute(
                """
                INSERT INTO synaps_media.posts
                    (brain_product_slug, title, caption, hashtags, status)
                VALUES (%s, %s, %s, %s, 'draft')
                RETURNING id
                """,
                (payload.product_slug, payload.title, payload.caption, payload.hashtags),
            )
            post_id = cur.fetchone()[0]

            clip_ids = []
            for ch in payload.channels:
                variant_key = f"{ch}_hook_15s"
                cur.execute(
                    """
                    INSERT INTO synaps_media.clip_variants
                        (asset_id, variant_key, target_channel, start_ms, duration_ms, aspect_ratio)
                    VALUES (%s, %s, %s, 0, 15000, 'audio_only')
                    RETURNING id
                    """,
                    (asset_id, variant_key, ch),
                )
                clip_id = cur.fetchone()[0]
                clip_ids.append(str(clip_id))

                mode = "manual" if ch == "bandcamp" else "semi_auto"
                cur.execute(
                    """
                    INSERT INTO synaps_media.post_targets
                        (post_id, clip_variant_id, channel, publish_mode, status)
                    VALUES (%s, %s, %s, %s, 'pending')
                    """,
                    (post_id, clip_id, ch, mode),
                )
        conn.commit()

    return {
        "accepted": True,
        "event": payload.event,
        "post_id": str(post_id),
        "asset_id": str(asset_id),
        "queued_clips": clip_ids,
    }


@app.post("/api/v1/clips")
def create_clip(req: ClipRequest) -> dict[str, Any]:
    with psycopg.connect(settings.db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO synaps_media.clip_variants
                    (asset_id, variant_key, target_channel, start_ms, duration_ms, aspect_ratio, target_lufs)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, status
                """,
                (
                    req.asset_id,
                    req.variant_key,
                    req.target_channel,
                    req.start_ms,
                    req.duration_ms,
                    req.aspect_ratio,
                    req.target_lufs,
                ),
            )
            clip_id, status = cur.fetchone()
        conn.commit()
    return {"clip_id": str(clip_id), "status": status}


@app.get("/api/v1/posts")
def list_posts(limit: int = 50) -> dict[str, Any]:
    with psycopg.connect(settings.db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, brain_product_slug, title, status, scheduled_at, created_at
                FROM synaps_media.posts
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
    items = [
        {
            "id": str(r[0]),
            "brain_product_slug": r[1],
            "title": r[2],
            "status": r[3],
            "scheduled_at": r[4].isoformat() if r[4] else None,
            "created_at": r[5].isoformat() if r[5] else None,
        }
        for r in rows
    ]
    return {"count": len(items), "items": items}
INNER

cat <<'INNER' > "$REPO_DIR/src/synaps_media/workers/clip_worker.py"
#!/usr/bin/env python3
"""synapsMEDIA Clip Worker - verarbeitet queued Jobs aus synaps_media.clip_variants."""

import json
import logging
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

import psycopg

from synaps_media.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("synaps_media.clip_worker")


def ensure_dirs() -> None:
    for d in (settings.tmp_dir, settings.clips_dir, settings.exports_dir, settings.waveforms_dir):
        d.mkdir(parents=True, exist_ok=True)


def check_local_space() -> bool:
    usage = shutil.disk_usage(settings.base_dir)
    free_gb = usage.free / (1024 ** 3)
    if free_gb < settings.min_free_gb:
        log.warning(
            "Zu wenig Speicher auf %s (%.2f GB frei < %.2f GB)",
            settings.base_dir,
            free_gb,
            settings.min_free_gb,
        )
        return False
    return True


def run_ffmpeg_audio_clip(
    src_path: Path,
    dst_path: Path,
    start_ms: int,
    duration_ms: int,
    target_lufs: float,
) -> None:
    start_sec = start_ms / 1000.0
    dur_sec = duration_ms / 1000.0
    af_filter = f"loudnorm=I={target_lufs}:TP=-1.0:LRA=11"

    cmd = [
        "ffmpeg",
        "-y",
        "-v", "error",
        "-ss", f"{start_sec:.3f}",
        "-t", f"{dur_sec:.3f}",
        "-i", str(src_path),
        "-vn",
        "-af", af_filter,
        "-ar", "48000",
        "-ac", "2",
        "-c:a", "libmp3lame",
        "-b:a", "320k",
        str(dst_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def generate_waveform_json(audio_path: Path, out_json: Path, buckets: int = 128) -> None:
    cmd = [
        "ffmpeg",
        "-v", "error",
        "-i", str(audio_path),
        "-ac", "1",
        "-ar", "4000",
        "-f", "s16le",
        "-",
    ]
    proc = subprocess.run(cmd, check=True, capture_output=True)
    raw = proc.stdout
    sample_count = len(raw) // 2
    if sample_count == 0:
        out_json.write_text(json.dumps({"peaks": []}), encoding="utf-8")
        return

    step = max(1, sample_count // buckets)
    peaks = []
    for i in range(0, sample_count, step):
        chunk = raw[i * 2 : (i + step) * 2]
        max_val = 0
        for j in range(0, len(chunk), 2):
            val = int.from_bytes(chunk[j : j + 2], byteorder="little", signed=True)
            abs_val = abs(val)
            if abs_val > max_val:
                max_val = abs_val
        peaks.append(round(max_val / 32768.0, 4))
        if len(peaks) >= buckets:
            break

    out_json.write_text(json.dumps({"peaks": peaks}), encoding="utf-8")


def claim_next_job(conn: psycopg.Connection) -> Optional[dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT cv.id, cv.asset_id, cv.variant_key, cv.target_channel,
                   cv.start_ms, cv.duration_ms, cv.target_lufs, ma.file_path
            FROM synaps_media.clip_variants cv
            JOIN synaps_media.media_assets ma ON ma.id = cv.asset_id
            WHERE cv.status = 'queued'
            ORDER BY cv.created_at ASC
            FOR UPDATE OF cv SKIP LOCKED
            LIMIT 1
            """
        )
        row = cur.fetchone()
        if not row:
            conn.commit()
            return None

        job_id = row[0]
        cur.execute(
            "UPDATE synaps_media.clip_variants SET status = 'processing', error_log = NULL WHERE id = %s",
            (job_id,),
        )
        conn.commit()
        return {
            "id": job_id,
            "asset_id": row[1],
            "variant_key": row[2],
            "target_channel": row[3],
            "start_ms": row[4],
            "duration_ms": row[5],
            "target_lufs": float(row[6] or -14.0),
            "src_path": Path(row[7]),
        }


def process_job(conn: psycopg.Connection, job: dict) -> None:
    job_id = job["id"]
    src_path: Path = job["src_path"]
    log.info("Starte Clip-Job %s (%s -> %s)", job_id, src_path.name, job["variant_key"])

    if not src_path.exists():
        raise FileNotFoundError(f"Quelldatei nicht gefunden: {src_path}")

    clip_name = f"{job_id}_{job['variant_key']}.mp3"
    tmp_out = settings.tmp_dir / clip_name
    final_out = settings.clips_dir / clip_name
    waveform_out = settings.waveforms_dir / f"{job_id}.json"

    run_ffmpeg_audio_clip(
        src_path=src_path,
        dst_path=tmp_out,
        start_ms=job["start_ms"],
        duration_ms=job["duration_ms"],
        target_lufs=job["target_lufs"],
    )
    shutil.move(str(tmp_out), str(final_out))
    generate_waveform_json(final_out, waveform_out)

    bundle_dir = settings.exports_dir / str(job_id)
    bundle_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(final_out, bundle_dir / clip_name)
    meta = {
        "clip_variant_id": str(job_id),
        "variant_key": job["variant_key"],
        "target_channel": job["target_channel"],
        "start_ms": job["start_ms"],
        "duration_ms": job["duration_ms"],
        "target_lufs": job["target_lufs"],
        "audio_file": clip_name,
        "waveform_file": str(waveform_out),
    }
    (bundle_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE synaps_media.clip_variants
            SET status = 'done',
                output_path = %s,
                export_bundle_path = %s,
                finished_at = now()
            WHERE id = %s
            """,
            (str(final_out), str(bundle_dir), job_id),
        )
        cur.execute(
            "UPDATE synaps_media.media_assets SET waveform_path = %s WHERE id = %s AND waveform_path IS NULL",
            (str(waveform_out), job["asset_id"]),
        )
        conn.commit()

    log.info("Clip-Job %s abgeschlossen: %s", job_id, final_out)


def main() -> None:
    ensure_dirs()
    log.info("synapsMEDIA Clip Worker gestartet (BASE_DIR=%s)", settings.base_dir)
    while True:
        if not check_local_space():
            time.sleep(settings.poll_sec * 5)
            continue

        try:
            with psycopg.connect(settings.db_dsn) as conn:
                job = claim_next_job(conn)
                if not job:
                    time.sleep(settings.poll_sec)
                    continue
                try:
                    process_job(conn, job)
                except Exception as exc:
                    log.exception("Fehler bei Clip-Job %s", job["id"])
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            UPDATE synaps_media.clip_variants
                            SET status = 'failed', error_log = %s, finished_at = now()
                            WHERE id = %s
                            """,
                            (str(exc)[:2000], job["id"]),
                        )
                        conn.commit()
        except Exception:
            log.exception("DB- oder Worker-Schleifenfehler – retry in %.1fs", settings.poll_sec)
            time.sleep(settings.poll_sec)


if __name__ == "__main__":
    main()
INNER

cat <<'INNER' > "$REPO_DIR/deploy/synapsmedia.service"
[Unit]
Description=synapsMEDIA API Service (Port 8101)
After=network.target postgresql.service

[Service]
Type=simple
WorkingDirectory=/opt/synapsMEDIA
EnvironmentFile=/opt/synapsMEDIA/.env
Environment=PYTHONPATH=/opt/synapsMEDIA/src
ExecStart=/opt/synapsMEDIA/.venv/bin/uvicorn synaps_media.api.server:app --host 0.0.0.0 --port 8101
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
INNER

cat <<'INNER' > "$REPO_DIR/deploy/synapsmedia-clip-worker.service"
[Unit]
Description=synapsMEDIA Audio Clip Worker
After=network.target postgresql.service

[Service]
Type=simple
WorkingDirectory=/opt/synapsMEDIA
EnvironmentFile=/opt/synapsMEDIA/.env
Environment=PYTHONPATH=/opt/synapsMEDIA/src
ExecStart=/opt/synapsMEDIA/.venv/bin/python -u /opt/synapsMEDIA/src/synaps_media/workers/clip_worker.py
CPUQuota=150%
MemoryMax=2G
Nice=10
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
INNER

cat <<'INNER' > "$REPO_DIR/scripts/bootstrap_audio.sh"
#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="/opt/synapsMEDIA"
STATE_DIR="/var/lib/synaps-media"

mkdir -p "$STATE_DIR"/{tmp,clips,exports,waveforms,logs}

if [ ! -f "$REPO_DIR/.env" ]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    echo "Bitte Secrets in $REPO_DIR/.env setzen."
fi

if [ ! -d "$REPO_DIR/.venv" ]; then
    python3 -m venv "$REPO_DIR/.venv"
    "$REPO_DIR/.venv/bin/pip" install --upgrade pip
    "$REPO_DIR/.venv/bin/pip" install -r "$REPO_DIR/requirements.txt"
fi

cp "$REPO_DIR/deploy/synapsmedia.service" /etc/systemd/system/
cp "$REPO_DIR/deploy/synapsmedia-clip-worker.service" /etc/systemd/system/
systemctl daemon-reload

echo "Bootstrap fertig. Schema anwenden mit:"
echo "  psql -U postgres -d synaps_brain -f $REPO_DIR/sql/001_init_synaps_media.sql"
