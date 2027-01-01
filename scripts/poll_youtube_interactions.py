#!/usr/bin/env python3
"""Pollt YouTube-Statistiken fuer alle post_targets mit external_id in synaps_media.interactions."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

REPO_SRC = Path("/opt/synapsMEDIA/src")
if str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from synaps_media.connectors.youtube import YouTubeConnector  # noqa: E402

DB_DSN = os.environ.get(
    "SYNAPS_MEDIA_DB_DSN",
    "dbname=synaps_brain user=synaps_media host=127.0.0.1 port=5432",
)


def main() -> None:
    connector = YouTubeConnector()
    inserted = 0
    checked = 0

    with psycopg.connect(DB_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, external_id
                FROM synaps_media.post_targets
                WHERE channel = 'youtube'
                  AND external_id IS NOT NULL
                  AND btrim(external_id) <> ''
                ORDER BY last_checked_at NULLS FIRST, id
                """
            )
            targets = cur.fetchall()

            for target_id, ext_id in targets:
                checked += 1
                events = connector.fetch_interactions(ext_id)
                for ev in events:
                    cur.execute(
                        """
                        INSERT INTO synaps_media.interactions
                            (post_target_id, channel, interaction_type, value_numeric, external_event_id)
                        VALUES (%s, 'youtube', %s, %s, %s)
                        ON CONFLICT (channel, external_event_id) DO NOTHING
                        """,
                        (
                            target_id,
                            ev["interaction_type"],
                            ev["value_numeric"],
                            ev["external_event_id"],
                        ),
                    )
                    inserted += cur.rowcount

                cur.execute(
                    "UPDATE synaps_media.post_targets SET last_checked_at = now() WHERE id = %s",
                    (target_id,),
                )
        conn.commit()

    print(f"YouTube-Poll fertig: {checked} Targets geprueft, {inserted} neue/aktualisierte Events.")


if __name__ == "__main__":
    main()
