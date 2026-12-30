# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=2,<3"]
# ///
"""MCP server: text prompt -> 3D animated video (Fal.ai queue API) -> local .mp4."""

import asyncio
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

QUEUE_URL = os.getenv("FAL_QUEUE_URL", "https://queue.fal.run").rstrip("/")
MODEL = os.getenv("FAL_VIDEO_MODEL") or "minimax/h3-max/text-to-video"
POLL_SECONDS = float(os.getenv("POLL_SECONDS", "5"))
STYLE = ("3D animated film style, stylized CGI characters, soft global illumination, "
         "detailed textures, smooth cinematic camera movement")
RESOLUTIONS = ("480P", "768P", "1080P")
ASPECTS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")

mcp = MCPServer("ai-3d-video-maker")


def _key() -> str:
    key = os.getenv("FAL_KEY", "").strip()
    if not key:
        raise ToolError("FAL_KEY is not set. Set it in your terminal, then restart Claude Code.")
    return key


def _request(url: str, payload: dict | None = None) -> dict:
    """One authenticated JSON call. POST if payload is given, otherwise GET."""
    req = urllib.request.Request(
        url,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Authorization": f"Key {_key()}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise ToolError(f"Fal API error {e.code}: {detail}") from None


async def _get_with_retry(url: str, attempts: int = 4) -> dict:
    """GET is safe to repeat. The paid POST is never retried."""
    for n in range(1, attempts + 1):
        try:
            return await asyncio.to_thread(_request, url)
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if n == attempts:
                raise
            await asyncio.sleep(2 * n)


def _download(url: str, dest: Path) -> int:
    """Stream to a .part file so a broken download never looks finished."""
    part = dest.with_suffix(".part")
    # No Authorization header: the video lives on a public CDN URL.
    with urllib.request.urlopen(url, timeout=120) as resp, open(part, "wb") as f:
        while chunk := resp.read(1 << 20):
            f.write(chunk)
        expected = resp.headers.get("Content-Length")
    size = part.stat().st_size
    if size == 0 or (expected and size != int(expected)):
        part.unlink()
        raise ToolError("Download was incomplete.")
    part.replace(dest)
    return size


def _output_path(prompt: str, request_id: str) -> Path:
    folder = Path(os.getenv("VIDEO_OUTPUT_DIR") or Path.cwd() / "videos").expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", prompt.lower()).strip("-")[:40] or "video"
    safe_id = re.sub(r"[^A-Za-z0-9]", "", request_id)[:8]
    return folder / f"{slug}-{safe_id}.mp4"


async def _wait_and_download(job: dict, prompt: str, timeout: int, ctx: Context) -> dict:
    start = time.monotonic()
    while True:
        status = await _get_with_retry(job["status_url"])
        state = status.get("status")
        if state == "COMPLETED":
            break
        if state not in ("IN_QUEUE", "IN_PROGRESS"):
            raise ToolError(f"Unexpected job status: {status}")
        elapsed = time.monotonic() - start
        if elapsed > timeout:
            return {"state": "still_running", "job": job,
                    "next_step": "Call resume_3d_video with this job. Do NOT generate again."}
        await ctx.report_progress(elapsed, timeout, f"{state} ({int(elapsed)}s)")
        await asyncio.sleep(POLL_SECONDS)

    # COMPLETED also covers failures; fetching the result raises in that case.
    result = await _get_with_retry(job["response_url"])
    url = (result.get("video") or {}).get("url")
    if not url:
        raise ToolError(f"Job finished without a video: {json.dumps(result)[:500]}")
    dest = _output_path(prompt, job["request_id"])
    try:
        size = await asyncio.to_thread(_download, url, dest)
    except Exception as e:
        return {"state": "download_failed", "error": str(e), "video_url": url, "job": job,
                "next_step": "Call resume_3d_video with this job. Do NOT generate again."}
    return {"state": "completed", "file": str(dest.resolve()), "size_bytes": size, "video_url": url}


@mcp.tool()
async def create_3d_video(
    prompt: str,
    ctx: Context,
    duration: int = 5,
    resolution: str = "768P",
    aspect_ratio: str = "16:9",
    timeout_seconds: int = 900,
) -> dict:
    """Generate a 3D animated video from a text prompt and save it as .mp4.

    This is a PAID API call: call it once per requested video.
    duration: seconds (1-15). resolution: 480P, 768P, 1080P.
    aspect_ratio: 21:9, 16:9, 4:3, 1:1, 3:4, 9:16.
    """
    if not prompt.strip():
        raise ToolError("Prompt is empty.")
    if not 1 <= duration <= 15:
        raise ToolError("duration must be between 1 and 15 seconds.")
    if resolution not in RESOLUTIONS:
        raise ToolError(f"resolution must be one of {RESOLUTIONS}")
    if aspect_ratio not in ASPECTS:
        raise ToolError(f"aspect_ratio must be one of {ASPECTS}")

    payload = {
        "prompt": f"{prompt.strip()}. {STYLE}",
        "duration": duration,
        "resolution": resolution,
        "aspect_ratio": aspect_ratio,
        "prompt_expansion_mode": "balanced",
    }
    try:
        job = await asyncio.to_thread(_request, f"{QUEUE_URL}/{MODEL}", payload)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise ToolError(f"Network error while submitting: {e}. Check your Fal dashboard "
                        "before trying again, in case the job was accepted.") from None
    job = {k: job[k] for k in ("request_id", "status_url", "response_url")}
    try:
        return await _wait_and_download(job, prompt, timeout_seconds, ctx)
    except Exception as e:
        return {"state": "error", "error": str(e), "job": job,
                "next_step": "The job was already submitted. Use resume_3d_video to retry."}


@mcp.tool()
async def resume_3d_video(
    request_id: str,
    status_url: str,
    response_url: str,
    prompt: str,
    ctx: Context,
    timeout_seconds: int = 900,
) -> dict:
    """Resume polling/downloading an already submitted job. Costs nothing extra."""
    # The API key is sent to these URLs, so only allow the Fal queue hosts.
    for url in (status_url, response_url):
        if not url.startswith((f"{QUEUE_URL}/", "https://queue.falrun.com/")):
            raise ToolError("Refusing to send the API key to a non-Fal URL.")
    job = {"request_id": request_id, "status_url": status_url, "response_url": response_url}
    try:
        return await _wait_and_download(job, prompt, timeout_seconds, ctx)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise ToolError(f"Network error, try resuming again: {e}") from None


if __name__ == "__main__":
    mcp.run()
