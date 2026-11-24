"""Higgsfield SDK example: Seedance 2.5 text-to-video.

description: Submit one Seedance 2.5 text-to-video job via the official SDK subscribe() and print the video URL
inputs: HF_KEY (key-id:key-secret) from .env.local or the environment; in cloud sessions the api.higgsfield.ai network secret injects the key, so run with HF_KEY=proxy-injected:proxy-injected
outputs: stdout status lines and the video URL; exit 0 only on Completed with a URL

Loads HF_KEY (key-id:key-secret) from .env.local at the repo root at runtime; the value is never
printed or logged. Makes ONE billable generation request (5 s, 720p, 16:9).

Usage: python3 execution/video/higgsfield_seedance/main.py
Exit codes: 0 = completed with a video URL; 1 = failed / canceled / moderated / no URL; 2 = no credentials.
"""

import sys
from pathlib import Path

from dotenv import load_dotenv
import higgsfield_client
from higgsfield_client import Cancelled, Completed, Failed, NSFW

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env.local")

MODEL = "bytedance/seedance-2.5/text-to-video"
ARGS = {
    "prompt": "A cinematic scene at sunset",
    "duration": 5,
    "resolution": "720p",
    "aspect_ratio": "16:9",
}


def main() -> int:
    last = {"status": None}

    def on_update(status):
        last["status"] = status
        print(f"status: {type(status).__name__}", flush=True)

    try:
        result = higgsfield_client.subscribe(
            MODEL,
            arguments=ARGS,
            on_enqueue=lambda rid: print(f"queued: {rid}", flush=True),
            on_queue_update=on_update,
        )
    except higgsfield_client.CredentialsMissedError:
        print("FAIL: HF_KEY missing (set it in .env.local as key-id:key-secret)")
        return 2
    except (
        Exception
    ) as e:  # HTTP/transport errors: report class and message, never credentials
        print(f"FAIL: {type(e).__name__}: {str(e)[:300]}")
        return 1

    st = last["status"]
    status_text = (result or {}).get("status") if isinstance(result, dict) else None
    if isinstance(st, (Failed, Cancelled, NSFW)) or status_text in (
        "failed",
        "canceled",
        "cancelled",
        "nsfw",
    ):
        label = {Failed: "failed", Cancelled: "canceled", NSFW: "moderated (nsfw)"}.get(
            type(st), status_text
        )
        print(f"FAIL: request {label}")
        return 1

    url = None
    if isinstance(result, dict):
        video = result.get("video")
        if isinstance(video, dict):
            url = video.get("url")
        elif isinstance(result.get("videos"), list) and result["videos"]:
            url = result["videos"][0].get("url")
    if not url or not (st is None or isinstance(st, Completed)):
        print(
            f"FAIL: no video URL (final status {type(st).__name__ if st else status_text})"
        )
        return 1
    print(f"OK video URL: {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
