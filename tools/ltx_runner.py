"""Optional, explicitly paid LTX image-to-video client for Termux.

No request is sent unless the caller supplies --allow-paid and a cost ceiling.
The API key is read only from LTX_API_KEY and is never written to reports.
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

try:
    from .generation_manager import find_image, load_project, video_prompt
except ImportError:  # direct execution: python tools/ltx_runner.py
    from generation_manager import find_image, load_project, video_prompt

API_BASE = "https://api.ltx.io"
IMAGE_DATA_URI_LIMIT = 7 * 1024 * 1024
DOWNLOAD_LIMIT = 300 * 1024 * 1024
PRICE_PER_SECOND = {
    ("ltx-2-3-fast", "1280x720"): 0.03,
    ("ltx-2-3-fast", "720x1280"): 0.03,
    ("ltx-2-3-fast", "1920x1080"): 0.06,
    ("ltx-2-3-fast", "1080x1920"): 0.06,
    ("ltx-2-3-fast", "2560x1440"): 0.12,
    ("ltx-2-3-fast", "1440x2560"): 0.12,
    ("ltx-2-3-fast", "3840x2160"): 0.24,
    ("ltx-2-3-fast", "2160x3840"): 0.24,
    ("ltx-2-3-pro", "1280x720"): 0.04,
    ("ltx-2-3-pro", "720x1280"): 0.04,
    ("ltx-2-3-pro", "1920x1080"): 0.08,
    ("ltx-2-3-pro", "1080x1920"): 0.08,
    ("ltx-2-3-pro", "2560x1440"): 0.16,
    ("ltx-2-3-pro", "1440x2560"): 0.16,
    ("ltx-2-3-pro", "3840x2160"): 0.32,
    ("ltx-2-3-pro", "2160x3840"): 0.32,
}


def estimate_cost(model: str, resolution: str, duration: int, scene_count: int) -> float:
    if duration < 1:
        raise ValueError("duration must be at least 1 second")
    try:
        rate = PRICE_PER_SECOND[(model, resolution)]
    except KeyError as exc:
        raise ValueError(f"No verified price configured for {model} at {resolution}") from exc
    return round(rate * duration * scene_count, 4)


def image_data_uri(image_path: Path) -> str:
    if not image_path.is_file() or image_path.stat().st_size <= 0:
        raise ValueError(f"Image is missing or empty: {image_path.name}")
    mime_type = mimetypes.guess_type(image_path.name)[0]
    if mime_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise ValueError(f"Unsupported image type: {image_path.name}")
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    if len(encoded) > IMAGE_DATA_URI_LIMIT:
        raise ValueError(
            f"{image_path.name} exceeds the 7 MiB LTX data-URI limit; "
            "use the documented cloud-upload flow instead"
        )
    return f"data:{mime_type};base64,{encoded}"


def request_json(api_key: str, method: str, path: str, payload: dict | None = None,
                 idempotency_key: str | None = None, timeout: int = 120) -> dict:
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    request = urllib.request.Request(
        API_BASE + path, data=body, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        raise RuntimeError(f"LTX API HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"LTX API request failed: {exc}") from exc
    if not isinstance(result, dict):
        raise RuntimeError("LTX API returned a non-object JSON response")
    return result


def download_video(url: str, target: Path) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise RuntimeError("LTX returned an invalid video download URL")
    request = urllib.request.Request(url, headers={"Accept": "video/mp4"})
    temporary = target.with_suffix(target.suffix + ".part")
    total = 0
    try:
        with urllib.request.urlopen(request, timeout=180) as response, temporary.open("wb") as out:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                total += len(chunk)
                if total > DOWNLOAD_LIMIT:
                    raise RuntimeError("Generated video exceeds the 300 MiB download safety limit")
                out.write(chunk)
        if total == 0:
            raise RuntimeError("LTX returned an empty video file")
        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()


def submit_and_wait(api_key: str, image_path: Path, prompt: str, model: str,
                    resolution: str, duration: int, poll_interval: float,
                    max_polls: int, scene_id: str, output_path: Path) -> None:
    payload = {
        "image_uri": image_data_uri(image_path),
        "prompt": prompt[:5000],
        "model": model,
        "duration": duration,
        "resolution": resolution,
        "fps": 24,
        "generate_audio": False,
    }
    job = request_json(
        api_key, "POST", "/v2/image-to-video", payload,
        idempotency_key=f"anime-recap-{scene_id}-{uuid4().hex}",
    )
    job_id = job.get("id")
    if not isinstance(job_id, str) or not job_id:
        raise RuntimeError("LTX submit response did not include a job id")

    for _ in range(max_polls):
        status = request_json(api_key, "GET", f"/v2/image-to-video/{job_id}")
        state = status.get("status")
        if state == "completed":
            video_url = (status.get("result") or {}).get("video_url")
            if not isinstance(video_url, str) or not video_url:
                raise RuntimeError("LTX completed job did not include result.video_url")
            download_video(video_url, output_path)
            return
        if state == "failed":
            failure = status.get("error") or status.get("failure") or status
            raise RuntimeError(f"LTX generation failed: {failure}")
        if state not in {"pending", "processing"}:
            raise RuntimeError(f"Unexpected LTX job status: {state!r}")
        time.sleep(poll_interval)
    raise RuntimeError(f"LTX job {job_id} did not finish after {max_polls} polls")


def run_project(project: dict, images_dir: Path, output_dir: Path, api_key: str | None,
                model: str, resolution: str, duration: int, allow_paid: bool,
                max_cost_usd: float | None, poll_interval: float = 5.0,
                max_polls: int = 60, overwrite: bool = False) -> tuple[int, int]:
    pending = []
    for index, scene in enumerate(project["scenes"], 1):
        target = output_dir / f"{scene['scene_id']}.mp4"
        if target.is_file() and target.stat().st_size > 0 and not overwrite:
            continue
        image = find_image(images_dir, index, scene["scene_id"])
        if image is None:
            raise ValueError(f"Missing source image for {scene['scene_id']}")
        pending.append((scene, image, target))

    estimate = estimate_cost(model, resolution, duration, len(pending))
    print(f"Provider: LTX API | Model: {model} | Resolution: {resolution}")
    print(f"Scenes to generate: {len(pending)} | Duration each: {duration}s")
    print(f"Estimated maximum generation cost: USD {estimate:.4f}")
    if not pending:
        print("All scene videos already exist; nothing to generate.")
        return 0, 0
    if not allow_paid:
        print("DRY RUN ONLY: no API request sent. Add --allow-paid to authorize generation.")
        return 0, 0
    if max_cost_usd is None or max_cost_usd <= 0:
        raise ValueError("--allow-paid requires a positive --max-cost-usd ceiling")
    if estimate > max_cost_usd:
        raise ValueError(
            f"Estimated cost USD {estimate:.4f} exceeds your ceiling USD {max_cost_usd:.4f}"
        )
    if not api_key:
        raise ValueError("Set LTX_API_KEY in the local environment before paid generation")

    output_dir.mkdir(parents=True, exist_ok=True)
    completed = failed = 0
    for scene, image, target in pending:
        try:
            submit_and_wait(
                api_key, image, video_prompt(scene), model, resolution, duration,
                poll_interval, max_polls, scene["scene_id"], target,
            )
            print(f"OK {scene['scene_id']}: {target.name}")
            completed += 1
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            print(f"FAIL {scene['scene_id']}: {exc}", file=sys.stderr)
            failed += 1

    report = {
        "provider": "ltx-api",
        "model": model,
        "resolution": resolution,
        "duration_seconds": duration,
        "estimated_cost_usd": estimate,
        "completed_scenes": completed,
        "failed_scenes": failed,
        "total_scenes": len(project["scenes"]),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "ltx_generation_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"LTX generation finished: {completed} successful, {failed} failed")
    return completed, failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Optional paid LTX image-to-video provider")
    parser.add_argument("project_json", type=Path)
    parser.add_argument("--images", type=Path, default=Path("outputs/images"))
    parser.add_argument("--out", type=Path, default=Path("outputs/videos"))
    parser.add_argument("--model", default="ltx-2-3-fast")
    parser.add_argument("--resolution", default="1280x720")
    parser.add_argument("--duration", type=int, default=5)
    parser.add_argument("--allow-paid", action="store_true",
                        help="Explicitly authorize billable LTX API generation")
    parser.add_argument("--max-cost-usd", type=float,
                        help="Required spend ceiling when --allow-paid is set")
    parser.add_argument("--poll-interval", type=float, default=5.0)
    parser.add_argument("--max-polls", type=int, default=60)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        project = load_project(args.project_json)
        _, failed = run_project(
            project, args.images, args.out, os.getenv("LTX_API_KEY"),
            args.model, args.resolution, args.duration, args.allow_paid,
            args.max_cost_usd, args.poll_interval, args.max_polls, args.overwrite,
        )
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
