#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, os, time, urllib.error, urllib.request
from typing import Any

class SynapsMediaWebhookError(RuntimeError):
    pass

def send_brain_webhook(*, event: str, product_slug: str, title: str, asset_file_path: str, channels: list[str], caption: str = "", hashtags: list[str] | None = None, source_system: str = "synapsBRAIN", webhook_url: str | None = None, secret: str | None = None, timeout_sec: float = 5.0, max_retries: int = 3, backoff_sec: float = 0.5) -> dict[str, Any]:
    url = webhook_url or os.environ.get("SYNAPS_MEDIA_WEBHOOK_URL") or "http://10.1.1.190:8101/api/v1/sync/brain-webhook"
    sig = os.environ.get("SYNAPS_BRAIN_WEBHOOK_SECRET", "") if secret is None else secret
    payload = {"event": event, "product_slug": product_slug, "title": title, "caption": caption, "hashtags": hashtags or [], "asset_file_path": asset_file_path, "source_system": source_system, "channels": channels}
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "synapsBRAIN-webhook/1.0"}
    if sig:
        headers["X-Synaps-Signature"] = sig
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            msg = exc.read().decode("utf-8", "replace")
            last_err = SynapsMediaWebhookError(f"HTTP {exc.code}: {msg}")
            if exc.code not in (408, 429) and 400 <= exc.code < 500:
                raise last_err from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_err = SynapsMediaWebhookError(str(exc))
        if attempt < max_retries:
            time.sleep(backoff_sec * (2 ** (attempt - 1)))
    raise SynapsMediaWebhookError(f"failed: {last_err}")

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--event", default="release.published")
    p.add_argument("--product-slug", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--asset-file-path", required=True)
    p.add_argument("--channels", nargs="+", default=["youtube", "bandcamp", "instagram"])
    a = p.parse_args()
    print(json.dumps(send_brain_webhook(event=a.event, product_slug=a.product_slug, title=a.title, asset_file_path=a.asset_file_path, channels=a.channels), indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
