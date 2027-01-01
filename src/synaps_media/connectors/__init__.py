from synaps_media.connectors.bandcamp import BandcampConnector
from synaps_media.connectors.base import ChannelConnector, DispatchResult, PublishMode
from synaps_media.connectors.instagram import InstagramConnector
from synaps_media.connectors.youtube import YouTubeConnector

CONNECTORS: dict[str, ChannelConnector] = {
    "bandcamp": BandcampConnector(),
    "youtube": YouTubeConnector(),
    "instagram": InstagramConnector(),
}

__all__ = [
    "BandcampConnector",
    "ChannelConnector",
    "CONNECTORS",
    "DispatchResult",
    "InstagramConnector",
    "PublishMode",
    "YouTubeConnector",
]
