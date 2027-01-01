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
