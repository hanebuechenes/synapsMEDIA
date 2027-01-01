#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from synaps_brain_webhook import SynapsMediaWebhookError, send_brain_webhook


def publish_release_to_media(
    *,
    product_slug: str,
    title: str,
    asset_file_path: str | Path,
    channels: list[str] | None = None,
    caption: str = "",
    hashtags: list[str] | None = None,
    webhook_url: str | None = None,
    secret: str | None = None,
) -> dict:
    asset = Path(asset_file_path).resolve()
    if not asset.is_file() or asset.stat().st_size == 0:
        raise FileNotFoundError(f"Release-Asset fehlt oder ist leer: {asset}")

    resolved_secret = secret
    if resolved_secret is None:
        resolved_secret = os.environ.get("SYNAPS_BRAIN_WEBHOOK_SECRET") or os.environ.get(
            "SYNAPS_MEDIA_WEBHOOK_SECRET", ""
        )

    return send_brain_webhook(
        event="release.published",
        product_slug=product_slug,
        title=title,
        asset_file_path=str(asset),
        channels=channels or ["youtube"],
        caption=caption,
        hashtags=hashtags or ["deeptechno", "binaural", "synapsLABS"],
        webhook_url=webhook_url,
        secret=resolved_secret,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-slug", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--asset-file-path", required=True)
    parser.add_argument("--channels", nargs="+", default=["youtube"])
    parser.add_argument("--caption", default="")
    parser.add_argument("--hashtags", nargs="*", default=["deeptechno", "binaural", "synapsLABS"])
    args = parser.parse_args()

    try:
        res = publish_release_to_media(
            product_slug=args.product_slug,
            title=args.title,
            asset_file_path=args.asset_file_path,
            channels=args.channels,
            caption=args.caption,
            hashtags=args.hashtags,
        )
    except (FileNotFoundError, SynapsMediaWebhookError) as exc:
        print(f"Publish-Webhook abgebrochen: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
