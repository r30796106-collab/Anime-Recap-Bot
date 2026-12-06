"""Termux client for the MIT-licensed Meta AI Bridge project.

The bridge must be installed and started separately on localhost. Session
cookies remain in the bridge's local .env and are never read by this client.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

try:
    from .generation_manager import find_image, load_project, video_prompt
except ImportError:  # direct execution: python tools/meta_bridge_runner.py
    from generation_manager import find_image, load_project, video_prompt


def _request_json(base_url: str, endpoint: str, payload: dict | None = None, timeout: int = 240) -> dict:
    url = base_url.rstrip("/") + endpoint
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"{endpoint} request failed: {exc}") from exc
    if not isinstance(result, dict):
        raise TypeError(f"{endpoint} returned an invalid JSON response")
    return result


def _upload_image(base_url: str, image_path: Path) -> dict:
    mime_type = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
    boundary = "----AnimeRecap" + uuid4().hex
    filename = image_path.name.replace('"', "")
    file_bytes = image_path.read_bytes()
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {mime_type}\r\n\r\n"
    ).encode("utf-8")
    body = head + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/upload",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Meta image upload failed for {image_path.name}: {exc}") from exc
    if not isinstance(result, dict) or not result.get("success") or not result.get("source_media_ent_id"):
        raise RuntimeError(f"Meta image upload failed for {image_path.name}: {result}")
    return result


def validate_bridge_url(base_url: str) -> str:
    """Require a local HTTP bridge so image uploads cannot be sent to a remote host."""
    parsed = urlsplit(base_url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Bridge URL must be a localhost HTTP address (127.0.0.1, localhost, or ::1)")
    return base_url.rstrip("/")


def animate_project(
    project: dict,
    images_dir: Path,
    output_dir: Path,
    bridge_download_root: Path,
    base_url: str,
    timeout_seconds: int = 180,
    poll_attempts: int = 12,
    poll_interval_seconds: int = 5,
    overwrite: bool = False,
) -> tuple[int, int]:
    base_url = validate_bridge_url(base_url)
    health = _request_json(base_url, "/healthz", timeout=15)
    cookies_ready = health.get("cookies") == "ready"
    if health.get("status") != "ok" or not cookies_ready:
        raise RuntimeError(
            "Meta bridge is not ready "
            f"(status={health.get('status')!r}, cookies_ready={cookies_ready})"
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    bridge_download_root = bridge_download_root.resolve()
    completed = 0
    failed = 0
    project_folder = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(project.get("title", "anime-recap")))
    project_folder = project_folder.strip("_") or "anime-recap"

    for index, scene in enumerate(project["scenes"], 1):
        scene_id = scene["scene_id"]
        final_file = output_dir / f"{scene_id}.mp4"
        if final_file.is_file() and final_file.stat().st_size > 0 and not overwrite:
            print(f"SKIP {scene_id}: video already exists")
            completed += 1
            continue

        image_path = find_image(images_dir, index, scene_id)
        if image_path is None:
            print(f"FAIL {scene_id}: source image is missing", file=sys.stderr)
            failed += 1
            continue

        try:
            prompt = video_prompt(scene)
            upload = _upload_image(base_url, image_path)
            response = _request_json(
                base_url,
                "/image-to-video/download",
                {
                    "source_media_ent_id": upload["source_media_ent_id"],
                    "prompt": prompt,
                    "timeout_seconds": timeout_seconds,
                    "poll_attempts": poll_attempts,
                    "poll_interval_seconds": poll_interval_seconds,
                    "subdir": project_folder,
                    "filename_prefix": scene_id,
                },
                timeout=timeout_seconds + poll_attempts * poll_interval_seconds + 60,
            )
            downloads = (response.get("download") or {}).get("results") or []
            saved = []
            for download in downloads:
                if not download.get("success") or not download.get("file_path"):
                    continue
                source = Path(download["file_path"]).resolve()
                try:
                    source.relative_to(bridge_download_root)
                except ValueError as exc:
                    raise RuntimeError("Bridge returned a file outside the configured download directory") from exc
                if not source.is_file():
                    raise RuntimeError(f"Bridge reported a missing downloaded file: {source}")
                saved.append(source)

            if not saved:
                raise RuntimeError(f"Meta returned no downloaded video: {response}")

            for output_index, source in enumerate(saved, 1):
                target = final_file if output_index == 1 else output_dir / f"{scene_id}_{output_index:02d}.mp4"
                if target.exists() and not overwrite:
                    target = output_dir / f"{scene_id}_{output_index:02d}.mp4"
                shutil.copy2(source, target)
                print(f"OK {scene_id}: {target.name}")
            completed += 1
        except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
            print(f"FAIL {scene_id}: {exc}", file=sys.stderr)
            failed += 1

    report = {
        "project_title": project.get("title", "untitled"),
        "provider": "MTcong/metaai-bridge",
        "completed_scenes": completed,
        "failed_scenes": failed,
        "total_scenes": len(project["scenes"]),
    }
    (output_dir / "meta_generation_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Meta image-to-video finished: {completed} scene(s) successful, {failed} failed")
    return completed, failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Animate Flow images sequentially through a local Meta AI Bridge")
    parser.add_argument("project_json", type=Path)
    parser.add_argument("--images", type=Path, default=Path("outputs/images"))
    parser.add_argument("--out", type=Path, default=Path("outputs/videos"))
    parser.add_argument("--bridge-downloads", type=Path, default=Path("outputs/meta-bridge-downloads"))
    parser.add_argument("--bridge", default="http://127.0.0.1:18081")
    parser.add_argument("--timeout-seconds", type=int, default=180)
    parser.add_argument("--poll-attempts", type=int, default=12)
    parser.add_argument("--poll-interval-seconds", type=int, default=5)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        project = load_project(args.project_json)
        _, failed = animate_project(
            project, args.images, args.out, args.bridge_downloads, args.bridge,
            args.timeout_seconds, args.poll_attempts, args.poll_interval_seconds, args.overwrite,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
