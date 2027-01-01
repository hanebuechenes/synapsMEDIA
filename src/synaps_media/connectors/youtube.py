from __future__ import annotations

import os
from pathlib import Path
from typing import Any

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

    def status(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "channel": self.channel,
            "mode": self.mode,
            "token_file": str(self.token_file),
            "token_exists": self.token_file.exists(),
            "client_secrets_exists": self.client_secrets_file.exists(),
            "authenticated": False,
            "channel_id": None,
            "channel_title": None,
        }
        service = self._build_service()
        if service is None:
            return info
        try:
            res = service.channels().list(part="snippet", mine=True).execute()
            items = res.get("items") or []
            info["authenticated"] = True
            if items:
                info["channel_id"] = items[0].get("id")
                info["channel_title"] = (items[0].get("snippet") or {}).get("title")
        except Exception as exc:
            info["error"] = str(exc)
        return info

    def list_videos(self, max_results: int = 25) -> list[dict[str, Any]]:
        service = self._build_service()
        if service is None:
            return []

        ch_res = service.channels().list(part="contentDetails", mine=True).execute()
        ch_items = ch_res.get("items") or []
        if not ch_items:
            return []

        uploads_id = (
            ((ch_items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
        )
        if not uploads_id:
            return []

        pl_res = (
            service.playlistItems()
            .list(part="contentDetails", playlistId=uploads_id, maxResults=min(max_results, 50))
            .execute()
        )
        video_ids = [
            (it.get("contentDetails") or {}).get("videoId")
            for it in (pl_res.get("items") or [])
            if (it.get("contentDetails") or {}).get("videoId")
        ]
        if not video_ids:
            return []

        v_res = (
            service.videos()
            .list(part="snippet,statistics,status,contentDetails", id=",".join(video_ids))
            .execute()
        )
        out: list[dict[str, Any]] = []
        for item in v_res.get("items") or []:
            vid = item.get("id")
            snip = item.get("snippet") or {}
            stats = item.get("statistics") or {}
            st = item.get("status") or {}
            thumbs = snip.get("thumbnails") or {}
            thumb_url = (
                (thumbs.get("medium") or {}).get("url")
                or (thumbs.get("default") or {}).get("url")
                or ""
            )
            out.append(
                {
                    "id": vid,
                    "title": snip.get("title") or "",
                    "description": snip.get("description") or "",
                    "tags": snip.get("tags") or [],
                    "category_id": snip.get("categoryId") or "10",
                    "published_at": snip.get("publishedAt") or "",
                    "privacy_status": st.get("privacyStatus") or "unknown",
                    "publish_at": st.get("publishAt") or "",
                    "made_for_kids": bool(st.get("selfDeclaredMadeForKids", False)),
                    "upload_status": st.get("uploadStatus") or "unknown",
                    "duration": (item.get("contentDetails") or {}).get("duration") or "",
                    "thumbnail_url": thumb_url,
                    "url": f"https://www.youtube.com/watch?v={vid}" if vid else "",
                    "views": int(stats.get("viewCount") or 0),
                    "likes": int(stats.get("likeCount") or 0),
                    "comments": int(stats.get("commentCount") or 0),
                }
            )
        return out

    def add_to_playlist(self, video_id: str, playlist_id: str) -> None:
        if not playlist_id.strip():
            return
        service = self._build_service()
        if service is None:
            raise RuntimeError(f"YouTube token missing or invalid ({self.token_file})")
        service.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": playlist_id.strip(),
                    "resourceId": {"kind": "youtube#video", "videoId": video_id},
                }
            },
        ).execute()

    def upload_video(
        self,
        file_path: str | Path,
        title: str,
        description: str = "",
        tags: list[str] | None = None,
        privacy_status: str = "unlisted",
        category_id: str = "10",
        publish_at: str | None = None,
        made_for_kids: bool = False,
        playlist_id: str | None = None,
    ) -> dict[str, Any]:
        service = self._build_service()
        if service is None:
            raise RuntimeError(f"YouTube token missing or invalid ({self.token_file})")

        path = Path(file_path)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"Video file not found: {path}")

        from googleapiclient.http import MediaFileUpload

        status_body: dict[str, Any] = {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": made_for_kids,
        }
        if publish_at:
            status_body["publishAt"] = publish_at
            status_body["privacyStatus"] = "private"

        body = {
            "snippet": {
                "title": title,
                "description": description,
                "tags": tags or [],
                "categoryId": category_id,
            },
            "status": status_body,
        }
        media = MediaFileUpload(str(path), chunksize=1024 * 1024, resumable=True)
        request = service.videos().insert(part="snippet,status", body=body, media_body=media)

        response = None
        while response is None:
            _, response = request.next_chunk()

        vid = response.get("id")
        if vid and playlist_id:
            self.add_to_playlist(vid, playlist_id)

        return {
            "id": vid,
            "title": title,
            "privacy_status": status_body["privacyStatus"],
            "publish_at": publish_at or "",
            "url": f"https://www.youtube.com/watch?v={vid}" if vid else "",
        }

    def update_video(
        self,
        video_id: str,
        title: str,
        description: str = "",
        tags: list[str] | None = None,
        privacy_status: str = "unlisted",
        category_id: str = "10",
        made_for_kids: bool = False,
    ) -> dict[str, Any]:
        service = self._build_service()
        if service is None:
            raise RuntimeError(f"YouTube token missing or invalid ({self.token_file})")

        body = {
            "id": video_id,
            "snippet": {
                "title": title,
                "description": description,
                "tags": tags or [],
                "categoryId": category_id,
            },
            "status": {
                "privacyStatus": privacy_status,
                "selfDeclaredMadeForKids": made_for_kids,
            },
        }
        res = service.videos().update(part="snippet,status", body=body).execute()
        return {
            "id": res.get("id"),
            "title": (res.get("snippet") or {}).get("title"),
            "privacy_status": (res.get("status") or {}).get("privacyStatus"),
        }

    def delete_video(self, video_id: str) -> None:
        service = self._build_service()
        if service is None:
            raise RuntimeError(f"YouTube token missing or invalid ({self.token_file})")
        service.videos().delete(id=video_id).execute()

    def publish_or_prepare(self, payload: dict) -> DispatchResult:
        service = self._build_service()
        if service is None:
            return DispatchResult(
                channel=self.channel,
                mode=self.mode,
                status="ready_export",
                error=f"Token fehlt oder ungueltig ({self.token_file}) – Clip liegt im Export-Bundle bereit.",
            )

        file_path = payload.get("file_path") or payload.get("output_path")
        if not file_path or not Path(file_path).exists():
            return DispatchResult(
                channel=self.channel,
                mode=self.mode,
                status="ready_export",
                error="Keine lokale Videodatei gefunden – bitte Upload ueber YouTube Studio starten.",
            )

        try:
            uploaded = self.upload_video(
                file_path=file_path,
                title=payload.get("title") or "synapsMEDIA Upload",
                description=payload.get("caption") or "",
                tags=payload.get("hashtags") or [],
                privacy_status=payload.get("privacy_status") or "unlisted",
            )
            return DispatchResult(
                channel=self.channel,
                mode=self.mode,
                status="sent",
                external_id=uploaded.get("id"),
                external_url=uploaded.get("url"),
            )
        except Exception as exc:
            return DispatchResult(
                channel=self.channel,
                mode=self.mode,
                status="failed",
                error=str(exc),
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
