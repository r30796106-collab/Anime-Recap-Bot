"""Termux-friendly handoff manager for Flow image and Meta image-to-video batches.

This tool deliberately does not automate provider websites or store login cookies.
It validates a recap JSON file and creates deterministic provider handoff queues.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from pathlib import Path

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


def load_project(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read project JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        raise TypeError("Project JSON must be an object containing a scenes array")
    if not data["scenes"]:
        raise ValueError("Project must contain at least one scene")
    seen: set[str] = set()
    for index, scene in enumerate(data["scenes"], 1):
        if not isinstance(scene, dict):
            raise TypeError(f"Scene {index} must be a JSON object")
        scene_id = scene.get("scene_id") or f"scene_{index:03d}"
        if not isinstance(scene_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", scene_id):
            raise ValueError(f"Scene {index} has an invalid scene_id")
        if scene_id in seen:
            raise ValueError(f"Duplicate scene_id: {scene_id}")
        seen.add(scene_id)
        scene["scene_id"] = scene_id
    return data


def image_prompt(scene: dict) -> str:
    value = scene.get("image_prompt") or scene.get("visual_prompt")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{scene['scene_id']} is missing image_prompt/visual_prompt")
    return " ".join(value.split())


def video_prompt(scene: dict) -> str:
    value = scene.get("video_prompt")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{scene['scene_id']} is missing video_prompt")
    return value.strip()


def find_image(images_dir: Path, index: int, scene_id: str) -> Path | None:
    candidates = []
    for ext in IMAGE_EXTENSIONS:
        candidates.extend((
            images_dir / f"{scene_id}{ext}",
            images_dir / f"{index:03d}_{scene_id}{ext}",
            images_dir / f"image_{index:03d}{ext}",
            images_dir / f"{index:03d}{ext}",
        ))
    return next((candidate for candidate in candidates if candidate.is_file() and candidate.stat().st_size > 0), None)


def prepare_images(project: dict, output_dir: Path) -> Path:
    """Export extension-friendly TXT, CSV and JSON queues plus a scene manifest."""
    output_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    for index, scene in enumerate(project["scenes"], 1):
        jobs.append({
            "index": index,
            "scene_id": scene["scene_id"],
            "filename": f"{scene['scene_id']}.png",
            "prompt": image_prompt(scene),
        })

    prompt_file = output_dir / "flow_prompts.txt"
    prompt_file.write_text("\n".join(job["prompt"] for job in jobs) + "\n", encoding="utf-8")

    csv_file = output_dir / "flow_prompts.csv"
    with csv_file.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("index", "scene_id", "filename", "prompt"))
        writer.writeheader()
        writer.writerows(jobs)

    json_file = output_dir / "flow_prompts.json"
    json_file.write_text(
        json.dumps({
            "schema_version": "1.0",
            "project_title": project.get("title", "untitled"),
            "provider": "google-flow",
            "mode": "text-to-image",
            "prompts": jobs,
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    manifest = {
        "project_title": project.get("title", "untitled"),
        "provider": "google-flow",
        "instructions": "Submit prompts in order; preserve the numbered filename/scene_id for every downloaded image.",
        "jobs": [
            {**job, "expected_filename": job["filename"]}
            for job in jobs
        ],
    }
    (output_dir / "flow_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return prompt_file


def prepare_videos(project: dict, images_dir: Path, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    missing = []
    for index, scene in enumerate(project["scenes"], 1):
        prompt = video_prompt(scene)
        image = find_image(images_dir, index, scene["scene_id"])
        if image is None:
            missing.append(scene["scene_id"])
            continue
        jobs.append({
            "index": index,
            "scene_id": scene["scene_id"],
            "input_image": str(image.resolve()),
            "prompt": prompt,
            "expected_filename": f"{scene['scene_id']}.mp4",
        })
    if missing:
        raise ValueError("Missing images for scenes: " + ", ".join(missing))
    manifest = {
        "project_title": project.get("title", "untitled"),
        "provider": "meta-ai-image-to-video",
        "instructions": "Upload each input_image with its prompt in scene order; save each MP4 as expected_filename.",
        "jobs": jobs,
    }
    path = output_dir / "meta_video_jobs.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def status(project: dict, images_dir: Path, videos_dir: Path) -> int:
    missing_images, missing_videos = [], []
    for index, scene in enumerate(project["scenes"], 1):
        if find_image(images_dir, index, scene["scene_id"]) is None:
            missing_images.append(scene["scene_id"])
        if not any(
            (videos_dir / f"{scene['scene_id']}{ext}").is_file()
            and (videos_dir / f"{scene['scene_id']}{ext}").stat().st_size > 0
            for ext in (".mp4", ".webm")
        ):
            missing_videos.append(scene["scene_id"])
    print(f"Scenes: {len(project['scenes'])}")
    print(f"Images: {len(project['scenes']) - len(missing_images)}/{len(project['scenes'])}")
    print(f"Videos: {len(project['scenes']) - len(missing_videos)}/{len(project['scenes'])}")
    if missing_images:
        print("Missing images: " + ", ".join(missing_images))
    if missing_videos:
        print("Missing videos: " + ", ".join(missing_videos))
    return 1 if missing_images or missing_videos else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare and track Flow/Meta generation batches on Termux")
    sub = parser.add_subparsers(dest="command", required=True)
    p_images = sub.add_parser("prepare-images", help="Export ordered TXT/CSV/JSON prompts for a Flow bulk extension")
    p_images.add_argument("project_json", type=Path)
    p_images.add_argument("--out", type=Path, default=Path("work/flow"))
    p_images.add_argument(
        "--share-to", type=Path,
        help="Optional shared-storage folder for importing the prompt files in the Android browser",
    )
    p_videos = sub.add_parser("prepare-videos", help="Match Flow images to Meta image-to-video prompts")
    p_videos.add_argument("project_json", type=Path)
    p_videos.add_argument("--images", type=Path, default=Path("outputs/images"))
    p_videos.add_argument("--out", type=Path, default=Path("work/meta"))
    p_status = sub.add_parser("status", help="Report missing image/video assets")
    p_status.add_argument("project_json", type=Path)
    p_status.add_argument("--images", type=Path, default=Path("outputs/images"))
    p_status.add_argument("--videos", type=Path, default=Path("outputs/videos"))
    args = parser.parse_args(argv)
    try:
        project = load_project(args.project_json)
        if args.command == "prepare-images":
            result = prepare_images(project, args.out)
            print(f"Flow prompt queue ready: {result}")
            for name in ("flow_prompts.csv", "flow_prompts.json", "flow_manifest.json"):
                print(f"Export: {args.out / name}")
            if args.share_to:
                args.share_to.mkdir(parents=True, exist_ok=True)
                for name in ("flow_prompts.txt", "flow_prompts.csv", "flow_prompts.json", "flow_manifest.json"):
                    shared_file = args.share_to / name
                    shutil.copy2(args.out / name, shared_file)
                    print(f"Browser import copy: {shared_file}")
        elif args.command == "prepare-videos":
            result = prepare_videos(project, args.images, args.out)
            print(f"Meta video job queue ready: {result}")
        else:
            return status(project, args.images, args.videos)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
