#!/usr/bin/env python3
"""Importiert bestehende YouTube-Releases aus /opt/synapsMIX/data/video_targets.json in synaps_media."""

from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg

TARGETS_PATH = Path(
    os.environ.get("SYNAPS_MIX_VIDEO_TARGETS", "/opt/synapsMIX/data/video_targets.json")
)
DB_DSN = os.environ.get(
    "SYNAPS_MEDIA_DB_DSN",
    "dbname=synaps_brain user=synaps_media host=127.0.0.1 port=5432",
)


def main() -> None:
    if not TARGETS_PATH.exists():
        raise FileNotFoundError(f"Datei nicht gefunden: {TARGETS_PATH}")

    data = json.loads(TARGETS_PATH.read_text(encoding="utf-8"))
    imported = 0

    with psycopg.connect(DB_DSN) as conn:
        with conn.cursor() as cur:
            for release_key, cfg in data.items():
                if not isinstance(cfg, dict):
                    continue
                vid = (cfg.get("yt_video_id") or "").strip()
                if not vid:
                    continue

                title = cfg.get("yt_title") or release_key
                tags = cfg.get("yt_tags") or []
                src_file = cfg.get("yt_source_file") or ""
                url = f"https://www.youtube.com/watch?v={vid}"

                cur.execute(
                    """
                    SELECT id FROM synaps_media.post_targets
                    WHERE channel = 'youtube' AND external_id = %s
                    """,
                    (vid,),
                )
                if cur.fetchone():
                    continue

                cur.execute(
                    """
                    INSERT INTO synaps_media.posts
                        (brain_product_slug, title, caption, hashtags, status)
                    VALUES (%s, %s, %s, %s, 'published')
                    RETURNING id
                    """,
                    (
                        release_key,
                        title,
                        f"Importiert aus synapsMIX (Quelle: {src_file})",
                        tags if isinstance(tags, list) else [],
                    ),
                )
                post_id = cur.fetchone()[0]

                cur.execute(
                    """
                    INSERT INTO synaps_media.post_targets
                        (post_id, channel, publish_mode, external_id, external_url, status, published_at)
                    VALUES (%s, 'youtube', 'semi_auto', %s, %s, 'sent', now())
                    """,
                    (post_id, vid, url),
                )
                imported += 1
        conn.commit()

    print(f"Import abgeschlossen: {imported} neue YouTube-Targets in synaps_media angelegt.")


if __name__ == "__main__":
    main()
