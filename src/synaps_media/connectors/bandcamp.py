from __future__ import annotations

import json
from pathlib import Path

from synaps_media.connectors.base import ChannelConnector, DispatchResult


class BandcampConnector(ChannelConnector):
    channel = "bandcamp"
    mode = "manual"

    def publish_or_prepare(self, payload: dict) -> DispatchResult:
        bundle_dir = Path(payload["export_bundle_dir"])
        bundle_dir.mkdir(parents=True, exist_ok=True)

        title = payload.get("title", "synapsLABS Release")
        caption = payload.get("caption") or ""
        tags = payload.get("hashtags") or []

        (bundle_dir / "caption.txt").write_text(f"{title}\n\n{caption}\n", encoding="utf-8")
        (bundle_dir / "hashtags.txt").write_text(" ".join(tags) + "\n", encoding="utf-8")
        (bundle_dir / "checklist.json").write_text(
            json.dumps(
                {
                    "channel": self.channel,
                    "mode": self.mode,
                    "steps": [
                        "Audio-Clip aus Bundle in Bandcamp-Upload/Post laden",
                        "caption.txt und hashtags.txt uebernehmen",
                        "Veroeffentlichte URL in synapsMEDIA post_targets eintragen",
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return DispatchResult(
            channel=self.channel,
            mode=self.mode,
            status="ready_export",
            external_id=str(bundle_dir),
        )

    def fetch_interactions(self, external_id: str) -> list[dict]:
        # Bandcamp bietet keine offene Event-/Kommentar-API; Import erfolgt ueber CSV/Webhook.
        return []
