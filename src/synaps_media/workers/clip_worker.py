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
