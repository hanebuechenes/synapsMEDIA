from __future__ import annotations

import os
from pathlib import Path

from synaps_media.connectors.base import ChannelConnector, DispatchResult


class YouTubeConnector(ChannelConnector):
    channel = "youtube"
    mode = "semi_auto"

    def __init__(
        self,
        token_file: str | Path | None = None,
        client_secrets_file: str | Path | None = None,
    ) -> None:
        self.token_file = Path(
            token_file or os.environ.get("SYNAPS_YT_TOKEN_FILE", "/etc/synapsmix/yt_token.json")
        )
        self.client_secrets_file = Path(
            client_secrets_file
            or os.environ.get("SYNAPS_YT_CLIENT_SECRETS", "/etc/synapsmix/yt_client_secrets.json")
        )

    def _load_credentials(self):
        if not self.token_file.exists():
            return None
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_file(str(self.token_file))
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            self.token_file.write_text(creds.to_json(), encoding="utf-8")
        return creds

    def _build_service(self):
        creds = self._load_credentials()
        if not creds or not creds.valid:
            return None
        from googleapiclient.discovery import build

        return build("youtube", "v3", credentials=creds)

    def status(self) -> dict:
        return {
            "channel": self.channel,
            "mode": self.mode,
            "token_file": str(self.token_file),
            "token_exists": self.token_file.exists(),
            "client_secrets_exists": self.client_secrets_file.exists(),
        }

    def publish_or_prepare(self, payload: dict) -> DispatchResult:
        service = self._build_service()
        if service is None:
            return DispatchResult(
                channel=self.channel,
                mode=self.mode,
                status="ready_export",
                error=f"Token fehlt oder ungueltig ({self.token_file}) – Clip liegt im Export-Bundle bereit.",
            )
        return DispatchResult(
            channel=self.channel,
            mode=self.mode,
            status="failed",
            error="YouTube Direct-Upload aus synapsMEDIA noch nicht freigeschaltet (nutze synapsMIX-Pipeline oder CLI).",
        )

    def fetch_interactions(self, external_id: str) -> list[dict]:
        if not external_id:
            return []
        service = self._build_service()
        if service is None:
            return []

        res = service.videos().list(part="statistics,snippet", id=external_id).execute()
        items = res.get("items") or []
        if not items:
            return []

        stats = items[0].get("statistics") or {}
        events: list[dict] = []
        for metric_key, interaction_type in (
            ("viewCount", "view"),
            ("likeCount", "like"),
            ("commentCount", "comment"),
        ):
            if metric_key in stats:
                events.append(
                    {
                        "interaction_type": interaction_type,
                        "value_numeric": float(stats[metric_key]),
                        "external_event_id": f"yt_stats_{external_id}_{metric_key}",
                    }
                )
        return events
