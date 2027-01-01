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
