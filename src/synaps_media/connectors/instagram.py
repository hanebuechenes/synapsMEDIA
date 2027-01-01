from __future__ import annotations

import os

from synaps_media.connectors.base import ChannelConnector, DispatchResult


class InstagramConnector(ChannelConnector):
    channel = "instagram"
    mode = "semi_auto"

    def __init__(self, access_token: str | None = None) -> None:
        self.access_token = access_token or os.environ.get("SYNAPS_IG_ACCESS_TOKEN", "")

    def publish_or_prepare(self, payload: dict) -> DispatchResult:
        if not self.access_token:
            return DispatchResult(
                channel=self.channel,
                mode=self.mode,
                status="ready_export",
                error="Kein SYNAPS_IG_ACCESS_TOKEN gesetzt – Reel/Clip liegt im Export-Bundle bereit.",
            )
        # Platzhalter fuer Meta Graph API Container-Publish
        return DispatchResult(
            channel=self.channel,
            mode=self.mode,
            status="failed",
            error="Instagram Graph API Publish noch nicht aktiviert (Token vorhanden).",
        )

    def fetch_interactions(self, external_id: str) -> list[dict]:
        if not self.access_token or not external_id:
            return []
        return []
